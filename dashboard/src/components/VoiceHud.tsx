import { useEffect } from "react";
import { Mic, Radio, Square, X } from "lucide-react";
import { LivingOrb } from "./Orb";
import type { Vega } from "../vega";

const PIPELINE = [
  { id: "listening", label: "Listening" },
  { id: "transcribing", label: "Transcribing" },
  { id: "thinking", label: "Thinking" },
  { id: "speaking", label: "Speaking" },
] as const;

export function VoiceHud({ open, onClose, vega }: { open: boolean; onClose: () => void; vega: Vega }) {
  useEffect(() => {
    if (!open) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") onClose();
      else if (e.code === "Space" && !e.altKey && !e.metaKey && !e.ctrlKey) {
        e.preventDefault();
        if (vega.orb === "speaking") vega.stopSpeaking();
        else if (vega.connected && vega.voice) vega.listen();
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [open, onClose, vega]);

  if (!open) return null;

  const vs = vega.voice?.state;
  const activeStage =
    vs === "listening"
      ? "listening"
      : vs === "transcribing"
        ? "transcribing"
        : vs === "speaking"
          ? "speaking"
          : vega.orb === "thinking" || vega.orb === "deep"
            ? "thinking"
            : null;

  const lastUser = [...vega.messages].reverse().find((m) => m.role === "user");
  const lastAssistant = [...vega.messages].reverse().find((m) => m.role === "assistant");
  const isSpeaking = vega.orb === "speaking";
  const isHearing = vs === "listening" || vs === "transcribing";

  const headline =
    vs === "listening"
      ? "Listening to you…"
      : vs === "transcribing"
        ? "Transcribing speech…"
        : vega.orb === "deep"
          ? "Cloud brain is reasoning…"
          : vega.orb === "thinking"
            ? "Local brain is working…"
            : isSpeaking
              ? "Speaking — talk over me to interrupt"
              : !vega.connected
                ? "VEGA Core is offline"
                : vega.voice?.wake
                  ? `Say “Hey ${vega.voice.wake_word.replace(/^./, (c) => c.toUpperCase())}” or tap to speak`
                  : "Tap the mic to speak a command";

  return (
    <div
      className={`voice-hud state-${vega.orb}`}
      role="dialog"
      aria-modal="true"
      aria-label="VEGA Voice Focus HUD"
      onClick={onClose}
    >
      <div className="voice-hud-inner" onClick={(e) => e.stopPropagation()}>
        <div className="voice-hud-top">
          <div className="voice-hud-tag">
            <span className={`dot ${vega.orb === "deep" ? "ember" : vega.connected ? "" : "off"}`} />
            <span>VOICE FOCUS HUD</span>
            {vega.voice && <span className="muted-sep">· {vega.voice.stt} / {vega.voice.tts}</span>}
          </div>
          <button type="button" className="icon-btn subtle" onClick={onClose} aria-label="Close Voice HUD">
            <X size={18} />
          </button>
        </div>

        <div className="voice-hud-stage">
          <LivingOrb state={vega.orb} size={220} />

          <div className="voice-pipeline" aria-label="Voice processing pipeline">
            {PIPELINE.map((step) => (
              <span key={step.id} className={`pipe-step ${activeStage === step.id ? "active" : ""}`}>
                <span className="pipe-dot" />
                {step.label}
              </span>
            ))}
          </div>

          <h2 className="voice-hud-headline">{headline}</h2>

          <div className="voice-transcript">
            {lastUser && (
              <div className="voice-line user">
                <span className="label">You</span>
                <p>{lastUser.text}</p>
              </div>
            )}
            {lastAssistant && (
              <div className="voice-line assistant">
                <span className={`label ${lastAssistant.route === "cloud" ? "ember-text" : "blue-text"}`}>
                  VEGA · {lastAssistant.route ?? "local"}
                </span>
                <p>
                  {lastAssistant.text}
                  {lastAssistant.streaming && <span className="caret" aria-hidden="true" />}
                </p>
              </div>
            )}
          </div>
        </div>

        <div className="voice-hud-controls">
          <button
            type="button"
            className={`voice-pill-btn ${isHearing ? "hot" : "primary"}`}
            onClick={vega.listen}
            disabled={!vega.connected || !vega.voice}
          >
            <Mic size={18} />
            {isHearing ? "Listening…" : "Push to Talk"}
          </button>

          {isSpeaking && (
            <button type="button" className="voice-pill-btn danger" onClick={vega.stopSpeaking}>
              <Square size={15} />
              Interrupt
            </button>
          )}

          {vega.voice && (
            <button
              type="button"
              className={`voice-pill-btn ${vega.voice.wake ? "active" : ""}`}
              onClick={() => vega.setWake(!vega.voice!.wake)}
            >
              <Radio size={16} />
              “Hey {vega.voice.wake_word.replace(/^./, (c) => c.toUpperCase())}” {vega.voice.wake ? "On" : "Off"}
            </button>
          )}
        </div>
        <p className="voice-hud-hint">
          Press <kbd>Space</kbd> to talk / interrupt · <kbd>Esc</kbd> to return · <kbd>⌥ Space</kbd> toggles HUD
        </p>
      </div>
    </div>
  );
}
