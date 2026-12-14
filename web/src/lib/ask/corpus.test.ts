import { describe, expect, test } from "bun:test";
import { readFileSync } from "node:fs";
import { join } from "node:path";
import { type CorpusIO, corpusLoader, parseCorpus, tokenize } from "./corpus";

const FIXTURES = join(import.meta.dir, "fixtures");
const hand = readFileSync(join(FIXTURES, "hand-passages.jsonl"), "utf8");
const corpus = parseCorpus("resnet", hand);

describe("tokenize", () => {
  test("CJK runs become overlapping bigrams, a lone character stays", () => {
    expect(tokenize("深層学習")).toEqual(["深層", "層学", "学習"]);
    expect(tokenize("한국어")).toEqual(["한국", "국어"]);
    expect(tokenize("本")).toEqual(["本"]);
    expect(tokenize("ResNet深層")).toEqual(["resnet", "深層"]);
  });
});

describe("parseCorpus", () => {
  test("reads header and passages", () => {
    expect(corpus.slug).toBe("resnet");
    expect(corpus.version).toBe("hand0001");
    expect(corpus.passageCount).toBe(13);
    const p = corpus.retrieve("Figure building block", 1)[0].passage;
    expect(p.id).toBe("2:b3");
    expect(p.kind).toBe("cap");
    expect(p.page).toBe(2);
    expect(p.bbox).toEqual([50.1, 270, 561.9, 300]);
  });
});

describe("retrieve", () => {
  test("ranks the answering passage first for an English question", () => {
    expect(corpus.retrieve("How deep are the residual nets evaluated on ImageNet?", 8)[0].passage.id).toBe("1:a2");
  });

  test("ranks the answering passage first for a Spanish question", () => {
    expect(corpus.retrieve("¿Qué redes son más fáciles de entrenar?", 8)[0].passage.id).toBe("3:c2");
  });

  test("the answering sentence outranks a short fragment with the same words", () => {
    // A three-word fragment that repeats three of the question's four words must not outrank the
    // sentence that answers it (BM25 b is 0.3, not 0.75; the retrieval numbers are in docs/ask.md).
    const filler = (i: number) => `item ${i} ${"general words about taxes and forms ".repeat(5)}`;
    const c = parseCorpus(
      "resnet",
      [
        '{"schema":1,"v":"x","pages":[[10,10]]}',
        ...[
          { id: "frag", t: "Student loan interest deduction." },
          {
            id: "answer",
            t: "No tax on car loan interest. If you paid qualified passenger vehicle loan interest on a vehicle you purchased for personal use, you may be eligible to deduct up to $10,000 of that interest, with a phase-out at higher incomes.",
          },
          ...Array.from({ length: 30 }, (_, i) => ({ id: `f${i}`, t: filler(i) })),
        ].map((r) => JSON.stringify({ id: r.id, n: 1, b: [0, 0, 1, 1], k: "p", t: r.t, h: "", c: "" })),
      ].join("\n"),
    );
    expect(c.retrieve("car loan interest deduction", 3)[0].passage.id).toBe("answer");
  });

  describe("trail and lead weight", () => {
    const mk = (a: object, b: object) =>
      parseCorpus(
        "resnet",
        [
          '{"schema":1,"v":"x","pages":[[10,10]]}',
          ...[a, b].map((r, i) => JSON.stringify({ id: `p${i}`, n: 1, b: [0, 0, 1, 1], k: "p", ...r })),
        ].join("\n"),
      );
    test("a trail or lead match is found", () => {
      const t = mk({ t: "plain words here", h: "Quantum Gravity", c: "" }, { t: "other words there", h: "", c: "" });
      expect(t.retrieve("quantum").map((h) => h.passage.id)).toEqual(["p0"]);
      const l = mk({ t: "plain words here", h: "", c: "Eligible members include:" }, { t: "other words", h: "", c: "" });
      expect(l.retrieve("eligible").map((h) => h.passage.id)).toEqual(["p0"]);
    });
  });

  test("heading passages (Carmel shape): parseCorpus keeps the heading's own box, and it is in the top 3", () => {
    const carmel = parseCorpus("carmel", readFileSync(join(FIXTURES, "heading-passages.jsonl"), "utf8"));
    const question = "What is the total revenue and financing for FY 2024-25?";
    const heading = carmel.retrieve(question, 8).find((h) => h.passage.kind === "h")?.passage;
    expect(heading?.id).toBe("8:95f0f97b9c2b");
    expect(heading?.text).toBe("FY 2024-25 revenue and financing $18.6 million");
    expect(heading?.trail).toBe("Budget-in-Brief");
    expect(heading?.bbox).toEqual([72, 440, 420, 458]);
    const top = carmel.retrieve(question, 3).map((h) => h.passage.id);
    expect(top).toContain("8:95f0f97b9c2b");
  });

  test("the converter's fixture parses, and each passage a query finds is found again by its own words", () => {
    const c = parseCorpus("resnet", readFileSync(join(FIXTURES, "resnet-passages.jsonl"), "utf8"));
    expect(c.passageCount).toBeGreaterThan(0);
    const sample = [...new Set(c.retrieve("residual learning", 8))];
    expect(sample.length).toBeGreaterThan(0);
    for (const h of sample) {
      const words = h.passage.text.split(/\s+/).slice(0, 12).join(" ");
      expect(c.retrieve(words, 8).some((x) => x.passage.id === h.passage.id)).toBe(true);
    }
  });
});

