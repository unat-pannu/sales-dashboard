import { useState, type FormEvent } from "react";

interface AccessGateProps {
  initialKey?: string;
  loading: boolean;
  error: string | null;
  onSubmit: (key: string) => void;
}

export function AccessGate({ initialKey = "", loading, error, onSubmit }: AccessGateProps) {
  const [value, setValue] = useState(initialKey);

  const handleSubmit = (e: FormEvent) => {
    e.preventDefault();
    onSubmit(value.trim());
  };

  return (
    <main className="gate-shell">
      <section className="gate-card" aria-label="Access key authentication">
        <h1>Burger Town — Sales Analytics</h1>
        <p className="muted">Enter the demo access key to view the dashboard.</p>
        <form onSubmit={handleSubmit} className="gate-form">
          <label htmlFor="access-key-input">Access Key</label>
          <input
            id="access-key-input"
            type="password"
            value={value}
            onChange={(e) => setValue(e.target.value)}
            placeholder="Enter access key"
            autoComplete="off"
            required
          />
          <button type="submit" disabled={loading || !value.trim()}>
            {loading ? "Verifying…" : "Unlock Dashboard"}
          </button>
        </form>
        {error && (
          <p className="error-text" role="alert">
            {error}
          </p>
        )}
      </section>
    </main>
  );
}
