import type { OfferContent } from "../api/company";
import { t } from "../i18n";
import { currencyName, currencySymbol, usePay } from "../lib/pay";
import { Field, Select, TextInput } from "./ui";

/** Shown only where euros are not the money of the country. */
export function CurrencyField({ value, country, onChange }: { value: string; country: string; onChange: (currency: string) => void }) {
  const { local, choices } = usePay(country);
  if (local === "EUR" && value === "EUR") return null;
  return (
    <Field label={t("Monnaie du salaire")}>
      <Select value={value} onChange={(e) => onChange(e.target.value)}>
        {[...new Set([value, ...choices])].map((currency) => (
          <option key={currency} value={currency}>
            {currencyName(currency)}
          </option>
        ))}
      </Select>
    </Field>
  );
}

/** Lowest and highest pay of an offer. The server brings another currency to euros, to compare the offers. */
export function OfferPayFields({ value, onChange }: { value: OfferContent; onChange: (change: Partial<OfferContent>) => void }) {
  const { local, periodOf } = usePay(value.country);
  const inEuros = value.salary_min || value.salary_max;
  // Offers written before the other currencies are in euros.
  const currency = value.pay_currency || (inEuros ? "EUR" : local);
  const [low, high] = currency === "EUR" ? [value.salary_min, value.salary_max] : [value.pay_min ?? 0, value.pay_max ?? 0];
  const write = (chosen: string, min: number, max: number) =>
    onChange({
      ...(chosen === "EUR" ? { salary_min: min, salary_max: max, pay_min: 0, pay_max: 0 } : { salary_min: 0, salary_max: 0, pay_min: min, pay_max: max }),
      pay_currency: chosen,
      pay_period: periodOf(chosen),
    });
  const symbol = currencySymbol(currency);
  const byMonth = periodOf(currency) === "month";
  const labels =
    currency === "EUR"
      ? [t("Salaire minimum (€ brut par an)"), t("Salaire maximum (€ brut par an)")]
      : byMonth
        ? [t("Salaire minimum ({currency} brut par mois)", { currency: symbol }), t("Salaire maximum ({currency} brut par mois)", { currency: symbol })]
        : [t("Salaire minimum ({currency} brut par an)", { currency: symbol }), t("Salaire maximum ({currency} brut par an)", { currency: symbol })];
  return (
    <>
      <CurrencyField value={currency} country={value.country} onChange={(chosen) => write(chosen, low, high)} />
      <Field label={labels[0]} hint={t("Facultatif")}>
        <TextInput type="number" min={0} value={low || ""} onChange={(e) => write(currency, Number(e.target.value) || 0, high)} />
      </Field>
      <Field label={labels[1]} hint={t("Facultatif")}>
        <TextInput type="number" min={0} value={high || ""} onChange={(e) => write(currency, low, Number(e.target.value) || 0)} />
      </Field>
    </>
  );
}
