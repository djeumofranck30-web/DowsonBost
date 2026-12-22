import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { Link, useParams } from "react-router-dom";
import { APPLICATION_STATUSES, type MatchingOffer, type MatchingOffers, type MyApplication } from "../api/company";
import { del, get, post, put } from "../api/client";
import { useAuth } from "../auth/AuthContext";
import { MatchSummary, placeLine, Requirements, ScoreBadge } from "../components/Match";
import { Alert, Button, Card, Checkbox } from "../components/ui";
import { t } from "../i18n";
import { formatDate } from "../lib/format";

/** Companies only find the candidates who say yes here. */
export function VisibilityCard() {
  const { user, setUser } = useAuth();
  const change = useMutation({
    mutationFn: (visible: boolean) => put<{ visible: boolean }>("/me/visibility", { visible }),
    onSuccess: ({ visible }) => {
      if (user) setUser({ ...user, visible_to_companies: visible });
    },
  });
  const visible = Boolean(user?.visible_to_companies);
  return (
    <Card title={t("Être trouvé par les entreprises")}>
      <div className="stack">
        <Checkbox
          label={t("J'accepte que les entreprises validées voient mon profil et m'écrivent")}
          checked={visible}
          disabled={change.isPending}
          onChange={(e) => change.mutate(e.target.checked)}
        />
        <p className="muted small">
          {t("Elles voient votre prénom, l'initiale de votre nom, le métier visé, vos lieux de recherche, vos compétences et votre niveau. Jamais votre e-mail, votre téléphone ni votre CV, sauf si vous postulez. Vous pouvez changer d'avis à tout moment.")}
        </p>
        <Alert>{change.error instanceof Error ? change.error.message : ""}</Alert>
      </div>
    </Card>
  );
}

function OfferCard({ offer, open: startOpen = false }: { offer: MatchingOffer; open?: boolean }) {
  const queryClient = useQueryClient();
  const [open, setOpen] = useState(startOpen);
  const [confirming, setConfirming] = useState(false);
  const apply = useMutation({
    mutationFn: () => post(`/company-offers/${offer.id}/apply`),
    onSuccess: () => {
      setConfirming(false);
      return queryClient.invalidateQueries({ queryKey: ["company-offers"] });
    },
  });
  const applied = apply.isSuccess || Boolean(offer.application_status);
  const { company } = offer;
  return (
    <article className="job">
      <div className="job-head">
        <ScoreBadge score={offer.match.score} />
        <div className="job-main">
          <h3>{offer.title}</h3>
          <p className="muted">
            {company.name} · {placeLine(offer)}
          </p>
        </div>
      </div>
      <div className="row links">
        <button type="button" className="link-button" aria-expanded={open} onClick={() => setOpen((v) => !v)}>
          {open ? t("Masquer le détail") : t("Voir le détail")}
        </button>
        {applied ? (
          <span className="tag">{t("Candidature envoyée")}</span>
        ) : (
          <Button type="button" className="btn btn-primary btn-small" onClick={() => setConfirming(true)}>
            {t("Postuler")}
          </Button>
        )}
      </div>
      {confirming && !applied ? (
        <div className="confirm">
          <p>
            {t("{company} recevra votre nom, votre e-mail, votre téléphone, votre parcours, le texte de votre CV et votre score. Vous pourrez retirer votre candidature.", {
              company: company.name,
            })}
          </p>
          <div className="row">
            <Button type="button" busy={apply.isPending} onClick={() => apply.mutate()}>
              {t("Envoyer ma candidature")}
            </Button>
            <Button type="button" variant="secondary" onClick={() => setConfirming(false)}>
              {t("Annuler")}
            </Button>
          </div>
        </div>
      ) : null}
      <Alert>{apply.error instanceof Error ? apply.error.message : ""}</Alert>
      {open ? (
        <div className="detail stack">
          <div>
            <h3>{t("Votre correspondance")}</h3>
            <MatchSummary match={offer.match} />
          </div>
          <div>
            <h3>{t("Le poste")}</h3>
            <p className="pre">{offer.description}</p>
          </div>
          <div>
            <h3>{t("Ce que l'entreprise demande")}</h3>
            <Requirements offer={offer} />
          </div>
          <div>
            <h3>{company.name}</h3>
            <p className="muted small">{[t(company.sector), t("{size} salariés", { size: company.size }), company.city].join(" · ")}</p>
            {company.description ? <p className="pre">{company.description}</p> : null}
            {company.website ? (
              <a href={company.website} target="_blank" rel="noopener noreferrer">
                {t("Site de l'entreprise")}
              </a>
            ) : null}
          </div>
          <p className="muted small">
            {t("publiée le {date}", { date: formatDate(offer.published_at, false) })}
            {offer.closes_on ? ` · ${t("à pourvoir avant le {date}", { date: formatDate(offer.closes_on, false) })}` : ""}
          </p>
        </div>
      ) : null}
    </article>
  );
}

