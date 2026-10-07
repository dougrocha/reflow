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
| `azblue/provider-guide-05-admin.pdf` | AZ Blue 2025 provider operating guide, section 05, https://edge.sitecorecloud.io/bluecross-b59c6e25/media/project/bcbs-az/azblue/data/media/files/providers/provider-operating-guide/sections/05-administrative-requirements-2025-az-blue-provider-guide.pdf | Untagged, no title. Encrypted with an owner password only (RC4-128): opens without a password, but editing and form filling are blocked |
| `azblue/practitioner-data-form.pdf` | AZ Blue practitioner data form CYE 2023, https://edge.sitecorecloud.io/bluecross-b59c6e25/media/project/bcbs-az/azblue/data/media/files/standard-health/azahp-practitioner-data-form-cye-2023.pdf | Fillable form with 479 fields. Tagged, but has no title while set to show the title in the window |
| `azblue/ma-provider-directory-pima.pdf` | AZ Blue 2026 Medicare Advantage provider/pharmacy directory, Pima County, https://edge.sitecorecloud.io/bluecross-6f8ea2ea/media/project/bcbs-az/azblue/data/media/files/medicare/resources/medicare-advantage-plan-documents/2026/pima-county/provider-directory/ma-provider-directory-classic-pima-508-en.pdf | 684 pages of directory listings; tagged, title, language set |
| `azblue/ma-provider-directory-maricopa-pinal.pdf` | AZ Blue 2025 Medicare Advantage HMO provider/pharmacy directory, Maricopa & Pinal counties, https://edge.sitecorecloud.io/bluecross-6f8ea2ea/media/project/bcbs-az/azblue/data/media/files/medicare/resources/medicare-advantage-plan-documents/2025/maricopa-pinal-counties/provider-directory/2025-ma-provider-directory-hmo-maricopa-pinal-508-en.pdf | 2,616 pages: the largest real-world scale test. Tagged, title, language set; 2 blank pages |
| `azblue/ma-provider-directory-bluejourney-sp.pdf` | AZ Blue BlueJourney (PPO) provider/pharmacy directory, Maricopa & Pima, https://edge.sitecorecloud.io/bluecross-6f8ea2ea/media/project/bcbs-az/azblue/data/media/files/medicare/resources/medicare-advantage-plan-documents/2025/pima-county/provider-directory/2025-ma-provider-directory-bluejourney-maricopa-pima-508-sp.pdf | 2,640 pages. Despite `-sp` and `2025` in the URL, the title says 2024 and the listings and `/Lang` (`EN-US`) are English, so it isn't a Spanish sample. Has 5 "intentionally blank" pages carrying only a page number |
