import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useState, type ReactNode } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import {
  APPLICATION_STATUSES,
  CHECK_REASONS,
  offerPath,
  offerStatus,
  useCompanyHome,
  type Application,
  type ApplicationFile,
  type CandidateCard,
  type CompanyOffer,
  type OfferStatus,
} from "../../api/company";
import { del, get, patch, post, put } from "../../api/client";
import { useReadOnly } from "../../auth/readOnly";
import { Icon } from "../../components/Icon";
import { ApplicationNotes } from "../../components/ApplicationNotes";
import { BackgroundView } from "../../components/BackgroundView";
import { WriteButton } from "../../components/CandidateList";
import { Collapse } from "../../components/Collapse";
import { ShareButton } from "../../components/CompanyPublic";
import { DownloadCv } from "../../components/CvFile";
import { Empty } from "../../components/Empty";
import { FinishOffer } from "../../components/FinishOffer";
import { GroupActions, isOpen, MAX_TOGETHER } from "../../components/GroupActions";
import { AnswersView, TestResult } from "../../components/HiringAnswers";
import { CompanyInterview } from "../../components/Interview";
import { CandidatesToInvite } from "../../components/CandidatesToInvite";
import { KeepInPool } from "../../components/KeepInPool";
import { HiringProgress } from "../../components/Openings";
import { ProposeToSchools } from "../../components/ProposeToSchools";
import { MatchSummary, placeLine, Requirements } from "../../components/Match";
import { ScoreBadge } from "../../components/Score";
import { Stats, viewRate } from "../../components/Stats";
import { Alert, Button, Card, FoldCard, Loading, Select } from "../../components/ui";
import { msg, t } from "../../i18n";
import { formatDate } from "../../lib/format";
import { StatusNotice } from "./CompanyHomePage";
import { CompareChoice, MOST_COMPARED } from "./CompareChoice";

function ApplicationDetail({ id }: { id: number }) {
  const { data, error } = useQuery({
    queryKey: ["company", "application", id],
    queryFn: () => get<ApplicationFile>(`/company/applications/${id}`),
  });
  // The server marks it read when it is opened.
  const queryClient = useQueryClient();
  const opened = Boolean(data);
  useEffect(() => {
    if (!opened) return;
    queryClient.invalidateQueries({ queryKey: ["company", "home"] });
    queryClient.invalidateQueries({ queryKey: ["company", "week"] });
    queryClient.invalidateQueries({ queryKey: ["company", "applications"] });
  }, [opened, queryClient]);
  if (error) return <Alert>{error instanceof Error ? error.message : ""}</Alert>;
  if (!data) return <Loading />;
  return (
    <div className="detail stack">
      <p>
        <a href={`mailto:${data.email}`}>{data.email}</a>
        {data.phone ? ` · ${data.phone}` : ""}
      </p>
      {data.cv_file ? (
        <div className="row">
          <DownloadCv
            path={`/company/applications/${id}/cv`}
            filename={`CV ${data.name}.${data.cv_file}`}
            label={data.cv_file === "pdf" ? t("Télécharger le CV (PDF)") : t("Télécharger le CV (Word)")}
          />
        </div>
      ) : null}
      {data.message ? (
        <div>
          <h3>{t("Message du candidat")}</h3>
          <p className="pre">{data.message}</p>
        </div>
      ) : null}
      <AnswersView answers={data.answers} />
      <TestResult test={data.test} />
      <MatchSummary match={data.match} />
      <BackgroundView value={data.background} />
      {data.cv_text.trim() ? (
        <div>
          <h3>{data.cv_file ? t("Texte du CV") : t("CV")}</h3>
          <p className="pre small">{data.cv_text}</p>
        </div>
      ) : null}
    </div>
  );
}

