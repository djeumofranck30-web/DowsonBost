import { useRef, useState, type FormEvent } from "react";
import { Link, useLocation, useNavigate } from "react-router-dom";
import { ApiError, post } from "../api/client";
import { areaPayload, validateSearchArea } from "../api/profile";
import type { CvPrefill, SearchArea, User } from "../api/types";
import { useAuth } from "../auth/AuthContext";
import type { GoogleIdentity } from "../auth/google";
import { AuthLayout } from "../components/AuthLayout";
import { AreaPicker, useCountrySchemas } from "../components/AreaPicker";
import { ConfirmEmail, needsEmailCode } from "../components/ConfirmEmail";
import { GoogleButton } from "../components/GoogleButton";
import { SearchFields, useFormOptions, type SearchValues } from "../components/SearchFields";
import { Alert, Button, Field, Select, TextArea, TextInput } from "../components/ui";
import { keepPendingCv } from "../lib/pendingCv";
import { getLanguage, t } from "../i18n";

type Step = 1 | 2 | 3;

function CvNotice({ state }: { state: "" | "reading" | "read" | "unread" | "refused" }) {
  if (state === "reading") return <Alert kind="info">{t("Lecture de votre CV… Vous pouvez continuer.")}</Alert>;
  if (state === "read") return <Alert kind="success">{t("Votre CV est lu : vérifiez le poste, l'expérience et les compétences.")}</Alert>;
  if (state === "unread")
    return <Alert kind="info">{t("Votre CV n'a pas pu être lu automatiquement. Remplissez les champs, il servira quand même à l'analyse.")}</Alert>;
  if (state === "refused") return <Alert>{t("Fichier refusé : choisissez un PDF ou un fichier Word .docx de 10 Mo maximum.")}</Alert>;
  return null;
}

