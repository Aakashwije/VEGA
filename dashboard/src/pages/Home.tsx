import { useEffect, useMemo, useRef, useState } from "react";
import { Icon, Orb } from "../components/ui";
import { usePoll, type ChatMessage, type Vega } from "../vega";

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

const ORB_COPY = {
  idle: ["Ready when you are", "Type below, or start with /think for deep thinking."],
  thinking: ["Working on it", "The local brain is on this one."],
  deep: ["Thinking deeply", "Escalated to the cloud brain."],
  offline: ["Core offline", "Start VEGA Core: python -m vega"],
  listening: ["Listening…", "Go ahead, I'm all ears."],
  speaking: ["Speaking", "Talk over me any time to interrupt."],
} as const;

function Message({ m }: { m: ChatMessage }) {
  if (m.role === "user")
    return (
      <div className="msg-user">
        {m.source === "voice" && <span className="via-voice" title="Spoken"><Icon.mic size={13} /></span>}
        {m.text}
      </div>
    );
  return (
    <div className="msg-vega">
      {m.route && (
        <div className={`route ${m.route}`}>
          <span className={`dot ${m.route === "cloud" ? "ember" : ""}`} />
          {m.route}{m.reason && m.streaming ? ` · ${m.reason}` : ""}
        </div>
      )}
      {m.tools.length > 0 && (
        <div className="tools">
          {m.tools.map((t, i) => (
            <span key={i} className="tool" title={t.result}>{t.name} {t.result === undefined ? "…" : "✓"}</span>
          ))}
        </div>
      )}
      {(m.text || m.streaming) && (
        <p>{m.text}{m.streaming && <span className="caret" aria-hidden="true" />}</p>
      )}
      {m.errors.map((e, i) => <div key={i} className="err">{e}</div>)}
    </div>
  );
}

