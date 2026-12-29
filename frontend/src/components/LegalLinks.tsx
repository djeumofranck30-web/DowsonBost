import { Link } from "react-router-dom";
import { t } from "../i18n";

/** Pages that must stay within reach everywhere, signed in or not. */
export function LegalLinks() {
  return (
    <div className="legal-links" role="group" aria-label={t("Informations légales")}>
      <Link to="/mentions-legales">{t("Mentions légales")}</Link>
      <Link to="/confidentialite">{t("Vos données")}</Link>
      <Link to="/conditions">{t("Conditions d'utilisation")}</Link>
      <Link to="/regles">{t("Règles de publication")}</Link>
    </div>
  );
}
