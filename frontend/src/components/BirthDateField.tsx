import { ADULT_AGE, ageFrom, MIN_AGE } from "../api/minors";
import { t } from "../i18n";
import { Alert, Field, TextInput } from "./ui";

/** Date of birth, with what it changes for a minor said at once. */
export function BirthDateField({ value, onChange }: { value: string; onChange: (value: string) => void }) {
  const age = ageFrom(value);
  return (
    <>
      <Field label={t("Date de naissance")} hint={t("Ni les entreprises ni les écoles ne la voient.")}>
        <TextInput type="date" required autoComplete="bday" min="1900-01-01" max={new Date().toISOString().slice(0, 10)} value={value} onChange={(e) => onChange(e.target.value)} />
      </Field>
      {age !== null && age >= 0 && age < MIN_AGE ? <Alert>{t("DowsonBost est ouvert à partir de 16 ans.")}</Alert> : null}
      {age !== null && age >= MIN_AGE && age < ADULT_AGE ? (
        <Alert kind="info">{t("Vous avez moins de 18 ans : il faudra l'accord d'un parent pour utiliser l'intelligence artificielle. Nous le lui demanderons par e-mail juste après.")}</Alert>
      ) : null}
    </>
  );
}
