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
  ListTodo,
  Mic,
  Radio,
  RotateCw,
  ShieldCheck,
  Sparkles,
  Square,
  Thermometer,
  Trash2,
  Volume2,
  Wand2,
  Zap,
} from "lucide-react";
import { ApprovalCard } from "../components/ApprovalCard";
import { BriefingCard } from "../components/BriefingCard";
import { Markdown } from "../components/Markdown";
import { NotesWidget } from "../components/NotesWidget";
import { LivingOrb, Soundwave, VegaAvatar } from "../components/Orb";
import { useToast } from "../components/Overlays";
import { DonutRing, Sparkline } from "../components/Sparkline";
import { ToolTraceList } from "../components/ToolTrace";
import { api, hostLabel, type ChatMessage, type RouteMode, type SystemInfo, type Vega } from "../vega";

const GB = 2 ** 30;

function greeting() {
  const h = new Date().getHours();
  return h < 5 ? "Working late" : h < 12 ? "Good morning" : h < 18 ? "Good afternoon" : "Good evening";
}

function formatTime(ts: number) {
  return new Date(ts * 1000).toLocaleTimeString(undefined, { hour: "2-digit", minute: "2-digit" });
}

const ORB_COPY = {
  idle: ["Ready when you are", "Click the orb for Voice Focus HUD, or press ⌘K for commands."],
  thinking: ["Working on it", "Local brain is processing your request privately."],
  deep: ["Thinking deeply", "Escalated to the cloud brain for complex reasoning."],
  offline: ["Core offline", "Start VEGA Core: cd core && ../.venv/bin/python -m vega"],
  listening: ["Listening…", "Speak naturally — I'll transcribe locally."],
  speaking: ["Speaking", "Talk over me anytime to interrupt."],
} as const;

const STARTER_PROMPTS = [
  { label: "Check vitals", prompt: "What's my CPU, memory, and battery status right now?", tag: "Local tool" },
  { label: "Review open notes", prompt: "List my open notes and to-dos.", tag: "Memory" },
  { label: "Launch Spotify", prompt: "Open Spotify", tag: "Device control" },
  { label: "Deep architecture", prompt: "/think Design a clean event-driven architecture for a local-first AI assistant", tag: "Cloud /think" },
];

const SLASH_COMMANDS = [
  { cmd: "/think ", title: "/think", desc: "Force Cloud brain for deep reasoning & coding", tone: "ember" as const },
  { cmd: "/local ", title: "/local", desc: "Keep request 100% private on local Qwen", tone: "blue" as const },
  { cmd: "/voice", title: "/voice", desc: "Open the full-screen Voice Focus HUD", tone: "cyan" as const },
  { cmd: "/clear", title: "/clear", desc: "Clear conversation history", tone: "neutral" as const },
];

function ThinkingIndicator({ route, startedAt }: { route?: "local" | "cloud"; startedAt: number }) {
  const [elapsed, setElapsed] = useState(0);
  useEffect(() => {
    const t = window.setInterval(() => setElapsed((Date.now() - startedAt) / 1000), 100);
    return () => window.clearInterval(t);
  }, [startedAt]);

  return (
    <div className={`thinking-pill ${route === "cloud" ? "cloud" : "local"}`}>
      <Soundwave active tone={route === "cloud" ? "ember" : "blue"} />
      <span>{route === "cloud" ? "Reasoning on cloud brain…" : "Thinking locally…"}</span>
      <span className="mono muted-text">{elapsed.toFixed(1)}s</span>
    </div>
  );
}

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
      <div className="msg-vega-shell">
        <VegaAvatar route={m.route} streaming={m.streaming} />
        <div className="msg-vega">
          <div className="msg-vega-meta">
            <span className="msg-author">VEGA</span>
            {m.route && (
              <span className={`route-tag ${m.route}`}>
                <span className={`dot ${m.route === "cloud" ? "ember" : ""}`} />
                {m.route}
                {m.model ? ` · ${m.model}` : ""}
              </span>
            )}
            {m.reason && m.streaming && <span className="route-reason">· {m.reason}</span>}
            <span className="msg-ts mono">{formatTime(m.ts)}</span>
          </div>

          <ToolTraceList tools={m.tools} />

          {m.streaming && !m.text && m.tools.length === 0 ? (
            <ThinkingIndicator route={m.route} startedAt={m.ts * 1000} />
          ) : (
            (m.text || m.streaming) && <Markdown text={m.text} streaming={m.streaming} />
          )}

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
    </div>
  );
}

