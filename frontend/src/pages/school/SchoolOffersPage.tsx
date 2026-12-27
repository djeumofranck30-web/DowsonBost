import { useEffect, useState } from "react";
import { post } from "../../api/client";
import { Link } from "react-router-dom";
import { offerPath, type BrowsedOffer, type ElsewhereOffer } from "../../api/company";
import { useSchoolWeek } from "../../api/school";
import { placeLine } from "../../components/Match";
import { CompanyLogo } from "../../components/OfferImage";
import { OfferSearch } from "../../components/OfferSearch";
import { t } from "../../i18n";
import { formatDate } from "../../lib/format";
import { DOMAINS } from "../ApprenticeshipsPage";

/** Sends the offer to the students: the share menu of a phone, or a text to paste. */
function SendOffer({ title, company, url, onSent }: { title: string; company: string; url: string; onSent: () => void }) {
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
    <button type="button" className="btn btn-primary btn-small" aria-label={copied ? undefined : t("Envoyer à mes élèves : {title}", { title })} onClick={() => void send()}>
      <span aria-live="polite">{copied ? t("Texte copié, collez-le dans votre message") : t("Envoyer à mes élèves")}</span>
    </button>
  );
}

function SchoolOffer({ offer }: { offer: BrowsedOffer | ElsewhereOffer }) {
  const elsewhere = "url" in offer;
  const [sharedAt, setSharedAt] = useState(offer.shared_at ?? "");
  // The offer is already with the school: a mark that is not kept is no reason to worry it.
  const keep = () =>
    void post<{ shared_at: string }>("/school/shares", elsewhere ? { url: offer.url } : { offer_id: offer.id }).then(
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
        <SendOffer title={offer.title} company={company.name} url={elsewhere ? offer.url : `${window.location.origin}${offerPath(offer)}`} onSent={keep} />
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
        {sharedAt ? <span className="tag tag-flat">{t("Partagée le {date}", { date: formatDate(sharedAt, false) })}</span> : null}
      </div>
    </article>
  );
}

/** Offers of every contract, for a school to send to its students. */
export function SchoolOffersPage() {
  const region = useSchoolWeek().data?.region;
  return (
    <div className="page">
      <h1>{t("Offres pour vos élèves")}</h1>
      <p className="muted">{t("Stage, alternance, CDI, CDD, intérim : choisissez une offre et envoyez-la à vos élèves, par e-mail ou dans votre groupe de classe.")}</p>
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
        card={(offer) => <SchoolOffer key={"url" in offer ? offer.url : offer.id} offer={offer} />}
      />
    </div>
  );
}
