import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useId, useState, type FormEvent } from "react";
import { Link, useParams } from "react-router-dom";
import { companyPath, useMatchingOffers, useOfferView, type MatchingOffer } from "../api/company";
import { get, post } from "../api/client";
import { Accommodations } from "../components/Accessibility";
import { BackToOffer, CvForOffer } from "../components/BackToOffer";
import { Collapse } from "../components/Collapse";
import { MyCvFile } from "../components/CvFile";
import { Empty } from "../components/Empty";
import { MatchSummary, placeLine, Requirements } from "../components/Match";
import { OfferBanner } from "../components/OfferImage";
import { OfferTags } from "../components/OfferTags";
import { ReportButton } from "../components/ReportButton";
import { SaveOffer } from "../components/SaveOffer";
import { ScoreBadge } from "../components/Score";
import { WorkPermit } from "../components/OpenAbroad";
import { QuestionFields } from "../components/SkillsTest";
import { Alert, Button, Field, Loading, TextArea } from "../components/ui";
import { t } from "../i18n";
import { celebrate, sendPlane } from "../lib/confetti";
import { formatDate } from "../lib/format";
import { OffersSwitch } from "./AllOffersPage";

function OfferCard({ offer, open: startOpen = false }: { offer: MatchingOffer; open?: boolean }) {
  const queryClient = useQueryClient();
  const [open, setOpen] = useState(startOpen);
  const title = useId();
  // Alone on its page, the offer gives it its title.
  const [Title, Part] = startOpen ? (["h1", "h2"] as const) : (["h3", "h3"] as const);
  const [confirming, setConfirming] = useState(false);
  const [message, setMessage] = useState("");
  const [answers, setAnswers] = useState<Record<string, string>>({});
  // The list does not carry the questions: they are read when the form opens.
  const asked = useQuery({
    queryKey: ["company-offers", String(offer.id)],
    queryFn: () => get<MatchingOffer>(`/company-offers/${offer.id}`),
    enabled: confirming && !offer.questions,
  });
  const { questions, test } = offer.questions ? offer : (asked.data ?? {});
  const apply = useMutation({
    mutationFn: () => post(`/company-offers/${offer.id}/apply`, { message, review: refused, answers }),
    onSuccess: () => {
      sendPlane();
      celebrate();
      setConfirming(false);
      for (const key of [["company-applications"], ["control-center"], ["workspace"]]) queryClient.invalidateQueries({ queryKey: key });
      return queryClient.invalidateQueries({ queryKey: ["company-offers"] });
    },
  });
  useOfferView(offer.id, open || confirming);
  const applied = Boolean(offer.application_status);
  const refused = offer.can_apply === false && !applied;
  const { company } = offer;
  return (
    <article className="job" aria-labelledby={title} data-voice={startOpen ? "offer" : undefined}>
      <OfferBanner offer={offer} company={company} whole={open} />
      <div className="job-head">
        <ScoreBadge score={offer.match.score} />
        <div className="job-main">
          <Title data-title={startOpen ? `${offer.title} · ${company.name}` : undefined}>
            <span id={title}>{offer.title}</span>
            {offer.invited && !offer.application_status ? <span className="tag">{t("Vous êtes invité à postuler")}</span> : null}
          </Title>
          <p className="muted">
            <Link to={companyPath(company)}>{company.name}</Link> · {placeLine({ ...offer, contract_type: "" })}
          </p>
          <OfferTags offer={offer} accessible={Boolean(offer.accommodations?.length)} place={[offer.city, t(offer.country)].filter(Boolean).join(", ")} />
        </div>
      </div>
      <div className="row links">
        <button type="button" className="link-button" aria-describedby={title} aria-expanded={open} onClick={() => setOpen((v) => !v)}>
          {open ? t("Masquer le détail") : t("Voir le détail")}
        </button>
        {applied ? (
          <>
            <Link className="tag" to="/candidatures">
              {t("Candidature envoyée")}
            </Link>
            <Link to={`/simulation?offre=${offer.id}`}>{t("M'entraîner avec une simulation")}</Link>
          </>
        ) : refused ? null : (
          <Button type="button" className="btn btn-primary btn-small" aria-describedby={title} onClick={() => setConfirming(true)}>
            {t("Postuler")}
          </Button>
        )}
        {applied ? null : <SaveOffer offer={offer} />}
      </div>
      {refused && offer.profile_ready === false ? (
        <Alert kind="info">
          {t("Complétez votre profil pour savoir si vous pouvez postuler.")} <CvForOffer path={`/offres/${offer.id}`} title={offer.title} />
        </Alert>
      ) : refused ? (
        <Alert kind="info">
          {t("L'entreprise demande des critères que votre profil ne montre pas encore. S'il manque quelque chose, ajoutez-le :")} <Link to="/profil?onglet=parcours">{t("Compléter mon profil")}</Link>
          <p>
            {t("Ce score est un calcul. Vous pouvez demander qu'une personne de l'entreprise lise quand même votre dossier.")}{" "}
            <button type="button" className="link-button" onClick={() => setConfirming(true)}>
              {t("Demander un avis humain")}
            </button>
          </p>
        </Alert>
      ) : null}
      {confirming && !applied ? (
        <form
          className="confirm stack"
          onSubmit={(event: FormEvent) => {
            event.preventDefault();
            apply.mutate();
          }}
        >
          <p>
            {t("{company} recevra votre nom, votre e-mail, votre téléphone, votre parcours, votre CV et votre score. Vous pourrez retirer votre candidature.", {
              company: company.name,
            })}
          </p>
          <MyCvFile />
          <WorkPermit country={offer.country} value={answers.work_permit ?? ""} onChange={(work_permit) => setAnswers({ ...answers, work_permit })} />
          {questions ? <QuestionFields questions={questions} value={answers} onChange={setAnswers} /> : asked.isLoading ? <Loading rows={1} /> : null}
          {test?.questions ? <p className="muted small">{t("Un court test de compétences suit la candidature : {count} questions, quand vous voulez.", { count: test.questions })}</p> : null}
          <Field label={t("Message à l'entreprise")} hint={t("Facultatif : pourquoi ce poste, votre date de disponibilité.")}>
            <TextArea rows={4} maxLength={2000} value={message} onChange={(e) => setMessage(e.target.value)} />
          </Field>
          <div className="row">
            <Button type="submit" busy={apply.isPending} disabled={!questions}>
              {t("Envoyer ma candidature")}
            </Button>
            <Button type="button" variant="secondary" onClick={() => setConfirming(false)}>
              {t("Annuler")}
            </Button>
          </div>
        </form>
      ) : null}
      <Alert>{[asked.error, apply.error].map((error) => (error instanceof Error ? error.message : "")).join("")}</Alert>
      <Collapse open={open}>
        <div className="detail stack">
          <div>
            <Part>{t("Votre correspondance")}</Part>
            <MatchSummary match={offer.match} />
          </div>
          <div>
            <Part>{t("Le poste")}</Part>
            <p className="pre">{offer.description}</p>
          </div>
          <div>
            <Part>{t("Ce que l'entreprise demande")}</Part>
            <Requirements offer={offer} />
          </div>
          {offer.accommodations?.length ? (
            <div>
              <Part>{t("Accueil des personnes handicapées")}</Part>
              <Accommodations names={offer.accommodations} />
            </div>
          ) : null}
          <div>
            <Part>{company.name}</Part>
            <p className="muted small">{[t(company.sector), t("{size} salariés", { size: company.size }), company.city].join(" · ")}</p>
            {company.description ? <p className="pre">{company.description}</p> : null}
            {company.website ? (
              <a href={company.website} target="_blank" rel="noopener noreferrer">
                {t("Site de l'entreprise")}
              </a>
            ) : null}
            <p>
              <Link to={companyPath(company)}>{t("Voir la page de l'entreprise")}</Link>
            </p>
          </div>
          <p className="muted small">
            {t("publiée le {date}", { date: formatDate(offer.published_at, false) })}
            {offer.closes_on ? ` · ${t("à pourvoir avant le {date}", { date: formatDate(offer.closes_on, false) })}` : ""}
          </p>
          <ReportButton kind="offer" id={offer.id} />
        </div>
      </Collapse>
    </article>
  );
}

