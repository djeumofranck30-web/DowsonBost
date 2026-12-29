import { useInfiniteQuery } from "@tanstack/react-query";
import { useEffect, useRef, useState, type ReactNode } from "react";
import { Link, useLocation, useSearchParams } from "react-router-dom";
import { companyPath, offerPath, WORK_MODES, type BrowsedOffer, type ElsewhereOffer, type OfferPageOf } from "../api/company";
import { get } from "../api/client";
import { returnLater } from "../lib/returnTo";
import { asList } from "../api/profile";
import type { Department } from "../api/types";
import { useAuth } from "../auth/AuthContext";
import { msg, t } from "../i18n";
import { formatDate } from "../lib/format";
import { cleanPlaces, PlacesInput, placesToEdit } from "./CityField";
import { ElsewhereCard, VisitorElsewhereCard } from "./ElsewhereCard";
import { Empty } from "./Empty";
import { Icon } from "./Icon";
import { placeLine } from "./Match";
import { OfferTags } from "./OfferTags";
import { CompanyLogo } from "./OfferImage";
import { SaveOffer } from "./SaveOffer";
import { ScoreBadge } from "./Score";
import { ContractChips } from "./SearchFields";
import { duration, TravelFilter } from "./Travel";
import { Alert, Button, Card, Checkbox, Field, Loading, Select, TextInput } from "./ui";

const TEXTS = {
  title: { label: msg("Métier"), example: msg("ex. Vendeur") },
  company: { label: msg("Entreprise"), example: msg("ex. Atelier Nova") },
};
/** The places have a field of their own: there may be several. */
type TextName = keyof typeof TEXTS | "place";

/** Age of the offers, in days. */
const AGES: Record<string, string> = {
  "1": msg("Depuis hier"),
  "7": msg("Depuis 7 jours"),
  "30": msg("Depuis 30 jours"),
};

export function BrowsedCard({ offer }: { offer: BrowsedOffer }) {
  const { company } = offer;
  return (
    <article className="job">
      <div className="job-head">
        {typeof offer.score === "number" ? <ScoreBadge score={offer.score} /> : <CompanyLogo company={company} size={48} />}
        <div className="job-main">
          <h3>
            <Link to={offerPath(offer)}>{offer.title}</Link>
          </h3>
          <p className="muted">
            <Link to={companyPath(company)}>{company.name}</Link> · {placeLine({ ...offer, contract_type: "" })}
          </p>
          <p className="muted small">
            {t("publiée le {date}", { date: formatDate(offer.published_at, false) })}
            {offer.closes_on ? ` · ${t("à pourvoir avant le {date}", { date: formatDate(offer.closes_on, false) })}` : ""}
          </p>
          <OfferTags offer={offer} accessible={Boolean(offer.accommodations?.length)} place={[offer.city, t(offer.country)].filter(Boolean).join(", ")} />
        </div>
      </div>
      <div className="row links">
        <Link className="btn btn-primary btn-small" to={offerPath(offer)} aria-label={t("Voir l'offre : {title}", { title: offer.title })}>
          {t("Voir l'offre")}
        </Link>
        {offer.application_status ? <span className="tag tag-flat">{t("Candidature envoyée")}</span> : <SaveOffer offer={offer} />}
      </div>
    </article>
  );
}

/** The job and the place of the profile, to start from with one click. */
function useMySearch() {
  const { user } = useAuth();
  const title = user?.target_job_title?.trim() ?? "";
  const place =
    asList<string>(user?.selected_cities)[0] ?? asList<Department>(user?.selected_departments)[0]?.name ?? asList<string>(user?.admin_regions)[0] ?? "";
  return title ? { title, place } : null;
}

