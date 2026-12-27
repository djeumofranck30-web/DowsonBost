import { screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, expect, it, vi } from "vitest";
import { AuthProvider } from "../auth/AuthContext";
import { ElsewhereCard } from "../components/ElsewhereCard";
import { mockApi, renderPage } from "../test/utils";
import { ApplicationsPage } from "./ApplicationsPage";

afterEach(() => vi.unstubAllGlobals());

const entry = (id: number, title: string, status: string, url = "") => ({
  result_id: id, analysis_id: 1, application_status: status, application_method: null, channel: "manual", status_updated_at: "2026-12-01T10:00:00Z", notes: "", score: 80,
  job: { title, company: "Acme", location: "Lyon", url, source: "", published_at: "", contract_type: "" }, match: {}, target_job_title: "", analysis_created_at: "2026-12-01T10:00:00Z",
});

it("prepares everything in one click, and sends the e-mail only once confirmed", async () => {
  let sent = false;
  const saved = { ...entry(1, "Vendeur", "saved"), cover_letter_text: "", adapted_cv_text: "", confirmed_skills: null };
  const mock = mockApi({
    "/api/applications/control-center": { applied: 1, waiting: 1, response_rate: 0, followup: 0, found: 2 },
    "/api/applications/followups": { applications: [] },
    "/api/applications": () => ({ applications: [entry(1, "Vendeur", sent ? "applied" : "saved"), entry(2, "Caissier", "applied")] }),
    "/api/company-applications": { applications: [] },
    "/api/me/saved-offers": { offers: [] },
    "/api/meta/options": { application_statuses: [] },
    "/api/apply/readiness": { ready: true, llm: true, missing: [] },
    "/api/results/1/availability": { status: "open" },
    "/api/results/1/recipient": { email: "rh@acme.fr", source: "listing", same_company: "" },
    "/api/results/1/skills": { to_confirm: ["Excel"], confirmed: [] },
    "/api/results/1/documents/generate": { cover_letter_text: "Lettre", adapted_cv_text: "CV" },
    "/api/results/1/apply": () => {
      sent = true;
      return { success: true, method: "auto_email", message: "Envoyée à rh@acme.fr." };
    },
    "/api/results/1": saved,
  });
  const applied = () => mock.mock.calls.filter(([url]) => url === "/api/results/1/apply").length;
  renderPage(
    <AuthProvider>
      <ApplicationsPage />
    </AuthProvider>,
  );

  // Not on the one already sent.
  await userEvent.click(await screen.findByRole("button", { name: "Postuler automatiquement" }));
  await userEvent.click(await screen.findByRole("button", { name: "Je n'en ai aucune, continuer" }));
  expect(await screen.findByText("rh@acme.fr")).toBeInTheDocument();
  expect(applied()).toBe(0);
  await userEvent.click(screen.getByRole("button", { name: "Confirmer l'envoi" }));
  await waitFor(() => expect(applied()).toBe(1));
  // The row is « applied », and still says what happened.
  expect(await screen.findByText("Envoyée à rh@acme.fr.")).toBeInTheDocument();
  await userEvent.click(screen.getByRole("button", { name: "Fermer" }));
  await waitFor(() => expect(screen.queryByRole("button", { name: "Postuler automatiquement" })).not.toBeInTheDocument());
});

it("applies from the search: the offer is followed first, and nothing is written for an offer that is gone", async () => {
  const offer = { title: "Vendeur", company: "Acme", location: "Lyon", url: "https://jobs.test/9", source: "Site carrière", published_at: "", result_id: null, application_status: "" };
  const mock = mockApi({
    "/api/applications/tracked": { result_id: 1, status: "saved" },
    "/api/meta/options": { application_statuses: [] },
    "/api/apply/readiness": { ready: true, llm: true, missing: [] },
    "/api/results/1/availability": { status: "closed" },
    "/api/results/1": { ...entry(1, "Vendeur", "saved"), cover_letter_text: "", adapted_cv_text: "", confirmed_skills: null },
  });
  renderPage(
    <AuthProvider>
      <ElsewhereCard offer={offer} />
    </AuthProvider>,
  );
  await userEvent.click(await screen.findByRole("button", { name: "Postuler automatiquement" }));
  expect(await screen.findByText("Cette offre n'est plus en ligne.")).toBeInTheDocument();
  const asked = mock.mock.calls.map(([url]) => url);
  expect(asked.filter((url) => url === "/api/applications/tracked")).toHaveLength(1);
  expect(asked).not.toContain("/api/results/1/skills");
  expect(screen.getByRole("button", { name: "Générer la lettre et le CV adapté" })).toBeEnabled();
});
