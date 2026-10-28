# Ask this document

The viewer's sidebar has an **Ask a question** item. A reader types a question; the server finds
the passages of the document that share its words, asks a model to read them, and checks the
answer against the document before showing anything. The reader gets the document's own words (the
quote), its page and section, and the place highlighted on the page image or in the transcript.
Under the quote is a short summary written by the model, labelled with the model's name.

The model never sees node ids, pages or boxes, and the browser never talks to a model. Everything
happens in one server route, `POST /api/ask/<slug>` (`web/src/app/api/ask/[slug]/route.ts`, with
the logic in `web/src/lib/ask/`). Nothing here calls `claude -p` or Claude Code.

## What the reader sees

- The sidebar is an accordion of **Table of contents** and **Ask a question**; the download and
  print buttons stay outside both. Either item, or both, can be open. The table of contents starts
  open and Ask closed, and the choice is kept for the tab (`sessionStorage`). On a narrow screen the
  same accordion is in the Contents sheet. The Ask code loads when the item is first opened.
- **Alt+Shift+A** opens the Ask item if it is collapsed and focuses the question box. Enter sends.
- On an answer, focus moves to the answer panel: the quote, its page and section, "Summary by
  <model>", and per quote **Show on page** and **Show in transcript**. "Back to answer" returns
  from the highlight; **Alt+Shift+R** returns to the answer from anywhere.
- While a question is in flight, Submit stays focusable (`aria-disabled`), a new question replaces
  the one in flight, and Escape cancels it ("Question cancelled."). Otherwise Escape clears the box
  and a second Escape collapses the item and focuses its header. An answer that arrives while the
  item is collapsed opens it.
- If "Show in transcript" cannot mark the passage (its page did not load, or has no such block), the
  reader hears "Could not find the passage in the transcript." and, when the page has an image, the
  viewer shows the passage on the page instead.
- When the document does not say, the panel says "No answer found" with one sentence of why. When
  the model is off, it says the assistant is not running and Find still works.
- The item appears only on documents that have a `passages.jsonl`.

What the reader can trust is the quote and the place. The summary is the model's wording.

## How a question is answered

1. The server loads `<data root>/<slug>/passages.jsonl` on first use into an in-memory BM25 index
   (k1 1.2, b 0.3; at most two documents are kept, least recently used first out). A document
   converted again while the server runs is reloaded on the next question.
2. It takes the best 8 passages for the question. If no word of the question is in the document,
   the answer is "no answer" and the model is not called.
3. It sends the question and those passages (at most 6,000 characters in all, a long passage cut to
   a 900-character window) to the model and asks for JSON: quotes copied from named passages, then
   `found` and `answer`.
4. A quote is accepted only if it is found in the passage it names (or another offered one); the
   quote shown is the document's slice, at most 240 characters, never the model's string. A number
   in the summary (digits of any script are read as ASCII) that is in none of the cited passages,
   their page numbers, section trails or lead-ins, or the question, is refused. A summary over 600
   characters is refused; bidi and other control characters are stripped from it. Anything that
   does not check out is "no answer", not a shaky answer.

Text a model transcribed during conversion (`reflow convert --assist local`: AI-drafted and not
reviewed) is not indexed, so a quote is always the document's own words
(`src/reflow/render/passages.py`).

Limits, per server process: one model call at a time and at most 2 waiting (a call waits at most
130 s, then the reader is told the server is busy); 20 questions a minute; a model timeout of
120 s; a cache of the last 200 answers, and identical questions in flight share one call. A
question is at most 300 characters and a request body at most 8,000 bytes (refused as it streams
in). Every well-formed request is charged to the minute's budget before the document is searched,
so a question with no matching word counts too; one answered from the cache, or from another
caller's identical question, gives its charge back.

## Operator setup

The provider is server configuration only. Readers never pick a model or bring a key.

```sh
cd web
# 1. Convert the documents, so each one has .reflow/<slug>/passages.jsonl
bun run docs:build resnet fw9

# 2. Local model (the default). Nothing leaves the machine.
ollama serve              # or the system service
ollama pull gemma4:e4b
bun run build && bun run start -p 3417       # never port 3000

# Or the Anthropic API with your own key, in the server environment
REFLOW_ASK_PROVIDER=anthropic ANTHROPIC_API_KEY=sk-... bun run start -p 3417
```

