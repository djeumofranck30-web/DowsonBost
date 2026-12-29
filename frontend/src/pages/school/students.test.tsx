import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, expect, it, vi } from "vitest";
import { App } from "../../App";
import { setToken } from "../../api/client";
import { AuthProvider } from "../../auth/AuthContext";
import { MySchoolCard } from "../../components/MySchool";
import { OutcomeQuestion } from "../../components/OutcomeQuestion";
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
  expect(screen.getByText("élèves : 4 · ont trouvé : 1 · date de fin à ajouter")).toBeInTheDocument();
  expect(screen.getByText("élèves : 1 · date de fin à ajouter")).toBeInTheDocument();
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

const later = new Date(Date.now() + 5 * 86_400_000).toISOString();
const PLACE = { company: "Boulangerie Martin", city: "Lyon", tutor_name: "Paul Martin", tutor_role: "Gérant", tutor_contact: "04 00 00 00 12", starts_on: "2026-10-01", ends_on: "" };
const student = (more: object) => ({ ...progress, notes: [], help: [], placement: null, visits: [], visit_step: "", placement_asked_at: "", ...more });

it("shows first who needs help, and says why", async () => {
  const followed = [student({}), student({ id: 9, name: "Lucas Bernard", help: ["no_cv", "unseen"], searching_days: 78 })];
  const fetchMock = open("/eleves", {
    "/api/school/students": { ...STUDENTS, followed, alone: { count: 5, to_offer: 4 }, alert_weeks: 8 },
    "/api/school/students/9/helped": { ok: true },
    "/api/school/alerts": { weeks: 12 },
    "/api/school/offer-follow-up": { asked: 4 },
  });
  const help = await screen.findByText("Cherche depuis 11 semaines");
  expect(screen.getAllByRole("article")[0]).toContainElement(help);
  expect(screen.getByText(/Proposez un rendez-vous pour préparer le CV/)).toBeInTheDocument();
  await userEvent.click(screen.getByRole("button", { name: "À aider en premier (1)" }));
  expect(screen.queryByRole("heading", { name: /Camille Durand/ })).not.toBeInTheDocument();
  await userEvent.click(screen.getByRole("button", { name: "C'est fait" }));
  await waitFor(() => expect(sent(fetchMock, "POST", "/api/school/students/9/helped")).not.toBeNull());
  await userEvent.selectOptions(screen.getByLabelText("M'alerter quand un élève cherche depuis"), "12");
  await waitFor(() => expect(sent(fetchMock, "PUT", "/api/school/alerts")).toBe(JSON.stringify({ weeks: 12 })));
  await userEvent.click(screen.getByRole("button", { name: "Leur proposer un suivi par e-mail (4)" }));
  expect(await screen.findByText(/E-mails envoyés : 4/)).toBeInTheDocument();
});

it("plans a visit, then writes its report", async () => {
  const visit = { id: 3, mode: "onsite", visits_at: "2026-12-01T09:00:00Z", level: "", report: "", author: "Nora" };
  const followed = [
    student({ id: 9, name: "Inès Moreau", found: true, placement: PLACE, visit_step: "plan" }),
    student({ id: 10, name: "Tom Girard", found: true, placement: PLACE, visits: [visit], visit_step: "report" }),
    student({ id: 11, name: "Sarah Nguyen", found: true, placement: PLACE, visits: [{ ...visit, id: 4, visits_at: later }] }),
    student({ id: 12, name: "Jade Perrin", found: true }),
  ];
  const fetchMock = open("/eleves", {
    "/api/school/students": { ...STUDENTS, followed },
    "/api/school/students/9/visits": { ok: true },
    "/api/school/students/12/ask-placement": { asked: true },
    "/api/school/visits/3": { ok: true },
  });
  const card = within((await screen.findByRole("heading", { name: "Visites en entreprise et tuteurs" })).closest("section")!);
  expect(card.getAllByRole("article").map((one) => within(one).getByRole("heading").textContent)).toEqual([
    "Tom GirardCompte rendu à écrire", "Inès MoreauÀ planifier", "Sarah NguyenVisite prévue",
  ]);
  const row = (name: string) => within(card.getByRole("heading", { name: new RegExp(name) }).closest("article")!);
  await userEvent.click(row("Tom").getByRole("button", { name: "Écrire le compte rendu" }));
  await userEvent.click(row("Tom").getByLabelText("À suivre de près"));
  await userEvent.type(row("Tom").getByLabelText(/^Compte rendu/), "Horaires à revoir");
  await userEvent.click(row("Tom").getByRole("button", { name: "Enregistrer" }));
  await waitFor(() => expect(sent(fetchMock, "PUT", "/api/school/visits/3")).toBe(JSON.stringify({ level: "watch", report: "Horaires à revoir" })));
  await userEvent.click(row("Inès").getByRole("button", { name: "Planifier une visite" }));
  await userEvent.type(row("Inès").getByLabelText(/Date et heure/), "2027-01-12T10:00");
  await userEvent.click(row("Inès").getByRole("button", { name: "Enregistrer la visite" }));
  await waitFor(() => expect(sent(fetchMock, "POST", "/api/school/students/9/visits")).toBe(JSON.stringify({ mode: "onsite", visits_at: new Date("2027-01-12T10:00").toISOString() })));
  await userEvent.click(card.getByRole("button", { name: "Demander son entreprise à Jade Perrin" }));
  await waitFor(() => expect(sent(fetchMock, "POST", "/api/school/students/12/ask-placement")).toBe(undefined));
});

