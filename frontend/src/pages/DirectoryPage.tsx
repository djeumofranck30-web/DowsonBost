import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { useState, type FormEvent } from "react";
import { Link } from "react-router-dom";
import { companyPath } from "../api/company";
import { get } from "../api/client";
import { schoolPath } from "../api/school";
import { Empty } from "../components/Empty";
import { FollowButton } from "../components/FollowCompany";
import { CompanyLogo } from "../components/OfferImage";
import { Alert, Button, Card, Field, Loading, Select, TextInput } from "../components/ui";
import { t } from "../i18n";

interface Found {
  kind: "company" | "school";
  id: number;
  name: string;
  logo: string;
  city: string;
  country: string;
  sector: string;
  region: string;
  trainings: string;
  offers: number;
}

function FoundCard({ found }: { found: Found }) {
  const school = found.kind === "school";
  const place = school ? [t("École ou CFA"), found.city, found.region] : [t("Entreprise"), t(found.sector), found.city, t(found.country)];
  const trainings = found.trainings.split("\n").filter((line) => line.trim());
  return (
    <article className="job">
      <div className="job-head">
        <CompanyLogo company={found} size={48} />
        <div className="job-main">
          <h3>{found.name}</h3>
          <p className="muted">{place.filter(Boolean).join(" · ")}</p>
          {trainings.length ? <p className="muted small">{trainings.slice(0, 3).join(" · ")}</p> : null}
          {found.offers ? <p className="small">{t("Offres en cours ({count})", { count: found.offers })}</p> : null}
        </div>
      </div>
      <div className="row links">
        <Link className="btn btn-secondary" to={(school ? schoolPath : companyPath)(found)} aria-label={t("Voir la page : {name}", { name: found.name })}>
          {t("Voir la page")}
        </Link>
        {school ? null : <FollowButton company={found} />}
      </div>
    </article>
  );
}

/** Where a candidate finds the page of a company or of a school. */
export function DirectoryPage() {
  const [text, setText] = useState("");
  const [search, setSearch] = useState({ q: "", kind: "", page: 1 });
  const { data, error } = useQuery({
    queryKey: ["directory", search],
    queryFn: () => get<{ total: number; page_size: number; results: Found[] }>(`/me/directory?${new URLSearchParams({ ...search, page: String(search.page) })}`),
    placeholderData: keepPreviousData,
  });
  function submit(event: FormEvent) {
    event.preventDefault();
    setSearch({ ...search, q: text.trim(), page: 1 });
  }
  const pages = data ? Math.ceil(data.total / data.page_size) : 0;
  return (
    <div className="page">
      <h1>{t("Entreprises et écoles")}</h1>
      <p className="muted">{t("Découvrez les entreprises et les écoles présentes sur DowsonBost, leurs offres et leurs actualités.")}</p>
      <Card>
        <form className="stack" onSubmit={submit}>
          <div className="grid-2">
            <Field label={t("Nom, ville, secteur ou formation")}>
              <TextInput type="search" maxLength={100} value={text} onChange={(e) => setText(e.target.value)} />
            </Field>
            <Field label={t("Voir")}>
              <Select value={search.kind} onChange={(e) => setSearch({ q: text.trim(), kind: e.target.value, page: 1 })}>
                <option value="">{t("Entreprises et écoles")}</option>
                <option value="company">{t("Entreprises")}</option>
                <option value="school">{t("Écoles")}</option>
              </Select>
            </Field>
          </div>
          <div>
            <Button type="submit">{t("Rechercher")}</Button>
          </div>
        </form>
      </Card>
      <Alert>{error instanceof Error ? error.message : ""}</Alert>
      {data ? (
        <>
          <p className="muted" aria-live="polite">
            {t("Résultats : {count}", { count: data.total })}
          </p>
          {data.total ? null : <Empty picture="offers" title={t("Aucun résultat. Essayez un autre mot, ou une ville.")} />}
          <div className="jobs">
            {data.results.map((found) => (
              <FoundCard key={found.id} found={found} />
            ))}
          </div>
          {pages > 1 ? (
            <div className="row">
              <Button type="button" variant="secondary" disabled={search.page <= 1} onClick={() => setSearch({ ...search, page: search.page - 1 })}>
                {t("Précédente")}
              </Button>
              <span>
                {search.page} / {pages}
              </span>
              <Button type="button" variant="secondary" disabled={search.page >= pages} onClick={() => setSearch({ ...search, page: search.page + 1 })}>
                {t("Suivante")}
              </Button>
            </div>
          ) : null}
        </>
      ) : error ? null : (
        <Loading />
      )}
    </div>
  );
}
