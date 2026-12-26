import { useQuery } from "@tanstack/react-query";
import type { ReactNode } from "react";
import { get } from "../api/client";
import { asList } from "../api/profile";
import type { FormOptions, User } from "../api/types";
import { Field, Select, TextInput } from "./ui";
import { t } from "../i18n";

export interface SearchValues {
  target_job_title: string;
  contract_type: string;
  experience_level: string;
  target_sectors: string[];
  job_max_age_days: number;
}

export function useFormOptions() {
  return useQuery({ queryKey: ["meta", "options"], queryFn: () => get<FormOptions>("/meta/options"), staleTime: Infinity });
}

interface Props {
  value: SearchValues;
  onChange: (value: SearchValues) => void;
  /** More fields, placed next to the offer age. */
  children?: ReactNode;
  /** The candidate may leave the job title and the level for later. */
  optional?: boolean;
}

export const searchValuesFrom = (user: User): SearchValues => ({
  target_job_title: user.target_job_title ?? "",
  contract_type: user.contract_type ?? "CDI",
  experience_level: user.experience_level ?? "",
  target_sectors: asList<string>(user.target_sectors),
  job_max_age_days: user.job_max_age_days ?? 7,
});

/** Job title, contract, experience and offer age — shared by the profile and the first analysis. */
export function SearchFields({ value, onChange, children, optional = false }: Props) {
  const options = useFormOptions().data;
  const set = <K extends keyof SearchValues>(key: K, v: SearchValues[K]) => onChange({ ...value, [key]: v });

  return (
    <div className="stack">
      <Field label={t("Poste visé")}>
        <TextInput
          required={!optional}
          minLength={2}
          placeholder={t("ex. Développeur Python")}
          value={value.target_job_title}
          onChange={(e) => set("target_job_title", e.target.value)}
        />
      </Field>
      <div className="grid-2">
        <Field label={t("Contrat")}>
          <Select value={value.contract_type} onChange={(e) => set("contract_type", e.target.value)}>
            {(options?.contract_types ?? [value.contract_type]).map((c) => (
              <option key={c} value={c}>
                {t(c)}
              </option>
            ))}
          </Select>
        </Field>
        <Field label={t("Expérience")}>
          <Select required={!optional} value={value.experience_level} onChange={(e) => set("experience_level", e.target.value)}>
            {value.experience_level ? null : <option value="">{t("Choisissez…")}</option>}
            {(options?.experience_levels ?? [{ value: value.experience_level, label: value.experience_level }])
              .filter((o) => o.value)
              .map((o) => (
              <option key={o.value} value={o.value}>
                {o.label}
              </option>
            ))}
          </Select>
        </Field>
      </div>
      <div className="grid-2">
        <Field label={t("Offres publiées depuis")}>
          <Select value={value.job_max_age_days} onChange={(e) => set("job_max_age_days", Number(e.target.value))}>
            {(options?.job_max_age_days ?? [{ value: value.job_max_age_days, label: t("{days} j", { days: value.job_max_age_days }) }]).map((o) => (
              <option key={o.value} value={o.value}>
                {o.label}
              </option>
            ))}
          </Select>
        </Field>
        {children}
      </div>
    </div>
  );
}

/** Sectors whose offers come first. The others stay in the list: this is not a filter. */
export function PreferredSectors({ value, onChange }: { value: string[]; onChange: (sectors: string[]) => void }) {
  const sectors = (useFormOptions().data?.sectors ?? []).filter((sector) => sector.value !== "Autre");
  return (
    <Field label={t("Domaines préférés (facultatif)")} hint={t("Les offres de ces domaines remontent dans la liste. Les autres restent visibles.")} group>
      <div className="chips">
        {sectors.map((sector) => {
          const on = value.includes(sector.value);
          return (
            <button
              type="button"
              key={sector.value}
              className={`chip ${on ? "chip-on" : ""}`}
              aria-pressed={on}
              onClick={() => onChange(on ? value.filter((other) => other !== sector.value) : [...value, sector.value])}
            >
              {sector.label}
            </button>
          );
        })}
      </div>
    </Field>
  );
}