it("draws the share at work, only with enough answers", async () => {
  const few = { stage: 12, concerned: 6, answered: 2, situations: null, rate: null };
  const enough = { stage: 6, concerned: 12, answered: 9, situations: { job: 6, studies: 1, searching: 2, other: 0 }, rate: 75 };
  const outcomes = { least: 5, undated: 3, stages: [enough, few], groups: [{ id: 2, name: "BTS MCO", ends_on: "2026-06-30", rates: [75, null] }] };
  open("/bilan", {
    "/api/school/report": { name: "CFA", city: "Lyon", made_at: "2026-12-28", students: 20, found: 9, hired_here: 0, searching: 11, silent: 0, to_ask: 0, median_days: null, months: [{ month: "2026-12", joined: 1, found: 1 }], outcomes },
  });
  expect(await screen.findByRole("img", { name: "Après 6 mois : 75 % travaillent" })).toBeInTheDocument();
  expect(screen.getByRole("img", { name: "Après 12 mois : pas encore de taux" })).toBeInTheDocument();
  expect(screen.getByText(/à partir de 5 réponses/)).toBeInTheDocument();
  expect(screen.getByText(/sans date de fin de formation : 3/)).toBeInTheDocument();
});

it("lets a student give, then take back, their company and tutor", async () => {
  const mine = { name: "CFA des Ateliers", city: "Lyon", show_name: true, found: true, found_by: "student", joined_at: "2026-09-01T10:00:00Z", follow: true, progress: { ...progress, found: true }, notes: [], help: [], visits: [], placement: null, placement_asked_at: "2026-12-20T10:00:00Z" };
  setToken("token");
  const fetchMock = mockApi({
    "/api/users/me": { id: 8, full_name: "Camille", account_type: "candidate" },
    "/api/me/school": { school: mine },
    "/api/me/school/placement": (init?: RequestInit) => ({ school: { ...mine, placement: init?.method === "PUT" ? PLACE : null } }),
  });
  renderPage(<AuthProvider><MySchoolCard /></AuthProvider>);
  expect(await screen.findByText(/aimerait venir vous voir/)).toBeInTheDocument();
  await userEvent.click(screen.getByRole("button", { name: "Donner mon entreprise et mon tuteur" }));
  await userEvent.type(screen.getByLabelText("Entreprise"), "Boulangerie Martin");
  await userEvent.type(screen.getByLabelText("Nom de votre tuteur"), "Paul Martin");
  await userEvent.type(screen.getByLabelText("Début du contrat"), "2026-10-01");
  await userEvent.click(screen.getByRole("button", { name: "Partager avec mon école" }));
  expect(await screen.findByText(/Tuteur : Paul Martin, Gérant/)).toBeInTheDocument();
  await userEvent.click(screen.getByRole("button", { name: "Ne plus partager" }));
  expect(screen.getByText(/comptes rendus seront effacés/)).toBeInTheDocument();
  await userEvent.click(screen.getByRole("button", { name: "Ne plus partager" }));
  await waitFor(() => expect(fetchMock.mock.calls.some(([, init]) => init?.method === "DELETE")).toBe(true));
  expect(await screen.findByRole("button", { name: "Donner mon entreprise et mon tuteur" })).toBeInTheDocument();
});

it("asks a former student once, in one touch", async () => {
  const fetchMock = mockApi({ "/api/me/school/outcome": { ok: true } });
  renderPage(<OutcomeQuestion school="CFA des Ateliers" stage={6} />);
  await userEvent.click(screen.getByRole("button", { name: "Je travaille" }));
  expect(await screen.findByText(/sans votre nom/)).toBeInTheDocument();
  expect(sent(fetchMock, "POST", "/api/me/school/outcome")).toBe(JSON.stringify({ stage: 6, situation: "job" }));
});

