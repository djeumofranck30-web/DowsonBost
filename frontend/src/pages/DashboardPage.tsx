import { Link } from "react-router-dom";
import { useAuth } from "../auth/AuthContext";
import { useWorkspace } from "../components/Layout";
import { Alert, Card } from "../components/ui";
import { formatDate } from "../lib/format";

const JOB_STATUS: Record<string, string> = {
  queued: "en attente",
  pending: "en attente",
  running: "en cours",
  done: "terminée",
  completed: "terminée",
  failed: "échouée",
};

export function DashboardPage() {
  const { user } = useAuth();
  const { data, isLoading, error } = useWorkspace();

  if (isLoading) return <p className="muted">Chargement…</p>;
  if (error || !data) return <Alert>{error instanceof Error ? error.message : "Chargement impossible."}</Alert>;

  const latest = data.latest_job;
  const recent = data.analyses.slice(0, 5);

  return (
    <div className="page">
      <h1>Bonjour {user?.full_name?.split(" ")[0]}</h1>
      <p className="muted">Poste visé : {data.profile.target_job_title || "non renseigné"}</p>

      <div className="stats">
        <div className="stat">
          <span className="stat-value">{data.analyses.length}</span>
          <span className="stat-label">analyses</span>
        </div>
        <div className="stat">
          <span className="stat-value">{data.application_count}</span>
          <span className="stat-label">candidatures</span>
        </div>
        <div className="stat">
          <span className="stat-value">{data.support_unread}</span>
          <span className="stat-label">messages non lus</span>
        </div>
      </div>

      {latest ? (
        <Card title="Dernière analyse lancée">
          <p>
            Statut : <strong>{JOB_STATUS[latest.status] ?? latest.status}</strong>
            {latest.created_at ? ` · ${formatDate(latest.created_at)}` : ""}
          </p>
          {latest.error_message ? <Alert>{latest.error_message}</Alert> : null}
          {latest.status === "completed" && latest.analysis_id ? (
            <Link to={`/analyse/${latest.analysis_id}`}>Voir les offres</Link>
          ) : (
            <Link to="/analyse">Suivre l'analyse</Link>
          )}
        </Card>
      ) : null}

      <Card title="Analyses récentes" actions={<Link to="/analyse">Nouvelle analyse</Link>}>
        {recent.length === 0 ? (
          <p className="muted">Aucune analyse pour l'instant. Importez votre CV pour commencer.</p>
        ) : (
          <table className="table">
            <thead>
              <tr>
                <th>Date</th>
                <th>Poste</th>
                <th>Offres retenues</th>
              </tr>
            </thead>
            <tbody>
              {recent.map((a) => (
                <tr key={a.id}>
                  <td>{formatDate(a.created_at)}</td>
                  <td>
                    <Link to={`/analyse/${a.id}`}>{a.target_job_title || "Analyse"}</Link>
                  </td>
                  <td>{a.jobs_found ?? "—"}</td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </Card>
    </div>
  );
}
