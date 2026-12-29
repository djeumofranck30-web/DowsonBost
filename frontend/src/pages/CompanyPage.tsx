import { useQuery } from "@tanstack/react-query";
import { useEffect, useState } from "react";
import { Link, useParams } from "react-router-dom";
import { companyPath, offerPath, useOfferView, usePageView, type CompanyPageData, type PostKind, type PublicOffer } from "../api/company";
import { get } from "../api/client";
import { useAuth } from "../auth/AuthContext";
import { Collapse } from "../components/Collapse";
import { PhotoGallery, ShareButton } from "../components/CompanyPublic";
import { CompanyReviews } from "../components/CompanyReviews";
import { Commitments, CompanyVideo, JobSheets, News, Testimonials } from "../components/CompanyShowcase";
import { Empty } from "../components/Empty";
import { FollowButton } from "../components/FollowCompany";
import { placeLine, Requirements } from "../components/Match";
import { ContractTag } from "../components/OfferTags";
import { OfferAction } from "../components/OfferAction";
import { CompanyLogo, DefaultPicture, imageUrl, OfferBanner } from "../components/OfferImage";
import { ReportButton } from "../components/ReportButton";
import { Alert, Card, Loading } from "../components/ui";
import { VisitorFrame } from "../components/VisitorFrame";
import { t } from "../i18n";
import { formatDate } from "../lib/format";

function OpenOffer({ offer, company, owner }: { offer: PublicOffer; company: CompanyPageData["company"]; owner: boolean }) {
  const [open, setOpen] = useState(false);
  useOfferView(offer.id, open);
  return (
    <article className="job">
      {offer.image ? <OfferBanner offer={offer} company={company} whole={open} /> : null}
      <div className="job-main">
        <h3>
          <Link to={offerPath(offer)}>{offer.title}</Link>
        </h3>
        <p className="muted">{placeLine({ ...offer, contract_type: "" })}</p>
        <ContractTag contract={offer.contract_type} />
      </div>
      <div className="row links">
        <button type="button" className="link-button" aria-expanded={open} onClick={() => setOpen((v) => !v)}>
          {open ? t("Masquer le détail") : t("Voir le détail")}
        </button>
        <OfferAction offer={offer} owner={owner} />
      </div>
      <Collapse open={open}>
        <div className="detail stack">
          <div>
            <h3>{t("Le poste")}</h3>
            <p className="pre">{offer.description}</p>
          </div>
          <div>
            <h3>{t("Ce que l'entreprise demande")}</h3>
            <Requirements offer={offer} />
          </div>
          <p className="muted small">
            {t("publiée le {date}", { date: formatDate(offer.published_at, false) })}
            {offer.closes_on ? ` · ${t("à pourvoir avant le {date}", { date: formatDate(offer.closes_on, false) })}` : ""}
          </p>
          {owner ? null : <ReportButton kind="offer" id={offer.id} />}
        </div>
      </Collapse>
    </article>
  );
}

/** Page of a company: banner, logo, presentation, photos and open offers. */
export function CompanyPage() {
  const { user } = useAuth();
  const id = parseInt(useParams().id ?? "", 10) || 0;
  const owner = user?.account_type === "company" && user.id === id;
  const { data, error } = useQuery({
    queryKey: ["company", "page", id, owner],
    // The company also sees its page before the administrator has approved it.
    queryFn: () => get<CompanyPageData>(owner ? "/company/page" : `/companies/${id}`),
  });
  usePageView(id, Boolean(data?.online));
  useEffect(() => void window.scrollTo?.(0, 0), [id]);

  if (error) return <Alert>{error instanceof Error ? error.message : t("Chargement impossible.")}</Alert>;
  if (!data) return <Loading />;
  const { company, offers, online } = data;
  const posts = (kind: PostKind) => company.posts.filter((post) => post.kind === kind);
  return (
    <div className="page">
      {owner ? (
        <Alert kind="info">
          {online ? t("Voici votre page, telle que tout le monde la voit.") : t("Aperçu : vous seul voyez cette page tant que l'administrateur n'a pas validé votre compte.")}{" "}
          <Link to="/profil">{t("Modifier ma page")}</Link>
        </Alert>
      ) : null}
      <header className="company-top" data-voice="company">
        <div className="company-banner">
          {company.banner ? <img src={imageUrl(company.banner)} alt="" /> : <DefaultPicture id={company.id} />}
        </div>
        <div className="company-id">
          <CompanyLogo company={company} size={104} />
          <div className="company-name">
            <h1>{company.name}</h1>
            <p className="muted">
              {[t(company.sector), t("{size} salariés", { size: company.size }), company.city, t(company.country)].filter(Boolean).join(" · ")}
            </p>
          </div>
          <div className="row">
            {online ? <FollowButton company={company} /> : null}
            {company.website ? (
              <a className="btn btn-secondary" href={company.website} target="_blank" rel="noopener noreferrer">
                {t("Site de l'entreprise")}
              </a>
            ) : null}
            {online ? <ShareButton path={companyPath(company)} title={company.name} /> : null}
          </div>
        </div>
      </header>
      {company.description ? (
        <Card title={t("L'entreprise")}>
          <p className="pre company-about">{company.description}</p>
        </Card>
      ) : null}
      {company.video ? <CompanyVideo key={company.video.player} video={company.video} name={company.name} /> : null}
      {company.culture ? (
        <Card title={t("Notre culture")}>
          <p className="pre company-about">{company.culture}</p>
        </Card>
      ) : null}
      <Commitments company={company} />
      {company.photos.length ? (
        <Card title={t("En photos")}>
          <PhotoGallery photos={company.photos} />
        </Card>
      ) : null}
      <h2>{offers.length ? t("Offres en cours ({count})", { count: offers.length }) : t("Offres en cours")}</h2>
      {offers.length ? (
        <div className="jobs" data-voice="company-offers">
          {offers.map((offer) => (
            <OpenOffer key={offer.id} offer={offer} company={company} owner={owner} />
          ))}
        </div>
      ) : (
        <Empty picture="offers" title={t("Aucune offre en cours pour le moment.")} />
      )}
      {online ? <CompanyReviews id={company.id} name={company.name} owner={owner} /> : null}
      <JobSheets posts={posts("job_sheet")} canReport={!owner} />
      <Testimonials posts={posts("testimonial")} canReport={!owner} />
      <News posts={posts("news")} canReport={!owner} />
      {owner ? null : <ReportButton kind="company" id={company.id} />}
    </div>
  );
}

/** The same page for a visitor who is not signed in. */
export function PublicCompanyPage() {
  return (
    <VisitorFrame>
      <CompanyPage />
    </VisitorFrame>
  );
}
