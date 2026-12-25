import { useEffect, useLayoutEffect, useRef, useState } from "react";

/** True when the device asks for no animation, or cannot tell. */
export function prefersStill(): boolean {
  return typeof window.matchMedia !== "function" || window.matchMedia("(prefers-reduced-motion: reduce)").matches;
}

const easeOut = (x: number) => 1 - (1 - x) ** 3;

/** Number that runs from its previous value to the new one. */
export function useCountUp(value: number, duration = 900): number {
  const [shown, setShown] = useState(() => (prefersStill() ? value : 0));
  const from = useRef(shown);
  useEffect(() => {
    if (prefersStill()) {
      from.current = value;
      setShown(value);
      return;
    }
    const start = from.current;
    const began = performance.now();
    let frame = requestAnimationFrame(function step(now) {
      const progress = Math.min(1, Math.max(0, now - began) / duration);
      from.current = progress === 1 ? value : Math.round(start + (value - start) * easeOut(progress));
      setShown(from.current);
      if (progress < 1) frame = requestAnimationFrame(step);
    });
    return () => cancelAnimationFrame(frame);
  }, [value, duration]);
  return shown;
}

/**
 * Slides the children of a list to their new place when the order changes.
 * Each child carries a stable `data-key`.
 */
export function useSlidingList<T extends HTMLElement>() {
  const list = useRef<T>(null);
  const places = useRef(new Map<string, number>());
  useLayoutEffect(() => {
    const next = new Map<string, number>();
    for (const child of (list.current?.children ?? []) as Iterable<HTMLElement>) {
      const key = child.dataset?.key;
      if (!key) continue;
      const top = child.offsetTop;
      next.set(key, top);
      const before = places.current.get(key);
      if (before !== undefined && before !== top && !prefersStill()) {
        child.animate?.([{ transform: `translateY(${before - top}px)` }, { transform: "none" }], {
          duration: 450,
          easing: "cubic-bezier(.2, .8, .2, 1)",
        });
      }
    }
    places.current = next;
  });
  return list;
}
