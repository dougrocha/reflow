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
];

export const pdfHref = (d: SampleDoc) => `/pdfs/${d.slug}.pdf`;
export const docBase = (d: SampleDoc) => `/docs/${d.slug}/`;
