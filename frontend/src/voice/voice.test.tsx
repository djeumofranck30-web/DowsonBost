import { existsSync, readdirSync, readFileSync, statSync } from "node:fs";
import { act, fireEvent, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { App } from "../App";
import { setToken } from "../api/client";
import { AuthProvider } from "../auth/AuthContext";
import { LANGUAGES } from "../i18n";
import { mockApi, renderPage } from "../test/utils";
import { wordAt, wordsOf, type Book } from "./book";
import { ALL_STEPS, guideFor } from "./guides";

const bookOf = (language: string): Book => JSON.parse(readFileSync(`src/voice/lines/${language}.json`, "utf8"));

/** Plays nothing, but keeps the clock that the page reads. */
const player = { time: 0, paused: true, ended: false };
let play: ReturnType<typeof vi.fn>;

beforeEach(() => {
  Object.assign(player, { time: 0, paused: true, ended: false });
  play = vi.fn(async () => {
    player.paused = player.ended = false;
  });
  const media = HTMLMediaElement.prototype;
  vi.spyOn(media, "play").mockImplementation(play as unknown as () => Promise<void>);
  vi.spyOn(media, "pause").mockImplementation(() => void (player.paused = true));
  vi.spyOn(media, "paused", "get").mockImplementation(() => player.paused);
  vi.spyOn(media, "ended", "get").mockImplementation(() => player.ended);
  vi.spyOn(media, "currentTime", "get").mockImplementation(() => player.time);
  vi.stubGlobal("scrollTo", vi.fn());
});
afterEach(() => {
  setToken(null);
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});

const sound = () => document.querySelector("audio")!;
const end = () =>
  act(() => {
    player.ended = player.paused = true;
    fireEvent.ended(sound());
  });

function open(path: string, user?: object) {
  if (user) setToken("tok");
  mockApi({
    "/api/meta/sign-in": { google: false },
    ...(user ? { "/api/users/me": { id: 7, full_name: "Jane Doe", account_type: "candidate", ...user } } : {}),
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

const start = async () => userEvent.click(await screen.findByRole("button", { name: "Assistance vocale" }));
const panel = () => screen.getByRole("region", { name: "Assistance vocale" });

it.each(LANGUAGES.map(({ value }) => value))("has a sound and the time of each word for every sentence in %s", (language) => {
  const book = bookOf(language);
  const texts: Record<string, string> = language === "fr" ? {} : JSON.parse(readFileSync(`src/locales/${language}.json`, "utf8"));
  const wanted = new Set(ALL_STEPS.map((step) => step.text));
  // When this fails: run scripts/voice/record.py, see scripts/voice/README.md.
  expect(new Set(Object.keys(book))).toEqual(wanted);
  for (const [text, line] of Object.entries(book)) {
    expect(line.text).toBe(texts[text] ?? text);
    expect(line.at).toHaveLength(wordsOf(line.text).length);
    expect(line.at.every((time, index) => time >= (line.at[index - 1] ?? 0) && time < line.end)).toBe(true);
    expect(statSync(`public/assets/voice/${language}/${line.file}.mp3`).size).toBeGreaterThan(4000);
  }
  expect(readdirSync(`public/assets/voice/${language}`)).toHaveLength(new Set(Object.values(book).map((line) => line.file)).size);
});

it("speaks about elements that exist", () => {
  const sources = readdirSync("src", { recursive: true, encoding: "utf8" })
    .filter((file) => file.endsWith(".tsx") && !file.includes(".test."))
    .map((file) => readFileSync(`src/${file}`, "utf8"))
    .join("\n");
  const marked = new Set([...sources.matchAll(/\bvoice=("[\w-]+"|\{[^}]*\})/g)].flatMap((m) => [...m[1].matchAll(/"([\w-]+)"/g)].map((name) => name[1])));
  const missing = ALL_STEPS.flatMap(({ target }) => (target && !marked.has(target) ? [target] : []));
  expect(missing).toEqual([]);
  expect(existsSync("scripts/voice/README.md")).toBe(true);
});

it("knows the page and the kind of account", () => {
  expect(guideFor("candidate", "/offres/12")[0].target).toBe("offer");
  expect(guideFor("company", "/offres/12")[0].target).toBe("actions");
  expect(guideFor("company", "/offres/nouvelle")).toBe(guideFor("company", "/offres/12/modifier"));
  expect(guideFor("visitor", "/inscription/")).toBe(guideFor("company", "/inscription"));
  expect(guideFor("visitor", "/mentions-legales")).toEqual([]);
});

it("finds the word being said", () => {
  const line = { file: "", text: "Une question, un blocage ?", at: [0.1, 0.3, 1, 1.2], end: 2 };
  expect(wordsOf(line.text)).toEqual(["Une", "question,", "un", "blocage ?"]);
  expect([0, 0.1, 0.9, 1.5, 9].map((time) => wordAt(line, time))).toEqual([-1, 0, 1, 3, 3]);
});

it("stays silent until it is asked, then lights each word with the sound", async () => {
  open("/");
  const button = await screen.findByRole("button", { name: "Assistance vocale" });
  expect(play).not.toHaveBeenCalled();
  expect(sound().getAttribute("src")).toBeNull();

  await userEvent.click(button);
  const [first, second] = guideFor("visitor", "/");
  const line = bookOf("fr")[first.text];
  await waitFor(() => expect(sound().src).toContain(line.file));
  expect(document.querySelector(".voice-text")).toHaveTextContent(first.text);
  for (const word of [1, 6]) {
    player.time = line.at[word];
    await waitFor(() => expect(document.querySelector(".voice-word-now")).toHaveTextContent(wordsOf(first.text)[word]));
  }

  end(); // the next sentence follows the end of the sound, not a timer
  await waitFor(() => expect(sound().src).toContain(bookOf("fr")[second.text].file));
  expect(document.querySelector(".voice-text")).toHaveTextContent(second.text);
});

it("pauses, goes on, skips and ends", async () => {
  open("/support", {});
  // The page is downloaded when it opens: the voice skips the elements that are not there yet.
  await waitFor(() => expect(document.querySelector('[data-voice="composer"]')).toBeInTheDocument());
  await start();
  const [first, second, last] = guideFor("candidate", "/support").map((step) => bookOf("fr")[step.text].file);
  await waitFor(() => expect(sound().src).toContain(first));
  // The click plays a silence first: only the second sound is the voice.
  await waitFor(() => expect(play).toHaveBeenCalledTimes(2));

  const calls = play.mock.calls.length;
  await userEvent.click(within(panel()).getByRole("button", { name: "Mettre en pause" }));
  expect(player.paused).toBe(true);
  await userEvent.click(within(panel()).getByRole("button", { name: "Lire" }));
  await waitFor(() => expect(play.mock.calls.length).toBe(calls + 1));
  expect(sound().src).toContain(first);

  await userEvent.click(within(panel()).getByRole("button", { name: "Phrase suivante" }));
  await waitFor(() => expect(sound().src).toContain(second));
  await waitFor(() => expect(player.paused).toBe(false));
  end();
  await waitFor(() => expect(sound().src).toContain(last));
  await waitFor(() => expect(player.paused).toBe(false));
  end();
  await userEvent.click(await within(panel()).findByRole("button", { name: "Réécouter" }));
  await waitFor(() => expect(sound().src).toContain(first));

  await userEvent.selectOptions(within(panel()).getByLabelText("Vitesse de la voix"), "1.5");
  expect(sound().playbackRate).toBe(1.5);
  expect(localStorage.getItem("dowsonbost.voice.rate")).toBe("1.5");
});

it("stops at once on another page and waits for a click there; Escape closes it", async () => {
  open("/support", {});
  await start();
  await waitFor(() => expect(play).toHaveBeenCalledTimes(2));
  const calls = play.mock.calls.length;
  await userEvent.click(screen.getByRole("link", { name: "Accueil" }));
  expect(player.paused).toBe(true);
  expect(await screen.findByText("Appuyez sur lecture pour écouter l'explication de cette page.")).toBeInTheDocument();
  expect(play.mock.calls.length).toBe(calls);
  await userEvent.click(within(panel()).getByRole("button", { name: "Lire" }));
  await waitFor(() => expect(sound().src).toContain(bookOf("fr")[guideFor("candidate", "/")[0].text].file));

  await userEvent.keyboard("{Escape}");
  expect(player.paused).toBe(true);
  expect(screen.getByRole("button", { name: "Assistance vocale" })).toHaveFocus();
});

it("leaves the text when the sound cannot be loaded", async () => {
  play.mockRejectedValue(new DOMException("", "NotSupportedError"));
  open("/support", {});
  await start();
  expect(await screen.findByText("La voix n'a pas pu être chargée. Vous pouvez lire le texte ici.")).toBeInTheDocument();
  expect(document.querySelector(".voice-text")).toHaveTextContent("Une question, un blocage ?");
});
