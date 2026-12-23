import { screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, expect, it, vi } from "vitest";
import { mockApi, renderPage } from "../test/utils";
import { ApplicationsPage } from "./ApplicationsPage";

afterEach(() => vi.unstubAllGlobals());

const entry = (id: number, title: string, status: string) => ({
  result_id: id,
  analysis_id: 1,
  application_status: status,
  application_method: "manual",
  channel: "manual",
  status_updated_at: "2026-12-01T10:00:00Z",
  notes: "",
  score: 80,
  job: { title, company: "Acme", location: "Paris", url: "https://example.com", source: "", published_at: "", contract_type: "" },
  match: {},
  target_job_title: "Dev",
  analysis_created_at: "2026-12-01T10:00:00Z",
});

it("lists applications, flags follow-ups and filters by status", async () => {
  mockApi({
    "/api/applications/control-center": { applied: 2, waiting: 1, response_rate: 50, followup: 1, found: 10 },
    "/api/applications/followups": { applications: [entry(1, "Dev Python", "applied")] },
    "/api/applications": { applications: [entry(1, "Dev Python", "applied"), entry(2, "Dev Java", "interview")] },
    "/api/company-applications": {
      applications: [{ id: 9, offer_id: 4, status: "shortlisted", created_at: "2026-12-02T10:00:00Z", title: "Dev Rust", company: "Globex" }],
    },
    "/api/meta/options": {
      application_statuses: [
        { value: "applied", label: "Postulé" },
        { value: "interview", label: "Entretien" },
      ],
    },
  });
  renderPage(<ApplicationsPage />);

  // Offers posted on DowsonBost are followed on the same page.
  expect(await screen.findByText("Dev Rust")).toBeInTheDocument();
  expect(screen.getByText("Présélectionnée")).toBeInTheDocument();
  expect(await screen.findByText("Dev Python")).toBeInTheDocument();
  expect(screen.getByText("À relancer")).toBeInTheDocument();
  expect(screen.getByText("taux de réponse")).toBeInTheDocument();

  await screen.findAllByRole("option", { name: "Entretien" });
  await userEvent.selectOptions(screen.getByLabelText("Filtrer par statut"), "interview");
  expect(screen.queryByText("Dev Python")).not.toBeInTheDocument();
  expect(screen.getByText("Dev Java")).toBeInTheDocument();
});

it("does not say that DowsonBost sent a file it only prepared", async () => {
  mockApi({
    "/api/applications/control-center": { applied: 1, waiting: 1, response_rate: 0, followup: 0, found: 2 },
    "/api/applications/followups": { applications: [] },
    "/api/applications": {
      applications: [
        { ...entry(1, "Dev Python", "saved"), application_method: "auto_prepared", channel: "automatic" },
        { ...entry(2, "Dev Java", "applied"), application_method: "auto_email", channel: "automatic" },
      ],
    },
    "/api/company-applications": { applications: [] },
    "/api/meta/options": { application_statuses: [] },
  });
  renderPage(<ApplicationsPage />);
  const row = async (title: string) => (await screen.findByText(title)).closest("article")!;
  expect(await row("Dev Python")).toHaveTextContent("dossier prêt, à envoyer vous-même");
  expect(await row("Dev Python")).not.toHaveTextContent("envoyée par DowsonBost");
  expect(await row("Dev Java")).toHaveTextContent("envoyée par DowsonBost");
});

function setupFollowup(to_email: string) {
  const fetchMock = mockApi({
    "/api/applications/control-center": { applied: 2, waiting: 2, response_rate: 0, followup: 1, found: 10 },
    "/api/applications/followups": { applications: [entry(1, "Dev Python", "applied")] },
    "/api/applications": { applications: [entry(1, "Dev Python", "applied"), entry(2, "Dev Java", "applied")] },
    "/api/company-applications": { applications: [] },
    "/api/meta/options": { application_statuses: [{ value: "applied", label: "Postulé" }] },
    "/api/results/1/followup": (init?: RequestInit) =>
      init?.method === "POST" ? { ok: true } : { to_email, message: "Bonjour" },
  });
  renderPage(<ApplicationsPage />);
  return () =>
    fetchMock.mock.calls
      .filter(([url, init]) => url === "/api/results/1/followup" && init?.method === "POST")
      .map(([, init]) => JSON.parse(init!.body as string));
}

it("sends the reread follow-up only on request, for the application that needs one", async () => {
  const sent = setupFollowup("rh@acme.fr");
  await userEvent.click(await screen.findByRole("button", { name: "Relancer" })); // one button for two applications
  const message = await screen.findByLabelText("Message de relance");
  expect(screen.getByText(/il partira à rh@acme.fr/)).toBeInTheDocument();
  await userEvent.type(message, " Madame");
  expect(sent()).toEqual([]);

  await userEvent.click(screen.getByRole("button", { name: "Envoyer la relance" }));
  await waitFor(() => expect(screen.queryByLabelText("Message de relance")).not.toBeInTheDocument());
  expect(sent()).toEqual([{ message: "Bonjour Madame", send: true }]);
});

it("offers to copy the follow-up when the recruiter address is unknown", async () => {
  const sent = setupFollowup("");
  await userEvent.click(await screen.findByRole("button", { name: "Relancer" }));
  expect(await screen.findByRole("button", { name: "Copier" })).toBeInTheDocument();
  expect(screen.queryByRole("button", { name: "Envoyer la relance" })).not.toBeInTheDocument();
  await userEvent.click(screen.getByRole("button", { name: "Marquer comme relancée" }));
  await waitFor(() => expect(sent()).toEqual([{ message: "Bonjour", send: false }]));
});
