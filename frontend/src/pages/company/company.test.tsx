import { fireEvent, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, expect, it, vi } from "vitest";
import { AuthProvider } from "../../auth/AuthContext";
import { mockApi, renderPage } from "../../test/utils";
import { CandidateSearchPage } from "./CandidateSearchPage";
import { EMPTY_COMPANY } from "./CompanyFields";
import { OfferFormPage } from "./OfferFormPage";
import { RegisterCompanyPage } from "./RegisterCompanyPage";

afterEach(() => vi.unstubAllGlobals());

const META = {
  "/api/meta/company": { sizes: ["10-49"], diplomas: ["none", "bac3"], languages: ["Anglais"] },
  "/api/meta/options": { countries: ["France"], sectors: [{ value: "Informatique", label: "Informatique" }], contract_types: ["CDI", "CDD"], experience_levels: [] },
  "/api/geo/fr/regions": [{ name: "Île-de-France", departments: [{ code: "75", name: "Paris" }] }],
  "/api/geo/fr/departments/75/communes": ["Paris"],
};
const home = (status: string) => ({ company: { ...EMPTY_COMPANY, name: "Acme", status, email: "rh@example.org" }, offers: [], unread: 0, support_unread: 0 });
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

it("publishes an offer with its own ATS filters", async () => {
  const fetchMock = mockApi({ ...META, "/api/company/offers": { id: 9 } });
  renderPage(<OfferFormPage />);
  await screen.findByRole("option", { name: "75 · Paris" });
  type("Intitulé du poste", "Développeur Python");
  type(/^Description/, "Vous développez nos services internes avec une équipe de cinq personnes.");
  type("Département", "75");
  type("Ville", "Paris");
  type(/Compétences obligatoires/, "Python, SQL ,");
  type("Expérience minimum (années)", "2");
  await userEvent.click(await screen.findByRole("button", { name: "Anglais" }));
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
    id: 7, name: "Jeanne M.", title: "Développeuse Python", experience_level: "junior", contract_type: "CDI", work_mode: "hybrid",
    places: ["Paris"], diploma: "bac3", languages: ["Anglais"], skills: ["Python"], conversation_id: null,
    match: { score: 78, found: ["Python"], missing: [], preferred_found: [], preferred_missing: [], missing_languages: [], failed: [], unknown: [] },
  };
  mockApi({ ...META, "/api/company": home("approved"), "/api/company/candidates/search": { candidates: [candidate] } });
  renderPage(<CandidateSearchPage />);
  type("Poste recherché", "Développeur Python");
  const button = screen.getByRole("button", { name: "Rechercher" });
  await vi.waitFor(() => expect(button).toBeEnabled());
  await userEvent.click(button);
  expect(await screen.findByText("Jeanne M. · Développeuse Python")).toBeInTheDocument();
  expect(screen.getByRole("button", { name: "Écrire" })).toBeInTheDocument();
});

it("keeps the search closed while the company waits for approval", async () => {
  mockApi({ ...META, "/api/company": home("pending") });
  renderPage(<CandidateSearchPage />);
  expect(await screen.findByText(/attend la validation de l'administrateur/)).toBeInTheDocument();
  expect(screen.getByRole("button", { name: "Rechercher" })).toBeDisabled();
});
