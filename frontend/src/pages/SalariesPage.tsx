import { useQuery } from "@tanstack/react-query";
import { useState, type FormEvent } from "react";
import { Link } from "react-router-dom";
import { get } from "../api/client";
import { schoolPath } from "../api/school";
import { useAuth } from "../auth/AuthContext";
import { Empty } from "../components/Empty";
import { Icon } from "../components/Icon";
import { useFormOptions } from "../components/SearchFields";
import { Alert, Button, Card, Field, Loading, Select, TextInput } from "../components/ui";
import { getLanguage, t } from "../i18n";
import { byPeriod, usePay } from "../lib/pay";

interface Salaries {
  scope: "" | "place" | "region" | "country";
  figures: { low: number; median: number; high: number; offers: number } | null;
  region?: string;
  country: string;
  cities: Array<{ place: string; median: number; offers: number }>;
}

interface Skill {
  skill: string;
  offers: number;
  schools?: Array<{ id: number; name: string; city: string }>;
}

interface Skills {
  title: string;
  offers: number;
  missing: Skill[];
  known: Skill[];
}

interface Search {
  title: string;
  place: string;
  country: string;
}

function SalaryResult({ data, search }: { data: Salaries; search: Search }) {
  const { figures } = data;
  const pay = usePay(data.country);
  if (!figures) {
    return (
      <Empty picture="search" title={t("Pas encore assez d'offres avec un salaire.")}>
        <p className="muted">{t("Il en faut au moins 5 pour donner un chiffre honnête. Essayez un nom de métier plus simple, ou sans ville.")}</p>
      </Empty>
    );
  }
  const where = data.scope === "place" ? search.place : data.scope === "region" ? (data.region ?? "") : t(data.country);
  // The scale leaves some room on both sides of the middle half.
  const span = Math.max(figures.high - figures.low, 1);
  const at = (value: number) => `${Math.round(((value - figures.low + span * 0.25) / (span * 1.5)) * 100)}%`;
  const best = Math.max(...data.cities.map((city) => city.median), 1);
  return (
    <div className="stack">
      {data.scope !== "place" && search.place ? <Alert kind="info">{t("Trop peu d'offres à {place} : voici les chiffres de {where}.", { place: search.place, where })}</Alert> : null}
      <p className="salary-main">
        <strong>{byPeriod(pay.fromEuros(figures.median), pay.period)}</strong>
        <span className="muted">{t("salaire brut du milieu pour {title}, {where}", { title: search.title, where })}</span>
      </p>
      <div className="salary-scale" aria-hidden="true">
        <span className="salary-range" style={{ left: at(figures.low), right: `calc(100% - ${at(figures.high)})` }} />
        <span className="salary-mark" style={{ left: at(figures.median) }} />
      </div>
      <p>{t("Une offre sur deux propose entre {low} et {high}.", { low: pay.fromEuros(figures.low), high: pay.fromEuros(figures.high) })}</p>
      <p className="muted small">{t("Calculé sur {count} offres du site qui affichent un salaire, hors alternance, stage et missions en indépendant.", { count: figures.offers })}</p>
      {data.cities.length > 1 ? (
        <div>
          <h3>{t("Par région")}</h3>
          <ul className="salary-places">
            {data.cities.map((city) => (
              <li key={city.place}>
                <span>{city.place}</span>
                <span className="meter" aria-hidden="true">
                  <span className="meter-fill" style={{ width: `${Math.round((city.median / best) * 100)}%` }} />
                </span>
                <span>
                  {pay.fromEuros(city.median)} <span className="muted small">{t("offres : {count}", { count: city.offers })}</span>
                </span>
              </li>
            ))}
          </ul>
        </div>
      ) : null}
    </div>
  );
}

/** Searches opened on the sites of the courses: nothing about the candidate goes there but the name of the skill. */
function Courses({ skill, france }: { skill: string; france: boolean }) {
  const query = encodeURIComponent(skill);
  const sites = [
    { name: "Coursera", url: `https://www.coursera.org/search?query=${query}` },
    ...(france || getLanguage() === "fr" ? [{ name: "FUN MOOC", url: `https://www.fun-mooc.fr/fr/cours/?query=${query}` }] : []),
    ...(france ? [{ name: "Mon Compte Formation", url: "https://www.moncompteformation.gouv.fr/espace-prive/html/#/" }] : []),
  ];
  return (
    <div className="row links">
      {sites.map((site) => (
        <a key={site.name} href={site.url} target="_blank" rel="noopener noreferrer" aria-label={t("{site} : cours pour {skill} (nouvel onglet)", { site: site.name, skill })}>
          {site.name} ↗
        </a>
      ))}
    </div>
  );
}

