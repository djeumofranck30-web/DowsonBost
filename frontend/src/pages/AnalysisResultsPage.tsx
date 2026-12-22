import { useQuery } from "@tanstack/react-query";
import { useMemo, useState } from "react";
import { Link, useParams } from "react-router-dom";
import { get, post } from "../api/client";
import type { DashboardResult, FullResult } from "../api/types";
import { ApplyPanel } from "../components/ApplyPanel";
import { StatusSelect } from "../components/StatusSelect";
import { Alert, Button, Card, Field, Select, TextInput } from "../components/ui";
import { asTextList, formatDate, scoreTone } from "../lib/format";

const PAGE_SIZE = 20;

type Sort = "score" | "date" | "company";

function ScoreBadge({ score }: { score: number }) {
  return <span className={`score score-${scoreTone(score)}`}>{score}</span>;
}

function SubScores({ result }: { result: DashboardResult }) {
  const m = result.match;
  const rows: Array<[string, number]> = [
    ["Compétences", m.score_competences],
    ["Expérience", m.score_experiences],
    ["Intitulé", m.score_titre],
    ["Localisation", m.score_localisation],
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

function ResultDetail({ resultId }: { resultId: number }) {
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
  if (isLoading) return <p className="muted">Chargement…</p>;
  if (error || !data) return <Alert>Impossible de charger le détail.</Alert>;
  const m = (pending && report.data?.match) || data.match;
  const sections: Array<[string, string[]]> = [
    ["Compétences", asTextList(m.analyse_competences)],
    ["Expérience", asTextList(m.analyse_experiences)],
    ["Mots-clés absents de votre CV", asTextList(m.mots_cles_manquants)],
    ["Modifications conseillées pour le CV", asTextList(m.modifications_cv)],
    ["Conseils", asTextList(m.conseils)],
  ];
  const description = typeof data.job.description === "string" ? data.job.description : "";
  return (
    <div className="detail stack">
      <SubScores result={data} />
      {m.synthese_ats ? <p>{m.synthese_ats}</p> : null}
      {m.titre_cv_recommande ? (
        <p>
          <strong>Titre de CV conseillé :</strong> {m.titre_cv_recommande}
        </p>
      ) : null}
      {pending && report.isFetching ? <p className="muted">Rédaction de l'analyse détaillée…</p> : null}
      {pending && report.error ? (
        <div className="stack">
          <Alert>{report.error instanceof Error ? report.error.message : "Analyse détaillée indisponible."}</Alert>
          <Button type="button" variant="secondary" onClick={() => report.refetch()} disabled={report.isFetching}>
            Réessayer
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
          <summary>Description de l'offre</summary>
          <p className="pre">{description}</p>
        </details>
      ) : null}
      {data.job.recruiter_email ? <p className="muted small">Recruteur : {data.job.recruiter_email}</p> : null}
      <ApplyPanel result={data} />
    </div>
  );
}

function JobCard({ result }: { result: DashboardResult }) {
  const [open, setOpen] = useState(false);
  const job = result.job;
  const link = job.apply_url || job.url;
  return (
    <article className="job">
      <div className="job-head">
        <ScoreBadge score={result.score} />
        <div className="job-main">
          <h3>{job.title || "Offre sans titre"}</h3>
          <p className="muted">
            {[job.company, job.location, job.contract_type || job.inferred_contract, job.source]
              .filter(Boolean)
              .join(" · ")}
            {job.published_at ? ` · publiée le ${formatDate(job.published_at, false)}` : ""}
          </p>
        </div>
      </div>
      <div className="row links">
        <button type="button" className="link-button" onClick={() => setOpen((v) => !v)} aria-expanded={open}>
          {open ? "Masquer l'analyse" : "Voir l'analyse"}
        </button>
        {link ? (
          <a href={link} target="_blank" rel="noopener noreferrer">
            Voir l'offre
          </a>
        ) : null}
        <div className="job-status">
          <StatusSelect
            resultId={result.result_id}
            status={result.application_status}
            notes={result.notes}
            invalidate={[["analysis-results", result.analysis_id]]}
          />
        </div>
      </div>
      {open ? <ResultDetail resultId={result.result_id} /> : null}
    </article>
  );
}

export function AnalysisResultsPage() {
  const { id } = useParams();
  const analysisId = Number(id);
  const { data, isLoading, error } = useQuery({
    queryKey: ["analysis-results", analysisId],
    queryFn: () => get<{ results: DashboardResult[] }>(`/analyses/${analysisId}/dashboard?limit=400`).then((r) => r.results),
    enabled: Number.isFinite(analysisId),
  });
  const [minScore, setMinScore] = useState(0);
  const [query, setQuery] = useState("");
  const [sort, setSort] = useState<Sort>("score");
  const [shown, setShown] = useState(PAGE_SIZE);

  const visible = useMemo(() => {
    const needle = query.trim().toLocaleLowerCase("fr");
    const rows = (data ?? []).filter(
      (r) =>
        r.score >= minScore &&
        (!needle ||
          `${r.job.title} ${r.job.company} ${r.job.location}`.toLocaleLowerCase("fr").includes(needle)),
    );
    const sorted = [...rows];
    if (sort === "score") sorted.sort((a, b) => b.score - a.score);
    if (sort === "date") sorted.sort((a, b) => (b.job.published_at || "").localeCompare(a.job.published_at || ""));
    if (sort === "company") sorted.sort((a, b) => (a.job.company || "").localeCompare(b.job.company || "", "fr"));
    return sorted;
  }, [data, minScore, query, sort]);

  if (isLoading) return <p className="muted">Chargement des offres…</p>;
  if (error) return <Alert>{error instanceof Error ? error.message : "Chargement impossible."}</Alert>;
  const first = data?.[0];

  return (
    <div className="page">
      <Link to="/analyse">← Nouvelle analyse</Link>
      <h1>{first?.target_job_title || "Offres analysées"}</h1>
      <p className="muted">
        {data?.length ?? 0} offres{first ? ` · analyse du ${formatDate(first.analysis_created_at)}` : ""}
      </p>

      <Card>
        <div className="filters">
          <Field label="Rechercher">
            <TextInput placeholder="Poste, entreprise, ville" value={query} onChange={(e) => setQuery(e.target.value)} />
          </Field>
          <Field label={`Score minimum : ${minScore}`}>
            <input type="range" min={0} max={100} step={5} value={minScore} onChange={(e) => setMinScore(Number(e.target.value))} />
          </Field>
          <Field label="Trier par">
            <Select value={sort} onChange={(e) => setSort(e.target.value as Sort)}>
              <option value="score">Meilleur score</option>
              <option value="date">Plus récentes</option>
              <option value="company">Entreprise</option>
            </Select>
          </Field>
        </div>
      </Card>

      {visible.length === 0 ? (
        <p className="muted">Aucune offre ne correspond à ces filtres.</p>
      ) : (
        <div className="jobs">
          {visible.slice(0, shown).map((r) => (
            <JobCard key={r.result_id} result={r} />
          ))}
          {visible.length > shown ? (
            <Button type="button" variant="secondary" onClick={() => setShown((n) => n + PAGE_SIZE)}>
              {`Afficher plus d'offres (${visible.length - shown} restantes)`}
            </Button>
          ) : null}
        </div>
      )}
    </div>
  );
}
