import { screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, expect, it, vi } from "vitest";
import { App } from "../App";
import { setToken } from "../api/client";
import { AuthProvider } from "../auth/AuthContext";
import { mockApi, renderPage } from "../test/utils";

const open = (path: string) =>
  renderPage(
    <AuthProvider>
      <App />
    </AuthProvider>,
    path,
  );
const signIn = (home: object) => {
  setToken("token");
  return mockApi({
    "/api/users/me": { id: 5, full_name: "Nora Petit", account_type: "school" },
    "/api/school": { school: { name: "CFA des Ateliers", status: "approved" }, code: "abc", students: 0, found: 0, named: [], support_unread: 0 },
    "/api/recommendations": { name: "CFA des Ateliers", kind: "school", code: "r1", recommended: [], ...home },
  });
};

afterEach(() => {
  setToken(null);
  vi.unstubAllGlobals();
});

it("writes a message for the one it goes to, and opens it in the mailbox of the sender", async () => {
  signIn({ recommended: [{ name: "Acme", kind: "company", approved: true, created_at: "2026-12-20T10:00:00Z" }] });
  open("/recommander");
  const message = await screen.findByLabelText(/^Votre message/);
  expect(message).toHaveDisplayValue(/déposer vos offres/);
  await userEvent.click(screen.getByRole("button", { name: "Une école ou un CFA" }));
  expect(message).toHaveDisplayValue(/inviter vos élèves/);
  await userEvent.type(message, " À bientôt & merci");
  const mail = new URL(screen.getByRole("link", { name: "Ouvrir dans ma messagerie" }).getAttribute("href")!);
  expect(mail.pathname).toBe(""); // the sender chooses the address
  expect(mail.searchParams.get("subject")).toBe("CFA des Ateliers vous recommande DowsonBost");
  expect(mail.searchParams.get("body")).toContain(`${window.location.origin}/recommandation#r1`);
  expect(mail.searchParams.get("body")).toMatch(/À bientôt & merci$/);
  expect(screen.getByText("Acme").closest("li")).toHaveTextContent("Compte validé");
});

it("gives no link before the approval", async () => {
  signIn({ code: "" });
  open("/recommander");
  expect(await screen.findByText(/Votre lien apparaîtra ici/)).toBeInTheDocument();
  expect(screen.queryByLabelText(/^Votre message/)).not.toBeInTheDocument();
});

it("brings a visitor to the sign-up, which tells who recommended the site and sends the code", async () => {
  const mock = mockApi({
    "/api/auth/recommendation": { name: "Acme", kind: "company" },
    "/api/auth/register-school": { message: "" },
  });
  open("/recommandation#r1");
  expect(await screen.findByRole("heading", { name: "Acme vous recommande DowsonBost" })).toBeInTheDocument();
  await userEvent.click(screen.getByRole("link", { name: "Créer un espace école ou CFA" }));
  expect(await screen.findByText(/^Recommandé par Acme/)).toBeInTheDocument();
  for (const field of screen.getAllByRole<HTMLInputElement>("textbox")) {
    if (field.required) await userEvent.type(field, field.type === "email" ? "a@b.fr" : "73282932000074");
  }
  await userEvent.type(screen.getByLabelText(/^Mot de passe/), "Secret123!");
  await userEvent.click(screen.getByRole("button", { name: "Créer mon compte" }));
  await waitFor(() => {
    const call = mock.mock.calls.find(([url]) => url === "/api/auth/register-school");
    expect(JSON.parse(String(call?.[1]?.body)).recommended_by).toBe("r1");
  });
});
