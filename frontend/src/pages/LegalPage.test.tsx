import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, expect, it, vi } from "vitest";
import { App } from "../App";
import { AuthProvider } from "../auth/AuthContext";

afterEach(() => vi.unstubAllGlobals());

it("is readable without an account and leaves out what is not filled in", async () => {
  const notice = {
    operator_name: "Atelier Test",
    contact_email: "contact@example.com",
    address: "",
    phone: "01 02 03 04 05",
    host: "Hébergeur Test",
    publisher: "Jane Doe",
  };
  vi.stubGlobal("fetch", vi.fn(async () => new Response(JSON.stringify(notice), { status: 200 })));
  render(
    <QueryClientProvider client={new QueryClient()}>
      <MemoryRouter initialEntries={["/mentions-legales"]}>
        <AuthProvider>
          <App />
        </AuthProvider>
      </MemoryRouter>
    </QueryClientProvider>,
  );

  expect(await screen.findByText("Atelier Test")).toBeInTheDocument();
  expect(screen.getByRole("link", { name: "01 02 03 04 05" })).toHaveAttribute("href", "tel:0102030405");
  expect(screen.getByText("Hébergeur Test")).toBeInTheDocument();
  expect(screen.getByText("Directeur de la publication : Jane Doe")).toBeInTheDocument();
  expect(screen.queryByText(/Adresse/)).not.toBeInTheDocument();
});

it("shows the terms of use to a visitor", async () => {
  vi.stubGlobal("fetch", vi.fn(async () => new Response(JSON.stringify({ operator_name: "Atelier Test" }), { status: 200 })));
  render(
    <QueryClientProvider client={new QueryClient()}>
      <MemoryRouter initialEntries={["/conditions"]}>
        <AuthProvider>
          <App />
        </AuthProvider>
      </MemoryRouter>
    </QueryClientProvider>,
  );
  expect(await screen.findByRole("heading", { name: "Conditions d'utilisation" })).toBeInTheDocument();
  expect(await screen.findByText(/édité par Atelier Test/)).toBeInTheDocument();
  expect(screen.getByRole("link", { name: "règles de publication" })).toHaveAttribute("href", "/regles");
});
