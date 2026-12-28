import { useQuery } from "@tanstack/react-query";
import { get } from "./client";
import type { ClosedFeature } from "./types";

const NONE: ClosedFeature[] = [];

/** Parts of the site that the administrators closed for a while. Asked again each minute. */
export function useClosedFeatures(): ClosedFeature[] {
  const { data } = useQuery({
    queryKey: ["closed-features"],
    queryFn: () => get<{ closed: ClosedFeature[] }>("/meta/features").then((answer) => answer.closed),
    staleTime: 60_000,
    refetchInterval: 60_000,
    retry: false, // without an answer, everything is shown: the server still says no by itself
  });
  return data ?? NONE;
}

/** The closed part this page belongs to. "/analyse$" stands for that page only, not for the ones below it. */
export const closedPage = (closed: ClosedFeature[], pathname: string) =>
  closed.find(({ pages }) => pages.some((page) => (page.endsWith("$") ? pathname === page.slice(0, -1) : pathname.startsWith(page))));