it("outside France, helps with an internship and leaves out the French contract", async () => {
  const fetchMock = open("/contrats", {
    "/api/school": { ...HOME, school: { ...HOME.school, country: "Senegal", postal_code: "", city: "Dakar" } },
    "/api/contracts/internship": { abroad: true, hours: 704, steps: [{ key: "local_rules", on: "2027-02-22" }] },
  });
  await userEvent.type(await screen.findByLabelText("Début"), "2027-03-01");
  await userEvent.type(screen.getByLabelText("Fin"), "2027-06-30");
  expect(screen.queryByRole("button", { name: "Contrat d'apprentissage" })).not.toBeInTheDocument();
  await userEvent.click(screen.getByRole("button", { name: "Voir les étapes et leurs dates" }));
  expect(await screen.findByText(/Vérifier les règles du pays/)).toBeInTheDocument();
  expect(screen.queryByText(/SIRET|SMIC|euros/)).not.toBeInTheDocument();
  expect(sent(fetchMock, "POST", "/api/contracts/internship")).toBeTruthy();
});

const BLANK = { section: "Le stagiaire", written: "", after: "", label: "" };
const AGREEMENT = {
  filename: "Convention 2026.docx", updated_at: "2026-12-29T10:00:00Z", checked: false, by_ai: false,
  blanks: [
    { ...BLANK, id: 0, before: "Nom :", field: "student_last_name", label: "Nom" },
    { ...BLANK, id: 1, before: "Le stage se déroule du", after: "au", field: "starts_on" },
    { ...BLANK, id: 2, before: "N° Pronote :", field: "", label: "N° Pronote" },
  ],
};

it("keeps the agreement of the school: sent, checked once, then filled in", async () => {
  vi.stubGlobal("URL", Object.assign(URL, { createObjectURL: () => "blob:x", revokeObjectURL: () => undefined }));
  const checked = { ...AGREEMENT, checked: true, blanks: [AGREEMENT.blanks[0], AGREEMENT.blanks[1], { ...AGREEMENT.blanks[2], field: "ask" }] };
  const fetchMock = open("/contrats", {
    "/api/school/agreement": (init?: RequestInit) => ({ agreement: init?.method === "POST" ? AGREEMENT : init?.method === "PUT" ? checked : null }),
    "/api/school/agreement/document": {},
  });
  await userEvent.click(await screen.findByRole("button", { name: "Convention de stage" }));
  const file = new File(["x"], "Convention 2026.docx");
  await userEvent.upload(await screen.findByLabelText("Convention de votre école"), file);
  expect(await screen.findByText(/DowsonBost n'a pas pu utiliser l'IA cette fois/)).toBeInTheDocument();
  expect(screen.getByLabelText("À écrire après « Nom : »")).toHaveValue("student_last_name");
  await userEvent.click(screen.getByText("Autres cases, laissées telles quelles (1)"));
  await userEvent.selectOptions(screen.getByLabelText("À écrire après « N° Pronote : »"), "ask");
  await userEvent.click(screen.getByRole("button", { name: "Valider mon modèle" }));

  await userEvent.selectOptions(await screen.findByLabelText(/Partir d'un élève suivi/), "8");
  expect(screen.getByLabelText("Nom du stagiaire")).toHaveValue("Durand");
  expect(screen.queryByLabelText("Nom de l'entreprise")).not.toBeInTheDocument(); // this agreement does not ask for it
  await userEvent.type(screen.getByLabelText("N° Pronote"), "A-12");
  await userEvent.type(screen.getByLabelText("Début"), "2027-03-01"); // the dates above are used as well
  await userEvent.click(screen.getByRole("button", { name: "Télécharger la convention (Word)" }));
  await waitFor(() => expect(sent(fetchMock, "POST", "/api/school/agreement/document")).toBeTruthy());
  expect(JSON.parse(String(sent(fetchMock, "POST", "/api/school/agreement/document"))).values).toMatchObject({
    student_last_name: "Durand", starts_on: "2027-03-01", "ask:N° Pronote": "A-12", school: "CFA des Ateliers",
  });
  expect(JSON.parse(String(sent(fetchMock, "PUT", "/api/school/agreement"))).blanks[2]).toEqual({ id: 2, field: "ask", label: "N° Pronote" });
});
