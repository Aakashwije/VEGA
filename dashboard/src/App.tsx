import { useEffect, useState } from "react";
import { Icon, Logo } from "./components/ui";
import { Home } from "./pages/Home";
import { History, Memory, Skills } from "./pages/Other";
import { useVega } from "./vega";

const PAGES = [
  { id: "home", label: "Home", icon: Icon.home },
  { id: "conversations", label: "Conversations", icon: Icon.chat },
  { id: "memory", label: "Memory", icon: Icon.memory },
  { id: "skills", label: "Skills", icon: Icon.skills },
] as const;
type PageId = (typeof PAGES)[number]["id"];

const pageFromHash = (): PageId => {
  const id = location.hash.slice(2);
  return (PAGES.some((p) => p.id === id) ? id : "home") as PageId;
};

export default function App() {
  const vega = useVega();
  const [page, setPage] = useState<PageId>(pageFromHash);

  useEffect(() => {
    const on = () => setPage(pageFromHash());
    window.addEventListener("hashchange", on);
    return () => window.removeEventListener("hashchange", on);
  }, []);

  useEffect(() => {
    document.title = vega.approvals.length ? `(${vega.approvals.length}) VEGA needs you` : "VEGA";
  }, [vega.approvals.length]);

  return (
    <div className="shell">
      <nav className="sidebar" aria-label="Main">
        <a href="#/home" className="brand"><Logo /><span>VEGA</span></a>
        <div className="nav">
          {PAGES.map((p) => (
            <a key={p.id} href={`#/${p.id}`} aria-current={page === p.id ? "page" : undefined}>
              <p.icon />{p.label}
              {p.id === "home" && vega.approvals.length > 0 && <span className="count">{vega.approvals.length}</span>}
            </a>
          ))}
        </div>
        <div className="engine-card">
          <div className="row"><span className={`dot ${vega.connected ? "" : "off"}`} />Local · {vega.status?.local_model ?? "—"}</div>
          <div className="row"><span className={`dot ${vega.status?.cloud_model ? "ember" : "off"}`} />Cloud · {vega.status?.cloud_model ?? "not configured"}</div>
          <div className="row"><span className={`dot ${vega.voice && vega.voice.state !== "off" ? "" : "off"}`} />Voice · {vega.voice?.tts ?? "—"}</div>
        </div>
      </nav>
      <main className="main">
        {!vega.connected && (
          <div className="banner" role="status">
            Can't reach VEGA Core. Start it with <code className="mono">cd core && ../.venv/bin/python -m vega</code>. Retrying…
          </div>
        )}
        {page === "home" && <Home vega={vega} />}
        {page === "conversations" && <History vega={vega} />}
        {page === "memory" && <Memory />}
        {page === "skills" && <Skills />}
      </main>
    </div>
  );
}
