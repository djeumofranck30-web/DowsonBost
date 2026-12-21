import { describe, expect, it } from "vitest";
import { errorMessage } from "./client";
import { asList, franceGeoFromUser, profilePayload, validateFranceGeo } from "./profile";
import type { User } from "./types";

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

  it("sends France only and the first city as home city when France is edited", () => {
    const geo = {
      admin_regions: ["Île-de-France"],
      selected_departments: [{ code: "75", name: "Paris" }],
      selected_cities: ["Paris"],
      all_cities: false,
    };
    const payload = profilePayload(base, { geo });
    expect(payload.selected_countries).toEqual(["France"]);
    expect(payload.home_city).toBe("Paris");
    expect(franceGeoFromUser({ ...base, ...payload } as User).selected_cities).toEqual(["Paris"]);
  });
});

describe("errorMessage", () => {
  it("reads FastAPI string and validation errors", () => {
    expect(errorMessage({ detail: "Mot de passe incorrect" }, "x")).toBe("Mot de passe incorrect");
    expect(errorMessage({ detail: [{ msg: "field required" }] }, "x")).toBe("field required");
    expect(errorMessage("oops", "fallback")).toBe("fallback");
  });
});
