import { screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, expect, it, vi } from "vitest";
import { App } from "../../App";
import { setToken } from "../../api/client";
import { AuthProvider } from "../../auth/AuthContext";
import { FollowedCompanies } from "../../components/FollowCompany";
import { mockApi, renderPage } from "../../test/utils";

const CFA = "CFA des Ateliers";
const details = { user_id: 5, name: CFA, city: "Lyon", postal_code: "69002", registration_number: "73282932000074", contact_name: "Nora", contact_role: "", phone: "0400000000" };
const home = {
  school: { ...details, status: "approved" }, code: "abc", students: 3, found: 1, support_unread: 0,
  named: [{ id: 1, name: "Camille Durand", found: false }, { id: 2, name: "Lucas Bernard", found: true }],
};
const mine = { name: CFA, city: "Lyon", show_name: false, found: false, found_by: "", joined_at: "2026-12-20T10:00:00Z" };

const open = (path: string) =>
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

it("shows a school its link, its figures and only the names it may see", async () => {
  setToken("token");
  mockApi({ "/api/users/me": { id: 5, full_name: "Nora", account_type: "school" }, "/api/school": home });
  open("/");
  expect(await screen.findByLabelText("Lien d'invitation")).toHaveValue(`${window.location.origin}/ecole#abc`);
  expect(screen.getByText("Camille Durand").closest("li")).toHaveTextContent("Cherche encore");
  expect(screen.getByText("Lucas Bernard").closest("li")).toHaveTextContent("A trouvé");
  expect(screen.getByText("1 élève est compté sans montrer son nom.")).toBeInTheDocument();
  expect(screen.queryByText("Assistance vocale")).not.toBeInTheDocument();
});

it("gives no link before the approval", async () => {
  setToken("token");
  mockApi({
    "/api/users/me": { id: 5, full_name: "Nora", account_type: "school" },
    "/api/school": { ...home, school: { ...details, status: "pending" }, code: "", students: 0, found: 0, named: [] },
  });
  open("/");
  expect(await screen.findByText(/attend la validation/)).toBeInTheDocument();
  expect(screen.queryByLabelText("Lien d'invitation")).not.toBeInTheDocument();
});

it("brings a visitor back to the invitation after the sign-up", async () => {
  mockApi({ "/api/auth/school-invitation": { name: CFA, city: "Lyon" } });
  open("/ecole#abc");
  await userEvent.click(await screen.findByRole("link", { name: "Créer mon compte" }));
  expect(sessionStorage.getItem("dowsonbost.return-to")).toBe("/ecole#abc");
});

it("lets a student agree, then say that they found", async () => {
  setToken("token");
  let school: object | null = null;
  const bodies: object[] = [];
  mockApi({
    "/api/users/me": { id: 1, full_name: "Camille", email: "camille@cfa.fr", account_type: "candidate" },
    "/api/auth/school-invitation": { name: CFA, city: "Lyon", domains: ["cfa.fr"] },
    "/api/meta/options": { contract_types: ["CDI", "Alternance", "Stage"] },
    "/api/company-offers/all": { offers: [], total: 0, page_size: 20 },
    "/api/me/school": (init?: RequestInit) => {
      if (init?.body) {
        bodies.push(JSON.parse(String(init.body)));
        school = init.method === "POST" ? mine : { ...mine, found: true, found_by: "student" };
      }
      return { school };
    },
  });
  open("/ecole#abc");
  const button = await screen.findByRole("button", { name: "Rejoindre mon école" });
  expect(button).toBeDisabled();
  await userEvent.click(screen.getByLabelText(`J'accepte que ${CFA} me compte parmi ses élèves`));
  expect(button).toBeDisabled(); // what they look for is still missing
  await userEvent.click(screen.getByRole("button", { name: "Stage" }));
  await userEvent.click(screen.getByRole("button", { name: "CDI" }));
  await userEvent.click(button);
  await userEvent.click(await screen.findByRole("link", { name: CFA })); // from the offers to the card of the profile
  await userEvent.click(await screen.findByRole("button", { name: "J'ai trouvé un contrat" }));
  expect(await screen.findByText(/^Bravo/)).toBeInTheDocument();
  await waitFor(() => expect(bodies).toEqual([{ code: "abc", agreed: true, show_name: false, contracts: ["Stage", "CDI"] }, { found: true }]));
});

