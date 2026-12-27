import { expect, it } from "vitest";
import type { Interview, MyApplication } from "../api/company";
import { googleCalendarLink, interviewEvent, interviewFile } from "./calendar";

const application = (changes: Partial<Interview> = {}): MyApplication => ({
  id: 5, offer_id: 3, status: "interview", created_at: "", title: "Vendeur; caisse", company: "Acme, Lyon",
  interview: {
    status: "accepted", slots: [], starts_at: "2035-01-08T09:00:00+00:00", duration: 45, mode: "onsite",
    place: "1 rue de Paris, 75001 Paris", note: "Demandez Rita\nBEGIN:VEVENT", answer: "", ...changes,
  },
});

it("only has an event once a date is confirmed", () => {
  expect(interviewEvent(application({ status: "proposed", starts_at: null }))).toBeNull();
  expect(interviewEvent(application({ status: "cancelled" }))).toBeNull();
});

it("writes a file that calendars can read", () => {
  const file = interviewFile(interviewEvent(application({ note: `Demandez Rita\nBEGIN:VEVENT ${"é".repeat(90)}` }))!, new Date("2034-12-01T08:00:00Z"));
  const lines = file.split("\r\n");
  expect(lines.every((line) => new TextEncoder().encode(line).length <= 75)).toBe(true);
  const whole = file.replace(/\r\n /g, "").split("\r\n");
  expect(whole).toContain("DTSTART:20350108T090000Z");
  expect(whole).toContain("DTEND:20350108T094500Z");
  expect(whole).toContain("SUMMARY:Entretien : Vendeur\\; caisse\\, Acme\\, Lyon");
  expect(whole).toContain("LOCATION:1 rue de Paris\\, 75001 Paris");
  expect(whole.filter((line) => line.startsWith("BEGIN:VEVENT"))).toHaveLength(1);
  expect(whole.join("\n")).toContain("é".repeat(90));
  expect(whole).toContain("UID:interview-5@dowsonbost");
});

it("opens Google's page with the same event", () => {
  const link = new URL(googleCalendarLink(interviewEvent(application())!));
  expect(link.host).toBe("calendar.google.com");
  expect(link.searchParams.get("dates")).toBe("20350108T090000Z/20350108T094500Z");
  expect(link.searchParams.get("location")).toBe("1 rue de Paris, 75001 Paris");
});
