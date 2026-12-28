import { IN_SITE, INTERVIEW_MODES, roomPath, type AgendaItem, type Interview, type MyApplication } from "../api/company";
import { t } from "../i18n";

export interface CalendarEvent {
  /** Stays the same for an application: adding it again replaces the former date. */
  uid: string;
  title: string;
  start: Date;
  end: Date;
  place: string;
  details: string;
}

function confirmed(id: number, interview: Interview | null | undefined, title: string, path: string): CalendarEvent | null {
  if (interview?.status !== "accepted" || !interview.starts_at) return null;
  const start = new Date(interview.starts_at);
  const { mode, note } = interview;
  const place = interview.place === IN_SITE ? `${window.location.origin}${roomPath(id)}` : interview.place;
  return {
    uid: `interview-${id}@dowsonbost`,
    title,
    start,
    end: new Date(start.getTime() + interview.duration * 60_000),
    place,
    details: [[t(INTERVIEW_MODES[mode]), place].filter(Boolean).join(" · "), note, `${window.location.origin}${path}`].filter(Boolean).join("\n\n"),
  };
}

/** The confirmed interview of a candidate, or null while no date is chosen. */
export const interviewEvent = ({ id, interview, title, company }: MyApplication) =>
  confirmed(id, interview, t("Entretien : {title}, {company}", { title, company }), "/candidatures");

/** The same for the recruiter. */
export const agendaEvent = ({ id, interview, title, candidate, offer_id }: AgendaItem) =>
  confirmed(id, interview, t("Entretien : {title}, {company}", { title: candidate, company: title }), `/offres/${offer_id}`);

/** 20270105T090000Z */
const stamp = (date: Date) => date.toISOString().replace(/[-:]|\.\d+/g, "");

const escapeText = (text: string) => text.replace(/[\\;,]/g, "\\$&").replace(/\r\n|\r|\n/g, "\\n");

/** Lines of at most 75 bytes; the next ones start with a space (RFC 5545, 3.1). */
function fold(line: string): string {
  const bytes = new TextEncoder();
  let folded = "";
  let size = 0;
  for (const char of line) {
    const length = bytes.encode(char).length;
    if (size + length > 75) {
      folded += "\r\n ";
      size = 1;
    }
    folded += char;
    size += length;
  }
  return folded;
}

/** iCalendar file, with a reminder one hour before. */
export function interviewFile(event: CalendarEvent, now = new Date()): string {
  return [
    "BEGIN:VCALENDAR",
    "VERSION:2.0",
    "PRODID:-//DowsonBost//FR",
    "METHOD:PUBLISH",
    "BEGIN:VEVENT",
    `UID:${event.uid}`,
    `SEQUENCE:${Math.floor(now.getTime() / 1000)}`,
    `DTSTAMP:${stamp(now)}`,
    `DTSTART:${stamp(event.start)}`,
    `DTEND:${stamp(event.end)}`,
    `SUMMARY:${escapeText(event.title)}`,
    ...(event.place ? [`LOCATION:${escapeText(event.place)}`] : []),
    `DESCRIPTION:${escapeText(event.details)}`,
    "BEGIN:VALARM",
    "ACTION:DISPLAY",
    `DESCRIPTION:${escapeText(event.title)}`,
    "TRIGGER:-PT1H",
    "END:VALARM",
    "END:VEVENT",
    "END:VCALENDAR",
    "",
  ]
    .map(fold)
    .join("\r\n");
}

export function googleCalendarLink(event: CalendarEvent): string {
  return `https://calendar.google.com/calendar/render?${new URLSearchParams({
    action: "TEMPLATE",
    text: event.title,
    dates: `${stamp(event.start)}/${stamp(event.end)}`,
    details: event.details,
    location: event.place,
  })}`;
}
