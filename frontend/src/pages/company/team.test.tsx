import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, expect, it, vi } from "vitest";
import { App } from "../../App";
import { getToken, setToken } from "../../api/client";
import { AuthProvider } from "../../auth/AuthContext";
import { mockApi, renderPage } from "../../test/utils";
import { EMPTY_COMPANY } from "./CompanyFields";

afterEach(() => {
  setToken(null);
  vi.unstubAllGlobals();
});

const OWNER = { id: 1, full_name: "Marie Leroy", email: "marie@acme.fr", owner: true, role: "owner", offers: [] };
const PAUL = { id: 2, full_name: "Paul Roy", email: "paul@acme.fr", owner: false, role: "full", offers: [] };

function open(me: typeof OWNER, path: string, routes: Record<string, unknown> = {}) {
  setToken("tok");
  const fetchMock = mockApi({
    "/api/users/me": { ...me, account_type: "company", company_id: 1, two_factor: true },
    "/api/company": {
      company: {
        ...EMPTY_COMPANY, user_id: 1, name: "Acme", contact_name: "Marie Leroy", status: "approved", email: OWNER.email,
        logo: "", banner: "", photos: [], posts: [], page_views: 0, followers: 0,
      },
      offers: [], unread: 0, support_unread: 0,
    },
    "/api/company/team": { members: [OWNER, PAUL], invitations: [{ id: 9, email: "lea@acme.fr", expired: true, role: "read", offers: [] }] },
    "/api/company/software": { keys: [], webhook: null },
    "/api/me/two-factor": { enabled: true, recovery_left: 3 },
    "/api/meta/company": { sizes: [], vat_prefixes: {}, diplomas: [], languages: [] },
    "/api/meta/options": { countries: ["France"], sectors: [], contract_types: [], experience_levels: [] },
    ...routes,
  });
  renderPage(
    <AuthProvider>
      <App />
    </AuthProvider>,
    path,
  );
  return fetchMock;
}
const called = (fetchMock: ReturnType<typeof mockApi>, method: string, path: string) =>
  fetchMock.mock.calls.find(([url, init]) => url === path && init?.method === method);
const team = async () => within((await screen.findByRole("heading", { name: "Mon équipe" })).closest("section")!);

it("lets the owner invite and remove colleagues", async () => {
  const fetchMock = open(OWNER, "/profil?onglet=equipe", { "/api/company/team/invitations": { link: "" }, "/api/company/team/2": { ok: true } });
  const card = await team();
  expect(await card.findByText("Invitation expirée")).toBeInTheDocument();
  expect(screen.getByRole("tab", { name: "Ma page" })).toBeInTheDocument();

  await userEvent.type(card.getByLabelText(/E-mail de votre collègue/), "tom@acme.fr");
  await userEvent.click(card.getByRole("button", { name: "Inviter" }));
  expect(await card.findByText("Invitation envoyée à tom@acme.fr.")).toBeInTheDocument();
  expect(JSON.parse(called(fetchMock, "POST", "/api/company/team/invitations")![1]!.body as string)).toEqual({ email: "tom@acme.fr", role: "full", offers: [] });

  expect(card.queryByRole("button", { name: "Retirer Marie Leroy" })).not.toBeInTheDocument();
  await userEvent.click(card.getByRole("button", { name: "Retirer Paul Roy" }));
  expect(called(fetchMock, "DELETE", "/api/company/team/2")).toBeUndefined(); // asked first
  await userEvent.click(card.getByRole("button", { name: "Retirer de l'équipe" }));
  await waitFor(() => expect(called(fetchMock, "DELETE", "/api/company/team/2")).toBeDefined());
});

it("shows the link when the site cannot send e-mails", async () => {
  open(OWNER, "/profil?onglet=equipe", { "/api/company/team/invitations": { link: "http://localhost/rejoindre#abc" } });
  const card = await team();
  await userEvent.type(card.getByLabelText(/E-mail de votre collègue/), "tom@acme.fr");
  await userEvent.click(card.getByRole("button", { name: "Inviter" }));
  expect(await card.findByText("http://localhost/rejoindre#abc")).toBeInTheDocument();
});

