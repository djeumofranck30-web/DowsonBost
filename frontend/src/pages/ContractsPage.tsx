import { useMutation } from "@tanstack/react-query";
import { useState, type FormEvent } from "react";
import { post, postForFile } from "../api/client";
import { useAgreement, type Agreement } from "../api/agreement";
import { useCompanyHome } from "../api/company";
import { useSchoolHome } from "../api/school";
import { useAuth } from "../auth/AuthContext";
import { AgreementForm, AgreementModel } from "../components/SchoolAgreement";
import { Alert, Button, Card, Field, FoldCard, TextArea, TextInput, Select } from "../components/ui";
import { getLanguage, msg, t } from "../i18n";
import { downloadBlob } from "../lib/download";
import { formatDate } from "../lib/format";

type Kind = "internship" | "apprenticeship";

interface Step {
  key: string;
  on: string;
}

interface Internship {
  /** Outside France: no figure of the French law. */
  abroad?: boolean;
  hours: number;
  paid: boolean;
  too_long: boolean;
  hourly: number;
  total: number;
  monthly: number;
  checked_on: string;
  steps: Step[];
}

interface Apprenticeship {
  lines: Array<{ from: string; year: number; share: number; monthly: number }>;
  minimum_wage: number;
  checked_on: string;
  minor: boolean;
  steps: Step[];
}

const STEPS: Record<string, string> = {
  tutor: msg("Choisir l'enseignant référent et le tuteur"),
  agreement: msg("Remplir la convention et la relire avec l'élève"),
  signed: msg("Avoir toutes les signatures : pas de stage sans convention signée"),
  register: msg("L'entreprise inscrit le stagiaire dans son registre du personnel"),
  local_rules: msg("Vérifier les règles du pays : durée, indemnité, déclaration à l'administration du travail"),
  visit: msg("Premier point avec le tuteur et l'élève"),
  training: msg("Inscrire l'apprenti au CFA et préparer la convention de formation"),
  master: msg("Choisir le maître d'apprentissage"),
  cerfa: msg("Remplir et faire signer le cerfa 10103"),
  declaration: msg("L'employeur fait la déclaration préalable à l'embauche (DPAE)"),
  opco: msg("L'employeur envoie le contrat et la convention à son OPCO"),
  medical: msg("Visite d'information et de prévention"),
};

const EMPTY = {
  starts_on: "", ends_on: "", weekly_hours: "35", born_on: "", first_year: "1",
  school: "", school_address: "", teacher: "", teacher_contact: "",
  company: "", company_number: "", company_address: "", company_person: "", company_size: "", company_agreement: "", tutor: "", tutor_contact: "",
  student: "", student_contact: "", student_diploma: "", guardian: "",
  training: "", training_hours: "", missions: "", skills: "", special_hours: "", follow_up: "", pay: "", pay_hour: "", benefits: "", insurance: "", leave: "",
};
type Values = typeof EMPTY;

const euros = (value: number) => value.toLocaleString(getLanguage() === "en" ? "en-GB" : getLanguage(), { style: "currency", currency: "EUR" });
const problem = (error: unknown) => (error instanceof Error ? error.message : "");

function StepList({ steps }: { steps: Step[] }) {
  return (
    <div>
      <h3>{t("Quoi faire, et avant quelle date")}</h3>
      <ol className="contract-steps">
        {steps.map((step) => (
          <li key={step.key}>
            <strong>{formatDate(step.on, false)}</strong> {t(STEPS[step.key] ?? step.key)}
          </li>
        ))}
      </ol>
    </div>
  );
}

