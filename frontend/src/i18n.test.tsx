import { readdirSync, readFileSync } from "node:fs";
import { join } from "node:path";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { afterEach, expect, it, vi } from "vitest";
import { App } from "./App";
import { AuthProvider } from "./auth/AuthContext";
import { getLanguage, LANGUAGES, rich, setLanguage, t } from "./i18n";
import en from "./locales/en.json";
import { mockApi } from "./test/utils";

/** Sent by the server in French, then translated here. */
const FROM_SERVER = [
  ...["En file d'attente", "Démarrage…", "Relancé après interruption"],
  ...["CDI", "CDD", "Alternance", "Stage", "Intérim"],
  ...["Cantons", "Communautés autonomes", "Länder", "Provinces / territoires", "Régions / nations", "États", "Comtés"],
];

const sources = readdirSync("src", { recursive: true, encoding: "utf8" })
  .filter((file) => /\.tsx?$/.test(file) && !/\.test\.|^test|^i18n/.test(file))
  .map((file) => ({ file, code: readFileSync(join("src", file), "utf8").replace(/\/\*[\s\S]*?\*\/|^\s*\/\/.*$/gm, "") }));
const literals = new Set(sources.flatMap(({ code }) => [...code.matchAll(/"((?:[^"\\\n]|\\.)*)"/g)].map((m) => m[1])));

afterEach(async () => {
  await setLanguage("fr");
  vi.unstubAllGlobals();
});

it("has an English text for every interface text, and no leftover", () => {
  const used = sources.flatMap(({ code }) =>
    [...code.matchAll(/\b(?:t|rich|msg)\(\s*(?:[\w.]+\s*\|\|\s*)?"((?:[^"\\\n]|\\.)*)"/g)].map((m) => m[1]),
  );
  expect(used.length).toBeGreaterThan(300);
  expect(used.filter((text) => !(text in en))).toEqual([]);
  expect(Object.keys(en).filter((text) => !literals.has(text) && !FROM_SERVER.includes(text))).toEqual([]);
});

it.each(LANGUAGES.map(({ value }) => value).filter((value) => value !== "fr"))("is complete in %s", (language) => {
  const read = (path: string): Record<string, string> => JSON.parse(readFileSync(`src/locales/${path}.json`, "utf8"));
  const translated = read(language);
  const parts = (text: string) => String([...text.matchAll(/\{\w+\}/g)].map((m) => m[0]).sort());
  expect(Object.keys(translated).sort()).toEqual(Object.keys(en).sort());
  expect(Object.entries(translated).filter(([fr, text]) => !text.trim() || parts(fr) !== parts(text))).toEqual([]);
  expect(read(`countries/${language}`)["Suede"]).toBeTruthy();
});

it("leaves no French text outside t()", () => {
  const same = new Set(["Français", "DowsonBost", "CV", "E-mail", "Langue / Language", "https://", "service-public.gouv.fr ↗", "\\ufeffNom;Prénom;E-mail;Classe\\r\\n"]); // in both languages
  const untranslated = sources.flatMap(({ file, code }) => {
    const accents = [...literals].filter((s) => /[À-ÿ]/.test(s) && !(s in en) && code.includes(`"${s}"`));
    // Text written directly between two tags, or as a visible attribute.
    const jsx = [...code.matchAll(/[\w"'}/]>\s*([A-ZÀ-Üa-zà-ÿ«][^<>{}=;()]*)<\//g)].map((m) => m[1].trim());
    const attributes = [...code.matchAll(/\s(?:label|title|hint|placeholder|summary|subtitle|alt|aria-label)="([^"]+)"/g)].map((m) => m[1]);
    return [...accents, ...jsx, ...attributes].filter((text) => !same.has(text)).map((text) => `${file}: ${text}`);
  });
  expect(untranslated).toEqual([]);
});

it("fills in the parts of a sentence", async () => {
  expect(t("{count} offres", { count: 3 })).toBe("3 offres");
  await setLanguage("en");
  expect(t("{count} offres", { count: 3 })).toBe("3 jobs");
  await setLanguage("de");
  expect(t("{count} offres", { count: 3 })).toBe("3 Stellen");
  expect(t("Allemagne")).toBe("Deutschland");
  await setLanguage("en");
  expect(t("Texte du serveur")).toBe("Texte du serveur");
  render(<p>{rich("Adresse : {address}", { address: <b>Paris</b> })}</p>);
  expect(screen.getByText("Paris").parentElement).toHaveTextContent("Address: Paris");
});

it("falls back to French when the saved language is unknown", () => {
  localStorage.setItem("dowsonbost.lang", "xx");
  expect(getLanguage()).toBe("fr");
});

it("switches the page to English without losing what was typed, and remembers it", async () => {
  const fetchMock = mockApi({ "/api/auth/login": () => ({ access_token: "tok", user: { id: 1, full_name: "Jane" } }) });
  render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <MemoryRouter initialEntries={["/connexion"]}>
        <AuthProvider>
          <App />
        </AuthProvider>
      </MemoryRouter>
    </QueryClientProvider>,
  );
  await userEvent.type(screen.getByLabelText("E-mail"), "jane@example.com");
  await userEvent.selectOptions(screen.getByLabelText("Langue / Language"), "en");

  expect(await screen.findByRole("heading", { name: "Sign in" })).toBeInTheDocument();
  expect(screen.getByLabelText("E-mail")).toHaveValue("jane@example.com");
  expect(document.documentElement.lang).toBe("en");
  expect(localStorage.getItem("dowsonbost.lang")).toBe("en");

  await userEvent.type(screen.getByLabelText("Password"), "Secret123!");
  await userEvent.click(screen.getByRole("button", { name: "Sign in" }));
  const login = () => fetchMock.mock.calls.find(([url]) => url === "/api/auth/login");
  await waitFor(() => expect(login()).toBeDefined());
  expect((login()![1]?.headers as Record<string, string>)["X-DowsonBost-Lang"]).toBe("en");
});

it.each([
  [["de-AT", "en"], "de"],
  [["pl-PL", "it"], "it"],
  [["pl-PL"], "en"],
  [["fr-BE"], "fr"],
])("greets a browser set to %s", (languages, expected) => {
  localStorage.clear();
  vi.stubGlobal("navigator", { languages });
  expect(getLanguage()).toBe(expected);
});
