import { useQuery } from "@tanstack/react-query";
import { get, post } from "./client";

export interface ReferralHome {
  /** End of the link. */
  code: string;
  /** Friends whose address is confirmed. */
  count: number;
  /** Those not announced yet. */
  news: number;
  friends: Array<{ name: string; confirmed: boolean; created_at: string }>;
}

export const useReferrals = () => useQuery({ queryKey: ["referrals"], queryFn: () => get<ReferralHome>("/me/referrals") });

/** After "#": browsers do not send this part to the servers. */
export const invitationPath = (code: string) => `/invitation#${code}`;

export const useInvitation = (code: string) =>
  useQuery({
    queryKey: ["invitation", code],
    queryFn: () => post<{ name: string }>("/auth/referral", { code }),
    enabled: Boolean(code),
    retry: false,
  });

const KEY = "dowsonbost.invited-by";

/** The friend agreed to say who invited them. In this tab only: Google sends the browser back to it. */
export const keepInvitation = (code: string) => (code ? sessionStorage.setItem(KEY, code) : sessionStorage.removeItem(KEY));
export const invitedBy = () => sessionStorage.getItem(KEY) ?? "";
