import type { NewJobSummary } from "./newJob";
import type { SentOffers } from "./school";
import type { Background } from "./background";

export interface Department {
  code: string;
  name: string;
  region?: string;
}

/** Search area in a country other than France (zones such as Länder, cantons…). */
export interface IntlGeo {
  level1: string[];
  level2: string[];
  cities: string[];
  all_cities: boolean;
}

/** Every country the candidate searches in, France with its own regions/departments. */
export interface SearchArea {
  countries: string[];
  france: FranceGeo;
  intl: Record<string, IntlGeo>;
}

export interface CountryGeo {
  country: string;
  level1_label: string;
  level1_options: string[];
  level2_label: string;
  level2_options: string[];
}

export interface LegalNotice {
  operator_name: string;
  contact_email: string;
  address: string;
  phone: string;
  host: string;
  publisher: string;
}

export interface PrivacyFacts {
  operator_name: string;
  contact_email: string;
  ai_services: string[];
  ai_services_in_europe: string[];
  google_sign_in: boolean;
  analysis_retention_months: number;
  company_retention_months: number;
  report_retention_months: number;
  school_retention_months: number;
  school_outcome_months: number;
  ai_cache_days: number;
  backup_days: number;
  inactive_account_months: number;
}

export interface User {
  id: number;
  full_name: string;
  email: string;
  /** False for an account opened with Google. */
  has_password?: boolean;
  google_linked?: boolean;
  two_factor?: boolean;
  phone?: string | null;
  created_at?: string;
  home_city?: string;
  postal_code?: string;
  country?: string;
  contract_type?: string;
  /** Every contract accepted; `contract_type` is the first. */
  contract_types?: string[];
  experience_level?: string;
  target_job_title?: string;
  target_sectors?: string[] | string | null;
  job_max_age_days?: number;
  search_radius_km?: number;
  geo_filter_mode?: string;
  admin_regions?: string[] | string | null;
  selected_departments?: Department[] | string | null;
  selected_cities?: string[] | string | null;
  all_cities?: boolean | number;
  selected_countries?: string[] | string | null;
  geo_by_country?: Record<string, unknown> | string | null;
  preferred_language?: string;
  /** Look of the CVs and letters; empty until the candidate chooses. */
  cv_template?: string;
  cv_color?: string;
  work_mode?: string;
  salary_min?: number;
  /** The same in the currency the candidate chose, when it is not the euro. */
  pay_min?: number;
  pay_currency?: string;
  daily_rate?: number;
  /** Detailed profile of a candidate. */
  background?: Background;
  is_admin?: boolean | number;
  account_type?: "candidate" | "company" | "school" | string;
  /** For a recruiter: the account that created the company, their own when they did. */
  company_id?: number;
  /** What a recruiter may do in the company. */
  company_role?: "owner" | "full" | "offers" | "read";
  school_id?: number;
  visible_to_companies?: boolean;
  search_status?: string;
}

export interface AnalysisSummary {
  id: number;
  created_at: string;
  target_job_title: string | null;
  jobs_found: number | null;
  jobs_raw: number | null;
  analysis_depth: string | null;
  job_provider: string | null;
}

export interface AnalysisJob {
  id: number;
  status: "queued" | "running" | "completed" | "failed" | string;
  progress_percent: number;
  progress_label: string;
  analysis_id: number | null;
  error_message: string;
  job_provider?: string;
  analysis_depth?: string;
  created_at?: string;
  finished_at?: string | null;
}

export interface Workspace {
  profile: User;
  analyses: AnalysisSummary[];
  notifications: Record<string, unknown>;
  control_center: Record<string, number>;
  application_count: number;
  support_unread: number;
  /** Unread messages from companies. */
  company_unread?: number;
  job_accounts: Array<Record<string, unknown>>;
  hunter_configured: boolean;
  latest_job: AnalysisJob | null;
}

export interface Option {
  value: string;
  label: string;
}

export interface FormOptions {
  contract_types: string[];
  work_modes: string[];
  experience_levels: Option[];
  sectors: Option[];
  job_max_age_days: Array<{ value: number; label: string }>;
  countries: string[];
  /** Where everyone has a postal code. */
  postal_countries?: string[];
  pay?: {
    /** `rate`: units for one euro. `period`: how pays are said in this currency. */
    currencies: Record<string, { rate: number; period: "month" | "year" }>;
    /** Only the countries where the money is not the euro. */
    of_countries: Record<string, string>;
  };
  /** Countries that few of the configured job sites cover. */
  countries_with_few_offers: string[];
  languages: Option[];
  application_statuses: Option[];
}

export interface Region {
  name: string;
  departments: Department[];
}

export interface FranceGeo {
  admin_regions: string[];
  selected_departments: Department[];
  selected_cities: string[];
  all_cities: boolean;
}

export interface AnalysisOptions {
  providers: Option[];
  default_provider: string;
  depths: Array<Option & { offers: number }>;
  default_depth: string;
  /** Largest CV the server accepts. */
  max_pdf_mb: number;
}

export interface JobPreview {
  title: string;
  company: string;
  location: string;
  url: string;
  source: string;
  published_at: string;
  contract_type: string;
  inferred_contract?: string;
  apply_url?: string;
  company_url?: string;
  recruiter_email?: string;
  description?: string;
  /** Shown by an earlier analysis. */
  already_seen?: boolean;
  /** No longer on its site, as seen when the candidate was about to apply. */
  offline?: boolean;
  /** The same offer on other sites. */
  other_sources?: Array<{ source: string; url: string }>;
  [key: string]: unknown;
}

