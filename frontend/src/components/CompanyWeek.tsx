import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Link } from "react-router-dom";
import { get, put } from "../api/client";
import type { CompanyTask, CompanyWeekData } from "../api/company";
import { useReadOnly } from "../auth/readOnly";
import { t } from "../i18n";
import { CompanyAgenda } from "./CompanyAgenda";
import { Icon, type IconName } from "./Icon";
import { Alert, Card, Checkbox, Loading } from "./ui";

const KEY = ["company", "week"];

/** What to do, why, and where. */
function describe({ kind, count, days, offer_id }: CompanyTask): { icon: IconName; text: string; to: string; action: string } {
  const offer = `/offres/${offer_id}`;
  switch (kind) {
    case "interviews":
      return { icon: "clock", text: t("Entretiens dans les 7 prochains jours : {count}", { count }), to: offer, action: t("Voir l'offre") };
    case "decide":
      return { icon: "check", text: t("Entretiens passés, décision à prendre : {count}", { count }), to: "/", action: t("Voir") };
    case "waiting":
      return {
        icon: "user",
        text: days > 0 ? t("Candidatures sans réponse : {count}, la plus ancienne depuis {days} j", { count, days }) : t("Candidatures sans réponse : {count}", { count }),
        to: offer,
        action: t("Répondre"),
      };
    case "messages":
      return { icon: "chat", text: t("Messages non lus : {count}", { count }), to: "/messages", action: t("Lire") };
    case "closing":
      return { icon: "bell", text: t("Cette offre ferme bientôt."), to: offer, action: t("Voir l'offre") };
    case "invite":
      return { icon: "search", text: t("Candidats qui correspondent, à inviter : {count}", { count }), to: offer, action: t("Voir les candidats") };
    case "restart":
      return {
        icon: "replay",
        text: count > 0 ? t("Vous recrutez de nouveau ? Candidats qui correspondent à cette offre : {count}", { count }) : t("Vous recrutez de nouveau ? Reprenez cette offre."),
        to: `${offer}/modifier`,
        action: t("Reprendre l'offre"),
      };
  }
}

/** The home page of a company: what waits for it. */
export function CompanyWeek() {
  const readOnly = useReadOnly();
  const queryClient = useQueryClient();
  const { data, error } = useQuery({ queryKey: KEY, queryFn: () => get<CompanyWeekData>("/company/week") });
  const save = useMutation({
    mutationFn: (summary: boolean) => put<{ summary: boolean }>("/company/week", { summary }),
    onSuccess: (change) => queryClient.setQueryData<CompanyWeekData>(KEY, (old) => old && { ...old, ...change }),
  });
  if (error) return <Alert>{error instanceof Error ? error.message : t("Chargement impossible.")}</Alert>;
  if (!data) return <Loading rows={1} />;
  const { results, agenda } = data;
  // The agenda already says it.
  const tasks = data.tasks.filter((task) => !agenda.length || !["interviews", "decide"].includes(task.kind));
  const got: Array<[IconName, string]> = [
    ...(results.applications ? [["user", t("Candidatures reçues : {count}", { count: results.applications })] as [IconName, string]] : []),
    ...(results.from_schools ? [["graduate", t("Dont venues d'écoles : {count}", { count: results.from_schools })] as [IconName, string]] : []),
    ...(results.followers ? [["bookmark", t("Nouveaux abonnés : {count}", { count: results.followers })] as [IconName, string]] : []),
    ...(results.schools ? [["graduate", t("Écoles qui ont partagé vos offres : {count}", { count: results.schools })] as [IconName, string]] : []),
  ];
  return (
    <>
      <CompanyAgenda agenda={agenda} />
      <Card title={t("À faire cette semaine")}>
        <div className="stack">
          {tasks.length ? (
            <ul className="week-tasks">
              {tasks.map((task) => {
                const { icon, text, action, to } = describe(task);
                // Somebody who only reads looks at the offer.
                const [label, path] = readOnly ? [t("Voir"), to.replace("/modifier", "")] : [action, to];
                return (
                  <li key={`${task.kind} ${task.offer_id}`}>
                    <Icon name={icon} />
                    <div>
                      <strong>{text}</strong>
                      {task.title ? <span className="muted small">{task.title}</span> : null}
                    </div>
                    <Link className="btn btn-secondary btn-small" to={path} aria-label={task.title ? `${label} : ${task.title}` : undefined}>
                      {label}
                    </Link>
                  </li>
                );
              })}
            </ul>
          ) : (
            <p className="muted">{t("Rien ne vous attend. Tout est à jour.")}</p>
          )}
          {got.length ? (
            <div>
              <h3>{t("Vos résultats des 7 derniers jours")}</h3>
              <ul className="week-tasks">
                {got.map(([icon, text]) => (
                  <li key={icon}>
                    <Icon name={icon} />
                    <span>{text}</span>
                  </li>
                ))}
              </ul>
            </div>
          ) : null}
          {data.email ? (
            <Checkbox
              label={t("M'envoyer un résumé le lundi matin par e-mail, seulement s'il y a du nouveau")}
              checked={data.summary}
              busy={save.isPending}
              onChange={(e) => save.mutate(e.target.checked)}
            />
          ) : null}
          <Alert>{save.error instanceof Error ? save.error.message : ""}</Alert>
        </div>
      </Card>
    </>
  );
}
