import { afterEach, beforeEach, expect, test } from "bun:test";
import { existsSync, mkdirSync, readFileSync, writeFileSync } from "node:fs";
import { join } from "node:path";
import { recover, swapIn } from "../../../scripts/lib/swap";
import { removeDir, tempDir } from "./testkit";

// How build-docs.ts puts a new document in place of the published one (scripts/lib/swap.ts).

let root: string;
beforeEach(async () => (root = await tempDir()));
afterEach(() => removeDir(root));

function doc(dir: string, v: string) {
  mkdirSync(join(dir, "pages"), { recursive: true });
  writeFileSync(join(dir, "manifest.json"), JSON.stringify({ v }));
  writeFileSync(join(dir, "pages", "1.png"), v);
}
const version = (dir: string) => JSON.parse(readFileSync(join(dir, "manifest.json"), "utf8")).v;

// A reader in another process reads the manifest in a loop, writes "+" each time it finds a new
// version, and counts the reads that found none.
const READER = `
const [file, stop] = process.argv.slice(1);
const fs = require("node:fs");
let misses = 0, last;
while (!fs.existsSync(stop)) {
  try {
    const { v } = JSON.parse(fs.readFileSync(file, "utf8"));
    if (v !== last) fs.writeSync(1, "+");
    last = v;
  } catch { misses++; }
}
fs.writeSync(1, " " + misses);
`;

/** How many publications the reader must see land before the test stops publishing. */
const SEEN = 50;

async function publishUnderReader(atomic: boolean) {
  const to = join(root, "docs", "fw9");
  doc(to, "v0");
  const stop = join(root, "stop");
  const reader = Bun.spawn(["bun", "-e", READER, join(to, "manifest.json"), stop], { stdout: "pipe" });
  let text = "";
  const drained = (async () => {
    for await (const chunk of reader.stdout) text += new TextDecoder().decode(chunk);
  })();
  try {
    // Publish until the reader has watched enough of it happen, however late the machine lets it run.
    let last = 0;
    while (last < 200 || (text.length < SEEN && reader.exitCode === null)) {
      doc(`${to}.new`, `v${++last}`);
      await swapIn(`${to}.new`, to, { atomic });
    }
    writeFileSync(stop, "");
    await drained;
    const [seen, misses] = text.split(" ");
    return { to, last, seen: seen.length, misses: Number(misses) };
  } finally {
    reader.kill(); // it has exited already, unless the publishing threw
  }
}

test.if(process.platform === "linux")("a publish over a document never leaves a reader without it", async () => {
  const { to, last, seen, misses } = await publishUnderReader(true);
  expect(seen).toBeGreaterThanOrEqual(SEEN);
  expect(misses).toBe(0);
  expect(version(to)).toBe(`v${last}`);
  expect(existsSync(`${to}.new`)).toBe(false);
  expect(existsSync(`${to}.old`)).toBe(false);
}, 120_000);

test("a fallback swap killed between its renames is undone by the next publish's recover", async () => {
  const to = join(root, "docs", "fw9");
  // What the kill leaves: the old document moved aside, the new one still staged.
  doc(`${to}.old`, "v0");
  doc(`${to}.new`, "v1");
  await recover(to);
  expect(version(to)).toBe("v0");
  expect(existsSync(`${to}.old`)).toBe(false);
  // A kill after the new one went in, before the old one was deleted: the old one is removed.
  doc(`${to}.old`, "v0");
  await recover(to);
  expect(version(to)).toBe("v0");
  expect(existsSync(`${to}.old`)).toBe(false);
});
