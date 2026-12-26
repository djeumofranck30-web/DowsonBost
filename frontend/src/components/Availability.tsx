import { useQuery } from "@tanstack/react-query";
import type { ReactNode } from "react";
import { post } from "../api/client";
import { t } from "../i18n";
import { Alert } from "./ui";

/** Asks the site of the offer whether it is still there. Nothing is blocked while waiting. */
export function useAvailability(resultId: number, enabled = true) {
  return useQuery({
    queryKey: ["availability", resultId],
    queryFn: () => post<{ status: "open" | "closed" | "unknown" }>(`/results/${resultId}/availability`),
    enabled,
    retry: false,
    staleTime: 10 * 60_000,
    refetchOnWindowFocus: false,
  });
}

/** What the candidate should know before applying. `children`: what to do when the offer is gone. */
export function AvailabilityNotice({ resultId, children }: { resultId: number; children?: ReactNode }) {
  const { data, isFetching } = useAvailability(resultId);
  if (isFetching) return <p className="muted small">{t("Nous vérifions que l'offre est toujours en ligne…")}</p>;
  if (data?.status === "open") return <p className="muted small">{t("Vérifié à l'instant : l'offre est toujours en ligne.")}</p>;
  if (data?.status !== "closed") return null;
  return (
    <Alert kind="info">
      <strong>{t("Cette offre n'est plus en ligne.")}</strong>{" "}
      {t("Le poste est sans doute pourvu, ou l'annonce a été retirée.")}
      {children}
    </Alert>
  );
}
