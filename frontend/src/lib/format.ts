import { getLanguage, msg, t } from "../i18n";

export function formatDate(value: string | null | undefined, withTime = true): string {
  if (!value) return "";
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return value;
  return date.toLocaleString(getLanguage() === "en" ? "en-GB" : getLanguage(), withTime ? { dateStyle: "medium", timeStyle: "short" } : { dateStyle: "medium" });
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
};

/** LLM fields may be a string, a list of strings or a list of objects. */
export function asTextList(value: unknown): string[] {
  if (value == null || value === "") return [];
  if (typeof value === "string") return [value];
  if (Array.isArray(value)) {
    return value
      .map((item) => (typeof item === "string" ? item : item && typeof item === "object" ? Object.values(item).join(" — ") : String(item)))
      .filter(Boolean);
  }
  if (typeof value === "object") {
    return Object.entries(value as Record<string, unknown>)
      .filter(([, v]) => v != null && v !== "" && !(Array.isArray(v) && v.length === 0))
      .map(([key, v]) => t("{label} : {value}", { label: t(KEY_LABELS[key] ?? key), value: Array.isArray(v) ? v.join(", ") : String(v) }));
  }
  return [String(value)];
}
