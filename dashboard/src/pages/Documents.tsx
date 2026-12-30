import { useCallback, useEffect, useRef, useState } from "react";
import { FileText, FolderPlus, Loader2, Search, Trash2, Upload } from "lucide-react";
import { useToast } from "../components/Overlays";
import { api, type DocItem, type DocHit } from "../vega";

const ACCEPT = ".pdf,.txt,.md,.markdown,.rst,.csv,.json,.yaml,.yml,.html,.htm,.tex,.log";

export function docSummary(d: DocItem) {
  if (d.status === "indexing") return "Indexing…";
  if (d.status === "failed") return d.error ?? "Failed";
  return `${d.chunks} passage${d.chunks === 1 ? "" : "s"} · ${Math.max(1, Math.round(d.chars / 1000))}k chars`;
}

export function Documents() {
  const [docs, setDocs] = useState<DocItem[] | null>(null);
  const [path, setPath] = useState("");
  const [query, setQuery] = useState("");
  const [hits, setHits] = useState<DocHit[] | null>(null);
  const [dragging, setDragging] = useState(false);
  const fileInput = useRef<HTMLInputElement>(null);
  const { toast } = useToast();

  const load = useCallback(() => {
    api<DocItem[]>("/api/documents")
      .then(setDocs)
      .catch(() => setDocs([]));
  }, []);

  useEffect(() => {
    load();
  }, [load]);

  // Poll while anything is still being indexed.
  const indexing = docs?.some((d) => d.status === "indexing") ?? false;
  useEffect(() => {
    if (!indexing) return;
    const t = window.setInterval(load, 1500);
    return () => window.clearInterval(t);
  }, [indexing, load]);

  const upload = async (files: FileList | File[]) => {
    for (const file of Array.from(files)) {
      try {
        await api(`/api/documents?name=${encodeURIComponent(file.name)}`, {
          method: "POST",
          headers: { "Content-Type": "application/octet-stream" },
          body: file,
        });
        toast(`Indexing ${file.name}`, "info");
      } catch {
        toast(`Couldn't add ${file.name} (PDF or text, up to 25 MB)`, "warn");
      }
    }
    window.setTimeout(load, 300);
  };

  const addPath = async () => {
    const p = path.trim();
    if (!p) return;
    try {
      await api("/api/documents/path", { method: "POST", body: JSON.stringify({ path: p }) });
      toast("Indexing from this computer…", "info");
      setPath("");
      window.setTimeout(load, 300);
    } catch {
      toast("That file or folder wasn't found", "warn");
    }
  };

  const remove = async (d: DocItem) => {
    setDocs((prev) => prev?.filter((x) => x.id !== d.id) ?? null);
    await api(`/api/documents/${d.id}`, { method: "DELETE" }).catch(load);
    toast(`Removed ${d.name}`, "info");
  };

  const search = async () => {
    const q = query.trim();
    if (!q) return;
    setHits(await api<DocHit[]>(`/api/documents/search?q=${encodeURIComponent(q)}`).catch(() => []));
  };

  const ready = docs?.filter((d) => d.status === "ready").length ?? 0;

  return (
    <div className="subpage">
      <header className="page-head">
        <div>
          <p className="label" style={{ margin: "0 0 6px" }}>
            Knowledge workspace
          </p>
          <h1>Documents</h1>
        </div>
        <div className="chips">
          <span className="chip">
            <FileText size={14} className="blue-text" />
            {ready} searchable
          </span>
        </div>
      </header>

      <div className="knowledge-grid">
        <section className="card accent-blue">
          <div className="card-head">
            <h2 className="row-title">
              <Upload size={16} className="blue-text" />
              Add documents
            </h2>
            <span className="label">Stays on this computer</span>
          </div>

          <button
            type="button"
            className={`drop-zone${dragging ? " dragging" : ""}`}
            onClick={() => fileInput.current?.click()}
            onDragOver={(e) => {
              e.preventDefault();
              setDragging(true);
            }}
            onDragLeave={() => setDragging(false)}
            onDrop={(e) => {
              e.preventDefault();
              setDragging(false);
              upload(e.dataTransfer.files);
            }}
          >
            <Upload size={20} />
            <span>Drop PDFs or text files here, or click to choose</span>
            <small>Then ask VEGA about them: “what's the notice period in my lease?”</small>
          </button>
          <input
            ref={fileInput}
            type="file"
            multiple
            accept={ACCEPT}
            hidden
            onChange={(e) => {
              if (e.target.files) upload(e.target.files);
              e.target.value = "";
            }}
          />

          <form
            className="add-form"
            onSubmit={(e) => {
              e.preventDefault();
              addPath();
            }}
          >
            <label htmlFor="doc-path" className="sr-only">
              File or folder path
            </label>
            <input
              id="doc-path"
              value={path}
              onChange={(e) => setPath(e.target.value)}
              placeholder="…or a file or folder path, e.g. ~/Documents/Contracts"
            />
            <button className="btn primary" style={{ height: 42 }} type="submit" disabled={!path.trim()}>
              <FolderPlus size={15} /> Add
            </button>
          </form>

          {docs === null ? (
            <div className="skeleton-lines">
              <div className="skel" />
              <div className="skel short" />
            </div>
          ) : docs.length === 0 ? (
            <p className="empty">No documents yet.</p>
          ) : (
            <ul className="doc-list">
              {docs.map((d) => (
                <li key={d.id} className={`doc-row ${d.status}`}>
                  {d.status === "indexing" ? <Loader2 size={15} className="spin" /> : <FileText size={15} />}
                  <div className="doc-body">
                    <div className="doc-name">{d.name}</div>
                    <small>{docSummary(d)}</small>
                  </div>
                  <button
                    type="button"
                    className="btn ghost danger-hover icon-only"
                    aria-label={`Remove ${d.name}`}
                    onClick={() => remove(d)}
                  >
                    <Trash2 size={14} />
                  </button>
                </li>
              ))}
            </ul>
          )}
        </section>

        <section className="card">
          <div className="card-head">
            <h2 className="row-title">
              <Search size={16} className="blue-text" />
              Search by meaning
            </h2>
          </div>
          <form
            className="add-form"
            onSubmit={(e) => {
              e.preventDefault();
              search();
            }}
          >
            <label htmlFor="doc-q" className="sr-only">
              Search documents
            </label>
            <input
              id="doc-q"
              value={query}
              onChange={(e) => setQuery(e.target.value)}
              placeholder="e.g. can I keep a pet?"
            />
            <button className="btn primary" style={{ height: 42 }} type="submit" disabled={!query.trim() || !ready}>
              <Search size={15} /> Search
            </button>
          </form>
          {hits === null ? (
            <p className="empty">Finds passages by meaning, not just matching words.</p>
          ) : hits.length === 0 ? (
            <p className="empty">No matches.</p>
          ) : (
            <ul className="doc-hits">
              {hits.map((h) => (
                <li key={`${h.doc_id}-${h.ord}`}>
                  <div className="doc-hit-head">
                    <b>{h.name}</b> <small>part {h.ord + 1}</small>
                    <span className="mono">{Math.round(h.score * 100)}%</span>
                  </div>
                  <p>{h.text}</p>
                </li>
              ))}
            </ul>
          )}
        </section>
      </div>
    </div>
  );
}
