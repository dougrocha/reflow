# Corpus fidelity scorecard

Generated 2026-10-19 by `tests/golden/report.py` (all golden pages, quick mode). Regenerate with:

    .venv/bin/python tests/golden/report.py --quick --write docs/corpus-scorecard.md

| document | pages | pass | xfail | fail | xpass | mean recall | mean floor | review err | review warn | convert s | pages/s |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| arxiv | 1 | 4 | 2 | 0 | 0 | 99.5 | 98.0 | 5 | 4 | 9.4 | 1.6 |
| bluejourney-directory* | 7 | 53 | 3 | 0 | 0 | 98.3 | 96.8 | 5 | 9 | 20.2 | 3.6 |
| budget-appendix* | 9 | 53 | 1 | 0 | 0 | 99.0 | 97.5 | 2 | 88 | 95.5 | 0.9 |
| cdc-antibiotics-korean | 1 | 4 | 1 | 0 | 0 | 100.0 | 100.0 | 4 | 0 | 2.3 | 0.9 |
| cdc-antibiotics-trifold | 1 | 6 | 0 | 0 | 0 | 98.9 | 98.5 | 3 | 0 | 2.5 | 0.8 |
| cdc-firstline-slides-es | 1 | 6 | 0 | 0 | 0 | 100.0 | 100.0 | 12 | 4 | 2.8 | 5.0 |
| cdc-hepb-arabic | 1 | 6 | 4 | 0 | 0 | 84.0 | 83.9 | 4 | 0 | 2.7 | 0.7 |
| census-p60-273* | 1 | 5 | 3 | 0 | 0 | 96.5 | 96.0 | 8 | 5 | 25.9 | 1.8 |
| epa-ghg-inventory-2024* | 1 | 4 | 2 | 0 | 0 | 99.0 | 98.5 | 20 | 4 | 15.0 | 3.3 |
| frcp-2025* | 2 | 13 | 1 | 0 | 0 | 95.6 | 95.5 | 2 | 1 | 6.5 | 7.4 |
| fw9 | 4 | 36 | 2 | 0 | 0 | 98.6 | 97.0 | 0 | 2 | 4.7 | 1.3 |
| irs-w4-2026 | 1 | 6 | 3 | 0 | 0 | 100.0 | 100.0 | 0 | 5 | 5.6 | 0.9 |
| maricopa-directory* | 5 | 44 | 0 | 0 | 0 | 97.0 | 95.4 | 3 | 4 | 19.2 | 3.7 |
| naca | 3 | 21 | 1 | 0 | 0 | 100.0 | 96.7 | 13 | 26 | 25.3 | 0.5 |
| nasa-se-handbook* | 1 | 7 | 0 | 0 | 0 | 98.5 | 98.0 | 7 | 1 | 4.1 | 11.9 |
| nchs-bar-chart | 1 | 5 | 2 | 0 | 0 | 100.0 | 100.0 | 2 | 0 | 1.2 | 1.6 |
| p17* | 7 | 68 | 2 | 0 | 0 | 91.9 | 90.5 | 13 | 16 | 54.9 | 1.2 |
| pima-directory* | 6 | 56 | 0 | 0 | 0 | 96.5 | 94.7 | 3 | 10 | 15.5 | 4.7 |
| practitioner-data-form | 4 | 26 | 11 | 0 | 0 | 93.6 | 92.0 | 29 | 0 | 6.4 | 1.9 |
| provider-guide-05-admin | 5 | 39 | 8 | 0 | 0 | 93.8 | 92.0 | 0 | 2 | 2.8 | 5.0 |
| resnet | 10 | 94 | 1 | 0 | 0 | 96.9 | 94.7 | 7 | 7 | 6.1 | 2.0 |
| scan | 1 | 4 | 2 | 0 | 0 | - | 60.0 | 0 | 14 | 28.0 | 0.2 |
| scotus-mahmoud-v-taylor* | 1 | 4 | 2 | 0 | 0 | 96.8 | 96.5 | 10 | 1 | 5.4 | 8.2 |
| uscis-i9 | 3 | 14 | 0 | 0 | 0 | 99.3 | 97.8 | 0 | 0 | 4.3 | 0.9 |

24 documents, 77 golden pages: 578 pass, 51 xfail, 0 fail, 0 xpass

- pages = golden pages tested. mean recall = measured word recall over those pages; mean floor = their min_recall floors. Only pages with a min_recall check count.
- review err / warn = items in the conversion's review.json.
- convert s = summed stage seconds of the conversion; pages/s = pages converted divided by that. "-" for a cache entry made before timing was recorded: run with --reconvert to record it.
- * quick mode: converted from an excerpt, so review counts and speed describe the excerpt, not the whole PDF. Run without --quick for the whole-document figures.
