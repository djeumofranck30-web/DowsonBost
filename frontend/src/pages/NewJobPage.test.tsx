import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { App } from "../App";
import { setToken } from "../api/client";
import type { NewJob } from "../api/newJob";
import { AuthProvider } from "../auth/AuthContext";
import { addDays, isoDay, lastDay } from "../lib/trial";
import { mockApi, renderPage } from "../test/utils";

const TODAY = isoDay(new Date());

function open(path: string, job: NewJob | null) {
  let now = job;
  const sent: Array<[string, unknown]> = [];
  const change = (url: string, apply: (body: never) => Partial<NewJob>) => (init?: RequestInit) => {
    if (!init?.body) return { job: now };
    const body = JSON.parse(String(init.body)) as never;
    sent.push([url, body]);
    now = { steps: [], moods: [], ending: "", ...now, ...apply(body) } as NewJob;
    return { job: now };
  };
  mockApi({
    "/api/users/me": { id: 1, full_name: "Jane Doe", account_type: "candidate", country: "France" },
    "/api/me/workspace": { analyses: [], support_unread: 0, latest_job: null },
    "/api/me/new-job": change("job", (body) => body),
    "/api/me/new-job/steps": change("step", ({ step }: { step: "people" }) => ({ steps: [step] })),
    "/api/me/new-job/moods": change("mood", ({ mood, note, day }: { mood: number; note: string; day: string }) => ({ moods: [{ mood, note, day }] })),
    "/api/me/new-job/ending": change("ending", (body) => body),
  });
  renderPage(<AuthProvider><App /></AuthProvider>, path);
  return sent;
}

beforeEach(() => setToken("token"));
afterEach(() => {
  setToken(null);
  vi.unstubAllGlobals();
});

it("suggests the end of the trial period until the person writes theirs", async () => {
  const sent = open("/nouveau-poste?poste=Vendeuse&entreprise=Nova", null);
  expect(await screen.findByLabelText("Poste")).toHaveValue("Vendeuse");
  const end = screen.getByLabelText(/Fin de la période d'essai/);
  expect(end).toHaveValue(lastDay(TODAY, 2));
  await userEvent.selectOptions(screen.getByLabelText("Statut dans l'entreprise"), "Cadre");
  expect(end).toHaveValue(lastDay(TODAY, 4));
  await userEvent.click(screen.getByRole("button", { name: "Suivre mes premiers jours" }));
  expect(await screen.findByText(/avant la fin de votre essai/)).toBeInTheDocument();
  expect(sent[0]).toEqual(["job", expect.objectContaining({ title: "Vendeuse", company: "Nova", contract: "cdi", status: "manager", trial_end: lastDay(TODAY, 4), remind: true })]);
});

const JOB: NewJob = {
  title: "Vendeuse", company: "Nova", contract: "cdi", status: "employee", started_on: addDays(TODAY, -20), contract_end: "", trial_end: addDays(TODAY, 40),
  remind: true, steps: ["contract"], ending: "", moods: [{ day: addDays(TODAY, -7), mood: 2, note: "" }],
};

it("ticks a step, keeps a private answer, then sees the end", async () => {
  const sent = open("/nouveau-poste", JOB);
  await userEvent.click(await screen.findByLabelText("Retenir qui fait quoi"));
  await waitFor(() => expect(sent).toContainEqual(["step", { step: "people", done: true }]));
  await userEvent.click(within(screen.getByRole("radiogroup")).getByLabelText("Difficile"));
  await userEvent.type(screen.getByLabelText(/Une note pour vous/), "Trop de bruit");
  await userEvent.click(screen.getByRole("button", { name: "Garder ma réponse" }));
  expect(await screen.findByText(/souvent fatigants|Deux fois de suite/)).toBeInTheDocument();
  expect(sent).toContainEqual(["mood", { mood: 2, note: "Trop de bruit", day: TODAY }]);
  // Twenty days in the company: the employer owes 48 hours.
  expect(screen.getByText(/il doit vous prévenir 48 heures avant/)).toBeInTheDocument();
  await userEvent.click(screen.getByRole("button", { name: "Mon contrat s'est arrêté" }));
  await userEvent.click(screen.getByRole("button", { name: "Oui, m'aider à repartir" }));
  expect(await screen.findByRole("heading", { name: "On repart ensemble" })).toBeInTheDocument();
  expect(screen.getByRole("link", { name: "Découvrir des métiers proches" })).toHaveAttribute("href", "/reconversion");
});
