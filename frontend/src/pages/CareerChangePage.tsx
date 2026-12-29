import { useQuery } from "@tanstack/react-query";
import { useState, type FormEvent } from "react";
import { Link } from "react-router-dom";
import { get } from "../api/client";
import { schoolPath } from "../api/school";
import { useAuth } from "../auth/AuthContext";
import { Collapse } from "../components/Collapse";
import { Empty } from "../components/Empty";
import { Icon } from "../components/Icon";
import { Alert, Button, Card, Field, Loading, TextInput } from "../components/ui";
import { getLanguage, msg, t } from "../i18n";
import { usePay } from "../lib/pay";
import { useCountUp, useSlidingList } from "../lib/motion";

interface NearJob {
  code: string;
  name: string;
  english: string;
  near: number;
  held: string[];
  to_learn: string[];
  /** 0: learnt on the job, 1: a few weeks or months, 2: a year or more. */
  training: 0 | 1 | 2;
  course: string;
  physical: boolean;
  public: boolean;
  outside: boolean;
  office_hours: boolean;
}

interface Details {
  figures: { low: number; median: number; high: number; offers: number } | null;
  schools: Array<{ id: number; name: string; city: string }>;
}

/** What a job uses, by the code of the server (services/career_changes.py). */
const USED: Record<string, string> = {
  client: msg("Relation avec le public"),
  sell: msg("Vendre et convaincre"),
  cash: msg("Encaisser"),
  numbers: msg("À l'aise avec les chiffres"),
  organise: msg("S'organiser"),
  team: msg("Travailler en équipe"),
  lead: msg("Encadrer une équipe"),
  write: msg("Écrire clairement"),
  office: msg("Bureautique"),
  code: msg("Informatique"),
  manual: msg("Travail manuel"),
  precision: msg("Précision"),
  machine: msg("Machines"),
  electric: msg("Électricité"),
  drive: msg("Conduite"),
  lift: msg("Effort physique"),
  hygiene: msg("Règles d'hygiène"),
  care: msg("Prendre soin des autres"),
  teach: msg("Transmettre"),
  languages: msg("Langues étrangères"),
  safety: msg("Règles de sécurité"),
  outdoor: msg("Travail en extérieur"),
  create: msg("Créativité"),
  stock: msg("Gestion des stocks"),
  cook: msg("Cuisine"),
  plans: msg("Lire un plan"),
  law: msg("Appliquer des règles"),
  analyse: msg("Analyser un problème"),
};

const TRAINING = [msg("Accessible sans diplôme"), msg("Quelques semaines ou mois de formation"), msg("Un an de formation ou plus")];

const WISHES: Array<{ key: string; label: string; keeps: (job: NearJob) => boolean }> = [
  { key: "now", label: msg("Sans reprendre d'études"), keeps: (job) => job.training === 0 },
  { key: "short", label: msg("Formation courte"), keeps: (job) => job.training < 2 },
  { key: "light", label: msg("Moins physique"), keeps: (job) => !job.physical },
  { key: "quiet", label: msg("Sans accueil du public"), keeps: (job) => !job.public },
  { key: "outside", label: msg("En extérieur"), keeps: (job) => job.outside },
  { key: "hours", label: msg("Horaires de bureau"), keeps: (job) => job.office_hours },
];

const closeness = (near: number) => (near >= 75 ? t("Très proche de votre métier") : near >= 55 ? t("Proche de votre métier") : t("À explorer"));

function OfferCount({ count }: { count: number }) {
  const shown = useCountUp(count, 700);
  return <>{count === 1 ? t("1 offre en ce moment") : t("{count} offres en ce moment", { count: shown })}</>;
}

