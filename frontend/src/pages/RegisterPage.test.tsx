import { screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { keepPendingCv, pendingCvFor } from "../lib/pendingCv";
import { mockApi, renderPage } from "../test/utils";
import { AnalysisPage } from "./AnalysisPage";
import { RegisterPage } from "./RegisterPage";

const EMAIL = "jane@example.com";
const login = vi.fn();
const ready = {
  id: 1,
  email: EMAIL,
  target_job_title: "Comptable",
  contract_type: "CDI",
  experience_level: "junior",
  selected_countries: ["France"],
  admin_regions: ["Île-de-France"],
  selected_departments: [{ code: "75", name: "Paris", region: "Île-de-France" }],
  selected_cities: ["Paris"],
};
let current: object = ready;
vi.mock("../auth/AuthContext", () => ({ useAuth: () => ({ user: current, login, setUser: vi.fn() }) }));
beforeEach(() => {
  current = ready;
  keepPendingCv("", null);
});
afterEach(() => vi.unstubAllGlobals());

const cv = new File(["%PDF"], "cv-jane.pdf", { type: "application/pdf" });

it("creates an account with a name, an e-mail and a password only", async () => {
  const fetchMock = mockApi({ "/api/auth/register": { message: "ok" } });
  renderPage(<RegisterPage />);
  expect(screen.getAllByRole("textbox")).toHaveLength(2);
  await userEvent.type(screen.getByLabelText("Nom complet"), "Jane Doe");
  await userEvent.type(screen.getByLabelText("E-mail"), EMAIL);
  await userEvent.type(screen.getByLabelText(/Mot de passe/), "Secret123!");
  await userEvent.type(screen.getByLabelText(/Date de naissance/), "2000-05-31");
  await userEvent.click(screen.getByRole("button", { name: "Créer mon compte" }));
  await waitFor(() => expect(login).toHaveBeenCalledWith(EMAIL, "Secret123!"));
  const sent = fetchMock.mock.calls.find(([url]) => url === "/api/auth/register")![1]!.body as string;
  expect(JSON.parse(sent)).toEqual({ full_name: "Jane Doe", birth_date: "2000-05-31", email: EMAIL, password: "Secret123!", preferred_language: "fr", country: "France" });
});

const PARIS = {
  selected_countries: ["France"],
  admin_regions: ["Île-de-France"],
  selected_departments: [{ code: "75", name: "Paris", region: "Île-de-France" }],
  selected_cities: ["Paris"],
};

function firstVisit(reading: unknown) {
  return mockApi({
    "/api/meta/options": { contract_types: ["CDI"], experience_levels: [{ value: "junior", label: "Junior" }], countries: ["France"] },
    "/api/meta/analysis": { providers: [], depths: [], default_provider: "all", default_depth: "standard", max_pdf_mb: 10 },
    "/api/geo": [],
    "/api/geo/fr/cities": [
      { name: "Lyon", department: { code: "69", name: "Rhône", region: "Auvergne-Rhône-Alpes" } },
      { name: "Paris", department: { code: "75", name: "Paris", region: "Île-de-France" } },
    ],
    "/api/me/cv": { document: null },
    "/api/analysis-jobs/latest": { job: null },
    "/api/analysis-jobs/upload": { job_id: 3, error: "" },
    ...(reading ? { "/api/me/background/from-cv": reading } : {}),
    "/api/users/me": { user: { id: 1, email: EMAIL, target_job_title: "Comptable", ...PARIS } },
  });
}

it("asks for the CV first, fills in the search with it, then starts the analysis at once", async () => {
  current = { id: 1, email: EMAIL, ...PARIS };
  const fetchMock = firstVisit({ background: {}, target_job_title: "Comptable", experience_level: "junior" });
  renderPage(<AnalysisPage />);
  expect(await screen.findByText("Commencez par votre CV")).toBeInTheDocument();
  expect(screen.queryByLabelText("Poste visé")).not.toBeInTheDocument();

  await userEvent.upload(screen.getByLabelText(/CV \(PDF ou Word\)/), cv);
  await waitFor(() => expect(screen.getByLabelText("Poste visé")).toHaveValue("Comptable"));
  expect(screen.getByLabelText("Expérience")).toHaveValue("junior");
  expect(screen.getByText("cv-jane.pdf")).toBeInTheDocument();

  await userEvent.click(screen.getByRole("button", { name: "Voir mes offres" }));
  const sent = () => fetchMock.mock.calls.find(([url]) => url === "/api/analysis-jobs/upload");
  await waitFor(() => expect(sent()).toBeDefined());
  expect(((sent()![1]!.body as FormData).get("pdf") as File).name).toBe("cv-jane.pdf");
  const saved = fetchMock.mock.calls.find(([url]) => url === "/api/users/me")![1]!.body as string;
  expect(JSON.parse(saved)).toMatchObject({ target_job_title: "Comptable", experience_level: "junior", selected_cities: ["Paris"] });
});

it("asks for cities only, and finds their departments and regions", async () => {
  current = { id: 1, email: EMAIL };
  const fetchMock = firstVisit({ background: {}, target_job_title: "Comptable", experience_level: "junior" });
  renderPage(<AnalysisPage />);
  await userEvent.upload(await screen.findByLabelText(/CV \(PDF ou Word\)/), cv);
  await waitFor(() => expect(screen.getByLabelText("Poste visé")).toHaveValue("Comptable"));
  expect(screen.queryByText("Régions")).toBeNull();
  await userEvent.click(screen.getByRole("button", { name: "Voir mes offres" }));
  expect(screen.getByText("Écrivez votre ville, puis choisissez-la dans la liste.")).toBeInTheDocument();

  await userEvent.type(screen.getByLabelText(/^Ville/), "lyo");
  await userEvent.click(await screen.findByRole("button", { name: /^Lyon/ }));
  expect(screen.getByLabelText("Chercher aussi autour : tout le département Rhône")).toBeChecked();
  await userEvent.type(screen.getByLabelText(/^Ajouter une autre ville/), "par{Enter}");
  expect(screen.getByLabelText(/tous les départements de ces villes \(Rhône, Paris\)/)).toBeChecked();
  await userEvent.click(screen.getByRole("button", { name: "Voir mes offres" }));
  const saved = () => fetchMock.mock.calls.find(([url]) => url === "/api/users/me");
  await waitFor(() => expect(saved()).toBeDefined());
  expect(JSON.parse(saved()![1]!.body as string)).toMatchObject({
    home_city: "Lyon",
    all_cities: true,
    admin_regions: ["Auvergne-Rhône-Alpes", "Île-de-France"],
    selected_departments: [{ code: "69" }, { code: "75" }],
    selected_cities: [],
  });
});

it("lets the candidate fill in the search when the CV cannot be read", async () => {
  current = { id: 1, email: EMAIL };
  firstVisit(null);
  renderPage(<AnalysisPage />);
  await userEvent.upload(await screen.findByLabelText(/CV \(PDF ou Word\)/), cv);
  expect(await screen.findByText(/n'a pas pu remplir cette page/)).toBeInTheDocument();
  expect(screen.getByLabelText("Poste visé")).toBeRequired();
});

it("offers the CV of the profile for the first analysis, with the options folded", async () => {
  keepPendingCv(EMAIL, cv);
  const fetchMock = mockApi({
    "/api/meta/analysis": {
      providers: [{ value: "all", label: "Tous" }],
      default_provider: "all",
      depths: [{ value: "standard", label: "Standard", offers: 30 }],
      default_depth: "standard",
      max_pdf_mb: 10,
    },
    "/api/me/cv": { document: null },
    "/api/analysis-jobs/latest": { job: null },
    "/api/analysis-jobs/upload": { job_id: 3, error: "" },
  });
  renderPage(<AnalysisPage />);
  expect(await screen.findByText("cv-jane.pdf")).toBeInTheDocument();
  expect(screen.getByText("Options avancées").closest("details")).not.toHaveAttribute("open");
  await screen.findByRole("option", { name: "Tous" });
  await userEvent.click(screen.getByRole("button", { name: "Lancer l'analyse" }));
  await waitFor(() => expect(pendingCvFor(EMAIL)).toBeNull());
  const sent = fetchMock.mock.calls.find(([url]) => url === "/api/analysis-jobs/upload")![1]!.body as FormData;
  expect((sent.get("pdf") as File).name).toBe("cv-jane.pdf");
  expect(sent.get("analysis_depth")).toBe("standard");
});

it("never offers the CV of someone else", () => {
  keepPendingCv("someone@example.com", cv);
  expect(pendingCvFor(EMAIL)).toBeNull();
});