function Conversation({
  vega,
  onOpenVoiceHud,
  onRequestClear,
}: {
  vega: Vega;
  onOpenVoiceHud: () => void;
  onRequestClear: () => void;
}) {
  const { draft, setDraft } = vega;
  const [pinned, setPinned] = useState(true);
  const [slashIndex, setSlashIndex] = useState(0);
  const streamRef = useRef<HTMLDivElement>(null);
  const textareaRef = useRef<HTMLTextAreaElement>(null);

  const busy = vega.orb === "thinking" || vega.orb === "deep";
  const [title, sub] = ORB_COPY[vega.orb];
  const voiceState = vega.voice?.state;
  const hearing = voiceState === "listening" || voiceState === "transcribing";
  const waveActive = busy || hearing || vega.orb === "speaking";

  // Slash autocomplete detection
  const slashMatches = useMemo(() => {
    if (!draft.startsWith("/") || draft.includes(" ")) return [];
    const q = draft.toLowerCase();
    return SLASH_COMMANDS.filter((c) => c.title.startsWith(q));
  }, [draft]);

  useEffect(() => {
    if (!vega.focusSeq) return;
    const t = window.setTimeout(() => {
      const el = textareaRef.current;
      if (el) {
        el.focus();
        el.setSelectionRange(el.value.length, el.value.length);
      }
    }, 20);
    return () => window.clearTimeout(t);
  }, [vega.focusSeq]);

  useEffect(() => {
    const el = textareaRef.current;
    if (!el) return;
    el.style.height = "0px";
    el.style.height = `${Math.min(144, Math.max(38, el.scrollHeight))}px`;
  }, [draft]);

  useEffect(() => {
    if (!pinned) return;
    const el = streamRef.current;
    if (el) el.scrollTop = el.scrollHeight;
  }, [vega.messages, vega.approvals, pinned]);

  const handleScroll = () => {
    const el = streamRef.current;
    if (!el) return;
    setPinned(el.scrollHeight - el.scrollTop - el.clientHeight < 72);
  };

  const jumpToBottom = () => {
    const el = streamRef.current;
    if (!el) return;
    el.scrollTo({ top: el.scrollHeight, behavior: "smooth" });
    setPinned(true);
  };

  const applySlash = (item: (typeof SLASH_COMMANDS)[number]) => {
    if (item.cmd === "/voice") {
      setDraft("");
      onOpenVoiceHud();
      return;
    }
    if (item.cmd === "/clear") {
      setDraft("");
      onRequestClear();
      return;
    }
    setDraft(item.cmd);
    textareaRef.current?.focus();
  };

  const submit = () => {
    const trimmed = draft.trim();
    if (!trimmed) return;
    if (trimmed === "/voice") {
      setDraft("");
      onOpenVoiceHud();
      return;
    }
    if (trimmed === "/clear") {
      setDraft("");
      onRequestClear();
      return;
    }
    if (!vega.connected || busy) return;
    vega.send(trimmed);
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
          <div className="convo-title-row">
            <strong>{title}</strong>
            <Soundwave
              active={waveActive}
              tone={vega.orb === "deep" ? "ember" : vega.orb === "listening" ? "cyan" : "blue"}
            />
          </div>
          <span>{sub}</span>
        </div>
        <div className="convo-head-actions">
          {vega.messages.length > 0 && (
            <button
              type="button"
              className="icon-btn subtle sm"
              onClick={onRequestClear}
              title="Clear conversation"
              aria-label="Clear conversation"
            >
              <Trash2 size={14} />
            </button>
          )}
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
          <div className="stream-inner">
            {vega.messages.length === 0 ? (
              <div className="empty-stage">
                <LivingOrb state={vega.orb} size={108} interactive onClick={onOpenVoiceHud} />
                <h3>What can I help with?</h3>
                <p>Local-first on your own computer. Escalates to the cloud only when you need deep thinking.</p>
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
                      <div className="starter-top">
                        <strong>{s.label}</strong>
                        <span className="pill neutral">{s.tag}</span>
                      </div>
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
        </div>

        {!pinned && vega.messages.length > 0 && (
          <button type="button" className="jump-pill" onClick={jumpToBottom}>
            <ArrowDown size={13} /> Jump to latest
          </button>
        )}
      </div>

      <div className="composer-wrap">
        {slashMatches.length > 0 && (
          <div className="slash-menu" role="listbox" aria-label="Slash commands">
            {slashMatches.map((item, idx) => (
              <button
                key={item.title}
                type="button"
                role="option"
                aria-selected={idx === slashIndex}
                className={`slash-item ${idx === slashIndex ? "active" : ""}`}
                onMouseEnter={() => setSlashIndex(idx)}
                onClick={() => applySlash(item)}
              >
                <span className={`mono slash-cmd tone-${item.tone}`}>{item.title}</span>
                <span className="slash-desc">{item.desc}</span>
              </button>
            ))}
          </div>
        )}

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
              onChange={(e) => {
                setDraft(e.target.value);
                setSlashIndex(0);
              }}
              onKeyDown={(e) => {
                if (slashMatches.length > 0) {
                  if (e.key === "ArrowDown") {
                    e.preventDefault();
                    setSlashIndex((i) => (i + 1) % slashMatches.length);
                    return;
                  }
                  if (e.key === "ArrowUp") {
                    e.preventDefault();
                    setSlashIndex((i) => (i - 1 + slashMatches.length) % slashMatches.length);
                    return;
                  }
                  if (e.key === "Tab" || (e.key === "Enter" && !e.shiftKey)) {
                    e.preventDefault();
                    applySlash(slashMatches[slashIndex]);
                    return;
                  }
                  if (e.key === "Escape") {
                    e.preventDefault();
                    setDraft("");
                    return;
                  }
                }
                if (e.key === "Enter" && !e.shiftKey) {
                  e.preventDefault();
                  submit();
                }
              }}
              placeholder={
                !vega.connected
                  ? "Waiting for VEGA Core…"
                  : vega.routeMode === "cloud"
                    ? "Ask the cloud brain anything… (type / for commands)"
                    : vega.routeMode === "local"
                      ? "Ask local Qwen privately… (type / for commands)"
                      : "Ask VEGA anything… (type / for commands, ⌘K for palette)"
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
      </div>
    </section>
  );
}

function Activity({ vega, onOpenVoiceHud }: { vega: Vega; onOpenVoiceHud: () => void }) {
  const live = vega.messages.findLast((m) => m.role === "assistant" && m.streaming);
  const busy = vega.orb === "thinking" || vega.orb === "deep";

  const quickActions = [
    { label: "Vitals", icon: Cpu, run: () => vega.send("Check my CPU, memory, disk, and battery status.", "local") },
    { label: "Notes", icon: ListTodo, run: () => vega.send("List my open notes.", "local") },
    { label: "Vol 50%", icon: Volume2, run: () => vega.send("Set the volume to 50%", "local") },
    { label: "Voice", icon: Radio, run: onOpenVoiceHud },
  ];

  return (
    <section className="card activity-card" aria-label="Live activity">
      <div className="card-head">
        <h2 className="row-title">
          <ActivityIcon size={15} className="blue-text" />
          Command deck
        </h2>
        <span className={`pill ${live?.route === "cloud" ? "" : live ? "blue" : "neutral"}`}>
          {live ? live.route ?? "routing" : vega.connected ? "standby" : "offline"}
        </span>
      </div>

      {vega.voice?.state === "error" && (
        <div className="err-box">
          Voice error: {vega.voice.error}. Grant Microphone access in System Settings → Privacy &amp; Security.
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
        <div className="quick-dock" aria-label="Quick actions">
          {quickActions.map((qa) => {
            const IconComp = qa.icon;
            return (
              <button
                key={qa.label}
                type="button"
                className="quick-btn"
                disabled={qa.label !== "Voice" && (!vega.connected || busy)}
                onClick={qa.run}
              >
                <IconComp size={14} />
                <span>{qa.label}</span>
              </button>
            );
          })}
        </div>
      )}
    </section>
  );
}

export function SystemCard() {
  const [s, setS] = useState<SystemInfo | null>(null);
  const [cpuHist, setCpuHist] = useState<number[]>([]);
  const [memHist, setMemHist] = useState<number[]>([]);
  const [gpuHist, setGpuHist] = useState<number[]>([]);

  useEffect(() => {
    let alive = true;
    const load = () => {
      api<SystemInfo>("/api/system")
        .then((next) => {
          if (!alive) return;
          setS(next);
          setCpuHist((prev) => [...prev.slice(-39), next.cpu]);
          const memVal = (100 * next.memory.used) / next.memory.total;
          setMemHist((prev) => [...prev.slice(-39), memVal]);
          if (next.gpu != null) setGpuHist((prev) => [...prev.slice(-39), next.gpu!]);
        })
        .catch(() => {});
    };
    load();
    const t = window.setInterval(load, 4000);
    return () => {
      alive = false;
      window.clearInterval(t);
    };
  }, []);

  const memPct = s ? (100 * s.memory.used) / s.memory.total : 0;
  const diskPct = s ? 100 - (100 * s.disk.free) / s.disk.total : 0;
  const battCells = s?.battery ? Math.round(s.battery.percent / 10) : 0;

  const title = hostLabel(s?.host);
  const temps = Object.entries(s?.temps ?? {}).filter(([, v]) => typeof v === "number") as [string, number][];

  return (
    <section className="card sys-card" aria-label={title}>
      <div className="card-head">
        <h2 className="row-title">
          <Cpu size={15} className="blue-text" />
          {title}
          {s?.power_mode && <span className="power-chip mono">{s.power_mode.replace(/_/g, " ")}</span>}
        </h2>
        <span className="live-dot-label mono">
          <i /> LIVE
        </span>
      </div>

      {!s ? (
        <div className="skeleton-lines">
          <div className="skel" />
          <div className="skel short" />
        </div>
      ) : (
        <div className="telemetry-grid">
          <div className="telemetry-box">
            <div className="tel-head">
              <span className="label">CPU</span>
              <strong className={`tel-big mono ${s.cpu > 85 ? "ember-text" : ""}`}>
                {Math.round(s.cpu)}
                <small>%</small>
              </strong>
            </div>
            <Sparkline data={cpuHist} warn={s.cpu > 85} />
          </div>

          <div className="telemetry-box">
            <div className="tel-head">
              <span className="label">RAM</span>
              <strong className={`tel-big mono ${memPct > 85 ? "ember-text" : ""}`}>
                {(s.memory.used / GB).toFixed(1)}
                <small>/{Math.round(s.memory.total / GB)}G</small>
              </strong>
            </div>
            <Sparkline data={memHist} warn={memPct > 85} />
          </div>

          {s.gpu != null && (
            <div className="telemetry-box">
              <div className="tel-head">
                <span className="label">GPU</span>
                <strong className={`tel-big mono ${s.gpu > 90 ? "ember-text" : ""}`}>
                  {Math.round(s.gpu)}
                  <small>%</small>
                </strong>
              </div>
              <Sparkline data={gpuHist} warn={s.gpu > 90} />
            </div>
          )}

          {temps.length > 0 && (
            <div className="meter meter-wide">
              <div className="meter-top">
                <span className="row-inline">
                  <Thermometer size={12} />
                  Temperature
                </span>
                <span className="mono temp-readings">
                  {temps.map(([k, v]) => (
                    <span key={k} className={v >= 80 ? "ember-text" : ""}>
                      {k.toUpperCase()} {Math.round(v)}°C
                    </span>
                  ))}
                </span>
              </div>
              <div className={`bar ${Math.max(...temps.map(([, v]) => v)) >= 80 ? "warn" : ""}`}>
                <div style={{ width: `${Math.min(100, Math.max(...temps.map(([, v]) => v)))}%` }} />
              </div>
            </div>
          )}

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
              <div className="seg-battery" aria-hidden="true">
                {Array.from({ length: 10 }, (_, idx) => (
                  <span
                    key={idx}
                    className={`${idx < battCells ? "filled" : ""} ${s.battery!.percent < 20 && !s.battery!.plugged ? "warn" : ""}`}
                  />
                ))}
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

      <div className="routing-body">
        <DonutRing localPct={localPct} size={58} />
        <div className="routing-stats">
          <div className="routing-headline">
            <Zap size={12} className="blue-text" />
            <span>
              <strong>{localPct}%</strong> private &amp; free
            </span>
          </div>
          <div className="routing-model mono">{status?.local_model ?? "local model"}</div>
          <div className="routing-legend">
            <span className="row">
              <span className="dot" />
              Local {local}
            </span>
            <span className="row">
              <span className="dot ember" />
              Cloud {cloud}
            </span>
          </div>
        </div>
      </div>
    </section>
  );
}

export function Home({
  vega,
  onOpenVoiceHud,
  onOpenPalette,
  onRequestClear,
}: {
  vega: Vega;
  onOpenVoiceHud: () => void;
  onOpenPalette: () => void;
  onRequestClear: () => void;
}) {
  const { toast } = useToast();
  const [clock, setClock] = useState(() => new Date());

  useEffect(() => {
    const t = window.setInterval(() => setClock(new Date()), 15000);
    return () => window.clearInterval(t);
  }, []);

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
          <span className="chip status-chip">
            <span className={`dot ${vega.connected ? "pulse-dot" : "off"}`} />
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
        <Conversation
          vega={vega}
          onOpenVoiceHud={onOpenVoiceHud}
          onRequestClear={onRequestClear}
        />
        <aside className="side-col" aria-label="Telemetry and tools">
          <Activity vega={vega} onOpenVoiceHud={onOpenVoiceHud} />
          <BriefingCard />
          <SystemCard />
          <NotesWidget refreshKey={noteRefreshKey} />
          <RoutingCard messages={vega.messages} status={vega.status} />
        </aside>
      </div>
    </div>
  );
}
