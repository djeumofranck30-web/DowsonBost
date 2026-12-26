import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useState, type FormEvent } from "react";
import { useCompanyHome, type CompanyDetails, type CompanyHome } from "../../api/company";
import { del, get, put } from "../../api/client";
import type { User } from "../../api/types";
import { useAuth } from "../../auth/AuthContext";
import { ImagePicker } from "../../components/ImagePicker";
import { LanguageSelect } from "../../components/LanguageSelect";
import { CompanyLogo } from "../../components/OfferImage";
import { TwoFactorCard } from "../../components/TwoFactorCard";
import { Alert, Button, Card, Field, FoldCard } from "../../components/ui";
import { t } from "../../i18n";
import { DataCard, PasswordCard } from "../ProfilePage";
import { CompanyFields, ContactFields, EMPTY_COMPANY } from "./CompanyFields";
import { StatusNotice } from "./CompanyHomePage";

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
    <Card title={t("Informations de l'entreprise")}>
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
    <Card title={t("Logo")}>
      <div className="logo-editor">
        <CompanyLogo company={company} size={96} />
        <ImagePicker
          label={t("Choisir le logo")}
          hint={t("Il s'affiche sur toutes vos offres. JPG, PNG ou WebP, 10 Mo au maximum.")}
          filled={Boolean(company.logo)}
          onPick={(file) => {
            const form = new FormData();
            form.append("file", file);
            return put("/company/logo", form).then(refresh);
          }}
          onRemove={() => del("/company/logo").then(refresh)}
        />
      </div>
    </Card>
  );
}

export function CompanyProfilePage() {
  const { data } = useCompanyHome();
  return (
    <div className="page">
      <h1>{t("Mon entreprise")}</h1>
      <StatusNotice status={data?.company.status} />
      {data ? <LogoCard company={data.company} /> : null}
      {data ? <CompanyForm company={data.company} /> : <p className="muted">{t("Chargement…")}</p>}
      <FoldCard title={t("Langue de l'interface")}>
        <Field label={t("Langue de l'interface")}>
          <LanguageSelect />
        </Field>
      </FoldCard>
      <TwoFactorCard />
      <PasswordCard />
      <DataCard />
    </div>
  );
}
