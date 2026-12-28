import { screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { App } from "../App";
import { setToken } from "../api/client";
import { AuthProvider } from "../auth/AuthContext";
import { mockApi, renderPage } from "../test/utils";

const QUESTIONS = ["Parlez-moi de vous.", "Un client mécontent ?"].map((question) => ({ question, advice: `Indice : ${question}` }));
const PRACTICE = { id: 7, source: "result:12", title: "Vendeur", company: "Acme", language: "fr", score: null, created_at: "2026-12-28T10:00:00Z", finished_at: "", questions: QUESTIONS, answers: [], review: null };
const DONE = {
  ...PRACTICE, score: 60, finished_at: "2026-12-28T10:10:00Z", answers: ["Je vends depuis trois ans.", ""],
  review: { summary: "Bon début.", priorities: ["Donner un exemple"], answers: [{ mark: 4, good: "Clair", advice: "Ajoutez un chiffre", better: "Pendant trois ans…" }, { mark: 0, good: "", advice: "Répondez", better: "Un jour…" }] },
};

function open(path: string, routes: Record<string, unknown> = {}) {
  setToken("token");
  const fetchMock = mockApi({
    "/api/users/me": { id: 1, full_name: "Jane Doe", account_type: "candidate", target_job_title: "Vendeur" },
    "/api/me/workspace": { analyses: [], support_unread: 0, latest_job: null },
    "/api/applications": { applications: [{ result_id: 12, application_status: "applied", job: { title: "Vendeur", company: "Acme" } }] },
    "/api/me/interview-practices": (init?: RequestInit) => (init?.method === "POST" ? PRACTICE : { practices: [{ ...DONE, id: 7 }, { ...DONE, id: 3, score: 40 }] }),
    "/api/me/interview-practices/7": PRACTICE,
    "/api/me/interview-practices/7/review": DONE,
    ...routes,
  });
  renderPage(<AuthProvider><App /></AuthProvider>, path);
  return fetchMock;
}

const sent = (mock: ReturnType<typeof mockApi>, url: string) =>
  mock.mock.calls.filter(([called, init]) => called === url && init?.method === "POST").map(([, init]) => JSON.parse(String(init!.body)));

beforeEach(() => sessionStorage.clear());
afterEach(() => {
  setToken(null);
  vi.unstubAllGlobals();
});

it("asks the questions one by one, then gives the advice", async () => {
  const fetchMock = open("/simulation?candidature=12");
  await screen.findByRole("option", { name: "Vendeur · Acme" });
  await userEvent.click(screen.getByRole("button", { name: "Commencer la simulation" }));
  expect(await screen.findByRole("heading", { name: "Parlez-moi de vous." })).toBeInTheDocument();
  expect(sent(fetchMock, "/api/me/interview-practices")).toEqual([{ result_id: 12 }]);
  await userEvent.click(screen.getByRole("button", { name: "Voir un indice" }));
  expect(screen.getByText("Indice : Parlez-moi de vous.")).toBeInTheDocument();
  await userEvent.type(screen.getByLabelText("Votre réponse"), "Je vends depuis trois ans.");
  await userEvent.click(screen.getByRole("button", { name: "Question suivante" }));
  expect(screen.getByRole("heading", { name: "Un client mécontent ?" })).toBeInTheDocument();
  expect(screen.getByLabelText("Votre réponse")).toHaveValue("");
  await userEvent.click(screen.getByRole("button", { name: "Terminer et voir mes conseils" }));
  expect(await screen.findByText("Donner un exemple")).toBeInTheDocument();
  expect(sent(fetchMock, "/api/me/interview-practices/7/review")).toEqual([{ answers: ["Je vends depuis trois ans.", ""] }]);
  expect(await screen.findByText("+20 points depuis la dernière fois")).toBeInTheDocument();
  expect(screen.getByRole("img", { name: "4 sur 5" })).toBeInTheDocument();
  expect(screen.getByText("Vous n'avez pas répondu à cette question.")).toBeInTheDocument();
});

it("keeps the answers when the page is opened again", async () => {
  sessionStorage.setItem("dowsonbost.practice.7", JSON.stringify(["Déjà écrit", ""]));
  open("/simulation/7");
  expect(await screen.findByLabelText("Votre réponse")).toHaveValue("Déjà écrit");
});

it("turns speech into text, after saying where the sound goes", async () => {
  class Recognition {
    static last: Recognition;
    onresult?: (event: unknown) => void;
    onend?: () => void;
    continuous = false;
    start = vi.fn();
    abort = vi.fn();
    stop = vi.fn();
    constructor() {
      Recognition.last = this;
    }
  }
  localStorage.removeItem("dowsonbost.voice.mic");
  vi.stubGlobal("SpeechRecognition", Recognition);
  open("/simulation/7");
  await userEvent.type(await screen.findByLabelText("Votre réponse"), "Bonjour.");
  await userEvent.click(screen.getByRole("button", { name: "Répondre à voix haute" }));
  await userEvent.click(await screen.findByRole("button", { name: "J'accepte et je parle" }));
  await waitFor(() => expect(Recognition.last?.start).toHaveBeenCalled());
  expect(Recognition.last.continuous).toBe(true);
  Recognition.last.onresult!({ results: [Object.assign([{ transcript: "je vends depuis trois ans" }], { isFinal: true })] });
  await waitFor(() => expect(screen.getByLabelText("Votre réponse")).toHaveValue("Bonjour. je vends depuis trois ans"));
  await userEvent.click(screen.getByRole("button", { name: "J'ai fini de parler" }));
  expect(screen.getByLabelText("Votre réponse")).toHaveValue("Bonjour. je vends depuis trois ans");
});
