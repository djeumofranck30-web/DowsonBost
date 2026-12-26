import { screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, expect, it, vi } from "vitest";
import { App } from "../App";
import { companyPath, EMPTY_OFFER } from "../api/company";
import { setToken } from "../api/client";
import { AuthProvider } from "../auth/AuthContext";
import { mockApi, renderPage } from "../test/utils";
import { EMPTY_COMPANY } from "./company/CompanyFields";

const PAGE = {
  company: {
    id: 12, name: "Atelier Nova", sector: "Informatique", size: "10-49", city: "Lyon", country: "France", website: "https://nova.example",
    description: "Nous réparons des vélos.", logo: "", banner: "ban1", photos: ["p1", "p2"],
    culture: "", commitment_social: "", commitment_environment: "", commitment_diversity: "", commitment_wellbeing: "", video: null, posts: [],
  },
  offers: [
    { ...EMPTY_OFFER, id: 3, title: "Mécanicien", city: "Lyon", description: "Réparer.", published_at: "2026-12-20T10:00:00Z" },
    { ...EMPTY_OFFER, id: 4, title: "Comptable", city: "Lyon", description: "Compter.", published_at: "2026-12-20T10:00:00Z" },
  ],
  online: true,
};
const open = (path = "/entreprises/12-atelier-nova") =>
  renderPage(
    <AuthProvider>
      <App />
    </AuthProvider>,
    path,
  );

afterEach(() => {
  setToken(null);
  vi.unstubAllGlobals();
});

it("gives readable addresses", () => {
  expect(companyPath({ id: 12, name: "Café & Crème " })).toBe("/entreprises/12-cafe-creme");
  expect(companyPath({ id: 12, name: "北京" })).toBe("/entreprises/12");
});

it("shows the page of a company to a visitor", async () => {
  const fetchMock = mockApi({ "/api/companies/12": PAGE });
  open();
  expect(await screen.findByRole("heading", { level: 1, name: "Atelier Nova" })).toBeInTheDocument();
  expect(document.title).toBe("Atelier Nova · DowsonBost");
  expect(screen.getByText("Nous réparons des vélos.")).toBeInTheDocument();
  expect(screen.getByRole("heading", { name: "Offres en cours (2)" })).toBeInTheDocument();
  expect(screen.getAllByRole("link", { name: "Créer un compte pour postuler" })[0]).toHaveAttribute("href", "/inscription");
  expect(fetchMock.mock.calls.some(([url]) => url === "/api/company-offers")).toBe(false);

  await userEvent.click(screen.getByRole("button", { name: "Agrandir la photo 2" }));
  expect(screen.getByAltText("Photo 2")).toHaveAttribute("src", "/api/company-images/p2");
  await userEvent.click(screen.getByText("Suivante"));
  expect(screen.getByAltText("Photo 1")).toBeInTheDocument();
  await userEvent.click(screen.getByText("Fermer"));
  expect(screen.queryByAltText("Photo 1")).not.toBeInTheDocument();
});

it("says so when the page is not online", async () => {
  mockApi({});
  open("/entreprises/99");
  expect(await screen.findByRole("alert", undefined, { timeout: 3000 })).toBeInTheDocument();
});

it("lets a candidate open or keep every offer", async () => {
  setToken("token");
  mockApi({
    "/api/users/me": { id: 1, full_name: "Jane Doe", account_type: "candidate" },
    "/api/companies/12": PAGE,
    "/api/company-offers": { offers: [{ ...PAGE.offers[0], company: PAGE.company }], applications: [] },
    "/api/me/saved-offers": { offers: [] },
  });
  open();
  const links = await screen.findAllByRole("link", { name: "Postuler" });
  expect(links.map((link) => link.getAttribute("href"))).toEqual(["/offres/3", "/offres/4"]); // the second one does not match: its page says why
  expect(await screen.findByRole("button", { name: "Enregistrer : Comptable" })).toBeInTheDocument();
});

it("previews the page for its company, and takes several photos at once", async () => {
  setToken("token");
  const fetchMock = mockApi({
    "/api/users/me": { id: 12, full_name: "Rita", account_type: "company" },
    "/api/company/team": { members: [], invitations: [] },
    "/api/company/page": { ...PAGE, offers: [], online: false },
    "/api/company": { company: { ...EMPTY_COMPANY, ...PAGE.company, user_id: 12, status: "pending", page_views: 5, followers: 2 }, offers: [], unread: 0, support_unread: 0 },
    "/api/company/photos": { photos: [] },
  });
  open();
  expect(await screen.findByText(/vous seul voyez cette page/)).toBeInTheDocument();
  expect(screen.queryByRole("button", { name: "Partager la page" })).not.toBeInTheDocument();
  await userEvent.click(screen.getByRole("link", { name: "Modifier ma page" }));

  const files = ["a.png", "b.png"].map((name) => new File(["x"], name, { type: "image/png" }));
  await userEvent.upload(await screen.findByLabelText("Choisir des photos"), files);
  const sent = (method: string) => fetchMock.mock.calls.filter(([url, init]) => url.startsWith("/api/company/photos") && init?.method === method);
  await waitFor(() => expect(sent("POST")).toHaveLength(2));
  await userEvent.click(screen.getByRole("button", { name: "Retirer la photo 1" }));
  await waitFor(() => expect(sent("DELETE").map(([url]) => url)).toEqual(["/api/company/photos/p1"]));
});
