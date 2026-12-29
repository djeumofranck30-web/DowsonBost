import { useState, type FormEvent } from "react";
import { Link, useLocation, useNavigate } from "react-router-dom";
import { post } from "../api/client";
import { invitedBy, keepInvitation } from "../api/referrals";
import type { User } from "../api/types";
import { useAuth } from "../auth/AuthContext";
import type { GoogleIdentity } from "../auth/google";
import { AuthLayout } from "../components/AuthLayout";
import { ConfirmEmail, needsEmailCode } from "../components/ConfirmEmail";
import { BirthDateField } from "../components/BirthDateField";
import { GoogleButton } from "../components/GoogleButton";
import { Alert, Button, Field, TextInput } from "../components/ui";
import { getLanguage, rich, t } from "../i18n";
import { localCountry } from "../lib/country";
import { returnPath } from "../lib/returnTo";

/** Only what an account needs: the search and the rest of the profile come later. */
export function RegisterPage() {
  const navigate = useNavigate();
  const { login, openSession } = useAuth();
  // Coming from Google: the address is proven and no password is needed.
  const google = (useLocation().state as { google?: GoogleIdentity } | null)?.google;
  const [fullName, setFullName] = useState(google?.full_name ?? "");
  const [email, setEmail] = useState(google?.email ?? "");
  const [password, setPassword] = useState("");
  const [birthDate, setBirthDate] = useState("");
  const [error, setError] = useState("");
  const [codeNotice, setCodeNotice] = useState("");
  const [busy, setBusy] = useState(false);

  async function submit(event: FormEvent) {
    event.preventDefault();
    if (!google && password.trim().length < 8) {
      setError(t("Le mot de passe doit faire au moins 8 caractères."));
      return;
    }
    setError("");
    setBusy(true);
    try {
      const person = { full_name: fullName.trim(), birth_date: birthDate, preferred_language: getLanguage(), country: localCountry(), invited_by: invitedBy() || undefined };
      if (google) {
        await openSession(
          await post<{ access_token: string; user: User }>("/auth/google/register", { ...person, ticket: google.ticket }),
        );
        keepInvitation("");
      } else {
        await post("/auth/register", { ...person, email: email.trim(), password });
        keepInvitation("");
        await login(email.trim(), password);
      }
      navigate(returnPath(), { replace: true });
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
    <AuthLayout title={t("Créer un compte")} subtitle={t("Moins d'une minute. Vous compléterez votre profil quand vous voudrez.")}>
      <form onSubmit={submit} className="stack" data-voice="form">
        {google ? (
          <Alert kind="success">{t("Votre adresse {email} est confirmée par Google. Vérifiez votre nom et c'est prêt.", { email: google.email })}</Alert>
        ) : (
          <GoogleButton />
        )}
        <Field label={t("Nom complet")}>
          <TextInput required minLength={2} autoComplete="name" value={fullName} onChange={(e) => setFullName(e.target.value)} />
        </Field>
        {google ? null : (
          <>
            <Field label="E-mail">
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
          </>
        )}
        <BirthDateField value={birthDate} onChange={setBirthDate} />
        <Alert>{error}</Alert>
        <Button type="submit" busy={busy}>
          {t("Créer mon compte")}
        </Button>
      </form>
      <p className="muted small">
        {rich("En créant un compte, vous acceptez les {terms} et les {rules}.", {
          terms: <Link to="/conditions">{t("conditions d'utilisation")}</Link>,
          rules: <Link to="/regles">{t("règles de publication")}</Link>,
        })}
      </p>
      <div className="auth-links" data-voice="links">
        <Link to="/connexion">{t("J'ai déjà un compte")}</Link>
        <Link to="/confidentialite">{t("Comment vos données sont utilisées")}</Link>
      </div>
    </AuthLayout>
  );
}
