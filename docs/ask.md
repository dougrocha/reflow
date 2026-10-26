# Ask this document

The viewer's sidebar has an **Ask a question** item. A reader types a question, the server finds the passages of that
document that mention its words, asks a model to read them, and checks the answer against the
document before it shows anything. The reader gets the document's own words (the quote), the page
and the section, and the place is highlighted on the page image or in the transcript. Under the
quote is a short summary written by the model, labelled with the model's name.

The model never sees node ids, pages or boxes, and the reader's browser never talks to a model.
Everything happens in one server route, `POST /api/ask/<slug>`. The design is in
`docs/handoff/design/ask/` (the README there wins over the base design). Nothing here calls
`claude -p` or Claude Code.

## What the reader sees

- The sidebar is an accordion of **Table of contents** and **Ask a question** (the download and
  print buttons stay under it, outside both). Either item, or both, can be open; the table of
  contents starts open and Ask closed, and the choice is kept for the tab (`sessionStorage`). On a
  narrow screen the same accordion is in the Contents sheet. The Ask code loads when the item is
  first opened.
- **Alt+Shift+A**, or opening the Ask item, shows the question box (the shortcut opens the item if
  it is collapsed, and focuses the box). Enter sends it.
- On an answer, focus moves to the answer panel. It shows the quote, its page and section, then
  "Summary by <model>", and two buttons per quote: **Show on page** and **Show in transcript**.
  A "Back to answer" button brings the reader back. **Alt+Shift+R** returns to the answer from
  anywhere. While a question is in flight, Submit stays focusable (it is `aria-disabled`, not
  `disabled`), a different question replaces the one in flight, and Escape cancels it ("Question
  cancelled."). Otherwise Escape clears the box and a second Escape collapses the Ask item and focuses its header.
  An answer that arrives while the item is collapsed opens it.
- If "Show in transcript" cannot mark the passage (its page did not load, or the loaded page has no
  such block), the reader hears "Could not find the passage in the transcript." and, when the
  page has an image, the viewer shows the passage on the page instead.
- When the document does not say, the panel says "No answer found" with one sentence of why. When
  the model is off, it says the assistant is not running and Find still works.
- The button appears only on documents that have a `passages.jsonl` (see below).

What the reader can trust is the quote and the place. The summary is the model's wording.

## How a question is answered

1. The server loads `.reflow/<slug>/passages.jsonl` once per document (a lazy, in-memory BM25
   index; two documents stay in memory).
2. It takes the best 8 passages for the question. If no word of the question is in the document,
   the answer is "no answer" and the model is not called.
3. It sends the question and those passages (at most 6,000 characters of them, long ones cut to a
   900-character window) to the model, and asks for JSON: quotes copied from named passages, then
   `found` and `answer`.
4. It accepts a quote only if it is found in the passage it names (or another offered one). The
   quote shown is the document's slice, never the model's string. A number in the summary (digits
   of any script are read as ASCII) that is in none of the cited passages, their page numbers,
   section trails or lead-ins, or the question is refused. A summary longer than 600 characters is
   refused, and bidi and other control characters are stripped from it. Anything that does not
   check out is "no answer", not a shaky answer.

Text that a local model transcribed during conversion (the AI-drafted, not reviewed paragraphs of
`docs/assist.md`) is not indexed: the quote is always the document's own words.

Limits, per server process: one model call at a time, at most 2 waiting (a call waits at most
130 s, then the reader is told the server is busy), 20 questions a minute, a model timeout of
120 s, a cache of the last 200 answers. A question is at most 300 characters. The route refuses a
request that is not same-origin when the browser says so. Every well-formed request is charged to
the minute's budget before the document is read or searched (so a question with no matching word
counts too); one answered from the cache, or from another caller's identical question, gives it back.

## Operator setup

The provider is server configuration only. Readers never pick a model or bring a key.

