import { useCompanyOptions, type CompanyDetails } from "../../api/company";
import { useFormOptions } from "../../components/SearchFields";
import { Field, Select, TextArea, TextInput } from "../../components/ui";
import { t } from "../../i18n";

interface Props {
  value: CompanyDetails;
  onChange: (value: CompanyDetails) => void;
}

export const EMPTY_COMPANY: CompanyDetails = {
  contact_name: "",
  contact_role: "",
  phone: "",
  name: "",
  country: "France",
  registration_number: "",
  vat_number: "",
  sector: "",
  size: "",
  address: "",
  postal_code: "",
  city: "",
  website: "",
  description: "",
};

/** Person who recruits. */
export function ContactFields({ value, onChange }: Props) {
  const set = (change: Partial<CompanyDetails>) => onChange({ ...value, ...change });
  return (
    <>
      <Field label={t("Votre nom complet")}>
        <TextInput required minLength={2} autoComplete="name" value={value.contact_name} onChange={(e) => set({ contact_name: e.target.value })} />
      </Field>
      <div className="grid-2">
        <Field label={t("Votre fonction (facultatif)")}>
          <TextInput
            autoComplete="organization-title"
            placeholder={t("ex. Responsable RH")}
            value={value.contact_role}
            onChange={(e) => set({ contact_role: e.target.value })}
          />
        </Field>
        <Field label={t("Téléphone")}>
          <TextInput type="tel" required autoComplete="tel" value={value.phone} onChange={(e) => set({ phone: e.target.value })} />
        </Field>
      </div>
    </>
  );
}

/** Legal details, address and presentation. */
export function CompanyFields({ value, onChange }: Props) {
  const set = (change: Partial<CompanyDetails>) => onChange({ ...value, ...change });
  const form = useFormOptions().data;
  const options = useCompanyOptions().data;
  const sizes = options?.sizes ?? [];
  const france = value.country === "France";
  // Many countries have no postal codes.
  const postal = form?.postal_countries?.includes(value.country) ?? france;
  // Elsewhere in the European Union, the VAT number replaces the registration number.
  const vatPrefix = france ? undefined : options?.vat_prefixes[value.country];
  const vatFirst = Boolean(vatPrefix);
  return (
    <>
      <Field label={t("Nom de l'entreprise")}>
        <TextInput required minLength={2} autoComplete="organization" value={value.name} onChange={(e) => set({ name: e.target.value })} />
      </Field>
      <div className="grid-2">
        <Field label={t("Pays")}>
          <Select value={value.country} onChange={(e) => set({ country: e.target.value })}>
            {(form?.countries ?? [value.country]).map((country) => (
              <option key={country} value={country}>
                {t(country)}
              </option>
            ))}
          </Select>
        </Field>
        {vatFirst ? (
          <Field
            label={t("Numéro de TVA européen")}
            hint={t("Commence par {prefix}. Laissez vide si l'entreprise n'en a pas.", { prefix: vatPrefix ?? "" })}
          >
            <TextInput
              required={!value.registration_number}
              value={value.vat_number}
              onChange={(e) => set({ vat_number: e.target.value })}
            />
          </Field>
        ) : null}
        <Field
          label={
            france
              ? t("Numéro SIRET")
              : vatFirst && value.vat_number
                ? t("Numéro d'immatriculation (facultatif)")
                : t("Numéro d'immatriculation")
          }
          hint={france ? t("14 chiffres") : t("Registre du commerce de votre pays, par exemple le RCCM")}
        >
          <TextInput
            required={!(vatFirst && value.vat_number)}
            value={value.registration_number}
            onChange={(e) => set({ registration_number: e.target.value })}
          />
        </Field>
        <Field label={t("Secteur")}>
          <Select required value={value.sector} onChange={(e) => set({ sector: e.target.value })}>
            <option value="">{t("Choisir…")}</option>
            {(form?.sectors ?? []).map((sector) => (
              <option key={sector.value} value={sector.value}>
                {sector.label}
              </option>
            ))}
          </Select>
        </Field>
        <Field label={t("Nombre de salariés")}>
          <Select required value={value.size} onChange={(e) => set({ size: e.target.value })}>
            <option value="">{t("Choisir…")}</option>
            {sizes.map((size) => (
              <option key={size} value={size}>
                {size}
              </option>
            ))}
          </Select>
        </Field>
      </div>
      <Field label={t("Adresse du siège")}>
        <TextInput required autoComplete="street-address" value={value.address} onChange={(e) => set({ address: e.target.value })} />
      </Field>
      <div className="grid-2">
        <Field label={postal ? t("Code postal") : t("Code postal (facultatif)")}>
          <TextInput required={postal} autoComplete="postal-code" value={value.postal_code} onChange={(e) => set({ postal_code: e.target.value })} />
        </Field>
        <Field label={t("Ville")}>
          <TextInput required autoComplete="address-level2" value={value.city} onChange={(e) => set({ city: e.target.value })} />
        </Field>
        {vatFirst ? null : (
          <Field label={t("Numéro de TVA (facultatif)")}>
            <TextInput value={value.vat_number} onChange={(e) => set({ vat_number: e.target.value })} />
          </Field>
        )}
        <Field label={t("Site internet (facultatif)")}>
          <TextInput value={value.website} onChange={(e) => set({ website: e.target.value })} />
        </Field>
      </div>
      <Field label={t("Présentation (facultatif)")} hint={t("Affichée avec vos offres et sur votre page publique.")}>
        <TextArea maxLength={3000} value={value.description} onChange={(e) => set({ description: e.target.value })} />
      </Field>
    </>
  );
}
