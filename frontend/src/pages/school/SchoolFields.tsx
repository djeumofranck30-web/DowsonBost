import type { SchoolDetails } from "../../api/school";
import { useFormOptions } from "../../components/SearchFields";
import { Field, Select, TextInput } from "../../components/ui";
import { t } from "../../i18n";

export function SchoolFields({ value, onChange }: { value: SchoolDetails; onChange: (value: SchoolDetails) => void }) {
  const set = (change: Partial<SchoolDetails>) => onChange({ ...value, ...change });
  const options = useFormOptions().data;
  const countries = options?.countries ?? [value.country];
  const france = value.country === "France";
  // Many countries have no postal codes.
  const postal = options?.postal_countries?.includes(value.country) ?? france;
  return (
    <>
      <Field label={t("Nom de l'école ou du CFA")}>
        <TextInput required minLength={2} autoComplete="organization" value={value.name} onChange={(e) => set({ name: e.target.value })} />
      </Field>
      <Field label={t("Pays")}>
        <Select value={value.country} onChange={(e) => set({ country: e.target.value })}>
          {countries.map((country) => (
            <option key={country} value={country}>
              {t(country)}
            </option>
          ))}
        </Select>
      </Field>
      <Field
        label={france ? t("Numéro SIRET") : t("Numéro officiel de l'école")}
        hint={france ? t("14 chiffres") : t("Celui de votre pays : registre des écoles, ministère ou registre des entreprises.")}
      >
        <TextInput required value={value.registration_number} onChange={(e) => set({ registration_number: e.target.value })} />
      </Field>
      <div className="grid-2">
        <Field label={postal ? t("Code postal") : t("Code postal (facultatif)")}>
          <TextInput required={postal} autoComplete="postal-code" value={value.postal_code} onChange={(e) => set({ postal_code: e.target.value })} />
        </Field>
        <Field label={t("Ville")}>
          <TextInput required autoComplete="address-level2" value={value.city} onChange={(e) => set({ city: e.target.value })} />
        </Field>
      </div>
      <Field label={t("Votre nom complet")}>
        <TextInput required minLength={2} autoComplete="name" value={value.contact_name} onChange={(e) => set({ contact_name: e.target.value })} />
      </Field>
      <div className="grid-2">
        <Field label={t("Votre fonction (facultatif)")}>
          <TextInput autoComplete="organization-title" value={value.contact_role} onChange={(e) => set({ contact_role: e.target.value })} />
        </Field>
        <Field label={t("Téléphone")}>
          <TextInput type="tel" required autoComplete="tel" value={value.phone} onChange={(e) => set({ phone: e.target.value })} />
        </Field>
      </div>
    </>
  );
}
