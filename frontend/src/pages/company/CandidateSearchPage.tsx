import { useMutation } from "@tanstack/react-query";
import { useState, type FormEvent } from "react";
import { useCompanyHome, type CandidateCard, type CandidateSearch } from "../../api/company";
import { post } from "../../api/client";
import { CandidateList } from "../../components/CandidateList";
import { AtsFields, ContractField, PlaceFields, WorkModeField } from "../../components/CriteriaFields";
import { Alert, Button, Card, Checkbox, Field, FoldCard, TextInput } from "../../components/ui";
import { t } from "../../i18n";
import { StatusNotice } from "./CompanyHomePage";

const START: CandidateSearch = {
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
  language_level: "",
  certifications: [],
  min_score: 60,
  strict_filters: false,
  available_by: "",
  confirmed_only: false,
  available_only: false,
};

export function CandidateSearchPage() {
  const status = useCompanyHome().data?.company.status;
  const [value, setValue] = useState<CandidateSearch>(START);
  const set = (change: Partial<CandidateSearch>) => setValue((current) => ({ ...current, ...change }));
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
        <Card voice="search">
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
              <Field label={t("Disponible au plus tard le")}>
                <TextInput type="date" value={value.available_by} onChange={(e) => set({ available_by: e.target.value })} />
              </Field>
            </div>
            <Checkbox
              label={t("Seulement les candidats qui se disent disponibles")}
              checked={value.available_only}
              onChange={(e) => set({ available_only: e.target.checked })}
            />
          </div>
        </Card>
        <FoldCard voice="criteria" title={t("Vos critères")} summary={t("Compétences, expérience, diplôme, langues, certifications et score minimum")}>
          <div className="stack">
            <AtsFields value={value} onChange={set} />
            <Checkbox
              label={t("Écarter aussi les profils où une information demandée est absente")}
              checked={value.confirmed_only}
              onChange={(e) => set({ confirmed_only: e.target.checked })}
            />
          </div>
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
          <h2 data-voice="results">{t("Candidats trouvés : {count}", { count: search.data.length })}</h2>
          <CandidateList candidates={search.data} />
        </>
      ) : null}
    </div>
  );
}
