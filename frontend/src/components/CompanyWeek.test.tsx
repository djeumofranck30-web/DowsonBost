import { screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, expect, it, vi } from "vitest";
import { AuthProvider } from "../auth/AuthContext";
import { formatMoment } from "../lib/format";
import { mockApi, renderPage } from "../test/utils";
import { CompanyWeek } from "./CompanyWeek";

afterEach(() => vi.unstubAllGlobals());

const task = { count: 2, offer_id: 4, title: "Vendeur", days: 0 };

it("lists what waits for the company, each with its page, and stops the e-mail of Monday", async () => {
  const mock = mockApi({
    "/api/company/week": {
      tasks: [{ ...task, kind: "waiting", days: 5 }, { ...task, kind: "messages", offer_id: null, title: "" }, { ...task, kind: "restart", offer_id: 6, count: 0 }],
      results: { applications: 3, from_schools: 1, followers: 0, schools: 2 }, summary: true, email: true, agenda: [],
    },
  });
  renderPage(<AuthProvider><CompanyWeek /></AuthProvider>);
  expect(await screen.findByText("Candidatures sans réponse : 2, la plus ancienne depuis 5 j")).toBeInTheDocument();
  expect(screen.getByRole("link", { name: "Répondre : Vendeur" })).toHaveAttribute("href", "/offres/4");
  expect(screen.getByRole("link", { name: "Lire" })).toHaveAttribute("href", "/messages");
  expect(screen.getByRole("link", { name: "Reprendre l'offre : Vendeur" })).toHaveAttribute("href", "/offres/6/modifier");
  expect(screen.getByText("Candidatures reçues : 3")).toBeInTheDocument();
  expect(screen.getByText("Écoles qui ont partagé vos offres : 2")).toBeInTheDocument();
  expect(screen.queryByText(/Nouveaux abonnés/)).not.toBeInTheDocument();
  await userEvent.click(screen.getByRole("checkbox"));
  await waitFor(() => expect(mock.mock.calls.some(([, init]) => init?.method === "PUT" && init.body === '{"summary":false}')).toBe(true));
});

it("says when nothing waits", async () => {
  mockApi({ "/api/company/week": { tasks: [], results: { applications: 0, from_schools: 0, followers: 0, schools: 0 }, summary: false, email: false, agenda: [] } });
  renderPage(<AuthProvider><CompanyWeek /></AuthProvider>);
  expect(await screen.findByText("Rien ne vous attend. Tout est à jour.")).toBeInTheDocument();
  expect(screen.queryByText("Vos résultats des 7 derniers jours")).not.toBeInTheDocument();
  expect(screen.queryByRole("checkbox")).not.toBeInTheDocument();
});

it("gathers the interviews of every offer, without saying them twice", async () => {
  const interview = { status: "accepted", slots: [], starts_at: "2035-01-08T09:00:00+00:00", duration: 45, mode: "video", place: "https://visio.example.com/a", note: "", answer: "" };
  mockApi({
    "/api/company/week": {
      tasks: [{ ...task, kind: "interviews" }], results: { applications: 0, from_schools: 0, followers: 0, schools: 0 }, summary: false, email: false,
      agenda: [
        { id: 5, offer_id: 4, title: "Vendeur", candidate: "Léa Petit", over: false, interview },
        { id: 6, offer_id: 7, title: "Caissier", candidate: "Karim Benali", over: false, interview: { ...interview, status: "declined", starts_at: null, answer: "Plutôt jeudi" } },
      ],
    },
  });
  renderPage(<AuthProvider><CompanyWeek /></AuthProvider>);
  expect(await screen.findByText(formatMoment(interview.starts_at))).toBeInTheDocument();
  expect(screen.getByRole("link", { name: "Voir la candidature : Léa Petit" })).toHaveAttribute("href", "/offres/4");
  expect(screen.getByRole("link", { name: "Ouvrir le lien de la visio" })).toHaveAttribute("href", interview.place);
  expect(screen.getAllByRole("button", { name: "Ajouter à mon agenda" })).toHaveLength(1);
  await userEvent.click(screen.getByRole("button", { name: "Proposer d'autres dates : Karim Benali" }));
  expect(screen.getByLabelText("Date 1")).toBeInTheDocument();
  expect(screen.getByText("Message du candidat : Plutôt jeudi")).toBeInTheDocument();
  expect(screen.getByText("Rien ne vous attend. Tout est à jour.")).toBeInTheDocument();
});

it("asks what comes next after an interview, and confirms before telling the candidate", async () => {
  const interview = { status: "accepted", slots: [], starts_at: "2026-01-08T09:00:00+00:00", duration: 45, mode: "phone", place: "", note: "", answer: "" };
  const done = { tasks: [], results: { applications: 0, from_schools: 0, followers: 0, schools: 0 }, summary: false, email: false };
  let agenda: object[] = [{ id: 5, offer_id: 4, title: "Vendeur", candidate: "Léa Petit", over: true, interview }];
  const mock = mockApi({
    "/api/company/applications/5": () => {
      agenda = [];
      return { ok: true };
    },
    "/api/company/week": () => ({ ...done, agenda }),
  });
  renderPage(<AuthProvider><CompanyWeek /></AuthProvider>);
  expect(await screen.findByText("Comment s'est passé l'entretien ?")).toBeInTheDocument();
  await userEvent.click(screen.getByRole("button", { name: "Recruter : Léa Petit" }));
  expect(mock.mock.calls.some(([, init]) => init?.method === "PATCH")).toBe(false);
  await userEvent.click(screen.getByRole("button", { name: "Confirmer" }));
  expect(await screen.findByText(/Léa Petit rejoint votre équipe/)).toBeInTheDocument();
  expect(mock.mock.calls.find(([, init]) => init?.method === "PATCH")?.[1]?.body).toBe('{"status":"hired"}');
  await waitFor(() => expect(screen.queryByText("Comment s'est passé l'entretien ?")).not.toBeInTheDocument());
});
