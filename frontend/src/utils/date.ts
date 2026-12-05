export type CalendarType = "jalali" | "gregorian";

/** Format a date in the user's chosen calendar. Storage stays Gregorian/UTC; only display changes. */
export function formatDate(value: string | Date | null | undefined, calendar: CalendarType, lang: "fa" | "en"): string {
  if (!value) return "";
  const d = typeof value === "string" ? new Date(value) : value;
  if (Number.isNaN(d.getTime())) return "";
  const locale = `${lang === "fa" ? "fa-IR" : "en-US"}-u-ca-${calendar === "jalali" ? "persian" : "gregory"}`;
  return new Intl.DateTimeFormat(locale, { year: "numeric", month: "2-digit", day: "2-digit", timeZone: "UTC" }).format(d);
}

export function formatDateTime(value: string | null | undefined, calendar: CalendarType, lang: "fa" | "en", timeZone = "UTC"): string {
  if (!value) return "";
  const d = new Date(value);
  if (Number.isNaN(d.getTime())) return "";
  const locale = `${lang === "fa" ? "fa-IR" : "en-US"}-u-ca-${calendar === "jalali" ? "persian" : "gregory"}`;
  return new Intl.DateTimeFormat(locale, { dateStyle: "short", timeStyle: "short", timeZone }).format(d);
}
