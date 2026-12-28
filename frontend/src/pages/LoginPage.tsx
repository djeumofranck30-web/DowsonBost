import { useState, type FormEvent } from "react";
import { Link, Navigate, useLocation, useNavigate } from "react-router-dom";
import { useAuth } from "../auth/AuthContext";
import { AuthLayout } from "../components/AuthLayout";
import { AuthCode, needsAuthCode } from "../components/AuthCode";
import { ConfirmEmail, needsEmailCode } from "../components/ConfirmEmail";
import { GoogleButton } from "../components/GoogleButton";
import { Alert, Button, Field, TextInput } from "../components/ui";
import { t } from "../i18n";
import { returnPath } from "../lib/returnTo";

export function LoginPage() {
  const { user, login } = useAuth();
  const navigate = useNavigate();
  const location = useLocation();
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState("");
  const [codeNotice, setCodeNotice] = useState("");
  const [codeAsked, setCodeAsked] = useState(false);
  const [busy, setBusy] = useState(false);
  const notice = (location.state as { notice?: string } | null)?.notice;

  if (user) return <Navigate to={returnPath()} replace />;

  async function onSubmit(event: FormEvent) {
    event.preventDefault();
    setError("");
    setBusy(true);
    try {
      await login(email.trim(), password);
      navigate(returnPath(), { replace: true });
    } catch (err) {
      if (needsEmailCode(err)) setCodeNotice(err.message);
      else if (needsAuthCode(err)) setCodeAsked(true);
      else setError(err instanceof Error ? err.message : t("Connexion impossible."));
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

  if (codeAsked) {
    return (
      <AuthLayout title={t("Double authentification")}>
        <AuthCode send={(code) => login(email.trim(), password, undefined, code)} onBack={() => setCodeAsked(false)} />
      </AuthLayout>
    );
  }

  return (
    <AuthLayout title={t("Connexion")} subtitle={t("Votre recherche d'emploi, analysée par l'IA.")}>
      <Alert kind="success">{notice}</Alert>
      <GoogleButton />
      <form onSubmit={onSubmit} className="stack" data-voice="form">
        <Field label="E-mail">
          <TextInput type="email" autoComplete="email" required value={email} onChange={(e) => setEmail(e.target.value)} />
        </Field>
        <Field label={t("Mot de passe")}>
          <TextInput
            type="password"
            autoComplete="current-password"
            required
            value={password}
            onChange={(e) => setPassword(e.target.value)}
          />
        </Field>
        <Alert>{error}</Alert>
        <Button type="submit" busy={busy}>
          {t("Se connecter")}
        </Button>
      </form>
      <div className="auth-links" data-voice="links">
        <Link to="/mot-de-passe-oublie">{t("Mot de passe oublié ?")}</Link>
        <Link to="/inscription">{t("Créer un compte")}</Link>
        <Link to="/inscription-entreprise">{t("Je recrute")}</Link>
        <Link to="/inscription-ecole">{t("École ou CFA")}</Link>
        <Link to="/confidentialite">{t("Vos données")}</Link>
        <Link to="/mentions-legales">{t("Mentions légales")}</Link>
      </div>
    </AuthLayout>
  );
}
