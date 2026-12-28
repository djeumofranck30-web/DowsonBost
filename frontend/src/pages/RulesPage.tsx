import { useQuery } from "@tanstack/react-query";
import { Link } from "react-router-dom";
import { get } from "../api/client";
import type { LegalNotice } from "../api/types";
import { useAuth } from "../auth/AuthContext";
import { AuthLayout } from "../components/AuthLayout";
import { rich, t } from "../i18n";

/** What can be published, and how reports are handled: articles 11, 12 and 14 of the regulation (EU) 2022/2065. */
export function RulesPage() {
  const { user } = useAuth();
  const { data } = useQuery({ queryKey: ["legal"], queryFn: () => get<LegalNotice>("/meta/legal") });
  const contact = data?.contact_email ? (
    <a href={`mailto:${data.contact_email}`}>{data.contact_email}</a>
  ) : (
    t("la page Support de l'application")
  );
  return (
    <AuthLayout title={t("Règles de publication")} subtitle={t("Pour les offres, les pages d'entreprise et les messages.")}>
      <div className="privacy">
        <h2>{t("Ce qui est interdit")}</h2>
        <ul>
          <li>{t("Les fausses offres, les arnaques et les demandes d'argent aux candidats.")}</li>
          <li>{t("Les offres qui écartent des personnes pour leur origine, leur sexe, leur âge, leur religion, leur handicap ou un autre motif interdit par la loi.")}</li>
          <li>{t("Les insultes, les menaces, le harcèlement et les propos haineux.")}</li>
          <li>{t("Les données personnelles d'une autre personne, publiées sans son accord.")}</li>
          <li>{t("Les images, les textes et les marques utilisés sans en avoir le droit.")}</li>
          <li>{t("Tout autre contenu contraire à la loi, et la publicité sans lien avec un emploi.")}</li>
        </ul>

        <h2>{t("Signaler un contenu")}</h2>
        <p>
          {t("Un lien « Signaler » se trouve sur chaque offre, chaque page d'entreprise et chaque message reçu. Il n'est pas nécessaire d'avoir un compte pour signaler une offre ou une page. Vous recevez un e-mail de confirmation, puis notre décision.")}
        </p>

        <h2>{t("Comment nous décidons")}</h2>
        <p>{t("Une personne lit chaque signalement et décide. Aucun outil automatique ne retire un contenu.")}</p>
        <p>{t("Avant sa mise en ligne, un programme compare chaque offre à des signes d'arnaque ou de discrimination : argent demandé, pièces d'identité, contact hors du site, salaire irréaliste, texte copié. S'il en trouve, l'offre attend qu'une personne la lise. L'entreprise voit pourquoi et peut corriger.")}</p>
        <p>{t("Selon la gravité, nous pouvons laisser le contenu en ligne, retirer une offre, un message, un texte, une image ou une vidéo, ou suspendre une entreprise.")}</p>
        <p>{t("L'auteur reçoit nos raisons par e-mail et dans sa page Support. Nous ne lui disons pas qui a signalé.")}</p>

        <h2>{t("Contester une décision")}</h2>
        <p>
          {rich("L'auteur peut répondre dans sa page Support. La personne qui a signalé peut écrire à {contact}. Nous examinons de nouveau le contenu et pouvons le remettre en ligne. Chacun peut aussi saisir la justice.", { contact })}
        </p>

        <h2 id="securite">{t("Signaler une faille de sécurité")}</h2>
        <p>
          {rich("Écrivez à {contact} en décrivant les étapes pour la reproduire. Nous répondons sous trois jours ouvrés. Restez sur vos propres comptes de test, n'ouvrez pas les données d'autres personnes et ne ralentissez pas le site : nous n'engagerons alors aucune poursuite. Laissez-nous le temps de corriger avant d'en parler.", { contact })}
        </p>

        <h2>{t("Nous contacter")}</h2>
        <p>{rich("Utilisateurs et autorités peuvent nous écrire en français ou en anglais : {contact}. Une personne vous répond.", { contact })}</p>
      </div>
      <div className="auth-links">
        <Link to={user ? "/" : "/connexion"}>{user ? t("Retour à l'accueil") : t("Retour à la connexion")}</Link>
        <Link to="/mentions-legales">{t("Mentions légales")}</Link>
      </div>
    </AuthLayout>
  );
}
