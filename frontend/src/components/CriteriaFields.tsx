import { useQuery } from "@tanstack/react-query";
import { useId, useState } from "react";
import { LANGUAGE_LEVELS, languageLevel } from "../api/background";
import { DIPLOMAS, LANGUAGE_NAMES, WORK_MODES, useCompanyOptions, type Criteria } from "../api/company";
import { get } from "../api/client";
import type { CountryGeo, Region } from "../api/types";
import { t } from "../i18n";
import { useFormOptions } from "./SearchFields";
import { Checkbox, Field, Select, TextInput } from "./ui";

interface Props {
  value: Criteria;
  onChange: (change: Partial<Criteria>) => void;
}

/** Comma separated; the text is kept as typed, the list is given at each change. */
function SkillsField({ label, hint, placeholder, required, value, onChange }: { label: string; hint?: string; placeholder?: string; required?: boolean; value: string[]; onChange: (skills: string[]) => void }) {
  const [text, setText] = useState(value.join(", "));
  return (
    <Field label={label} hint={hint}>
      <TextInput
        value={text}
        required={required}
        placeholder={placeholder ?? t("ex. Python, SQL, Docker")}
        onChange={(e) => {
          setText(e.target.value);
          onChange(e.target.value.split(/[,;\n]/).map((s) => s.trim()).filter(Boolean));
        }}
      />
    </Field>
  );
}

function CityInput({ value, path, onChange, required }: { value: string; path: string; onChange: (city: string) => void; required?: boolean }) {
  const id = useId();
  const cities = useQuery({ queryKey: ["geo", "names", path], queryFn: () => get<string[]>(path), enabled: Boolean(path), staleTime: Infinity });
  return (
    <Field label={t("Ville")}>
      <TextInput value={value} list={id} required={required} onChange={(e) => onChange(e.target.value)} />
      <datalist id={id}>
        {(cities.data ?? []).map((city) => (
          <option key={city} value={city} />
        ))}
      </datalist>
    </Field>
  );
}

/** Country, zone and city. `anywhere` adds an empty country, for a search. */
export function PlaceFields({ value, onChange, anywhere = false }: Props & { anywhere?: boolean }) {
  const countries = useFormOptions().data?.countries ?? [];
  const france = value.country === "France";
  const regions = useQuery({
    queryKey: ["geo", "fr", "regions"],
    queryFn: () => get<Region[]>("/geo/fr/regions"),
    enabled: france,
    staleTime: Infinity,
  }).data;
  const schema = useQuery({
    queryKey: ["geo", "country", value.country],
    queryFn: () => get<CountryGeo>(`/geo/countries/${encodeURIComponent(value.country)}`),
    enabled: Boolean(value.country) && !france,
    staleTime: Infinity,
  }).data;

  const zones = new URLSearchParams();
  if (value.region) zones.append("level1", value.region);
  const cityPath = france
    ? value.department_code && `/geo/fr/departments/${value.department_code}/communes`
    : value.region && `/geo/countries/${encodeURIComponent(value.country)}/cities?${zones}`;

  return (
    <div className="grid-2">
      <Field label={t("Pays")}>
        <Select
          value={value.country}
          onChange={(e) => onChange({ country: e.target.value, region: "", department_code: "", city: "" })}
        >
          {anywhere ? <option value="">{t("Tous les pays")}</option> : null}
          {(countries.length ? countries : ["France"]).map((country) => (
            <option key={country} value={country}>
              {t(country)}
            </option>
          ))}
        </Select>
      </Field>
      {france ? (
        <Field label={t("Département")}>
          <Select
            value={value.department_code}
            required={!anywhere}
            onChange={(e) => {
              const code = e.target.value;
              const region = regions?.find((r) => r.departments.some((d) => d.code === code))?.name ?? "";
              onChange({ department_code: code, region, city: "" });
            }}
          >
            <option value="">{anywhere ? t("Toute la France") : t("Choisir…")}</option>
            {(regions ?? []).map((region) => (
              <optgroup key={region.name} label={region.name}>
                {region.departments.map((d) => (
                  <option key={d.code} value={d.code}>
                    {d.code} · {d.name}
                  </option>
                ))}
              </optgroup>
            ))}
          </Select>
        </Field>
      ) : null}
      {schema?.level1_options.length ? (
        <Field label={t(schema.level1_label || "Région")}>
          <Select value={value.region} onChange={(e) => onChange({ region: e.target.value, city: "" })}>
            <option value="">{t("Choisir…")}</option>
            {schema.level1_options.map((zone) => (
              <option key={zone} value={zone}>
                {zone}
              </option>
            ))}
          </Select>
        </Field>
      ) : null}
      {value.country ? (
        <CityInput
          value={value.city}
          path={cityPath || ""}
          required={!anywhere && value.work_mode !== "remote"}
          onChange={(city) => onChange({ city })}
        />
      ) : null}
    </div>
  );
}

