import { useState, type FormEvent } from "react";
import { Link, useNavigate, useSearchParams } from "react-router-dom";
import { post } from "../api/client";
import { AuthLayout } from "../components/AuthLayout";
import { Alert, Button, Field, TextInput } from "../components/ui";

type Step = "identity" | "code" | "password";

/**
 * Same flow as the backend: identity, then an 8-character e-mailed code, then a new password.
 * A recovery link from the e-mail (`?reset_token=...`) goes straight to the new password.
 */
export function ForgotPasswordPage() {
  const navigate = useNavigate();
  const [params] = useSearchParams();
  const resetToken = params.get("reset_token") ?? "";
  const [step, setStep] = useState<Step>(resetToken ? "password" : "identity");
  const [email, setEmail] = useState("");
  const [fullName, setFullName] = useState("");
  const [code, setCode] = useState("");
  const [userId, setUserId] = useState<number | null>(null);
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
      setError(err instanceof Error ? err.message : "Une erreur est survenue.");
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
      const res = await post<{ message: string; user_id: number }>("/auth/password-reset/verify", {
        email: email.trim(),
        code: code.trim(),
      });
      setUserId(res.user_id);
      setInfo(res.message);
      setStep("password");
    });
  };

  const savePassword = (event: FormEvent) => {
    event.preventDefault();
    if (password !== confirm) {
      setError("Les deux mots de passe ne sont pas identiques.");
      return;
    }
    run(async () => {
      const res = resetToken
        ? await post<{ message: string }>("/auth/password-reset/confirm", {
            token: resetToken,
            new_password: password,
          })
        : await post<{ message: string }>("/auth/password-reset/complete", {
            user_id: userId,
            new_password: password,
          });
      navigate("/connexion", { replace: true, state: { notice: res.message } });
    });
  };

  return (
    <AuthLayout title="Mot de passe oublié">
      <Alert kind="info">{info}</Alert>
      {step === "identity" ? (
        <form onSubmit={sendCode} className="stack">
          <p className="muted">Indiquez l'e-mail et le nom de votre compte : nous vous envoyons un code.</p>
          <Field label="E-mail">
            <TextInput type="email" required value={email} onChange={(e) => setEmail(e.target.value)} />
          </Field>
          <Field label="Nom complet">
            <TextInput required minLength={2} value={fullName} onChange={(e) => setFullName(e.target.value)} />
          </Field>
          <Alert>{error}</Alert>
          <Button type="submit" busy={busy}>
            Recevoir un code
          </Button>
        </form>
      ) : null}
      {step === "code" ? (
        <form onSubmit={verifyCode} className="stack">
          <Field label="Code reçu par e-mail">
            <TextInput required autoComplete="one-time-code" value={code} onChange={(e) => setCode(e.target.value)} />
          </Field>
          <Alert>{error}</Alert>
          <Button type="submit" busy={busy}>
            Vérifier le code
          </Button>
          <Button type="button" variant="secondary" onClick={() => setStep("identity")}>
            Renvoyer un code
          </Button>
        </form>
      ) : null}
      {step === "password" ? (
        <form onSubmit={savePassword} className="stack">
          <Field label="Nouveau mot de passe" hint="8 caractères minimum">
            <TextInput
              type="password"
              autoComplete="new-password"
              required
              minLength={8}
              value={password}
              onChange={(e) => setPassword(e.target.value)}
            />
          </Field>
          <Field label="Confirmer le mot de passe">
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
            Enregistrer
          </Button>
        </form>
      ) : null}
      <div className="auth-links">
        <Link to="/connexion">Retour à la connexion</Link>
      </div>
    </AuthLayout>
  );
}
