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
vi.mock("../auth/AuthContext", () => ({ useAuth: () => ({ user: current, login }) }));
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
  await userEvent.click(screen.getByRole("button", { name: "Créer mon compte" }));
  await waitFor(() => expect(login).toHaveBeenCalledWith(EMAIL, "Secret123!"));
  const sent = fetchMock.mock.calls.find(([url]) => url === "/api/auth/register")![1]!.body as string;
  expect(JSON.parse(sent)).toEqual({ full_name: "Jane Doe", email: EMAIL, password: "Secret123!", preferred_language: "fr" });
});

it("asks for the search once, before the first analysis", async () => {
  current = { id: 1, email: EMAIL };
  mockApi({ "/api/meta/options": { contract_types: ["CDI"], experience_levels: [], countries: ["France"] }, "/api/geo": [] });
  renderPage(<AnalysisPage />);
  expect(await screen.findByText("Que cherchez-vous ?")).toBeInTheDocument();
  expect(screen.getByLabelText("Poste visé")).toBeRequired();
  expect(screen.queryByRole("button", { name: "Lancer l'analyse" })).not.toBeInTheDocument();
});

it("offers the CV of the profile for the first analysis, with the options folded", async () => {
  keepPendingCv(EMAIL, cv);
  const fetchMock = mockApi({
    "/api/meta/analysis": {
      providers: [{ value: "all", label: "Tous" }],
      default_provider: "all",
      depths: [{ value: "standard", label: "Standard", offers: 60 }],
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
