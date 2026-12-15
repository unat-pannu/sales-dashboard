import { useEffect, useState } from "react";
import { API_URL, getHealth } from "./api";

type State =
  | { kind: "loading" }
  | { kind: "ok"; db: string }
  | { kind: "error"; message: string };

export default function App() {
  const [state, setState] = useState<State>({ kind: "loading" });
  const [slow, setSlow] = useState(false);

  useEffect(() => {
    const timer = setTimeout(() => setSlow(true), 3000);
    getHealth()
      .then((h) => setState({ kind: "ok", db: h.db }))
      .catch((e: Error) => setState({ kind: "error", message: e.message }))
      .finally(() => clearTimeout(timer));
    return () => clearTimeout(timer);
  }, []);

  return (
    <main style={{ fontFamily: "system-ui, sans-serif", maxWidth: 640, margin: "3rem auto", padding: "0 1rem" }}>
      <h1>Burger Town · Sales Analytics</h1>
      <p>Phase 0: hello-world deploy check.</p>
      <p>API: <code>{API_URL}</code></p>
      {state.kind === "loading" && (
        <p>{slow ? "Waking the server (free tier), this can take up to a minute…" : "Checking API…"}</p>
      )}
      {state.kind === "ok" && <p>✅ API reachable. Database status: <strong>{state.db}</strong></p>}
      {state.kind === "error" && <p>❌ Could not reach the API: {state.message}</p>}
    </main>
  );
}
