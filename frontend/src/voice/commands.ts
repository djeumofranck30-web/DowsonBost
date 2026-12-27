import { msg, type Language } from "../i18n";
import type { Side } from "./guides";
import phrases from "./phrases.json";

/** What can be asked for by voice. Nothing here sends, publishes, deletes or saves anything: those stay on the screen. */
export type Action = "read" | "back" | "down" | "up" | "top" | "dark" | "light" | "help" | "close";

export type Command = { kind: "page"; to: string; label: string } | { kind: "action"; action: Action } | { kind: "refused" } | { kind: "unknown" };

type Page = [to: string, label: string];
type Intent = keyof (typeof phrases)["fr"];

const PAGES: Record<Side, Partial<Record<Intent, Page>>> = {
  visitor: {
    home: ["/", msg("Accueil")],
    login: ["/connexion", msg("Connexion")],
    register: ["/inscription", msg("Créer un compte")],
    registerCompany: ["/inscription-entreprise", msg("Créer un compte entreprise")],
    password: ["/mot-de-passe-oublie", msg("Mot de passe oublié")],
    privacy: ["/confidentialite", msg("Vos données personnelles")],
  },
  candidate: {
    home: ["/", msg("Accueil")],
    analysis: ["/analyse", msg("Analyse de CV")],
    offers: ["/offres", msg("Offres des entreprises")],
    apprenticeships: ["/alternance", msg("Alternance")],
    applications: ["/candidatures", msg("Candidatures")],
    alerts: ["/alertes", msg("Alertes")],
    messages: ["/messages", msg("Messages")],
    support: ["/support", msg("Support")],
    profile: ["/profil", msg("Profil")],
    privacy: ["/confidentialite", msg("Vos données personnelles")],
  },
  company: {
    home: ["/", msg("Mes offres")],
    offers: ["/", msg("Mes offres")],
    applications: ["/", msg("Mes offres")], // the applications are inside each offer
    newOffer: ["/offres/nouvelle", msg("Déposer une offre")],
    statistics: ["/statistiques", msg("Statistiques")],
    candidates: ["/candidats", msg("Rechercher des candidats")],
    messages: ["/messages", msg("Messages")],
    support: ["/support", msg("Administrateur")],
    company: ["/profil", msg("Mon entreprise")],
    privacy: ["/confidentialite", msg("Vos données personnelles")],
  },
};

const ACTIONS: Action[] = ["read", "back", "down", "up", "top", "dark", "light", "help", "close"];

/** Ready-made requests, shown as buttons: they teach what to say. Each one is also understood when it is said. */
export const EXAMPLES: Record<Side, string[]> = {
  visitor: [msg("Créer un compte"), msg("Se connecter"), msg("Lis cette page"), msg("Mode sombre")],
  candidate: [msg("Montre mes candidatures"), msg("Ouvre mes messages"), msg("Lis cette page"), msg("Mode sombre")],
  company: [msg("Montre les candidats"), msg("Ouvre mes messages"), msg("Lis cette page"), msg("Mode sombre")],
};

/** Without capitals, accents or punctuation: two ways to write the same words become equal. */
const plain = (text: string) =>
  ` ${text
    .toLowerCase()
    .replace(/ß/g, "ss")
    .normalize("NFD")
    .replace(/\p{M}/gu, "")
    .replace(/[^\p{L}\p{N}]+/gu, " ")
    .trim()} `;

/** Finds the request in what was said or typed. The longest expression found wins; a page wins over an action. */
export function understand(said: string, side: Side, language: Language): Command {
  const text = plain(said);
  const known: Record<Intent, string[]> = phrases[language];
  const found = (intent: Intent) => Math.max(0, ...known[intent].filter((phrase) => text.includes(` ${phrase} `)).map((phrase) => phrase.length));
  const best = <Name extends Intent>(names: Name[]) =>
    names.map((name) => ({ name, length: found(name) })).reduce((first, next) => (next.length > first.length ? next : first), { name: names[0], length: 0 });

  const page = best(Object.keys(PAGES[side]) as Intent[]);
  // « Publier une offre » opens an empty form, while « publie mon offre » would publish one.
  if (found("never") && !(page.length && page.name === "newOffer")) return { kind: "refused" };
  if (page.length) {
    const [to, label] = PAGES[side][page.name]!;
    return { kind: "page", to, label };
  }
  const action = best(ACTIONS);
  return action.length ? { kind: "action", action: action.name } : { kind: "unknown" };
}
