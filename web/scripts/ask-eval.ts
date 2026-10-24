// Golden questions for "Ask this document".
//
//   bun run ask:eval                     retrieval only: no model, no network, seconds
//   bun run ask:eval -- --model          the same questions through the real server path and model
//   bun run ask:eval -- --bench <slug>   time and size of loading one document's corpus
//
// Both modes read the converted documents in .reflow/<slug>/passages.jsonl (REFLOW_DATA_ROOT
// overrides), so run `bun run docs:build resnet fw9 p17 frcp-2025` first. Run from web/.
//
// Retrieval mode asks the corpus for its top 8 passages and checks that one of them holds the
// expected text (a substring, compared with case, spacing and quote style folded). It prints
// recall@1 and recall@8 and exits 1 when either is under its floor (FLOOR_AT_1, FLOOR_AT_8).
//
// --model mode is manual. It calls ask() from @/lib/ask, the very function the route calls, so the
// provider, model and prompt are exactly the server's: REFLOW_ASK_PROVIDER, REFLOW_ASK_MODEL,
// OLLAMA_HOST (see docs/ask.md). For each question it reports one of:
//   right        validated, and a cited passage holds the expected text
//   mis-cited    validated, but no cited passage holds the expected text (a wrong place, well quoted)
//   unverified   the model said it found an answer, but the quote or a number did not check out
//   declined     the model said the passages do not state the answer
//   no-match     retrieval found nothing (no model call)
//   error        the provider failed, or its reply was unusable
// Five questions have no answer in the document: "refused" when no answer is shown, "invented" when
// a validated answer is.
// "found" is right + mis-cited + unverified; "validated" is right + mis-cited. It never uses
// `claude -p`. With the anthropic provider it sends passages to the Anthropic API, so it refuses
// to run unless you also pass --send-to-anthropic.
//
// Lint: web/eslint.config.mjs keeps @/lib/ask/* private to the folder. This script needs the
// retrieval top 8 (corpus.retrieve), which the public surface (ask, askReady, statusOf) does not
// give, so the one import of @/lib/ask/corpus below carries a narrow eslint-disable. The public
// surface stays as small as it was; the model mode uses only the public ask().

import { readFileSync } from "node:fs";
import { join, resolve } from "node:path";
import { ask } from "@/lib/ask";
// eslint-disable-next-line no-restricted-imports -- the eval needs corpus.retrieve and parseCorpus, which the public surface lacks
import { loadCorpus, parseCorpus } from "@/lib/ask/corpus";
import type { AskResult } from "@/lib/ask-contract";

/** The floors for retrieval mode: a little under the first measured run, 55.0% at 1 and 87.5% at 8 (docs/ask.md). */
const FLOOR_AT_1 = 0.5;
const FLOOR_AT_8 = 0.85;

/** `expect` is a passage substring that answers the question, or null when the document does not
 *  answer it (the words are in the document, the fact is not). */
type Golden = { slug: "resnet" | "fw9" | "p17" | "frcp-2025"; question: string; expect: string | null };

