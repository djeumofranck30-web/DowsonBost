import { useMutation } from "@tanstack/react-query";
import { useState, type FormEvent } from "react";
import { useCompanyHome, type CandidateCard, type Criteria } from "../../api/company";
import { post } from "../../api/client";
import { CandidateList } from "../../components/CandidateList";
import { AtsFields, ContractField, PlaceFields, WorkModeField } from "../../components/CriteriaFields";
import { Alert, Button, Card, Field, FoldCard, TextInput } from "../../components/ui";
import { t } from "../../i18n";
import { StatusNotice } from "./CompanyHomePage";

const START: Criteria = {
  title: "",
  contract_type: "",
  work_mode: "",
  country: "",
  region: "",
  department_code: "",
  city: "",
  required_skills: [],
  preferred_skills: [],
  min_experience_years: 0,
  min_diploma: "none",
  languages: [],
  min_score: 60,
  strict_filters: false,
};

export function CandidateSearchPage() {
  const status = useCompanyHome().data?.company.status;
  const [value, setValue] = useState<Criteria>(START);
  const set = (change: Partial<Criteria>) => setValue((current) => ({ ...current, ...change }));
  const search = useMutation({
    mutationFn: () => post<{ candidates: CandidateCard[] }>("/company/candidates/search", value).then((r) => r.candidates),
  });

  function submit(event: FormEvent) {
    event.preventDefault();
    search.mutate();
  }

  return (
    <div className="page">
      <h1>{t("Rechercher des candidats")}</h1>
      <StatusNotice status={status} />
      <form className="stack" onSubmit={submit}>
        <Card>
          <div className="stack">
            <Field label={t("Poste recherché")}>
              <TextInput
                required
                minLength={2}
                placeholder={t("ex. Développeur Python")}
                value={value.title}
                onChange={(e) => set({ title: e.target.value })}
              />
            </Field>
            <PlaceFields value={value} onChange={set} anywhere />
            <div className="grid-2">
              <ContractField any value={value.contract_type} onChange={(contract_type) => set({ contract_type })} />
              <WorkModeField any value={value.work_mode} onChange={(work_mode) => set({ work_mode })} />
            </div>
          </div>
        </Card>
        <FoldCard title={t("Filtres ATS")} summary={t("Compétences, expérience, diplôme, langues et score minimum")}>
          <AtsFields value={value} onChange={set} />
        </FoldCard>
        <Alert>{search.error instanceof Error ? search.error.message : ""}</Alert>
        <div>
          <Button type="submit" busy={search.isPending} disabled={status !== "approved"}>
            {t("Rechercher")}
          </Button>
        </div>
      </form>
      {search.data ? (
        <>
          <h2>{t("Candidats trouvés : {count}", { count: search.data.length })}</h2>
          <CandidateList candidates={search.data} />
        </>
      ) : null}
    </div>
  );
}