it("keeps the company and the team to the owner", async () => {
  open(PAUL, "/profil");
  const card = await team();
  expect(await card.findByText(/Marie Leroy/)).toBeInTheDocument();
  expect(card.getByText(/Paul Roy \(vous\)/)).toBeInTheDocument();
  expect(card.queryByRole("button")).not.toBeInTheDocument();
  expect(screen.getByText(/demandez à Marie Leroy/)).toBeInTheDocument();
  expect(screen.getAllByRole("tab").map((tab) => tab.textContent)).toEqual(["Mon équipe", "Mon compte"]);
  for (const name of ["Logo", "Page publique", "Informations de l'entreprise"]) {
    expect(screen.queryByRole("heading", { name })).not.toBeInTheDocument();
  }
});

it("names the colleague who answered a candidate", async () => {
  const said = (id: number, body: string, rest: object) => ({ id, sender: "company", body, created_at: "2026-12-20T10:00:00Z", ...rest });
  open(PAUL, "/messages", {
    "/api/company/conversations": { conversations: [{ id: 5, name: "Jeanne Martin", offer_id: null, offer_title: "", blocked: false, last_body: "", last_at: "", unread: 0 }] },
    "/api/company/conversations/5": {
      messages: [said(1, "Bonjour", { author: "Marie Leroy", mine: false }), said(2, "Suite", { author: "Paul Roy", mine: true }), said(3, "Ancien", { author: "", mine: false })],
    },
  });
  const lineOf = async (body: string) => (await screen.findByText(body)).closest(".bubble")!;
  expect(await lineOf("Bonjour")).toHaveTextContent("Marie Leroy ·");
  expect(await lineOf("Suite")).toHaveTextContent("Vous ·");
  expect(await lineOf("Ancien")).toHaveTextContent("Votre entreprise ·");
});

it("creates the account of an invited colleague", async () => {
  const fetchMock = mockApi({
    "/api/auth/team-invitation": { company: "Acme", email: PAUL.email },
    "/api/auth/join-company": { email: PAUL.email },
    "/api/auth/login": { access_token: "new", user: { ...PAUL, account_type: "company", company_id: 1 } },
  });
  renderPage(
    <AuthProvider>
      <App />
    </AuthProvider>,
    "/rejoindre#abc",
  );
  expect(await screen.findByRole("heading", { name: "Rejoindre Acme" })).toBeInTheDocument();
  expect(screen.getByLabelText("Votre e-mail")).toHaveValue(PAUL.email);
  await userEvent.type(screen.getByLabelText("Votre nom complet"), "Paul Roy");
  await userEvent.type(screen.getByLabelText(/Mot de passe/), "Secret123!");
  await userEvent.click(screen.getByRole("button", { name: "Rejoindre l'équipe" }));
  await waitFor(() => expect(getToken()).toBe("new"));
  expect(JSON.parse(called(fetchMock, "POST", "/api/auth/join-company")![1]!.body as string)).toMatchObject({ token: "abc", full_name: "Paul Roy" });
});

it("says when an invitation is over", async () => {
  mockApi({});
  renderPage(
    <AuthProvider>
      <App />
    </AuthProvider>,
    "/rejoindre#old",
  );
  expect(await screen.findByRole("alert")).toBeInTheDocument();
  expect(screen.queryByRole("button", { name: "Rejoindre l'équipe" })).not.toBeInTheDocument();
});

it("shows a recruiter who only reads nothing they cannot do", async () => {
  const offer = {
    id: 7, title: "Comptable", description: "Tenue des comptes", status: "published", expired: false, published_at: "2026-12-01", country: "France",
    city: "Lyon", region: "", contract_type: "CDI", work_mode: "", required_skills: [], preferred_skills: [], languages: [], certifications: [],
    min_score: 0, applications: 1, new_applications: 0,
  };
  open({ ...PAUL, role: "read", company_role: "read" } as typeof OWNER, "/offres/7", {
    "/api/company/offers/7": offer,
    "/api/company/offers/7/applications": {
      applications: [{ id: 3, offer_id: 7, candidate_id: 5, name: "Léa Petit", status: "received", score: 80, seen: true, created_at: "2026-12-02", notes: [], interview: null, test: null }],
    },
    "/api/company/offers/7/candidates": { candidates: [] },
  });
  expect(await screen.findByRole("heading", { name: "Léa Petit" })).toBeInTheDocument();
  expect(screen.getByLabelText("Statut de la candidature")).toBeDisabled();
  for (const name of ["Écrire", "Fermer l'offre", "Répondre à plusieurs candidats", "Inviter plusieurs candidats", "Proposer un entretien", "Ajouter une note"])
    expect(screen.queryByRole("button", { name })).not.toBeInTheDocument();
  expect(screen.queryByRole("link", { name: "Modifier" })).not.toBeInTheDocument();
});
