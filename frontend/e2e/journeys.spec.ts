import { expect, test } from "@playwright/test";
import { ADMIN, admin, candidate, codeFor, company, fromMail, newVisitor, OFFER, PASSWORD, school, siret } from "./site";

test("a company signs up, is approved, publishes an offer, and hires a candidate", async ({ browser, request }) => {
  test.setTimeout(150_000);
  const recruiter = await newVisitor(browser);

  await test.step("the company signs up", async () => {
    await recruiter.goto("/inscription-entreprise");
    await recruiter.getByLabel("E-mail professionnel").fill("rh@verdier.example");
    await recruiter.getByLabel("Mot de passe").fill(PASSWORD);
    await recruiter.getByLabel("Votre nom complet").fill("Ali Verdier");
    await recruiter.getByLabel("Téléphone").fill("0611223300");
    await recruiter.getByRole("button", { name: "Continuer" }).click();
    await recruiter.getByLabel("Nom de l'entreprise").fill("Maison Verdier");
    await recruiter.getByLabel("Numéro SIRET").fill(siret(1));
    await recruiter.getByLabel("Secteur").selectOption({ index: 1 });
    await recruiter.getByLabel("Nombre de salariés").selectOption({ index: 1 });
    await recruiter.getByLabel("Adresse du siège").fill("3 rue de la Gare");
    await recruiter.getByLabel("Code postal").fill("69002");
    await recruiter.getByLabel("Ville").fill("Lyon");
    await recruiter.getByRole("button", { name: "Créer mon compte" }).click();
    await recruiter.getByLabel(/^Code/).fill(await codeFor("rh@verdier.example"));
    await recruiter.getByRole("button", { name: "Confirmer" }).click();
    await expect(recruiter.getByRole("link", { name: "Mon entreprise" })).toBeVisible();
  });

  await test.step("the administrator approves it", async () => {
    const boss = await newVisitor(browser);
    await boss.goto("/dashboard");
    await boss.locator("#email").fill(ADMIN.email);
    await boss.locator("#password").fill(ADMIN.password);
    await boss.keyboard.press("Enter");
    await boss.locator("[data-tab=companies]").click();
    const row = boss.getByRole("row", { name: /Maison Verdier/ });
    await row.getByRole("button", { name: "Valider" }).click();
    await expect(row).toContainText("Validée");
  });

  await test.step("it publishes an offer", async () => {
    await recruiter.goto("/offres/nouvelle");
    await recruiter.getByLabel("Intitulé du poste").fill("Assistante administrative");
    await recruiter.getByLabel(/^Description/).fill(OFFER.description);
    await recruiter.getByLabel("Département").selectOption("69");
    await recruiter.getByLabel("Ville").fill("Lyon");
    await recruiter.getByRole("button", { name: "Continuer" }).click();
    await recruiter.getByLabel("Compétences obligatoires").fill("Accueil, Excel");
    await recruiter.getByRole("button", { name: "Continuer" }).click();
    await recruiter.getByRole("button", { name: "Publier l'offre" }).click();
    await expect(recruiter.getByRole("heading", { name: "Assistante administrative" })).toBeVisible();
    await expect(recruiter.getByText("Publiée", { exact: true }).first()).toBeVisible();
  });
  const offer = new URL(recruiter.url()).pathname;

  const camille = await candidate(request, "Camille Durand", "camille@example.com");
  const applicant = await newVisitor(browser, camille.token);
  await test.step("a candidate applies", async () => {
    await applicant.goto("/offres");
    await applicant.locator("article", { hasText: "Maison Verdier" }).getByRole("button", { name: "Postuler" }).click();
    await applicant.getByLabel(/^Message à l'entreprise/).fill("Bonjour, votre offre me plaît.");
    await applicant.getByRole("radio", { name: "Oui", exact: true }).check();
    await applicant.getByRole("button", { name: "Envoyer ma candidature" }).click();
    await applicant.getByRole("link", { name: "Candidature envoyée" }).click();
    await expect(applicant.getByText("Reçue").first()).toBeVisible();
    await fromMail("rh@verdier.example", /(Camille Durand|candidature)/i);
  });

  await test.step("the company reads the application and hires", async () => {
    await recruiter.goto(offer);
    const card = recruiter.locator("article", { hasText: "Camille Durand" }).first();
    await card.getByRole("button", { name: /Voir le CV/ }).click();
    await expect(card.getByText("Bonjour, votre offre me plaît.")).toBeVisible();
    await card.getByRole("combobox").selectOption({ label: "Recrutée" });
    await recruiter.getByRole("button", { name: /Confirmer|Marquer|Recrut/ }).first().click();
  });

  await test.step("the candidate knows it", async () => {
    await applicant.goto("/candidatures");
    await expect(applicant.getByText("Recrutée").first()).toBeVisible();
  });
});

test("a candidate signs up, confirms the e-mail, signs out and signs in again", async ({ browser }) => {
  const page = await newVisitor(browser);
  await page.goto("/inscription");
  await page.getByLabel("Nom complet").fill("Nina Roussel");
  await page.getByLabel("E-mail").fill("nina@example.com");
  await page.getByLabel("Date de naissance").fill("1996-05-20");
  await page.getByLabel("Mot de passe").fill(PASSWORD);
  await page.getByRole("button", { name: "Créer mon compte" }).click();
  await page.getByLabel(/^Code/).fill(await codeFor("nina@example.com"));
  await page.getByRole("button", { name: "Confirmer" }).click();
  await expect(page.getByRole("heading", { name: /Bonjour Nina/ })).toBeVisible();

  await page.getByRole("button", { name: "Se déconnecter" }).click();
  await page.goto("/connexion");
  await page.getByLabel("E-mail").fill("nina@example.com");
  await page.getByLabel("Mot de passe").fill("Mauvais2026!");
  await page.getByRole("button", { name: "Se connecter" }).click();
  await expect(page.getByRole("alert")).toBeVisible();
  await page.getByLabel("Mot de passe").fill(PASSWORD);
  await page.getByRole("button", { name: "Se connecter" }).click();
  await expect(page.getByRole("heading", { name: /Bonjour Nina/ })).toBeVisible();
});

test("a student joins a class with the link of the school, which counts them", async ({ browser, request }) => {
  const ampere = await school(request, "CFA Ampère", "dir@ampere.example", 2);
  const adviser = await newVisitor(browser, ampere.token);
  await adviser.goto("/eleves");
  await adviser.getByLabel("Nouveau groupe").fill("BTS Gestion 1");
  await adviser.getByRole("button", { name: "Créer le groupe" }).click();
  const link = await adviser.locator("input[readonly]").first().inputValue();
  expect(link).toContain("/ecole#g-");

  const lina = await candidate(request, "Lina Costa", "lina@example.com");
  const student = await newVisitor(browser, lina.token);
  await student.goto(link);
  await expect(student.getByText("Votre groupe : BTS Gestion 1")).toBeVisible();
  await student.getByLabel(/J'accepte que CFA Ampère/).check();
  await student.getByRole("button", { name: /Rejoindre|Envoyer|Demander/ }).click();
  await expect(student.getByText(/réponse|répond/i).first()).toBeVisible();

  await adviser.goto("/");
  await adviser.getByRole("button", { name: /Accepter/ }).first().click();
  await adviser.goto("/eleves");
  await expect(adviser.getByText(/élèves : 1/)).toBeVisible();
});

test("a suspicious offer waits for the administrator", async ({ browser, request }) => {
  const alba = await company(request, "Groupe Alba", "rh@alba.example", 3);
  await alba.call("POST", "/company/offers", {
    ...OFFER,
    title: "Agent à domicile",
    description: `${OFFER.description} Gagnez 300 euros par jour. Envoyez 50 euros de frais de dossier et une copie de votre carte d'identité sur WhatsApp.`,
  });
  const visitor = await newVisitor(browser, (await candidate(request, "Yanis Petit", "yanis@example.com")).token);
  await visitor.goto("/offres");
  await expect(visitor.getByRole("heading", { level: 1 })).toBeVisible();
  await expect(visitor.getByText("Agent à domicile")).toHaveCount(0);
  const { offers } = await (await admin(request))<{ offers: { title: string }[] }>("GET", "/api/admin/offers/checking");
  expect(offers.map((offer) => offer.title)).toEqual(["Agent à domicile"]);
});

test("a minor needs a parent's agreement before the AI opens", async ({ browser }) => {
  const page = await newVisitor(browser);
  const now = new Date();
  const seventeen = new Date(Date.UTC(now.getUTCFullYear() - 17, 0, 1)).toISOString().slice(0, 10);
  await page.goto("/inscription");
  await page.getByLabel("Nom complet").fill("Zoé Lambert");
  await page.getByLabel("E-mail").fill("zoe@example.com");
  await page.getByLabel("Date de naissance").fill(seventeen);
  await expect(page.getByText(/il faudra l'accord d'un parent/)).toBeVisible();
  await page.getByLabel("Mot de passe").fill(PASSWORD);
  await page.getByRole("button", { name: "Créer mon compte" }).click();
  await page.getByLabel(/^Code/).fill(await codeFor("zoe@example.com"));
  await page.getByRole("button", { name: "Confirmer" }).click();

  await page.getByLabel("E-mail de votre parent").fill("parent.lambert@example.com");
  await page.getByRole("button", { name: "Envoyer la demande" }).click();
  await expect(page.getByText("En attente de l'accord de votre parent")).toBeVisible();

  const parent = await newVisitor(browser);
  await parent.goto(await fromMail("parent.lambert@example.com", /(http\S+accord-parental#\S+)/));
  await parent.getByLabel("Votre nom complet").fill("Anne Lambert");
  await parent.getByLabel(/l'autorité parentale/).check();
  await parent.getByRole("button", { name: "Donner mon accord" }).click();
  await expect(parent.getByText(/Merci Anne Lambert/)).toBeVisible();

  await page.reload();
  await expect(page.getByRole("heading", { name: /Bonjour Zoé/ })).toBeVisible();
  await expect(page.getByText("En attente de l'accord de votre parent")).toHaveCount(0);

  await parent.getByRole("button", { name: "Retirer mon accord" }).click();
  await expect(parent.getByText(/Votre accord est retiré/)).toBeVisible();
  await page.reload();
  await expect(page.getByText(/Votre parent a retiré son accord/)).toBeVisible();
});

test("a page that stops for a candidate becomes an alert, from which the team writes to them", async ({ browser, request }) => {
  const nora = await candidate(request, "Nora Petit", "nora.petit@example.com");
  const visitor = await newVisitor(browser, nora.token);
  await visitor.route("**/api/me/workspace*", (route) => route.fulfill({ json: {} }));
  const told = visitor.waitForResponse((answer) => answer.url().endsWith("/support/failures"));
  await visitor.goto("/");
  await expect(visitor.getByText("Cette page a rencontré un problème.")).toBeVisible();
  expect((await told).status()).toBe(204);

  const boss = await newVisitor(browser);
  await boss.goto("/dashboard");
  await boss.locator("#email").fill(ADMIN.email);
  await boss.locator("#password").fill(ADMIN.password);
  await boss.keyboard.press("Enter");
  const card = boss.locator("#alerts-feed article", { hasText: "Nora Petit" });
  await expect(card).toContainText("Panne · Accueil");
  await card.getByRole("button", { name: "Écrire à ce compte" }).click();
  await expect(boss.getByLabel("Votre réponse")).toHaveValue(/page « Accueil »/);
});
