import { useState } from "react";
import {
  AppWindow,
  Bell,
  Brain,
  Camera,
  Check,
  ChevronDown,
  ChevronRight,
  Clipboard,
  Clock,
  Cpu,
  Globe,
  ListTodo,
  Lock,
  Moon,
  Music,
  Sparkles,
  Terminal,
  Timer,
  Volume2,
  VolumeX,
  Wrench,
} from "lucide-react";
import type { ToolStep } from "../vega";

export function ToolIcon({ name, size = 14, className }: { name: string; size?: number; className?: string }) {
  switch (name) {
    case "run_shell":
      return <Terminal size={size} className={className} />;
    case "system_status":
      return <Cpu size={size} className={className} />;
    case "get_datetime":
      return <Clock size={size} className={className} />;
    case "open_app":
    case "quit_app":
      return <AppWindow size={size} className={className} />;
    case "open_url":
      return <Globe size={size} className={className} />;
    case "set_volume":
    case "adjust_volume":
      return <Volume2 size={size} className={className} />;
    case "set_mute":
      return <VolumeX size={size} className={className} />;
    case "spotify_control":
    case "spotify_play":
      return <Music size={size} className={className} />;
    case "set_timer":
    case "list_timers":
      return <Timer size={size} className={className} />;
    case "add_reminder":
      return <Bell size={size} className={className} />;
    case "set_dark_mode":
      return <Moon size={size} className={className} />;
    case "get_clipboard":
    case "set_clipboard":
      return <Clipboard size={size} className={className} />;
    case "take_screenshot":
      return <Camera size={size} className={className} />;
    case "lock_screen":
      return <Lock size={size} className={className} />;
    case "remember":
      return <Brain size={size} className={className} />;
    case "add_note":
    case "list_notes":
    case "complete_note":
      return <ListTodo size={size} className={className} />;
    case "escalate_to_expert":
      return <Sparkles size={size} className={className} />;
    default:
      return <Wrench size={size} className={className} />;
  }
}

function formatDuration(t: ToolStep): string | null {
  if (!t.finishedAt) return null;
  const ms = Math.max(1, t.finishedAt - t.startedAt);
  return ms < 1000 ? `${ms}ms` : `${(ms / 1000).toFixed(1)}s`;
}

export function ToolTraceList({ tools }: { tools: ToolStep[] }) {
  if (tools.length === 0) return null;
  return (
    <div className="trace-list">
      {tools.map((t, idx) => (
        <ToolTraceItem key={`${t.name}-${idx}`} tool={t} />
      ))}
    </div>
  );
}

function ToolTraceItem({ tool }: { tool: ToolStep }) {
  const [open, setOpen] = useState(tool.name === "run_shell");
  const done = tool.result !== undefined;
  const dur = formatDuration(tool);
  const argEntries = Object.entries(tool.args ?? {});
  const preview =
    argEntries.length > 0
      ? String(argEntries[0][1]).slice(0, 44) + (String(argEntries[0][1]).length > 44 ? "…" : "")
      : null;

  return (
    <div className={`trace-card ${open ? "open" : ""} ${done ? "done" : "running"}`}>
      <button type="button" className="trace-head" onClick={() => setOpen((v) => !v)} aria-expanded={open}>
        <span className="trace-state">
          {done ? <Check size={12} className="blue-text" /> : <span className="spinner sm" />}
        </span>
        <ToolIcon name={tool.name} size={13} className="trace-ico" />
        <span className="trace-name">{tool.name.replaceAll("_", " ")}</span>
        {preview && !open && <span className="trace-preview mono">{preview}</span>}
        <span className="trace-right">
          {dur && <span className="trace-dur mono">{dur}</span>}
          {open ? <ChevronDown size={13} /> : <ChevronRight size={13} />}
        </span>
      </button>

      {open && (
        <div className="trace-body">
          {argEntries.length > 0 && (
            <div className="trace-section">
              <div className="trace-lbl">INPUT</div>
              {tool.name === "run_shell" && typeof tool.args.command === "string" ? (
                <pre className="trace-term">
                  <code>$ {tool.args.command}</code>
                </pre>
              ) : (
                <div className="trace-args">
                  {argEntries.map(([k, v]) => (
                    <div key={k} className="trace-arg">
                      <span className="mono muted-text">{k}</span>
                      <span className="mono">{typeof v === "string" ? v : JSON.stringify(v)}</span>
                    </div>
                  ))}
                </div>
              )}
            </div>
          )}

          {done && (
            <div className="trace-section">
              <div className="trace-lbl">OUTPUT</div>
              <pre className={`trace-out ${tool.name === "run_shell" ? "trace-term" : ""}`}>
                <code>{tool.result || "(empty)"}</code>
              </pre>
            </div>
          )}
        </div>
      )}
    </div>
  );
}
