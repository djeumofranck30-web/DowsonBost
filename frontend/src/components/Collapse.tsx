import { useLayoutEffect, useRef, useState, type ReactNode } from "react";
import { prefersStill } from "../lib/motion";

/** Content that opens and closes smoothly. It is only in the page while open. */
export function Collapse({ open, children }: { open: boolean; children: ReactNode }) {
  const box = useRef<HTMLDivElement>(null);
  const [mounted, setMounted] = useState(open);
  const wasOpen = useRef(open);
  if (open && !mounted) setMounted(true);

  useLayoutEffect(() => {
    if (wasOpen.current === open) return;
    wasOpen.current = open;
    const element = box.current;
    if (!element || prefersStill() || !element.animate) {
      if (!open) setMounted(false);
      return;
    }
    const full = { height: `${element.scrollHeight}px`, opacity: 1 };
    const none = { height: "0px", opacity: 0 };
    element.style.overflow = "hidden";
    const move = element.animate(open ? [none, full] : [full, none], { duration: open ? 380 : 240, easing: "cubic-bezier(.2, .8, .2, 1)" });
    move.onfinish = () => {
      element.style.overflow = "";
      if (!open) setMounted(false);
    };
    return () => move.cancel();
  }, [open, mounted]);

  return mounted ? <div ref={box}>{children}</div> : null;
}
