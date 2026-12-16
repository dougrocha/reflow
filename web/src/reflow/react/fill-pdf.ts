// Fill the original PDF's AcroForm fields with what the reader typed, in the browser. Loaded
// on demand (import() from DocumentViewer), and pdf-lib is imported only when a fill runs, so
// neither is part of the viewer's first load. Nothing is sent anywhere: the original is
// fetched from the same place the viewer already got it, filled in memory, and handed to the
// browser as a download or a new tab.

import type { PDFFont, PDFTextField } from "pdf-lib";
import { CONTROL_SELECTOR, typedFor, type TypedValues } from "./form-values";

/** One typed control, mapped to its PDF field by the converter's data-pdf-* attributes. */
export type FieldFill = {
  /** "f<page>-<index in the page's /Annots>": the widget the converter made the control from. */
  id: string;
  field: string;
  kind: "text" | "checkbox" | "radio" | "select";
  exportValue?: string;
  text?: string;
  checked?: boolean;
  selected?: string[];
};

type FillReport = {
  bytes: Uint8Array<ArrayBuffer>;
  filled: number;
  /** Fields the PDF did not have, or whose value it would not take. */
  skipped: string[];
  /** Text fields whose value the standard font cannot draw (CJK and the like). The value is
   *  stored in the field and the form is marked for redrawing, but no appearance was made. */
  noAppearance: string[];
  /** The form carried an XFA layer, which was dropped so the AcroForm values are the ones shown. */
  droppedXfa: boolean;
};

/** Thrown with a message fit to show the reader. */
export class FillError extends Error {}

/**
 * Pair each typed control with its PDF field, reading the data-pdf-* attributes from the
 * transcript's HTML (every page, so pages never scrolled to are covered). Only controls the
 * reader touched are returned: every other field keeps whatever the PDF already holds. Radios
 * of a group are all returned, ticked or not: where each radio is a checkbox field of its own
 * (a Yes / No pair), the unticked one must be cleared in the PDF; where they share one radio
 * field, fillPdf takes the ticked one and ignores the rest.
 */
export function collectFills(pageHtml: Iterable<string>, values: TypedValues): FieldFill[] {
  const fills: FieldFill[] = [];
  for (const html of pageHtml) {
    const tpl = document.createElement("template");
    tpl.innerHTML = html;
    for (const el of tpl.content.querySelectorAll(CONTROL_SELECTOR)) {
      const t = typedFor(el, values);
      const field = el.getAttribute("data-pdf-field");
      if (!t || !field) continue;
      const type = (el.getAttribute("type") ?? "text").toLowerCase();
      if (type === "password") continue;
      const kind = el.tagName === "SELECT" ? "select" : type === "checkbox" || type === "radio" ? type : "text";
      fills.push({ id: el.id, field, kind, exportValue: el.getAttribute("data-pdf-value") ?? undefined, ...t });
    }
  }
  return fills;
}

/** True when the standard (WinAnsi) font can draw every character of `text`. */
function drawable(encode: (text: string) => unknown, text: string): boolean {
  try {
    encode(text.replace(/[\r\n\t]/g, " "));
    return true;
  } catch {
    return false;
  }
}

const MIN_TEXT_SIZE = 4; // points: smaller is not readable, so a longer answer is cut off at the box
const TEXT_SIZE = /(\/\S+\s+)(\d*\.?\d+)(\s+Tf)/; // in a default appearance: "/Helv 9 Tf 0 g"

/**
 * Make the text of a field smaller, in half points, until it fits its box. Only a form that sets
 * a size needs this: pdf-lib draws at that size whatever the length, and the box cuts off the rest
 * (a size of 0 means "choose one", and pdf-lib already does).
 */
function shrinkToFit(field: PDFTextField, text: string, font: PDFFont, { layoutMultilineText, PDFName, PDFString }: typeof import("pdf-lib")) {
  if (field.isCombed()) return; // one character to a cell
  for (const widget of field.acroField.getWidgets()) {
    const own = widget.getDefaultAppearance();
    const look = own && TEXT_SIZE.test(own) ? own : field.acroField.getDefaultAppearance();
    const set = Number(TEXT_SIZE.exec(look ?? "")?.[2] ?? 0);
    if (!look || !set) continue;
    const { width, height } = widget.getRectangle();
    const turned = (widget.getAppearanceCharacteristics()?.getRotation() ?? 0) % 180 !== 0;
    const edge = ((widget.getBorderStyle()?.getWidth() ?? 0) + 1) * 2; // as pdf-lib insets the text
    const box = { x: 0, y: 0, width: (turned ? height : width) - edge, height: (turned ? width : height) - edge };
    const fits = (size: number) => field.isMultiline()
      ? layoutMultilineText(text, { alignment: field.getAlignment(), fontSize: size, font, bounds: box }).bounds.height <= box.height
      : font.widthOfTextAtSize(text, size) <= box.width;
    let size = set;
    while (size > MIN_TEXT_SIZE && !fits(size)) size = Math.max(MIN_TEXT_SIZE, size - 0.5);
    if (size !== set) widget.dict.set(PDFName.of("DA"), PDFString.of(look.replace(TEXT_SIZE, (_, name, _set, tf) => `${name}${size}${tf}`)));
  }
}

