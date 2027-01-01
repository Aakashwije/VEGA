import { useEffect, useState } from "react";
import { Brain, Command, FileText, Home as HomeIcon, MessageSquare, Radio, ShieldAlert, Wrench } from "lucide-react";
import { CommandPalette } from "./components/CommandPalette";
import { ConfirmModal, ToastProvider, useToast } from "./components/Overlays";
import { Logo } from "./components/ui";
import { VoiceHud } from "./components/VoiceHud";
import { Conversations } from "./pages/Conversations";
import { Documents } from "./pages/Documents";
import { Home } from "./pages/Home";
import { Kiosk } from "./pages/Kiosk";
import { Memory } from "./pages/Memory";
import { Skills } from "./pages/Skills";
import { isKiosk, useVega } from "./vega";

const PAGES = [
  { id: "home", label: "Home", icon: HomeIcon },
  { id: "conversations", label: "Conversations", icon: MessageSquare },
  { id: "memory", label: "Memory", icon: Brain },
  { id: "documents", label: "Documents", icon: FileText },
  { id: "skills", label: "Skills", icon: Wrench },
] as const;
type PageId = (typeof PAGES)[number]["id"];

const pageFromHash = (): PageId => {
  const id = location.hash.slice(2);
  return (PAGES.some((p) => p.id === id) ? id : "home") as PageId;
};

function Shell() {
  const vega = useVega();
  const { toast } = useToast();
  const [page, setPage] = useState<PageId>(pageFromHash);
  const [kiosk, setKiosk] = useState(() => isKiosk());
  const [paletteOpen, setPaletteOpen] = useState(false);
  const [voiceHudOpen, setVoiceHudOpen] = useState(false);
  const [confirmClearOpen, setConfirmClearOpen] = useState(false);

  useEffect(() => {
    const on = () => {
      setPage(pageFromHash());
      setKiosk(isKiosk());
    };
    window.addEventListener("hashchange", on);
    return () => window.removeEventListener("hashchange", on);
  }, []);

  useEffect(() => {
    document.title = vega.approvals.length ? `(${vega.approvals.length}) VEGA needs you` : "VEGA";
  }, [vega.approvals.length]);

  // Global keyboard shortcuts: ⌘K / Ctrl+K for Command Palette, ⌥Space for Voice HUD
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === "k") {
        e.preventDefault();
        setPaletteOpen((v) => !v);
      } else if (e.altKey && e.code === "Space") {
        e.preventDefault();
        setVoiceHudOpen((v) => !v);
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, []);

  const handleClear = async () => {
    await vega.clear();
    toast("Conversation history cleared", "info");
  };

  if (kiosk) return <Kiosk vega={vega} />;

  return (
    <div className={`shell orb-theme-${vega.orb}`} data-orb={vega.orb}>
      <div className="ambient-backdrop" aria-hidden="true" />

      <nav className="sidebar" aria-label="Main">
        <div className="sidebar-top">
          <a href="#/home" className="brand">
            <Logo />
            <span>VEGA</span>
          </a>
          <button
            type="button"
            className="mobile-status-pill"
            onClick={() => setVoiceHudOpen(true)}
            title="Open Voice HUD"
          >
            <span className={`dot ${vega.orb === "deep" ? "ember" : vega.connected ? "" : "off"}`} />
            <span className="mono">{vega.status?.local_model?.split(":")[0] ?? "core"}</span>
            <Radio size={13} />
          </button>
        </div>

        <button
          type="button"
          className="palette-trigger"
          onClick={() => setPaletteOpen(true)}
          aria-label="Open command palette"
        >
          <Command size={14} />
          <span>Quick command…</span>
          <kbd>⌘K</kbd>
        </button>

        <div className="nav">
          {PAGES.map((p) => {
            const IconComp = p.icon;
            return (
              <a key={p.id} href={`#/${p.id}`} aria-current={page === p.id ? "page" : undefined}>
                <IconComp size={17} />
                <span>{p.label}</span>
                {p.id === "home" && vega.approvals.length > 0 && (
                  <span className="count">{vega.approvals.length}</span>
                )}
              </a>
            );
          })}
        </div>

        <div className="engine-card">
          <div className="engine-head">
            <span className="engine-title label">Engine Status</span>
            <span className={`engine-link ${vega.connected ? "online" : ""}`}>
              {vega.connected ? "LIVE" : "OFF"}
            </span>
          </div>
          <div className="row">
            <span className={`dot ${vega.connected ? "" : "off"}`} />
            <span className="engine-key">Local</span>
            <span className="engine-val mono">{vega.status?.local_model ?? "—"}</span>
          </div>
          <div className="row">
            <span className={`dot ${vega.status?.cloud_model ? "ember" : "off"}`} />
            <span className="engine-key">Cloud</span>
            <span className="engine-val mono">{vega.status?.cloud_model ?? "standby"}</span>
          </div>
          <button
            type="button"
            className="engine-voice-row"
            onClick={() => setVoiceHudOpen(true)}
            title="Open Voice Focus HUD (⌥Space)"
          >
            <span className={`dot ${vega.voice && vega.voice.state !== "off" ? "" : "off"}`} />
            <span className="engine-key">Voice</span>
            <span className="engine-val mono">{vega.voice?.tts ?? "—"}</span>
          </button>
        </div>
      </nav>

      <main className={`main ${page === "home" ? "is-home" : ""}`}>
        {!vega.connected && (
          <div className="banner" role="status">
            Can't reach VEGA Core. Start it with{" "}
            <code className="mono">cd core &amp;&amp; ../.venv/bin/python -m vega</code> (on Linux:{" "}
            <code className="mono">systemctl --user start vega</code>). Retrying…
          </div>
        )}

        {/* Cross-page approval alert banner when user isn't on Home */}
        {page !== "home" && vega.approvals.length > 0 && (
          <div className="approval-banner" role="alert">
            <ShieldAlert size={16} className="ember-text" />
            <span>
              <strong>{vega.approvals.length}</strong> tool approval waiting in chat.
            </span>
            <a href="#/home" className="btn ember-btn sm-btn">
              Review now
            </a>
          </div>
        )}

        {page === "home" && (
          <Home
            vega={vega}
            onOpenVoiceHud={() => setVoiceHudOpen(true)}
            onOpenPalette={() => setPaletteOpen(true)}
            onRequestClear={() => setConfirmClearOpen(true)}
          />
        )}
        {page === "conversations" && (
          <Conversations vega={vega} onRequestClear={() => setConfirmClearOpen(true)} />
        )}
        {page === "memory" && <Memory />}
        {page === "documents" && <Documents />}
        {page === "skills" && <Skills vega={vega} />}
      </main>

      <VoiceHud open={voiceHudOpen} onClose={() => setVoiceHudOpen(false)} vega={vega} />
      <CommandPalette
        open={paletteOpen}
        onClose={() => setPaletteOpen(false)}
        vega={vega}
        onOpenVoiceHud={() => setVoiceHudOpen(true)}
        onRequestClear={() => setConfirmClearOpen(true)}
      />
      <ConfirmModal
        open={confirmClearOpen}
        title="Clear conversation history?"
        description="This permanently deletes all saved conversation turns from VEGA's local SQLite database. Your long-term memory facts and notes will stay intact."
        confirmLabel="Clear history"
        danger
        onConfirm={handleClear}
        onCancel={() => setConfirmClearOpen(false)}
      />
    </div>
  );
}

export default function App() {
  return (
    <ToastProvider>
      <Shell />
    </ToastProvider>
  );
}
