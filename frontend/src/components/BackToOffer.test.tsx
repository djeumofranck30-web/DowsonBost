import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { App } from "../App";
import { EMPTY_OFFER, offerPath } from "../api/company";
import { setToken } from "../api/client";
import type { AnalysisJob } from "../api/types";
import { AuthProvider } from "../auth/AuthContext";
import { keepPendingCv } from "../lib/pendingCv";
import { keepWaitingOffer, waitingOfferOf } from "../lib/waitingOffer";
import { mockApi, renderPage } from "../test/utils";
import { ElsewhereCard } from "./ElsewhereCard";
import { Notices } from "./Notices";

const EMAIL = "jane@example.com";
const USER = {
  id: 1,
  email: EMAIL,
  full_name: "Jane Doe",
  account_type: "candidate",
  onboarded: true,
  target_job_title: "Mécanicienne",
  contract_type: "CDI",
  contract_types: ["CDI"],
  experience_level: "confirme",
  selected_countries: ["France"],
  admin_regions: ["Auvergne-Rhône-Alpes"],
  selected_departments: [{ code: "69", name: "Rhône" }],
  all_cities: true,
};
const company = { id: 12, name: "Atelier Nova", sector: "", size: "", city: "Lyon", country: "France", website: "", description: "", logo: "" };
const OFFER = { ...EMPTY_OFFER, id: 3, title: "Mécanicien vélo", city: "Lyon", description: "Réparer des vélos.", published_at: "2026-12-20T10:00:00Z" };
const MATCH = { score: 20, found: [], missing: [], preferred_found: [], preferred_missing: [], missing_languages: [], failed: [], unknown: [] };

function site(canApply: boolean) {
  let job: Partial<AnalysisJob> | null = null;
  let ready = false;
  return mockApi({
    "/api/users/me": USER,
    "/api/public-offers/3": { offer: OFFER, company },
    "/api/company-offers": () => ({ offers: [], applications: [], profile_ready: ready }),
    "/api/company-offers/3": () => ({
      ...OFFER,
      company,
      match: MATCH,
      application_status: "",
      invited: false,
      profile_ready: ready,
      can_apply: canApply,
      questions: [],
      test: { questions: 0, minutes: 0 },
    }),
    "/api/me/saved-offers": { offers: [] },
    "/api/me/cv": { document: null },
    "/api/me/cv-file": { file: null },
    "/api/meta/analysis": { providers: [{ value: "all", label: "Tous" }], default_provider: "all", depths: [], default_depth: "standard", max_pdf_mb: 10 },
    "/api/analysis-jobs/latest": () => ({ job }),
    "/api/analysis-jobs/upload": () => {
      job = { id: 5, status: "completed", analysis_id: 9, progress_percent: 100, progress_label: "" };
      ready = true;
      return { job_id: 5, error: "" };
    },
  });
}

const openOffer = () =>
  renderPage(
    <AuthProvider>
      <App />
    </AuthProvider>,
    offerPath(OFFER),
  );

beforeEach(() => {
  sessionStorage.clear();
  vi.stubGlobal("scrollTo", vi.fn(async () => undefined));
  setToken("token");
  keepPendingCv(EMAIL, new File(["cv"], "cv-jane.pdf", { type: "application/pdf" }));
});
afterEach(() => {
  setToken(null);
  sessionStorage.clear();
  keepPendingCv("", null);
  vi.unstubAllGlobals();
});

