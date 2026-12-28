import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Link } from "react-router-dom";
import { get, post } from "../api/client";
import type { FullResult, InterviewPrep } from "../api/types";
import { Icon } from "./Icon";
import { Alert, Button } from "./ui";
import { t } from "../i18n";

/** Likely interview questions for one offer. The AI is only asked on click. */
export function InterviewPanel({ resultId }: { resultId: number }) {
  const queryClient = useQueryClient();
  const { data, isLoading, error } = useQuery({
    queryKey: ["result", resultId],
    queryFn: () => get<FullResult>(`/results/${resultId}`),
  });
  const prepare = useMutation({
    mutationFn: (regenerate: boolean) => post<InterviewPrep>(`/results/${resultId}/interview`, { regenerate }),
    onSuccess: (interview_prep) =>
      queryClient.setQueryData<FullResult>(["result", resultId], (old) => (old ? { ...old, interview_prep } : old)),
  });
  if (isLoading) return <p className="muted">{t("Chargement…")}</p>;
  if (!data) return <Alert>{error instanceof Error ? error.message : t("Offre introuvable.")}</Alert>;
  const prep = data.interview_prep;

  return (
    <div className="stack interview">
      <h3>{t("Entretien")}</h3>
      {prep ? (
        <>
          <p className="muted small">
            {t("Ouvrez une question pour voir une réponse tirée de votre CV. Relisez-la et dites-la avec vos mots.")}
          </p>
          {prep.questions.map((item, index) => (
            <details key={index}>
              <summary>{item.question}</summary>
              {item.advice ? <p className="muted small">{item.advice}</p> : null}
              <p>{item.answer}</p>
            </details>
          ))}
          {prep.to_ask.length > 0 ? (
            <div>
              <h4>{t("À demander au recruteur")}</h4>
              <ul>
                {prep.to_ask.map((question, index) => (
                  <li key={index}>{question}</li>
                ))}
              </ul>
            </div>
          ) : null}
          <button
            type="button"
            className="link-button"
            disabled={prepare.isPending}
            onClick={() => prepare.mutate(true)}
          >
            {prepare.isPending ? t("Préparation en cours…") : t("Proposer d'autres questions")}
          </button>
        </>
      ) : (
        <div>
          <Button type="button" variant="secondary" busy={prepare.isPending} onClick={() => prepare.mutate(false)}>
            {t("Voir les questions probables")}
          </Button>
        </div>
      )}
      <div>
        <Link className="btn btn-secondary btn-small my-search" to={`/simulation?candidature=${resultId}`}>
          <Icon name="mic" size={18} />
          {t("M'entraîner avec une simulation")}
        </Link>
      </div>
      <Alert>{prepare.error instanceof Error ? prepare.error.message : ""}</Alert>
    </div>
  );
}
