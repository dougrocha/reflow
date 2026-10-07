# Sample PDFs

Real-world PDFs for manually trying out `reflow`.

| File | Source | Why it's here |
|---|---|---|
| `fw9.pdf` | IRS Form W-9, https://www.irs.gov/pub/irs-pdf/fw9.pdf | Tagged government form |
| `arxiv.pdf` | "Attention Is All You Need", https://arxiv.org/pdf/1706.03762 | Untagged LaTeX paper: no title or language |
| `scan.pdf` | `fw9.pdf` rendered at 150 DPI grayscale, saved as images with Pillow | Image-only "scanned" document; Pillow set `/Title` to the filename |
| `p17.pdf` | IRS Publication 17, https://www.irs.gov/pub/irs-pdf/p17.pdf | Long (142 pages), tagged |
| `budget-app.pdf` | FY2025 Budget Appendix, https://www.govinfo.gov/content/pkg/BUDGET-2025-APP/pdf/BUDGET-2025-APP.pdf | 1,298 pages; has a structure tree but isn't marked as tagged; 21 blank pages |
| `naca-ocr.pdf` | NACA report via NASA NTRS, https://ntrs.nasa.gov/api/citations/19930091979/downloads/19930091979.pdf | Scan with a poor Acrobat "Paper Capture" OCR layer ("mixed" pages: "Tirne", "rnile"). Kept byte-for-byte: 436 bytes of wrapper precede `%PDF-`, and the file is linearized: pikepdf/pdfium read it, pdfplumber sees 0 pages |
| `resnet.pdf` | "Deep Residual Learning for Image Recognition", https://arxiv.org/pdf/1512.03385 | Two-column layout (CVPR): reading order |
