import { useState, type FormEvent } from "react";
import { useNavigate } from "react-router-dom";
import { ApiError } from "../api/client";
import { Alert, Button, Field, TextInput } from "./ui";
import { t } from "../i18n";
import { returnPath } from "../lib/returnTo";

/** The server answers 428 to a right password when the account also asks for a code. */
export const needsAuthCode = (error: unknown) => error instanceof ApiError && error.status === 428;

/** Second step of the login with two-factor authentication. `send` gives the code to the server. */
export function AuthCode({ send, onBack }: { send: (code: string) => Promise<void>; onBack: () => void }) {
  const navigate = useNavigate();
  const [code, setCode] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  async function submit(event: FormEvent) {
    event.preventDefault();
    setError("");
    setBusy(true);
    try {
      await send(code.trim());
      navigate(returnPath(), { replace: true });
    } catch (err) {
      setError(err instanceof Error ? err.message : t("Connexion impossible."));
      setCode("");
    } finally {
      setBusy(false);
    }
  }

  return (
    <form onSubmit={submit} className="stack">
      <Field
        label={t("Code à 6 chiffres")}
        hint={t("Il s'affiche dans votre application de codes. Téléphone perdu ? Entrez un code de secours.")}
      >
        <TextInput required autoFocus autoComplete="one-time-code" value={code} onChange={(e) => setCode(e.target.value)} />
      </Field>
      <Alert>{error}</Alert>
      <Button type="submit" busy={busy}>
        {t("Se connecter")}
      </Button>
      <Button type="button" variant="secondary" disabled={busy} onClick={onBack}>
        {t("Retour")}
      </Button>
    </form>
  );
}
