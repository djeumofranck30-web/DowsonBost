import { CurrencyField } from "../components/PayFields";
import { currencySymbol, usePay } from "../lib/pay";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useState, type FormEvent } from "react";
import { Link } from "react-router-dom";
import { del, get, getBlob, patch, post, setToken } from "../api/client";
import { EMPTY_BACKGROUND, fillEmptyParts, type Background, type CvReading } from "../api/background";
import { areaIsBlank, profilePayload, searchAreaFromUser, searchReady, validateSearchArea } from "../api/profile";
import type { SearchArea, User } from "../api/types";
import { useAuth } from "../auth/AuthContext";
import { AreaPicker, useCountrySchemas } from "../components/AreaPicker";
import { BackgroundFields } from "../components/BackgroundFields";
import { LanguageSelect } from "../components/LanguageSelect";
import { CalendarCard } from "../components/CalendarCard";
import { MyPools } from "../components/MyPools";
import { MySchoolCard } from "../components/MySchool";
import { SiteReviewCard } from "../components/SiteReview";
import { TestimonialCard } from "../components/TestimonialCard";
import { ProfilePhotoEditor } from "../components/ProfilePhoto";
import { ProfileProgress } from "../components/ProfileProgress";
import { PreferredSectors, SearchFields, searchValuesFrom, useFormOptions, type SearchValues } from "../components/SearchFields";
import { Panel, Tabs } from "../components/Panels";
import { Alert, Button, Field, FoldCard, Select, showInvalid, TextInput } from "../components/ui";
import { MyCvFile } from "../components/CvFile";
import { CvStyle } from "../components/CvStyle";
import { EmailCard } from "../components/EmailCard";
import { TwoFactorCard } from "../components/TwoFactorCard";
import { downloadText } from "../lib/download";
import { msg, rich, t } from "../i18n";
import { VisibilityCard } from "./MatchingOffersPage";

const WORK_MODES: Array<[string, string]> = [
  ["tous", msg("Peu importe")],
  ["remote", msg("Télétravail")],
  ["hybrid", msg("Hybride")],
  ["onsite", msg("Présentiel")],
];

const shorten = (parts: Array<string | null | undefined>) => parts.filter(Boolean).join(" · ");

function areaSummary(area: SearchArea): string {
  return shorten(
    area.countries.map((country) => {
      const geo = country === "France" ? area.france : area.intl[country];
      const name = t(country);
      if (!geo) return name;
      const zones =
        "selected_departments" in geo ? geo.selected_departments.map((d) => d.name) : [...geo.level2, ...geo.level1];
      const places = geo.all_cities ? zones : "selected_cities" in geo ? geo.selected_cities : geo.cities;
      const names = places.length ? places : zones;
      const more = names.length > 2 ? ` +${names.length - 2}` : "";
      return names.length ? `${name} (${names.slice(0, 2).join(", ")}${more})` : name;
    }),
  );
}

const TABS = [
  { id: "recherche", label: msg("Ma recherche") },
  { id: "parcours", label: msg("Mon parcours") },
  { id: "compte", label: msg("Mon compte") },
] as const;
type ProfileTab = (typeof TABS)[number]["id"];

