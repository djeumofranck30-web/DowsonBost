import { useQueries, useQuery } from "@tanstack/react-query";
import { useMemo, useState } from "react";
import { get } from "../api/client";
import { emptyIntlGeo } from "../api/profile";
import type { CountryGeo, IntlGeo, SearchArea } from "../api/types";
import { GeoPicker } from "./GeoPicker";
import { useFormOptions } from "./SearchFields";
import { Alert, Button, Checkbox, Field, Select, TextInput } from "./ui";
import { getLanguage, t } from "../i18n";

const countryPath = (country: string) => `/geo/countries/${encodeURIComponent(country)}`;

/** Zone lists of the selected foreign countries, keyed by country (shared with validation). */
export function useCountrySchemas(countries: string[]): Record<string, CountryGeo | undefined> {
  const foreign = countries.filter((country) => country !== "France");
  const results = useQueries({
    queries: foreign.map((country) => ({
      queryKey: ["geo", "country", country],
      queryFn: () => get<CountryGeo>(countryPath(country)),
      staleTime: Infinity,
    })),
  });
  return Object.fromEntries(foreign.map((country, index) => [country, results[index]?.data]));
}

function toggle(list: string[], item: string) {
  return list.includes(item) ? list.filter((value) => value !== item) : [...list, item];
}

interface Props {
  value: SearchArea;
  onChange: (value: SearchArea) => void;
}

/** Countries to search in, then the area inside each one. */
export function AreaPicker({ value, onChange }: Props) {
  const formOptions = useFormOptions().data;
  const options = formOptions?.countries ?? [];
  const fewOffers = formOptions?.countries_with_few_offers ?? [];
  const [toAdd, setToAdd] = useState("");
  const addable = options
    .filter((country) => !value.countries.includes(country))
    .sort((a, b) => t(a).localeCompare(t(b), getLanguage()));

  function addCountry(country: string) {
    if (!country || value.countries.includes(country)) return;
    const intl = country === "France" ? value.intl : { ...value.intl, [country]: value.intl[country] ?? emptyIntlGeo() };
    onChange({ ...value, countries: [...value.countries, country], intl });
    setToAdd("");
  }

  function removeCountry(country: string) {
    onChange({ ...value, countries: value.countries.filter((c) => c !== country) });
  }

  return (
    <div className="stack">
      <Field label={t("Pays")} group hint={t("Le premier pays de la liste est votre pays principal.")}>
        <div className="chips">
          {value.countries.map((country) => (
            <button
              type="button"
              key={country}
              className="chip chip-on"
              onClick={() => removeCountry(country)}
              aria-label={t("Retirer {country}", { country: t(country) })}
            >
              {t(country)} ✕
            </button>
          ))}
        </div>
        <div className="row country-add">
          <Select value={toAdd} onChange={(e) => setToAdd(e.target.value)} aria-label={t("Pays à ajouter")}>
            <option value="">{t("Ajouter un pays…")}</option>
            {addable.map((country) => (
              <option key={country} value={country}>
                {t(country)}
              </option>
            ))}
          </Select>
          <Button type="button" variant="secondary" disabled={!toAdd} onClick={() => addCountry(toAdd)}>
            {t("Ajouter")}
          </Button>
        </div>
      </Field>

      {value.countries.map((country) => (
        <fieldset key={country} className="country-area">
          <legend>{t(country)}</legend>
          {fewOffers.includes(country) ? (
            <Alert kind="info">{t("Peu de nos sites d'offres couvrent ce pays : attendez-vous à moins de résultats.")}</Alert>
          ) : null}
          {country === "France" ? (
            <GeoPicker value={value.france} onChange={(france) => onChange({ ...value, france })} />
          ) : (
            <IntlGeoPicker
              country={country}
              value={value.intl[country] ?? emptyIntlGeo()}
              onChange={(geo) => onChange({ ...value, intl: { ...value.intl, [country]: geo } })}
            />
          )}
        </fieldset>
      ))}
    </div>
  );
}

interface IntlProps {
  country: string;
  value: IntlGeo;
  onChange: (value: IntlGeo) => void;
}

