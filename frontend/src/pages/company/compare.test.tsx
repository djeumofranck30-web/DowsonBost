import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, expect, it, vi } from "vitest";
import { App } from "../../App";
import { setToken } from "../../api/client";
import { AuthProvider } from "../../auth/AuthContext";
import { CompanyApplications } from "../../components/CompanyApplications";
import { CompanyReviews } from "../../components/CompanyReviews";
import type { MyApplication } from "../../api/company";
import { mockApi, renderPage } from "../../test/utils";

const one = (id: number, name: string, score: number) => ({
  id, offer_id: 7, offer_title: "Assistant", candidate_id: id + 100, name, status: "received", score, seen: true, created_at: "2026-12-20T10:00:00Z", parts: { skills: score },
});
const PEOPLE = [one(1, "Camille Durand", 90), one(2, "Emma Leroy", 80), one(3, "Karim Haddad", 70)];
const SKILLS = [["Excel", "yes", "yes", "yes"], ["Sage", "yes", "no", "yes"]];

afterEach(() => {
  setToken(null);
  vi.unstubAllGlobals();
});

function open(path: string) {
  setToken("token");
  const fetchMock = vi.fn();
  const api = mockApi({
    "/api/users/me": { id: 5, company_id: 5, full_name: "Marie", account_type: "company" },
    "/api/company/offers/7": { id: 7, title: "Assistant", status: "published", description: "", required_skills: [], preferred_skills: [], languages: [], certifications: [], min_diploma: "none", city: "", region: "", country: "", contract_type: "", work_mode: "" },
    "/api/company/offers/7/applications": { applications: PEOPLE },
    "/api/company/offers/7/candidates": { candidates: [] },
    "/api/company": { company: { status: "approved", posts: [] }, offers: [] },
  });
  // The answer depends on the applications asked for.
  vi.stubGlobal("fetch", (url: string, init?: RequestInit) => {
    fetchMock(url, init);
    if (!url.startsWith("/api/company/offers/7/compare")) return api(url, init);
    const places = new URL(url, "http://x").searchParams.getAll("ids").map((id) => PEOPLE.findIndex((person) => person.id === Number(id)));
    const criteria = SKILLS.map(([name, ...states]) => ({ kind: "skill", name, states: places.map((place) => states[place]) }));
    return Promise.resolve(new Response(JSON.stringify({ candidates: places.map((place) => PEOPLE[place]), criteria, answers: [] })));
  });
  renderPage(<AuthProvider><App /></AuthProvider>, path);
  return fetchMock;
}

it("ticks candidates, then puts them side by side", async () => {
  open("/offres/7");
  await userEvent.click(await screen.findByRole("button", { name: "Comparer des candidatures" }));
  await userEvent.click(screen.getByLabelText("Comparer Emma Leroy"));
  expect(screen.getByRole("button", { name: "Comparer (1)" })).toBeDisabled();
  await userEvent.click(screen.getByLabelText("Comparer Camille Durand"));
  await userEvent.click(screen.getByRole("button", { name: "Comparer (2)" }));
  const table = within(await screen.findByRole("table"));
  expect(table.getAllByRole("columnheader").slice(0, 2).map((head) => head.querySelector(".compare-name")?.textContent)).toEqual(["Emma Leroy", "Camille Durand"]);
});

it("keeps the differences only, hides the names and takes someone out", async () => {
  const fetchMock = open("/offres/7/comparer?ids=1&ids=2&ids=3");
  const sage = await screen.findByRole("row", { name: /^Sage/ });
  expect(within(sage).getAllByRole("cell").map((cell) => cell.textContent)).toEqual(["Oui", "Non trouvé", "Oui"]);
  await userEvent.click(screen.getByRole("button", { name: "Seulement les différences" }));
  expect(screen.queryByRole("row", { name: /^Excel/ })).not.toBeInTheDocument();
  await userEvent.click(screen.getByLabelText(/Masquer les noms/));
  expect(screen.queryByText("Emma Leroy")).not.toBeInTheDocument();
  await userEvent.click(screen.getByRole("button", { name: "Retirer Candidature B de la comparaison" }));
  await waitFor(() => expect(fetchMock.mock.calls.some(([url]) => url === "/api/company/offers/7/compare?ids=1&ids=3")).toBe(true));
  // Two are left: nobody else can be taken out.
  await waitFor(() => expect(screen.queryByRole("button", { name: /de la comparaison/ })).not.toBeInTheDocument());
});

it("lets a candidate say how the recruitment went", async () => {
  const application: MyApplication = { id: 4, offer_id: 7, status: "rejected", created_at: "2026-12-01T10:00:00Z", title: "Menuisier", company: "Atelier Rivoire", company_id: 5, can_review: true, review: null };
  const fetchMock = mockApi({ "/api/me/reviews/5": { applications: [] } });
  renderPage(<CompanyApplications applications={[application]} />);
  await userEvent.click(screen.getByRole("button", { name: /Comment s'est passé/ }));
  for (const [question, note] of [["L'offre décrivait-elle bien le poste ?", "4"], ["Avez-vous eu une réponse assez vite ?", "2"], ["Avez-vous été bien accueilli et respecté ?", "5"]]) {
    await userEvent.click(within(screen.getByRole("group", { name: question })).getByRole("radio", { name: `${note} sur 5` }));
  }
  await userEvent.click(screen.getByRole("button", { name: "Donner mon avis" }));
  await waitFor(() => expect(fetchMock.mock.calls[0][1]?.body).toBe(JSON.stringify({ clarity: 4, speed: 2, respect: 5, comment: "" })));
});

it("shows reviews on the page of the company once there are enough", async () => {
  const review = { id: 9, average: 4.3, comment: "Offre claire.", reply: "Merci !", month: "2026-12" };
  mockApi({ "/api/companies/5/reviews": { count: 3, least: 3, average: 4.1, notes: { clarity: 4.4, speed: 3.4, respect: 4.6 }, reviews: [review] }, "/api/companies/6/reviews": { count: 0, least: 3, average: null, notes: {}, reviews: [] } });
  renderPage(<AuthProvider><CompanyReviews id={6} name="Vide" owner={false} /><CompanyReviews id={5} name="Atelier Rivoire" owner={false} /></AuthProvider>);
  expect(await screen.findByText("Un candidat, décembre 2026")).toBeInTheDocument();
  expect(screen.getAllByRole("heading")).toHaveLength(1);
  expect(screen.getByText("Réponse de Atelier Rivoire : Merci !")).toBeInTheDocument();
  expect(screen.getByRole("button", { name: "Signaler cet avis" })).toBeInTheDocument();
});
