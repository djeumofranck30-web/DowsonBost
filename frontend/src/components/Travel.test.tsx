import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, expect, it, vi } from "vitest";
import { App } from "../App";
import { setToken } from "../api/client";
import { AuthProvider } from "../auth/AuthContext";
import { mockApi, renderPage } from "../test/utils";

const OFFER = { title: "Vendeur", company: "Acme", location: "Villeurbanne, France", url: "https://acme.test/1", source: "Acme", published_at: "2026-12-20T10:00:00Z", accessible: true };
const TRAVEL = { km: 4, minutes: 25, mode: "transit", same_city: false };

afterEach(() => {
  setToken(null);
  vi.unstubAllGlobals();
});

function open(home: unknown, travel: unknown) {
  setToken("token");
  const fetchMock = mockApi({
    "/api/users/me": { id: 1, full_name: "Jane Doe", account_type: "candidate", home_city: "Lyon", country: "France" },
    "/api/me/workspace": { analyses: [], support_unread: 0, latest_job: null },
    "/api/meta/options": { countries: ["France", "Belgique"], contract_types: ["CDI"] },
    "/api/me/travel": (init?: RequestInit) => ({ home: init?.method === "PUT" ? JSON.parse(String(init.body)) : home }),
    "/api/company-offers/all": { offers: [{ ...OFFER, travel }], total: 1, page_size: 20 },
  });
  renderPage(<AuthProvider><App /></AuthProvider>, "/emplois?title=vendeur");
  return fetchMock;
}

const searches = (mock: ReturnType<typeof mockApi>) => mock.mock.calls.map(([url]) => url).filter((url) => url.startsWith("/api/company-offers/all"));

it("asks for the town, then shows how long the journey is", async () => {
  const fetchMock = open(null, null);
  await userEvent.click(await screen.findByRole("button", { name: "Afficher le temps de trajet depuis chez moi" }));
  const form = screen.getByRole("group", { name: "Mon point de départ" });
  expect(within(form).getByLabelText("Votre ville")).toHaveValue("Lyon");
  await userEvent.click(within(form).getByRole("button", { name: "À vélo" }));
  await userEvent.click(within(form).getByRole("button", { name: "Calculer mes trajets" }));
  expect(await screen.findByText("Trajet depuis Lyon, à vélo")).toBeInTheDocument();
  const saved = fetchMock.mock.calls.find(([url, init]) => url === "/api/me/travel" && init?.method === "PUT");
  expect(JSON.parse(String(saved![1]!.body))).toEqual({ city: "Lyon", postal_code: "", country: "France", mode: "bike" });
});

it("keeps the offers that are near enough, and those that welcome disabled people", async () => {
  const fetchMock = open({ city: "Lyon", postal_code: "", country: "France", mode: "transit" }, TRAVEL);
  const route = await screen.findByRole("link", { name: "environ 25 min en transports. Itinéraire exact vers Villeurbanne, France (nouvel onglet)" });
  // The home of the candidate is not told to the map site.
  expect(route.getAttribute("href")).not.toContain("Lyon");
  expect(screen.getByText("Accueille les personnes handicapées")).toBeInTheDocument();
  await userEvent.click(screen.getByRole("button", { name: "30 min au maximum" }));
  await waitFor(() => expect(searches(fetchMock).at(-1)).toContain("minutes=30"));
  await userEvent.click(screen.getByText("Date, télétravail et classement"));
  await userEvent.click(screen.getByLabelText("Seulement les offres qui disent accueillir les personnes handicapées"));
  await waitFor(() => expect(searches(fetchMock).at(-1)).toContain("accessible=true"));
  expect(screen.getByText(/Ce choix n'est pas gardé dans votre compte/)).toBeInTheDocument();
});
