import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useState } from "react";
import { del, get, post } from "../../api/client";
import { Link } from "react-router-dom";
import { offerPath, type BrowsedOffer, type ElsewhereOffer } from "../../api/company";
import { useSchoolHome, useSchoolWeek, useStudents } from "../../api/school";
import { placeLine } from "../../components/Match";
import { CompanyLogo } from "../../components/OfferImage";
import { OfferSearch } from "../../components/OfferSearch";
import { t } from "../../i18n";
import { Alert, Button, Field } from "../../components/ui";
import { formatDate } from "../../lib/format";
import { DOMAINS } from "../ApprenticeshipsPage";

/** For those who are not on DowsonBost: the share menu of a phone, or a text to paste. */
function ShareOffer({ title, company, url, onSent }: { title: string; company: string; url: string; onSent: () => void }) {
  const [copied, setCopied] = useState(false);
  useEffect(() => {
    if (!copied) return;
    const timer = setTimeout(() => setCopied(false), 2500);
    return () => clearTimeout(timer);
  }, [copied]);
  async function send() {
    const text = t("Offre à voir : {title}, chez {company}", { title, company });
    try {
      if (typeof navigator.share === "function") await navigator.share({ title, text, url });
      else {
        await navigator.clipboard.writeText(`${text}\n${url}`);
        setCopied(true);
      }
      onSent();
    } catch {
      // Share menu closed, or copy refused by the browser.
    }
  }
  return (
    <button type="button" className="btn btn-secondary btn-small" aria-label={copied ? undefined : t("Partager ailleurs : {title}", { title })} onClick={() => void send()}>
      <span aria-live="polite">{copied ? t("Texte copié, collez-le dans votre message") : t("Partager ailleurs")}</span>
    </button>
  );
}

/** ``searching``: students of the school who still search. */
function SchoolOffer({ offer, searching, onPutAside }: { offer: BrowsedOffer | ElsewhereOffer; searching: number; onPutAside?: () => void }) {
  const elsewhere = "url" in offer;
  const [sharedAt, setSharedAt] = useState(offer.shared_at ?? "");
  const [sentAt, setSentAt] = useState(offer.sent_at ?? "");
  const [choosing, setChoosing] = useState(false);
  const [groups, setGroups] = useState<number[]>([]);
  const mine = useStudents(searching > 0).data?.groups ?? [];
  const which = elsewhere ? { url: offer.url } : { offer_id: offer.id };
  const send = useMutation({
    mutationFn: () => post<{ sent_at: string; students: number }>("/school/sent-offers", { ...which, groups }),
    onSuccess: (answer) => {
      setSentAt(answer.sent_at);
      setChoosing(false);
    },
  });
  const takeBack = useMutation({
    mutationFn: () => post("/school/sent-offers/take-back", which),
    onSuccess: () => {
      send.reset();
      setSentAt("");
      setSharedAt("");
    },
  });
  const problem = send.error ?? takeBack.error;
  // The offer is already with the school: a mark that is not kept is no reason to worry it.
  const keep = () =>
    void post<{ shared_at: string }>("/school/shares", which).then(
      (answer) => setSharedAt(answer.shared_at),
      () => undefined,
    );
  const company = elsewhere ? { name: offer.company } : offer.company;
  return (
    <article className="job">
      <div className="job-head">
        <CompanyLogo company={company} size={48} />
        <div className="job-main">
          <h3>{offer.title}</h3>
          <p className="muted">
            {company.name} · {elsewhere ? [offer.location, offer.contract_type ? t(offer.contract_type) : ""].filter(Boolean).join(" · ") : placeLine(offer)}
          </p>
          {offer.published_at ? <p className="muted small">{t("publiée le {date}", { date: formatDate(offer.published_at, false) })}</p> : null}
        </div>
      </div>
      <div className="row links">
        {searching && !sentAt && !choosing ? (
          <Button type="button" className="btn btn-primary btn-small" busy={send.isPending} aria-label={t("Envoyer à mes élèves : {title}", { title: offer.title })} onClick={() => (mine.length ? setChoosing(true) : send.mutate())}>
            {t("Envoyer à mes élèves")}
          </Button>
        ) : null}
        <ShareOffer title={offer.title} company={company.name} url={elsewhere ? offer.url : `${window.location.origin}${offerPath(offer)}`} onSent={keep} />
        {elsewhere ? (
          <a
            className="btn btn-secondary btn-small"
            href={offer.url}
            target="_blank"
            rel="noopener noreferrer"
            aria-label={t("Voir sur le site d'origine : {title} (nouvel onglet)", { title: offer.title })}
          >
            {t("Voir sur le site d'origine")} ↗
          </a>
        ) : (
          <Link className="btn btn-secondary btn-small" to={offerPath(offer)} aria-label={t("Voir l'offre : {title}", { title: offer.title })}>
            {t("Voir l'offre")}
          </Link>
        )}
        {onPutAside && !sentAt ? (
          <button type="button" className="link-button" aria-label={t("Pas pour mes élèves : {title}", { title: offer.title })} onClick={onPutAside}>
            {t("Pas pour mes élèves")}
          </button>
        ) : null}
        {sharedAt && !sentAt ? <span className="tag tag-flat">{t("Partagée le {date}", { date: formatDate(sharedAt, false) })}</span> : null}
      </div>
      {choosing ? (
        <div className="confirm stack">
          <Field label={t("À qui l'envoyer ?")} group>
            <div className="chips">
              <button type="button" className={`chip ${groups.length ? "" : "chip-on"}`} aria-pressed={!groups.length} onClick={() => setGroups([])}>
                {t("Tous mes élèves")}
              </button>
              {mine.map((group) => {
                const on = groups.includes(group.id);
                return (
                  <button
                    key={group.id}
                    type="button"
                    className={`chip ${on ? "chip-on" : ""}`}
                    aria-pressed={on}
                    onClick={() => setGroups(on ? groups.filter((id) => id !== group.id) : [...groups, group.id])}
                  >
                    {group.name}
                  </button>
                );
              })}
            </div>
          </Field>
          <div className="row">
            <Button type="button" busy={send.isPending} onClick={() => send.mutate()}>
              {t("Envoyer")}
            </Button>
            <Button type="button" variant="secondary" onClick={() => setChoosing(false)}>
              {t("Annuler")}
            </Button>
          </div>
        </div>
      ) : null}
      {sentAt ? (
        <div className="row" role="status">
          <span>
            {send.data
              ? t("C'est envoyé. Élèves qui la voient sur leur accueil : {count}", { count: send.data.students })
              : t("Sur l'accueil de vos élèves depuis le {date}", { date: formatDate(sentAt, false) })}
          </span>
          <button type="button" className="link-button" disabled={takeBack.isPending} aria-label={t("Retirer l'offre : {title}", { title: offer.title })} onClick={() => takeBack.mutate()}>
            {t("Retirer")}
          </button>
        </div>
      ) : null}
      <Alert>{problem instanceof Error ? problem.message : ""}</Alert>
    </article>
  );
}

