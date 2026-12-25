import { useRef, type PointerEvent } from "react";
import { prefersStill } from "./motion";

const START = 12;
const ENOUGH = 96;
const RETURN = { duration: 320, easing: "cubic-bezier(.2, .8, .2, 1)" };

/**
 * Card pushed aside with a finger: left or right. Not with a mouse, which selects text.
 * `onLeft` removes the card, `onRight` brings it back in place.
 */
export function useSwipe({ onLeft, onRight }: { onLeft?: () => void; onRight?: () => void }) {
  const drag = useRef<{ x: number; dx: number; moving: boolean } | null>(null);

  const move = (card: HTMLElement, dx: number) => {
    card.style.transform = dx ? `translateX(${dx}px)` : "";
    const box = card.parentElement;
    if (!box) return;
    box.dataset.side = dx < 0 ? "left" : dx > 0 ? "right" : "";
    box.dataset.ready = String(Math.abs(dx) >= ENOUGH);
  };

  function onPointerDown(event: PointerEvent<HTMLElement>) {
    const busy = (event.target as HTMLElement).closest("input, select, textarea, .detail");
    drag.current = event.pointerType === "touch" && !busy ? { x: event.clientX, dx: 0, moving: false } : null;
  }

  function onPointerMove(event: PointerEvent<HTMLElement>) {
    const state = drag.current;
    if (!state) return;
    const dx = event.clientX - state.x;
    if (!state.moving) {
      if (Math.abs(dx) < START) return;
      state.moving = true;
      event.currentTarget.setPointerCapture?.(event.pointerId);
    }
    const allowed = dx < 0 ? onLeft : onRight;
    state.dx = allowed ? dx : dx / 6; // resists on a side that does nothing
    move(event.currentTarget, state.dx);
  }

  function release(event: PointerEvent<HTMLElement>, act: boolean) {
    const state = drag.current;
    drag.current = null;
    if (!state?.moving) return;
    const card = event.currentTarget;
    const from = `translateX(${state.dx}px)`;
    const done = act && Math.abs(state.dx) >= ENOUGH;
    if (done && state.dx < 0 && onLeft) {
      onLeft();
      if (!prefersStill()) card.animate?.([{ transform: from }, { transform: "translateX(-110%)" }], { duration: 200, fill: "forwards", easing: "ease-in" });
      return;
    }
    move(card, 0);
    if (!prefersStill()) card.animate?.([{ transform: from }, { transform: "none" }], RETURN);
    if (done && state.dx > 0) onRight?.();
  }

  /** To call when the removal failed. */
  const reset = (card: HTMLElement | null) => {
    if (!card) return;
    card.getAnimations?.().forEach((animation) => animation.cancel());
    move(card, 0);
  };

  return {
    reset,
    handlers: {
      onPointerDown,
      onPointerMove,
      onPointerUp: (event: PointerEvent<HTMLElement>) => release(event, true),
      onPointerCancel: (event: PointerEvent<HTMLElement>) => release(event, false),
    },
  };
}
