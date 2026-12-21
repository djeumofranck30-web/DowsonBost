import { screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, expect, it, vi } from "vitest";
import type { FullResult } from "../api/types";
import { mockApi, renderPage } from "../test/utils";
import { ApplyPanel } from "./ApplyPanel";

afterEach(() => vi.unstubAllGlobals());

const RESULT = {
  result_id: 3,
  analysis_id: 1,
  job: { title: "Dev", company: "Acme", location: "", url: "", source: "", published_at: "", contract_type: "" },
  match: {},
  score: 80,
  application_status: "new",
  status_updated_at: null,
  notes: "",
  analysis_created_at: "",
  target_job_title: "",
  job_provider: "",
  cover_letter_text: null,
  adapted_cv_text: null,
} as unknown as FullResult;

it("generates documents, then sends only after an explicit confirmation", async () => {
  const fetchMock = mockApi({
    "/api/apply/readiness": { hunter: true, email: true, llm: true, ready: true, missing: [] },
    "/api/results/3/documents/generate": { cover_letter_text: "Madame, Monsieur…", adapted_cv_text: "CV adapté" },
    "/api/results/3/apply": { success: true, method: "email", message: "Candidature envoyée à jobs@acme.fr", apply_email: "jobs@acme.fr" },
  });
  renderPage(<ApplyPanel result={RESULT} />);

  await userEvent.click(await screen.findByRole("button", { name: "Générer la lettre et le CV adapté" }));
  expect(await screen.findByDisplayValue("Madame, Monsieur…")).toBeInTheDocument();

  await userEvent.click(screen.getByRole("button", { name: "Postuler automatiquement par e-mail" }));
  expect(fetchMock.mock.calls.some(([url]) => url === "/api/results/3/apply")).toBe(false);
  expect(screen.getByText(/ne peut pas être annulé/)).toBeInTheDocument();

  await userEvent.click(screen.getByRole("button", { name: "Confirmer l'envoi" }));
  expect(await screen.findByText("Candidature envoyée à jobs@acme.fr")).toBeInTheDocument();
  const call = fetchMock.mock.calls.find(([url]) => url === "/api/results/3/apply");
  expect(JSON.parse(call![1]!.body as string)).toEqual({ cover_letter_text: "Madame, Monsieur…", adapted_cv_text: "CV adapté" });
});

it("explains what is missing when the server cannot send e-mails", async () => {
  mockApi({
    "/api/apply/readiness": { hunter: false, email: true, llm: true, ready: false, missing: ["HUNTER_API_KEY"] },
  });
  renderPage(<ApplyPanel result={RESULT} />);
  expect(await screen.findByText(/Il manque : HUNTER_API_KEY/)).toBeInTheDocument();
  expect(screen.queryByRole("button", { name: /Postuler automatiquement/ })).not.toBeInTheDocument();
});