export interface MatchPreview {
  score_correspondance: number;
  score_competences: number;
  score_experiences: number;
  score_titre: number;
  score_localisation: number;
  synthese_ats: string;
  titre_cv_recommande: string;
  analyse_competences?: unknown;
  analyse_experiences?: unknown;
  mots_cles_manquants?: unknown;
  /** Shown before the AI has rated it: no score yet. */
  score_pending?: boolean;
  /** Scores only: the full report is written on demand. */
  details_pending?: boolean;
  [key: string]: unknown;
}

/** From the home of the candidate, see services/travel.py. */
export interface Travel {
  km: number;
  /** Null when it is too far for an estimate. */
  minutes: number | null;
  mode: "car" | "transit" | "bike" | "walk";
  same_city: boolean;
}

export interface DashboardResult {
  travel?: Travel | null;
  result_id: number;
  analysis_id: number;
  job: JobPreview;
  match: MatchPreview;
  score: number;
  application_status: string;
  status_updated_at: string | null;
  notes: string;
  analysis_created_at: string;
  target_job_title: string;
  job_provider: string;
}

export interface InterviewPrep {
  questions: Array<{ question: string; advice: string; answer: string }>;
  /** Questions the candidate can ask the recruiter. */
  to_ask: string[];
}

export interface FullResult extends DashboardResult {
  cover_letter_text?: string | null;
  adapted_cv_text?: string | null;
  interview_prep?: InterviewPrep | null;
  application_method?: string | null;
  /** Null: the candidate was not asked yet, so the documents cannot be sent. */
  confirmed_skills?: string[] | null;
}

export interface SkillsCheck {
  /** Skills the offer asks for that neither the CV nor the profile shows. */
  to_confirm: string[];
  confirmed: string[];
}

export interface Recipient {
  /** Empty when no address was found: the file then goes to the candidate. */
  email: string;
  source: "listing" | "page" | "hunter" | "lookup" | string;
  /** Title of another application to the same company, if any. */
  same_company: string;
}

export interface ActiveCv {
  fingerprint: string;
  extracted_text?: string;
  uploaded_at?: string;
}

export interface ApplicationEntry extends Omit<DashboardResult, "job_provider"> {
  application_method: "manual" | "auto_email" | "auto_prepared" | "auto_refused" | null;
  channel: "automatic" | "manual" | string;
  /** CV the candidate sent on the site of the offer, when they said it. */
  applied_cv?: "original" | "adapted" | null;
  /** Added by the candidate, who can take it away again. */
  tracked?: boolean;
}

export interface FollowupDraft {
  /** Known recruiter address; empty when the message can only be copied. */
  to_email: string;
  message: string;
}

export interface Today {
  offers: DashboardResult[];
  followups: ApplicationEntry[];
  /** Offers their school sent, for a student who still searches. */
  school?: SentOffers | null;
  /** Name of the school of a student without news for a month: did they find? */
  school_question?: string;
  /** Six or twelve months after the training: what do they do now? */
  school_outcome?: { school: string; stage: number } | null;
  /** The trial period under way, or an accepted offer to follow. */
  new_job?: NewJobSummary | null;
}

/** « Ma semaine »: everything is counted since Monday, except the follow-ups. */
export interface Week {
  /** Applications wanted in a week; 0 when none was chosen. */
  goal: number;
  summary: boolean;
  /** Whether the server can send e-mails. */
  email: boolean;
  sent: number;
  answers: number;
  interviews: number;
  found_offers: number;
  company_offers: number;
  followups: number;
}

export interface ControlCenter {
  found: number;
  applied: number;
  waiting: number;
  rejected: number;
  offer: number;
  followup: number;
  avg_score: number;
  matching_rate: number;
  response_rate: number;
  [key: string]: number;
}

export interface SupportConversation {
  id: number;
  created_at: string;
  last_body: string | null;
  last_at: string | null;
  last_role: string | null;
  unread: number;
  subject: string;
  category: SupportCategory | "";
  status: SupportStatus;
  has_messages: boolean;
}

export type SupportCategory = "account" | "cv" | "offers" | "organisation" | "privacy" | "bug" | "other";
export type SupportStatus = "open" | "progress" | "answered" | "resolved";

/** A part of the site closed for a while. */
export interface ClosedFeature {
  key: string;
  pages: string[];
  message: string;
  until: string;
}

export interface SupportMessage {
  id: number;
  conversation_id: number | null;
  sender_role: "user" | "admin" | string;
  body: string;
  created_at: string;
  read_at: string | null;
}

export interface NotificationSettings {
  email_alerts_enabled: boolean;
  alert_min_score: number;
  alert_frequency: "after_search" | "daily" | "weekly" | string;
  auto_search_enabled: boolean;
  auto_search_weekday: string;
  /** Hour in UTC, as stored by the backend. */
  auto_search_hour: number;
  auto_search_provider: string;
  auto_search_depth: string;
  auto_search_daily_limit: number;
  followup_emails_enabled: boolean;
  last_auto_search_at?: string | null;
  next_auto_search_at?: string | null;
  /** New-offer alert: only offers never seen are scored. */
  watch_enabled: boolean;
  watch_min_score: number;
  watch_interval_hours: number;
  next_watch_at?: string | null;
  /** Offers posted by companies on DowsonBost. */
  company_offers_enabled: boolean;
  /** Summary of Monday, see « Ma semaine ». */
  week_summary_enabled: boolean;
}

export interface ApplyReadiness {
  hunter: boolean;
  email: boolean;
  llm: boolean;
  ready: boolean;
  missing: string[];
}

export interface ApplyOutcome {
  success: boolean;
  method: string;
  message: string;
  apply_email: string;
  job_url: string;
  email_subject: string;
  user_notified: boolean;
}
