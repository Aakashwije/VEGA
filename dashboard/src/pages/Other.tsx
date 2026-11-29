import { useEffect, useState } from "react";
import { Icon } from "../components/ui";
import { api, type Vega } from "../vega";

function PageHead({ title, sub }: { title: string; sub: string }) {
  return (
    <header className="page-head">
      <div>
        <p className="label" style={{ margin: "0 0 6px" }}>{sub}</p>
        <h1>{title}</h1>
      </div>
    </header>
  );
}

interface Fact { id: number; ts: number; text: string }

export function Memory() {
  const [facts, setFacts] = useState<Fact[] | null>(null);
  const [draft, setDraft] = useState("");
  const load = () => api<Fact[]>("/api/facts").then(setFacts).catch(() => setFacts([]));
  useEffect(() => { load(); }, []);

  const add = async () => {
    if (!draft.trim()) return;
    await api("/api/facts", { method: "POST", body: JSON.stringify({ text: draft.trim() }) });
    setDraft("");
    load();
  };
  const remove = async (id: number) => {
    await api(`/api/facts/${id}`, { method: "DELETE" });
    load();
  };

  return (
    <>
      <PageHead title="Memory" sub="What VEGA knows about you" />
      <section className="card" style={{ maxWidth: 820 }}>
        <form className="add-form" onSubmit={(e) => { e.preventDefault(); add(); }}>
          <label htmlFor="fact" className="sr-only">New fact</label>
          <input id="fact" value={draft} onChange={(e) => setDraft(e.target.value)} placeholder="Teach VEGA something, e.g. “Works best in the mornings”" />
          <button className="btn primary" style={{ height: 44 }} type="submit">Remember</button>
        </form>
        {facts === null ? <p className="empty">Loading…</p> : facts.length === 0 ? (
          <p className="empty">Nothing yet. Say “remember that…” in chat, or add a fact above.</p>
        ) : (
          <ul className="list">
            {facts.map((f) => (
              <li key={f.id}>
                <div>{f.text}<br /><small>{new Date(f.ts * 1000).toLocaleDateString()}</small></div>
                <button className="btn ghost" aria-label={`Forget “${f.text}”`} onClick={() => remove(f.id)}><Icon.trash /></button>
              </li>
            ))}
          </ul>
        )}
      </section>
    </>
  );
}

interface Tool { name: string; description: string; needs_confirm: boolean }

export function Skills() {
  const [tools, setTools] = useState<Tool[] | null>(null);
  useEffect(() => { api<Tool[]>("/api/tools").then(setTools).catch(() => setTools([])); }, []);
  return (
    <>
      <PageHead title="Skills" sub="What VEGA can do on this Mac" />
      <section className="card" style={{ maxWidth: 820 }}>
        {tools === null ? <p className="empty">Loading…</p> : (
          <ul className="list">
            {tools.map((t) => (
              <li key={t.name}>
                <div><span className="mono" style={{ fontSize: 14 }}>{t.name}</span><br /><small>{t.description}</small></div>
                {t.needs_confirm && <span className="pill"><span className="row" style={{ gap: 5 }}><Icon.lock />asks first</span></span>}
                {t.name === "escalate_to_expert" && <span className="pill">cloud</span>}
              </li>
            ))}
          </ul>
        )}
      </section>
    </>
  );
}

export function History({ vega }: { vega: Vega }) {
  const turns = vega.messages;
  return (
    <>
      <header className="page-head">
        <div>
          <p className="label" style={{ margin: "0 0 6px" }}>Recent turns</p>
          <h1>Conversations</h1>
        </div>
        {turns.length > 0 && (
          <button className="btn" onClick={() => { if (confirm("Clear the whole conversation history?")) vega.clear(); }}>Clear history</button>
        )}
      </header>
      <section className="card" style={{ maxWidth: 920 }}>
        {turns.length === 0 ? <p className="empty">No conversations yet.</p> : (
          <ul className="list">
            {turns.map((m) => (
              <li key={m.id} style={{ alignItems: "flex-start" }}>
                <span className={`pill ${m.role === "user" ? "blue" : ""}`} style={m.role === "assistant" && m.route !== "cloud" ? { background: "var(--raise)", color: "var(--text-2)" } : undefined}>
                  {m.role === "user" ? "you" : m.route ?? "vega"}
                </span>
                <div style={{ whiteSpace: "pre-wrap" }}>{m.text}<br /><small>{new Date(m.ts * 1000).toLocaleString()}</small></div>
              </li>
            ))}
          </ul>
        )}
      </section>
    </>
  );
}
