const MINUTE = 60_000;
const HOUR = 60 * MINUTE;
const DAY = 24 * HOUR;

const dayMonth = new Intl.DateTimeFormat("en-IN", { day: "numeric", month: "short", timeZone: "Asia/Kolkata" });
const dayMonthTime = new Intl.DateTimeFormat("en-IN", {
  day: "numeric", month: "short", hour: "numeric", minute: "2-digit", timeZone: "Asia/Kolkata",
});
const clock = new Intl.DateTimeFormat("en-IN", { hour: "numeric", minute: "2-digit", timeZone: "Asia/Kolkata" });

export function ms(iso: string | null | undefined): number | null {
  if (!iso) return null;
  const t = Date.parse(iso);
  return Number.isNaN(t) ? null : t;
}

/** "just now", "12 min ago", "3 h ago", "yesterday", "4 days ago", then a date. */
export function ago(iso: string | null | undefined, now = Date.now()): string {
  const t = ms(iso);
  if (t === null) return "";
  const diff = Math.max(0, now - t);
  if (diff < MINUTE) return "just now";
  if (diff < HOUR) return `${Math.floor(diff / MINUTE)} min ago`;
  if (diff < DAY) return `${Math.floor(diff / HOUR)} h ago`;
  if (diff < 2 * DAY) return "yesterday";
  if (diff < 7 * DAY) return `${Math.floor(diff / DAY)} days ago`;
  return dayMonth.format(t);
}

export const shortDate = (iso: string) => dayMonth.format(Date.parse(iso));
export const dateTime = (iso: string) => dayMonthTime.format(Date.parse(iso));
export const timeOfDay = (iso: string) => clock.format(Date.parse(iso));

/** Deadlines arrive as YYYY-MM-DD and mean the end of that day in India. */
export function deadlineInfo(ymd: string | null, now = Date.now()): { text: string; urgent: boolean } | null {
  if (!ymd || !/^\d{4}-\d{2}-\d{2}$/.test(ymd)) return null;
  const end = Date.parse(`${ymd}T23:59:59+05:30`);
  const days = Math.floor((end - now) / DAY);
  const date = dayMonth.format(Date.parse(`${ymd}T12:00:00+05:30`));
  if (end < now) return { text: `Deadline passed (${date})`, urgent: true };
  if (days < 1) return { text: "Apply by tonight", urgent: true };
  if (days < 2) return { text: `Apply by tomorrow, ${date}`, urgent: true };
  return { text: `Apply by ${date}`, urgent: days < 4 };
}

export const minutesSince = (iso: string | null | undefined, now = Date.now()) => {
  const t = ms(iso);
  return t === null ? null : (now - t) / MINUTE;
};
