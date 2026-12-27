import { useMutation, useQueryClient } from "@tanstack/react-query";
import { Link } from "react-router-dom";
import { del, put } from "../api/client";
import { companyPath, useFollowedCompanies } from "../api/company";
import { useAuth } from "../auth/AuthContext";
import { t } from "../i18n";
import { returnLater } from "../lib/returnTo";
import { CompanyLogo } from "./OfferImage";
import { Alert, Button, Card } from "./ui";

function useFollowChange(companyId: number) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (follow: boolean) => (follow ? put : del)(`/me/followed-companies/${companyId}`),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["company-news"] });
      return queryClient.invalidateQueries({ queryKey: ["followed-companies"] });
    },
  });
}

/** For candidates. A visitor first creates an account, then comes back to the page. */
export function FollowButton({ company }: { company: { id: number; name: string } }) {
  const { user } = useAuth();
  const candidate = user?.account_type === "candidate";
  const { data } = useFollowedCompanies(candidate);
  const change = useFollowChange(company.id);
  if (!user) {
    return (
      <Link className="btn btn-primary" to="/inscription" onClick={() => returnLater(companyPath(company))}>
        {t("Suivre")}
      </Link>
    );
  }
  if (!candidate || !data) return null;
  const followed = data.companies.some(({ id }) => id === company.id);
  return (
    <>
      <Button
        type="button"
        variant={followed ? "secondary" : "primary"}
        busy={change.isPending}
        title={t("Vous recevez un e-mail quand cette entreprise publie une offre.")}
        onClick={() => change.mutate(!followed)}
      >
        {followed ? t("Ne plus suivre") : t("Suivre")}
      </Button>
      <Alert>{change.error instanceof Error ? change.error.message : ""}</Alert>
    </>
  );
}

function FollowedRow({ company }: { company: { id: number; name: string; logo: string; online: boolean } }) {
  const change = useFollowChange(company.id);
  return (
    <li>
      <CompanyLogo company={company} size={40} />
      {company.online ? <Link to={companyPath(company)}>{company.name}</Link> : <span className="muted">{company.name}</span>}
      <button
        type="button"
        className="link-button"
        aria-label={t("Ne plus suivre {name}", { name: company.name })}
        disabled={change.isPending}
        onClick={() => change.mutate(false)}
      >
        {t("Ne plus suivre")}
      </button>
    </li>
  );
}

/** Among the alerts: where the link at the foot of the e-mails leads. */
export function FollowedCompanies() {
  const { data } = useFollowedCompanies();
  if (!data?.companies.length) return null;
  return (
    <Card title={t("Entreprises suivies")}>
      <p className="muted small">{t("Vous recevez un e-mail quand l'une d'elles publie une offre : un par jour au maximum.")}</p>
      <ul className="followed">
        {data.companies.map((company) => (
          <FollowedRow key={company.id} company={company} />
        ))}
      </ul>
    </Card>
  );
}
