import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import type { CandidateCard, CompanyOffer } from "../api/company";
import { post } from "../api/client";
import { t } from "../i18n";
import { CandidateList } from "./CandidateList";
import { Alert, Button, Field, TextArea } from "./ui";

/** The candidates who match an offer; `canInvite`: several can be ticked and invited to apply with one message. */
export function CandidatesToInvite({ offer, candidates, canInvite }: { offer: CompanyOffer; candidates: CandidateCard[]; canInvite: boolean }) {
  const queryClient = useQueryClient();
  const [chosen, setChosen] = useState<number[] | null>(null);
  const first = () => t("Bonjour {name}, votre profil correspond à notre offre « {title} ». Souhaitez-vous postuler ?", { name: "{prenom}", title: offer.title });
  const [message, setMessage] = useState(first);
  const free = candidates.filter(({ invited_offers, applied_offers }) => !invited_offers.includes(offer.id) && !applied_offers.includes(offer.id)).map(({ id }) => id);
  const selected = free.filter((id) => chosen?.includes(id));
  const send = useMutation({
    mutationFn: (candidate_ids: number[]) => post<{ invited: number[] }>(`/company/offers/${offer.id}/invite`, { candidate_ids, message }),
    onSuccess: async () => {
      setChosen(null);
      await queryClient.invalidateQueries({ queryKey: ["company"] });
    },
  });
  return (
    <>
      <div className="stack reject-bar">
        <Alert kind="success">
          {send.data && !chosen
            ? t("Invitations envoyées : {count} sur {total}. Chaque candidat invité est prévenu par e-mail.", { count: send.data.invited.length, total: send.variables.length })
            : ""}
        </Alert>
        {canInvite && !chosen && free.length > 1 ? (
          <div>
            <Button
              type="button"
              variant="secondary"
              onClick={() => {
                send.reset();
                setMessage(first());
                setChosen([]);
              }}
            >
              {t("Inviter plusieurs candidats")}
            </Button>
          </div>
        ) : null}
      </div>
      {chosen ? (
        <div className="confirm stack reject-bar">
          <p>{t("Cochez les candidats à inviter. Chacun reçoit ce message et un e-mail.")}</p>
          <Field label={t("Votre message")} hint={t("{prenom} sera remplacé par le prénom de chaque candidat.", { prenom: "{prenom}" })}>
            <TextArea rows={3} maxLength={4000} value={message} onChange={(e) => setMessage(e.target.value)} />
          </Field>
          <div className="row">
            <Button type="button" busy={send.isPending} disabled={!selected.length || !message.trim()} onClick={() => send.mutate(selected)}>
              {t("Envoyer les invitations ({count})", { count: selected.length })}
            </Button>
            <Button type="button" variant="secondary" disabled={send.isPending} onClick={() => setChosen(selected.length === free.length ? [] : free)}>
              {selected.length === free.length ? t("Tout décocher") : t("Tout cocher ({count})", { count: free.length })}
            </Button>
            <Button type="button" variant="secondary" disabled={send.isPending} onClick={() => setChosen(null)}>
              {t("Annuler")}
            </Button>
          </div>
          <Alert>{send.error instanceof Error ? send.error.message : ""}</Alert>
        </div>
      ) : null}
      <CandidateList
        candidates={candidates}
        offerId={offer.id}
        choice={({ id, name }) =>
          chosen && free.includes(id) ? (
            <input
              type="checkbox"
              className="job-choice"
              aria-label={t("Sélectionner {name}", { name })}
              checked={chosen.includes(id)}
              onChange={(e) => setChosen(e.target.checked ? [...chosen, id] : chosen.filter((one) => one !== id))}
            />
          ) : null
        }
      />
    </>
  );
}