/** One form for the search and the background: a change in one is saved with the other. */
function ProfileForm({ user, tab }: { user: User; tab: ProfileTab }) {
  const { setUser } = useAuth();
  const queryClient = useQueryClient();
  const [identity, setIdentity] = useState({
    full_name: user.full_name ?? "",
    phone: user.phone ?? "",
  });
  const [search, setSearch] = useState<SearchValues>(() => searchValuesFrom(user));
  const [area, setArea] = useState<SearchArea>(() => searchAreaFromUser(user));
  const schemas = useCountrySchemas(area.countries);
  const [background, setBackground] = useState<Background>(user.background ?? EMPTY_BACKGROUND);
  // Kept as text so that an empty box means "no minimum".
  const [filters, setFilters] = useState({
    work_mode: user.work_mode || "tous",
    salary: user.pay_min || user.salary_min ? String(user.pay_min || user.salary_min) : "",
    // Empty: the one of the first country of the search.
    currency: user.pay_currency || (user.salary_min ? "EUR" : ""),
    daily_rate: user.daily_rate ? String(user.daily_rate) : "",
  });
  const [error, setError] = useState("");
  const searchLater = !searchReady(user);
  const pay = usePay(area.countries[0] ?? "France");
  const currency = filters.currency || pay.local;

  function onImport(found: CvReading) {
    setBackground(found.background);
    onRead(found);
  }

  function onRead(found: CvReading) {
    setBackground((current) => fillEmptyParts(current, found.background));
    setSearch((current) => ({
      ...current,
      target_job_title: current.target_job_title || found.target_job_title,
      experience_level: current.experience_level || found.experience_level,
    }));
  }

  const save = useMutation({
    mutationFn: () =>
      patch<{ message: string; user: User }>(
        "/users/me",
        profilePayload(user, {
          ...identity,
          ...search,
          background,
          work_mode: filters.work_mode,
          salary_min: currency === "EUR" ? Number(filters.salary) || 0 : 0,
          pay_min: currency === "EUR" ? 0 : Number(filters.salary) || 0,
          pay_currency: Number(filters.salary) ? currency : "",
          daily_rate: Number(filters.daily_rate) || 0,
          area,
        }),
      ),
    onSuccess: (res) => {
      setUser(res.user);
      queryClient.invalidateQueries({ queryKey: ["workspace"] });
    },
  });

  function onSubmit(event: FormEvent) {
    event.preventDefault();
    // The search can wait; once it is there, it stays complete.
    const geoError = searchLater && areaIsBlank(area) ? null : validateSearchArea(area, schemas);
    setError(geoError ?? "");
    if (!geoError) save.mutate();
  }

  return (
    <form onSubmit={onSubmit} onInvalidCapture={showInvalid} className="page" hidden={tab === "compte"}>
      <Panel id="recherche" current={tab}>
      <FoldCard voice="search" id="search" title={t("Recherche")} open>
        <div className="stack">
          <SearchFields value={search} onChange={setSearch} optional={searchLater}>
            <Field label={t("Télétravail")}>
              <Select value={filters.work_mode} onChange={(e) => setFilters({ ...filters, work_mode: e.target.value })}>
                {WORK_MODES.map(([value, label]) => (
                  <option key={value} value={value}>
                    {t(label)}
                  </option>
                ))}
              </Select>
            </Field>
            {search.contract_types.includes("Freelance") ? (
              <Field label={t("Tarif journalier (€)")} hint={t("Facultatif")}>
                <TextInput
                  type="number"
                  min={0}
                  max={5000}
                  value={filters.daily_rate}
                  onChange={(e) => setFilters({ ...filters, daily_rate: e.target.value })}
                />
              </Field>
            ) : null}
            {search.contract_types.some((contract) => contract !== "Freelance") ? (
              <>
                <CurrencyField value={currency} country={area.countries[0] ?? "France"} onChange={(chosen) => setFilters({ ...filters, currency: chosen })} />
                <Field
                  label={
                    currency === "EUR"
                      ? t("Salaire minimum (€ brut par an)")
                      : pay.periodOf(currency) === "month"
                        ? t("Salaire minimum ({currency} brut par mois)", { currency: currencySymbol(currency) })
                        : t("Salaire minimum ({currency} brut par an)", { currency: currencySymbol(currency) })
                  }
                  hint={t("Facultatif. Les offres sans salaire affiché restent visibles. Les salaires en autres monnaies sont convertis.")}
                >
                  <TextInput
                    type="number"
                    min={0}
                    max={currency === "EUR" ? 500000 : undefined}
                    value={filters.salary}
                    onChange={(e) => setFilters({ ...filters, salary: e.target.value, currency })}
                  />
                </Field>
              </>
            ) : null}
          </SearchFields>
          <PreferredSectors value={search.target_sectors} onChange={(target_sectors) => setSearch({ ...search, target_sectors })} />
        </div>
      </FoldCard>

      <FoldCard voice="area" id="area" title={t("Zone de recherche")} summary={searchLater && areaIsBlank(area) ? t("À choisir avant la première analyse") : areaSummary(area)}>
        <AreaPicker value={area} onChange={setArea} />
      </FoldCard>

      </Panel>

      <Panel id="parcours" current={tab}>
      <ProfileProgress user={user} background={background} onRead={onRead} onImport={onImport} />

      <FoldCard title={t("Identité")} summary={shorten([identity.full_name, user.email, identity.phone])}>
        <div className="grid-2">
          <Field label={t("Nom complet")}>
            <TextInput
              required
              minLength={2}
              value={identity.full_name}
              onChange={(e) => setIdentity({ ...identity, full_name: e.target.value })}
            />
          </Field>
          <Field label="E-mail" hint={t("Pour le changer, ouvrez « Adresse e-mail » dans « Mon compte ».")}>
            <TextInput value={user.email} disabled />
          </Field>
          <Field label={t("Téléphone")}>
            <TextInput value={identity.phone} onChange={(e) => setIdentity({ ...identity, phone: e.target.value })} />
          </Field>
        </div>
      </FoldCard>

      <BackgroundFields value={background} onChange={(change) => setBackground((current) => ({ ...current, ...change }))} />
      </Panel>

      <Alert>{error || (save.error instanceof Error ? save.error.message : "")}</Alert>
      <Alert kind="success">{save.isSuccess ? save.data.message || t("Profil enregistré.") : ""}</Alert>
      <div className="save-bar" data-voice="save">
        <Button type="submit" busy={save.isPending}>
          {t("Enregistrer le profil")}
        </Button>
      </div>
    </form>
  );
}

