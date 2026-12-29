import { useFormOptions } from "../components/SearchFields";
import { getLanguage, t } from "../i18n";

const language = () => (getLanguage() === "en" ? "en-GB" : getLanguage());

export type PayPeriod = "month" | "year";

/** "250 000 F CFA" */
export const money = (value: number, currency: string) =>
  value.toLocaleString(language(), { style: "currency", currency, maximumFractionDigits: 0 });

/** "franc CFA (BCEAO)" */
export const currencyName = (currency: string) => new Intl.DisplayNames([language()], { type: "currency" }).of(currency) ?? currency;

/** "F CFA", "€" */
export const currencySymbol = (currency: string) =>
  new Intl.NumberFormat(language(), { style: "currency", currency }).formatToParts(0).find((part) => part.type === "currency")?.value ?? currency;

export const byPeriod = (amount: string, period: PayPeriod) => (period === "month" ? t("{amount} par mois", { amount }) : t("{amount} par an", { amount }));

/** The currency of a country, and how its pays are said: by month or by year. */
export function usePay(country: string) {
  const pay = useFormOptions().data?.pay;
  const local = pay?.of_countries[country] ?? "EUR";
  const periodOf = (currency: string): PayPeriod => pay?.currencies[currency]?.period ?? "year";
  return {
    local,
    periodOf,
    period: periodOf(local),
    /** What the forms offer: people are also paid in euros or in dollars abroad. */
    choices: [...new Set([local, "EUR", "USD"])],
    /** Figures kept in euros per year, told as in the country. About: three digits are enough. */
    fromEuros: (euros: number) => {
      if (local === "EUR") return money(euros, "EUR");
      const amount = (euros * (pay?.currencies[local]?.rate ?? 1)) / (periodOf(local) === "month" ? 12 : 1);
      return money(Number(amount.toPrecision(3)), local);
    },
  };
}
