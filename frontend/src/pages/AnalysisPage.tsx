import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useState, type FormEvent } from "react";
import { Link, useNavigate } from "react-router-dom";
import { ApiError, get, post } from "../api/client";
import type { ActiveCv, AnalysisJob, AnalysisOptions } from "../api/types";
import { Alert, Button, Card, Field, Select } from "../components/ui";
import { formatDate } from "../lib/format";

const ACTIVE = new Set(["queued", "running"]);

function useLatestJob() {
  return useQuery({
    queryKey: ["analysis-job", "latest"],
    queryFn: () => get<{ job: AnalysisJob | null }>("/analysis-jobs/latest").then((r) => r.job),
    // Poll while the worker is on it.
    refetchInterval: (query) => (query.state.data && ACTIVE.has(query.state.data.status) ? 2000 : false),
  });
}

function JobProgress({ job }: { job: AnalysisJob }) {
  const percent = Math.max(3, Math.min(100, Math.round(job.progress_percent || 0)));
  return (
    <Card title="Analyse en cours">
      <div className="progress" role="progressbar" aria-valuenow={percent} aria-valuemin={0} aria-valuemax={100}>
        <div className="progress-bar" style={{ width: `${percent}%` }} />
      </div>
      <p className="muted">
        {job.progress_label || (job.status === "queued" ? "En file d'attente…" : "Analyse en cours…")} ({percent} %)
      </p>
      <p className="muted small">Vous pouvez quitter cette page : l'analyse continue sur le serveur.</p>
    </Card>
  );
}

export function AnalysisPage() {
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  const options = useQuery({ queryKey: ["meta", "analysis"], queryFn: () => get<AnalysisOptions>("/meta/analysis") });
  const activeCv = useQuery({
    queryKey: ["me", "cv"],
    queryFn: () => get<{ document: ActiveCv | null }>("/me/cv").then((r) => r.document),
  });
  const latest = useLatestJob();
  const job = latest.data;
  const maxPdfMb = options.data?.max_pdf_mb ?? 10;

  const [source, setSource] = useState<"upload" | "current">("upload");
  const [file, setFile] = useState<File | null>(null);
  const [provider, setProvider] = useState("");
  const [depth, setDepth] = useState("standard");
  const [formError, setFormError] = useState("");
  const [launchedId, setLaunchedId] = useState<number | null>(null);

  useEffect(() => {
    if (options.data && !provider) setProvider(options.data.default_provider);
  }, [options.data, provider]);
  useEffect(() => {
    if (activeCv.data?.extracted_text) setSource("current");
  }, [activeCv.data]);

  // When the analysis we launched finishes, open its results.
  useEffect(() => {
    if (job && launchedId === job.id && job.status === "completed" && job.analysis_id) {
      queryClient.invalidateQueries({ queryKey: ["workspace"] });
      navigate(`/analyse/${job.analysis_id}`);
    }
  }, [job, launchedId, navigate, queryClient]);

  const launch = useMutation({
    mutationFn: async () => {
      if (source === "upload") {
        const form = new FormData();
        form.append("pdf", file as File);
        form.append("job_provider", provider);
        form.append("analysis_depth", depth);
        return post<{ job_id: number | null; error: string }>("/analysis-jobs/upload", form);
      }
      return post<{ job_id: number | null; error: string }>("/analysis-jobs", {
        job_provider: provider,
        analysis_depth: depth,
        cv_fingerprint: activeCv.data?.fingerprint ?? "",
        cv_text: activeCv.data?.extracted_text ?? "",
      });
    },
    onSuccess: (res) => {
      if (res.job_id) setLaunchedId(res.job_id);
      queryClient.invalidateQueries({ queryKey: ["analysis-job", "latest"] });
    },
  });

  function onSubmit(event: FormEvent) {
    event.preventDefault();
    setFormError("");
    if (source === "upload") {
      if (!file) return setFormError("Choisissez votre CV (PDF ou Word).");
      if (file.size > maxPdfMb * 1024 * 1024) return setFormError(`Le fichier dépasse ${maxPdfMb} Mo.`);
    }
    launch.mutate();
  }

  const running = job && ACTIVE.has(job.status);
  const launchError =
    launch.error instanceof ApiError && launch.error.message === "missing_cv"
      ? "CV manquant : importez votre CV."
      : launch.error instanceof ApiError && launch.error.message === "pdf_too_large"
        ? "Le fichier est trop volumineux."
        : launch.error instanceof ApiError && launch.error.message === "unsupported_cv"
          ? "Format non reconnu : utilisez un PDF ou un fichier Word .docx."
        : launch.error instanceof Error
          ? launch.error.message
          : "";

  return (
    <div className="page">
      <h1>Analyse de CV</h1>
      <p className="muted">
        L'IA lit votre CV, cherche les offres qui correspondent à votre profil et les classe par score de correspondance.
      </p>

      {running ? <JobProgress job={job} /> : null}

      {job && !running && job.status === "failed" ? (
        <Alert>La dernière analyse a échoué : {(job.error_message || "erreur inconnue").replace(/\.+$/, "")}.</Alert>
      ) : null}
      {job && !running && job.status === "completed" && job.analysis_id ? (
        <Alert kind="success">
          Dernière analyse terminée {job.finished_at ? `le ${formatDate(job.finished_at)}` : ""} :{" "}
          <Link to={`/analyse/${job.analysis_id}`}>voir les offres</Link>
        </Alert>
      ) : null}

      {!running ? (
        <Card title="Nouvelle analyse">
          <form className="stack" onSubmit={onSubmit}>
            {activeCv.data?.extracted_text ? (
              <Field label="CV" group>
                <label className="radio">
                  <input type="radio" checked={source === "current"} onChange={() => setSource("current")} />
                  Mon CV actuel
                  {activeCv.data.uploaded_at ? ` (importé le ${formatDate(activeCv.data.uploaded_at, false)})` : ""}
                </label>
                <label className="radio">
                  <input type="radio" checked={source === "upload"} onChange={() => setSource("upload")} />
                  Importer un nouveau CV
                </label>
              </Field>
            ) : null}

            {source === "upload" ? (
              <Field label="CV (PDF ou Word)" hint={`Fichier .pdf ou .docx, ${maxPdfMb} Mo maximum`}>
                <input
                  className="input"
                  type="file"
                  accept=".pdf,.docx"
                  onChange={(e) => setFile(e.target.files?.[0] ?? null)}
                />
              </Field>
            ) : null}

            <div className="grid-2">
              <Field label="Moteurs de recherche">
                <Select value={provider} onChange={(e) => setProvider(e.target.value)}>
                  {(options.data?.providers ?? []).map((p) => (
                    <option key={p.value} value={p.value}>
                      {p.label}
                    </option>
                  ))}
                </Select>
              </Field>
              <Field label="Profondeur">
                <Select value={depth} onChange={(e) => setDepth(e.target.value)}>
                  {(options.data?.depths ?? []).map((d) => (
                    <option key={d.value} value={d.value}>
                      {d.label}
                    </option>
                  ))}
                </Select>
              </Field>
            </div>

            <Alert>{formError || launchError}</Alert>
            <div>
              <Button type="submit" busy={launch.isPending}>
                Lancer l'analyse
              </Button>
            </div>
          </form>
        </Card>
      ) : null}
    </div>
  );
}
