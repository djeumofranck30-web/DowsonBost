import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useState, type FormEvent } from "react";
import { get, put } from "../../api/client";
import { EMPTY_SCHOOL, useSchoolHome, type SchoolDetails, type SchoolHome } from "../../api/school";
import type { User } from "../../api/types";
import { useAuth } from "../../auth/AuthContext";
import { LanguageSelect } from "../../components/LanguageSelect";
import { Panel, Tabs } from "../../components/Panels";
import { TwoFactorCard } from "../../components/TwoFactorCard";
import { Alert, Button, Card, Field, FoldCard, Loading } from "../../components/ui";
import { msg, t } from "../../i18n";
import { DataCard, PasswordCard } from "../ProfilePage";
import { SchoolFields } from "./SchoolFields";
import { AdviserCard, isSchoolOwner, SchoolTeamCard } from "./SchoolTeamCard";
import { SchoolNotice } from "./SchoolHomePage";
import { SiteReviewCard } from "../../components/SiteReview";
import { TestimonialCard } from "../../components/TestimonialCard";
import { SchoolNews, SchoolPageCard } from "./SchoolPageCard";

function SchoolForm({ school }: { school: SchoolHome["school"] }) {
  const queryClient = useQueryClient();
  const { setUser } = useAuth();
  const [value, setValue] = useState<SchoolDetails>(
    () => Object.fromEntries(Object.keys(EMPTY_SCHOOL).map((key) => [key, school[key as keyof SchoolDetails] ?? ""])) as unknown as SchoolDetails,
  );
  const save = useMutation({
    mutationFn: () => put("/school", value),
    onSuccess: async () => {
      setUser(await get<User>("/users/me"));
      await queryClient.invalidateQueries({ queryKey: ["school"] });
    },
  });
  function submit(event: FormEvent) {
    event.preventDefault();
    save.mutate();
  }
  return (
    <Card title={t("Informations de l'école")}>
      <form className="stack" onSubmit={submit}>
        <SchoolFields value={value} onChange={setValue} />
        <p className="muted small">{t("Changer le nom ou le numéro officiel demande une nouvelle validation de l'administrateur.")}</p>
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

const TABS = [
  { id: "infos", label: msg("Informations") },
  { id: "page", label: msg("Page publique") },
  { id: "equipe", label: msg("Mon équipe") },
  { id: "compte", label: msg("Mon compte") },
];

export function SchoolProfilePage() {
  const { data, isLoading, error } = useSchoolHome();
  const { user } = useAuth();
  if (isLoading) return <Loading />;
  if (!data) return <Alert>{error instanceof Error ? error.message : t("Chargement impossible.")}</Alert>;
  const owner = isSchoolOwner(user);
  const approved = data.school.status === "approved";
  return (
    <div className="page">
      <h1>{t("Mon école")}</h1>
      <SchoolNotice status={data.school.status} reason={data.school.refusal_reason} />
      <Tabs label={t("Mon école")} tabs={TABS.map(({ id, label }) => ({ id, label: t(label) }))}>
        {(tab) => (
          <>
            <Panel id="infos" current={tab}>
              {owner ? <SchoolForm school={data.school} /> : <AdviserCard school={data.school.name} />}
            </Panel>
            <Panel id="page" current={tab}>
              {owner ? <SchoolPageCard approved={approved} /> : <SchoolNews />}
            </Panel>
            <Panel id="equipe" current={tab}>
              <SchoolTeamCard approved={approved} />
            </Panel>
            <Panel id="compte" current={tab}>
              <TwoFactorCard />
              <PasswordCard />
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
                    ? t("Supprimer votre compte ferme l'espace de l'école, les accès de vos collègues, et retire vos élèves. Leurs comptes à eux restent.")
                    : t("Seul votre accès est supprimé. L'espace de l'école continue avec vos collègues.")
                }
              />
            </Panel>
          </>
        )}
      </Tabs>
    </div>
  );
}
