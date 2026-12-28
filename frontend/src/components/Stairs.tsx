import { useEffect, useRef, useState } from "react";
import { t } from "../i18n";
import { Icon } from "./Icon";
import { Person } from "./Scene";

export interface Stair {
  id: string;
  label: string;
}

/**
 * The steps of a form, drawn as the stairs of the site: the person jumps to the one being filled in.
 * Without `onOpen`, the stairs only show the way.
 */
export function Stairs({ label, steps, at, onOpen }: { label: string; steps: Stair[]; at: number; onOpen?: (step: number) => void }) {
  const [jumps, setJumps] = useState(0);
  const last = useRef(at);
  useEffect(() => {
    if (last.current !== at) setJumps((count) => count + 1);
    last.current = at;
  }, [at]);
  return (
    <div className="stairs" style={{ "--at": at, "--count": steps.length } as React.CSSProperties}>
      <svg className="stairs-person" viewBox="190 72 56 128" aria-hidden="true">
        <g className={jumps ? "scene-hop" : undefined} key={jumps}>
          <Person />
        </g>
      </svg>
      <ol aria-label={label}>
        {steps.map((step, index) => {
          const done = index < at;
          const content = (
            <>
              <span className="stairs-dot">{done ? <Icon name="check" size={16} /> : index + 1}</span>
              <span>{step.label}</span>
              {done ? <span className="sr-only">{t("(fait)")}</span> : null}
            </>
          );
          return (
            <li key={step.id} className={index <= at ? "stairs-lit" : ""} style={{ "--rank": index } as React.CSSProperties}>
              {onOpen ? (
                <button type="button" data-opens={step.id} aria-current={index === at ? "step" : undefined} onClick={() => onOpen(index)}>
                  {content}
                </button>
              ) : (
                <div aria-current={index === at ? "step" : undefined}>{content}</div>
              )}
            </li>
          );
        })}
      </ol>
    </div>
  );
}
