import { DIPLOMAS, LANGUAGE_NAMES, WORK_MODES, type Criteria, type OfferMatch } from "../api/company";
import { msg, t } from "../i18n";
import { scoreTone } from "../lib/format";

export function ScoreBadge({ score }: { score: number }) {
  return <span className={`score score-${scoreTone(score)}`}>{score}</span>;
}

const CRITERIA: Record<string, string> = {
  experience: msg("Expérience"),
  diploma: msg("Diplôme"),
  location: msg("Localisation"),
  contract: msg("Contrat"),
  work_mode: msg("Télétravail"),
  salary: msg("Salaire"),
};

const names = (codes: string[]) => codes.filter((code) => CRITERIA[code]).map((code) => t(CRITERIA[code]));

/** Which ATS filters are met, missing or cannot be read in the CV. */
export function MatchSummary({ match }: { match: OfferMatch }) {
  const lines: Array<[string, string[]]> = [
    [t("Compétences présentes"), [...match.found, ...match.preferred_found]],
    [t("Compétences manquantes"), match.missing],
    [t("Atouts absents"), match.preferred_missing],
    [t("Critères non remplis"), names(match.failed)],
    [t("À vérifier"), [...names(match.unknown), ...match.missing_languages.map((name) => t(LANGUAGE_NAMES[name] ?? name))]],
  ];
  return (
    <dl className="facts small">
      {lines
        .filter(([, items]) => items.length > 0)
        .map(([label, items]) => (
          <div key={label}>
            <dt>{label}</dt>
            <dd>{items.join(", ")}</dd>
          </div>
        ))}
    </dl>
  );
}

/** "Paris · CDI · Hybride" */
export function placeLine(offer: Criteria & { salary_min?: number; salary_max?: number }): string {
  const { salary_min: low = 0, salary_max: high = 0 } = offer;
  const salary = low && high && low !== high ? `${low.toLocaleString()} – ${high.toLocaleString()} €` : low || high ? `${(low || high).toLocaleString()} €` : "";
  return [
    offer.city || offer.region,
    offer.country ? t(offer.country) : "",
    offer.contract_type ? t(offer.contract_type) : "",
    offer.work_mode ? t(WORK_MODES[offer.work_mode] ?? offer.work_mode) : "",
    salary,
  ]
    .filter(Boolean)
    .join(" · ");
}

/** What the company asks for. */
export function Requirements({ offer }: { offer: Criteria }) {
  const lines: Array<[string, string]> = [
    [t("Compétences obligatoires"), offer.required_skills.join(", ")],
    [t("Atouts"), offer.preferred_skills.join(", ")],
    [t("Expérience"), offer.min_experience_years ? t("{count} an(s) minimum", { count: offer.min_experience_years }) : ""],
    [t("Diplôme"), offer.min_diploma === "none" ? "" : t(DIPLOMAS[offer.min_diploma] ?? "")],
    [t("Langues"), offer.languages.map((name) => t(LANGUAGE_NAMES[name] ?? name)).join(", ")],
  ];
  return (
    <dl className="facts small">
      {lines
        .filter(([, value]) => value)
        .map(([label, value]) => (
          <div key={label}>
            <dt>{label}</dt>
            <dd>{value}</dd>
          </div>
        ))}
    </dl>
  );
}
