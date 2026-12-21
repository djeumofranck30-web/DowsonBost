import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { afterEach, expect, it, vi } from "vitest";
import { AnalysisResultsPage } from "./AnalysisResultsPage";

const result = (id: number, title: string, company: string, score: number, status = "new") => ({
  result_id: id,
  analysis_id: 7,
  job: { title, company, location: "Paris", url: `https://example.com/${id}`, source: "wttj", published_at: "", contract_type: "CDI" },
  match: {
    score_correspondance: score,
    score_competences: score,
    score_experiences: score,
    score_titre: score,
    score_localisation: score,
    synthese_ats: "",
    titre_cv_recommande: "",
  },
  score,
  application_status: status,
  status_updated_at: null,
  notes: "",
  analysis_created_at: "2026-12-20T10:00:00Z",
  target_job_title: "Développeur",
  job_provider: "wttj",
});

const RESULTS = [result(1, "Dev Python", "Acme", 82), result(2, "Dev Java", "Globex", 45)];
const OPTIONS = { application_statuses: [{ value: "new", label: "Nouvelle" }, { value: "applied", label: "Postulé" }] };

function json(body: unknown) {
  return new Response(JSON.stringify(body), { status: 200, headers: { "Content-Type": "application/json" } });
}

function setup() {
  const fetchMock = vi.fn(async (url: string, _init?: RequestInit) => {
    if (url.startsWith("/api/analyses/7/dashboard")) return json({ results: RESULTS });
    if (url === "/api/meta/options") return json(OPTIONS);
    return json({ ok: true });
  });
  vi.stubGlobal("fetch", fetchMock);
  render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <MemoryRouter initialEntries={["/analyse/7"]}>
        <Routes>
          <Route path="/analyse/:id" element={<AnalysisResultsPage />} />
        </Routes>
      </MemoryRouter>
    </QueryClientProvider>,
  );
  return fetchMock;
}

afterEach(() => vi.unstubAllGlobals());

it("lists offers by best score and filters them", async () => {
  setup();
  const titles = await screen.findAllByRole("heading", { level: 3 });
  expect(titles.map((t) => t.textContent)).toEqual(["Dev Python", "Dev Java"]);

  await userEvent.type(screen.getByPlaceholderText("Poste, entreprise, ville"), "globex");
  expect(screen.queryByText("Dev Python")).not.toBeInTheDocument();
  expect(screen.getByText("Dev Java")).toBeInTheDocument();
});

it("records an application when a new offer is marked as applied", async () => {
  const fetchMock = setup();
  const card = (await screen.findByText("Dev Python")).closest("article") as HTMLElement;
  const select = within(card).getByLabelText("Statut de la candidature");
  await screen.findAllByRole("option", { name: "Postulé" });
  await userEvent.selectOptions(select, "applied");

  const call = fetchMock.mock.calls.find(([url]) => url === "/api/applications");
  expect(call).toBeTruthy();
  expect(JSON.parse(call![1]!.body as string)).toEqual({ result_id: 1, channel: "manual", status: "applied" });
});
