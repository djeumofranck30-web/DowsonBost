import { useInfiniteQuery } from "@tanstack/react-query";
import { useEffect, useState } from "react";
import { useSearchParams } from "react-router-dom";
import type { BrowsedOffer, ElsewhereOffer } from "../api/company";
import { get } from "../api/client";
import { Empty } from "../components/Empty";
import { MySchoolCard } from "../components/MySchool";
import { CompanyLogo } from "../components/OfferImage";
import { Alert, Button, Card, Field, Loading, TextInput } from "../components/ui";
import { t } from "../i18n";
import { formatDate } from "../lib/format";
import { BrowsedCard } from "./AllOffersPage";

interface Answer {
  offers: Array<BrowsedOffer | ElsewhereOffer>;
  total: number;
  page_size: number;
}

function ElsewhereCard({ offer }: { offer: ElsewhereOffer }) {
  return (
    <article className="job">
      <div className="job-head">
        <CompanyLogo company={{ name: offer.company }} size={48} />
        <div className="job-main">
          <h3>{offer.title}</h3>
          <p className="muted">
            {offer.company} · {offer.location}
          </p>
          <p className="muted small">
            {offer.published_at ? `${t("publiée le {date}", { date: formatDate(offer.published_at, false) })} · ` : ""}
            {offer.source}
          </p>
        </div>
      </div>
      <div className="row links">
        <a
          className="btn btn-secondary btn-small"
          href={offer.url}
          target="_blank"
          rel="noopener noreferrer"
          aria-label={t("Voir sur le site d'origine : {title} (nouvel onglet)", { title: offer.title })}
        >
          {t("Voir sur le site d'origine")} ↗
        </a>
      </div>
    </article>
  );
}

/** Work-study offers. The address holds the search, as on « Toutes les offres ». */
export function ApprenticeshipsPage() {
  const [params, setParams] = useSearchParams();
  const [title, setTitle] = useState(params.get("title") ?? "");
  const [place, setPlace] = useState(params.get("place") ?? "");
  const asked = params.toString();

  // Searches a moment after the last key.
  useEffect(() => {
    const timer = setTimeout(() => {
      const next = new URLSearchParams();
      if (title.trim()) next.set("title", title.trim());
      if (place.trim()) next.set("place", place.trim());
      if (next.toString() !== asked) setParams(next, { replace: true });
    }, 350);
    return () => clearTimeout(timer);
  }, [title, place, asked, setParams]);

  const { data, error, isLoading, hasNextPage, isFetchingNextPage, fetchNextPage } = useInfiniteQuery({
    queryKey: ["apprenticeships", asked],
    queryFn: ({ pageParam }) => {
      const query = new URLSearchParams(asked);
      query.set("page", String(pageParam));
      return get<Answer>(`/apprenticeships?${query}`);
    },
    initialPageParam: 1,
    getNextPageParam: (last, pages) => (pages.length * last.page_size < last.total ? pages.length + 1 : undefined),
    placeholderData: (before) => before, // the list does not blink at each letter
  });
  const offers = data?.pages.flatMap((page) => page.offers) ?? [];
  const total = data?.pages[0].total ?? 0;

  return (
    <div className="page">
      <h1 data-voice="title">{t("Spécial alternance")}</h1>
      <p className="muted">
        {t("Les offres en alternance en France, réunies au même endroit : celles déposées sur DowsonBost, puis celles des sites carrières des entreprises. C'est gratuit pour les candidats.")}
      </p>
      <MySchoolCard />
      <Card voice="filters">
        <form role="search" className="grid-3" onSubmit={(event) => event.preventDefault()}>
          <Field label={t("Métier")}>
            <TextInput type="search" maxLength={160} placeholder={t("ex. Vendeur")} value={title} onChange={(e) => setTitle(e.target.value)} />
          </Field>
          <Field label={t("Ville ou région")}>
            <TextInput type="search" maxLength={160} placeholder={t("ex. Lyon")} value={place} onChange={(e) => setPlace(e.target.value)} />
          </Field>
        </form>
      </Card>
      <Alert>{error instanceof Error ? error.message : ""}</Alert>
      {isLoading ? <Loading /> : null}
      {data ? (
        <p className="row" role="status">
          <strong>{total === 1 ? t("1 offre") : t("{count} offres", { count: total })}</strong>
          {asked ? (
            <button
              type="button"
              className="link-button"
              onClick={() => {
                setTitle("");
                setPlace("");
              }}
            >
              {t("Effacer les filtres")}
            </button>
          ) : null}
        </p>
      ) : null}
      {data && total === 0 ? (
        <Empty picture="search" title={asked ? t("Aucune offre ne correspond à ces filtres.") : t("Aucune offre en cours pour le moment.")}>
          {asked ? <p className="muted">{t("Essayez un autre métier, ou une région au lieu d'une ville.")}</p> : null}
        </Empty>
      ) : null}
      {offers.length ? <h2 className="sr-only">{t("Offres")}</h2> : null}
      <div className="jobs" data-voice={offers.length ? "offers" : undefined}>
        {offers.map((offer) => ("url" in offer ? <ElsewhereCard key={offer.url} offer={offer} /> : <BrowsedCard key={offer.id} offer={offer} />))}
      </div>
      {hasNextPage ? (
        <Button type="button" variant="secondary" busy={isFetchingNextPage} onClick={() => fetchNextPage()}>
          {t("Afficher plus d'offres ({count} restantes)", { count: total - offers.length })}
        </Button>
      ) : null}
    </div>
  );
}
