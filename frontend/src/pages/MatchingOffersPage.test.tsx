import { screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, expect, it, vi } from "vitest";
import { EMPTY_OFFER } from "../api/company";
import { AuthProvider } from "../auth/AuthContext";
import { MessagesPage } from "../components/Chat";
import { mockApi, renderPage } from "../test/utils";
import { MatchingOffersPage } from "./MatchingOffersPage";

afterEach(() => vi.unstubAllGlobals());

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

  await userEvent.click(screen.getByRole("button", { name: "Envoyer ma candidature" }));
  expect(await screen.findByText("Candidature envoyée")).toBeInTheDocument();
  expect(applied()).toBe(true);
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
  const { unmount } = renderPage(<MessagesPage side="candidate" />);
  expect(await screen.findByText("Votre profil nous plaît.")).toBeInTheDocument();
  await userEvent.click(screen.getByRole("button", { name: "Bloquer" }));
  expect(await screen.findByText("Cette conversation est bloquée.")).toBeInTheDocument();
  expect(screen.queryByLabelText("Votre message")).toBeNull();
  unmount();

  renderPage(<MessagesPage side="company" />);
  expect(await screen.findByText("Votre profil nous plaît.")).toBeInTheDocument();
  expect(screen.queryByRole("button", { name: /loquer/ })).toBeNull();
});
