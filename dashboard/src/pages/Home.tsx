import { useEffect, useMemo, useRef, useState } from "react";
import {
  Activity as ActivityIcon,
  ArrowDown,
  ArrowUp,
  BatteryCharging,
  Check,
  Command,
  Copy,
  Cpu,
  HardDrive,
  Mic,
  Radio,
  RotateCw,
  ShieldCheck,
  Sparkles,
  Square,
  Wand2,
  Zap,
} from "lucide-react";
import { ApprovalCard } from "../components/ApprovalCard";
import { Markdown } from "../components/Markdown";
import { NotesWidget } from "../components/NotesWidget";
import { LivingOrb } from "../components/Orb";
import { useToast } from "../components/Overlays";
import { Sparkline } from "../components/Sparkline";
import { ToolTraceList } from "../components/ToolTrace";
import { usePoll, type ChatMessage, type RouteMode, type Vega } from "../vega";

interface SystemInfo {
  cpu: number;
  memory: { used: number; total: number };
  disk: { free: number; total: number };
  battery: { percent: number; plugged: boolean } | null;
}

const GB = 2 ** 30;

function greeting() {
  const h = new Date().getHours();
  return h < 5 ? "Working late" : h < 12 ? "Good morning" : h < 18 ? "Good afternoon" : "Good evening";
}

function formatTime(ts: number) {
  return new Date(ts * 1000).toLocaleTimeString(undefined, { hour: "2-digit", minute: "2-digit" });
}

const ORB_COPY = {
  idle: ["Ready when you are", "Click the orb for Voice Focus HUD, or type below."],
  thinking: ["Working on it", "Local brain is handling this request."],
  deep: ["Thinking deeply", "Escalated to the cloud brain."],
  offline: ["Core offline", "Start VEGA Core: cd core && ../.venv/bin/python -m vega"],
  listening: ["Listening…", "Go ahead, I'm all ears."],
  speaking: ["Speaking", "Talk over me any time to interrupt."],
} as const;

const STARTER_PROMPTS = [
  { label: "Check Mac vitals", prompt: "What's my CPU, memory, and battery status right now?" },
  { label: "Show my notes", prompt: "List my open notes and to-dos." },
  { label: "Open Spotify", prompt: "Open Spotify" },
  { label: "Deep architecture", prompt: "/think Design a clean event-driven architecture for a local-first AI assistant" },
];

function MessageRow({
  m,
  prevUserText,
  onRetryCloud,
  canRetry,
}: {
  m: ChatMessage;
  prevUserText?: string;
  onRetryCloud: (prompt: string) => void;
  canRetry: boolean;
}) {
  const { toast } = useToast();
  const [copied, setCopied] = useState(false);

  const copyText = () => {
    navigator.clipboard.writeText(m.text).then(() => {
      setCopied(true);
      toast("Copied to clipboard", "success");
      window.setTimeout(() => setCopied(false), 1500);
    });
  };

  if (m.role === "user") {
    return (
      <div className="msg-row user">
        <div className="msg-user">
          {m.source === "voice" && (
            <span className="via-voice" title="Spoken via voice">
              <Mic size={13} />
            </span>
          )}
          <span className="msg-user-text">{m.text}</span>
        </div>
        <div className="msg-actions user-actions">
          <span className="msg-ts mono">{formatTime(m.ts)}</span>
          <button type="button" className="msg-act-btn" onClick={copyText} title="Copy message">
            {copied ? <Check size={12} /> : <Copy size={12} />}
          </button>
        </div>
      </div>
    );
  }

  return (
    <div className="msg-row assistant">
      <div className="msg-vega">
        <div className="msg-vega-meta">
          {m.route && (
            <span className={`route ${m.route}`}>
              <span className={`dot ${m.route === "cloud" ? "ember" : ""}`} />
              {m.route}
              {m.model ? ` · ${m.model}` : ""}
              {m.reason && m.streaming ? ` · ${m.reason}` : ""}
            </span>
          )}
          <span className="msg-ts mono">{formatTime(m.ts)}</span>
        </div>

        <ToolTraceList tools={m.tools} />

        {(m.text || m.streaming) && <Markdown text={m.text} streaming={m.streaming} />}

        {m.errors.map((e, i) => (
          <div key={i} className="err-box">
            {e}
          </div>
        ))}

        {!m.streaming && m.text && (
          <div className="msg-actions">
            <button type="button" className="msg-act-btn" onClick={copyText}>
              {copied ? <Check size={12} /> : <Copy size={12} />}
              {copied ? "Copied" : "Copy"}
            </button>
            {prevUserText && m.route !== "cloud" && (
              <button
                type="button"
                className="msg-act-btn ember-hover"
                disabled={!canRetry}
                onClick={() => onRetryCloud(prevUserText)}
                title="Re-run this prompt on the cloud brain"
              >
                <RotateCw size={12} />
                Retry with Cloud
              </button>
            )}
          </div>
        )}
      </div>
    </div>
  );
}

