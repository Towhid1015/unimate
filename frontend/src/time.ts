// Deadlines are "YYYY-MM-DDTHH:MM" in Dhaka time. The server sends its own `now` in the same format, so the
// browser's time zone and clock never matter here: both strings are read as if they were UTC.
const ms = (s: string) => new Date(s + ":00Z").getTime();

export const hoursLeft = (due: string, now: string) => (ms(due) - ms(now)) / 3_600_000;
export const dueWithin = (due: string, now: string, hours: number) => {
  const h = hoursLeft(due, now);
  return h >= 0 && h <= hours;
};

export function relative(due: string, now: string): string {
  const h = hoursLeft(due, now);
  if (h < 0) return "past";
  if (h < 1) return "in less than an hour";
  if (h < 24) return `in ${Math.round(h)} hour${Math.round(h) === 1 ? "" : "s"}`;
  const d = Math.round(h / 24);
  return d === 1 ? "tomorrow" : `in ${d} days`;
}

export const pretty = (due: string) =>
  new Date(due + ":00Z").toLocaleString("en-GB", {
    timeZone: "UTC", weekday: "short", day: "numeric", month: "short", hour: "2-digit", minute: "2-digit",
  });
