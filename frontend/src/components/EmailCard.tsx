import { useMutation } from "@tanstack/react-query";
import { useState } from "react";
import { post } from "../api/client";
import type { User } from "../api/types";
import { useAuth } from "../auth/AuthContext";
import { t } from "../i18n";
import { Alert, Button, Field, FoldCard, TextInput } from "./ui";

/** Change the address of the account: the password, then the code sent to the new address. */
export function EmailCard({ user }: { user: User }) {
  const { setUser } = useAuth();
  const noPassword = user.has_password === false;
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [code, setCode] = useState("");
  const [currentCode, setCurrentCode] = useState("");
  const [waiting, setWaiting] = useState(false);

  const ask = useMutation({
    mutationFn: () => post<{ message: string }>("/users/me/email", { email: email.trim(), password }),
    onSuccess: () => {
      setCode("");
      setCurrentCode("");
      setWaiting(true);
      confirm.reset();
    },
  });
  const confirm = useMutation({
    mutationFn: () => post<{ message: string; user: User }>("/users/me/email/confirm", { code, current_code: currentCode }),
    onSuccess: (answer) => {
      setUser(answer.user);
      setWaiting(false);
      setEmail("");
      setPassword("");
      ask.reset();
    },
  });

  const failure = confirm.error ?? ask.error;
  return (
    <FoldCard title={t("Adresse e-mail")} summary={user.email}>
      {waiting ? (
        <form
          className="stack"
          onSubmit={(e) => {
            e.preventDefault();
            ask.reset();
            confirm.mutate();
          }}
        >
          <Alert kind="info">{ask.data?.message}</Alert>
          <div className="grid-2">
            <Field label={t("Code reçu à {email}", { email: email.trim() })} hint={t("Pensez à regarder dans les indésirables.")}>
              <TextInput required autoFocus autoComplete="one-time-code" value={code} onChange={(e) => setCode(e.target.value)} />
            </Field>
            {noPassword ? (
              <Field label={t("Code reçu à {email}", { email: user.email })}>
                <TextInput required autoComplete="off" value={currentCode} onChange={(e) => setCurrentCode(e.target.value)} />
              </Field>
            ) : null}
          </div>
          <Alert>{failure instanceof Error ? failure.message : ""}</Alert>
          <div className="row">
            <Button type="submit" busy={confirm.isPending}>
              {t("Changer l'adresse")}
            </Button>
            <Button type="button" variant="secondary" busy={ask.isPending} onClick={() => ask.mutate()}>
              {t("Renvoyer un code")}
            </Button>
            <Button type="button" variant="secondary" onClick={() => setWaiting(false)}>
              {t("Annuler")}
            </Button>
          </div>
        </form>
      ) : (
        <form
          className="stack"
          onSubmit={(e) => {
            e.preventDefault();
            confirm.reset();
            ask.mutate();
          }}
        >
          <div className="grid-2">
            <Field label={t("Nouvelle adresse e-mail")} hint={t("Nous y envoyons un code pour vérifier qu'elle est à vous.")}>
              <TextInput type="email" autoComplete="email" required value={email} onChange={(e) => setEmail(e.target.value)} />
            </Field>
            {noPassword ? null : (
              <Field label={t("Mot de passe")}>
                <TextInput type="password" autoComplete="current-password" required value={password} onChange={(e) => setPassword(e.target.value)} />
              </Field>
            )}
          </div>
          {noPassword ? <p className="muted small">{t("Votre compte n'a pas de mot de passe : un second code part à votre adresse actuelle.")}</p> : null}
          {user.google_linked ? <p className="muted small">{t("« Continuer avec Google » marchera toujours, avec le même compte Google.")}</p> : null}
          <Alert>{failure instanceof Error ? failure.message : ""}</Alert>
          <Alert kind="success">{confirm.data?.message}</Alert>
          <div>
            <Button type="submit" variant="secondary" busy={ask.isPending}>
              {t("Recevoir le code")}
            </Button>
          </div>
        </form>
      )}
    </FoldCard>
  );
}
