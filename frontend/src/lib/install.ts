import { useSyncExternalStore } from "react";

/** Given by Chrome, Edge and Samsung Internet when the site can be installed. Safari and Firefox never send it. */
interface InstallPrompt extends Event {
  prompt: () => Promise<{ outcome: "accepted" | "dismissed" }>;
}

let offered: InstallPrompt | null = null;
const listeners = new Set<() => void>();

function change(value: InstallPrompt | null) {
  offered = value;
  listeners.forEach((listener) => listener());
}

// Sent once, soon after the page opens: main.tsx loads this file first.
window.addEventListener("beforeinstallprompt", (event) => change(event as InstallPrompt));
window.addEventListener("appinstalled", () => change(null));

function subscribe(listener: () => void) {
  listeners.add(listener);
  return () => {
    listeners.delete(listener);
  };
}

/** Opens the question of the browser, or null when it cannot be asked here. */
export function useInstall(): (() => Promise<void>) | null {
  const prompt = useSyncExternalStore(subscribe, () => offered);
  if (!prompt) return null;
  return async () => {
    change(null); // can only be asked once
    await prompt.prompt();
  };
}

/** Opened from its icon, not in a tab. */
export const isInstalled = () =>
  Boolean(window.matchMedia?.("(display-mode: standalone)").matches) ||
  (navigator as { standalone?: boolean }).standalone === true;

/** An iPad says it is a Mac: only its touch screen tells them apart. */
export const isApplePhone = () =>
  /iPhone|iPad|iPod/.test(navigator.userAgent) || (/Macintosh/.test(navigator.userAgent) && navigator.maxTouchPoints > 1);
