import { getLanguage, msg, t } from "../i18n";
import { formatDate } from "../lib/format";
import type { User } from "./types";
import { searchReady } from "./profile";

/** Dates are "2021-03", or "2021" when the month is unknown. */
export interface Period {
  start: string;
  end: string;
  current: boolean;
}
export interface Experience extends Period {
  title: string;
  company: string;
  city: string;
  description: string;
}
export interface Education extends Period {
  degree: string;
  school: string;
  level: string;
  description: string;
}
export interface Levelled {
  name: string;
  level: string;
}
export interface Certification {
  name: string;
  issuer: string;
  year: string;
}
export interface Project {
  name: string;
  description: string;
  url: string;
}
export interface Volunteering {
  role: string;
  organisation: string;
  description: string;
}

export const HIDEABLE = ["summary", "experiences", "education", "certifications", "projects", "volunteering", "interests"] as const;
export type Hideable = (typeof HIDEABLE)[number];

/** Detailed profile of a candidate, same names as `services/candidate_profile.py`. Everything is optional. */
export interface Background {
  headline: string;
  summary: string;
  experiences: Experience[];
  education: Education[];
  skills: Levelled[];
  languages: Levelled[];
  certifications: Certification[];
  driving_licences: string[];
  projects: Project[];
  volunteering: Volunteering[];
  interests: string;
  /** Not given to a company before an application. */
  links?: { linkedin: string; github: string; portfolio: string };
  /** "" unknown, "now", or the first possible day. */
  available_from: string;
  relocate: boolean;
  /** Only known by the candidate. */
  hidden?: Hideable[];
  show_employers?: boolean;
}

export const NO_LINKS = { linkedin: "", github: "", portfolio: "" };

export const EMPTY_BACKGROUND: Background = {
  headline: "",
  summary: "",
  experiences: [],
  education: [],
  skills: [],
  languages: [],
  certifications: [],
  driving_licences: [],
  projects: [],
  volunteering: [],
  interests: "",
  links: NO_LINKS,
  available_from: "",
  relocate: false,
  hidden: [],
  show_employers: false,
};

export const SKILL_LEVELS: Record<string, string> = {
  beginner: msg("Débutant"),
  intermediate: msg("Intermédiaire"),
  advanced: msg("Avancé"),
  expert: msg("Expert"),
};
export const LANGUAGE_LEVELS = ["A1", "A2", "B1", "B2", "C1", "C2", "native"];
export const DRIVING_LICENCES = ["AM", "A1", "A2", "A", "B", "BE", "C1", "C", "CE", "D1", "D", "DE"];

export const languageLevel = (level: string) => (level === "native" ? t("Langue maternelle") : level);

/** What the server read in a CV. */
export interface CvReading {
  background: Background;
  target_job_title: string;
  experience_level: string;
}

/** Fills in the empty parts only: what the candidate wrote is never replaced. */
export function fillEmptyParts(mine: Background, found: Background): Background {
  const filled = { ...mine } as Record<string, unknown>;
  for (const [key, value] of Object.entries(found)) {
    const own = filled[key];
    if (own === "" || (Array.isArray(own) && own.length === 0 && key !== "hidden")) filled[key] = value;
  }
  const links = { ...(mine.links ?? NO_LINKS) };
  for (const name of Object.keys(links) as Array<keyof typeof links>) links[name] ||= found.links?.[name] ?? "";
  return { ...(filled as unknown as Background), links };
}

function monthText(value: string): string {
  const [year, month] = value.split("-");
  if (!month) return year;
  return new Date(Number(year), Number(month) - 1).toLocaleDateString(getLanguage(), { month: "short", year: "numeric" });
}

export function periodText({ start, end, current }: Period): string {
  const last = current ? t("aujourd'hui") : end ? monthText(end) : "";
  return [start ? monthText(start) : "", last].filter(Boolean).join(" – ");
}

