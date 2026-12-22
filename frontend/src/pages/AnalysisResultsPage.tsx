import { useQuery } from "@tanstack/react-query";
import { useMemo, useState } from "react";
import { Link, useParams } from "react-router-dom";
import { get } from "../api/client";
import type { DashboardResult } from "../api/types";
import { JobCard } from "../components/JobCard";
import { Alert, Button, Card, Field, Select, TextInput } from "../components/ui";
import { formatDate } from "../lib/format";
import { t } from "../i18n";

const PAGE_SIZE = 20;

type Sort = "score" | "date" | "company";

/** Already shown by an earlier analysis and left aside, or marked as not interesting. */
const isSetAside = (r: DashboardResult) =>
  r.application_status === "archived" || (r.application_status === "new" && Boolean(r.job.already_seen));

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
  const [withSetAside, setWithSetAside] = useState(false);
  const [shown, setShown] = useState(PAGE_SIZE);

  const setAside = (data ?? []).filter(isSetAside).length;

  const visible = useMemo(() => {
    const needle = query.trim().toLocaleLowerCase("fr");
    const rows = (data ?? []).filter(
      (r) =>
        (withSetAside || !isSetAside(r)) &&
        r.score >= minScore &&
        (!needle ||
          `${r.job.title} ${r.job.company} ${r.job.location}`.toLocaleLowerCase("fr").includes(needle)),
    );
    const sorted = [...rows];
    if (sort === "score") sorted.sort((a, b) => b.score - a.score);
    if (sort === "date") sorted.sort((a, b) => (b.job.published_at || "").localeCompare(a.job.published_at || ""));
    if (sort === "company") sorted.sort((a, b) => (a.job.company || "").localeCompare(b.job.company || "", "fr"));
    return sorted;
  }, [data, minScore, query, sort, withSetAside]);

  if (isLoading) return <p className="muted">{t("Chargement des offres…")}</p>;
  if (error) return <Alert>{error instanceof Error ? error.message : t("Chargement impossible.")}</Alert>;
  const first = data?.[0];

  return (
    <div className="page">
      <Link to="/analyse">{t("← Nouvelle analyse")}</Link>
      <h1>{first?.target_job_title || t("Offres analysées")}</h1>
      <p className="muted">
        {[
          t("{count} offres", { count: (data?.length ?? 0) - setAside }),
          first ? t("analyse du {date}", { date: formatDate(first.analysis_created_at) }) : "",
        ]
          .filter(Boolean)
          .join(" · ")}
      </p>

      <Card>
        <div className="filters">
          <Field label={t("Rechercher")}>
            <TextInput placeholder={t("Poste, entreprise, ville")} value={query} onChange={(e) => setQuery(e.target.value)} />
          </Field>
          <Field label={t("Score minimum : {score}", { score: minScore })}>
            <input type="range" min={0} max={100} step={5} value={minScore} onChange={(e) => setMinScore(Number(e.target.value))} />
          </Field>
          <Field label={t("Trier par")}>
            <Select value={sort} onChange={(e) => setSort(e.target.value as Sort)}>
              <option value="score">{t("Meilleur score")}</option>
              <option value="date">{t("Plus récentes")}</option>
              <option value="company">{t("Entreprise")}</option>
            </Select>
          </Field>
        </div>
      </Card>

      {visible.length === 0 ? (
        <p className="muted">
          {setAside > 0 && setAside === data?.length && !withSetAside
            ? t("Rien de nouveau depuis vos analyses précédentes.")
            : t("Aucune offre ne correspond à ces filtres.")}
        </p>
      ) : (
        <div className="jobs">
          {visible.slice(0, shown).map((r) => (
            <JobCard key={r.result_id} result={r} />
          ))}
          {visible.length > shown ? (
            <Button type="button" variant="secondary" onClick={() => setShown((n) => n + PAGE_SIZE)}>
              {t("Afficher plus d'offres ({count} restantes)", { count: visible.length - shown })}
            </Button>
          ) : null}
        </div>
      )}
      {setAside > 0 ? (
        <button type="button" className="link-button" onClick={() => setWithSetAside((v) => !v)}>
          {withSetAside ? t("Masquer les offres déjà vues ou écartées") : t("Voir aussi les offres déjà vues ou écartées ({count})", { count: setAside })}
        </button>
      ) : null}
    </div>
  );
}
