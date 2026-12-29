import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useState, type FormEvent } from "react";
import { Link } from "react-router-dom";
import { companyPath, isOwner, useCompanyHome, type CompanyDetails, type CompanyHome } from "../../api/company";
import { del, get, post, put } from "../../api/client";
import type { User } from "../../api/types";
import { useAuth } from "../../auth/AuthContext";
import { ShareButton } from "../../components/CompanyPublic";
import { CalendarCard } from "../../components/CalendarCard";
import { ImagePicker } from "../../components/ImagePicker";
import { LanguageSelect } from "../../components/LanguageSelect";
import { CompanyLogo, imageUrl } from "../../components/OfferImage";
import { Panel, Tabs } from "../../components/Panels";
import { SiteReviewCard } from "../../components/SiteReview";
import { TestimonialCard } from "../../components/TestimonialCard";
import { TwoFactorCard } from "../../components/TwoFactorCard";
import { Alert, Button, Card, Field, FoldCard } from "../../components/ui";
import { msg, t } from "../../i18n";
import { DataCard, PasswordCard } from "../ProfilePage";
import { CompanyFields, ContactFields, EMPTY_COMPANY } from "./CompanyFields";
import { PageTextsCard, PostsCard } from "./ShowcaseCards";
import { StatusNotice } from "./CompanyHomePage";
import { SoftwareCard } from "./SoftwareCard";
import { RecruiterCard, TeamCard } from "./TeamCards";

const MAX_PHOTOS = 8;

const fileForm = (file: File) => {
  const form = new FormData();
  form.append("file", file);
  return form;
};

function CompanyForm({ company }: { company: CompanyHome["company"] }) {
  const queryClient = useQueryClient();
  const { setUser } = useAuth();
  const [value, setValue] = useState<CompanyDetails>(
    () => Object.fromEntries(Object.keys(EMPTY_COMPANY).map((key) => [key, company[key as keyof CompanyDetails] ?? ""])) as unknown as CompanyDetails,
  );
  const save = useMutation({
    mutationFn: () => put("/company", value),
    onSuccess: async () => {
      setUser(await get<User>("/users/me"));
      await queryClient.invalidateQueries({ queryKey: ["company"] });
    },
  });
  function submit(event: FormEvent) {
    event.preventDefault();
    save.mutate();
  }
  return (
    <Card title={t("Informations de l'entreprise")} voice="details">
      <form className="stack" onSubmit={submit}>
        <CompanyFields value={value} onChange={setValue} />
        <ContactFields value={value} onChange={setValue} />
        <p className="muted small">
          {t("Changer le nom, le pays ou le numéro d'immatriculation demande une nouvelle validation de l'administrateur.")}
        </p>
        <Alert>{save.error instanceof Error ? save.error.message : ""}</Alert>
        <Alert kind="success">{save.isSuccess ? t("Informations enregistrées.") : ""}</Alert>
        <div>
          <Button type="submit" busy={save.isPending}>
            {t("Enregistrer")}
          </Button>
        </div>
      </form>
    </Card>
  );
}

function LogoCard({ company }: { company: CompanyHome["company"] }) {
  const queryClient = useQueryClient();
  const refresh = () => queryClient.invalidateQueries({ queryKey: ["company", "home"] });
  return (
    <Card title={t("Logo")} voice="logo">
      <div className="logo-editor">
        <CompanyLogo company={company} size={96} />
        <ImagePicker
          label={t("Choisir le logo")}
          hint={t("Il s'affiche sur votre page publique et sur toutes vos offres. JPG, PNG ou WebP, 10 Mo au maximum.")}
          filled={Boolean(company.logo)}
          onPick={(file) => put("/company/logo", fileForm(file)).then(refresh)}
          onRemove={() => del("/company/logo").then(refresh)}
        />
      </div>
    </Card>
  );
}

