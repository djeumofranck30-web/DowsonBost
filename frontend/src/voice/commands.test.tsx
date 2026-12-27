import { act, fireEvent, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { App } from "../App";
import { setToken } from "../api/client";
import { AuthProvider } from "../auth/AuthContext";
import { LANGUAGES, setLanguage, t } from "../i18n";
import { mockApi, renderPage } from "../test/utils";
import { EXAMPLES, understand } from "./commands";
import type { Side } from "./guides";

/** A microphone that hears what the test says. */
class FakeRecognition {
  static last: FakeRecognition;
  static opened = 0;
  lang = "";
  processLocally?: boolean;
  onresult?: (event: object) => void;
  onerror?: (event: object) => void;
  onend?: () => void;
  start = () => {
    FakeRecognition.last = this;
    FakeRecognition.opened++;
  };
  stop = vi.fn();
  abort = vi.fn();
  say(...versions: string[]) {
    act(() => {
      this.onresult?.({ results: [Object.assign(versions.map((transcript) => ({ transcript })), { isFinal: true })] });
      this.onend?.();
    });
  }
}

let fetchMock: ReturnType<typeof mockApi>;

beforeEach(() => {
  FakeRecognition.opened = 0;
  vi.stubGlobal("webkitSpeechRecognition", FakeRecognition);
  vi.stubGlobal("scrollTo", vi.fn());
  vi.spyOn(HTMLMediaElement.prototype, "play").mockResolvedValue();
  vi.spyOn(HTMLMediaElement.prototype, "pause").mockReturnValue();
});
afterEach(async () => {
  setToken(null);
  await setLanguage("fr");
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});

async function openPanel(path = "/support") {
  setToken("tok");
  fetchMock = mockApi({
    "/api/users/me": { id: 7, full_name: "Jane Doe", account_type: "candidate" },
    "/api/me/workspace": { analyses: [{ id: 1, created_at: "2026-12-20T10:00:00Z" }], latest_job: null, profile: {} },
    "/api/me/today": { offers: [], followups: [] },
  });
  renderPage(
    <AuthProvider>
      <App />
    </AuthProvider>,
    path,
  );
  await userEvent.click(await screen.findByRole("button", { name: "Commandes vocales" }));
  return within(screen.getByRole("region", { name: "Commandes vocales" }));
}
const here = () => document.querySelector('nav [aria-current="page"]')?.textContent;

it("warns before the first listening, then opens the page asked for", async () => {
  const panel = await openPanel();
  expect(FakeRecognition.opened).toBe(0);
  await userEvent.click(panel.getByRole("button", { name: "Parler" }));
  expect(await panel.findByText(/peut envoyer le son à son éditeur/)).toBeInTheDocument();
  expect(FakeRecognition.opened).toBe(0);

  await userEvent.click(panel.getByRole("button", { name: "J'accepte et je parle" }));
  expect(await panel.findByText("Micro ouvert, je vous écoute…")).toBeInTheDocument();
  expect(FakeRecognition.last.lang).toBe("fr-FR");
  const calls = fetchMock.mock.calls.length;
  FakeRecognition.last.say("Montre mes candidatures.");
  expect(await panel.findByText("Page ouverte : Candidatures.")).toBeInTheDocument();
  expect(here()).toBe("Candidatures");
  expect(panel.queryByText("Micro ouvert, je vous écoute…")).toBeNull();
  // What was said stays in the browser.
  expect(JSON.stringify(fetchMock.mock.calls.slice(calls))).not.toMatch(/montre/i);

  await userEvent.click(panel.getByRole("button", { name: "Parler" }));
  await waitFor(() => expect(FakeRecognition.opened).toBe(2)); // no second warning
});

it("never sends, publishes or deletes by voice", async () => {
  localStorage.setItem("dowsonbost.voice.mic", "ok");
  const panel = await openPanel();
  await userEvent.click(panel.getByRole("button", { name: "Parler" }));
  await waitFor(() => expect(FakeRecognition.opened).toBe(1));
  FakeRecognition.last.say("envoie ma candidature");
  expect(await panel.findByText(/Par sécurité/)).toBeInTheDocument();
  expect(here()).toBe("Support");
  expect(fetchMock.mock.calls.filter(([, options]) => options?.method && options.method !== "GET")).toEqual([]);
});

it("closes the microphone when the page changes, and with Escape", async () => {
  localStorage.setItem("dowsonbost.voice.mic", "ok");
  const panel = await openPanel();
  await userEvent.click(panel.getByRole("button", { name: "Parler" }));
  await waitFor(() => expect(FakeRecognition.opened).toBe(1));
  await userEvent.click(screen.getByRole("link", { name: "Alertes" }));
  expect(FakeRecognition.last.abort).toHaveBeenCalled();
  expect(panel.getByRole("button", { name: "Parler" })).toBeInTheDocument();
  fireEvent.keyDown(document, { key: "Escape" });
  await waitFor(() => expect(screen.getByRole("button", { name: "Commandes vocales" })).toHaveFocus());
});

it("says what is wrong when the microphone is blocked", async () => {
  localStorage.setItem("dowsonbost.voice.mic", "ok");
  const panel = await openPanel();
  await userEvent.click(panel.getByRole("button", { name: "Parler" }));
  await waitFor(() => expect(FakeRecognition.opened).toBe(1));
  act(() => {
    FakeRecognition.last.onerror?.({ error: "not-allowed" });
    FakeRecognition.last.onend?.();
  });
  expect(panel.getByText(/Le micro est bloqué/)).toBeInTheDocument();
});

it("takes typed requests where the browser cannot listen", async () => {
  vi.stubGlobal("webkitSpeechRecognition", undefined);
  const panel = await openPanel();
  expect(panel.queryByRole("button", { name: "Parler" })).toBeNull();
  await userEvent.type(panel.getByLabelText("Votre demande"), "mes alertes{Enter}");
  expect(await panel.findByText("Page ouverte : Alertes.")).toBeInTheDocument();
  await userEvent.click(panel.getByRole("button", { name: "Lis cette page" }));
  expect(await screen.findByRole("region", { name: "Assistance vocale" })).toBeInTheDocument();
});

const WANTED: Record<Side, string[]> = {
  visitor: ["/inscription", "/connexion", "read", "dark"],
  candidate: ["/candidatures", "/messages", "read", "dark"],
  company: ["/candidats", "/messages", "read", "dark"],
};
const meaning = (said: string, side: Side, language: (typeof LANGUAGES)[number]["value"]) => {
  const command = understand(said, side, language);
  return command.kind === "page" ? command.to : command.kind === "action" ? command.action : command.kind;
};

it.each(LANGUAGES.map(({ value }) => value))("understands its own examples in %s", async (language) => {
  await setLanguage(language);
  for (const side of Object.keys(WANTED) as Side[]) {
    expect(EXAMPLES[side].map((example) => meaning(t(example), side, language))).toEqual(WANTED[side]);
  }
});

it.each([
  ["fr", "candidate", "Où sont les candidatures envoyées ?", "/candidatures"],
  ["fr", "candidate", "montre les offres en alternance", "/alternance"],
  ["fr", "candidate", "supprime mon compte", "refused"],
  ["fr", "candidate", "retour à l'accueil", "/"],
  ["fr", "candidate", "retour", "back"],
  ["fr", "candidate", "remonte tout en haut", "top"],
  ["fr", "candidate", "quel temps fait-il", "unknown"],
  ["fr", "company", "publier une offre", "/offres/nouvelle"],
  ["fr", "company", "publie mon offre", "refused"],
  ["en", "candidate", "delete my application", "refused"],
  ["en", "candidate", "go back", "back"],
  ["es", "candidate", "envía mi candidatura", "refused"],
  ["es", "company", "publica mi oferta", "refused"],
  ["de", "candidate", "Lösche meine Bewerbung", "refused"],
  ["de", "candidate", "Schließen", "close"],
  ["it", "candidate", "elimina la mia candidatura", "refused"],
  ["pt", "candidate", "exclua a minha conta", "refused"],
  ["pt", "candidate", "leia esta página", "read"],
] as const)("%s, %s: « %s » means %s", (language, side, said, expected) => {
  expect(meaning(said, side, language)).toBe(expected);
});
