# The held-out corpus

Every other sample in this repository is both tuning data and test data: the page specs, the
robustness grid and the evals were all written while looking at the same documents. A number
measured on them says how well the converter fits them, not how it does on a document nobody has
seen. This corpus is the documents nobody has seen.

## The rule

No agent opens these files, reads their converted output, or writes specs, rules or fixes
for them. Only a scorer reads them, and an agent reads only the score it prints. A document
an agent has looked at is no longer held out, so it comes off the list.

The owner chooses the documents, or signs off on a list, since an agent that picks them has seen
them.

## The manifest

`MANIFEST.tsv` has one row per document, tab-separated:

| Column | Meaning |
| --- | --- |
| `id` | a short name: lowercase letters, digits and `-` |
| `url` | where the PDF is fetched from |
| `sha256` | the hash of the file, so a changed download is refused |
| `licence` | why the file may be used: a licence, public domain or the source's terms |
| `added` | the date the row was added, `YYYY-MM-DD` |

Lines starting with `#` are comments. The files are not committed. Fetch them into
`samples/heldout/files/` of the main checkout (gitignored, shared by every worktree) with:

```sh
.venv/bin/python scripts/fetch_heldout.py           # every missing file, each hash checked
.venv/bin/python scripts/fetch_heldout.py --list    # each row and whether its file is here
```

The scorer is a separate item (#354 B2). It needs references checked by a person, such as hand
transcripts, before its number can be trusted.
