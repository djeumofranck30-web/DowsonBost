import { msg } from "../i18n";

export interface HelpAnswer {
  question: string;
  answer: string;
  to: string;
  link: string;
}

const ACCOUNT: HelpAnswer[] = [
  {
    question: msg("Comment changer mon mot de passe ou protéger mon compte ?"),
    answer: msg("Les deux se trouvent dans votre profil. La double vérification demande en plus un code affiché par votre téléphone."),
    to: "/profil?onglet=compte",
    link: msg("Ouvrir mon profil"),
  },
  {
    question: msg("Comment supprimer mon compte ou recevoir mes données ?"),
    answer: msg("Ouvrez votre profil, puis « Mes données » : vous y téléchargez une copie de tout, et vous pouvez supprimer votre compte vous-même."),
    to: "/profil?onglet=compte",
    link: msg("Ouvrir mon profil"),
  },
];

/** The questions that come back most, by kind of account. */
export const HELP: Record<string, HelpAnswer[]> = {
  candidate: [
    {
      question: msg("Pourquoi mon CV est-il mal lu ?"),
      answer: msg("Un CV scanné est une image, et son texte se lit moins bien. Enregistrez-le en PDF depuis Word ou Google Docs, puis importez-le de nouveau."),
      to: "/analyse",
      link: msg("Importer mon CV"),
    },
    {
      question: msg("Pourquoi ai-je si peu d'offres ?"),
      answer: msg("Élargissez votre zone, ajoutez un type de contrat ou un métier proche, puis relancez l'analyse. Regardez aussi toutes les offres du site."),
      to: "/emplois",
      link: msg("Voir toutes les offres"),
    },
    {
      question: msg("Les entreprises peuvent-elles voir mon profil ?"),
      answer: msg("Seulement si vous l'acceptez dans votre profil. Sans votre accord, vous restez invisible."),
      to: "/profil",
      link: msg("Ouvrir mon profil"),
    },
    {
      question: msg("Comment recevoir moins d'e-mails ?"),
      answer: msg("La page Alertes règle la fréquence et le score à partir duquel nous vous écrivons. Vous pouvez aussi tout couper."),
      to: "/alertes",
      link: msg("Régler mes alertes"),
    },
    {
      question: msg("Où en sont mes candidatures ?"),
      answer: msg("Chaque candidature affiche son état, de l'envoi à la réponse. Vous y retrouvez aussi vos relances et vos entretiens."),
      to: "/candidatures",
      link: msg("Voir mes candidatures"),
    },
    ...ACCOUNT,
  ],
  company: [
    {
      question: msg("Pourquoi mon offre n'est-elle pas visible ?"),
      answer: msg("L'administrateur vérifie chaque entreprise avant que ses offres soient visibles. Regardez aussi si l'offre est encore en brouillon, fermée ou expirée."),
      to: "/",
      link: msg("Voir mes offres"),
    },
    {
      question: msg("Comment inviter un collègue ?"),
      answer: msg("Dans « Mon entreprise », rubrique « Mon équipe ». Votre collègue reçoit un lien personnel, valable 7 jours."),
      to: "/profil?onglet=equipe",
      link: msg("Ouvrir mon entreprise"),
    },
    {
      question: msg("Comment trouver des candidats ?"),
      answer: msg("Cherchez parmi ceux qui ont accepté d'être visibles, puis invitez-les à postuler."),
      to: "/candidats",
      link: msg("Rechercher des candidats"),
    },
    {
      question: msg("Comment proposer un entretien ?"),
      answer: msg("Ouvrez l'offre, puis la candidature, et cliquez sur « Proposer un entretien ». Le candidat choisit une date et reçoit un rappel la veille."),
      to: "/",
      link: msg("Voir mes offres"),
    },
    ...ACCOUNT,
  ],
  school: [
    {
      question: msg("Comment inscrire mes élèves ?"),
      answer: msg("Envoyez votre lien d'invitation, ou importez votre liste d'élèves. Chaque élève décide d'accepter ou non."),
      to: "/eleves",
      link: msg("Ouvrir la page des élèves"),
    },
    {
      question: msg("Comment envoyer une offre à une classe ?"),
      answer: msg("Choisissez l'offre, puis « Envoyer à mes élèves ». Vous pouvez l'envoyer à un seul groupe."),
      to: "/offres",
      link: msg("Voir les offres"),
    },
    {
      question: msg("Pourquoi certains élèves n'ont-ils pas de nom ?"),
      answer: msg("Ils ont choisi de ne pas le montrer. Ils comptent quand même dans votre bilan."),
      to: "/bilan",
      link: msg("Ouvrir le bilan"),
    },
    {
      question: msg("Où préparer une convention de stage ?"),
      answer: msg("La page « Contrats et stages » donne les étapes, et un projet de convention à relire et à signer."),
      to: "/contrats",
      link: msg("Ouvrir les contrats et stages"),
    },
    {
      question: msg("Peut-on garder la convention de notre école ?"),
      answer: msg("Oui. Dans « Contrats et stages », choisissez « Convention de stage » et déposez votre document Word. DowsonBost remplit les cases vides, sans changer le texte."),
      to: "/contrats",
      link: msg("Ouvrir les contrats et stages"),
    },
    ...ACCOUNT,
  ],
};

const plain = (text: string) =>
  text
    .normalize("NFD")
    .replace(/\p{M}/gu, "")
    .toLowerCase();

/** The answers that hold every word typed, in the language of the page. */
export function findAnswers(answers: HelpAnswer[], typed: string, translate: (text: string) => string): HelpAnswer[] {
  const words = plain(typed)
    .split(/[^\p{L}\p{N}]+/u)
    .filter((word) => word.length > 2);
  return answers.filter((one) => {
    const text = plain(`${translate(one.question)} ${translate(one.answer)}`);
    return words.every((word) => text.includes(word));
  });
}
