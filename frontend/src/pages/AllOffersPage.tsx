import { Link, useLocation } from "react-router-dom";
import { BackToOffer } from "../components/BackToOffer";
import { MySchoolCard } from "../components/MySchool";
import { OfferSearch } from "../components/OfferSearch";
import { VisitorFrame } from "../components/VisitorFrame";
import { t } from "../i18n";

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

/** Every open offer of the companies, then those of the career sites once a job is asked for. */
export function AllOffersPage() {
  return (
    <div className="page">
      <h1 data-voice="title">{t("Offres des entreprises")}</h1>
      <OffersSwitch />
      <p className="muted">
        {t("Écrivez un métier : vous voyez d'abord les offres déposées sur DowsonBost par des entreprises vérifiées, puis celles des sites carrières.")}
      </p>
      <BackToOffer />
      <MySchoolCard />
      <OfferSearch
        endpoint="/company-offers/all"
        texts={["title", "company", "place"]}
        detailed
        travel
        advice={t("Essayez un mot plus court, une autre ville ou un autre contrat.")}
        note={({ elsewhere = 0 }, search) => {
          if (search.get("abroad")) return <p className="muted small">{t("Les sites carrières ne disent pas s'ils acceptent les candidats à l'étranger : seules les offres déposées sur DowsonBost sont montrées.")}</p>;
          if (elsewhere) return <p className="muted small">{t("Dont {count} sur les sites carrières : postulez d'ici ou sur leur site, puis suivez-les dans « Candidatures ».", { count: elsewhere })}</p>;
          if (search.get("title") || search.get("company") || search.get("accessible")) return null;
          return <p className="muted small">{t("Indiquez un métier ou une entreprise pour chercher aussi sur les sites carrières.")}</p>;
        }}
      />
    </div>
  );
}

/** The same search without an account: reading is free, applying asks for one. */
export function VisitorOffersPage() {
  return (
    <VisitorFrame>
      <div className="page">
        <h1 data-voice="title">{t("Offres d'emploi")}</h1>
        <p className="muted">{t("Cherchez librement. Un compte gratuit sert seulement à postuler, et vous ramène à l'offre choisie.")}</p>
        <OfferSearch
          endpoint="/public-offers"
          texts={["title", "place"]}
          detailed
          advice={t("Essayez un mot plus court, une autre ville ou un autre contrat.")}
          note={(_, search) =>
            search.get("title") ? null : <p className="muted small">{t("Écrivez un métier pour voir aussi les offres des sites carrières.")}</p>
          }
        />
      </div>
    </VisitorFrame>
  );
}
