import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { App } from "../App";
import { getToken, setToken } from "../api/client";
import { ErrorBoundary } from "../components/Problem";
import { AuthProvider } from "./AuthContext";

function open() {
  render(
    <QueryClientProvider client={new QueryClient()}>
      <MemoryRouter>
        <AuthProvider>
          <App />
        </AuthProvider>
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

beforeEach(() => setToken("token"));
afterEach(() => {
  setToken(null);
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});

it("keeps the person connected while the site is being updated", async () => {
  vi.stubGlobal("fetch", vi.fn(async () => new Response("", { status: 502 })));
  open();
  expect(await screen.findByText(/momentanément indisponible/)).toBeInTheDocument();
  expect(screen.getByRole("button", { name: "Recharger la page" })).toBeInTheDocument();
  expect(getToken()).toBe("token");
});

it("explains in plain words that there is no network", async () => {
  vi.stubGlobal("fetch", vi.fn(async () => Promise.reject(new TypeError("Failed to fetch"))));
  open();
  expect(await screen.findByText(/Vérifiez votre accès à internet/)).toBeInTheDocument();
  expect(getToken()).toBe("token");
});

it("goes back to the public home page when the session has expired", async () => {
  vi.stubGlobal("fetch", vi.fn(async () => new Response('{"detail":"Invalid token"}', { status: 401 })));
  open();
  expect(await screen.findByRole("link", { name: "Se connecter" })).toBeInTheDocument();
  expect(getToken()).toBeNull();
});

it("shows a message instead of a blank page after an error", () => {
  vi.spyOn(console, "error").mockImplementation(() => undefined);
  const Broken = () => {
    throw new Error("boom");
  };
  render(
    <ErrorBoundary>
      <Broken />
    </ErrorBoundary>,
  );
  expect(screen.getByText("Cette page a rencontré un problème.")).toBeInTheDocument();
});
