import { afterAll, beforeAll, beforeEach, describe, expect, mock, setDefaultTimeout, test } from "bun:test";
import { execFileSync } from "node:child_process";
import { mkdir, open, rename, rm, writeFile } from "node:fs/promises";
import { join } from "node:path";
import { removeDir, tempDir } from "./builds/testkit";

// The stamped reads (docs-data.ts) outside Next: cacheTag is a no-op here, so every call reads the
// files. What is checked is the coupling the cache relies on: a read's generation is never newer
// than the files read with it, whenever a publication lands. A publication writes the files first,
// then raises the generation (BuildStore.publish); the reader must read the generation first.
//
// The generation read is held open on a FIFO in place of publications.json. The test waits until
// the reader has opened it, publishes (new files, then the new generation), and only then lets the
// read finish, answering with the generation as it is at that moment: the newest a read in progress
// could see. A reader that read the files before the generation, or alongside it, would pair the
// old files with the new generation, and these tests would fail.

// mkfifo is a process, which can take seconds to start on a busy machine.
setDefaultTimeout(30_000);

const cache = await import("next/cache");
mock.module("next/cache", () => ({ ...cache, cacheTag: () => {} }));

const SAVED_CWD = process.cwd();
const SAVED_ROOT = process.env.REFLOW_DATA_ROOT;
let dir: string;
let data: typeof import("./docs-data");

const docs = () => join(dir, "public", "docs", "fw9");
const own = () => join(dir, "data", "fw9");
const record = () => join(dir, "data", ".builds", "publications.json");
const generationJson = (generation: number) => JSON.stringify({ fw9: { generation, publishedAt: 1, publishing: null } });

/** A manifest.json as reflow writes it (schema/manifest.schema.json), with `n` pages. */
const manifestJson = (n: number, fields: Record<string, unknown> = {}) => JSON.stringify({
  v: `v${n}`, title: `Title ${n}`, lang: "en", dir: "ltr", pageCount: n, pageSize: [612, 792], labelOffset: 0,
  imageWidths: [800], pages: {}, chunks: [{ href: "chunks/0001.html", first: 1, last: n }],
  toc: [], textBase: 1.1, text: Array.from({ length: n }, () => [0, 0, 0]), tocComplete: true, ...fields,
});

/** The files of publication `n`: each one says which publication wrote it. */
async function writeFiles(n: number): Promise<void> {
  await mkdir(join(own(), "layout"), { recursive: true });
  await mkdir(join(own(), "trace"), { recursive: true });
  await mkdir(docs(), { recursive: true });
  await writeFile(join(docs(), "manifest.json"), manifestJson(n));
  await writeFile(join(docs(), "review.json"), JSON.stringify(Array.from({ length: n }, (_, i) => ({ id: `r${i}`, page: 1, severity: "warning" }))));
  await writeFile(join(own(), "audit.json"), JSON.stringify({ filename: "fw9.pdf", passed: false, findings: [{ id: `a${n}` }] }));
  await writeFile(join(own(), "layout", "0001.json"), JSON.stringify({ w: n, h: 1, nodes: [] }));
  await writeFile(join(own(), "trace", "0001.json"), JSON.stringify({ publication: n }));
}

/** Publication `n`, as BuildStore.publish makes it: the files, then the generation. */
async function publish(n: number, generationNow: (n: number) => Promise<void>): Promise<void> {
  await writeFiles(n);
  await generationNow(n);
}

const setGeneration = async (n: number) => {
  await writeFile(`${record()}.tmp`, generationJson(n));
  await rename(`${record()}.tmp`, record());
};

/**
 * Runs `read` with publications.json replaced by a FIFO. Once the reader has opened it, publication
 * `next` is made, then the read is answered with the generation as it is now (`next`).
 */
