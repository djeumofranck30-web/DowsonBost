import { msg } from "../i18n";

/**
 * What the voice says about each page. A sentence speaks about the element marked
 * `data-voice="<target>"`; it is skipped when that element is not on the screen.
 * The sound is recorded in advance: after changing a text or a translation, run
 * `scripts/voice/record.py` (see scripts/voice/README.md).
 */
export interface Step {
  text: string;
  target?: string;
}

const VISIBILITY: Step = { target: "visibility", text: msg("Ici, vous choisissez si les entreprises peuvent voir votre profil. Sans votre accord, vous restez invisible.") };
const DATA: Step = { target: "data", text: msg("Vos données restent à vous : téléchargez-les ou supprimez votre compte ici.") };

const MESSAGES: Step[] = [
  { target: "empty", text: msg("Vous n'avez pas encore de message. Ils apparaîtront ici dès le premier échange.") },
  { target: "conversations", text: msg("Vos conversations sont réunies ici. Cliquez sur un nom pour ouvrir les messages.") },
  { target: "composer", text: msg("Écrivez votre réponse ici, puis cliquez sur Envoyer.") },
];

const SUPPORT: Step[] = [
  { target: "title", text: msg("Une question, un blocage ? L'équipe vous répond sur cette page.") },
  { target: "composer", text: msg("Décrivez ce qui vous bloque, puis envoyez votre message.") },
  { target: "tour", text: msg("Vous pouvez aussi revoir la visite guidée du site.") },
];

const OFFER_FORM: Step[] = [
  { target: "job", text: msg("Décrivez le poste : l'intitulé, les missions, le contrat, le lieu et le salaire.") },
  { target: "picture", text: msg("Ajoutez une image si vous le souhaitez. Elle s'affiche en haut de votre offre.") },
  { target: "criteria", text: msg("Fixez vos critères et le score minimum. Votre offre est ensuite proposée aux candidats qui correspondent.") },
  { target: "publish", text: msg("Publiez l'offre, ou gardez-la en brouillon pour la finir plus tard.") },
];

const COMPANY_PAGE: Step[] = [
  { target: "company", text: msg("Voici la page de l'entreprise, avec sa présentation, ses photos et ses offres en cours.") },
  { target: "company-offers", text: msg("Ouvrez une offre pour lire le détail, puis postulez si elle vous plaît.") },
];

const ALL_OFFERS: Step[] = [
  { target: "title", text: msg("Toutes les offres des entreprises vérifiées sont réunies ici.") },
  { target: "school", text: msg("Cette carte vous relie à votre école. Quand vous avez signé votre contrat, dites-le ici.") },
  { target: "filters", text: msg("Cherchez par métier, par entreprise ou par ville, et choisissez un ou plusieurs contrats.") },
  { target: "offers", text: msg("Ouvrez une offre pour la lire en entier. Vous pouvez aussi l'enregistrer pour plus tard.") },
];

type Guides = Array<[path: RegExp, steps: Step[]]>;

/** Before signing in, and the pages open to everybody. */
const PUBLIC: Guides = [
  [
    /^\/connexion$/,
    [
      { target: "google", text: msg("Vous pouvez vous connecter avec votre compte Google, en un clic.") },
      { target: "form", text: msg("Saisissez votre e-mail et votre mot de passe, puis cliquez sur Se connecter.") },
      { target: "links", text: msg("Mot de passe oublié, ou pas encore de compte ? Les liens sont ici.") },
    ],
  ],
  [
    /^\/inscription$/,
    [
      { target: "google", text: msg("Le plus rapide est de créer votre compte avec Google.") },
      { target: "form", text: msg("Indiquez votre nom et votre e-mail, puis choisissez un mot de passe d'au moins huit caractères.") },
      { target: "links", text: msg("Vous avez déjà un compte ? Connectez-vous ici.") },
    ],
  ],
  [
    /^\/inscription-entreprise$/,
    [
      { target: "form", text: msg("Créez votre accès en deux étapes : d'abord vos coordonnées, ensuite votre entreprise.") },
      { text: msg("L'administrateur vérifie chaque entreprise avant de rendre ses offres visibles.") },
    ],
  ],
  [
    /^\/mot-de-passe-oublie$/,
    [{ target: "form", text: msg("Indiquez l'e-mail et le nom de votre compte. Vous recevez un code par e-mail, puis vous choisissez un nouveau mot de passe.") }],
  ],
  [
    /^\/confidentialite$/,
    [
      { target: "title", text: msg("Cette page explique ce que DowsonBost garde, pourquoi, et pendant combien de temps.") },
      { text: msg("Vos données ne sont ni vendues, ni utilisées pour de la publicité.") },
      { text: msg("Vous pouvez les télécharger ou les supprimer quand vous voulez, depuis votre profil.") },
    ],
  ],
];

