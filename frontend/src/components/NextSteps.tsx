import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { get, put } from "../api/client";
import type { ApplyReadiness, DashboardResult, NotificationSettings } from "../api/types";
import { t } from "../i18n";
import { Alert, Button, Card, Checkbox } from "./ui";

/** End of the first analysis: a file ready for the best offer, and a reason to come back. */
export function NextSteps({ best, onPrepare }: { best?: DashboardResult; onPrepare: (resultId: number) => void }) {
  const queryClient = useQueryClient();
  const settings = useQuery({ queryKey: ["notifications"], queryFn: () => get<NotificationSettings>("/me/notifications") }).data;
  const ready = useQuery({ queryKey: ["apply", "readiness"], queryFn: () => get<ApplyReadiness>("/apply/readiness"), staleTime: 5 * 60_000 }).data;
  const save = useMutation({
    mutationFn: (change: Partial<NotificationSettings>) => put<NotificationSettings>("/me/notifications", { ...settings, ...change }),
    onSuccess: (saved) => {
      queryClient.setQueryData(["notifications"], saved);
      queryClient.invalidateQueries({ queryKey: ["today"] });
    },
  });
  const offer = ready?.llm ? best : undefined;
  const alerts = ready?.email ? settings : undefined;
  if (!offer && !alerts) return null;

  return (
    <Card title={t("Et maintenant ?")} voice="next">
      <div className="stack">
        {offer ? (
          <div className="next-offer">
            <p>
              {t("Votre meilleure offre : {title}, {score} sur 100. DowsonBost prépare le CV et la lettre, vous relisez avant d'envoyer.", {
                title: [offer.job.title, offer.job.company].filter(Boolean).join(" · "),
                score: offer.score,
              })}
            </p>
            <Button type="button" onClick={() => onPrepare(offer.result_id)}>
              {t("Préparer ma candidature")}
            </Button>
          </div>
        ) : null}
        {alerts ? (
          <fieldset className="field">
            <legend className="field-label">{t("Être prévenu de la suite par e-mail")}</legend>
            <Checkbox
              label={t("Dès qu'une nouvelle offre atteint {score} sur 100", { score: alerts.watch_min_score })}
              checked={alerts.watch_enabled}
              disabled={save.isPending}
              onChange={(e) => save.mutate({ watch_enabled: e.target.checked })}
            />
            <Checkbox
              label={t("Un résumé le lundi matin, seulement s'il y a du nouveau")}
              checked={alerts.week_summary_enabled}
              disabled={save.isPending}
              onChange={(e) => save.mutate({ week_summary_enabled: e.target.checked })}
            />
          </fieldset>
        ) : null}
        <Alert>{save.error instanceof Error ? save.error.message : ""}</Alert>
      </div>
    </Card>
  );
}
