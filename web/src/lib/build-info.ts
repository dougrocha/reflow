// "How this transcript was made": the public build record docs:build publishes beside a document
// (public/docs/<slug>/build-info.json, reflow.provenance.build_info), and the lines the viewer and
// the inspector show of it.

export type BuildStep = {
  step: string;
  provider: string;
  /** The resolved model id, never "the default". */
  model: string;
  /** Questions the model answered (fresh or from the cache), questions sent this build, the cap on
   *  them, and those left unasked at the cap. Page vision has only the cap. */
  answers?: number;
  sent?: number;
  cap?: number;
  unasked?: number;
};

export type BuildInfo = {
  schema: 1;
  engine: string;
  ocr: { mode: string; runner: string | null; pages: number[] };
  ai: BuildStep[];
  altText: { provider: string; model: string; described: number; cached: number } | null;
  decisionsApplied: number;
  converter: { commit: string; edits: boolean } | null;
  /** ISO time, UTC. */
  built: string;
};

/** The record, when it is one this app can show; null otherwise. */
export function parseBuildInfo(raw: unknown): BuildInfo | null {
  if (typeof raw !== "object" || raw === null) return null;
  const r = raw as Partial<BuildInfo>;
  if (r.schema !== 1 || typeof r.engine !== "string" || !Array.isArray(r.ai) || typeof r.built !== "string" || !r.ocr) return null;
  return r as BuildInfo;
}

const ENGINES: Record<string, string> = {
  heuristic: "Reflow heuristics",
  docling: "Docling (local ML layout model)",
  hybrid: "Hybrid: reflow heuristics with Docling",
};
const PROVIDERS: Record<string, string> = {
  anthropic: "Anthropic API",
  ollama: "Ollama, on this machine",
  local: "on this machine",
};

export const engineLabel = (engine: string) => ENGINES[engine] ?? engine;
export const providerLabel = (provider: string) => PROVIDERS[provider] ?? provider;

const plural = (n: number, one: string, many = `${one}s`) => `${n} ${n === 1 ? one : many}`;

/** "1, 3-5, 9" */
export function pageRanges(pages: number[]): string {
  const out: string[] = [];
  for (let i = 0; i < pages.length; i++) {
    let j = i;
    while (j + 1 < pages.length && pages[j + 1] === pages[j] + 1) j++;
    out.push(i === j ? `${pages[i]}` : `${pages[i]}-${pages[j]}`);
    i = j;
  }
  return out.join(", ");
}

export function ocrLine(ocr: BuildInfo["ocr"]): string {
  if (ocr.pages.length) {
    return `Ran on ${ocr.pages.length === 1 ? "page" : "pages"} ${pageRanges(ocr.pages)}${ocr.runner && ocr.runner !== "none" ? ` (${ocr.runner})` : ""}`;
  }
  return ocr.mode === "none" ? "Off" : "Not needed: every page has a text layer";
}

/** "12 answers; 8 questions sent of a cap of 25" (and the ones the cap left unasked). */
export function answersLine(step: BuildStep): string | null {
  if (step.answers === undefined) return step.cap !== undefined ? `Up to ${plural(step.cap, "page")}` : null;
  const parts = [plural(step.answers, "answer")];
  if (step.sent !== undefined && step.cap !== undefined) parts.push(`${plural(step.sent, "question")} sent of a cap of ${step.cap}`);
  if (step.unasked) parts.push(`${step.unasked} left unasked at the cap`);
  return parts.join("; ");
}

export function altTextLine(alt: NonNullable<BuildInfo["altText"]>): string {
  const cached = alt.cached ? ` (${alt.cached} from the previous build)` : "";
  return `${plural(alt.described + alt.cached, "figure")} described${cached}`;
}

/** "8d36858b7fb8+edits" */
export const commitLabel = (c: NonNullable<BuildInfo["converter"]>) => `${c.commit}${c.edits ? "+edits" : ""}`;

/** Whether any model took part: an AI step or alt text. */
export const usedAi = (info: BuildInfo) => info.ai.length > 0 || info.altText !== null;
