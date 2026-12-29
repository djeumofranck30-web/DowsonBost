import { useQuery } from "@tanstack/react-query";
import { useEffect } from "react";
import { Link, useParams } from "react-router-dom";
import { ApiError, get } from "../api/client";
import { companyPath, offerPath, useOfferView, type OfferPageData } from "../api/company";
import { useAuth } from "../auth/AuthContext";
import { AbroadTag } from "../components/OpenAbroad";
import { Accommodations } from "../components/Accessibility";
import { ShareButton } from "../components/CompanyPublic";
import { Empty } from "../components/Empty";
import { placeLine, Requirements } from "../components/Match";
import { ContractTag } from "../components/OfferTags";
import { OpeningsTag } from "../components/Openings";
import { OfferAction } from "../components/OfferAction";
import { OfferBanner } from "../components/OfferImage";
import { ReportButton } from "../components/ReportButton";
import { Alert, Card, Loading } from "../components/ui";
import { VisitorFrame } from "../components/VisitorFrame";
import { t } from "../i18n";
import { formatDate } from "../lib/format";
import { forgetReturn, returnLater } from "../lib/returnTo";

/** One offer, readable by everybody. The server writes its text for Google in the same address (services/offer_pages.py). */
export function PublicOfferPage() {
  const { user } = useAuth();
  const id = parseInt(useParams().id ?? "", 10) || 0;
  const { data, error } = useQuery({
    queryKey: ["public-offer", id],
    queryFn: () => get<OfferPageData>(`/public-offers/${id}`),
  });
  useOfferView(id, Boolean(data));
  const title = data ? `${data.offer.title} · ${data.company.name}` : "";
  useEffect(() => void window.scrollTo?.(0, 0), [id]);
  useEffect(() => {
    if (user) forgetReturn();
  }, [user]);

  if (error instanceof ApiError && error.status === 404) {
    return (
      <Empty picture="offers" title={t("Cette offre n'est plus en ligne.")}>
        <Link className="btn btn-primary" to="/">
          {t("Accueil")}
        </Link>
      </Empty>
    );
  }
  if (error) return <Alert>{error instanceof Error ? error.message : t("Chargement impossible.")}</Alert>;
  if (!data) return <Loading />;
  const { offer, company } = data;
  return (
    <div className="page">
      <article className="job">
        <OfferBanner offer={offer} company={company} whole />
        <div className="job-main">
          <h1 data-title={title}>{offer.title}</h1>
          <p className="muted">
            <Link to={companyPath(company)}>{company.name}</Link> · {placeLine({ ...offer, contract_type: "" })}
          </p>
          <div className="chips">
            <ContractTag contract={offer.contract_type} />
            <OpeningsTag count={offer.openings} />
            {offer.open_abroad ? <AbroadTag /> : null}
          </div>
        </div>
        <div className="row links">
          <OfferAction offer={offer} owner={user?.account_type === "company" && user.id === company.id} />
          {user ? null : (
            <Link to="/connexion" onClick={() => returnLater(offerPath(offer))}>
              {t("J'ai déjà un compte")}
            </Link>
          )}
          <ShareButton path={offerPath(offer)} title={title} />
        </div>
      </article>
      <Card title={t("Le poste")}>
        <p className="pre">{offer.description}</p>
      </Card>
      <Card title={t("Ce que l'entreprise demande")}>
        <Requirements offer={offer} />
      </Card>
      {offer.accommodations?.length ? (
        <Card title={t("Accueil des personnes handicapées")}>
          <Accommodations names={offer.accommodations} />
        </Card>
      ) : null}
      <Card title={t("L'entreprise")}>
        <div className="stack">
          <p className="muted">{[t(company.sector), t("{size} salariés", { size: company.size }), company.city].filter(Boolean).join(" · ")}</p>
          {company.description ? <p className="pre">{company.description}</p> : null}
          <p>
            <Link to={companyPath(company)}>{t("Voir la page de l'entreprise")}</Link>
          </p>
        </div>
      </Card>
      <p className="muted small">
        {t("publiée le {date}", { date: formatDate(offer.published_at, false) })}
        {offer.closes_on ? ` · ${t("à pourvoir avant le {date}", { date: formatDate(offer.closes_on, false) })}` : ""}
      </p>
      {user?.id === company.id ? null : <ReportButton kind="offer" id={offer.id} />}
    </div>
  );
}

/** The same page for a visitor who is not signed in. */
export function VisitorOfferPage() {
  return (
    <VisitorFrame>
      <PublicOfferPage />
    </VisitorFrame>
  );
}
