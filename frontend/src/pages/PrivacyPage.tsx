import { useQuery } from "@tanstack/react-query";
import { Link } from "react-router-dom";
import { get } from "../api/client";
import type { PrivacyFacts } from "../api/types";
import { useAuth } from "../auth/AuthContext";
import { AuthLayout } from "../components/AuthLayout";
import { Alert } from "../components/ui";

export function PrivacyPage() {
  const { user } = useAuth();
  const { data, error } = useQuery({
    queryKey: ["privacy"],
    queryFn: () => get<PrivacyFacts>("/meta/privacy"),
  });

  return (
    <AuthLayout title="Vos données personnelles" subtitle="Ce que DowsonBost garde, pourquoi et pendant combien de temps.">
      <Alert>{error instanceof Error ? error.message : ""}</Alert>
      {data ? <PrivacyText facts={data} /> : null}
      <div className="auth-links">
        <Link to={user ? "/profil" : "/connexion"}>{user ? "Retour à mon profil" : "Retour à la connexion"}</Link>
        <Link to="/mentions-legales">Mentions légales</Link>
      </div>
    </AuthLayout>
  );
}

function PrivacyText({ facts }: { facts: PrivacyFacts }) {
  const contact = facts.contact_email ? (
    <a href={`mailto:${facts.contact_email}`}>{facts.contact_email}</a>
  ) : (
    "la page Support de l'application"
  );
  return (
    <div className="privacy">
      <h2>Qui est responsable ?</h2>
      <p>
        {facts.operator_name || "L'éditeur de DowsonBost"}. Pour toute question sur vos données : {contact}.
      </p>

      <h2>Ce que nous gardons</h2>
      <ul>
        <li>Votre compte : nom, e-mail, mot de passe (brouillé, personne ne peut le lire) et, si vous les donnez, téléphone et photo.</li>
        <li>Votre recherche : métier, contrat, expérience et lieux souhaités.</li>
        <li>Le texte de votre CV, vos analyses, vos lettres et CV adaptés, et le suivi de vos candidatures.</li>
        <li>Vos messages au support.</li>
        <li>Un journal technique : connexions, analyses, candidatures envoyées et erreurs, avec votre nom et votre e-mail.</li>
      </ul>
      <p>
        Le nom, l'e-mail et les critères de recherche sont obligatoires pour créer un compte. Sans CV, l'analyse des
        offres n'est pas possible. Le reste est facultatif.
      </p>

      <h2>Pourquoi</h2>
      <p>
        Pour fournir le service que vous demandez : trouver des offres, les comparer à votre CV et préparer vos
        candidatures (exécution du contrat). Le journal technique sert à la sécurité et au dépannage (intérêt légitime).
        Vos données ne sont ni vendues, ni utilisées pour de la publicité.
      </p>

      <h2>Qui les reçoit</h2>
      <ul>
        <li>
          L'intelligence artificielle{facts.ai_services.length ? ` (${facts.ai_services.join(", ")})` : ""} reçoit le
          texte de votre CV et votre profil pour comparer les offres et rédiger vos documents.
        </li>
        <li>Les sites d'emploi reçoivent le métier et le lieu recherchés, sans votre nom ni votre CV.</li>
        <li>Un recruteur reçoit votre candidature seulement quand vous la lui envoyez.</li>
        <li>Nos prestataires d'hébergement et d'envoi d'e-mails traitent les données pour notre compte.</li>
      </ul>
      <p>Certains de ces services, dont l'intelligence artificielle, peuvent traiter les données hors de l'Union européenne.</p>
      <p>
        Le score d'une offre est calculé automatiquement. C'est une aide : vous seul décidez de postuler, et il n'est
        jamais transmis au recruteur.
      </p>

      <h2>Combien de temps</h2>
      <ul>
        <li>
          Analyses : {facts.analysis_retention_months} mois, puis suppression automatique. Celles qui contiennent une
          offre enregistrée, une candidature suivie ou une note restent jusqu'à la suppression du compte.
        </li>
        <li>Réponses de l'intelligence artificielle gardées pour éviter de refaire un calcul : {facts.ai_cache_days} jours.</li>
        <li>Compte, CV actuel et messages : jusqu'à la suppression du compte.</li>
        <li>Journal technique : il n'est pas effacé automatiquement, même après la suppression du compte. Vous pouvez demander son effacement.</li>
        <li>Copies de sauvegarde : {facts.backup_days} jours de plus.</li>
      </ul>

      <h2>Vos droits</h2>
      <p>
        Vous pouvez consulter, corriger, télécharger et supprimer vos données depuis votre profil, rubrique « Mes
        données ». Vous pouvez aussi demander leur effacement, limiter leur utilisation ou vous y opposer en écrivant à{" "}
        {contact}. Nous répondons sous un mois. Si la réponse ne vous convient pas, vous pouvez saisir la{" "}
        <a href="https://www.cnil.fr/fr/plaintes" target="_blank" rel="noreferrer">
          CNIL
        </a>
        .
      </p>

      <h2>Cookies</h2>
      <p>
        Aucun cookie publicitaire ni outil de mesure d'audience. Votre navigateur garde seulement ce qui vous laisse
        connecté.
      </p>
    </div>
  );
}
