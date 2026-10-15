// How a page is named on screen. ?page=N and every "Page N" in the app use the PDF page index
// (1-based). When the document prints a different number on the page, that is shown too.
export function pageText(page: number, printed?: string | null): string {
  return printed && printed !== String(page) ? `${page} (printed ${printed})` : String(page);
}

// A page number typed by a reader or taken from a URL. Only a whole number of 1 or more counts:
// "1.5", "1e2", "0", "-3" and "" are null. A repeated query parameter means its first value.
export function parsePage(value: string | string[] | number | null | undefined): number | null {
  const raw = Array.isArray(value) ? value[0] : value;
  const n = typeof raw === "number" ? raw : typeof raw === "string" && /^\s*\d+\s*$/.test(raw) ? Number(raw) : NaN;
  return Number.isInteger(n) && n >= 1 ? n : null;
}
