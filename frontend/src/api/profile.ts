import type { Department, FranceGeo, User } from "./types";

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
  if (geo.admin_regions.length === 0) return "Choisissez au moins une région.";
  if (geo.selected_departments.length === 0) return "Choisissez au moins un département.";
  if (!geo.all_cities && geo.selected_cities.length === 0) {
    return "Choisissez au moins une ville, ou cochez « Toutes les villes ».";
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

/** True when the profile targets other countries than France (not editable here yet). */
export function hasForeignCountries(user: User): boolean {
  const countries = asList<string>(user.selected_countries);
  return countries.some((country) => country !== "France");
}

function countryFields(user: User, franceEdited: boolean) {
  if (franceEdited || !hasForeignCountries(user)) {
    return { country: "France", selected_countries: ["France"], geo_by_country: null };
  }
  // Keep the multi-country search exactly as it was saved.
  return {
    country: user.country ?? "France",
    selected_countries: asList<string>(user.selected_countries),
    geo_by_country: parseObject(user.geo_by_country),
  };
}

/** Fields sent to PATCH /users/me, keeping what the form does not edit. */
export function profilePayload(user: User, changes: Partial<User> & { geo?: FranceGeo }) {
  const merged = { ...user, ...changes };
  const geo = changes.geo ?? franceGeoFromUser(user);
  return {
    full_name: merged.full_name,
    home_city: geo.all_cities ? merged.home_city ?? "" : geo.selected_cities[0] ?? merged.home_city ?? "",
    postal_code: merged.postal_code ?? "",
    admin_regions: geo.admin_regions,
    selected_departments: geo.selected_departments,
    selected_cities: geo.all_cities ? [] : geo.selected_cities,
    all_cities: geo.all_cities,
    ...countryFields(user, changes.geo !== undefined),
    contract_type: merged.contract_type ?? "CDI",
    search_radius_km: merged.search_radius_km ?? 20,
    experience_level: merged.experience_level ?? "confirme",
    target_sectors: asList<string>(merged.target_sectors),
    target_job_title: merged.target_job_title ?? "",
    job_max_age_days: merged.job_max_age_days ?? 7,
    phone: merged.phone ?? "",
    work_mode: merged.work_mode ?? "tous",
    salary_min: merged.salary_min ?? 0,
    skills_text: merged.skills_text ?? "",
    diplomas_text: merged.diplomas_text ?? "",
    experiences_text: merged.experiences_text ?? "",
    daily_rate: merged.daily_rate ?? 0,
    portfolio_url: merged.portfolio_url ?? "",
  };
}
