import { screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, expect, it, vi } from "vitest";
import { setToken } from "../api/client";
import { EMPTY_OFFER } from "../api/company";
import { AuthProvider } from "../auth/AuthContext";
import { MessagesPage } from "../components/Chat";
import { VisibilityCard } from "../components/VisibilityCard";
import { mockApi, renderPage } from "../test/utils";
import { MatchingOffersPage } from "./MatchingOffersPage";

afterEach(() => {
  setToken(null);
  vi.unstubAllGlobals();
});

const offer = {
  ...EMPTY_OFFER,
  id: 3,
  title: "Développeur Python",
  description: "Rejoignez notre équipe.",
  city: "Paris",
  status: "published",
  published_at: "2026-12-20T10:00:00Z",
  company: { id: 1, name: "Acme", sector: "Informatique", size: "10-49", city: "Paris", country: "France", website: "", description: "" },
  match: { score: 82, found: ["Python"], missing: ["SQL"], preferred_found: [], preferred_missing: [], missing_languages: [], failed: [], unknown: [] },
};

it("sends the application only after the candidate has read what is shared", async () => {
  let status = "";
  const fetchMock = mockApi({
    "/api/company-offers/3/apply": () => {
      status = "received";
      return { message: "ok" };
    },
    "/api/me/cv-file": { file: { kind: "pdf", uploaded_at: "2026-12-20T10:00:00Z" } },
    "/api/company-offers/3": { ...offer, questions: [], test: null },
    "/api/company-offers": () => ({ offers: [{ ...offer, application_status: status }], applications: [], profile_ready: true, visible: false }),
  });
  const applied = () => fetchMock.mock.calls.some(([url]) => String(url).endsWith("/apply"));
  renderPage(
    <AuthProvider>
      <MatchingOffersPage />
    </AuthProvider>,
  );

  await userEvent.click(await screen.findByRole("button", { name: "Postuler" }));
  expect(screen.getByText(/Acme recevra votre nom, votre e-mail/)).toBeInTheDocument();
  expect(applied()).toBe(false);
  expect(fetchMock.mock.calls.filter(([url]) => String(url).endsWith("/company-offers/3/view"))).toHaveLength(1);

  expect(await screen.findByText(/Votre CV \(PDF\) ajouté le/)).toBeInTheDocument();
  await userEvent.type(screen.getByLabelText(/Message à l'entreprise/), "Disponible en janvier.");
  await userEvent.click(screen.getByRole("radio", { name: "Non, pas encore" }));
  await userEvent.click(screen.getByRole("button", { name: "Envoyer ma candidature" }));
  expect(await screen.findByText("Candidature envoyée")).toBeInTheDocument();
  const sent = fetchMock.mock.calls.find(([url]) => String(url).endsWith("/apply"))![1]!;
  expect(JSON.parse(sent.body as string)).toEqual({ message: "Disponible en janvier.", review: false, answers: { work_permit: "no" } });
});

it("tells the companies where the candidate stands", async () => {
  setToken("token");
  const fetchMock = mockApi({
    "/api/users/me": { id: 1, full_name: "Jane Doe", account_type: "candidate", visible_to_companies: true, search_status: "" },
    "/api/me/search-status": { status: "closed" },
    "/api/me/saved-offers": { offers: [] },
  });
  const scroll = vi.fn();
  Element.prototype.scrollIntoView = scroll;
  renderPage(
    <AuthProvider>
      <VisibilityCard />
    </AuthProvider>,
    "/profil?onglet=recherche#visibilite",
  );
  const button = await screen.findByRole("button", { name: "Pas en recherche" });
  expect(button).toHaveAttribute("aria-pressed", "false");
  await userEvent.click(button);
  expect(await screen.findByText(/Les entreprises ne vous trouvent plus dans leur recherche/)).toBeInTheDocument();
  expect(button).toHaveAttribute("aria-pressed", "true");
  const sent = fetchMock.mock.calls.find(([url]) => url === "/api/me/search-status")![1]!;
  expect(JSON.parse(sent.body as string)).toEqual({ status: "closed" });
  await vi.waitFor(() => expect(scroll).toHaveBeenCalled());
});

it("leads to the applications, the alerts and the visibility, each set in one place", async () => {
  const application = { id: 1, offer_id: 3, title: "Vendeur", company: "Acme", status: "received", created_at: "2026-12-20T10:00:00Z" };
  mockApi({ "/api/company-offers": { offers: [], applications: [application], profile_ready: true, visible: true } });
  renderPage(
    <AuthProvider>
      <MatchingOffersPage />
    </AuthProvider>,
  );
  expect(await screen.findByRole("link", { name: "Mes candidatures auprès des entreprises" })).toHaveAttribute("href", "/candidatures");
  expect(screen.getByRole("link", { name: "Régler mes alertes" })).toHaveAttribute("href", "/alertes");
  expect(screen.getByRole("link", { name: "Être trouvé par les entreprises" })).toHaveAttribute("href", "/profil?onglet=recherche#visibilite");
  expect(screen.queryByRole("checkbox")).toBeNull();
});

it("lets the candidate block a company, but not the other way round", async () => {
  let blocked = false;
  const routes = {
    conversations: () => ({
      conversations: [{ id: 5, name: "Acme", offer_id: null, offer_title: "", blocked, last_body: "Bonjour", last_at: "2026-12-20T10:00:00Z", unread: 0 }],
    }),
    messages: { messages: [{ id: 1, sender: "company", body: "Votre profil nous plaît.", created_at: "2026-12-20T10:00:00Z" }] },
  };
  mockApi({
    "/api/me/company-conversations": routes.conversations,
    "/api/me/company-conversations/5": routes.messages,
    "/api/me/company-conversations/5/block": () => {
      blocked = true;
      return { message: "ok" };
    },
    "/api/company/conversations": routes.conversations,
    "/api/company/conversations/5": routes.messages,
  });
  const { unmount } = renderPage(<AuthProvider><MessagesPage side="candidate" /></AuthProvider>);
  expect(await screen.findByText("Votre profil nous plaît.")).toBeInTheDocument();
  await userEvent.click(screen.getByRole("button", { name: "Bloquer" }));
  expect(await screen.findByText("Cette conversation est bloquée.")).toBeInTheDocument();
  expect(screen.queryByLabelText("Votre message")).toBeNull();
  unmount();

  renderPage(<AuthProvider><MessagesPage side="company" /></AuthProvider>);
  expect(await screen.findByText("Votre profil nous plaît.")).toBeInTheDocument();
  expect(screen.queryByRole("button", { name: /loquer/ })).toBeNull();
});

it("attaches a CV file when none is kept yet", async () => {
  let file: unknown = null;
  const fetchMock = mockApi({
    "/api/me/cv-file": (init?: RequestInit) => {
      if (init?.method === "PUT") file = { kind: "pdf", uploaded_at: "2026-12-20T10:00:00Z" };
      return { file };
    },
    "/api/company-offers": { offers: [offer], applications: [], profile_ready: true, visible: false },
  });
  renderPage(
    <AuthProvider>
      <MatchingOffersPage />
    </AuthProvider>,
  );
  await userEvent.click(await screen.findByRole("button", { name: "Postuler" }));
  expect(await screen.findByText(/pas encore enregistré/)).toBeInTheDocument();
  await userEvent.upload(screen.getByLabelText("Fichier CV"), new File(["%PDF-1.4"], "cv.pdf", { type: "application/pdf" }));
  expect(await screen.findByRole("button", { name: "Voir mon CV" })).toBeInTheDocument();
  const upload = fetchMock.mock.calls.find(([, init]) => init?.method === "PUT")![1]!;
  expect((upload.body as FormData).get("file")).toBeInstanceOf(File);
});
