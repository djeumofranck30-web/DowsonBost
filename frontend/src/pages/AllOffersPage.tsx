import { useInfiniteQuery } from "@tanstack/react-query";
import { useEffect, useState } from "react";
import { Link, useLocation, useSearchParams } from "react-router-dom";
import { companyPath, offerPath, WORK_MODES, type BrowsedOffer, type OfferPageOf } from "../api/company";
import { get } from "../api/client";
import { useAuth } from "../auth/AuthContext";
import { Empty } from "../components/Empty";
import { placeLine } from "../components/Match";
import { CompanyLogo } from "../components/OfferImage";
import { SaveOffer } from "../components/SaveOffer";
import { ScoreBadge } from "../components/Score";
import { ContractChips } from "../components/SearchFields";
import { Alert, Button, Card, Field, Loading, Select, TextInput } from "../components/ui";
import { VisitorFrame } from "../components/VisitorFrame";
import { t } from "../i18n";
import { formatDate } from "../lib/format";

const TEXTS = ["title", "company", "place"] as const;

/** The offers that match, or every offer. */
export function OffersSwitch() {
  const all = useLocation().pathname === "/emplois";
  return (
    <nav className="switch" aria-label={t("Offres des entreprises")} data-voice="switch">
      <Link to="/offres" aria-current={all ? undefined : "page"}>
        {t("Pour moi")}
      </Link>
      <Link to="/emplois" aria-current={all ? "page" : undefined}>
        {t("Toutes les offres")}
      </Link>
    </nav>
  );
}

function BrowsedCard({ offer }: { offer: BrowsedOffer }) {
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
            <Link to={companyPath(company)}>{company.name}</Link> · {placeLine(offer)}
          </p>
          <p className="muted small">
            {t("publiée le {date}", { date: formatDate(offer.published_at, false) })}
            {offer.closes_on ? ` · ${t("à pourvoir avant le {date}", { date: formatDate(offer.closes_on, false) })}` : ""}
          </p>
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

/** Every open offer of the companies, with a free search. The address holds the search: it can be shared, and « back » finds it again. */
export function AllOffersPage() {
  const { user } = useAuth();
  const [params, setParams] = useSearchParams();
  const asked = params.toString();
  const [texts, setTexts] = useState(() => TEXTS.map((name) => params.get(name) ?? ""));
  const typed = texts.join("\n");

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

  // Searches a moment after the last key.
  useEffect(() => {
    const timer = setTimeout(() => {
      if (TEXTS.every((name, index) => (params.get(name) ?? "") === texts[index].trim())) return;
      change((next) =>
        TEXTS.forEach((name, index) => (texts[index].trim() ? next.set(name, texts[index].trim()) : next.delete(name))),
      );
    }, 350);
    return () => clearTimeout(timer);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [typed, asked]); // « asked »: a contract chosen meanwhile is not lost

  const { data, error, isLoading, hasNextPage, isFetchingNextPage, fetchNextPage } = useInfiniteQuery({
    queryKey: ["all-offers", Boolean(user), asked],
    queryFn: ({ pageParam }) => {
      const query = new URLSearchParams(asked);
      query.set("page", String(pageParam));
      return get<OfferPageOf>(`${user ? "/company-offers/all" : "/public-offers"}?${query}`);
    },
    initialPageParam: 1,
    getNextPageParam: (last, pages) => (pages.length * last.page_size < last.total ? pages.length + 1 : undefined),
    placeholderData: (before) => before, // the list does not blink at each letter
  });
  const offers = data?.pages.flatMap((page) => page.offers) ?? [];
  const total = data?.pages[0].total ?? 0;
  const contracts = params.getAll("contract");
  const labels = [t("Métier"), t("Entreprise"), t("Ville ou région")];
  const examples = [t("ex. Vendeur"), t("ex. Atelier Nova"), t("ex. Lyon")];

  function reset() {
    setTexts(TEXTS.map(() => ""));
    setParams({}, { replace: true });
  }

  return (
    <div className="page">
      <h1 data-voice="title">{user ? t("Offres des entreprises") : t("Offres d'emploi")}</h1>
      {user ? <OffersSwitch /> : null}
      <p className="muted">{t("Toutes les offres déposées sur DowsonBost par des entreprises vérifiées.")}</p>
      <Card voice="filters">
        <form role="search" className="stack" onSubmit={(event) => event.preventDefault()}>
          <div className="grid-3">
            {TEXTS.map((name, index) => (
              <Field key={name} label={labels[index]}>
                <TextInput
                  type="search"
                  maxLength={160}
                  placeholder={examples[index]}
                  value={texts[index]}
                  onChange={(e) => setTexts(texts.map((text, position) => (position === index ? e.target.value : text)))}
                />
              </Field>
            ))}
          </div>
          <div className="offer-filters">
            <ContractChips
              label={t("Contrat")}
              value={contracts}
              onChange={(chosen) =>
                change((next) => {
                  next.delete("contract");
                  chosen.forEach((contract) => next.append("contract", contract));
                })
              }
            />
            <Field label={t("Télétravail")}>
              <Select value={params.get("work_mode") ?? ""} onChange={(e) => change((next) => (e.target.value ? next.set("work_mode", e.target.value) : next.delete("work_mode")))}>
                <option value="">{t("Peu importe")}</option>
                {Object.entries(WORK_MODES).map(([mode, label]) => (
                  <option key={mode} value={mode}>
                    {t(label)}
                  </option>
                ))}
              </Select>
            </Field>
          </div>
        </form>
      </Card>
      <Alert>{error instanceof Error ? error.message : ""}</Alert>
      {isLoading ? <Loading /> : null}
      {data ? (
        <p className="row" role="status">
          <strong>{total === 1 ? t("1 offre") : t("{count} offres", { count: total })}</strong>
          {asked ? (
            <button type="button" className="link-button" onClick={reset}>
              {t("Effacer les filtres")}
            </button>
          ) : null}
        </p>
      ) : null}
      {data && total === 0 ? (
        <Empty picture="search" title={asked ? t("Aucune offre ne correspond à ces filtres.") : t("Aucune offre en cours pour le moment.")}>
          {asked ? <p className="muted">{t("Essayez un mot plus court, une autre ville ou un autre contrat.")}</p> : null}
        </Empty>
      ) : null}
      <div className="jobs" data-voice={offers.length ? "offers" : undefined}>
        {offers.map((offer) => (
          <BrowsedCard key={offer.id} offer={offer} />
        ))}
      </div>
      {hasNextPage ? (
        <Button type="button" variant="secondary" busy={isFetchingNextPage} onClick={() => fetchNextPage()}>
          {t("Afficher plus d'offres ({count} restantes)", { count: total - offers.length })}
        </Button>
      ) : null}
    </div>
  );
}

/** The same page for a visitor who is not signed in. */
export function VisitorOffersPage() {
  return (
    <VisitorFrame>
      <AllOffersPage />
    </VisitorFrame>
  );
}
