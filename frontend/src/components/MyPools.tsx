import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { del, get } from "../api/client";
import { t } from "../i18n";
import { formatDate } from "../lib/format";
import { Alert, Card } from "./ui";

interface Keeping {
  id: number;
  name: string;
  note: string;
  tags: string[];
  created_at: string;
}

/** Companies that keep this profile for later. Nothing when there is none. */
export function MyPools() {
  const queryClient = useQueryClient();
  const key = ["my-pools"];
  const { data } = useQuery({ queryKey: key, queryFn: () => get<{ companies: Keeping[] }>("/me/pools").then((r) => r.companies) });
  const leave = useMutation({ mutationFn: (id: number) => del(`/me/pools/${id}`), onSuccess: () => queryClient.invalidateQueries({ queryKey: key }) });
  if (!data?.length) return null;
  return (
    <Card title={t("Entreprises qui gardent votre profil")}>
      <div className="stack">
        <p className="muted small">{t("Elles pourront vous recontacter pour une prochaine offre. Vous lisez ce qu'elles ont noté, et vous pouvez vous retirer.")}</p>
        <ul className="team">
          {data.map((company) => (
            <li className="app-row" key={company.id}>
              <div className="app-main">
                <h3>{company.name}</h3>
                <p className="muted small">{[t("Depuis le {date}", { date: formatDate(company.created_at, false) }), ...company.tags].join(" · ")}</p>
                {company.note ? <p className="pre small">{company.note}</p> : null}
              </div>
              <button type="button" className="link-button" disabled={leave.isPending} aria-label={t("Me retirer du vivier de {name}", { name: company.name })} onClick={() => leave.mutate(company.id)}>
                {t("Me retirer")}
              </button>
            </li>
          ))}
        </ul>
        <Alert>{leave.error instanceof Error ? leave.error.message : ""}</Alert>
      </div>
    </Card>
  );
}
