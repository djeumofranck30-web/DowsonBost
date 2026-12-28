import { Link } from "react-router-dom";
import type { NewJobSummary } from "../api/newJob";
import { t } from "../i18n";
import { daysBetween, isoDay } from "../lib/trial";
import { Icon } from "./Icon";
import { Card } from "./ui";

/** Home page: the trial period under way, or an accepted offer to follow. */
export function NewJobCard({ job }: { job: NewJobSummary }) {
  const today = isoDay(new Date());
  const name = [job.title, job.company].filter(Boolean).join(" · ");
  const left = job.trial_end ? daysBetween(today, job.trial_end) : -1;
  const last = job.moods.at(-1);
  if (!job.started_on) {
    return (
      <Card title={t("Bravo pour votre nouveau poste !")} voice="new-job">
        <p>{t("{job} : suivez votre période d'essai, étape par étape, et gardez la date de fin en vue.", { job: name })}</p>
        <Link className="btn btn-primary" to={`/nouveau-poste?${new URLSearchParams({ poste: job.title, entreprise: job.company })}`}>
          <Icon name="walk" size={18} /> {t("Suivre mes premiers jours")}
        </Link>
      </Card>
    );
  }
  return (
    <Card title={t("Mes premiers jours en poste")} voice="new-job">
      <p>
        <strong>{name}</strong>
        {left > 1 ? ` · ${t("{count} jours avant la fin de votre essai", { count: left })}` : ""}
      </p>
      <Link className="btn btn-secondary" to="/nouveau-poste">
        {!last || daysBetween(last.day, today) >= 6 ? t("Dire comment ça se passe") : t("Voir mes étapes")}
      </Link>
    </Card>
  );
}
