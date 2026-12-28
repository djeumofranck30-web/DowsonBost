import type { HelpReason } from "../api/school";
import { msg, t } from "../i18n";
import { Icon } from "./Icon";

/** Why the school is told, and what helps most. Same codes as services/school_alerts.py. */
const HELP: Record<HelpReason, { title: string; advice: string }> = {
  no_cv: { title: msg("Pas encore de CV"), advice: msg("Proposez un rendez-vous pour préparer le CV ensemble.") },
  no_application: { title: msg("Aucune candidature"), advice: msg("Choisissez ensemble trois offres pour se lancer.") },
  no_interview: { title: msg("Beaucoup de candidatures, aucun entretien"), advice: msg("Relisez ensemble le CV et les lettres.") },
  quiet: { title: msg("Plus de candidature depuis un mois"), advice: msg("Un simple message peut relancer la recherche.") },
  long: { title: msg("La recherche dure"), advice: msg("Faites le point ensemble : métier, ville, type de contrat.") },
  unseen: { title: msg("Pas vu sur le site depuis trois semaines"), advice: msg("Prenez des nouvelles par téléphone ou en classe.") },
};

/** For the adviser: how long it has lasted, why, and what to do first. */
export function HelpNote({ days, reasons, onDone, busy }: { days: number; reasons: HelpReason[]; onDone: () => void; busy: boolean }) {
  return (
    <div className="help-note">
      <Icon name="bell" />
      <div>
        <strong>{t("Cherche depuis {count} semaines", { count: Math.floor(days / 7) })}</strong>
        <ul>
          {reasons.map((reason) => (
            <li key={reason}>
              {t(HELP[reason].title)}. <span className="muted">{t(HELP[reason].advice)}</span>
            </li>
          ))}
        </ul>
      </div>
      <button type="button" className="btn btn-secondary btn-small" aria-disabled={busy || undefined} onClick={busy ? undefined : onDone}>
        {t("C'est fait")}
      </button>
    </div>
  );
}
