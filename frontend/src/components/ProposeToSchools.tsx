import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { get, post } from "../api/client";
import { t } from "../i18n";
import { Alert, Button, Card } from "./ui";

interface Reach {
  /** Not asked yet. */
  schools: number;
  proposed: number;
}

/** One click for all the schools of the country. Nothing while there are none. */
export function ProposeToSchools({ offerId }: { offerId: number }) {
  const queryClient = useQueryClient();
  const key = ["company", "schools", offerId];
  const { data } = useQuery({ queryKey: key, queryFn: () => get<Reach>(`/company/offers/${offerId}/schools`) });
  const propose = useMutation({
    mutationFn: () => post<Reach>(`/company/offers/${offerId}/schools`),
    onSuccess: (answer) => queryClient.setQueryData(key, answer),
  });
  if (!data || !(data.schools || data.proposed)) return null;
  return (
    <Card title={t("Proposer cette offre aux écoles")}>
      <div className="stack">
        {data.schools ? (
          <>
            <p>{t("Écoles et CFA du pays de l'offre à qui la proposer : {count}. Chaque école choisit de l'envoyer ou non à ses élèves.", { count: data.schools })}</p>
            <div>
              <Button type="button" busy={propose.isPending} onClick={() => propose.mutate()}>
                {t("Proposer aux écoles")}
              </Button>
            </div>
          </>
        ) : (
          <p role="status">{t("Offre proposée à {count} école(s). Vous verrez ici combien l'ont partagée avec leurs élèves.", { count: data.proposed })}</p>
        )}
        <Alert>{propose.error instanceof Error ? propose.error.message : ""}</Alert>
      </div>
    </Card>
  );
}
