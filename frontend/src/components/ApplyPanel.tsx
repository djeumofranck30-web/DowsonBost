import { celebrate, sendPlane } from "../lib/confetti";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useRef, useState } from "react";
import { get, post, postForFile } from "../api/client";
import type { ApplyOutcome, ApplyReadiness, FullResult, Recipient, SkillsCheck } from "../api/types";
import { downloadBlob } from "../lib/download";
import { AvailabilityNotice, useAvailability } from "./Availability";
import { CvStyle } from "./CvStyle";
import { Alert, Button, Checkbox, TextArea } from "./ui";
import { msg, rich, t } from "../i18n";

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

/** Skills of the offer that are not in the CV: only the ticked ones may be written. */
function SkillsForm(props: { check: SkillsCheck; busy: boolean; onSubmit: (confirmed: string[]) => void; onCancel: () => void }) {
  const { check, busy, onSubmit, onCancel } = props;
  const [confirmed, setConfirmed] = useState(check.confirmed);
  return (
    <div className="confirm">
      <p>
        <strong>{t("Avez-vous ces compétences ?")}</strong>
      </p>
      <p>
        {t("L'offre les demande, mais elles ne sont pas dans votre CV. Cochez seulement celles que vous avez vraiment. Les autres ne seront écrites ni dans le CV ni dans la lettre.")}
      </p>
      <div className="skill-choices">
        {check.to_confirm.map((skill) => (
          <Checkbox
            key={skill}
            label={skill}
            checked={confirmed.includes(skill)}
            onChange={(e) => setConfirmed((old) => (e.target.checked ? [...old, skill] : old.filter((s) => s !== skill)))}
          />
        ))}
      </div>
      <div className="row">
        <Button type="button" busy={busy} onClick={() => onSubmit(confirmed)}>
          {confirmed.length ? t("Continuer avec ces compétences") : t("Je n'en ai aucune, continuer")}
        </Button>
        <Button type="button" variant="secondary" disabled={busy} onClick={onCancel}>
          {t("Annuler")}
        </Button>
      </div>
    </div>
  );
}

const SOURCES: Record<string, string> = {
  listing: msg("Adresse écrite dans l'offre."),
  page: msg("Adresse trouvée sur le site de l'offre ou de l'entreprise : vérifiez qu'elle sert bien au recrutement."),
  hunter: msg("Adresse trouvée par Hunter, un annuaire d'e-mails d'entreprises : vérifiez qu'elle sert bien au recrutement."),
};

/**
 * Cover letter, adapted CV and the automatic e-mail application for one offer.
 * `auto`: writes the documents and looks for the address without being asked. Sending is always confirmed.
 */
