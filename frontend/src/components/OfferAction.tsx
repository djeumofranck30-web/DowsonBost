import { Link } from "react-router-dom";
import { offerPath, useMatchingOffers, type PublicOffer } from "../api/company";
import { useAuth } from "../auth/AuthContext";
import { t } from "../i18n";
import { returnLater } from "../lib/returnTo";
import { CvForOffer } from "./BackToOffer";
import { SaveOffer } from "./SaveOffer";

/** What the reader can do with an offer: it depends on who they are. */
export function OfferAction({ offer, owner }: { offer: PublicOffer; owner: boolean }) {
  const { user } = useAuth();
  const candidate = user?.account_type === "candidate";
  const matching = useMatchingOffers(candidate);
  if (!user) {
    return (
      <Link className="btn btn-primary btn-small" to="/inscription" onClick={() => returnLater(offerPath(offer))}>
        {t("Créer un compte pour postuler")}
      </Link>
    );
  }
  if (owner) return <Link to={`/offres/${offer.id}`}>{t("Gérer cette offre")}</Link>;
  if (!candidate || !matching.data) return null;
  if (matching.data.applications.some(({ offer_id }) => offer_id === offer.id)) return <span className="tag tag-flat">{t("Candidature envoyée")}</span>;
  if (matching.data.profile_ready === false && !matching.data.offers.some(({ id }) => id === offer.id)) {
    return (
      <span>
        <SaveOffer offer={offer} /> <span className="muted">{t("Complétez votre profil pour savoir si vous pouvez postuler.")}</span> <CvForOffer path={`/offres/${offer.id}`} title={offer.title} />
      </span>
    );
  }
  return (
    <>
      <Link className="btn btn-primary btn-small" to={`/offres/${offer.id}`}>
        {t("Postuler")}
      </Link>
      <SaveOffer offer={offer} />
    </>
  );
}