function More({ job, place, country }: { job: NearJob; place: string; country: string }) {
  const { data, error } = useQuery({
    queryKey: ["career-change", job.code, place, country],
    queryFn: () => get<Details>(`/me/career-changes/${job.code}?${new URLSearchParams({ place, country })}`),
  });
  const pay = usePay(country);
  if (error) return <Alert>{error instanceof Error ? error.message : ""}</Alert>;
  if (!data) return <Loading rows={1} />;
  const figures = data.figures ? { low: pay.fromEuros(data.figures.low), high: pay.fromEuros(data.figures.high), count: data.figures.offers } : undefined;
  return (
    <div className="stack detail">
      <p>
        {figures
          ? pay.period === "month"
            ? t("Salaire : une offre sur deux propose entre {low} et {high} brut par mois (calculé sur {count} offres).", figures)
            : t("Salaire : une offre sur deux propose entre {low} et {high} brut par an (calculé sur {count} offres).", figures)
          : t("Salaire : pas encore assez d'offres pour donner un chiffre honnête.")}
      </p>
      <p>
        <strong>{t("Le chemin habituel :")}</strong> {job.course}
      </p>
      {data.schools.length ? (
        <p>
          {t("Enseigné sur DowsonBost par :")}{" "}
          {data.schools.map((school, index) => (
            <span key={school.id}>
              {index ? ", " : ""}
              <Link to={schoolPath(school)}>{school.name}</Link>
              {school.city ? ` (${school.city})` : ""}
            </span>
          ))}
        </p>
      ) : null}
      {country === "France" ? (
        <a href="https://www.moncompteformation.gouv.fr/" target="_blank" rel="noopener noreferrer">
          {t("Chercher cette formation sur Mon Compte Formation")} ↗
        </a>
      ) : null}
    </div>
  );
}

function JobIdea({ job, offers, place, country }: { job: NearJob; offers?: number; place: string; country: string }) {
  const [open, setOpen] = useState(false);
  // The offers are written in the language of the country: the French name finds them there.
  const name = getLanguage() === "fr" ? job.name : `${job.name} (${job.english})`;
  return (
    <article className="job" data-key={job.code}>
      <div className="job-main">
        <h3>{name}</h3>
        <div className="chips">
          <span className={`tag tag-flat ${job.near >= 75 ? "travel-near" : ""}`}>{closeness(job.near)}</span>
          <span className="tag tag-flat">{t(TRAINING[job.training])}</span>
          {offers === undefined ? null : (
            <span className="tag tag-flat">
              <OfferCount count={offers} />
            </span>
          )}
        </div>
      </div>
      <div className="grid-2 idea-skills">
        <div>
          <p className="field-label">{t("Vous savez déjà")}</p>
          <ul>
            {job.held.map((skill, index) => (
              <li key={skill} className="skill-held" style={{ animationDelay: `${index * 70}ms` }}>
                <Icon name="check" size={18} />
                {t(USED[skill] ?? skill)}
              </li>
            ))}
          </ul>
        </div>
        {job.to_learn.length ? (
          <div>
            <p className="field-label">{t("À apprendre")}</p>
            <ul>
              {job.to_learn.map((skill) => (
                <li key={skill} className="skill-new">
                  <Icon name="trend" size={18} />
                  {t(USED[skill] ?? skill)}
                </li>
              ))}
            </ul>
          </div>
        ) : null}
      </div>
      <div className="row links">
        <Link className="btn btn-primary btn-small" to={`/emplois?${new URLSearchParams({ title: job.name })}`} aria-label={t("Voir les offres : {title}", { title: job.name })}>
          {t("Voir les offres")}
        </Link>
        <button type="button" className="link-button" aria-expanded={open} aria-label={t("Salaire et formation : {title}", { title: job.name })} onClick={() => setOpen(!open)}>
          {open ? t("Masquer le détail") : t("Salaire et formation")}
        </button>
      </div>
      <Collapse open={open}>
        <More job={job} place={place} country={country} />
      </Collapse>
    </article>
  );
}

