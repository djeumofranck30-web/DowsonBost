import { useMutation, useQueryClient } from "@tanstack/react-query";
import { post } from "../api/client";
import type { Situation } from "../api/school";
import { msg, t } from "../i18n";
import { Icon, type IconName } from "./Icon";
import { Alert, Card } from "./ui";

const CHOICES: Array<[situation: Situation, label: string, icon: IconName]> = [
  ["job", msg("Je travaille"), "briefcase"],
  ["studies", msg("Je continue mes études"), "graduate"],
  ["searching", msg("Je cherche un emploi"), "search"],
  ["other", msg("Autre situation"), "user"],
];

/** Six and twelve months after the end of the training: one touch, and the school only reads a number. */
export function OutcomeQuestion({ school, stage }: { school: string; stage: number }) {
  const queryClient = useQueryClient();
  const answer = useMutation({ mutationFn: (situation: Situation) => post("/me/school/outcome", { stage, situation }) });
  if (answer.isSuccess) {
    return (
      <Alert kind="success">
        {t("Merci ! Votre réponse compte dans les chiffres de votre école, sans votre nom.")}{" "}
        <button type="button" className="link-button" onClick={() => void queryClient.invalidateQueries({ queryKey: ["today"] })}>
          {t("Fermer")}
        </button>
      </Alert>
    );
  }
  return (
    <Card title={t("{count} mois après votre formation, où en êtes-vous ?", { count: stage })}>
      <div className="stack">
        <div className="outcome-choices">
          {CHOICES.map(([situation, label, icon]) => (
            <button key={situation} type="button" aria-disabled={answer.isPending || undefined} onClick={() => (answer.isPending ? undefined : answer.mutate(situation))}>
              <Icon name={icon} size={26} />
              {t(label)}
            </button>
          ))}
        </div>
        <p className="muted small">{t("{school} voit seulement combien d'anciens élèves travaillent, jamais votre réponse.", { school })}</p>
        <Alert>{answer.error instanceof Error ? answer.error.message : ""}</Alert>
      </div>
    </Card>
  );
}