const VISITOR: Guides = [
  [
    /^\/$/,
    [
      { target: "hero", text: msg("Bienvenue sur DowsonBost. Le site lit votre CV, trouve les offres qui vous correspondent et les classe pour vous.") },
      { target: "steps", text: msg("Tout se fait en trois étapes : importez votre CV, regardez vos offres classées, puis postulez et suivez vos réponses.") },
      { target: "score", text: msg("Chaque offre reçoit une note sur cent. Vous voyez ce qui correspond à votre profil, et ce qui manque.") },
      { target: "film", text: msg("Cette vidéo d'une minute montre le site en action. Choisissez la version candidat ou la version entreprise.") },
      { target: "hiring", text: msg("Vous recrutez ? Créez un compte entreprise, déposez vos offres et invitez les bons candidats.") },
      { target: "control", text: msg("Vous gardez la main : aucune candidature ne part sans votre accord.") },
      { target: "start", text: msg("Pour commencer, cliquez sur Créer un compte.") },
    ],
  ],
  [/^\/entreprises\/[^/]+$/, COMPANY_PAGE],
];

const CANDIDATE: Guides = [
  [
    /^\/$/,
    [
      { target: "hero", text: msg("Voici votre accueil. Vous y retrouvez l'essentiel de votre recherche d'emploi.") },
      { target: "start", text: msg("Commencez ici : importez votre CV et complétez votre profil. DowsonBost cherche ensuite les offres pour vous.") },
      { target: "week", text: msg("Voici votre semaine. Choisissez un nombre de candidatures à envoyer, et suivez vos progrès depuis lundi.") },
      { target: "stats", text: msg("Ces chiffres résument vos offres trouvées, vos candidatures et vos réponses.") },
      { target: "followups", text: msg("Ces candidatures attendent une réponse. Cliquez sur Relancer pour écrire au recruteur.") },
      { target: "offers", text: msg("Voici vos meilleures offres du moment. Le score va de zéro à cent : plus il est haut, plus l'offre vous correspond.") },
      { target: "analyses", text: msg("Vos analyses restent ici. Cliquez sur un poste pour revoir ses offres.") },
    ],
  ],
  [
    /^\/analyse$/,
    [
      { target: "title", text: msg("Ici, DowsonBost lit votre CV et cherche les offres qui vous correspondent.") },
      { target: "progress", text: msg("Une analyse est en cours. Vous pouvez quitter cette page, elle continue sans vous.") },
      { target: "setup", text: msg("Importez d'abord votre CV, puis dites quel métier vous cherchez, et où.") },
      { target: "form", text: msg("Choisissez votre CV, en PDF ou en Word, puis cliquez sur Lancer l'analyse.") },
      { target: "advanced", text: msg("Les options avancées sont facultatives. Vous pouvez les laisser telles quelles.") },
    ],
  ],
  [
    /^\/analyse\/[^/]+$/,
    [
      { target: "title", text: msg("Voici les offres trouvées par cette analyse, les plus proches de votre profil en premier.") },
      { target: "next", text: msg("Préparez votre candidature pour la meilleure offre, et choisissez d'être prévenu des suivantes.") },
      { target: "filters", text: msg("Filtrez par mot, par score minimum, ou changez l'ordre de la liste.") },
      { target: "offers", text: msg("Ouvrez une analyse pour comprendre le score. Vous pouvez ensuite enregistrer l'offre, l'écarter ou préparer votre candidature.") },
      { text: msg("Rien ne part sans votre accord : vous relisez la lettre et le CV avant l'envoi.") },
    ],
  ],
  [
    /^\/offres$/,
    [
      { target: "title", text: msg("Ces offres sont déposées directement sur DowsonBost par des entreprises vérifiées.") },
      { target: "offers", text: msg("Elles sont classées selon votre profil. Ouvrez le détail, puis cliquez sur Postuler si l'offre vous plaît.") },
      { target: "alert", text: msg("Cochez cette case pour recevoir un e-mail quand une nouvelle offre vous correspond.") },
      VISIBILITY,
    ],
  ],
  [
    /^\/offres\/[^/]+$/,
    [
      { target: "offer", text: msg("Voici le détail de l'offre : votre correspondance, le poste et ce que l'entreprise demande.") },
      { text: msg("Si elle vous plaît, cliquez sur Postuler. Vous confirmez toujours avant l'envoi.") },
    ],
  ],
  [
    /^\/candidatures$/,
    [
      { target: "stats", text: msg("Ces chiffres montrent vos candidatures envoyées, celles en attente et votre taux de réponse.") },
      { target: "applications", text: msg("Chaque candidature a un statut. Changez-le quand vous recevez une réponse, et ajoutez vos notes.") },
      { target: "display", text: msg("Choisissez l'affichage en liste, ou en tableau pour déplacer vos candidatures d'une étape à l'autre.") },
      { target: "company-applications", text: msg("Les candidatures envoyées aux entreprises de DowsonBost sont ici.") },
    ],
  ],
  [
    /^\/alertes$/,
    [
      { target: "watch", text: msg("Activez cette alerte pour recevoir un e-mail dès qu'une nouvelle offre atteint votre score.") },
      { target: "auto-search", text: msg("La recherche automatique relance votre analyse au jour et à l'heure que vous choisissez.") },
      { target: "reminders", text: msg("Nous pouvons aussi vous rappeler les candidatures restées sans réponse.") },
      { target: "save", text: msg("N'oubliez pas d'enregistrer vos choix, en bas de la page.") },
    ],
  ],
  [/^\/entreprises\/[^/]+$/, COMPANY_PAGE],
  [/^\/emplois$/, ALL_OFFERS],
  [
    /^\/alternance$/,
    [
      { target: "title", text: msg("Cette page réunit les offres en alternance en France. C'est gratuit pour les candidats.") },
      { target: "school", text: msg("Cette carte vous relie à votre école. Quand vous avez signé votre contrat, dites-le ici.") },
      { target: "filters", text: msg("Cherchez par métier, et par ville ou région. La liste se met à jour toute seule.") },
      { target: "offers", text: msg("Les offres déposées sur DowsonBost arrivent en premier. Les autres s'ouvrent sur le site de l'entreprise, où vous postulez directement.") },
    ],
  ],
  [/^\/messages$/, MESSAGES],
  [/^\/support$/, SUPPORT],
  [
    /^\/profil$/,
    [
      { target: "progress", text: msg("Importez votre CV : il remplit votre profil à votre place. Vérifiez ensuite chaque rubrique.") },
      { target: "search", text: msg("Indiquez le métier, le contrat et le télétravail que vous souhaitez.") },
      { target: "area", text: msg("Choisissez les pays, les régions ou les villes où vous voulez travailler.") },
      { target: "save", text: msg("Enregistrez vos changements avec ce bouton.") },
      VISIBILITY,
      DATA,
    ],
  ],
];