/** Banner and photos of the page that everyone can see. */
function PublicPageCard({ company }: { company: CompanyHome["company"] }) {
  const queryClient = useQueryClient();
  const refresh = () => queryClient.invalidateQueries({ queryKey: ["company"] });
  const remove = useMutation({ mutationFn: (token: string) => del(`/company/photos/${token}`).then(refresh) });
  const path = companyPath({ id: company.user_id, name: company.name });
  return (
    <Card title={t("Page publique")} voice="public-page">
      <div className="stack">
        <p className="muted small">
          {t("Une page que tout le monde peut ouvrir, avec votre logo, votre présentation, vos photos et vos offres en cours. Elle est en ligne dès que votre compte est validé.")}
        </p>
        <div className="row">
          <Link className="btn btn-primary" to={path}>
            {t("Voir ma page publique")}
          </Link>
          {company.status === "approved" ? <ShareButton path={path} title={company.name} /> : null}
        </div>
        <p>
          {t("Visites de la page : {count}", { count: company.page_views })} · {t("Abonnés : {count}", { count: company.followers })}
        </p>
        <p className="muted small">{t("Les abonnés reçoivent un e-mail quand vous publiez une offre. Vous voyez leur nombre, jamais leurs noms.")}</p>
        <h3 className="page-part">{t("Bannière")}</h3>
        {company.banner ? <img className="banner-preview" src={imageUrl(company.banner)} alt="" /> : null}
        <ImagePicker
          label={t("Choisir la bannière")}
          hint={t("Une grande image en largeur, en haut de la page : les locaux, l'équipe, votre métier. JPG, PNG ou WebP, 10 Mo au maximum.")}
          filled={Boolean(company.banner)}
          onPick={(file) => put("/company/banner", fileForm(file)).then(refresh)}
          onRemove={() => del("/company/banner").then(refresh)}
        />
        <h3 className="page-part">{t("Photos ({count} sur {max})", { count: company.photos.length, max: MAX_PHOTOS })}</h3>
        {company.photos.length ? (
          <ul className="photo-list">
            {company.photos.map((token, index) => (
              <li key={token}>
                <img src={imageUrl(token)} alt={t("Photo {number}", { number: index + 1 })} loading="lazy" />
                <button
                  type="button"
                  className="link-button"
                  aria-label={t("Retirer la photo {number}", { number: index + 1 })}
                  disabled={remove.isPending}
                  onClick={() => remove.mutate(token)}
                >
                  {t("Retirer")}
                </button>
              </li>
            ))}
          </ul>
        ) : null}
        <Alert>{remove.error instanceof Error ? remove.error.message : ""}</Alert>
        {company.photos.length < MAX_PHOTOS ? (
          <ImagePicker
            multiple
            label={t("Choisir des photos")}
            action={t("Ajouter des photos")}
            hint={t("Demandez leur accord aux personnes que l'on reconnaît. JPG, PNG ou WebP, 10 Mo au maximum par photo.")}
            filled={false}
            onPick={(file) => post("/company/photos", fileForm(file)).then(refresh)}
          />
        ) : null}
      </div>
    </Card>
  );
}

const TABS = [
  { id: "page", label: msg("Ma page"), owner: true },
  { id: "infos", label: msg("Informations"), owner: true },
  { id: "equipe", label: msg("Mon équipe") },
  { id: "compte", label: msg("Mon compte") },
];

export function CompanyProfilePage() {
  const { data } = useCompanyHome();
  const { user } = useAuth();
  const owner = isOwner(user);
  const company = data?.company;
  const approved = company?.status === "approved";
  return (
    <div className="page">
      <h1>{t("Mon entreprise")}</h1>
      <StatusNotice status={company?.status} owner={owner} />
      {company ? null : <p className="muted">{t("Chargement…")}</p>}
      <Tabs label={t("Mon entreprise")} tabs={TABS.filter((tab) => owner || !tab.owner).map(({ id, label }) => ({ id, label: t(label) }))}>
        {(tab) => (
          <>
            {company && owner ? (
              <>
                <Panel id="page" current={tab}>
                  <LogoCard company={company} />
                  <PublicPageCard company={company} />
                  <PageTextsCard company={company} />
                  <PostsCard kind="job_sheet" posts={company.posts} />
                  <PostsCard kind="testimonial" posts={company.posts} />
                  <PostsCard kind="news" posts={company.posts} />
                </Panel>
                <Panel id="infos" current={tab}>
                  <CompanyForm company={company} />
                  {approved ? <SoftwareCard /> : null}
                </Panel>
              </>
            ) : null}
            <Panel id="equipe" current={tab}>
              {company && !owner ? <RecruiterCard company={company} /> : null}
              {company ? <TeamCard approved={approved} owner={owner} /> : null}
            </Panel>
            <Panel id="compte" current={tab}>
              <TwoFactorCard />
              <PasswordCard />
              <CalendarCard />
              <FoldCard title={t("Langue de l'interface")}>
                <Field label={t("Langue de l'interface")}>
                  <LanguageSelect />
                </Field>
              </FoldCard>
              <SiteReviewCard />
              <TestimonialCard />
              <DataCard
                warning={
                  owner
                    ? t("Supprimer votre compte supprime aussi l'entreprise, ses offres, ses candidatures et les comptes de vos collègues.")
                    : t("Vos offres, vos notes et vos messages restent à l'entreprise, sans votre nom.")
                }
              />
            </Panel>
          </>
        )}
      </Tabs>
    </div>
  );
}
