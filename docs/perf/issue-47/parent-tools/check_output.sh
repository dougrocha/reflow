#!/bin/sh
# The twelve documents of round 1, at -j 1 and -j 8, base against a source tree.
# usage: check_output.sh BASE_SRC SRC OUTDIR
exec /home/doug/dev/work/reflow/.venv/bin/python scripts/compare_conversions.py "$1" "$2" "$3" 1,8 \
  p17 fw9 corpus/uscis-i9 corpus/irs-w4-2026 corpus/census-p60-273 corpus/nchs-bar-chart \
  corpus/cdc-hepb-arabic corpus/scotus-mahmoud-v-taylor azblue/practitioner-data-form resnet arxiv \
  corpus/cdc-antibiotics-trifold
