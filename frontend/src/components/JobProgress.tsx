import { Link } from "react-router-dom";
import type { AnalysisJob } from "../api/types";
import { t } from "../i18n";
import { useCountUp } from "../lib/motion";
import { Scene } from "./Scene";
import { Card } from "./ui";

const ACTIVE = new Set(["queued", "running"]);

export const isActive = (job: AnalysisJob | null | undefined) => Boolean(job && ACTIVE.has(job.status));

/** Follows an analysis while the server works on it. `scene`: with the climb towards the door. */
export function JobProgress({ job, scene = false }: { job: AnalysisJob; scene?: boolean }) {
  const percent = Math.max(3, Math.min(100, Math.round(job.progress_percent || 0)));
  const shown = useCountUp(percent);
  return (
    <Card title={t("Analyse en cours")} voice="progress">
      <div className="working">
        {scene ? (
          <div className="working-scene">
            <Scene progress={percent} />
          </div>
        ) : (
          <div className="working-cv" aria-hidden="true">
            <i />
            <i />
            <i />
            <i />
            <b />
          </div>
        )}
        <div className="working-main">
          <div className="progress" role="progressbar" aria-label={t("Analyse en cours")} aria-valuenow={percent} aria-valuemin={0} aria-valuemax={100}>
            <div className="progress-bar" style={{ width: `${percent}%` }} />
          </div>
          <p>
            {t(job.progress_label) || (job.status === "queued" ? t("En file d'attente…") : t("Analyse en cours…"))} ({shown} %)
          </p>
          {job.analysis_id ? <Link to={`/analyse/${job.analysis_id}`}>{t("Voir les premières offres")}</Link> : null}
          <p className="muted small">{t("Vous pouvez quitter cette page : l'analyse continue sur le serveur.")}</p>
        </div>
      </div>
    </Card>
  );
}
