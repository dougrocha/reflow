// Fill the original PDF's AcroForm fields with what the reader typed, in the browser. Loaded
// on demand (import() from DocumentViewer), and pdf-lib is imported only when a fill runs, so
// neither is part of the viewer's first load. Nothing is sent anywhere: the original is
// fetched from the same place the viewer already got it, filled in memory, and handed to the
// browser as a download or a new tab.

import { CONTROL_SELECTOR, type TypedValues } from "./form-values";

/** One typed control, mapped to its PDF field by the converter's data-pdf-* attributes. */
export type FieldFill = {
  id: string;
  field: string;
  kind: "text" | "checkbox" | "radio" | "select";
  exportValue?: string;
  text?: string;
  checked?: boolean;
  selected?: string[];
};

export type FillReport = {
  bytes: Uint8Array<ArrayBuffer>;
  filled: number;
  /** Fields the PDF did not have, or whose value it would not take. */
  skipped: string[];
  /** The form carried an XFA layer, which was dropped so the AcroForm values are the ones shown. */
  droppedXfa: boolean;
};

/** Thrown with a message fit to show the reader. */
export class FillError extends Error {}

/**
 * Pair each typed control with its PDF field, reading the data-pdf-* attributes from the
 * transcript's HTML (every page, so pages never scrolled to are covered). Only controls the
 * reader touched are returned: every other field keeps whatever the PDF already holds. A radio
 * counts only when ticked, because unticking one is the other choice being ticked.
 */
export function collectFills(pageHtml: Iterable<string>, values: TypedValues): FieldFill[] {
  const fills: FieldFill[] = [];
  for (const html of pageHtml) {
    const tpl = document.createElement("template");
    tpl.innerHTML = html;
    for (const el of tpl.content.querySelectorAll(CONTROL_SELECTOR)) {
      const t = values.get(el.id);
      const field = el.getAttribute("data-pdf-field");
      if (!t || !field) continue;
      const type = (el.getAttribute("type") ?? "text").toLowerCase();
      if (type === "password") continue;
      const kind = el.tagName === "SELECT" ? "select" : type === "checkbox" || type === "radio" ? type : "text";
      if (kind === "radio" && !t.checked) continue;
      fills.push({ id: el.id, field, kind, exportValue: el.getAttribute("data-pdf-value") ?? undefined, ...t });
    }
  }
  return fills;
}

/** Fill the PDF's bytes. Throws FillError when there is nothing to fill. */
export async function fillPdf(source: ArrayBuffer, fills: FieldFill[]): Promise<FillReport> {
  const { PDFDocument, PDFName, PDFCheckBox, PDFDropdown, PDFOptionList, PDFRadioGroup, PDFTextField } = await import("pdf-lib");
  let doc;
  try {
    doc = await PDFDocument.load(source, { updateMetadata: false });
  } catch {
    throw new FillError("This PDF is protected or damaged, so it cannot be filled in the browser. Download the transcript (HTML) instead.");
  }
  const form = doc.getForm();
  if (form.getFields().length === 0) {
    throw new FillError("This PDF no longer has fillable fields (it was flattened, or its form is XFA only), so it cannot be filled. Download the transcript (HTML) to keep what you typed.");
  }
  // An XFA layer takes precedence in Adobe's reader and would hide the AcroForm values.
  const xfa = PDFName.of("XFA");
  const droppedXfa = form.acroForm.dict.has(xfa);
  if (droppedXfa) form.acroForm.dict.delete(xfa);

  // Checkboxes that share a field (several widgets, one name) are decided together.
  const checkboxes = new Map<string, boolean>();
  for (const f of fills) if (f.kind === "checkbox") checkboxes.set(f.field, (checkboxes.get(f.field) ?? false) || !!f.checked);

  const skipped: string[] = [];
  let filled = 0;
  for (const f of fills) {
    const field = form.getFieldMaybe(f.field);
    try {
      if (!field) throw new Error("missing");
      if (f.kind === "checkbox" && field instanceof PDFCheckBox) {
        if (checkboxes.get(f.field)) field.check(); else field.uncheck();
      } else if (f.kind === "radio" && field instanceof PDFRadioGroup) {
        if (!f.exportValue) throw new Error("no export value");
        field.select(f.exportValue);
      } else if (f.kind === "select" && (field instanceof PDFDropdown || field instanceof PDFOptionList)) {
        field.select(f.selected ?? []);
      } else if (f.kind === "text" && field instanceof PDFTextField) {
        if (f.text) field.setText(f.text); else field.setText(undefined);
      } else {
        throw new Error("type mismatch");
      }
      filled++;
    } catch {
      skipped.push(f.field);
    }
  }
  const bytes = new Uint8Array(await doc.save()) as Uint8Array<ArrayBuffer>;
  return { bytes, filled, skipped, droppedXfa };
}