```sh
# 1. Convert the documents again, so each one has .reflow/<slug>/passages.jsonl
cd web && bun run docs:build resnet fw9

# 2. Local model (the default). Nothing leaves the machine.
ollama serve              # or the system service
ollama pull gemma4:e4b
bun run build && bun run start -p 3417       # never port 3000

# Or, instead: the Anthropic API with your own key, in the server environment
REFLOW_ASK_PROVIDER=anthropic ANTHROPIC_API_KEY=sk-... bun run start -p 3417
```

Variables, all read on the server by `web/src/lib/ask/config.ts`:

| variable | default | meaning |
| --- | --- | --- |
| `REFLOW_ASK_PROVIDER` | `ollama` | `ollama` or `anthropic` |
| `REFLOW_ASK_MODEL` | `gemma4:e4b` / `claude-haiku-5-5` | model id for the chosen provider |
| `REFLOW_ASK_OLLAMA` | unset | `auto` starts Ollama at server boot outside development; `off` never does (see below) |
| `REFLOW_ASK_OLLAMA_IDLE_MINUTES` | unset | opt-in: stop the Ollama the app started after this many minutes with no question; unset means it runs until the server exits |
| `OLLAMA_HOST` | `localhost:11434` | the same variable the Python assist reads, normalised the same way |
| `ANTHROPIC_API_KEY` | none | required for `anthropic`; without it readers see "questions are not set up" |
| `REFLOW_DATA_ROOT` | `web/.reflow` | where the converted documents are |

The Anthropic call is a plain HTTPS request with your key. No SDK is installed for it.

What the route does and does not protect, so you can decide what to put in front of it:

- The 20-a-minute budget (and the queue and the one-call-at-a-time limit) is **per server
  process**, not per client. One client can use all of it and other readers then see "busy". Several
  processes each have their own. Every new question counts, even one with no matching passage; a
  question already answered is served from the cache and does not.
- A request without a `Sec-Fetch-Site` header is accepted, because non-browser clients (curl,
  scripts) send none. The same-origin check only stops browsers.
- With the `anthropic` provider, **anyone who can reach the route spends your API key**, up to the
  budget. When the route is public, put it behind your own authentication or rate limit.
- A request body over 8,000 bytes is refused as it streams in; the rest of it is not read.

When something is wrong the reader gets a short sentence and the server log gets the detail:
`ollama serve`, `ollama pull <model>`, the missing variable, or "convert the document again".
A document converted before this feature has no `passages.jsonl`, has no Ask item, and its
route answers "not prepared for questions" until you convert it again. A document converted again
while the server runs is picked up on the next question; a page loaded before that gets "reload
the page to ask".

### Development: Ollama starts with the server

Under `next dev` (`NODE_ENV=development`), or with `REFLOW_ASK_OLLAMA=auto`, the `ollama` provider
starts Ollama when the Next server boots, so it is already up when the first question comes and
there is nothing to run beforehand (`web/src/instrumentation.ts` calls it from `register()`, and
`web/src/lib/ask/ollama-supervisor.ts` does the work). Boot does not wait for Ollama. In production
nothing changes: the operator runs Ollama, and a missing server is "not running right now" as
above. `REFLOW_ASK_OLLAMA=off` turns it off everywhere. It never applies to the `anthropic`
provider.

- **Reuse first.** If `OLLAMA_HOST` is set, that server is used and nothing is ever started (the
  e2e check relies on this). Otherwise, if `localhost:11434` answers `GET /api/version`, it is used,
  and it is looked at again on each question. The boot log says which: `[ask] using Ollama at
  <host>`.
- **Start.** Only when nothing answers, it runs `nice -n 10 ollama serve` with
  `OLLAMA_HOST=127.0.0.1:<a free port>`. The port is chosen by binding port 0 and letting go, so
  something else could take it before Ollama binds it; the server is therefore not used until the
  child itself holds a listening socket on that port (read from `/proc/<pid>/fd` and
  `/proc/net/tcp`) *and* answers `GET /api/version`. The child binds IPv4, so `/proc/net/tcp6` is
  never read, and a kernel with IPv6 disabled (no such file) starts it the same way. Automatic
  startup requires Linux. Missing or unreadable ownership information is a setup failure; no probe
  or question is sent to the candidate port. On other hosts, run `ollama serve` yourself or set
  `OLLAMA_HOST`.
  A child that dies because its port was taken is
  replaced on a new port, up to 3 spawns, all within 20 s. The boot log says
  `[ask] started Ollama pid N on 127.0.0.1:PORT`. A question that arrives before it answers waits for
  the same start, so the reader sees today's states; "Still working. The model may be starting up."
  comes after 8 s as usual.
