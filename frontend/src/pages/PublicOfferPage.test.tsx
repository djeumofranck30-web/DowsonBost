import { screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { App } from "../App";
import { EMPTY_OFFER, offerPath } from "../api/company";
import { setToken } from "../api/client";
import { AuthProvider } from "../auth/AuthContext";
import { json, mockApi, renderPage } from "../test/utils";

const PAGE = {
  offer: { ...EMPTY_OFFER, id: 3, title: "Mécanicien vélo", city: "Lyon", description: "Réparer des vélos.", required_skills: ["Soudure"], published_at: "2026-12-20T10:00:00Z" },
  company: { id: 12, name: "Atelier Nova", sector: "Informatique", size: "10-49", city: "Lyon", country: "France", website: "", description: "", logo: "" },
};
const CANDIDATE = { id: 1, full_name: "Jane Doe", account_type: "candidate" };
const open = () =>
  renderPage(
    <AuthProvider>
      <App />
    </AuthProvider>,
    offerPath(PAGE.offer),
  );

beforeEach(() => {
  sessionStorage.clear();
  // Recent browsers answer a promise: leaving the page must not take it for a cleanup.
  vi.stubGlobal("scrollTo", vi.fn(async () => undefined));
});
afterEach(() => {
  setToken(null);
  vi.unstubAllGlobals();
});

it("shows the offer to a visitor, then brings them back to it after signing in", async () => {
  expect(offerPath(PAGE.offer)).toBe("/emplois/3-mecanicien-velo");
  const fetchMock = mockApi({
    "/api/public-offers/3": PAGE,
    "/api/meta/sign-in": { google: false },
    "/api/auth/login": { access_token: "tok", user: CANDIDATE },
    "/api/company-offers": { offers: [], applications: [], profile_ready: false },
  });
  open();
  expect(await screen.findByRole("heading", { level: 1, name: "Mécanicien vélo" })).toBeInTheDocument();
  expect(fetchMock.mock.calls.filter(([url]) => url === "/api/company-offers/3/view")).toHaveLength(1);
  expect(document.title).toBe("Mécanicien vélo · Atelier Nova");
  expect(screen.getByText("Réparer des vélos.")).toBeInTheDocument();
  expect(screen.getByText("Soudure")).toBeInTheDocument();
  expect(screen.getByRole("link", { name: "Atelier Nova" })).toHaveAttribute("href", "/entreprises/12-atelier-nova");
  expect(screen.getByRole("link", { name: "Créer un compte pour postuler" })).toHaveAttribute("href", "/inscription");

  await userEvent.click(screen.getByRole("link", { name: "J'ai déjà un compte" }));
  await userEvent.type(screen.getByLabelText("E-mail"), "jane@example.com");
  await userEvent.type(screen.getByLabelText("Mot de passe"), "Secret123!");
  await userEvent.click(screen.getByRole("button", { name: "Se connecter" }));
  expect(await screen.findByRole("heading", { level: 1, name: "Mécanicien vélo" })).toBeInTheDocument();
  expect(await screen.findByRole("link", { name: "Analyser mon CV" })).toHaveAttribute("href", "/analyse");
  expect(sessionStorage).toHaveLength(0);
});

it("lets a matching candidate apply", async () => {
  setToken("token");
  mockApi({
    "/api/users/me": CANDIDATE,
    "/api/public-offers/3": PAGE,
    "/api/company-offers": { offers: [{ ...PAGE.offer, company: PAGE.company }], applications: [], profile_ready: true },
  });
  open();
  expect(await screen.findByRole("link", { name: "Postuler" })).toHaveAttribute("href", "/offres/3");
});

it("says so when the offer is closed, without counting a view", async () => {
  const fetchMock = vi.fn(async (_url: string) => json({ detail: "Offre introuvable." }, 404));
  vi.stubGlobal("fetch", fetchMock);
  open();
  await waitFor(() => expect(screen.getByText("Cette offre n'est plus en ligne.")).toBeInTheDocument(), { timeout: 3000 });
  expect(fetchMock.mock.calls.some(([url]) => url.endsWith("/view"))).toBe(false);
});
