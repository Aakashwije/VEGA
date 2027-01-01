// Full-screen, touch-first view for a dedicated screen (a Jetson's touchscreen, a wall tablet).
// Open with ?kiosk=1 or #/kiosk. Tap the orb to talk; everything else is one tap away.
import { useEffect, useState } from "react";
import {
  CloudSun,
  LayoutGrid,
  Mic,
  Pause,
  Radio,
  Square,
  Sun,
  Volume1,
  Volume2,
} from "lucide-react";
import { ApprovalCard } from "../components/ApprovalCard";
import { LivingOrb } from "../components/Orb";
import { api, hostLabel, usePoll, type SystemInfo, type Vega } from "../vega";

function useClock() {
  const [now, setNow] = useState(() => new Date());
  useEffect(() => {
    const t = window.setInterval(() => setNow(new Date()), 10_000);
    return () => window.clearInterval(t);
  }, []);
  return now;
}

/** The orb fills a good part of the screen, whatever its size and orientation. */
function useOrbSize() {
  const pick = () => Math.round(Math.max(150, Math.min(320, Math.min(window.innerWidth, window.innerHeight) * 0.36)));
  const [size, setSize] = useState(pick);
  useEffect(() => {
    const on = () => setSize(pick());
    window.addEventListener("resize", on);
    return () => window.removeEventListener("resize", on);
  }, []);
  return size;
}

/** Keep a dedicated screen from going dark while VEGA is on it. */
function useWakeLock() {
  useEffect(() => {
    const nav = navigator as Navigator & { wakeLock?: { request: (t: "screen") => Promise<{ release: () => void }> } };
    if (!nav.wakeLock) return;
    let lock: { release: () => void } | null = null;
    const grab = () => {
      if (document.visibilityState === "visible") nav.wakeLock!.request("screen").then((l) => (lock = l)).catch(() => {});
    };
    grab();
    document.addEventListener("visibilitychange", grab);
    return () => {
      document.removeEventListener("visibilitychange", grab);
      lock?.release();
    };
  }, []);
}