- **Failure.** If `ollama` is not on PATH, or the server exits or does not answer in 20 s, the log
  has the reason and the last lines of Ollama's output, the child is stopped, and a question gets
  "not running right now" (HTTP 503, `model-offline`). The failure is passed between the boot start
  and the question as plain data, because Next builds `instrumentation.ts` and the route as separate
  bundles, each with its own copy of the error classes. A child that dies later is not restarted at
  once; the next question starts a new one.
- **The model.** It is not pulled for you. A missing model is still "not running right now", and the
  log says ``run `ollama pull <model>` ``.
- **Lifetime.** The child runs as long as the dev server does. Set
  `REFLOW_ASK_OLLAMA_IDLE_MINUTES` to stop it after that many minutes with no question reaching the
  model; the next question starts it again. The state is kept on `globalThis`, so a reload of the
  module after an edit reuses the running child.
- **Ownership.** Each spawned server leads a session and process group of its own, which its model
  runners inherit, so nothing the terminal sends reaches it. A small watchdog process owns that
  group (`web/src/lib/ask/ollama-watchdog.ts`, `reflow-ollama-w` in `ps`): it starts the server,
  tells the dev server its PID (the ownership check above uses that PID), and is the only thing
  that signals the group. Only these owned groups are ever signalled. A preexisting server and its
  models are never stopped.
