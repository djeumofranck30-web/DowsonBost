import type { SchoolDetails } from "../../api/school";
import { Field, TextInput } from "../../components/ui";
import { t } from "../../i18n";

export function SchoolFields({ value, onChange }: { value: SchoolDetails; onChange: (value: SchoolDetails) => void }) {
  const set = (change: Partial<SchoolDetails>) => onChange({ ...value, ...change });
  return (
    <>
      <Field label={t("Nom de l'école ou du CFA")}>
        <TextInput required minLength={2} autoComplete="organization" value={value.name} onChange={(e) => set({ name: e.target.value })} />
      </Field>
      <Field label={t("Numéro SIRET")} hint={t("14 chiffres")}>
        <TextInput required value={value.registration_number} onChange={(e) => set({ registration_number: e.target.value })} />
      </Field>
      <div className="grid-2">
        <Field label={t("Code postal")}>
          <TextInput required autoComplete="postal-code" value={value.postal_code} onChange={(e) => set({ postal_code: e.target.value })} />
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
