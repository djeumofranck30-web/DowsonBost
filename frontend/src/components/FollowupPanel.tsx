import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { get, post } from "../api/client";
import type { FollowupDraft } from "../api/types";
import { Alert, Button, TextArea } from "./ui";
import { t } from "../i18n";

/** Follow-up message for one application: reread, then sent or copied. */
export function FollowupPanel({ resultId, onClose }: { resultId: number; onClose: () => void }) {
  const queryClient = useQueryClient();
  const draft = useQuery({
    queryKey: ["followup", resultId],
    queryFn: () => get<FollowupDraft>(`/results/${resultId}/followup`),
    refetchOnWindowFocus: false, // the text may be under edition
    gcTime: 0,
  });
  const [edited, setEdited] = useState<string | null>(null);
  const [copied, setCopied] = useState("");
  const message = edited ?? draft.data?.message ?? "";

  const finish = useMutation({
    mutationFn: (send: boolean) => post(`/results/${resultId}/followup`, { message, send }),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["applications"] });
      queryClient.invalidateQueries({ queryKey: ["control-center"] });
      queryClient.invalidateQueries({ queryKey: ["today"] });
      onClose();
    },
  });

  async function copy() {
    try {
      await navigator.clipboard.writeText(message);
      setCopied(t("Message copié."));
    } catch {
      setCopied(t("Copie impossible : sélectionnez le texte à la main."));
    }
  }

  if (draft.isLoading) return <p className="muted">{t("Préparation du message…")}</p>;
  if (!draft.data) return <Alert>{draft.error instanceof Error ? draft.error.message : t("Relance impossible.")}</Alert>;
  const recipient = draft.data.to_email;

  return (
    <div className="stack followup">
      <TextArea rows={10} aria-label={t("Message de relance")} value={message} onChange={(e) => setEdited(e.target.value)} />
      <p className="muted small">
        {recipient
          ? t("Relisez le message : il partira à {recipient}, sans annulation possible.", { recipient })
          : t("Adresse du recruteur inconnue ou e-mails non configurés : copiez le message, envoyez-le vous-même, puis marquez la relance comme faite.")}
      </p>
      <div className="row">
        {recipient ? (
          <Button type="button" busy={finish.isPending} disabled={!message.trim()} onClick={() => finish.mutate(true)}>
            {t("Envoyer la relance")}
          </Button>
        ) : (
          <Button type="button" busy={finish.isPending} onClick={() => finish.mutate(false)}>
            {t("Marquer comme relancée")}
          </Button>
        )}
        <Button type="button" variant="secondary" onClick={copy}>
          {t("Copier")}
        </Button>
        <Button type="button" variant="secondary" onClick={onClose}>
          {t("Annuler")}
        </Button>
      </div>
      {copied ? <p className="muted small" role="status">{copied}</p> : null}
      <Alert>{finish.error instanceof Error ? finish.error.message : ""}</Alert>
    </div>
  );
}