it("shows the offers of the region, and copies one for the students", async () => {
  setToken("token");
  const writeText = vi.fn(async () => {});
  vi.stubGlobal("navigator", Object.assign(Object.create(navigator), { clipboard: { writeText } }));
  const offer = { title: "Apprenti cuisinier", company: "Colisée", location: "Lyon, France", url: "https://jobs.test/9", source: "Site carrière entreprise", published_at: "2026-12-18T09:00:00Z" };
  const mock = mockApi({
    "/api/users/me": { id: 5, full_name: "Nora", account_type: "school" },
    "/api/school": home,
    "/api/meta/options": { contract_types: ["CDI", "Alternance", "Stage"] },
    "/api/school/week": (init?: RequestInit) => (init?.method === "PUT" ? { summary: false } : { region: "Bretagne", joined: 2, found: 0, offers: 4, summary: true, email: true }),
    "/api/school/proposals": { offers: [] },
    "/api/school/sent-offers": { sent_at: "2026-12-27T10:00:00Z", students: 3 },
    "/api/school/sent-offers/take-back": { ok: true },
    "/api/school/shares": { shared_at: "2026-12-27T10:00:00Z" },
    "/api/school/offers": { offers: [offer], total: 1, page_size: 20 },
  });
  open("/");
  expect(await screen.findByText("Nouvelles offres pour vos élèves : 4")).toBeInTheDocument();
  expect(screen.getByText("Nouveaux élèves inscrits : 2")).toBeInTheDocument();
  await userEvent.click(screen.getByLabelText(/^M'envoyer un résumé le lundi matin/));
  await waitFor(() => expect(screen.getByLabelText(/^M'envoyer un résumé le lundi matin/)).not.toBeChecked());
  await userEvent.click(screen.getByRole("link", { name: "Envoyer à mes élèves" }));
  await waitFor(() => expect(mock.mock.calls.some(([url]) => url.startsWith("/api/school/offers?") && url.includes("place=Bretagne") && url.includes("days=7"))).toBe(true));
  await userEvent.click(await screen.findByRole("button", { name: "Envoyer à mes élèves : Apprenti cuisinier" }));
  expect(await screen.findByText("C'est envoyé. Élèves qui la voient sur leur accueil : 3")).toBeInTheDocument();
  await userEvent.click(screen.getByRole("button", { name: "Retirer l'offre : Apprenti cuisinier" }));
  expect(await screen.findByRole("button", { name: "Envoyer à mes élèves : Apprenti cuisinier" })).toBeInTheDocument();
  await userEvent.click(screen.getByRole("button", { name: "Partager ailleurs : Apprenti cuisinier" }));
  expect(writeText).toHaveBeenCalledWith("Offre à voir : Apprenti cuisinier, chez Colisée\nhttps://jobs.test/9");
  expect(await screen.findByText("Texte copié, collez-le dans votre message")).toBeInTheDocument();
  expect(await screen.findByText(/^Partagée le 27/)).toBeInTheDocument();
  expect(screen.queryByRole("button", { name: /Enregistrer/ })).toBeNull();

  expect(screen.getByText(/^Indiquez un métier pour voir aussi les CDI/)).toBeInTheDocument();
  await userEvent.click(screen.getByRole("button", { name: "Stage" }));
  await waitFor(() => expect(mock.mock.calls.some(([url]) => url.startsWith("/api/school/offers?") && url.includes("contract=Stage"))).toBe(true));

  await userEvent.click(screen.getByRole("button", { name: "Effacer les filtres" }));
  await userEvent.click(await screen.findByRole("button", { name: "Voir seulement ma région : Bretagne" }));
  expect(screen.getByLabelText("Ville ou région")).toHaveValue("Bretagne");
});

it("writes the public page of a school, that a visitor can read", async () => {
  setToken("token");
  const page = { school: { id: 5, name: CFA, city: "Lyon", region: "Auvergne-Rhône-Alpes", website: "", description: "", trainings: "" }, online: false };
  const bodies: object[] = [];
  mockApi({
    "/api/users/me": { id: 5, full_name: "Nora", account_type: "school" },
    "/api/school": home,
    "/api/school/team": { members: [], invitations: [] },
    "/api/school/page": (init?: RequestInit) => {
      if (init?.method !== "PUT") return page;
      bodies.push(JSON.parse(String(init.body)));
      return { school: { ...page.school, description: "Un CFA." }, online: true };
    },
  });
  const view = open("/profil?onglet=page");
  await userEvent.type(await screen.findByLabelText("Présentation de l'école"), "Un CFA.");
  await userEvent.click(screen.getByLabelText(/^Montrer cette page aux candidats/));
  await userEvent.click(screen.getByRole("button", { name: "Enregistrer" }));
  expect(await screen.findByRole("link", { name: "Voir ma page publique" })).toHaveAttribute("href", "/ecoles/5-cfa-des-ateliers");
  expect(bodies).toEqual([{ description: "Un CFA.", trainings: "", website: "", online: true }]);
  view.unmount();

  setToken(null);
  mockApi({ "/api/schools/5": { school: { ...page.school, description: "Un CFA.", trainings: "CAP Cuisine" }, online: true } });
  open("/ecoles/5-cfa-des-ateliers");
  expect(await screen.findByRole("heading", { level: 1, name: CFA })).toBeInTheDocument();
  expect(screen.getByText("CAP Cuisine")).toBeInTheDocument();
  expect(document.querySelector('meta[name="robots"]')).toHaveAttribute("content", "noindex");
  expect(screen.getByRole("button", { name: "Signaler cette page" })).toBeInTheDocument();
});

it("lets a candidate find the companies and the schools", async () => {
  setToken("token");
  const base = { logo: "", city: "Lyon", country: "France", sector: "", region: "", trainings: "", offers: 0 };
  mockApi({
    "/api/users/me": { id: 2, full_name: "Léa", account_type: "candidate" },
    "/api/me/followed-companies": { companies: [] },
    "/api/me/directory": {
      total: 2,
      page_size: 20,
      results: [
        { ...base, kind: "company", id: 9, name: "Acme", offers: 3 },
        { ...base, kind: "school", id: 5, name: CFA, trainings: "CAP Cuisine\nBTS Commerce" },
      ],
    },
  });
  open("/entreprises");
  expect(await screen.findByRole("link", { name: `Voir la page : ${CFA}` })).toHaveAttribute("href", "/ecoles/5-cfa-des-ateliers");
  expect(screen.getByRole("link", { name: "Voir la page : Acme" })).toHaveAttribute("href", "/entreprises/9-acme");
  expect(screen.getByText("Offres en cours (3)")).toBeInTheDocument();
  expect(screen.getByText("CAP Cuisine · BTS Commerce")).toBeInTheDocument();
  expect(await screen.findAllByRole("button", { name: "Suivre" })).toHaveLength(2);
});

it("lets a candidate follow a school", async () => {
  setToken("token");
  let companies: object[] = [];
  mockApi({
    "/api/users/me": { id: 2, full_name: "Léa", account_type: "candidate" },
    "/api/schools/5": {
      school: { id: 5, name: CFA, city: "Lyon", region: "", website: "", description: "Un CFA.", trainings: "", posts: [] },
      online: true,
    },
    "/api/me/followed-companies": () => ({ companies }),
    "/api/me/followed-companies/5": () => {
      companies = [{ id: 5, name: CFA, logo: "", kind: "school", online: true }];
      return {};
    },
  });
  const view = open("/ecoles/5");
  await userEvent.click(await screen.findByRole("button", { name: "Suivre" }));
  expect(await screen.findByRole("button", { name: "Ne plus suivre" })).toBeInTheDocument();
  view.unmount();
  renderPage(<FollowedCompanies />);
  expect(await screen.findByRole("heading", { name: "Écoles suivies" })).toBeInTheDocument();
  expect(screen.getByRole("link", { name: CFA })).toHaveAttribute("href", "/ecoles/5-cfa-des-ateliers");
  expect(screen.queryByText("Entreprises suivies")).not.toBeInTheDocument();
});

it("tells a refused school why, and where to correct it", async () => {
  setToken("token");
  mockApi({
    "/api/users/me": { id: 5, full_name: "Nora", account_type: "school" },
    "/api/school": {
      ...home, school: { ...details, status: "refused", refusal_reason: "Le SIRET est celui d'une autre école." }, code: "", students: 0, found: 0, named: [],
    },
  });
  open("/");
  expect(await screen.findByText(/Le SIRET est celui d'une autre école/)).toHaveTextContent("Raison indiquée par l'administrateur");
  expect(screen.getByRole("link", { name: "Corriger" })).toHaveAttribute("href", "/profil");
});

it("asks for a code sent to an address of the school, or for the agreement of the school", async () => {
  setToken("token");
  const bodies: object[] = [];
  let answer: object = { school: null, request: null };
  mockApi({
    "/api/users/me": { id: 1, full_name: "Camille", email: "camille@mail.test", target_job_title: "Vendeur", account_type: "candidate" },
    "/api/auth/school-invitation": { name: CFA, city: "Lyon", domains: ["cfa.fr"] },
    "/api/me/school/email-code": (init?: RequestInit) => {
      bodies.push(JSON.parse(String(init?.body)));
      return { message: "Un code a été envoyé." };
    },
    "/api/me/school/request": () => (answer = { school: null, request: null }),
    "/api/me/school": (init?: RequestInit) => {
      if (init?.body) {
        bodies.push(JSON.parse(String(init.body)));
        answer = { school: null, request: { name: CFA, asked_at: "2026-12-28T10:00:00Z", refused: false } };
      }
      return answer;
    },
  });
  open("/ecole#abc");
  const button = await screen.findByRole("button", { name: "Rejoindre mon école" });
  await userEvent.click(screen.getByLabelText(`J'accepte que ${CFA} me compte parmi ses élèves`));
  await userEvent.type(screen.getByLabelText(/^Votre adresse e-mail de l'école/), "camille@cfa.fr");
  await userEvent.click(screen.getByRole("button", { name: "Recevoir un code" }));
  await screen.findByLabelText(/^Code reçu par e-mail/);
  expect(button).toBeDisabled();
  await userEvent.type(screen.getByLabelText(/^Code reçu par e-mail/), "ABCD2345");
  expect(button).toBeEnabled();

  await userEvent.click(screen.getByRole("button", { name: "Je n'ai pas d'adresse de l'école" }));
  await userEvent.click(screen.getByRole("button", { name: "Envoyer ma demande" }));
  expect(await screen.findByText(/^Demande envoyée à CFA des Ateliers/)).toBeInTheDocument();
  expect(bodies).toEqual([{ code: "abc", email: "camille@cfa.fr" }, { code: "abc", agreed: true, show_name: false, contracts: [], ask: true }]);
  await userEvent.click(screen.getByRole("button", { name: "Annuler ma demande" }));
  await userEvent.click(await screen.findByRole("button", { name: "J'ai une adresse de l'école" }));
  expect(screen.getByLabelText(/^Votre adresse e-mail de l'école/)).toBeInTheDocument();
});

it("lets a school name its addresses and answer the requests", async () => {
  setToken("token");
  const bodies: object[] = [];
  let shown = { ...home, domains: [] as string[], suggested_domain: "cfa.fr", requests: [{ id: 7, name: "Inès Moreau", asked_at: "2026-12-28T10:00:00Z" }, { id: 8, name: "Paul Roy", asked_at: "2026-12-28T11:00:00Z" }] };
  mockApi({
    "/api/users/me": { id: 5, full_name: "Nora", account_type: "school" },
    "/api/school": () => shown,
    "/api/school/requests": (init?: RequestInit) => {
      bodies.push(JSON.parse(String(init?.body)));
      shown = { ...shown, requests: shown.requests.slice(1) };
      return { answered: 1 };
    },
    "/api/school/email-domains": (init?: RequestInit) => {
      bodies.push(JSON.parse(String(init?.body)));
      shown = { ...shown, domains: ["cfa.fr"] };
      return { domains: ["cfa.fr"] };
    },
  });
  open("/");
  expect(await screen.findByLabelText(/^Fin des adresses e-mail de vos élèves/)).toHaveValue("cfa.fr");
  await userEvent.click(screen.getByRole("button", { name: "Enregistrer" }));
  expect(await screen.findByText(/^Les adresses en @cfa.fr entrent tout de suite/)).toBeInTheDocument();
  expect(screen.getByRole("button", { name: "Accepter les 2 demandes" })).toBeInTheDocument();
  await userEvent.click(screen.getByRole("button", { name: "Accepter : Inès Moreau" }));
  await waitFor(() => expect(screen.queryByText("Inès Moreau")).toBeNull());
  await userEvent.click(screen.getByRole("button", { name: "Refuser : Paul Roy" }));
  await waitFor(() => expect(screen.queryByText("Paul Roy")).toBeNull());
  expect(bodies).toEqual([{ domains: ["cfa.fr"] }, { students: [7], accept: true }, { students: [8], accept: false }]);
});

it("shows the report of a school and asks the students without news", async () => {
  setToken("token");
  const print = vi.fn();
  vi.stubGlobal("print", print);
  let to_ask = 2;
  mockApi({
    "/api/users/me": { id: 5, full_name: "Nora", account_type: "school" },
    "/api/school": home,
    "/api/school/ask-news": () => {
      to_ask = 0;
      return { asked: 2 };
    },
    "/api/school/report": () => ({
      name: CFA, city: "Lyon", made_at: "2026-12-28T10:00:00Z", students: 8, found: 3, hired_here: 1, searching: 5, silent: 2, to_ask, median_days: 24,
      months: [{ month: "2026-12", joined: 2, found: 1 }, { month: "2026-11", joined: 0, found: 0 }, { month: "2026-10", joined: 6, found: 2 }, { month: "2026-09", joined: 0, found: 0 }],
    }),
  });
  open("/bilan");
  expect(await screen.findByText("décembre 2026")).toBeInTheDocument();
  expect(screen.getByText("novembre 2026")).toBeInTheDocument();
  expect(screen.queryByText("septembre 2026")).toBeNull(); // nobody had joined yet
  expect(screen.getByText(/en 24 jours ou moins/)).toBeInTheDocument();
  await userEvent.click(screen.getByRole("button", { name: "Leur demander par e-mail (2)" }));
  expect(await screen.findByText(/^E-mails envoyés : 2/)).toBeInTheDocument();
  await userEvent.click(screen.getByRole("button", { name: "Imprimer ou enregistrer en PDF" }));
  expect(print).toHaveBeenCalled();
});

it("sends on or puts aside the offers that companies propose", async () => {
  setToken("token");
  const proposed = [1, 2].map((id) => ({ id, title: `Vendeur ${id}`, city: "Lyon", country: "France", contract_type: "CDI", published_at: "2026-12-18T09:00:00Z", company: { id: 9, name: "Acme" }, shared_at: "", sent_at: "" }));
  const mock = mockApi({
    "/api/users/me": { id: 5, full_name: "Nora", account_type: "school" },
    "/api/school": home,
    "/api/meta/options": { contract_types: ["CDI"] },
    "/api/school/week": { region: "", joined: 0, found: 0, offers: 0, proposals: 2, summary: true, email: false },
    "/api/school/proposals/2": { ok: true },
    "/api/school/proposals": { offers: proposed },
    "/api/school/sent-offers": { sent_at: "2026-12-27T10:00:00Z", students: 2 },
    "/api/school/offers": { offers: [], total: 0, page_size: 20 },
  });
  open("/");
  await userEvent.click(await screen.findByRole("link", { name: "Voir ces offres" }));
  await userEvent.click(await screen.findByRole("button", { name: "Pas pour mes élèves : Vendeur 2" }));
  await waitFor(() => expect(screen.queryByText("Vendeur 2")).toBeNull());
  await userEvent.click(screen.getByRole("button", { name: "Envoyer à mes élèves : Vendeur 1" }));
  expect(await screen.findByText(/^C'est envoyé/)).toBeInTheDocument();
  expect(mock.mock.calls.some(([url, init]) => url === "/api/school/proposals/2" && init?.method === "DELETE")).toBe(true);
});