export function availabilityText(value: string): string {
  if (!value) return "";
  if (value === "now" || value <= new Date().toISOString().slice(0, 10)) return t("Disponible immédiatement");
  return t("Disponible à partir du {date}", { date: formatDate(value, false) });
}

export interface ProfileStep {
  /** Card of the profile page to open. */
  card: string;
  weight: number;
  done: boolean;
  advice: string;
}

/** Share of the profile that is filled in, and what would help most next. Only the candidate sees it. */
export function profileProgress(user: User, background: Background): { percent: number; next?: ProfileStep } {
  const { experiences, education, certifications, driving_licences, projects, volunteering } = background;
  const steps: ProfileStep[] = [
    { card: user.target_job_title?.trim() ? "area" : "search", weight: 20, done: searchReady(user), advice: t("Indiquez le métier et les lieux que vous cherchez : c'est ce qui sert à trouver vos offres.") },
    // A first job may come later: a project or volunteering counts as much.
    { card: "experiences", weight: 20, done: experiences.length + projects.length + volunteering.length > 0, advice: t("Ajoutez une expérience, un stage, un projet ou du bénévolat.") },
    { card: "skills", weight: 20, done: background.skills.length >= 3, advice: t("Ajoutez au moins trois compétences : les entreprises cherchent d'abord avec elles.") },
    { card: "education", weight: 15, done: education.length + certifications.length + driving_licences.length > 0, advice: t("Ajoutez un diplôme, une certification ou un permis.") },
    { card: "skills", weight: 10, done: background.languages.length > 0, advice: t("Ajoutez les langues que vous parlez, avec leur niveau.") },
    { card: "presentation", weight: 10, done: Boolean(background.headline || background.summary), advice: t("Présentez-vous en une phrase.") },
    { card: "availability", weight: 5, done: Boolean(background.available_from), advice: t("Dites quand vous êtes disponible.") },
  ];
  return {
    percent: steps.reduce((total, step) => total + (step.done ? step.weight : 0), 0),
    next: steps.find((step) => !step.done),
  };
}

export const IMPORTABLE = ["headline", "summary", "experiences", "education", "skills", "languages", "certifications", "projects", "volunteering"] as const;
export type Importable = (typeof IMPORTABLE)[number];

const plain = (...texts: string[]) => texts.map((text) => text.normalize("NFD").replace(/\p{M}/gu, "").toLowerCase().trim()).join("|");

/** What makes two lines of a profile the same one. */
function lineKey(item: object): string {
  const line = item as Record<string, string>;
  if ("title" in item) return plain(line.title, line.company);
  if ("degree" in item) return plain(line.degree, line.school);
  if ("role" in item) return plain(line.role, line.organisation);
  return plain(line.name);
}

/** What was found elsewhere and that the profile does not hold: empty parts, and lines it does not have. */
export function newParts(mine: Background, found: Background): Background {
  const fresh = { ...found } as Record<string, unknown>;
  for (const part of IMPORTABLE) {
    const own = mine[part];
    const other = found[part];
    if (typeof own === "string") fresh[part] = own ? "" : other;
    else {
      const known = new Set((own as object[]).map(lineKey));
      fresh[part] = (other as object[]).filter((item) => !known.has(lineKey(item)));
    }
  }
  return fresh as unknown as Background;
}

/** Adds the chosen parts after those of the profile. */
export function addParts(mine: Background, fresh: Background, chosen: readonly Importable[]): Background {
  const filled = { ...mine } as Record<string, unknown>;
  for (const part of chosen) filled[part] = typeof mine[part] === "string" ? fresh[part] : [...(mine[part] as object[]), ...(fresh[part] as object[])];
  const links = { ...(mine.links ?? NO_LINKS) };
  for (const name of Object.keys(links) as Array<keyof typeof links>) links[name] ||= fresh.links?.[name] ?? "";
  return { ...(filled as unknown as Background), links };
}
