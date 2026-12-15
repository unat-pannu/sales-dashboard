import { useInfiniteQuery, useQuery } from "@tanstack/react-query";
import { lazy, Suspense, useEffect, useMemo, useState } from "react";
import {
  ApiError,
  fetchBreakdown,
  fetchFilters,
  fetchKpis,
  fetchRecords,
  fetchTrend,
  getStoredAccessKey,
  setStoredAccessKey,
} from "./api";
import { AccessGate } from "./components/AccessGate";
import { FilterBar } from "./components/FilterBar";
import { KpiCards } from "./components/KpiCards";
import { RecordsTable } from "./components/RecordsTable";
import { useDebouncedValue } from "./hooks/useDebouncedValue";
import type { FiltersResponse, SalesFilters, TrendGrain } from "./types";

const TrendChart = lazy(() =>
  import("./components/TrendChart").then((m) => ({ default: m.TrendChart })),
);
const GroupBarChart = lazy(() =>
  import("./components/GroupBarChart").then((m) => ({ default: m.GroupBarChart })),
);
const OrderTypeDonut = lazy(() =>
  import("./components/OrderTypeDonut").then((m) => ({ default: m.OrderTypeDonut })),
);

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
  const [filters, setFilters] = useState<SalesFilters>(() => makeDefaultFilters());
  const [grain, setGrain] = useState<TrendGrain>("day");
  const [waking, setWaking] = useState(false);

  useEffect(() => {
    if (urlKey) {
      setStoredAccessKey(urlKey);
    }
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
    enabled: ready,
  });

  const orderTypeQuery = useQuery({
    queryKey: ["breakdown", "order_type", debouncedFilters],
    queryFn: () => fetchBreakdown(debouncedFilters, "order_type"),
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
    groupQuery.isLoading ||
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
    kpisQuery.error || trendQuery.error || groupQuery.error || orderTypeQuery.error;
  const recordRows = recordsQuery.data?.pages.flatMap((p) => p.data) ?? [];
  const hasMoreRecords = Boolean(recordsQuery.hasNextPage);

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
              void groupQuery.refetch();
              void orderTypeQuery.refetch();
            }}
          >
            Retry
          </button>
        </div>
      )}

      {options && (
        <FilterBar
          options={options}
          filters={filters}
          onChange={setFilters}
          onReset={() => setFilters(makeDefaultFilters(options))}
        />
      )}

      <KpiCards data={kpisQuery.data} loading={kpisQuery.isLoading} />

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

        <Suspense fallback={<div className="card skeleton table-skeleton" />}>
          {groupQuery.isLoading ? (
            <div className="card skeleton table-skeleton" />
          ) : (
            <GroupBarChart data={groupQuery.data?.data ?? []} />
          )}
        </Suspense>

        <Suspense fallback={<div className="card skeleton table-skeleton" />}>
          {orderTypeQuery.isLoading ? (
            <div className="card skeleton table-skeleton" />
          ) : (
            <OrderTypeDonut data={orderTypeQuery.data?.data ?? []} />
          )}
        </Suspense>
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
