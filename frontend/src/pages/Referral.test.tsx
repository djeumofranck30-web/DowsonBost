import { fireEvent, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, expect, it, vi } from "vitest";
import { App } from "../App";
import { setToken } from "../api/client";
import { AuthProvider } from "../auth/AuthContext";
import { mockApi, renderPage } from "../test/utils";

const open = (path: string) => renderPage(<AuthProvider><App /></AuthProvider>, path);

afterEach(() => {
  setToken(null);
  sessionStorage.clear();
  vi.unstubAllGlobals();
});

it("gives a message to send, the badges, and announces a new friend once", async () => {
  setToken("token");
  const fetchMock = mockApi({
    "/api/users/me": { id: 1, full_name: "Jeanne Martin", account_type: "candidate" },
    "/api/me/workspace": { analyses: [], support_unread: 0, latest_job: null },
    "/api/me/referrals": { code: "abc", count: 2, news: 1, friends: [{ name: "Paul", confirmed: true, created_at: "2026-12-20T10:00:00Z" }, { name: "", confirmed: false, created_at: "2026-12-19T10:00:00Z" }] },
    "/api/me/referrals/seen": { ok: true },
  });
  open("/parrainage");
  expect(await screen.findByText("Un ami vient de vous rejoindre. Merci !")).toBeInTheDocument();
  await waitFor(() => expect(fetchMock.mock.calls.filter(([url]) => url === "/api/me/referrals/seen")).toHaveLength(1));
  expect(screen.getByText("Encore 1 ami pour le badge « Bon camarade ».")).toBeInTheDocument();
  expect(screen.getByText("Paul")).toBeInTheDocument();
  expect(screen.getByText("doit encore confirmer son e-mail")).toBeInTheDocument();
  const message = new URL(screen.getByRole("link", { name: /WhatsApp/ }).getAttribute("href")!).searchParams.get("text");
  expect(message).toContain(`${window.location.origin}/invitation#abc`);
  expect(message).toMatch(/Jeanne$/);
});

const visitor = () => mockApi({ "/api/auth/referral": { name: "Jeanne" }, "/api/auth/register": { message: "" }, "/api/auth/login": { access_token: "t", user: { id: 2, full_name: "Paul", account_type: "candidate" } } });

async function signUp() {
  await userEvent.type(await screen.findByLabelText("Nom complet"), "Paul Durand");
  await userEvent.type(screen.getByLabelText("E-mail"), "paul@example.com");
  fireEvent.change(screen.getByLabelText("Date de naissance"), { target: { value: "1995-04-12" } });
  await userEvent.type(screen.getByLabelText(/Mot de passe/), "Secret123!");
  await userEvent.click(screen.getByRole("button", { name: "Créer mon compte" }));
}

it.each([["Créer mon compte", "abc"], ["M'inscrire sans le lui dire", undefined]])("signs up from the link of a friend: %s", async (choice, code) => {
  const fetchMock = visitor();
  open("/invitation#abc");
  expect(await screen.findByRole("heading", { name: "Jeanne vous invite sur DowsonBost" })).toBeInTheDocument();
  expect(screen.getByText(/Jeanne verra seulement votre prénom/)).toBeInTheDocument();
  await userEvent.click(screen.getByRole("button", { name: choice }));
  await signUp();
  await waitFor(() => {
    const call = fetchMock.mock.calls.find(([url]) => url === "/api/auth/register");
    expect(JSON.parse(String(call?.[1]?.body)).invited_by).toBe(code);
  });
});
