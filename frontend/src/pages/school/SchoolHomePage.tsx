import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { post, put } from "../../api/client";
import { invitationPath, useSchoolHome, useSchoolWeek, WEEK, type SchoolHome, type SchoolWeek } from "../../api/school";
import { Empty } from "../../components/Empty";
import { Icon } from "../../components/Icon";
import { FirstSteps, type FirstStep } from "../../components/FirstSteps";
import { Hero } from "../../components/Hero";
import { RecommendInvite } from "../../components/Recommend";
import { SiteReviewPrompt } from "../../components/SiteReview";
import { Stats } from "../../components/Stats";
import { Alert, Button, Card, Checkbox, FoldCard, Loading, TextInput } from "../../components/ui";
import { useAuth } from "../../auth/AuthContext";
import { t } from "../../i18n";
import { isSchoolOwner } from "./SchoolTeamCard";
import { SchoolDomains, SchoolRequests } from "./SchoolEntry";
import { RefusalReason } from "../company/CompanyHomePage";

export function SchoolNotice({ status, reason }: { status: string; reason: string }) {
  if (status === "approved") return null;
  return (
    <Alert kind={status === "pending" ? "info" : "error"}>
      {status === "pending"
        ? t("Votre compte attend la validation de l'administrateur. Votre lien d'invitation apparaîtra ici dès la validation.")
        : t("Votre compte n'a pas été validé. Corrigez les informations de l'école pour une nouvelle vérification.")}{" "}
      {status === "refused" ? (
        <>
          <Link to="/profil">{t("Corriger")}</Link> ·{" "}
        </>
      ) : null}
      <Link to="/support">{t("Écrire à l'administrateur")}</Link>
      {status === "refused" ? <RefusalReason text={reason} /> : null}
    </Alert>
  );
}

function InvitationCard({ home }: { home: SchoolHome }) {
  const { code } = home;
  const queryClient = useQueryClient();
  const [copied, setCopied] = useState(false);
  const [renewing, setRenewing] = useState(false);
  const owner = isSchoolOwner(useAuth().user);
  const link = `${window.location.origin}${invitationPath(code)}`;
  useEffect(() => {
    if (!copied) return;
    const timer = setTimeout(() => setCopied(false), 2500);
    return () => clearTimeout(timer);
  }, [copied]);
  const renew = useMutation({
    mutationFn: () => post<{ code: string }>("/school/link"),
    onSuccess: async () => {
      await queryClient.invalidateQueries({ queryKey: ["school"] });
      setRenewing(false);
    },
  });
  return (
    <FoldCard title={t("Inviter vos élèves")} summary={t("Votre lien à envoyer")} open={home.students === 0}>
      <div className="stack">
        <p>{t("Envoyez ce lien à vos élèves, par e-mail ou dans votre groupe de classe. Chacun crée son compte et donne son accord.")}</p>
        <div className="invite-link">
          <TextInput readOnly aria-label={t("Lien d'invitation")} value={link} onFocus={(event) => event.target.select()} />
          <Button
            type="button"
            onClick={() => {
              // Refused by some browsers: the link is still in the field, to copy by hand.
              navigator.clipboard?.writeText(link).then(() => setCopied(true), () => undefined);
            }}
          >
            <span aria-live="polite">{copied ? t("Lien copié") : t("Copier le lien")}</span>
          </Button>
        </div>
        <SchoolDomains domains={home.domains} suggested_domain={home.suggested_domain} />
        {renewing ? (
          <div className="stack">
            <p>{t("L'ancien lien ne marchera plus. Les élèves déjà inscrits restent dans votre espace.")}</p>
            <div className="row">
              <Button type="button" busy={renew.isPending} onClick={() => renew.mutate()}>
                {t("Changer le lien")}
              </Button>
              <Button type="button" variant="secondary" onClick={() => setRenewing(false)}>
                {t("Annuler")}
              </Button>
            </div>
          </div>
        ) : owner ? (
          <div>
            <button type="button" className="link-button" onClick={() => setRenewing(true)}>
              {t("Le lien circule trop ? Changez-le")}
            </button>
          </div>
        ) : null}
        <Alert>{renew.error instanceof Error ? renew.error.message : ""}</Alert>
      </div>
    </FoldCard>
  );
}

