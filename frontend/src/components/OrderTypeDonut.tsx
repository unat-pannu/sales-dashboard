import { Cell, Legend, Pie, PieChart, ResponsiveContainer, Tooltip } from "recharts";
import type { BreakdownRow } from "../types";

const PALETTE = ["#0072B2", "#E69F00", "#009E73", "#CC79A7"];

export function OrderTypeDonut({ data }: { data: BreakdownRow[] }) {
  return (
    <section className="card" aria-label="Order type split">
      <div className="card-header">
        <h2>Order Type Split</h2>
      </div>
      {data.length === 0 ? (
        <div className="empty-state">No order type data for the selected filters.</div>
      ) : (
        <div className="chart-box">
          <ResponsiveContainer width="100%" height={260}>
            <PieChart>
              <Pie
                data={data}
                dataKey="revenue"
                nameKey="name"
                innerRadius={55}
                outerRadius={90}
                paddingAngle={3}
              >
                {data.map((entry, idx) => (
                  <Cell key={entry.id} fill={PALETTE[idx % PALETTE.length]} />
                ))}
              </Pie>
              <Tooltip
                formatter={(value) => `₹${Number(value ?? 0).toLocaleString("en-IN")}`}
              />
              <Legend />
            </PieChart>
          </ResponsiveContainer>
        </div>
      )}
    </section>
  );
}
