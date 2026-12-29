import { useQuery } from "@tanstack/react-query";
import { get } from "./client";

export const MIN_AGE = 16;
export const ADULT_AGE = 18;

/** What the account may do with the AI, see services/minors.py. */
export interface AiAccess {
  state: "open" | "ask_age" | "too_young" | "ask_parent" | "waiting" | "refused" | "withdrawn";
  minor: boolean;
  parent_email: string;
  asked_at: string;
  granted_at: string;
}

/** Read by the parent, from the link of the e-mail. */
export interface ParentRequest {
  child: string;
  state: "waiting" | "granted" | "refused" | "withdrawn";
  parent_name: string;
  granted_at: string;
  /** Mistral may reuse the texts to improve its models. */
  ai_training: boolean;
}

export const AI_ACCESS = ["ai-access"];

export function useAiAccess() {
  return useQuery({
    queryKey: AI_ACCESS,
    queryFn: () => get<AiAccess>("/me/ai-access"),
    // The parent answers on another device: the page opens by itself.
    refetchInterval: (query) => (query.state.data?.state === "waiting" ? 15_000 : false),
  });
}

/** Whole years, from "2009-05-31". Null until the date is complete. */
export function ageFrom(birthDate: string, today = new Date()): number | null {
  const [year, month, day] = birthDate.split("-").map(Number);
  if (!year || year < 1900 || !month || !day) return null;
  const before = today.getMonth() + 1 < month || (today.getMonth() + 1 === month && today.getDate() < day);
  return today.getFullYear() - year - (before ? 1 : 0);
}
