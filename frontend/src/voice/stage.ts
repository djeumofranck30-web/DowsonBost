import { openPanelOf } from "../components/Panels";
import { isPhone } from "../components/Tour";
import { prefersStill } from "../lib/motion";
import type { Step } from "./guides";

const GAP = 20;

/** Element a sentence speaks about. In a list, its first entry stands for all the others. */
export function targetOf(step: Step): HTMLElement | null {
  if (!step.target) return null;
  for (const element of document.querySelectorAll<HTMLElement>(`[data-voice="${step.target}"]`)) {
    // In another part of the page, it is shown when its turn comes.
    if (element.checkVisibility?.() === false && !element.closest("[data-panel][hidden]")) continue;
    const entry = element.matches(".jobs, .app-list") ? element.firstElementChild : null;
    return entry instanceof HTMLElement ? entry : element;
  }
  return null;
}

/** Whether a sentence can be said about the page as it is now. */
export const isOnStage = (step: Step) => !step.target || targetOf(step) !== null;

/** Brings the element into the part of the page that nothing covers; resolves once the page has stopped moving. */
export function reveal(element: HTMLElement, panel: HTMLElement | null): Promise<void> {
  openPanelOf(element);
  const { top, bottom, height } = element.getBoundingClientRect();
  const menu = isPhone() ? (document.querySelector<HTMLElement>(".sidebar")?.offsetHeight ?? 0) : 0;
  const ceiling = menu + GAP;
  const floor = (panel?.getBoundingClientRect().top || window.innerHeight) - GAP;
  if (top >= ceiling && bottom <= floor) return Promise.resolve();

  const spare = Math.max(0, floor - ceiling - height) / 2;
  const highest = document.documentElement.scrollHeight - window.innerHeight;
  const goal = Math.max(0, Math.min(highest, window.scrollY + top - ceiling - spare));
  if (Math.abs(goal - window.scrollY) < 2) return Promise.resolve();
  window.scrollTo({ top: goal, behavior: prefersStill() ? "instant" : "smooth" });
  return new Promise((resolve) => {
    const began = performance.now();
    requestAnimationFrame(function look(now) {
      if (Math.abs(window.scrollY - goal) < 2 || now - began > 1200) resolve();
      else requestAnimationFrame(look);
    });
  });
}