function Conversation({
  vega,
  onOpenVoiceHud,
}: {
  vega: Vega;
  onOpenVoiceHud: () => void;
}) {
  const [draft, setDraft] = useState("");
  const [pinned, setPinned] = useState(true);
  const streamRef = useRef<HTMLDivElement>(null);
  const textareaRef = useRef<HTMLTextAreaElement>(null);

  const busy = vega.orb === "thinking" || vega.orb === "deep";
  const [title, sub] = ORB_COPY[vega.orb];
  const voiceState = vega.voice?.state;
  const hearing = voiceState === "listening" || voiceState === "transcribing";

  // Seed composer when requested from Skills or Command Palette
  useEffect(() => {
    if (!vega.draftSeed) return;
    setDraft(vega.draftSeed.text);
    window.setTimeout(() => {
      const el = textareaRef.current;
      if (el) {
        el.focus();
        el.setSelectionRange(el.value.length, el.value.length);
      }
    }, 20);
  }, [vega.draftSeed]);

  // Auto-grow textarea height up to 140px
  useEffect(() => {
    const el = textareaRef.current;
    if (!el) return;
    el.style.height = "0px";
    el.style.height = `${Math.min(140, Math.max(40, el.scrollHeight))}px`;
  }, [draft]);

  // Smart auto-scroll only when user hasn't scrolled up
  useEffect(() => {
    if (!pinned) return;
    const el = streamRef.current;
    if (el) {
      el.scrollTop = el.scrollHeight;
    }
  }, [vega.messages, vega.approvals, pinned]);

  const handleScroll = () => {
    const el = streamRef.current;
    if (!el) return;
    const dist = el.scrollHeight - el.scrollTop - el.clientHeight;
    setPinned(dist < 72);
  };

  const jumpToBottom = () => {
    const el = streamRef.current;
    if (!el) return;
    el.scrollTo({ top: el.scrollHeight, behavior: "smooth" });
    setPinned(true);
  };

  const submit = () => {
    if (!draft.trim() || !vega.connected || busy) return;
    vega.send(draft);
    setDraft("");
    setPinned(true);
  };

  const modes: { id: RouteMode; label: string; icon: typeof Wand2; hint: string }[] = [
    { id: "auto", label: "Auto", icon: Wand2, hint: "Local first, auto-escalate" },
    { id: "local", label: "Local", icon: Cpu, hint: "Force local model (/local)" },
    { id: "cloud", label: "Cloud", icon: Sparkles, hint: "Force deep thinking (/think)" },
  ];

  return (
    <section className="card convo" aria-label="Conversation">
      <div className="convo-head">
        <LivingOrb
          state={vega.orb}
          size={58}
          interactive
          onClick={onOpenVoiceHud}
          title="Open Voice Focus HUD (⌥Space)"
        />
        <div className="convo-head-copy">
          <strong>{title}</strong>
          <span>{sub}</span>
        </div>
        <div className="convo-head-actions">
          {vega.orb === "speaking" ? (
            <button type="button" className="btn danger-soft" onClick={vega.stopSpeaking}>
              <Square size={13} /> Stop
            </button>
          ) : (
            <button
              type="button"
              className="btn subtle-btn"
              onClick={onOpenVoiceHud}
              title="Open full-screen Voice HUD (⌥Space)"
            >
              <Radio size={14} /> Voice HUD
            </button>
          )}
        </div>
      </div>

      <div className="stream-wrap">
        <div className="stream" ref={streamRef} onScroll={handleScroll} aria-live="polite">
          {vega.messages.length === 0 ? (
            <div className="empty-stage">
              <LivingOrb state={vega.orb} size={92} interactive onClick={onOpenVoiceHud} />
              <h3>What can I help with?</h3>
              <p>Local-first on your Mac. Escalates to the cloud only when you need deep thinking.</p>
              <div className="starter-grid">
                {STARTER_PROMPTS.map((s) => (
                  <button
                    key={s.label}
                    type="button"
                    className="starter-chip"
                    disabled={!vega.connected}
                    onClick={() => {
                      vega.send(s.prompt);
                      setPinned(true);
                    }}
                  >
                    <strong>{s.label}</strong>
                    <span>{s.prompt}</span>
                  </button>
                ))}
              </div>
            </div>
          ) : (
            vega.messages.map((m, i) => {
              let prevUserText: string | undefined;
              for (let j = i - 1; j >= 0; j--) {
                if (vega.messages[j].role === "user") {
                  prevUserText = vega.messages[j].text.replace(/^\/(local|think)\s+/i, "");
                  break;
                }
              }
              return (
                <MessageRow
                  key={m.id}
                  m={m}
                  prevUserText={prevUserText}
                  canRetry={vega.connected && !busy}
                  onRetryCloud={(prompt) => {
                    vega.send(prompt, "cloud");
                    setPinned(true);
                  }}
                />
              );
            })
          )}

          {vega.approvals.length > 0 && (
            <div className="inline-approvals">
              {vega.approvals.map((a) => (
                <ApprovalCard key={a.id} approval={a} onAnswer={vega.answer} />
              ))}
            </div>
          )}
        </div>

        {!pinned && vega.messages.length > 0 && (
          <button type="button" className="jump-pill" onClick={jumpToBottom}>
            <ArrowDown size={13} /> Jump to latest
          </button>
        )}
      </div>

      <form
        className={`composer mode-${vega.routeMode}`}
        onSubmit={(e) => {
          e.preventDefault();
          submit();
        }}
      >
        <div className="composer-top">
          <label htmlFor="ask" className="sr-only">
            Ask VEGA
          </label>
          <textarea
            id="ask"
            ref={textareaRef}
            rows={1}
            value={draft}
            onChange={(e) => setDraft(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === "Enter" && !e.shiftKey) {
                e.preventDefault();
                submit();
              }
            }}
            placeholder={
              !vega.connected
                ? "Waiting for VEGA Core…"
                : vega.routeMode === "cloud"
                  ? "Ask the cloud brain anything… (Enter to send, Shift+Enter for newline)"
                  : vega.routeMode === "local"
                    ? "Ask local Qwen privately… (Enter to send, Shift+Enter for newline)"
                    : "Ask anything… (Enter to send, Shift+Enter for newline)"
            }
            disabled={!vega.connected}
          />
        </div>

        <div className="composer-bar">
          <div className="mode-seg" role="group" aria-label="Brain routing mode">
            {modes.map((m) => {
              const IconComp = m.icon;
              const active = vega.routeMode === m.id;
              return (
                <button
                  key={m.id}
                  type="button"
                  className={`mode-btn ${active ? `active ${m.id}` : ""}`}
                  onClick={() => vega.setRouteMode(m.id)}
                  title={m.hint}
                  aria-pressed={active}
                >
                  <IconComp size={13} />
                  {m.label}
                </button>
              );
            })}
          </div>

          <div className="composer-actions">
            <button
              type="button"
              className={`icon-btn ${hearing ? "hot" : ""}`}
              onClick={vega.listen}
              aria-label={hearing ? "Listening" : "Speak to VEGA"}
              title="Push to talk"
              disabled={!vega.connected || !vega.voice}
            >
              <Mic size={17} />
            </button>
            <button
              type="submit"
              className={`icon-btn primary ${vega.routeMode === "cloud" ? "ember-primary" : ""}`}
              aria-label="Send"
              disabled={!vega.connected || busy || !draft.trim()}
            >
              <ArrowUp size={18} />
            </button>
          </div>
        </div>
      </form>
    </section>
  );
}

