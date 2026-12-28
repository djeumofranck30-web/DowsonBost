import { useEffect, useRef, useState, type FormEvent } from "react";
import { Link, useNavigate, useSearchParams } from "react-router-dom";
import { post } from "../api/client";
import type { User } from "../api/types";
import { useAuth } from "../auth/AuthContext";
import { finishGoogleTrip, type GoogleIdentity } from "../auth/google";
import { AuthCode, needsAuthCode } from "../components/AuthCode";
import { AuthLayout } from "../components/AuthLayout";
import { Alert, Button, Field, TextInput } from "../components/ui";
import { t } from "../i18n";
import { returnPath } from "../lib/returnTo";

/** Google sends the browser back here, with a code or a refusal in the address. */
export function GoogleReturnPage() {
  const [params] = useSearchParams();
  const navigate = useNavigate();
  const { openSession } = useAuth();
  const started = useRef(false);
  const [error, setError] = useState("");
  const [account, setAccount] = useState<GoogleIdentity | null>(null);
  const [ticket, setTicket] = useState("");

  useEffect(() => {
    if (started.current) return; // the code works only once
    started.current = true;
    const code = params.get("code");
    if (!code) {
      setError(t("La connexion avec Google a été annulée."));
      return;
    }
    finishGoogleTrip(code, params.get("state") ?? "")
      .then(async (answer) => {
        if (answer.status === "signed_in") {
          await openSession(answer);
          navigate(returnPath(), { replace: true });
        } else if (answer.status === "sign_up") {
          const { ticket, email, full_name } = answer;
          navigate("/inscription", { replace: true, state: { google: { ticket, email, full_name } } });
        } else if (answer.status === "code") {
          setTicket(answer.ticket);
        } else {
          setAccount(answer);
        }
      })
      .catch((err) => setError(err instanceof Error ? err.message : t("Connexion impossible.")));
  }, [params, navigate, openSession]);

  if (account) return <LinkAccount account={account} />;
  if (ticket) {
    return (
      <AuthLayout title={t("Double authentification")}>
        <AuthCode
          send={async (otp) => openSession(await post<{ access_token: string; user: User }>("/auth/google/code", { ticket, otp }))}
          onBack={() => navigate("/connexion", { replace: true })}
        />
      </AuthLayout>
    );
  }
  return (
    <AuthLayout title={t("Connexion avec Google")}>
      <Alert>{error}</Alert>
      {error ? <Link to="/connexion">{t("Retour à la connexion")}</Link> : <p className="muted">{t("Connexion en cours…")}</p>}
    </AuthLayout>
  );
}

/** An account already has this address, and Google alone does not prove that it is the same person. */
function LinkAccount({ account }: { account: GoogleIdentity }) {
  const navigate = useNavigate();
  const { openSession } = useAuth();
  const [password, setPassword] = useState("");
  const [codeAsked, setCodeAsked] = useState(false);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  const send = async (otp?: string) =>
    openSession(await post<{ access_token: string; user: User }>("/auth/google/link", { ticket: account.ticket, password, otp }));

  async function submit(event: FormEvent) {
    event.preventDefault();
    setError("");
    setBusy(true);
    try {
      await send();
      navigate(returnPath(), { replace: true });
    } catch (err) {
      if (needsAuthCode(err)) setCodeAsked(true);
      else setError(err instanceof Error ? err.message : t("Connexion impossible."));
    } finally {
      setBusy(false);
    }
  }

  if (codeAsked) {
    return (
      <AuthLayout title={t("Double authentification")}>
        <AuthCode send={send} onBack={() => setCodeAsked(false)} />
      </AuthLayout>
    );
  }
  return (
    <AuthLayout title={t("Relier votre compte Google")}>
      <p>
        {t("Un compte DowsonBost existe déjà pour {email}. Entrez son mot de passe une seule fois : ensuite, Google suffira.", {
          email: account.email,
        })}
      </p>
      <form onSubmit={submit} className="stack">
        <Field label={t("Mot de passe")}>
          <TextInput
            type="password"
            required
            autoComplete="current-password"
            value={password}
            onChange={(e) => setPassword(e.target.value)}
          />
        </Field>
        <Alert>{error}</Alert>
        <Button type="submit" busy={busy}>
          {t("Relier et me connecter")}
        </Button>
      </form>
      <div className="auth-links">
        <Link to="/mot-de-passe-oublie">{t("Mot de passe oublié ?")}</Link>
        <Link to="/connexion">{t("Retour à la connexion")}</Link>
      </div>
    </AuthLayout>
  );
}
