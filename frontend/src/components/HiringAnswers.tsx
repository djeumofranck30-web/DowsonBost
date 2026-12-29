import type { ApplicationFile } from "../api/company";
import { t } from "../i18n";

/** What the candidate answered when applying, with what the company had hoped for. */
export function AnswersView({ answers }: { answers: ApplicationFile["answers"] }) {
  if (!answers?.length) return null;
  const read = (kind: string, answer: string) => (!answer ? t("Pas de réponse") : kind !== "yesno" ? answer : answer === "yes" ? t("Oui") : t("Non"));
  return (
    <div>
      <h3>{t("Réponses aux questions")}</h3>
      <dl className="answers">
        {answers.map((one, index) => (
          <div key={index}>
            <dt>{t(one.text)}</dt>
            <dd>
              <span className="pre">{read(one.kind, one.answer)}</span>
              {one.ok === false ? <span className="tag tag-warn">{t("Différente de la réponse attendue")}</span> : null}
            </dd>
          </div>
        ))}
      </dl>
    </div>
  );
}

export function TestResult({ test }: { test: ApplicationFile["test"] }) {
  if (!test) return null;
  if (test.status !== "done") return <p className="muted">{test.status === "todo" ? t("Le candidat n'a pas encore passé le test.") : t("Le candidat passe le test en ce moment.")}</p>;
  return (
    <details>
      <summary>
        {t("Test de compétences : {score} sur {total}", { score: test.score ?? 0, total: test.total })}
      </summary>
      <dl className="answers">
        {test.answers?.map((one, index) => (
          <div key={index}>
            <dt>{one.text}</dt>
            <dd>
              {one.answer || t("Pas de réponse")}
              <span className={`tag ${one.answer === one.expected ? "" : "tag-warn"}`}>{one.answer === one.expected ? t("Juste") : t("Réponse juste : {answer}", { answer: one.expected })}</span>
            </dd>
          </div>
        ))}
      </dl>
    </details>
  );
}
