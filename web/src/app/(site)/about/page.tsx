import { PageHeader } from "@/components/app/page-header";
import { Kbd } from "@/components/ui/kbd";
import { VIEWER_SHORTCUTS, shortcutKeys } from "@/reflow/react/shortcuts";
import { ReflowLinks } from "@/reflow/react";

export const metadata = { title: "About" };

const SHORTCUTS: { keys: string[]; action: string; where: string }[] = [
  // The transcript viewer's own list, also shown by its Keyboard shortcuts button.
  ...VIEWER_SHORTCUTS.map((s) => ({ keys: shortcutKeys(s), action: s.action, where: "Transcript" })),
  { keys: ["j"], action: "Next issue", where: "Inspector" },
  { keys: ["k"], action: "Previous issue", where: "Inspector" },
  { keys: ["]"], action: "Next page", where: "Inspector" },
  { keys: ["["], action: "Previous page", where: "Inspector" },
  { keys: ["+"], action: "Zoom the page in", where: "Inspector" },
  { keys: ["−"], action: "Zoom the page out", where: "Inspector" },
  { keys: ["Ctrl", "wheel"], action: "Zoom at the pointer", where: "Inspector" },
  { keys: ["Enter"], action: "Go to the page typed in the page field", where: "Transcript, Inspector" },
  { keys: ["Esc"], action: "Close a dialog, menu or panel", where: "Everywhere" },
];

// Production estimate. MEASURED comes from `bun run docs:build` of every sample (6,446 pages): 48 CPU-minutes,
// 1.31 GB written to the data root. Prices are October 2026 list prices: AWS c7i.4xlarge in us-east-1
// ($0.714/h on demand, about $0.26/h spot) and Cloudflare R2 ($0.015/GB-month, no egress fee).
const PAGES = 150_000;
const MEASURED = { pages: 6_446, cpuSecondsPerPage: 0.45, kbPerPage: 200 };

type EstimateRow = { item: string; detail: string; cost: string };

const PROCESSING: EstimateRow[] = [
  { item: "Born-digital pages", detail: "About 19 CPU-hours; around 2 hours on one 16-vCPU cloud machine (AWS c7i.4xlarge)", cost: "≈ $1.50 on demand, ≈ $0.55 spot" },
  { item: "OCR, if 20% are scans", detail: "30,000 pages at 3 to 6 CPU-seconds each: 25 to 50 CPU-hours", cost: "≈ $1 to $2.50" },
  { item: "OCR, if all are scans", detail: "150,000 pages at 3 to 6 CPU-seconds each: 125 to 250 CPU-hours", cost: "≈ $6 to $12" },
  { item: "Writing to storage", detail: "About 470,000 files, written once; inside R2’s free million writes a month", cost: "$0" },
];

const MONTHLY: EstimateRow[] = [
  { item: "Object storage", detail: "About 30 GB of transcripts, page images and review data, plus 2.5 GB of source PDFs, on Cloudflare R2", cost: "≈ $0.50" },
  { item: "Serving files", detail: "R2 charges nothing for bandwidth; the first 10 million reads a month are free, then $0.36 a million", cost: "$0 to a few dollars" },
  { item: "Website", detail: "This Next.js site on a small server or a managed host; it reads the cached files and converts nothing", cost: "≈ $5 to $20" },
  { item: "Converter service", detail: "Idle between batches; started only when new or changed PDFs arrive", cost: "≈ $0 when idle" },
];

