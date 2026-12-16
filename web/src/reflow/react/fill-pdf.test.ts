// Run with `bun test`. Builds small AcroForm PDFs with pdf-lib and fills them through fillPdf,
// then reads the result back, so the export paths that can fail (non-Latin text, radio fields,
// XFA) are covered without a browser.

import { describe, expect, test } from "bun:test";
import { PDFArray, PDFBool, PDFDocument, PDFName, PDFString } from "pdf-lib";
import { fillPdf, type FieldFill } from "./fill-pdf";

async function formPdf(build: (form: ReturnType<PDFDocument["getForm"]>, page: ReturnType<PDFDocument["addPage"]>, doc: PDFDocument) => void) {
  const doc = await PDFDocument.create();
  const page = doc.addPage([300, 300]);
  build(doc.getForm(), page, doc);
  // Not updateFieldAppearances: that calls getForm(), which would strip the test's XFA.
  const bytes = await doc.save({ updateFieldAppearances: false });
  return bytes.buffer.slice(bytes.byteOffset, bytes.byteOffset + bytes.byteLength) as ArrayBuffer;
}

const text = (field: string, value: string): FieldFill => ({ id: field, field, kind: "text", text: value });

describe("fillPdf", () => {
  test("a CJK value does not block the export and is stored in the field", async () => {
    const src = await formPdf((form, page) => {
      form.createTextField("name").addToPage(page, { x: 10, y: 10, width: 100, height: 20 });
      form.createTextField("city").addToPage(page, { x: 10, y: 50, width: 100, height: 20 });
    });
    const report = await fillPdf(src, [text("name", "中文"), text("city", "Lisboa")]);
    expect(report.noAppearance).toEqual(["name"]);
    expect(report.filled).toBe(2);
    const out = await PDFDocument.load(report.bytes);
    expect(out.getForm().getTextField("name").getText()).toBe("中文");
    expect(out.getForm().getTextField("city").getText()).toBe("Lisboa");
    const flag = out.getForm().acroForm.dict.get(PDFName.of("NeedAppearances"));
    expect(flag).toBe(PDFBool.True);
  });

  test("radios that are checkbox fields of their own fill each field: the chosen one ticked, the other cleared", async () => {
    const src = await formPdf((form, page) => {
      const yes = form.createCheckBox("Yes");
      yes.addToPage(page, { x: 10, y: 10, width: 12, height: 12 });
      yes.check(); // the PDF has Yes ticked already
      form.createCheckBox("No").addToPage(page, { x: 10, y: 40, width: 12, height: 12 });
    });
    const fills: FieldFill[] = [
      { id: "f1-1", field: "Yes", kind: "radio", exportValue: "On", checked: false },
      { id: "f1-2", field: "No", kind: "radio", exportValue: "On", checked: true },
    ];
    const report = await fillPdf(src, fills);
    expect(report.skipped).toEqual([]);
    expect(report.filled).toBe(2);
    const form = (await PDFDocument.load(report.bytes)).getForm();
    expect(form.getCheckBox("Yes").isChecked()).toBe(false);
    expect(form.getCheckBox("No").isChecked()).toBe(true);
  });

  test("choices that share an export value each tick their own button", async () => {
    // As on a real enrolment form: one field of four choices, whose /Opt is [Add, 0, 0, 0].
    const choices = ["Add", "Delete", "Change", "Waive"];
    const src = await formPdf((form, page, doc) => {
      const group = form.createRadioGroup("Mark One");
      choices.forEach((c, i) => group.addOptionToPage(c, page, { x: 10, y: 20 + 30 * i, width: 12, height: 12 }));
      group.acroField.dict.set(PDFName.of("Opt"), doc.context.obj(["Add", "0", "0", "0"].map((v) => PDFString.of(v))));
    });
    for (const [chosen] of choices.entries()) {
      const fills = choices.map((_, i): FieldFill => ({
        id: `f1-${i}`, field: "Mark One", kind: "radio", exportValue: i ? "0" : "Add", checked: i === chosen,
      }));
      const report = await fillPdf(src, fills);
      expect(report.skipped).toEqual([]);
      const field = (await PDFDocument.load(report.bytes)).getForm().getRadioGroup("Mark One").acroField;
      const widgets = field.getWidgets();
      expect(widgets.map((w) => w.getAppearanceState() !== PDFName.of("Off"))).toEqual(choices.map((_, i) => i === chosen));
      expect(field.getValue()).toBe(widgets[chosen].getOnValue()!);
    }
  });

  test("a radio whose id names no button of its field is picked by its export value", async () => {
    const src = await formPdf((form, page) => {
      form.createTextField("name").addToPage(page, { x: 100, y: 10, width: 100, height: 20 });
      const group = form.createRadioGroup("Plan");
      ["Gold", "Silver"].forEach((c, i) => group.addOptionToPage(c, page, { x: 10, y: 20 + 30 * i, width: 12, height: 12 }));
    });
    for (const id of ["f1-0", "f1-99", "f9-0", "plan-silver"]) {
      const report = await fillPdf(src, [{ id, field: "Plan", kind: "radio", exportValue: "Silver", checked: true }]);
      expect(report.skipped).toEqual([]);
      expect((await PDFDocument.load(report.bytes)).getForm().getRadioGroup("Plan").getSelected()).toBe("Silver");
    }
  });

  test("a checkbox the PDF gives no ticked look still shows its tick", async () => {
    const src = await formPdf((form, page, doc) => {
      const box = form.createCheckBox("Medicare");
      box.addToPage(page, { x: 10, y: 10, width: 12, height: 12 });
      // As on a real claim form: one drawing where the Yes and Off looks belong.
      const look = doc.context.register(doc.context.stream("", { BBox: [0, 0, 12, 12], Subtype: "Form" }));
      box.acroField.getWidgets()[0].dict.set(PDFName.of("AP"), doc.context.obj({ N: look }));
    });
    const report = await fillPdf(src, [{ id: "f1-0", field: "Medicare", kind: "checkbox", exportValue: "BBox", checked: true }]);
    expect(report.skipped).toEqual([]);
    const box = (await PDFDocument.load(report.bytes)).getForm().getCheckBox("Medicare");
    const [widget] = box.acroField.getWidgets();
    expect(widget.getAppearanceState()).toBe(PDFName.of("Yes"));
    expect(widget.getOnValue()).toBe(PDFName.of("Yes"));
  });

  test("an XFA layer is noticed and dropped", async () => {
    const src = await formPdf((form, page, doc) => {
      form.createTextField("a").addToPage(page, { x: 10, y: 10, width: 100, height: 20 });
      form.acroForm.dict.set(PDFName.of("XFA"), PDFArray.withContext(doc.context));
      form.acroForm.dict.set(PDFName.of("Marker"), PDFString.of("x"));
    });
    const report = await fillPdf(src, [text("a", "hi")]);
    expect(report.droppedXfa).toBe(true);
    const out = await PDFDocument.load(report.bytes);
    expect(out.getForm().acroForm.dict.has(PDFName.of("XFA"))).toBe(false);
  });
});
