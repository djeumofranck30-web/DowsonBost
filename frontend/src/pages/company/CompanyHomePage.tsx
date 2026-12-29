import { Link } from "react-router-dom";
import { companyPath, isOwner, offerStatus, useCompanyHome, type CompanyHome, type CompanyOffer } from "../../api/company";
import { useAuth } from "../../auth/AuthContext";
import { CompanyWeek } from "../../components/CompanyWeek";
import { Empty } from "../../components/Empty";
import { FirstSteps, type FirstStep } from "../../components/FirstSteps";
import { Hero } from "../../components/Hero";
import { placeLine } from "../../components/Match";
import { imageUrl } from "../../components/OfferImage";
import { RecommendInvite } from "../../components/Recommend";
import { SiteReviewPrompt } from "../../components/SiteReview";
import { Stats } from "../../components/Stats";
import { Alert, Card, Loading } from "../../components/ui";
import { t } from "../../i18n";
import { formatDate } from "../../lib/format";

function OfferRow({ offer }: { offer: CompanyOffer }) {
  return (
    <div className="app-row">
      {offer.image ? <img className="offer-thumb" src={imageUrl(offer.image)} alt="" loading="lazy" /> : null}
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
        {(offer.openings ?? 1) > 1 ? <span>{t("Recrutés : {hired} sur {total}", { hired: offer.hired ?? 0, total: offer.openings! })}</span> : null}
        {offer.from_schools ? <span className="muted">{t("dont venues d'écoles : {count}", { count: offer.from_schools })}</span> : null}
        {offer.new_applications ? <span className="muted">{t("dont {count} à lire", { count: offer.new_applications })}</span> : null}
        {offer.published_at ? <span className="muted">{t("Vues : {count}", { count: offer.views ?? 0 })}</span> : null}
        {offer.schools ? <span className="muted">{t("Partages d'écoles : {count}", { count: offer.schools })}</span> : null}
      </div>
    </div>
  );
}

/** What the administrator wrote to a refused or suspended company or school. */
export function RefusalReason({ text }: { text: string }) {
  if (!text) return null;
  return (
    <p style={{ whiteSpace: "pre-line", overflowWrap: "anywhere" }}>
      <strong>{t("Raison indiquée par l'administrateur :")}</strong> {text}
    </p>
  );
}

/** Tells a company what it can do while the administrator has not said yes. */
export function StatusNotice({ status, owner = true, reason = "" }: { status: string | undefined; owner?: boolean; reason?: string }) {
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
        {owner ? (
          <>
            <Link to="/profil?onglet=infos">{t("Corriger")}</Link> ·{" "}
          </>
        ) : null}
        <Link to="/support">{t("Écrire à l'administrateur")}</Link>
        <RefusalReason text={reason} />
      </Alert>
    );
  }
  return null;
}

/** Only the owner writes the public page. */
function companySteps({ company, offers }: CompanyHome, owner: boolean): FirstStep[] {
  const page: FirstStep = {
    icon: "building",
    title: t("Présentez votre entreprise"),
    why: t("Ajoutez votre logo et quelques phrases : les candidats veulent savoir chez qui ils postulent."),
    done: Boolean(company.logo && company.description),
    link: { to: "/profil", label: t("Compléter ma page") },
  };
  const offer: FirstStep = {
    icon: "briefcase",
    title: t("Publiez votre première offre"),
    why: t("Quelques minutes suffisent. Nous vous montrons ensuite les candidats qui correspondent."),
    done: offers.some((item) => item.published_at),
    link: { to: "/offres/nouvelle", label: t("Déposer une offre") },
  };
  const news: FirstStep = {
    icon: "chat",
    title: t("Écrivez une première actualité"),
    why: t("Un projet, une équipe, un événement : les candidats qui suivent votre page la voient sur leur accueil."),
    done: company.posts.length > 0,
    link: { to: "/profil", label: t("Écrire") },
  };
  return owner ? [page, offer, news] : [offer];
}

export function CompanyHomePage() {
  const { data, isLoading, error } = useCompanyHome();
  const { user } = useAuth();
  if (isLoading) return <Loading />;
  if (error || !data) return <Alert>{error instanceof Error ? error.message : t("Chargement impossible.")}</Alert>;
  const total = (count: (offer: CompanyOffer) => number | undefined) => data.offers.reduce((sum, offer) => sum + (count(offer) ?? 0), 0);
  return (
    <div className="page">
      <Hero title={data.company.name}>
        <div className="row">
          {user?.company_role === "read" ? null : (
            <Link className="btn btn-primary" to="/offres/nouvelle">
              {t("Déposer une offre")}
            </Link>
          )}
          {["offers", "read"].includes(user?.company_role ?? "") ? null : (
            <Link className="btn btn-secondary" to="/offres/importer">
              {t("Importer plusieurs offres")}
            </Link>
          )}
          {isOwner(user) ? null : ( // the owner finds it in "Mon entreprise", where it is written
            <Link className="btn btn-secondary" to={companyPath({ id: data.company.user_id, name: data.company.name })}>
              {t("Voir ma page publique")}
            </Link>
          )}
        </div>
      </Hero>
      <StatusNotice status={data.company.status} owner={isOwner(user)} reason={data.company.refusal_reason} />
      {data.company.status === "refused" || user?.company_role === "read" ? null : (
        <FirstSteps account={user?.id ?? 0} steps={companySteps(data, isOwner(user))} />
      )}
      {data.company.status === "approved" && user?.two_factor === false ? (
        <Alert kind="info">
          {t("Protégez les CV que vous recevez : ajoutez un code sur votre téléphone à chaque connexion.")}{" "}
          <Link to="/profil?onglet=compte">{t("Activer la double authentification")}</Link>
        </Alert>
      ) : null}
      {data.offers.length > 0 ? (
        <Stats
          items={[
            { icon: "briefcase", value: data.offers.filter((o) => o.status === "published" && !o.expired).length, label: t("offres en ligne") },
            { icon: "user", value: total((o) => o.applications), label: t("candidatures reçues") },
            { icon: "bell", value: total((o) => o.new_applications), label: t("à lire") },
            { icon: "chat", value: data.unread, label: t("messages non lus") },
          ]}
        />
      ) : null}
      {data.company.status === "approved" && data.offers.some((offer) => offer.published_at) ? <CompanyWeek /> : null}
      <Card title={t("Mes offres")} voice="offers">
        {data.offers.length === 0 ? (
          <Empty picture="offers" title={t("Aucune offre pour le moment.")}>
            <p className="muted">{t("Déposez la première : les candidats qui correspondent la verront dans leurs offres.")}</p>
          </Empty>
        ) : (
          <div className="app-list">
            {data.offers.map((offer) => (
              <OfferRow key={offer.id} offer={offer} />
            ))}
          </div>
        )}
      </Card>
      <SiteReviewPrompt />
      {data.company.status === "approved" ? <RecommendInvite /> : null}
    </div>
  );
}
