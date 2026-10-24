// Retrieval over a converted document's passages.jsonl. The BM25 index is private to this file.

import type { Evidence } from "@/lib/ask-contract";

export type PassageKind = "p" | "li" | "cap" | "tbl" | "fig";

export type Passage = {
  /** As in the file: the node id, plus "#r<k>" for a table row group. */
  readonly id: string;
  /** The transcript's data-node: `id` without "#r<k>". */
  readonly node: string;
  /** Position in the file (reading order), 0-based: sorts evidence into document order. */
  readonly order: number;
  readonly page: number;
  /** [x0, top, x1, bottom] in PDF points, top-left origin. */
  readonly bbox: readonly [number, number, number, number];
  readonly kind: PassageKind;
  /** The full text, the only quotable field. */
  readonly text: string;
  /** Enclosing headings joined by " > ", innermost last. Indexed and shown; never quotable. */
  readonly trail: string;
  /** Lead-in sentence or table caption, "" if none. Indexed and shown; never quotable. */
  readonly lead: string;
};

export type Hit = { passage: Passage; score: number };

export type Corpus = {
  readonly slug: string;
  /** The conversion this corpus belongs to (header "v", the manifest's "v"). */
  readonly version: string;
  readonly passageCount: number;
  /** Top passages for the question by BM25 (design section 7): at most `k` (default 8), none below
   *  0.3 of the best score, at least 3 when available. Empty when no question token occurs in the
   *  corpus. Never throws on odd input. */
  retrieve(question: string, k?: number): Hit[];
  /** The client-facing highlight for a passage and a quote already located in it: region from the
   *  passage bbox and its page size in the header, section from the trail. */
  evidence(passage: Passage, quote: string): Evidence;
};

/** File access for the loader, injectable for tests. `stat` resolves null when the file is missing. */
export type CorpusIO = {
  stat(path: string): Promise<{ size: number; mtimeMs: number } | null>;
  readText(path: string): Promise<string>;
};

/** Parse a whole passages.jsonl (header line, then passages) into an indexed Corpus. Throws on a
 *  header whose `schema` is not 1 or on a malformed line. Pure. */
export function parseCorpus(slug: string, jsonl: string): Corpus {
  throw new Error("not implemented");
}

/** A loader holding at most `capacity` corpora (LRU), rebuilding one when its file's size or mtime
 *  changes and sharing one build between concurrent first calls. Resolves null when the file is
 *  missing or does not parse. Reads DATA_ROOT/<docSlug(slug)>/passages.jsonl by its literal name. */
export function corpusLoader(io: CorpusIO, capacity = 2): (slug: string) => Promise<Corpus | null> {
  throw new Error("not implemented");
}

/** The process-wide loader over node:fs (corpusLoader with capacity 2). Not "use cache": the index
 *  is not serializable. Throws only when docSlug(slug) does. */
export async function loadCorpus(slug: string): Promise<Corpus | null> {
  throw new Error("not implemented");
}

/** Whether the viewer should offer Ask for `slug`: it is a sample document and its passages.jsonl
 *  exists (stat only, no parse). Never throws. */
export async function askReady(slug: string): Promise<boolean> {
  throw new Error("not implemented");
}

/** Tokens of a string, the same function for passages and questions: NFKC, lower case, marks
 *  dropped, split on non-letter non-digit, CJK runs as bigrams, plural s/ies folded, the short en/es
 *  stopword list dropped. Exported for tests. */
export function tokenize(text: string): string[] {
  throw new Error("not implemented");
}
