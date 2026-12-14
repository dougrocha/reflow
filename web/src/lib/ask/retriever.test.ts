import { afterAll, describe, expect, test } from "bun:test";
import { mkdtempSync, readFileSync, rmSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { parseCorpus } from "./corpus";
import {
  type Embedder,
  cachePaths,
  embeddingRetriever,
  nearest,
  readRetrieverConfig,
  readVectors,
} from "./retriever";

const hand = readFileSync(join(import.meta.dir, "fixtures", "hand-passages.jsonl"), "utf8");
const corpus = parseCorpus("resnet", hand);
const dir = mkdtempSync(join(tmpdir(), "reflow-retriever-"));
afterAll(() => rmSync(dir, { recursive: true, force: true }));
const cfg = (mode: "embed" | "hybrid", model: string) => ({ mode, model, host: "http://unused", cacheDir: dir });

/** A fake embedder over three topics: a passage's vector counts its words about each, and a query
 *  matches a topic by a synonym that BM25 cannot see. */
const TOPICS = [/residual|shortcut|identity|skip/i, /imagenet|classification|top-5|error/i, /layer|depth|deep/i];
const SYNONYMS = [/bypass/i, /benchmark/i, /stack/i];
function fakeEmbedder(calls: { inputs: number }): Embedder {
  return async (inputs) => {
    calls.inputs += inputs.length;
    return inputs.map((text) => {
      const v = Float32Array.from(TOPICS, (re, i) => (text.match(new RegExp(re, "gi"))?.length ?? 0) + (SYNONYMS[i].test(text) ? 5 : 0) + 0.01);
      const n = Math.hypot(...v);
      return v.map((x) => x / n);
    });
  };
}

describe("readRetrieverConfig", () => {
  test("bm25 unless opted in", () => {
    expect(readRetrieverConfig({}).mode).toBe("bm25");
    expect(readRetrieverConfig({ REFLOW_ASK_RETRIEVER: "nonsense" }).mode).toBe("bm25");
    expect(readRetrieverConfig({ REFLOW_ASK_RETRIEVER: " Hybrid " }).mode).toBe("hybrid");
    expect(readRetrieverConfig({ REFLOW_ASK_RETRIEVER: "embed" }).mode).toBe("embed");
  });
});

describe("nearest", () => {
  test("nearest is best first and cut to depth", () => {
    const vectors = { dim: 2, count: 4, data: Float32Array.from([1, 0, 0, 1, 0.6, 0.8, -1, 0]) };
    expect(nearest(vectors, Float32Array.from([0, 1]), 2).map((x) => x.index)).toEqual([1, 2]);
    expect(nearest(vectors, Float32Array.from([1, 0]), 10).map((x) => x.index)).toEqual([0, 2, 1, 3]);
  });
});

describe("embeddingRetriever", () => {
  test("embeds once, caches outside the conversion by version, and finds a synonym BM25 cannot", async () => {
    const calls = { inputs: 0 };
    const config = cfg("embed", "fake:1");
    const retrieve = embeddingRetriever(config, { embed: fakeEmbedder(calls) });
    expect(corpus.retrieve("bypass", 8)).toEqual([]);
    const hits = await retrieve(corpus, "bypass", 3);
    expect(hits).toHaveLength(3);
    expect(hits[0].passage.text).toMatch(TOPICS[0]);
    expect(calls.inputs).toBe(corpus.passageCount + 1);
    await retrieve(corpus, "bypass", 3);
    expect(calls.inputs).toBe(corpus.passageCount + 2);

    const { vec } = cachePaths(corpus, "fake:1", dir);
    expect(vec.startsWith(join(dir, "fake_1", `resnet-${corpus.version}-`))).toBe(true);
    expect(vec).toMatch(/-[0-9a-f]{16}\.f32$/);
    const cached = await readVectors(corpus, "fake:1", dir);
    expect(cached?.count).toBe(corpus.passageCount);
    // A new process (a fresh retriever) reads the cache instead of embedding again.
    const again = { inputs: 0 };
    await embeddingRetriever(config, { embed: fakeEmbedder(again) })(corpus, "bypass", 3);
    expect(again.inputs).toBe(1);
    // Another conversion of the document has its own file and does not use the old vectors.
    const reconverted = parseCorpus("resnet", hand.replace(/"v":"[^"]*"/, '"v":"other"'));
    expect(cachePaths(reconverted, "fake:1", dir).vec).not.toBe(cachePaths(corpus, "fake:1", dir).vec);
    expect(await readVectors(reconverted, "fake:1", dir)).toBeNull();
  });

  test("a conversion that words a passage differently under the same version is embedded again", async () => {
    const calls = { inputs: 0 };
    const config = cfg("embed", "fake:1");
    await embeddingRetriever(config, { embed: fakeEmbedder(calls) })(corpus, "bypass", 3);
    expect(await readVectors(corpus, "fake:1", dir)).not.toBeNull();
    // The version digests the pages, not passages.jsonl: the converter stopped publishing a
    // character in a passage, and the version and the passage count stayed.
    const first = corpus.passages[0].text;
    const reworded = parseCorpus("resnet", hand.replace(JSON.stringify(first).slice(1, -1), JSON.stringify(first.slice(1)).slice(1, -1)));
    expect([reworded.version, reworded.passageCount]).toEqual([corpus.version, corpus.passageCount]);
    expect(reworded.passages[0].text).not.toBe(first);
    expect(cachePaths(reworded, "fake:1", dir).vec).not.toBe(cachePaths(corpus, "fake:1", dir).vec);
    expect(await readVectors(reworded, "fake:1", dir)).toBeNull();
    const again = { inputs: 0 };
    await embeddingRetriever(config, { embed: fakeEmbedder(again) })(reworded, "bypass", 3);
    expect(again.inputs).toBe(reworded.passageCount + 1);
    // Each wording has its own files: a checkout with the other converter still finds its own.
    expect(await readVectors(reworded, "fake:1", dir)).not.toBeNull();
    expect(await readVectors(corpus, "fake:1", dir)).not.toBeNull();
  });

  test("a failed embedding call falls back to BM25 and is logged", async () => {
    const log: string[] = [];
    const broken: Embedder = async () => {
      throw new Error("connection refused");
    };
    const retrieve = embeddingRetriever(cfg("embed", "fake:3"), { embed: broken, log: (l) => log.push(l) });
    expect(await retrieve(corpus, "residual shortcut", 8)).toEqual(corpus.retrieve("residual shortcut", 8));
    expect(log.join()).toContain("ollama pull fake:3");
  });
});

describe("a cache that cannot be written", () => {
  test("the vectors are still used, and kept for the next question", async () => {
    const blocker = join(dir, "not-a-folder");
    writeFileSync(blocker, "");
    const calls = { inputs: 0 };
    const log: string[] = [];
    const retrieve = embeddingRetriever({ ...cfg("embed", "fake:4"), cacheDir: join(blocker, "cache") }, { embed: fakeEmbedder(calls), log: (l) => log.push(l) });
    const hits = await retrieve(corpus, "bypass", 3);
    expect(hits[0].passage.text).toMatch(TOPICS[0]); // a BM25 fallback finds nothing for this word
    await retrieve(corpus, "bypass", 3);
    expect(calls.inputs).toBe(corpus.passageCount + 2); // the passages were embedded once, the question twice
    expect(log.join("\n")).toContain("could not write");
  });
});
