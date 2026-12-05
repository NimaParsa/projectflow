export const IMPORT_FIELDS = ["document_number", "title", "discipline", "document_type", "package", "originator_company", "responsible_company",
  "planned_date", "forecast_date", "actual_date", "document_priority", "document_weight", "revision_code", "status", "lifecycle_status"] as const;
export type ImportField = (typeof IMPORT_FIELDS)[number];
/** Only these are required on import; discipline, document_type and both companies are optional and can be completed later. */
export const REQUIRED_FIELDS: ImportField[] = ["document_number", "title"];

const norm = (s: string) => s.toLowerCase().replace(/[^a-z0-9\u0600-\u06ff]/g, "");
const ALIASES: Record<ImportField, string[]> = {
  document_number: ["documentnumber", "docno", "docnumber", "number", "شمارهمدرک", "شماره"],
  title: ["title", "documenttitle", "description", "name", "عنوان"],
  discipline: ["discipline", "disc", "دیسیپلین"],
  document_type: ["documenttype", "doctype", "type", "نوعمدرک"],
  package: ["package", "pkg", "پکیج"],
  originator_company: ["originator", "originatorcompany", "from", "تهیهکننده"],
  responsible_company: ["responsiblecompany", "responsible", "to", "مسئول"],
  planned_date: ["planneddate", "planned", "plandate", "تاریخبرنامه"],
  forecast_date: ["forecastdate", "forecast"],
  actual_date: ["actualdate", "actual"],
  document_priority: ["priority", "documentpriority", "اولویت"],
  document_weight: ["weight", "documentweight", "وزن"],
  revision_code: ["revision", "rev", "revisioncode", "ویرایش"],
  status: ["status", "currentstatus", "وضعیت"],
  lifecycle_status: ["lifecycle", "lifecyclestatus"],
};

/** Suggests a field -> column mapping by comparing normalised header names with known aliases. */
export function autoMap(headers: string[]): Record<string, string> {
  const out: Record<string, string> = {};
  const used = new Set<string>();
  for (const field of IMPORT_FIELDS) {
    const wanted = new Set([norm(field), ...ALIASES[field]]);
    const hit = headers.find((h) => !used.has(h) && wanted.has(norm(h)));
    if (hit) { out[field] = hit; used.add(hit); }
  }
  return out;
}
