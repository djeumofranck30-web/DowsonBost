import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, expect, it, vi } from "vitest";
import { AuthProvider } from "../auth/AuthContext";
import { mockApi, renderPage } from "../test/utils";
import { SupportPage } from "./SupportPage";

afterEach(() => vi.unstubAllGlobals());

const request = {
  id: 4,
  created_at: "2026-12-20T10:00:00Z",
  last_body: "Bonjour",
  last_at: "2026-12-20T11:00:00Z",
  last_role: "admin",
  unread: 1,
  subject: "Mon CV est mal lu",
  category: "cv",
  status: "answered",
  has_messages: true,
};

function open(conversations: object[], more: Parameters<typeof mockApi>[0] = {}) {
  const fetchMock = mockApi({
    "/api/meta/features": { closed: [] },
    "/api/api/support/conversations": { conversations },
    "/api/api/support/messages": (init?: RequestInit) =>
      init?.method === "POST"
        ? { message: "ok", item: {} }
        : {
            messages: [
              { id: 1, conversation_id: 4, sender_role: "admin", body: "Bonjour, comment puis-je aider ?", created_at: "2026-12-20T10:00:00Z", read_at: null },
            ],
          },
    "/api/me/workspace": {},
    ...more,
  });
  renderPage(
    <AuthProvider>
      <SupportPage />
    </AuthProvider>,
  );
  return (url: string) => {
    const sent = fetchMock.mock.calls.find(([called, init]) => called === url && init?.method === "POST");
    return sent && JSON.parse(sent[1]!.body as string);
  };
}

it("shows the thread and sends a message in the open request", async () => {
  const sent = open([request]);
  expect(await screen.findByText("Bonjour, comment puis-je aider ?")).toBeInTheDocument();
  expect(within(screen.getByRole("list", { name: "Suivi de la demande" })).getByText("Répondue")).toHaveAttribute("aria-current", "step");
  await userEvent.type(screen.getByLabelText("Votre message"), "Mon analyse bloque");
  await userEvent.click(screen.getByRole("button", { name: "Envoyer" }));
  expect(sent("/api/api/support/messages")).toEqual({ body: "Mon analyse bloque", conversation_id: 4 });
});

it("says whether the answer solved the problem", async () => {
  const sent = open([request], { "/api/api/support/requests/4/solved": { conversation: request } });
  await userEvent.click(await screen.findByRole("button", { name: "C'est réglé" }));
  expect(sent("/api/api/support/requests/4/solved")).toEqual({ solved: true });
});

it("finds an answer whatever the accents, or keeps the question for the team", async () => {
  const sent = open([], { "/api/api/support/requests": { conversation: { ...request, id: 9 } } });
  await screen.findByText("Aucune demande pour le moment.");
  const search = screen.getByLabelText("Votre question");
  await userEvent.type(search, "SUPPRIMER compte");
  expect(screen.getAllByRole("group")).toHaveLength(1);
  expect(screen.getByText("Comment supprimer mon compte ou recevoir mes données ?")).toBeInTheDocument();

  await userEvent.clear(search);
  await userEvent.type(search, "Facture introuvable");
  await userEvent.click(screen.getByRole("button", { name: "Écrire à l'équipe" }));
  expect(screen.getByLabelText("En quelques mots")).toHaveValue("Facture introuvable");
  await waitFor(() => expect(screen.getByLabelText("Sujet")).toHaveFocus());
  await userEvent.selectOptions(screen.getByLabelText("Sujet"), "Autre sujet");
  await userEvent.type(screen.getByLabelText(/^Votre message/), "Où est-elle ?");
  await userEvent.click(screen.getByRole("button", { name: "Envoyer ma demande" }));
  expect(sent("/api/api/support/requests")).toEqual({ subject: "Facture introuvable", category: "other", body: "Où est-elle ?" });
});
