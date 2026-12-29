import type { ReactNode } from "react";
import { t } from "../i18n";
import { LanguageSelect } from "./LanguageSelect";
import { LegalLinks } from "./LegalLinks";
import { Logo } from "./Logo";
import { Scene } from "./Scene";
import { ThemeButton } from "./ThemeButton";

export function AuthLayout({ title, subtitle, children }: { title: string; subtitle?: string; children: ReactNode }) {
  return (
    <div className="auth-page">
      <aside className="auth-side">
        <p>{t("DowsonBost lit votre CV, trouve les offres qui vous correspondent et les classe pour vous.")}</p>
        <Scene />
      </aside>
      <main className="auth-main" id="main" tabIndex={-1}>
        <div className="auth-card">
          <div className="auth-head">
            <Logo />
            <LanguageSelect />
            <ThemeButton />
          </div>
          <h1 data-voice="title">{title}</h1>
          {subtitle ? <p className="muted">{subtitle}</p> : null}
          {children}
          <LegalLinks />
        </div>
      </main>
    </div>
  );
}
