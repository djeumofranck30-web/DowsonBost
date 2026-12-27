import { expect, it } from "vitest";
import { asTextList, scoreTone } from "./format";

it("flattens LLM fields into readable lines", () => {
  expect(asTextList("ok")).toEqual(["ok"]);
  expect(asTextList(["a", { skill: "SQL", level: "fort" }])).toEqual(["a", "SQL — fort"]);
  expect(asTextList({ acquises: ["Python", "SQL"] })).toEqual(["acquises : Python, SQL"]);
  expect(asTextList({ presentes: ["Python"], manquantes: [], alignement_niveau: "bon" })).toEqual([
    "Présentes : Python",
    "Niveau : bon",
  ]);
  expect(
    asTextList({
      niveau_offre: "confirme",
      cv_outils: ["Excel"],
      experiences_pertinentes: [{ poste: "Assistante", duree: "3 ans", secteur: "" }, { poste: "Secrétaire" }],
    }),
  ).toEqual(["Niveau demandé : confirmé", "Outils de votre CV : Excel", "Expériences en rapport : Assistante — 3 ans, Secrétaire"]);
  expect(asTextList(null)).toEqual([]);
});

it("colours scores", () => {
  expect(scoreTone(80)).toBe("high");
  expect(scoreTone(60)).toBe("mid");
  expect(scoreTone(10)).toBe("low");
});
