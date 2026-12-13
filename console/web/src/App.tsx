import { useCallback, useEffect, useState } from "react";
import { api } from "./api";
import type { Me } from "./api";
import { useLoad } from "./hooks";
import { StatusHeader } from "./components/StatusHeader";
import { IndexHealth } from "./pages/IndexHealth";
import { QueryAnalytics } from "./pages/QueryAnalytics";
import { ToolCalls } from "./pages/ToolCalls";
import { QueryExplorer } from "./pages/QueryExplorer";
import { Login } from "./pages/Login";
import { Main } from "./pages/Main";

const OPERATOR_PAGES = [
  { id: "index", label: "Index health" },
  { id: "explorer", label: "Query explorer" },
  { id: "tools", label: "Tool-call monitor" },
  { id: "analytics", label: "Query analytics" },
] as const;
type PageId = "main" | (typeof OPERATOR_PAGES)[number]["id"];

/** `me` is null when the console has no login (single-user mode): the original pages only, no Main tab. */
function Console({ me, onLogout }: { me: Me | null; onLogout: () => void }) {
  const operator = me === null || me.operator;
  const pages: { id: PageId; label: string }[] = [
    ...(me ? [{ id: "main" as const, label: "Main" }] : []),
    ...(operator ? OPERATOR_PAGES : []),
  ];
  const fallback: PageId = pages[0].id;
  const fromHash = (): PageId => (pages.find((p) => `#/${p.id}` === window.location.hash)?.id ?? fallback);
  const [page, setPage] = useState<PageId>(fromHash());
  useEffect(() => {
    const on = () => setPage(fromHash());
    window.addEventListener("hashchange", on);
    return () => window.removeEventListener("hashchange", on);
  });
  const health = useLoad(() => (operator ? api.health() : Promise.resolve(null)), [operator], operator ? 30_000 : undefined);

  return (
    <div className="app">
      <header className="top">
        <h1>Hybrid RAG console</h1>
        <nav aria-label="Pages">
          {pages.map((p) => (
            <a key={p.id} href={`#/${p.id}`} aria-current={p.id === page ? "page" : undefined} className={p.id === page ? "active" : ""}>
              {p.label}
            </a>
          ))}
        </nav>
        {me && (
          <div className="who">
            <span className="muted">{me.user} ({me.roles.join(", ")})</span>
            <button type="button" onClick={onLogout}>Log out</button>
          </div>
        )}
      </header>
      {operator && <StatusHeader health={health.data} error={health.error} />}
      <main>
        {page === "main" && <Main />}
        {page === "index" && <IndexHealth health={health.data} />}
        {page === "explorer" && <QueryExplorer health={health.data} />}
        {page === "tools" && <ToolCalls />}
        {page === "analytics" && <QueryAnalytics />}
      </main>
      <footer>
        {operator ? `Read-only view. ${health.data?.demo ? "Showing synthetic demo data." : "Shows personal data: keep this page on this machine."}`
          : "You see answers from the documents your roles allow."}
      </footer>
    </div>
  );
}

type Auth = { state: "loading" } | { state: "none" } | { state: "login" } | { state: "in"; me: Me };

export function App() {
  const [auth, setAuth] = useState<Auth>({ state: "loading" });
  const check = useCallback(() => {
    api.session().then((s) => setAuth(!s.login ? { state: "none" } : s.me ? { state: "in", me: s.me } : { state: "login" }))
      .catch(() => setAuth({ state: "none" }));
  }, []);
  useEffect(check, [check]);
  const logout = () => { api.logout().finally(() => { window.location.hash = ""; setAuth({ state: "login" }); }); };

  if (auth.state === "loading") return <div className="app"><p className="muted" aria-busy="true">Loading…</p></div>;
  if (auth.state === "login") return <Login onDone={check} />;
  return <Console key={auth.state === "in" ? auth.me.user : "none"} me={auth.state === "in" ? auth.me : null} onLogout={logout} />;
}
