import { useQuery } from "@tanstack/react-query";
import { lazy, Suspense, useState } from "react";
import { Link } from "react-router-dom";
import { EMPTY_BACKGROUND, profileProgress } from "../api/background";
import { get } from "../api/client";
import type { AnalysisSummary, ApplicationEntry, Today } from "../api/types";
import { useAuth } from "../auth/AuthContext";
import { CompanyNews } from "../components/CompanyNews";
import { FollowupPanel } from "../components/FollowupPanel";
import { OutcomeQuestion } from "../components/OutcomeQuestion";
import { SchoolQuestion } from "../components/MySchool";
import { MyWeek } from "../components/MyWeek";
import { Hero } from "../components/Hero";
import { JobCard } from "../components/JobCard";
import { isActive, JobProgress } from "../components/JobProgress";
import { useWorkspace } from "../components/Layout";
import { NewJobCard } from "../components/NewJobCard";
import { ProfileMeter } from "../components/ProfileProgress";
import { SiteReviewPrompt } from "../components/SiteReview";
import { Stairs } from "../components/Stairs";
import { Stats } from "../components/Stats";
import { Tools } from "../components/Tools";
import { Alert, Card, FoldCard, Loading } from "../components/ui";
import { formatDate } from "../lib/format";
import { t } from "../i18n";

// Only the students of a school need it.
const SchoolSent = lazy(() => import("../components/SchoolSent").then((found) => ({ default: found.SchoolSent })));

const RECENT_ANALYSES = 5;
const FOLLOWUPS_SHOWN = 3;
const OFFERS_SHOWN = 3;

function FollowupRow({ entry }: { entry: ApplicationEntry }) {
  const [writing, setWriting] = useState(false);
  return (
    <article className="app-row">
      <div className="app-main">
        <h3>{entry.job.title || t("Offre")}</h3>
        <p className="muted small">
          {[entry.job.company, entry.status_updated_at ? t("sans réponse depuis le {date}", { date: formatDate(entry.status_updated_at, false) }) : ""]
            .filter(Boolean)
            .join(" · ")}
        </p>
        {writing ? <FollowupPanel resultId={entry.result_id} onClose={() => setWriting(false)} /> : null}
      </div>
      {writing ? null : (
        <button type="button" className="btn btn-secondary btn-small" onClick={() => setWriting(true)}>
          {t("Relancer")}
        </button>
      )}
    </article>
  );
}

function Analyses({ analyses }: { analyses: AnalysisSummary[] }) {
  const [all, setAll] = useState(false);
  return (
    <FoldCard title={t("Mes analyses")} summary={t("Vos recherches précédentes et leurs offres")} voice="analyses">
      <table className="table">
        <thead>
          <tr>
            <th>{t("Date")}</th>
            <th>{t("Poste")}</th>
            <th>{t("Offres")}</th>
          </tr>
        </thead>
        <tbody>
          {(all ? analyses : analyses.slice(0, RECENT_ANALYSES)).map((a) => (
            <tr key={a.id}>
              <td>{formatDate(a.created_at)}</td>
              <td>
                <Link to={`/analyse/${a.id}`}>{a.target_job_title || t("Analyse")}</Link>
                {a.analysis_depth === "alerte" ? <span className="muted"> {t("(alerte)")}</span> : null}
              </td>
              <td>{a.jobs_found ?? "—"}</td>
            </tr>
          ))}
        </tbody>
      </table>
      {!all && analyses.length > RECENT_ANALYSES ? (
        <button type="button" className="link-button" onClick={() => setAll(true)}>
          {t("Voir les {count} analyses", { count: analyses.length })}
        </button>
      ) : null}
    </FoldCard>
  );
}

