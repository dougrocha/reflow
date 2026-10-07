import { readFile } from "node:fs/promises";
import { join } from "node:path";
import Link from "next/link";
import { ReflowLinks } from "@/reflow/react";
import { SAMPLE_DOCS, docBase, pdfHref } from "@/docs";
import styles from "./page.module.css";

// Which samples have been converted (public/docs/<slug>/manifest.json exists). The
// output only changes when `bun run docs:build` runs, so the read is cached and the page
// is prerendered; restart `next dev` after rebuilding documents.
async function pageCount(slug: string): Promise<number | null> {
  "use cache";
  try {
    const m = JSON.parse(await readFile(join(process.cwd(), "public/docs", slug, "manifest.json"), "utf8"));
    return Number(m.page_count ?? m.pageCount ?? m.pages?.length) || null;
  } catch {
    return null;
  }
}

export default async function Home() {
  const docs = await Promise.all(SAMPLE_DOCS.map(async (d) => ({ ...d, pages: await pageCount(d.slug) })));
  const converted = Object.fromEntries(docs.filter((d) => d.pages).map((d) => [pdfHref(d), docBase(d)]));

  return (
    <main className={styles.main}>
      <h1>Public documents</h1>
      <p className={styles.lede}>
        A plain page of PDF links, the way a city or agency site lists its documents. Links to
        PDFs that reflow has converted open an accessible transcript; without JavaScript they
        still download the PDF.
      </p>
      <ReflowLinks documents={converted}>
        <ul className={styles.list}>
          {docs.map((d) => (
            <li key={d.slug}>
              <a href={pdfHref(d)}>{d.title}</a>{" "}
              <span className={styles.meta}>
                (PDF{d.pages ? `, ${d.pages} pages` : ""}) · {d.description}
                {d.pages ? (
                  <> · <Link href={`/view/${d.slug}`}>full-page viewer</Link></>
                ) : (
                  <> · <em>not converted yet: run <code>bun run docs:build {d.slug}</code></em></>
                )}
              </span>
            </li>
          ))}
        </ul>
      </ReflowLinks>
    </main>
  );
}
