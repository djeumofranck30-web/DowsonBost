import { Fragment, useSyncExternalStore, type ReactNode } from "react";

/**
 * Interface texts are written in French in the code; `locales/<language>.json` translates each one.
 * To add a language: its two files in `locales/` and a line in `LANGUAGES`.
 * Until a choice is made, the language of the browser is used.
 * The choice is kept in the browser, so that it also applies before signing in.
 * It is separate from `preferred_language`, the language of the letters and e-mails.
 */
export const LANGUAGES = [
  { value: "fr", label: "Français" },
  { value: "en", label: "English" },
  { value: "es", label: "Español" },
  { value: "de", label: "Deutsch" },
  { value: "it", label: "Italiano" },
  { value: "pt", label: "Português" },
] as const;

export type Language = (typeof LANGUAGES)[number]["value"];

const STORAGE_KEY = "dowsonbost.lang";
const listeners = new Set<() => void>();
let texts: Record<string, string> = {};

export function getLanguage(): Language {
  const saved = localStorage.getItem(STORAGE_KEY);
  return LANGUAGES.find(({ value }) => value === saved)?.value ?? browserLanguage();
}

/** First language of the browser that has a translation; English for the others, such as Polish. */
function browserLanguage(): Language {
  for (const wanted of navigator.languages) {
    const found = LANGUAGES.find(({ value }) => value === wanted.slice(0, 2).toLowerCase());
    if (found) return found.value;
  }
  return "en";
}

/** Downloads the texts of one language only. */
async function fetchTexts(language: Language): Promise<Record<string, string>> {
  // Countries are stored without accents.
  if (language === "fr") return (await import("./locales/countries/fr.json")).default;
  const [countries, interfaceTexts] = await Promise.all([
    import(`./locales/countries/${language}.json`),
    import(`./locales/${language}.json`),
  ]);
  return { ...countries.default, ...interfaceTexts.default };
}

/** To call before the first drawing. */
export async function loadLanguage(): Promise<void> {
  const language = getLanguage();
  document.documentElement.lang = language;
  texts = await fetchTexts(language);
}

export async function setLanguage(language: Language): Promise<void> {
  texts = await fetchTexts(language);
  localStorage.setItem(STORAGE_KEY, language);
  document.documentElement.lang = language;
  listeners.forEach((listener) => listener());
}

function subscribe(listener: () => void) {
  listeners.add(listener);
  return () => {
    listeners.delete(listener);
  };
}

/** Current language; the component is drawn again when it changes. Used by `App` for the whole interface. */
export function useLanguage(): Language {
  return useSyncExternalStore(subscribe, getLanguage);
}

/** Marks a French text defined outside a component; it is translated later with `t`. */
export const msg = (text: string) => text;

const translate = (text: string) => texts[text] ?? text;

/** French text in the current language, with its `{name}` parts filled in. */
export function t(text: string, values: Record<string, string | number> = {}): string {
  return translate(text).replace(/\{(\w+)\}/g, (part, name: string) => String(values[name] ?? part));
}

/** Same as `t` when a part of the sentence is an element, such as a link. */
export function rich(text: string, values: Record<string, ReactNode>): ReactNode {
  return translate(text)
    .split(/\{(\w+)\}/)
    .map((part, index) => <Fragment key={index}>{index % 2 ? values[part] : part}</Fragment>);
}
