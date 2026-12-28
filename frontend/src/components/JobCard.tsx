import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useId, useRef, useState } from "react";
import { get, patch, post } from "../api/client";
import type { DashboardResult, FullResult } from "../api/types";
import { useSwipe } from "../lib/swipe";
import { useAvailability } from "./Availability";
import { ApplyPanel } from "./ApplyPanel";
import { Collapse } from "./Collapse";
import { InterviewPanel } from "./InterviewPanel";
import { SelfApply } from "./SelfApply";
import { ScoreBadge } from "./Score";
import { StatusSelect, useStatusChange } from "./StatusSelect";
import { TravelTag } from "./Travel";
import { Alert, Button, Loading } from "./ui";
import { asTextList, formatDate, scoreTone } from "../lib/format";
import { t } from "../i18n";

function SubScores({ result }: { result: DashboardResult }) {
  const m = result.match;
  const rows: Array<[string, number]> = [
    [t("Compétences"), m.score_competences],
    [t("Expérience"), m.score_experiences],
    [t("Intitulé"), m.score_titre],
    [t("Localisation"), m.score_localisation],
  ];
  return (
    <div className="subscores">
      {rows.map(([label, value]) => (
        <div key={label} className="subscore">
          <span>{label}</span>
          <div className="meter">
            <div className={`meter-fill score-${scoreTone(value ?? 0)}`} style={{ width: `${value ?? 0}%` }} />
          </div>
          <span className="subscore-value">{value ?? "—"}</span>
        </div>
      ))}
    </div>
  );
}

function ResultDetail({ resultId, prepare }: { resultId: number; prepare?: number }) {
  const { data, isLoading, error } = useQuery({
    queryKey: ["result", resultId],
    queryFn: () => get<FullResult>(`/results/${resultId}`),
  });
  // The analysis only scores offers; the full report is written on first opening.
  const pending = Boolean(data?.match.details_pending);
  const report = useQuery({
    queryKey: ["result-analysis", resultId],
    queryFn: () => post<FullResult>(`/results/${resultId}/analysis`),
    enabled: pending,
    retry: false,
    staleTime: Infinity,
    refetchOnWindowFocus: false,
  });
  const applyPanel = useRef<HTMLDivElement>(null);
  const loaded = Boolean(data);
  useEffect(() => {
    if (!prepare || !loaded) return;
    // Once the card has unfolded: before that the panel is not at its place yet.
    const timer = setTimeout(() => applyPanel.current?.scrollIntoView?.({ behavior: "smooth", block: "center" }), 420);
    return () => clearTimeout(timer);
  }, [prepare, loaded]);
  if (isLoading) return <Loading rows={1} />;
  if (error || !data) return <Alert>{t("Impossible de charger le détail.")}</Alert>;
  const m = (pending && report.data?.match) || data.match;
  const sections: Array<[string, string[]]> = [
    [t("Compétences"), asTextList(m.analyse_competences)],
    [t("Expérience"), asTextList(m.analyse_experiences)],
    [t("Mots-clés absents de votre CV"), asTextList(m.mots_cles_manquants)],
    [t("Modifications conseillées pour le CV"), asTextList(m.modifications_cv)],
    [t("Conseils"), asTextList(m.conseils)],
  ];
  const description = typeof data.job.description === "string" ? data.job.description : "";
  const unrated = Boolean(m.score_pending);
  return (
    <div className="detail stack">
      {unrated ? null : <SubScores result={{ ...data, match: m }} />}
      {m.synthese_ats ? <p>{m.synthese_ats}</p> : null}
      {m.titre_cv_recommande ? (
        <p>
          <strong>{t("Titre de CV conseillé :")}</strong> {m.titre_cv_recommande}
        </p>
      ) : null}
      {pending && report.isFetching ? <p className="muted">{t("Rédaction de l'analyse détaillée…")}</p> : null}
      {pending && report.error ? (
        <div className="stack">
          <Alert>{report.error instanceof Error ? report.error.message : t("Analyse détaillée indisponible.")}</Alert>
          <Button type="button" variant="secondary" onClick={() => report.refetch()} disabled={report.isFetching}>
            {t("Réessayer")}
          </Button>
        </div>
      ) : null}
      {sections
        .filter(([, items]) => items.length > 0)
        .map(([title, items]) => (
          <div key={title}>
            <h3>{title}</h3>
            <ul>
              {items.map((item, index) => (
                <li key={index}>{item}</li>
              ))}
            </ul>
          </div>
        ))}
      {description ? (
        <details>
          <summary>{t("Description de l'offre")}</summary>
          <p className="pre">{description}</p>
        </details>
      ) : null}
      {data.job.recruiter_email ? <p className="muted small">{t("Recruteur : {email}", { email: data.job.recruiter_email })}</p> : null}
      <div ref={applyPanel}>
        <ApplyPanel result={data} />
      </div>
      <InterviewPanel resultId={resultId} />
    </div>
  );
}

