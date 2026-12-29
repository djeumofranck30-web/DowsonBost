import { useEffect } from "react";
import { useLocation } from "react-router-dom";

/** Shows this part of the page to those who followed a link that ends with « #id ». `ready`: it is on the screen. */
export function useArrival(id: string, ready = true): void {
  const { hash } = useLocation();
  useEffect(() => {
    if (!ready || hash !== `#${id}`) return;
    // A new page first goes back to its top, and what is above has to be drawn.
    const timer = setTimeout(() => document.getElementById(id)?.scrollIntoView?.({ behavior: "smooth", block: "start" }), 300);
    return () => clearTimeout(timer);
  }, [id, ready, hash]);
}
