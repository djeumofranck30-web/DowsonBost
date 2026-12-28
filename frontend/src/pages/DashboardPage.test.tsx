import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, expect, it, vi } from "vitest";
import { AuthProvider } from "../auth/AuthContext";
import { mockApi, renderPage } from "../test/utils";
import { DashboardPage } from "./DashboardPage";

afterEach(() => vi.unstubAllGlobals());

const offer = (id: number, title: string, status = "new") => ({
  result_id: id,
  analysis_id: 1,
  job: { title, company: "Acme", location: "Paris", url: "https://example.com" },
  match: {},
  score: 80,
  application_status: status,
  status_updated_at: "2026-12-01T10:00:00Z",
  notes: "",
});
const analyses = Array.from({ length: 7 }, (_, i) => ({ id: i + 1, created_at: "2026-12-20T10:00:00Z", target_job_title: `Poste ${i + 1}`, jobs_found: 3 }));
const workspace = (rows: unknown[]) => ({ profile: { target_job_title: "Dev" }, analyses: rows, latest_job: null });

const WEEK = { goal: 0, summary: false, email: true, sent: 0, answers: 0, interviews: 0, found_offers: 0, company_offers: 0, followups: 0 };

function open(routes: Record<string, unknown>) {
  const fetchMock = mockApi({ "/api/meta/options": { application_statuses: [] }, "/api/applications": { ok: true }, "/api/me/week": WEEK, ...routes });
  renderPage(
    <AuthProvider>
      <DashboardPage />
    </AuthProvider>,
  );
  return fetchMock;
}

it("shows follow-ups, best offers and every analysis on request", async () => {
  open({
    "/api/me/workspace": workspace(analyses),
    "/api/me/today": { offers: [offer(1, "Dev Python")], followups: [offer(2, "Dev Java", "applied")] },
    "/api/results/2/followup": { to_email: "", message: "Bonjour, où en est ma candidature ?" },
  });
  expect(await screen.findByText("À relancer (1)")).toBeInTheDocument();
  expect(screen.getByText("Dev Python")).toBeInTheDocument();

  expect(screen.queryByText("Poste 7")).toBeNull();
  await userEvent.click(screen.getByRole("button", { name: "Voir les 7 analyses" }));
  expect(screen.getByText("Poste 7")).toBeInTheDocument();

  await userEvent.click(screen.getByRole("button", { name: "Relancer" }));
  expect(await screen.findByLabelText("Message de relance")).toHaveValue("Bonjour, où en est ma candidature ?");
});

it("dismisses an offer and can undo it", async () => {
  const fetchMock = open({
    "/api/me/workspace": workspace(analyses),
    "/api/me/today": { offers: [offer(1, "Dev Python")], followups: [] },
  });
  const card = (await screen.findByText("Dev Python")).closest("article") as HTMLElement;
  await userEvent.click(within(card).getByRole("button", { name: "Pas intéressé" }));
  await userEvent.click(await screen.findByRole("button", { name: "Annuler" }));
  expect(await screen.findByRole("button", { name: "Pas intéressé" })).toBeInTheDocument();
  const sent = fetchMock.mock.calls.filter(([, init]) => init?.method === "PATCH").map(([, init]) => JSON.parse(String(init?.body)).status);
  expect(sent).toEqual(["archived", "new"]);
});

it("invites a new candidate to import a CV", async () => {
  open({ "/api/me/workspace": workspace([]), "/api/me/today": { offers: [], followups: [] } });
  expect(await screen.findByRole("link", { name: "Analyser mon CV" })).toBeInTheDocument();
});

