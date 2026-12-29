import { msg, t } from "../i18n";
import { Icon } from "./Icon";
import { Field } from "./ui";

/** The company studies the files of people who live in another country. */
export function AbroadTag() {
  return (
    <span className="tag tag-flat open-to-all">
      <Icon name="globe" size={16} />
      {t("Ouvert aux candidats à l'étranger")}
    </span>
  );
}

/** Kept with the application, see WORK_PERMIT_TEXT in services/offer_questions.py. */
export const WORK_PERMIT_TEXT = msg("Avez-vous déjà le droit de travailler dans le pays de l'offre ?");

/** Asked for every offer, by the site. */
export function WorkPermit({ country, value, onChange }: { country: string; value: string; onChange: (answer: string) => void }) {
  return (
    <Field
      group
      label={country ? t("Avez-vous déjà le droit de travailler dans ce pays : {country} ?", { country: t(country) }) : t(WORK_PERMIT_TEXT)}
      hint={t("Par exemple la nationalité, un titre de séjour ou un visa de travail. Votre réponse informe l'entreprise, elle ne bloque pas votre candidature.")}
    >
      <div className="row">
        {(["yes", "no"] as const).map((one) => (
          <label className="radio" key={one}>
            <input type="radio" name="work-permit" required checked={value === one} onChange={() => onChange(one)} />
            <span>{one === "yes" ? t("Oui") : t("Non, pas encore")}</span>
          </label>
        ))}
      </div>
    </Field>
  );
}
