/** Offset of the browser's time zone from UTC, in whole hours (Paris: +1 in winter, +2 in summer). */
export function localOffsetHours(date = new Date()): number {
  return Math.round(-date.getTimezoneOffset() / 60);
}

export function utcToLocalHour(utcHour: number, offset = localOffsetHours()): number {
  return (((utcHour + offset) % 24) + 24) % 24;
}

export function localToUtcHour(localHour: number, offset = localOffsetHours()): number {
  return (((localHour - offset) % 24) + 24) % 24;
}