export function Kiosk({ vega }: { vega: Vega }) {
  const now = useClock();
  const orbSize = useOrbSize();
  const sys = usePoll<SystemInfo>("/api/system", 5000);
  useWakeLock();

  const vs = vega.voice?.state;
  const hearing = vs === "listening" || vs === "transcribing";
  const speaking = vega.orb === "speaking";
  const busy = vega.orb === "thinking" || vega.orb === "deep";
  const wakeWord = (vega.voice?.wake_word ?? "vega").replace(/^./, (c) => c.toUpperCase());

  const headline = !vega.connected
    ? "VEGA Core is offline"
    : vs === "listening"
      ? "Listening…"
      : vs === "transcribing"
        ? "Got it…"
        : vega.orb === "deep"
          ? "Thinking it through…"
          : vega.orb === "thinking"
            ? "Working on it…"
            : speaking
              ? "Tap to interrupt"
              : vega.voice?.wake
                ? `Say “Hey ${wakeWord}”, or tap to talk`
                : "Tap to talk";

  const tapOrb = () => {
    if (speaking) vega.stopSpeaking();
    else if (vega.connected && vega.voice && !hearing) vega.listen();
  };

  const lastUser = vega.messages.findLast((m) => m.role === "user");
  const lastReply = vega.messages.findLast((m) => m.role === "assistant");

  const media = (body: object) =>
    api("/api/media/" + ("action" in body ? "spotify" : "audio"), { method: "POST", body: JSON.stringify(body) }).catch(
      () => {},
    );

  const leave = () => {
    location.href = location.pathname + "#/home";
  };

  const temps = Object.values(sys?.temps ?? {}).filter((v): v is number => typeof v === "number");
  const hottest = temps.length ? Math.max(...temps) : null;

  return (
    <div className={`kiosk state-${vega.orb}`} data-orb={vega.orb}>
      <div className="ambient-backdrop" aria-hidden="true" />

      <header className="kiosk-top">
        <div className="kiosk-clock">
          <strong className="mono">{now.toLocaleTimeString(undefined, { hour: "2-digit", minute: "2-digit" })}</strong>
          <span>{now.toLocaleDateString(undefined, { weekday: "long", day: "numeric", month: "long" })}</span>
        </div>
        <div className="kiosk-chips" aria-label="System status">
          <span className="kiosk-chip">
            <span className={`dot ${vega.connected ? "" : "off"}`} />
            {hostLabel(sys?.host)}
          </span>
          {sys && <span className="kiosk-chip mono">CPU {Math.round(sys.cpu)}%</span>}
          {sys?.gpu != null && <span className="kiosk-chip mono">GPU {Math.round(sys.gpu)}%</span>}
          {hottest != null && (
            <span className={`kiosk-chip mono ${hottest >= 80 ? "warn" : ""}`}>{Math.round(hottest)}°C</span>
          )}
        </div>
        <button type="button" className="kiosk-icon-btn" onClick={leave} aria-label="Open the full dashboard">
          <LayoutGrid size={22} />
        </button>
      </header>

      <main className="kiosk-stage">
        <button
          type="button"
          className={`kiosk-orb ${hearing ? "hot" : ""}`}
          onClick={tapOrb}
          disabled={!vega.connected || !vega.voice}
          aria-label={speaking ? "Stop speaking" : "Tap to talk"}
        >
          <LivingOrb state={vega.orb} size={orbSize} />
        </button>

        <h1 className="kiosk-headline" aria-live="polite">
          {headline}
        </h1>

        {vega.approvals.length > 0 ? (
          <div className="kiosk-approvals">
            {vega.approvals.map((a) => (
              <ApprovalCard key={a.id} approval={a} onAnswer={vega.answer} />
            ))}
          </div>
        ) : (
          <div className="kiosk-transcript">
            {lastUser && <p className="kiosk-you">“{lastUser.text}”</p>}
            {lastReply && (
              <p className="kiosk-reply">
                {lastReply.text}
                {lastReply.streaming && <span className="caret" aria-hidden="true" />}
              </p>
            )}
          </div>
        )}
      </main>

      <nav className="kiosk-dock" aria-label="Quick actions">
        {speaking ? (
          <button type="button" className="kiosk-action danger" onClick={vega.stopSpeaking}>
            <Square size={22} />
            <span>Stop</span>
          </button>
        ) : (
          <button
            type="button"
            className={`kiosk-action ${hearing ? "hot" : "primary"}`}
            onClick={vega.listen}
            disabled={!vega.connected || !vega.voice}
          >
            <Mic size={22} />
            <span>{hearing ? "Listening" : "Talk"}</span>
          </button>
        )}
        <button
          type="button"
          className="kiosk-action"
          disabled={busy || !vega.connected}
          onClick={() => vega.send("Brief me on my day.", "local")}
        >
          <Sun size={22} />
          <span>Briefing</span>
        </button>
        <button
          type="button"
          className="kiosk-action"
          disabled={busy || !vega.connected}
          onClick={() => vega.send("What's the weather like?", "local")}
        >
          <CloudSun size={22} />
          <span>Weather</span>
        </button>
        <button type="button" className="kiosk-action" onClick={() => media({ action: "toggle" })}>
          <Pause size={22} />
          <span>Music</span>
        </button>
        <button type="button" className="kiosk-action" onClick={() => media({ delta: -10 })} aria-label="Volume down">
          <Volume1 size={22} />
          <span>Vol −</span>
        </button>
        <button type="button" className="kiosk-action" onClick={() => media({ delta: 10 })} aria-label="Volume up">
          <Volume2 size={22} />
          <span>Vol +</span>
        </button>
        {vega.voice && (
          <button
            type="button"
            className={`kiosk-action ${vega.voice.wake ? "active" : ""}`}
            onClick={() => vega.setWake(!vega.voice!.wake)}
            aria-pressed={vega.voice.wake}
          >
            <Radio size={22} />
            <span>Hey {wakeWord}</span>
          </button>
        )}
      </nav>
    </div>
  );
}
