import { useQueryClient } from "@tanstack/react-query";
import { useEffect } from "react";
import { Link, useLocation } from "react-router-dom";
import { useAuth } from "../auth/AuthContext";
import { t } from "../i18n";
import { forgetWaitingOffer, keepWaitingOffer } from "../lib/waitingOffer";
import { Alert } from "./ui";

/** To the analysis of the CV, then back to this offer. */
export function CvForOffer({ path, title, className }: { path: string; title: string; className?: string }) {
  const { user } = useAuth();
  return (
    <Link className={className} to="/analyse" onClick={() => user && keepWaitingOffer({ user: user.id, path, title })}>
      {t("Analyser mon CV")}
    </Link>
  );
}

/** State of the address when an analysis leads back to an offer. */
export interface BackState {
  analysed: true;
  analysisId: number | null;
}

/** Above the offer, after the analysis: why the candidate is here, and where the other offers are. */
export function BackToOffer() {
  const queryClient = useQueryClient();
  const state = useLocation().state as BackState | null;
  const back = Boolean(state?.analysed);
  useEffect(() => {
    if (!back) return;
    forgetWaitingOffer();
    // Read before there was a CV.
    for (const key of [["me", "cv"], ["cv-file"], ["company-offers"], ["offer-search"]]) queryClient.invalidateQueries({ queryKey: key });
  }, [back, queryClient]);
  if (!state?.analysed) return null;
  return (
    <Alert kind="success">
      {t("Votre CV est analysé. Voici l'offre que vous aviez choisie.")}{" "}
      {state.analysisId ? <Link to={`/analyse/${state.analysisId}`}>{t("Voir mes autres offres")}</Link> : null}
    </Alert>
  );
}
