import type { ReactNode } from "react";
import { Scene } from "./Scene";

/** Coloured opening of a home page. */
export function Hero({ title, text, children }: { title: string; text?: string; children?: ReactNode }) {
  return (
    <header className="hero">
      <div className="hero-text">
        <h1>{title}</h1>
        {text ? <p>{text}</p> : null}
        {children}
      </div>
      <Scene />
    </header>
  );
}
