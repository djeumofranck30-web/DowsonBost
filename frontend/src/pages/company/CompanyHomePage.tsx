import { Link } from "react-router-dom";
import { offerStatus, useCompanyHome, type CompanyOffer } from "../../api/company";
import { useAuth } from "../../auth/AuthContext";
import { placeLine } from "../../components/Match";
import { Alert, Card } from "../../components/ui";
import { t } from "../../i18n";
import { formatDate } from "../../lib/format";

function OfferRow({ offer }: { offer: CompanyOffer }) {
  return (
    <div className="app-row">
      <div className="app-main">
        <h3>
          <Link to={`/offres/${offer.id}`}>{offer.title}</Link>
          <span className={`tag ${offer.status === "published" && !offer.expired ? "" : "tag-warn"}`}>{t(offerStatus(offer))}</span>
        </h3>
        <p className="muted small">
          {placeLine(offer)}
          {offer.published_at ? ` · ${t("publiée le {date}", { date: formatDate(offer.published_at, false) })}` : ""}
        </p>
      </div>
      <div className="app-side">
        <span>{t("Candidatures : {count}", { count: offer.applications ?? 0 })}</span>
        {offer.new_applications ? <span className="muted">{t("dont {count} à lire", { count: offer.new_applications })}</span> : null}
      </div>
    </div>
  );
}

/** Tells a company what it can do while the administrator has not said yes. */
export function StatusNotice({ status }: { status: string | undefined }) {
  if (status === "pending") {
    return (
      <Alert kind="info">
        {t("Votre compte attend la validation de l'administrateur. Vous pouvez déjà préparer vos offres : elles seront visibles dès la validation.")}{" "}
        <Link to="/support">{t("Écrire à l'administrateur")}</Link>
      </Alert>
    );
  }
  if (status === "refused") {
    return (
      <Alert>
        {t("Votre compte n'a pas été validé. Corrigez les informations de l'entreprise pour une nouvelle vérification.")}{" "}
        <Link to="/profil">{t("Corriger")}</Link> · <Link to="/support">{t("Écrire à l'administrateur")}</Link>
      </Alert>
    );
  }
  return null;
}

export function CompanyHomePage() {
  const { data, isLoading, error } = useCompanyHome();
  const { user } = useAuth();
  if (isLoading) return <p className="muted">{t("Chargement…")}</p>;
  if (error || !data) return <Alert>{error instanceof Error ? error.message : t("Chargement impossible.")}</Alert>;
  return (
    <div className="page">
      <h1>{data.company.name}</h1>
      <StatusNotice status={data.company.status} />
      {data.company.status === "approved" && user?.two_factor === false ? (
        <Alert kind="info">
          {t("Protégez les CV que vous recevez : ajoutez un code sur votre téléphone à chaque connexion.")}{" "}
          <Link to="/profil">{t("Activer la double authentification")}</Link>
        </Alert>
      ) : null}
      <Card
        title={t("Mes offres")}
        actions={
          <Link className="btn btn-primary" to="/offres/nouvelle">
            {t("Déposer une offre")}
          </Link>
        }
      >
        {data.offers.length === 0 ? (
          <p className="muted">{t("Aucune offre pour le moment. Déposez la première : seuls les candidats qui correspondent la verront.")}</p>
        ) : (
          <div className="app-list">
            {data.offers.map((offer) => (
              <OfferRow key={offer.id} offer={offer} />
            ))}
          </div>
        )}
      </Card>
    </div>
  );
}
