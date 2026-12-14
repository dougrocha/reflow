import { PageHeader } from "@/components/app/page-header";

export const metadata = { title: "Running reflow in production" };

// Production estimate. MEASURED comes from `bun run docs:build` of every sample (6,446 pages): 48 CPU-minutes,
// 1.31 GB written to the data root, and gzip sizes of each document's index, first chunk and viewer assets.
// Prices are October 2026 list prices: Cloudflare Containers ($0.00002 per vCPU-second, $0.0000025 per
// GiB-second, on the $5 Workers Paid plan) and R2 ($0.015/GB-month, no egress fee, $0.36 per million reads
// after 10 million); AWS Fargate ($0.04048 per vCPU-hour, $0.004445 per GB-hour), S3 and CloudFront ($0.085/GB
// after 1 TB a month free, $0.01 per 10,000 requests after 10 million). A cloud vCPU is taken as 1.5 times
// slower than the measuring desktop's. AI assist was measured with Qwen3-VL-8B on an RTX 3090 (6.5 s a figure,
// 8 to 56 s a page); GPU rows assume a rented 24 GB GPU at $0.40 to $1 an hour, since Cloudflare has no GPUs.
const PAGES = 150_000;
const MONTHLY_PAGES = 1_000;
const MEASURED = { pages: 6_446, cpuSecondsPerPage: 0.45, kbPerPage: 200 };

type EstimateRow = { item: string; detail: string; cloudflare: string; aws: string };

const ONE_TIME: EstimateRow[] = [
  { item: "Born-digital pages", detail: "About 28 vCPU-hours of conversion, billed only while it runs", cloudflare: "≈ $3", aws: "≈ $1.50" },
  { item: "If every page is a scan", detail: "OCR adds 3 to 6 CPU-seconds a page: 190 to 375 vCPU-hours in all", cloudflare: "≈ $20 to $40", aws: "≈ $10 to $20" },
  { item: "Writing the output", detail: "About 470,000 files, written once", cloudflare: "$0", aws: "≈ $2.50" },
  { item: "AI assist: image descriptions", detail: "Optional. About 30,000 figures at 6.5 s each on a 24 GB GPU (measured): about 55 GPU-hours, or roughly a fifth with a batching server", cloudflare: "rented GPU: ≈ $10 to $55", aws: "≈ $10 to $55" },
  { item: "AI assist: hard and handwritten pages", detail: "Optional. If 10% of pages need it: 15,000 pages at 8 to 56 s each, typically 15 to 18 s (measured): about 75 GPU-hours", cloudflare: "rented GPU: ≈ $15 to $75", aws: "≈ $15 to $75" },
];

const MONTHLY: EstimateRow[] = [
  { item: "Platform", detail: "Cloudflare Containers need the Workers Paid plan; AWS has no base fee", cloudflare: "$5", aws: "$0" },
  { item: `${MONTHLY_PAGES.toLocaleString("en-US")} new or rescanned pages`, detail: "Converted when they arrive; the converter is idle the rest of the month", cloudflare: "under $0.50", aws: "under $0.50" },
  { item: "AI assist on new pages", detail: "Optional. About 200 figures and 100 hard pages a month: about one GPU-hour", cloudflare: "rented GPU: ≈ $1", aws: "≈ $1" },
  { item: "Storage", detail: "About 33 GB of transcripts, page images, review data and source PDFs, growing by about 0.2 GB a month", cloudflare: "≈ $0.50", aws: "≈ $0.75" },
  { item: "Serving to readers", detail: "Egress and requests when people open documents; see the next table", cloudflare: "$0 to ≈ $15", aws: "$0 to ≈ $170" },
];

// A click opens the transcript (35 to 100 KB compressed), loads a few more chunks as the reader scrolls and
// perhaps one page image (80 KB): about 0.25 MB and 5 requests.
const TRAFFIC: EstimateRow[] = [
  { item: "10,000 clicks", detail: "2.5 GB", cloudflare: "$0", aws: "$0" },
  { item: "100,000 clicks", detail: "25 GB", cloudflare: "$0", aws: "$0" },
  { item: "1 million clicks", detail: "250 GB", cloudflare: "$0", aws: "$0" },
  { item: "10 million clicks", detail: "2.5 TB", cloudflare: "≈ $15 in reads, less with caching", aws: "≈ $170: $130 egress, $40 requests" },
];

