import type { RecordRow } from "../types";

interface RecordsTableProps {
  rows: RecordRow[];
  loading: boolean;
  loadingMore: boolean;
  hasMore: boolean;
  onLoadMore: () => void;
}

export function RecordsTable({
  rows,
  loading,
  loadingMore,
  hasMore,
  onLoadMore,
}: RecordsTableProps) {
  return (
    <section className="card" aria-label="Line item records">
      <div className="card-header">
        <h2>Line-Item Records</h2>
        <span className="muted small">Showing {rows.length.toLocaleString("en-IN")} rows</span>
      </div>

      {loading ? (
        <div className="skeleton table-skeleton" />
      ) : rows.length === 0 ? (
        <div className="empty-state">No records match the current filters.</div>
      ) : (
        <>
          <div className="table-scroll">
            <table>
              <thead>
                <tr>
                  <th>Bill</th>
                  <th>Datetime</th>
                  <th>Outlet</th>
                  <th>Group</th>
                  <th>Item</th>
                  <th>Type</th>
                  <th>Settlement</th>
                  <th className="num">Price</th>
                  <th className="num">Qty</th>
                  <th className="num">Revenue</th>
                </tr>
              </thead>
              <tbody>
                {rows.map((r) => (
                  <tr key={r.line_id}>
                    <td>{r.bill_no}</td>
                    <td>{r.order_datetime}</td>
                    <td>{r.outlet_name}</td>
                    <td>{r.group_name}</td>
                    <td>{r.item_name}</td>
                    <td>{r.order_type}</td>
                    <td>{r.settlement}</td>
                    <td className="num">₹{r.price.toFixed(2)}</td>
                    <td className="num">{r.quantity}</td>
                    <td className="num">₹{r.line_revenue.toFixed(2)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          {hasMore && (
            <div className="table-footer">
              <button type="button" onClick={onLoadMore} disabled={loadingMore}>
                {loadingMore ? "Loading…" : "Load more"}
              </button>
            </div>
          )}
        </>
      )}
    </section>
  );
}
