import {
  Bar,
  BarChart,
  CartesianGrid,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import type { ItemMetric, TopItemRow } from "../types";

interface TopItemsChartProps {
  data: TopItemRow[];
  metric: ItemMetric;
  onMetricChange: (metric: ItemMetric) => void;
}

export function TopItemsChart({ data, metric, onMetricChange }: TopItemsChartProps) {
  return (
    <div className="chart-box" role="region" aria-label="Top 10 items">
      <div className="sub-toolbar">
        <div className="segmented" role="group" aria-label="Top items metric">
          <button
            type="button"
            className={metric === "revenue" ? "active" : ""}
            onClick={() => onMetricChange("revenue")}
          >
            By Revenue
          </button>
          <button
            type="button"
            className={metric === "qty" ? "active" : ""}
            onClick={() => onMetricChange("qty")}
          >
            By Qty
          </button>
        </div>
      </div>
      {data.length === 0 ? (
        <div className="empty-state">No items for the selected filters.</div>
      ) : (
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
              tickFormatter={(v: number) =>
                metric === "revenue" ? `₹${(v / 1000).toFixed(0)}k` : v.toLocaleString("en-IN")
              }
            />
            <YAxis type="category" dataKey="item_name" width={140} tick={{ fontSize: 11 }} />
            <Tooltip
              formatter={(value) =>
                metric === "revenue"
                  ? `₹${Number(value ?? 0).toLocaleString("en-IN")}`
                  : Number(value ?? 0).toLocaleString("en-IN")
              }
            />
            <Bar
              dataKey={metric}
              name={metric === "revenue" ? "Revenue" : "Quantity"}
              fill="#009E73"
              radius={[0, 4, 4, 0]}
            />
          </BarChart>
        </ResponsiveContainer>
      )}
    </div>
  );
}
