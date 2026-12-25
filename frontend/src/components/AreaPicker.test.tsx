import { screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { useState } from "react";
import { afterEach, expect, it, vi } from "vitest";
import type { SearchArea } from "../api/types";
import { mockApi, renderPage } from "../test/utils";
import { AreaPicker } from "./AreaPicker";

afterEach(() => vi.unstubAllGlobals());

let latest: SearchArea | null = null;

function Harness() {
  const [area, setArea] = useState<SearchArea>({
    countries: ["France"],
    france: { admin_regions: [], selected_departments: [], selected_cities: [], all_cities: false },
    intl: {},
  });
  latest = area;
  return <AreaPicker value={area} onChange={setArea} />;
}

it("adds a foreign country, its zones and cities", async () => {
  const fetchMock = mockApi({
    "/api/meta/options": {
      countries: ["France", "Allemagne", "Suisse"],
      countries_with_few_offers: ["Suisse"],
      languages: [],
    },
    "/api/geo/fr/regions": [],
    "/api/geo/countries/Allemagne/cities": ["Augsburg", "München"],
    "/api/geo/countries/Allemagne": {
      country: "Allemagne",
      level1_label: "Länder",
      level1_options: ["Bayern", "Berlin"],
      level2_label: "",
      level2_options: [],
    },
  });
  renderPage(<Harness />);

  await screen.findByRole("option", { name: "Allemagne" });
  await userEvent.selectOptions(screen.getByLabelText("Pays à ajouter"), "Allemagne");
  await userEvent.click(screen.getByRole("button", { name: "Ajouter" }));
  expect(await screen.findByText("Choisissez d'abord au moins une zone pour voir les villes.")).toBeTruthy();

  await userEvent.click(screen.getByRole("button", { name: "Bayern" }));
  await userEvent.type(screen.getByLabelText("Rechercher une ville (Allemagne)"), "mün");
  await userEvent.click(await screen.findByRole("button", { name: "München" }));

  expect(latest?.countries).toEqual(["France", "Allemagne"]);
  expect(latest?.intl.Allemagne).toEqual({ level1: ["Bayern"], level2: [], cities: ["München"], all_cities: false });
  expect(fetchMock.mock.calls.map(([url]) => url)).toContain("/api/geo/countries/Allemagne/cities?level1=Bayern");

  await userEvent.click(screen.getByRole("button", { name: "Retirer France" }));
  expect(latest?.countries).toEqual(["Allemagne"]);
});

it("warns about a country that few job sites cover", async () => {
  const country = { level1_label: "", level1_options: [], level2_label: "", level2_options: [] };
  mockApi({
    "/api/meta/options": {
      countries: ["France", "Allemagne", "Sénégal"],
      countries_with_few_offers: ["Sénégal"],
      languages: [],
    },
    "/api/geo/fr/regions": [],
    "/api/geo/countries/Allemagne": { country: "Allemagne", ...country },
    "/api/geo/countries/S%C3%A9n%C3%A9gal": { country: "Sénégal", ...country },
  });
  renderPage(<Harness />);
  const warning = /Peu de nos sites d'offres couvrent ce pays/;

  await screen.findByRole("option", { name: "Sénégal" });
  await userEvent.selectOptions(screen.getByLabelText("Pays à ajouter"), "Allemagne");
  await userEvent.click(screen.getByRole("button", { name: "Ajouter" }));
  expect(screen.queryByText(warning)).toBeNull();

  await userEvent.selectOptions(screen.getByLabelText("Pays à ajouter"), "Sénégal");
  await userEvent.click(screen.getByRole("button", { name: "Ajouter" }));
  expect(screen.getByText(warning)).toBeTruthy();
});
