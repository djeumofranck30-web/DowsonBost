import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useState, type FormEvent } from "react";
import { del, post, put } from "../../api/client";
import type { CompanyHome, CompanyPost, PostKind } from "../../api/company";
import { COMMITMENTS } from "../../components/CompanyShowcase";
import { ImagePicker } from "../../components/ImagePicker";
import { imageUrl } from "../../components/OfferImage";
import { Alert, Button, Checkbox, Field, FoldCard, TextArea, TextInput } from "../../components/ui";
import { msg, t } from "../../i18n";

const PAGE_KEYS = ["video_url", "culture", "commitment_social", "commitment_environment", "commitment_diversity", "commitment_wellbeing"] as const;
type PageForm = Record<(typeof PAGE_KEYS)[number], string>;

/** Video, culture and commitments of the public page. */
export function PageTextsCard({ company }: { company: CompanyHome["company"] }) {
  const queryClient = useQueryClient();
  const [value, setValue] = useState(() => Object.fromEntries(PAGE_KEYS.map((key) => [key, company[key] ?? ""])) as PageForm);
  const set = (change: Partial<PageForm>) => {
    save.reset();
    setValue({ ...value, ...change });
  };
  const save = useMutation({
    mutationFn: () => put("/company/page", value),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ["company"] }),
  });
  function submit(event: FormEvent) {
    event.preventDefault();
    save.mutate();
  }
  const filled = PAGE_KEYS.filter((key) => company[key]).length;
  return (
    <FoldCard title={t("Vidéo, culture et engagements")} summary={t("{count} rubriques remplies sur {max}", { count: filled, max: PAGE_KEYS.length })}>
      <form className="stack" onSubmit={submit}>
        <p className="muted small">{t("Tout est facultatif : une rubrique vide n'apparaît pas sur votre page.")}</p>
        <Field label={t("Adresse de votre vidéo")} hint={t("Une vidéo déjà en ligne sur YouTube, Vimeo ou Dailymotion.")}>
          <TextInput inputMode="url" value={value.video_url} onChange={(e) => set({ video_url: e.target.value })} />
        </Field>
        <Field label={t("Notre culture")} hint={t("L'ambiance, la façon de travailler ensemble, ce qui compte pour vous.")}>
          <TextArea maxLength={3000} value={value.culture} onChange={(e) => set({ culture: e.target.value })} />
        </Field>
        <h3 className="page-part">{t("Nos engagements")}</h3>
        <div className="grid-2">
          {COMMITMENTS.map(([key, title]) => (
            <Field key={key} label={t(title)}>
              <TextArea rows={3} maxLength={800} value={value[key]} onChange={(e) => set({ [key]: e.target.value })} />
            </Field>
          ))}
        </div>
        <Alert>{save.error instanceof Error ? save.error.message : ""}</Alert>
        <Alert kind="success">{save.isSuccess ? t("Votre page est à jour.") : ""}</Alert>
        <div>
          <Button type="submit" busy={save.isPending}>
            {t("Enregistrer")}
          </Button>
        </div>
      </form>
    </FoldCard>
  );
}

interface KindTexts {
  title: string;
  help: string;
  add: string;
  name: string;
  detail?: string;
  body: string;
}

const KINDS: Record<PostKind, KindTexts> = {
  job_sheet: {
    title: msg("Nos métiers"),
    help: msg("Présentez les métiers de votre entreprise, même sans offre en cours."),
    add: msg("Ajouter un métier"),
    name: msg("Nom du métier"),
    detail: msg("Évolutions possibles (facultatif)"),
    body: msg("Missions du métier"),
  },
  testimonial: {
    title: msg("Témoignages"),
    help: msg("Vos salariés racontent leur travail avec leurs mots."),
    add: msg("Ajouter un témoignage"),
    name: msg("Prénom ou nom affiché"),
    detail: msg("Son métier (facultatif)"),
    body: msg("Son témoignage"),
  },
  news: {
    title: msg("Actualités"),
    help: msg("Un projet, une réussite, un événement. Tous les candidats la voient sur leur accueil, même sans suivre votre page."),
    add: msg("Ajouter une actualité"),
    name: msg("Titre"),
    body: msg("Texte"),
  },
};

const MAX_POSTS = 20;

/** A company, or a school that writes its news. */
type Author = "company" | "school";

const IMAGES: Record<Author, string> = { company: "/company/offer-images", school: "/school/post-images" };

