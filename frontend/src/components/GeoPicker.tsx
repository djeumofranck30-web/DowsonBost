import { useQueries, useQuery } from "@tanstack/react-query";
import { useMemo, useState } from "react";
import { get } from "../api/client";
import type { Department, FranceGeo, Region } from "../api/types";
import { Checkbox, Field, TextInput } from "./ui";
import { t } from "../i18n";

interface Props {
  value: FranceGeo;
  onChange: (value: FranceGeo) => void;
}

/** France search area: regions → departments → cities (or every city). */
export function GeoPicker({ value, onChange }: Props) {
  const regionsQuery = useQuery({
    queryKey: ["geo", "fr", "regions"],
    queryFn: () => get<Region[]>("/geo/fr/regions"),
    staleTime: Infinity,
  });
  const regions = regionsQuery.data ?? [];

  const availableDepartments = useMemo(
    () =>
      regions
        .filter((region) => value.admin_regions.includes(region.name))
        .flatMap((region) => region.departments.map((d) => ({ ...d, region: region.name }))),
    [regions, value.admin_regions],
  );

  const communeQueries = useQueries({
    queries: value.all_cities
      ? []
      : value.selected_departments.map((dept) => ({
          queryKey: ["geo", "fr", "communes", dept.code],
          queryFn: () => get<string[]>(`/geo/fr/departments/${dept.code}/communes`),
          staleTime: Infinity,
        })),
  });
  const communes = useMemo(() => {
    const names = new Set<string>();
    communeQueries.forEach((q) => q.data?.forEach((name) => names.add(name)));
    return [...names].sort((a, b) => a.localeCompare(b, "fr"));
  }, [communeQueries]);
  const communesLoading = communeQueries.some((q) => q.isLoading);

  const [cityFilter, setCityFilter] = useState("");
  const filteredCommunes = useMemo(() => {
    const needle = cityFilter.trim().toLocaleLowerCase("fr");
    if (!needle) return [];
    return communes
      .filter((name) => name.toLocaleLowerCase("fr").includes(needle) && !value.selected_cities.includes(name))
      .slice(0, 12);
  }, [communes, cityFilter, value.selected_cities]);

  function toggleRegion(name: string) {
    const admin_regions = value.admin_regions.includes(name)
      ? value.admin_regions.filter((r) => r !== name)
      : [...value.admin_regions, name];
    const selected_departments = value.selected_departments.filter(
      (d) => !d.region || admin_regions.includes(d.region),
    );
    onChange({ ...value, admin_regions, selected_departments });
  }

  function toggleDepartment(dept: Department) {
    const selected = value.selected_departments.some((d) => d.code === dept.code);
    const selected_departments = selected
      ? value.selected_departments.filter((d) => d.code !== dept.code)
      : [...value.selected_departments, dept];
    onChange({ ...value, selected_departments });
  }

  function addCity(name: string) {
    onChange({ ...value, selected_cities: [...value.selected_cities, name] });
    setCityFilter("");
  }

  function removeCity(name: string) {
    onChange({ ...value, selected_cities: value.selected_cities.filter((c) => c !== name) });
  }

  if (regionsQuery.isError) return <p className="muted">{t("Impossible de charger les régions.")}</p>;

  return (
    <div className="geo">
      <Field label={t("Régions")} group>
        <div className="chips">
          {regions.map((region) => (
            <button
              type="button"
              key={region.name}
              className={`chip ${value.admin_regions.includes(region.name) ? "chip-on" : ""}`}
              onClick={() => toggleRegion(region.name)}
              aria-pressed={value.admin_regions.includes(region.name)}
            >
              {region.name}
            </button>
          ))}
        </div>
      </Field>

      {availableDepartments.length > 0 ? (
        <Field label={t("Départements")} group>
          <div className="chips">
            {availableDepartments.map((dept) => {
              const on = value.selected_departments.some((d) => d.code === dept.code);
              return (
                <button
                  type="button"
                  key={dept.code}
                  className={`chip ${on ? "chip-on" : ""}`}
                  onClick={() => toggleDepartment(dept)}
                  aria-pressed={on}
                >
                  {dept.code} · {dept.name}
                </button>
              );
            })}
          </div>
        </Field>
      ) : null}

      {value.selected_departments.length > 0 ? (
        <>
          <Checkbox
            label={t("Toutes les villes des départements choisis")}
            checked={value.all_cities}
            onChange={(e) => onChange({ ...value, all_cities: e.target.checked })}
          />
          {!value.all_cities ? (
            <Field label={t("Villes")} group hint={communesLoading ? t("Chargement des villes…") : undefined}>
              <div className="chips">
                {value.selected_cities.map((city) => (
                  <button type="button" key={city} className="chip chip-on" onClick={() => removeCity(city)}>
                    {city} ✕
                  </button>
                ))}
              </div>
              <TextInput
                placeholder={t("Tapez le nom d'une ville")}
                value={cityFilter}
                onChange={(e) => setCityFilter(e.target.value)}
                aria-label={t("Rechercher une ville")}
              />
              {cityFilter.trim() ? (
                <ul className="suggestions">
                  {filteredCommunes.map((name) => (
                    <li key={name}>
                      <button type="button" onClick={() => addCity(name)}>
                        {name}
                      </button>
                    </li>
                  ))}
                  {filteredCommunes.length === 0 && !communesLoading ? (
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
      ) : null}
    </div>
  );
}
