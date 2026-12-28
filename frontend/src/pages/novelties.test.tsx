import { screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, expect, it, vi } from "vitest";
import { App } from "../App";
import { setToken } from "../api/client";
import { AuthProvider } from "../auth/AuthContext";
import { SkillsTest } from "../components/SkillsTest";
import { mockApi, renderPage } from "../test/utils";

function open(path: string, routes: Record<string, unknown>) {
  const fetchMock = mockApi({
    "/api/users/me": { id: 1, full_name: "Jane Doe", account_type: "candidate", target_job_title: "Développeur Python", home_city: "Lyon", country: "France" },
    "/api/me/workspace": { analyses: [], support_unread: 0, latest_job: null },
    ...routes,
  });
  renderPage(<AuthProvider><App /></AuthProvider>, path);
  return fetchMock;
}

afterEach(() => {
  setToken(null);
  vi.unstubAllGlobals();
});

it("gives the pay of a job with the number of offers behind it, and what to learn", async () => {
  setToken("token");
  open("/salaires", {
    "/api/me/salaries": {
      scope: "region", region: "Auvergne-Rhône-Alpes", country: "France", figures: { low: 38000, median: 44000, high: 52000, offers: 12 },
      cities: [{ place: "Île-de-France", median: 50000, offers: 9 }, { place: "Auvergne-Rhône-Alpes", median: 44000, offers: 12 }],
    },
    "/api/me/skills-to-learn": { title: "Développeur Python", offers: 10, known: [{ skill: "Python", offers: 9 }], missing: [{ skill: "Docker", offers: 6, schools: [{ id: 5, name: "CFA Tech", city: "Lyon" }] }] },
  });
  expect(await screen.findByText(/44\s000\s€ par an/)).toBeInTheDocument();
  expect(screen.getByText(/Trop peu d'offres à Lyon/)).toBeInTheDocument();
  expect(screen.getByText(/Calculé sur 12 offres/)).toBeInTheDocument();
  expect(await screen.findByText("demandée dans 6 offres sur 10")).toBeInTheDocument();
  expect(screen.getByRole("link", { name: "FUN MOOC : cours pour Docker (nouvel onglet)" })).toHaveAttribute("href", "https://www.fun-mooc.fr/fr/cours/?query=Docker");
  expect(screen.getByRole("link", { name: "CFA Tech" })).toHaveAttribute("href", "/ecoles/5-cfa-tech");
});

it("says so when there are too few offers for an honest figure", async () => {
  setToken("token");
  open("/salaires", {
    "/api/me/salaries": { scope: "", figures: null, country: "France", cities: [] },
    "/api/me/skills-to-learn": { title: "Développeur Python", offers: 0, known: [], missing: [] },
  });
  expect(await screen.findByText("Pas encore assez d'offres avec un salaire.")).toBeInTheDocument();
  expect(await screen.findByText("Pas encore d'offres lues pour ce métier.")).toBeInTheDocument();
});

it("signs a candidate up for an event after saying what the school sees", async () => {
  setToken("token");
  const event = { id: 4, title: "Forum", description: "", starts_at: "2027-02-10T09:00:00Z", duration: 120, place: "Lyon", school: "CFA Tech", school_id: 5, firms: 3, students: 0, seats: 0, full: false };
  const fetchMock = open("/rencontres", { "/api/events": { events: [event] }, "/api/events/4": { ok: true } });
  await userEvent.click(await screen.findByRole("button", { name: "Je participe" }));
  expect(screen.getByText(/CFA Tech verra votre nom/)).toBeInTheDocument();
  await userEvent.click(screen.getByRole("button", { name: "Confirmer mon inscription" }));
  await waitFor(() => expect(fetchMock.mock.calls.some(([url, init]) => url === "/api/events/4" && init?.method === "PUT")).toBe(true));
});

it("shows testimonials to visitors only when there are some", async () => {
  open("/", { "/api/testimonials": { testimonials: [{ body: "Trois entretiens en deux semaines.", job: "Serveur", locale: "fr", organisation: "", city: "Lyon", name: "Lucas B.", kind: "candidate" }] } });
  expect(await screen.findByText("Trois entretiens en deux semaines.")).toBeInTheDocument();
  expect(screen.getByRole("heading", { name: "Ce qu'ils en disent" })).toBeInTheDocument();
});

it("runs a skills test question by question", async () => {
  const bodies: Array<{ answers: string[]; done: boolean }> = [];
  mockApi({
    "/api/company-offers/3/test": (init?: RequestInit) => {
      if (init?.method === "PUT") {
        bodies.push(JSON.parse(String(init.body)));
        return { ok: true };
      }
      return { questions: [{ text: "2 + 2 ?", options: ["3", "4"] }, { text: "3 + 3 ?", options: ["6", "7"] }], answers: [], seconds_left: 300 };
    },
  });
  renderPage(<SkillsTest offerId={3} company="Acme" test={{ status: "todo", total: 2, minutes: 5 }} />);
  await userEvent.click(screen.getByRole("button", { name: /Passer le test/ }));
  const begin = screen.queryByRole("button", { name: "Commencer" });
  if (begin) await userEvent.click(begin);
  await userEvent.click(await screen.findByLabelText("4"));
  await userEvent.click(screen.getByRole("button", { name: "Question suivante" }));
  await userEvent.click(screen.getByLabelText("6"));
  await userEvent.click(screen.getByRole("button", { name: "Terminer le test" }));
  await waitFor(() => expect(bodies.at(-1)).toEqual({ answers: ["4", "6"], done: true }));
});

const JOB = { english: "Florist", held: ["client", "sell"], to_learn: ["precision"], course: "CAP Fleuriste", physical: true, public: true, outside: false, office_hours: false };

it("shows the jobs near one's own, and only those that suit", async () => {
  setToken("token");
  const fetchMock = open("/reconversion", {
    "/api/me/career-changes": { title: "Vendeur", known: true, jobs: [{ ...JOB, code: "D1209", name: "Fleuriste", near: 80, training: 1 }, { ...JOB, code: "D1408", name: "Téléconseiller", near: 60, training: 0, physical: false }] },
    "/api/me/career-changes/offers": { D1209: 1, D1408: 12 },
    "/api/me/career-changes/D1209": { figures: null, schools: [{ id: 5, name: "CFA Tech", city: "Lyon" }] },
  });
  expect(await screen.findByText("2 métiers proches de « Vendeur »")).toBeInTheDocument();
  expect(await screen.findByText("12 offres en ce moment")).toBeInTheDocument();
  expect(screen.getByRole("link", { name: "Voir les offres : Fleuriste" })).toHaveAttribute("href", "/emplois?title=Fleuriste");
  await userEvent.click(screen.getByRole("button", { name: "Salaire et formation : Fleuriste" }));
  expect(await screen.findByText("CAP Fleuriste")).toBeInTheDocument();
  expect(screen.getByRole("link", { name: "CFA Tech" })).toBeInTheDocument();
  await userEvent.click(screen.getByRole("button", { name: "Moins physique" }));
  expect(screen.queryByText("Fleuriste")).not.toBeInTheDocument();
  await userEvent.clear(screen.getByLabelText("Mon métier actuel ou le dernier que j'ai fait"));
  await userEvent.type(screen.getByLabelText("Mon métier actuel ou le dernier que j'ai fait"), "Comptable{Enter}");
  await waitFor(() => expect(fetchMock.mock.calls.some(([url]) => url === "/api/me/career-changes?title=Comptable")).toBe(true));
});