const GOLDEN: Golden[] = [
  // resnet: prose, an equation and tables
  { slug: "resnet", question: "How many layers is the deepest network evaluated on ImageNet?", expect: "152 layers" },
  { slug: "resnet", question: "What top-5 error did the ensemble achieve on the ImageNet test set?", expect: "3.57% error" },
  { slug: "resnet", question: "Which competition did the residual nets win first place in?", expect: "1st place in the ILSVRC 2015 classification" },
  { slug: "resnet", question: "What is the degradation problem?", expect: "a degradation problem has been exposed" },
  { slug: "resnet", question: "What is the formula of a residual building block?", expect: "y = F(x, {Wi}) + x" },
  { slug: "resnet", question: "How many layers does the over 1000 layer network on CIFAR-10 have?", expect: "1202-layer network" },
  { slug: "resnet", question: "What weight decay and momentum are used for training on ImageNet?", expect: "weight decay of 0.0001 and a momentum of 0.9" },
  { slug: "resnet", question: "What mini-batch size does SGD use?", expect: "mini-batch size of 256" },
  { slug: "resnet", question: "What learning rate is used to warm up the 110-layer ResNet?", expect: "we use 0.01 to warm up the training" },
  { slug: "resnet", question: "What is VLAD?", expect: "VLAD [18] is a representation that encodes by the residual vectors" },
  { slug: "resnet", question: "What is the validation error of the 34-layer plain network and the 34-layer ResNet in Table 2?", expect: "34 layers | 28.54 | 25.03" },
  { slug: "resnet", question: "What are the top-5 localization errors of OverFeat on val and test?", expect: "OverFeat [40] (ILSVRC’13) | 30.0 | 29.9" },
  // fw9: a short form with instructions
  { slug: "fw9", question: "What percent is backup withholding?", expect: "24% of such payments" },
  { slug: "fw9", question: "What is the penalty for failing to furnish your correct TIN to a requester?", expect: "a penalty of $50 for each such failure" },
  { slug: "fw9", question: "How many days do I have to get a TIN for readily tradable instruments?", expect: "60 days to get a TIN" },
  { slug: "fw9", question: "Which kinds of numbers can be a taxpayer identification number?", expect: "individual taxpayer identification number (ITIN)" },
  { slug: "fw9", question: "Who do I give the form to?", expect: "Give form to the requester. Do not send to the IRS." },
  { slug: "fw9", question: "What code do I enter for the tax classification of an LLC?", expect: "enter the appropriate code (C, S, or P)" },
  { slug: "fw9", question: "What number is an individual's TIN generally?", expect: "generally your social security number (SSN)" },
  { slug: "fw9", question: "What do I enter on line 1 if I am a sole proprietor?", expect: "enter the owner’s name on line 1" },
  // p17: IRS Publication 17, a large document of mostly short list items
  { slug: "p17", question: "What is the standard deduction for head of household in 2025?", expect: "Head of household—$23,625" },
  { slug: "p17", question: "What is the standard deduction for a single filer in 2025?", expect: "Single or Married filing separately—$15,750" },
  { slug: "p17", question: "What is the standard deduction for married filing jointly in 2025?", expect: "Married filing jointly or Qualifying surviving spouse—$31,500" },
  { slug: "p17", question: "When is the due date to file Form 1040 for 2025?", expect: "File Form 1040 or 1040-SR by April 15, 2026" },
  { slug: "p17", question: "How much can I deduct for qualified tips?", expect: "can’t deduct more than $25,000 of those tips" },
  { slug: "p17", question: "How much qualified overtime compensation can I deduct?", expect: "deduct up to $12,500" },
  { slug: "p17", question: "How much car loan interest can I deduct?", expect: "deduct up to $10,000" },
  { slug: "p17", question: "What is the 401(k) contribution limit for 2025?", expect: "$23,500;" },
  { slug: "p17", question: "What is the limit on the state and local tax deduction?", expect: "increased to $40,000" },
  { slug: "p17", question: "What is a Trump account?", expect: "called a Trump account" },
  // frcp-2025: the Federal Rules of Civil Procedure, long numbered rules
  { slug: "frcp-2025", question: "How many days does a defendant have to serve an answer after being served with the summons and complaint?", expect: "within 21 days after being served with the summons and complaint" },
  { slug: "frcp-2025", question: "How long does a defendant who waives service have to serve an answer?", expect: "60 days after the request was sent" },
  { slug: "frcp-2025", question: "What must a summons contain?", expect: "A summons must" },
  { slug: "frcp-2025", question: "When is a motion to dismiss treated as one for summary judgment?", expect: "must be treated as one for summary judgment under Rule 56" },
  { slug: "frcp-2025", question: "How long do I have to demand a jury trial on other issues after being served with a demand?", expect: "within 14 days after being served with the demand" },
  { slug: "frcp-2025", question: "How is the last day of a time period counted when it is a weekend or holiday?", expect: "the period continues to run until the end of the next day" },
  { slug: "frcp-2025", question: "Can a party amend its pleading once as a matter of course?", expect: "A party may amend its pleading once as a matter of course" },
  { slug: "frcp-2025", question: "When must initial disclosures be made after the Rule 26(f) conference?", expect: "within 14 days after the parties’ Rule 26(f) conference" },
  { slug: "frcp-2025", question: "On what grounds may a court set aside an entry of default?", expect: "set aside an entry of default for good cause" },
  { slug: "frcp-2025", question: "Which discovery materials must not be filed until they are used in the proceeding?", expect: "depositions, interrogatories, requests for documents" },
  // Unanswerable: the question's words occur in the document, the fact does not. Retrieval mode skips
  // these; --model mode counts a validated answer to one as "invented".
  { slug: "resnet", question: "What batch size is used for training on CIFAR-100?", expect: null },
  { slug: "resnet", question: "Who is the chief executive of Microsoft Research?", expect: null },
  { slug: "fw9", question: "What is the fee for filing Form W-9 electronically?", expect: null },
  { slug: "p17", question: "What was the standard deduction for a single filer in 2019?", expect: null },
  { slug: "frcp-2025", question: "How many jurors must sit on a criminal jury in state court?", expect: null },
];

const norm = (s: string): string =>
  s.normalize("NFKC").replace(/[‘’]/g, "'").replace(/[“”]/g, '"').replace(/\s+/g, " ").trim().toLowerCase();

// ---- arguments ------------------------------------------------------------------------------

