import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { Link } from "react-router-dom";
import { get, put } from "../api/client";
import type { Week } from "../api/types";
import { t } from "../i18n";
import { Alert, Card, Checkbox, Loading } from "./ui";

const GOALS = [3, 5, 10, 15];
// Under « today »: whatever refreshes the home page refreshes the week too.
const KEY = ["today", "week"];

/** The goal of the week, how far it is, and what is new since Monday. */
export function MyWeek() {
  const queryClient = useQueryClient();
  const { data, error } = useQuery({ queryKey: KEY, queryFn: () => get<Week>("/me/week") });
  const [choosing, setChoosing] = useState(false);
  const save = useMutation({
    mutationFn: (change: { goal?: number; summary?: boolean }) => put<Week>("/me/week", change),
    onSuccess: (week) => {
      queryClient.setQueryData(KEY, week);
      queryClient.invalidateQueries({ queryKey: ["notifications"] });
      setChoosing(false);
    },
  });
  if (error) return <Alert>{error instanceof Error ? error.message : t("Chargement impossible.")}</Alert>;
  if (!data) return <Loading rows={1} />;

  const { goal, sent } = data;
  const left = goal - sent;
  const news: Array<{ text: string; to?: string; count: number }> = [
    { count: data.company_offers, to: "/offres", text: t("Nouvelles offres d'entreprises : {count}", { count: data.company_offers }) },
    { count: data.found_offers, text: t("Nouvelles offres de vos analyses : {count}", { count: data.found_offers }) },
    { count: data.followups, to: "/candidatures", text: t("À relancer : {count}", { count: data.followups }) },
    { count: data.answers, to: "/candidatures", text: t("Réponses reçues : {count}", { count: data.answers }) },
    { count: data.interviews, to: "/candidatures", text: t("Entretiens obtenus : {count}", { count: data.interviews }) },
  ].filter(({ count }) => count > 0);

  return (
    <Card
      title={t("Ma semaine")}
      voice="week"
      actions={
        goal && !choosing ? (
          <button type="button" className="link-button" onClick={() => setChoosing(true)}>
            {t("Changer mon objectif")}
          </button>
        ) : null
      }
    >
      <div className="stack">
        {goal && !choosing ? (
          <div className="week-goal">
            <p>
              <strong>{sent}</strong> {t("sur {goal} candidatures", { goal })}
            </p>
            <div className="meter" role="progressbar" aria-label={t("Objectif de la semaine")} aria-valuenow={Math.min(sent, goal)} aria-valuemin={0} aria-valuemax={goal}>
              <div className="meter-fill meter-profile" style={{ width: `${Math.min(100, (sent / goal) * 100)}%` }} />
            </div>
            <p className="muted small">
              {left > 0 ? t("Encore {count} avant dimanche soir.", { count: left }) : t("Objectif atteint, bravo !")}
            </p>
          </div>
        ) : (
          <div>
            <p id="week-question">{t("Combien de candidatures voulez-vous envoyer par semaine ?")}</p>
            <div className="chips" role="group" aria-labelledby="week-question">
              {GOALS.map((choice) => (
                <button
                  key={choice}
                  type="button"
                  className={`chip ${choice === goal ? "chip-on" : ""}`}
                  aria-pressed={choice === goal}
                  disabled={save.isPending}
                  onClick={() => save.mutate({ goal: choice })}
                >
                  {choice}
                </button>
              ))}
              {goal ? (
                <button type="button" className="link-button" disabled={save.isPending} onClick={() => save.mutate({ goal: 0 })}>
                  {t("Sans objectif")}
                </button>
              ) : null}
            </div>
          </div>
        )}
        {news.length ? (
          <ul className="week-news">
            {news.map(({ text, to }) => (
              <li key={text}>{to ? <Link to={to}>{text}</Link> : text}</li>
            ))}
          </ul>
        ) : (
          <p className="muted">{t("Rien de nouveau depuis lundi. Une nouvelle analyse peut trouver d'autres offres.")}</p>
        )}
        {data.email ? (
          <Checkbox
            label={t("M'envoyer un résumé le lundi matin par e-mail, seulement s'il y a du nouveau")}
            checked={data.summary}
            disabled={save.isPending}
            onChange={(e) => save.mutate({ summary: e.target.checked })}
          />
        ) : null}
        <Alert>{save.error instanceof Error ? save.error.message : ""}</Alert>
      </div>
    </Card>
  );
}
