export function formatDate(value: string | null | undefined, withTime = true): string {
  if (!value) return "";
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return value;
  return date.toLocaleString("fr-FR", withTime ? { dateStyle: "medium", timeStyle: "short" } : { dateStyle: "medium" });
}

export function scoreTone(score: number): "high" | "mid" | "low" {
  if (score >= 75) return "high";
  if (score >= 50) return "mid";
  return "low";
}

const KEY_LABELS: Record<string, string> = {
  presentes: "Présentes",
  partielles: "Partielles",
  manquantes: "Manquantes",
  alignement_niveau: "Niveau",
  ecarts: "Écarts",
  points_forts: "Points forts",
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
      .map(([key, v]) => `${KEY_LABELS[key] ?? key} : ${Array.isArray(v) ? v.join(", ") : String(v)}`);
  }
  return [String(value)];
}
