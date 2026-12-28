import { expect, it } from "vitest";
import { lastDay, longestTrial, notice } from "./trial";

it("ends a period of months the day before the same date", () => {
  expect(lastDay("2027-01-06", 2)).toBe("2027-03-05");
  expect(lastDay("2026-12-31", 2)).toBe("2027-02-28");
  expect(lastDay("2027-02-01", 1)).toBe("2027-02-28");
});

it("follows the length of French law", () => {
  expect(longestTrial("cdi", "employee", "2027-01-06", "")).toBe("2027-03-05");
  expect(longestTrial("cdi", "manager", "2027-01-06", "")).toBe("2027-05-05");
  // Three months are thirteen whole weeks: thirteen days.
  expect(longestTrial("cdd", "employee", "2027-01-04", "2027-04-04")).toBe("2027-01-16");
  expect(longestTrial("cdd", "employee", "2027-01-04", "2027-07-03")).toBe("2027-01-17");
  expect(longestTrial("cdd", "employee", "2027-01-04", "2027-12-31")).toBe("2027-02-03");
  expect(longestTrial("interim", "employee", "2027-01-04", "2027-01-22")).toBe("2027-01-05");
  expect(longestTrial("cdd", "employee", "2027-01-04", "")).toBe("");
  expect(longestTrial("apprenticeship", "employee", "2027-01-04", "2029-01-04")).toBe("");
});

it("gives the warning due by each side", () => {
  expect(notice("2027-01-04", "2027-01-08")).toEqual({ employer: "day", employee: "day" });
  expect(notice("2027-01-04", "2027-01-20")).toEqual({ employer: "two_days", employee: "two_days" });
  expect(notice("2027-01-04", "2027-02-20")).toEqual({ employer: "two_weeks", employee: "two_days" });
  expect(notice("2027-01-04", "2027-04-20").employer).toBe("month");
});