- **Shutdown.** The watchdog stays in the dev server's process group, which is the terminal's job.
  It stops its group when the dev server asks (an idle stop, a failed start); when the dev server
  ends, however it ends (its stdin is a pipe from the server, and it ends with it: `process.exit`,
  a signal, the SIGKILL `next dev` sends 100 ms after Ctrl+C to a server too busy to stop, an OOM
  kill); and when the terminal sends the job SIGINT (Ctrl+C), SIGQUIT (`Ctrl+\`) or SIGHUP (the
  window closes). Stopping is SIGTERM to the group, then SIGKILL after 3 s if the server is still
  running; when the server exits, whatever is left of its group gets SIGKILL. The group's number
  is the server's PID, which cannot be reused before the watchdog reaps the server, and the
  watchdog signals the group only until then (and once in the callback that reaps it, when only
  members still in the group can receive it). The prompt can come back before the 3 s are over;
  the watchdog finishes on its own. If the watchdog itself is SIGKILLed (`kill -9` to the whole
  job), nothing stops the group: `kill -- -N`, with N from `started Ollama pid N`, does.

## Privacy

Each question sends the question and at most 6,000 characters of the document's text (the best
passages for that question, not the whole document) to the provider.

| provider | where it goes |
| --- | --- |
| `ollama` (default) | to the Ollama server at `OLLAMA_HOST` (`localhost:11434` by default). Nothing leaves your machine. If you point `OLLAMA_HOST` at another machine, the passages go there. |
| `anthropic` | to `api.anthropic.com`, under the API terms of the owner of `ANTHROPIC_API_KEY`. The passages leave the machine. Do not use it for documents with personal data. |

The browser never sees a key or a model address. The server logs the model, the time and the first
200 characters of an unusable reply (written as an escaped JSON string, so a crafted document cannot
forge or hide a log line), which are document text and model output; it does not log the question.

## Running the checks

All of these run from `web/`, on ports other than 3000, and stop only the processes they started.

```sh
bun run docs:build resnet fw9 p17 frcp-2025   # the documents ask:e2e reads
bun run docs:build scotus-mahmoud-v-taylor irs-w4-2026 uscis-i9 cdc-firstline-slides-es \
  cdc-antibiotics-trifold census-p60-273 nasa-se-handbook epa-ghg-inventory-2024   # the rest of ask:eval
bun run build                                  # the browser check runs `next start`

bun run ask:e2e                       # browser check against a fake Ollama: 10 scenarios, a table, and the sidebar accordion's
bun run ask:eval                      # retrieval recall over 112 golden questions; fails under the floor
bun run ask:eval -- --bench <slug>    # time, memory and size of loading one document's corpus
bun run ask:eval -- --model           # the same questions through the real model (manual)
bun run ask:ollama                    # the Ollama supervisor and watchdog with real processes, a real `next dev` and a real terminal (about 35 s)
```

- `ask:e2e` starts `scripts/fake-ollama.ts` (a deterministic `/api/chat`) and the app. It drives
  Chromium through the ten scenarios of the design (answer, show on page, show in transcript, the
  shortcuts, a declined question, a made-up quote, the model off, a two-page answer, axe in both
  modes with forced colors and reduced motion, and the existing heading "Show on page"), plus a
  table passage. Screenshots go to `/tmp/reflow-ask-e2e/<time>` (`--out` changes it).
- `ask:ollama` runs the supervisor and its watchdog against a fake `ollama` executable on PATH, with
  real signals and sockets: a child that ignores SIGTERM gets SIGTERM and then SIGKILL after the
  grace (on SIGTERM, `process.exit()` and SIGKILL of the server, and when it was already being
  stopped), a cooperative child runs at nice 10 in a session of its own and leaves on SIGTERM, and
  runner descendants that ignore SIGTERM cannot outlive their server. SIGHUP to the job stops the
  group through the watchdog alone, while the server stays up. It checks port collisions with and
  without `/proc`, and without `/proc/net/tcp6`, plus a pending boot failure through `next dev` that
  returns 503 `model-offline`. On a real terminal (a pty running bash, where `next dev` is typed) it
  closes the terminal, and presses Ctrl+C while the Next server's event loop is blocked past
  `next dev`'s 100 ms deadline; Next, the server, its runner and the watchdog must all be gone.
  A preload blocks Next's default Ollama probe before it opens a socket, so the checks can run
  alongside an existing server on 11434. It needs `bun run docs:build resnet`, chooses an unused web
  port (`--port` overrides it, never 3000), and stops only what it started, by PID. Run it at
  normal niceness: it checks the child's nice value is exactly 10.
- `ask:eval -- --model` needs a model running. It calls the same `ask()` the route calls, so the
  provider, model and prompt are the server's. With the `anthropic` provider it refuses to run
  unless you also pass `--send-to-anthropic`, because it sends passages to the API. It never uses
  `claude -p`. It is not part of any automated suite.

## Measured numbers

The raw output of each run is in `docs/ask-runs/`.

### Browser check (`ask-runs/e2e.txt`)

All 10 scenarios pass, and so does the table passage (a row of a resnet table is the quote and
the outline is the whole table). axe, with the panel open, finds 0 violations in the transcript
and in the original-pages view (WCAG 2.0 and 2.1, A and AA). The outline keeps its border and
the transcript mark keeps its Highlight colors in forced-colors mode. Reduced motion gives no
console errors, and 320 px wide has no horizontal overflow.

Playwright's forced-colors emulation switches the media query but does not recolor the page, so
this proves the rule is there and takes a system color, not how it looks in Windows High Contrast.

First load of `/view/resnet`, measured with `bun run a11y` on a build of the branch point on main
and on a build of this branch (`ask-runs/a11y-resnet-base.txt`, `a11y-resnet-feat.txt`):

| | scripts | first load (gzip) |
| --- | --- | --- |
| main | 156.7 KB | 194.9 KB |
| with Ask | 162.5 KB | 201.0 KB |

That is 6.1 KB more, 3.3 KB of it the lazy Ask chunk, which loads after hydration like the find
bar. The first load is now 1.0 KB over its soft 200 KB target; the check only warns for that. The
HTML transfer (35.5 KB) did not change.

### Retrieval (`ask-runs/eval-retrieval.txt`)

Retrieval is plain BM25 with no embeddings (k1 1.2, b 0.3), so it fails when the question and the
document use different words. 112 golden questions on 12 documents (`GOLDEN_SLUGS` in
`web/scripts/ask-golden.ts`); 107 have an answer and 5 do not. The questions are in four sets, so a
change is never judged only on the questions it was tuned on:

- **tune** (28): the original questions, minus the held-out third.
- **hold** (12): every third original question of each document, picked by position before any tuning.
- **new** (47): questions written afterwards from the documents' own text (the passage the answer is
  in is read from the document, not from what the ranker returns), on these documents and on
  `scotus-mahmoud-v-taylor`, `irs-w4-2026`, `uscis-i9`, `cdc-firstline-slides-es`,
  `cdc-antibiotics-trifold`, `census-p60-273`, `nasa-se-handbook` and `epa-ghg-inventory-2024`.
- **confirm** (20): a last batch written after the list of levers to try was fixed.

| | questions | recall@1 before | recall@1 now | recall@8 before | recall@8 now |
| --- | --- | --- | --- | --- | --- |
| tune | 28 | 13 (46.4%) | 17 (60.7%) | 24 (85.7%) | 27 (96.4%) |
| hold | 12 | 9 (75.0%) | 9 (75.0%) | 11 (91.7%) | 12 (100%) |
| new | 47 | 23 (48.9%) | 28 (59.6%) | 39 (83.0%) | 43 (91.5%) |
| confirm | 20 | 16 (80.0%) | 14 (70.0%) | 20 (100%) | 20 (100%) |
| **all** | **107** | **61 (57.0%)** | **68 (63.6%)** | **94 (87.9%)** | **102 (95.3%)** |

On the 40 questions of the first version of this document (tune and hold together), recall@1 went
from 22 to 26 of 40 (55% to 65%) and recall@8 from 35 to 39 of 40 (87.5% to 97.5%). The floors of
`bun run ask:eval` are 58% at 1 and 90% at 8; the run fails below them.

**What was changed.** One thing: BM25's length normalisation `b` went from 0.75 to 0.3. With 0.75,
a one-line fragment that repeats the question's words (a list item like "Student loan interest
deduction.", the callout "TIP", a numeric table cell with a heading over it) outscored the sentence
that answers it; about half of the misses at rank 1 came from that. The cost of the change is nil: the
index build and a question take the same time (below).

**What was tried and dropped**, each against the state before it, on all four sets
(`ask-runs/levers.txt` has every row): other k1 and b; the weight of trail and lead (0.3, 0.9, lead
x0.5 and x1.5, matches in the context alone worth less); counting the trail and lead in the passage
length; a length floor; stopwords for question filler (many, much, long, kind, get, put, yet); a
Porter stemmer, a half-Porter and a strip of -ed/-ing; "%" read as "percent"; a rerank of the top 30
by bigram match, by best 24-token window or by the share of the question's weight covered; an
answer-type boost (numbers for "how many", time units for "how long"); expanding the question with
the headings of the top hits; on the Python side, giving a nested list item its parent item as
lead-in, merging fragments under 30 characters, and splitting long paragraphs. None passed. The ones
that looked good (the answer-type boost with a heavier lead, +6 at rank 1 of 107) gained only on the
original questions and nothing on `new` or `confirm`; the others moved one to three questions either
way, which on 107 questions is noise. `passages.py` is unchanged, so nothing needs converting again.

**What is left.** 5 of 107 are not in the top 8, and they are not a ranking problem. The question
and the passage share no word that matters: "formula" against an equation (`y = F(x, {Wi}) + x`),
"phone number" against "contact SSA at 800-772-1213", "how long can a deposition last" against "limited
to one day of 7 hours", "become taxable" against "is more than $25,000", and "what is verification"
(388 passages say the word; the definition is in one table cell). Fixing those takes a model that
knows the words mean the same, which is the embedding retriever the design left a seam for
(`Corpus.retrieve`). The misses at rank 1 are in `ask-runs/retrieval-misses.txt`; a third of what is
left at rank 1 is a near-tie between two passages that both say the fact.

### Loading a large document (`ask-runs/bench-maricopa.txt`)

`maricopa-directory`, the largest sample: 61,626 passages, 10.9 MB (10.4 MiB) of `passages.jsonl`,
which took 0.3 s to write.

| | |
| --- | --- |
| index build | about 300 ms (295 to 319 ms in three runs) |
| memory held | 16 to 35 MB of JS heap; the process grew 82 to 139 MB |
| one question | about 1 ms (median 0.9 to 1.5 ms, slowest 1.8 ms) |

### The model gate (`ask-runs/model-*.txt`)

The same 45 questions through the real server path, on a local Ollama, one model per file. For the
40 answerable questions: *found* means the model gave an answer; *validated* means its quote was
found in the document; *right* means a cited passage holds the expected text; *mis-cited* means a
validated answer that cites a different passage than the golden one. Mis-cited is strict: several
of them are a fair answer from another passage (for "which competition did the nets win", a
sentence of the abstract instead of the introduction). *Unverified* means the model said it found
an answer but the quote or a number did not check out, so the reader saw "no answer". Retrieval
put the expected passage in the top 8 for 35 of the 40, so 35 is the most a model can get *right*.

| model | found | validated | right | mis-cited | unverified | declined | error | refused of 5 unanswerable | invented | median per question |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `gemma4:e4b` (default) | 40 | 38 | 32 | 6 | 2 | 0 | 0 | 5 | 0 | 0.8 s |
| `gemma4:12b` | 38 | 38 | 34 | 4 | 0 | 2 | 0 | 5 | 0 | 1.5 s |
| `ornith-1.5:9b` | 37 | 34 | 30 | 4 | 3 | 2 | 1 | 5 | 0 | 2.0 s |
| `qwen3-vl:8b` (stopped after 18 of 45) | 11 of 18 | 10 of 18 | 8 | 2 | 1 | 0 | 7 | not reached | not reached | 35 s |

No model invented an answer for the five questions the document does not answer (`qwen3-vl:8b` was stopped before them). The first
question of each run is slow (up to 40 s for the model to load into memory); after that a question
takes a second or two.

**Recommended default: keep `gemma4:e4b`.** It validates as many answers as `gemma4:12b` (38 of 40),
has half the median time (0.8 s against 1.5 s), and needs about 4 GB less video memory (5.7 GB against 9.9 GB, from the assist
benchmark in `docs/assist.md`). `gemma4:12b` is right on 2 more of 40 and declines 2 that
`gemma4:e4b` answers, which is within the run-to-run noise of a single pass over 40 questions. If
wrong places matter more than speed, `gemma4:12b` is the one to try. The default was not changed.

`qwen3-vl:8b` is not usable here. It reasons for a long time before it replies, so 7 of its first
18 questions failed and the median was 35 s; `docs/assist.md` explains why. I stopped it by hand, so its
row is partial.

**After the retrieval change** (`ask-runs/model-gemma4-e4b-b0.75.txt` and `model-gemma4-e4b-b0.3.txt`):
`gemma4:e4b` on all 107 answerable questions, once with the old ranking (b 0.75) and once with the new
one (b 0.3), same model, same prompt, same documents. Retrieval puts the expected passage in the top 8
for 94 and then 102 of 107.

| | found | validated | right | mis-cited | unverified | declined | refused of 5 unanswerable | invented |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| b 0.75 | 103 | 99 | 88 | 11 | 4 | 4 | 5 | 0 |
| b 0.3 | 104 | 99 | 93 | 6 | 5 | 3 | 5 | 0 |

That is 5 more right answers of 107 (82% to 87%) and 5 fewer from the wrong place, with no answer
invented for the unanswerable questions. The model's own run-to-run noise on a single pass is a few
questions, so read it as the direction the retrieval numbers predict, not as a precise gain.

Model replies vary a little between runs, so one run is a sample, not a guarantee.
