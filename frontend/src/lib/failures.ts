import { ApiError, getToken, post } from "../api/client";

// The files of a new version of the site (see `reloadWhenOutdated`), and a warning without any effect.
const HARMLESS = /dynamically imported module|module script|preload CSS|ResizeObserver/i;
const MOST = 5; // for each loading of the site
const told = new Set<string>();

/** Tells the administrators that a page stopped. The server already knows its own errors (`ApiError`). */
export function tellFailure(error: unknown): void {
  if (!getToken() || !(error instanceof Error) || error instanceof ApiError || HARMLESS.test(error.message)) return;
  const text = `${error.name}: ${error.message}`.slice(0, 300);
  if (told.has(text) || told.size >= MOST) return;
  told.add(text);
  const place = error.stack?.split("\n").find((line) => line.includes(window.location.origin))?.trim().slice(0, 300) ?? "";
  void post("/api/support/failures", { page: window.location.pathname, error: text, place }).catch(() => undefined);
}

/** A button that does nothing: the page stays, so `ErrorBoundary` sees nothing. */
export function watchFailures(): void {
  const ours = (error: unknown) => {
    // Neither the extensions of the browser, nor a video or a microphone that it refuses.
    if (error instanceof Error && !(error instanceof DOMException) && error.stack?.includes(window.location.origin)) tellFailure(error);
  };
  window.addEventListener("error", (event) => ours(event.error));
  window.addEventListener("unhandledrejection", (event) => ours(event.reason));
}
