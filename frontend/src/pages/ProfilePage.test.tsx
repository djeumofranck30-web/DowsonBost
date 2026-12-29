import { screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, expect, it, vi } from "vitest";
import { EMPTY_BACKGROUND, fillEmptyParts, profileProgress } from "../api/background";
import { getToken, setToken } from "../api/client";
import type { User } from "../api/types";
import { mockApi, renderPage } from "../test/utils";
import { ProfilePage } from "./ProfilePage";

const user = {
  id: 1,
  email: "jane@example.com",
  full_name: "Jane Doe",
  target_job_title: "Dev Python",
  experience_level: "junior",
  contract_type: "CDI",
  contract_types: ["CDI"],
  country: "France",
  selected_countries: ["France"],
  admin_regions: ["Île-de-France"],
  selected_departments: [{ code: "75", name: "Paris", region: "Île-de-France" }],
  selected_cities: ["Paris"],
  work_mode: "tous",
  salary_min: 0,
  daily_rate: 450,
};

vi.mock("../auth/AuthContext", () => ({ useAuth: () => ({ user, setUser: vi.fn(), logout: vi.fn() }) }));
afterEach(() => vi.unstubAllGlobals());

function setup(more = {}, path = "/profil") {
  const fetchMock = mockApi({
    ...more,
    "/api/users/me": { message: "Profil enregistré.", user },
    "/api/meta/options": (more as Record<string, object>)["/api/meta/options"] ?? { contract_types: ["CDI", "Freelance"], countries: ["France"], sectors: [{ value: "Santé", label: "Santé" }, { value: "Autre", label: "Autre" }] },
    "/api/geo": [],
  });
  renderPage(<ProfilePage />, path);
  const saved = () => {
    const call = fetchMock.mock.calls.find(([url, init]) => url === "/api/users/me" && init?.method === "PATCH");
    return call && JSON.parse(call[1]!.body as string);
  };
  return saved;
}

const openTab = (name: string) => userEvent.click(screen.getByRole("tab", { name }));

it("saves the remote-work and salary filters", async () => {
  const saved = setup();
  await userEvent.selectOptions(screen.getByLabelText("Télétravail"), "remote");
  await userEvent.type(screen.getByLabelText(/Salaire minimum/), "42000");
  expect(screen.queryByLabelText(/Tarif journalier/)).not.toBeInTheDocument();
  await userEvent.click(screen.getByRole("button", { name: "Enregistrer le profil" }));
  expect(await screen.findByText("Profil enregistré.")).toBeInTheDocument();
  expect(saved()).toMatchObject({ work_mode: "remote", salary_min: 42000, daily_rate: 450 });
});

it("asks a freelancer for a daily rate instead, and an empty box removes it", async () => {
  const saved = setup();
  await userEvent.click(await screen.findByRole("button", { name: "Freelance" }));
  expect(screen.getByLabelText(/Salaire minimum/)).toBeInTheDocument(); // both contracts: both amounts
  await userEvent.click(screen.getByRole("button", { name: "CDI" }));
  expect(screen.queryByLabelText(/Salaire minimum/)).not.toBeInTheDocument();
  await userEvent.clear(screen.getByLabelText(/Tarif journalier/));
  await userEvent.click(screen.getByRole("button", { name: "Enregistrer le profil" }));
  await screen.findByText("Profil enregistré.");
  expect(saved()).toMatchObject({ contract_types: ["Freelance"], daily_rate: 0 });
});

it("saves the detailed profile with the rest", async () => {
  const saved = setup();
  await openTab("Mon parcours");
  await userEvent.type(screen.getByLabelText("Ajouter : Compétences"), "Python, SQL{Enter}");
  await userEvent.type(screen.getByLabelText("Ajouter : Langues"), "Anglais{Enter}");
  await userEvent.selectOptions(screen.getByLabelText("Niveau : Anglais"), "B2");
  await userEvent.click(screen.getByRole("button", { name: "Ajouter une expérience" }));
  await userEvent.type(screen.getByLabelText("Poste"), "Développeuse");
  await userEvent.type(screen.getByLabelText("Début : année"), "2021");
  await userEvent.selectOptions(screen.getByLabelText("Début : mois"), "03");
  await userEvent.click(screen.getByLabelText("J'y travaille encore"));
  await userEvent.click(screen.getByRole("button", { name: "Enregistrer le profil" }));
  await screen.findByText("Profil enregistré.");
  expect(saved().background).toMatchObject({
    skills: [{ name: "Python", level: "" }, { name: "SQL", level: "" }],
    languages: [{ name: "Anglais", level: "B2" }],
    experiences: [{ title: "Développeuse", start: "2021-03", end: "", current: true }],
  });
});

it("fills in the profile from the CV, for the candidate to check before saving", async () => {
  const found = { ...EMPTY_BACKGROUND, headline: "Développeuse Python", skills: [{ name: "Docker", level: "" }] };
  const saved = setup({ "/api/me/background/from-cv": { background: found, target_job_title: "Autre métier", experience_level: "senior" } });
  await userEvent.upload(screen.getByLabelText("CV à lire"), new File(["%PDF"], "cv.pdf", { type: "application/pdf" }));
  expect(await screen.findByText(/Votre CV est lu/)).toBeInTheDocument();
  expect(screen.getByLabelText("Titre du profil")).toHaveValue("Développeuse Python");
  expect(screen.getByLabelText("Poste visé")).toHaveValue("Dev Python");
  expect(saved()).toBeUndefined();
});

