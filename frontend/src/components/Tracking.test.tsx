import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, expect, it, vi } from "vitest";
import { App } from "../App";
import { setToken } from "../api/client";
import { AuthProvider } from "../auth/AuthContext";
import { ApplicationsPage } from "../pages/ApplicationsPage";
import { mockApi, renderPage } from "../test/utils";

const OFFER = { title: "Vendeur", company: "Colisée", location: "Lyon, France", url: "https://jobs.test/9", source: "Site carrière", published_at: "2026-12-18T09:00:00Z", contract_type: "CDI", result_id: null, application_status: "" };
const OPTIONS = { contract_types: ["CDI"], application_statuses: [{ value: "new", label: "Nouveau" }, { value: "saved", label: "À postuler" }, { value: "applied", label: "Postulé" }] };
const entry = (id: number, title: string, status: string, extra = {}) => ({
  result_id: id, analysis_id: 1, application_status: status, application_method: "manual", channel: "manual", status_updated_at: `2026-12-0${id}T10:00:00Z`,
  notes: "", score: 0, job: { title, company: "Acme", location: "Orléans", url: "", source: "", published_at: "", contract_type: "" }, match: { score_pending: true },
  target_job_title: "", analysis_created_at: "2026-12-01T10:00:00Z", ...extra,
});
const sent = (mock: ReturnType<typeof mockApi>, path: string) =>
  mock.mock.calls.filter(([url, init]) => url === path && init?.method === "POST").map(([, init]) => JSON.parse(String(init?.body)));

afterEach(() => {
  setToken(null);
  vi.unstubAllGlobals();
});

it("starts from the search of the profile, removes one filter, and follows an offer from elsewhere", async () => {
  setToken("token");
  const mock = mockApi({
    "/api/users/me": { id: 1, full_name: "Jane Doe", account_type: "candidate", onboarded: true, target_job_title: "Vendeur", selected_cities: ["Lyon"] },
    "/api/meta/options": OPTIONS,
    "/api/me/saved-offers": { offers: [] },
    "/api/company-offers/all": { offers: [OFFER], total: 1, elsewhere: 1, page_size: 20 },
    "/api/applications/tracked": { result_id: 7, status: "applied" },
  });
  renderPage(
    <AuthProvider>
      <App />
    </AuthProvider>,
    "/emplois",
  );
  const search = () => new URLSearchParams(mock.mock.calls.filter(([url]) => url.startsWith("/api/company-offers/all?")).at(-1)![0].split("?")[1]);
  await userEvent.click(await screen.findByRole("button", { name: "Reprendre ma recherche : Vendeur, Lyon" }));
  await waitFor(() => expect([search().get("title"), search().get("place")]).toEqual(["Vendeur", "Lyon"]));
  await userEvent.click(await screen.findByRole("button", { name: "Retirer le filtre Lyon" }));
  await waitFor(() => expect(search().get("place")).toBeNull());
  expect(search().get("title")).toBe("Vendeur");

  // Back from the other site: one question, and the offer is followed.
  await userEvent.click(screen.getByRole("link", { name: /^Voir sur le site d'origine : Vendeur/ }));
  await userEvent.click(screen.getByRole("button", { name: "Oui, j'ai postulé" }));
  expect(await screen.findByLabelText("Statut de la candidature")).toHaveValue("applied");
  expect(sent(mock, "/api/applications/tracked")).toEqual([expect.objectContaining({ title: "Vendeur", url: "https://jobs.test/9", status: "applied" })]);
});

it("adds an application sent elsewhere, finds it by a word without accent, and removes it", async () => {
  const mock = mockApi({
    "/api/applications/control-center": { applied: 1, waiting: 1, response_rate: 0, followup: 0, found: 0 },
    "/api/applications/followups": { applications: [] },
    "/api/applications/tracked": { result_id: 5, status: "applied" },
    "/api/applications": {
      applications: [entry(4, "Caissier", "applied", { tracked: true }), entry(3, "Serveur", "applied"), entry(2, "Cuisinier", "saved"), entry(1, "Plombier", "applied", { notes: "Vue à la télé" })],
    },
    "/api/company-applications": { applications: [] },
    "/api/me/saved-offers": { offers: [] },
    "/api/meta/options": OPTIONS,
  });
  renderPage(<ApplicationsPage />);
  await userEvent.click(await screen.findByRole("button", { name: "Ajouter une candidature" }));
  await userEvent.type(screen.getByLabelText("Métier"), "Livreur");
  await userEvent.type(screen.getByLabelText("Lien de l'offre (facultatif)"), "jobs.test/1");
  await userEvent.click(screen.getByRole("button", { name: "Ajouter" }));
  await waitFor(() => expect(screen.queryByRole("button", { name: "Ajouter" })).not.toBeInTheDocument());
  expect(sent(mock, "/api/applications/tracked")).toEqual([
    expect.objectContaining({ title: "Livreur", url: "https://jobs.test/1", status: "applied", applied_on: expect.stringMatching(/^\d{4}-\d\d-\d\d$/) }),
  ]);

  expect(screen.queryByText(/score 0/)).not.toBeInTheDocument();
  await userEvent.type(screen.getByLabelText("Chercher dans mes candidatures"), "TELE");
  expect(screen.getByText("Plombier")).toBeInTheDocument();
  expect(screen.queryByText("Caissier")).not.toBeInTheDocument();
  await userEvent.clear(screen.getByLabelText("Chercher dans mes candidatures"));
  await userEvent.selectOptions(screen.getByLabelText("Classer par"), "old");
  expect(screen.getAllByRole("article").map((row) => within(row).getByRole("heading").textContent)).toEqual(["Plombier", "Cuisinier", "Serveur", "Caissier"]);

  await userEvent.click(screen.getByRole("button", { name: "Supprimer" })); // only on the one the candidate added
  await userEvent.click(screen.getByRole("button", { name: "Confirmer la suppression" }));
  await waitFor(() => expect(mock.mock.calls.some(([url, init]) => url === "/api/applications/tracked/4" && init?.method === "DELETE")).toBe(true));
});
