import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import type { Application } from "../api/company";
import { post } from "../api/client";
import { t } from "../i18n";
import { Alert, Button } from "./ui";

/** Same number on the server: MAX_REJECTED_TOGETHER. */
export const MAX_TOGETHER = 100;

export const canReject = ({ status }: Application) => status !== "hired" && status !== "rejected";

const hasInterview = ({ interview }: Application) => interview?.status === "proposed" || interview?.status === "accepted";

interface Props {
  offerId: number;
  /** Those on the screen. */
  applications: Application[];
  chosen: number[] | null;
  onChange: (chosen: number[] | null) => void;
}

/** Rejects several applications at once. Each candidate gets an e-mail, so the names are shown before. */
export function RejectApplications({ offerId, applications, chosen, onChange }: Props) {
  const queryClient = useQueryClient();
  // The choice that is being confirmed: ticking another box closes the question.
  const [asked, setAsked] = useState<number[] | null>(null);
  const reject = useMutation({
    mutationFn: (ids: number[]) => post<{ rejected: number }>(`/company/offers/${offerId}/reject`, { application_ids: ids }),
    onSuccess: async () => {
      onChange(null);
      await queryClient.invalidateQueries({ queryKey: ["company"] });
    },
  });
  const possible = applications.filter(canReject);

  if (!chosen) {
    return (
      <div className="stack reject-bar">
        <Alert kind="success">
          {reject.data ? t("Candidatures refusées : {count}. Chaque candidat est prévenu par e-mail.", { count: reject.data.rejected }) : ""}
        </Alert>
        {possible.length > 1 ? (
          <div>
            <Button
              type="button"
              variant="secondary"
              onClick={() => {
                reject.reset();
                setAsked(null);
                onChange([]);
              }}
            >
              {t("Refuser plusieurs candidatures")}
            </Button>
          </div>
        ) : null}
      </div>
    );
  }

  const selected = possible.filter((application) => chosen.includes(application.id));
  // The best scores come first: beyond the limit, the last ones are taken.
  const all = possible.slice(-MAX_TOGETHER);
  const confirming = asked === chosen && selected.length > 0;
  return (
    <div className="confirm stack reject-bar reject-choice">
      {confirming ? (
        <>
          <p>
            <strong>{t("Refuser ces candidatures ? ({count})", { count: selected.length })}</strong>
          </p>
          <p className="reject-names">{selected.map((application) => application.name).join(", ")}</p>
          <p>{t("Chaque candidat reçoit aussitôt un e-mail. Un e-mail envoyé ne peut pas être repris.")}</p>
          {selected.some(hasInterview) ? <p>{t("Les entretiens prévus avec ces candidats sont annulés.")}</p> : null}
        </>
      ) : (
        <p>{t("Cochez les candidatures à refuser. Rien n'est envoyé avant votre confirmation.")}</p>
      )}
      <div className="row">
        {confirming ? (
          <>
            <Button type="button" variant="danger" busy={reject.isPending} onClick={() => reject.mutate(selected.map((application) => application.id))}>
              {t("Refuser et prévenir les candidats")}
            </Button>
            <Button type="button" variant="secondary" disabled={reject.isPending} onClick={() => setAsked(null)}>
              {t("Revenir au choix")}
            </Button>
          </>
        ) : (
          <>
            <Button type="button" variant="danger" disabled={selected.length === 0} onClick={() => setAsked(chosen)}>
              {t("Refuser la sélection ({count})", { count: selected.length })}
            </Button>
            <Button type="button" variant="secondary" disabled={all.length === 0} onClick={() => onChange(selected.length === all.length ? [] : all.map((application) => application.id))}>
              {selected.length === all.length && all.length > 0 ? t("Tout décocher") : t("Tout cocher ({count})", { count: all.length })}
            </Button>
            <Button type="button" variant="secondary" onClick={() => onChange(null)}>
              {t("Annuler")}
            </Button>
          </>
        )}
      </div>
      <Alert>{reject.error instanceof Error ? reject.error.message : ""}</Alert>
    </div>
  );
}