/** Offers posted on DowsonBost that match the candidate. */
export function MatchingOffersPage() {
  const { data, isLoading, error } = useMatchingOffers();
  if (isLoading) return <Loading />;
  return (
    <div className="page">
      <h1 data-voice="title">{t("Offres des entreprises")}</h1>
      <OffersSwitch />
      <p className="muted">{t("Postes déposés directement sur DowsonBost, classés selon votre profil.")}</p>
      <p className="row links">
        {data?.applications.length ? <Link to="/candidatures">{t("Mes candidatures auprès des entreprises")}</Link> : null}
        <Link to="/alertes">{t("Régler mes alertes")}</Link>
        <Link to="/profil?onglet=recherche#visibilite">{t("Être trouvé par les entreprises")}</Link>
      </p>
      <Alert>{error instanceof Error ? error.message : ""}</Alert>
      {data && !data.profile_ready ? (
        <Alert kind="info">
          {t("Votre profil est encore vide, vos scores sont donc trop bas.")} <Link to="/analyse">{t("Analyser mon CV")}</Link>
        </Alert>
      ) : null}
      {data?.offers.length ? <h2 className="sr-only">{t("Offres")}</h2> : null}
      <div className="jobs" data-voice={data?.offers.length ? "offers" : undefined}>
        {data?.offers.map((offer) => <OfferCard key={offer.id} offer={offer} />)}
        {data?.offers.length === 0 ? (
          <Empty picture="offers" title={t("Aucune offre ne correspond à votre profil pour le moment.")}>
            <p className="muted">{t("Ajoutez vos compétences et vos langues : plus d'offres pourront vous correspondre.")}</p>
            <Link className="btn btn-primary" to="/profil?onglet=parcours">
              {t("Compléter mon profil")}
            </Link>
            <Link to="/emplois">{t("Voir toutes les offres")}</Link>
          </Empty>
        ) : null}
      </div>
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
      <Link to="/emplois">{t("Toutes les offres des entreprises")}</Link>
      <BackToOffer />
      {isLoading ? <p className="muted">{t("Chargement…")}</p> : null}
      <Alert>{error instanceof Error ? error.message : ""}</Alert>
      {data ? <OfferCard offer={data} open /> : null}
    </div>
  );
}
