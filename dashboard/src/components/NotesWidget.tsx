import { useCallback, useEffect, useState } from "react";
import { Check, ListTodo, Plus } from "lucide-react";
import { api, type NoteItem } from "../vega";
import { useToast } from "./Overlays";

export function NotesWidget({ refreshKey }: { refreshKey?: number }) {
  const [notes, setNotes] = useState<NoteItem[] | null>(null);
  const [draft, setDraft] = useState("");
  const [busy, setBusy] = useState(false);
  const { toast } = useToast();

  const load = useCallback(() => {
    api<NoteItem[]>("/api/notes")
      .then(setNotes)
      .catch(() => setNotes([]));
  }, []);

  useEffect(() => {
    load();
  }, [load, refreshKey]);

  const add = async () => {
    const text = draft.trim();
    if (!text || busy) return;
    setBusy(true);
    try {
      await api("/api/notes", { method: "POST", body: JSON.stringify({ text }) });
      setDraft("");
      toast("Note added", "success");
      load();
    } catch {
      toast("Restart VEGA Core to enable direct note creation", "warn");
    } finally {
      setBusy(false);
    }
  };

  const complete = async (note: NoteItem) => {
    setNotes((prev) => prev?.filter((n) => n.id !== note.id) ?? []);
    try {
      await api(`/api/notes/${note.id}`, { method: "PATCH", body: JSON.stringify({ done: true }) });
      toast("Marked done", "success");
    } catch {
      toast("Restart VEGA Core to toggle notes from UI", "warn");
      load();
    }
  };

  return (
    <section className="card notes-card" aria-label="Notes and to-dos">
      <div className="card-head">
        <h2 className="row-title">
          <ListTodo size={15} className="blue-text" />
          Notes &amp; to-dos
        </h2>
        <a href="#/memory" className="card-link">
          {notes ? `${notes.length} open` : "…"}
        </a>
      </div>

      <form
        className="mini-add"
        onSubmit={(e) => {
          e.preventDefault();
          add();
        }}
      >
        <input
          value={draft}
          onChange={(e) => setDraft(e.target.value)}
          placeholder="Add a quick to-do…"
          aria-label="New note"
        />
        <button type="submit" className="mini-add-btn" disabled={!draft.trim() || busy} aria-label="Add note">
          <Plus size={14} />
        </button>
      </form>

      {notes === null ? (
        <div className="skeleton-lines">
          <div className="skel" />
          <div className="skel short" />
        </div>
      ) : notes.length === 0 ? (
        <p className="empty">No open notes. Say “add a note…” or type above.</p>
      ) : (
        <ul className="notes-mini-list">
          {notes.slice(0, 5).map((n) => (
            <li key={n.id}>
              <button
                type="button"
                className="note-check"
                onClick={() => complete(n)}
                aria-label={`Complete “${n.text}”`}
              >
                <Check size={11} />
              </button>
              <span className="note-text">{n.text}</span>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}
