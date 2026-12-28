import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useAuth } from "../auth/AuthContext";
import { get } from "./client";
import { readable, type BrowsedOffer, type CompanyPost, type ElsewhereOffer } from "./company";

export interface SchoolDetails {
  contact_name: string;
  contact_role: string;
  phone: string;
  name: string;
  registration_number: string;
  postal_code: string;
  city: string;
  /** Any country, by its French name. */
  country: string;
}

export interface SchoolHome {
  school: SchoolDetails & { user_id: number; status: string; refusal_reason: string; description: string; page_online: number };
  /** End of the invitation link; empty until the school is approved. */
  code: string;
  students: number;
  found: number;
  /** It sent at least one offer to its students. */
  shared: boolean;
  /** Only the students who chose to show their name. */
  named: Array<{ id: number; name: string; found: boolean }>;
  /** Students without an address of the school, who wait for its answer. */
  requests?: Array<{ id: number; name: string; asked_at: string }>;
  /** End of the addresses of the students, without the "@". */
  domains?: string[];
  /** From the address of the school account, while there are none. */
  suggested_domain?: string;
  support_unread: number;
}

/** The public page of a school: nothing about its students. */
export interface SchoolPageData {
  school: { id: number; name: string; city: string; region: string; country?: string; website: string; description: string; trainings: string; posts?: CompanyPost[] };
  /** False while the school, alone, prepares its page. */
  online: boolean;
  /** For the school alone: it asked to show the page, even if it is not approved yet. */
  wanted?: boolean;
  /** For the school alone. */
  followers?: number;
}

/** Address of the public page of a school. */
export const schoolPath = ({ id, name }: { id: number; name: string }) => `/ecoles/${readable(id, name)}`;

/** On the home page of a student who still searches. */
export interface SentOffers {
  /** Of the school. */
  name: string;
  offers: Array<BrowsedOffer | ElsewhereOffer>;
}

/** What a student agreed to share with their school. */
export interface MySchool {
  name: string;
  city: string;
  show_name: boolean;
  found: boolean;
  /** "hire" when a company of DowsonBost hired the student, "student" when they said so. */
  found_by: "" | "hire" | "student";
  joined_at: string;
  /** Class or training, or empty. */
  group?: string;
  /** The student agreed that the advisers follow their search. */
  follow?: boolean;
  progress?: Progress;
  notes?: SchoolNote[];
  /** Why the school is told that this student needs help. */
  help?: HelpReason[];
  placement?: Placement | null;
  visits?: Visit[];
  placement_asked_at?: string;
  outcomes?: Array<{ stage: number; situation: Situation; answered_at: string }>;
}

/** Same codes as `reasons` in services/school_alerts.py. */
export type HelpReason = "no_cv" | "no_application" | "no_interview" | "quiet" | "long" | "unseen";

/** Where the student works: given by them alone. */
export interface Placement {
  company: string;
  city: string;
  tutor_name: string;
  tutor_role: string;
  tutor_contact: string;
  starts_on: string;
  ends_on: string;
}

export type VisitMode = "onsite" | "video" | "phone";
export type VisitLevel = "good" | "watch" | "urgent";
/** What the school has to do; empty: nothing now. */
export type VisitStep = "" | "report" | "late" | "plan";

export interface Visit {
  id: number;
  mode: VisitMode;
  visits_at: string;
  /** Empty until the report is written. */
  level: VisitLevel | "";
  report: string;
  author: string;
}

export type Situation = "job" | "studies" | "searching" | "other";

export interface OutcomeStage {
  /** In months. */
  stage: number;
  concerned: number;
  answered: number;
  /** Null under `least` answers. */
  situations: Record<Situation, number> | null;
  rate: number | null;
}

export interface Outcomes {
  least: number;
  /** Students whose group has no end date. */
  undated: number;
  stages: OutcomeStage[];
  /** `rates` in the order of the stages. */
  groups: Array<{ id: number; name: string; ends_on: string; rates: Array<number | null> }>;
}

/** What the advisers see of a student who agreed: numbers, never the companies nor the CV. */
export interface Progress {
  id: number;
  name: string;
  title: string;
  search_status: string;
  last_seen_at: string;
  found: boolean;
  group_id: number;
  meets_at: string;
  meets_place: string;
  cv: boolean;
  analyses: number;
  applications: number;
  interviews: number;
  searching_days?: number;
  last_applied_at?: string;
}

