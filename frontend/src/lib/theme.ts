import { useSyncExternalStore } from "react";

export type Theme = "light" | "dark";

/** Also read by index.html, before the first drawing. */
const STORAGE_KEY = "dowsonbost.theme";
const listeners = new Set<() => void>();

/** Light until the person chooses otherwise, whatever the setting of the device. */
export function getTheme(): Theme {
  return localStorage.getItem(STORAGE_KEY) === "dark" ? "dark" : "light";
}

export function setTheme(theme: Theme): void {
  localStorage.setItem(STORAGE_KEY, theme);
  document.documentElement.dataset.theme = theme;
  listeners.forEach((listener) => listener());
}

function subscribe(listener: () => void) {
  listeners.add(listener);
  return () => {
    listeners.delete(listener);
  };
}

export function useTheme(): Theme {
  return useSyncExternalStore(subscribe, getTheme);
}
