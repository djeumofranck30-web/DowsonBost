import { useState, type FormEvent } from "react";
import { Link, useNavigate, useSearchParams } from "react-router-dom";
import { post } from "../api/client";
import { AuthLayout } from "../components/AuthLayout";
import { Alert, Button, Field, TextInput } from "../components/ui";
import { t } from "../i18n";

type Step = "identity" | "code" | "password";

/**
 * Same flow as the backend: identity, then an 8-character e-mailed code, then a new password.
 * A recovery link from the e-mail (`?reset_token=...`) goes straight to the new password.
 */
export function ForgotPasswordPage() {
  const navigate = useNavigate();
  const [params] = useSearchParams();
  const [resetToken, setResetToken] = useState(params.get("reset_token") ?? "");
  const [step, setStep] = useState<Step>(resetToken ? "password" : "identity");
  const [email, setEmail] = useState("");
  const [fullName, setFullName] = useState("");
  const [code, setCode] = useState("");
  const [password, setPassword] = useState("");
  const [confirm, setConfirm] = useState("");
  const [error, setError] = useState("");
  const [info, setInfo] = useState("");
  const [busy, setBusy] = useState(false);

  async function run(action: () => Promise<void>) {
    setError("");
    setBusy(true);
    try {
      await action();
    } catch (err) {
      setError(err instanceof Error ? err.message : t("Une erreur est survenue."));
    } finally {
      setBusy(false);
    }
  }

  const sendCode = (event: FormEvent) => {
    event.preventDefault();
    run(async () => {
      const res = await post<{ message: string }>("/auth/password-reset/code", {
        email: email.trim(),
        full_name: fullName.trim(),
      });
      setInfo(res.message);
      setStep("code");
    });
  };

  const verifyCode = (event: FormEvent) => {
    event.preventDefault();
    run(async () => {
      const res = await post<{ message: string; reset_token: string }>("/auth/password-reset/verify", {
        email: email.trim(),
        code: code.trim(),
      });
      setResetToken(res.reset_token);
      setInfo(res.message);
      setStep("password");
    });
  };

  const savePassword = (event: FormEvent) => {
    event.preventDefault();
    if (password !== confirm) {
      setError(t("Les deux mots de passe ne sont pas identiques."));
      return;
    }
    run(async () => {
      const res = await post<{ message: string }>("/auth/password-reset/confirm", {
        token: resetToken,
        new_password: password,
      });
      navigate("/connexion", { replace: true, state: { notice: res.message } });
    });
  };

  return (
    <AuthLayout title={t("Mot de passe oublié")}>
      <Alert kind="info">{info}</Alert>
      {step === "identity" ? (
        <form onSubmit={sendCode} className="stack" data-voice="form">
          <p className="muted">{t("Indiquez l'e-mail et le nom de votre compte : nous vous envoyons un code.")}</p>
          <Field label="E-mail">
            <TextInput type="email" required value={email} onChange={(e) => setEmail(e.target.value)} />
          </Field>
          <Field label={t("Nom complet")}>
            <TextInput required minLength={2} value={fullName} onChange={(e) => setFullName(e.target.value)} />
          </Field>
          <Alert>{error}</Alert>
          <Button type="submit" busy={busy}>
            {t("Recevoir un code")}
          </Button>
        </form>
      ) : null}
      {step === "code" ? (
        <form onSubmit={verifyCode} className="stack" data-voice="form">
          <Field label={t("Code reçu par e-mail")}>
            <TextInput required autoComplete="one-time-code" value={code} onChange={(e) => setCode(e.target.value)} />
          </Field>
          <Alert>{error}</Alert>
          <Button type="submit" busy={busy}>
            {t("Vérifier le code")}
          </Button>
          <Button type="button" variant="secondary" onClick={() => setStep("identity")}>
            {t("Renvoyer un code")}
          </Button>
        </form>
      ) : null}
      {step === "password" ? (
        <form onSubmit={savePassword} className="stack" data-voice="form">
          <Field label={t("Nouveau mot de passe")} hint={t("8 caractères minimum, avec 3 sortes parmi : minuscules, majuscules, chiffres, signes")}>
            <TextInput
              type="password"
              autoComplete="new-password"
              required
              minLength={8}
              value={password}
              onChange={(e) => setPassword(e.target.value)}
            />
          </Field>
          <Field label={t("Confirmer le mot de passe")}>
            <TextInput
              type="password"
              autoComplete="new-password"
              required
              minLength={8}
              value={confirm}
              onChange={(e) => setConfirm(e.target.value)}
            />
          </Field>
          <Alert>{error}</Alert>
          <Button type="submit" busy={busy}>
            {t("Enregistrer")}
          </Button>
        </form>
      ) : null}
      <div className="auth-links">
        <Link to="/connexion">{t("Retour à la connexion")}</Link>
      </div>
    </AuthLayout>
  );
}
