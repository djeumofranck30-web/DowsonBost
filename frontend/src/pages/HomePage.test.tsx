import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, expect, it, vi } from "vitest";
import { App } from "../App";
import { setToken } from "../api/client";
import { AuthProvider } from "../auth/AuthContext";
import { mockApi, renderPage } from "../test/utils";

const open = (path = "/") =>
  renderPage(
    <AuthProvider>
      <App />
    </AuthProvider>,
    path,
  );

afterEach(() => {
  setToken(null);
  vi.unstubAllGlobals();
});

it("presents the site to visitors, with both sign-ups", () => {
  mockApi({});
  open();
  expect(screen.getByRole("heading", { level: 1 })).toHaveTextContent("Le bon poste");
  expect(screen.getByRole("link", { name: "Créer un compte" })).toHaveAttribute("href", "/inscription");
  expect(screen.getByRole("link", { name: "Je recrute" })).toHaveAttribute("href", "/inscription-entreprise");
  expect(screen.getByRole("link", { name: "Se connecter" })).toHaveAttribute("href", "/connexion");
  expect(screen.getByRole("link", { name: "Mentions légales" })).toBeInTheDocument();
});

it("searches offers before any account", async () => {
  const fetchMock = mockApi({ "/api/public-offers": { offers: [], total: 0, page_size: 20 } });
  open();
  await userEvent.type(screen.getByLabelText("Métier"), "Vendeur");
  await userEvent.type(screen.getByLabelText("Ville ou région"), "Lyon{Enter}");
  expect(await screen.findByRole("heading", { name: "Offres d'emploi" })).toBeInTheDocument();
  await waitFor(() => expect(fetchMock.mock.calls.some(([url]) => url === "/api/public-offers?title=Vendeur&place=Lyon&page=1")).toBe(true));
});

it("searches in several cities, suggested or typed", async () => {
  const fetchMock = mockApi({
    "/api/public-offers": { offers: [], total: 0, page_size: 20 },
    "/api/geo/fr/cities": [{ name: "Lyon", department: { code: "69", name: "Rhône", region: "Auvergne-Rhône-Alpes" } }],
  });
  open();
  await userEvent.type(screen.getByLabelText("Ville ou région"), "lyo");
  await userEvent.click(await screen.findByRole("button", { name: /^Lyon/ }));
  await userEvent.type(screen.getByLabelText("Ajouter une autre ville"), "Genève");
  await userEvent.click(screen.getByRole("button", { name: "+ Ajouter une autre ville" }));
  await userEvent.click(screen.getByRole("button", { name: "Voir les offres" }));
  const asked = () => fetchMock.mock.calls.map(([url]) => new URL(url, "https://site.test")).filter(({ pathname }) => pathname === "/api/public-offers").at(-1)!.searchParams.get("place");
  await waitFor(() => expect(asked()).toBe("Lyon;Genève"));
  await userEvent.click(screen.getByRole("button", { name: "Retirer Lyon" }));
  await waitFor(() => expect(asked()).toBe("Genève"));
});

it("asks for the contract first, and shows it on each offer", async () => {
  const offer = { title: "Vendeur", company: "Atelier Nova", location: "Lyon", source: "Site carrière", url: "", published_at: "", accessible: false };
  const fetchMock = mockApi({
    "/api/public-offers": { offers: [{ ...offer, contract_type: "Alternance" }, { ...offer, company: "Garage Tixier", contract_type: "" }], total: 2, page_size: 20 },
    "/api/meta/options": { contract_types: ["CDI", "Alternance", "Stage"] },
  });
  open();
  expect(screen.getByRole("button", { name: "Tous" })).toHaveAttribute("aria-pressed", "true");
  await userEvent.click(await screen.findByRole("button", { name: "Alternance" }));
  await userEvent.click(screen.getByRole("button", { name: "Stage" }));
  await userEvent.click(screen.getByRole("button", { name: "Voir les offres" }));
  await waitFor(() => expect(fetchMock.mock.calls.some(([url]) => url === "/api/public-offers?contract=Alternance&contract=Stage&page=1")).toBe(true));
  const cards = await screen.findAllByRole("article");
  expect(within(cards[0]).getByText("Alternance")).toBeInTheDocument();
  expect(within(cards[1]).getByText("Contrat non précisé")).toBeInTheDocument();
  expect(screen.getByText(/ne précisent pas leur contrat/)).toBeInTheDocument();
  await userEvent.click(screen.getByRole("button", { name: "Tous" }));
  await waitFor(() => expect(screen.queryByText(/ne précisent pas leur contrat/)).not.toBeInTheDocument());
});

it("loads no video before play, and switches to the company one", async () => {
  mockApi({});
  const { container } = open();
  const video = () => container.querySelector("video")!;
  expect(video()).toHaveAttribute("preload", "none");
  expect(video().src).toContain("candidat");
  await userEvent.click(screen.getByRole("button", { name: "Je recrute" }));
  expect(video().src).toContain("entreprise");
});

it("still asks to sign in on a private page", async () => {
  mockApi({});
  open("/candidatures");
  expect(await screen.findByRole("heading", { name: "Connexion" })).toBeInTheDocument();
});

it("opens the personal home page once signed in", async () => {
  setToken("token");
  mockApi({ "/api/users/me": { id: 1, full_name: "Jane Doe", account_type: "candidate" } });
  open();
  await waitFor(() => expect(screen.getByText("Se déconnecter")).toBeInTheDocument());
  expect(screen.queryByText(/sans éplucher/)).not.toBeInTheDocument();
});
