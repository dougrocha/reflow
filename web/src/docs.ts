// Sample documents for the test page. `source` is relative to the repo's samples/.
// scripts/build-docs.ts converts each into public/docs/<slug>/ and copies the PDF to
// public/pdfs/<slug>.pdf.

export type SampleDoc = { slug: string; source: string; title: string; description: string };

export const SAMPLE_DOCS: SampleDoc[] = [
  { slug: "resnet", source: "resnet.pdf", title: "Deep Residual Learning for Image Recognition",
    description: "Two-column research paper with charts, diagrams and tables" },
  { slug: "fw9", source: "fw9.pdf", title: "Form W-9: Request for Taxpayer Identification Number",
    description: "Tagged government form" },
  { slug: "p17", source: "p17.pdf", title: "IRS Publication 17: Your Federal Income Tax",
    description: "142-page, three-column publication with tables" },
  { slug: "naca", source: "naca-ocr.pdf", title: "NACA Technical Report (scanned)",
    description: "Scanned report with an existing OCR text layer" },
  { slug: "pima-directory", source: "azblue/ma-provider-directory-pima.pdf",
    title: "Provider/Pharmacy Directory: Pima County",
    description: "684-page provider directory" },
  { slug: "maricopa-directory", source: "azblue/ma-provider-directory-maricopa-pinal.pdf",
    title: "Provider/Pharmacy Directory: Maricopa & Pinal Counties",
    description: "2,616-page provider directory" },
  { slug: "budget-appendix", source: "budget-app.pdf", title: "Budget of the U.S. Government FY2025: Appendix",
    description: "1,298 pages of budget tables" },
  { slug: "nchs-bar-chart", source: "corpus/nchs-bar-chart.pdf", title: "QuickStats from NCHS: Celebrating 15 Years",
    description: "Two-page CDC report with a vector pie chart and a vector bar chart" },
  { slug: "census-p60-273", source: "corpus/census-p60-273.pdf", title: "Income and Poverty in the United States: 2020",
    description: "92-page Census report with bar, dot and line charts and rotated tables" },
  { slug: "cdc-firstline-slides-es", source: "corpus/cdc-firstline-slides-es.pdf", title: "Project Firstline: Slides (Spanish)",
    description: "14-slide deck exported to PDF with photo title slides and Spanish bullets" },
  { slug: "uscis-i9", source: "corpus/uscis-i9.pdf", title: "Form I-9: Employment Eligibility Verification",
    description: "Fillable form with 130 fields and checkboxes" },
  { slug: "irs-w4-2026", source: "corpus/irs-w4-2026.pdf", title: "2026 Form W-4: Employee's Withholding Certificate",
    description: "XFA-enabled AcroForm with text fields, checkboxes and a worksheet" },
  { slug: "cdc-hepb-arabic", source: "corpus/cdc-hepb-arabic.pdf", title: "Hepatitis B: Are You At Risk? (Arabic and English)",
    description: "Right-to-left Arabic text layer on the front, English on the back" },
  { slug: "scotus-mahmoud-v-taylor", source: "corpus/scotus-mahmoud-v-taylor.pdf", title: "Mahmoud v. Taylor (Supreme Court slip opinion)",
    description: "136-page opinion with footnotes, a syllabus and dissents; owner-password encrypted" },
  { slug: "frcp-2025", source: "corpus/frcp-2025.pdf", title: "Federal Rules of Civil Procedure (December 1, 2025)",
    description: "142-page rules with nested enumerations; not tagged" },
  { slug: "nasa-se-handbook", source: "corpus/nasa-se-handbook.pdf", title: "NASA Systems Engineering Handbook (Rev 2)",
    description: "356-page handbook with callout boxes and rotated tables" },
  { slug: "epa-ghg-inventory-2024", source: "corpus/epa-ghg-inventory-2024.pdf",
    title: "Inventory of U.S. Greenhouse Gas Emissions and Sinks: 1990-2022",
    description: "919-page main text with charts, long tables and footnotes" },
  { slug: "cdc-antibiotics-trifold", source: "corpus/cdc-antibiotics-trifold.pdf", title: "Antibiotics Aren't Always the Answer (tri-fold)",
    description: "Two-sided landscape tri-fold brochure with six panels" },
  { slug: "cdc-antibiotics-korean", source: "corpus/cdc-antibiotics-korean.pdf", title: "Antibiotics Aren't Always the Answer (Korean)",
    description: "Two-page Korean fact sheet with Hangul text and a check-mark table" },
];

export const pdfHref = (d: SampleDoc) => `/pdfs/${d.slug}.pdf`;
export const docBase = (d: SampleDoc) => `/docs/${d.slug}/`;
