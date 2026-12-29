import { afterEach, expect, it, vi } from "vitest";
import { localCountry } from "./country";

afterEach(() => vi.restoreAllMocks());

const at = (timeZone: string) =>
  vi.spyOn(Intl.DateTimeFormat.prototype, "resolvedOptions").mockReturnValue({ timeZone } as Intl.ResolvedDateTimeFormatOptions);

it("proposes the country of the device, and France elsewhere", () => {
  at("Africa/Dakar");
  expect(localCountry()).toBe("Senegal");
  at("Europe/Paris");
  expect(localCountry()).toBe("France");
});
