import { useNavigate, useLocation, Link } from "react-router-dom";
import { keepInvitation, useInvitation } from "../api/referrals";
import { useAuth } from "../auth/AuthContext";
import { AuthLayout } from "../components/AuthLayout";
import { Icon, type IconName } from "../components/Icon";
import { Alert, Button, Loading } from "../components/ui";
import { msg, t } from "../i18n";

const REASONS: Array<{ icon: IconName; text: string }> = [
  { icon: "scan", text: msg("Votre CV est lu et comparé aux offres : vous voyez d'abord celles qui vous vont.") },
  { icon: "chat", text: msg("Vous vous entraînez à l'entretien, avec des conseils après chaque réponse.") },
  { icon: "check", text: msg("C'est gratuit pour chercher, et vos données restent à vous.") },
];

/** Opened from the link of a friend. */
export function InvitationPage() {
  const code = useLocation().hash.slice(1);
  const navigate = useNavigate();
  const { user } = useAuth();
  const { data, isLoading, error } = useInvitation(code);
  if (isLoading) return <Loading />;

  function signUp(say: boolean) {
    keepInvitation(say ? code : "");
    navigate("/inscription");
  }

  return (
    <AuthLayout title={data ? t("{name} vous invite sur DowsonBost", { name: data.name }) : t("Créer un compte")}>
      <Alert kind="info">{error instanceof Error ? error.message : ""}</Alert>
      <ul className="invite-reasons">
        {REASONS.map(({ icon, text }, index) => (
          <li key={icon} style={{ animationDelay: `${index * 120}ms` }}>
            <Icon name={icon} size={22} />
            <span>{t(text)}</span>
          </li>
        ))}
      </ul>
      {user ? (
        <Alert kind="info">{t("Vous êtes déjà connecté. Déconnectez-vous pour créer un autre compte avec ce lien.")}</Alert>
      ) : (
        <div className="stack">
          <Button type="button" onClick={() => signUp(Boolean(data))}>
            {t("Créer mon compte")}
          </Button>
          {data ? (
            <p className="muted small">
              {t("{name} verra seulement votre prénom et la date de votre inscription. Rien de votre recherche.", { name: data.name })}{" "}
              <button type="button" className="link-button" onClick={() => signUp(false)}>
                {t("M'inscrire sans le lui dire")}
              </button>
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