/** Zones (Länder, cantons, provinces…) and cities of a foreign country. */
export function IntlGeoPicker({ country, value, onChange }: IntlProps) {
  const schemaQuery = useQuery({
    queryKey: ["geo", "country", country],
    queryFn: () => get<CountryGeo>(countryPath(country)),
    staleTime: Infinity,
  });
  const schema = schemaQuery.data;
  const hasZones = (schema?.level1_options.length ?? 0) > 0;
  const hasZone = value.level1.length > 0 || value.level2.length > 0;
  const citiesEnabled = !!schema && (!hasZones || hasZone);

  const citiesQuery = useQuery({
    queryKey: ["geo", "country", country, "cities", value.level1, value.level2],
    queryFn: () => {
      const params = new URLSearchParams();
      value.level1.forEach((zone) => params.append("level1", zone));
      value.level2.forEach((zone) => params.append("level2", zone));
      const query = params.toString();
      return get<string[]>(`${countryPath(country)}/cities${query ? `?${query}` : ""}`);
    },
    enabled: citiesEnabled && !value.all_cities,
    staleTime: Infinity,
  });

  const [cityFilter, setCityFilter] = useState("");
  const suggestions = useMemo(() => {
    const needle = cityFilter.trim().toLocaleLowerCase();
    if (!needle) return [];
    return (citiesQuery.data ?? [])
      .filter((name) => name.toLocaleLowerCase().includes(needle) && !value.cities.includes(name))
      .slice(0, 12);
  }, [citiesQuery.data, cityFilter, value.cities]);

  function addCity(name: string) {
    onChange({ ...value, cities: [...value.cities, name] });
    setCityFilter("");
  }

  if (schemaQuery.isError) return <p className="muted">{t("Impossible de charger les zones de ce pays.")}</p>;
  if (!schema) return <p className="muted">{t("Chargement…")}</p>;

  return (
    <div className="geo">
      {hasZones ? (
        <Field label={t(schema.level1_label || "Zones")} group>
          <div className="chips">
            {schema.level1_options.map((zone) => (
              <button
                type="button"
                key={zone}
                className={`chip ${value.level1.includes(zone) ? "chip-on" : ""}`}
                aria-pressed={value.level1.includes(zone)}
                onClick={() => onChange({ ...value, level1: toggle(value.level1, zone) })}
              >
                {zone}
              </button>
            ))}
          </div>
        </Field>
      ) : null}

      {schema.level2_label && schema.level2_options.length > 0 ? (
        <Field label={t(schema.level2_label)} group>
          <div className="chips">
            {schema.level2_options.map((zone) => (
              <button
                type="button"
                key={zone}
                className={`chip ${value.level2.includes(zone) ? "chip-on" : ""}`}
                aria-pressed={value.level2.includes(zone)}
                onClick={() => onChange({ ...value, level2: toggle(value.level2, zone) })}
              >
                {zone}
              </button>
            ))}
          </div>
        </Field>
      ) : null}

      {citiesEnabled ? (
        <>
          <Checkbox
            label={hasZones ? t("Toutes les villes des zones choisies") : t("Toutes les villes du pays")}
            checked={value.all_cities}
            onChange={(e) => onChange({ ...value, all_cities: e.target.checked })}
          />
          {!value.all_cities ? (
            <Field label={t("Villes")} group hint={citiesQuery.isLoading ? t("Chargement des villes…") : undefined}>
              <div className="chips">
                {value.cities.map((city) => (
                  <button
                    type="button"
                    key={city}
                    className="chip chip-on"
                    onClick={() => onChange({ ...value, cities: value.cities.filter((c) => c !== city) })}
                  >
                    {city} ✕
                  </button>
                ))}
              </div>
              <TextInput
                placeholder={t("Tapez le nom d'une ville")}
                value={cityFilter}
                onChange={(e) => setCityFilter(e.target.value)}
                aria-label={t("Rechercher une ville ({country})", { country: t(country) })}
              />
              {cityFilter.trim() ? (
                <ul className="suggestions">
                  {suggestions.map((name) => (
                    <li key={name}>
                      <button type="button" onClick={() => addCity(name)}>
                        {name}
                      </button>
                    </li>
                  ))}
                  {suggestions.length === 0 && !citiesQuery.isLoading ? (
                    <li>
                      <button type="button" onClick={() => addCity(cityFilter.trim())}>
                        {t("Ajouter « {city} »", { city: cityFilter.trim() })}
                      </button>
                    </li>
                  ) : null}
                </ul>
              ) : null}
            </Field>
          ) : null}
        </>
      ) : (
        <p className="muted">{t("Choisissez d'abord au moins une zone pour voir les villes.")}</p>
      )}
    </div>
  );
}
