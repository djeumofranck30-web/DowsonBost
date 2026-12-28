import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { App } from "../App";
import type { CompanyPost, PostKind } from "../api/company";
import { setToken } from "../api/client";
import { AuthProvider } from "../auth/AuthContext";
import { returnPath } from "../lib/returnTo";
import { mockApi, renderPage } from "../test/utils";
import { EMPTY_COMPANY } from "./company/CompanyFields";

const post = (id: number, kind: PostKind, title: string, more: Partial<CompanyPost> = {}): CompanyPost => ({
  id, kind, title, detail: "", body: `Texte ${id}`, image: "", created_at: "2026-12-20T10:00:00Z", ...more,
});
const COMPANY = {
  id: 12, name: "Atelier Nova", sector: "Informatique", size: "10-49", city: "Lyon", country: "France", website: "", description: "", logo: "",
  banner: "", photos: [], culture: "On s'entraide.", commitment_social: "", commitment_environment: "Vélos réparés.", commitment_diversity: "",
  commitment_wellbeing: "", video: { provider: "YouTube", player: "https://www.youtube-nocookie.com/embed/abc" },
  posts: [1, 2, 3, 4].map((id) => post(id, "news", `Nouvelle ${id}`)).concat(post(5, "testimonial", "Léa", { detail: "Mécanicienne" })),
};
const PAGE = { company: COMPANY, offers: [], online: true };
const open = (path: string) =>
  renderPage(
    <AuthProvider>
      <App />
    </AuthProvider>,
    path,
  );

beforeEach(() => vi.stubGlobal("scrollTo", vi.fn()));
afterEach(() => {
  setToken(null);
  sessionStorage.clear();
  vi.unstubAllGlobals();
});

it("shows the filled parts only, and contacts the video site after a click", async () => {
  const fetchMock = mockApi({ "/api/companies/12": PAGE });
  open("/entreprises/12");
  expect(await screen.findByText("On s'entraide.")).toBeInTheDocument();
  expect(screen.getByRole("heading", { name: "Environnement" })).toBeInTheDocument();
  expect(screen.queryByRole("heading", { name: "Diversité" })).not.toBeInTheDocument();
  expect(screen.queryByRole("heading", { name: "Nos métiers" })).not.toBeInTheDocument();
  expect(screen.getByText("Mécanicienne")).toBeInTheDocument();
  expect(fetchMock.mock.calls.filter(([url]) => url === "/api/companies/12/view")).toHaveLength(1);

  expect(document.querySelector("iframe")).toBeNull();
  await userEvent.click(screen.getByRole("button", { name: /Lire la vidéo/ }));
  expect(screen.getByTitle("Vidéo de Atelier Nova")).toHaveAttribute("src", COMPANY.video.player);

  expect(screen.queryByText("Nouvelle 4")).not.toBeInTheDocument();
  await userEvent.click(screen.getByRole("button", { name: "Voir toutes les actualités (4)" }));
  expect(screen.getByText("Nouvelle 4")).toBeInTheDocument();
});

it("asks a visitor for an account before following, then comes back", async () => {
  mockApi({ "/api/companies/12": PAGE, "/api/meta/sign-in": { google: false } });
  open("/entreprises/12");
  await userEvent.click(await screen.findByRole("link", { name: "Suivre" }));
  expect(returnPath()).toBe("/entreprises/12-atelier-nova");
});

it("lets a candidate follow and stop following", async () => {
  setToken("token");
  let companies: object[] = [];
  const change = (init?: RequestInit) => {
    companies = init?.method === "PUT" ? [{ id: 12, name: "Atelier Nova", logo: "", online: true }] : [];
    return {};
  };
  mockApi({
    "/api/users/me": { id: 1, full_name: "Jane Doe", account_type: "candidate" },
    "/api/companies/12": PAGE,
    "/api/me/followed-companies": () => ({ companies }),
    "/api/me/followed-companies/12": change,
  });
  open("/entreprises/12");
  await userEvent.click(await screen.findByRole("button", { name: "Suivre" }));
  await userEvent.click(await screen.findByRole("button", { name: "Ne plus suivre" }));
  expect(await screen.findByRole("button", { name: "Suivre" })).toBeInTheDocument();
});

it("lets a company fill in its page, without counting its own visits", async () => {
  setToken("token");
  const posts = [post(7, "news", "Retirée", { removed: true, views: 9 })];
  const fetchMock = mockApi({
    "/api/users/me": { id: 12, full_name: "Rita", account_type: "company" },
    "/api/company": {
      company: { ...EMPTY_COMPANY, ...COMPANY, video_url: "", user_id: 12, status: "approved", page_views: 34, followers: 2, posts },
      offers: [], unread: 0, support_unread: 0,
    },
    "/api/company/team": { members: [], invitations: [] },
    "/api/company/software": { keys: [], webhook: null },
    "/api/company/page": PAGE,
    "/api/company/posts": { ok: true },
  });
  const sent = (url: string, method: string) =>
    fetchMock.mock.calls.filter(([called, init]) => called === url && init?.method === method).map(([, init]) => JSON.parse(String(init?.body ?? "{}")));
  open("/profil");
  expect(await screen.findByText(/Visites de la page : 34 · Abonnés : 2/)).toBeInTheDocument();
  expect(screen.getByText("Retiré par l'administrateur")).toBeInTheDocument();
  expect(screen.getByText("Vues : 9")).toBeInTheDocument();

  await userEvent.type(screen.getByLabelText(/Adresse de votre vidéo/), "youtu.be/abc");
  const form = screen.getByLabelText(/Adresse de votre vidéo/).closest("form")!;
  await userEvent.click(within(form).getByText("Enregistrer"));
  expect(await screen.findByText("Votre page est à jour.")).toBeInTheDocument();
  expect(sent("/api/company/page", "PUT")).toMatchObject([{ video_url: "youtu.be/abc", culture: "On s'entraide." }]);

  await userEvent.click(screen.getByText("Ajouter un témoignage"));
  await userEvent.type(screen.getByLabelText("Prénom ou nom affiché"), "Léa");
  await userEvent.type(screen.getByLabelText("Son témoignage"), "Bonne équipe.");
  await userEvent.click(screen.getByText("Publier sur ma page"));
  expect(sent("/api/company/posts", "POST")).toEqual([]); // the person must agree
  await userEvent.click(screen.getByLabelText(/Cette personne accepte/));
  await userEvent.click(screen.getByText("Publier sur ma page"));
  await waitFor(() => expect(screen.queryByLabelText("Son témoignage")).not.toBeInTheDocument());
  expect(sent("/api/company/posts", "POST")).toMatchObject([{ kind: "testimonial", title: "Léa", consent: true }]);

  await userEvent.click(screen.getByLabelText("Supprimer : Retirée"));
  expect(sent("/api/company/posts/7", "DELETE")).toHaveLength(0);
  await userEvent.click(screen.getByText("Supprimer"));
  await waitFor(() => expect(sent("/api/company/posts/7", "DELETE")).toHaveLength(1));

  await userEvent.click(screen.getByRole("link", { name: "Voir ma page publique" }));
  await screen.findByText("On s'entraide.");
  expect(fetchMock.mock.calls.some(([url]) => url.endsWith("/view"))).toBe(false);
});