interface Props {
  /** Address of the search on the server. */
  endpoint: string;
  texts: TextName[];
  /** Contract, remote work and order: the offers of a single contract need none of them. The contract is always in sight. */
  detailed?: boolean;
  /** Time from home to each offer, and the longest one accepted. */
  travel?: boolean;
  /** Only the choice of the contracts. */
  contracts?: boolean;
  /** Choices of one click, kept in the address under `domain`. */
  domains?: Record<string, string>;
  /** Shown under the number of offers. */
  note?: (page: OfferPageOf, search: URLSearchParams) => ReactNode;
  /** Shown when nothing is found. */
  advice: string;
  /** Place to search in one click. */
  near?: string;
  /** Instead of the cards made for a candidate. */
  card?: (offer: BrowsedOffer | ElsewhereOffer) => ReactNode;
}

/** Free search among the offers. The address holds it: it can be shared, and « back » finds it again. */
export function OfferSearch({ endpoint, texts: names, detailed = false, travel = false, contracts = false, domains, note, advice, near, card }: Props) {
  const [params, setParams] = useSearchParams();
  const asked = params.toString();
  const clean = (name: TextName, text: string) => (name === "place" ? cleanPlaces(text) : text.trim());
  const [texts, setTexts] = useState(() => names.map((name) => (name === "place" ? placesToEdit : String)(params.get(name) ?? "")));
  const typed = texts.join("\n");
  const mine = useMySearch();
  const [wide] = useState(() => typeof window.matchMedia !== "function" || window.matchMedia("(min-width: 47.5em)").matches);

  function change(edit: (next: URLSearchParams) => void) {
    setParams(
      (current) => {
        const next = new URLSearchParams(current);
        edit(next);
        return next;
      },
      { replace: true },
    );
  }
  const choose = (name: string, value: string) => change((next) => (value ? next.set(name, value) : next.delete(name)));

  const chooseContracts = (chosen: string[]) =>
    change((next) => {
      next.delete("contract");
      chosen.forEach((contract) => next.append("contract", contract));
    });

  // Searches a moment after the last key.
  useEffect(() => {
    const timer = setTimeout(() => {
      if (names.every((name, index) => (params.get(name) ?? "") === clean(name, texts[index]))) return;
      change((next) => names.forEach((name, index) => (clean(name, texts[index]) ? next.set(name, clean(name, texts[index])) : next.delete(name))));
    }, 350);
    return () => clearTimeout(timer);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [typed, asked]); // « asked »: a contract chosen meanwhile is not lost

  const visitor = !useAuth().user;
  const { data, error, isLoading, isPlaceholderData, hasNextPage, isFetchingNextPage, fetchNextPage } = useInfiniteQuery({
    queryKey: ["offer-search", endpoint, asked],
    queryFn: ({ pageParam }) => {
      const query = new URLSearchParams(asked);
      query.set("page", String(pageParam));
      return get<OfferPageOf>(`${endpoint}?${query}`);
    },
    initialPageParam: 1,
    getNextPageParam: (last, pages) => (pages.length * last.page_size < last.total ? pages.length + 1 : undefined),
    placeholderData: (before) => before, // the list does not blink at each letter
  });
  // Back from the sign-up: the offer itself, not the search above it.
  const found = useRef<HTMLDivElement>(null);
  const straight = useLocation().hash === "#offres";
  const loaded = Boolean(data);
  useEffect(() => {
    if (straight && loaded) found.current?.scrollIntoView?.({ block: "start" });
  }, [straight, loaded]);
  const offers = data?.pages.flatMap((page) => page.offers) ?? [];
  const total = data?.pages[0].total ?? 0;

  /** « sort » only changes the order: it is not a filter. */
  const active: Array<{ key: string; label: string; remove: () => void }> = [
    ...names.flatMap((name, index) => {
      const value = params.get(name);
      return value ? [{ key: name, label: value.replaceAll(";", ", "), remove: () => setTexts(texts.map((text, i) => (i === index ? "" : text))) }] : [];
    }),
    ...(domains?.[params.get("domain") ?? ""] ? [{ key: "domain", label: t(domains[params.get("domain")!]), remove: () => choose("domain", "") }] : []),
    ...params.getAll("contract").map((contract) => ({ key: `contract-${contract}`, label: t(contract), remove: () => chooseContracts(params.getAll("contract").filter((other) => other !== contract)) })),
    ...(params.get("work_mode") ? [{ key: "work_mode", label: t(WORK_MODES[params.get("work_mode")!] ?? ""), remove: () => choose("work_mode", "") }] : []),
    ...(params.get("minutes")
      ? [{ key: "minutes", label: t("{time} au maximum", { time: duration(Number(params.get("minutes"))) }), remove: () => choose("minutes", "") }]
      : []),
    ...(params.get("accessible") ? [{ key: "accessible", label: t("Accueille les personnes handicapées"), remove: () => choose("accessible", "") }] : []),
    ...(params.get("abroad") ? [{ key: "abroad", label: t("Ouvert aux candidats à l'étranger"), remove: () => choose("abroad", "") }] : []),
    ...(params.get("days") ? [{ key: "days", label: t(AGES[params.get("days")!] ?? "Publiée"), remove: () => choose("days", "") }] : []),
  ];

  function reset() {
    setTexts(names.map(() => ""));
    setParams({}, { replace: true });
  }

  const age = (
    <Field label={t("Publiée")}>
      <Select value={params.get("days") ?? ""} onChange={(e) => choose("days", e.target.value)}>
        <option value="">{t("Peu importe")}</option>
        {Object.entries(AGES).map(([days, label]) => (
          <option key={days} value={days}>
            {t(label)}
          </option>
        ))}
      </Select>
    </Field>
  );

  return (
    <>
      <Card voice="filters">
        <form role="search" className="stack" onSubmit={(event) => event.preventDefault()}>
          <div className="grid-3">
            {names.map((name, index) => name === "place" ? (
              <PlacesInput key={name} value={texts[index]} onChange={(places) => setTexts(texts.map((text, position) => (position === index ? places : text)))} />
            ) : (
              <Field key={name} label={t(TEXTS[name].label)}>
                <TextInput
                  type="search"
                  maxLength={160}
                  placeholder={t(TEXTS[name].example)}
                  value={texts[index]}
                  onChange={(e) => setTexts(texts.map((text, position) => (position === index ? e.target.value : text)))}
                />
              </Field>
            ))}
            {detailed ? null : age}
          </div>
          {mine && texts.every((text) => !text) ? (
            <button
              type="button"
              className="btn btn-secondary btn-small my-search"
              onClick={() => setTexts(names.map((name) => (name === "company" ? "" : mine[name])))}
            >
              <Icon name="search" size={18} />
              {t("Reprendre ma recherche : {search}", { search: [mine.title, mine.place].filter(Boolean).join(", ") })}
            </button>
          ) : null}
          {near && !texts[names.indexOf("place")] ? (
            <button
              type="button"
              className="btn btn-secondary btn-small my-search"
              onClick={() => setTexts(names.map((name, index) => (name === "place" ? near : texts[index])))}
            >
              <Icon name="search" size={18} />
              {t("Voir seulement ma région : {region}", { region: near })}
            </button>
          ) : null}
          {domains ? (
            <Field label={t("Domaine")} group>
              <div className="chips chips-line">
                {Object.entries(domains).map(([value, label]) => {
                  const on = params.get("domain") === value;
                  return (
                    <button type="button" key={value} className={`chip ${on ? "chip-on" : ""}`} aria-pressed={on} onClick={() => choose("domain", on ? "" : value)}>
                      {t(label)}
                    </button>
                  );
                })}
              </div>
            </Field>
          ) : null}
          {travel ? <TravelFilter value={Number(params.get("minutes")) || 0} onChange={(minutes) => choose("minutes", minutes ? String(minutes) : "")} /> : null}
          {contracts || detailed ? <ContractChips any label={t("Type de contrat")} value={params.getAll("contract")} onChange={chooseContracts} /> : null}
          {detailed ? (
            // Folded on a phone, so that the offers are not far below.
            <details className="advanced" open={wide}>
              <summary>{visitor ? t("Date et télétravail") : t("Date, télétravail et classement")}</summary>
              <div className="stack">
                <div className="grid-3">
                  <Field label={t("Télétravail")}>
                    <Select value={params.get("work_mode") ?? ""} onChange={(e) => choose("work_mode", e.target.value)}>
                      <option value="">{t("Peu importe")}</option>
                      {Object.entries(WORK_MODES).map(([mode, label]) => (
                        <option key={mode} value={mode}>
                          {t(label)}
                        </option>
                      ))}
                    </Select>
                  </Field>
                  {age}
                  {visitor ? null : (
                    <Field label={t("Classer par")}>
                      <Select value={params.get("sort") ?? ""} onChange={(e) => choose("sort", e.target.value)}>
                        <option value="">{t("Plus récentes")}</option>
                        <option value="score">{t("Meilleur score")}</option>
                      </Select>
                    </Field>
                  )}
                </div>
                <Checkbox
                  label={t("Seulement les offres ouvertes aux candidats à l'étranger")}
                  checked={params.get("abroad") === "true"}
                  onChange={(e) => choose("abroad", e.target.checked ? "true" : "")}
                />
                <Checkbox
                  label={t("Seulement les offres qui disent accueillir les personnes handicapées")}
                  checked={params.get("accessible") === "true"}
                  onChange={(e) => choose("accessible", e.target.checked ? "true" : "")}
                />
                {params.get("accessible") ? (
                  <p className="muted small">
                    {t("Toutes les offres vous sont ouvertes, avec ou sans RQTH. Ici, vous voyez celles qui l'écrivent ou qui proposent des aménagements. Ce choix n'est pas gardé dans votre compte et les entreprises ne le voient pas.")}
                  </p>
                ) : null}
              </div>
            </details>
          ) : null}
        </form>
      </Card>
      <Alert>{error instanceof Error ? error.message : ""}</Alert>
      {isLoading ? <Loading /> : null}
      {data ? (
        <div className="found" ref={found}>
          <p className="row" role="status">
            <strong>{total === 1 ? t("1 offre") : t("{count} offres", { count: total })}</strong>
          </p>
          {active.length ? (
            <div className="chips" role="group" aria-label={t("Filtres choisis")}>
              {active.map(({ key, label, remove }) => (
                <button type="button" key={key} className="chip chip-remove" aria-label={t("Retirer le filtre {name}", { name: label })} onClick={remove}>
                  {label}
                  <Icon name="close" size={14} />
                </button>
              ))}
              <button type="button" className="link-button" onClick={reset}>
                {t("Effacer les filtres")}
              </button>
            </div>
          ) : null}
          {(contracts || detailed) && params.has("contract") ? <p className="muted small">{t("Les offres qui ne précisent pas leur contrat ne sont pas dans cette liste.")}</p> : null}
          {note?.(data.pages[0], params)}
        </div>
      ) : null}
      {data && total === 0 ? (
        <Empty picture="search" title={active.length ? t("Aucune offre ne correspond à ces filtres.") : t("Aucune offre en cours pour le moment.")}>
          {active.length ? <p className="muted">{advice}</p> : null}
          {card ? null : (
            <Link className="btn btn-secondary" to={visitor ? "/inscription" : "/analyse"} onClick={() => visitor && returnLater("/analyse")}>
              {t("Chercher avec mon CV")}
            </Link>
          )}
        </Empty>
      ) : null}
      {offers.length ? <h2 className="sr-only">{t("Offres")}</h2> : null}
      <div className="jobs" aria-busy={isPlaceholderData} data-voice={offers.length ? "offers" : undefined}>
        {offers.map((offer) => (card ? card(offer) : "url" in offer ? visitor ? <VisitorElsewhereCard key={`${offer.title} ${offer.company} ${offer.location}`} offer={offer} /> : <ElsewhereCard key={offer.url} offer={offer} /> : <BrowsedCard key={offer.id} offer={offer} />))}
      </div>
      {hasNextPage ? (
        <Button type="button" variant="secondary" busy={isFetchingNextPage} onClick={() => fetchNextPage()}>
          {t("Afficher plus d'offres ({count} restantes)", { count: total - offers.length })}
        </Button>
      ) : null}
    </>
  );
}
