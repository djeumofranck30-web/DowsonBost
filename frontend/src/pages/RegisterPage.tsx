import { useState, type FormEvent } from "react";
import { Link, useNavigate } from "react-router-dom";
import { post } from "../api/client";
import { areaPayload, validateSearchArea } from "../api/profile";
import type { SearchArea } from "../api/types";
import { useAuth } from "../auth/AuthContext";
import { AuthLayout } from "../components/AuthLayout";
import { AreaPicker, useCountrySchemas } from "../components/AreaPicker";
import { ConfirmEmail, needsEmailCode } from "../components/ConfirmEmail";
import { SearchFields, useFormOptions, type SearchValues } from "../components/SearchFields";
import { Alert, Button, Field, Select, TextInput } from "../components/ui";
import { getLanguage, t } from "../i18n";

type Step = 1 | 2 | 3;

export function RegisterPage() {
  const navigate = useNavigate();
  const { login } = useAuth();
  const [step, setStep] = useState<Step>(1);
  const [account, setAccount] = useState({ full_name: "", email: "", password: "", phone: "", preferred_language: "" });
  const letterLanguage = account.preferred_language || getLanguage();
  const languages = useFormOptions().data?.languages ?? [];
  const [search, setSearch] = useState<SearchValues>({
    target_job_title: "",
    contract_type: "CDI",
    experience_level: "confirme",
    target_sectors: [],
    job_max_age_days: 7,
  });
  const [area, setArea] = useState<SearchArea>({
    countries: ["France"],
    france: { admin_regions: [], selected_departments: [], selected_cities: [], all_cities: false },
    intl: {},
  });
  const schemas = useCountrySchemas(area.countries);
  const [error, setError] = useState("");
  const [codeNotice, setCodeNotice] = useState("");
  const [busy, setBusy] = useState(false);

  function next(event: FormEvent) {
    event.preventDefault();
    setError("");
    if (step === 1 && account.password.length < 8) {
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
      await post("/auth/register", {
        ...account,
        preferred_language: letterLanguage,
        email: account.email.trim(),
        full_name: account.full_name.trim(),
        ...search,
        target_job_title: search.target_job_title.trim(),
        ...areaPayload(area),
      });
      await login(account.email.trim(), account.password);
      navigate("/", { replace: true });
    } catch (err) {
      if (needsEmailCode(err)) setCodeNotice(err.message);
      else setError(err instanceof Error ? err.message : t("Inscription impossible."));
    } finally {
      setBusy(false);
    }
  }

  if (codeNotice) {
    return (
      <AuthLayout title={t("Confirmez votre e-mail")}>
        <ConfirmEmail email={account.email.trim()} password={account.password} notice={codeNotice} />
      </AuthLayout>
    );
  }

  return (
    <AuthLayout title={t("Créer un compte")} subtitle={t("Étape {step} sur 3", { step })}>
      {step === 1 ? (
        <form onSubmit={next} className="stack">
          <Field label={t("Nom complet")}>
            <TextInput
              required
              minLength={2}
              autoComplete="name"
              value={account.full_name}
              onChange={(e) => setAccount({ ...account, full_name: e.target.value })}
            />
          </Field>
          <Field label="E-mail">
            <TextInput
              type="email"
              required
              autoComplete="email"
              value={account.email}
              onChange={(e) => setAccount({ ...account, email: e.target.value })}
            />
          </Field>
          <Field label={t("Téléphone (facultatif)")}>
            <TextInput
              type="tel"
              autoComplete="tel"
              value={account.phone}
              onChange={(e) => setAccount({ ...account, phone: e.target.value })}
            />
          </Field>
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
          <Field label={t("Langue des lettres et des e-mails")} hint={t("Vous pourrez la changer dans votre profil.")}>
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
          <SearchFields value={search} onChange={setSearch} />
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