async function readAcrossPublication<T>(read: () => Promise<T>, next: number): Promise<T> {
  await rm(record(), { force: true });
  execFileSync("mkfifo", [record()]);
  const result = read();
  const opening = open(record(), "w"); // resolves once the reader has the FIFO open
  // A read that settles first never opened it: nothing else would let it finish.
  const writer = await Promise.race([
    opening,
    result.then(() => { throw new Error("the read never opened publications.json"); }),
  ]).catch(async (error) => {
    const release = await open(record(), "r+"); // lets the pending open finish, so nothing stays blocked
    await (await opening).close();
    await release.close();
    throw error;
  });
  let generation = next - 1;
  await publish(next, async (n) => void (generation = n));
  await writer.write(generationJson(generation));
  await writer.close();
  const out = await result;
  await rm(record(), { force: true });
  await setGeneration(next);
  return out;
}

beforeAll(async () => {
  dir = await tempDir();
  process.env.REFLOW_DATA_ROOT = join(dir, "data");
  await mkdir(join(dir, "data", ".builds"), { recursive: true });
  // DOCS_ROOT is public/docs under the working folder, read once when the module loads: a copy of
  // the module of its own, loaded from the temporary folder.
  process.chdir(dir);
  data = await import(`${new URL("./docs-data.ts", import.meta.url).pathname}?stamped`);
  process.chdir(SAVED_CWD);
});

// Each test starts at publication 1.
beforeEach(async () => {
  await writeFiles(1);
  await setGeneration(1);
});

afterAll(async () => {
  process.chdir(SAVED_CWD);
  if (SAVED_ROOT === undefined) delete process.env.REFLOW_DATA_ROOT;
  else process.env.REFLOW_DATA_ROOT = SAVED_ROOT;
  await removeDir(dir);
});

describe("a stamped read", () => {
  test("carries the generation of the publication it read, and 0 before any", async () => {
    const doc = await data.readDocument("fw9");
    expect(doc).toMatchObject({ slug: "fw9", generation: 1, pages: 1, title: "Title 1", images: { version: "v1" } });
    expect(doc.review).toHaveLength(1);
    expect(doc.audit?.findings[0].id).toBe("a1");
    expect(await data.readPage("fw9", 1)).toMatchObject({ slug: "fw9", generation: 1, sidecar: { width: 1 }, trace: { publication: 1 } });
    expect((await data.readDocument("resnet")).generation).toBe(0);
    expect((await data.readDocument("resnet")).pages).toBeNull();
    expect((await data.readDocument("resnet")).title).toBeNull();
    await expect(data.readDocument("../fw9")).rejects.toThrow("unknown document");
  });

  test("readDocument: a publication landing during the read never pairs old files with the new generation", async () => {
    for (let n = 2; n <= 4; n++) {
      const doc = await readAcrossPublication(() => data.readDocument("fw9"), n);
      // Every file is from publication n (the read of the files started after the generation's).
      expect({ pages: doc.pages, title: doc.title, version: doc.images.version, review: doc.review?.length, audit: doc.audit?.findings[0].id })
        .toEqual({ pages: n, title: `Title ${n}`, version: `v${n}`, review: n, audit: `a${n}` });
      expect(doc.generation).toBeLessThanOrEqual(n);
    }
  });

  test("reads that start together share one read of the generation, and each still reads its files after it", async () => {
    // The FIFO answers one reader: a second read of publications.json of its own would get nothing
    // (generation 0) or wait for a writer that never comes.
    const [doc, page] = await readAcrossPublication(() => Promise.all([data.readDocument("fw9"), data.readPage("fw9", 1)]), 5);
    expect(doc).toMatchObject({ generation: 5, pages: 5, title: "Title 5" });
    expect(page).toMatchObject({ generation: 5, sidecar: { width: 5 }, trace: { publication: 5 } });
    // Nothing is kept once the shared read settles: the next read sees a later generation.
    await setGeneration(6);
    expect((await data.readDocument("fw9")).generation).toBe(6);
  });

});
