/** Dates of a trial period. The lengths are those of French law; elsewhere the person writes the date of the contract. */

export type Contract = "cdi" | "cdd" | "interim" | "apprenticeship" | "other";
export type Status = "employee" | "supervisor" | "manager";

/** "2027-01-31", in the time zone of the device. */
export const isoDay = (date: Date) => new Date(date.getTime() - date.getTimezoneOffset() * 60_000).toISOString().slice(0, 10);

const parse = (day: string) => new Date(`${day}T12:00:00`);

export function addDays(day: string, count: number): string {
  const date = parse(day);
  date.setDate(date.getDate() + count);
  return isoDay(date);
}

/** Whole days between two dates. */
export const daysBetween = (from: string, to: string) => Math.round((parse(to).getTime() - parse(from).getTime()) / 86_400_000);

/** Last day of a period of whole months: two months from 6 January end on 5 March. */
export function lastDay(start: string, months: number): string {
  const [year, month, day] = start.split("-").map(Number);
  const length = new Date(year, month - 1 + months + 1, 0).getDate();
  // No 31 February: the period ends with the month.
  return day > length ? isoDay(new Date(year, month - 1 + months, length, 12)) : addDays(isoDay(new Date(year, month - 1 + months, day, 12)), -1);
}

const MONTHS: Record<Status, number> = { employee: 2, supervisor: 3, manager: 4 };

/** Longest trial period of a first contract, or "" when the law gives no simple date. */
export function longestTrial(contract: Contract, status: Status, start: string, contractEnd: string): string {
  if (!start) return "";
  if (contract === "cdi") return lastDay(start, MONTHS[status]);
  if (!contractEnd || contractEnd < start) return "";
  if (contract === "cdd") {
    if (contractEnd > lastDay(start, 6)) return lastDay(start, 1);
    const weeks = Math.floor((daysBetween(start, contractEnd) + 1) / 7);
    return addDays(start, Math.min(14, Math.max(1, weeks)) - 1);
  }
  if (contract === "interim") return addDays(start, (contractEnd <= lastDay(start, 1) ? 2 : contractEnd <= lastDay(start, 2) ? 3 : 5) - 1);
  return "";
}

export type Notice = "day" | "two_days" | "two_weeks" | "month";

/** Warning due before stopping, after so many days in the company. */
export function notice(start: string, today: string): { employer: Notice; employee: Notice } {
  const days = daysBetween(start, today);
  if (days < 8) return { employer: "day", employee: "day" };
  return { employer: today <= lastDay(start, 1) ? "two_days" : today <= lastDay(start, 3) ? "two_weeks" : "month", employee: "two_days" };
}
