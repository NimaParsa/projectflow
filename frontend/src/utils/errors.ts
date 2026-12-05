import type { AxiosError } from "axios";

import type { ApiErrorBody } from "../api/client";

/** Turns an API error envelope into a readable message including field details. */
export function apiErrorText(e: unknown, fallback: string): string {
  const err = (e as AxiosError<ApiErrorBody>)?.response?.data?.error;
  if (!err) return fallback;
  const details = Object.entries(err.details ?? {})
    .map(([k, v]) => `${k}: ${Array.isArray(v) ? v.join(", ") : String(v)}`)
    .join(" | ");
  return details ? `${err.message} ${details}` : err.message;
}
