import { screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, expect, it, vi } from "vitest";
import type { FullResult } from "../api/types";
import { mockApi, renderPage } from "../test/utils";
import { ApplyPanel } from "./ApplyPanel";

vi.mock("../auth/AuthContext", () => ({ useAuth: () => ({ user: { id: 1 }, setUser: vi.fn() }) }));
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

const READY = { hunter: true, email: true, llm: true, ready: true, missing: [] };
const DOCS = { cover_letter_text: "Madame, Monsieur…", adapted_cv_text: "CV adapté" };
const bodies = (fetchMock: ReturnType<typeof mockApi>, url: string) =>
  fetchMock.mock.calls.filter(([called]) => called === url).map(([, init]) => JSON.parse((init?.body as string) || "{}"));

it("asks which missing skills are real, then shows the recipient before sending", async () => {
  const fetchMock = mockApi({
    "/api/apply/readiness": READY,
    "/api/results/3/skills": { to_confirm: ["Kubernetes", "Go"], confirmed: [] },
    "/api/results/3/documents/generate": DOCS,
    "/api/results/3/recipient": { email: "jobs@acme.fr", source: "page", same_company: "" },
    "/api/results/3/apply": { success: true, method: "email", message: "Candidature envoyée à jobs@acme.fr", apply_email: "jobs@acme.fr" },
  });
  renderPage(<ApplyPanel result={RESULT} />);

  // Nothing can be sent before the documents exist.
  expect(await screen.findByText(/générez d'abord la lettre et le CV/)).toBeInTheDocument();
  expect(screen.queryByRole("button", { name: /Postuler automatiquement/ })).not.toBeInTheDocument();

  await userEvent.click(screen.getByRole("button", { name: "Générer la lettre et le CV adapté" }));
  expect(await screen.findByLabelText("Kubernetes")).not.toBeChecked();
  expect(bodies(fetchMock, "/api/results/3/documents/generate")).toEqual([]);
  await userEvent.click(screen.getByLabelText("Go"));
  await userEvent.click(screen.getByRole("button", { name: "Continuer avec ces compétences" }));
  expect(await screen.findByDisplayValue("CV adapté")).toBeInTheDocument();
  expect(bodies(fetchMock, "/api/results/3/documents/generate")).toEqual([{ confirmed_skills: ["Go"], regenerate: true }]);

  await userEvent.click(screen.getByRole("button", { name: "Postuler automatiquement par e-mail" }));
  expect(await screen.findByText("jobs@acme.fr")).toBeInTheDocument();
  expect(screen.getByText(/vérifiez qu'elle sert bien au recrutement/)).toBeInTheDocument();
  expect(bodies(fetchMock, "/api/results/3/apply")).toEqual([]);

  await userEvent.type(screen.getByLabelText("CV adapté à l'offre"), " relu");
  await userEvent.click(screen.getByRole("button", { name: "Confirmer l'envoi" }));
  expect(await screen.findByText("Candidature envoyée à jobs@acme.fr")).toBeInTheDocument();
  expect(bodies(fetchMock, "/api/results/3/apply")).toEqual([
    { cover_letter_text: "Madame, Monsieur…", adapted_cv_text: "CV adapté relu", to_email: "jobs@acme.fr" },
  ]);
  expect(screen.queryByRole("button", { name: /Postuler automatiquement/ })).not.toBeInTheDocument();
});

it("does not send documents written before the skills were confirmed", async () => {
  mockApi({ "/api/apply/readiness": READY });
  renderPage(<ApplyPanel result={{ ...RESULT, ...DOCS, confirmed_skills: null }} />);
  expect(await screen.findByText(/compétences que vous n'avez pas confirmées/)).toBeInTheDocument();
  expect(screen.queryByRole("button", { name: /Postuler automatiquement/ })).not.toBeInTheDocument();
});

it("offers the file by e-mail when no recruiter address is found", async () => {
  mockApi({ "/api/apply/readiness": READY, "/api/results/3/recipient": { email: "", source: "", same_company: "" } });
  renderPage(<ApplyPanel result={{ ...RESULT, ...DOCS, confirmed_skills: [] }} />);
  await userEvent.click(await screen.findByRole("button", { name: "Postuler automatiquement par e-mail" }));
  expect(await screen.findByRole("button", { name: "Recevoir mon dossier par e-mail" })).toBeInTheDocument();
  expect(screen.queryByRole("button", { name: "Confirmer l'envoi" })).not.toBeInTheDocument();
});

it("does not offer to send an application twice", async () => {
  mockApi({ "/api/apply/readiness": READY });
  renderPage(<ApplyPanel result={{ ...RESULT, ...DOCS, confirmed_skills: [], application_status: "applied" }} />);
  expect(await screen.findByText(/n'envoie pas deux fois/)).toBeInTheDocument();
  expect(screen.queryByRole("button", { name: /par e-mail/ })).not.toBeInTheDocument();
});

it("explains what is missing when the server cannot send e-mails", async () => {
  mockApi({
    "/api/apply/readiness": { hunter: true, email: false, llm: true, ready: false, missing: ["BREVO_API_KEY"] },
  });
  renderPage(<ApplyPanel result={RESULT} />);
  expect(await screen.findByText(/Il manque : BREVO_API_KEY/)).toBeInTheDocument();
  expect(screen.queryByRole("button", { name: /Postuler automatiquement/ })).not.toBeInTheDocument();
});