it("adds the chosen parts of LinkedIn after those of the profile", async () => {
  const job = (title: string) => ({ title, company: "Nova", city: "", description: "", start: "2021", end: "", current: true });
  const found = { ...EMPTY_BACKGROUND, headline: "Vendeuse", experiences: [job("Vendeuse")], skills: [{ name: "Caisse", level: "" }, { name: "python", level: "" }] };
  const saved = setup({ "/api/me/background/from-linkedin": { background: found, target_job_title: "Vendeuse", experience_level: "" } });
  await openTab("Mon parcours");
  await userEvent.type(screen.getByLabelText("Ajouter : Compétences"), "Python{Enter}");
  await userEvent.click(screen.getByRole("button", { name: "Importer depuis LinkedIn" }));
  await userEvent.upload(screen.getByLabelText(/Fichier de LinkedIn/), new File(["PK"], "export.zip", { type: "application/zip" }));
  // « Python » is already there: only the other skill is offered.
  expect(await screen.findByLabelText("Compétences (1)")).toBeChecked();
  await userEvent.click(screen.getByLabelText("Expériences (1)"));
  await userEvent.click(screen.getByRole("button", { name: "Ajouter à mon profil" }));
  expect(await screen.findByText(/Ajouté au formulaire/)).toBeInTheDocument();
  await userEvent.click(screen.getByRole("button", { name: "Enregistrer le profil" }));
  await screen.findByText("Profil enregistré.");
  expect(saved().background).toMatchObject({ headline: "Vendeuse", experiences: [], skills: [{ name: "Python" }, { name: "Caisse" }] });
});

it("never replaces what the candidate wrote", () => {
  const mine = { ...EMPTY_BACKGROUND, headline: "Moi", links: { linkedin: "https://a.example", github: "", portfolio: "" } };
  const found = {
    ...EMPTY_BACKGROUND,
    headline: "CV",
    summary: "Résumé",
    hidden: ["summary" as const],
    links: { linkedin: "https://b.example", github: "https://c.example", portfolio: "" },
  };
  expect(fillEmptyParts(mine, found)).toMatchObject({
    headline: "Moi",
    summary: "Résumé",
    hidden: [],
    links: { linkedin: "https://a.example", github: "https://c.example" },
  });
});

it("counts a project as much as a job in the progress", () => {
  const nobody = {} as User;
  expect(profileProgress(nobody, EMPTY_BACKGROUND)).toMatchObject({ percent: 0, next: { card: "search" } });
  const project = { ...EMPTY_BACKGROUND, projects: [{ name: "Site", description: "", url: "" }] };
  expect(profileProgress(user as unknown as User, project)).toMatchObject({ percent: 40, next: { card: "skills" } });
});

it("keeps this session open after a new password", async () => {
  setToken("old");
  setup({ "/api/users/me/password": { message: "Mot de passe modifié.", access_token: "new" } });
  await openTab("Mon compte");
  await userEvent.click(await screen.findByText("Mot de passe", { selector: ":not(.field-label)" }));
  await userEvent.type(screen.getByLabelText("Mot de passe actuel"), "Secret123!");
  await userEvent.type(screen.getByLabelText(/Nouveau mot de passe/), "Another456!{Enter}");
  expect(await screen.findByText("Mot de passe modifié.")).toBeInTheDocument();
  expect(getToken()).toBe("new");
  setToken(null);
});

it("saves the preferred sectors, without the one that says nothing", async () => {
  const saved = setup();
  await userEvent.click(await screen.findByRole("button", { name: "Santé" }));
  expect(screen.queryByRole("button", { name: "Autre" })).not.toBeInTheDocument();
  await userEvent.click(screen.getByRole("button", { name: "Enregistrer le profil" }));
  await screen.findByText("Profil enregistré.");
  expect(saved()).toMatchObject({ target_sectors: ["Santé"] });
});

it("shows one part at a time, keeps what was typed and opens on the part of the address", async () => {
  const saved = setup({}, "/profil?onglet=parcours");
  expect(screen.getByRole("tab", { name: "Mon parcours" })).toHaveAttribute("aria-selected", "true");
  await userEvent.type(screen.getByLabelText("Titre du profil"), "Développeuse");
  screen.getByRole("tab", { name: "Mon parcours" }).focus();
  await userEvent.keyboard("{ArrowRight}");
  expect(screen.getByRole("tab", { name: "Mon compte" })).toHaveFocus();
  expect(screen.getByText("Enregistrer le profil").closest("form")).toHaveAttribute("hidden"); // nothing to save there
  await openTab("Ma recherche");
  await userEvent.click(screen.getByRole("button", { name: "Enregistrer le profil" }));
  await screen.findByText("Profil enregistré.");
  expect(saved().background.headline).toBe("Développeuse");
});

it("asks for the pay in the money of the country, by month", async () => {
  const saved = setup({
    "/api/meta/options": {
      contract_types: ["CDI"],
      countries: ["France", "Senegal"],
      sectors: [],
      pay: { currencies: { EUR: { rate: 1, period: "year" }, XOF: { rate: 655.957, period: "month" } }, of_countries: { France: "XOF" } },
    },
  });
  await userEvent.type(await screen.findByLabelText(/Salaire minimum \(F.CFA brut par mois\)/), "300000");
  await userEvent.click(screen.getByRole("button", { name: "Enregistrer le profil" }));
  expect(await screen.findByText("Profil enregistré.")).toBeInTheDocument();
  expect(saved()).toMatchObject({ salary_min: 0, pay_min: 300000, pay_currency: "XOF" });
});
