import {
  CartesianGrid,
  Legend,
  Line,
  LineChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import type { TrendGrain, TrendPoint } from "../types";

interface TrendChartProps {
  data: TrendPoint[];
  grain: TrendGrain;
  onGrainChange: (grain: TrendGrain) => void;
}

export function TrendChart({ data, grain, onGrainChange }: TrendChartProps) {
  const hasPartial = data.some((d) => d.partial);

  return (
    <section className="card" aria-label="Revenue and orders trend">
      <div className="card-header">
        <div>
          <h2>Revenue &amp; Orders Trend</h2>
          {hasPartial && (
            <p className="muted small">
              Hollow/amber points indicate partial periods (June 2025 starts 17th; June 2026 ends 16th).
            </p>
          )}
        </div>
        <div className="segmented" role="group" aria-label="Trend granularity">
          {(["day", "week", "month"] as const).map((g) => (
            <button
              key={g}
              type="button"
              className={grain === g ? "active" : ""}
              onClick={() => onGrainChange(g)}
            >
              {g[0].toUpperCase() + g.slice(1)}
            </button>
          ))}
        </div>
      </div>

      {data.length === 0 ? (
        <div className="empty-state">No trend data for the selected filters.</div>
      ) : (
        <div className="chart-box">
          <ResponsiveContainer width="100%" height={280}>
            <LineChart data={data} margin={{ top: 8, right: 16, left: 8, bottom: 4 }}>
              <CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" />
              <XAxis dataKey="period" tick={{ fontSize: 11 }} minTickGap={24} />
              <YAxis
                yAxisId="rev"
                tick={{ fontSize: 11 }}
                tickFormatter={(v: number) => `₹${(v / 1000).toFixed(0)}k`}
              />
              <YAxis yAxisId="ord" orientation="right" tick={{ fontSize: 11 }} />
              <Tooltip
                formatter={(value, name) =>
                  name === "Revenue"
                    ? `₹${Number(value ?? 0).toLocaleString("en-IN")}`
                    : Number(value ?? 0).toLocaleString("en-IN")
                }
                labelFormatter={(label, payload) => {
                  const pt = payload?.[0]?.payload as TrendPoint | undefined;
                  return pt?.partial ? `${String(label ?? "")} (Partial period)` : String(label ?? "");
                }}
              />
              <Legend />
              <Line
                yAxisId="rev"
                type="monotone"
                dataKey="revenue"
                name="Revenue"
                stroke="#0072B2"
                strokeWidth={2}
                dot={(props) => {
                  const pt = props.payload as TrendPoint;
                  if (!pt.partial) return <span key={props.index} />;
                  return (
                    <circle
                      key={props.index}
                      cx={props.cx}
                      cy={props.cy}
                      r={5}
                      fill="#fff"
                      stroke="#E69F00"
                      strokeWidth={2.5}
                    />
                  );
                }}
              />
              <Line
                yAxisId="ord"
                type="monotone"
                dataKey="orders"
                name="Orders"
                stroke="#D55E00"
                strokeWidth={2}
                dot={false}
              />
            </LineChart>
          </ResponsiveContainer>
        </div>
      )}
    </section>
  );
}
