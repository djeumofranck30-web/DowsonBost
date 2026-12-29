import { useQuery } from "@tanstack/react-query";
import { useEffect } from "react";
import { useAuth } from "../auth/AuthContext";
import { get, post } from "./client";
import type { Background } from "./background";
import type { Travel, User } from "./types";
import { msg } from "../i18n";

/** Job, place and ATS filters: an offer, or a free search for candidates. */
export interface Criteria {
  title: string;
  contract_type: string;
  work_mode: string;
  country: string;
  region: string;
  /** Department code in France, second level zone elsewhere. */
  department_code: string;
  city: string;
  required_skills: string[];
  preferred_skills: string[];
  min_experience_years: number;
  min_diploma: string;
  languages: string[];
  /** Asked for in each of these languages; empty when any level will do. */
  language_level: string;
  certifications: string[];
  min_score: number;
  strict_filters: boolean;
}

/** Free search: with the filters an offer does not have. */
export interface CandidateSearch extends Criteria {
  /** Last day by which the candidate can start. */
  available_by: string;
  /** Leaves out the profiles where one of the filters could not be read. */
  confirmed_only: boolean;
  /** Only those who said they are available. */
  available_only: boolean;
}

/** As the company wrote it, in another currency than the euro. */
export interface Pay {
  pay_min: number;
  pay_max: number;
  /** Empty: in euros per year, in `salary_min` and `salary_max`. */
  pay_currency: string;
  pay_period: "month" | "year";
}

export interface OfferContent extends Criteria, Partial<Pay> {
  description: string;
  salary_min: number;
  salary_max: number;
  closes_on: string;
  /** Token of its picture, or empty. */
  image: string;
  /** Asked when somebody applies. Only told to the company with what it expects. */
  questions?: HiringQuestion[];
  /** Short multiple-choice test, after the application. */
  test?: SkillsTest;
  /** What it arranges for disabled people, see components/Accessibility.tsx. */
  accommodations?: string[];
  open_abroad?: boolean;
  /** How many people it hires: one when left out. */
  openings?: number;
}

export type QuestionKind = "yesno" | "text" | "choice";

export interface HiringQuestion {
  id?: number;
  text: string;
  kind: QuestionKind;
  options: string[];
  /** What the company hopes to read; empty when any answer will do. */
  expected: string[];
  required: boolean;
}

export interface SkillsTest {
  /** 0: as long as they want. */
  minutes: number;
  questions: Array<{ text: string; options: string[]; answer: string }>;
}

export interface TestState {
  status: "todo" | "started" | "done";
  /** Once done. */
  score?: number;
  total: number;
  minutes?: number;
}

export type OfferStatus = "draft" | "published" | "closed" | "removed" | "checking";

export interface CompanyOffer extends OfferContent {
  id: number;
  status: OfferStatus;
  /** Published, but past its closing date: candidates no longer see it. */
  expired?: boolean;
  published_at: string;
  applications?: number;
  new_applications?: number;
  /** Candidates hired. Only in the list of offers. */
  hired?: number;
  /** Times it was opened. Only told to its company. */
  views?: number;
  /** Schools that shared it with their students: how many, never which ones. */
  schools?: number;
  /** Applications of students whose school had shared it: how many, never which ones. */
  from_schools?: number;
  /** Days from the publication to the first hire; null before that. */
  days_to_hire?: number | null;
  /** Without a closing date: the day it goes offline by itself. */
  auto_closes_on?: string;
  /** Its company was told so by e-mail. */
  closing_soon?: boolean;
  /** Why a person reads it before it goes online: see CHECK_REASONS. */
  check_reasons?: string[];
}

export interface CompanyDetails {
  contact_name: string;
  contact_role: string;
  phone: string;
  name: string;
  country: string;
  registration_number: string;
  vat_number: string;
  sector: string;
  size: string;
  address: string;
  postal_code: string;
  city: string;
  website: string;
  description: string;
}

/** Parts of the public page that the company writes apart from its legal details. */
export interface PageTexts {
  culture: string;
  commitment_social: string;
  commitment_environment: string;
  commitment_diversity: string;
  commitment_wellbeing: string;
}

export type PostKind = "news" | "testimonial" | "job_sheet";

export interface CompanyPost {
  id: number;
  kind: PostKind;
  /** Name of the person for a testimonial, of the job for a job sheet. */
  title: string;
  /** Function of the person, or prospects of the job. */
  detail: string;
  body: string;
  image: string;
  created_at: string;
  /** Taken down by the administrator. Only told to its company. */
  removed?: boolean;
  /** Only told to its company. `clicks`: from the home page of a candidate to the page of the company. */
  views?: number;
  clicks?: number;
}