export function RegisterPage() {
  const navigate = useNavigate();
  const { login, openSession } = useAuth();
  // Coming from Google: the address is proven and no password is needed.
  const google = (useLocation().state as { google?: GoogleIdentity } | null)?.google;
  const [step, setStep] = useState<Step>(1);
  const [account, setAccount] = useState({
    full_name: google?.full_name ?? "",
    email: google?.email ?? "",
    password: "",
    phone: "",
    preferred_language: "",
  });
  const letterLanguage = account.preferred_language || getLanguage();
  const languages = useFormOptions().data?.languages ?? [];
  const [search, setSearch] = useState<SearchValues>({
    target_job_title: "",
    contract_type: "CDI",
    experience_level: "",
    target_sectors: [],
    job_max_age_days: 7,
  });
  const [skills, setSkills] = useState("");
  const [cv, setCv] = useState<File | null>(null);
  const [cvState, setCvState] = useState<"" | "reading" | "read" | "unread" | "refused">("");
  const lastCv = useRef<File | null>(null);
  const [area, setArea] = useState<SearchArea>({
    countries: ["France"],
    france: { admin_regions: [], selected_departments: [], selected_cities: [], all_cities: false },
    intl: {},
  });
  const schemas = useCountrySchemas(area.countries);
  const [error, setError] = useState("");
  const [codeNotice, setCodeNotice] = useState("");
  const [busy, setBusy] = useState(false);

  /** Read while the candidate types: what they already filled in is never replaced. */
  async function readCv(file: File | null) {
    lastCv.current = file;
    setCv(file);
    setCvState(file ? "reading" : "");
    if (!file) return;
    try {
      const form = new FormData();
      form.append("pdf", file);
      const found = await post<CvPrefill>("/auth/read-cv", form);
      if (lastCv.current !== file) return;
      setSearch((s) => ({
        ...s,
        target_job_title: s.target_job_title || found.target_job_title,
        experience_level: s.experience_level || found.experience_level,
      }));
      setSkills((s) => s || found.skills_text);
      setCvState(found.target_job_title ? "read" : "unread");
    } catch (err) {
      if (lastCv.current !== file) return;
      const refused = err instanceof ApiError && err.status === 400;
      if (refused) setCv(null);
      setCvState(refused ? "refused" : "unread");
    }
  }

  function next(event: FormEvent) {
    event.preventDefault();
    setError("");
    if (step === 1 && !google && account.password.length < 8) {
      setError(t("Le mot de passe doit faire au moins 8 caractères."));
      return;
    }
    if (step === 2 && search.target_job_title.trim().length < 2) {
      setError(t("Indiquez le poste visé."));
      return;
    }
    setStep((s) => (s + 1) as Step);
  }

  async function submit(event: FormEvent) {
    event.preventDefault();
    const geoError = validateSearchArea(area, schemas);
    if (geoError) {
      setError(geoError);
      return;
    }
    setError("");
    setBusy(true);
    try {
      const { email, password, ...person } = account;
      const profile = {
        ...person,
        preferred_language: letterLanguage,
        full_name: account.full_name.trim(),
        ...search,
        target_job_title: search.target_job_title.trim(),
        skills_text: skills.trim(),
        ...areaPayload(area),
      };
      if (google) {
        const session = await post<{ access_token: string; user: User }>("/auth/google/register", {
          ...profile,
          ticket: google.ticket,
        });
        keepPendingCv(email, cv);
        await openSession(session);
      } else {
        await post("/auth/register", { ...profile, email: email.trim(), password });
        keepPendingCv(email, cv);
        await login(email.trim(), password);
      }
      navigate(home, { replace: true });
    } catch (err) {
      if (needsEmailCode(err)) setCodeNotice(err.message);
      else setError(err instanceof Error ? err.message : t("Inscription impossible."));
    } finally {
      setBusy(false);
    }
  }

  // With a CV, the next thing to do is the first analysis.
  const home = cv ? "/analyse" : "/";

  if (codeNotice) {
    return (
      <AuthLayout title={t("Confirmez votre e-mail")}>
        <ConfirmEmail email={account.email.trim()} password={account.password} notice={codeNotice} next={home} />
      </AuthLayout>
    );
  }

  return (
    <AuthLayout title={t("Créer un compte")} subtitle={t("Étape {step} sur 3", { step })}>
      {step === 1 ? (
        <form onSubmit={next} className="stack">
          {google ? (
            <Alert kind="success">{t("Votre adresse {email} est confirmée par Google. Il reste à décrire votre recherche.", { email: google.email })}</Alert>
          ) : (
            <GoogleButton />
          )}
          <Field
            label={t("Votre CV, pour préremplir la suite (facultatif)")}
            hint={t("PDF ou Word. Il est lu par une intelligence artificielle et n'est pas enregistré à cette étape.")}
          >
            {cv ? (
              <span className="row">
                <span>{cv.name}</span>
                <button type="button" className="link-button" onClick={() => void readCv(null)}>
                  {t("Retirer")}
                </button>
              </span>
            ) : (
              <input
                className="input"
                type="file"
                accept=".pdf,.docx"
                onChange={(e) => void readCv(e.target.files?.[0] ?? null)}
              />
            )}
          </Field>
          <CvNotice state={cvState} />
          <Field label={t("Nom complet")}>
            <TextInput
              required
              minLength={2}
              autoComplete="name"
              value={account.full_name}
              onChange={(e) => setAccount({ ...account, full_name: e.target.value })}
            />
          </Field>
          {google ? null : (
            <Field label="E-mail">
              <TextInput
                type="email"
                required
                autoComplete="email"
                value={account.email}
                onChange={(e) => setAccount({ ...account, email: e.target.value })}
              />
            </Field>
          )}
          <Field label={t("Téléphone (facultatif)")}>
            <TextInput
              type="tel"
              autoComplete="tel"
              value={account.phone}
              onChange={(e) => setAccount({ ...account, phone: e.target.value })}
            />
          </Field>
          {google ? null : (
            <Field label={t("Mot de passe")} hint={t("8 caractères minimum")}>
              <TextInput
                type="password"
                required
                minLength={8}
                autoComplete="new-password"
                value={account.password}
                onChange={(e) => setAccount({ ...account, password: e.target.value })}
              />
            </Field>
          )}
          <Field label={t("Langue des CV, des lettres et des e-mails")} hint={t("Vous pourrez la changer dans votre profil.")}>
            <Select
              value={letterLanguage}
              onChange={(e) => setAccount({ ...account, preferred_language: e.target.value })}
            >
              {(languages.length ? languages : [{ value: "fr", label: "Français" }]).map((language) => (
                <option key={language.value} value={language.value}>
                  {language.label}
                </option>
              ))}
            </Select>
          </Field>
          <Alert>{error}</Alert>
          <Button type="submit">{t("Continuer")}</Button>
        </form>
      ) : null}

      {step === 2 ? (
        <form onSubmit={next} className="stack">
          <CvNotice state={cvState} />
          <SearchFields value={search} onChange={setSearch} />
          <Field label={t("Compétences (facultatif)")} hint={t("Séparées par des virgules.")}>
            <TextArea rows={3} maxLength={4000} value={skills} onChange={(e) => setSkills(e.target.value)} />
          </Field>
          <Alert>{error}</Alert>
          <div className="row">
            <Button type="button" variant="secondary" onClick={() => setStep(1)}>
              {t("Retour")}
            </Button>
            <Button type="submit">{t("Continuer")}</Button>
          </div>
        </form>
      ) : null}

      {step === 3 ? (
        <form onSubmit={submit} className="stack">
          <p className="muted">{t("Où cherchez-vous ? Ajoutez d'autres pays si besoin.")}</p>
          <AreaPicker value={area} onChange={setArea} />
          <Alert>{error}</Alert>
          <div className="row">
            <Button type="button" variant="secondary" onClick={() => setStep(2)}>
              {t("Retour")}
            </Button>
            <Button type="submit" busy={busy}>
              {t("Créer mon compte")}
            </Button>
          </div>
        </form>
      ) : null}

      <div className="auth-links">
        <Link to="/connexion">{t("J'ai déjà un compte")}</Link>
        <Link to="/confidentialite">{t("Comment vos données sont utilisées")}</Link>
      </div>
    </AuthLayout>
  );
}
