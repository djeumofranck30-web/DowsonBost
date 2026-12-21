import { screen } from "@testing-library/react";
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
    "/api/meta/options": {
      application_statuses: [
        { value: "applied", label: "Postulé" },
        { value: "interview", label: "Entretien" },
      ],
    },
  });
  renderPage(<ApplicationsPage />);

  expect(await screen.findByText("Dev Python")).toBeInTheDocument();
  expect(screen.getByText("À relancer")).toBeInTheDocument();
  expect(screen.getByText("taux de réponse")).toBeInTheDocument();

  await screen.findAllByRole("option", { name: "Entretien" });
  await userEvent.selectOptions(screen.getByLabelText("Filtrer par statut"), "interview");
  expect(screen.queryByText("Dev Python")).not.toBeInTheDocument();
  expect(screen.getByText("Dev Java")).toBeInTheDocument();
});