const argv = process.argv.slice(2);
const wantModel = argv.includes("--model");
const only = argv.includes("--slug") ? argv[argv.indexOf("--slug") + 1] : null;
const jsonOut = argv.includes("--json") ? argv[argv.indexOf("--json") + 1] : null;
const questions = GOLDEN.filter((g) => !only || g.slug === only);
const answerable = questions.filter((g) => g.expect !== null) as (Golden & { expect: string })[];

const dataRoot = resolve(process.env.REFLOW_DATA_ROOT ?? join(process.cwd(), ".reflow"));

/** The passage texts of each node of a document, for checking what a citation points at. */
function nodeTexts(slug: string): Map<string, string[]> {
  const out = new Map<string, string[]>();
  const lines = readFileSync(join(dataRoot, slug, "passages.jsonl"), "utf8").split("\n").filter(Boolean);
  for (const line of lines.slice(1)) {
    const p = JSON.parse(line) as { id: string; t: string };
    const node = p.id.split("#")[0];
    const list = out.get(node) ?? [];
    list.push(norm(p.t));
    out.set(node, list);
  }
  return out;
}

// ---- retrieval mode -------------------------------------------------------------------------

async function retrievalMode(): Promise<number> {
  let at1 = 0;
  let at8 = 0;
  const misses: string[] = [];
  for (const g of answerable) {
    const corpus = await loadCorpus(g.slug);
    if (!corpus) {
      console.error(`${g.slug}: no passages.jsonl in ${dataRoot}; run bun run docs:build ${g.slug}`);
      return 2;
    }
    const hits = corpus.retrieve(g.question, 8);
    const want = norm(g.expect);
    const rank = hits.findIndex((h) => norm(h.passage.text).includes(want)) + 1;
    if (rank === 1) at1++;
    if (rank >= 1) at8++;
    const label = rank ? `rank ${rank}` : "MISS";
    console.log(`${label.padEnd(7)} ${g.slug.padEnd(10)} ${g.question}`);
    if (!rank) misses.push(`${g.slug}: ${g.question}`);
  }
  const n = answerable.length;
  const r1 = at1 / n;
  const r8 = at8 / n;
  console.log(`\nrecall@1 ${at1}/${n} = ${(r1 * 100).toFixed(1)}%   (floor ${FLOOR_AT_1 * 100}%)`);
  console.log(`recall@8 ${at8}/${n} = ${(r8 * 100).toFixed(1)}%   (floor ${FLOOR_AT_8 * 100}%)`);
  if (only) return 0; // a floor over one document's questions means little
  if (r1 < FLOOR_AT_1 || r8 < FLOOR_AT_8) {
    console.log("FAIL: recall under its floor");
    return 1;
  }
  console.log("PASS");
  return 0;
}

// ---- model mode -----------------------------------------------------------------------------

type Verdict = "right" | "mis-cited" | "unverified" | "declined" | "no-match" | "error" | "refused" | "invented";

async function askOnce(slug: string, question: string, version: string): Promise<AskResult> {
  for (let attempt = 0; attempt < 6; attempt++) {
    const result = await ask(slug, { question, version }, new AbortController().signal);
    if (result.kind !== "busy") return result;
    await Bun.sleep((result.retryAfterSeconds + 1) * 1000);
  }
  return { kind: "error", why: "provider-failed" };
}

