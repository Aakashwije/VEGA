// Client for VEGA Core: one shared WebSocket plus typed REST helpers.
import { useCallback, useEffect, useRef, useState } from "react";

export type Route = "local" | "cloud";
export type RouteMode = "auto" | "local" | "cloud";
export type OrbState = "idle" | "thinking" | "deep" | "offline" | "listening" | "speaking";

export interface VoiceStatus {
  state: "off" | "loading" | "ready" | "sleeping" | "listening" | "transcribing" | "thinking" | "speaking" | "error";
  wake: boolean;
  wake_word: string;
  tts: string;
  stt: string;
  error?: string;
}

export interface ToolStep {
  name: string;
  args: Record<string, unknown>;
  result?: string;
  startedAt: number;
  finishedAt?: number;
}

export interface ChatMessage {
  id: string;
  role: "user" | "assistant";
  text: string;
  source?: "voice" | "text";
  route?: Route;
  reason?: string;
  model?: string;
  tools: ToolStep[];
  errors: string[];
  streaming?: boolean;
  ts: number;
}

export interface Approval {
  id: string;
  tool: string;
  detail: string;
  receivedAt: number;
  timeout: number;
}

export interface Status {
  local_model: string;
  cloud_model: string | null;
  user_name: string;
}

export interface HostInfo {
  kind: "mac" | "linux" | "jetson" | string;
  os: string;
  device: string;
  model?: string;
  capabilities: string[];
}

export interface SystemInfo {
  cpu: number;
  memory: { used: number; total: number };
  disk: { free: number; total: number };
  battery: { percent: number; plugged: boolean } | null;
  /** Integrated GPU load (Jetson), in percent. */
  gpu?: number | null;
  temps?: { cpu?: number; gpu?: number };
  power_mode?: string | null;
  host?: HostInfo;
}

/** What to call the computer in headings: "This Mac", "Jetson Orin Nano Super", "This computer". */
export function hostLabel(host?: HostInfo): string {
  if (!host) return "This computer";
  if (host.kind === "mac") return "This Mac";
  if (host.kind === "jetson") return host.model || "This Jetson";
  return "This computer";
}

/** Whether the page was opened as the full-screen touch kiosk (?kiosk=1 or #/kiosk). */
export function isKiosk(loc: { search: string; hash: string } = location): boolean {
  return new URLSearchParams(loc.search).has("kiosk") || loc.hash === "#/kiosk";
}

export interface FactItem {
  id: number;
  ts: number;
  text: string;
  /** Pinned facts are always in VEGA's prompt; others are picked by relevance. */
  pinned?: number;
}

export interface Briefing {
  greeting: string;
  date: string;
  text: string;
  weather?: { place: string; temp: number; feels_like: number; conditions: string; high: number; low: number; rain_chance: number };
  weather_error?: string;
  events?: { title: string; start: string; end: string; all_day: boolean; calendar: string; location: string }[];
  calendar_error?: string;
  notes: NoteItem[];
}

export interface DocItem {
  id: number;
  ts: number;
  name: string;
  path: string;
  status: "indexing" | "ready" | "failed";
  error?: string | null;
  chars: number;
  chunks: number;
}

export interface DocHit {
  doc_id: number;
  name: string;
  ord: number;
  text: string;
  score: number;
}

export interface NoteItem {
  id: number;
  ts: number;
  text: string;
  done: number;
}

export interface ToolParam {
  type: string;
  description: string;
}

export interface ToolSpec {
  name: string;
  description: string;
  needs_confirm: boolean;
  params?: Record<string, ToolParam>;
}

export async function api<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(path, {
    headers: { "Content-Type": "application/json" },
    ...init,
  });
  if (!res.ok) throw new Error(`${res.status} ${res.statusText}`);
  return res.json() as Promise<T>;
}

