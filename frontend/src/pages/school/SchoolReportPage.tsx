import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { get, post } from "../../api/client";
import type { SchoolReport } from "../../api/school";
import { Stats } from "../../components/Stats";
import { Alert, Button, Card, Loading, PageProblem } from "../../components/ui";
import { t } from "../../i18n";
import { formatDate, formatMonth } from "../../lib/format";
import { OutcomesCard } from "./OutcomesCard";

const KEY = ["school", "report"];

/** Students whose answer is old: the school has them asked, once a month at most. */
function SilentStudents({ silent, to_ask }: SchoolReport) {
  const queryClient = useQueryClient();
  const ask = useMutation({
    mutationFn: () => post<{ asked: number }>("/school/ask-news"),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: KEY }),
  });
  if (!silent) return <p>{t("Tous vos élèves qui cherchent ont donné des nouvelles ces 30 derniers jours.")}</p>;
  return (
    <div className="stack">
      <p>{t("Élèves sans nouvelles depuis plus de 30 jours : {count}. Certains ont peut-être déjà trouvé.", { count: silent })}</p>
      {ask.data ? (
        <Alert kind="success">{t("E-mails envoyés : {count}. Le bilan se met à jour dès qu'un élève répond.", { count: ask.data.asked })}</Alert>
      ) : to_ask ? (
        <div className="no-print">
          <Button type="button" busy={ask.isPending} onClick={() => ask.mutate()}>
            {t("Leur demander par e-mail ({count})", { count: to_ask })}
          </Button>
        </div>
      ) : (
        <p className="muted small">{t("Vous leur avez déjà écrit ce mois-ci.")}</p>
      )}
      <Alert>{ask.error instanceof Error ? ask.error.message : ""}</Alert>
    </div>
  );
}

/** Numbers only, to read, print or keep as a PDF. */
export function SchoolReportPage() {
  const { data, isLoading, error } = useQuery({ queryKey: KEY, queryFn: () => get<SchoolReport>("/school/report") });
  if (isLoading) return <Loading />;
  if (!data) return <PageProblem title={t("Bilan de vos élèves")} error={error} />;
  const { students, found, searching, median_days, hired_here } = data;
  // The empty months before the first student say nothing.
  const first = data.months.map((line) => line.joined + line.found > 0).lastIndexOf(true);
  return (
    <div className="page report">
      <h1>{t("Bilan de vos élèves")}</h1>
      <p className="muted">{t("{school}, {city}. Chiffres du {date}.", { school: data.name, city: data.city, date: formatDate(data.made_at, false) })}</p>
      {students ? (
        <>
          <Stats
            items={[
              { icon: "user", value: students, label: t("élèves inscrits") },
              { icon: "graduate", value: found, label: t("ont trouvé un contrat") },
              { icon: "search", value: searching, label: t("cherchent encore") },
              { icon: "trend", value: Math.round((found / students) * 100), label: t("de vos élèves ont trouvé"), format: (n) => `${n} %` },
            ]}
          />
          <Card title={t("Des chiffres à jour")}>
            <SilentStudents {...data} />
          </Card>
          {data.outcomes ? <OutcomesCard outcomes={data.outcomes} /> : null}
          <Card title={t("Mois par mois")}>
            <div className="stack">
              <table className="table">
                <thead>
                  <tr>
                    <th scope="col">{t("Mois")}</th>
                    <th scope="col">{t("Élèves inscrits")}</th>
                    <th scope="col">{t("Contrats trouvés")}</th>
                  </tr>
                </thead>
                <tbody>
                  {data.months.slice(0, first + 1).map((line) => (
                    <tr key={line.month}>
                      <td>{formatMonth(line.month)}</td>
                      <td>{line.joined}</td>
                      <td>{line.found}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
              <ul className="plain-list">
                {hired_here ? <li>{t("Élèves recrutés par une entreprise de DowsonBost : {count}", { count: hired_here })}</li> : null}
                {median_days === null ? null : <li>{t("La moitié des élèves qui ont trouvé l'ont fait en {count} jours ou moins après leur inscription.", { count: median_days })}</li>}
              </ul>
              <p className="muted small">{t("Un contrat est compté quand une entreprise de DowsonBost retient l'élève, ou quand l'élève le dit. Un élève qui quitte votre espace n'est plus compté.")}</p>
            </div>
          </Card>
          <div className="no-print">
            <Button type="button" variant="secondary" onClick={() => window.print()}>
              {t("Imprimer ou enregistrer en PDF")}
            </Button>
          </div>
        </>
      ) : (
        <Card>
          <p>{t("Votre bilan se remplira dès que vos premiers élèves rejoindront votre espace.")}</p>
        </Card>
      )}
    </div>
  );
}
