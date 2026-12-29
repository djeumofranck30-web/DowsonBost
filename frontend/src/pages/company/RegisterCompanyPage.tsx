import { useState, type FormEvent } from "react";
import { Link, useLocation, useNavigate } from "react-router-dom";
import type { CompanyDetails } from "../../api/company";
import { post } from "../../api/client";
import { useAuth } from "../../auth/AuthContext";
import { AuthLayout } from "../../components/AuthLayout";
import { ConfirmEmail, needsEmailCode } from "../../components/ConfirmEmail";
import { RecommendedBy } from "../../components/Recommend";
import { Alert, Button, Field, TextInput } from "../../components/ui";
import { getLanguage, rich, t } from "../../i18n";
import { localCountry } from "../../lib/country";
import { CompanyFields, ContactFields, EMPTY_COMPANY } from "./CompanyFields";

export function RegisterCompanyPage() {
  const navigate = useNavigate();
  const { login } = useAuth();
  const recommended_by = useLocation().hash.slice(1); // see RecommendationPage
  const [step, setStep] = useState<1 | 2>(1);
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [details, setDetails] = useState<CompanyDetails>({ ...EMPTY_COMPANY, country: localCountry() });
  const [error, setError] = useState("");
  const [codeNotice, setCodeNotice] = useState("");
  const [busy, setBusy] = useState(false);

  async function submit(event: FormEvent) {
    event.preventDefault();
    setError("");
    if (step === 1) {
      setStep(2);
      return;
    }
    setBusy(true);
    try {
      await post("/auth/register-company", { ...details, email: email.trim(), password, preferred_language: getLanguage(), recommended_by });
      await login(email.trim(), password);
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
        <ConfirmEmail email={email.trim()} password={password} notice={codeNotice} />
      </AuthLayout>
    );
  }

  return (
    <AuthLayout
      title={t("Créer un compte entreprise")}
      subtitle={step === 1 ? t("Étape 1 sur 2 : votre accès") : t("Étape 2 sur 2 : votre entreprise")}
    >
      <RecommendedBy code={recommended_by} />
      <form onSubmit={submit} className="stack" data-voice="form">
        {step === 1 ? (
          <>
            <Field label={t("E-mail professionnel")}>
              <TextInput type="email" required autoComplete="email" value={email} onChange={(e) => setEmail(e.target.value)} />
            </Field>
            <Field label={t("Mot de passe")} hint={t("8 caractères minimum, avec 3 sortes parmi : minuscules, majuscules, chiffres, signes")}>
              <TextInput
                type="password"
                required
                minLength={8}
                autoComplete="new-password"
                value={password}
                onChange={(e) => setPassword(e.target.value)}
              />
            </Field>
            <ContactFields value={details} onChange={setDetails} />
            <p className="muted small">
              {t("Votre entreprise a déjà un compte ? Demandez une invitation à la personne qui l'a créé.")}
            </p>
          </>
        ) : (
          <>
            <CompanyFields value={details} onChange={setDetails} />
            <p className="muted small">
              {t("L'administrateur vérifie chaque entreprise avant que ses offres soient visibles.")}
            </p>
          </>
        )}
        <Alert>{error}</Alert>
        <div className="row">
          {step === 2 ? (
            <Button type="button" variant="secondary" onClick={() => setStep(1)}>
              {t("Retour")}
            </Button>
          ) : null}
          <Button type="submit" busy={busy}>
            {step === 1 ? t("Continuer") : t("Créer mon compte")}
          </Button>
        </div>
      </form>
      <p className="muted small">
        {rich("En créant un compte, vous acceptez les {terms} et les {rules}.", {
          terms: <Link to="/conditions">{t("conditions d'utilisation")}</Link>,
          rules: <Link to="/regles">{t("règles de publication")}</Link>,
        })}
      </p>
      <div className="auth-links" data-voice="links">
        <Link to="/connexion">{t("J'ai déjà un compte")}</Link>
        <Link to="/inscription">{t("Je cherche un emploi")}</Link>
        <Link to="/confidentialite">{t("Comment vos données sont utilisées")}</Link>
      </div>
    </AuthLayout>
  );
}