const PROPOSED = ["school", "proposals"];

/** Companies of the region ask the school to pass these on. */
function Proposals({ searching }: { searching: number }) {
  const queryClient = useQueryClient();
  // Read again only at the next visit: an offer just sent keeps its place, and its answer.
  const { data } = useQuery({ queryKey: PROPOSED, queryFn: () => get<{ offers: BrowsedOffer[] }>("/school/proposals"), staleTime: Infinity, gcTime: 0 });
  const putAside = useMutation({
    mutationFn: (id: number) => del(`/school/proposals/${id}`),
    onSuccess: (_, id) => queryClient.setQueryData<{ offers: BrowsedOffer[] }>(PROPOSED, (old) => old && { offers: old.offers.filter((offer) => offer.id !== id) }),
  });
  if (!data?.offers.length) return null;
  return (
    <>
      <h2>{t("Proposées par des entreprises ({count})", { count: data.offers.length })}</h2>
      <p className="muted small">{t("Des entreprises de votre pays vous proposent ces offres. Celles de votre région sont en premier.")}</p>
      <div className="jobs">
        {data.offers.map((offer) => (
          <SchoolOffer key={offer.id} offer={offer} searching={searching} onPutAside={() => putAside.mutate(offer.id)} />
        ))}
      </div>
      <Alert>{putAside.error instanceof Error ? putAside.error.message : ""}</Alert>
      <h2>{t("Chercher d'autres offres")}</h2>
    </>
  );
}

/** Offers of every contract, for a school to send to its students. */
export function SchoolOffersPage() {
  const week = useSchoolWeek().data;
  const region = week?.abroad ? undefined : week?.region;
  const home = useSchoolHome().data;
  const searching = home ? home.students - home.found : 0;
  return (
    <div className="page">
      <h1>{t("Offres pour vos élèves")}</h1>
      <p className="muted">{t("Stage, alternance, CDI, CDD, intérim : choisissez une offre et envoyez-la à vos élèves, ou partagez-la par e-mail et dans votre groupe de classe.")}</p>
      {searching ? (
        <p>{t("Élèves qui cherchent encore : {count}. L'offre envoyée s'affiche 30 jours sur leur accueil, en premier si elle correspond à leur recherche.", { count: searching })}</p>
      ) : null}
      <Proposals searching={searching} />
      <OfferSearch
        endpoint="/school/offers"
        texts={["title", "place"]}
        contracts
        domains={DOMAINS}
        advice={t("Essayez un autre métier, ou une région au lieu d'une ville.")}
        near={region}
        note={(_, search) =>
          search.get("title") || (search.has("contract") && search.getAll("contract").every((contract) => ["Alternance", "Stage"].includes(contract))) ? null : <p className="muted small">{t("Indiquez un métier pour voir aussi les CDI, CDD et missions des sites carrières.")}</p>
        }
        card={(offer) => <SchoolOffer key={"url" in offer ? offer.url : offer.id} offer={offer} searching={searching} />}
      />
    </div>
  );
}
