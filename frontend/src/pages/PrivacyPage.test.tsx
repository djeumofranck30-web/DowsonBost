import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, expect, it, vi } from "vitest";
import { App } from "../App";
import { AuthProvider } from "../auth/AuthContext";

afterEach(() => vi.unstubAllGlobals());

it("is readable without an account and shows the facts of this server", async () => {
  const facts = {
    operator_name: "Atelier Test",
    contact_email: "donnees@example.com",
    ai_services: ["Groq", "Mistral"],
    ai_services_in_europe: ["Mistral"],
    analysis_retention_months: 3,
    company_retention_months: 24,
    ai_cache_days: 30,
    backup_days: 14,
    inactive_account_months: 24,
  };
  vi.stubGlobal("fetch", vi.fn(async () => new Response(JSON.stringify(facts), { status: 200 })));
  render(
    <QueryClientProvider client={new QueryClient()}>
      <MemoryRouter initialEntries={["/confidentialite"]}>
        <AuthProvider>
          <App />
        </AuthProvider>
      </MemoryRouter>
    </QueryClientProvider>,
  );

  expect(await screen.findByText(/Atelier Test/)).toBeInTheDocument();
  expect(screen.getByText(/Analyses : 3 mois/)).toBeInTheDocument();
  expect(screen.getByText(/24 mois sans connexion/)).toBeInTheDocument();
  expect(screen.getByText(/fournie par Groq, aux États-Unis/)).toBeInTheDocument();
  expect(screen.getByText(/de Mistral garde vos textes dans l'Union européenne/)).toBeInTheDocument();
  expect(screen.getAllByRole("link", { name: "donnees@example.com" })[0]).toHaveAttribute(
    "href",
    "mailto:donnees@example.com",
  );
});
