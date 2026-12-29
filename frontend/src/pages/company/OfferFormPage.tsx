import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useRef, useState, type FormEvent } from "react";
import { Link, Navigate, useNavigate, useParams, useSearchParams } from "react-router-dom";
import { EMPTY_OFFER, useCompanyHome, type CompanyOffer, type OfferContent, type OfferStatus } from "../../api/company";
import { get, post, put } from "../../api/client";
import { useReadOnly } from "../../auth/readOnly";
import { AccommodationChoice } from "../../components/Accessibility";
import { AtsFields, ContractField, PlaceFields, WorkModeField } from "../../components/CriteriaFields";
import { QuestionsCard, TestCard } from "../../components/HiringFields";
import { ImagePicker } from "../../components/ImagePicker";
import { OfferPayFields } from "../../components/PayFields";
import { placeLine } from "../../components/Match";
import { OfferBanner } from "../../components/OfferImage";
import { openPanelOf, Panel, usePanel } from "../../components/Panels";
import { Stairs } from "../../components/Stairs";
import { Alert, Button, Card, Checkbox, Field, FoldCard, showInvalid, TextArea, TextInput } from "../../components/ui";
import { t } from "../../i18n";
import { prefersStill } from "../../lib/motion";

/** How many visible candidates pass the filters, while they are being written. */
function CandidateCount({ offer }: { offer: OfferContent }) {
  const approved = useCompanyHome().data?.company.status === "approved";
  const { description: _description, closes_on: _closesOn, image: _image, questions: _questions, test: _test, accommodations: _arranged, open_abroad: _abroad, openings: _openings, ...filters } = offer;
  const typed = JSON.stringify(filters);
  const [settled, setSettled] = useState(typed);
  useEffect(() => {
    const timer = setTimeout(() => setSettled(typed), 700);
    return () => clearTimeout(timer);
  }, [typed]);
  const body = JSON.parse(settled) as typeof filters;
  const { data } = useQuery({
    queryKey: ["company", "count", settled],
    queryFn: () => post<{ count: number }>("/company/candidates/count", body).then((r) => r.count),
    enabled: approved && body.title.trim().length >= 2,
    placeholderData: keepPreviousData,
    retry: false,
  });
  if (data === undefined || offer.title.trim().length < 2) return null;
  return (
    <Alert kind="info">
      {data === 0
        ? t("Aucun candidat visible ne passe ces filtres pour le moment. Vous pouvez en retirer un ou baisser le score minimum.")
        : t("Candidats visibles qui passent ces filtres : {count}", { count: data })}
    </Alert>
  );
}

/** Picture of the offer, with the top of the offer as candidates will see it. */
function PictureCard({ id, offer, onChange }: { id?: number; offer: OfferContent; onChange: (image: string) => void }) {
  const company = useCompanyHome().data?.company;
  return (
    <Card title={t("Image de l'offre")} voice="picture">
      <div className="stack">
        <ImagePicker
          label={t("Choisir l'image de l'offre")}
          hint={t("Facultatif : l'équipe, les locaux ou une affiche. JPG, PNG ou WebP, 10 Mo au maximum. Gardez les informations du poste dans la description : le texte d'une image n'est pas lu.")}
          filled={Boolean(offer.image)}
          onPick={(file) => {
            const form = new FormData();
            form.append("file", file);
            return post<{ image: string }>("/company/offer-images", form).then((r) => onChange(r.image));
          }}
          onRemove={() => onChange("")}
        />
        {company ? (
          <div>
            <p className="field-label preview-label">{t("Aperçu pour les candidats")}</p>
            <article className="job">
              <OfferBanner offer={{ id, title: offer.title, image: offer.image }} company={company} />
              <div className="job-main">
                <h3>{offer.title.trim() || t("Intitulé du poste")}</h3>
                <p className="muted">
                  {[company.name, placeLine(offer)].filter(Boolean).join(" · ")}
                </p>
              </div>
            </article>
          </div>
        ) : null}
      </div>
    </Card>
  );
}

/** Questions a candidate asks. The recruiter fills them in. */
const plan = () =>
  [
    t("Ce que vous ferez :"),
    "- …",
    "- …",
    "",
    t("Avec qui vous travaillerez :"),
    "…",
    "",
    t("Ce que nous vous proposons (horaires, avantages, formation) :"),
    "- …",
    "",
    t("Comment se passe le recrutement :"),
    "…",
  ].join("\n");

const NO_TEST = { minutes: 0, questions: [] };