const COMPANY: Guides = [
  [
    /^\/$/,
    [
      { target: "hero", text: msg("Voici votre espace entreprise. Cliquez sur Déposer une offre pour commencer.") },
      { target: "stats", text: msg("Ces chiffres résument vos offres en ligne, les candidatures reçues et les messages à lire.") },
      { target: "offers", text: msg("Vos offres sont listées ici. Ouvrez-en une pour lire ses candidatures.") },
    ],
  ],
  [
    /^\/statistiques$/,
    [
      { target: "stats", text: msg("Ces chiffres réunissent toutes vos offres : les vues, les candidatures et les recrutements.") },
      { target: "best-offers", text: msg("Vos offres sont classées ici, de la plus efficace à la moins efficace. Vous pouvez changer le classement.") },
    ],
  ],
  [/^\/entreprises\/[^/]+$/, COMPANY_PAGE.slice(0, 1)],
  [/^\/offres\/(nouvelle|[^/]+\/modifier)$/, OFFER_FORM],
  [
    /^\/offres\/[^/]+$/,
    [
      { target: "actions", text: msg("D'ici, vous modifiez votre offre, vous la publiez ou vous la fermez.") },
      { target: "applications", text: msg("Les candidatures reçues sont ici. Ouvrez un dossier pour lire le CV, puis changez son statut.") },
      { target: "candidates", text: msg("Ces candidats correspondent à votre offre. Vous pouvez leur écrire ou les inviter à postuler.") },
    ],
  ],
  [
    /^\/candidats$/,
    [
      { target: "search", text: msg("Cherchez par métier, par lieu et par disponibilité.") },
      { target: "criteria", text: msg("Ouvrez les filtres pour préciser les compétences, l'expérience ou les langues.") },
      { target: "results", text: msg("Voici les candidats trouvés. Écrivez-leur, ou invitez-les à postuler.") },
      { text: msg("Seuls les candidats qui ont accepté d'être visibles apparaissent ici.") },
    ],
  ],
  [/^\/messages$/, MESSAGES],
  [/^\/support$/, SUPPORT],
  [
    /^\/profil$/,
    [
      { target: "logo", text: msg("Ajoutez votre logo : il s'affiche sur toutes vos offres.") },
      { target: "public-page", text: msg("Choisissez ici la bannière et les photos de votre page publique.") },
      { target: "details", text: msg("Tenez ces informations à jour. Changer le nom, le pays ou l'immatriculation demande une nouvelle validation.") },
      { target: "two-factor", text: msg("Protégez les CV que vous recevez avec un code sur votre téléphone, à chaque connexion.") },
      DATA,
    ],
  ],
];

export type Side = "visitor" | "candidate" | "company";
const SIDES: Record<Side, Guides> = { visitor: VISITOR, candidate: CANDIDATE, company: COMPANY };

/** Sentences about a page; none when it has no guide. */
export function guideFor(side: Side, pathname: string): Step[] {
  const path = pathname.replace(/(.)\/$/, "$1");
  return [...SIDES[side], ...PUBLIC].find(([pattern]) => pattern.test(path))?.[1] ?? [];
}

export const ALL_STEPS: Step[] = [PUBLIC, VISITOR, CANDIDATE, COMPANY].flat().flatMap(([, steps]) => steps);
