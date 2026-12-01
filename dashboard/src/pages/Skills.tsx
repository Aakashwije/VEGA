import { useEffect, useMemo, useState } from "react";
import { Lock, Play, Search, Sparkles } from "lucide-react";
import { toolIcon } from "../components/ToolTrace";
import { api, type ToolSpec, type Vega } from "../vega";

type SkillCategory = "Mac Control" | "Memory & Notes" | "Execution" | "Cloud Intelligence";

interface SkillMeta {
  category: SkillCategory;
  example: string;
  fallbackParams?: Record<string, { type: string; description: string }>;
}

const SKILL_META: Record<string, SkillMeta> = {
  get_datetime: { category: "Mac Control", example: "What date and time is it right now?" },
  system_status: { category: "Mac Control", example: "Check my Mac CPU, memory, disk, and battery." },
  open_app: {
    category: "Mac Control",
    example: "Open Spotify",
    fallbackParams: { name: { type: "string", description: "macOS app name" } },
  },
  open_url: {
    category: "Mac Control",
    example: "Open https://github.com in my browser",
    fallbackParams: { url: { type: "string", description: "Website URL" } },
  },
  set_volume: {
    category: "Mac Control",
    example: "Set my Mac volume to 40%",
    fallbackParams: { level: { type: "integer", description: "Volume 0–100" } },
  },
  remember: {
    category: "Memory & Notes",
    example: "Remember that I prefer concise answers",
    fallbackParams: { fact: { type: "string", description: "Fact to save" } },
  },
  add_note: {
    category: "Memory & Notes",
    example: "Add a note to review the VEGA dashboard PR",
    fallbackParams: { text: { type: "string", description: "Note text" } },
  },
  list_notes: { category: "Memory & Notes", example: "List my open notes" },
  complete_note: {
    category: "Memory & Notes",
    example: "Mark note #1 as done",
    fallbackParams: { id: { type: "integer", description: "Note number" } },
  },
  run_shell: {
    category: "Execution",
    example: "Run a shell command to show my current git branch",
    fallbackParams: { command: { type: "string", description: "zsh command" } },
  },
  escalate_to_expert: {
    category: "Cloud Intelligence",
    example: "/think Compare WebSockets vs SSE for a local AI assistant dashboard",
    fallbackParams: { task: { type: "string", description: "Task with full context" } },
  },
};

const ORDER: SkillCategory[] = ["Mac Control", "Memory & Notes", "Execution", "Cloud Intelligence"];

export function Skills({ vega }: { vega: Vega }) {
  const [tools, setTools] = useState<ToolSpec[] | null>(null);
  const [query, setQuery] = useState("");
  const [activeCat, setActiveCat] = useState<SkillCategory | "All">("All");

  useEffect(() => {
    api<ToolSpec[]>("/api/tools")
      .then(setTools)
      .catch(() => setTools([]));
  }, []);

  const grouped = useMemo(() => {
    if (!tools) return [];
    const q = query.trim().toLowerCase();
    const map = new Map<SkillCategory, ToolSpec[]>();
    for (const cat of ORDER) map.set(cat, []);
    for (const t of tools) {
      const cat = SKILL_META[t.name]?.category ?? "Mac Control";
      if (activeCat !== "All" && cat !== activeCat) continue;
      if (q && !t.name.toLowerCase().includes(q) && !t.description.toLowerCase().includes(q)) continue;
      map.get(cat)!.push(t);
    }
    return ORDER.map((cat) => ({ cat, items: map.get(cat) ?? [] })).filter((g) => g.items.length > 0);
  }, [tools, query, activeCat]);

  return (
    <div className="subpage">
      <header className="page-head">
        <div>
          <p className="label" style={{ margin: "0 0 6px" }}>
            Local &amp; cloud toolbox
          </p>
          <h1>Skills</h1>
        </div>
        <div className="chips">
          <span className="chip">
            <span className="dot" />
            {tools?.length ?? 0} capabilities active
          </span>
        </div>
      </header>

      <div className="toolbar">
        <div className="search-box">
          <Search size={15} />
          <input
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            placeholder="Search tools by name or description…"
            aria-label="Search skills"
          />
        </div>
        <div className="filter-pills" role="group" aria-label="Filter by category">
          {(["All", ...ORDER] as const).map((cat) => (
            <button
              key={cat}
              type="button"
              className={`filter-pill ${activeCat === cat ? "active" : ""}`}
              onClick={() => setActiveCat(cat)}
            >
              {cat}
            </button>
          ))}
        </div>
      </div>

      {tools === null ? (
        <section className="card">
          <div className="skeleton-lines">
            <div className="skel" />
            <div className="skel short" />
          </div>
        </section>
      ) : grouped.length === 0 ? (
        <section className="card">
          <p className="empty">No skills match your search.</p>
        </section>
      ) : (
        <div className="skill-sections">
          {grouped.map(({ cat, items }) => (
            <section key={cat} className="skill-section">
              <div className="skill-section-head">
                <h2>{cat}</h2>
                <span className="label">
                  {items.length} {items.length === 1 ? "tool" : "tools"}
                </span>
              </div>
              <div className="skill-grid">
                {items.map((t) => {
                  const IconComp = toolIcon(t.name);
                  const meta = SKILL_META[t.name];
                  const params = Object.entries(t.params ?? meta?.fallbackParams ?? {});
                  const isCloud = t.name === "escalate_to_expert";
                  const example = meta?.example ?? `Use ${t.name.replaceAll("_", " ")}`;
                  return (
                    <article key={t.name} className={`card skill-card ${isCloud ? "is-cloud" : ""}`}>
                      <div className="skill-top">
                        <span className={`skill-ico ${isCloud ? "ember" : ""}`}>
                          <IconComp size={17} />
                        </span>
                        <div className="skill-badges">
                          {t.needs_confirm && (
                            <span className="pill">
                              <span className="row-inline">
                                <Lock size={11} /> asks first
                              </span>
                            </span>
                          )}
                          {isCloud && (
                            <span className="pill">
                              <span className="row-inline">
                                <Sparkles size={11} /> cloud
                              </span>
                            </span>
                          )}
                        </div>
                      </div>

                      <div className="skill-info">
                        <h3 className="mono">{t.name}</h3>
                        <p>{t.description}</p>
                      </div>

                      {params.length > 0 && (
                        <div className="param-list">
                          {params.map(([k, p]) => (
                            <span key={k} className="param-badge mono" title={p.description}>
                              {k}: <em>{p.type}</em>
                            </span>
                          ))}
                        </div>
                      )}

                      <div className="skill-example">“{example}”</div>

                      <div className="skill-foot">
                        <button
                          type="button"
                          className="btn subtle-btn skill-try"
                          onClick={() => vega.seedPrompt(example)}
                        >
                          <Play size={12} /> Try in chat
                        </button>
                      </div>
                    </article>
                  );
                })}
              </div>
            </section>
          ))}
        </div>
      )}
    </div>
  );
}
