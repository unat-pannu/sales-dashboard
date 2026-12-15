import { useMemo } from "react";
import type { DimOption, FiltersResponse, SalesFilters } from "../types";

interface FilterBarProps {
  options: FiltersResponse;
  filters: SalesFilters;
  onChange: (next: SalesFilters) => void;
  onReset: () => void;
}

function shiftDays(isoDate: string, days: number): string {
  const d = new Date(`${isoDate}T00:00:00Z`);
  d.setUTCDate(d.getUTCDate() + days);
  return d.toISOString().slice(0, 10);
}

function MultiCheckGroup({
  label,
  items,
  selected,
  disabledIds,
  onToggle,
}: {
  label: string;
  items: DimOption[];
  selected: number[];
  disabledIds?: Set<number>;
  onToggle: (id: number) => void;
}) {
  return (
    <fieldset className="filter-group">
      <legend>{label}</legend>
      <div className="pill-list">
        {items.map((item) => {
          const checked = selected.includes(item.id);
          const disabled = Boolean(disabledIds?.has(item.id));
          return (
            <label
              key={item.id}
              className={`pill ${checked ? "pill-active" : ""} ${disabled ? "pill-disabled" : ""}`}
            >
              <input
                type="checkbox"
                checked={checked}
                disabled={disabled}
                onChange={() => onToggle(item.id)}
              />
              <span>{item.name}</span>
            </label>
          );
        })}
      </div>
    </fieldset>
  );
}

export function FilterBar({ options, filters, onChange, onReset }: FilterBarProps) {
  const minDate = options.min_date ?? "";
  const maxDate = options.max_date ?? "";

  const disabledSettlements = useMemo(() => {
    if (filters.order_type_id.length === 0) return new Set<number>();
    const allowed = new Set<number>();
    for (const combo of options.order_type_settlements) {
      if (filters.order_type_id.includes(combo.order_type_id)) {
        allowed.add(combo.settlement_id);
      }
    }
    return new Set(
      options.settlements.filter((s) => !allowed.has(s.id)).map((s) => s.id),
    );
  }, [filters.order_type_id, options.order_type_settlements, options.settlements]);

  const toggleId = (
    key: "outlet_id" | "group_id" | "order_type_id" | "settlement_id",
    id: number,
  ) => {
    const current = filters[key];
    const nextIds = current.includes(id)
      ? current.filter((x) => x !== id)
      : [...current, id];

    if (key === "order_type_id" && nextIds.length > 0) {
      const allowedSettlements = new Set(
        options.order_type_settlements
          .filter((c) => nextIds.includes(c.order_type_id))
          .map((c) => c.settlement_id),
      );
      onChange({
        ...filters,
        order_type_id: nextIds,
        settlement_id: filters.settlement_id.filter((sid) => allowedSettlements.has(sid)),
      });
      return;
    }
    onChange({ ...filters, [key]: nextIds });
  };

  const applyPreset = (days: number | null) => {
    if (!maxDate || !minDate) return;
    if (days === null) {
      onChange({ ...filters, date_from: minDate, date_to: maxDate });
      return;
    }
    const candidate = shiftDays(maxDate, -(days - 1));
    onChange({
      ...filters,
      date_from: candidate < minDate ? minDate : candidate,
      date_to: maxDate,
    });
  };

  return (
    <section className="filter-bar" aria-label="Dashboard filters">
      <div className="filter-dates">
        <div className="date-inputs">
          <label>
            From
            <input
              type="date"
              value={filters.date_from}
              min={minDate}
              max={filters.date_to || maxDate}
              onChange={(e) => onChange({ ...filters, date_from: e.target.value })}
            />
          </label>
          <label>
            To
            <input
              type="date"
              value={filters.date_to}
              min={filters.date_from || minDate}
              max={maxDate}
              onChange={(e) => onChange({ ...filters, date_to: e.target.value })}
            />
          </label>
        </div>
        <div className="preset-buttons">
          <button type="button" onClick={() => applyPreset(30)}>
            Last 30d
          </button>
          <button type="button" onClick={() => applyPreset(90)}>
            Last quarter
          </button>
          <button type="button" onClick={() => applyPreset(null)}>
            Full range
          </button>
          <button type="button" className="btn-reset" onClick={onReset}>
            Reset
          </button>
        </div>
      </div>

      <div className="filter-groups-grid">
        <MultiCheckGroup
          label="Outlet"
          items={options.outlets}
          selected={filters.outlet_id}
          onToggle={(id) => toggleId("outlet_id", id)}
        />
        <MultiCheckGroup
          label="Group"
          items={options.groups}
          selected={filters.group_id}
          onToggle={(id) => toggleId("group_id", id)}
        />
        <MultiCheckGroup
          label="Order Type"
          items={options.order_types}
          selected={filters.order_type_id}
          onToggle={(id) => toggleId("order_type_id", id)}
        />
        <MultiCheckGroup
          label="Settlement"
          items={options.settlements}
          selected={filters.settlement_id}
          disabledIds={disabledSettlements}
          onToggle={(id) => toggleId("settlement_id", id)}
        />
      </div>
    </section>
  );
}
