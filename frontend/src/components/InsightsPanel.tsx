import type { InsightsResponse } from "../types";

export function InsightsPanel({
  data,
  loading,
}: {
  data?: InsightsResponse;
  loading: boolean;
}) {
  return (
    <section className="card" role="region" aria-label="Automated insights" style={{ marginBottom: "1rem" }}>
      <div className="card-header">
        <h2>Key Insights</h2>
        {data && (
          <span className="muted small">
            {data.ai_generated ? "AI-generated" : "Rules-based summary"}
          </span>
        )}
      </div>
      {loading ? (
        <div className="skeleton" />
      ) : !data || data.insights.length === 0 ? (
        <div className="empty-state">No insights available for the current filters.</div>
      ) : (
        <ul style={{ margin: 0, paddingLeft: "1.25rem", display: "grid", gap: "0.4rem" }}>
          {data.insights.map((line, idx) => (
            <li key={idx}>{line}</li>
          ))}
        </ul>
      )}
    </section>
  );
}
