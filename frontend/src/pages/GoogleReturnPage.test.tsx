import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { StrictMode } from "react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { App } from "../App";
import { AuthProvider } from "../auth/AuthContext";
import { mockApi } from "../test/utils";

const JANE = { ticket: "proof", email: "jane@gmail.com", full_name: "Jane Doe" };
const SESSION = { access_token: "tok", user: { id: 1, full_name: "Jane Doe", email: "jane@gmail.com", account_type: "company" } };

function open(path: string) {
  render(
    <StrictMode>
      <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
        <MemoryRouter initialEntries={[path]}>
          <AuthProvider>
            <App />
          </AuthProvider>
        </MemoryRouter>
      </QueryClientProvider>
    </StrictMode>,
  );
}

const bodies = (fetchMock: ReturnType<typeof mockApi>, path: string) =>
  fetchMock.mock.calls.filter(([url]) => url === path).map(([, init]) => JSON.parse(init!.body as string));

beforeEach(() => {
  localStorage.clear();
  sessionStorage.setItem("dowsonbost.google-trip", "trip-1");
});
afterEach(() => vi.unstubAllGlobals());

it("opens the session, using the code only once", async () => {
  const fetchMock = mockApi({ "/api/auth/google/return": { status: "signed_in", ...SESSION } });
  open("/connexion/google?code=abc&state=s1");
  await waitFor(() => expect(localStorage.getItem("dowsonbost.token")).toBe("tok"));
  expect(bodies(fetchMock, "/api/auth/google/return")).toEqual([{ code: "abc", state: "s1", trip: "trip-1" }]);
  expect(sessionStorage.getItem("dowsonbost.google-trip")).toBeNull();
});

it("continues with the sign-up of a new candidate, without e-mail nor password", async () => {
  mockApi({
    "/api/auth/google/return": { status: "sign_up", ...JANE },
    "/api/meta/sign-in": { google: true },
    "/api/meta/options": { languages: [] },
  });
  open("/connexion/google?code=abc&state=s1");
  expect(await screen.findByLabelText("Nom complet")).toHaveValue("Jane Doe");
  expect(screen.getByText(/jane@gmail.com est confirmée par Google/)).toBeInTheDocument();
  expect(screen.queryByLabelText(/Mot de passe/)).not.toBeInTheDocument();
  expect(screen.queryByRole("button", { name: "Continuer avec Google" })).not.toBeInTheDocument();
});

it("asks once for the password of an existing account", async () => {
  const fetchMock = mockApi({
    "/api/auth/google/return": { status: "password", ...JANE },
    "/api/auth/google/link": SESSION,
  });
  open("/connexion/google?code=abc&state=s1");
  await userEvent.type(await screen.findByLabelText("Mot de passe"), "Secret123!{Enter}");
  await waitFor(() => expect(localStorage.getItem("dowsonbost.token")).toBe("tok"));
  expect(bodies(fetchMock, "/api/auth/google/link")).toEqual([{ ticket: "proof", password: "Secret123!" }]);
});

it("says that the person cancelled at Google", async () => {
  mockApi({});
  open("/connexion/google?error=access_denied&state=s1");
  expect(await screen.findByRole("alert")).toHaveTextContent("a été annulée");
  expect(screen.getByRole("link", { name: "Retour à la connexion" })).toBeInTheDocument();
});
