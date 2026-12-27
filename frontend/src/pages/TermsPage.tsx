import { useQuery } from "@tanstack/react-query";
import { Link } from "react-router-dom";
import { get } from "../api/client";
import type { LegalNotice } from "../api/types";
import { useAuth } from "../auth/AuthContext";
import { AuthLayout } from "../components/AuthLayout";
import { rich, t } from "../i18n";

/** Contract between the publisher and the users. To be reviewed by a lawyer before the opening. */
export function TermsPage() {
  const { user } = useAuth();
  const { data } = useQuery({ queryKey: ["legal"], queryFn: () => get<LegalNotice>("/meta/legal") });
  const contact = data?.contact_email ? (
    <a href={`mailto:${data.contact_email}`}>{data.contact_email}</a>
  ) : (
    t("la page Support de l'application")
  );
  return (
    <AuthLayout title={t("Conditions d'utilisation")} subtitle={t("Ce que DowsonBost vous apporte, et ce que chacun s'engage à respecter.")}>
      <div className="privacy">
        <h2>{t("Le service")}</h2>
        <p>
          {rich("DowsonBost est édité par {operator}. Il aide les candidats à trouver des offres, à les comparer à leur CV et à préparer leurs candidatures. Il permet aux entreprises vérifiées de publier des offres et d'échanger avec les candidats.", {
            operator: data?.operator_name || t("L'éditeur de DowsonBost"),
          })}
        </p>
        <p>{t("L'utilisation est gratuite. Si une option payante est proposée un jour, rien ne vous sera facturé sans votre accord.")}</p>

        <h2>{t("Votre compte")}</h2>
        <ul>
          <li>{t("Vous devez avoir au moins 16 ans et donner des informations exactes.")}</li>
          <li>{t("Votre compte est personnel. Gardez votre mot de passe secret et prévenez-nous si quelqu'un d'autre l'utilise.")}</li>
          <li>{t("Vous pouvez supprimer votre compte à tout moment depuis votre profil.")}</li>
        </ul>

        <h2>{t("Pour les candidats")}</h2>
        <ul>
          <li>{t("Les scores, les lettres et les CV adaptés sont préparés avec l'aide d'une intelligence artificielle, qui peut se tromper. Relisez tout avant d'envoyer : vous restez responsable de ce que vous envoyez.")}</li>
          <li>{t("Votre candidature part seulement quand vous le demandez.")}</li>
          <li>{t("Beaucoup d'offres viennent d'autres sites. Nous ne pouvons pas garantir qu'elles sont exactes ou encore ouvertes, ni que vous obtiendrez une réponse ou un emploi.")}</li>
        </ul>

        <h2>{t("Pour les entreprises")}</h2>
        <ul>
          <li>{t("Vous publiez de vraies offres, pour des postes à pourvoir, et vous respectez le droit du travail et l'égalité entre les candidats.")}</li>
          <li>{t("Vous utilisez les données des candidats seulement pour recruter, et vous ne les transmettez à personne d'autre.")}</li>
          <li>{t("Le score est une aide au tri. Une personne doit examiner les candidatures et prendre la décision.")}</li>
          <li>{t("Nous vérifions chaque entreprise avant de lui ouvrir la recherche de candidats, et nous pouvons refuser ou suspendre un compte.")}</li>
        </ul>

        <h2>{t("Ce qui est interdit")}</h2>
        <p>
          {rich("Vous respectez les {rules}. Il est aussi interdit de copier en masse le contenu du site, de contourner ses protections ou de gêner son fonctionnement.", {
            rules: <Link to="/regles">{t("règles de publication")}</Link>,
          })}
        </p>

        <h2>{t("Suspension d'un compte")}</h2>
        <p>{t("Si ces conditions ne sont pas respectées, nous pouvons retirer un contenu ou suspendre un compte. Nous donnons nos raisons, et vous pouvez les contester depuis la page Support.")}</p>
        {data?.contact_email && <p>{rich("Si vous ne pouvez plus vous connecter, écrivez à {contact}.", { contact })}</p>}

        <h2>{t("Vos contenus")}</h2>
        <p>{t("Votre CV, vos textes et vos images restent à vous. Vous nous autorisez à les utiliser seulement pour faire fonctionner le service.")}</p>

        <h2>{t("Notre responsabilité")}</h2>
        <p>{t("Nous faisons notre possible pour que le service fonctionne, sans pouvoir garantir qu'il soit toujours disponible ni sans erreur. Rien dans ces conditions ne limite les droits que la loi vous donne.")}</p>

        <h2>{t("Changements et loi applicable")}</h2>
        <p>{t("Nous vous prévenons par e-mail ou dans l'application avant un changement important de ces conditions. Le droit français s'applique, sans retirer aux consommateurs la protection de la loi de leur pays.")}</p>
        <p>{rich("Une question ou un désaccord ? Écrivez-nous d'abord : {contact}.", { contact })}</p>
      </div>
      <div className="auth-links">
        <Link to={user ? "/" : "/connexion"}>{user ? t("Retour à l'accueil") : t("Retour à la connexion")}</Link>
        <Link to="/confidentialite">{t("Vos données")}</Link>
        <Link to="/mentions-legales">{t("Mentions légales")}</Link>
      </div>
    </AuthLayout>
  );
}