/** Fill the PDF's bytes. Throws FillError when there is nothing to fill. */
export async function fillPdf(source: ArrayBuffer, fills: FieldFill[]): Promise<FillReport> {
  const pdfLib = await import("pdf-lib");
  const { PDFDocument, PDFName, PDFDict, PDFHexString, PDFBool, StandardFonts, PDFCheckBox, PDFDropdown, PDFOptionList, PDFRadioGroup, PDFTextField } = pdfLib;
  let doc;
  try {
    doc = await PDFDocument.load(source, { updateMetadata: false });
  } catch {
    throw new FillError("This PDF is protected or damaged, so it cannot be filled in the browser. Download the transcript (HTML) instead.");
  }
  // Look for an XFA layer before getForm(), which would hide it. An XFA layer takes precedence
  // in Adobe's reader and would hide the AcroForm values, so it is dropped from the copy.
  const acro = doc.catalog.lookupMaybe(PDFName.of("AcroForm"), PDFDict);
  const xfa = PDFName.of("XFA");
  const droppedXfa = !!acro?.has(xfa);
  if (acro && droppedXfa) acro.delete(xfa);

  const form = doc.getForm();
  if (form.getFields().length === 0) {
    throw new FillError("This PDF no longer has fillable fields (it was flattened, or its form is XFA only), so it cannot be filled. Download the transcript (HTML) to keep what you typed.");
  }
  const font = await doc.embedFont(StandardFonts.Helvetica);
  const needRedraw = () => form.acroForm.dict.set(PDFName.of("NeedAppearances"), PDFBool.True);

  // Checkboxes that share a field (several widgets) are decided together: the export values
  // ticked for it, in order. A radio is read the same way when its PDF field turns out to be a
  // checkbox (the converter makes radios of Yes / No boxes, each a field of its own).
  const ticked = new Map<string, string[]>();
  for (const f of fills) {
    if (f.kind !== "checkbox" && f.kind !== "radio") continue;
    const list = ticked.get(f.field) ?? [];
    if (f.checked && f.exportValue) list.push(f.exportValue);
    if (f.checked && !f.exportValue) list.push("");
    ticked.set(f.field, list);
  }

  const widgetDict = (id: string) => {
    const [, page, index] = /^f(\d+)-(\d+)$/.exec(id) ?? [];
    if (!page || Number(page) < 1 || Number(page) > doc.getPageCount()) return undefined;
    const annots = doc.getPage(Number(page) - 1).node.Annots();
    return annots && Number(index) < annots.size() ? annots.lookupMaybe(Number(index), PDFDict) : undefined;
  };

  const skipped: string[] = [];
  const noAppearance: string[] = [];
  const textFields: string[] = [];
  const done = new Set<string>();
  let filled = 0;
  for (const f of fills) {
    const field = form.getFieldMaybe(f.field);
    try {
      if (!field) throw new Error("missing");
      if ((f.kind === "checkbox" || f.kind === "radio") && field instanceof PDFCheckBox) {
        if (done.has(f.field)) continue;
        done.add(f.field);
        const want = ticked.get(f.field)?.at(-1);
        const widgets = field.acroField.getWidgets();
        const match = want ? widgets.find((w) => w.getOnValue()?.decodeText() === want) : undefined;
        if (want === undefined) field.uncheck();
        else if (!match) {
          field.check(); // no widget has this export value: the field's own on-value
          // A box the PDF gave no ticked look gets one named "Yes" from pdf-lib on save: show it.
          for (const w of widgets) if (!w.getOnValue()) w.setAppearanceState(PDFName.of("Yes"));
        } else {
          // Tick this export value's widget(s), not the first widget's on-value.
          const on = match.getOnValue()!;
          field.acroField.dict.set(PDFName.of("V"), on);
          for (const w of widgets) w.setAppearanceState(w.getOnValue()?.decodeText() === want ? on : PDFName.of("Off"));
        }
      } else if (f.kind === "radio" && field instanceof PDFRadioGroup) {
        if (!f.checked) continue; // the choice is the ticked member; the others need nothing
        // Tick the control's own widget: choices of one field may share an export value (three
        // of "Add / Delete / Change / Waive" all exporting "0"), and select() would take the last.
        const widgets = field.acroField.getWidgets();
        const own = widgetDict(f.id);
        const chosen = widgets.find((w) => w.dict === own);
        const on = chosen?.getOnValue();
        if (on) {
          const unison = !field.isMutuallyExclusive(); // boxes of one value go on and off together
          field.acroField.dict.set(PDFName.of("V"), on);
          for (const w of widgets) w.setAppearanceState(w === chosen || (unison && w.getOnValue() === on) ? on : PDFName.of("Off"));
        } else if (f.exportValue) field.select(f.exportValue);
        else throw new Error("no export value");
      } else if (f.kind === "select" && (field instanceof PDFDropdown || field instanceof PDFOptionList)) {
        field.select(f.selected ?? []);
      } else if (f.kind === "text" && field instanceof PDFTextField) {
        const text = f.text ?? "";
        if (!text) field.setText(undefined);
        else if (drawable((t) => font.encodeText(t), text)) {
          field.setText(text);
          shrinkToFit(field, text, font, pdfLib);
          textFields.push(f.field);
        }
        else {
          // Store the value only (UTF-16), with no appearance; readers redraw it from /V.
          field.acroField.setValue(PDFHexString.fromText(text));
          noAppearance.push(f.field);
          needRedraw();
        }
      } else {
        throw new Error("type mismatch");
      }
      filled++;
    } catch {
      skipped.push(f.field);
    }
  }
  // One bad field must never block the export: if drawing the fields fails, save with the
  // values only and let the reader redraw them.
  let bytes: Uint8Array;
  try {
    bytes = await doc.save();
  } catch {
    needRedraw();
    noAppearance.push(...textFields);
    try {
      bytes = await doc.save({ updateFieldAppearances: false });
    } catch {
      throw new FillError("The filled PDF could not be written. Download the transcript (HTML) to keep what you typed.");
    }
  }
  return { bytes: new Uint8Array(bytes) as Uint8Array<ArrayBuffer>, filled, skipped, noAppearance, droppedXfa };
}
