import { useState } from "react";
import { ApiError, api } from "../api";
import type { MainAnswer } from "../api";
import { useLoad } from "../hooks";
import { fmtTime } from "../format";

const MAX = 1000;

function Sources({ names }: { names: string[] }) {
  if (!names.length) return null;
  return (
    <div className="sources">
      <h3>Sources</h3>
      <ul>{names.map((n) => <li key={n}><code>{n}</code></li>)}</ul>
    </div>
  );
}

export function Main() {
  const [query, setQuery] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [result, setResult] = useState<(MainAnswer & { query: string }) | null>(null);
  const history = useLoad(api.mainHistory, []);

  const ask = async (e: React.FormEvent) => {
    e.preventDefault();
    const q = query.trim();
    if (!q || busy) return;
    setBusy(true); setError(null);
    try {
      const r = await api.mainAsk(q);
      setResult({ ...r, query: q });
      if (!r.error) { setQuery(""); history.reload(); }
    } catch (err) {
      setResult(null);
      setError(err instanceof ApiError && err.status === 429 ? "Your previous question is still running. Wait for it to finish."
        : err instanceof ApiError && err.status === 401 ? "Your session has ended. Reload the page to log in again."
        : "That question could not be sent. Try again.");
    } finally { setBusy(false); }
  };

  return (
    <>
      <section className="card" aria-labelledby="h-ask">
        <h2 id="h-ask">Ask a question</h2>
        <form onSubmit={ask} className="askform">
          <label>Your question
            <textarea rows={3} maxLength={MAX} value={query} disabled={busy} onChange={(e) => setQuery(e.target.value)}
                      onKeyDown={(e) => { if (e.key === "Enter" && (e.ctrlKey || e.metaKey)) ask(e as unknown as React.FormEvent); }} />
          </label>
          <div className="row">
            <button type="submit" disabled={busy || !query.trim()}>{busy ? "Asking…" : "Ask"}</button>
            <span className="muted">{query.length}/{MAX} · Ctrl+Enter sends</span>
          </div>
        </form>
        {error && <p className="error" role="alert">{error}</p>}
        {busy && <p className="muted" aria-live="polite">Looking through the documents you may see…</p>}
        {result && (
          <div className="answer" aria-live="polite">
            <h3>Answer</h3>
            {result.general_knowledge && <p className="pill neutral">General knowledge, not from your documents</p>}
            <p className={result.error ? "error" : ""} style={{ whiteSpace: "pre-wrap" }}>{result.answer}</p>
            <Sources names={result.sources} />
          </div>
        )}
      </section>
      <section className="card" aria-labelledby="h-hist">
        <h2 id="h-hist">Your earlier questions</h2>
        {history.error && <p className="error" role="alert">Could not load your history: {history.error}</p>}
        {history.data && history.data.items.length === 0 && <p className="muted">Nothing yet.</p>}
        {history.data?.items.map((h) => (
          <details key={h.ts + h.query} className="hist">
            <summary><span className="muted">{fmtTime(h.ts)}</span> {h.query}</summary>
            <p style={{ whiteSpace: "pre-wrap" }}>{h.answer}</p>
            <Sources names={h.sources} />
          </details>
        ))}
      </section>
    </>
  );
}
