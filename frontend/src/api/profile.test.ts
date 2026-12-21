import { describe, expect, it } from "vitest";
import { errorMessage } from "./client";
import { asList, franceGeoFromUser, profilePayload, searchAreaFromUser, validateFranceGeo, validateSearchArea } from "./profile";
import type { FranceGeo, SearchArea, User } from "./types";

const base: User = { id: 1, full_name: "Jane Doe", email: "jane@example.com" };

describe("asList", () => {
  it("reads arrays, JSON text and comma lists", () => {
    expect(asList(["a"])).toEqual(["a"]);
    expect(asList('["a","b"]')).toEqual(["a", "b"]);
    expect(asList("a, b")).toEqual(["a", "b"]);
    expect(asList(null)).toEqual([]);
  });
});

describe("validateFranceGeo", () => {
  it("requires region, department and a city unless all cities", () => {
    const geo = { admin_regions: [], selected_departments: [], selected_cities: [], all_cities: false };
    expect(validateFranceGeo(geo)).toMatch(/région/);
    expect(validateFranceGeo({ ...geo, admin_regions: ["Île-de-France"] })).toMatch(/département/);
    const withDept = { ...geo, admin_regions: ["Île-de-France"], selected_departments: [{ code: "75", name: "Paris" }] };
    expect(validateFranceGeo(withDept)).toMatch(/ville/);
    expect(validateFranceGeo({ ...withDept, all_cities: true })).toBeNull();
  });
});

describe("profilePayload", () => {
  it("keeps a multi-country search untouched when France was not edited", () => {
    const user: User = {
      ...base,
      country: "Belgique",
      selected_countries: '["Belgique","France"]',
      geo_by_country: '{"Belgique":{"cities":["Bruxelles"]}}',
    };
    const payload = profilePayload(user, { full_name: "Jane D." });
    expect(payload.selected_countries).toEqual(["Belgique", "France"]);
    expect(payload.geo_by_country).toEqual({ Belgique: { cities: ["Bruxelles"] } });
    expect(payload.full_name).toBe("Jane D.");
  });

  it("sends France only and the first city as home city when France alone is edited", () => {
    const france = {
      admin_regions: ["Île-de-France"],
      selected_departments: [{ code: "75", name: "Paris" }],
      selected_cities: ["Paris"],
      all_cities: false,
    };
    const payload = profilePayload(base, { area: { countries: ["France"], france, intl: {} } });
    expect(payload.selected_countries).toEqual(["France"]);
    expect(payload.geo_by_country).toEqual({});
    expect(payload.home_city).toBe("Paris");
    expect(franceGeoFromUser({ ...base, ...payload } as User).selected_cities).toEqual(["Paris"]);
  });

  it("sends every country and the zones of the foreign ones", () => {
    const user: User = {
      ...base,
      selected_countries: '["Allemagne","France"]',
      geo_by_country: '{"Allemagne":{"level1":["Bayern"],"cities":["München"],"all_cities":false}}',
      admin_regions: '["Bretagne"]',
      selected_departments: '[{"code":"35","name":"Ille-et-Vilaine"}]',
      all_cities: 1,
    };
    const area = searchAreaFromUser(user);
    expect(area.countries).toEqual(["Allemagne", "France"]);
    expect(area.intl.Allemagne).toEqual({ level1: ["Bayern"], level2: [], cities: ["München"], all_cities: false });
    area.intl.Allemagne = { ...area.intl.Allemagne, all_cities: true };
    const payload = profilePayload(user, { area });
    expect(payload.country).toBe("Allemagne");
    expect(payload.geo_by_country).toEqual({
      Allemagne: { level1: ["Bayern"], level2: [], cities: [], all_cities: true },
    });
    expect(payload.admin_regions).toEqual(["Bretagne"]);
  });

  it("clears the French fields when France is removed", () => {
    const area = {
      countries: ["Suisse"],
      france: franceGeoFromUser({ ...base, admin_regions: ["Bretagne"] }),
      intl: { Suisse: { level1: [], level2: [], cities: ["Genève"], all_cities: false } },
    };
    const payload = profilePayload({ ...base, home_city: "Rennes" }, { area });
    expect(payload.admin_regions).toEqual([]);
    expect(payload.home_city).toBe("");
  });
});

describe("validateSearchArea", () => {
  const empty: FranceGeo = { admin_regions: [], selected_departments: [], selected_cities: [], all_cities: false };
  const schema = { country: "Suisse", level1_label: "Cantons", level1_options: ["Genève"], level2_label: "", level2_options: [] };

  it("needs a country and checks each one", () => {
    expect(validateSearchArea({ countries: [], france: empty, intl: {} })).toMatch(/pays/);
    expect(validateSearchArea({ countries: ["France"], france: empty, intl: {} })).toMatch(/^France : choisissez au moins une région/);
    const swiss: SearchArea = {
      countries: ["Suisse"],
      france: empty,
      intl: { Suisse: { level1: [], level2: [], cities: [], all_cities: false } },
    };
    expect(validateSearchArea(swiss, { Suisse: schema })).toMatch(/zone ou une ville/);
    swiss.intl.Suisse.all_cities = true;
    expect(validateSearchArea(swiss, { Suisse: schema })).toMatch(/au moins une zone/);
    swiss.intl.Suisse.level1 = ["Genève"];
    expect(validateSearchArea(swiss, { Suisse: schema })).toBeNull();
  });
});

describe("errorMessage", () => {
  it("reads FastAPI string and validation errors", () => {
    expect(errorMessage({ detail: "Mot de passe incorrect" }, "x")).toBe("Mot de passe incorrect");
    expect(errorMessage({ detail: [{ msg: "field required" }] }, "x")).toBe("field required");
    expect(errorMessage("oops", "fallback")).toBe("fallback");
  });
});