export interface CompanyHome {
  company: CompanyDetails & {
    user_id: number;
    status: "pending" | "approved" | "refused";
    /** Written by the administrator. */
    refusal_reason: string;
    email: string;
    logo: string;
    banner: string;
    /** Tokens of the photos of the public page. */
    photos: string[];
    video_url: string;
    page_views: number;
    followers: number;
    posts: CompanyPost[];
  } & PageTexts;
  offers: CompanyOffer[];
  unread: number;
  support_unread: number;
  /** Interviews can take place in DowsonBost. */
  video?: boolean;
}

export interface OfferMatch {
  score: number;
  found: string[];
  missing: string[];
  preferred_found: string[];
  preferred_missing: string[];
  missing_languages: string[];
  missing_certifications?: string[];
  failed: string[];
  unknown: string[];
}

export interface CandidateCard {
  id: number;
  name: string;
  title: string;
  experience_level: string;
  contract_types: string[];
  search_status: string;
  work_mode: string;
  places: string[];
  diploma: string;
  languages: string[];
  skills: string[];
  /** What the candidate shows before any application. */
  profile: Background;
  match: OfferMatch;
  conversation_id: number | null;
  /** Offers of this company, by id. */
  invited_offers: number[];
  applied_offers: number[];
}

/** Moments are in UTC; the pages show them in the time zone of the device. */
export interface Interview {
  status: "proposed" | "accepted" | "declined" | "cancelled";
  slots: string[];
  /** Date chosen by the candidate. */
  starts_at: string | null;
  /** In minutes. */
  duration: number;
  mode: "onsite" | "video" | "phone";
  /** Address, link of the call or phone number. */
  place: string;
  note: string;
  /** Message of the candidate with their answer. */
  answer: string;
}

/** Place of a video interview that takes place in the site. */
export const IN_SITE = "dowsonbost";
export const roomPath = (applicationId: number) => `/entretien/${applicationId}`;

export const INTERVIEW_MODES: Record<Interview["mode"], string> = {
  onsite: msg("Sur place"),
  video: msg("En visio"),
  phone: msg("Par téléphone"),
};

/** Written by the company about an application. The candidate does not see it on the site. */
export interface ApplicationNote {
  id: number;
  /** Empty when their account no longer exists. */
  author: string;
  /** Only its author can change a note. */
  mine: boolean;
  body: string;
  created_at: string;
  updated_at: string;
}

export interface Application {
  /** Its score was too low: the candidate asked that a person reads it. */
  asked_review?: boolean;
  id: number;
  offer_id: number;
  offer_title: string;
  candidate_id: number;
  name: string;
  status: string;
  score: number;
  seen: boolean;
  created_at: string;
  interview?: Interview | null;
  notes?: ApplicationNote[];
  /** Null when the offer has no test. */
  test?: TestState | null;
  /** Answers that are not those the company hoped for. */
  unexpected?: number;
}

export type MatchState = "yes" | "no" | "unknown";

export interface ComparedCandidate extends Application {
  /** Each part of the score, out of 100. */
  parts: Record<string, number>;
}

/** `states` and `answers` follow the order of the candidates. */
export interface Comparison {
  candidates: ComparedCandidate[];
  criteria: Array<{ kind: "skill" | "plus" | "criterion" | "language" | "certification"; name: string; states: MatchState[] }>;
  /** Null: this question was not asked of this candidate. */
  answers: Array<{ text: string; kind: QuestionKind; answers: Array<{ answer: string; ok: boolean | null } | null> }>;
}

export interface ApplicationFile extends Application {
  email: string;
  phone: string;
  target_job_title: string;
  background: Background;
  cv_text: string;
  /** Written by the candidate when applying. */
  message: string;
  /** Kind of the file sent; empty when only the text was. */
  cv_file: "" | "pdf" | "docx";
  match: OfferMatch;
  answers?: Array<{ text: string; kind: QuestionKind; answer: string; ok: boolean | null }>;
  test?: (TestState & { answers?: Array<{ text: string; answer: string; expected: string }> }) | null;
}

/** Something that waits for the company this week. */
export interface CompanyTask {
  kind: "interviews" | "decide" | "waiting" | "messages" | "closing" | "invite" | "restart";
  count: number;
  /** Null for the messages and the decisions. */
  offer_id: number | null;
  title: string;
  /** Age of the oldest application without an answer. */
  days: number;
}

