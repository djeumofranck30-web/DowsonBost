import { fireEvent, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { keepPendingCv, pendingCvFor } from "../lib/pendingCv";
import { mockApi, renderPage } from "../test/utils";
import { AnalysisPage } from "./AnalysisPage";
import { RegisterPage } from "./RegisterPage";

const EMAIL = "jane@example.com";
const login = vi.fn();
vi.mock("../auth/AuthContext", () => ({ useAuth: () => ({ user: { id: 1, email: "jane@example.com" }, login }) }));
beforeEach(() => keepPendingCv("", null));
afterEach(() => vi.unstubAllGlobals());

const cv = new File(["%PDF"], "cv-jane.pdf", { type: "application/pdf" });
const options = {
  contract_types: ["CDI"],
  experience_levels: [
    { value: "junior", label: "Junior" },
    { value: "confirme", label: "Confirmé" },
  ],
};
const found = { target_job_title: "Technicienne support", experience_level: "junior", skills_text: "Linux, Jira" };

async function fillAccount() {
  await userEvent.type(screen.getByLabelText("Nom complet"), "Jane Doe");
  await userEvent.type(screen.getByLabelText("E-mail"), EMAIL);
  await userEvent.type(screen.getByLabelText(/Mot de passe/), "Secret123!");
  await userEvent.click(screen.getByRole("button", { name: "Continuer" }));
}

it("asks for the experience instead of assuming one", async () => {
  mockApi({ "/api/meta/options": options });
  renderPage(<RegisterPage />);
  await fillAccount();
  await screen.findByRole("option", { name: "Junior" });
  const level = screen.getByLabelText("Expérience");
  expect(level).toHaveValue("");
  expect(level).toBeRequired();
  await userEvent.type(screen.getByLabelText("Poste visé"), "Comptable");
  await userEvent.click(screen.getByRole("button", { name: "Continuer" }));
  expect(screen.getByText("Étape 2 sur 3")).toBeInTheDocument();
  await userEvent.selectOptions(level, "junior");
  await userEvent.click(screen.getByRole("button", { name: "Continuer" }));
  expect(screen.getByText("Étape 3 sur 3")).toBeInTheDocument();
});

it("fills in the search from the CV", async () => {
  mockApi({ "/api/meta/options": options, "/api/auth/read-cv": found });
  renderPage(<RegisterPage />);
  await userEvent.upload(screen.getByLabelText(/Votre CV/), cv);
  expect(await screen.findByText(/Votre CV est lu/)).toBeInTheDocument();
  await fillAccount();
  await screen.findByRole("option", { name: "Junior" });
  expect(screen.getByLabelText("Poste visé")).toHaveValue("Technicienne support");
  expect(screen.getByLabelText("Expérience")).toHaveValue("junior");
  expect(screen.getByLabelText(/Compétences/)).toHaveValue("Linux, Jira");
});

it("keeps what was typed while the CV was being read", async () => {
  let answer = (_: unknown) => {};
  mockApi({ "/api/meta/options": options });
  const other = globalThis.fetch;
  vi.stubGlobal("fetch", (url: string, init?: RequestInit) =>
    url === "/api/auth/read-cv"
      ? new Promise((resolve) => (answer = (body) => resolve(new Response(JSON.stringify(body)))))
      : other(url, init),
  );
  renderPage(<RegisterPage />);
  await userEvent.upload(screen.getByLabelText(/Votre CV/), cv);
  await fillAccount();
  await userEvent.type(screen.getByLabelText("Poste visé"), "Comptable");
  answer(found);
  await screen.findByText(/Votre CV est lu/);
  expect(screen.getByLabelText("Poste visé")).toHaveValue("Comptable");
  expect(screen.getByLabelText("Expérience")).toHaveValue("junior");
});

it("refuses a file the analysis could not use", async () => {
  mockApi({ "/api/meta/options": options }); // read-cv is not mocked: 404
  const other = globalThis.fetch;
  vi.stubGlobal("fetch", async (url: string, init?: RequestInit) =>
    url === "/api/auth/read-cv" ? new Response('{"detail":"unsupported_cv"}', { status: 400 }) : other(url, init),
  );
  renderPage(<RegisterPage />);
  fireEvent.change(screen.getByLabelText(/Votre CV/), { target: { files: [cv] } });
  expect(await screen.findByText(/Fichier refusé/)).toBeInTheDocument();
  expect(screen.queryByText("cv-jane.pdf")).not.toBeInTheDocument();
});

it("offers the sign-up CV for the first analysis, with the options folded", async () => {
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
