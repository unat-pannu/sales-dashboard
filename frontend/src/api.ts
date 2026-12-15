import type {
  BreakdownBy,
  BreakdownResponse,
  FiltersResponse,
  HeatmapResponse,
  InsightsResponse,
  ItemMetric,
  KpisResponse,
  RecordsResponse,
  SalesFilters,
  TopItemsResponse,
  TrendGrain,
  TrendResponse,
} from "./types";

export const API_URL: string = import.meta.env.VITE_API_URL ?? "http://localhost:8000";
export const ACCESS_KEY_STORAGE = "bt_access_key";

export class ApiError extends Error {
  status: number;
  constructor(status: number, message: string) {
    super(message);
    this.status = status;
  }
}

export function getStoredAccessKey(): string {
  return sessionStorage.getItem(ACCESS_KEY_STORAGE) ?? "";
}

export function setStoredAccessKey(key: string): void {
  if (key) {
    sessionStorage.setItem(ACCESS_KEY_STORAGE, key);
  } else {
    sessionStorage.removeItem(ACCESS_KEY_STORAGE);
  }
}

export function buildFilterQuery(filters?: Partial<SalesFilters>): URLSearchParams {
  const params = new URLSearchParams();
  if (!filters) return params;
  if (filters.date_from) params.set("date_from", filters.date_from);
  if (filters.date_to) params.set("date_to", filters.date_to);
  for (const id of filters.outlet_id ?? []) params.append("outlet_id", String(id));
  for (const id of filters.group_id ?? []) params.append("group_id", String(id));
  for (const id of filters.order_type_id ?? []) params.append("order_type_id", String(id));
  for (const id of filters.settlement_id ?? []) params.append("settlement_id", String(id));
  return params;
}

async function apiGet<T>(path: string, accessKey?: string): Promise<T> {
  const key = accessKey ?? getStoredAccessKey();
  const res = await fetch(`${API_URL}${path}`, {
    headers: key ? { "X-Access-Key": key } : {},
  });
  if (!res.ok) {
    let detail = `HTTP ${res.status}`;
    try {
      const body = (await res.json()) as { detail?: string };
      if (body.detail) detail = body.detail;
    } catch {
      // ignore non-JSON error bodies
    }
    throw new ApiError(res.status, detail);
  }
  return res.json() as Promise<T>;
}

export function fetchFilters(accessKey?: string): Promise<FiltersResponse> {
  return apiGet<FiltersResponse>("/api/filters", accessKey);
}

export function fetchKpis(filters: SalesFilters): Promise<KpisResponse> {
  const qs = buildFilterQuery(filters).toString();
  return apiGet<KpisResponse>(`/api/kpis${qs ? `?${qs}` : ""}`);
}

export function fetchTrend(filters: SalesFilters, grain: TrendGrain): Promise<TrendResponse> {
  const params = buildFilterQuery(filters);
  params.set("grain", grain);
  return apiGet<TrendResponse>(`/api/trend?${params.toString()}`);
}

export function fetchBreakdown(filters: SalesFilters, by: BreakdownBy): Promise<BreakdownResponse> {
  const params = buildFilterQuery(filters);
  params.set("by", by);
  return apiGet<BreakdownResponse>(`/api/breakdown?${params.toString()}`);
}

export function fetchRecords(
  filters: SalesFilters,
  cursor: string | null,
  size = 50,
): Promise<RecordsResponse> {
  const params = buildFilterQuery(filters);
  params.set("size", String(size));
  if (cursor) params.set("cursor", cursor);
  return apiGet<RecordsResponse>(`/api/records?${params.toString()}`);
}

export function fetchTopItems(
  filters: SalesFilters,
  metric: ItemMetric = "revenue",
  limit = 10,
): Promise<TopItemsResponse> {
  const params = buildFilterQuery(filters);
  params.set("metric", metric);
  params.set("limit", String(limit));
  return apiGet<TopItemsResponse>(`/api/top-items?${params.toString()}`);
}

export function fetchHeatmap(filters: SalesFilters): Promise<HeatmapResponse> {
  const qs = buildFilterQuery(filters).toString();
  return apiGet<HeatmapResponse>(`/api/heatmap${qs ? `?${qs}` : ""}`);
}

export function fetchInsights(filters: SalesFilters): Promise<InsightsResponse> {
  const qs = buildFilterQuery(filters).toString();
  return apiGet<InsightsResponse>(`/api/insights${qs ? `?${qs}` : ""}`);
}

export async function downloadExportCsv(filters: SalesFilters): Promise<void> {
  const key = getStoredAccessKey();
  const qs = buildFilterQuery(filters).toString();
  const res = await fetch(`${API_URL}/api/export.csv${qs ? `?${qs}` : ""}`, {
    headers: key ? { "X-Access-Key": key } : {},
  });
  if (!res.ok) {
    throw new ApiError(res.status, `Export failed (HTTP ${res.status})`);
  }
  const blob = await res.blob();
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = "sales-export.csv";
  document.body.appendChild(a);
  a.click();
  a.remove();
  URL.revokeObjectURL(url);
}