/** An interview to come, one that took place, or one the candidate declined: new dates are needed. */
export interface AgendaItem {
  /** Of the application. */
  id: number;
  offer_id: number;
  title: string;
  candidate: string;
  /** It took place, and the company has not decided yet. */
  over: boolean;
  interview: Interview;
}

export interface CompanyWeekData {
  agenda: AgendaItem[];
  tasks: CompanyTask[];
  /** What the last seven days brought. */
  results: { applications: number; from_schools: number; followers: number; schools: number };
  /** The e-mail of Monday, for this recruiter. */
  summary: boolean;
  /** The server can send e-mails. */
  email: boolean;
}

/** What everyone can read about a company. */
export interface CompanyCard {
  id: number;
  name: string;
  sector: string;
  size: string;
  city: string;
  country: string;
  website: string;
  description: string;
  logo: string;
}

/** Offer on the public page: without the score nor the filters that sort the candidates. */
export type PublicOffer = Omit<OfferContent, "department_code" | "min_score" | "strict_filters"> & { id: number; published_at: string };

export interface CompanyPageData {
  company: CompanyCard &
    PageTexts & {
      banner: string;
      photos: string[];
      video: { provider: string; player: string } | null;
      posts: CompanyPost[];
    };
  offers: PublicOffer[];
  /** False while the company, alone, previews its page. */
  online: boolean;
}

/** An offer alone on its public page. */
export interface OfferPageData {
  offer: PublicOffer;
  company: CompanyCard;
}

/** "12-cafe-creme". Only the number counts; the name is there for people. */
export function readable(id: number, name: string): string {
  const slug = name.normalize("NFKD").replace(/[\u0300-\u036f]/g, "").toLowerCase().replace(/[^a-z0-9]+/g, "-").replace(/^-|-$/g, "");
  return `${id}${slug ? `-${slug}` : ""}`;
}

/** Address of the public page of a company. */
export const companyPath = ({ id, name }: { id: number; name: string }) => `/entreprises/${readable(id, name)}`;

/** Address of the public page of an offer. The server writes the same one for Google (services/offer_pages.py). */
export const offerPath = ({ id, title }: { id: number; title: string }) => `/emplois/${readable(id, title)}`;

/** One page of the free search. A candidate also gets their score, `null` without a CV nor a profile. */
export interface BrowsedOffer extends PublicOffer {
  travel?: Travel | null;
  company: CompanyCard;
  score?: number | null;
  application_status?: string;
  /** Read by a school: when it shared the offer with its students, or empty. */
  shared_at?: string;
  /** Read by a school: when it put the offer on the home page of its students, or empty. */
  sent_at?: string;
}

export interface OfferPageOf {
  offers: Array<BrowsedOffer | ElsewhereOffer>;
  /** On every page. */
  total: number;
  /** How many of them are on the career sites. */
  elsewhere?: number;
  page_size: number;
}

/** An offer of a career site: it is read, and applied to, on that site. */
export interface ElsewhereOffer {
  travel?: Travel | null;
  /** Its text says that disabled people are welcome. */
  accessible?: boolean;
  title: string;
  company: string;
  location: string;
  url: string;
  source: string;
  published_at: string;
  contract_type?: string;
  /** Once the candidate keeps it or applied: its line in « Candidatures ». */
  result_id?: number | null;
  application_status?: string;
  /** As above. */
  shared_at?: string;
  sent_at?: string;
}

/** An offer as the candidate sees it. */
export interface MatchingOffer extends Omit<PublicOffer, "questions" | "test"> {
  test?: { questions: number; minutes: number };
  company: CompanyCard;
  match: OfferMatch;
  travel?: Travel | null;
  application_status?: string;
  /** The company asked this candidate to apply. */
  invited?: boolean;
  /** Told for one offer: false when the profile does not meet what the company asks for. */
  can_apply?: boolean;
  profile_ready?: boolean;
  /** Told for one offer: what to answer when applying, and the test that follows. */
  questions?: Array<Omit<HiringQuestion, "expected"> & { id: number }>;
}

/** Where a candidate stands; empty until they say it. */
export const SEARCH_STATUSES: Record<string, string> = {
  available: msg("Disponible"),
  open: msg("En poste, à l'écoute"),
  closed: msg("Pas en recherche"),
};

export interface SavedOffer {
  id: number;
  title: string;
  company: string;
  created_at: string;
  closes_on: string;
  /** False once the offer is closed. */
  online: boolean;
}

