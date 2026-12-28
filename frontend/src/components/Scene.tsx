import { useEffect, useState } from "react";
import { prefersStill } from "../lib/motion";

const LAST_STEP = 4;
const HOP_MS = 620;

/** Goes up or down one step at a time until the target. */
function useClimb(target: number): number {
  const [step, setStep] = useState(() => (prefersStill() ? target : 0));
  useEffect(() => {
    if (step === target) return;
    if (prefersStill()) {
      setStep(target);
      return;
    }
    const timer = setTimeout(() => setStep(step + Math.sign(target - step)), HOP_MS);
    return () => clearTimeout(timer);
  }, [step, target]);
  return step;
}

/** Drawn at its place on the third step of the scene. */
export function Person() {
  return (
    <>
      <path className="scene-leg" d="M221 146l-13 24 1 28M223 146l17 14-3 6" />
      <path className="scene-body" d="M212 106q12-9 22 1l-3 42h-20z" />
      <path className="scene-arm" d="M215 112l-11 20 4 14M231 112l12 13 12-7" />
      <rect className="scene-bag" x="195" y="145" width="26" height="18" rx="3" />
      <circle className="scene-head" cx="225" cy="89" r="11" />
      <path className="scene-hair" d="M213 90a12 12 0 0 1 21-9q-6 6-13 4-1 6-8 5z" />
    </>
  );
}

/**
 * Someone climbing towards an open door: the picture of the app.
 * With `progress` (0 to 100), the climb follows the analysis under way.
 */
export function Scene({ progress }: { progress?: number }) {
  const target = progress === undefined ? LAST_STEP - 1 : Math.min(LAST_STEP, Math.floor((progress / 100) * (LAST_STEP + 1)));
  const step = useClimb(target);
  const steps = [0, 1, 2, 3, 4];
  return (
    <svg className="scene" viewBox="0 0 480 300" preserveAspectRatio="xMaxYMax meet" aria-hidden="true">
      <circle className="scene-ring" cx="392" cy="96" r="88" />
      <circle className="scene-sun" cx="392" cy="96" r="88" />
      <g className="scene-cloud">
        <path d="M58 92a20 20 0 0 1 37-10 16 16 0 0 1 27 10z" />
        <path d="M196 50a15 15 0 0 1 28-7 12 12 0 0 1 20 7z" />
      </g>
      {steps.map((i) => (
        <g key={i} className="scene-step" style={{ animationDelay: `${i * 90}ms` }}>
          <rect className="scene-stair" x={40 + i * 72} y={262 - i * 32} width={i === 4 ? 160 : 72} height={60 + i * 32} />
          <rect className="scene-edge" x={40 + i * 72} y={262 - i * 32} width={i === 4 ? 160 : 72} height="7" />
          <rect className="scene-shade" x={40 + i * 72} y={269 - i * 32} width="10" height={60 + i * 32} />
        </g>
      ))}
      <g className="scene-door">
        <rect className="scene-frame" x="376" y="24" width="72" height="110" rx="3" />
        <rect className="scene-light" x="383" y="31" width="58" height="103" />
        <path className="scene-glow" d="M383 134h58l-22 7h-92z" />
        <path className="scene-panel" d="M441 31l26 11v104l-26-12z" />
        <circle className="scene-knob" cx="460" cy="92" r="3" />
      </g>
      <g className="scene-person" style={{ transform: `translate(${(step - 2) * 72}px, ${(2 - step) * 32}px)` }}>
        <g className={step === target ? "scene-rest" : "scene-hop"} key={step}>
          <Person />
        </g>
      </g>
    </svg>
  );
}
