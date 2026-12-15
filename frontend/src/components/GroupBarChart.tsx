import {
  Bar,
  BarChart,
  CartesianGrid,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import type { BreakdownRow } from "../types";

export function GroupBarChart({ data }: { data: BreakdownRow[] }) {
  return (
    <section className="card" aria-label="Revenue by Group">
      <div className="card-header">
        <h2>Revenue by Group</h2>
      </div>
      {data.length === 0 ? (
        <div className="empty-state">No group data for the selected filters.</div>
      ) : (
        <div className="chart-box">
          <ResponsiveContainer width="100%" height={260}>
            <BarChart data={data} margin={{ top: 8, right: 16, left: 8, bottom: 4 }}>
              <CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" />
              <XAxis dataKey="name" tick={{ fontSize: 11 }} />
              <YAxis
                tick={{ fontSize: 11 }}
                tickFormatter={(v: number) => `₹${(v / 100000).toFixed(0)}L`}
              />
              <Tooltip
                formatter={(value) => `₹${Number(value ?? 0).toLocaleString("en-IN")}`}
              />
              <Bar dataKey="revenue" name="Revenue" fill="#0072B2" radius={[4, 4, 0, 0]} />
            </BarChart>
          </ResponsiveContainer>
        </div>
      )}
    </section>
  );
}
