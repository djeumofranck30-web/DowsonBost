import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useMemo, useState } from "react";
import { Link } from "react-router-dom";
import { get, patch } from "../api/client";
import type { ApplicationEntry, ControlCenter } from "../api/types";
import { useFormOptions } from "../components/SearchFields";
import { StatusSelect } from "../components/StatusSelect";
import { Alert, Button, Card, Select, TextArea } from "../components/ui";
import { downloadText } from "../lib/download";
import { formatDate } from "../lib/format";

function NotesEditor({ entry }: { entry: ApplicationEntry }) {
  const queryClient = useQueryClient();
  const [open, setOpen] = useState(false);
  const [notes, setNotes] = useState(entry.notes);
  const save = useMutation({
    mutationFn: () => patch(`/applications/${entry.result_id}`, { status: entry.application_status, notes }),
    onSuccess: () => {
      setOpen(false);
      queryClient.invalidateQueries({ queryKey: ["applications"] });
    },
  });
  if (!open) {
    return (
      <button type="button" className="link-button" onClick={() => setOpen(true)}>
        {entry.notes ? `Notes : ${entry.notes}` : "Ajouter une note"}
      </button>
    );
  }
  return (
    <div className="stack">
      <TextArea rows={3} aria-label="Notes" value={notes} onChange={(e) => setNotes(e.target.value)} />
      <div className="row">
        <Button type="button" busy={save.isPending} onClick={() => save.mutate()}>
          Enregistrer
        </Button>
        <Button type="button" variant="secondary" onClick={() => setOpen(false)}>
          Annuler
        </Button>
      </div>
    </div>
  );
}

export function ApplicationsPage() {
  const applications = useQuery({
    queryKey: ["applications"],
    queryFn: () => get<{ applications: ApplicationEntry[] }>("/applications").then((r) => r.applications),
  });
  const center = useQuery({
    queryKey: ["control-center"],
    queryFn: () => get<ControlCenter>("/applications/control-center"),
  });
  const followups = useQuery({
    queryKey: ["applications", "followups"],
    queryFn: () => get<{ applications: ApplicationEntry[] }>("/applications/followups").then((r) => r.applications),
  });
  const statuses = useFormOptions().data?.application_statuses ?? [];
  const [statusFilter, setStatusFilter] = useState("all");
  const [csvError, setCsvError] = useState("");

  const visible = useMemo(
    () => (applications.data ?? []).filter((a) => statusFilter === "all" || a.application_status === statusFilter),
    [applications.data, statusFilter],
  );
  const followupIds = new Set((followups.data ?? []).map((a) => a.result_id));

  async function exportCsv() {
    setCsvError("");
    try {
      const { csv } = await get<{ csv: string }>("/applications/csv");
      downloadText("dowsonbost-candidatures.csv", csv, "text/csv;charset=utf-8");
    } catch (err) {
      setCsvError(err instanceof Error ? err.message : "Export impossible.");
    }
  }

  const c = center.data;
  return (
    <div className="page">
      <h1>Candidatures</h1>

      {c ? (
        <div className="stats">
          <div className="stat">
            <span className="stat-value">{c.applied}</span>
            <span className="stat-label">candidatures envoyées</span>
          </div>
          <div className="stat">
            <span className="stat-value">{c.waiting}</span>
            <span className="stat-label">en attente de réponse</span>
          </div>
          <div className="stat">
            <span className="stat-value">{c.response_rate} %</span>
            <span className="stat-label">taux de réponse</span>
          </div>
          <div className="stat">
            <span className="stat-value">{c.followup}</span>
            <span className="stat-label">à relancer</span>
          </div>
        </div>
      ) : null}

      <Card
        title={`Mes candidatures (${applications.data?.length ?? 0})`}
        actions={
          <div className="row">
            <Select aria-label="Filtrer par statut" value={statusFilter} onChange={(e) => setStatusFilter(e.target.value)}>
              <option value="all">Tous les statuts</option>
              {statuses.map((s) => (
                <option key={s.value} value={s.value}>
                  {s.label}
                </option>
              ))}
            </Select>
            <Button type="button" variant="secondary" onClick={exportCsv}>
              Exporter en CSV
            </Button>
          </div>
        }
      >
        <Alert>{csvError}</Alert>
        {applications.isLoading ? <p className="muted">Chargement…</p> : null}
        {applications.error ? <Alert>{(applications.error as Error).message}</Alert> : null}
        {applications.data && visible.length === 0 ? (
          <p className="muted">
            Aucune candidature pour l'instant. Marquez une offre « Postulé » depuis <Link to="/analyse">vos analyses</Link>.
          </p>
        ) : null}
        <div className="app-list">
          {visible.map((entry) => (
            <article key={entry.result_id} className="app-row">
              <div className="app-main">
                <h3>
                  {entry.job.title || "Offre"}
                  {followupIds.has(entry.result_id) ? <span className="tag tag-warn">À relancer</span> : null}
                  {entry.channel === "automatic" ? <span className="tag">Automatique</span> : null}
                </h3>
                <p className="muted">
                  {[entry.job.company, entry.job.location].filter(Boolean).join(" · ")}
                  {entry.status_updated_at ? ` · mis à jour le ${formatDate(entry.status_updated_at, false)}` : ""}
                  {" · "}score {entry.score}
                </p>
                <NotesEditor entry={entry} />
              </div>
              <div className="app-side">
                <StatusSelect resultId={entry.result_id} status={entry.application_status} notes={entry.notes} />
                {entry.job.apply_url || entry.job.url ? (
                  <a href={entry.job.apply_url || entry.job.url} target="_blank" rel="noopener noreferrer">
                    Voir l'offre
                  </a>
                ) : null}
              </div>
            </article>
          ))}
        </div>
      </Card>
    </div>
  );
}