/** `choice`: box to tick while several applications are being chosen. */
function ApplicationCard({ application, choice }: { application: Application; choice?: ReactNode }) {
  const queryClient = useQueryClient();
  const readOnly = useReadOnly();
  const [open, setOpen] = useState(false);
  const change = useMutation({
    mutationFn: (status: string) => patch(`/company/applications/${application.id}`, { status }),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ["company"] }),
  });
  return (
    <article className="job">
      <div className="job-head">
        {choice}
        <ScoreBadge score={application.score} />
        <div className="job-main">
          <h3>
            {application.name}
            {application.seen ? null : <span className="tag">{t("À lire")}</span>}
            {application.unexpected ? (
              <span className="tag tag-warn">{t("Réponses à vérifier : {count}", { count: application.unexpected })}</span>
            ) : null}
            {application.test?.status === "done" ? (
              <span className="tag">{t("Test : {score} sur {total}", { score: application.test.score ?? 0, total: application.test.total })}</span>
            ) : null}
            {application.asked_review ? <span className="tag tag-warn">{t("Demande un avis humain")}</span> : null}
          </h3>
          <p className="muted">{t("Reçue le {date}", { date: formatDate(application.created_at, false) })}</p>
        </div>
      </div>
      <div className="row links">
        <button type="button" className="link-button" aria-expanded={open} onClick={() => setOpen((v) => !v)}>
          {open ? t("Masquer le dossier") : t("Voir le CV et les coordonnées")}
        </button>
        <WriteButton candidateId={application.candidate_id} offerId={application.offer_id} label={t("Écrire")} />
        <KeepInPool candidateId={application.candidate_id} name={application.name} />
        <div className="job-status">
          <Select
            aria-label={t("Statut de la candidature")}
            value={application.status}
            disabled={change.isPending || readOnly}
            onChange={(e) => change.mutate(e.target.value)}
          >
            {Object.entries(APPLICATION_STATUSES).map(([status, label]) => (
              <option key={status} value={status}>
                {t(label)}
              </option>
            ))}
          </Select>
        </div>
      </div>
      <Alert>{change.error instanceof Error ? change.error.message : ""}</Alert>
      <CompanyInterview application={application} />
      <ApplicationNotes application={application} />
      <Collapse open={open}>
        <ApplicationDetail id={application.id} />
      </Collapse>
    </article>
  );
}

/** Every step, with its number of applications. An empty `value` stands for all of them. */
function StepFilter({ applications, value, onChange }: { applications: Application[]; value: string; onChange: (step: string) => void }) {
  const steps = [["", msg("Toutes")], ...Object.entries(APPLICATION_STATUSES)];
  return (
    <div className="chips step-filter" role="group" aria-label={t("Trier par étape")}>
      {steps.map(([step, label]) => (
        <button
          key={step}
          type="button"
          className={`chip ${value === step ? "chip-on" : ""}`}
          aria-pressed={value === step}
          onClick={() => onChange(step)}
        >
          {t(label)} ({applications.filter((a) => !step || a.status === step).length})
        </button>
      ))}
    </div>
  );
}

/** What the schools brought. ``shared``: a school passed the offer on, so nobody yet is worth telling. */
export function FromSchools({ count, total, shared = false }: { count: number; total: number; shared?: boolean }) {
  if (!count && !shared) return null;
  return (
    <>
      <p className="row">
        <Icon name="user" />
        <strong>{count ? t("Candidatures venues d'écoles : {count} sur {total}", { count, total }) : t("Aucune candidature d'élève pour le moment.")}</strong>
      </p>
      {count ? (
        <div className="rank-track" aria-hidden="true">
          <div className="rank-bar" style={{ width: `${total ? Math.min(100, (count / total) * 100) : 0}%` }} />
        </div>
      ) : null}
    </>
  );
}

/** How the offer is doing. A dash stands for what cannot be told yet. */
function OfferStats({ offer, applications }: { offer: CompanyOffer; applications: number }) {
  const views = offer.views ?? 0;
  const days = offer.days_to_hire ?? null;
  return (
    <section aria-label={t("Statistiques de l'offre")}>
      <Stats
        items={[
          { icon: "eye", value: views, label: t("vues de l'offre") },
          { icon: "user", value: applications, label: t("candidatures reçues") },
          viewRate(applications, views),
          { icon: "clock", value: days ?? 0, label: t("entre la publication et le premier recrutement"), format: (n) => (days === null ? "–" : t("{count} j", { count: n })) },
        ]}
      />
      {offer.schools ? (
        <p className="row">
          <Icon name="graduate" />
          <strong>{offer.schools === 1 ? t("1 école a partagé cette offre avec ses élèves.") : t("{count} écoles ont partagé cette offre avec leurs élèves.", { count: offer.schools })}</strong>
        </p>
      ) : null}
      <FromSchools count={offer.from_schools ?? 0} total={applications} shared={Boolean(offer.schools)} />
    </section>
  );
}