function ApplicationRow({ application }: { application: MyApplication }) {
  const queryClient = useQueryClient();
  const [asking, setAsking] = useState(false);
  const withdraw = useMutation({
    mutationFn: () => del(`/company-applications/${application.id}`),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ["company-offers"] }),
  });
  return (
    <div className="app-row">
      <div className="app-main">
        <h3>
          {application.title}
          <span className="tag">{t(APPLICATION_STATUSES[application.status] ?? application.status)}</span>
        </h3>
        <p className="muted small">
          {application.company} · {formatDate(application.created_at, false)}
        </p>
        <Alert>{withdraw.error instanceof Error ? withdraw.error.message : ""}</Alert>
      </div>
      <Button
        type="button"
        variant={asking ? "danger" : "secondary"}
        busy={withdraw.isPending}
        onClick={() => (asking ? withdraw.mutate() : setAsking(true))}
      >
        {asking ? t("Confirmer le retrait") : t("Retirer")}
      </Button>
    </div>
  );
}

/** Offers posted on DowsonBost that match the candidate. */
export function MatchingOffersPage() {
  const { data, isLoading, error } = useQuery({
    queryKey: ["company-offers"],
    queryFn: () => get<MatchingOffers>("/company-offers"),
  });
  if (isLoading) return <p className="muted">{t("Chargement…")}</p>;
  return (
    <div className="page">
      <h1>{t("Offres des entreprises")}</h1>
      <p className="muted">{t("Postes déposés directement sur DowsonBost, classés selon votre profil.")}</p>
      <Alert>{error instanceof Error ? error.message : ""}</Alert>
      {data && !data.profile_ready ? (
        <Alert kind="info">
          {t("Votre profil est encore vide, vos scores sont donc trop bas.")} <Link to="/analyse">{t("Analyser mon CV")}</Link>
        </Alert>
      ) : null}
      {data && data.applications.length > 0 ? (
        <Card title={t("Mes candidatures auprès des entreprises")}>
          <div className="app-list">
            {data.applications.map((application) => (
              <ApplicationRow key={application.id} application={application} />
            ))}
          </div>
        </Card>
      ) : null}
      <div className="jobs">
        {data?.offers.map((offer) => <OfferCard key={offer.id} offer={offer} />)}
        {data?.offers.length === 0 ? (
          <p className="muted">{t("Aucune offre ne correspond à votre profil pour le moment.")}</p>
        ) : null}
      </div>
      <VisibilityCard />
    </div>
  );
}

/** One offer, opened from a conversation. */
export function MatchingOfferPage() {
  const { id } = useParams();
  const { data, isLoading, error } = useQuery({
    queryKey: ["company-offers", id],
    queryFn: () => get<MatchingOffer>(`/company-offers/${id}`),
  });
  return (
    <div className="page">
      <Link to="/offres">{t("Toutes les offres des entreprises")}</Link>
      {isLoading ? <p className="muted">{t("Chargement…")}</p> : null}
      <Alert>{error instanceof Error ? error.message : ""}</Alert>
      {data ? <OfferCard offer={data} open /> : null}
    </div>
  );
}
