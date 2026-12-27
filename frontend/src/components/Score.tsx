import { t } from "../i18n";
import { scoreTone } from "../lib/format";
import { useCountUp } from "../lib/motion";

/** Score out of 100, in a ring that fills up. */
export function ScoreBadge({ score, pending = false }: { score: number; pending?: boolean }) {
  const shown = useCountUp(pending ? 0 : score);
  if (pending) {
    return (
      <span className="score score-pending" role="img" aria-label={t("Pas encore notée")} title={t("Pas encore notée")}>
        <Ring value={25} />
        <span>…</span>
      </span>
    );
  }
  return (
    <span className={`score score-${scoreTone(score)}`} role="img" aria-label={t("Score : {score} sur 100", { score })}>
      <Ring value={score} />
      <span>{shown}</span>
    </span>
  );
}

function Ring({ value }: { value: number }) {
  return (
    <svg className="score-ring" viewBox="0 0 60 60" aria-hidden="true">
      <circle cx="30" cy="30" r="26" className="score-track" />
      <circle cx="30" cy="30" r="26" className="score-fill" pathLength={100} strokeDasharray={`${Math.max(0, Math.min(100, value))} 100`} />
    </svg>
  );
}
