import "@testing-library/jest-dom/vitest";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import App from "./App";

afterEach(() => {
  cleanup();
  sessionStorage.clear();
  window.history.replaceState(null, "", "/");
  vi.restoreAllMocks();
});

function renderApp() {
  const client = new QueryClient({
    defaultOptions: { queries: { retry: false } },
  });
  return render(
    <QueryClientProvider client={client}>
      <App />
    </QueryClientProvider>,
  );
}

describe("App smoke tests", () => {
  it("renders the access gate when no key is stored", () => {
    renderApp();
    expect(screen.getByText(/Burger Town — Sales Analytics/i)).toBeInTheDocument();
    expect(screen.getByLabelText(/Access Key/i)).toBeInTheDocument();
  });

  it("loads dashboard with ?key= and triggers a fetch when a filter changes", async () => {
    window.history.replaceState(null, "", "/?key=demo-key");

    const fetchMock = vi.fn(async (input: RequestInfo | URL) => {
      const url = String(input);
      if (url.includes("/api/filters")) {
        return new Response(
          JSON.stringify({
            brand: "Burger Town",
            min_date: "2025-06-17",
            max_date: "2026-06-16",
            outlets: [{ id: 1, name: "Koramangala" }],
            groups: [{ id: 1, name: "Burgers" }],
            items: [],
            order_types: [{ id: 1, name: "Dine-In" }],
            settlements: [{ id: 1, name: "Cash/Card/Coupon" }],
            order_type_settlements: [{ order_type_id: 1, settlement_id: 1 }],
          }),
          { status: 200 },
        );
      }
      if (url.includes("/api/kpis")) {
        return new Response(
          JSON.stringify({
            source: "agg_daily",
            current: {
              records: 10,
              revenue: 2500,
              orders: 4,
              aov: 625,
              aov_excl_free_only_bills: 625,
              items_per_order: 2.5,
            },
            previous: {
              records: 0,
              revenue: 0,
              orders: 0,
              aov: 0,
              aov_excl_free_only_bills: 0,
              items_per_order: 0,
            },
            deltas: {
              records: null,
              revenue: null,
              orders: null,
              aov: null,
              aov_excl_free_only_bills: null,
              items_per_order: null,
            },
          }),
          { status: 200 },
        );
      }
      if (url.includes("/api/insights")) {
        return new Response(
          JSON.stringify({
            provider: "rules",
            ai_generated: false,
            fallback_used: false,
            insights: ["Koramangala leads revenue."],
          }),
          { status: 200 },
        );
      }
      if (url.includes("/api/records")) {
        return new Response(
          JSON.stringify({ data: [], next_cursor: null, has_more: false, size: 50, sort: "line_id_asc" }),
          { status: 200 },
        );
      }
      return new Response(JSON.stringify({ data: [] }), { status: 200 });
    });

    vi.stubGlobal("fetch", fetchMock);
    renderApp();

    await waitFor(() => {
      expect(screen.getByText("Total Records")).toBeInTheDocument();
    });

    const callsBefore = fetchMock.mock.calls.length;
    fireEvent.click(screen.getByText("Last 30d"));

    await waitFor(
      () => {
        expect(fetchMock.mock.calls.length).toBeGreaterThan(callsBefore);
      },
      { timeout: 1500 },
    );
  });
});