/** A reason to come back: what changed in seven days, and the offers to send. */
function WeekCard() {
  const queryClient = useQueryClient();
  const { data } = useSchoolWeek();
  const save = useMutation({
    mutationFn: (summary: boolean) => put<{ summary: boolean }>("/school/week", { summary }),
    onSuccess: (change) => queryClient.setQueryData<SchoolWeek>(WEEK, (old) => old && { ...old, ...change }),
  });
  if (!data) return null;
  const { region, joined, found, offers, followers, proposals, abroad, help, visits } = data;
  const search = new URLSearchParams({ days: "7", ...(region && !abroad ? { place: region } : {}) });
  return (
    <Card title={t("Cette semaine")}>
      <div className="stack">
        <ul className="week-tasks">
          {help ? (
            <li>
              <Icon name="bell" />
              <strong>{t("Élèves qui ont besoin d'aide : {count}", { count: help })}</strong>
              <Link className="btn btn-primary btn-small" to="/eleves">
                {t("Voir ces élèves")}
              </Link>
            </li>
          ) : null}
          {visits ? (
            <li>
              <Icon name="calendar" />
              <strong>{t("Visites en retard ou sans compte rendu : {count}", { count: visits })}</strong>
              <Link className="btn btn-primary btn-small" to="/eleves">
                {t("Voir les visites")}
              </Link>
            </li>
          ) : null}
          {proposals ? (
            <li>
              <Icon name="building" />
              <strong>{t("Offres que des entreprises vous proposent : {count}", { count: proposals })}</strong>
              <Link className="btn btn-primary btn-small" to="/offres">
                {t("Voir ces offres")}
              </Link>
            </li>
          ) : null}
          <li>
            <Icon name="briefcase" />
            <div>
              <strong>{t("Nouvelles offres pour vos élèves : {count}", { count: offers })}</strong>
              {region ? <span className="muted small">{t(region)}</span> : null}
            </div>
            <Link className="btn btn-primary btn-small" to={offers ? `/offres?${search}` : "/offres"}>
              {offers ? t("Envoyer à mes élèves") : t("Voir toutes les offres")}
            </Link>
          </li>
          {joined ? (
            <li>
              <Icon name="user" />
              <strong>{t("Nouveaux élèves inscrits : {count}", { count: joined })}</strong>
            </li>
          ) : null}
          {found ? (
            <li>
              <Icon name="graduate" />
              <strong>{t("Élèves qui ont trouvé un contrat : {count}", { count: found })}</strong>
            </li>
          ) : null}
          {followers ? (
            <li>
              <Icon name="bookmark" />
              <strong>{t("Nouveaux abonnés : {count}", { count: followers })}</strong>
            </li>
          ) : null}
        </ul>
        {data.email ? (
          <Checkbox
            label={t("M'envoyer un résumé le lundi matin par e-mail, seulement s'il y a du nouveau")}
            checked={data.summary}
            busy={save.isPending}
            onChange={(event) => save.mutate(event.target.checked)}
          />
        ) : null}
        <Alert>{save.error instanceof Error ? save.error.message : ""}</Alert>
      </div>
    </Card>
  );
}

const NAMES_SHOWN = 5;