function Activity({ vega }: { vega: Vega }) {
  const live = vega.messages.findLast((m) => m.role === "assistant" && m.streaming);
  const runningTool = live?.tools.findLast((t) => t.result === undefined);

  return (
    <section className="card activity-card" aria-label="Live activity">
      <div className="card-head">
        <h2 className="row-title">
          <ActivityIcon size={15} className="blue-text" />
          Live activity
        </h2>
        <span className={`pill ${live?.route === "cloud" ? "" : live ? "blue" : "neutral"}`}>
          {live ? live.route ?? "routing" : vega.connected ? "standby" : "offline"}
        </span>
      </div>

      {vega.voice?.state === "error" && (
        <div className="err-box">
          Voice error: {vega.voice.error}. Check microphone access in System Settings → Privacy &amp; Security → Microphone.
        </div>
      )}

      {vega.approvals.length > 0 && (
        <div className="side-approvals">
          {vega.approvals.map((a) => (
            <ApprovalCard key={a.id} approval={a} onAnswer={vega.answer} compact />
          ))}
        </div>
      )}

      {live && live.tools.length > 0 ? (
        <ol className="steps inset">
          {live.tools.map((t, i) => (
            <li key={i}>
              {t.result === undefined ? <span className="spinner sm" /> : <Check size={14} className="blue-text" />}
              <span className="step-name">{t.name.replaceAll("_", " ")}</span>
              {t.finishedAt && (
                <span className="mono step-dur">{Math.max(1, t.finishedAt - t.startedAt)}ms</span>
              )}
            </li>
          ))}
        </ol>
      ) : (
        !vega.approvals.length && (
          <p className="empty">
            {runningTool
              ? `Running ${runningTool.name.replaceAll("_", " ")}…`
              : live
                ? live.route === "cloud"
                  ? "Streaming deep response from cloud brain…"
                  : "Local brain is formulating a reply…"
                : "Standing by. Tools and approvals stream here in real time."}
          </p>
        )
      )}
    </section>
  );
}

