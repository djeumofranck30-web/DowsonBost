import { useState, type FormEvent } from "react";
import { useNavigate } from "react-router-dom";
import { ApiError } from "../api/client";
import { useAuth } from "../auth/AuthContext";
import { Alert, Button, Field, TextInput } from "./ui";
import { t } from "../i18n";

/** The server answers 403 to a right password when the address is not confirmed yet. */
export function needsEmailCode(error: unknown): error is ApiError {
  return error instanceof ApiError && error.status === 403;
}

/** Last step of a new account: the code e-mailed to it. */
export function ConfirmEmail({
  email,
  password,
  notice,
  next = "/",
}: {
  email: string;
  password: string;
  notice: string;
  /** Page opened once the address is confirmed. */
  next?: string;
}) {
  const { login } = useAuth();
  const navigate = useNavigate();
  const [code, setCode] = useState("");
  const [info, setInfo] = useState(notice);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  /** Without a code, the server e-mails a new one. */
  async function send(typed?: string) {
    setError("");
    setBusy(true);
    try {
      await login(email, password, typed);
      navigate(next, { replace: true });
    } catch (err) {
      const message = err instanceof Error ? err.message : t("Une erreur est survenue.");
      if (!typed && needsEmailCode(err)) setInfo(message);
      else setError(message);
    } finally {
      setBusy(false);
    }
  }

  function onSubmit(event: FormEvent) {
    event.preventDefault();
    void send(code.trim());
  }

  return (
    <form onSubmit={onSubmit} className="stack">
      <Alert kind="info">{info}</Alert>
      <Field label={t("Code reçu par e-mail")} hint={t("Pensez à regarder dans les indésirables.")}>
        <TextInput required autoComplete="one-time-code" value={code} onChange={(e) => setCode(e.target.value)} />
      </Field>
      <Alert>{error}</Alert>
      <Button type="submit" busy={busy}>
        {t("Confirmer")}
      </Button>
      <Button type="button" variant="secondary" disabled={busy} onClick={() => void send()}>
        {t("Renvoyer un code")}
      </Button>
    </form>
  );
}
