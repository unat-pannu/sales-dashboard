import type { KpisResponse } from "../types";

interface KpiCardsProps {
  data?: KpisResponse;
  loading: boolean;
}

const fmtCurrency = (n: number) =>
  `₹${n.toLocaleString("en-IN", { maximumFractionDigits: 0 })}`;

const fmtDecimalCurrency = (n: number) =>
  `₹${n.toLocaleString("en-IN", { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`;

function DeltaBadge({ delta }: { delta: number | null | undefined }) {
  if (delta === null || delta === undefined) {
    return <span className="delta muted">vs prior: —</span>;
  }
  const cls = delta >= 0 ? "delta delta-up" : "delta delta-down";
  const sign = delta >= 0 ? "+" : "";
  return (
    <span className={cls}>
      {sign}
      {delta.toFixed(1)}% vs prior
    </span>
  );
}

export function KpiCards({ data, loading }: KpiCardsProps) {
  if (loading || !data) {
    return (
      <section className="kpi-grid" aria-label="Key metrics loading">
        {Array.from({ length: 5 }).map((_, i) => (
          <div key={i} className="kpi-card skeleton" />
        ))}
      </section>
    );
  }

  const { current, deltas } = data;
  const cards = [
    {
      label: "Total Records",
      value: current.records.toLocaleString("en-IN"),
      delta: deltas.records,
    },
    {
      label: "Revenue",
      value: fmtCurrency(current.revenue),
      delta: deltas.revenue,
    },
    {
      label: "Orders",
      value: current.orders.toLocaleString("en-IN"),
      delta: deltas.orders,
    },
    {
      label: "AOV",
      value: fmtDecimalCurrency(current.aov),
      delta: deltas.aov,
      hint: `Excl. free-only bills: ${fmtDecimalCurrency(current.aov_excl_free_only_bills)}`,
    },
    {
      label: "Items / Order",
      value: current.items_per_order.toFixed(2),
      delta: deltas.items_per_order,
    },
  ];

  return (
    <section className="kpi-grid" aria-label="Key performance indicators">
      {cards.map((card) => (
        <article key={card.label} className="kpi-card" title={card.hint}>
          <div className="kpi-label">{card.label}</div>
          <div className="kpi-value">{card.value}</div>
          <DeltaBadge delta={card.delta} />
          {card.hint && <div className="kpi-hint">{card.hint}</div>}
        </article>
      ))}
    </section>
  );
}
