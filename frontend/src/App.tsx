import { useInfiniteQuery, useQuery } from "@tanstack/react-query";
import { lazy, Suspense, useEffect, useMemo, useState } from "react";
import {
  ApiError,
  buildFilterQuery,
  downloadExportCsv,
  fetchBreakdown,
  fetchFilters,
  fetchHeatmap,
  fetchInsights,
  fetchKpis,
  fetchRecords,
  fetchTopItems,
  fetchTrend,
  getStoredAccessKey,
  setStoredAccessKey,
} from "./api";
import { AccessGate } from "./components/AccessGate";
import { FilterBar } from "./components/FilterBar";
import { InsightsPanel } from "./components/InsightsPanel";
import { KpiCards } from "./components/KpiCards";
import { RecordsTable } from "./components/RecordsTable";
import { useDebouncedValue } from "./hooks/useDebouncedValue";
import type { FiltersResponse, ItemMetric, SalesFilters, TrendGrain } from "./types";

const TrendChart = lazy(() =>
  import("./components/TrendChart").then((m) => ({ default: m.TrendChart })),
);
const GroupBarChart = lazy(() =>
  import("./components/GroupBarChart").then((m) => ({ default: m.GroupBarChart })),
);
const TopItemsChart = lazy(() =>
  import("./components/TopItemsChart").then((m) => ({ default: m.TopItemsChart })),
);
const OrderTypeDonut = lazy(() =>
  import("./components/OrderTypeDonut").then((m) => ({ default: m.OrderTypeDonut })),
);
const OutletBarChart = lazy(() =>
  import("./components/OutletBarChart").then((m) => ({ default: m.OutletBarChart })),
);
const HeatmapChart = lazy(() =>
  import("./components/HeatmapChart").then((m) => ({ default: m.HeatmapChart })),
);

function parseIds(params: URLSearchParams, key: string): number[] {
  return params
    .getAll(key)
    .map((v) => Number(v))
    .filter((n) => Number.isInteger(n) && n > 0);
}

function readFiltersFromUrl(options?: FiltersResponse): SalesFilters {
  const params = new URLSearchParams(window.location.search);
  return {
    date_from: params.get("date_from") ?? options?.min_date ?? "",
    date_to: params.get("date_to") ?? options?.max_date ?? "",
    outlet_id: parseIds(params, "outlet_id"),
    group_id: parseIds(params, "group_id"),
    order_type_id: parseIds(params, "order_type_id"),
    settlement_id: parseIds(params, "settlement_id"),
  };
}

function makeDefaultFilters(options?: FiltersResponse): SalesFilters {
  return {
    date_from: options?.min_date ?? "",
    date_to: options?.max_date ?? "",
    outlet_id: [],
    group_id: [],
    order_type_id: [],
    settlement_id: [],
  };
}

