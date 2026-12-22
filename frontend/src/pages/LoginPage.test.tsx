import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { afterEach, expect, it, vi } from "vitest";
import { AuthProvider } from "../auth/AuthContext";
import { LoginPage } from "./LoginPage";

function jsonResponse(status: number, body: unknown) {
  return new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });
}

function renderLogin() {
  render(
    <QueryClientProvider client={new QueryClient()}>
      <MemoryRouter initialEntries={["/connexion"]}>
        <AuthProvider>
          <Routes>
            <Route path="/connexion" element={<LoginPage />} />
            <Route path="/" element={<p>Espace candidat</p>} />
          </Routes>
        </AuthProvider>
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

afterEach(() => vi.unstubAllGlobals());

it("stores the token and opens the workspace after a successful login", async () => {
  const fetchMock = vi.fn().mockResolvedValue(
    jsonResponse(200, { access_token: "tok", user: { id: 1, full_name: "Jane", email: "jane@example.com" } }),
  );
  vi.stubGlobal("fetch", fetchMock);
  renderLogin();

  await userEvent.type(screen.getByLabelText("E-mail"), "jane@example.com");
  await userEvent.type(screen.getByLabelText("Mot de passe"), "Secret123!");
  await userEvent.click(screen.getByRole("button", { name: "Se connecter" }));

  expect(await screen.findByText("Espace candidat")).toBeInTheDocument();
  expect(localStorage.getItem("dowsonbost.token")).toBe("tok");
  const [url, init] = fetchMock.mock.calls[0];
  expect(url).toBe("/api/auth/login");
  expect(JSON.parse(init.body)).toEqual({ email: "jane@example.com", password: "Secret123!" });
});

it("shows the backend error message on a refused login", async () => {
  vi.stubGlobal("fetch", vi.fn().mockResolvedValue(jsonResponse(401, { detail: "Mot de passe incorrect." })));
  renderLogin();

  await userEvent.type(screen.getByLabelText("E-mail"), "jane@example.com");
  await userEvent.type(screen.getByLabelText("Mot de passe"), "wrong");
  await userEvent.click(screen.getByRole("button", { name: "Se connecter" }));

  expect(await screen.findByRole("alert")).toHaveTextContent("Mot de passe incorrect.");
  expect(localStorage.getItem("dowsonbost.token")).toBeNull();
});

it("asks for the e-mailed code when the address is not confirmed", async () => {
  const fetchMock = vi
    .fn()
    .mockResolvedValueOnce(jsonResponse(403, { detail: "Un code a été envoyé à jane@example.com." }))
    .mockResolvedValueOnce(jsonResponse(403, { detail: "Code incorrect." }))
    .mockResolvedValueOnce(jsonResponse(200, { access_token: "tok", user: { id: 1, full_name: "Jane" } }));
  vi.stubGlobal("fetch", fetchMock);
  renderLogin();

  await userEvent.type(screen.getByLabelText("E-mail"), "jane@example.com");
  await userEvent.type(screen.getByLabelText("Mot de passe"), "Secret123!");
  await userEvent.click(screen.getByRole("button", { name: "Se connecter" }));

  const field = await screen.findByLabelText(/Code reçu par e-mail/);
  expect(screen.getByText("Un code a été envoyé à jane@example.com.")).toBeInTheDocument();
  await userEvent.type(field, "ZZZZZZZZ");
  await userEvent.click(screen.getByRole("button", { name: "Confirmer" }));
  expect(await screen.findByRole("alert")).toHaveTextContent("Code incorrect.");

  await userEvent.clear(field);
  await userEvent.type(field, "AB23K7NP");
  await userEvent.click(screen.getByRole("button", { name: "Confirmer" }));
  expect(await screen.findByText("Espace candidat")).toBeInTheDocument();
  expect(JSON.parse(fetchMock.mock.calls[2][1].body)).toEqual({
    email: "jane@example.com",
    password: "Secret123!",
    code: "AB23K7NP",
  });
});
