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
  school: { id: number; name: string; city: string; region: string; website: string; description: string; trainings: string; posts?: CompanyPost[] };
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
}

/** What changed in seven days. */
export interface SchoolWeek {
  /** Empty when the postal code is unknown. */
  region: string;
  joined: number;
  found: number;
  offers: number;
  /** Proposed by companies this week, not answered yet. */
  proposals?: number;
  /** New ones, of its public page. */
  followers?: number;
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
};

/** After "#": browsers do not send this part to the servers. */
export const invitationPath = (code: string) => `/ecole#${code}`;

export const useSchoolHome = () =>
  useQuery({ queryKey: ["school", "home"], queryFn: () => get<SchoolHome>("/school"), refetchInterval: 60_000 });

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