describe("evidence", () => {
  test("builds the region from the header page size and the section from the trail", () => {
    const passage = corpus.retrieve("Table architectures conv1", 1)[0].passage;
    const ev = corpus.evidence(passage, "112x112");
    expect(ev).toEqual({
      page: 2,
      node: "2:b4",
      quote: "112x112",
      section: "3. Deep Residual Learning > 3.3. Network Architectures",
      region: { bbox: [125.9, 320, 469.2, 520], width: 612, height: 792 },
    });
  });
});

describe("corpusLoader", () => {
  function fakeIO() {
    const files = new Map<string, { text: string; size: number; mtimeMs: number }>();
    const calls = { stat: 0, read: 0 };
    const io: CorpusIO = {
      async stat(path) {
        calls.stat++;
        const f = files.get(path.split("/").slice(-2).join("/"));
        return f ? { size: f.size, mtimeMs: f.mtimeMs } : null;
      },
      async readText(path) {
        calls.read++;
        await Promise.resolve();
        const f = files.get(path.split("/").slice(-2).join("/"));
        if (!f) throw new Error("ENOENT");
        return f.text;
      },
    };
    const put = (slug: string, text = hand, mtimeMs = 1) => {
      files.set(`${slug}/passages.jsonl`, { text, size: text.length, mtimeMs });
    };
    return { io, calls, put };
  }

  test("rebuilds when the mtime changes", async () => {
    const { io, put, calls } = fakeIO();
    put("resnet", hand, 1);
    const load = corpusLoader(io);
    expect((await load("resnet"))?.version).toBe("hand0001");
    put("resnet", hand.replace("hand0001", "hand0002"), 2); // the same size: only the mtime tells
    const b = await load("resnet");
    expect(b?.version).toBe("hand0002");
    expect(await load("resnet")).toBe(b);
    expect(calls.read).toBe(2); // unchanged files are not read again
  });
});

describe("doubtful words (u)", () => {
  const header = '{"schema":1,"v":"x","pages":[[10,10]]}';
  const line = (o: object) => JSON.stringify({ id: "p0", n: 1, b: [0, 0, 1, 1], k: "p", t: "Dear 😀 Sxra, the fee", h: "", c: "", ...o });
  test("a passage with u parses, its code point ranges as UTF-16 ranges of the text", () => {
    const c = parseCorpus("d", [header, line({ u: [[7, 11]] })].join("\n"));
    const passage = c.retrieve("fee", 1)[0].passage;
    expect(passage.doubt).toEqual([[8, 12]]);
    expect(passage.text.slice(8, 12)).toBe("Sxra");
    expect(c.evidence(passage, "Sxra, the fee", 8).doubt).toEqual([[0, 4]]);
    expect(c.evidence(passage, "the fee", 14).doubt).toBeUndefined();
  });
});