export function ApplyPanel({ result, auto = false }: { result: FullResult; auto?: boolean }) {
  const queryClient = useQueryClient();
  const readiness = useQuery({
    queryKey: ["apply", "readiness"],
    queryFn: () => get<ApplyReadiness>("/apply/readiness"),
    staleTime: 5 * 60_000,
  });
  const [letter, setLetter] = useState(result.cover_letter_text ?? "");
  const [adapted, setAdapted] = useState(result.adapted_cv_text ?? "");
  const [checked, setChecked] = useState(Array.isArray(result.confirmed_skills));
  const [asking, setAsking] = useState(false);
  const [confirming, setConfirming] = useState(false);
  const hasDocuments = Boolean(letter.trim() || adapted.trim());

  const refresh = () => {
    for (const key of [["result", result.result_id], ["analysis-results", result.analysis_id], ["applications"], ["workspace"], ["control-center"], ["today"], ["offer-search"]]) {
      queryClient.invalidateQueries({ queryKey: key });
    }
  };

  // The offer stays in the query cache: without this, reopening it shows the old documents.
  const remember = (changes: Partial<FullResult>) =>
    queryClient.setQueryData<FullResult>(["result", result.result_id], (old) => (old ? { ...old, ...changes } : old));

  const generate = useMutation({
    mutationFn: (confirmed_skills: string[]) =>
      post<{ cover_letter_text: string; adapted_cv_text: string }>(`/results/${result.result_id}/documents/generate`, {
        confirmed_skills,
        regenerate: true,
      }),
    onSuccess: (docs, confirmed_skills) => {
      setLetter(docs.cover_letter_text);
      setAdapted(docs.adapted_cv_text);
      setChecked(true);
      setAsking(false);
      saveDocs.reset();
      remember({ ...docs, confirmed_skills });
      if (auto && readiness.data?.ready) recipient.mutate();
    },
  });
  const skills = useMutation({
    mutationFn: () => post<SkillsCheck>(`/results/${result.result_id}/skills`),
    onSuccess: (check) => (check.to_confirm.length ? setAsking(true) : generate.mutate([])),
  });
  const saveDocs = useMutation({
    mutationFn: () =>
      post(`/results/${result.result_id}/documents`, { cover_letter_text: letter, adapted_cv_text: adapted }),
    onSuccess: () => remember({ cover_letter_text: letter, adapted_cv_text: adapted }),
  });
  const alreadyApplied =
    result.application_method === "auto_email" || ["applied", "interview", "offer", "rejected"].includes(result.application_status);
  const availability = useAvailability(result.result_id, !alreadyApplied);
  const recipient = useMutation({
    mutationFn: async () => {
      // The page may have stayed open for hours.
      const [found] = await Promise.all([post<Recipient>(`/results/${result.result_id}/recipient`), availability.refetch()]);
      return found;
    },
    onSuccess: () => setConfirming(true),
  });
  const apply = useMutation({
    mutationFn: () =>
      post<ApplyOutcome>(`/results/${result.result_id}/apply`, {
        cover_letter_text: letter,
        adapted_cv_text: adapted,
        to_email: recipient.data?.email ?? "",
      }),
    onSuccess: ({ success, method }) => {
      if (success && method === "auto_email") {
        sendPlane();
        celebrate();
      }
      setConfirming(false);
      refresh();
    },
    // The address must be read again before another try.
    onError: () => setConfirming(false),
  });

  const ready = readiness.data;
  const outcome = apply.data;
  const preparing = skills.isPending || generate.isPending;
  const started = useRef(false);
  // No letter for an offer that is gone, unless the candidate asks.
  const start =
    auto && Boolean(ready?.ready) && !hasDocuments && !alreadyApplied && !availability.isPending && availability.data?.status !== "closed";
  const { mutate: readSkills } = skills;
  useEffect(() => {
    if (!start || started.current) return;
    started.current = true;
    readSkills();
  }, [start, readSkills]);
  const canSend = ready?.ready && checked && !asking && !preparing && letter.trim() && adapted.trim() && !alreadyApplied && !outcome?.success;
  const to = recipient.data;

  return (
    <div className="stack apply-panel">
      <h3>{t("Candidature")}</h3>
      {alreadyApplied ? null : <AvailabilityNotice resultId={result.result_id} />}
      {ready && !ready.llm ? (
        <Alert kind="info">{t("La génération de documents n'est pas configurée sur le serveur (clé IA manquante).")}</Alert>
      ) : null}

      {hasDocuments && !checked ? (
        <Alert kind="info">
          {t("Ces documents peuvent contenir des compétences que vous n'avez pas confirmées. Régénérez-les avant d'envoyer votre candidature.")}
        </Alert>
      ) : null}
      {hasDocuments ? (
        <>
          <DocumentEditor title={t("Lettre de motivation")} kind="letter" resultId={result.result_id} open value={letter} onChange={setLetter} />
          <DocumentEditor title={t("CV adapté à l'offre")} kind="cv" resultId={result.result_id} open value={adapted} onChange={setAdapted} />
          <details>
            <summary>{t("Modèle et aperçu du CV")}</summary>
            <CvStyle
              preview={async () =>
                (await postForFile(`/results/${result.result_id}/documents/pdf`, { kind: "cv", text: adapted, picture: true })).blob
              }
              hint={t("Ce choix vaut pour le CV et la lettre de toutes vos candidatures.")}
            />
          </details>
        </>
      ) : null}
      {asking && skills.data ? (
        <SkillsForm check={skills.data} busy={generate.isPending} onSubmit={generate.mutate} onCancel={() => setAsking(false)} />
      ) : (
        <div className="row">
          {hasDocuments ? (
            <Button type="button" variant="secondary" busy={saveDocs.isPending} onClick={() => saveDocs.mutate()}>
              {t("Enregistrer mes modifications")}
            </Button>
          ) : null}
          <Button
            type="button"
            variant="secondary"
            busy={preparing}
            disabled={ready ? !ready.llm : false}
            onClick={() => {
              setConfirming(false);
              skills.mutate();
            }}
          >
            {hasDocuments ? t("Régénérer") : t("Générer la lettre et le CV adapté")}
          </Button>
        </div>
      )}
      {auto && preparing ? (
        <p className="muted small" role="status">
          {t("DowsonBost lit l'offre, puis écrit votre lettre et votre CV adapté. Cela peut prendre une minute.")}
        </p>
      ) : null}
      {saveDocs.isSuccess ? <Alert kind="success">{t("Documents enregistrés.")}</Alert> : null}
      {[skills, generate, saveDocs].map(({ error }, index) => (
        <Alert key={index}>{error instanceof Error ? error.message : ""}</Alert>
      ))}

      {ready && !ready.ready ? (
        <Alert kind="info">
          {t("L'envoi automatique n'est pas encore configuré sur le serveur. Il manque : {missing}.", {
            missing: ready.missing.join(", "),
          })}
        </Alert>
      ) : null}
      {ready?.ready && !hasDocuments && !alreadyApplied && !(auto && (preparing || asking)) ? (
        <p className="muted small">{t("Pour postuler par e-mail, générez d'abord la lettre et le CV, puis relisez-les.")}</p>
      ) : null}
      {alreadyApplied && !outcome ? (
        <p className="muted small">{t("Vous avez déjà postulé à cette offre : DowsonBost n'envoie pas deux fois la même candidature.")}</p>
      ) : null}

      {canSend && confirming && to ? (
        <div className="confirm">
          {to.email ? (
            <>
              <p>
                {rich("Destinataire : {email}", { email: <strong>{to.email}</strong> })}
                {result.job.company ? ` (${result.job.company})` : ""}
              </p>
              {SOURCES[to.source] ? <p>{t(SOURCES[to.source])}</p> : null}
              <p>{t("Cette personne recevra la lettre et le CV affichés ci-dessus. Relisez-les : cet envoi ne peut pas être annulé.")}</p>
            </>
          ) : (
            <p>
              {t("Aucune adresse de recruteur trouvée. DowsonBost peut vous envoyer la lettre et le CV par e-mail, puis vous postulez sur le site avec « Postuler moi-même ».")}
            </p>
          )}
          {to.same_company && to.email ? (
            <p>{t("Vous avez déjà postulé dans cette entreprise : {title}.", { title: to.same_company })}</p>
          ) : null}
          <div className="row">
            <Button type="button" busy={apply.isPending} onClick={() => apply.mutate()}>
              {to.email ? t("Confirmer l'envoi") : t("Recevoir mon dossier par e-mail")}
            </Button>
            <Button type="button" variant="secondary" disabled={apply.isPending} onClick={() => setConfirming(false)}>
              {t("Annuler")}
            </Button>
          </div>
        </div>
      ) : canSend ? (
        <div>
          <Button type="button" busy={recipient.isPending} onClick={() => recipient.mutate()}>
            {t("Postuler automatiquement par e-mail")}
          </Button>
        </div>
      ) : null}

      {outcome ? <Alert kind={outcome.success ? "success" : "error"}>{outcome.message || (outcome.success ? t("Candidature envoyée.") : t("Envoi impossible."))}</Alert> : null}
      {[recipient, apply].map(({ error }, index) => (
        <Alert key={index}>{error instanceof Error ? error.message : ""}</Alert>
      ))}
    </div>
  );
}