function EstimateTable({ caption, detail, rows }: { caption: string; detail: string; rows: EstimateRow[] }) {
  return (
    <div className="overflow-x-auto rounded-xl ring-1 ring-foreground/10">
      <table className="w-full text-left type-small">
        <caption className="px-4 py-3 text-left type-label">{caption}</caption>
        <thead className="bg-muted/50">
          <tr>
            <th scope="col" className="h-11 px-4 type-label">Item</th>
            <th scope="col" className="h-11 px-4 type-label">{detail}</th>
            <th scope="col" className="h-11 px-4 type-label">Cloudflare</th>
            <th scope="col" className="h-11 px-4 type-label">AWS</th>
          </tr>
        </thead>
        <tbody>
          {rows.map((r) => (
            <tr key={r.item} className="border-t">
              <th scope="row" className="px-4 py-3 font-semibold">{r.item}</th>
              <td className="px-4 py-3 text-muted-foreground">{r.detail}</td>
              <td className="px-4 py-3">{r.cloudflare}</td>
              <td className="px-4 py-3">{r.aws}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

export default function CostPage() {
  return (
    <>
      <PageHeader
        crumbs={[{ label: "About", href: "/about" }, { label: "Running reflow in production" }]}
        title="Running reflow in production"
        lead="What it costs an operator to convert a large library once, keep it current and serve it to readers."
      />
      <div className="flex max-w-3xl flex-col gap-4">
        <p>
          An estimate for converting {PAGES.toLocaleString("en-US")} PDF pages once, then {MONTHLY_PAGES.toLocaleString("en-US")} new or
          rescanned pages a month, and serving the transcripts to readers who click a PDF link. Each PDF is converted once and the
          result is cached in object storage; the converter runs as its own service and is idle between batches. Hosting the website
          itself is not included.
        </p>
        <p className="text-muted-foreground">
          Measured in October 2026 by converting this site&rsquo;s {MEASURED.pages.toLocaleString("en-US")} sample pages on a 16-thread
          desktop CPU: {MEASURED.cpuSecondsPerPage} CPU-seconds and about {MEASURED.kbPerPage} KB of output a page. Costs use list prices
          from the same month, before tax: Cloudflare Containers and R2, and AWS Fargate, S3 and CloudFront.
        </p>
        <EstimateTable caption={`One-time: converting ${PAGES.toLocaleString("en-US")} pages`} detail="What it covers" rows={ONE_TIME} />
        <EstimateTable caption="Every month" detail="What it covers" rows={MONTHLY} />
        <EstimateTable caption="Serving to readers, by clicks a month" detail="Data sent" rows={TRAFFIC} />
        <p>
          <strong>With AI assist:</strong> describing images and reading handwritten or hard pages with a local vision model
          (Qwen3-VL-8B) adds about $25 to $130 once and about $1 a month. It runs only where the layout rules cannot finish, and
          everything it writes is marked as a draft for review.
        </p>
        <p>
          <strong>In total:</strong> on Cloudflare, about $3 to $45 once, then about $6 a month at almost any traffic, because R2 charges
          nothing for egress. On AWS, about $4 to $25 once, then about $1 a month until readers pull more than 1 TB (about 4 million
          clicks), and roughly $25 for each further million clicks.
        </p>
        <h2 className="mt-6">What changes the numbers</h2>
        <ul className="list-disc space-y-2 pl-6">
          <li>Egress is the only cost that grows with readers. A click on a transcript sends about 0.25 MB; the original PDFs here run from 0.1 MB to 16 MB, so serving the transcript instead of the PDF also cuts egress.</li>
          <li>OCR was not installed for the measurement, so the scan figures use a typical rate for OCRmyPDF with Tesseract.</li>
          <li>An enterprise contract (Cloudflare Enterprise, AWS enterprise support) is a negotiated fee, often thousands of dollars a month, that buys SLAs and support rather than capacity.</li>
          <li>A converter upgrade means converting everything again, at the one-time cost. Keying the cache on the PDF&rsquo;s hash and the converter version keeps unchanged documents from being redone between upgrades.</li>
          <li>AI assist needs a GPU, which Cloudflare does not offer, so that part runs on a rented GPU billed by the second, or on an owned card: the whole 150,000-page batch is about 5 days on one RTX 3090, or about a day with batching.</li>
          <li>The work a person does on the review queue is not included, and it costs more than the computers.</li>
        </ul>
      </div>
    </>
  );
}