it.each([
  ["can apply", true, "Postuler"],
  ["has a score too low", false, "Demander un avis humain"],
])("comes back to the offer once the CV is analysed, when the candidate %s", async (_, canApply, button) => {
  site(canApply);
  openOffer();
  await userEvent.click(await screen.findByRole("link", { name: "Analyser mon CV" }));
  expect(await screen.findByText(/Vous reviendrez à votre offre « Mécanicien vélo »/)).toBeInTheDocument();
  await screen.findByRole("option", { name: "Tous" });
  await userEvent.click(screen.getByRole("button", { name: "Lancer l'analyse" }));

  expect(await screen.findByText(/Voici l'offre que vous aviez choisie/)).toBeInTheDocument();
  expect(await screen.findByRole("heading", { level: 1, name: "Mécanicien vélo" })).toBeInTheDocument();
  expect(await screen.findByRole("button", { name: button })).toBeInTheDocument();
  expect(screen.getByRole("link", { name: "Voir mes autres offres" })).toHaveAttribute("href", "/analyse/9");
  expect(waitingOfferOf(1)).toBeNull(); // the next analysis opens its own results
});

it("lets the candidate choose the results instead", async () => {
  site(true);
  openOffer();
  await userEvent.click(await screen.findByRole("link", { name: "Analyser mon CV" }));
  await userEvent.click(await screen.findByRole("button", { name: "Voir plutôt toutes mes offres" }));
  expect(screen.queryByText(/Vous reviendrez à votre offre/)).not.toBeInTheDocument();
  expect(waitingOfferOf(1)).toBeNull();
});

it("asks for the CV before applying to an offer of another site, and finds that offer again", async () => {
  mockApi({ "/api/users/me": USER, "/api/me/cv": { document: null } });
  const offer = { title: "Vendeur (H/F)", company: "Acme", location: "Lyon (69)", url: "https://acme.example/1", source: "Site carrière", published_at: "" };
  renderPage(
    <AuthProvider>
      <ElsewhereCard offer={offer} />
    </AuthProvider>,
  );
  await userEvent.click(await screen.findByRole("link", { name: "Analyser mon CV" }));
  expect(screen.queryByRole("button", { name: "Postuler automatiquement" })).not.toBeInTheDocument();
  const back = new URL(waitingOfferOf(1)!.path, "https://site.test");
  expect([back.pathname, back.hash]).toEqual(["/emplois", "#offres"]);
  expect(Object.fromEntries(back.searchParams)).toEqual({ title: "Vendeur (H/F)", company: "Acme", place: "Lyon (69)" });
});

it("leads back to the offer from another page, only for the analysis started for it", async () => {
  mockApi({ "/api/users/me": USER });
  keepWaitingOffer({ user: 1, path: "/offres/3", title: "Mécanicien vélo", job: 5 });
  const page = (id: number, status: string) => (
    <QueryClientProvider client={client}>
      <MemoryRouter initialEntries={["/profil"]}>
        <AuthProvider>
          <Notices job={{ id, status, analysis_id: 9 } as AnalysisJob} />
        </AuthProvider>
      </MemoryRouter>
    </QueryClientProvider>
  );
  const client = new QueryClient();
  const { rerender } = render(page(5, "running"));
  await waitFor(() => expect(fetch).toHaveBeenCalled());
  await new Promise((done) => setTimeout(done, 20)); // the account is known
  rerender(page(5, "completed"));
  expect(await screen.findByRole("link", { name: "Revenir à mon offre" })).toHaveAttribute("href", "/offres/3");

  rerender(page(6, "running"));
  rerender(page(6, "completed"));
  expect(await screen.findByRole("link", { name: "Voir les offres" })).toHaveAttribute("href", "/analyse/9");
});

it("stays quiet on the offer itself, which already says that the analysis is over", async () => {
  mockApi({ "/api/users/me": USER });
  const client = new QueryClient();
  const page = (status: string) => (
    <QueryClientProvider client={client}>
      <MemoryRouter initialEntries={[{ pathname: "/offres/3", state: { analysed: true, analysisId: 9 } }]}>
        <AuthProvider>
          <Notices job={{ id: 5, status, analysis_id: 9 } as AnalysisJob} />
        </AuthProvider>
      </MemoryRouter>
    </QueryClientProvider>
  );
  const { rerender } = render(page("running"));
  rerender(page("completed"));
  expect(screen.queryByText("Votre analyse est terminée.")).not.toBeInTheDocument();
});

it("never leads another account back to it", () => {
  keepWaitingOffer({ user: 1, path: "/offres/3", title: "Mécanicien vélo" });
  expect(waitingOfferOf(2)).toBeNull();
});
