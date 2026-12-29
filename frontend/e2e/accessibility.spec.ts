import AxeBuilder from "@axe-core/playwright";
import { expect, test, type Page } from "@playwright/test";
import { ADMIN, candidate, company, newVisitor, OFFER, school } from "./site";

/** The rules of WCAG 2.2, level AA, that a program can check. */
const RULES = ["wcag2a", "wcag2aa", "wcag21a", "wcag21aa", "wcag22aa"];

async function check(page: Page, where: string) {
  await page.waitForLoadState("networkidle");
  await expect(page.getByText("Chargement…")).toHaveCount(0);
  await page.evaluate(() => document.querySelectorAll("details").forEach((fold) => (fold.open = true)));
  await page.waitForLoadState("networkidle"); // some folds load their content when they open
  const { violations } = await new AxeBuilder({ page }).withTags(RULES).analyze();
  const found = violations.flatMap(({ id, nodes }) => nodes.map((node) => `${id}: ${node.target.join(" ")} ${node.any[0]?.message ?? ""}`));
  expect.soft(found, where).toEqual([]);
  const overflow = await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);
  expect.soft(overflow, `${where}: wider than the screen`).toBeLessThanOrEqual(0);
}

const PAGES = {
  visitor: ["/", "/emplois", "/invitation", "/connexion", "/inscription", "/inscription-entreprise", "/inscription-ecole", "/mot-de-passe-oublie", "/confidentialite", "/conditions", "/regles", "/avis", "/mentions-legales"],
  candidate: ["/", "/simulation", "/reconversion", "/extension", "/enregistrer", "/parrainage", "/nouveau-poste", "/analyse", "/offres", "/emplois", "/alternance", "/entreprises", "/rencontres", "/salaires", "/candidatures", "/alertes", "/messages", "/support", "/profil", "/profil?onglet=parcours", "/profil?onglet=compte"],
  company: ["/", "/offres/nouvelle", "/offres/importer", "/offres/OFFER/modifier", "/offres/OFFER", "/offres/OFFER/comparer?COMPARED", "/statistiques", "/candidats", "/vivier", "/messages", "/rencontres", "/contrats", "/recommander", "/support", "/profil", "/profil?onglet=infos", "/profil?onglet=equipe", "/profil?onglet=compte"],
  school: ["/", "/eleves", "/offres", "/rencontres", "/contrats", "/bilan", "/recommander", "/support", "/profil", "/profil?onglet=page", "/profil?onglet=equipe", "/profil?onglet=compte"],
};
const ADMIN_TABS = ["overview", "follow", "companies", "schools", "checking", "reports", "testimonials", "reviews", "collection", "support", "features", "team"];

const tokens = { visitor: "", candidate: "", company: "", school: "" };
let offer = 0;
let compared = "";

test.beforeAll(async ({ request }) => {
  const [firm, ampere, camille] = [
    await company(request, "Cabinet Lorme", "rh@lorme.example", 11),
    await school(request, "Lycée Ampère", "dir@lycee.example", 12),
    await candidate(request, "Emma Leroy", "emma@example.com"),
  ];
  offer = (await firm.call<{ id: number }>("POST", "/company/offers", { ...OFFER, title: "Assistante de gestion" })).id;
  await camille.call("POST", `/company-offers/${offer}/apply`, { message: "Bonjour" });
  await camille.call("POST", "/api/api/support/requests", { subject: "Mon score a changé", category: "cv", body: "Pourquoi ?" });
  const other = await candidate(request, "Karim Haddad", "karim@example.com");
  await other.call("POST", `/company-offers/${offer}/apply`, { message: "Bonjour" });
  const { applications } = await firm.call<{ applications: { id: number }[] }>("GET", `/company/offers/${offer}/applications`);
  compared = applications.map(({ id }) => `ids=${id}`).join("&");
  const day = (after: number) => new Date(Date.now() + after * 86_400_000).toISOString().slice(0, 10);
  await camille.call("PUT", "/me/new-job", { title: "Vendeuse", contract: "cdi", started_on: day(-20), trial_end: day(40) });
  await camille.call("POST", "/me/new-job/moods", { mood: 4, day: day(-1) });
  await camille.call("POST", "/me/new-job/moods", { mood: 2, day: day(0) });
  await ampere.call("POST", "/school/groups", { name: "BTS Gestion" });
  await ampere.call("POST", "/school/events", {
    title: "Forum",
    description: "Dix entreprises viennent avec leurs offres.",
    place: "Lyon",
    audience: "all",
    companies: true,
    seats: 0,
    duration: 120,
    starts_at: new Date(Date.now() + 10 * 86_400_000).toISOString(),
  });
  Object.assign(tokens, { candidate: camille.token, company: firm.token, school: ampere.token });
});

for (const who of Object.keys(PAGES) as (keyof typeof PAGES)[]) {
  for (const theme of ["light", "dark"] as const) {
    test(`pages of a ${who}, ${theme}`, async ({ browser }) => {
      test.setTimeout(120_000);
      const page = await newVisitor(browser, tokens[who]);
      await page.addInitScript((theme) => localStorage.setItem("dowsonbost.theme", theme), theme);
      // As a phone, then as a computer. Higher than any page: a visitor scrolls past the buttons that float
      // over the text, the program takes them for an obstacle.
      await page.setViewportSize({ width: theme === "dark" ? 390 : 1280, height: 9000 });
      for (const path of PAGES[who]) {
        await page.goto(path.replace("OFFER", String(offer)).replace("COMPARED", compared));
        await check(page, `${path} (${theme})`);
        // The next steps of a form in several.
        for (const step of (await page.locator(".stairs [data-opens]").all()).slice(1)) {
          if (!path.endsWith("/modifier")) break; // a new one opens them when the first is filled in
          await step.click();
          await check(page, `${path}, ${await step.innerText()} (${theme})`);
        }
      }
    });
  }
}

test("pages of the administrator", async ({ browser }) => {
  const page = await newVisitor(browser);
  await page.goto("/dashboard");
  await check(page, "sign-in");
  await page.locator("#email").fill(ADMIN.email);
  await page.locator("#password").fill(ADMIN.password);
  await page.keyboard.press("Enter");
  for (const tab of ADMIN_TABS) {
    await page.locator(`[data-tab=${tab}]`).click();
    if (tab === "support") await page.getByRole("button", { name: /Mon score a changé/ }).click();
    await check(page, tab);
  }
});
