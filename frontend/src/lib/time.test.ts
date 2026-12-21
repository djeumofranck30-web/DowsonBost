import { expect, it } from "vitest";
import { localToUtcHour, utcToLocalHour } from "./time";

it("converts between the local hour and the UTC hour stored by the server", () => {
  expect(utcToLocalHour(7, 1)).toBe(8);
  expect(localToUtcHour(8, 1)).toBe(7);
  expect(localToUtcHour(0, 2)).toBe(22);
  expect(utcToLocalHour(23, 2)).toBe(1);
});
