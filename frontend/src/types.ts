export interface DimOption {
  id: number;
  name: string;
}

export interface ItemOption extends DimOption {
  group_id: number;
  list_price: number;
}

export interface OrderTypeSettlementCombo {
  order_type_id: number;
  settlement_id: number;
}

export interface FiltersResponse {
  brand: string;
  min_date: string | null;
  max_date: string | null;
  outlets: DimOption[];
  groups: DimOption[];
  items: ItemOption[];
  order_types: DimOption[];
  settlements: DimOption[];
  order_type_settlements: OrderTypeSettlementCombo[];
}

export interface SalesFilters {
  date_from: string;
  date_to: string;
  outlet_id: number[];
  group_id: number[];
  order_type_id: number[];
  settlement_id: number[];
}

export interface KpiValues {
  records: number;
  revenue: number;
  orders: number;
  aov: number;
  aov_excl_free_only_bills: number;
  items_per_order: number;
}

export interface KpisResponse {
  source: string;
  current: KpiValues;
  previous: KpiValues;
  deltas: Record<keyof KpiValues, number | null>;
}

export type TrendGrain = "day" | "week" | "month";

export interface TrendPoint {
  period: string;
  period_start: string;
  revenue: number;
  orders: number;
  partial: boolean;
}

export interface TrendResponse {
  source: string;
  grain: TrendGrain;
  data: TrendPoint[];
}

export type BreakdownBy = "group" | "outlet" | "order_type" | "settlement";

export interface BreakdownRow {
  id: number;
  name: string;
  revenue: number;
  qty: number;
  lines: number;
  orders?: number;
}

export interface BreakdownResponse {
  source: string;
  by: BreakdownBy;
  data: BreakdownRow[];
}

export interface RecordRow {
  line_id: number;
  bill_no: number;
  order_datetime: string;
  outlet_name: string;
  order_type: string;
  settlement: string;
  group_name: string;
  item_name: string;
  price: number;
  quantity: number;
  line_revenue: number;
}

export interface RecordsResponse {
  data: RecordRow[];
  next_cursor: string | null;
  has_more: boolean;
  size: number;
  sort: string;
}

export type ItemMetric = "revenue" | "qty";

export interface TopItemRow {
  item_id: number;
  item_name: string;
  group_name: string;
  revenue: number;
  qty: number;
  lines: number;
}

export interface TopItemsResponse {
  source: string;
  metric: ItemMetric;
  data: TopItemRow[];
}

export interface HeatmapCell {
  dow: number;
  dow_label: string;
  hour: number;
  orders: number;
  revenue: number;
}

export interface HeatmapResponse {
  source: string;
  data: HeatmapCell[];
}

export interface InsightsResponse {
  provider: string;
  ai_generated: boolean;
  fallback_used: boolean;
  insights: string[];
}
