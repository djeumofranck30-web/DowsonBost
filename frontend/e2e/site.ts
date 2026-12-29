import { readFileSync, readdirSync } from "node:fs";
import { expect, type APIRequestContext, type Browser, type Page } from "@playwright/test";
import { MAILS_DIR } from "../playwright.config";

export const PASSWORD = "Exemple2026!";
export const ADMIN = { email: "admin@example.com", password: "AdminPass123!" };

interface Mail {
  to: string[];
  subject: string;
  text: string;
}

function mailsTo(address: string): Mail[] {
  return readdirSync(MAILS_DIR)
    .filter((name) => name.endsWith(".json"))
    .sort()
    .map((name) => JSON.parse(readFileSync(`${MAILS_DIR}/${name}`, "utf8")) as Mail)
    .filter((mail) => mail.to.includes(address));
}

/** The newest e-mail to this address that holds the pattern. E-mails leave a little after the page has answered. */
export async function fromMail(address: string, pattern: RegExp): Promise<string> {
  let found = "";
  await expect
    .poll(() => (found = mailsTo(address).map((mail) => pattern.exec(mail.text)?.[1] ?? "").filter(Boolean).at(-1) ?? ""), {
      message: `e-mail to ${address} with ${pattern}`,
    })
    .not.toBe("");
  return found;
}

export const codeFor = (address: string) => fromMail(address, /^([A-Z0-9]{8})$/m);

/** The same visitor never comes back: the limits per address must not stop the tests. */
let visitors = 0;
const visitor = () => ({ "X-Forwarded-For": `10.20.${Math.floor(++visitors / 250)}.${(visitors % 250) + 1}` });

/** A browser of its own, as if on another computer. Any error of the page fails the test. */
export async function newVisitor(browser: Browser, token = ""): Promise<Page> {
  const context = await browser.newContext({ extraHTTPHeaders: visitor(), reducedMotion: "reduce" });
  await context.addInitScript((token) => {
    // The guided tours cover the page.
    for (let user = 1; user < 100; user++) localStorage.setItem(`dowsonbost.tour.${user}`, "1");
    if (token && !localStorage.getItem("dowsonbost.token")) localStorage.setItem("dowsonbost.token", token);
  }, token);
  const page = await context.newPage();
  page.on("pageerror", (error) => {
    throw error;
  });
  // The page asks for something that its protection (PAGE_POLICY) refuses.
  page.on("console", (message) => {
    if (message.type() === "error" && message.text().includes("Content Security Policy")) throw new Error(message.text());
  });
  return page;
}

export type Call = <T = Record<string, never>>(method: string, path: string, data?: unknown) => Promise<T>;

/** Calls of the API, to prepare what a test does not check. */
export function caller(request: APIRequestContext, token = "", headers = visitor()): Call {
  return async <T>(method: string, path: string, data?: unknown) => {
    const answer = await request.fetch(path.startsWith("/api/") ? path : `/api${path}`, {
      method,
      data,
      headers: { ...headers, ...(token && { Authorization: `Bearer ${token}` }) },
    });
    if (!answer.ok()) throw new Error(`${method} ${path}: ${answer.status()} ${await answer.text()}`);
    return (await answer.json()) as T;
  };
}

export interface Account {
  id: number;
  token: string;
  call: Call;
}

async function signIn(request: APIRequestContext, email: string): Promise<Account> {
  // The first sign-in is refused, and sends the code that confirms the address.
  await request.fetch("/api/auth/login", { method: "POST", data: { email, password: PASSWORD }, headers: visitor() });
  const code = await codeFor(email);
  const { access_token: token, user } = await caller(request)<{ access_token: string; user: { id: number } }>("POST", "/auth/login", {
    email,
    password: PASSWORD,
    code,
  });
  return { id: user.id, token, call: caller(request, token) };
}

export async function admin(request: APIRequestContext): Promise<Call> {
  const { access_token } = await caller(request)<{ access_token: string }>("POST", "/api/admin/login", ADMIN);
  return caller(request, access_token);
}

/** A French company number: thirteen figures, then the one that makes the sum a multiple of ten. */
export function siret(start: number): string {
  const digits = String(start).padStart(13, "8");
  const sum = [...digits].reduce((total, digit, index) => {
    const value = Number(digit) * (index % 2 === 0 ? 2 : 1);
    return total + (value > 9 ? value - 9 : value);
  }, 0);
  return digits + String((10 - (sum % 10)) % 10);
}

export async function candidate(request: APIRequestContext, name: string, email: string): Promise<Account> {
  await caller(request)("POST", "/auth/register", { full_name: name, email, password: PASSWORD, phone: "0601020304", birth_date: "1995-04-12" });
  const account = await signIn(request, email);
  await account.call("PATCH", "/users/me", {
    full_name: name,
    home_city: "Lyon",
    postal_code: "69001",
    admin_regions: ["Auvergne-Rhône-Alpes"],
    selected_departments: [{ code: "69", name: "Rhône" }],
    selected_cities: ["Lyon"],
    country: "France",
    contract_type: "CDI",
    contract_types: ["CDI", "Alternance"],
    experience_level: "confirme",
    target_job_title: "Assistante administrative",
    phone: "0601020304",
    background: {
      headline: "Assistante administrative",
      summary: "Accueil et gestion",
      experiences: [
        { title: "Assistante administrative", company: "Atelier Rivoire", city: "Lyon", start: "2020-03", end: "", current: true, description: "Accueil" },
      ],
      education: [{ degree: "BTS SAM", school: "Ampère", start: "2016", end: "2018", current: false, level: "bac2", description: "" }],
      skills: [{ name: "Accueil" }, { name: "Excel" }],
      languages: [{ name: "Français", level: "native" }],
    },
  });
  return account;
}

export async function company(request: APIRequestContext, name: string, email: string, number: number): Promise<Account> {
  const call = caller(request);
  const { sectors } = await call<{ sectors: { value: string }[] }>("GET", "/meta/options");
  const { sizes } = await call<{ sizes: string[] }>("GET", "/meta/company");
  await call("POST", "/auth/register-company", {
    contact_name: "Paul Verneuil",
    phone: "0611223344",
    name,
    country: "France",
    registration_number: siret(number),
    sector: sectors[1].value,
    size: sizes[1],
    address: "1 rue de la Gare",
    postal_code: "69002",
    city: "Lyon",
    description: "Une PME lyonnaise",
    contact_role: "RH",
    email,
    password: PASSWORD,
  });
  const account = await signIn(request, email);
  await (await admin(request))("POST", `/api/admin/companies/${account.id}/status`, { status: "approved" });
  return account;
}

export async function school(request: APIRequestContext, name: string, email: string, number: number): Promise<Account> {
  await caller(request)("POST", "/auth/register-school", {
    contact_name: "Inès Roche",
    phone: "0622334455",
    contact_role: "Directrice",
    name,
    registration_number: siret(number),
    postal_code: "69003",
    city: "Lyon",
    email,
    password: PASSWORD,
  });
  const account = await signIn(request, email);
  await (await admin(request))("POST", `/api/admin/schools/${account.id}/status`, { status: "approved" });
  return account;
}

export const OFFER = {
  title: "Assistante administrative",
  description: "Vous accueillez les clients, suivez la facturation et tenez les plannings avec une équipe de quinze personnes.",
  country: "France",
  region: "Auvergne-Rhône-Alpes",
  department_code: "69",
  city: "Lyon",
  min_score: 0,
  status: "published",
  contract_type: "CDI",
  required_skills: ["Accueil", "Excel"],
};
