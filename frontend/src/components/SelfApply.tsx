import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useId, useState } from "react";
import { get, getBlob, post, postForFile } from "../api/client";
import type { FullResult } from "../api/types";
import { rich, t } from "../i18n";
import { downloadBlob } from "../lib/download";
import { formatDate } from "../lib/format";
import { AvailabilityNotice, useAvailability } from "./Availability";
import { UploadCv, useCvFile } from "./CvFile";
import { Alert, Button, Field, Loading } from "./ui";

type Cv = "original" | "adapted";

interface Props {
  resultId: number;
  /** Address of the offer on its own site. */
  link: string;
  /** Opens the place where the adapted CV is written, when the page has one. */
  onPrepare?: () => void;
  /** Takes the offer off the list, when the page can. */
  onDismiss?: () => void;
  onClose: () => void;
}

/** Applying on the site of the offer: choose the CV, download it, open the site, then say it is done. */
export function SelfApply({ resultId, link, onPrepare, onDismiss, onClose }: Props) {
  const id = useId();
  const queryClient = useQueryClient();
  const offer = useQuery({ queryKey: ["result", resultId], queryFn: () => get<FullResult>(`/results/${resultId}`) });
  const file = useCvFile();
  const [picked, setPicked] = useState<Cv | null>(null);
  const [visited, setVisited] = useState(false);
  const [anyway, setAnyway] = useState(false);
  const gone = useAvailability(resultId).data?.status === "closed";

  const text = offer.data?.adapted_cv_text?.trim() ?? "";
  // As for the e-mail application: no skill the candidate has not confirmed.
  const checked = Array.isArray(offer.data?.confirmed_skills);
  const available: Record<Cv, boolean> = { original: Boolean(file.data), adapted: Boolean(text) && checked };
  const wanted = picked ?? "adapted";
  const other = wanted === "adapted" ? "original" : "adapted";
  const chosen = available[wanted] ? wanted : available[other] ? other : null;

  const download = useMutation({
    mutationFn: async (cv: Cv) => {
      if (cv === "adapted") {
        const pdf = await postForFile(`/results/${resultId}/documents/pdf`, { kind: "cv", text });
        return downloadBlob(pdf.filename, pdf.blob);
      }
      const blob = await getBlob("/me/cv-file/content");
      if (!blob) throw new Error(t("Ce fichier n'est plus disponible."));
      downloadBlob(`CV.${file.data?.kind ?? "pdf"}`, blob);
    },
  });
  const done = useMutation({
    mutationFn: () => post("/applications", { result_id: resultId, channel: "manual", status: "applied", cv: chosen }),
    onSuccess: () => {
      for (const key of [["result", resultId], ["analysis-results"], ["workspace"], ["applications"], ["control-center"], ["today"]]) {
        queryClient.invalidateQueries({ queryKey: key });
      }
      onClose();
    },
  });

  if (offer.isLoading || file.isLoading) return <Loading rows={1} />;
  if (gone && !anyway) {
    return (
      <div className="confirm self-apply">
        <AvailabilityNotice resultId={resultId} />
        <div className="row">
          {onDismiss ? (
            <Button type="button" onClick={onDismiss}>
              {t("Retirer de ma liste")}
            </Button>
          ) : null}
          <Button type="button" variant="secondary" onClick={() => setAnyway(true)}>
            {t("Continuer quand même")}
          </Button>
          <Button type="button" variant="secondary" onClick={onClose}>
            {t("Fermer")}
          </Button>
        </div>
      </div>
    );
  }
  const failure = offer.error ?? file.error ?? download.error ?? done.error;
  const choices: Array<{ value: Cv; label: string; hint: string }> = [
    {
      value: "adapted",
      label: t("CV adapté à l'offre"),
      hint: available.adapted
        ? t("PDF préparé par DowsonBost pour cette offre")
        : text
          ? t("À régénérer : il peut contenir des compétences que vous n'avez pas confirmées")
          : t("Pas encore créé pour cette offre"),
    },
    {
      value: "original",
      label: t("Mon CV d'origine"),
      hint: file.data
        ? t("{kind} ajouté le {date}", { kind: file.data.kind === "pdf" ? "PDF" : "Word", date: formatDate(file.data.uploaded_at, false) })
        : t("Fichier pas encore enregistré sur DowsonBost"),
    },
  ];
  const name = choices.find(({ value }) => value === chosen)?.label ?? "";
  return (
    <div className="confirm self-apply">
      <AvailabilityNotice resultId={resultId} />
      <Field label={t("Avec quel CV voulez-vous postuler ?")} group>
        <div className="cv-models">
          {choices.map(({ value, label, hint }) => (
            <label key={value} className="radio">
              <input
                type="radio"
                name={id}
                checked={chosen === value}
                disabled={!available[value] || done.isPending}
                onChange={() => {
                  setPicked(value);
                  download.reset();
                }}
              />
              <span>
                {label}
                <span className="muted small cv-model-hint">{hint}</span>
              </span>
            </label>
          ))}
        </div>
      </Field>
      {(!available.adapted && onPrepare) || file.data === null ? (
        <div className="row">
          {!available.adapted && onPrepare ? (
            <Button type="button" variant="secondary" onClick={onPrepare}>
              {t("Préparer le CV adapté")}
            </Button>
          ) : null}
          {file.data === null ? <UploadCv label={t("Joindre mon CV")} /> : null}
        </div>
      ) : null}
      <p>{t("Téléchargez ce CV, puis joignez-le vous-même sur le site de l'offre : DowsonBost ne peut pas l'y déposer.")}</p>
      <div className="row">
        <Button type="button" busy={download.isPending} disabled={!chosen} onClick={() => chosen && download.mutate(chosen)}>
          {t("1. Télécharger ce CV")}
        </Button>
        <a className="btn btn-primary" href={link} target="_blank" rel="noopener noreferrer" onClick={() => setVisited(true)}>
          {t("2. Ouvrir le site de l'offre")}
        </a>
        <Button type="button" variant="secondary" onClick={onClose}>
          {t("Fermer")}
        </Button>
      </div>
      {download.isSuccess ? <Alert kind="success">{t("CV téléchargé : {name}.", { name })}</Alert> : null}
      {visited ? (
        <div className="self-apply-done">
          <p>
            {chosen
              ? rich("Avez-vous envoyé votre candidature avec ce CV : {name} ?", { name: <strong>{name}</strong> })
              : t("Avez-vous envoyé votre candidature ?")}
          </p>
          <Button type="button" busy={done.isPending} onClick={() => done.mutate()}>
            {t("Oui, j'ai postulé")}
          </Button>
        </div>
      ) : null}
      <Alert>{failure instanceof Error ? failure.message : ""}</Alert>
    </div>
  );
}
