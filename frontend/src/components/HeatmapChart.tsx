import type { HeatmapCell } from "../types";

const DAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"];

export function HeatmapChart({ data }: { data: HeatmapCell[] }) {
  const maxOrders = Math.max(1, ...data.map((d) => d.orders));
  const lookup = new Map(data.map((d) => [`${d.dow}-${d.hour}`, d]));
  const hours = Array.from({ length: 24 }, (_, i) => i);

  return (
    <section className="card" role="region" aria-label="Peak hours heatmap">
      <div className="card-header">
        <h2>Weekday × Hour Heatmap (Orders)</h2>
      </div>
      <div className="heatmap-scroll">
        <div className="heatmap-grid" role="table" aria-label="Orders by weekday and hour">
          <div className="hm-corner" />
          {hours.map((h) => (
            <div key={h} className="hm-hour">
              {h}
            </div>
          ))}
          {DAYS.map((day, dow) => (
            <div key={day} className="hm-row">
              <div className="hm-day">{day}</div>
              {hours.map((h) => {
                const cell = lookup.get(`${dow}-${h}`);
                const orders = cell?.orders ?? 0;
                const intensity = orders === 0 ? 0 : 0.15 + 0.85 * (orders / maxOrders);
                return (
                  <div
                    key={h}
                    className="hm-cell"
                    style={{
                      backgroundColor:
                        orders === 0 ? "#f1f5f9" : `rgba(0, 114, 178, ${intensity.toFixed(2)})`,
                      color: intensity > 0.55 ? "#fff" : "#0f172a",
                    }}
                    title={`${day} ${String(h).padStart(2, "0")}:00 — ${orders.toLocaleString("en-IN")} orders`}
                  >
                    {orders > 0 ? orders : ""}
                  </div>
                );
              })}
            </div>
          ))}
        </div>
      </div>
    </section>
  );
}