async function modelMode(): Promise<number> {
  const provider = (process.env.REFLOW_ASK_PROVIDER ?? "ollama").toLowerCase();
  if (provider === "anthropic" && !argv.includes("--send-to-anthropic")) {
    console.error("REFLOW_ASK_PROVIDER is anthropic: the passages for each question would be sent to the Anthropic API.\nPass --send-to-anthropic to do that.");
    return 2;
  }
  const model = process.env.REFLOW_ASK_MODEL || "(the provider's default)";
  console.log(`provider ${provider}, model ${model}, ${questions.length} questions (${questions.filter((g) => g.expect === null).length} unanswerable)\n`);
  const counts: Record<Verdict, number> = { right: 0, "mis-cited": 0, unverified: 0, declined: 0, "no-match": 0, error: 0, refused: 0, invented: 0 };
  const texts = new Map<string, Map<string, string[]>>();
  let retrievable = 0;
  const started = Date.now();
  const rows: { slug: string; question: string; verdict: Verdict; detail: string; ms: number }[] = [];
  for (const g of questions) {
    const corpus = await loadCorpus(g.slug);
    if (!corpus) {
      console.error(`${g.slug}: no passages.jsonl in ${dataRoot}; run bun run docs:build ${g.slug}`);
      return 2;
    }
    if (!texts.has(g.slug)) texts.set(g.slug, nodeTexts(g.slug));
    const want = g.expect === null ? null : norm(g.expect);
    if (want !== null && corpus.retrieve(g.question, 8).some((h) => norm(h.passage.text).includes(want))) retrievable++;
    const t0 = Date.now();
    const result = await askOnce(g.slug, g.question, corpus.version);
    const ms = Date.now() - t0;
    if (result.kind === "unavailable") {
      console.error(`The provider is unavailable (${result.why}). Check docs/ask.md, "Set up the model". Nothing was measured.`);
      return 2;
    }
    let verdict: Verdict;
    let detail = "";
    if (result.kind === "answer") {
      const byNode = texts.get(g.slug)!;
      const holds = want !== null && result.evidence.some((e) => (byNode.get(e.node) ?? []).some((t) => t.includes(want)) || norm(e.quote).includes(want));
      verdict = want === null ? "invented" : holds ? "right" : "mis-cited";
      detail = result.evidence.map((e) => `p${e.page} "${e.quote.slice(0, 60)}"`).join(" ; ");
    } else if (result.kind === "none") {
      verdict = want === null ? "refused" : result.why === "unverified" ? "unverified" : result.why === "no-match" ? "no-match" : "declined";
    } else {
      verdict = "error";
      detail = result.kind === "error" ? result.why : result.kind;
    }
    counts[verdict]++;
    rows.push({ slug: g.slug, question: g.question, verdict, detail, ms });
    console.log(`${verdict.padEnd(10)} ${(ms / 1000).toFixed(1).padStart(5)}s ${g.slug.padEnd(10)} ${g.question}${detail ? `\n${" ".repeat(29)}${detail}` : ""}`);
  }
  const n = answerable.length;
  const unanswerable = questions.length - n;
  const found = counts.right + counts["mis-cited"] + counts.unverified;
  const validated = counts.right + counts["mis-cited"];
  const seconds = (Date.now() - started) / 1000;
  console.log(`\nmodel ${model}: ${questions.length} questions in ${seconds.toFixed(0)} s (${(seconds / questions.length).toFixed(1)} s each)`);
  console.log(`answerable (${n}):`);
  console.log(`retrieval put the expected passage in the top 8 for ${retrievable} of ${n}`);
  console.log(`found ${found}, validated ${validated}, right ${counts.right}, mis-cited ${counts["mis-cited"]}, unverified ${counts.unverified}, declined ${counts.declined}, no-match ${counts["no-match"]}, error ${counts.error}`);
  console.log(`unanswerable (${unanswerable}): refused ${counts.refused}, invented ${counts.invented} (a validated answer where the document has none)`);
  if (jsonOut) {
    await Bun.write(jsonOut, JSON.stringify({ provider, model, n, retrievable, counts, found, validated, seconds, rows }, null, 2));
    console.log(`wrote ${jsonOut}`);
  }
  return 0;
}

// ---- bench mode -----------------------------------------------------------------------------

/** Build the corpus of one document three times and report size, passages, build time, heap and
 *  the time of a question. Bun's heap, not Node's: the server's own memory is in docs/ask.md. */
async function benchMode(slug: string): Promise<number> {
  const path = join(dataRoot, slug, "passages.jsonl");
  const text = readFileSync(path, "utf8");
  const mb = (n: number) => `${(n / 1048576).toFixed(1)} MB`;
  console.log(`${slug}: ${mb(Buffer.byteLength(text))} on disk, ${text.split("\n").length - 2} passages`);
  for (let run = 1; run <= 3; run++) {
    Bun.gc(true);
    const before = process.memoryUsage().heapUsed;
    const rssBefore = process.memoryUsage().rss;
    const t0 = performance.now();
    const corpus = parseCorpus(slug, text);
    const ms = performance.now() - t0;
    Bun.gc(true);
    const held = process.memoryUsage().heapUsed - before;
    const rssGrew = process.memoryUsage().rss - rssBefore;
    const times: number[] = [];
    for (const q of ["What is the phone number of Village Medical in Mesa?", "Which doctors speak Spanish in Peoria?", "Where is Desert Spine and Sports located?", "Chandler Blvd medical office address", "Moher Christian MD"]) {
      const q0 = performance.now();
      corpus.retrieve(q, 8);
      times.push(performance.now() - q0);
    }
    times.sort((a, b) => a - b);
    console.log(`build ${run}: ${ms.toFixed(0)} ms, heap held ${mb(held)}, process memory +${mb(rssGrew)}, question median ${times[2].toFixed(1)} ms, slowest ${times[4].toFixed(1)} ms (${corpus.passageCount} passages)`);
  }
  return 0;
}

const benchSlug = argv.includes("--bench") ? argv[argv.indexOf("--bench") + 1] : null;
process.exit(await (benchSlug ? benchMode(benchSlug) : wantModel ? modelMode() : retrievalMode()));
