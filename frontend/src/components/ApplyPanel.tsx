import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { get, post } from "../api/client";
import type { ApplyOutcome, ApplyReadiness, FullResult } from "../api/types";
import { Alert, Button, TextArea } from "./ui";

/** Cover letter, adapted CV and the automatic e-mail application for one offer. */
export function ApplyPanel({ result }: { result: FullResult }) {
  const queryClient = useQueryClient();
  const readiness = useQuery({
    queryKey: ["apply", "readiness"],
    queryFn: () => get<ApplyReadiness>("/apply/readiness"),
    staleTime: 5 * 60_000,
  });
  const [letter, setLetter] = useState(result.cover_letter_text ?? "");
  const [adapted, setAdapted] = useState(result.adapted_cv_text ?? "");
  const [confirming, setConfirming] = useState(false);
  const hasDocuments = Boolean(letter.trim() || adapted.trim());

  const refresh = () => {
    for (const key of [["result", result.result_id], ["analysis-results", result.analysis_id], ["applications"], ["workspace"], ["control-center"]]) {
      queryClient.invalidateQueries({ queryKey: key });
    }
  };

  // The offer stays in the query cache: without this, reopening it shows the old documents.
  const remember = (cover_letter_text: string, adapted_cv_text: string) =>
    queryClient.setQueryData<FullResult>(["result", result.result_id], (old) =>
      old ? { ...old, cover_letter_text, adapted_cv_text } : old,
    );

  const generate = useMutation({
    mutationFn: (regenerate: boolean) =>
      post<{ cover_letter_text: string; adapted_cv_text: string }>(`/results/${result.result_id}/documents/generate`, {
        regenerate,
      }),
    onSuccess: (docs) => {
      setLetter(docs.cover_letter_text);
      setAdapted(docs.adapted_cv_text);
      remember(docs.cover_letter_text, docs.adapted_cv_text);
    },
  });
  const saveDocs = useMutation({
    mutationFn: () =>
      post(`/results/${result.result_id}/documents`, { cover_letter_text: letter, adapted_cv_text: adapted }),
    onSuccess: () => remember(letter, adapted),
  });
  const apply = useMutation({
    mutationFn: () =>
      post<ApplyOutcome>(`/results/${result.result_id}/apply`, {
        cover_letter_text: letter || null,
        adapted_cv_text: adapted || null,
      }),
    onSuccess: () => {
      setConfirming(false);
      refresh();
    },
  });

  const ready = readiness.data;
  const outcome = apply.data;
  const alreadyApplied = ["applied", "interview", "offer"].includes(result.application_status);

  return (
    <div className="stack apply-panel">
      <h3>Candidature</h3>
      {ready && !ready.llm ? (
        <Alert kind="info">La génération de documents n'est pas configurée sur le serveur (clé IA manquante).</Alert>
      ) : null}

      {!hasDocuments ? (
        <div>
          <Button
            type="button"
            variant="secondary"
            busy={generate.isPending}
            disabled={ready ? !ready.llm : false}
            onClick={() => generate.mutate(false)}
          >
            Générer la lettre et le CV adapté
          </Button>
        </div>
      ) : (
        <>
          <details open>
            <summary>Lettre de motivation</summary>
            <TextArea aria-label="Lettre de motivation" rows={10} value={letter} onChange={(e) => setLetter(e.target.value)} />
          </details>
          <details>
            <summary>CV adapté à l'offre</summary>
            <TextArea aria-label="CV adapté à l'offre" rows={10} value={adapted} onChange={(e) => setAdapted(e.target.value)} />
          </details>
          <div className="row">
            <Button type="button" variant="secondary" busy={saveDocs.isPending} onClick={() => saveDocs.mutate()}>
              Enregistrer mes modifications
            </Button>
            <Button type="button" variant="secondary" busy={generate.isPending} onClick={() => generate.mutate(true)}>
              Régénérer
            </Button>
          </div>
          {saveDocs.isSuccess ? <Alert kind="success">Documents enregistrés.</Alert> : null}
        </>
      )}
      <Alert>{generate.error instanceof Error ? generate.error.message : ""}</Alert>

      {ready && !ready.ready ? (
        <Alert kind="info">
          L'envoi automatique n'est pas encore configuré sur le serveur. Il manque : {ready.missing.join(", ")}.
        </Alert>
      ) : null}

      {ready?.ready && !outcome?.success ? (
        confirming ? (
          <div className="confirm">
            <p>
              DowsonBost va chercher l'adresse du recruteur ({result.job.company || "l'entreprise"}) et lui envoyer votre
              candidature par e-mail{hasDocuments ? " avec la lettre et le CV ci-dessus" : ""}. Cet envoi ne peut pas être
              annulé.
            </p>
            <div className="row">
              <Button type="button" busy={apply.isPending} onClick={() => apply.mutate()}>
                Confirmer l'envoi
              </Button>
              <Button type="button" variant="secondary" onClick={() => setConfirming(false)}>
                Annuler
              </Button>
            </div>
          </div>
        ) : (
          <div>
            <Button type="button" onClick={() => setConfirming(true)}>
              {alreadyApplied ? "Renvoyer la candidature par e-mail" : "Postuler automatiquement par e-mail"}
            </Button>
          </div>
        )
      ) : null}

      {outcome ? <Alert kind={outcome.success ? "success" : "error"}>{outcome.message || (outcome.success ? "Candidature envoyée." : "Envoi impossible.")}</Alert> : null}
      <Alert>{apply.error instanceof Error ? apply.error.message : ""}</Alert>
    </div>
  );
}