it("saves or dismisses an offer pushed with a finger, not with the mouse", async () => {
  const fetchMock = open({
    "/api/me/workspace": workspace(analyses),
    "/api/me/today": { offers: [offer(1, "Dev Python")], followups: [] },
  });
  const sent = () => fetchMock.mock.calls.filter(([, init]) => init?.method === "PATCH").map(([, init]) => JSON.parse(String(init?.body)).status);
  const card = async () => (await screen.findByText("Dev Python")).closest("article") as HTMLElement;
  const push = async (to: number, pointerType = "touch") => {
    const element = await card();
    fireEvent.pointerDown(element, { pointerType, clientX: 200 });
    fireEvent.pointerMove(element, { pointerType, clientX: to });
    fireEvent.pointerUp(element, { pointerType, clientX: to });
  };
  await push(20, "mouse");
  await push(150); // too short
  expect(sent()).toEqual([]);

  await push(340);
  await waitFor(() => expect(sent()).toEqual(["saved"]));
  await push(20);
  expect(await screen.findByRole("button", { name: "Annuler" })).toBeInTheDocument();
  expect(sent()).toEqual(["saved", "archived"]);
});

it("lets the candidate choose a goal, then shows how far it is and what is new", async () => {
  let week = { ...WEEK, sent: 2, company_offers: 3, followups: 1 };
  const fetchMock = open({
    "/api/me/workspace": workspace(analyses),
    "/api/me/today": { offers: [], followups: [] },
    "/api/me/week": (init?: RequestInit) => {
      if (init?.method !== "PUT") return week;
      const { goal = week.goal, summary = week.summary } = JSON.parse(String(init.body));
      return (week = { ...week, goal, summary });
    },
  });
  await userEvent.click(await screen.findByRole("button", { name: "5" }));
  expect(await screen.findByRole("progressbar", { name: "Objectif de la semaine" })).toHaveAttribute("aria-valuenow", "2");
  expect(screen.getByText("Encore 3 avant dimanche soir.")).toBeInTheDocument();
  expect(screen.getByRole("link", { name: "Nouvelles offres d'entreprises : 3" })).toHaveAttribute("href", "/offres");
  expect(screen.queryByText(/Réponses reçues/)).not.toBeInTheDocument();

  await userEvent.click(screen.getByLabelText(/résumé le lundi matin/));
  await waitFor(() => expect(screen.getByLabelText(/résumé le lundi matin/)).toBeChecked());
  const sent = fetchMock.mock.calls.filter(([, init]) => init?.method === "PUT").map(([, init]) => JSON.parse(String(init?.body)));
  expect(sent).toEqual([{ goal: 5 }, { summary: true }]); // one choice never changes the other
});

it("does not show the week before the first analysis", async () => {
  open({ "/api/me/workspace": workspace([]), "/api/me/today": { offers: [], followups: [] } });
  await screen.findByRole("link", { name: "Analyser mon CV" });
  expect(screen.queryByText("Ma semaine")).not.toBeInTheDocument();
});

it("shows a student what their school sent, three offers at first", async () => {
  const sent = [1, 2, 3, 4].map((id) => ({ title: `Stage ${id}`, company: "Acme", location: "Lyon", url: `https://jobs.test/${id}`, source: "Site carrière", published_at: "" }));
  open({ "/api/me/workspace": workspace([]), "/api/me/today": { offers: [], followups: [], school: { name: "CFA des Ateliers", offers: sent } } });
  expect(await screen.findByText("CFA des Ateliers vous envoie des offres")).toBeInTheDocument();
  expect(screen.queryByText("Stage 4")).toBeNull();
  await userEvent.click(screen.getByRole("button", { name: "Voir les 4 offres de mon école" }));
  expect(screen.getByText("Stage 4")).toBeInTheDocument();
});

it("asks a student without news whether they found a contract", async () => {
  const fetchMock = open({
    "/api/me/workspace": workspace([]),
    "/api/me/today": { offers: [], followups: [], school_question: "CFA des Ateliers" },
    "/api/me/school": { school: null },
  });
  await userEvent.click(await screen.findByRole("button", { name: "Je cherche encore" }));
  expect(await screen.findByText(/^C'est noté, bon courage/)).toBeInTheDocument();
  expect(fetchMock.mock.calls.filter(([, init]) => init?.method === "PATCH").map(([, init]) => JSON.parse(String(init?.body)))).toEqual([{ found: false }]);
});
