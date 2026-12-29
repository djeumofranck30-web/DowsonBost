import { useMutation } from "@tanstack/react-query";
import { useState, type FormEvent } from "react";
import { Link, useLocation, useNavigate } from "react-router-dom";
import { post } from "../../api/client";
import { EMPTY_SCHOOL, type SchoolDetails } from "../../api/school";
import { useAuth } from "../../auth/AuthContext";
import { AuthLayout } from "../../components/AuthLayout";
import { ConfirmEmail, needsEmailCode } from "../../components/ConfirmEmail";
import { RecommendedBy } from "../../components/Recommend";
import { Alert, Button, Field, TextInput } from "../../components/ui";
import { getLanguage, rich, t } from "../../i18n";
import { localCountry } from "../../lib/country";
import { SchoolFields } from "./SchoolFields";

export function RegisterSchoolPage() {
  const navigate = useNavigate();
  const { login } = useAuth();
  const recommended_by = useLocation().hash.slice(1); // see RecommendationPage
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [details, setDetails] = useState<SchoolDetails>({ ...EMPTY_SCHOOL, country: localCountry() });
  const register = useMutation({
    mutationFn: async () => {
      await post("/auth/register-school", { ...details, email: email.trim(), password, preferred_language: getLanguage(), recommended_by });
      await login(email.trim(), password);
    },
    onSuccess: () => navigate("/", { replace: true }),
  });

  function submit(event: FormEvent) {
    event.preventDefault();
    register.mutate();
  }

  if (needsEmailCode(register.error)) {
    return (
      <AuthLayout title={t("Confirmez votre e-mail")}>
        <ConfirmEmail email={email.trim()} password={password} notice={register.error.message} />
      </AuthLayout>
    );
  }
  return (
    <AuthLayout
      title={t("Créer un espace école ou CFA")}
      subtitle={t("Invitez vos élèves avec un lien et suivez combien ont trouvé un contrat.")}
    >
      <RecommendedBy code={recommended_by} />
      <form onSubmit={submit} className="stack">
        <SchoolFields value={details} onChange={setDetails} />
        <Field label={t("E-mail professionnel")}>
          <TextInput type="email" required autoComplete="email" value={email} onChange={(e) => setEmail(e.target.value)} />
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
        <p className="muted small">{t("L'administrateur vérifie chaque école avant d'ouvrir son lien d'invitation.")}</p>
        <Alert>{register.error instanceof Error ? register.error.message : ""}</Alert>
        <Button type="submit" busy={register.isPending}>
          {t("Créer mon compte")}
        </Button>
      </form>
      <p className="muted small">
        {rich("En créant un compte, vous acceptez les {terms} et les {rules}.", {
          terms: <Link to="/conditions">{t("conditions d'utilisation")}</Link>,
          rules: <Link to="/regles">{t("règles de publication")}</Link>,
        })}
      </p>
      <div className="auth-links">
        <Link to="/connexion">{t("J'ai déjà un compte")}</Link>
        <Link to="/inscription">{t("Je cherche un emploi")}</Link>
        <Link to="/confidentialite">{t("Comment vos données sont utilisées")}</Link>
      </div>
    </AuthLayout>
  );
}
