import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useState, type FormEvent } from "react";
import { Link, useNavigate } from "react-router-dom";
import { ApiError, get, post } from "../api/client";
import { searchReady } from "../api/profile";
import type { ActiveCv, AnalysisJob, AnalysisOptions } from "../api/types";
import type { BackState } from "../components/BackToOffer";
import { isActive, JobProgress } from "../components/JobProgress";
import { SearchSetup } from "../components/SearchSetup";
import { Alert, Button, Card, Field, FileDrop, Select } from "../components/ui";
import { useAuth } from "../auth/AuthContext";
import { formatDate } from "../lib/format";
import { pollEvery } from "../lib/polling";
import { keepPendingCv, pendingCvFor } from "../lib/pendingCv";
import { forgetWaitingOffer, keepWaitingOffer, waitingOfferOf } from "../lib/waitingOffer";
import { t } from "../i18n";

function useLatestJob() {
  return useQuery({
    queryKey: ["analysis-job", "latest"],
    queryFn: () => get<{ job: AnalysisJob | null }>("/analysis-jobs/latest").then((r) => r.job),
    // Poll while the worker is on it.
    refetchInterval: (query) => {
      const job = query.state.data;
      return job && isActive(job) ? pollEvery(Date.now() - Date.parse(job.created_at ?? ""), 2000) : false;
    },
  });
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
  const { user } = useAuth();
  // Already chosen to fill in the profile: no need to look for the file again.
  const [file, setFile] = useState<File | null>(() => pendingCvFor(user?.email ?? ""));
  const [provider, setProvider] = useState("");
  const [chosenDepth, setDepth] = useState("");
  // The administrators may close some kinds of analysis: the server says which one to propose.
  const depth = chosenDepth || options.data?.default_depth || "standard";
  const [formError, setFormError] = useState("");
  const [launchedId, setLaunchedId] = useState<number | null>(null);
  const [waiting, setWaiting] = useState(() => waitingOfferOf(user?.id));

  useEffect(() => {
    if (options.data && !provider) setProvider(options.data.default_provider);
  }, [options.data, provider]);
  useEffect(() => {
    if (activeCv.data?.extracted_text) setSource("current");
  }, [activeCv.data]);

  // Open the results of the analysis we launched as soon as there are offers to show.
  // Come for one offer: back to it instead, once the CV is ready to be sent.
  useEffect(() => {
    if (job && waiting?.job === job.id && job.status !== "failed") {
      if (job.status !== "completed") return;
      queryClient.invalidateQueries({ queryKey: ["workspace"] });
      const state: BackState = { analysed: true, analysisId: job.analysis_id ?? null };
      navigate(waiting.path, { replace: true, state });
      return;
    }
    if (job && launchedId === job.id && job.status !== "failed" && job.analysis_id) {
      queryClient.invalidateQueries({ queryKey: ["workspace"] });
      navigate(`/analyse/${job.analysis_id}`);
    }
  }, [job, launchedId, waiting, navigate, queryClient]);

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
      keepPendingCv("", null);
      if (res.job_id) setLaunchedId(res.job_id);
      if (res.job_id && waiting) {
        const started = { ...waiting, job: res.job_id };
        keepWaitingOffer(started);
        setWaiting(started);
      }
      queryClient.invalidateQueries({ queryKey: ["analysis-job", "latest"] });
      queryClient.invalidateQueries({ queryKey: ["workspace"] }); // the menu then follows the analysis too
    },
  });

  function onSubmit(event: FormEvent) {
    event.preventDefault();
    setFormError("");
    if (source === "upload") {
      if (!file) return setFormError(t("Choisissez votre CV (PDF ou Word)."));
      if (file.size > maxPdfMb * 1024 * 1024) return setFormError(t("Le fichier dépasse {size} Mo.", { size: maxPdfMb }));
    }
    launch.mutate();
  }

  const running = isActive(job);
  const launchError =
    launch.error instanceof ApiError && launch.error.message === "missing_cv"
      ? t("CV manquant : importez votre CV.")
      : launch.error instanceof ApiError && launch.error.message === "pdf_too_large"
        ? t("Le fichier est trop volumineux.")
        : launch.error instanceof ApiError && launch.error.message === "unsupported_cv"
          ? t("Format non reconnu : utilisez un PDF ou un fichier Word .docx.")
        : launch.error instanceof Error
          ? launch.error.message
          : "";

  return (
    <div className="page">
      <h1 data-voice="title">{t("Analyse de CV")}</h1>
      <p className="muted">
        {t("Avec l'aide de l'IA, DowsonBost lit votre CV, cherche les offres qui correspondent à votre profil et les classe par score de correspondance.")}
      </p>

      {waiting ? (
        <Alert kind="info">
          {t("Vous reviendrez à votre offre « {title} » dès que votre CV sera analysé.", { title: waiting.title })}{" "}
          <button
            type="button"
            className="link-button"
            onClick={() => {
              forgetWaitingOffer();
              setWaiting(null);
            }}
          >
            {t("Voir plutôt toutes mes offres")}
          </button>
        </Alert>
      ) : null}

      {job && running ? <JobProgress job={job} scene /> : null}

      {job && !running && job.status === "failed" ? (
        <Alert>
          {t("La dernière analyse a échoué : {reason}.", {
            reason: (job.error_message || t("erreur inconnue")).replace(/\.+$/, ""),
          })}
        </Alert>
      ) : null}
      {job && !running && job.status === "completed" && job.analysis_id ? (
        <Alert kind="success">
          {job.finished_at
            ? t("Dernière analyse terminée le {date} :", { date: formatDate(job.finished_at) })
            : t("Dernière analyse terminée :")}{" "}
          <Link to={`/analyse/${job.analysis_id}`}>{t("voir les offres")}</Link>
        </Alert>
      ) : null}

      {!running && user && !searchReady(user) ? (
        <SearchSetup
          user={user}
          file={file}
          onFile={setFile}
          hasCv={Boolean(activeCv.data?.extracted_text)}
          maxMb={maxPdfMb}
          onReady={() => launch.mutate()}
        />
      ) : null}
      {!running && user && searchReady(user) ? (
        <Card title={t("Nouvelle analyse")} voice="form">
          <form className="stack" onSubmit={onSubmit}>
            {activeCv.data?.extracted_text ? (
              <Field label="CV" group>
                <label className="radio">
                  <input type="radio" checked={source === "current"} onChange={() => setSource("current")} />
                  {activeCv.data.uploaded_at
                    ? t("Mon CV actuel (importé le {date})", { date: formatDate(activeCv.data.uploaded_at, false) })
                    : t("Mon CV actuel")}
                </label>
                <label className="radio">
                  <input type="radio" checked={source === "upload"} onChange={() => setSource("upload")} />
                  {t("Importer un nouveau CV")}
                </label>
              </Field>
            ) : null}

            {source === "upload" ? (
              <Field label={t("CV (PDF ou Word)")} hint={t("Fichier .pdf ou .docx, {size} Mo maximum", { size: maxPdfMb })}>
                {file ? (
                  <span className="row">
                    <span>{file.name}</span>
                    <button type="button" className="link-button" onClick={() => setFile(null)}>
                      {t("Changer")}
                    </button>
                  </span>
                ) : (
                  <FileDrop
                    text={t("Déposez votre CV ici ou cliquez pour le choisir")}
                    accept=".pdf,.docx"
                    onChange={(e) => setFile(e.target.files?.[0] ?? null)}
                  />
                )}
              </Field>
            ) : null}

            <details className="advanced" data-voice="advanced">
              <summary>{t("Options avancées")}</summary>
              <div className="grid-2">
                <Field label={t("Moteurs de recherche")}>
                  <Select value={provider} onChange={(e) => setProvider(e.target.value)}>
                    {(options.data?.providers ?? []).map((p) => (
                      <option key={p.value} value={p.value}>
                        {p.label}
                      </option>
                    ))}
                  </Select>
                </Field>
                <Field label={t("Profondeur")}>
                  <Select value={depth} onChange={(e) => setDepth(e.target.value)}>
                    {(options.data?.depths ?? []).map((d) => (
                      <option key={d.value} value={d.value}>
                        {d.label}
                      </option>
                    ))}
                  </Select>
                </Field>
              </div>
            </details>

            <Alert>{formError || launchError}</Alert>
            <div>
              <Button type="submit" busy={launch.isPending}>
                {t("Lancer l'analyse")}
              </Button>
            </div>
          </form>
        </Card>
      ) : null}
    </div>
  );
}