/** The first names only: groups, invitations by name and follow-up are on their own page. */
function StudentsCard({ home }: { home: SchoolHome }) {
  const hidden = home.students - home.named.length;
  const [all, setAll] = useState(false);
  return (
    <Card
      title={t("Vos élèves")}
      actions={
        <Link className="btn btn-secondary btn-small" to="/eleves">
          {t("Ouvrir la page des élèves")}
        </Link>
      }
    >
      {home.students === 0 ? (
        <Empty picture="people" title={t("Aucun élève pour le moment.")}>
          <p className="muted">{t("Ils apparaîtront ici dès qu'ils ouvriront votre lien et donneront leur accord.")}</p>
        </Empty>
      ) : (
        <div className="stack">
          {home.named.length > 0 ? (
            <ul className="team students">
              {(all ? home.named : home.named.slice(0, NAMES_SHOWN)).map((student) => (
                <li className="app-row" key={student.id}>
                  <h3>{student.name}</h3>
                  <span className={`tag tag-flat ${student.found ? "" : "tag-warn"}`}>{student.found ? t("A trouvé") : t("Cherche encore")}</span>
                </li>
              ))}
            </ul>
          ) : null}
          {!all && home.named.length > NAMES_SHOWN ? (
            <div>
              <button type="button" className="link-button" onClick={() => setAll(true)}>
                {t("Voir les {count} élèves", { count: home.named.length })}
              </button>
            </div>
          ) : null}
          {hidden > 0 ? (
            <p className="muted">
              {hidden === 1
                ? t("1 élève est compté sans montrer son nom.")
                : t("{count} élèves sont comptés sans montrer leur nom.", { count: hidden })}
            </p>
          ) : null}
          <p className="muted small">{t("Vous ne voyez ni les CV, ni les candidatures : chaque élève décide de ce qu'il montre.")}</p>
        </div>
      )}
    </Card>
  );
}

function schoolSteps({ school, students, shared }: SchoolHome): FirstStep[] {
  return [
    {
      icon: "send",
      title: t("Envoyez votre lien à vos élèves"),
      why: t("Copiez-le plus bas sur cette page. Ce pas est fait dès qu'un élève s'inscrit."),
      done: students > 0,
    },
    {
      icon: "briefcase",
      title: t("Envoyez-leur une première offre"),
      why: t("Choisissez un stage, une alternance ou un emploi près de chez vous."),
      done: shared,
      link: { to: "/offres", label: t("Voir les offres") },
    },
    {
      icon: "building",
      title: t("Montrez votre école"),
      why: t("Votre page publique présente vos formations aux familles et aux entreprises. Vous choisissez de la montrer ou non."),
      done: Boolean(school.page_online && school.description),
      link: { to: "/profil?onglet=page", label: t("Préparer ma page") },
    },
  ];
}

export function SchoolHomePage() {
  const { data, isLoading, error } = useSchoolHome();
  if (isLoading) return <Loading />;
  if (!data) return <Alert>{error instanceof Error ? error.message : t("Chargement impossible.")}</Alert>;
  const rate = data.students ? Math.round((data.found / data.students) * 100) : 0;
  return (
    <div className="page">
      <Hero title={data.school.name} text={t("Stage, alternance ou emploi : suivez vos élèves jusqu'à leur contrat.")} />
      <SchoolNotice status={data.school.status} reason={data.school.refusal_reason} />
      {data.students > 0 ? (
        <Stats
          items={[
            { icon: "user", value: data.students, label: t("élèves inscrits") },
            { icon: "graduate", value: data.found, label: t("ont trouvé un contrat") },
            { icon: "search", value: data.students - data.found, label: t("cherchent encore") },
            { icon: "trend", value: rate, label: t("de vos élèves ont trouvé"), format: (n) => `${n} %` },
          ]}
        />
      ) : null}
      {data.code ? (
        <>
          <FirstSteps account={data.school.user_id} steps={schoolSteps(data)} />
          <SchoolRequests requests={data.requests} />
          <WeekCard />
          <InvitationCard home={data} />
          <StudentsCard home={data} />
          <SiteReviewPrompt />
          <RecommendInvite />
        </>
      ) : null}
    </div>
  );
}
