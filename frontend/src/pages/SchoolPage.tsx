import { useQuery } from "@tanstack/react-query";
import { useEffect } from "react";
import { Link, useParams } from "react-router-dom";
import { get } from "../api/client";
import { schoolPath, type SchoolPageData } from "../api/school";
import { useAuth } from "../auth/AuthContext";
import { ShareButton } from "../components/CompanyPublic";
import { News } from "../components/CompanyShowcase";
import { FollowButton } from "../components/FollowCompany";
import { DefaultPicture } from "../components/OfferImage";
import { ReportButton } from "../components/ReportButton";
import { Alert, Card, Loading } from "../components/ui";
import { VisitorFrame } from "../components/VisitorFrame";
import { t } from "../i18n";

/** Page of a school: who it is and what it teaches. */
export function SchoolPage() {
  const { user } = useAuth();
  const id = parseInt(useParams().id ?? "", 10) || 0;
  const owner = user?.account_type === "school" && user.id === id;
  const { data, error } = useQuery({
    queryKey: ["school", "page", id, owner],
    // The school also sees its page before it is online.
    queryFn: () => get<SchoolPageData>(owner ? "/school/page" : `/schools/${id}`),
  });
  useEffect(() => void window.scrollTo?.(0, 0), [id]);
  // A school shares its link itself: search engines are asked to leave the page out.
  useEffect(() => {
    const robots = document.createElement("meta");
    robots.name = "robots";
    robots.content = "noindex";
    document.head.append(robots);
    return () => robots.remove();
  }, []);

  if (error) return <Alert>{error instanceof Error ? error.message : t("Chargement impossible.")}</Alert>;
  if (!data) return <Loading />;
  const { school, online } = data;
  return (
    <div className="page">
      {owner ? (
        <Alert kind="info">
          {online ? t("Voici votre page, telle que tout le monde la voit.") : t("Aperçu : vous seul voyez cette page tant qu'elle n'est pas en ligne.")}{" "}
          <Link to="/profil">{t("Modifier ma page")}</Link>
        </Alert>
      ) : null}
      <header className="company-top">
        <div className="company-banner">
          <DefaultPicture id={school.id} />
        </div>
        <div className="company-id">
          <div className="company-name">
            <h1>{school.name}</h1>
            <p className="muted">{[t("École ou CFA"), school.city, school.region].filter(Boolean).join(" · ")}</p>
          </div>
          <div className="row">
            {online ? <FollowButton company={school} kind="school" /> : null}
            {school.website ? (
              <a className="btn btn-secondary" href={school.website} target="_blank" rel="noopener noreferrer">
                {t("Site de l'école")}
              </a>
            ) : null}
            {online ? <ShareButton path={schoolPath(school)} title={school.name} /> : null}
          </div>
        </div>
      </header>
      {school.description ? (
        <Card title={t("L'école")}>
          <p className="pre company-about">{school.description}</p>
        </Card>
      ) : null}
      {school.trainings ? (
        <Card title={t("Formations")}>
          <p className="pre company-about">{school.trainings}</p>
        </Card>
      ) : null}
      <News posts={school.posts ?? []} canReport={!owner} />
      {user ? null : (
        <Card title={t("Vous recrutez ?")}>
          <div className="stack">
            <p>{t("Publiez vos offres sur DowsonBost : les écoles peuvent les partager avec leurs élèves.")}</p>
            <div>
              <Link className="btn btn-primary" to="/inscription-entreprise">
                {t("Créer un espace entreprise")}
              </Link>
            </div>
          </div>
        </Card>
      )}
      {owner ? null : <ReportButton kind="school" id={school.id} />}
    </div>
  );
}

/** The same page for a visitor who is not signed in. */
export function PublicSchoolPage() {
  return (
    <VisitorFrame>
      <SchoolPage />
    </VisitorFrame>
  );
}
