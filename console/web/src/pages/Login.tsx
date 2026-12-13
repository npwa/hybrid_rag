import { useState } from "react";
import { ApiError, api } from "../api";

const MESSAGES: Record<number, string> = {
  401: "Wrong user name or password.",
  429: "Too many failed attempts. Try again in a few minutes.",
};

export function Login({ onDone }: { onDone: () => void }) {
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    setBusy(true); setError(null);
    try {
      await api.login(username.trim(), password);
      setPassword("");
      onDone();
    } catch (err) {
      setError(err instanceof ApiError ? (MESSAGES[err.status] ?? "Login failed.") : "Cannot reach the server.");
    } finally { setBusy(false); }
  };

  return (
    <div className="app">
      <header className="top"><h1>Hybrid RAG console</h1></header>
      <main>
        <section className="card login" aria-labelledby="h-login">
          <h2 id="h-login">Log in</h2>
          <form onSubmit={submit}>
            <label>User name
              <input name="username" autoComplete="username" autoCapitalize="none" spellCheck={false} required value={username}
                     onChange={(e) => setUsername(e.target.value)} />
            </label>
            <label>Password
              <input name="password" type="password" autoComplete="current-password" required value={password}
                     onChange={(e) => setPassword(e.target.value)} />
            </label>
            {error && <p className="error" role="alert">{error}</p>}
            <button type="submit" disabled={busy || !username || !password}>{busy ? "Logging in…" : "Log in"}</button>
          </form>
        </section>
      </main>
    </div>
  );
}