/** One offer: score, link, status, and the full analysis on demand. `prepare`: changes to open it on the application. */
export function JobCard({ result, prepare }: { result: DashboardResult; prepare?: number }) {
  const queryClient = useQueryClient();
  const [open, setOpen] = useState(false);
  useEffect(() => {
    if (prepare) setOpen(true);
  }, [prepare]);
  const [applying, setApplying] = useState(false);
  const [dismissed, setDismissed] = useState(false);
  const dismiss = useMutation({
    mutationFn: (hide: boolean) =>
      patch(`/applications/${result.result_id}`, {
        status: hide ? "archived" : result.application_status,
        notes: result.notes,
      }),
    onSuccess: (_, hide) => {
      setDismissed(hide);
      // The lists themselves are kept, so that the choice can be undone here.
      queryClient.invalidateQueries({ queryKey: ["analysis-results"], refetchType: "none" });
      queryClient.invalidateQueries({ queryKey: ["today"], refetchType: "none" });
    },
  });
  const canDismiss = ["new", "saved"].includes(result.application_status);
  const save = useStatusChange([["analysis-results", result.analysis_id]]);
  const card = useRef<HTMLElement>(null);
  const title = useId();
  const swipe = useSwipe({
    onLeft: canDismiss ? () => dismiss.mutate(true, { onError: () => swipe.reset(card.current) }) : undefined,
    onRight:
      result.application_status === "new"
        ? () => save.mutate({ resultId: result.result_id, status: "new", notes: result.notes, next: "saved" })
        : undefined,
  });
  const job = result.job;
  // Only reads the answer: the panels below ask for it.
  const checked = useAvailability(result.result_id, false).data?.status;
  const offline = checked === "closed" || (checked !== "open" && Boolean(job.offline));
  const link = job.apply_url || job.url;
  if (dismissed) {
    return (
      <article className="job job-dismissed" data-key={result.result_id}>
        <span className="muted">{t("« {title} » ne vous sera plus proposée.", { title: job.title || t("Offre") })}</span>
        <button type="button" className="link-button" autoFocus disabled={dismiss.isPending} onClick={() => dismiss.mutate(false)}>
          {t("Annuler")}
        </button>
      </article>
    );
  }
  return (
    <div className="swipe" data-key={result.result_id}>
      <span className="swipe-hint swipe-save" aria-hidden="true">
        {t("Enregistrer")}
      </span>
      <span className="swipe-hint swipe-away" aria-hidden="true">
        {t("Pas intéressé")}
      </span>
      <article className="job" aria-labelledby={title} ref={card} {...swipe.handlers}>
        <div className="job-head">
          <ScoreBadge score={result.score} pending={result.match.score_pending} />
          <div className="job-main">
            <h3 id={title}>{job.title || t("Offre sans titre")}</h3>
            <p className="muted">
              {[job.company, job.location].filter(Boolean).join(" · ")}
              {job.published_at ? ` · ${t("publiée le {date}", { date: formatDate(job.published_at, false) })}` : ""}
            </p>
            <div className="chips">
              {[job.contract_type || job.inferred_contract, job.source].filter(Boolean).map((text) => (
                <span className="tag tag-flat" key={text}>
                  {text}
                </span>
              ))}
              <TravelTag travel={result.travel} place={String(job.location ?? "")} />
              {offline ? <span className="tag tag-flat tag-warn">{t("Plus en ligne")}</span> : null}
            </div>
            {job.other_sources?.length ? (
              <p className="muted small">
                {t("Aussi sur :")}{" "}
                {job.other_sources.map(({ source, url }, index) => (
                  <span key={source}>
                    {index ? ", " : ""}
                    <a href={url} target="_blank" rel="noopener noreferrer">
                      {source}
                    </a>
                  </span>
                ))}
              </p>
            ) : null}
          </div>
        </div>
        <div className="row links">
          <button type="button" className="link-button" onClick={() => setOpen((v) => !v)} aria-expanded={open} aria-describedby={title}>
            {open ? t("Masquer l'analyse") : t("Voir l'analyse")}
          </button>
          {link ? (
            <a href={link} target="_blank" rel="noopener noreferrer" aria-describedby={title}>
              {t("Voir l'offre")}
            </a>
          ) : null}
          {link && canDismiss ? (
            <button type="button" className="btn btn-secondary btn-small" aria-describedby={title} aria-expanded={applying} onClick={() => setApplying((v) => !v)}>
              {t("Postuler moi-même")}
            </button>
          ) : null}
          {canDismiss ? (
            <button type="button" className="link-button" aria-describedby={title} disabled={dismiss.isPending} onClick={() => dismiss.mutate(true)}>
              {t("Pas intéressé")}
            </button>
          ) : null}
          <div className="job-status">
            <StatusSelect
              resultId={result.result_id}
              status={result.application_status}
              notes={result.notes}
              describedBy={title}
              invalidate={[["analysis-results", result.analysis_id]]}
            />
          </div>
        </div>
        <Alert>{[dismiss.error, save.error].map((error) => (error instanceof Error ? error.message : "")).join("")}</Alert>
        {link ? (
          <Collapse open={applying && canDismiss}>
            <SelfApply
              resultId={result.result_id}
              link={link}
              onPrepare={() => {
                setApplying(false);
                setOpen(true);
              }}
              onDismiss={() => dismiss.mutate(true)}
              onClose={() => setApplying(false)}
            />
          </Collapse>
        ) : null}
        <Collapse open={open}>
          <ResultDetail resultId={result.result_id} prepare={prepare} />
        </Collapse>
      </article>
    </div>
  );
}
