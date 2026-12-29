import { t } from "../i18n";
import { Icon } from "./Icon";

/** For the candidates, when an offer hires several people. */
export function OpeningsTag({ count = 1 }: { count?: number }) {
  if (count < 2) return null;
  return (
    <span className="tag tag-flat">
      <Icon name="user" size={16} />
      {t("Postes à pourvoir : {count}", { count })}
    </span>
  );
}

/** For the company: how far it is, when it hires several people with one offer. */
export function HiringProgress({ hired, total }: { hired: number; total: number }) {
  if (total < 2) return null;
  return (
    <section aria-label={t("Avancement du recrutement")}>
      <p className="row">
        <Icon name="check" />
        <strong>{t("Recrutés : {hired} sur {total}", { hired, total })}</strong>
        <span className="muted">{hired < total ? t("Postes encore libres : {count}", { count: total - hired }) : t("Tous les postes sont pourvus.")}</span>
      </p>
      <div className="rank-track" aria-hidden="true">
        <div className="rank-bar" style={{ width: `${Math.min(100, (hired / total) * 100)}%` }} />
      </div>
    </section>
  );
}
