import { useCallback, useEffect, useMemo, useState } from "react";
import { Brain, Check, Edit3, ListTodo, Pin, Plus, Search, Sparkles, Trash2, X } from "lucide-react";
import { useToast } from "../components/Overlays";
import { api, type FactItem, type NoteItem } from "../vega";

const SUGGESTED_FACTS = [
  "Prefers concise, direct answers without fluff",
  "Works best in the mornings with minimal interruptions",
  "Uses macOS with VS Code and zsh terminal",
];

const SUGGESTED_NOTES = [
  "Review VEGA dashboard UI pull request",
  "Configure cloud API key in .env for /think",
];

function classifyFact(text: string): { label: string; tone: "blue" | "ember" | "neutral" } {
  const s = text.toLowerCase();
  if (/\b(prefer|likes?|loves?|hates?|mode|theme|music|coffee|tea|voice|concise)\b/.test(s)) {
    return { label: "Preference", tone: "blue" };
  }
  if (/\b(work|project|team|company|engineer|build|code|mac|repo|terminal)\b/.test(s)) {
    return { label: "Work", tone: "ember" };
  }
  if (/\b(morning|night|schedule|timezone|meeting|daily|routine)\b/.test(s)) {
    return { label: "Routine", tone: "blue" };
  }
  if (/\b(name|friend|family|wife|husband|partner|brother|sister|lives? in)\b/.test(s)) {
    return { label: "Personal", tone: "neutral" };
  }
  return { label: "Memory", tone: "neutral" };
}