function PhotoAndLanguageCard({ user }: { user: User }) {
  const { setUser } = useAuth();
  const languages = useFormOptions().data?.languages ?? [];
  const change = useMutation({
    mutationFn: (preferred_language: string) =>
      patch<{ message: string; user: User }>("/users/me/language", { preferred_language }),
    onSuccess: (res) => setUser(res.user),
  });
  return (
    <FoldCard title={t("Photo et langue")}>
      <div className="stack">
        <ProfilePhotoEditor userId={user.id} name={user.full_name} />
        <Field label={t("Langue de l'interface")}>
          <LanguageSelect />
        </Field>
        <Field
          label={t("Langue des CV, des lettres et des e-mails")}
          hint={t("Langue des prochains CV adaptés, lettres de motivation, préparations d'entretien et e-mails.")}
        >
          <Select
            value={user.preferred_language ?? "fr"}
            disabled={change.isPending}
            onChange={(e) => change.mutate(e.target.value)}
          >
            {languages.map((language) => (
              <option key={language.value} value={language.value}>
                {language.label}
              </option>
            ))}
          </Select>
        </Field>
        <Alert>{change.error instanceof Error ? change.error.message : ""}</Alert>
        <Alert kind="success">{change.isSuccess ? change.data.message : ""}</Alert>
      </div>
    </FoldCard>
  );
}

export function PasswordCard() {
  const { user } = useAuth();
  const [current, setCurrent] = useState("");
  const [next, setNext] = useState("");
  const change = useMutation({
    mutationFn: () => post<{ message: string; access_token: string }>("/users/me/password", { current_password: current, new_password: next }),
    onSuccess: (answer) => {
      setToken(answer.access_token); // every session opened with the old password has just been closed
      setCurrent("");
      setNext("");
    },
  });
  if (user?.has_password === false) {
    return (
      <FoldCard title={t("Mot de passe")} summary={t("Vous vous connectez avec Google")}>
        <p>
          {rich("Votre compte n'a pas de mot de passe. Pour vous connecter aussi avec votre e-mail, {link}.", {
            link: <Link to="/mot-de-passe-oublie">{t("créez un mot de passe")}</Link>,
          })}
        </p>
      </FoldCard>
    );
  }
  return (
    <FoldCard title={t("Mot de passe")}>
      <form
        className="stack"
        onSubmit={(e) => {
          e.preventDefault();
          change.mutate();
        }}
      >
        <div className="grid-2">
          <Field label={t("Mot de passe actuel")}>
            <TextInput
              type="password"
              autoComplete="current-password"
              required
              value={current}
              onChange={(e) => setCurrent(e.target.value)}
            />
          </Field>
          <Field label={t("Nouveau mot de passe")} hint={t("8 caractères minimum, avec 3 sortes parmi : minuscules, majuscules, chiffres, signes")}>
            <TextInput
              type="password"
              autoComplete="new-password"
              required
              minLength={8}
              value={next}
              onChange={(e) => setNext(e.target.value)}
            />
          </Field>
        </div>
        <Alert>{change.error instanceof Error ? change.error.message : ""}</Alert>
        <Alert kind="success">{change.isSuccess ? change.data.message : ""}</Alert>
        <div>
          <Button type="submit" variant="secondary" busy={change.isPending}>
            {t("Changer le mot de passe")}
          </Button>
        </div>
      </form>
    </FoldCard>
  );
}