export default function App() {
  const urlKey = useMemo(() => {
    const params = new URLSearchParams(window.location.search);
    return params.get("key")?.trim() ?? "";
  }, []);

  const [accessKey, setAccessKey] = useState<string>(() => urlKey || getStoredAccessKey());
  const [authError, setAuthError] = useState<string | null>(null);
  const [filters, setFilters] = useState<SalesFilters>(() => readFiltersFromUrl());
  const [grain, setGrain] = useState<TrendGrain>("day");
  const [catalogMode, setCatalogMode] = useState<"group" | "items">("group");
  const [itemMetric, setItemMetric] = useState<ItemMetric>("revenue");
  const [drawerOpen, setDrawerOpen] = useState(false);
  const [exporting, setExporting] = useState(false);
  const [waking, setWaking] = useState(false);

  useEffect(() => {
    if (urlKey) setStoredAccessKey(urlKey);
  }, [urlKey]);

  const filtersQuery = useQuery({
    queryKey: ["filters", accessKey],
    queryFn: () => fetchFilters(accessKey),
    enabled: Boolean(accessKey),
    retry: false,
  });

  useEffect(() => {
    if (filtersQuery.isSuccess) {
      setStoredAccessKey(accessKey);
      setAuthError(null);
      setFilters((prev) =>
        prev.date_from || prev.date_to ? prev : makeDefaultFilters(filtersQuery.data),
      );
    }
  }, [filtersQuery.isSuccess, filtersQuery.data, accessKey]);

  useEffect(() => {
    if (filtersQuery.error instanceof ApiError && filtersQuery.error.status === 401) {
      setAuthError("Invalid access key (401). Please check and try again.");
      setStoredAccessKey("");
      setAccessKey("");
    }
  }, [filtersQuery.error]);

  const debouncedFilters = useDebouncedValue(filters, 300);
  const ready = filtersQuery.isSuccess && Boolean(accessKey);

  // Sync filters to URL query string
  useEffect(() => {
    if (!ready) return;
    const qs = buildFilterQuery(debouncedFilters).toString();
    const nextUrl = qs ? `${window.location.pathname}?${qs}` : window.location.pathname;
    window.history.replaceState(null, "", nextUrl);
  }, [debouncedFilters, ready]);

  const kpisQuery = useQuery({
    queryKey: ["kpis", debouncedFilters],
    queryFn: () => fetchKpis(debouncedFilters),
    enabled: ready,
  });

  const trendQuery = useQuery({
    queryKey: ["trend", debouncedFilters, grain],
    queryFn: () => fetchTrend(debouncedFilters, grain),
    enabled: ready,
  });

  const groupQuery = useQuery({
    queryKey: ["breakdown", "group", debouncedFilters],
    queryFn: () => fetchBreakdown(debouncedFilters, "group"),
    enabled: ready && catalogMode === "group",
  });

  const topItemsQuery = useQuery({
    queryKey: ["top-items", debouncedFilters, itemMetric],
    queryFn: () => fetchTopItems(debouncedFilters, itemMetric, 10),
    enabled: ready && catalogMode === "items",
  });

  const orderTypeQuery = useQuery({
    queryKey: ["breakdown", "order_type", debouncedFilters],
    queryFn: () => fetchBreakdown(debouncedFilters, "order_type"),
    enabled: ready,
  });

  const outletQuery = useQuery({
    queryKey: ["breakdown", "outlet", debouncedFilters],
    queryFn: () => fetchBreakdown(debouncedFilters, "outlet"),
    enabled: ready,
  });

  const heatmapQuery = useQuery({
    queryKey: ["heatmap", debouncedFilters],
    queryFn: () => fetchHeatmap(debouncedFilters),
    enabled: ready,
  });

  const insightsQuery = useQuery({
    queryKey: ["insights", debouncedFilters],
    queryFn: () => fetchInsights(debouncedFilters),
    enabled: ready,
  });

  const recordsQuery = useInfiniteQuery({
    queryKey: ["records", debouncedFilters],
    queryFn: ({ pageParam }) => fetchRecords(debouncedFilters, pageParam, 50),
    initialPageParam: null as string | null,
    getNextPageParam: (lastPage) => (lastPage.has_more ? lastPage.next_cursor : undefined),
    enabled: ready,
  });

  const anyLoading =
    filtersQuery.isLoading ||
    kpisQuery.isLoading ||
    trendQuery.isLoading ||
    orderTypeQuery.isLoading;

  useEffect(() => {
    if (!anyLoading) {
      setWaking(false);
      return;
    }
    const timer = setTimeout(() => setWaking(true), 3000);
    return () => clearTimeout(timer);
  }, [anyLoading]);

  if (!accessKey || (!filtersQuery.isSuccess && filtersQuery.isError)) {
    const errMsg =
      authError ??
      (filtersQuery.error instanceof Error ? filtersQuery.error.message : null);
    return (
      <AccessGate
        initialKey={urlKey}
        loading={filtersQuery.isFetching}
        error={errMsg}
        onSubmit={(key) => {
          setAuthError(null);
          setAccessKey(key);
        }}
      />
    );
  }

  const options = filtersQuery.data;
  const firstError =
    kpisQuery.error || trendQuery.error || orderTypeQuery.error || outletQuery.error;
  const recordRows = recordsQuery.data?.pages.flatMap((p) => p.data) ?? [];
  const hasMoreRecords = Boolean(recordsQuery.hasNextPage);

  const handleExport = async () => {
    setExporting(true);
    try {
      await downloadExportCsv(debouncedFilters);
    } finally {
      setExporting(false);
    }
  };

  return (
    <div className="app-shell">
      <header className="app-header">
        <div>
          <h1>{options?.brand ?? "Burger Town"} — Sales Analytics</h1>
          {options?.min_date && options?.max_date && (
            <p className="muted small">
              Data range: {options.min_date} to {options.max_date}
            </p>
          )}
        </div>
        <div className="header-actions">
          <button type="button" className="btn-primary" onClick={handleExport} disabled={exporting}>
            {exporting ? "Exporting…" : "Export CSV"}
          </button>
          <button
            type="button"
            onClick={() => {
              setStoredAccessKey("");
              setAccessKey("");
            }}
          >
            Lock
          </button>
        </div>
      </header>

      {waking && (
        <div className="banner banner-warn" role="status">
          Waking the server (free tier)… this can take up to a minute on the first request.
        </div>
      )}

      {firstError && (
        <div className="banner banner-error" role="alert">
          <span>Failed to load dashboard data: {(firstError as Error).message}</span>
          <button
            type="button"
            onClick={() => {
              void kpisQuery.refetch();
              void trendQuery.refetch();
              void orderTypeQuery.refetch();
              void outletQuery.refetch();
            }}
          >
            Retry
          </button>
        </div>
      )}

      {options && (
        <>
          <button
            type="button"
            className="mobile-filter-toggle"
            aria-expanded={drawerOpen}
            onClick={() => setDrawerOpen((v) => !v)}
          >
            {drawerOpen ? "Hide Filters" : "Show Filters"}
          </button>
          <div className={drawerOpen ? "" : "filter-drawer-closed"}>
            <FilterBar
              options={options}
              filters={filters}
              onChange={setFilters}
              onReset={() => setFilters(makeDefaultFilters(options))}
            />
          </div>
        </>
      )}

      <KpiCards data={kpisQuery.data} loading={kpisQuery.isLoading} />

      <InsightsPanel data={insightsQuery.data} loading={insightsQuery.isLoading} />

      <div className="charts-grid">
        <div className="span-2">
          <Suspense fallback={<div className="card skeleton table-skeleton" />}>
            {trendQuery.isLoading ? (
              <div className="card skeleton table-skeleton" />
            ) : (
              <TrendChart
                data={trendQuery.data?.data ?? []}
                grain={grain}
                onGrainChange={setGrain}
              />
            )}
          </Suspense>
        </div>

        <section className="card" role="region" aria-label="Group and top items breakdown">
          <div className="card-header">
            <h2>{catalogMode === "group" ? "Revenue by Group" : "Top 10 Items"}</h2>
            <div className="segmented" role="group" aria-label="Breakdown mode">
              <button
                type="button"
                className={catalogMode === "group" ? "active" : ""}
                onClick={() => setCatalogMode("group")}
              >
                Groups
              </button>
              <button
                type="button"
                className={catalogMode === "items" ? "active" : ""}
                onClick={() => setCatalogMode("items")}
              >
                Top 10 Items
              </button>
            </div>
          </div>
          <Suspense fallback={<div className="skeleton table-skeleton" />}>
            {catalogMode === "group" ? (
              groupQuery.isLoading ? (
                <div className="skeleton table-skeleton" />
              ) : (
                <GroupBarChart data={groupQuery.data?.data ?? []} />
              )
            ) : topItemsQuery.isLoading ? (
              <div className="skeleton table-skeleton" />
            ) : (
              <TopItemsChart
                data={topItemsQuery.data?.data ?? []}
                metric={itemMetric}
                onMetricChange={setItemMetric}
              />
            )}
          </Suspense>
        </section>

        <Suspense fallback={<div className="card skeleton table-skeleton" />}>
          {orderTypeQuery.isLoading ? (
            <div className="card skeleton table-skeleton" />
          ) : (
            <OrderTypeDonut data={orderTypeQuery.data?.data ?? []} />
          )}
        </Suspense>

        <Suspense fallback={<div className="card skeleton table-skeleton" />}>
          {outletQuery.isLoading ? (
            <div className="card skeleton table-skeleton" />
          ) : (
            <OutletBarChart data={outletQuery.data?.data ?? []} />
          )}
        </Suspense>

        <div className="span-2">
          <Suspense fallback={<div className="card skeleton table-skeleton" />}>
            {heatmapQuery.isLoading ? (
              <div className="card skeleton table-skeleton" />
            ) : (
              <HeatmapChart data={heatmapQuery.data?.data ?? []} />
            )}
          </Suspense>
        </div>
      </div>

      <RecordsTable
        rows={recordRows}
        loading={recordsQuery.isLoading}
        loadingMore={recordsQuery.isFetchingNextPage}
        hasMore={hasMoreRecords}
        onLoadMore={() => {
          void recordsQuery.fetchNextPage();
        }}
      />
    </div>
  );
}
