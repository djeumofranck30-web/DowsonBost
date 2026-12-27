import { Link, useLocation } from "react-router-dom";
import { useRecommender } from "../api/recommendations";
import { useAuth } from "../auth/AuthContext";
import { AuthLayout } from "../components/AuthLayout";
import { Alert, Loading } from "../components/ui";
import { t } from "../i18n";

/** Opened from the link of a company or a school that recommends the site. */
export function RecommendationPage() {
  const code = useLocation().hash.slice(1);
  const { user } = useAuth();
  const { data, isLoading, error } = useRecommender(code);
  if (isLoading) return <Loading />;
  // A link that stopped working never prevents a sign-up.
  const end = data ? `#${code}` : "";
  return (
    <AuthLayout
      title={data ? t("{name} vous recommande DowsonBost", { name: data.name }) : t("Créer votre espace")}
      subtitle={t("Choisissez votre espace. L'administrateur vérifie chaque compte avant de l'ouvrir.")}
    >
      <Alert kind="info">{error instanceof Error ? error.message : ""}</Alert>
      {user ? (
        <Alert kind="info">{t("Vous êtes déjà connecté. Déconnectez-vous pour créer un autre compte avec ce lien.")}</Alert>
      ) : (
        <div className="stack">
          <section className="space-choice">
            <h2>{t("Vous recrutez")}</h2>
            <p>{t("Déposez vos offres, recherchez des candidats, écrivez-leur et proposez des entretiens.")}</p>
            <Link className="btn btn-primary" to={`/inscription-entreprise${end}`}>
              {t("Créer un espace entreprise")}
            </Link>
          </section>
          <section className="space-choice">
            <h2>{t("Vous formez des élèves")}</h2>
            <p>{t("Invitez vos élèves avec un lien et suivez combien ont trouvé une alternance.")}</p>
            <Link className="btn btn-primary" to={`/inscription-ecole${end}`}>
              {t("Créer un espace école ou CFA")}
            </Link>
          </section>
          {data ? (
            <p className="muted small">
              {t("{name} verra seulement le nom de votre organisation, la date de son inscription et si son compte est validé.", { name: data.name })}
            </p>
          ) : null}
        </div>
      )}
      <div className="auth-links">
        <Link to="/">{t("Accueil")}</Link>
        {user ? null : <Link to="/connexion">{t("J'ai déjà un compte")}</Link>}
        <Link to="/confidentialite">{t("Comment vos données sont utilisées")}</Link>
      </div>
    </AuthLayout>
  );
}