/** Jobs near the one of the candidate: what they already know, what is left to learn, and the offers behind each. */
export function CareerChangePage() {
  const { user } = useAuth();
  const country = user?.country || "France";
  const place = user?.home_city ?? "";
  const [asked, setAsked] = useState("");
  const [typed, setTyped] = useState<string>();
  const [wishes, setWishes] = useState<string[]>([]);
  const { data, error, isFetching } = useQuery({
    queryKey: ["career-changes", asked],
    queryFn: () => get<{ title: string; known: boolean; jobs: NearJob[] }>(`/me/career-changes?${new URLSearchParams({ title: asked })}`),
    placeholderData: (before) => before,
  });
  const codes = data?.jobs.map((job) => job.code) ?? [];
  const offers = useQuery({
    queryKey: ["career-offers", codes, country],
    queryFn: () => get<Record<string, number>>(`/me/career-changes/offers?${new URLSearchParams([...codes.map((code) => ["code", code]), ["country", country]])}`),
    enabled: codes.length > 0,
  }).data;
  const list = useSlidingList<HTMLDivElement>();
  const chosen = WISHES.filter(({ key }) => wishes.includes(key));
  const jobs = (data?.jobs ?? []).filter((job) => chosen.every(({ keeps }) => keeps(job)));
  return (
    <div className="page">
      <Link to="/salaires">{t("Salaires et compétences")}</Link>
      <h1>{t("Changer de métier")}</h1>
      <p className="muted">{t("Des métiers proches du vôtre, où ce que vous savez déjà faire vous sert dès le premier jour.")}</p>
      <form
        className="card stack"
        onSubmit={(event: FormEvent) => {
          event.preventDefault();
          setAsked((typed ?? data?.title ?? "").trim());
        }}
      >
        <Field label={t("Mon métier actuel ou le dernier que j'ai fait")}>
          <TextInput required minLength={2} maxLength={160} placeholder={t("ex. Vendeur")} value={typed ?? data?.title ?? ""} onChange={(e) => setTyped(e.target.value)} />
        </Field>
        <Field label={t("Ce que je cherche")} group>
          <div className="chips">
            {WISHES.map(({ key, label }) => {
              const on = wishes.includes(key);
              return (
                <button type="button" key={key} className={`chip ${on ? "chip-on" : ""}`} aria-pressed={on} onClick={() => setWishes(on ? wishes.filter((other) => other !== key) : [...wishes, key])}>
                  {t(label)}
                </button>
              );
            })}
          </div>
        </Field>
        <div>
          <Button type="submit" busy={isFetching}>
            {t("Voir les métiers proches")}
          </Button>
        </div>
      </form>
      <Alert>{error instanceof Error ? error.message : ""}</Alert>
      {!data && !error ? <Loading /> : null}
      {data && !data.jobs.length ? (
        <Empty picture="search" title={data.title ? t("Nous ne connaissons pas encore ce métier.") : t("Quel est votre métier ?")}>
          <p className="muted">{t("Essayez un nom plus simple, par exemple « Vendeur » ou « Comptable ».")}</p>
        </Empty>
      ) : null}
      {data?.jobs.length ? (
        <p role="status">
          <strong>{jobs.length === 1 ? t("1 métier proche de « {title} »", { title: data.title }) : t("{count} métiers proches de « {title} »", { count: jobs.length, title: data.title })}</strong>
        </p>
      ) : null}
      {data?.jobs.length && !jobs.length ? <Alert kind="info">{t("Aucun de ces métiers ne remplit tous vos souhaits. Retirez-en un.")}</Alert> : null}
      <div className="jobs" ref={list}>
        {jobs.map((job) => (
          <JobIdea key={job.code} job={job} offers={offers?.[job.code]} place={place} country={country} />
        ))}
      </div>
      <Card title={t("Comment ces idées sont trouvées")}>
        <div className="stack">
          <p>
            {t("DowsonBost compare ce qu'utilise votre métier, et ce que montre votre CV, avec une liste de 93 métiers. C'est notre propre comparaison, pas un avis officiel : les formations sont données à titre indicatif.")}
          </p>
          {country === "France" ? (
            <p>
              {t("Pour en parler avec quelqu'un, le conseil en évolution professionnelle est gratuit et ouvert à tous.")}{" "}
              <a href="https://mon-cep.org/" target="_blank" rel="noopener noreferrer">
                {t("Trouver un conseiller")} ↗
              </a>
            </p>
          ) : null}
        </div>
      </Card>
    </div>
  );
}
