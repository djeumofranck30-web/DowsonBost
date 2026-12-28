import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, expect, it, vi } from "vitest";
import { App } from "../../App";
import { setToken } from "../../api/client";
import { AuthProvider } from "../../auth/AuthContext";
import { mockApi, renderPage } from "../../test/utils";

const HOME = {
  school: { user_id: 5, name: "CFA des Ateliers", city: "Lyon", postal_code: "69002", country: "France", status: "approved" },
  code: "abc", students: 3, found: 1, support_unread: 0, named: [],
};
const progress = {
  id: 8, name: "Camille Durand", title: "Boulangère", search_status: "active", last_seen_at: "2026-12-20T10:00:00Z", found: false,
  group_id: 2, meets_at: "", meets_place: "", cv: true, analyses: 1, applications: 4, interviews: 2,
};
const STUDENTS = {
  groups: [{ id: 2, name: "CAP Boulanger", code: "g-1", students: 4, found: 1 }, { id: 3, name: "BTS MCO", code: "g-2", students: 1, found: null }],
  invitations: [],
  followed: [{ ...progress, notes: [{ id: 1, body: "CV à relire", created_at: "2026-12-20T10:00:00Z", author: "Nora", mine: true }] }],
};

function open(path: string, routes: Record<string, unknown> = {}, me: object = {}) {
  setToken("token");
  const fetchMock = mockApi({
    "/api/users/me": { id: 5, school_id: 5, full_name: "Nora", account_type: "school", ...me },
    "/api/school": HOME,
    "/api/school/students": STUDENTS,
    ...routes,
  });
  renderPage(<AuthProvider><App /></AuthProvider>, path);
  return fetchMock;
}
const sent = (fetchMock: ReturnType<typeof mockApi>, method: string, path: string) =>
  fetchMock.mock.calls.find(([url, init]) => url === path && init?.method === method)?.[1]?.body;

afterEach(() => {
  setToken(null);
  vi.unstubAllGlobals();
});

it("follows a student who agreed, with notes and an appointment", async () => {
  const fetchMock = open("/eleves", { "/api/school/students/8": { ok: true } });
  const card = within((await screen.findByRole("heading", { name: /Camille Durand/ })).closest("article")!);
  expect(card.getByText(/candidatures : 4 · entretiens : 2/)).toBeInTheDocument();
  await userEvent.click(card.getByText("Notes de suivi (1)"));
  await userEvent.type(card.getByLabelText(/Nouvelle note/), "Appeler lundi");
  await userEvent.click(card.getByRole("button", { name: "Ajouter la note" }));
  await waitFor(() => expect(sent(fetchMock, "POST", "/api/school/students/8/notes")).toBe(JSON.stringify({ body: "Appeler lundi" })));
  await userEvent.selectOptions(card.getByLabelText("Groupe de Camille Durand"), "3");
  await waitFor(() => expect(sent(fetchMock, "PUT", "/api/school/students/8/group")).toBe(JSON.stringify({ group_id: 3 })));
});

it("gives each group its link, and no figure for a small one", async () => {
  open("/eleves");
  expect(await screen.findByLabelText("Lien d'invitation de CAP Boulanger")).toHaveValue(`${window.location.origin}/ecole#g-1`);
  expect(screen.getByText("élèves : 4 · ont trouvé : 1")).toBeInTheDocument();
  expect(screen.getByText("élèves : 1")).toBeInTheDocument();
});

it("shows the list of students before inviting anyone", async () => {
  const saved: string[] = [];
  open("/eleves", {
    "/api/school/student-list": (init?: RequestInit) => {
      const save = String((init!.body as FormData).get("save"));
      saved.push(save);
      const lines = [
        { line: 2, name: "Lina Roy", email: "lina@example.org", group: "BTS", problem: "" },
        { line: 3, name: "Tom", email: "tom@", group: "", problem: "email" },
      ];
      return { lines, invited: save === "true" ? 1 : 0 };
    },
  });
  await userEvent.upload(await screen.findByLabelText("Fichier des élèves"), new File(["x"], "classe.csv", { type: "text/csv" }));
  expect(await screen.findByText("Adresse e-mail à corriger")).toBeInTheDocument();
  expect(saved).toEqual(["false"]);
  await userEvent.click(screen.getByRole("button", { name: "Envoyer 1 invitations" }));
  expect(await screen.findByText(/Invitations parties : 1/)).toBeInTheDocument();
  expect(saved).toEqual(["false", "true"]);
});

it("keeps the details of the school and the team to the owner", async () => {
  open("/profil", {
    "/api/school/team": { members: [{ id: 5, full_name: "Nora", email: "nora@cfa.fr", owner: true }, { id: 6, full_name: "Ali", email: "ali@cfa.fr", owner: false }], invitations: [] },
  }, { id: 6, full_name: "Ali" });
  expect(await screen.findByText(/Ali \(vous\)/)).toBeInTheDocument();
  expect(screen.queryByRole("heading", { name: "Informations de l'école" })).not.toBeInTheDocument();
  expect(screen.queryByRole("button", { name: "Inviter" })).not.toBeInTheDocument();
});

it("lists who comes to an event", async () => {
  open("/rencontres", {
    "/api/school/events": { events: [{
      id: 1, title: "Forum", description: "", starts_at: "2027-02-10T09:00:00Z", duration: 150, place: "Salle A", audience: "mine", companies: true, seats: 30,
      firms: 1, students: 2, full: false, over: false,
      coming: [{ company: "Acme", name: "Marie", message: "Deux postes", email: "rh@acme.fr", phone: "" }],
    }] },
  });
  expect(await screen.findByText(/2 h 30 · Salle A/)).toBeInTheDocument();
  expect(screen.getByText("Deux postes")).toBeInTheDocument();
  expect(screen.getByText(/Candidats : 2 \/ 30|Candidats : 2/)).toBeInTheDocument();
});

it("gives the pay and the steps of an apprenticeship, with the school already filled in", async () => {
  const fetchMock = open("/contrats", {
    "/api/contracts/apprenticeship": {
      lines: [{ from: "2027-09-01", year: 1, share: 43, monthly: 815.86 }], minimum_wage: 1897.35, checked_on: "2026-12-28", minor: false,
      steps: [{ key: "cerfa", on: "2027-08-25" }],
    },
  });
  await userEvent.type(await screen.findByLabelText("Début"), "2027-09-01");
  await userEvent.type(screen.getByLabelText("Fin"), "2028-08-31");
  await userEvent.type(screen.getByLabelText("Date de naissance de l'apprenti"), "2007-03-02");
  await userEvent.click(screen.getByRole("button", { name: "Calculer le salaire et les étapes" }));
  expect(await screen.findByText("43 %")).toBeInTheDocument();
  expect(screen.getByText(/Remplir et faire signer le cerfa 10103/)).toBeInTheDocument();
  expect(screen.getByLabelText("Nom de l'école ou du CFA")).toHaveValue("CFA des Ateliers");
  expect(JSON.parse(String(sent(fetchMock, "POST", "/api/contracts/apprenticeship")))).toEqual({
    starts_on: "2027-09-01", ends_on: "2028-08-31", weekly_hours: 35, born_on: "2007-03-02", first_year: 1,
  });
});
