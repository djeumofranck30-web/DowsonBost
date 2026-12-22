import { Link } from "react-router-dom";
import { useWorkspace } from "../components/Layout";
import { Alert, Card } from "../components/ui";
import { formatDate } from "../lib/format";

export function HistoryPage() {
  const { data, isLoading, error } = useWorkspace();
  if (isLoading) return <p className="muted">Chargement…</p>;
  if (error || !data) return <Alert>{error instanceof Error ? error.message : "Chargement impossible."}</Alert>;
  return (
    <div className="page">
      <h1>Historique des analyses</h1>
      <Card>
        {data.analyses.length === 0 ? (
          <p className="muted">
            Aucune analyse pour l'instant. <Link to="/analyse">Lancer une analyse</Link>
          </p>
        ) : (
          <table className="table">
            <thead>
              <tr>
                <th>Date</th>
                <th>Poste</th>
                <th>Offres retenues</th>
                <th>Profondeur</th>
              </tr>
            </thead>
            <tbody>
              {data.analyses.map((a) => (
                <tr key={a.id}>
                  <td>{formatDate(a.created_at)}</td>
                  <td>
                    <Link to={`/analyse/${a.id}`}>{a.target_job_title || "Analyse"}</Link>
                  </td>
                  <td>
                    {a.jobs_found ?? "—"}
                    {a.jobs_raw != null ? ` sur ${a.jobs_raw}` : ""}
                  </td>
                  <td>{a.analysis_depth ?? "—"}</td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </Card>
    </div>
  );
}
