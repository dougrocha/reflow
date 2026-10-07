// How a page is named on screen. ?page=N and every "Page N" in the app use the PDF page index
// (1-based). When the document prints a different number on the page, that is shown too.
export function pageText(page: number, printed?: string | null): string {
  return printed && printed !== String(page) ? `${page} (printed ${printed})` : String(page);
}