export function Memory() {
  const { toast } = useToast();
  const [facts, setFacts] = useState<FactItem[] | null>(null);
  const [notes, setNotes] = useState<NoteItem[] | null>(null);
  const [showDoneNotes, setShowDoneNotes] = useState(false);

  const [factDraft, setFactDraft] = useState("");
  const [factQuery, setFactQuery] = useState("");
  const [editingId, setEditingId] = useState<number | null>(null);
  const [editText, setEditText] = useState("");

  const [noteDraft, setNoteDraft] = useState("");

  const loadFacts = useCallback(() => {
    api<FactItem[]>("/api/facts")
      .then(setFacts)
      .catch(() => setFacts([]));
  }, []);

  const loadNotes = useCallback(() => {
    api<NoteItem[]>(`/api/notes?include_done=${showDoneNotes}`)
      .then(setNotes)
      .catch(() => setNotes([]));
  }, [showDoneNotes]);

  useEffect(() => {
    loadFacts();
  }, [loadFacts]);

  useEffect(() => {
    loadNotes();
  }, [loadNotes]);

  const addFact = async (override?: string) => {
    const text = (override ?? factDraft).trim();
    if (!text) return;
    await api("/api/facts", { method: "POST", body: JSON.stringify({ text }) });
    if (!override) setFactDraft("");
    toast("Saved to long-term memory", "success");
    loadFacts();
  };

  const saveEdit = async (id: number) => {
    const text = editText.trim();
    if (!text) return;
    try {
      await api(`/api/facts/${id}`, { method: "PATCH", body: JSON.stringify({ text }) });
      toast("Memory updated", "success");
    } catch {
      await api("/api/facts", { method: "POST", body: JSON.stringify({ text }) });
      await api(`/api/facts/${id}`, { method: "DELETE" });
      toast("Memory updated", "success");
    }
    setEditingId(null);
    loadFacts();
  };

  const togglePin = async (f: FactItem) => {
    const pinned = !f.pinned;
    setFacts((prev) => prev?.map((x) => (x.id === f.id ? { ...x, pinned: pinned ? 1 : 0 } : x)) ?? null);
    try {
      await api(`/api/facts/${f.id}`, { method: "PATCH", body: JSON.stringify({ pinned }) });
      toast(pinned ? "Pinned: VEGA will always remember this" : "Unpinned", "success");
    } catch {
      toast("Restart VEGA Core to pin memories", "warn");
      loadFacts();
    }
  };

  const removeFact = async (id: number) => {
    await api(`/api/facts/${id}`, { method: "DELETE" });
    toast("Memory forgotten", "info");
    loadFacts();
  };

  const addNote = async (override?: string) => {
    const text = (override ?? noteDraft).trim();
    if (!text) return;
    try {
      await api("/api/notes", { method: "POST", body: JSON.stringify({ text }) });
      if (!override) setNoteDraft("");
      toast("Note added", "success");
      loadNotes();
    } catch {
      toast("Restart VEGA Core to add notes directly from UI", "warn");
    }
  };

  const toggleNote = async (note: NoteItem) => {
    const nextDone = !note.done;
    try {
      await api(`/api/notes/${note.id}`, { method: "PATCH", body: JSON.stringify({ done: nextDone }) });
      toast(nextDone ? "Marked done" : "Reopened note", "success");
      loadNotes();
    } catch {
      toast("Restart VEGA Core to toggle notes from UI", "warn");
    }
  };

  const deleteNote = async (id: number) => {
    try {
      await api(`/api/notes/${id}`, { method: "DELETE" });
      toast("Note removed", "info");
      loadNotes();
    } catch {
      toast("Restart VEGA Core to delete notes from UI", "warn");
    }
  };

  const filteredFacts = useMemo(() => {
    if (!facts) return null;
    const q = factQuery.trim().toLowerCase();
    if (!q) return facts;
    return facts.filter((f) => f.text.toLowerCase().includes(q));
  }, [facts, factQuery]);

  return (
    <div className="subpage">
      <header className="page-head">
        <div>
          <p className="label" style={{ margin: "0 0 6px" }}>
            Knowledge workspace
          </p>
          <h1>Memory &amp; Notes</h1>
        </div>
        <div className="chips">
          <span className="chip">
            <Brain size={14} className="blue-text" />
            {facts?.length ?? 0} facts
          </span>
          <span className="chip">
            <ListTodo size={14} className="ember-text" />
            {notes?.filter((n) => !n.done).length ?? 0} open notes
          </span>
        </div>
      </header>

      <div className="knowledge-grid">
        {/* Long-term Facts */}
        <section className="card accent-blue">
          <div className="card-head">
            <h2 className="row-title">
              <Brain size={16} className="blue-text" />
              Long-term memory
            </h2>
            <span className="label" title="Up to 40 facts all go in; beyond that, pinned and safety facts plus the most relevant">Pinned + relevant go into context</span>
          </div>

          <form
            className="add-form"
            onSubmit={(e) => {
              e.preventDefault();
              addFact();
            }}
          >
            <label htmlFor="fact" className="sr-only">
              New fact
            </label>
            <input
              id="fact"
              value={factDraft}
              onChange={(e) => setFactDraft(e.target.value)}
              placeholder="Teach VEGA something, e.g. “Works best in the mornings”"
            />
            <button className="btn primary" style={{ height: 42 }} type="submit" disabled={!factDraft.trim()}>
              <Plus size={15} /> Remember
            </button>
          </form>

          {facts && facts.length > 3 && (
            <div className="search-box compact">
              <Search size={14} />
              <input
                value={factQuery}
                onChange={(e) => setFactQuery(e.target.value)}
                placeholder="Filter memories…"
                aria-label="Filter memories"
              />
            </div>
          )}

          {filteredFacts === null ? (
            <div className="skeleton-lines">
              <div className="skel" />
              <div className="skel short" />
            </div>
          ) : filteredFacts.length === 0 ? (
            <div className="empty-box">
              <p className="empty">
                {facts?.length === 0
                  ? "Nothing remembered yet. Say “remember that…” in chat, or click an example below:"
                  : "No memories match that filter."}
              </p>
              {facts?.length === 0 && (
                <div className="suggest-chips">
                  {SUGGESTED_FACTS.map((s) => (
                    <button key={s} type="button" className="suggest-chip" onClick={() => addFact(s)}>
                      <Sparkles size={12} className="blue-text" />
                      <span>{s}</span>
                    </button>
                  ))}
                </div>
              )}
            </div>
          ) : (
            <ul className="list">
              {filteredFacts.map((f) => {
                const tag = classifyFact(f.text);
                const isEditing = editingId === f.id;
                return (
                  <li key={f.id} className="fact-row">
                    {isEditing ? (
                      <form
                        className="inline-edit"
                        onSubmit={(e) => {
                          e.preventDefault();
                          saveEdit(f.id);
                        }}
                      >
                        <input
                          value={editText}
                          onChange={(e) => setEditText(e.target.value)}
                          autoFocus
                          aria-label="Edit memory"
                        />
                        <button type="submit" className="icon-btn sm primary" aria-label="Save">
                          <Check size={14} />
                        </button>
                        <button
                          type="button"
                          className="icon-btn sm"
                          aria-label="Cancel"
                          onClick={() => setEditingId(null)}
                        >
                          <X size={14} />
                        </button>
                      </form>
                    ) : (
                      <>
                        <div className="fact-content">
                          <div className="fact-text">{f.text}</div>
                          <div className="fact-meta">
                            <span
                              className={`pill ${tag.tone === "blue" ? "blue" : tag.tone === "neutral" ? "neutral" : ""}`}
                            >
                              {tag.label}
                            </span>
                            <small>{new Date(f.ts * 1000).toLocaleDateString()}</small>
                          </div>
                        </div>
                        <div className="row-actions">
                          <button
                            type="button"
                            className={`btn ghost icon-only${f.pinned ? " pinned" : ""}`}
                            aria-label={`${f.pinned ? "Unpin" : "Pin"} “${f.text}”`}
                            aria-pressed={!!f.pinned}
                            title={f.pinned ? "Pinned: always in VEGA's prompt" : "Pin: always include in VEGA's prompt"}
                            onClick={() => togglePin(f)}
                          >
                            <Pin size={14} />
                          </button>
                          <button
                            type="button"
                            className="btn ghost icon-only"
                            aria-label={`Edit “${f.text}”`}
                            onClick={() => {
                              setEditingId(f.id);
                              setEditText(f.text);
                            }}
                          >
                            <Edit3 size={14} />
                          </button>
                          <button
                            type="button"
                            className="btn ghost danger-hover icon-only"
                            aria-label={`Forget “${f.text}”`}
                            onClick={() => removeFact(f.id)}
                          >
                            <Trash2 size={14} />
                          </button>
                        </div>
                      </>
                    )}
                  </li>
                );
              })}
            </ul>
          )}
        </section>

        {/* Notes & To-dos */}
        <section className="card accent-ember">
          <div className="card-head">
            <h2 className="row-title">
              <ListTodo size={16} className="ember-text" />
              Notes &amp; to-dos
            </h2>
            <button
              type="button"
              className={`filter-pill sm ${showDoneNotes ? "active" : ""}`}
              onClick={() => setShowDoneNotes((v) => !v)}
            >
              {showDoneNotes ? "Showing completed" : "Show completed"}
            </button>
          </div>

          <form
            className="add-form"
            onSubmit={(e) => {
              e.preventDefault();
              addNote();
            }}
          >
            <label htmlFor="note" className="sr-only">
              New note
            </label>
            <input
              id="note"
              value={noteDraft}
              onChange={(e) => setNoteDraft(e.target.value)}
              placeholder="Add a note or to-do item…"
            />
            <button className="btn primary" style={{ height: 42 }} type="submit" disabled={!noteDraft.trim()}>
              <Plus size={15} /> Add
            </button>
          </form>

          {notes === null ? (
            <div className="skeleton-lines">
              <div className="skel" />
              <div className="skel short" />
            </div>
          ) : notes.length === 0 ? (
            <div className="empty-box">
              <p className="empty">No open notes yet. Ask VEGA to “add a note…” or try one below:</p>
              <div className="suggest-chips">
                {SUGGESTED_NOTES.map((s) => (
                  <button key={s} type="button" className="suggest-chip" onClick={() => addNote(s)}>
                    <Plus size={12} className="ember-text" />
                    <span>{s}</span>
                  </button>
                ))}
              </div>
            </div>
          ) : (
            <ul className="list">
              {notes.map((n) => (
                <li key={n.id} className={`note-row ${n.done ? "is-done" : ""}`}>
                  <button
                    type="button"
                    className={`note-check ${n.done ? "checked" : ""}`}
                    onClick={() => toggleNote(n)}
                    aria-label={n.done ? "Reopen note" : "Mark done"}
                  >
                    <Check size={12} />
                  </button>
                  <div className="note-body">
                    <div className="note-title">{n.text}</div>
                    <small>
                      #{n.id} · {new Date(n.ts * 1000).toLocaleDateString()}
                    </small>
                  </div>
                  <button
                    type="button"
                    className="btn ghost danger-hover icon-only"
                    aria-label={`Delete note #${n.id}`}
                    onClick={() => deleteNote(n.id)}
                  >
                    <Trash2 size={14} />
                  </button>
                </li>
              ))}
            </ul>
          )}
        </section>
      </div>
    </div>
  );
}
