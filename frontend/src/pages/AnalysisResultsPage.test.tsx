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

function setup(results = RESULTS, more: (url: string, init?: RequestInit) => unknown = () => undefined) {
  const fetchMock = vi.fn(async (url: string, init?: RequestInit) => {
    const extra = more(url, init);
    if (extra) return json(extra);
    if (url.startsWith("/api/analyses/7/dashboard")) return json({ results });
    if (url === "/api/meta/options") return json(OPTIONS);
    if (url === "/api/apply/readiness") return json({ hunter: true, email: true, llm: true, ready: true, missing: [] });
    if (url === "/api/results/1") return json({ ...RESULTS[0], match: { ...RESULTS[0].match, details_pending: true } });
    if (url === "/api/results/1/analysis")
      return json({ ...RESULTS[0], match: { ...RESULTS[0].match, modifications_cv: ["Ajouter Django"] } });
    if (url === "/api/results/2") return json({ ...RESULTS[1], match: { ...RESULTS[1].match, conseils: ["Citer Spring"] } });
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

vi.mock("../auth/AuthContext", () => ({ useAuth: () => ({ user: { id: 1 }, setUser: vi.fn() }) }));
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

it("asks for the full report only when an offer without one is opened", async () => {
  const fetchMock = setup();
  const analysisCalls = () => fetchMock.mock.calls.filter(([url]) => url.endsWith("/analysis")).map(([url]) => url);
  const card = async (title: string) => (await screen.findByText(title)).closest("article") as HTMLElement;

  await userEvent.click(within(await card("Dev Java")).getByText("Voir l'analyse"));
  expect(await screen.findByText("Citer Spring")).toBeInTheDocument();
  expect(analysisCalls()).toEqual([]);

  await userEvent.click(within(await card("Dev Python")).getByText("Voir l'analyse"));
  expect(await screen.findByText("Ajouter Django")).toBeInTheDocument();
  expect(analysisCalls()).toEqual(["/api/results/1/analysis"]);
});

it("keeps the generated letter when the offer is closed and opened again", async () => {
  const fetchMock = setup();
  const answer = fetchMock.getMockImplementation()!;
  fetchMock.mockImplementation(async (url, init) =>
    url === "/api/results/2/skills"
      ? json({ to_confirm: [], confirmed: [] })
      : url === "/api/results/2/documents/generate"
      ? json({ cover_letter_text: "Ma lettre", adapted_cv_text: "Mon CV" })
      : answer(url, init),
  );
  const card = (await screen.findByText("Dev Java")).closest("article") as HTMLElement;
  await userEvent.click(within(card).getByText("Voir l'analyse"));
  await userEvent.click(await within(card).findByRole("button", { name: "Générer la lettre et le CV adapté" }));
  expect(await within(card).findByDisplayValue("Ma lettre")).toBeInTheDocument();

  await userEvent.click(within(card).getByText("Masquer l'analyse"));
  await userEvent.click(within(card).getByText("Voir l'analyse"));
  expect(within(card).getByLabelText("Lettre de motivation")).toHaveValue("Ma lettre");
});

it("folds offers already seen or dismissed until asked", async () => {
  const seen = { ...result(3, "Déjà vue", "Initech", 90), job: { ...result(3, "Déjà vue", "Initech", 90).job, already_seen: true } };
  const kept = { ...seen, result_id: 5, application_status: "saved", job: { ...seen.job, title: "À postuler" } };
  setup([...RESULTS, seen, kept, result(4, "Écartée", "Hooli", 88, "archived")]);
  expect(await screen.findByText("Dev Python")).toBeInTheDocument();
  expect(screen.getByText("À postuler")).toBeInTheDocument();
  expect(screen.queryByText("Déjà vue")).toBeNull();
  expect(screen.queryByText("Écartée")).toBeNull();
  await userEvent.click(screen.getByRole("button", { name: "Voir aussi les offres déjà vues ou écartées (2)" }));
  expect(screen.getByText("Déjà vue")).toBeInTheDocument();
  expect(screen.getByText("Écartée")).toBeInTheDocument();
});

it("downloads the letter as it is on screen", async () => {
  const fetchMock = setup();
  const answer = fetchMock.getMockImplementation()!;
  fetchMock.mockImplementation(async (url, init) => {
    if (url === "/api/results/2") return json({ ...RESULTS[1], cover_letter_text: "Ma lettre", adapted_cv_text: "Mon CV" });
    if (url === "/api/results/2/documents/pdf")
      return new Response("%PDF", { headers: { "Content-Disposition": 'attachment; filename="lettre_dev.pdf"' } });
    return answer(url, init);
  });
  const names: string[] = [];
  vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(function (this: HTMLAnchorElement) {
    names.push(this.download);
  });
  URL.createObjectURL = () => "blob:x";
  const card = (await screen.findByText("Dev Java")).closest("article") as HTMLElement;
  await userEvent.click(within(card).getByText("Voir l'analyse"));
  await userEvent.type(await within(card).findByLabelText("Lettre de motivation"), " relue");
  await userEvent.click(within(card).getByRole("button", { name: "Télécharger en PDF : Lettre de motivation" }));

  await vi.waitFor(() => expect(names).toEqual(["lettre_dev.pdf"]));
  const call = fetchMock.mock.calls.find(([url]) => url === "/api/results/2/documents/pdf");
  expect(JSON.parse(call![1]!.body as string)).toEqual({ kind: "letter", text: "Ma lettre relue" });
});

it("shows the offers before their scores, then the scores", async () => {
  vi.useFakeTimers({ shouldAdvanceTime: true });
  const waiting = { ...result(2, "Dev Java", "Globex", 0) };
  const pending = { ...waiting, match: { ...waiting.match, score_pending: true } };
  let answer: unknown = { results: [RESULTS[0], pending], status: "scoring" };
  vi.stubGlobal("fetch", vi.fn(async (url: string) => json(url.includes("/dashboard") ? answer : OPTIONS)));
  render(
    <QueryClientProvider client={new QueryClient()}>
      <MemoryRouter initialEntries={["/analyse/7"]}>
        <Routes>
          <Route path="/analyse/:id" element={<AnalysisResultsPage />} />
        </Routes>
      </MemoryRouter>
    </QueryClientProvider>,
  );
  expect(await screen.findByText(/1 sur 2/)).toBeInTheDocument();
  expect(screen.getByRole("img", { name: "Pas encore notée" })).toBeInTheDocument();

  answer = { results: RESULTS, status: "completed" };
  await vi.advanceTimersByTimeAsync(3500);
  expect(await screen.findByText("45")).toBeInTheDocument();
  expect(screen.queryByText(/sur 2/)).not.toBeInTheDocument();
  vi.useRealTimers();
});

it("links the other sites of an offer and marks the one that is gone", async () => {
  const twice = { ...RESULTS[0], job: { ...RESULTS[0].job, offline: true, other_sources: [{ source: "France Travail", url: "https://example.org/ft" }] } };
  setup([twice, RESULTS[1]]);
  expect(await screen.findByRole("link", { name: "France Travail" })).toHaveAttribute("href", "https://example.org/ft");
  expect(screen.getAllByText("Plus en ligne")).toHaveLength(1);
});

it("ends the first analysis with the best offer to prepare and the alerts", async () => {
  const settings = { watch_enabled: false, watch_min_score: 75, week_summary_enabled: false, alert_min_score: 70 };
  const fetchMock = setup([RESULTS[1], RESULTS[0]], (url, init) => {
    if (url === "/api/me/workspace") return { analyses: [{ id: 7 }], latest_job: null };
    if (url === "/api/me/notifications") return init?.body ? JSON.parse(String(init.body)) : settings;
  });
  expect(await screen.findByText(/Votre meilleure offre : Dev Python · Acme, 82 sur 100/)).toBeInTheDocument();

  await userEvent.click(await screen.findByLabelText(/Un résumé le lundi matin/));
  await vi.waitFor(() => expect(screen.getByLabelText(/Un résumé le lundi matin/)).toBeChecked());
  const put = fetchMock.mock.calls.find(([, init]) => init?.method === "PUT");
  expect(JSON.parse(String(put![1]!.body))).toEqual({ ...settings, week_summary_enabled: true });

  // The offer is opened on its application, even when a filter was hiding it.
  await userEvent.type(screen.getByPlaceholderText("Poste, entreprise, ville"), "globex");
  await userEvent.click(screen.getByRole("button", { name: "Préparer ma candidature" }));
  const card = screen.getByRole("heading", { name: "Dev Python" }).closest("article") as HTMLElement;
  expect(await within(card).findByRole("button", { name: "Générer la lettre et le CV adapté" })).toBeInTheDocument();
});

it("says nothing more after the next analyses", async () => {
  const fetchMock = setup(RESULTS, (url) => (url === "/api/me/workspace" ? { analyses: [{ id: 7 }, { id: 6 }], latest_job: null } : undefined));
  await screen.findByText("Dev Python");
  await vi.waitFor(() => expect(fetchMock.mock.calls.some(([url]) => url === "/api/me/workspace")).toBe(true));
  expect(screen.queryByText("Et maintenant ?")).not.toBeInTheDocument();
});
