import { useQuery } from "@tanstack/react-query";
import { get } from "./client";

export interface OwnSiteReview {
  review: { note: number; comment: string; status: "waiting" | "accepted" | "refused"; created_at: string } | null;
  /** The account has used the site. */
  can_review: boolean;
  /** Under 18, or age unknown: only the note counts for the others. */
  comment_private: boolean;
}

export interface SiteReview {
  id: number;
  note: number;
  comment: string;
  locale: string;
  kind: "candidate" | "company" | "school";
  /** Month of the last use before the review, "2026-12". */
  used: string;
  published_at: string;
  changed_at: string;
}

export interface SiteReviews {
  online: boolean;
  count: number;
  average: number | null;
  reviews: SiteReview[];
  more: boolean;
  /** How long a review is kept, and how soon it is read. */
  months: number;
  days: number;
}

export const OWN_REVIEW = ["site-review"];

export const useOwnSiteReview = () => useQuery({ queryKey: OWN_REVIEW, queryFn: () => get<OwnSiteReview>("/me/site-review") });
