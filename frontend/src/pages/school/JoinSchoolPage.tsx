import { useMutation, useQuery } from "@tanstack/react-query";
import { useState, type FormEvent } from "react";
import { Link, useLocation, useNavigate } from "react-router-dom";
import { get, post } from "../../api/client";
import { invitationPath, useMySchool, useStoreMySchool, type MySchoolAnswer } from "../../api/school";
import { useAuth } from "../../auth/AuthContext";
import type { User } from "../../api/types";
import { AuthLayout } from "../../components/AuthLayout";
import { SchoolRequest, WhatSchoolSees } from "../../components/MySchool";
import { ContractChips } from "../../components/SearchFields";
import { Alert, Button, Checkbox, Field, Loading, TextInput } from "../../components/ui";
import { t } from "../../i18n";
import { returnLater } from "../../lib/returnTo";

/** Opened from the link a school gives to its students. */
export function JoinSchoolPage() {
  const code = useLocation().hash.slice(1);
  const navigate = useNavigate();
  const { user, setUser } = useAuth();
  const { school: mine, request } = useMySchool().data ?? {};
  const store = useStoreMySchool();
  const [agreed, setAgreed] = useState(false);
  const [showName, setShowName] = useState(false);
  const [contracts, setContracts] = useState<string[]>([]);
  const [email, setEmail] = useState("");
  const [emailCode, setEmailCode] = useState("");
  const [withoutEmail, setWithoutEmail] = useState(false);
  // A search already chosen is left alone.
  const newSearch = Boolean(user) && !user?.target_job_title?.trim();
  const invitation = useQuery({
    queryKey: ["school-invitation", code],
    queryFn: () => post<{ name: string; city: string; domains?: string[]; group?: string; personal?: boolean }>("/auth/school-invitation", { code }),
    retry: false,
  });
  const domains = invitation.data?.domains ?? [];
  // Confirmed when the account was opened.
  const personal = Boolean(invitation.data?.personal);
  const known = personal || domains.includes(user?.email?.split("@")[1]?.toLowerCase() ?? "");
  const ask = !known && (withoutEmail || !domains.length);
  const sendCode = useMutation({ mutationFn: () => post<{ message: string }>("/me/school/email-code", { code, email: email.trim() }) });
  const join = useMutation({
    mutationFn: () =>
      post<MySchoolAnswer>("/me/school", {
        code,
        agreed,
        show_name: showName,
        contracts,
        ...(ask ? { ask } : known ? {} : { email: email.trim(), email_code: emailCode.trim() }),
      }),
    onSuccess: async (answer) => {
      store(answer);
      // The server may have changed the search of a new account.
      await get<User>("/users/me").then(setUser).catch(() => undefined);
      if (ask) return; // the page now says that the school has to answer
      const alone = contracts.length === 1 && contracts[0] === "Alternance";
      navigate(alone ? "/alternance" : `/emplois?${new URLSearchParams(contracts.map((contract) => ["contract", contract]))}`, { replace: true });
    },
  });

  function submit(event: FormEvent) {
    event.preventDefault();
    join.mutate();
  }

  if (invitation.isLoading) return <Loading />;
  if (!invitation.data) {
    return (
      <AuthLayout title={t("Rejoindre mon école")}>
        <Alert>{invitation.error instanceof Error ? invitation.error.message : t("Chargement impossible.")}</Alert>
        <div className="auth-links">
          <Link to="/">{t("Accueil")}</Link>
        </div>
      </AuthLayout>
    );
  }

  const { name, city } = invitation.data;
  // Sign-up and sign-in come back here afterwards.
  const comeBack = () => returnLater(invitationPath(code));
  return (
    <AuthLayout title={name} subtitle={t("Votre école à {city} vous invite à chercher votre stage, votre alternance ou votre emploi sur DowsonBost.", { city })}>
      {invitation.data.group ? <p className="muted">{t("Votre groupe : {group}", { group: invitation.data.group })}</p> : null}
      <WhatSchoolSees school={name} />
      {personal ? <Alert kind="info">{t("Ce lien vous est personnel : si vous acceptez, {school} saura que vous l'avez rejointe. Le reste ne change pas.", { school: name })}</Alert> : null}
      {!user ? (
        <>
          <p>{t("Créez votre compte gratuit. Vous donnerez votre accord juste après.")}</p>
          <div className="row">
            <Link className="btn btn-primary" to="/inscription" onClick={comeBack}>
              {t("Créer mon compte")}
            </Link>
            <Link className="btn btn-secondary" to="/connexion" onClick={comeBack}>
              {t("J'ai déjà un compte")}
            </Link>
          </div>
        </>
      ) : user.account_type !== "candidate" ? (
        <Alert kind="info">{t("Ce lien est pour les élèves. Déconnectez-vous pour l'ouvrir avec un compte candidat.")}</Alert>
      ) : request?.name === name && !request.refused ? (
        <SchoolRequest {...request} />
      ) : (
        <form className="stack" onSubmit={submit}>
          {mine && mine.name !== name ? (
            <Alert kind="info">{t("Vous quitterez {school} : on suit une seule école à la fois.", { school: mine.name })}</Alert>
          ) : null}
          {newSearch ? (
            <ContractChips label={t("Que cherchez-vous ?")} hint={t("Choisissez-en un ou plusieurs.")} value={contracts} onChange={setContracts} required />
          ) : null}
          {known ? null : ask ? (
            <Alert kind="info">{t("{school} répond à chaque demande. Elle verra votre nom pour vous reconnaître, puis il sera de nouveau caché, sauf si vous choisissez de le montrer.", { school: name })}</Alert>
          ) : (
            <>
              <Field label={t("Votre adresse e-mail de l'école")} hint={t("Elle finit par {domains}. Votre école ne la voit pas.", { domains: domains.map((domain) => `@${domain}`).join(", ") })}>
                <TextInput type="email" required value={email} onChange={(event) => setEmail(event.target.value)} />
              </Field>
              <div className="row">
                <Button type="button" variant="secondary" busy={sendCode.isPending} disabled={!email.trim()} onClick={() => sendCode.mutate()}>
                  {sendCode.data ? t("Renvoyer le code") : t("Recevoir un code")}
                </Button>
              </div>
              <Alert>{sendCode.error instanceof Error ? sendCode.error.message : ""}</Alert>
              {sendCode.data ? (
                <Field label={t("Code reçu par e-mail")} hint={sendCode.data.message}>
                  <TextInput required autoFocus autoComplete="one-time-code" value={emailCode} onChange={(event) => setEmailCode(event.target.value)} />
                </Field>
              ) : null}
            </>
          )}
          {!known && domains.length ? (
            <div>
              <button type="button" className="link-button" onClick={() => setWithoutEmail(!withoutEmail)}>
                {withoutEmail ? t("J'ai une adresse de l'école") : t("Je n'ai pas d'adresse de l'école")}
              </button>
            </div>
          ) : null}
          <Checkbox
            required
            label={t("J'accepte que {school} me compte parmi ses élèves", { school: name })}
            checked={agreed}
            onChange={(event) => setAgreed(event.target.checked)}
          />
          <Checkbox
            label={t("Montrer aussi mon nom à mon école (facultatif)")}
            checked={showName}
            onChange={(event) => setShowName(event.target.checked)}
          />
          <p className="muted small">{t("Vous pourrez changer d'avis à tout moment, depuis votre profil.")}</p>
          <Alert>{join.error instanceof Error ? join.error.message : ""}</Alert>
          <Button type="submit" busy={join.isPending} disabled={!agreed || (newSearch && !contracts.length) || !(known || ask || (sendCode.data && emailCode.trim()))}>
            {ask ? t("Envoyer ma demande") : t("Rejoindre mon école")}
          </Button>
        </form>
      )}
      <div className="auth-links">
        {user ? <Link to="/">{t("Accueil")}</Link> : null}
        <Link to="/confidentialite">{t("Comment vos données sont utilisées")}</Link>
      </div>
    </AuthLayout>
  );
}