function Conversation({ vega }: { vega: Vega }) {
  const [draft, setDraft] = useState("");
  const end = useRef<HTMLDivElement>(null);
  const busy = vega.orb === "thinking" || vega.orb === "deep";
  const [title, sub] = ORB_COPY[vega.orb];
  const voiceState = vega.voice?.state;
  const hearing = voiceState === "listening" || voiceState === "transcribing";

  useEffect(() => { end.current?.scrollIntoView({ block: "end" }); }, [vega.messages]);

  return (
    <section className="card convo" aria-label="Conversation">
      <div className="convo-head">
        <Orb state={vega.orb} />
        <div style={{ flex: 1 }}><strong>{title}</strong><span>{sub}</span></div>
        {vega.orb === "speaking" && <button className="btn" onClick={vega.stopSpeaking}>Stop</button>}
      </div>
      <div className="stream" aria-live="polite">
        {vega.messages.length === 0 && <p className="empty">No conversation yet. Try “What's my battery at?” or “Open Spotify”.</p>}
        {vega.messages.map((m) => <Message key={m.id} m={m} />)}
        <div ref={end} />
      </div>
      <form className="composer" onSubmit={(e) => { e.preventDefault(); vega.send(draft); setDraft(""); }}>
        <label htmlFor="ask" className="sr-only">Ask VEGA</label>
        <input id="ask" value={draft} onChange={(e) => setDraft(e.target.value)} autoComplete="off"
          placeholder={vega.connected ? "Ask anything, or start with /think" : "Waiting for VEGA Core…"} disabled={!vega.connected} />
        <button type="button" className={`icon-btn ${hearing ? "hot" : ""}`} onClick={vega.listen}
          aria-label={hearing ? "Listening" : "Speak to VEGA"} disabled={!vega.connected || !vega.voice}
          title={!vega.connected ? "VEGA Core is offline" : !vega.voice ? "Voice isn't available: restart VEGA Core" : "Speak (push to talk)"}>
          <Icon.mic />
        </button>
        <button type="submit" className="icon-btn primary" aria-label="Send" disabled={!vega.connected || busy || !draft.trim()}>
          <Icon.send />
        </button>
      </form>
    </section>
  );
}

function Activity({ vega }: { vega: Vega }) {
  const live = vega.messages.findLast((m) => m.role === "assistant" && m.streaming);
  return (
    <section className="card" aria-label="Live activity">
      <div className="card-head"><h2>Live activity</h2>{live && <span className="label">{live.route ?? "…"}</span>}</div>
      {vega.connected && !vega.voice && <p className="empty">Voice is off because this VEGA Core is out of date. Restart it (Ctrl+C, then <code className="mono">python -m vega</code>) to enable the mic.</p>}
      {vega.voice?.state === "error" && <div className="err">Voice error: {vega.voice.error}. Check microphone permission for your terminal in System Settings → Privacy &amp; Security → Microphone.</div>}
      {vega.approvals.map((a) => (
        <div key={a.id} className="approval">
          <div><strong>Allow {a.tool.replace("_", " ")}?</strong><code>{a.detail}</code></div>
          <div className="row">
            <button className="btn" onClick={() => vega.answer(a.id, false)}>Deny</button>
            <button className="btn primary" onClick={() => vega.answer(a.id, true)}>Allow</button>
          </div>
        </div>
      ))}
      {live && live.tools.length > 0 ? (
        <ol className="steps inset">
          {live.tools.map((t, i) => (
            <li key={i}>{t.result === undefined ? <span className="spinner" /> : <Icon.check />}{t.name.replaceAll("_", " ")}</li>
          ))}
        </ol>
      ) : (
        !vega.approvals.length && <p className="empty">{live ? "Thinking…" : "Nothing running. Ask me to do something."}</p>
      )}
    </section>
  );
}

function Meter({ label, value, pct, warn }: { label: string; value: string; pct: number; warn?: boolean }) {
  return (
    <div className="meter">
      <div className="meter-top"><span>{label}</span><span className="mono">{value}</span></div>
      <div className={`bar ${warn ? "warn" : ""}`}><div style={{ width: `${Math.min(100, Math.max(0, pct))}%` }} /></div>
    </div>
  );
}

function SystemCard() {
  const s = usePoll<SystemInfo>("/api/system", 5000);
  return (
    <section className="card" aria-label="This Mac">
      <h2>This Mac</h2>
      {!s ? <p className="empty">No data yet.</p> : (
        <div className="meters">
          <Meter label="CPU" value={`${Math.round(s.cpu)}%`} pct={s.cpu} warn={s.cpu > 85} />
          <Meter label="Memory" value={`${(s.memory.used / GB).toFixed(1)} / ${Math.round(s.memory.total / GB)} GB`}
            pct={(100 * s.memory.used) / s.memory.total} warn={s.memory.used / s.memory.total > 0.85} />
          {s.battery && <Meter label="Battery" value={`${Math.round(s.battery.percent)}%${s.battery.plugged ? " ⚡" : ""}`}
            pct={s.battery.percent} warn={s.battery.percent < 20 && !s.battery.plugged} />}
          <Meter label="Disk" value={`${(s.disk.free / GB).toFixed(1)} GB free`}
            pct={100 - (100 * s.disk.free) / s.disk.total} warn={s.disk.free < 10 * GB} />
        </div>
      )}
    </section>
  );
}

function RoutingCard({ messages }: { messages: ChatMessage[] }) {
  const { local, cloud } = useMemo(() => {
    const start = new Date(); start.setHours(0, 0, 0, 0);
    const today = messages.filter((m) => m.role === "assistant" && m.ts * 1000 >= start.getTime());
    return { local: today.filter((m) => m.route !== "cloud").length, cloud: today.filter((m) => m.route === "cloud").length };
  }, [messages]);
  return (
    <section className="card" aria-label="Routing today">
      <div className="card-head"><h2>Routing today</h2><span className="label">{local + cloud} replies</span></div>
      {local + cloud === 0 ? <p className="empty">No replies yet today.</p> : (
        <>
          <div className="split">
            {local > 0 && <div style={{ flex: local, background: "var(--blue)" }} />}
            {cloud > 0 && <div style={{ flex: cloud, background: "var(--ember)" }} />}
          </div>
          <div className="chips" style={{ gap: 20, fontSize: 13, color: "var(--text-2)" }}>
            <span className="row"><span className="dot" />Local {local}</span>
            <span className="row"><span className="dot ember" />Cloud {cloud}</span>
          </div>
        </>
      )}
    </section>
  );
}

export function Home({ vega }: { vega: Vega }) {
  const name = vega.status?.user_name;
  const now = new Date().toLocaleString(undefined, { weekday: "short", day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" });
  return (
    <>
      <header className="page-head">
        <div>
          <p className="label" style={{ margin: "0 0 6px" }}>{now}</p>
          <h1>{greeting()}{name && name !== "sir" ? `, ${name}` : ""}.</h1>
        </div>
        <div className="chips">
          <span className="chip"><span className={`dot ${vega.connected ? "" : "off"}`} />{vega.connected ? "All systems nominal" : "Core offline"}</span>
          {vega.voice && (
            <button type="button" className={`chip toggle ${vega.voice.wake ? "on" : ""}`} aria-pressed={vega.voice.wake}
              onClick={() => vega.setWake(!vega.voice!.wake)}
              title={vega.voice.wake ? "VEGA is listening for its name" : "Turn on to wake VEGA by voice"}>
              <Icon.mic size={14} />“Hey {vega.voice.wake_word.replace(/^./, (c) => c.toUpperCase())}” {vega.voice.wake ? "on" : "off"}
            </button>
          )}
        </div>
      </header>
      <div className="columns">
        <Conversation vega={vega} />
        <div className="side">
          <Activity vega={vega} />
          <SystemCard />
          <RoutingCard messages={vega.messages} />
        </div>
      </div>
    </>
  );
}
