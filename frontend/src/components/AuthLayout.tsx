import type { ReactNode } from "react";
import { LanguageSelect } from "./LanguageSelect";

export function AuthLayout({ title, subtitle, children }: { title: string; subtitle?: string; children: ReactNode }) {
  return (
    <div className="auth-page">
      <div className="auth-card">
        <div className="auth-head">
          <div className="brand brand-lg">DowsonBost</div>
          <LanguageSelect />
        </div>
        <h1>{title}</h1>
        {subtitle ? <p className="muted">{subtitle}</p> : null}
        {children}
      </div>
    </div>
  );
}