export function DashboardPage() {
  const { user } = useAuth();
  const { data, isLoading, error } = useWorkspace();
  const today = useQuery({ queryKey: ["today"], queryFn: () => get<Today>("/me/today") });

  if (isLoading || today.isLoading) return <Loading />;
  if (error || !data) return <Alert>{error instanceof Error ? error.message : t("Chargement impossible.")}</Alert>;

  const person = user ?? data.profile;
  const progress = profileProgress(person, person.background ?? EMPTY_BACKGROUND);
  const analyse = (
    <Link className="btn btn-primary" to="/analyse">
      {t("Analyser mon CV")}
    </Link>
  );
  const job = data.latest_job;
  const counts = data.control_center;
  const offers = today.data?.offers ?? [];
  const followups = today.data?.followups ?? [];
  const [latest] = data.analyses;

  return (
    <div className="page">
      <Hero
        title={t("Bonjour {name}", { name: user?.full_name?.split(" ")[0] ?? "" })}
        text={
          offers.length > 0
            ? t("Vos meilleures offres sont prêtes.")
            : followups.length > 0
              ? t("Une relance peut faire avancer vos candidatures.")
              : ""
        }
        progress={job && isActive(job) ? job.progress_percent : undefined}
      >
        {data.analyses.length > 0 ? (
          <div className="row">
            {offers.length > 0 ? (
              <Link className="btn btn-primary" to={`/analyse/${latest.id}`}>
                {t("Voir toutes mes offres")}
              </Link>
            ) : null}
            <Link className={`btn ${offers.length > 0 ? "btn-secondary" : "btn-primary"}`} to="/analyse">
              {t("Nouvelle analyse")}
            </Link>
          </div>
        ) : null}
      </Hero>

      {job && isActive(job) ? <JobProgress job={job} /> : null}
      {job?.status === "failed" ? (
        <Alert>
          {t("La dernière analyse n'a pas abouti.")} <Link to="/analyse">{t("Voir pourquoi")}</Link>
        </Alert>
      ) : null}
      <Alert>{today.error instanceof Error ? today.error.message : ""}</Alert>

      {today.data?.school_question ? <SchoolQuestion school={today.data.school_question} /> : null}
      {today.data?.school_outcome ? <OutcomeQuestion {...today.data.school_outcome} /> : null}

      {today.data?.new_job ? <NewJobCard job={today.data.new_job} /> : null}

      {today.data?.school ? (
        <Suspense fallback={<Loading rows={1} />}>
          <SchoolSent {...today.data.school} />
        </Suspense>
      ) : null}

      {followups.length > 0 ? (
        <Card
          voice="followups"
          title={t("À relancer ({count})", { count: followups.length })}
          actions={followups.length > FOLLOWUPS_SHOWN ? <Link to="/candidatures">{t("Tout voir")}</Link> : null}
        >
          <div className="app-list">
            {followups.slice(0, FOLLOWUPS_SHOWN).map((entry) => (
              <FollowupRow key={entry.result_id} entry={entry} />
            ))}
          </div>
        </Card>
      ) : null}

      {offers.length > 0 ? (
        <>
          <h2>{t("Vos meilleures offres du moment")}</h2>
          <div className="jobs" data-voice="offers">
            {offers.slice(0, OFFERS_SHOWN).map((offer) => (
              <JobCard key={offer.result_id} result={offer} />
            ))}
          </div>
        </>
      ) : null}

      {data.analyses.length > 0 || counts?.applied ? <MyWeek /> : null}

      {counts?.applied ? (
        <Stats
          items={[
            { icon: "briefcase", value: counts.found ?? 0, label: t("offres trouvées") },
            { icon: "send", value: counts.applied, label: t("candidatures envoyées") },
            { icon: "clock", value: counts.waiting ?? 0, label: t("en attente de réponse") },
            { icon: "chat", value: counts.response_rate ?? 0, label: t("taux de réponse"), format: (rate) => t("{rate} %", { rate }) },
          ]}
        />
      ) : null}

      {data.analyses.length > 0 ? (
        <>
          <CompanyNews />
          <Analyses analyses={data.analyses} />
        </>
      ) : (
        <Card title={t("Pour commencer")} voice="start">
          <Stairs
            label={t("Votre parcours")}
            at={0}
            steps={[
              { id: "cv", label: t("Importez votre CV") },
              { id: "offres", label: t("Voyez vos offres classées") },
              { id: "suivi", label: t("Postulez, puis suivez tout") },
            ]}
          />
          <p>
            {data.profile.target_job_title
              ? t("Importez votre CV : nous cherchons les offres qui vous correspondent pour le poste « {title} ».", {
                  title: data.profile.target_job_title,
                })
              : t("Importez votre CV et dites où vous cherchez : nous trouvons les offres qui vous correspondent.")}
          </p>
          <div className="stack">
            {progress.next ? (
              <div className="stack">
                <strong>{t("Profil complet à {percent} %", { percent: progress.percent })}</strong>
                <ProfileMeter percent={progress.percent} />
              </div>
            ) : null}
            <div className="row">
              {analyse}
              {progress.next ? (
                <Link className="btn btn-secondary" to={["search", "area"].includes(progress.next.card) ? "/profil" : "/profil?onglet=parcours"}>
                  {t("Compléter mon profil")}
                </Link>
              ) : null}
            </div>
          </div>
        </Card>
      )}
      {data.analyses.length === 0 ? <CompanyNews /> : null}
      <SiteReviewPrompt />
      <Tools />
    </div>
  );
}
