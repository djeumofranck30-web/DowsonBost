import { useState } from "react";
import { Link } from "react-router-dom";
import { t } from "../i18n";
import { Icon, type IconName } from "./Icon";
import { Button, Card } from "./ui";

export interface FirstStep {
  icon: IconName;
  title: string;
  why: string;
  done: boolean;
  /** Without it, what to do is on the same page. */
  link?: { to: string; label: string };
}

const hiddenKey = (account: number) => `dowsonbost.first-steps-hidden.${account}`;

/** Home page of a new company or school. Goes away once everything is done, or when they ask. */
export function FirstSteps({ account, steps }: { account: number; steps: FirstStep[] }) {
  const [hidden, setHidden] = useState(() => localStorage.getItem(hiddenKey(account)) === "1");
  const done = steps.filter((step) => step.done).length;
  if (hidden || done === steps.length) return null;
  const next = steps.findIndex((step) => !step.done);
  function hide() {
    localStorage.setItem(hiddenKey(account), "1");
    setHidden(true);
  }
  return (
    <Card
      title={t("Vos premiers pas : {done} sur {total}", { done, total: steps.length })}
      actions={
        <Button type="button" variant="secondary" onClick={hide}>
          {t("Masquer")}
        </Button>
      }
    >
      <ol className="week-tasks">
        {steps.map((step, index) => (
          <li key={step.title}>
            <Icon name={step.done ? "check" : step.icon} />
            <div>
              <strong>{step.title}</strong>
              <span className="muted small">{step.done ? t("C'est fait.") : step.why}</span>
            </div>
            {!step.done && step.link ? (
              <Link className={`btn btn-small ${index === next ? "btn-primary" : "btn-secondary"}`} to={step.link.to}>
                {step.link.label}
              </Link>
            ) : null}
          </li>
        ))}
      </ol>
    </Card>
  );
}