function InternshipFigures({ data }: { data: Internship }) {
  if (data.abroad) {
    return (
      <div className="stack">
        <p>
          <strong>{t("Environ {hours} heures de présence.", { hours: data.hours })}</strong>{" "}
          {t("L'indemnité dépend des règles de votre pays et de ce que vous convenez avec l'élève.")}
        </p>
        <StepList steps={data.steps} />
      </div>
    );
  }
  return (
    <div className="stack">
      {data.too_long ? <Alert>{t("Trop long : un stage ne peut pas dépasser 924 heures par an dans la même entreprise.")}</Alert> : null}
      <p>
        <strong>{t("Environ {hours} heures de présence.", { hours: data.hours })}</strong>{" "}
        {data.paid
          ? t("Plus de deux mois : l'entreprise doit au moins {hourly} par heure, soit environ {total} en tout, ou {monthly} par mois si elle lisse.", {
              hourly: euros(data.hourly),
              total: euros(data.total),
              monthly: euros(data.monthly),
            })
          : t("Deux mois ou moins : l'entreprise n'est pas obligée de verser une gratification.")}
      </p>
      <StepList steps={data.steps} />
      <Checked on={data.checked_on} url="https://entreprendre.service-public.gouv.fr/vosdroits/F20559" />
    </div>
  );
}