export function WorkModeField({ value, onChange, any = false }: { value: string; onChange: (mode: string) => void; any?: boolean }) {
  return (
    <Field label={t("Télétravail")}>
      <Select value={value} onChange={(e) => onChange(e.target.value)}>
        {any ? <option value="">{t("Peu importe")}</option> : null}
        {Object.entries(WORK_MODES).map(([mode, label]) => (
          <option key={mode} value={mode}>
            {t(label)}
          </option>
        ))}
      </Select>
    </Field>
  );
}

export function ContractField({ value, onChange, any = false }: { value: string; onChange: (contract: string) => void; any?: boolean }) {
  const contracts = useFormOptions().data?.contract_types ?? [value].filter(Boolean);
  return (
    <Field label={t("Contrat")}>
      <Select value={value} onChange={(e) => onChange(e.target.value)}>
        {any ? <option value="">{t("Peu importe")}</option> : null}
        {contracts.map((contract) => (
          <option key={contract} value={contract}>
            {t(contract)}
          </option>
        ))}
      </Select>
    </Field>
  );
}

/** Skills, experience, diploma, languages and minimum score. An offer needs a required skill. */
export function AtsFields({ value, onChange, forOffer = false }: Props & { forOffer?: boolean }) {
  const options = useCompanyOptions().data;
  return (
    <div className="stack">
      <SkillsField
        label={t("Compétences obligatoires")}
        hint={t("Séparées par des virgules. Elles comptent le plus dans le score.")}
        required={forOffer}
        value={value.required_skills}
        onChange={(required_skills) => onChange({ required_skills })}
      />
      <SkillsField
        label={t("Compétences appréciées (facultatif)")}
        value={value.preferred_skills}
        onChange={(preferred_skills) => onChange({ preferred_skills })}
      />
      <div className="grid-2">
        <Field label={t("Expérience minimum (années)")}>
          <TextInput
            type="number"
            min={0}
            max={40}
            value={value.min_experience_years || ""}
            onChange={(e) => onChange({ min_experience_years: Number(e.target.value) || 0 })}
          />
        </Field>
        <Field label={t("Diplôme minimum")}>
          <Select value={value.min_diploma} onChange={(e) => onChange({ min_diploma: e.target.value })}>
            {(options?.diplomas ?? [value.min_diploma]).map((level) => (
              <option key={level} value={level}>
                {t(DIPLOMAS[level] ?? level)}
              </option>
            ))}
          </Select>
        </Field>
      </div>
      <Field label={t("Langues demandées (facultatif)")} group>
        <div className="chips">
          {(options?.languages ?? value.languages).map((name) => {
            const on = value.languages.includes(name);
            return (
              <button
                key={name}
                type="button"
                className={`chip ${on ? "chip-on" : ""}`}
                aria-pressed={on}
                onClick={() => onChange({ languages: on ? value.languages.filter((l) => l !== name) : [...value.languages, name] })}
              >
                {t(LANGUAGE_NAMES[name] ?? name)}
              </button>
            );
          })}
        </div>
      </Field>
      {value.languages.length > 0 ? (
        <Field label={t("Niveau minimum dans ces langues")}>
          <Select value={value.language_level} onChange={(e) => onChange({ language_level: e.target.value })}>
            <option value="">{t("Peu importe")}</option>
            {LANGUAGE_LEVELS.map((level) => (
              <option key={level} value={level}>
                {languageLevel(level)}
              </option>
            ))}
          </Select>
        </Field>
      ) : null}
      <SkillsField
        label={t("Certifications et permis demandés (facultatif)")}
        placeholder={t("ex. CACES R489, Permis B")}
        value={value.certifications}
        onChange={(certifications) => onChange({ certifications })}
      />
      <Field label={t("Score minimum : {score} sur 100", { score: value.min_score })}>
        <input
          type="range"
          min={0}
          max={100}
          step={5}
          value={value.min_score}
          onChange={(e) => onChange({ min_score: Number(e.target.value) })}
        />
      </Field>
      <Checkbox
        label={t("Écarter les profils à qui il manque une compétence obligatoire, l'expérience ou le diplôme")}
        checked={value.strict_filters}
        onChange={(e) => onChange({ strict_filters: e.target.checked })}
      />
    </div>
  );
}