/** One offer: the applications received, then the candidates to contact. */
export function OfferPage() {
  const { id } = useParams();
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  const status = useCompanyHome().data?.company.status;
  const readOnly = useReadOnly();
  const [step, setStep] = useState("");
  // Applications ticked to be answered together; null outside of that choice.
  const [chosen, setChosen] = useState<number[] | null>(null);
  // Applications ticked to be compared, in that order; null outside of that choice.
  const [compared, setCompared] = useState<number[] | null>(null);
  const offerQuery = useQuery({
    queryKey: ["company", "offer", id],
    queryFn: () => get<CompanyOffer>(`/company/offers/${id}`),
  });
  const applications = useQuery({
    queryKey: ["company", "applications", id],
    queryFn: () => get<{ applications: Application[] }>(`/company/offers/${id}/applications`).then((r) => r.applications),
    enabled: status === "approved",
  });
  const candidates = useQuery({
    queryKey: ["company", "candidates", id],
    queryFn: () => get<{ candidates: CandidateCard[] }>(`/company/offers/${id}/candidates`).then((r) => r.candidates),
    enabled: status === "approved",
  });
  const change = useMutation({
    mutationFn: (next: OfferStatus) => put(`/company/offers/${id}`, { ...offerQuery.data, status: next, image: undefined }),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ["company"] }),
  });
  const renew = useMutation({
    mutationFn: () => post(`/company/offers/${id}/renew`),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ["company"] }),
  });
  const remove = useMutation({
    mutationFn: () => del(`/company/offers/${id}`),
    onSuccess: async () => {
      navigate("/");
      await queryClient.invalidateQueries({ queryKey: ["company", "home"] });
    },
  });

  const offer = offerQuery.data;
  if (!offer) {
    return offerQuery.error ? (
      <Alert>{offerQuery.error instanceof Error ? offerQuery.error.message : ""}</Alert>
    ) : (
      <p className="muted">{t("Chargement…")}</p>
    );
  }
  const received = applications.data ?? [];
  const openings = offer.openings ?? 1;
  const hired = received.filter((application) => application.status === "hired").length;
  const shown = received.filter((application) => !step || application.status === step);
  const chooseStep = (next: string) => {
    setStep(next);
    setChosen((current) => current && []); // nothing stays ticked out of sight; compared candidates may be at different steps
  };
  const error = change.error ?? renew.error ?? remove.error ?? applications.error ?? candidates.error;
  return (
    <div className="page">
      <Link to="/">{t("Mes offres")}</Link>
      <h1 data-title={`${offer.title} · DowsonBost`}>
        {offer.title}
        <span className={`tag ${offer.status === "published" && !offer.expired ? "" : "tag-warn"}`}>{t(offerStatus(offer))}</span>
      </h1>
      <p className="muted">{placeLine(offer)}</p>
      <StatusNotice status={status} />
      {offer.expired ? (
        <Alert kind="info">{t("La date limite est passée : les candidats ne voient plus cette offre. Choisissez une nouvelle date pour la prolonger.")}</Alert>
      ) : null}
      {offer.auto_closes_on && status === "approved" ? (
        offer.closing_soon ? (
          <Alert kind="info">
            <p>
              {t("Cette offre n'a pas de date limite. Elle se fermera le {date}. Recrutez-vous toujours ?", {
                date: formatDate(offer.auto_closes_on, false),
              })}
            </p>
            {readOnly ? null : (
              <Button type="button" busy={renew.isPending} onClick={() => renew.mutate()}>
                {t("Garder en ligne")}
              </Button>
            )}
          </Alert>
        ) : (
          <p className="muted small">
            {t("Sans date limite, cette offre se fermera d'elle-même le {date}. Nous vous préviendrons une semaine avant.", {
              date: formatDate(offer.auto_closes_on, false),
            })}
          </p>
        )
      ) : null}
      {offer.status === "checking" ? (
        <Alert kind="info">
          <p>{t("Une personne relit cette offre avant sa mise en ligne, en général sous un jour ouvré. Voici pourquoi :")}</p>
          <ul>
            {offer.check_reasons?.map((reason) => (
              <li key={reason}>{t(CHECK_REASONS[reason] ?? reason)}</li>
            ))}
          </ul>
          <p>{t("Si vous corrigez le texte, l'offre est relue tout de suite.")}</p>
        </Alert>
      ) : null}
      {offer.status === "removed" ? (
        <Alert>
          {t("L'administrateur a retiré cette offre. Lisez ses raisons et répondez-lui dans la page Support.")}{" "}
          <Link to="/support">{t("Écrire à l'administrateur")}</Link>
        </Alert>
      ) : (
        <div className="row" data-voice="actions">
          {readOnly ? null : (
          <>
          <Link className={`btn ${offer.expired ? "btn-primary" : "btn-secondary"}`} to={`/offres/${id}/modifier`}>
            {offer.expired ? t("Prolonger") : t("Modifier")}
          </Link>
          <Link className="btn btn-secondary" to={`/offres/nouvelle?copie=${id}`}>
            {t("Dupliquer")}
          </Link>
          {["published", "checking"].includes(offer.status) ? (
            <Button type="button" variant="secondary" busy={change.isPending} onClick={() => change.mutate("closed")}>
              {t("Fermer l'offre")}
            </Button>
          ) : (
            <Button type="button" busy={change.isPending} onClick={() => change.mutate("published")}>
              {t("Publier l'offre")}
            </Button>
          )}
          {offer.status !== "published" && applications.isSuccess && received.length === 0 ? (
            <Button type="button" variant="danger" busy={remove.isPending} onClick={() => remove.mutate()}>
              {t("Supprimer")}
            </Button>
          ) : null}
          </>
          )}
          {status === "approved" && offer.status === "published" && !offer.expired ? (
            <>
              <Link className="btn btn-secondary" to={offerPath(offer)}>
                {t("Voir la page publique")}
              </Link>
              <ShareButton path={offerPath(offer)} title={offer.title} />
            </>
          ) : null}
        </div>
      )}
      <Alert>{error instanceof Error ? error.message : ""}</Alert>

      {applications.isSuccess ? <HiringProgress hired={hired} total={openings} /> : null}
      {!readOnly && status === "approved" && hired >= openings ? <FinishOffer key={offer.id} offerId={offer.id} /> : null}
      {!readOnly && status === "approved" && offer.status === "published" && !offer.expired && applications.isSuccess && hired < openings ? <ProposeToSchools key={`schools-${offer.id}`} offerId={offer.id} /> : null}
      {offer.published_at && applications.isSuccess ? <OfferStats offer={offer} applications={received.length} /> : null}

      <FoldCard title={t("L'offre")} summary={t("Description et critères")}>
        <div className="stack">
          <p className="pre">{offer.description}</p>
          <Requirements offer={offer} />
          <p className="muted small">{t("Score minimum : {score} sur 100", { score: offer.min_score })}</p>
        </div>
      </FoldCard>

      <Card title={t("Candidatures reçues ({count})", { count: received.length })} voice="applications">
        {status && status !== "approved" ? (
          <p className="muted">{t("Les candidatures s'affichent quand votre compte est validé.")}</p>
        ) : null}
        {status === "approved" && applications.isSuccess && received.length === 0 ? (
          <Empty picture="applications" title={t("Aucune candidature pour le moment.")}>
            <p className="muted">
              {offer.status !== "published"
                ? t("Publiez l'offre pour que les candidats la voient.")
                : candidates.data?.length
                  ? t("Invitez les candidats qui correspondent, plus bas sur cette page.")
                  : t("Un score minimum plus bas montre l'offre à plus de candidats.")}
            </p>
          </Empty>
        ) : null}
        {received.length > 0 ? <StepFilter applications={received} value={step} onChange={chooseStep} /> : null}
        {compared ? (
          <CompareChoice
            names={compared.map((one) => received.find((application) => application.id === one)?.name ?? "")}
            onCompare={() => navigate(`/offres/${offer.id}/comparer?${compared.map((one) => `ids=${one}`).join("&")}`)}
            onCancel={() => setCompared(null)}
          />
        ) : null}
        {received.length > 1 && !chosen && !compared ? (
          <div className="reject-bar">
            <Button type="button" variant="secondary" onClick={() => setCompared([])}>
              {t("Comparer des candidatures")}
            </Button>
          </div>
        ) : null}
        {received.length > 0 && !readOnly && !compared ? (
          <GroupActions key={offer.id} offerId={offer.id} openings={openings} hired={hired} applications={shown} chosen={chosen} onChange={setChosen} />
        ) : null}
        {received.length > 0 && shown.length === 0 ? <p className="muted">{t("Aucune candidature à cette étape.")}</p> : null}
        <div className="jobs">
          {shown.map((application) => (
            <ApplicationCard
              key={application.id}
              application={application}
              choice={
                compared ? (
                  <input
                    type="checkbox"
                    className="job-choice"
                    aria-label={t("Comparer {name}", { name: application.name })}
                    checked={compared.includes(application.id)}
                    disabled={!compared.includes(application.id) && compared.length >= MOST_COMPARED}
                    onChange={(e) => setCompared(e.target.checked ? [...compared, application.id] : compared.filter((one) => one !== application.id))}
                  />
                ) : chosen && isOpen(application) ? (
                  <input
                    type="checkbox"
                    className="job-choice"
                    aria-label={t("Sélectionner {name}", { name: application.name })}
                    checked={chosen.includes(application.id)}
                    disabled={!chosen.includes(application.id) && chosen.length >= MAX_TOGETHER}
                    onChange={(e) => setChosen(e.target.checked ? [...chosen, application.id] : chosen.filter((one) => one !== application.id))}
                  />
                ) : null
              }
            />
          ))}
        </div>
      </Card>

      {candidates.data ? (
        <Card title={t("Candidats qui correspondent ({count})", { count: candidates.data.length })} voice="candidates">
          <CandidatesToInvite key={offer.id} offer={offer} candidates={candidates.data} canInvite={!readOnly && offer.status === "published" && !offer.expired} />
        </Card>
      ) : null}
    </div>
  );
}