export interface SchoolNote {
  id: number;
  body: string;
  created_at: string;
  author: string;
  mine?: boolean;
}

export interface SchoolGroup {
  id: number;
  name: string;
  /** End of its own invitation link. */
  code: string;
  /** Last day of the training, or empty. */
  ends_on?: string;
  students: number;
  /** Null when the group is too small for a figure. */
  found: number | null;
}

export interface SchoolStudents {
  groups: SchoolGroup[];
  /** Invited by name, not arrived yet. `code`: only while the site sends no e-mail. */
  invitations: Array<{ id: number; email: string; name: string; sent_at: string; group: string; code: string }>;
  followed: FollowedStudent[];
  /** Without a follow-up, searching for long; `to_offer`: those who can be written to now. */
  alone?: { count: number; to_offer: number };
  /** Weeks of search before the school is told; 0: never. */
  alert_weeks?: number;
}

export interface FollowedStudent extends Progress {
  notes: SchoolNote[];
  help: HelpReason[];
  placement: Placement | null;
  visits: Visit[];
  visit_step: VisitStep;
  placement_asked_at: string;
}

export const STUDENTS = ["school", "students"];
export const useStudents = (enabled = true) =>
  useQuery({ queryKey: STUDENTS, queryFn: () => get<SchoolStudents>("/school/students"), enabled });

export interface SchoolEvent {
  id: number;
  title: string;
  description: string;
  starts_at: string;
  /** In minutes. */
  duration: number;
  place: string;
  audience: "mine" | "all";
  companies: boolean;
  /** 0: no limit. */
  seats: number;
  school: string;
  school_id: number;
  city: string;
  firms: number;
  students: number;
  full: boolean;
  /** For the school. */
  over?: boolean;
  /** Who comes, for the school; whether this account comes, for the others. */
  coming?: boolean | Array<{ company: string; name: string; message: string; email: string; phone: string }>;
  message?: string;
}

/** What the server answers about the school of a student. */
export interface MySchoolAnswer {
  school: MySchool | null;
  /** Asked, and not accepted yet. */
  request?: { name: string; asked_at: string; refused: boolean } | null;
}

/** Numbers only. */
export interface SchoolReport {
  name: string;
  city: string;
  made_at: string;
  students: number;
  found: number;
  /** Among them, by a company of DowsonBost. */
  hired_here: number;
  searching: number;
  /** Still searching, without news for 30 days. */
  silent: number;
  /** Among them, those the school has not written to this month. */
  to_ask: number;
  /** Null while too few students found. */
  median_days: number | null;
  /** "2026-12", the latest first. */
  months: Array<{ month: string; joined: number; found: number }>;
  outcomes?: Outcomes;
}

/** What changed in seven days. */
export interface SchoolWeek {
  /** Empty when the postal code is unknown. */
  region: string;
  joined: number;
  found: number;
  offers: number;
  /** Followed students who need help, and visits late or without a report. */
  help?: number;
  visits?: number;
  /** Proposed by companies this week, not answered yet. */
  proposals?: number;
  /** New ones, of its public page. */
  followers?: number;
  /** Outside France: `region` is then a country. */
  abroad?: boolean;
  /** The school wants the e-mail of Monday. */
  summary: boolean;
  /** The site can send e-mails. */
  email: boolean;
}

export const WEEK = ["school", "week"];
export const useSchoolWeek = () => useQuery({ queryKey: WEEK, queryFn: () => get<SchoolWeek>("/school/week") });

export const EMPTY_SCHOOL: SchoolDetails = {
  contact_name: "",
  contact_role: "",
  phone: "",
  name: "",
  registration_number: "",
  postal_code: "",
  city: "",
  country: "France",
};

/** After "#": browsers do not send this part to the servers. */
export const invitationPath = (code: string) => `/ecole#${code}`;

export const useSchoolHome = (enabled = true) =>
  useQuery({ queryKey: ["school", "home"], queryFn: () => get<SchoolHome>("/school"), refetchInterval: 60_000, enabled });

const MINE = ["my-school"];

export function useMySchool() {
  const candidate = useAuth().user?.account_type === "candidate";
  return useQuery({ queryKey: MINE, queryFn: () => get<MySchoolAnswer>("/me/school"), enabled: candidate });
}

/** Keeps the answer of the server after each change. */
export function useStoreMySchool() {
  const queryClient = useQueryClient();
  return (answer: MySchoolAnswer) => queryClient.setQueryData(MINE, answer);
}