/** Parse tool detail like `command='ls -la'` into a clean human-readable string. */
export function parseApprovalDetail(tool: string, detail: string): { label: string; command: string } {
  const m = detail.match(/^([a-zA-Z_][a-zA-Z0-9_]*)=(['"])([\s\S]*)\2$/);
  if (m) {
    const [, key, , val] = m;
    const unescaped = val.replace(/\\n/g, "\n").replace(/\\'/g, "'").replace(/\\"/g, '"');
    return { label: tool === "run_shell" ? "Shell command" : key, command: unescaped };
  }
  return { label: tool.replaceAll("_", " "), command: detail };
}

let seq = 0;
const uid = () => `m${Date.now()}-${seq++}`;

interface StoredMessage {
  id: number;
  ts: number;
  role: "user" | "assistant";
  content: string;
  route: Route | null;
}

export function useVega() {
  const [connected, setConnected] = useState(false);
  const [status, setStatus] = useState<Status | null>(null);
  const [orb, setOrb] = useState<OrbState>("offline");
  const [messages, setMessages] = useState<ChatMessage[]>([]);
  const [approvals, setApprovals] = useState<Approval[]>([]);
  const [voice, setVoice] = useState<VoiceStatus | null>(null);
  const [routeMode, setRouteMode] = useState<RouteMode>("auto");
  const [draft, setDraft] = useState("");
  const [focusSeq, setFocusSeq] = useState(0);
  const ws = useRef<WebSocket | null>(null);

  // Mutate the assistant message currently being streamed (or start one).
  const updateLive = useCallback((fn: (m: ChatMessage) => ChatMessage) => {
    setMessages((prev) => {
      const last = prev[prev.length - 1];
      if (last && last.role === "assistant" && last.streaming) {
        return [...prev.slice(0, -1), fn(last)];
      }
      const fresh: ChatMessage = {
        id: uid(),
        role: "assistant",
        text: "",
        tools: [],
        errors: [],
        streaming: true,
        ts: Date.now() / 1000,
      };
      return [...prev, fn(fresh)];
    });
  }, []);

  useEffect(() => {
    api<StoredMessage[]>("/api/messages?limit=120")
      .then((rows) =>
        setMessages(
          rows.map((r) => ({
            id: `db${r.id}`,
            role: r.role,
            text: r.content,
            route: r.route ?? undefined,
            tools: [],
            errors: [],
            ts: r.ts,
          })),
        ),
      )
      .catch(() => {});

    let stop = false;
    let retry: number | undefined;
    const connect = () => {
      const proto = location.protocol === "https:" ? "wss" : "ws";
      const sock = new WebSocket(`${proto}://${location.host}/ws`);
      ws.current = sock;
      sock.onopen = () => setConnected(true);
      sock.onclose = () => {
        setConnected(false);
        setOrb("offline");
        if (!stop) retry = window.setTimeout(connect, 2000);
      };
      sock.onmessage = (e) => {
        const ev = JSON.parse(e.data);
        switch (ev.type) {
          case "hello":
            setStatus(ev);
            setOrb(ev.state);
            break;
          case "state":
            setOrb(ev.state);
            break;
          case "user":
            setMessages((p) => [
              ...p,
              { id: uid(), role: "user", text: ev.text, source: ev.source, tools: [], errors: [], ts: ev.ts },
            ]);
            break;
          case "route":
            updateLive((m) => ({ ...m, route: ev.target, reason: ev.reason, model: ev.model }));
            break;
          case "token":
            updateLive((m) => ({ ...m, text: m.text + ev.text }));
            break;
          case "segment":
            updateLive((m) => ({ ...m, text: m.text + "\n\n" }));
            break;
          case "tool_call":
            updateLive((m) => ({
              ...m,
              tools: [...m.tools, { name: ev.name, args: ev.args ?? {}, startedAt: Date.now() }],
            }));
            break;
          case "tool_result":
            updateLive((m) => {
              const tools = [...m.tools];
              const i = tools.findLastIndex((t) => t.name === ev.name && t.result === undefined);
              if (i >= 0) tools[i] = { ...tools[i], result: ev.result, finishedAt: Date.now() };
              return { ...m, tools };
            });
            break;
          case "error":
            updateLive((m) => ({ ...m, errors: [...m.errors, ev.message] }));
            break;
          case "done":
            updateLive((m) => ({ ...m, text: m.text.trim() || ev.text, route: ev.route, streaming: false }));
            break;
          case "voice":
            setVoice(ev);
            break;
          case "approval_request":
            setApprovals((p) => [
              ...p,
              {
                id: ev.id,
                tool: ev.tool,
                detail: ev.detail,
                receivedAt: Date.now(),
                timeout: typeof ev.timeout === "number" ? ev.timeout : 180,
              },
            ]);
            break;
          case "approval_closed":
            setApprovals((p) => p.filter((a) => a.id !== ev.id));
            break;
        }
      };
    };
    connect();
    return () => {
      stop = true;
      window.clearTimeout(retry);
      ws.current?.close();
    };
  }, [updateLive]);

  const send = useCallback(
    (raw: string, overrideMode?: RouteMode) => {
      const trimmed = raw.trim();
      if (!trimmed || ws.current?.readyState !== WebSocket.OPEN) return;
      const mode = overrideMode ?? routeMode;
      const hasPrefix = /^\/(think|local)\b/i.test(trimmed);
      let payload = trimmed;
      if (!hasPrefix) {
        if (mode === "cloud") payload = `/think ${trimmed}`;
        else if (mode === "local") payload = `/local ${trimmed}`;
      }
      ws.current.send(JSON.stringify({ type: "message", text: payload }));
    },
    [routeMode],
  );

  const answer = useCallback((id: string, approved: boolean) => {
    ws.current?.send(JSON.stringify({ type: "approval", id, approved }));
    setApprovals((p) => p.filter((a) => a.id !== id));
  }, []);

  const clear = useCallback(async () => {
    await api("/api/messages", { method: "DELETE" });
    setMessages([]);
  }, []);

  const listen = useCallback(() => api("/api/voice/listen", { method: "POST" }).catch(() => {}), []);
  const stopSpeaking = useCallback(() => api("/api/voice/stop", { method: "POST" }).catch(() => {}), []);
  const setWake = useCallback(
    (enabled: boolean) =>
      api<VoiceStatus>("/api/voice/wake", { method: "POST", body: JSON.stringify({ enabled }) })
        .then(setVoice)
        .catch(() => {}),
    [],
  );

  const seedPrompt = useCallback((text: string) => {
    setDraft(text);
    setFocusSeq((n) => n + 1);
    if (location.hash !== "#/home") {
      location.hash = "#/home";
    }
  }, []);

  // Voice activity takes precedence over the brain's state on the orb.
  const vs = voice?.state;
  const face: OrbState =
    vs === "listening" || vs === "transcribing" ? "listening" : vs === "speaking" ? "speaking" : orb;

  return {
    connected,
    status,
    orb: face,
    rawOrb: orb,
    messages,
    approvals,
    voice,
    routeMode,
    setRouteMode,
    draft,
    setDraft,
    focusSeq,
    seedPrompt,
    send,
    answer,
    clear,
    listen,
    stopSpeaking,
    setWake,
  };
}

export type Vega = ReturnType<typeof useVega>;

export function usePoll<T>(path: string, everyMs: number): T | null {
  const [data, setData] = useState<T | null>(null);
  useEffect(() => {
    let alive = true;
    const load = () =>
      api<T>(path)
        .then((d) => alive && setData(d))
        .catch(() => {});
    load();
    const t = window.setInterval(load, everyMs);
    return () => {
      alive = false;
      window.clearInterval(t);
    };
  }, [path, everyMs]);
  return data;
}
