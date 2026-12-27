import { lazy, Suspense, type ComponentType, type ReactNode } from "react";
import { t } from "../i18n";

/**
 * A page downloaded when it is opened: a phone does not wait for the pages of the other accounts.
 * `load` can be called earlier, see `loadSoon`.
 */
export function page<P extends object>(load: () => Promise<ComponentType<P>>) {
  const Page = lazy(async () => ({ default: await load() }));
  return Object.assign((props: P) => <Page {...(props as P & object)} />, { load });
}

/** The menu stays in place while the page arrives. */
export function PageArrival({ children }: { children: ReactNode }) {
  return <Suspense fallback={<p className="muted center">{t("Chargement…")}</p>}>{children}</Suspense>;
}

/** Downloads the other pages once this one is shown, so that they open at once. Returns how to give up. */
export function loadSoon(pages: { load: () => Promise<unknown> }[]): () => void {
  const saving = (navigator as { connection?: { saveData?: boolean } }).connection?.saveData;
  if (saving) return () => undefined;
  const timer = window.setTimeout(async () => {
    for (const { load } of pages) await load().catch(() => undefined); // tried again when it is opened
  }, 3000);
  return () => window.clearTimeout(timer);
}

const RELOADED = "dowsonbost.reloaded";

/**
 * After an update of the site, a tab left open asks for files that are gone: it is loaded again,
 * at most once a minute so that a cut connection does not make it turn in circles.
 */
export function reloadWhenOutdated(): void {
  window.addEventListener("vite:preloadError", () => {
    if (Date.now() - Number(sessionStorage.getItem(RELOADED) ?? 0) < 60_000) return;
    sessionStorage.setItem(RELOADED, String(Date.now()));
    window.location.reload();
  });
}
