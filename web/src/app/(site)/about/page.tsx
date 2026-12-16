import Link from "next/link";
import { PageHeader } from "@/components/app/page-header";
import { Kbd } from "@/components/ui/kbd";
import { VIEWER_SHORTCUTS, shortcutKeys } from "@/reflow/react/shortcuts";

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

export default function AboutPage() {
  return (
    <>
      <PageHeader
        title="About reflow"
        lead="reflow turns PDF documents into transcripts: accessible HTML that works with screen readers, zoom and small screens."
      />
      <div className="flex max-w-3xl flex-col gap-12">
        <section aria-labelledby="what" className="flex flex-col gap-4">
          <h2 id="what">What reflow does</h2>
          <p>reflow reads the layout of every page: its reading order, headings, lists, tables and figures. It writes the transcript in plain, structured HTML, and keeps an image of the original page beside it.</p>
          <p>Where reflow cannot finish a part on its own, such as a figure without alt text or a table without headers, it flags an issue for a person to check in the inspector.</p>
          <p>reflow writes HTML rather than a tagged PDF: semantic HTML made from a model of the document is simpler and more reliable than rewriting the tags inside a PDF, and it works better with screen readers, zoom, small screens and search.</p>
          <p>A transcript is an alternate version of the PDF. It does not make the PDF itself accessible, and using reflow does not make a document comply with the ADA. The ADA Title II rule for state and local governments <a href="https://www.ecfr.gov/current/title-28/section-35.202" className="underline underline-offset-4">accepts an alternate version</a> only where technical or legal limits make it impossible to make the original accessible, so a transcript beside a PDF that could be fixed may not be enough. Which rules apply to you, and what meets them, is a legal question: ask your counsel before you claim compliance.</p>
          <p className="text-muted-foreground">
            A site can also open its PDF links as transcripts in a dialog, so readers stay on the page: <Link href="/demo" className="underline underline-offset-4">see the demo</Link>. For operators: <Link href="/about/cost" className="underline underline-offset-4">what running reflow in production costs</Link>.
          </p>
        </section>

        <section aria-labelledby="using" className="flex flex-col gap-4">
          <h2 id="using">Using this site</h2>
          <dl className="grid gap-3 sm:grid-cols-[8rem_1fr] sm:gap-x-6">
            <dt className="font-semibold">Documents</dt>
            <dd className="text-muted-foreground">The library. Select a title to read its transcript; More actions has the rest.</dd>
            <dt className="font-semibold">Transcript</dt>
            <dd className="text-muted-foreground">The whole document as accessible text, with a switch to the original pages. Short lines printed in capitals are shown in sentence case; copying, the download and a screen reader keep the capitals.</dd>
            <dt className="font-semibold">Review</dt>
            <dd className="text-muted-foreground">Every document with issues to check, the most errors first.</dd>
            <dt className="font-semibold">Inspector</dt>
            <dd className="text-muted-foreground">Where you review: one page at a time, with the boxes reflow found and why each part was read as it was.</dd>
          </dl>
        </section>

        <section id="accessibility" aria-labelledby="a11y" className="flex flex-col gap-4">
          <h2 id="a11y">Accessibility statement</h2>
          <p>This site aims to meet the Web Content Accessibility Guidelines (WCAG) 2.2 at level AA. It follows your system&rsquo;s light or dark setting, works with a keyboard alone, keeps text resizable and reduces motion when you ask your system to.</p>
          <h3>Known limitations</h3>
          <ul className="list-disc space-y-2 pl-6">
            <li>Original page images are pictures of the page. Use the transcript to read them.</li>
            <li>Transcripts are generated automatically. Parts reflow is unsure of are flagged as issues and may read imperfectly until someone checks them.</li>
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
