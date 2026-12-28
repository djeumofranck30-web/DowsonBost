import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState, type FormEvent } from "react";
import { Link } from "react-router-dom";
import { get, put } from "../../api/client";
import { schoolPath, type SchoolPageData } from "../../api/school";
import { ShareButton } from "../../components/CompanyPublic";
import { Alert, Button, Card, Checkbox, Field, Loading, TextArea, TextInput } from "../../components/ui";
import { t } from "../../i18n";
import { PostsCard } from "../company/ShowcaseCards";

const KEY = ["school", "own-page"];

function PageForm({ page, approved }: { page: SchoolPageData; approved: boolean }) {
  const queryClient = useQueryClient();
  const { school } = page;
  const [value, setValue] = useState({ description: school.description, trainings: school.trainings, website: school.website, online: page.wanted ?? page.online });
  const set = (change: Partial<typeof value>) => setValue((old) => ({ ...old, ...change }));
  const save = useMutation({
    mutationFn: () => put<SchoolPageData>("/school/page", value),
    onSuccess: async (saved) => {
      queryClient.setQueryData(KEY, saved);
      await queryClient.invalidateQueries({ queryKey: ["school", "page"] });
    },
  });
  function submit(event: FormEvent) {
    event.preventDefault();
    save.mutate();
  }
  return (
    <form className="stack" onSubmit={submit}>
      <p className="muted">{t("Faites connaître votre école aux familles, aux élèves et aux entreprises. Rien sur vos élèves n'y apparaît.")}</p>
      {page.online ? (
        <p>
          {t("Abonnés : {count}", { count: page.followers ?? 0 })} <span className="muted small">{t("Vous voyez leur nombre, jamais leurs noms.")}</span>
        </p>
      ) : null}
      <Field label={t("Présentation de l'école")}>
        <TextArea rows={5} maxLength={3000} required={value.online} value={value.description} onChange={(e) => set({ description: e.target.value })} />
      </Field>
      <Field label={t("Formations (facultatif)")} hint={t("Une par ligne, par exemple : CAP Cuisine, BTS Commerce.")}>
        <TextArea rows={5} maxLength={3000} value={value.trainings} onChange={(e) => set({ trainings: e.target.value })} />
      </Field>
      <Field label={t("Site internet (facultatif)")}>
        <TextInput maxLength={300} value={value.website} onChange={(e) => set({ website: e.target.value })} />
      </Field>
      <Checkbox label={t("Montrer cette page aux candidats et à toute personne qui a le lien")} checked={value.online} onChange={(e) => set({ online: e.target.checked })} />
      {approved ? null : <p className="muted small">{t("Elle sera visible dès que l'administrateur aura validé votre école.")}</p>}
      <Alert>{save.error instanceof Error ? save.error.message : ""}</Alert>
      <Alert kind="success">{save.isSuccess ? t("Page enregistrée.") : ""}</Alert>
      <div className="row">
        <Button type="submit" busy={save.isPending}>
          {t("Enregistrer")}
        </Button>
        <Link className="btn btn-secondary" to={schoolPath(school)}>
          {page.online ? t("Voir ma page publique") : t("Voir l'aperçu")}
        </Link>
        {page.online ? <ShareButton path={schoolPath(school)} title={school.name} /> : null}
      </div>
    </form>
  );
}

/** Where a school writes its public page and turns it on. */
/** News of the school: every adviser may write them. */
function News({ page }: { page: SchoolPageData }) {
  return (
    <PostsCard
      kind="news"
      author="school"
      posts={page.school.posts ?? []}
      help={t("Une porte ouverte, une réussite, une nouvelle formation. Vos articles sont sur votre page et sur l'accueil des candidats, tant que votre page est visible.")}
    />
  );
}

const useOwnPage = () => useQuery({ queryKey: KEY, queryFn: () => get<SchoolPageData>("/school/page") });

export function SchoolNews() {
  const { data } = useOwnPage();
  return data ? <News page={data} /> : null;
}

export function SchoolPageCard({ approved }: { approved: boolean }) {
  const { data, error } = useOwnPage();
  return (
    <>
      <Card title={t("Page publique")}>
        {data ? <PageForm page={data} approved={approved} /> : error ? <Alert>{error instanceof Error ? error.message : t("Chargement impossible.")}</Alert> : <Loading rows={1} />}
      </Card>
      {data ? <News page={data} /> : null}
    </>
  );
}