export interface MyApplication {
  id: number;
  offer_id: number;
  status: string;
  created_at: string;
  title: string;
  company: string;
  company_id?: number;
  interview?: Interview | null;
  test?: TestState | null;
  /** On the last application to each company. */
  review?: OwnReview | null;
  /** The recruitment is over, or silent for three weeks. */
  can_review?: boolean;
}

/** From 1 to 5. */
export interface ReviewNotes {
  clarity: number;
  speed: number;
  respect: number;
}

export interface OwnReview extends ReviewNotes {
  comment: string;
  /** Of the company. */
  reply: string;
  created_at: string;
  /** By the administrator. */
  removed: boolean;
}

/** Their application to this company is gone. */
export interface OtherReview extends OwnReview {
  company_id: number;
  company: string;
}

/** `question`: asked of the candidate. `label`: next to the average. */
export const REVIEW_NOTES: Record<keyof ReviewNotes, { question: string; label: string }> = {
  clarity: { question: msg("L'offre décrivait-elle bien le poste ?"), label: msg("Clarté de l'offre") },
  speed: { question: msg("Avez-vous eu une réponse assez vite ?"), label: msg("Rapidité des réponses") },
  respect: { question: msg("Avez-vous été bien accueilli et respecté ?"), label: msg("Accueil et respect") },
};

export interface CompanyReview {
  id: number;
  average: number;
  comment: string;
  reply: string;
  /** "2026-12": the day would help to guess who wrote. */
  month: string;
}

/** `count` is 0 while fewer than `least` candidates wrote. */
export interface CompanyReviews {
  count: number;
  least: number;
  average: number | null;
  notes: Partial<ReviewNotes>;
  reviews: CompanyReview[];
}

export interface MatchingOffers {
  offers: MatchingOffer[];
  applications: MyApplication[];
  /** False without a CV nor a background in the profile: the score is then unfair. */
  profile_ready: boolean;
  visible: boolean;
  /** E-mail when a new offer matches. */
  alerts: boolean;
}

export interface CvFileInfo {
  kind: "pdf" | "docx";
  uploaded_at: string;
}

export interface Conversation {
  id: number;
  name: string;
  offer_id: number | null;
  offer_title: string;
  blocked: boolean;
  last_body: string;
  last_at: string;
  unread: number;
}

/** Everyone who recruits for a company. */
export interface Team {
  members: { id: number; full_name: string; email: string; owner: boolean; role?: TeamRole; offers?: number[] }[];
  /** Colleagues who have not answered yet. */
  invitations: { id: number; email: string; expired: boolean; role?: TeamRole }[];
}

export type TeamRole = "owner" | "full" | "offers" | "read";

export const TEAM_ROLES: Record<Exclude<TeamRole, "owner">, string> = {
  full: msg("Accès complet"),
  offers: msg("Certaines offres"),
  read: msg("Lecture seule"),
};

/** A profile kept for later. */
export interface PoolPerson {
  id: number;
  name: string;
  title: string;
  search_status: string;
  note: string;
  tags: string[];
  remind_on: string;
  due: boolean;
  author: string;
  added_at: string;
  conversation_id: number | null;
  application_id: number | null;
  offer_id: number | null;
  last_message_at: string;
  /** False: nobody can write to them any more. */
  reachable: boolean;
}

export const usePool = (enabled = true) =>
  useQuery({ queryKey: ["company", "pool"], queryFn: () => get<{ people: PoolPerson[] }>("/company/pool").then((r) => r.people), enabled });

/** Why an offer waits for the administrator. */
export const CHECK_REASONS: Record<string, string> = {
  money: msg("Le texte parle d'argent à verser ou à recevoir avant l'embauche."),
  documents: msg("Le texte demande une pièce d'identité ou des coordonnées bancaires."),
  outside_chat: msg("Le texte invite à écrire hors du site : WhatsApp, Telegram ou une adresse personnelle."),
  short_link: msg("Le texte contient un lien raccourci."),
  easy_money: msg("Le texte promet un gain rapide ou facile."),
  discrimination: msg("Le texte semble écarter des personnes : âge, sexe, origine, santé ou famille."),
  salary: msg("Le salaire annoncé est très élevé."),
  copied: msg("Le même texte est déjà publié par une autre entreprise."),
};

/** The account that created the company alone manages its details, its page and its team. */
export const isOwner = (user: User | null) => user?.company_id === undefined || user.company_id === user.id;

export interface ChatMessage {
  id: number;
  sender: "company" | "candidate";
  /** Without its text once `removed` by the administrator. */
  body: string;
  removed?: boolean;
  created_at: string;
  /** Recruiter who wrote it, empty when unknown. Only told to the company. */
  author?: string;
  mine?: boolean;
}

