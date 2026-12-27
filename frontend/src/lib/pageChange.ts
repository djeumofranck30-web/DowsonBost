import { useEffect, useRef } from "react";
import { useLocation, useNavigationType } from "react-router-dom";

const SITE = "DowsonBost";

/** Every page has one `<main id="main" tabIndex={-1}>`. Goes there without scrolling. */
export function focusMain(): void {
  document.getElementById("main")?.focus({ preventScroll: true });
}

/** The main title of the page, or its name in the menu for a home page that says « Bonjour ». */
function titleOf(pathname: string): string {
  const heading = document.querySelector<HTMLElement>("main h1");
  if (!heading) return "";
  const entry = pathname === "/" ? document.querySelector('.sidebar [aria-current="page"] .nav-label') : null;
  return heading.dataset.title || `${(entry ?? heading).textContent?.trim()} · ${SITE}`;
}

/**
 * Does what a browser does by itself when a site loads another page: a new title in the tab, the top
 * of the page, and a keyboard that starts from the content. `said` is read by screen readers.
 */
export function usePageChange() {
  const { pathname } = useLocation();
  const backOrForward = useNavigationType() === "POP";
  const said = useRef<HTMLParagraphElement>(null);
  const shown = useRef(pathname);

  useEffect(() => {
    const arrived = shown.current !== pathname;
    shown.current = pathname;
    if (said.current) said.current.textContent = "";
    if (arrived) {
      if (!backOrForward) window.scrollTo?.({ top: 0, behavior: "instant" });
      // A field that asks for the keyboard and the panel of the voice keep it.
      if (!document.activeElement?.closest("main, dialog, .voice-panel")) focusMain();
    }
    let toSay = arrived;
    // The title may come with the data, or change with the language.
    const update = () => {
      const title = titleOf(pathname);
      if (!title) return;
      if (document.title !== title) document.title = title;
      if (toSay && said.current) said.current.textContent = title;
      toSay = false;
    };
    update();
    const observer = new MutationObserver(update);
    observer.observe(document.body, { childList: true, subtree: true, characterData: true });
    return () => observer.disconnect();
  }, [pathname, backOrForward]);

  return said;
}
