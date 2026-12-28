import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useState, type FormEvent } from "react";
import { get, put } from "../../api/client";
import { EMPTY_SCHOOL, useSchoolHome, type SchoolDetails, type SchoolHome } from "../../api/school";
import type { User } from "../../api/types";
import { useAuth } from "../../auth/AuthContext";
import { LanguageSelect } from "../../components/LanguageSelect";
import { TwoFactorCard } from "../../components/TwoFactorCard";
import { Alert, Button, Card, Field, FoldCard, Loading } from "../../components/ui";
import { t } from "../../i18n";
import { DataCard, PasswordCard } from "../ProfilePage";
import { SchoolFields } from "./SchoolFields";
import { AdviserCard, isSchoolOwner, SchoolTeamCard } from "./SchoolTeamCard";
import { SchoolNotice } from "./SchoolHomePage";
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

export function SchoolProfilePage() {
  const { data, isLoading, error } = useSchoolHome();
  const { user } = useAuth();
  if (isLoading) return <Loading />;
  if (!data) return <Alert>{error instanceof Error ? error.message : t("Chargement impossible.")}</Alert>;
  return (
    <div className="page">
      <h1>{t("Mon école")}</h1>
      <SchoolNotice status={data.school.status} reason={data.school.refusal_reason} />
      {isSchoolOwner(user) ? <SchoolForm school={data.school} /> : <AdviserCard school={data.school.name} />}
      <SchoolTeamCard approved={data.school.status === "approved"} />
      {isSchoolOwner(user) ? <SchoolPageCard approved={data.school.status === "approved"} /> : <SchoolNews />}
      <TestimonialCard />
      <FoldCard title={t("Langue de l'interface")}>
        <Field label={t("Langue de l'interface")}>
          <LanguageSelect />
        </Field>
      </FoldCard>
      <TwoFactorCard />
      <PasswordCard />
      <DataCard warning={
          isSchoolOwner(user)
            ? t("Supprimer votre compte ferme l'espace de l'école, les accès de vos collègues, et retire vos élèves. Leurs comptes à eux restent.")
            : t("Seul votre accès est supprimé. L'espace de l'école continue avec vos collègues.")
        } />
    </div>
  );
}