Server environment variables (`web/src/lib/ask/config.ts`, `ollama-supervisor.ts`):

| variable | default | meaning |
| --- | --- | --- |
| `REFLOW_ASK_PROVIDER` | `ollama` | `ollama` or `anthropic` |
| `REFLOW_ASK_MODEL` | `gemma4:e4b` / `claude-haiku-5-5` | model id for the chosen provider |
| `REFLOW_ASK_OLLAMA` | unset | `auto` starts Ollama at server boot outside development; `off` never does (see below) |
| `REFLOW_ASK_OLLAMA_IDLE_MINUTES` | unset | stop the Ollama the app started after this many minutes with no question; unset means it runs until the server exits |
| `OLLAMA_HOST` | `localhost:11434` | normalised the same way as the Python assist does |
| `ANTHROPIC_API_KEY` | none | required for `anthropic`; without it readers see "questions are not set up" |
| `REFLOW_DATA_ROOT` | `web/.reflow` | where the converted documents are |

The Anthropic call is a plain HTTPS request with your key; no SDK is installed for it.

What the route does and does not protect:

- The 20-a-minute budget, the queue and the one-call limit are **per server process**, not per
  client. One client can use all of it, and others then see "busy".
- A request without a `Sec-Fetch-Site` header (curl, scripts) is accepted; the same-origin check
  only stops browsers.
- With `anthropic`, **anyone who can reach the route spends your API key**, up to the budget. If
  the route is public, put your own authentication or rate limit in front of it.

When something is wrong the reader gets a short sentence and the server log (`[ask] ...`) gets the
detail: `ollama serve`, `ollama pull <model>`, the missing variable, or "convert the document
again". A document without `passages.jsonl` has no Ask item, and its route answers "not prepared
for questions". A page loaded before the document was converted again gets "reload the page to
ask".

### Ollama started with the server

Under `next dev`, or with `REFLOW_ASK_OLLAMA=auto`, the `ollama` provider starts Ollama when the
Next server boots, so it is up before the first question (`web/src/instrumentation.ts` calls it;
`web/src/lib/ask/ollama-supervisor.ts` does the work). Boot does not wait for it. Otherwise the
operator runs Ollama. `REFLOW_ASK_OLLAMA=off` turns it off everywhere, and it never applies to
`anthropic`.

- **Reuse first.** If `OLLAMA_HOST` is set, that server is used and nothing is started. Otherwise,
  if `localhost:11434` answers `GET /api/version`, it is used. The boot log says
  `[ask] using Ollama at <host>`.
- **Start.** Only when nothing answers, it runs `nice -n 10 ollama serve` on
  `OLLAMA_HOST=127.0.0.1:<free port>`. The server is used only once the child itself holds a
  listening socket on that port (read from `/proc/<pid>/fd` and `/proc/net/tcp`) and answers
  `GET /api/version`. This needs Linux; elsewhere run `ollama serve` yourself or set `OLLAMA_HOST`.
  A child that loses its port to another process is replaced on a new port, up to 3 spawns within
  20 s. The log says `[ask] started Ollama pid N on 127.0.0.1:PORT`. A question that arrives first
  waits for the same start ("Still working. The model may be starting up." after 8 s).
- **Failure.** If `ollama` is not on `PATH`, or the server exits or does not answer within 20 s, the
  log has the reason and Ollama's last lines of output, and a question gets "not running right
  now" (HTTP 503, `model-offline`). A child that dies later is restarted by the next question.
- **The model** is not pulled for you; a missing model is "not running right now", and the log says
  ``run `ollama pull <model>` ``.
- **Lifetime.** The child runs as long as the server, or until `REFLOW_ASK_OLLAMA_IDLE_MINUTES`
  pass with no question; the next question starts it again. The state is on `globalThis`, so a
  module reload after an edit reuses the running child.