/** Lines of the plan still empty: candidates must not read them. */
const isUnfinished = (text: string) => /^\s*(- )?…\s*$/m.test(text);

const STEPS = ["poste", "profil", "publication"] as const;
type Step = (typeof STEPS)[number];

/** `offer`: the one to change. `model`: the one to start from, for a new offer. */
function OfferForm({ offer, model, country }: { offer?: CompanyOffer; model?: CompanyOffer; country?: string }) {
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  const [value, setValue] = useState<OfferContent>({ openings: 1, ...(offer ?? (model ? { ...model, closes_on: "" } : { ...EMPTY_OFFER, country: country || EMPTY_OFFER.country })) });
  const set = (change: Partial<OfferContent>) => setValue((current) => ({ ...current, ...change }));
  const [unfinished, setUnfinished] = useState(false);
  const save = useMutation({
    mutationFn: (status: OfferStatus) => {
      const body = { ...value, openings: value.openings || 1, status };
      return offer ? put<CompanyOffer>(`/company/offers/${offer.id}`, body) : post<CompanyOffer>("/company/offers", body);
    },
    onSuccess: async (saved) => {
      await queryClient.invalidateQueries({ queryKey: ["company"] });
      navigate(`/offres/${saved.id}`);
    },
  });

  const form = useRef<HTMLFormElement>(null);
  const { current, way, open } = usePanel(STEPS, STEPS[0]);
  const at = STEPS.indexOf(current);
  const online = offer?.status === "published";

  function go(step: number) {
    open(STEPS[step]);
    form.current?.scrollIntoView?.({ behavior: prefersStill() ? "instant" : "smooth", block: "start" });
  }

  /** The first field to correct before this step, shown to the recruiter. */
  function stops(before: number): boolean {
    const wrong = Array.from(form.current?.elements ?? []).find(
      (field) => field.matches(":invalid:not(fieldset)") && STEPS.indexOf(field.closest<HTMLElement>("[data-panel]")?.dataset.panel as Step) < before,
    ) as HTMLInputElement | undefined;
    if (wrong) {
      openPanelOf(wrong);
      wrong.reportValidity();
      return true;
    }
    const rough = isUnfinished(value.description);
    setUnfinished(rough);
    if (rough) open(STEPS[0]);
    return rough;
  }

  /** Going back is always possible; an offer already written opens on any step. */
  const openStep = (step: number) => (step <= at || offer || !stops(step)) && go(step);

  function submit(event: FormEvent) {
    event.preventDefault();
    if (!online && at < STEPS.length - 1) openStep(at + 1); // the Enter key
    else if (!stops(STEPS.length)) save.mutate("published");
  }

  const draft = online ? null : (
    <Button type="button" variant="secondary" disabled={save.isPending || value.title.trim().length < 2} onClick={() => save.mutate("draft")}>
      {t("Garder en brouillon")}
    </Button>
  );
  const goOn = (
    <div className="row">
      <Button type="button" onClick={() => openStep(at + 1)}>
        {t("Continuer")}
      </Button>
      {online ? (
        <Button type="submit" variant="secondary" busy={save.isPending}>
          {t("Enregistrer")}
        </Button>
      ) : null}
      {draft}
    </div>
  );

  return (
    <form className="stack offer-form" onSubmit={submit} onInvalidCapture={showInvalid} noValidate ref={form}>
      <Stairs
        label={t("Étapes de l'offre")}
        steps={[
          { id: STEPS[0], label: t("Le poste") },
          { id: STEPS[1], label: t("Le candidat recherché") },
          { id: STEPS[2], label: t("La publication") },
        ]}
        at={at}
        onOpen={openStep}
      />
      <Alert>{unfinished && isUnfinished(value.description) ? t("Complétez ou effacez les lignes « … » de la description avant de publier.") : ""}</Alert>
      <div className="panels" data-way={way || undefined}>
        <Panel id={STEPS[0]} current={current}>
          <Card title={t("Le poste")} voice="job">
            <div className="stack">
              <Field label={t("Intitulé du poste")}>
                <TextInput
                  required
                  minLength={2}
                  maxLength={160}
                  placeholder={t("ex. Développeur Python")}
                  value={value.title}
                  onChange={(e) => set({ title: e.target.value })}
                />
              </Field>
              <Field label={t("Description")} hint={t("Missions, équipe, avantages. 50 caractères au moins, sans critère d'âge, de sexe ou d'origine.")}>
                <TextArea rows={8} required minLength={50} maxLength={12000} value={value.description} onChange={(e) => set({ description: e.target.value })} />
              </Field>
              {value.description.trim() ? null : (
                <div>
                  <button type="button" className="link-button" onClick={() => set({ description: plan() })}>
                    {t("Partir d'un plan à compléter")}
                  </button>
                </div>
              )}
              <div className="grid-2">
                <ContractField value={value.contract_type} onChange={(contract_type) => set({ contract_type })} />
                <WorkModeField value={value.work_mode} onChange={(work_mode) => set({ work_mode })} />
              </div>
              <PlaceFields value={value} onChange={set} />
              <div>
                <Checkbox label={t("Ouvert aux candidats à l'étranger")} checked={Boolean(value.open_abroad)} onChange={(e) => set({ open_abroad: e.target.checked })} />
                <p className="muted small">{t("Vous acceptez d'étudier les dossiers de personnes qui vivent dans un autre pays. Elles auront peut-être besoin d'une autorisation de travail.")}</p>
              </div>
              <div className="grid-2">
                <OfferPayFields value={value} onChange={set} />
                <Field label={t("Nombre de postes à pourvoir")} hint={t("Combien de personnes vous recrutez avec cette offre.")}>
                  <TextInput type="number" min={1} max={999} required value={value.openings || ""} onChange={(e) => set({ openings: Number(e.target.value) || 0 })} />
                </Field>
                <Field label={t("Date limite de candidature")} hint={t("Facultatif. Sans date, l'offre se ferme après 60 jours : nous vous prévenons une semaine avant.")}>
                  <TextInput type="date" value={value.closes_on} onChange={(e) => set({ closes_on: e.target.value })} />
                </Field>
              </div>
            </div>
          </Card>
          {goOn}
        </Panel>
        <Panel id={STEPS[1]} current={current}>
          <Card title={t("Vos critères")} voice="criteria">
            <div className="stack">
              <p className="muted">
                {t("Ces critères notent chaque candidat sur 100. Votre offre s'affiche seulement chez ceux qui atteignent le score minimum et cherchent ce contrat dans cette zone.")}
              </p>
              <AtsFields forOffer value={value} onChange={set} />
              <CandidateCount offer={value} />
            </div>
          </Card>
          {goOn}
        </Panel>
        <Panel id={STEPS[2]} current={current}>
          <PictureCard id={offer?.id} offer={value} onChange={(image) => set({ image })} />
          <FoldCard title={t("Accueil des personnes handicapées")} summary={t("Facultatif")} open={Boolean(offer?.accommodations?.length)}>
            <AccommodationChoice value={value.accommodations ?? []} onChange={(accommodations) => set({ accommodations })} />
          </FoldCard>
          <QuestionsCard value={value.questions ?? []} onChange={(questions) => set({ questions })} />
          <TestCard value={value.test ?? NO_TEST} onChange={(test) => set({ test })} />
          <p className="muted small">{t("Une fois publiée, l'offre a une page ouverte à tous, qui peut apparaître dans Google.")}</p>
          <div className="row" data-voice={online ? undefined : "publish"}>
            <Button type="submit" busy={save.isPending}>
              {online ? t("Enregistrer") : t("Publier l'offre")}
            </Button>
            {draft}
      </div>
      </Panel>
      </div>
      <Alert>{save.error instanceof Error ? save.error.message : ""}</Alert>
    </form>
  );
}

export function OfferFormPage() {
  const readOnly = useReadOnly();
  const { id } = useParams();
  const copied = useSearchParams()[0].get("copie");
  const source = id ?? copied;
  const { data, error } = useQuery({
    queryKey: ["company", "offer", source],
    queryFn: () => get<CompanyOffer>(`/company/offers/${source}`),
    enabled: Boolean(source),
  });
  const home = useCompanyHome(!source);
  if (readOnly) return <Navigate to={source ? `/offres/${source}` : "/"} replace />;
  return (
    <div className="page">
      <Link to={source ? `/offres/${source}` : "/"}>{t("Retour")}</Link>
      <h1>{id ? t("Modifier l'offre") : copied ? t("Dupliquer l'offre") : t("Déposer une offre")}</h1>
      <Alert>{error instanceof Error ? error.message : ""}</Alert>
      {!id && data ? (
        <Alert kind="info">
          {t("Copie de « {title} ». Changez ce qui est différent, puis publiez. L'offre d'origine reste telle quelle.", { title: data.title })}
        </Alert>
      ) : null}
      {(source ? data : !home.isPending) ? (
        <OfferForm key={source ?? "new"} offer={id ? data : undefined} model={data} country={home.data?.company.country} />
      ) : null}
    </div>
  );
}
