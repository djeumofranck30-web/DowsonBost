import type { CountryGeo, Department, FranceGeo, IntlGeo, SearchArea, User } from "./types";
import { t } from "../i18n";

// The backend stores some list fields as JSON text; accept both shapes.
export function asList<T>(value: T[] | string | null | undefined): T[] {
  if (Array.isArray(value)) return value;
  if (typeof value === "string" && value.trim()) {
    try {
      const parsed = JSON.parse(value);
      return Array.isArray(parsed) ? parsed : [];
    } catch {
      return value
        .split(",")
        .map((item) => item.trim())
        .filter(Boolean) as unknown as T[];
    }
  }
  return [];
}

export function franceGeoFromUser(user: User): FranceGeo {
  return {
    admin_regions: asList<string>(user.admin_regions),
    selected_departments: asList<Department>(user.selected_departments),
    selected_cities: asList<string>(user.selected_cities),
    all_cities: Boolean(user.all_cities),
  };
}

export function validateFranceGeo(geo: FranceGeo): string | null {
  if (geo.admin_regions.length === 0) return t("Choisissez au moins une région.");
  if (geo.selected_departments.length === 0) return t("Choisissez au moins un département.");
  if (!geo.all_cities && geo.selected_cities.length === 0) {
    return t("Choisissez au moins une ville, ou cochez « Toutes les villes ».");
  }
  return null;
}

function parseObject(value: unknown): Record<string, unknown> | null {
  if (value && typeof value === "object" && !Array.isArray(value)) return value as Record<string, unknown>;
  if (typeof value === "string" && value.trim()) {
    try {
      const parsed = JSON.parse(value);
      return parsed && typeof parsed === "object" && !Array.isArray(parsed) ? parsed : null;
    } catch {
      return null;
    }
  }
  return null;
}

export const emptyIntlGeo = (): IntlGeo => ({ level1: [], level2: [], cities: [], all_cities: false });

function intlGeoFrom(raw: unknown): IntlGeo {
  const geo = parseObject(raw) ?? {};
  const all = geo.all_cities;
  return {
    level1: asList<string>(geo.level1 as string[] | string | null),
    level2: asList<string>(geo.level2 as string[] | string | null),
    cities: asList<string>((geo.cities ?? geo.selected_cities) as string[] | string | null),
    all_cities: all === true || all === 1 || all === "1" || all === "true",
  };
}

export function searchAreaFromUser(user: User): SearchArea {
  const saved = asList<string>(user.selected_countries).filter(Boolean);
  const countries = saved.length ? saved : [user.country || "France"];
  const geoMap = parseObject(user.geo_by_country) ?? {};
  const intl: Record<string, IntlGeo> = {};
  for (const country of countries) {
    if (country !== "France") intl[country] = intlGeoFrom(geoMap[country]);
  }
  return { countries, france: franceGeoFromUser(user), intl };
}

/** Same rules as world_geo.validate_country_geo on the server. */
export function validateSearchArea(area: SearchArea, schemas: Record<string, CountryGeo | undefined> = {}): string | null {
  if (area.countries.length === 0) return t("Choisissez au moins un pays.");
  for (const country of area.countries) {
    if (country === "France") {
      const error = validateFranceGeo(area.france);
      if (error) return t("{country} : {problem}", { country: "France", problem: error.charAt(0).toLowerCase() + error.slice(1) });
      continue;
    }
    const geo = area.intl[country] ?? emptyIntlGeo();
    const zones = schemas[country]?.level1_options.length ?? 0;
    const hasZone = geo.level1.length > 0 || geo.level2.length > 0;
    if (geo.all_cities) {
      if (zones && !hasZone) return t("{country} : choisissez au moins une zone.", { country: t(country) });
    } else if (!hasZone && geo.cities.length === 0) {
      return zones
        ? t("{country} : choisissez au moins une zone ou une ville.", { country: t(country) })
        : t("{country} : choisissez au moins une ville, ou cochez « Toutes les villes ».", { country: t(country) });
    }
  }
  return null;
}

/** Nothing chosen yet: only the country shown at the start. */
export function areaIsBlank({ countries, france, intl }: SearchArea): boolean {
  if (countries.length !== 1) return false;
  if (countries[0] !== "France") {
    const geo = intl[countries[0]];
    return !geo || (!geo.level1.length && !geo.level2.length && !geo.cities.length && !geo.all_cities);
  }
  const { admin_regions, selected_departments, selected_cities } = france;
  return !admin_regions.length && !selected_departments.length && !selected_cities.length;
}

/** An account starts without a search: an analysis needs a job title and places. */
export const searchReady = (user: User): boolean =>
  Boolean(user.target_job_title?.trim()) && validateSearchArea(searchAreaFromUser(user)) === null;

const noFrance: FranceGeo = { admin_regions: [], selected_departments: [], selected_cities: [], all_cities: false };

/** Country and area fields of the sign-up and profile forms, as the server expects them. */
export function areaPayload(area: SearchArea, previousHomeCity = "") {
  const inFrance = area.countries.includes("France");
  const france = inFrance ? area.france : noFrance;
  const geo_by_country: Record<string, IntlGeo> = {};
  for (const country of area.countries) {
    if (country === "France") continue;
    const geo = area.intl[country] ?? emptyIntlGeo();
    geo_by_country[country] = { ...geo, cities: geo.all_cities ? [] : geo.cities };
  }
  return {
    country: area.countries[0] ?? "France",
    selected_countries: area.countries,
    geo_by_country,
    admin_regions: france.admin_regions,
    selected_departments: france.selected_departments,
    selected_cities: france.all_cities ? [] : france.selected_cities,
    all_cities: france.all_cities,
    // Without France the server would copy the home city into the French city list.
    home_city: !inFrance ? "" : france.all_cities ? previousHomeCity : france.selected_cities[0] ?? previousHomeCity,
  };
}

/** Fields sent to PATCH /users/me, keeping what the form does not edit. */
export function profilePayload(user: User, changes: Partial<User> & { area?: SearchArea }) {
  const merged = { ...user, ...changes };
  const area = changes.area;
  const savedCountries = asList<string>(user.selected_countries);
  // Not edited: keep the countries and areas exactly as they were saved.
  const geoFields = area
    ? areaPayload(area, merged.home_city ?? "")
    : {
        ...areaPayload(
          { countries: ["France"], france: franceGeoFromUser(user), intl: {} },
          merged.home_city ?? "",
        ),
        country: user.country ?? "France",
        selected_countries: savedCountries.length ? savedCountries : ["France"],
        geo_by_country: parseObject(user.geo_by_country),
      };
  return {
    full_name: merged.full_name,
    postal_code: merged.postal_code ?? "",
    ...geoFields,
    contract_types: merged.contract_types ?? [merged.contract_type ?? "CDI"],
    search_radius_km: merged.search_radius_km ?? 20,
    experience_level: merged.experience_level ?? "",
    target_sectors: asList<string>(merged.target_sectors),
    target_job_title: merged.target_job_title ?? "",
    job_max_age_days: merged.job_max_age_days ?? 7,
    phone: merged.phone ?? "",
    work_mode: merged.work_mode ?? "tous",
    salary_min: merged.salary_min ?? 0,
    pay_min: merged.pay_min ?? 0,
    pay_currency: merged.pay_currency ?? "",
    daily_rate: merged.daily_rate ?? 0,
    // Absent: the server keeps the one it has.
    background: changes.background,
  };
}
