import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { get, post } from "../api/client";
import type { Application, CompanyOffer } from "../api/company";
import { t } from "../i18n";
import { isOpen, MAX_TOGETHER } from "./GroupActions";
import { Alert, Button, Checkbox } from "./ui";

/**
 * Once every job of the offer is filled: closes the offer and answers the others in one go.
 * An e-mail leaves for each of them, so every name is shown before.
 */
export function FinishOffer({ offerId }: { offerId: number }) {
  const queryClient = useQueryClient();
  // Those who keep their chances; null while nothing is being prepared.
  const [kept, setKept] = useState<number[] | null>(null);
  // The same keys as the page of the offer.
  const offer = useQuery({ queryKey: ["company", "offer", String(offerId)], queryFn: () => get<CompanyOffer>(`/company/offers/${offerId}`) }).data;
  const applications = useQuery({
    queryKey: ["company", "applications", String(offerId)],
    queryFn: () => get<{ applications: Application[] }>(`/company/offers/${offerId}/applications`).then((r) => r.applications),
  }).data;
  const finish = useMutation({
    mutationFn: (ids: number[]) => post<{ rejected: number }>(`/company/offers/${offerId}/finish`, { application_ids: ids }),
    onSuccess: async () => {
      setKept(null);
      await queryClient.invalidateQueries({ queryKey: ["company"] });
    },
  });
  if (!offer || !applications) return null;
  const others = applications.filter(isOpen).slice(-MAX_TOGETHER);
  const done = finish.data ? (
    <Alert kind="success">
      {finish.data.rejected
        ? t("L'offre est fermée. Candidats prévenus par e-mail : {count}.", { count: finish.data.rejected })
        : t("L'offre est fermée.")}
    </Alert>
  ) : null;
  const openings = offer.openings ?? 1;
  if (offer.status !== "published" || applications.filter(({ status }) => status === "hired").length < openings) return done;
  const told = others.filter(({ id }) => !kept?.includes(id));

  return (
    <div className="confirm stack">
      <p>
        <strong>
          {openings > 1
            ? t("Tous les postes de l'offre « {title} » sont pourvus ({count}).", { title: offer.title, count: openings })
            : t("Le poste « {title} » est-il pourvu ?", { title: offer.title })}
        </strong>
      </p>
      {kept ? (
        <>
          {others.length ? (
            <>
              <p>{t("Ces candidats recevront une réponse négative. Décochez ceux que vous voulez garder.")}</p>
              {others.map(({ id, name }) => (
                <Checkbox
                  key={id}
                  label={name}
                  checked={!kept.includes(id)}
                  onChange={(event) => setKept(event.target.checked ? kept.filter((other) => other !== id) : [...kept, id])}
                />
              ))}
              <p>{t("Chaque candidat reçoit aussitôt un e-mail. Un e-mail envoyé ne peut pas être repris.")}</p>
            </>
          ) : (
            <p>{t("Les candidats ne verront plus cette offre.")}</p>
          )}
          <div className="row">
            <Button type="button" busy={finish.isPending} onClick={() => finish.mutate(told.map(({ id }) => id))}>
              {told.length ? t("Fermer l'offre et prévenir ({count})", { count: told.length }) : t("Fermer l'offre")}
            </Button>
            <Button type="button" variant="secondary" disabled={finish.isPending} onClick={() => setKept(null)}>
              {t("Annuler")}
            </Button>
          </div>
        </>
      ) : (
        <>
          <p>
            {others.length
              ? t("Candidats qui attendent encore une réponse : {count}. Vous pouvez tout terminer en une fois.", { count: others.length })
              : t("Aucun autre candidat n'attend de réponse. Il reste à fermer l'offre.")}
          </p>
          <div>
            <Button type="button" variant="secondary" onClick={() => setKept([])}>
              {t("Terminer ce recrutement")}
            </Button>
          </div>
        </>
      )}
      <Alert>{finish.error instanceof Error ? finish.error.message : ""}</Alert>
    </div>
  );
}
