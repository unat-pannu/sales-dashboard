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

export function OutletBarChart({ data }: { data: BreakdownRow[] }) {
  return (
    <section className="card" role="region" aria-label="Outlet comparison">
      <div className="card-header">
        <h2>Outlet Comparison</h2>
      </div>
      {data.length === 0 ? (
        <div className="empty-state">No outlet data for the selected filters.</div>
      ) : (
        <div className="chart-box">
          <ResponsiveContainer width="100%" height={260}>
            <BarChart
              data={data}
              layout="vertical"
              margin={{ top: 4, right: 16, left: 16, bottom: 4 }}
            >
              <CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" />
              <XAxis
                type="number"
                tick={{ fontSize: 11 }}
                tickFormatter={(v: number) => `₹${(v / 100000).toFixed(0)}L`}
              />
              <YAxis type="category" dataKey="name" width={100} tick={{ fontSize: 11 }} />
              <Tooltip
                formatter={(value) => `₹${Number(value ?? 0).toLocaleString("en-IN")}`}
              />
              <Bar dataKey="revenue" name="Revenue" fill="#CC79A7" radius={[0, 4, 4, 0]} />
            </BarChart>
          </ResponsiveContainer>
        </div>
      )}
    </section>
  );
}