function SkillsResult({ data, country }: { data: Skills; country: string }) {
  if (!data.offers) {
    return (
      <Empty picture="search" title={t("Pas encore d'offres lues pour ce métier.")}>
        <p className="muted">{t("Lancez une analyse de votre CV : les compétences demandées par vos offres apparaîtront ici.")}</p>
        <Link className="btn btn-primary" to="/analyse">
          {t("Analyser mon CV")}
        </Link>
      </Empty>
    );
  }
  return (
    <div className="stack">
      <p className="muted small">{t("D'après {count} offres pour ce métier, comparées à votre profil et à votre CV.", { count: data.offers })}</p>
      {data.missing.length ? null : <Alert kind="success">{t("Votre profil montre déjà les compétences les plus demandées.")}</Alert>}
      <ul className="team skills-to-learn">
        {data.missing.map((line) => (
          <li className="stack" key={line.skill}>
            <div className="app-main">
              <h3>{line.skill}</h3>
              <p className="muted small">{t("demandée dans {count} offres sur {total}", { count: line.offers, total: data.offers })}</p>
            </div>
            <span className="meter" aria-hidden="true">
              <span className="meter-fill" style={{ width: `${Math.round((line.offers / data.offers) * 100)}%` }} />
            </span>
            <Courses skill={line.skill} france={country === "France"} />
            {line.schools?.length ? (
              <p className="small">
                {t("Enseignée sur DowsonBost par :")}{" "}
                {line.schools.map((school, index) => (
                  <span key={school.id}>
                    {index ? ", " : ""}
                    <Link to={schoolPath(school)}>{school.name}</Link>
                    {school.city ? ` (${school.city})` : ""}
                  </span>
                ))}
              </p>
            ) : null}
          </li>
        ))}
      </ul>
      {data.known.length ? (
        <div>
          <h3>{t("Vous les avez déjà")}</h3>
          <div className="chips">
            {data.known.map((line) => (
              <span className="tag" key={line.skill}>
                {line.skill}
              </span>
            ))}
          </div>
        </div>
      ) : null}
      {data.missing.length ? (
        <p className="muted small">
          {t("Vous en maîtrisez déjà une ? Ajoutez-la à votre profil, vos scores en tiendront compte.")} <Link to="/profil?onglet=parcours">{t("Compléter mon profil")}</Link>
        </p>
      ) : null}
    </div>
  );
}

export function SalariesPage() {
  const { user } = useAuth();
  const start: Search = { title: user?.target_job_title?.trim() ?? "", place: user?.home_city ?? "", country: user?.country || "France" };
  const [form, setForm] = useState(start);
  const [search, setSearch] = useState(start);
  const countries = useFormOptions().data?.countries ?? [form.country];
  const ready = search.title.length > 1;
  const ask = (path: string) => `/me/${path}?${new URLSearchParams({ ...search })}`;
  const salaries = useQuery({ queryKey: ["salaries", search], queryFn: () => get<Salaries>(ask("salaries")), enabled: ready });
  const skills = useQuery({ queryKey: ["skills-to-learn", search.title, search.country], queryFn: () => get<Skills>(ask("skills-to-learn")), enabled: ready });
  return (
    <div className="page">
      <h1>{t("Salaires et compétences")}</h1>
      <p className="muted">{t("Ce que proposent les offres pour votre métier, et ce qu'il vous reste à apprendre pour décrocher plus d'offres.")}</p>
      <Link className="btn btn-secondary btn-small my-search" to="/reconversion">
        <Icon name="trend" size={18} />
        {t("Changer de métier : voir les métiers proches du mien")}
      </Link>
      <form
        className="card stack"
        onSubmit={(event: FormEvent) => {
          event.preventDefault();
          setSearch({ ...form, title: form.title.trim(), place: form.place.trim() });
        }}
      >
        <div className="grid-2">
          <Field label={t("Métier")}>
            <TextInput required minLength={2} maxLength={160} value={form.title} onChange={(e) => setForm({ ...form, title: e.target.value })} />
          </Field>
          <Field label={t("Ville ou région (facultatif)")}>
            <TextInput maxLength={160} value={form.place} onChange={(e) => setForm({ ...form, place: e.target.value })} />
          </Field>
        </div>
        <Field label={t("Pays")}>
          <Select value={form.country} onChange={(e) => setForm({ ...form, country: e.target.value })}>
            {countries.map((country) => (
              <option key={country} value={country}>
                {t(country)}
              </option>
            ))}
          </Select>
        </Field>
        <div>
          <Button type="submit">{t("Voir les chiffres")}</Button>
        </div>
      </form>
      {ready ? (
        <>
          <Card title={t("Salaire")}>
            <Alert>{salaries.error instanceof Error ? salaries.error.message : ""}</Alert>
            {salaries.data ? <SalaryResult data={salaries.data} search={search} /> : salaries.isLoading ? <Loading /> : null}
          </Card>
          <Card title={t("Compétences à acquérir")}>
            <Alert>{skills.error instanceof Error ? skills.error.message : ""}</Alert>
            {skills.data ? <SkillsResult data={skills.data} country={search.country} /> : skills.isLoading ? <Loading /> : null}
          </Card>
        </>
      ) : null}
    </div>
  );
}