export const useCompanyHome = (enabled = true) =>
  useQuery({ queryKey: ["company", "home"], queryFn: () => get<CompanyHome>("/company"), refetchInterval: 60_000, enabled });

export const useMatchingOffers = (enabled = true) =>
  useQuery({ queryKey: ["company-offers"], queryFn: () => get<MatchingOffers>("/company-offers"), enabled });

/** Tells the server that something is being read. It counts a visitor once per half hour, without a name. */
function useView(path: string, open: boolean): void {
  const { user } = useAuth();
  const counts = open && user?.account_type !== "company";
  useEffect(() => {
    if (counts) post(path).catch(() => {}); // Never in the way of the reader.
  }, [path, counts]);
}
export const useOfferView = (offerId: number, open: boolean) => useView(`/company-offers/${offerId}/view`, open);
export const usePostView = (postId: number, seen: boolean) => useView(`/company-posts/${postId}/view`, seen);
export const usePageView = (companyId: number, open: boolean) => useView(`/companies/${companyId}/view`, open);

export interface FollowedCompany {
  id: number;
  name: string;
  logo: string;
  /** Left out: a company. */
  kind?: "company" | "school";
  /** False while its account is suspended, or the page of the school hidden. */
  online: boolean;
}

/** A piece of news on the home page of the candidates. */
export interface CompanyNewsItem extends CompanyPost {
  company: { id: number; name: string; logo: string; kind?: "company" | "school" };
  followed: boolean;
}

export const useFollowedCompanies = (enabled = true) =>
  useQuery({
    queryKey: ["followed-companies"],
    queryFn: () => get<{ companies: FollowedCompany[] }>("/me/followed-companies"),
    enabled,
  });

export const useSavedOffers = (enabled = true) =>
  useQuery({ queryKey: ["saved-offers"], queryFn: () => get<{ offers: SavedOffer[] }>("/me/saved-offers"), enabled });

export const useCompanyOptions = () =>
  useQuery({
    queryKey: ["meta", "company"],
    queryFn: () => get<{ sizes: string[]; vat_prefixes: Record<string, string>; diplomas: string[]; languages: string[] }>("/meta/company"),
    staleTime: Infinity,
  });

export const WORK_MODES: Record<string, string> = {
  onsite: msg("Présentiel"),
  hybrid: msg("Hybride"),
  remote: msg("Télétravail"),
};

export const DIPLOMAS: Record<string, string> = {
  none: msg("Aucun diplôme exigé"),
  cap: msg("CAP / BEP"),
  bac: msg("Bac"),
  bac2: msg("Bac +2"),
  bac3: msg("Bac +3"),
  bac5: msg("Bac +5"),
  bac8: msg("Doctorat"),
};

export const LANGUAGE_NAMES: Record<string, string> = {
  Français: msg("Français"),
  Anglais: msg("Anglais"),
  Espagnol: msg("Espagnol"),
  Allemand: msg("Allemand"),
  Italien: msg("Italien"),
  Portugais: msg("Portugais"),
  Néerlandais: msg("Néerlandais"),
  Arabe: msg("Arabe"),
  Chinois: msg("Chinois"),
  Russe: msg("Russe"),
};

export const OFFER_STATUSES: Record<string, string> = {
  draft: msg("Brouillon"),
  checking: msg("En vérification"),
  published: msg("Publiée"),
  closed: msg("Fermée"),
  removed: msg("Retirée par l'administrateur"),
};

/** Label of an offer for its company. */
export const offerStatus = (offer: CompanyOffer) => (offer.expired ? msg("Expirée") : OFFER_STATUSES[offer.status]);

export const APPLICATION_STATUSES: Record<string, string> = {
  received: msg("Reçue"),
  shortlisted: msg("Présélectionnée"),
  interview: msg("Entretien"),
  hired: msg("Recrutée"),
  rejected: msg("Refusée"),
};

export const EMPTY_OFFER: OfferContent = {
  title: "",
  description: "",
  contract_type: "CDI",
  work_mode: "onsite",
  country: "France",
  region: "",
  department_code: "",
  city: "",
  salary_min: 0,
  salary_max: 0,
  closes_on: "",
  image: "",
  required_skills: [],
  preferred_skills: [],
  min_experience_years: 0,
  min_diploma: "none",
  languages: [],
  language_level: "",
  certifications: [],
  min_score: 50,
  strict_filters: false,
  openings: 1,
};