function EstimateTable({ caption, rows }: { caption: string; rows: EstimateRow[] }) {
  return (
    <div className="overflow-hidden rounded-xl ring-1 ring-foreground/10">
      <table className="w-full text-left type-small">
        <caption className="px-4 py-3 text-left type-label">{caption}</caption>
        <thead className="bg-muted/50">
          <tr>
            <th scope="col" className="h-11 px-4 type-label">Item</th>
            <th scope="col" className="h-11 px-4 type-label">What it covers</th>
            <th scope="col" className="h-11 px-4 type-label">Cost</th>
          </tr>
        </thead>
        <tbody>
          {rows.map((r) => (
            <tr key={r.item} className="border-t">
              <th scope="row" className="px-4 py-3 font-semibold">{r.item}</th>
              <td className="px-4 py-3 text-muted-foreground">{r.detail}</td>
              <td className="px-4 py-3 whitespace-nowrap">{r.cost}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

export default function AboutPage() {
  return (
    <>
      <PageHeader
        title="About reflow"
        lead="reflow turns PDF documents (government forms, directories, budgets, research papers) into accessible HTML transcripts that work with screen readers, zoom and small screens."
      />
      <div className="flex max-w-3xl flex-col gap-12">
        <section aria-labelledby="what" className="flex flex-col gap-4">
          <h2 id="what">What reflow does</h2>
          <p>reflow reads the layout of every page: its reading order, headings, lists, tables and figures. It writes a transcript of each page in plain, structured HTML, and keeps an image of the original page beside it.</p>
          <p>Where reflow cannot finish a part on its own, for example a figure without alt text, a table without headers or structure it is unsure of, it lists the part for review. Each document&rsquo;s page lists its review items; the inspector shows them on the page.</p>
        </section>

        <section aria-labelledby="using" className="flex flex-col gap-4">
          <h2 id="using">Using this site</h2>
          <dl className="grid gap-4 sm:grid-cols-[10rem_1fr] sm:gap-x-6">
            <dt className="font-semibold">Documents</dt>
            <dd className="text-muted-foreground">The library. Select a title to read its transcript, or open a document&rsquo;s overview.</dd>
            <dt className="font-semibold">Review</dt>
            <dd className="text-muted-foreground">Every document with items to check, and how many.</dd>
            <dt className="font-semibold">Transcript</dt>
            <dd className="text-muted-foreground">The whole document as accessible text, with a switch to the original page images.</dd>
            <dt className="font-semibold">Inspector</dt>
            <dd className="text-muted-foreground">One page at a time: the page with the boxes reflow found, the transcript, and why each part was read as it was.</dd>
          </dl>
        </section>

        <section aria-labelledby="embed-demo" className="flex flex-col gap-4">
          <h2 id="embed-demo">Open PDF links in place</h2>
          <p>These PDF links open accessible transcripts in a dialog, so you can read a document without leaving this page.</p>
          <ReflowLinks documents={{ "/pdfs/fw9.pdf": "/docs/fw9/", "/pdfs/resnet.pdf": "/docs/resnet/" }}>
            <ul className="list-disc space-y-2 pl-6">
              <li><a href="/pdfs/fw9.pdf" className="underline underline-offset-4">Form W-9 (PDF)</a></li>
              <li><a href="/pdfs/resnet.pdf" className="underline underline-offset-4">Deep Residual Learning for Image Recognition (PDF)</a></li>
            </ul>
          </ReflowLinks>
        </section>

        <section id="production" aria-labelledby="prod" className="flex flex-col gap-4">
          <h2 id="prod">Running reflow in production</h2>
          <p>
            An estimate for converting {PAGES.toLocaleString("en-US")} PDF pages once and caching the result. The converter runs as its own
            batch service, separate from this website: it reads each PDF, writes the transcript, page images and review data to object
            storage, and never runs again for that PDF unless the PDF or the converter changes. The website only reads the cached files.
          </p>
          <p className="text-muted-foreground">
            Measured in October 2026 by converting this site&rsquo;s {MEASURED.pages.toLocaleString("en-US")} sample pages (19 documents) on a
            16-thread desktop CPU: {MEASURED.cpuSecondsPerPage} CPU-seconds and about {MEASURED.kbPerPage} KB of output per page. Cloud prices
            are list prices from the same month, before tax.
          </p>
          <EstimateTable caption="Processing: one-time conversion" rows={PROCESSING} />
          <EstimateTable caption="Storage and serving: monthly" rows={MONTHLY} />
          <p>
            <strong>In total:</strong> under $15 of computing to convert all {PAGES.toLocaleString("en-US")} pages, even if every one is a
            scan, then about $5 to $25 a month to store and serve them. Most of that is the website, not the documents.
          </p>
          <h3>What changes the numbers</h3>
          <ul className="list-disc space-y-2 pl-6">
            <li>Scanned pages need OCR (OCRmyPDF with Tesseract), which costs roughly 3 to 6 CPU-seconds a page, ten times a born-digital page. OCR was not installed for the measurement above, so its figures are an estimate.</li>
            <li>The optional machine-learning layout engine (Docling) and drafted alt text run on a GPU. Both are off by default and not included.</li>
            <li>A converter upgrade means converting everything again, at the one-time cost above. Keying the cache on the PDF&rsquo;s hash and the converter version keeps unchanged documents from being redone between upgrades.</li>
            <li>Large documents need about 2 GB of memory per worker, so plan one worker per vCPU on machines with 2 GB per vCPU.</li>
            <li>The work a person does on the review queue is not included, and for most documents it costs more than the computers.</li>
          </ul>
        </section>

        <section id="accessibility" aria-labelledby="a11y" className="flex flex-col gap-4">
          <h2 id="a11y">Accessibility statement</h2>
          <p>This site aims to meet the Web Content Accessibility Guidelines (WCAG) 2.2 at level AA. It follows your system&rsquo;s light or dark setting, works with a keyboard alone, keeps text resizable and reduces motion when you ask your system to.</p>
          <h3>Known limitations</h3>
          <ul className="list-disc space-y-2 pl-6">
            <li>Original page images are pictures of the page. Use the transcript to read them.</li>
            <li>Transcripts are generated automatically. Parts reflow is unsure of are listed for review and may read imperfectly until someone checks them.</li>
            <li>Some older conversions do not link transcript blocks to boxes in the inspector.</li>
          </ul>
        </section>

        <section id="keyboard" aria-labelledby="keys" className="flex flex-col gap-4">
          <h2 id="keys">Keyboard shortcuts</h2>
          <p className="text-muted-foreground">
            The transcript&rsquo;s shortcuts are Alt and Shift with a letter (Option and Shift on a Mac), so they never replace typing; only the ones that move you out of a field work while you type. The inspector&rsquo;s single-key shortcuts do nothing while you type in a field.
          </p>
          <div className="overflow-hidden rounded-xl ring-1 ring-foreground/10">
            <table className="w-full text-left type-small">
              <caption className="sr-only">Keyboard shortcuts</caption>
              <thead className="bg-muted/50">
                <tr>
                  <th scope="col" className="h-11 px-4 type-label">Keys</th>
                  <th scope="col" className="h-11 px-4 type-label">Action</th>
                  <th scope="col" className="h-11 px-4 type-label">Where</th>
                </tr>
              </thead>
              <tbody>
                {SHORTCUTS.map((s) => (
                  <tr key={`${s.where}:${s.action}`} className="border-t">
                    <td className="px-4 py-3"><span className="flex flex-wrap items-center gap-1">{s.keys.map((k, i) => <span key={k} className="inline-flex items-center gap-1">{i > 0 && s.keys.length === 3 ? <span aria-hidden="true">+</span> : null}<Kbd>{k}</Kbd></span>)}</span></td>
                    <td className="px-4 py-3">{s.action}</td>
                    <td className="px-4 py-3 text-muted-foreground">{s.where}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </section>
      </div>
    </>
  );
}
