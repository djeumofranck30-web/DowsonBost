import type { ReactNode } from "react";
import { Link, useLocation } from "react-router-dom";
import { t } from "../i18n";
import { returnLater } from "../lib/returnTo";
import { LanguageSelect } from "./LanguageSelect";
import { Logo } from "./Logo";
import { MotionButton } from "./MotionButton";
import { ThemeButton } from "./ThemeButton";

/** Around a public page, for a visitor who is not signed in. */
export function VisitorFrame({ children }: { children: ReactNode }) {
  const { pathname, search } = useLocation();
  return (
    <div className="visitor">
      <header className="welcome-wrap welcome-bar">
        <Link className="brand-link" to="/">
          <Logo />
        </Link>
        <LanguageSelect />
        <ThemeButton />
        <Link className="btn btn-secondary" to="/connexion" onClick={() => returnLater(pathname + search)}>
          {t("Se connecter")}
        </Link>
      </header>
      <main className="welcome-wrap" id="main" tabIndex={-1}>
        {children}
      </main>
      <footer className="welcome-wrap welcome-foot">
        <Logo />
        <ThemeButton />
        <Link to="/confidentialite">{t("Vos données")}</Link>
        <Link to="/conditions">{t("Conditions d'utilisation")}</Link>
        <Link to="/regles">{t("Règles de publication")}</Link>
        <Link to="/mentions-legales">{t("Mentions légales")}</Link>
        <MotionButton />
      </footer>
    </div>
  );
}
