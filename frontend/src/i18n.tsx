import { Fragment, useSyncExternalStore, type ReactNode } from "react";
import countries from "./locales/countries.en.json";
import en from "./locales/en.json";

/**
 * Interface texts are written in French in the code; `locales/en.json` maps each one to English.
 * The choice is kept in the browser, so that it also applies before signing in.
 * It is separate from `preferred_language`, the language of the letters and e-mails.
 */
export type Language = "fr" | "en";

export const LANGUAGES: Array<{ value: Language; label: string }> = [
  { value: "fr", label: "Français" },
  { value: "en", label: "English" },
];

const STORAGE_KEY = "dowsonbost.lang";
const ENGLISH: Record<string, string> = { ...countries, ...en };
const listeners = new Set<() => void>();

export function getLanguage(): Language {
  return localStorage.getItem(STORAGE_KEY) === "en" ? "en" : "fr";
}

export function setLanguage(language: Language): void {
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

const translate = (text: string) => (getLanguage() === "en" ? (ENGLISH[text] ?? text) : text);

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
