import { fireEvent, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { App } from "../App";
import { setToken } from "../api/client";
import { AuthProvider } from "../auth/AuthContext";
import { mockApi, renderPage } from "../test/utils";

beforeEach(() => setToken("tok"));
afterEach(() => vi.unstubAllGlobals());

function open(path: string, analyses: unknown[] = [], id = 7) {
  mockApi({
    "/api/users/me": { id, full_name: "Jane Doe", account_type: "candidate" },
    "/api/me/workspace": { analyses, latest_job: null, profile: {} },
    "/api/me/today": { offers: [], followups: [] },
    "/api/api/support/conversations": { conversations: [] },
    "/api/api/support/messages": { messages: [] },
  });
  return renderPage(
    <AuthProvider>
      <App />
    </AuthProvider>,
    path,
  );
}

it("guides a new account through the menu, once", async () => {
  const page = open("/support");
  expect(await screen.findByRole("dialog", { name: "Bienvenue sur DowsonBost" })).toBeInTheDocument();
  await userEvent.click(screen.getByRole("button", { name: "Suivant" }));
  expect(screen.getByRole("dialog", { name: "Commencez par votre CV" })).toBeInTheDocument();
  for (let step = 3; step <= 7; step++) await userEvent.click(screen.getByRole("button", { name: "Suivant" }));
  await userEvent.click(screen.getByRole("button", { name: "Terminer" }));
  expect(screen.queryByRole("dialog")).toBeNull();

  page.unmount();
  open("/support");
  await userEvent.click(await screen.findByRole("button", { name: "Revoir la visite guidée" }));
  expect(screen.getByRole("dialog", { name: "Bienvenue sur DowsonBost" })).toBeInTheDocument();
  fireEvent(screen.getByRole("dialog"), new Event("cancel", { cancelable: true })); // Escape
  expect(screen.queryByRole("dialog")).toBeNull();
});

it("can be skipped, and leaves an account already in use alone", async () => {
  const page = open("/support");
  await userEvent.click(await screen.findByRole("button", { name: "Passer la visite" }));
  expect(screen.queryByRole("dialog")).toBeNull();
  page.unmount();

  open("/support", [{ id: 1, created_at: "2026-12-20T10:00:00Z" }], 8);
  await screen.findByText("Écrivez votre premier message.");
  expect(screen.queryByRole("dialog")).toBeNull();
});

it("goes dark on request, and back", async () => {
  open("/support", [{ id: 1, created_at: "2026-12-20T10:00:00Z" }]);
  await userEvent.click(await screen.findByRole("button", { name: "Mode sombre" }));
  expect(document.documentElement.dataset.theme).toBe("dark");
  expect(localStorage.getItem("dowsonbost.theme")).toBe("dark");
  await userEvent.click(screen.getByRole("button", { name: "Mode clair" }));
  expect(document.documentElement.dataset.theme).toBe("light");
});
