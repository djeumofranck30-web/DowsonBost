import { useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { Link } from "react-router-dom";
import { get } from "../api/client";
import type { AnalysisSummary, ApplicationEntry, Today } from "../api/types";
import { useAuth } from "../auth/AuthContext";
import { FollowupPanel } from "../components/FollowupPanel";
import { JobCard } from "../components/JobCard";
import { useWorkspace } from "../components/Layout";
import { Alert, Card } from "../components/ui";
import { formatDate } from "../lib/format";

const RECENT_ANALYSES = 5;
const FOLLOWUPS_SHOWN = 3;

function FollowupRow({ entry }: { entry: ApplicationEntry }) {
  const [writing, setWriting] = useState(false);
  return (
    <article className="app-row">
      <div className="app-main">
        <h3>{entry.job.title || "Offre"}</h3>
        <p className="muted small">
          {[entry.job.company, entry.status_updated_at ? `sans réponse depuis le ${formatDate(entry.status_updated_at, false)}` : ""]
            .filter(Boolean)
            .join(" · ")}
        </p>
        {writing ? <FollowupPanel resultId={entry.result_id} onClose={() => setWriting(false)} /> : null}
      </div>
      {writing ? null : (
        <button type="button" className="btn btn-secondary btn-small" onClick={() => setWriting(true)}>
          Relancer
        </button>
      )}
    </article>
  );
}

function Analyses({ analyses }: { analyses: AnalysisSummary[] }) {
  const [all, setAll] = useState(false);
  return (
    <Card title="Mes analyses" actions={<Link to="/analyse">Nouvelle analyse</Link>}>
      <table className="table">
        <thead>
          <tr>
            <th>Date</th>
            <th>Poste</th>
            <th>Offres</th>
          </tr>
        </thead>
        <tbody>
          {(all ? analyses : analyses.slice(0, RECENT_ANALYSES)).map((a) => (
            <tr key={a.id}>
              <td>{formatDate(a.created_at)}</td>
              <td>
                <Link to={`/analyse/${a.id}`}>{a.target_job_title || "Analyse"}</Link>
                {a.analysis_depth === "alerte" ? <span className="muted"> (alerte)</span> : null}
              </td>
              <td>{a.jobs_found ?? "—"}</td>
            </tr>
          ))}
        </tbody>
      </table>
      {!all && analyses.length > RECENT_ANALYSES ? (
        <button type="button" className="link-button" onClick={() => setAll(true)}>
          Voir les {analyses.length} analyses
        </button>
      ) : null}
    </Card>
  );
}

export function DashboardPage() {
  const { user } = useAuth();
  const { data, isLoading, error } = useWorkspace();
  const today = useQuery({ queryKey: ["today"], queryFn: () => get<Today>("/me/today") });

  if (isLoading || today.isLoading) return <p className="muted">Chargement…</p>;
  if (error || !data) return <Alert>{error instanceof Error ? error.message : "Chargement impossible."}</Alert>;

  const job = data.latest_job;
  const offers = today.data?.offers ?? [];
  const followups = today.data?.followups ?? [];

  return (
    <div className="page">
      <h1>Bonjour {user?.full_name?.split(" ")[0]}</h1>

      {job?.status === "queued" || job?.status === "running" ? (
        <Alert kind="info">
          Une analyse est en cours. <Link to="/analyse">Suivre l'analyse</Link>
        </Alert>
      ) : null}
      {job?.status === "failed" ? (
        <Alert>
          La dernière analyse n'a pas abouti. <Link to="/analyse">Voir pourquoi</Link>
        </Alert>
      ) : null}
      <Alert>{today.error instanceof Error ? today.error.message : ""}</Alert>

      {followups.length > 0 ? (
        <Card
          title={`À relancer (${followups.length})`}
          actions={followups.length > FOLLOWUPS_SHOWN ? <Link to="/candidatures">Tout voir</Link> : null}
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
          <h2>Vos meilleures offres du moment</h2>
          <div className="jobs">
            {offers.map((offer) => (
              <JobCard key={offer.result_id} result={offer} />
            ))}
          </div>
        </>
      ) : null}

      {data.analyses.length > 0 ? (
        <Analyses analyses={data.analyses} />
      ) : (
        <Card title="Pour commencer">
          <p>
            Importez votre CV : nous cherchons les offres qui vous correspondent
            {data.profile.target_job_title ? ` pour le poste « ${data.profile.target_job_title} »` : ""}.
          </p>
          <Link to="/analyse">Analyser mon CV</Link>
        </Card>
      )}
    </div>
  );
}
