import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { App } from "./App";
import { setToken } from "./api/client";
import { AuthProvider } from "./auth/AuthContext";
import { StatusSelect } from "./components/StatusSelect";
import { Button, Checkbox } from "./components/ui";
import { json, mockApi, renderPage } from "./test/utils";

beforeEach(() => vi.stubGlobal("scrollTo", vi.fn()));
afterEach(() => {
  setToken(null);
  vi.unstubAllGlobals();
});

function open(path = "/") {
  setToken("tok");
  mockApi({
    "/api/users/me": { id: 7, full_name: "Jane Doe", account_type: "candidate" },
    "/api/me/workspace": { analyses: [{ id: 1, created_at: "2026-12-20T10:00:00Z" }], latest_job: null, profile: {} },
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

it("names each page, says it aloud and starts the keyboard from its content", async () => {
  open();
  const link = await screen.findByRole("link", { name: "Support" });
  await waitFor(() => expect(document.title).toBe("Accueil · DowsonBost"));
  const said = document.querySelector('p[aria-live="polite"]');
  expect(said).toBeEmptyDOMElement(); // the browser already reads the first page

  await userEvent.click(link);
  await waitFor(() => expect(document.title).toBe("Support · DowsonBost"));
  expect(said).toHaveTextContent("Support · DowsonBost");
  expect(screen.getByRole("main")).toHaveFocus();
  expect(window.scrollTo).toHaveBeenCalledWith({ top: 0, behavior: "instant" });
});

it("skips the menu from the first press of the Tab key", async () => {
  open("/support");
  await screen.findByRole("heading", { level: 1, name: "Support" });
  await userEvent.tab();
  expect(screen.getByRole("link", { name: "Aller au contenu" })).toHaveFocus();
  await userEvent.keyboard("{Enter}");
  expect(screen.getByRole("main")).toHaveFocus();
});

it("gives a main part to the pages before signing in", async () => {
  mockApi({ "/api/meta/sign-in": { google: false } });
  renderPage(
    <AuthProvider>
      <App />
    </AuthProvider>,
    "/connexion",
  );
  expect(await screen.findByRole("main")).toContainElement(screen.getByRole("heading", { level: 1, name: "Connexion" }));
});

it("does nothing more while it is busy, and keeps the keyboard", async () => {
  const onClick = vi.fn();
  const onChange = vi.fn();
  const submit = vi.fn((event: Event) => event.preventDefault());
  const page = (busy: boolean) => (
    <form onSubmit={(event) => submit(event.nativeEvent)}>
      <input aria-label="Nom" />
      <Button type="submit" busy={busy} disabled={false} onClick={onClick}>
        Envoyer
      </Button>
      <Checkbox label="Alerte" busy={busy} checked={false} onChange={onChange} />
    </form>
  );
  const { rerender } = render(page(false));
  const button = screen.getByRole("button", { name: "Envoyer" });
  await userEvent.click(button);
  expect(submit).toHaveBeenCalledTimes(1);

  rerender(page(true));
  expect(button).toHaveFocus();
  await userEvent.click(button);
  await userEvent.type(screen.getByLabelText("Nom"), "Jane{Enter}");
  await userEvent.click(screen.getByLabelText("Alerte"));
  expect([submit, onClick, onChange].map((called) => called.mock.calls.length)).toEqual([1, 1, 0]);
});

it("saves two changes of status in a row, in order", async () => {
  const answers: Array<() => void> = [];
  const sent: string[] = [];
  const fetchMock = vi.fn(async (url: string, init?: RequestInit) => {
    if (url === "/api/meta/options") return json({ application_statuses: ["saved", "applied", "interview"].map((value) => ({ value, label: value })) });
    sent.push(JSON.parse(String(init?.body)).status);
    await new Promise<void>((resolve) => answers.push(resolve));
    return json({});
  });
  vi.stubGlobal("fetch", fetchMock);
  renderPage(<StatusSelect resultId={3} status="saved" notes="" />);
  const list = await screen.findByLabelText("Statut de la candidature");
  await screen.findByRole("option", { name: "applied" });
  fireEvent.change(list, { target: { value: "applied" } });
  await waitFor(() => expect(sent).toEqual(["applied"]));
  expect(list).toBeEnabled();
  expect(list).toHaveValue("applied");
  fireEvent.change(list, { target: { value: "interview" } });
  await waitFor(() => expect(list).toHaveValue("interview"));
  expect(sent).toEqual(["applied"]); // the second one waits for the first
  answers[0]();
  await waitFor(() => expect(sent).toEqual(["applied", "interview"]));
  answers[1]();
});