function SystemCard() {
  const s = usePoll<SystemInfo>("/api/system", 4000);
  const [cpuHist, setCpuHist] = useState<number[]>([]);
  const [memHist, setMemHist] = useState<number[]>([]);

  useEffect(() => {
    if (!s) return;
    setCpuHist((prev) => [...prev.slice(-39), s.cpu]);
    const memPct = (100 * s.memory.used) / s.memory.total;
    setMemHist((prev) => [...prev.slice(-39), memPct]);
  }, [s]);

  const memPct = s ? (100 * s.memory.used) / s.memory.total : 0;
  const diskPct = s ? 100 - (100 * s.disk.free) / s.disk.total : 0;

  return (
    <section className="card sys-card" aria-label="This Mac">
      <div className="card-head">
        <h2 className="row-title">
          <Cpu size={15} className="blue-text" />
          This Mac
        </h2>
        <span className="label">LIVE 4S</span>
      </div>

      {!s ? (
        <div className="skeleton-lines">
          <div className="skel" />
          <div className="skel short" />
        </div>
      ) : (
        <div className="telemetry-grid">
          <div className="telemetry-box">
            <div className="meter-top">
              <span>CPU</span>
              <span className={`mono ${s.cpu > 85 ? "ember-text" : ""}`}>{Math.round(s.cpu)}%</span>
            </div>
            <Sparkline data={cpuHist} warn={s.cpu > 85} />
          </div>

          <div className="telemetry-box">
            <div className="meter-top">
              <span>Memory</span>
              <span className={`mono ${memPct > 85 ? "ember-text" : ""}`}>
                {(s.memory.used / GB).toFixed(1)}/{Math.round(s.memory.total / GB)}G
              </span>
            </div>
            <Sparkline data={memHist} warn={memPct > 85} />
          </div>

          {s.battery && (
            <div className="meter">
              <div className="meter-top">
                <span className="row-inline">
                  {s.battery.plugged && <BatteryCharging size={13} className="blue-text" />}
                  Battery
                </span>
                <span className="mono">
                  {Math.round(s.battery.percent)}%{s.battery.plugged ? " · AC" : ""}
                </span>
              </div>
              <div className={`bar ${s.battery.percent < 20 && !s.battery.plugged ? "warn" : ""}`}>
                <div style={{ width: `${Math.min(100, Math.max(0, s.battery.percent))}%` }} />
              </div>
            </div>
          )}

          <div className="meter">
            <div className="meter-top">
              <span className="row-inline">
                <HardDrive size={12} />
                Disk
              </span>
              <span className="mono">{(s.disk.free / GB).toFixed(0)} GB free</span>
            </div>
            <div className={`bar ${s.disk.free < 10 * GB ? "warn" : ""}`}>
              <div style={{ width: `${Math.min(100, Math.max(0, diskPct))}%` }} />
            </div>
          </div>
        </div>
      )}
    </section>
  );
}

