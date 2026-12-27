import { useMutation, useQuery } from "@tanstack/react-query";
import { useState, type FormEvent } from "react";
import { Link, useLocation, useNavigate } from "react-router-dom";
import { get, post } from "../../api/client";
import { invitationPath, useMySchool, useStoreMySchool, type MySchool } from "../../api/school";
import { useAuth } from "../../auth/AuthContext";
import type { User } from "../../api/types";
import { AuthLayout } from "../../components/AuthLayout";
import { WhatSchoolSees } from "../../components/MySchool";
import { ContractChips } from "../../components/SearchFields";
import { Alert, Button, Checkbox, Loading } from "../../components/ui";
import { t } from "../../i18n";
import { returnLater } from "../../lib/returnTo";

/** Opened from the link a school gives to its students. */
export function JoinSchoolPage() {
  const code = useLocation().hash.slice(1);
  const navigate = useNavigate();
  const { user, setUser } = useAuth();
  const mine = useMySchool().data?.school;
  const store = useStoreMySchool();
  const [agreed, setAgreed] = useState(false);
  const [showName, setShowName] = useState(false);
  const [contracts, setContracts] = useState<string[]>([]);
  // A search already chosen is left alone.
  const newSearch = Boolean(user) && !user?.target_job_title?.trim();
  const invitation = useQuery({
    queryKey: ["school-invitation", code],
    queryFn: () => post<{ name: string; city: string }>("/auth/school-invitation", { code }),
    retry: false,
  });
  const join = useMutation({
    mutationFn: () => post<{ school: MySchool | null }>("/me/school", { code, agreed, show_name: showName, contracts }),
    onSuccess: async (answer) => {
      store(answer);
      // The server may have changed the search of a new account.
      await get<User>("/users/me").then(setUser).catch(() => undefined);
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
      <WhatSchoolSees school={name} />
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
      ) : (
        <form className="stack" onSubmit={submit}>
          {mine && mine.name !== name ? (
            <Alert kind="info">{t("Vous quitterez {school} : on suit une seule école à la fois.", { school: mine.name })}</Alert>
          ) : null}
          {newSearch ? (
            <ContractChips label={t("Que cherchez-vous ?")} hint={t("Choisissez-en un ou plusieurs.")} value={contracts} onChange={setContracts} required />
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
          <Button type="submit" busy={join.isPending} disabled={!agreed || (newSearch && !contracts.length)}>
            {t("Rejoindre mon école")}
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
