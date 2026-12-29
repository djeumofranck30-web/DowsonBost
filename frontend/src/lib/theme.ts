import { useSyncExternalStore } from "react";
import { flushSync } from "react-dom";
import { prefersStill } from "./motion";

export type Theme = "light" | "dark";

/** Also read by public/start.js, before the first drawing. */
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

/** The new colours spread from the button that was pressed. */
export function changeTheme(theme: Theme, from: Element): void {
  if (prefersStill() || !document.startViewTransition) return setTheme(theme);
  const root = document.documentElement;
  const { left, top, width, height } = from.getBoundingClientRect();
  root.style.setProperty("--wave-x", `${left + width / 2}px`);
  root.style.setProperty("--wave-y", `${top + height / 2}px`);
  root.classList.add("theme-wave");
  void document.startViewTransition(() => flushSync(() => setTheme(theme))).finished.finally(() => root.classList.remove("theme-wave"));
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