function PostForm({ kind, author, before, onClose }: { kind: PostKind; author: Author; before?: CompanyPost; onClose: () => void }) {
  const queryClient = useQueryClient();
  const texts = KINDS[kind];
  const [value, setValue] = useState({
    kind,
    title: before?.title ?? "",
    detail: before?.detail ?? "",
    body: before?.body ?? "",
    image: before?.image ?? "",
    consent: Boolean(before),
  });
  const set = (change: Partial<typeof value>) => setValue((current) => ({ ...current, ...change }));
  const save = useMutation({
    mutationFn: () => (before ? put(`/${author}/posts/${before.id}`, value) : post(`/${author}/posts`, value)),
    onSuccess: async () => {
      await queryClient.invalidateQueries({ queryKey: [author] });
      onClose();
    },
  });
  function submit(event: FormEvent) {
    event.preventDefault();
    save.mutate();
  }
  async function upload(file: File) {
    const form = new FormData();
    form.append("file", file);
    set({ image: (await post<{ image: string }>(IMAGES[author], form)).image });
  }
  const detail = texts.detail;
  return (
    <form className="confirm stack" onSubmit={submit}>
      <Field label={t(texts.name)}>
        <TextInput required minLength={2} maxLength={160} value={value.title} onChange={(e) => set({ title: e.target.value })} />
      </Field>
      {detail && kind === "testimonial" ? (
        <Field label={t(detail)}>
          <TextInput maxLength={160} value={value.detail} onChange={(e) => set({ detail: e.target.value })} />
        </Field>
      ) : null}
      <Field label={t(texts.body)}>
        <TextArea required minLength={2} maxLength={4000} value={value.body} onChange={(e) => set({ body: e.target.value })} />
      </Field>
      {detail && kind === "job_sheet" ? (
        <Field label={t(detail)}>
          <TextArea rows={2} maxLength={1000} value={value.detail} onChange={(e) => set({ detail: e.target.value })} />
        </Field>
      ) : null}
      {value.image ? <img className="post-preview" src={imageUrl(value.image)} alt="" /> : null}
      <ImagePicker
        label={t("Choisir une image")}
        hint={t("Image facultative. JPG, PNG ou WebP, 10 Mo au maximum.")}
        filled={Boolean(value.image)}
        onPick={upload}
        onRemove={() => set({ image: "" })}
      />
      {kind === "testimonial" ? (
        <Checkbox
          required
          label={t("Cette personne accepte que son témoignage soit visible par tout le monde.")}
          checked={value.consent}
          onChange={(e) => set({ consent: e.target.checked })}
        />
      ) : null}
      <Alert>{save.error instanceof Error ? save.error.message : ""}</Alert>
      <div className="row">
        <Button type="submit" busy={save.isPending}>
          {before ? t("Enregistrer") : t("Publier sur ma page")}
        </Button>
        <Button type="button" variant="secondary" onClick={onClose}>
          {t("Annuler")}
        </Button>
      </div>
    </form>
  );
}

/** News, testimonials or job sheets of the public page. */
export function PostsCard({ kind, posts, author = "company", help }: { kind: PostKind; posts: CompanyPost[]; author?: Author; help?: string }) {
  const queryClient = useQueryClient();
  const texts = KINDS[kind];
  const own = posts.filter((item) => item.kind === kind);
  const [editing, setEditing] = useState<number | "new" | null>(null);
  const [deleting, setDeleting] = useState<number | null>(null);
  const remove = useMutation({
    mutationFn: (id: number) => del(`/${author}/posts/${id}`),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: [author] }),
  });
  return (
    <FoldCard title={t(texts.title)} summary={own.length ? String(own.length) : t("Rien pour le moment")}>
      <div className="stack">
        <p className="muted small">{help ?? t(texts.help)}</p>
        {own.map((item) =>
          editing === item.id ? (
            <PostForm author={author} key={item.id} kind={kind} before={item} onClose={() => setEditing(null)} />
          ) : deleting === item.id ? (
            <div key={item.id} className="confirm">
              <p>{t("Supprimer « {title} » ?", { title: item.title })}</p>
              <div className="row">
                <Button type="button" variant="danger" busy={remove.isPending} onClick={() => remove.mutate(item.id)}>
                  {t("Supprimer")}
                </Button>
                <Button type="button" variant="secondary" onClick={() => setDeleting(null)}>
                  {t("Annuler")}
                </Button>
              </div>
            </div>
          ) : (
            <div key={item.id} className="app-row">
              {item.image ? <img className="offer-thumb" src={imageUrl(item.image)} alt="" loading="lazy" /> : null}
              <div className="app-main">
                <h3>
                  {item.title}
                  {item.removed ? <span className="tag tag-warn">{t("Retiré par l'administrateur")}</span> : null}
                </h3>
                <p className="muted small post-excerpt">{item.body}</p>
                {kind === "news" ? <p className="muted small">{t("Vues : {count}", { count: item.views ?? 0 })}</p> : null}
              </div>
              <div className="app-side">
                <button type="button" className="link-button" aria-label={t("Modifier : {title}", { title: item.title })} onClick={() => setEditing(item.id)}>
                  {t("Modifier")}
                </button>
                <button
                  type="button"
                  className="link-button"
                  aria-label={t("Supprimer : {title}", { title: item.title })}
                  onClick={() => {
                    remove.reset();
                    setDeleting(item.id);
                  }}
                >
                  {t("Supprimer")}
                </button>
              </div>
            </div>
          ),
        )}
        <Alert>{remove.error instanceof Error ? remove.error.message : ""}</Alert>
        {editing === "new" ? (
          <PostForm author={author} kind={kind} onClose={() => setEditing(null)} />
        ) : own.length < MAX_POSTS ? (
          <div>
            <Button type="button" variant="secondary" onClick={() => setEditing("new")}>
              {t(texts.add)}
            </Button>
          </div>
        ) : null}
      </div>
    </FoldCard>
  );
}
