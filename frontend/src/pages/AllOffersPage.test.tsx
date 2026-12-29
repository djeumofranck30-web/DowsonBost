import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, expect, it, vi } from "vitest";
import { App } from "../App";
import { setToken } from "../api/client";
import { EMPTY_OFFER } from "../api/company";
import { AuthProvider } from "../auth/AuthContext";
import { SavedOffers } from "../components/SaveOffer";
import { returnPath } from "../lib/returnTo";
import { mockApi, renderPage } from "../test/utils";

const company = { id: 12, name: "Atelier Nova", sector: "", size: "", city: "Lyon", country: "France", website: "", description: "", logo: "" };
const offer = (id: number, title: string) => ({ ...EMPTY_OFFER, id, title, city: "Lyon", published_at: "2026-12-20T10:00:00Z", company });
const CANDIDATE = {
  "/api/users/me": { id: 1, full_name: "Jane Doe", account_type: "candidate", onboarded: true },
  "/api/meta/options": { contract_types: ["CDI", "CDD", "Stage"] },
  "/api/me/saved-offers": { offers: [] },
};
const open = (path = "/emplois") =>
  renderPage(
    <AuthProvider>
      <App />
    </AuthProvider>,
    path,
  );

afterEach(() => {
  setToken(null);
  sessionStorage.clear();
  vi.unstubAllGlobals();
});

it("lets a visitor search, then asks for an account to apply and comes back to the offer", async () => {
  const elsewhere = { title: "Vendeur (H/F)", company: "Acme", location: "Lyon (69)", url: "", source: "Site carrière", published_at: "" };
  const fetchMock = mockApi({ "/api/public-offers": { offers: [offer(3, "Vendeur"), elsewhere], total: 2, page_size: 20 } });
  open("/emplois?title=vendeur");
  expect(await screen.findByRole("link", { name: "Voir l'offre : Vendeur" })).toHaveAttribute("href", expect.stringMatching(/^\/emplois\/3/));
  expect(fetchMock.mock.calls.some(([url]) => url.startsWith("/api/company-offers"))).toBe(false);
  expect(screen.queryByRole("link", { name: /site d'origine/ })).toBeNull();

  await userEvent.click(screen.getByRole("link", { name: "Créer un compte pour postuler" }));
  expect(await screen.findByRole("heading", { name: "Créer un compte" })).toBeInTheDocument();
  const back = new URL(returnPath(), "https://site.test");
  expect(back.pathname).toBe("/emplois");
  expect(Object.fromEntries(back.searchParams)).toEqual({ title: "Vendeur (H/F)", company: "Acme", place: "Lyon (69)" });
});

it("searches every offer, by several contracts at once", async () => {
  setToken("token");
  const fetchMock = mockApi({ ...CANDIDATE, "/api/company-offers/all": { offers: [offer(3, "Mécanicien")], total: 1, page_size: 20 } });
  const lastSearch = () => new URLSearchParams(fetchMock.mock.calls.filter(([url]) => url.startsWith("/api/company-offers/all?")).at(-1)![0].split("?")[1]);
  open();
  expect(await screen.findByRole("link", { name: "Voir l'offre : Mécanicien" })).toHaveAttribute("href", expect.stringMatching(/^\/emplois\/3/));
  expect(screen.getByText("1 offre")).toBeInTheDocument();

  await userEvent.type(screen.getByLabelText("Métier"), "méca");
  // Chosen while the words still wait to be sent: neither is lost.
  await userEvent.click(await screen.findByRole("button", { name: "CDI" }));
  await userEvent.click(screen.getByRole("button", { name: "CDD" }));
  await waitFor(() => expect(lastSearch().get("title")).toBe("méca"));
  expect(lastSearch().getAll("contract")).toEqual(["CDI", "CDD"]);

  await userEvent.click(screen.getByRole("button", { name: "Effacer les filtres" }));
  await waitFor(() => expect(lastSearch().toString()).toBe("page=1"));
  expect(screen.getByLabelText("Métier")).toHaveValue("");
});

it("shows the next page below the first one", async () => {
  setToken("token");
  let page = 0;
  mockApi({ ...CANDIDATE, "/api/company-offers/all": () => ({ offers: [offer(++page, `Offre ${page}`)], total: 2, page_size: 1 }) });
  open();
  await userEvent.click(await screen.findByRole("button", { name: "Afficher plus d'offres (1 restantes)" }));
  expect(await screen.findByText("Offre 2")).toBeInTheDocument();
  expect(screen.getByText("Offre 1")).toBeInTheDocument();
  expect(screen.queryByRole("button", { name: /Afficher plus/ })).not.toBeInTheDocument();
});

it("lets a candidate keep an offer, then find it with the applications", async () => {
  setToken("token");
  let kept: unknown[] = [];
  const saved = { id: 3, title: "Mécanicien", company: "Atelier Nova", created_at: "2026-12-26T10:00:00Z", online: true, closes_on: "" };
  mockApi({
    ...CANDIDATE,
    "/api/company-offers/all": { offers: [{ ...offer(3, "Mécanicien"), score: 71, application_status: "" }], total: 1, page_size: 20 },
    "/api/me/saved-offers": () => ({ offers: kept }),
    "/api/me/saved-offers/3": (init?: RequestInit) => {
      kept = init?.method === "PUT" ? [saved] : [];
      return { message: "ok" };
    },
  });
  const page = open();
  await userEvent.click(await screen.findByRole("button", { name: "Enregistrer : Mécanicien" }));
  expect(await screen.findByRole("button", { name: "Ne plus garder : Mécanicien" })).toHaveAttribute("aria-pressed", "true");
  const menu = screen.getAllByRole("link", { name: /Offres des entreprises/ }).find((link) => link.classList.contains("nav-link"));
  expect(menu).toHaveAttribute("aria-current", "page");
  page.unmount();

  kept = [saved, { ...saved, id: 4, title: "Comptable", online: false }];
  renderPage(<SavedOffers />);
  expect(await screen.findByRole("heading", { name: "Offres enregistrées (2)" })).toBeInTheDocument();
  const closed = screen.getByText("Comptable").closest(".app-row") as HTMLElement;
  expect(within(closed).getByText("Plus en ligne")).toBeInTheDocument();
  expect(within(closed).queryByRole("link", { name: "Postuler" })).not.toBeInTheDocument();
});
