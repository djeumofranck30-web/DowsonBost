import { useEffect, useLayoutEffect, useRef, useState, type KeyboardEvent, type ReactNode } from "react";
import { flushSync } from "react-dom";
import { useSearchParams } from "react-router-dom";
import { prefersStill } from "../lib/motion";

/**
 * A long page cut into parts, one on the screen at a time. All of them stay in the page: what is typed in
 * one is still there after a look at another, and a form may go across several.
 */
export function Panel({ id, current, children }: { id: string; current: string; children: ReactNode }) {
  return (
    <div className="panel" data-panel={id} hidden={id !== current}>
      {children}
    </div>
  );
}

/** Opens the part of the page that holds this element, by the button a visitor would use. */
export function openPanelOf(element: Element): void {
  const panel = element.closest<HTMLElement>("[data-panel][hidden]");
  if (panel) document.querySelector<HTMLElement>(`[data-opens="${panel.dataset.panel}"]`)?.click();
}

/** The parts are drawn at once, for those who go on with what is inside. `way`: the side the new one comes from. */
export function usePanel<Id extends string>(ids: readonly Id[], first: Id) {
  const [{ current, way }, set] = useState<{ current: Id; way: "next" | "back" | "" }>({ current: first, way: "" });
  const open = (id: Id) => {
    if (id !== current) flushSync(() => set({ current: id, way: ids.indexOf(id) > ids.indexOf(current) ? "next" : "back" }));
  };
  return { current, way, open };
}

export interface Tab<Id extends string> {
  id: Id;
  label: string;
}

const PARAM = "onglet";

/** Tabs at the top of a page. The one open is in the address: it can be sent, and found again after a reload. */
export function Tabs<Id extends string>({
  label,
  tabs,
  first,
  children,
}: {
  label: string;
  tabs: ReadonlyArray<Tab<Id>>;
  first?: Id;
  children: (current: Id) => ReactNode;
}) {
  const [params, setParams] = useSearchParams();
  const asked = tabs.find(({ id }) => id === params.get(PARAM))?.id;
  const { current, way, open } = usePanel(tabs.map(({ id }) => id), asked ?? first ?? tabs[0].id);
  const list = useRef<HTMLDivElement>(null);
  const [mark, setMark] = useState({ left: 0, width: 0 });

  // Another link to this same page.
  useEffect(() => {
    if (asked && asked !== current) queueMicrotask(() => open(asked)); // `open` draws at once: not allowed in an effect
  }, [asked]);

  useLayoutEffect(() => {
    const element = list.current;
    if (!element) return;
    const chosen = element.querySelector<HTMLElement>('[aria-selected="true"]');
    if (chosen && element.scrollWidth > element.clientWidth) {
      element.scrollTo({ left: chosen.offsetLeft - (element.clientWidth - chosen.offsetWidth) / 2, behavior: prefersStill() ? "instant" : "smooth" });
    }
    const measure = () => {
      const { offsetLeft: left = 0, offsetWidth: width = 0 } = element.querySelector<HTMLElement>('[aria-selected="true"]') ?? {};
      setMark((last) => (last.left === left && last.width === width ? last : { left, width }));
    };
    measure();
    if (typeof ResizeObserver !== "function") return;
    const observer = new ResizeObserver(measure);
    observer.observe(element);
    return () => observer.disconnect();
  }, [current, tabs.length, label]);

  function choose(id: Id) {
    open(id);
    setParams((old) => ({ ...Object.fromEntries(old), [PARAM]: id }), { replace: true, preventScrollReset: true });
  }

  function onKeyDown(event: KeyboardEvent) {
    const at = tabs.findIndex(({ id }) => id === current);
    const to = { ArrowRight: at + 1, ArrowLeft: at - 1, Home: 0, End: tabs.length - 1 }[event.key];
    if (to === undefined) return;
    event.preventDefault();
    const next = tabs[(to + tabs.length) % tabs.length].id;
    choose(next);
    list.current?.querySelector<HTMLElement>(`[data-opens="${next}"]`)?.focus();
  }

  return (
    <>
      <div className="tabs" role="tablist" aria-label={label} ref={list} onKeyDown={onKeyDown}>
        <span className="tabs-mark" style={{ width: mark.width, transform: `translateX(${mark.left}px)` }} />
        {tabs.map(({ id, label: name }) => (
          <button
            key={id}
            type="button"
            role="tab"
            id={`tab-${id}`}
            data-opens={id}
            aria-selected={id === current}
            aria-controls="tab-content"
            tabIndex={id === current ? 0 : -1}
            onClick={() => choose(id)}
          >
            {name}
          </button>
        ))}
      </div>
      <div className="panels" role="tabpanel" id="tab-content" aria-labelledby={`tab-${current}`} data-way={way || undefined}>
        {children(current)}
      </div>
    </>
  );
}
