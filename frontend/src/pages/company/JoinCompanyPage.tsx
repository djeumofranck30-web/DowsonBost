import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState, type FormEvent } from "react";
import { Link, useLocation, useNavigate } from "react-router-dom";
import { post } from "../../api/client";
import { useAuth } from "../../auth/AuthContext";
import { AuthLayout } from "../../components/AuthLayout";
import { Alert, Button, Field, Loading, TextInput } from "../../components/ui";
import { getLanguage, rich, t } from "../../i18n";

/** Opened from the e-mail that invites a colleague to recruit for a company. */
export function JoinCompanyPage() {
  const token = useLocation().hash.slice(1);
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  const { user, login } = useAuth();
  const [name, setName] = useState("");
  const [password, setPassword] = useState("");
  const invitation = useQuery({
    queryKey: ["team-invitation", token],
    queryFn: () => post<{ company: string; email: string; kind?: "company" | "school" }>("/auth/team-invitation", { token }),
    // Asked once: the link no longer works after the account is created.
    staleTime: Infinity,
    refetchOnWindowFocus: false,
    retry: false,
  });
  const join = useMutation({
    mutationFn: async () => {
      const { email } = await post<{ email: string }>("/auth/join-company", {
        token,
        full_name: name,
        password,
        preferred_language: getLanguage(),
      });
      await login(email, password.trim());
    },
    onSuccess: () => {
      queryClient.clear(); // what another account had opened in this tab
      navigate("/", { replace: true });
    },
  });

  function submit(event: FormEvent) {
    event.preventDefault();
    join.mutate();
  }

  if (invitation.isLoading) return <Loading />;
  if (!invitation.data) {
    return (
      <AuthLayout title={t("Rejoindre une équipe")}>
        <Alert>{invitation.error instanceof Error ? invitation.error.message : t("Chargement impossible.")}</Alert>
        <div className="auth-links">
          <Link to={user ? "/" : "/connexion"}>{user ? t("Accueil") : t("J'ai déjà un compte")}</Link>
        </div>
      </AuthLayout>
    );
  }
  return (
    <AuthLayout
      title={t("Rejoindre {company}", { company: invitation.data.company })}
      subtitle={
        invitation.data.kind === "school"
          ? t("Créez votre accès : vous accompagnerez les élèves avec vos collègues.")
          : t("Créez votre accès : vous partagerez les offres et les candidatures avec vos collègues.")
      }
    >
      {user ? <Alert kind="info">{t("Vous êtes connecté avec un autre compte. Il sera déconnecté sur cet appareil.")}</Alert> : null}
      <form className="stack" onSubmit={submit}>
        <Field label={t("Votre e-mail")}>
          <TextInput type="email" readOnly autoComplete="username" value={invitation.data.email} />
        </Field>
        <Field label={t("Votre nom complet")}>
          <TextInput required minLength={2} autoComplete="name" value={name} onChange={(e) => setName(e.target.value)} />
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
        <Alert>{join.error instanceof Error ? join.error.message : ""}</Alert>
        <Button type="submit" busy={join.isPending}>
          {t("Rejoindre l'équipe")}
        </Button>
      </form>
      <p className="muted small">
        {rich("En créant un compte, vous acceptez les {terms} et les {rules}.", {
          terms: <Link to="/conditions">{t("conditions d'utilisation")}</Link>,
          rules: <Link to="/regles">{t("règles de publication")}</Link>,
        })}
      </p>
      <div className="auth-links">
        <Link to="/confidentialite">{t("Comment vos données sont utilisées")}</Link>
      </div>
    </AuthLayout>
  );
}
