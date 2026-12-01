import { useMemo, useState } from "react";
import { Check, Copy, Download, Mic, Search, Trash2 } from "lucide-react";
import { Markdown } from "../components/Markdown";
import { VegaAvatar } from "../components/Orb";
import { useToast } from "../components/Overlays";
import { ToolTraceList } from "../components/ToolTrace";
import type { ChatMessage, Vega } from "../vega";

type Filter = "all" | "local" | "cloud" | "voice";

function dayLabel(ts: number): string {
  const d = new Date(ts * 1000);
  const today = new Date();
  today.setHours(0, 0, 0, 0);
  const yesterday = new Date(today);
  yesterday.setDate(today.getDate() - 1);
  const target = new Date(d);
  target.setHours(0, 0, 0, 0);

  if (target.getTime() === today.getTime()) return "Today";
  if (target.getTime() === yesterday.getTime()) return "Yesterday";
  return d.toLocaleDateString(undefined, { weekday: "short", month: "short", day: "numeric" });
}

export function Conversations({
  vega,
  onRequestClear,
}: {
  vega: Vega;
  onRequestClear: () => void;
}) {
  const { toast } = useToast();
  const [query, setQuery] = useState("");
  const [filter, setFilter] = useState<Filter>("all");
  const [copiedId, setCopiedId] = useState<string | null>(null);

  const stats = useMemo(() => {
    const replies = vega.messages.filter((m) => m.role === "assistant");
    const local = replies.filter((m) => m.route !== "cloud").length;
    const cloud = replies.filter((m) => m.route === "cloud").length;
    const voice = vega.messages.filter((m) => m.source === "voice").length;
    const localPct = replies.length ? Math.round((local / replies.length) * 100) : 100;
    return { total: vega.messages.length, local, cloud, voice, localPct };
  }, [vega.messages]);

  const filtered = useMemo(() => {
    const q = query.trim().toLowerCase();
    return vega.messages.filter((m) => {
      if (filter === "local" && (m.role !== "assistant" || m.route === "cloud")) return false;
      if (filter === "cloud" && (m.role !== "assistant" || m.route !== "cloud")) return false;
      if (filter === "voice" && m.source !== "voice") return false;
      if (q && !m.text.toLowerCase().includes(q)) return false;
      return true;
    });
  }, [vega.messages, query, filter]);

  const groups = useMemo(() => {
    const map: { day: string; items: ChatMessage[] }[] = [];
    for (const m of [...filtered].reverse()) {
      const day = dayLabel(m.ts);
      const last = map[map.length - 1];
      if (last && last.day === day) last.items.push(m);
      else map.push({ day, items: [m] });
    }
    return map;
  }, [filtered]);

  const copyTurn = (m: ChatMessage) => {
    navigator.clipboard.writeText(m.text).then(() => {
      setCopiedId(m.id);
      toast("Message copied", "success");
      window.setTimeout(() => setCopiedId((cur) => (cur === m.id ? null : cur)), 1500);
    });
  };

  const exportMarkdown = () => {
    const lines = [
      `# VEGA Conversation Export`,
      `_Exported ${new Date().toLocaleString()}_`,
      "",
      ...filtered.map((m) => {
        const who = m.role === "user" ? "**You**" : `**VEGA (${m.route ?? "local"})**`;
        const ts = new Date(m.ts * 1000).toLocaleString();
        return `### ${who} — ${ts}\n\n${m.text}\n`;
      }),
    ];
    const blob = new Blob([lines.join("\n")], { type: "text/markdown;charset=utf-8" });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = `vega-conversation-${new Date().toISOString().slice(0, 10)}.md`;
    a.click();
    URL.revokeObjectURL(url);
    toast("Exported conversation as Markdown", "success");
  };

  return (
    <div className="subpage">
      <header className="page-head">
        <div>
          <p className="label" style={{ margin: "0 0 6px" }}>
            Conversation Archive
          </p>
          <h1>Conversations</h1>
        </div>
        <div className="chips">
          {filtered.length > 0 && (
            <button type="button" className="btn subtle-btn" onClick={exportMarkdown}>
              <Download size={14} /> Export .md
            </button>
          )}
          {vega.messages.length > 0 && (
            <button type="button" className="btn danger-soft" onClick={onRequestClear}>
              <Trash2 size={14} /> Clear history
            </button>
          )}
        </div>
      </header>

      <div className="stat-strip">
        <div className="stat-tile">
          <span className="label">Stored turns</span>
          <strong className="mono">{stats.total}</strong>
        </div>
        <div className="stat-tile">
          <span className="label">Private local</span>
          <strong className="mono blue-text">{stats.localPct}%</strong>
        </div>
        <div className="stat-tile">
          <span className="label">Cloud deep</span>
          <strong className="mono ember-text">{stats.cloud}</strong>
        </div>
        <div className="stat-tile">
          <span className="label">Voice turns</span>
          <strong className="mono">{stats.voice}</strong>
        </div>
      </div>

      <div className="toolbar">
        <div className="search-box">
          <Search size={15} />
          <input
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            placeholder="Search messages…"
            aria-label="Search conversations"
          />
        </div>
        <div className="filter-pills" role="group" aria-label="Filter turns">
          {(["all", "local", "cloud", "voice"] as Filter[]).map((f) => (
            <button
              key={f}
              type="button"
              className={`filter-pill ${filter === f ? "active" : ""}`}
              onClick={() => setFilter(f)}
            >
              {f === "all" ? "All" : f === "local" ? "Local" : f === "cloud" ? "Cloud" : "Voice"}
            </button>
          ))}
        </div>
      </div>

      {groups.length === 0 ? (
        <section className="card">
          <p className="empty">
            {vega.messages.length === 0
              ? "No conversations yet. Start chatting on Home."
              : "No turns match your search or filter."}
          </p>
        </section>
      ) : (
        <div className="day-groups">
          {groups.map((g) => (
            <section key={g.day} className="card day-card">
              <div className="card-head">
                <h2>{g.day}</h2>
                <span className="label">{g.items.length} turns</span>
              </div>
              <ul className="history-list">
                {g.items.map((m) => (
                  <li key={m.id} className={`history-item role-${m.role}`}>
                    <div className="history-head">
                      <div className="row">
                        {m.role === "assistant" && <VegaAvatar route={m.route} />}
                        <span
                          className={`pill ${
                            m.role === "user"
                              ? "blue"
                              : m.route === "cloud"
                                ? ""
                                : "neutral"
                          }`}
                        >
                          {m.role === "user" ? (
                            <span className="row-inline">
                              {m.source === "voice" && <Mic size={11} />}
                              you
                            </span>
                          ) : (
                            m.route ?? "vega"
                          )}
                        </span>
                      </div>
                      <div className="row">
                        <span className="mono muted-text history-time">
                          {new Date(m.ts * 1000).toLocaleTimeString(undefined, { hour: "2-digit", minute: "2-digit" })}
                        </span>
                        <button
                          type="button"
                          className="msg-act-btn"
                          onClick={() => copyTurn(m)}
                          aria-label="Copy message"
                        >
                          {copiedId === m.id ? <Check size={12} /> : <Copy size={12} />}
                        </button>
                      </div>
                    </div>
                    <ToolTraceList tools={m.tools} />
                    <div className="history-body">
                      {m.role === "assistant" ? <Markdown text={m.text} /> : <p className="md-p">{m.text}</p>}
                    </div>
                  </li>
                ))}
              </ul>
            </section>
          ))}
        </div>
      )}
    </div>
  );
}
