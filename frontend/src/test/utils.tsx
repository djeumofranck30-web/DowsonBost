import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render } from "@testing-library/react";
import type { ReactElement } from "react";
import { MemoryRouter } from "react-router-dom";
import { vi } from "vitest";

export function json(body: unknown, status = 200) {
  return new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });
}

/** Stub fetch with a route table: first matching URL prefix wins. */
export function mockApi(routes: Record<string, unknown | ((init?: RequestInit) => unknown)>) {
  const fetchMock = vi.fn(async (url: string, init?: RequestInit) => {
    const key = Object.keys(routes)
      .sort((a, b) => b.length - a.length)
      .find((prefix) => url.startsWith(prefix));
    if (!key) return json({ detail: `no mock for ${url}` }, 404);
    const value = routes[key];
    return json(typeof value === "function" ? (value as (i?: RequestInit) => unknown)(init) : value);
  });
  vi.stubGlobal("fetch", fetchMock);
  return fetchMock;
}

export function renderPage(element: ReactElement, path = "/") {
  return render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <MemoryRouter initialEntries={[path]}>{element}</MemoryRouter>
    </QueryClientProvider>,
  );
}
