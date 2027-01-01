import { useEffect, useMemo, useRef, useState } from "react";
import {
  Brain,
  Cpu,
  Home,
  MessageSquare,
  Mic,
  Radio,
  Search,
  Sparkles,
  Trash2,
  Wand2,
  Wrench,
} from "lucide-react";
import { api, type FactItem, type NoteItem, type Vega } from "../vega";

interface PaletteItem {
  id: string;
  group: string;
  label: string;
  sub?: string;
  shortcut?: string;
  icon: typeof Home;
  run: () => void;
}

function navigateHash(hash: string) {
  window.location.hash = hash;
}

export function CommandPalette({
  open,
  onClose,
  vega,
  onOpenVoiceHud,
  onRequestClear,
}: {
  open: boolean;
  onClose: () => void;
  vega: Vega;
  onOpenVoiceHud: () => void;
  onRequestClear: () => void;
}) {
  if (!open) return null;
  return (
    <CommandPaletteDialog
      onClose={onClose}
      vega={vega}
      onOpenVoiceHud={onOpenVoiceHud}
      onRequestClear={onRequestClear}
    />
  );
}

function CommandPaletteDialog({
  onClose,
  vega,
  onOpenVoiceHud,
  onRequestClear,
}: {
  onClose: () => void;
  vega: Vega;
  onOpenVoiceHud: () => void;
  onRequestClear: () => void;
}) {
  const [query, setQuery] = useState("");
  const [active, setActive] = useState(0);
  const [facts, setFacts] = useState<FactItem[]>([]);
  const [notes, setNotes] = useState<NoteItem[]>([]);
  const inputRef = useRef<HTMLInputElement>(null);

  useEffect(() => {
    const t = window.setTimeout(() => inputRef.current?.focus(), 10);
    api<FactItem[]>("/api/facts").then(setFacts).catch(() => {});
    api<NoteItem[]>("/api/notes").then(setNotes).catch(() => {});
    return () => window.clearTimeout(t);
  }, []);

  const items = useMemo<PaletteItem[]>(() => {
    const go = (hash: string) => {
      navigateHash(hash);
      onClose();
    };

    const base: PaletteItem[] = [
      { id: "nav-home", group: "Navigate", label: "Home Cockpit", sub: "Live conversation & system telemetry", icon: Home, run: () => go("#/home") },
      { id: "nav-convo", group: "Navigate", label: "Conversations", sub: "Search & export history", icon: MessageSquare, run: () => go("#/conversations") },
      { id: "nav-mem", group: "Navigate", label: "Memory & Notes", sub: "Facts and open to-dos", icon: Brain, run: () => go("#/memory") },
      { id: "nav-skills", group: "Navigate", label: "Skills", sub: "Inspect & launch device tools", icon: Wrench, run: () => go("#/skills") },

      {
        id: "act-hud",
        group: "Voice & Actions",
        label: "Open Voice Focus HUD",
        sub: "Full-screen ambient voice overlay",
        shortcut: "⌥Space",
        icon: Radio,
        run: () => {
          onClose();
          onOpenVoiceHud();
        },
      },
      {
        id: "act-ptt",
        group: "Voice & Actions",
        label: "Push to Talk",
        sub: "Listen for one spoken command",
        icon: Mic,
        run: () => {
          vega.listen();
          onClose();
        },
      },
      ...(vega.voice
        ? [
            {
              id: "act-wake",
              group: "Voice & Actions",
              label: `${vega.voice.wake ? "Disable" : "Enable"} “Hey ${vega.voice.wake_word.replace(/^./, (c) => c.toUpperCase())}” wake word`,
              sub: vega.voice.wake ? "Currently listening passively" : "Currently off",
              icon: Radio,
              run: () => {
                vega.setWake(!vega.voice!.wake);
                onClose();
              },
            },
          ]
        : []),
      {
        id: "act-clear",
        group: "Voice & Actions",
        label: "Clear conversation history",
        sub: "Delete saved turns from SQLite",
        icon: Trash2,
        run: () => {
          onClose();
          onRequestClear();
        },
      },
      {
        id: "mode-auto",
        group: "Routing Mode",
        label: "Brain Mode: Auto",
        sub: "Local first, auto-escalate to cloud",
        icon: Wand2,
        run: () => {
          vega.setRouteMode("auto");
          onClose();
        },
      },
      {
        id: "mode-local",
        group: "Routing Mode",
        label: "Brain Mode: Local Only",
        sub: `Force ${vega.status?.local_model ?? "Qwen"} (/local)`,
        icon: Cpu,
        run: () => {
          vega.setRouteMode("local");
          onClose();
        },
      },
      {
        id: "mode-cloud",
        group: "Routing Mode",
        label: "Brain Mode: Cloud Deep Think",
        sub: `Force ${vega.status?.cloud_model ?? "cloud model"} (/think)`,
        icon: Sparkles,
        run: () => {
          vega.setRouteMode("cloud");
          onClose();
        },
      },
    ];

    const memItems: PaletteItem[] = facts.slice(0, 20).map((f) => ({
      id: `fact-${f.id}`,
      group: "Memory",
      label: f.text,
      sub: "Saved long-term fact",
      icon: Brain,
      run: () => go("#/memory"),
    }));

    const noteItems: PaletteItem[] = notes.slice(0, 15).map((n) => ({
      id: `note-${n.id}`,
      group: "Notes",
      label: n.text,
      sub: `Open to-do #${n.id}`,
      icon: Sparkles,
      run: () => go("#/memory"),
    }));

    const convoItems: PaletteItem[] = [...vega.messages]
      .reverse()
      .slice(0, 12)
      .map((m) => ({
        id: `msg-${m.id}`,
        group: "Recent Turns",
        label: m.text.slice(0, 72) + (m.text.length > 72 ? "…" : ""),
        sub: m.role === "user" ? "You" : `VEGA · ${m.route ?? "local"}`,
        icon: MessageSquare,
        run: () => go("#/conversations"),
      }));

    return [...base, ...noteItems, ...memItems, ...convoItems];
  }, [facts, notes, onClose, onOpenVoiceHud, onRequestClear, vega]);

  const filtered = useMemo(() => {
    const q = query.trim().toLowerCase();
    if (!q) return items.slice(0, 12);
    return items.filter(
      (it) =>
        it.label.toLowerCase().includes(q) ||
        (it.sub && it.sub.toLowerCase().includes(q)) ||
        it.group.toLowerCase().includes(q),
    );
  }, [items, query]);

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") {
        e.preventDefault();
        onClose();
      } else if (e.key === "ArrowDown") {
        e.preventDefault();
        setActive((i) => Math.min(filtered.length - 1, i + 1));
      } else if (e.key === "ArrowUp") {
        e.preventDefault();
        setActive((i) => Math.max(0, i - 1));
      } else if (e.key === "Enter" && filtered[active]) {
        e.preventDefault();
        filtered[active].run();
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [filtered, active, onClose]);

  return (
    <div className="palette-backdrop" onClick={onClose} role="dialog" aria-modal="true" aria-label="Command palette">
      <div className="palette-card" onClick={(e) => e.stopPropagation()}>
        <div className="palette-search">
          <Search size={16} />
          <input
            ref={inputRef}
            value={query}
            onChange={(e) => {
              setQuery(e.target.value);
              setActive(0);
            }}
            placeholder="Jump to page, toggle voice, search memory…"
            aria-label="Command search"
          />
          <kbd>ESC</kbd>
        </div>

        <div className="palette-list">
          {filtered.length === 0 ? (
            <div className="palette-empty">
              <p>No matches for “{query}”.</p>
              {query.trim() && (
                <button
                  type="button"
                  className="btn primary"
                  onClick={() => {
                    vega.seedPrompt(query.trim());
                    onClose();
                  }}
                >
                  Ask VEGA: “{query.trim().slice(0, 36)}”
                </button>
              )}
            </div>
          ) : (
            filtered.map((item, idx) => {
              const prevGroup = idx > 0 ? filtered[idx - 1].group : null;
              const IconComp = item.icon;
              return (
                <div key={item.id}>
                  {item.group !== prevGroup && <div className="palette-group">{item.group}</div>}
                  <button
                    type="button"
                    className={`palette-item ${idx === active ? "active" : ""}`}
                    onMouseEnter={() => setActive(idx)}
                    onClick={item.run}
                  >
                    <IconComp size={15} className="palette-ico" />
                    <div className="palette-text">
                      <span>{item.label}</span>
                      {item.sub && <small>{item.sub}</small>}
                    </div>
                    {item.shortcut && <kbd>{item.shortcut}</kbd>}
                  </button>
                </div>
              );
            })
          )}
        </div>
      </div>
    </div>
  );
}
