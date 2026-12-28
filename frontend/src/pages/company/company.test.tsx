import { fireEvent, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { useState } from "react";
import { Route, Routes } from "react-router-dom";
import { afterEach, expect, it, vi } from "vitest";
import { AuthProvider } from "../../auth/AuthContext";
import { mockApi, renderPage } from "../../test/utils";
import { CandidateSearchPage } from "./CandidateSearchPage";
import { EMPTY_OFFER } from "../../api/company";
import { EMPTY_BACKGROUND } from "../../api/background";
import { CompanyStatsPage } from "./CompanyStatsPage";
import { CompanyFields, EMPTY_COMPANY } from "./CompanyFields";
import { OfferFormPage } from "./OfferFormPage";
import { OfferPage } from "./OfferPage";
import { RegisterCompanyPage } from "./RegisterCompanyPage";

afterEach(() => vi.unstubAllGlobals());

const META = {
  "/api/meta/company": { sizes: ["10-49"], vat_prefixes: { France: "FR", Belgique: "BE" }, diplomas: ["none", "bac3"], languages: ["Anglais"] },
  "/api/meta/options": { countries: ["France", "Belgique", "Suisse"], sectors: [{ value: "Informatique", label: "Informatique" }], contract_types: ["CDI", "CDD"], experience_levels: [] },
  "/api/geo/fr/regions": [{ name: "Île-de-France", departments: [{ code: "75", name: "Paris" }] }],
  "/api/geo/fr/departments/75/communes": ["Paris"],
};
const home = (status: string) => ({ company: { ...EMPTY_COMPANY, name: "Acme", status, email: "rh@example.org", posts: [], page_views: 0, followers: 0 }, offers: [], unread: 0, support_unread: 0 });
const type = (label: string | RegExp, value: string) => fireEvent.change(screen.getByLabelText(label), { target: { value } });
const bodyOf = (fetchMock: ReturnType<typeof mockApi>, path: string) =>
  JSON.parse(fetchMock.mock.calls.find(([url, init]) => url === path && init?.method === "POST")![1]!.body as string);

it("registers a company in two steps", async () => {
  const fetchMock = mockApi({ ...META, "/api/auth/register-company": { message: "ok" } });
  renderPage(
    <AuthProvider>
      <RegisterCompanyPage />
    </AuthProvider>,
  );
  type("E-mail professionnel", "rh@example.org");
  type(/Mot de passe/, "motdepasse");
  type("Votre nom complet", "Jeanne Martin");
  type("Téléphone", "0102030405");
  await userEvent.click(screen.getByRole("button", { name: "Continuer" }));

  await screen.findByRole("option", { name: "Informatique" });
  await screen.findByRole("option", { name: "10-49" });
  type("Nom de l'entreprise", "Acme");
  type(/Numéro SIRET/, "73282932000074");
  type("Secteur", "Informatique");
  type("Nombre de salariés", "10-49");
  type("Adresse du siège", "1 rue de Paris");
  type("Code postal", "75001");
  type("Ville", "Paris");
  await userEvent.click(screen.getByRole("button", { name: "Créer mon compte" }));

  expect(bodyOf(fetchMock, "/api/auth/register-company")).toMatchObject({
    email: "rh@example.org",
    contact_name: "Jeanne Martin",
    name: "Acme",
    registration_number: "73282932000074",
    sector: "Informatique",
    size: "10-49",
  });
});

it("asks companies of the European Union for their VAT number", async () => {
  mockApi(META);
  const Form = () => {
    const [company, setCompany] = useState(EMPTY_COMPANY);
    return <CompanyFields value={company} onChange={setCompany} />;
  };
  renderPage(<Form />);
  await screen.findByRole("option", { name: "Belgique" });
  await screen.findByRole("option", { name: "10-49" });
  type("Pays", "Belgique");
  expect(screen.queryByLabelText(/SIRET/)).not.toBeInTheDocument();
  expect(screen.getByLabelText(/^Numéro d'immatriculation/)).toBeRequired();
  type(/^Numéro de TVA européen/, "BE0403170701");
  expect(screen.getByLabelText(/^Numéro d'immatriculation/)).not.toBeRequired();
  type("Pays", "Suisse");
  expect(screen.getByLabelText(/^Numéro d'immatriculation/)).toBeRequired();
  expect(screen.getByLabelText("Numéro de TVA (facultatif)")).toBeInTheDocument();
});

it("publishes an offer with its own ATS filters", async () => {
  const fetchMock = mockApi({ ...META, "/api/company": home("approved"), "/api/company/offers": { id: 9 } });
  renderPage(<AuthProvider><OfferFormPage /></AuthProvider>);
  await screen.findByRole("option", { name: "75 · Paris" });
  type("Intitulé du poste", "Développeur Python");
  type(/^Description/, "Vous développez nos services internes avec une équipe de cinq personnes.");
  type("Département", "75");
  type("Ville", "Paris");
  await userEvent.click(screen.getByRole("button", { name: "Continuer" }));
  expect(screen.getByRole("button", { name: /Le candidat recherché/ })).toHaveAttribute("aria-current", "step");
  await userEvent.click(screen.getByRole("button", { name: "Continuer" })); // a required skill is missing
  expect(screen.getByRole("button", { name: /Le candidat recherché/ })).toHaveAttribute("aria-current", "step");
  type(/Compétences obligatoires/, "Python, SQL ,");
  type("Expérience minimum (années)", "2");
  await userEvent.click(await screen.findByRole("button", { name: "Anglais" }));
  await userEvent.click(screen.getByRole("button", { name: "Continuer" }));
  await userEvent.click(screen.getByRole("button", { name: "Publier l'offre" }));

  expect(bodyOf(fetchMock, "/api/company/offers")).toMatchObject({
    status: "published",
    region: "Île-de-France",
    department_code: "75",
    required_skills: ["Python", "SQL"],
    min_experience_years: 2,
    languages: ["Anglais"],
    min_score: 50,
  });
});

it("searches candidates once the company is approved", async () => {
  const candidate = {
    id: 7, name: "Jeanne M.", title: "Développeuse Python", experience_level: "junior", contract_types: ["CDI", "CDD"], search_status: "open", work_mode: "hybrid",
    places: ["Paris"], diploma: "bac3", languages: ["Anglais"], skills: ["Python"], conversation_id: null, invited_offers: [], applied_offers: [],
    profile: { ...EMPTY_BACKGROUND, available_from: "now", experiences: [{ title: "Développeuse", company: "", city: "", start: "2021", end: "", current: true, description: "API" }] },
    match: { score: 78, found: ["Python"], missing: [], preferred_found: [], preferred_missing: [], missing_languages: [], failed: [], unknown: [] },
  };
  mockApi({ ...META, "/api/company": home("approved"), "/api/company/candidates/search": { candidates: [candidate] } });
  renderPage(<AuthProvider><CandidateSearchPage /></AuthProvider>);
  type("Poste recherché", "Développeur Python");
  const button = screen.getByRole("button", { name: "Rechercher" });
  await vi.waitFor(() => expect(button).toBeEnabled());
  await userEvent.click(button);
  expect(await screen.findByText("Jeanne M. · Développeuse Python")).toBeInTheDocument();
  expect(screen.getByRole("button", { name: "Écrire" })).toBeInTheDocument();
  expect(screen.getByText(/Disponible immédiatement/)).toBeInTheDocument();
  expect(screen.getByText("En poste, à l'écoute")).toBeInTheDocument();
  await userEvent.click(screen.getByRole("button", { name: "Voir le profil" }));
  expect(screen.getByText("Développeuse · 2021 – aujourd'hui")).toBeInTheDocument();
});

it("invites a candidate to apply to one of the open offers", async () => {
  const candidate = {
    id: 7, name: "Jeanne M.", title: "Développeuse Python", experience_level: "", contract_types: ["CDI"], search_status: "", work_mode: "tous",
    places: [], diploma: "", languages: [], skills: [], conversation_id: null, invited_offers: [3], applied_offers: [], profile: EMPTY_BACKGROUND,
    match: { score: 78, found: [], missing: [], preferred_found: [], preferred_missing: [], missing_languages: [], missing_certifications: ["Permis B"], failed: [], unknown: ["certifications"] },
  };
  const offer = (id: number, title: string, status = "published") => ({ ...EMPTY_OFFER, id, title, status, published_at: "" });
  const offers = [offer(3, "Déjà proposée"), offer(4, "Lead Python"), offer(5, "Data"), offer(6, "Brouillon", "draft")];
  const fetchMock = mockApi({
    ...META,
    "/api/company": { ...home("approved"), offers },
    "/api/company/candidates/search": { candidates: [candidate] },
    "/api/company/candidates/7/invite": { conversation_id: 2 },
  });
  renderPage(<AuthProvider><CandidateSearchPage /></AuthProvider>);
  type("Poste recherché", "Python");
  type("Disponible au plus tard le", "2030-01-01");
  await userEvent.click(screen.getByLabelText("Seulement les candidats qui se disent disponibles"));
  const button = screen.getByRole("button", { name: "Rechercher" });
  await vi.waitFor(() => expect(button).toBeEnabled());
  await userEvent.click(button);
  await userEvent.click(await screen.findByRole("button", { name: "Inviter à postuler" }));
  expect(screen.getByText("Permis B")).toBeInTheDocument();
  expect(bodyOf(fetchMock, "/api/company/candidates/search")).toMatchObject({ available_by: "2030-01-01", confirmed_only: false, available_only: true });
  expect(screen.getAllByRole("option").filter((o) => ["Déjà proposée", "Brouillon"].includes(o.textContent!))).toEqual([]);
  await userEvent.selectOptions(screen.getByLabelText("Pour quelle offre ?"), "Data");
  expect(screen.getByLabelText("Votre message")).toHaveValue("Bonjour Jeanne, votre profil correspond à notre offre « Data ». Souhaitez-vous postuler ?");
  await userEvent.click(screen.getByRole("button", { name: "Envoyer l'invitation" }));
  expect(await screen.findByText("Déjà invité")).toBeInTheDocument();
  expect(bodyOf(fetchMock, "/api/company/candidates/7/invite")).toMatchObject({ offer_id: 5 });
});

it("keeps the search closed while the company waits for approval", async () => {
  mockApi({ ...META, "/api/company": home("pending") });
  renderPage(<AuthProvider><CandidateSearchPage /></AuthProvider>);
  expect(await screen.findByText(/attend la validation de l'administrateur/)).toBeInTheDocument();
  expect(screen.getByRole("button", { name: "Rechercher" })).toBeDisabled();
});

it("counts the candidates who pass the filters while the offer is written", async () => {
  const fetchMock = mockApi({ ...META, "/api/company": home("approved"), "/api/company/candidates/count": { count: 12 } });
  renderPage(<AuthProvider><OfferFormPage /></AuthProvider>);
  await screen.findByRole("option", { name: "75 · Paris" });
  type("Intitulé du poste", "Développeur Python");
  type(/Compétences obligatoires/, "Python");
  expect(await screen.findByText("Candidats visibles qui passent ces filtres : 12", {}, { timeout: 3000 })).toBeInTheDocument();
  // Only once typing has stopped.
  const counts = fetchMock.mock.calls.filter(([url]) => String(url).endsWith("/count"));
  expect(JSON.parse(counts.at(-1)![1]!.body as string)).toMatchObject({ title: "Développeur Python", required_skills: ["Python"] });
  expect(counts).toHaveLength(1);
});

it("shows the message and the CV file of an applicant", async () => {
  const application = { id: 4, offer_id: 3, offer_title: "Dev", candidate_id: 7, name: "Jeanne Martin", status: "received", score: 82, seen: false, created_at: "2026-12-20T10:00:00Z" };
  mockApi({
    ...META,
    "/api/company": home("approved"),
    "/api/company/offers/": { ...EMPTY_OFFER, id: 3, title: "Dev", status: "published", published_at: "", applications: [application], candidates: [] },
    "/api/company/applications/4": {
      ...application, email: "jeanne@example.com", phone: "", background: EMPTY_BACKGROUND,
      cv_text: "Python", message: "Disponible en janvier.", cv_file: "pdf",
      match: { score: 82, found: ["Python"], missing: [], preferred_found: [], preferred_missing: [], missing_languages: [], failed: [], unknown: [] },
    },
  });
  renderPage(<AuthProvider><OfferPage /></AuthProvider>);
  await userEvent.click(await screen.findByRole("button", { name: "Voir le CV et les coordonnées" }));
  expect(await screen.findByText("Disponible en janvier.")).toBeInTheDocument();
  expect(screen.getByRole("button", { name: "Télécharger le CV (PDF)" })).toBeInTheDocument();
  expect(screen.getByText("Texte du CV")).toBeInTheDocument();
});

it("shows the applications of one step", async () => {
  const application = (id: number, name: string, status: string) => ({ id, offer_id: 3, offer_title: "Dev", candidate_id: id, name, status, score: 82, seen: true, created_at: "2026-12-20T10:00:00Z" });
  mockApi({
    ...META,
    "/api/company": home("approved"),
    "/api/company/offers/": {
      ...EMPTY_OFFER, id: 3, title: "Dev", status: "published", published_at: "", candidates: [],
      applications: [application(1, "Jeanne Martin", "received"), application(2, "Paul Roy", "interview"), application(3, "Lina Petit", "received")],
    },
  });
  renderPage(<AuthProvider><OfferPage /></AuthProvider>);
  expect(await screen.findByRole("button", { name: "Toutes (3)" })).toHaveAttribute("aria-pressed", "true");
  await userEvent.click(screen.getByRole("button", { name: "Entretien (1)" }));
  expect(screen.getByRole("heading", { name: "Paul Roy" })).toBeInTheDocument();
  expect(screen.queryByRole("heading", { name: "Jeanne Martin" })).not.toBeInTheDocument();
  await userEvent.click(screen.getByRole("button", { name: "Recrutée (0)" }));
  expect(screen.getByText("Aucune candidature à cette étape.")).toBeInTheDocument();
});

it("rejects several applications after a confirmation", async () => {
  const application = (id: number, name: string, status: string, interview = {}) => ({
    id, offer_id: 3, offer_title: "Dev", candidate_id: id, name, status, score: 82, seen: true, created_at: "2026-12-20T10:00:00Z", ...interview,
  });
  const fetchMock = mockApi({
    ...META,
    "/api/company": home("approved"),
    "/api/company/offers/3/reject": { rejected: 2 },
    "/api/company/offers/": {
      ...EMPTY_OFFER, id: 3, title: "Dev", status: "published", published_at: "", candidates: [],
      applications: [application(1, "Jeanne Martin", "received"), application(2, "Paul Roy", "hired"), application(3, "Lina Petit", "shortlisted"), application(4, "Omar Diallo", "received")],
    },
  });
  const sent = () => fetchMock.mock.calls.filter(([url]) => String(url).endsWith("/reject"));
  renderPage(<AuthProvider><OfferPage /></AuthProvider>);
  await userEvent.click(await screen.findByRole("button", { name: "Refuser plusieurs candidatures" }));
  expect(screen.queryByLabelText("Sélectionner Paul Roy")).not.toBeInTheDocument();
  expect(screen.getByRole("button", { name: "Refuser la sélection (0)" })).toBeDisabled();
  await userEvent.click(screen.getByRole("button", { name: "Tout cocher (3)" }));
  await userEvent.click(screen.getByRole("button", { name: "Refuser la sélection (3)" }));
  expect(screen.getByText("Jeanne Martin, Lina Petit, Omar Diallo")).toBeInTheDocument();
  // Another choice asks again.
  await userEvent.click(screen.getByLabelText("Sélectionner Lina Petit"));
  expect(screen.queryByRole("button", { name: "Refuser et prévenir les candidats" })).not.toBeInTheDocument();
  await userEvent.click(screen.getByRole("button", { name: "Refuser la sélection (2)" }));
  expect(sent()).toHaveLength(0);
  await userEvent.click(screen.getByRole("button", { name: "Refuser et prévenir les candidats" }));
  expect(await screen.findByText("Candidatures refusées : 2. Chaque candidat est prévenu par e-mail.")).toBeInTheDocument();
  expect(JSON.parse(sent()[0][1]!.body as string)).toEqual({ application_ids: [1, 4] });
  expect(screen.queryByLabelText("Sélectionner Jeanne Martin")).not.toBeInTheDocument();
});

it("starts a new offer from another one", async () => {
  const model = { ...EMPTY_OFFER, id: 3, title: "Vendeur", description: "Vous accueillez les clients et tenez la caisse du magasin.", contract_type: "CDI", country: "France", city: "Lyon", required_skills: ["Caisse"], image: "tok1", closes_on: "2026-01-31", status: "closed", published_at: "" };
  const fetchMock = mockApi({ ...META, "/api/company": home("approved"), "/api/company/offers/3": model, "/api/company/offers": { id: 9 } });
  renderPage(<AuthProvider><OfferFormPage /></AuthProvider>, "/offres/nouvelle?copie=3");
  expect(await screen.findByRole("heading", { name: "Dupliquer l'offre" })).toBeInTheDocument();
  expect(await screen.findByText(/^Copie de « Vendeur »/)).toBeInTheDocument();
  expect(screen.getByLabelText("Intitulé du poste")).toHaveValue("Vendeur");
  expect(screen.getByLabelText(/^Date limite/)).toHaveValue("");
  await userEvent.click(screen.getByRole("button", { name: "Garder en brouillon" }));
  expect(bodyOf(fetchMock, "/api/company/offers")).toMatchObject({ title: "Vendeur", required_skills: ["Caisse"], image: "tok1", closes_on: "", status: "draft" });
  expect(fetchMock.mock.calls.some(([, init]) => init?.method === "PUT")).toBe(false);
});

it("shows the picture of an offer before it is published", async () => {
  const fetchMock = mockApi({ ...META, "/api/company": home("approved"), "/api/company/offer-images": { image: "tok1" }, "/api/company/offers": { id: 9 } });
  renderPage(<AuthProvider><OfferFormPage /></AuthProvider>);
  await screen.findByRole("option", { name: "75 · Paris" });
  type("Département", "75");
  type("Intitulé du poste", "Développeur Python");
  type(/^Description/, "Vous développez nos services internes avec une équipe de cinq personnes.");
  type("Ville", "Paris");
  type(/Compétences obligatoires/, "Python");
  const field = screen.getByLabelText("Choisir l'image de l'offre");
  await userEvent.upload(field, new File([new Uint8Array(11 * 1024 * 1024)], "grande.png", { type: "image/png" }));
  expect(await screen.findByText("L'image dépasse 10 Mo.")).toBeInTheDocument();
  await userEvent.upload(field, new File(["x"], "equipe.png", { type: "image/png" }));
  expect(await screen.findByAltText("Image de l'offre Développeur Python")).toHaveAttribute("src", "/api/company-images/tok1");
  await userEvent.click(screen.getByRole("button", { name: "Garder en brouillon" }));
  expect(bodyOf(fetchMock, "/api/company/offers")).toMatchObject({ image: "tok1", status: "draft" });
  await userEvent.click(screen.getByRole("button", { name: /La publication/ }));
  await userEvent.click(screen.getByRole("button", { name: "Retirer" }));
  await vi.waitFor(() => expect(screen.queryByAltText(/Image de l'offre/)).not.toBeInTheDocument());
});

it("shows how an offer is doing", async () => {
  const application = { id: 4, offer_id: 3, offer_title: "Dev", candidate_id: 7, name: "Jeanne Martin", status: "hired", score: 82, seen: true, created_at: "2026-12-20T10:00:00Z" };
  const shown = (figures: object, applications: unknown[]) =>
    mockApi({
      ...META,
      "/api/company": home("approved"),
      "/api/company/offers/": { ...EMPTY_OFFER, id: 3, title: "Dev", status: "published", published_at: "2026-12-01T10:00:00Z", ...figures, applications, candidates: [] },
    });
  shown({ views: 8, days_to_hire: 19, schools: 2, from_schools: 1 }, [application]);
  const page = renderPage(<AuthProvider><OfferPage /></AuthProvider>);
  const stats = await screen.findByRole("region", { name: "Statistiques de l'offre" });
  // The numbers run up to their value.
  await vi.waitFor(() => expect([...stats.querySelectorAll(".stat-value")].map((e) => e.textContent)).toEqual(["8", "1", "13 %", "19 j"]), 3000);
  expect(screen.getByText("2 écoles ont partagé cette offre avec leurs élèves.")).toBeInTheDocument();
  expect(screen.getByText("Candidatures venues d'écoles : 1 sur 1")).toBeInTheDocument();
  page.unmount();
  shown({ views: 0, days_to_hire: null }, []);
  renderPage(<AuthProvider><OfferPage /></AuthProvider>);
  const empty = await screen.findByRole("region", { name: "Statistiques de l'offre" });
  expect([...empty.querySelectorAll(".stat-value")].map((e) => e.textContent)).toEqual(["0", "0", "–", "–"]);
  expect(screen.queryByText(/partagé cette offre|venues d'écoles|d'élève/)).toBeNull();
});

it("keeps an offer without a closing date online", async () => {
  let kept = false;
  const fetchMock = mockApi({
    ...META,
    "/api/company": home("approved"),
    "/api/company/offers/": () => ({
      ...EMPTY_OFFER, id: 3, title: "Dev", status: "published", published_at: "2026-10-28T10:00:00Z", applications: [], candidates: [],
      auto_closes_on: kept ? "2027-02-24" : "2026-12-27", closing_soon: !kept,
    }),
  });
  renderPage(<AuthProvider><OfferPage /></AuthProvider>);
  expect(await screen.findByText(/Elle se fermera le 27 déc. 2026/)).toBeInTheDocument();
  kept = true;
  await userEvent.click(screen.getByRole("button", { name: "Garder en ligne" }));
  expect(await screen.findByText(/se fermera d'elle-même le 24 févr. 2027/)).toBeInTheDocument();
  expect(fetchMock.mock.calls.some(([url, init]) => /\/renew$/.test(String(url)) && init?.method === "POST")).toBe(true);
});

it("adds up the offers and ranks them", async () => {
  const offer = (id: number, title: string, views: number, applications: number, hired: number, more = {}) =>
    ({ ...EMPTY_OFFER, id, title, status: "published", published_at: "2026-12-01T10:00:00Z", views, applications, hired, ...more });
  const offers = [
    offer(1, "Comptable", 60, 3, 1, { status: "closed" }),
    offer(2, "Vendeur", 20, 5, 0),
    offer(3, "Brouillon", 0, 0, 0, { status: "draft", published_at: "" }),
    ...[4, 5, 6, 7].map((id) => offer(id, `Poste ${id}`, 0, 0, 0)),
  ];
  mockApi({ "/api/company": { ...home("approved"), offers } });
  const page = renderPage(<AuthProvider><CompanyStatsPage /></AuthProvider>);
  const list = await screen.findByRole("list");
  const titles = () => within(list).getAllByRole("link").map((link) => link.textContent);
  expect(titles().slice(0, 2)).toEqual(["Vendeur", "Comptable"]);
  await vi.waitFor(() => expect([...document.querySelectorAll(".stat-value")].map((e) => e.textContent)).toEqual(["80", "8", "10 %", "1"]), 3000);
  await userEvent.selectOptions(screen.getByLabelText("Classer par"), "Vues");
  expect(titles().slice(0, 2)).toEqual(["Comptable", "Vendeur"]);
  expect(titles()).toHaveLength(5);
  await userEvent.click(screen.getByRole("button", { name: "Voir toutes les offres (6)" }));
  expect(titles()).toHaveLength(6);
  expect(titles()).not.toContain("Brouillon");
  page.unmount();
  mockApi({ "/api/company": { ...home("approved"), offers: [offers[2]] } });
  renderPage(<AuthProvider><CompanyStatsPage /></AuthProvider>);
  expect(await screen.findByText("Aucun chiffre pour le moment.")).toBeInTheDocument();
});

it("ranks the news by views, without the ones taken down", async () => {
  const news = (id: number, title: string, views: number, more = {}) =>
    ({ id, kind: "news", title, detail: "", body: "Texte", image: "", created_at: "2026-12-20T10:00:00Z", views, clicks: 2, ...more });
  const data = home("approved");
  const posts = [news(1, "Salon", 4), news(2, "Atelier", 30), news(3, "Retirée", 50, { removed: true }), news(4, "Léa", 0, { kind: "testimonial" })];
  mockApi({ "/api/company": { ...data, company: { ...data.company, posts, page_views: 12, followers: 3 }, offers: [] } });
  renderPage(<AuthProvider><CompanyStatsPage /></AuthProvider>);
  const list = await screen.findByRole("list");
  expect(within(list).getAllByRole("heading").map((title) => title.textContent)).toEqual(["Atelier", "Salon"]);
  expect(within(list).getByText("Vues : 30")).toBeInTheDocument();
  expect(within(list).getAllByText("Clics vers votre page : 2")).toHaveLength(2);
  expect(screen.getByText("Visites de la page : 12 · Abonnés : 3")).toBeInTheDocument();
});

it("brings back to the step of a field to correct, and saves an offer online from any step", async () => {
  const online = { ...EMPTY_OFFER, id: 3, title: "Dev", description: "d".repeat(60), department_code: "75", city: "Paris", required_skills: ["SQL"], status: "published", applications: [], candidates: [] };
  const fetchMock = mockApi({ ...META, "/api/company": home("approved"), "/api/company/offers/": online });
  renderPage(
    <AuthProvider>
      <Routes>
        <Route path="/offres/:id/modifier" element={<OfferFormPage />} />
        <Route path="*" element={<p>Offre</p>} />
      </Routes>
    </AuthProvider>,
    "/offres/3/modifier",
  );
  await screen.findByRole("option", { name: "75 · Paris" });
  type("Intitulé du poste", "");
  await userEvent.click(screen.getByRole("button", { name: /La publication/ })); // already written: every step opens
  await userEvent.click(screen.getByRole("button", { name: "Enregistrer" }));
  expect(screen.getByRole("button", { name: /Le poste/ })).toHaveAttribute("aria-current", "step");
  expect(fetchMock.mock.calls.some(([, init]) => init?.method === "PUT")).toBe(false);
  type("Intitulé du poste", "Développeur");
  await userEvent.click(screen.getByRole("button", { name: "Enregistrer" }));
  expect(await screen.findByText("Offre")).toBeInTheDocument();
});