function ApprenticeshipFigures({ data }: { data: Apprenticeship }) {
  return (
    <div className="stack">
      <div className="table-scroll">
        <table className="lines">
          <thead>
            <tr>
              <th scope="col">{t("À partir du")}</th>
              <th scope="col">{t("Année")}</th>
              <th scope="col">{t("Part du SMIC")}</th>
              <th scope="col">{t("Salaire brut minimum")}</th>
            </tr>
          </thead>
          <tbody>
            {data.lines.map((line) => (
              <tr key={line.from}>
                <td>{formatDate(line.from, false)}</td>
                <td>{line.year}</td>
                <td>{line.share} %</td>
                <td>
                  <strong>{t("{amount} par mois", { amount: euros(line.monthly) })}</strong>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <p className="muted small">{t("Pour 35 heures par semaine, avec un SMIC de {amount}. La convention collective de l'entreprise peut prévoir plus.", { amount: euros(data.minimum_wage) })}</p>
      {data.minor ? <Alert kind="info">{t("L'apprenti est mineur : son représentant légal signe aussi, et la visite médicale a lieu avant l'embauche.")}</Alert> : null}
      <StepList steps={data.steps} />
      <Checked on={data.checked_on} url="https://www.service-public.gouv.fr/particuliers/vosdroits/F2918" />
    </div>
  );
}

function Checked({ on, url }: { on: string; url: string }) {
  return (
    <p className="muted small">
      {t("Montants vérifiés le {date}.", { date: formatDate(on, false) })}{" "}
      <a href={url} target="_blank" rel="noopener noreferrer">
        service-public.gouv.fr ↗
      </a>
    </p>
  );
}

function ContractForm({ kind, start, abroad, agreement }: { kind: Kind; start: Partial<Values>; abroad: boolean; agreement?: Agreement | null }) {
  const [value, setValue] = useState<Values>({ ...EMPTY, ...start });
  const body = { ...value, kind, weekly_hours: Number(value.weekly_hours) || 35, first_year: Number(value.first_year) };
  const { starts_on, ends_on, born_on, weekly_hours, first_year } = body;
  const estimate = useMutation({
    mutationFn: () =>
      kind === "internship"
        ? post<Internship | Apprenticeship>("/contracts/internship", { starts_on, ends_on, weekly_hours })
        : post<Internship | Apprenticeship>("/contracts/apprenticeship", { starts_on, ends_on, weekly_hours, born_on, first_year }),
  });
  const print = useMutation({ mutationFn: () => postForFile("/contracts/pdf", body), onSuccess: ({ blob, filename }) => downloadBlob(filename, blob) });
  const field = (key: keyof Values, label: string, hint?: string, long = false) => (
    <Field label={label} hint={hint}>
      {long ? (
        <TextArea rows={3} maxLength={3000} value={value[key]} onChange={(e) => setValue({ ...value, [key]: e.target.value })} />
      ) : (
        <TextInput maxLength={400} value={value[key]} onChange={(e) => setValue({ ...value, [key]: e.target.value })} />
      )}
    </Field>
  );
  const date = (key: "starts_on" | "ends_on" | "born_on", label: string) => (
    <Field label={label}>
      <TextInput type="date" required value={value[key]} onChange={(e) => setValue({ ...value, [key]: e.target.value })} />
    </Field>
  );
  const internship = kind === "internship";
  return (
    <form
      className="stack"
      onSubmit={(event: FormEvent) => {
        event.preventDefault();
        estimate.mutate();
      }}
    >
      <Card title={t("1. Les dates")}>
        <div className="stack">
          <div className="grid-2">
            {date("starts_on", t("Début"))}
            {date("ends_on", t("Fin"))}
            <Field label={t("Heures par semaine")}>
              <TextInput type="number" min={1} max={abroad ? 60 : 48} step={0.5} required value={value.weekly_hours} onChange={(e) => setValue({ ...value, weekly_hours: e.target.value })} />
            </Field>
            {internship ? null : date("born_on", t("Date de naissance de l'apprenti"))}
            {internship ? null : (
              <Field label={t("Entre en formation en")}>
                <Select value={value.first_year} onChange={(e) => setValue({ ...value, first_year: e.target.value })}>
                  <option value="1">{t("1re année")}</option>
                  <option value="2">{t("2e année")}</option>
                  <option value="3">{t("3e année")}</option>
                </Select>
              </Field>
            )}
          </div>
          <Alert>{problem(estimate.error)}</Alert>
          <div>
            <Button type="submit" busy={estimate.isPending}>
              {abroad ? t("Voir les étapes et leurs dates") : internship ? t("Calculer la gratification et les étapes") : t("Calculer le salaire et les étapes")}
            </Button>
          </div>
          {estimate.data ? "lines" in estimate.data ? <ApprenticeshipFigures data={estimate.data} /> : <InternshipFigures data={estimate.data} /> : null}
        </div>
      </Card>
      {agreement?.checked ? (
        <AgreementForm
          agreement={agreement}
          known={{ starts_on, ends_on, weekly_hours: value.weekly_hours, school: value.school, school_address: value.school_address }}
        />
      ) : (
        <FoldCard title={internship ? t("2. Préparer la convention") : t("2. Préparer le contrat")} summary={t("Tout est facultatif : ce qui manque se complète à la main")}>
          <div className="stack">
            <h3>{t("L'école")}</h3>
            <div className="grid-2">
              {field("school", abroad ? t("Nom de l'école") : t("Nom de l'école ou du CFA"))}
              {field("school_address", t("Adresse"))}
              {internship ? field("teacher", t("Enseignant référent")) : null}
              {internship ? field("teacher_contact", t("Son e-mail ou son téléphone")) : null}
            </div>
            <h3>{t("L'entreprise")}</h3>
            <div className="grid-2">
              {field("company", t("Nom de l'entreprise"))}
              {field("company_number", abroad ? t("Numéro d'immatriculation") : t("Numéro SIRET"))}
              {field("company_address", t("Adresse"))}
              {field("company_person", t("Représentée par"))}
              {internship ? null : field("company_size", t("Nombre de salariés"))}
              {internship ? null : field("company_agreement", t("Convention collective (IDCC)"))}
              {field("tutor", internship ? t("Tuteur de stage") : t("Maître d'apprentissage"))}
              {field("tutor_contact", t("Son e-mail ou son téléphone"))}
            </div>
            <h3>{internship ? t("Le stagiaire") : t("L'apprenti")}</h3>
            <div className="grid-2">
              {field("student", t("Prénom et nom"))}
              {field("student_contact", t("Adresse et contact"))}
              {internship ? (
                <Field label={t("Date de naissance")}>
                  <TextInput type="date" value={value.born_on} onChange={(e) => setValue({ ...value, born_on: e.target.value })} />
                </Field>
              ) : (
                field("student_diploma", t("Dernier diplôme"))
              )}
              {internship ? null : field("guardian", t("Représentant légal, s'il est mineur"))}
            </div>
            <h3>{t("La formation")}</h3>
            <div className="grid-2">
              {field("training", t("Diplôme ou titre préparé"))}
              {field("training_hours", t("Volume horaire de la formation"))}
            </div>
            {internship ? (
              <>
                {field("missions", t("Missions confiées"), undefined, true)}
                {field("skills", t("Compétences à acquérir"), undefined, true)}
                {field("follow_up", t("Suivi prévu par l'enseignant et le tuteur"), t("ex. un appel par mois et une visite"), true)}
                <div className="grid-2">
                  {abroad ? (
                    field("pay", t("Indemnité de stage"), t("Le montant, la monnaie et la période : par mois ou en tout"))
                  ) : (
                    <Field label={t("Gratification par heure, en euros")} hint={t("Vide : le minimum prévu par la loi")}>
                      <TextInput inputMode="decimal" pattern="[0-9]{1,3}([.,][0-9]{1,2})?" value={value.pay_hour} onChange={(e) => setValue({ ...value, pay_hour: e.target.value })} />
                    </Field>
                  )}
                  {field("special_hours", t("Présence la nuit, le dimanche ou un jour férié"))}
                  {field("insurance", t("Assurance responsabilité civile"))}
                  {field("leave", t("Congés et absences autorisés"))}
                </div>
              </>
            ) : null}
            {field("benefits", t("Avantages : repas, transport, logement"))}
            <p className="muted small">
              {abroad
                ? t("Un projet de convention à relire et à signer, sans règle propre à un pays. Votre école ou l'administration du travail peut avoir son modèle : il passe avant.")
                : internship
                ? t("Un projet de convention avec les mentions obligatoires, à relire et à signer. Votre école peut avoir son propre modèle : il passe avant.")
                : t("Une fiche avec tout ce que demande le cerfa 10103, à recopier dessus. Elle ne remplace pas le contrat officiel.")}{" "}
              {t("DowsonBost ne garde rien de ce que vous tapez ici.")}
            </p>
            <Alert>{problem(print.error)}</Alert>
            <div>
              <Button type="button" busy={print.isPending} disabled={!starts_on || !ends_on || (!internship && !born_on)} onClick={() => print.mutate()}>
                {t("Télécharger le PDF")}
              </Button>
            </div>
          </div>
        </FoldCard>
      )}
    </form>
  );
}

/** Known already: the school or the company that opens the page. */
function useOrganisation(): { country: string; start: Partial<Values> } | null {
  const school = useAuth().user?.account_type === "school";
  const schoolHome = useSchoolHome(school).data;
  const companyHome = useCompanyHome(!school).data;
  if (school) {
    if (!schoolHome) return null;
    const { name, postal_code, city, country } = schoolHome.school;
    return { country: country || "France", start: { school: name, school_address: [postal_code, city].filter(Boolean).join(" ") } };
  }
  if (!companyHome) return null;
  const { name, registration_number, city, country } = companyHome.company;
  return { country: country || "France", start: { company: name, company_number: registration_number, company_address: city } };
}

/** Internship agreement and apprenticeship contract, by the French rules. Elsewhere, a plain internship agreement. */
export function ContractsPage() {
  const [chosen, setKind] = useState<Kind>("apprenticeship");
  const organisation = useOrganisation();
  const abroad = Boolean(organisation && organisation.country !== "France");
  const kind = abroad ? "internship" : chosen;
  const own = useAuth().user?.account_type === "school" && kind === "internship";
  const agreement = useAgreement(own).data?.agreement;
  return (
    <div className="page">
      <h1>{t("Contrats et stages")}</h1>
      {abroad ? (
        <p className="muted">{t("Les étapes d'un stage avec leurs dates, et une convention prête à relire. Le contrat d'apprentissage français n'est pas proposé : il ne vaut pas dans votre pays.")}</p>
      ) : (
        <p className="muted">{t("Le salaire minimum, les étapes avec leurs dates, et un document prêt à relire. Selon les règles françaises.")}</p>
      )}
      {abroad ? null : <div className="switch" role="group" aria-label={t("Type de contrat")}>
        <button type="button" aria-pressed={kind === "apprenticeship"} onClick={() => setKind("apprenticeship")}>
          {t("Contrat d'apprentissage")}
        </button>
        <button type="button" aria-pressed={kind === "internship"} onClick={() => setKind("internship")}>
          {t("Convention de stage")}
        </button>
      </div>}
      {own && agreement !== undefined ? <AgreementModel agreement={agreement} /> : null}
      {organisation ? <ContractForm key={kind} kind={kind} start={organisation.start} abroad={abroad} agreement={own ? agreement : null} /> : null}
    </div>
  );
}
