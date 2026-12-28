import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState, type FormEvent } from "react";
import { Link, useNavigate, useSearchParams } from "react-router-dom";
import { del, get, post } from "../api/client";
import type { Practice, PracticeLine, PracticeStart } from "../api/practice";
import type { ApplicationEntry } from "../api/types";
import { useAuth } from "../auth/AuthContext";
import { Icon } from "../components/Icon";
import { ScoreBadge } from "../components/Score";
import { Alert, Button, Card, Field, Select, TextInput } from "../components/ui";
import { t } from "../i18n";
import { formatDate } from "../lib/format";

/** Starts a simulation and opens it. */
export function useStartPractice() {
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (body: PracticeStart) => post<Practice>("/me/interview-practices", body),
    onSuccess: (practice) => {
      queryClient.setQueryData(["practice", practice.id], practice);
      navigate(`/simulation/${practice.id}`);
    },
  });
}

const STEPS = [
  { icon: "chat", title: () => t("5 questions"), text: () => t("Une à la fois, tirées de l'offre et de votre CV.") },
  { icon: "mic", title: () => t("Vos réponses"), text: () => t("À voix haute ou par écrit, à votre rythme.") },
  { icon: "check", title: () => t("Vos conseils"), text: () => t("Une note, ce qui marche et une meilleure version de chaque réponse.") },
] as const;

/** Choice of the interview to rehearse, and the earlier ones. An offer may already be chosen in the address. */
export function PracticePage() {
  const { user } = useAuth();
  const [params] = useSearchParams();
  const queryClient = useQueryClient();
  const applications = useQuery({
    queryKey: ["applications"],
    queryFn: () => get<{ applications: ApplicationEntry[] }>("/applications").then((r) => r.applications),
  }).data;
  const practices = useQuery({ queryKey: ["practices"], queryFn: () => get<{ practices: PracticeLine[] }>("/me/interview-practices").then((r) => r.practices) }).data ?? [];
  const [title, setTitle] = useState(user?.target_job_title ?? "");
  const [chosen, setChosen] = useState(params.get("candidature") ?? "");
  const start = useStartPractice();
  const forget = useMutation({
    mutationFn: (id: number) => del(`/me/interview-practices/${id}`),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ["practices"] }),
  });
  const offer = Number(params.get("offre")) || 0;
  const live = (applications ?? []).filter((entry) => !["rejected", "archived"].includes(entry.application_status));

  function submit(event: FormEvent) {
    event.preventDefault();
    start.mutate(chosen ? { result_id: Number(chosen) } : { title: title.trim() });
  }

  return (
    <div className="page">
      <h1>{t("Simulation d'entretien")}</h1>
      <p className="muted">{t("Entraînez-vous sans témoin. Aucune entreprise ne voit vos réponses ni ne sait que vous vous exercez : seule l'intelligence artificielle les lit, pour vous conseiller.")}</p>
      <ol className="practice-steps">
        {STEPS.map(({ icon, title: name, text }, index) => (
          <li key={icon} style={{ animationDelay: `${index * 110}ms` }}>
            <Icon name={icon} size={26} />
            <strong>{name()}</strong>
            <span className="muted small">{text()}</span>
          </li>
        ))}
      </ol>
      {offer ? (
        <Card title={t("Pour l'offre que vous regardiez")}>
          <Button type="button" busy={start.isPending} onClick={() => start.mutate({ offer_id: offer })}>
            {t("Commencer la simulation")}
          </Button>
        </Card>
      ) : null}
      <form className="card stack" onSubmit={submit}>
        <h2>{t("Quel entretien voulez-vous préparer ?")}</h2>
        {live.length ? (
          <Field label={t("Une de mes candidatures")}>
            <Select value={chosen} onChange={(e) => setChosen(e.target.value)}>
              <option value="">{t("Aucune : un métier en général")}</option>
              {live.map((entry) => (
                <option key={entry.result_id} value={entry.result_id}>
                  {[entry.job.title, entry.job.company].filter(Boolean).join(" · ")}
                </option>
              ))}
            </Select>
          </Field>
        ) : null}
        {chosen ? null : (
          <Field label={t("Métier")}>
            <TextInput required minLength={2} maxLength={160} placeholder={t("ex. Vendeur")} value={title} onChange={(e) => setTitle(e.target.value)} />
          </Field>
        )}
        <div>
          <Button type="submit" variant={offer ? "secondary" : "primary"} busy={start.isPending}>
            {start.isPending ? t("Le recruteur prépare ses questions…") : t("Commencer la simulation")}
          </Button>
        </div>
        <Alert>{start.error instanceof Error ? start.error.message : ""}</Alert>
      </form>
      {practices.length ? (
        <Card title={t("Mes simulations")}>
          <ul className="team">
            {practices.map((line) => (
              <li className="row practice-line" key={line.id}>
                <ScoreBadge score={line.score ?? 0} />
                <div className="app-main">
                  <h3>
                    <Link to={`/simulation/${line.id}`}>{line.title || t("Entretien")}</Link>
                  </h3>
                  <p className="muted small">{[line.company, formatDate(line.finished_at)].filter(Boolean).join(" · ")}</p>
                </div>
                <button type="button" className="link-button" disabled={forget.isPending} aria-label={t("Supprimer la simulation : {title}", { title: line.title })} onClick={() => forget.mutate(line.id)}>
                  {t("Supprimer")}
                </button>
              </li>
            ))}
          </ul>
        </Card>
      ) : null}
    </div>
  );
}
