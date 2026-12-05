import { formatDate } from "./date";

describe("formatDate", () => {
  it("renders Jalali for 2026-03-21 (Nowruz 1405) in Persian digits", () => {
    expect(formatDate("2026-03-21T00:00:00Z", "jalali", "fa")).toBe("۱۴۰۵/۰۱/۰۱");
  });
  it("renders Gregorian when selected", () => {
    expect(formatDate("2026-03-21T00:00:00Z", "gregorian", "en")).toBe("03/21/2026");
  });
  it("returns empty string for null or invalid values", () => {
    expect(formatDate(null, "jalali", "fa")).toBe("");
    expect(formatDate("garbage", "jalali", "fa")).toBe("");
  });
});
