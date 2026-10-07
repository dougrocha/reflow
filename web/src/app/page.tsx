import { readFile } from "node:fs/promises";
import { join } from "node:path";
import Link from "next/link";
import { ReflowLinks } from "@/reflow/react";
import { SAMPLE_DOCS, docBase, pdfHref } from "@/docs";
import { DocumentDashboard, type ReviewItem } from "@/components/DocumentDashboard";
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

// The items reflow could not finish on its own (public/docs/<slug>/review.json), or null
// when the document has not been converted. Each item gets its node's box and its page size
// from document.json, so the dashboard can draw it on the page image.
async function reviewItems(slug: string): Promise<ReviewItem[] | null> {
  "use cache";
  const dir = join(process.cwd(), "public/docs", slug);
  try {
    const review: Omit<ReviewItem, "bbox" | "pageSize">[] = JSON.parse(
      await readFile(join(dir, "review.json"), "utf8"),
    );
    const document = JSON.parse(await readFile(join(dir, "document.json"), "utf8"));
    const sizes = new Map<number, number[]>(
      document.pages.map((p: { number: number; width: number; height: number }) => [
        p.number,
        [p.width, p.height],
      ]),
    );
    const boxes = new Map<string, number[]>();
    const walk = (node: { id: string; bbox?: number[]; children?: unknown[] }) => {
      if (node.bbox) boxes.set(node.id, node.bbox);
      for (const child of node.children ?? []) walk(child as typeof node);
    };
    walk(document.root);
    return review.map((item) => ({
      ...item,
      bbox: boxes.get(item.id) ?? null,
      pageSize: item.page ? (sizes.get(item.page) ?? null) : null,
    }));
  } catch {
    return null;
  }
}

export default async function Home() {
  const docs = await Promise.all(
    SAMPLE_DOCS.map(async (d) => {
      const pages = await pageCount(d.slug);
      return { ...d, pages, items: pages ? await reviewItems(d.slug) : null };
    }),
  );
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
                  <> · <Link href={`/view/${d.slug}`}>full-page viewer</Link> · <Link href={`/inspect/${d.slug}`}>layout inspector</Link></>
                ) : (
                  <> · <em>not converted yet: run <code>bun run docs:build {d.slug}</code></em></>
                )}
              </span>
            </li>
          ))}
        </ul>
      </ReflowLinks>

      <section aria-labelledby="dashboard-heading" className={styles.dashboard}>
        <h2 id="dashboard-heading">Dashboard</h2>
        <DocumentDashboard
          docs={docs.map((d) => ({ slug: d.slug, title: d.title, pages: d.pages, items: d.items }))}
        />
      </section>
    </main>
  );
}
