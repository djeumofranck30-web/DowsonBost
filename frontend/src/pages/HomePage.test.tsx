import { screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, expect, it, vi } from "vitest";
import { App } from "../App";
import { setToken } from "../api/client";
import { AuthProvider } from "../auth/AuthContext";
import { mockApi, renderPage } from "../test/utils";

const open = (path = "/") =>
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

it("presents the site to visitors, with both sign-ups", () => {
  mockApi({});
  open();
  expect(screen.getByRole("heading", { level: 1 })).toHaveTextContent("Le bon poste");
  expect(screen.getByRole("link", { name: "Créer un compte" })).toHaveAttribute("href", "/inscription");
  expect(screen.getByRole("link", { name: "Je recrute" })).toHaveAttribute("href", "/inscription-entreprise");
  expect(screen.getByRole("link", { name: "Se connecter" })).toHaveAttribute("href", "/connexion");
  expect(screen.getByRole("link", { name: "Mentions légales" })).toBeInTheDocument();
});

it("loads no video before play, and switches to the company one", async () => {
  mockApi({});
  const { container } = open();
  const video = () => container.querySelector("video")!;
  expect(video()).toHaveAttribute("preload", "none");
  expect(video().src).toContain("candidat");
  await userEvent.click(screen.getByRole("button", { name: "Je recrute" }));
  expect(video().src).toContain("entreprise");
});

it("still asks to sign in on a private page", async () => {
  mockApi({});
  open("/candidatures");
  expect(await screen.findByRole("heading", { name: "Connexion" })).toBeInTheDocument();
});

it("opens the personal home page once signed in", async () => {
  setToken("token");
  mockApi({ "/api/users/me": { id: 1, full_name: "Jane Doe", account_type: "candidate" } });
  open();
  await waitFor(() => expect(screen.getByText("Se déconnecter")).toBeInTheDocument());
  expect(screen.queryByText(/sans éplucher/)).not.toBeInTheDocument();
});
