import { useQuery } from "@tanstack/react-query";
import { get, post } from "./client";

export type OrganisationKind = "company" | "school";

export interface RecommendationHome {
  name: string;
  kind: OrganisationKind;
  /** End of the link; empty until the account is approved. */
  code: string;
  recommended: Array<{ name: string; kind: OrganisationKind; approved: boolean; created_at: string }>;
}

/** After "#": browsers do not send this part to the servers. */
export const recommendationPath = (code: string) => `/recommandation#${code}`;

export const useRecommendations = () =>
  useQuery({ queryKey: ["recommendations"], queryFn: () => get<RecommendationHome>("/recommendations") });

/** Who recommends the site, for a visitor who opened the link. */
export const useRecommender = (code: string) =>
  useQuery({
    queryKey: ["recommender", code],
    queryFn: () => post<{ name: string; kind: OrganisationKind }>("/auth/recommendation", { code }),
    enabled: Boolean(code),
    retry: false,
  });
