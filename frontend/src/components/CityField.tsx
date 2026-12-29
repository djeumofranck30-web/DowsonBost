import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { useDeferredValue, useState, type KeyboardEvent } from "react";
import { get } from "../api/client";
import type { Department, FranceGeo } from "../api/types";
import { t } from "../i18n";
import { Icon } from "./Icon";
import { Checkbox, Field, TextInput } from "./ui";

export interface City {
  name: string;
  department: Department;
}

const MAX_CITIES = 8; // as many places as the analysis searches
const same = (one: City, other: City) => one.name === other.name && one.department.code === other.department.code;

/** The departments and the regions come with the cities. The whole departments by default: they hold more offers. */
export function areaOfCities(cities: City[], wide = true): FranceGeo {
  const departments = new Map(cities.map(({ department }) => [department.code, department]));
  return {
    admin_regions: [...new Set([...departments.values()].map(({ region }) => region ?? ""))],
    selected_departments: [...departments.values()],
    selected_cities: wide ? [] : [...new Set(cities.map(({ name }) => name))],
    all_cities: wide,
  };
}

/** French communes whose name or postcode is being typed. */
function useCities(typed: string) {
  const text = typed.trim();
  const asked = useDeferredValue(text);
  const { data, isError } = useQuery({
    queryKey: ["geo", "fr", "cities", asked],
    queryFn: () => get<City[]>(`/geo/fr/cities?q=${encodeURIComponent(asked)}`),
    enabled: asked.length >= 2,
    staleTime: Infinity,
    placeholderData: keepPreviousData,
  });
  const cities = text.length >= 2 && Array.isArray(data) ? data : [];
  return { cities, upToDate: asked === text, none: text.length >= 2 && (isError || (asked === text && data?.length === 0)) };
}

function Cities({ cities, onChoose }: { cities: City[]; onChoose: (city: City) => void }) {
  if (!cities.length) return null;
  return (
    <ul className="suggestions">
      {cities.map((city) => (
        <li key={`${city.name} ${city.department.code}`}>
          <button type="button" onClick={() => onChoose(city)}>
            {city.name}{" "}
            <span className="muted">
              ({city.department.code} · {city.department.name})
            </span>
          </button>
        </li>
      ))}
    </ul>
  );
}

function Chosen({ names, onRemove }: { names: string[]; onRemove: (index: number) => void }) {
  if (!names.length) return null;
  return (
    <div className="chips" role="group" aria-label={t("Villes choisies")}>
      {names.map((name, index) => (
        <button type="button" key={name} className="chip chip-remove" aria-label={t("Retirer {name}", { name })} onClick={() => onRemove(index)}>
          {name}
          <Icon name="close" size={14} />
        </button>
      ))}
    </div>
  );
}

/** Where to look for a job in France: one city or several, typed. */
export function CityField({ value, onChange }: { value: City[]; onChange: (cities: City[], wide: boolean) => void }) {
  const [typed, setTyped] = useState("");
  const [wide, setWide] = useState(true);
  const { cities, upToDate, none } = useCities(typed);
  const found = cities.filter((city) => !value.some((other) => same(city, other)));
  const departments = [...new Set(value.map(({ department }) => department.name))];

  function choose(city: City) {
    setTyped("");
    onChange([...value, city], wide);
  }
  function onKeyDown(event: KeyboardEvent) {
    if (event.key !== "Enter" || !typed.trim()) return;
    event.preventDefault(); // the form is not finished yet
    if (found.length && upToDate) choose(found[0]);
  }
  return (
    <div className="stack">
      {value.length < MAX_CITIES ? (
        <Field label={value.length ? t("Ajouter une autre ville") : t("Ville")} hint={t("Son nom ou son code postal")}>
          <TextInput autoComplete="off" placeholder={t("ex. Lyon")} value={typed} onChange={(event) => setTyped(event.target.value)} onKeyDown={onKeyDown} />
        </Field>
      ) : null}
      <div aria-live="polite">
        <Cities cities={found} onChoose={choose} />
        {none ? <p className="muted small">{t("Aucune ville trouvée en France. Vérifiez le nom, ou choisissez une région ci-dessous.")}</p> : null}
      </div>
      <Chosen names={value.map(({ name, department }) => `${name} (${department.code})`)} onRemove={(index) => onChange(value.filter((_, at) => at !== index), wide)} />
      {value.length ? (
        <Checkbox
          label={
            departments.length === 1
              ? t("Chercher aussi autour : tout le département {name}", { name: departments[0] })
              : t("Chercher aussi autour : tous les départements de ces villes ({names})", { names: departments.join(", ") })
          }
          checked={wide}
          onChange={(event) => {
            setWide(event.target.checked);
            onChange(value, event.target.checked);
          }}
        />
      ) : null}
    </div>
  );
}

/** « Lyon;Paris;Nan » : the places already added, then the one being typed. The server reads any of them. */
const split = (value: string) => {
  const all = value.split(";");
  return { added: all.slice(0, -1).map((place) => place.trim()).filter(Boolean), typed: all.at(-1) ?? "" };
};
export const cleanPlaces = (value: string) => [...new Set(value.split(";").map((place) => place.trim()).filter(Boolean))].join(";");
/** From an address: several places are all shown as added. */
export const placesToEdit = (value: string) => (value.includes(";") ? `${cleanPlaces(value)};` : value);

/** Free search: any city or region of the world, one or several. French cities are suggested. */
export function PlacesInput({ value, onChange }: { value: string; onChange: (value: string) => void }) {
  const { added, typed } = split(value);
  const [typing, setTyping] = useState(false);
  const { cities } = useCities(typing ? typed : "");
  const add = (place: string) => {
    setTyping(false);
    onChange(`${cleanPlaces([...added, place].join(";"))};`);
  };
  return (
    <div className="places">
      <Field label={added.length ? t("Ajouter une autre ville") : t("Ville ou région")}>
        <TextInput
          type="search"
          autoComplete="off"
          maxLength={100}
          placeholder={t("ex. Lyon")}
          value={typed}
          onChange={(event) => {
            setTyping(true);
            onChange([...added, event.target.value.replaceAll(";", " ")].join(";"));
          }}
        />
      </Field>
      <Cities cities={typing ? cities.filter(({ name }) => !added.includes(name)).slice(0, 5) : []} onChoose={({ name }) => add(name)} />
      {typed.trim() && added.length < MAX_CITIES - 1 ? (
        <button type="button" className="link-button" onClick={() => add(typed)}>
          {t("+ Ajouter une autre ville")}
        </button>
      ) : null}
      <Chosen names={added} onRemove={(index) => onChange([...added.filter((_, at) => at !== index), typed].join(";"))} />
    </div>
  );
}
