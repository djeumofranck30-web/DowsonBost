import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useMemo, useRef, useState } from "react";
import { Link, useParams } from "react-router-dom";
import { get } from "../api/client";
import type { DashboardResult } from "../api/types";
import { Empty } from "../components/Empty";
import { JobCard } from "../components/JobCard";
import { useWorkspace } from "../components/Layout";
import { NextSteps } from "../components/NextSteps";
import { Alert, Button, Card, Field, Loading, PageProblem, Select, TextInput } from "../components/ui";
import { formatDate } from "../lib/format";
import { useSlidingList } from "../lib/motion";
import { pollEvery } from "../lib/polling";
import { t } from "../i18n";

const PAGE_SIZE = 20;

type Sort = "score" | "date" | "company";

/** Already shown by an earlier analysis and left aside, or marked as not interesting. */
const isSetAside = (r: DashboardResult) =>
  r.application_status === "archived" || (r.application_status === "new" && Boolean(r.job.already_seen));

/** Why no offer is shown, and what to do about it. */
function Nothing({ kind, onReset }: { kind: "none" | "seen" | "filtered"; onReset: () => void }) {
  if (kind === "none") {
    return (
      <Empty picture="search" title={t("Aucune offre trouvée cette fois.")}>
        <p className="muted">{t("Élargissez la zone de recherche ou essayez un intitulé de poste plus courant.")}</p>
        <Link className="btn btn-primary" to="/profil">
          {t("Modifier ma recherche")}
        </Link>
      </Empty>
    );
  }
  if (kind === "seen") {
    return (
      <Empty picture="offers" title={t("Rien de nouveau depuis vos analyses précédentes.")}>
        <p className="muted">{t("Une alerte peut relancer la recherche à votre place et vous prévenir.")}</p>
        <Link className="btn btn-primary" to="/alertes">
          {t("Régler mes alertes")}
        </Link>
      </Empty>
    );
  }
  return (
    <Empty picture="search" title={t("Aucune offre ne correspond à ces filtres.")}>
      <p className="muted">{t("Baissez le score minimum ou effacez votre recherche.")}</p>
      <Button type="button" variant="secondary" onClick={onReset}>
        {t("Effacer les filtres")}
      </Button>
    </Empty>
  );
}

export function AnalysisResultsPage() {
  const { id } = useParams();
  const analysisId = Number(id);
  const queryClient = useQueryClient();
  const { data: page, isLoading, error } = useQuery({
    queryKey: ["analysis-results", analysisId],
    queryFn: () => get<{ results: DashboardResult[]; status?: string }>(`/analyses/${analysisId}/dashboard?limit=400`),
    enabled: Number.isFinite(analysisId),
    // The offers come first, the scores of the AI little by little.
    refetchInterval: (q) => (q.state.data?.status === "scoring" ? pollEvery(q.state.dataUpdateCount * 3000, 3000) : false),
  });
  const scoring = page?.status === "scoring";
  const data = page?.results;
  const wasScoring = useRef(false);
  useEffect(() => {
    if (wasScoring.current && !scoring) queryClient.invalidateQueries({ queryKey: ["workspace"] });
    wasScoring.current = scoring;
  }, [scoring, queryClient]);
  const [minScore, setMinScore] = useState(0);
  const [query, setQuery] = useState("");
  const [sort, setSort] = useState<Sort>("score");
  const [withSetAside, setWithSetAside] = useState(false);
  const list = useSlidingList<HTMLDivElement>();
  const [shown, setShown] = useState(PAGE_SIZE);
  const firstAnalysis = useWorkspace().data?.analyses?.length === 1;
  const [prepared, setPrepared] = useState({ id: 0, clicks: 0 });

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

  if (isLoading) return <Loading />;
  if (error) return <PageProblem title={t("Analyse de CV")} error={error} />;
  const first = data?.[0];
  if (page?.status === "") {
    // A failed analysis takes its first offers with it: the reason is on the analysis page.
    return (
      <div className="page">
        <h1>{t("Analyse de CV")}</h1>
        <Alert>{t("Cette analyse n'est plus disponible.")}</Alert>
        <Link to="/analyse">{t("← Nouvelle analyse")}</Link>
      </div>
    );
  }
  const best = (data ?? [])
    .filter((r) => !isSetAside(r) && !r.job.offline && ["new", "saved"].includes(r.application_status))
    .reduce<DashboardResult | undefined>((top, r) => (top && top.score >= r.score ? top : r), undefined);

  /** The offer has to be in the list to be opened there. */
  function prepare(id: number) {
    resetFilters();
    setSort("score");
    setPrepared(({ clicks }) => ({ id, clicks: clicks + 1 }));
  }
  function resetFilters() {
    setMinScore(0);
    setQuery("");
  }
  const rated = (data ?? []).filter((r) => !r.match.score_pending).length;

  return (
    <div className="page">
      <Link to="/analyse">{t("← Nouvelle analyse")}</Link>
      <h1 data-voice="title">{first?.target_job_title || t("Offres analysées")}</h1>
      <p className="muted">
        {[
          t("{count} offres", { count: (data?.length ?? 0) - setAside }),
          first ? t("analyse du {date}", { date: formatDate(first.analysis_created_at) }) : "",
        ]
          .filter(Boolean)
          .join(" · ")}
      </p>

      {scoring ? (
        <Alert kind="info">
          {t("Premier classement, sans les scores. DowsonBost note ensuite chaque offre, avec l'aide de l'IA : {done} sur {total}. La page se met à jour toute seule.", {
            done: rated,
            total: data?.length ?? 0,
          })}
        </Alert>
      ) : null}

      {firstAnalysis && !scoring && data?.length ? <NextSteps best={best} onPrepare={prepare} /> : null}

      <Card voice="filters">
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
        <Nothing
          kind={!data?.length ? "none" : setAside === data.length && !withSetAside ? "seen" : "filtered"}
          onReset={resetFilters}
        />
      ) : (
        <>
          <h2 className="sr-only">{t("Offres")}</h2>
          <div className="jobs" ref={list} data-voice="offers">
            {visible.slice(0, shown).map((r) => (
              <JobCard key={r.result_id} result={r} prepare={r.result_id === prepared.id ? prepared.clicks : undefined} />
            ))}
            {visible.length > shown ? (
              <Button type="button" variant="secondary" onClick={() => setShown((n) => n + PAGE_SIZE)}>
                {t("Afficher plus d'offres ({count} restantes)", { count: visible.length - shown })}
              </Button>
            ) : null}
          </div>
        </>
      )}
      {setAside > 0 ? (
        <button type="button" className="link-button" onClick={() => setWithSetAside((v) => !v)}>
          {withSetAside ? t("Masquer les offres déjà vues ou écartées") : t("Voir aussi les offres déjà vues ou écartées ({count})", { count: setAside })}
        </button>
      ) : null}
    </div>
  );
}
