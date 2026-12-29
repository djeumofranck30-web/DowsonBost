import { msg } from "../i18n";

/** Same keys as FIELDS in services/school_agreements.py. */
export const GROUPS: Array<{ title: string; fields: Record<string, string> }> = [
  {
    title: msg("Le stagiaire"),
    fields: {
      student_name: msg("Prénom et nom du stagiaire"),
      student_first_name: msg("Prénom du stagiaire"),
      student_last_name: msg("Nom du stagiaire"),
      born_on: msg("Date de naissance du stagiaire"),
      student_address: msg("Adresse du stagiaire"),
      student_phone: msg("Téléphone du stagiaire"),
      student_email: msg("E-mail du stagiaire"),
      student_number: msg("Numéro d'étudiant ou INE"),
      guardian: msg("Représentant légal, s'il est mineur"),
      training: msg("Formation, classe ou diplôme"),
      training_hours: msg("Volume horaire de la formation"),
    },
  },
  {
    title: msg("L'école"),
    fields: {
      school: msg("Nom de l'école"),
      school_address: msg("Adresse de l'école"),
      school_phone: msg("Téléphone de l'école"),
      school_email: msg("E-mail de l'école"),
      school_person: msg("Signataire pour l'école"),
      school_person_role: msg("Fonction du signataire de l'école"),
      teacher: msg("Enseignant référent"),
      teacher_role: msg("Fonction de l'enseignant référent"),
      teacher_phone: msg("Téléphone de l'enseignant référent"),
      teacher_email: msg("E-mail de l'enseignant référent"),
    },
  },
  {
    title: msg("L'entreprise"),
    fields: {
      company: msg("Nom de l'entreprise"),
      company_address: msg("Adresse de l'entreprise"),
      company_number: msg("SIRET ou immatriculation"),
      company_phone: msg("Téléphone de l'entreprise"),
      company_email: msg("E-mail de l'entreprise"),
      company_person: msg("Signataire pour l'entreprise"),
      company_person_role: msg("Fonction du signataire de l'entreprise"),
      workplace: msg("Service ou lieu du stage"),
      tutor: msg("Tuteur de stage"),
      tutor_role: msg("Fonction du tuteur"),
      tutor_phone: msg("Téléphone du tuteur"),
      tutor_email: msg("E-mail du tuteur"),
    },
  },
  {
    title: msg("Le stage"),
    fields: {
      subject: msg("Sujet du stage"),
      starts_on: msg("Début du stage"),
      ends_on: msg("Fin du stage"),
      duration: msg("Durée du stage"),
      hours_total: msg("Nombre total d'heures"),
      weekly_hours: msg("Heures par semaine"),
      missions: msg("Missions confiées"),
      skills: msg("Compétences à acquérir"),
      follow_up: msg("Suivi prévu par l'enseignant et le tuteur"),
      special_hours: msg("Présence la nuit, le dimanche ou un jour férié"),
      pay: msg("Montant de la gratification"),
      benefits: msg("Avantages : repas, transport, logement"),
      leave: msg("Congés et absences autorisés"),
      insurance: msg("Assurance responsabilité civile"),
      signed_place: msg("Fait à (ville)"),
      signed_on: msg("Date de la signature"),
    },
  },
];
export const FIELD_NAMES: Record<string, string> = Object.assign({}, ...GROUPS.map((group) => group.fields));
export const DATES = ["born_on", "starts_on", "ends_on", "signed_on"];
export const LONG = ["missions", "skills", "follow_up", "benefits", "leave"];
/** Asked under the name the school gives. */
export const ASK = "ask";