function RoutingCard({ messages, status }: { messages: ChatMessage[]; status: Vega["status"] }) {
  const { local, cloud } = useMemo(() => {
    const start = new Date();
    start.setHours(0, 0, 0, 0);
    const today = messages.filter((m) => m.role === "assistant" && m.ts * 1000 >= start.getTime());
    return {
      local: today.filter((m) => m.route !== "cloud").length,
      cloud: today.filter((m) => m.route === "cloud").length,
    };
  }, [messages]);

  const total = local + cloud;
  const localPct = total > 0 ? Math.round((local / total) * 100) : 100;

  return (
    <section className="card routing-card" aria-label="Routing today">
      <div className="card-head">
        <h2 className="row-title">
          <ShieldCheck size={15} className="blue-text" />
          Routing today
        </h2>
        <span className="label">{total} replies</span>
      </div>

      {total === 0 ? (
        <p className="empty">No replies yet today. Local model runs free &amp; private by default.</p>
      ) : (
        <>
          <div className="privacy-callout">
            <Zap size={13} className="blue-text" />
            <span>
              <strong>{localPct}% private &amp; free</strong> on {status?.local_model ?? "local model"}
            </span>
          </div>
          <div className="split">
            {local > 0 && <div style={{ flex: local, background: "var(--blue)" }} title={`Local: ${local}`} />}
            {cloud > 0 && <div style={{ flex: cloud, background: "var(--ember)" }} title={`Cloud: ${cloud}`} />}
          </div>
          <div className="routing-legend">
            <span className="row">
              <span className="dot" />
              Local · {local}
            </span>
            <span className="row">
              <span className="dot ember" />
              Cloud · {cloud}
            </span>
          </div>
        </>
      )}
    </section>
  );
}

export function Home({
  vega,
  onOpenVoiceHud,
  onOpenPalette,
}: {
  vega: Vega;
  onOpenVoiceHud: () => void;
  onOpenPalette: () => void;
}) {
  const { toast } = useToast();
  const [clock, setClock] = useState(() => new Date());

  useEffect(() => {
    const t = window.setInterval(() => setClock(new Date()), 15000);
    return () => window.clearInterval(t);
  }, []);

  // Re-fetch notes widget when a note tool finishes
  const noteRefreshKey = useMemo(() => {
    let count = 0;
    for (const m of vega.messages) {
      for (const t of m.tools) {
        if ((t.name === "add_note" || t.name === "complete_note") && t.result !== undefined) {
          count++;
        }
      }
    }
    return count;
  }, [vega.messages]);

  const name = vega.status?.user_name;
  const nowStr = clock.toLocaleString(undefined, {
    weekday: "short",
    day: "numeric",
    month: "short",
    hour: "2-digit",
    minute: "2-digit",
  });

  return (
    <div className="home-layout">
      <header className="page-head">
        <div>
          <p className="label" style={{ margin: "0 0 6px" }}>
            {nowStr}
          </p>
          <h1>
            {greeting()}
            {name && name !== "sir" ? `, ${name}` : ""}.
          </h1>
        </div>
        <div className="chips">
          <span className="chip">
            <span className={`dot ${vega.connected ? "" : "off"}`} />
            {vega.connected ? "All systems nominal" : "Core offline"}
          </span>
          {vega.voice && (
            <button
              type="button"
              className={`chip toggle ${vega.voice.wake ? "on" : ""}`}
              aria-pressed={vega.voice.wake}
              onClick={() => {
                const next = !vega.voice!.wake;
                vega.setWake(next);
                toast(`“Hey ${vega.voice!.wake_word}” ${next ? "enabled" : "disabled"}`, "info");
              }}
              title={vega.voice.wake ? "VEGA is listening for its name" : "Turn on to wake VEGA by voice"}
            >
              <Mic size={14} />“Hey {vega.voice.wake_word.replace(/^./, (c) => c.toUpperCase())}”{" "}
              {vega.voice.wake ? "on" : "off"}
            </button>
          )}
          <button type="button" className="chip toggle kbd-chip" onClick={onOpenPalette} title="Open Command Palette">
            <Command size={13} />
            <span>Commands</span>
            <kbd>⌘K</kbd>
          </button>
        </div>
      </header>

      <div className="cockpit-grid">
        <Conversation vega={vega} onOpenVoiceHud={onOpenVoiceHud} />
        <aside className="side-col" aria-label="Telemetry and tools">
          <Activity vega={vega} />
          <SystemCard />
          <NotesWidget refreshKey={noteRefreshKey} />
          <RoutingCard messages={vega.messages} status={vega.status} />
        </aside>
      </div>
    </div>
  );
}
