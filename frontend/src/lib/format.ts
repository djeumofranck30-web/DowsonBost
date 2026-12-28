import { getLanguage, msg, t } from "../i18n";

export function formatDate(value: string | null | undefined, withTime = true): string {
  if (!value) return "";
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return value;
  return date.toLocaleString(getLanguage() === "en" ? "en-GB" : getLanguage(), withTime ? { dateStyle: "medium", timeStyle: "short" } : { dateStyle: "medium" });
}

/** "2026-12" gives "décembre 2026". */
export function formatMonth(month: string): string {
  const [year, number] = month.split("-").map(Number);
  return new Date(year, number - 1, 1).toLocaleDateString(getLanguage() === "en" ? "en-GB" : getLanguage(), { month: "long", year: "numeric" });
}

/** "mardi 5 janvier 2027 à 10:00", in the time zone of the device. */
export function formatMoment(value: string): string {
  return new Date(value).toLocaleString(getLanguage() === "en" ? "en-GB" : getLanguage(), { dateStyle: "full", timeStyle: "short" });
}

export function scoreTone(score: number): "high" | "mid" | "low" {
  if (score >= 75) return "high";
  if (score >= 50) return "mid";
  return "low";
}

const KEY_LABELS: Record<string, string> = {
  presentes: msg("Présentes"),
  partielles: msg("Partielles"),
  manquantes: msg("Manquantes"),
  alignement_niveau: msg("Niveau"),
  ecarts: msg("Écarts"),
  points_forts: msg("Points forts"),
  cv_techniques: msg("Compétences techniques de votre CV"),
  cv_transversales: msg("Compétences transversales de votre CV"),
  cv_outils: msg("Outils de votre CV"),
  cv_certifications: msg("Certifications de votre CV"),
  cv_langages: msg("Langages de votre CV"),
  offre_obligatoires: msg("Exigées par l'offre"),
  offre_souhaitees: msg("Souhaitées par l'offre"),
  offre_technos: msg("Outils cités par l'offre"),
  niveau_offre: msg("Niveau demandé"),
  niveau_cv: msg("Votre niveau"),
  experiences_pertinentes: msg("Expériences en rapport"),
};

/** Codes that the AI returns without accents. */
const LEVELS: Record<string, string> = {
  debutant: msg("débutant"),
  junior: msg("junior"),
  confirme: msg("confirmé"),
  senior: msg("senior"),
};

function asText(value: unknown): string {
  if (Array.isArray(value)) return value.map(asText).filter(Boolean).join(", ");
  if (value && typeof value === "object") return Object.values(value).filter(Boolean).join(" — ");
  return typeof value === "string" && LEVELS[value] ? t(LEVELS[value]) : String(value);
}

/** LLM fields may be a string, a list of strings or a list of objects. */
export function asTextList(value: unknown): string[] {
  if (value == null || value === "") return [];
  if (typeof value === "string") return [value];
  if (Array.isArray(value)) return value.map(asText).filter(Boolean);
  if (typeof value === "object") {
    return Object.entries(value as Record<string, unknown>)
      .filter(([, v]) => v != null && v !== "" && !(Array.isArray(v) && v.length === 0))
      .map(([key, v]) => t("{label} : {value}", { label: t(KEY_LABELS[key] ?? key), value: asText(v) }));
  }
  return [String(value)];
}

/** Pays in another currency are brought to euros by the server. */
export const euros = (value: number) =>
  value.toLocaleString(getLanguage() === "en" ? "en-GB" : getLanguage(), { style: "currency", currency: "EUR", maximumFractionDigits: 0 });