export function DataCard({ warning }: { warning?: string }) {
  const { logout } = useAuth();
  const [confirmText, setConfirmText] = useState("");
  const [error, setError] = useState("");

  async function exportData() {
    setError("");
    try {
      const data = await get<unknown>("/users/me/export");
      downloadText("dowsonbost-mes-donnees.json", JSON.stringify(data, null, 2), "application/json");
    } catch (err) {
      setError(err instanceof Error ? err.message : t("Export impossible."));
    }
  }

  const remove = useMutation({ mutationFn: () => del("/users/me"), onSuccess: logout });

  return (
    <FoldCard voice="data" title={t("Mes données")} summary={t("Télécharger mes données, supprimer mon compte")}>
      <div className="stack">
        <Link to="/confidentialite">{t("Ce que DowsonBost garde et pendant combien de temps")}</Link>
        <div>
          <Button type="button" variant="secondary" onClick={exportData}>
            {t("Télécharger mes données (RGPD)")}
          </Button>
        </div>
        <Alert kind="info">{warning}</Alert>
        <Field label={t("Supprimer mon compte")} hint={t("Tapez SUPPRIMER pour confirmer. Cette action est définitive.")}>
          <TextInput value={confirmText} onChange={(e) => setConfirmText(e.target.value)} />
        </Field>
        <Alert>{error || (remove.error instanceof Error ? remove.error.message : "")}</Alert>
        <div>
          <Button
            type="button"
            variant="danger"
            disabled={confirmText !== t("SUPPRIMER")}
            busy={remove.isPending}
            onClick={() => remove.mutate()}
          >
            {t("Supprimer définitivement mon compte")}
          </Button>
        </div>
      </div>
    </FoldCard>
  );
}

export function ProfilePage() {
  const { user } = useAuth();
  const fromLinkedIn = new URLSearchParams(window.location.search).has("linkedin");
  if (!user) return null;
  return (
    <div className="page">
      <h1>{t("Profil")}</h1>
      <Tabs label={t("Profil")} tabs={TABS.map(({ id, label }) => ({ id, label: t(label) }))} first={fromLinkedIn ? "parcours" : undefined}>
        {(tab) => (
          <>
            <ProfileForm key={user.id} user={user} tab={tab} />
            <Panel id="recherche" current={tab}>
              <VisibilityCard />
              <MySchoolCard />
              <MyPools />
            </Panel>
            <Panel id="parcours" current={tab}>
              <FoldCard title={t("Mon fichier CV")} summary={t("Joint à vos candidatures sur DowsonBost")}>
                <MyCvFile removable />
              </FoldCard>
              <FoldCard title={t("Modèle de CV")} summary={t("Pour les CV adaptés et les lettres")}>
                <CvStyle preview={() => getBlob("/users/me/cv-style/preview")} hint={t("Exemple avec votre nom : vos vrais CV reprennent votre parcours.")} />
              </FoldCard>
            </Panel>
            <Panel id="compte" current={tab}>
              <PhotoAndLanguageCard user={user} />
              <EmailCard user={user} />
              <PasswordCard />
              <TwoFactorCard />
              <CalendarCard />
              <SiteReviewCard />
              <TestimonialCard />
              <DataCard />
            </Panel>
          </>
        )}
      </Tabs>
    </div>
  );
}
