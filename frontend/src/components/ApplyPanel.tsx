import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { get, post, postForFile } from "../api/client";
import type { ApplyOutcome, ApplyReadiness, FullResult } from "../api/types";
import { downloadBlob } from "../lib/download";
import { Alert, Button, TextArea } from "./ui";
import { t } from "../i18n";

/** One generated document: folded text to reread, and its PDF. */
function DocumentEditor(props: {
  title: string;
  kind: "letter" | "cv";
  resultId: number;
  open?: boolean;
  value: string;
  onChange: (value: string) => void;
}) {
  const { title, kind, resultId, open, value, onChange } = props;
  const pdf = useMutation({
    mutationFn: () => postForFile(`/results/${resultId}/documents/pdf`, { kind, text: value }),
    onSuccess: ({ filename, blob }) => downloadBlob(filename, blob),
  });
  return (
    <details open={open}>
      <summary>{title}</summary>
      <TextArea aria-label={title} rows={10} value={value} onChange={(e) => onChange(e.target.value)} />
      <button
        type="button"
        className="link-button"
        disabled={pdf.isPending || !value.trim()}
        onClick={() => pdf.mutate()}
        aria-label={t("Télécharger en PDF : {title}", { title })}
      >
        {pdf.isPending ? t("Préparation du PDF…") : t("Télécharger en PDF")}
      </button>
      <Alert>{pdf.error instanceof Error ? pdf.error.message : ""}</Alert>
    </details>
  );
}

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
    for (const key of [["result", result.result_id], ["analysis-results", result.analysis_id], ["applications"], ["workspace"], ["control-center"], ["today"]]) {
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
      <h3>{t("Candidature")}</h3>
      {ready && !ready.llm ? (
        <Alert kind="info">{t("La génération de documents n'est pas configurée sur le serveur (clé IA manquante).")}</Alert>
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
            {t("Générer la lettre et le CV adapté")}
          </Button>
        </div>
      ) : (
        <>
          <DocumentEditor title={t("Lettre de motivation")} kind="letter" resultId={result.result_id} open value={letter} onChange={setLetter} />
          <DocumentEditor title={t("CV adapté à l'offre")} kind="cv" resultId={result.result_id} value={adapted} onChange={setAdapted} />
          <div className="row">
            <Button type="button" variant="secondary" busy={saveDocs.isPending} onClick={() => saveDocs.mutate()}>
              {t("Enregistrer mes modifications")}
            </Button>
            <Button type="button" variant="secondary" busy={generate.isPending} onClick={() => generate.mutate(true)}>
              {t("Régénérer")}
            </Button>
          </div>
          {saveDocs.isSuccess ? <Alert kind="success">{t("Documents enregistrés.")}</Alert> : null}
        </>
      )}
      <Alert>{generate.error instanceof Error ? generate.error.message : ""}</Alert>

      {ready && !ready.ready ? (
        <Alert kind="info">
          {t("L'envoi automatique n'est pas encore configuré sur le serveur. Il manque : {missing}.", {
            missing: ready.missing.join(", "),
          })}
        </Alert>
      ) : null}

      {ready?.ready && !outcome?.success ? (
        confirming ? (
          <div className="confirm">
            <p>
              {t(
                hasDocuments
                  ? "DowsonBost va chercher l'adresse du recruteur ({company}) et lui envoyer votre candidature par e-mail avec la lettre et le CV ci-dessus. Cet envoi ne peut pas être annulé."
                  : "DowsonBost va chercher l'adresse du recruteur ({company}) et lui envoyer votre candidature par e-mail. Cet envoi ne peut pas être annulé.",
                { company: result.job.company || t("l'entreprise") },
              )}
            </p>
            <div className="row">
              <Button type="button" busy={apply.isPending} onClick={() => apply.mutate()}>
                {t("Confirmer l'envoi")}
              </Button>
              <Button type="button" variant="secondary" onClick={() => setConfirming(false)}>
                {t("Annuler")}
              </Button>
            </div>
          </div>
        ) : (
          <div>
            <Button type="button" onClick={() => setConfirming(true)}>
              {alreadyApplied ? t("Renvoyer la candidature par e-mail") : t("Postuler automatiquement par e-mail")}
            </Button>
          </div>
        )
      ) : null}

      {outcome ? <Alert kind={outcome.success ? "success" : "error"}>{outcome.message || (outcome.success ? t("Candidature envoyée.") : t("Envoi impossible."))}</Alert> : null}
      <Alert>{apply.error instanceof Error ? apply.error.message : ""}</Alert>
    </div>
  );
}
