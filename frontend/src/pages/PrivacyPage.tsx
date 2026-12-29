import { useQuery } from "@tanstack/react-query";
import { Link } from "react-router-dom";
import { get } from "../api/client";
import type { PrivacyFacts } from "../api/types";
import { useAuth } from "../auth/AuthContext";
import { AuthLayout } from "../components/AuthLayout";
import { Alert } from "../components/ui";
import { rich, t } from "../i18n";

export function PrivacyPage() {
  const { user } = useAuth();
  const { data, error } = useQuery({
    queryKey: ["privacy"],
    queryFn: () => get<PrivacyFacts>("/meta/privacy"),
  });

  return (
    <AuthLayout title={t("Vos données personnelles")} subtitle={t("Ce que DowsonBost garde, pourquoi et pendant combien de temps.")}>
      <Alert>{error instanceof Error ? error.message : ""}</Alert>
      {data ? <PrivacyText facts={data} /> : null}
      <div className="auth-links">
        <Link to={user ? "/profil" : "/connexion"}>{user ? t("Retour à mon profil") : t("Retour à la connexion")}</Link>
      </div>
    </AuthLayout>
  );
}

function PrivacyText({ facts }: { facts: PrivacyFacts }) {
  const abroad = facts.ai_services.filter((name) => !facts.ai_services_in_europe.includes(name));
  const contact = facts.contact_email ? (
    <a href={`mailto:${facts.contact_email}`}>{facts.contact_email}</a>
  ) : (
    t("la page Support de l'application")
  );
  return (
    <div className="privacy">
      <h2>{t("Qui est responsable ?")}</h2>
      <p>
        {rich("{operator}. Pour toute question sur vos données : {contact}.", {
          operator: facts.operator_name || t("L'éditeur de DowsonBost"),
          contact,
        })}
      </p>

      <h2>{t("Ce que nous gardons")}</h2>
      <ul>
        <li>{t("Votre compte : nom, e-mail, mot de passe (brouillé, personne ne peut le lire) et, si vous les donnez, téléphone et photo.")}</li>
        {facts.google_sign_in ? (
          <li>{t("Si vous utilisez « Continuer avec Google » : votre nom, votre e-mail et le numéro de votre compte Google. Nous ne recevons ni votre mot de passe Google, ni vos messages.")}</li>
        ) : null}
        <li>{t("Votre date de naissance : elle sert à vérifier que vous avez 16 ans et à demander l'accord d'un parent avant 18 ans. Ni les entreprises, ni les écoles, ni l'intelligence artificielle ne la reçoivent.")}</li>
        <li>{t("Si vous avez moins de 18 ans : l'e-mail et le nom du parent qui répond, sa réponse et sa date, comme preuve de son accord.")}</li>
        <li>{t("Votre recherche : métier, contrat, expérience et lieux souhaités.")}</li>
        <li>{t("Votre profil détaillé, si vous le remplissez : expériences, formations, compétences, langues, certifications, permis, projets, bénévolat, centres d'intérêt, liens et disponibilité.")}</li>
        <li>{t("Votre CV (le fichier et son texte), vos analyses, vos lettres, CV adaptés et préparations d'entretien, et le suivi de vos candidatures.")}</li>
        <li>{t("Votre commune de départ et votre moyen de transport, si vous demandez les temps de trajet. Aucune adresse précise, et personne d'autre ne les voit.")}</li>
        <li>{t("Vos simulations d'entretien : questions, réponses écrites ou dictées, et conseils. L'intelligence artificielle lit les réponses pour vous conseiller ; aucune entreprise ni école ne les voit. Vous pouvez les supprimer.")}</li>
        <li>{t("Si vous importez votre profil depuis LinkedIn ou une offre avec l'extension : seulement ce que vous confirmez. Le fichier de LinkedIn n'est pas gardé et l'extension ne lit une page que lorsque vous cliquez.")}</li>
        <li>{t("Si vous suivez vos premiers jours dans un nouveau poste : le poste, les dates, vos étapes et vos notes. Vous seul les lisez, et vous pouvez tout effacer.")}</li>
        <li>{t("Si vous invitez des amis : votre lien et la liste de ceux qui sont venus. Votre ami voit votre prénom ; vous voyez son prénom et la date de son inscription, seulement s'il l'accepte.")}</li>
        <li>{t("Vos messages au support et aux entreprises, et vos candidatures à leurs offres.")}</li>
        <li>{t("Si vous signalez un contenu : votre nom, votre e-mail et votre explication. L'auteur du contenu ne les reçoit pas.")}</li>
        <li>{t("Pour un compte entreprise : l'entreprise, son immatriculation, son adresse, la personne à contacter, ses images et ses offres. Sa page publique montre à tous son nom, son logo, ses images, son secteur, sa taille, sa ville, son site, sa présentation, sa vidéo, sa culture, ses engagements, ses actualités, ses fiches métiers, les témoignages de ses salariés et ses offres en cours.")}</li>
        <li>{t("Si une entreprise vous invite comme recruteur : votre e-mail, jusqu'à votre inscription ou un mois après la fin de l'invitation. Vos collègues voient ensuite votre nom, votre e-mail, vos notes et vos messages aux candidats.")}</li>
        <li>{t("Si vous rejoignez votre école ou votre CFA : son nom, la date de votre accord, si vous montrez votre nom et si vous avez trouvé un contrat. Votre adresse e-mail de l'école sert seulement à vérifier que vous en faites partie : nous en gardons une empreinte, pas l'adresse. Sans cette adresse, l'école voit votre nom pour accepter ou refuser votre demande.")}</li>
        <li>{t("Si vous postulez à une offre partagée par votre école, l'entreprise vous compte parmi les candidatures venues d'écoles. Elle ne voit pas le nom de votre école.")}</li>
        <li>{t("Pour un compte école : l'école, son SIRET, sa ville, la personne à contacter et les offres partagées avec ses élèves. Une entreprise voit combien d'écoles ont partagé son offre, jamais lesquelles. Si l'école ouvre sa page publique, tout le monde y voit son nom, sa ville, sa présentation, ses formations, son site et ses articles.")}</li>
        <li>{t("Si votre école vous invite par son fichier d'élèves : votre nom, votre e-mail et votre groupe, jusqu'à votre réponse ou 90 jours. Si vous acceptez un suivi individuel : les notes et les rendez-vous de vos conseillers, que vous lisez dans votre profil.")}</li>
        <li>{t("Si vous le choisissez aussi : l'entreprise où vous travaillez, le nom, le poste et le contact professionnel de votre tuteur, et les comptes rendus des visites de votre école. Vous les effacez quand vous voulez. Vous êtes tuteur ? Vous pouvez demander leur suppression à la même adresse.")}</li>
        <li>{t("6 et 12 mois après votre formation : si vous travaillez, étudiez ou cherchez un emploi, seulement si vous répondez.")}</li>
        <li>{t("Votre avis sur le recrutement d'une entreprise, si vous en donnez un : trois notes et un commentaire.")}</li>
        <li>{t("Votre avis sur DowsonBost, si vous en donnez un : une note, un commentaire et leur date.")}</li>
        <li>{t("Vos réponses aux questions et au test de compétences d'une entreprise, avec votre candidature. Si vous demandez un tiers de temps en plus, l'entreprise ne le sait pas.")}</li>
        <li>{t("Vos inscriptions aux forums et rencontres. Un candidat y donne seulement son nom à l'école ; une entreprise donne aussi son contact.")}</li>
        <li>{t("Votre témoignage, si vous en écrivez un et acceptez qu'il paraisse avec votre nom. Vous pouvez le retirer à tout moment.")}</li>
        <li>{t("Si une entreprise ou une école vous a recommandé DowsonBost et que vous créez un compte avec son lien : elle voit le nom de votre organisation, la date de votre inscription et si votre compte est validé.")}</li>
        <li>{t("Les entreprises et les écoles que vous suivez, pour vous écrire quand une entreprise publie une offre et montrer leurs actualités en premier. Elles voient leur nombre d'abonnés, jamais votre nom.")}</li>
        <li>{t("Si vous activez les notifications : l'adresse que votre navigateur nous donne pour cet appareil et vos choix. Les désactiver ou vous déconnecter les coupe.")}</li>
        <li>{t("Un journal technique : connexions, analyses, candidatures envoyées et erreurs, avec votre nom et votre e-mail.")}</li>
      </ul>
      <p>
        {t("Le nom, l'e-mail et la date de naissance sont obligatoires pour créer un compte. L'analyse des offres demande aussi un CV, un métier et un lieu. Le reste est facultatif.")}
      </p>

      <h2>{t("Pourquoi")}</h2>
      <p>
        {t("Pour fournir le service que vous demandez : trouver des offres, les comparer à votre CV et préparer vos candidatures (exécution du contrat). Le journal technique sert à la sécurité et au dépannage (intérêt légitime). Vos données ne sont ni vendues, ni utilisées pour de la publicité.")}
      </p>
      <p>
        {t("Ce que vous choisissez d'activer repose sur votre accord : être visible des entreprises, le lien avec votre école, un témoignage, les notifications, les alertes par e-mail. Vous pouvez le retirer à tout moment, au même endroit, sans perdre votre compte.")}
      </p>

      <h2>{t("Qui les reçoit")}</h2>
      <ul>
        <li>
          {t(
            "L'intelligence artificielle{services} reçoit le texte de votre CV et votre profil pour comparer les offres, rédiger vos documents et préremplir votre profil si vous le demandez.",
            { services: facts.ai_services.length ? ` (${facts.ai_services.join(", ")})` : "" },
          )}
        </li>
        <li>{t("Avant 18 ans, rien n'est envoyé à une intelligence artificielle sans l'accord d'un parent. Avec cet accord, seule celle de Mistral, une entreprise française, est utilisée.")}</li>
        <li>{t("Les sites d'emploi reçoivent le métier et le lieu recherchés, sans votre nom ni votre CV.")}</li>
        <li>{t("Un recruteur reçoit votre candidature seulement quand vous la lui envoyez.")}</li>
        <li>{t("Les entreprises inscrites, vérifiées par l'administrateur, voient un profil réduit (prénom, initiale du nom, métier, lieux, niveau, compétences, langues, disponibilité et les rubriques que vous choisissez de montrer) seulement si vous l'acceptez. Ce choix est désactivé au départ et se change dans votre profil.")}</li>
        <li>{t("Quand vous postulez à une offre déposée sur DowsonBost, l'entreprise reçoit votre nom, vos coordonnées, votre parcours, votre CV, votre message et votre score. Retirer la candidature efface ce dossier.")}</li>
        <li>{t("L'entreprise peut écrire des notes sur votre candidature. Vous les recevez quand vous téléchargez vos données, et elles sont effacées avec la candidature.")}</li>
        <li>{t("Une entreprise peut garder votre profil dans son vivier pour une prochaine offre. Vous êtes prévenu, vous lisez ce qu'elle a noté, et vous pouvez vous retirer.")}</li>
        <li>{t("Une entreprise peut relier son logiciel de recrutement à DowsonBost : il reçoit alors les candidatures à ses offres, avec les CV. Elle en est responsable.")}</li>
        <li>{t("Pendant un entretien vidéo, l'image et le son vont d'un appareil à l'autre et ne sont pas enregistrés. L'autre appareil et le serveur qui les met en relation voient votre adresse internet.")}</li>
        <li>{t("Si vous synchronisez votre agenda : Google, Microsoft ou Apple lisent le titre, la date et le lieu de vos rendez-vous. Arrêter la synchronisation coupe cet accès.")}</li>
        <li>{t("Si vous rejoignez votre école avec son lien, elle voit combien de ses élèves ont trouvé un contrat, et votre nom seulement si vous choisissez de le montrer. Avec un suivi individuel, ses conseillers voient aussi le métier que vous cherchez et combien vous avez de candidatures et d'entretiens. Vous pouvez retirer cet accord à tout moment.")}</li>
        <li>{t("Avec ce suivi, vos conseillers sont prévenus si votre recherche dure, pour vous aider. L'entreprise où vous travaillez et votre tuteur ne leur sont montrés que si vous les donnez.")}</li>
        <li>{t("De vos réponses sur votre situation, l'école ne lit que des totaux, à partir de cinq réponses.")}</li>
        <li>{t("Votre avis sur une entreprise paraît sur sa page sans votre nom et avec le mois seulement, à partir de trois avis. L'administrateur voit qui l'a écrit si quelqu'un le signale.")}</li>
        <li>{t("Votre avis sur DowsonBost est lu par nos administrateurs, avec votre nom. S'il paraît sur le site, c'est sans votre nom. Avant 18 ans, votre commentaire reste privé.")}</li>
        {facts.google_sign_in ? (
          <li>{t("Google sait que vous vous connectez à DowsonBost seulement si vous choisissez « Continuer avec Google ».")}</li>
        ) : null}
        <li>{t("Si vous utilisez les commandes vocales : votre navigateur transforme votre voix en texte et peut envoyer le son à son éditeur (par exemple Google, Apple ou Microsoft). DowsonBost ne reçoit ni le son ni le texte. Le micro s'ouvre seulement quand vous cliquez dessus, et vous pouvez écrire à la place.")}</li>
        <li>{t("Si vous activez les notifications : le service de votre navigateur (Google, Apple, Mozilla ou Microsoft) les transporte jusqu'à votre appareil. Leur contenu est chiffré, il ne peut pas le lire.")}</li>
        <li>{t("Nos prestataires d'hébergement et d'envoi d'e-mails traitent les données pour notre compte.")}</li>
      </ul>
      <p>
        {t("Le score d'une offre est calculé automatiquement, sans votre nom, votre âge, votre sexe, votre adresse, votre nationalité ni votre situation familiale. C'est une aide : vous décidez de postuler et une personne de l'entreprise décide de la suite. Si votre score est sous le minimum fixé par l'entreprise, vous pouvez demander qu'une personne lise quand même votre dossier. Les entreprises voient ce score si vous postulez ou si vous acceptez d'être visible.")}
      </p>

      <h2>{t("Hors de l'Union européenne")}</h2>
      {abroad.length ? (
        <p>
          {t("L'intelligence artificielle est fournie par {services}, aux États-Unis : le texte de votre CV et votre profil y sont envoyés pour obtenir la réponse.", {
            services: abroad.join(", "),
          })}{" "}
          {rich("Cet envoi est encadré par un contrat de protection des données et par les clauses types de la Commission européenne. Vous pouvez en demander une copie à {contact}.", { contact })}
        </p>
      ) : null}
      {facts.ai_services_in_europe.length ? (
        <p>
          {t("L'intelligence artificielle de {services} garde vos textes dans l'Union européenne. Si l'un de ses prestataires est ailleurs, les mêmes clauses types s'appliquent.", {
            services: facts.ai_services_in_europe.join(", "),
          })}
        </p>
      ) : null}
      <p>{t("D'autres services peuvent aussi traiter des données hors de l'Union européenne : celui de votre navigateur pour les notifications ou la voix, et Google si vous vous connectez avec.")}</p>

      <h2>{t("Combien de temps")}</h2>
      <ul>
        <li>
          {t(
            "Analyses : {months} mois, puis suppression automatique. Celles qui contiennent une offre enregistrée, une candidature suivie ou une note restent jusqu'à la suppression du compte.",
            { months: facts.analysis_retention_months },
          )}
        </li>
        <li>
          {t("Réponses de l'intelligence artificielle gardées pour éviter de refaire un calcul : {days} jours.", {
            days: facts.ai_cache_days,
          })}
        </li>
        <li>
          {t("Candidatures et messages échangés avec une entreprise : {months} mois après le dernier contact.", {
            months: facts.company_retention_months,
          })}
        </li>
        <li>
          {t("Signalements : {months} mois après notre décision, avec une copie du contenu signalé.", {
            months: facts.report_retention_months,
          })}
        </li>
        <li>
          {t("Lien avec votre école, visites et réponses comprises : {months} mois après votre accord, ou {later} mois après la fin de votre formation si c'est plus tard. Tout est effacé dès que vous retirez votre accord.", {
            months: facts.school_retention_months,
            later: facts.school_outcome_months,
          })}
        </li>
        <li>{t("Avis sur un recrutement : {months} mois, ou dès que vous l'effacez.", { months: facts.company_retention_months })}</li>
        <li>{t("Avis sur DowsonBost : {months} mois, ou dès que vous l'effacez.", { months: facts.company_retention_months })}</li>
        <li>{t("Profil gardé dans le vivier d'une entreprise : deux ans au plus.")}</li>
        <li>
          {t("Compte, CV actuel et messages au support : jusqu'à la suppression du compte. Un compte resté {months} mois sans connexion est supprimé ; un e-mail vous prévient un mois avant.", {
            months: facts.inactive_account_months,
          })}
        </li>
        <li>{t("Accord d'un parent : jusqu'à un an environ après vos 18 ans. Une demande restée sans réponse est effacée après 14 jours.")}</li>
        <li>{t("Journal technique : votre nom, votre e-mail et le détail des événements sont effacés avec le compte.")}</li>
        <li>{t("Copies de sauvegarde : {days} jours de plus.", { days: facts.backup_days })}</li>
      </ul>

      <h2>{t("Vos droits")}</h2>
      <p>
        {rich(
          "Vous pouvez consulter, corriger, télécharger et supprimer vos données depuis votre profil, rubrique « Mes données ». Vous pouvez aussi demander leur effacement, limiter leur utilisation ou vous y opposer en écrivant à {contact}. Nous répondons sous un mois. Si la réponse ne vous convient pas, vous pouvez saisir la {cnil}.",
          {
            contact,
            cnil: (
              <a href="https://www.cnil.fr/fr/plaintes" target="_blank" rel="noreferrer">
                {t("CNIL")}
              </a>
            ),
          },
        )}
      </p>

      <h2>{t("Cookies")}</h2>
      <p>
        {t("Aucun cookie publicitaire ni outil de mesure d'audience. Votre navigateur garde seulement ce qui vous laisse connecté et vos choix d'affichage, comme la langue ou le mode sombre.")}{" "}
        {t("Les entreprises voient combien de fois leur page et leurs offres sont ouvertes, jamais par qui.")}{" "}
        {t("La vidéo d'une entreprise vient de YouTube, Vimeo ou Dailymotion : ce site n'est contacté, et ne peut déposer des cookies, que si vous cliquez pour la lire.")}
      </p>
    </div>
  );
}
