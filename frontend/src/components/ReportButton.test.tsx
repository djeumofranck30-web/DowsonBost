import { screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, expect, it, vi } from "vitest";
import { App } from "../App";
import { setToken } from "../api/client";
import { EMPTY_OFFER } from "../api/company";
import { AuthProvider } from "../auth/AuthContext";
import { mockApi, renderPage } from "../test/utils";
import { Chat } from "./Chat";

const company = { id: 12, name: "Atelier Nova", sector: "Informatique", size: "10-49", city: "Lyon", country: "France", website: "", description: "", logo: "" };
const OFFER = { offer: { ...EMPTY_OFFER, id: 3, title: "Mécanicien", description: "Réparer.", published_at: "2026-12-20T10:00:00Z" }, company };

afterEach(() => {
  setToken(null);
  vi.unstubAllGlobals();
});

it("lets a visitor report an offer", async () => {
  const fetchMock = mockApi({ "/api/public-offers/3": OFFER, "/api/reports": { reference: "ABCD2345" } });
  renderPage(<AuthProvider><App /></AuthProvider>, "/emplois/3");
  await userEvent.click(await screen.findByRole("button", { name: "Signaler cette offre" }));
  await userEvent.selectOptions(screen.getByLabelText("Quel est le problème ?"), "Arnaque ou fausse offre");
  await userEvent.type(screen.getByLabelText(/Expliquez/), "On me demande de payer.");
  await userEvent.type(screen.getByLabelText("Votre nom"), "Paul Roy");
  await userEvent.type(screen.getByLabelText(/Votre e-mail/), "paul@example.com");
  await userEvent.click(screen.getByRole("checkbox", { hidden: true, name: /bonne foi/ }));
  await userEvent.click(screen.getByText("Envoyer le signalement"));
  expect(await screen.findByText(/ABCD2345/)).toBeInTheDocument();
  const [, init] = fetchMock.mock.calls.find(([url]) => url === "/api/reports")!;
  expect(JSON.parse(String(init?.body))).toEqual({
    kind: "offer", target_id: "3", reason: "scam", details: "On me demande de payer.", name: "Paul Roy", email: "paul@example.com", good_faith: true,
  });
});

it("asks for no name to report the abuse of a child", async () => {
  mockApi({ "/api/public-offers/3": OFFER });
  renderPage(<AuthProvider><App /></AuthProvider>, "/emplois/3");
  await userEvent.click(await screen.findByRole("button", { name: "Signaler cette offre" }));
  expect(screen.getByLabelText("Votre nom")).toBeRequired();
  await userEvent.selectOptions(screen.getByLabelText("Quel est le problème ?"), "Contenu sexuel impliquant un mineur");
  expect(screen.getByLabelText("Votre nom")).not.toBeRequired();
});

it("offers to report the messages received only, and not those already removed", async () => {
  setToken("tok");
  const list = [{ id: 1, name: "Atelier Nova", offer_id: null, offer_title: "", blocked: false, last_body: "Bonjour", last_at: "", unread: 0 }];
  const at = "2026-12-20T10:00:00Z";
  const messages = [
    { id: 7, sender: "company", body: "Payez d'abord.", created_at: at, removed: false },
    { id: 8, sender: "company", body: "Message retiré par l'administrateur.", created_at: at, removed: true },
    { id: 9, sender: "candidate", body: "Non merci.", created_at: at, removed: false },
  ];
  const report = vi.fn(() => ({ reference: "WXYZ6789" }));
  mockApi({
    "/api/users/me": { id: 5, full_name: "Jeanne Martin", email: "jeanne@example.com", account_type: "candidate" },
    "/api/me/company-conversations": { conversations: list }, "/api/me/company-conversations/1": { messages }, "/api/reports": report,
  });
  renderPage(<AuthProvider><Chat side="candidate" /></AuthProvider>);
  const button = await screen.findByRole("button", { name: "Signaler ce message" });
  await userEvent.click(button);
  expect(screen.queryByLabelText("Votre nom")).not.toBeInTheDocument();
  expect(report).not.toHaveBeenCalled();
});

it("shows the publication rules to everybody", async () => {
  mockApi({ "/api/meta/legal": { contact_email: "contact@example.com" } });
  renderPage(<AuthProvider><App /></AuthProvider>, "/regles");
  expect(await screen.findByRole("heading", { name: "Règles de publication" })).toBeInTheDocument();
  expect((await screen.findAllByRole("link", { name: "contact@example.com" }))[0]).toHaveAttribute("href", "mailto:contact@example.com");
});
