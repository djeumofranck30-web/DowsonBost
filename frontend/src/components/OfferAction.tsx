import { Link } from "react-router-dom";
import { offerPath, useMatchingOffers, type PublicOffer } from "../api/company";
import { useAuth } from "../auth/AuthContext";
import { t } from "../i18n";
import { returnLater } from "../lib/returnTo";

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
  const mine = matching.data.offers.find(({ id }) => id === offer.id);
  if (!mine && matching.data.profile_ready === false) {
    return (
      <span>
        <span className="muted">{t("Complétez votre profil pour savoir si vous pouvez postuler.")}</span> <Link to="/analyse">{t("Analyser mon CV")}</Link>
      </span>
    );
  }
  if (!mine) return <span className="muted">{t("Votre profil ne correspond pas aux critères de cette offre.")}</span>;
  if (mine.application_status) return <span className="tag tag-flat">{t("Candidature envoyée")}</span>;
  return (
    <Link className="btn btn-primary btn-small" to={`/offres/${offer.id}`}>
      {t("Postuler")}
    </Link>
  );
}
