import type { PointerEvent, ReactNode } from "react";
import { Scene } from "./Scene";

/** The sky follows the mouse a little. */
function followPointer(event: PointerEvent<HTMLElement>) {
  const box = event.currentTarget.getBoundingClientRect();
  event.currentTarget.style.setProperty("--mx", String((event.clientX - box.left) / box.width - 0.5));
  event.currentTarget.style.setProperty("--my", String((event.clientY - box.top) / box.height - 0.5));
}

/** Coloured opening of a home page. `progress`: advance of the analysis under way. */
export function Hero({ title, text, progress, children }: { title: string; text?: string; progress?: number; children?: ReactNode }) {
  return (
    <header className="hero" data-voice="hero" onPointerMove={followPointer}>
      <div className="hero-text">
        <h1>{title}</h1>
        {text ? <p>{text}</p> : null}
        {children}
      </div>
      <Scene progress={progress} />
    </header>
  );
}