- **Ownership and shutdown.** Each spawned server leads its own session and process group, which
  its model runners inherit. A small watchdog (`web/src/lib/ask/ollama-watchdog.ts`,
  `reflow-ollama-w` in `ps`) starts it and is the only thing that signals that group; a server
  that was already running is never stopped. The watchdog stays in the dev server's process group
  and stops its group when the dev server asks (idle stop, failed start), when the dev server ends
  however it ends (its stdin is a pipe from the server), and on SIGINT, SIGQUIT or SIGHUP to the
  terminal's job. Stopping is SIGTERM to the group, then SIGKILL after 3 s. If the watchdog itself
  is SIGKILLed, stop the group with `kill -- -N`, N from `started Ollama pid N`.

## Privacy

Each question sends the question and at most 6,000 characters of the document's text (the best
passages for that question, not the whole document) to the provider.

| provider | where it goes |
| --- | --- |
| `ollama` (default) | the Ollama server at `OLLAMA_HOST` (`localhost:11434` by default). Nothing leaves the machine unless `OLLAMA_HOST` points at another one. |
| `anthropic` | `api.anthropic.com`, under the API terms of the owner of `ANTHROPIC_API_KEY`. Do not use it for documents with personal data. |

The browser never sees a key or a model address. The server logs the model, the time and the first
200 characters of an unusable reply (as an escaped JSON string, so a crafted document cannot forge
a log line); it does not log the question.

## Running the checks

From `web/`, on ports other than 3000. Each stops only the processes it started.

```sh
bun run docs:build resnet fw9 p17 frcp-2025   # the documents ask:e2e reads
bun run docs:build scotus-mahmoud-v-taylor irs-w4-2026 uscis-i9 cdc-firstline-slides-es \
  cdc-antibiotics-trifold census-p60-273 nasa-se-handbook epa-ghg-inventory-2024   # the rest of ask:eval
bun run build                         # ask:e2e runs `next start`

bun test src/lib/ask                  # unit tests
bun run ask:e2e                       # browser check against a fake Ollama
bun run ask:eval                      # retrieval recall over the golden questions; fails under the floors
bun run ask:eval -- --bench <slug>    # time, memory and size of loading one document's corpus
bun run ask:eval -- --model           # the golden questions through the real model (manual)
bun run ask:ollama                    # the Ollama supervisor and watchdog with real processes (about 35 s)
```

- `ask:e2e` (`scripts/ask-e2e.ts`) starts `scripts/fake-ollama.ts` (a deterministic `/api/chat`)
  and `next start`, then drives Chromium through about 25 scenarios: an answer, show on page, show
  in transcript, the shortcuts, a declined question, a made-up quote, the model off, a two-page
  answer, a table passage, axe in both view modes with forced colors and reduced motion, the
  heading "Show on page", cancelling a question in flight, and the sidebar accordion (keyboard and
  mouse, the state kept over a reload, the 320 px sheet, resizing). Screenshots go to
  `/tmp/reflow-ask-e2e/<time>` (`--out` changes it). Playwright's forced-colors emulation switches
  the media query but does not recolor the page, so it proves the rules exist, not how they look in
  Windows High Contrast.
- `ask:ollama` (`scripts/ask-ollama-real.ts`) runs the supervisor and watchdog against a fake
  `ollama` on `PATH`, with real signals and sockets: SIGTERM then SIGKILL for a child that ignores
  SIGTERM, nice 10 and a session of its own, runners that cannot outlive their server, port
  collisions with and without `/proc` and `/proc/net/tcp6`, a boot failure through `next dev` that
  returns 503 `model-offline`, and, on a real terminal (a pty running bash), closing the terminal
  and pressing Ctrl+C while the server's event loop is blocked. It needs
  `bun run docs:build resnet`, picks an unused port (`--port` overrides it, never 3000), and can run
  next to an existing Ollama on 11434. Run it at normal niceness: it checks the child's nice value
  is exactly 10.
- `ask:eval -- --model` calls the same `ask()` the route calls, so the provider, model and prompt
  are the server's. With `anthropic` it refuses to run unless you also pass
  `--send-to-anthropic`. It is not part of any automated suite.

## Measured numbers

All measured on 2026-10-23. Model replies vary a little between runs, so one run is a sample.

