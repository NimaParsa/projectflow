import { api } from "../api/client";

/** Downloads a protected file through the authenticated API client (a plain link would not carry the JWT). */
export function filenameFromDisposition(header: string | undefined, fallback: string): string {
  if (!header) return fallback;
  const star = /filename\*=UTF-8''([^;]+)/i.exec(header);
  if (star?.[1]) { try { return decodeURIComponent(star[1]); } catch { /* fall through */ } }
  const plain = /filename="?([^";]+)"?/i.exec(header);
  return plain?.[1] ?? fallback;
}

export async function downloadFile(url: string, fallbackName: string, params?: Record<string, unknown>): Promise<void> {
  const res = await api.get<Blob>(url, { responseType: "blob", params });
  const name = filenameFromDisposition(res.headers["content-disposition"] as string | undefined, fallbackName);
  const href = URL.createObjectURL(res.data);
  const a = document.createElement("a");
  a.href = href;
  a.download = name;
  document.body.appendChild(a);
  a.click();
  a.remove();
  URL.revokeObjectURL(href);
}
