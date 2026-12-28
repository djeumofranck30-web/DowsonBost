import { useRef } from "react";
import { Link } from "react-router-dom";
import type { Outcomes, OutcomeStage, Situation } from "../../api/school";
import { Card } from "../../components/ui";
import { msg, t } from "../../i18n";
import { formatDate } from "../../lib/format";
import { useCountUp } from "../../lib/motion";
import { useSeen } from "../../lib/useSeen";

const SITUATIONS: Record<Situation, string> = {
  job: msg("Travaillent"),
  studies: msg("Continuent leurs études"),
  searching: msg("Cherchent un emploi"),
  other: msg("Autre situation"),
};

const TITLES: Record<number, string> = { 6: msg("Après 6 mois"), 12: msg("Après 12 mois") };

function RateRing({ rate, title }: { rate: number | null; title: string }) {
  const shown = useCountUp(rate ?? 0, 1200);
  return (
    <div className="rate-ring" role="img" aria-label={rate === null ? t("{title} : pas encore de taux", { title }) : t("{title} : {rate} % travaillent", { title, rate })}>
      <svg viewBox="0 0 120 120" aria-hidden="true">
        <circle cx="60" cy="60" r="52" className="rate-track" />
        {rate ? <circle cx="60" cy="60" r="52" className="rate-fill" pathLength={100} strokeDasharray={`${rate} 100`} /> : null}
      </svg>
      <strong aria-hidden="true">{rate === null ? "–" : `${shown} %`}</strong>
    </div>
  );
}

function Stage({ figures, least }: { figures: OutcomeStage; least: number }) {
  const { stage, concerned, answered, situations, rate } = figures;
  return (
    <section className="outcome-stage">
      <h3>{t(TITLES[stage])}</h3>
      <RateRing rate={rate} title={t(TITLES[stage])} />
      <p className="muted small">{t("{count} réponses sur {total} anciens élèves", { count: answered, total: concerned })}</p>
      {situations ? (
        <dl className="outcome-bars">
          {(Object.keys(SITUATIONS) as Situation[]).map((name) => (
            <div key={name}>
              <dt>{t(SITUATIONS[name])}</dt>
              <dd>
                <span className="meter" aria-hidden="true">
                  <span className="meter-fill meter-main" style={{ width: `${(situations[name] / answered) * 100}%` }} />
                </span>
                {situations[name]}
              </dd>
            </div>
          ))}
        </dl>
      ) : (
        <p className="small">
          {concerned
            ? t("Les chiffres s'affichent à partir de {count} réponses, pour que personne ne soit reconnu.", { count: least })
            : t("Aucun groupe n'a encore fini sa formation depuis assez longtemps.")}
        </p>
      )}
    </section>
  );
}

/** What becomes of the students after the training. Drawn again once on the screen, so that the rings are seen filling. */
export function OutcomesCard({ outcomes }: { outcomes: Outcomes }) {
  const box = useRef<HTMLDivElement>(null);
  const seen = useSeen(box);
  const { stages, groups, undated, least } = outcomes;
  return (
    <Card title={t("Insertion à 6 et 12 mois")}>
      <div className="stack" ref={box}>
        <p>{t("La part de vos anciens élèves qui travaillent, 6 puis 12 mois après la fin de leur formation. Le site leur pose la question, vous n'avez rien à faire.")}</p>
        <div className="outcome-stages">
          {stages.map((figures) => (
            <Stage key={`${figures.stage}-${seen}`} figures={figures} least={least} />
          ))}
        </div>
        {groups.length ? (
          <table className="table">
            <thead>
              <tr>
                <th scope="col">{t("Groupe")}</th>
                <th scope="col">{t("Fin de la formation")}</th>
                {stages.map(({ stage }) => (
                  <th scope="col" key={stage}>
                    {t(TITLES[stage])}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {groups.map((group) => (
                <tr key={group.id}>
                  <td>{group.name}</td>
                  <td>{formatDate(group.ends_on, false)}</td>
                  {group.rates.map((rate, index) => (
                    <td key={stages[index].stage}>{rate === null ? "–" : `${rate} %`}</td>
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
        ) : null}
        {undated ? (
          <p className="no-print">
            {t("Élèves sans date de fin de formation : {count}. Ils ne recevront pas la question.", { count: undated })}{" "}
            <Link to="/eleves">{t("Ajouter la date à leur groupe")}</Link>
          </p>
        ) : null}
        <details>
          <summary>{t("Comment ce taux est calculé")}</summary>
          <p className="small">
            {t("On divise les anciens élèves qui travaillent par tous ceux qui ont répondu, sans compter ceux qui continuent leurs études. Chacun répond pour lui-même, et vous ne voyez pas qui a répondu quoi. Ces chiffres ne remplacent pas les taux officiels du site InserJeunes.")}
          </p>
        </details>
      </div>
    </Card>
  );
}