### Retrieval

Retrieval is plain BM25 with no embeddings, so it fails when the question and the document use
different words. The golden set (`web/scripts/ask-golden.ts`, documents in `GOLDEN_SLUGS`) has 112
questions on 12 documents: 107 with an answer and 5 without. They are in four sets, so a change is
never judged only on the questions it was tuned on: **tune** (28, the original questions minus a
held-out third), **hold** (12, every third original question, set aside before any tuning),
**new** (47, written later from the documents' text) and **confirm** (20, written last).

| | questions | recall@1 | recall@8 |
| --- | --- | --- | --- |
| tune | 28 | 17 (60.7%) | 27 (96.4%) |
| hold | 12 | 9 (75.0%) | 12 (100%) |
| new | 47 | 28 (59.6%) | 43 (91.5%) |
| confirm | 20 | 14 (70.0%) | 20 (100%) |
| **all** | **107** | **68 (63.6%)** | **102 (95.3%)** |

`bun run ask:eval` fails under 58% at 1 or 90% at 8.

`b` is 0.3, not the textbook 0.75: with 0.75 a one-line fragment that repeats the question's words
(a list item, a callout, a table cell under a heading) outscored the sentence that answers it, and
recall@1 was 61 of 107. Tried and not adopted, because none gained on the `new` and `confirm` sets:
other k1 and b values, other weights for the section trail and lead-in, stopwords for question
filler, stemming, reading "%" as "percent", reranking the top 30 (bigrams, best window, coverage),
an answer-type boost, expanding the question with the top hits' headings, and changes to how
`passages.py` cuts passages.

The 5 answerable questions not in the top 8 share no meaningful word with their passage
("formula" against an equation, "phone number" against "contact SSA at 800-772-1213", "how long
can a deposition last" against "limited to one day of 7 hours", "become taxable" against "is more
than $25,000", and "what is verification" defined in one table cell of a document where 388
passages use the word). Fixing those needs a retriever that knows synonyms; `Corpus.retrieve` is
the seam for one.

### Loading a large document

`maricopa-directory`, the largest sample: 61,626 passages, 10.9 MB of `passages.jsonl`. The index
builds in about 300 ms and holds 16 to 35 MB of JS heap (the process grew 82 to 139 MB). A question
takes about 1 ms.

### The model

45 questions (40 answerable) through the real server path on a local Ollama. *Validated*: the
quote was found in the document. *Right*: a cited passage holds the expected text. *Mis-cited*: a
validated answer citing a different passage than the golden one, often still a fair answer.
*Unverified*: the model claimed an answer but the quote or a number did not check out, so the
reader saw "no answer". Retrieval put the expected passage in the top 8 for 35 of the 40.

| model | found | validated | right | mis-cited | unverified | declined | refused of 5 unanswerable | median per question |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `gemma4:e4b` (default) | 40 | 38 | 32 | 6 | 2 | 0 | 5 | 0.8 s |
| `gemma4:12b` | 38 | 38 | 34 | 4 | 0 | 2 | 5 | 1.5 s |
| `ornith-1.5:9b` | 37 | 34 | 30 | 4 | 3 | 2 | 5 | 2.0 s |

No model invented an answer to an unanswerable question. The first question of a run is slow (up
to 40 s while the model loads); after that a question takes a second or two.

`gemma4:e4b` stays the default: it validates as many answers as `gemma4:12b`, at half the median
time and about 4 GB less video memory (5.7 GB against 9.9 GB, see `docs/assist.md`). If wrong
places matter more than speed, try `gemma4:12b`. `qwen3-vl:8b` is not usable here: it reasons at
length before replying, so 7 of its first 18 questions failed and the median was 35 s.

On all 107 answerable questions with the current retrieval, `gemma4:e4b` found 104, validated 99,
was right on 93 (87%), mis-cited 6, was unverified on 5 and declined 3, and refused all 5
unanswerable questions.

### First-load cost

Ask adds 6.1 KB gzip to the first load of `/view/resnet` (`bun run a11y`), 3.3 KB of it the lazy
Ask chunk, which loads after hydration.
