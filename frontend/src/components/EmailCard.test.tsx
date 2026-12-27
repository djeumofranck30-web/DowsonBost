import { screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, expect, it, vi } from "vitest";
import type { User } from "../api/types";
import { mockApi, renderPage } from "../test/utils";
import { EmailCard } from "./EmailCard";

const setUser = vi.fn();
vi.mock("../auth/AuthContext", () => ({ useAuth: () => ({ setUser }) }));
afterEach(() => vi.unstubAllGlobals());

const user = { id: 1, email: "old@example.com", has_password: true } as User;
const renewed = { ...user, email: "new@example.com" };

function setup(changes: Partial<User> = {}) {
  const fetchMock = mockApi({
    "/api/users/me/email": { message: "Un code a été envoyé." },
    "/api/users/me/email/confirm": { message: "Votre adresse a changé.", user: renewed },
  });
  renderPage(<EmailCard user={{ ...user, ...changes }} />);
  return () => fetchMock.mock.calls.map(([url, init]) => [url, JSON.parse(init!.body as string)]);
}

it("asks for the password, then for the code sent to the new address", async () => {
  const sent = setup();
  await userEvent.click(screen.getByText("Adresse e-mail"));
  await userEvent.type(screen.getByLabelText(/Nouvelle adresse e-mail/), "new@example.com");
  await userEvent.type(screen.getByLabelText("Mot de passe"), "Secret123!{Enter}");
  await userEvent.type(await screen.findByLabelText(/Code reçu à new@example.com/), "ABCD2345");
  expect(screen.queryByLabelText(/Code reçu à old@example.com/)).not.toBeInTheDocument();
  await userEvent.click(screen.getByRole("button", { name: "Changer l'adresse" }));
  expect(await screen.findByText("Votre adresse a changé.")).toBeInTheDocument();
  expect(setUser).toHaveBeenCalledWith(renewed);
  expect(sent()).toEqual([
    ["/api/users/me/email", { email: "new@example.com", password: "Secret123!" }],
    ["/api/users/me/email/confirm", { code: "ABCD2345", current_code: "" }],
  ]);
});

it("asks for two codes when the account was opened with Google", async () => {
  const sent = setup({ has_password: false, google_linked: true });
  await userEvent.click(screen.getByText("Adresse e-mail"));
  expect(screen.queryByLabelText("Mot de passe")).not.toBeInTheDocument();
  await userEvent.type(screen.getByLabelText(/Nouvelle adresse e-mail/), "new@example.com{Enter}");
  await userEvent.type(await screen.findByLabelText(/Code reçu à new@example.com/), "AAAA2222");
  await userEvent.type(screen.getByLabelText(/Code reçu à old@example.com/), "BBBB3333{Enter}");
  await waitFor(() => expect(sent()[1]).toEqual(["/api/users/me/email/confirm", { code: "AAAA2222", current_code: "BBBB3333" }]));
});
