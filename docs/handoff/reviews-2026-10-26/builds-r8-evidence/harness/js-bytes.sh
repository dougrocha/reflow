#!/bin/bash
# F2: the client JavaScript each page loads (the scripts its HTML names), main against off, raw and
# gzip -9. Chunk names differ between builds, so this compares totals, not files.
declare -A PORT=([main]=3449 [off]=3450)
declare -A DIR=([main]=/tmp/r8-ui/main [off]=/tmp/r8-ui/combined)
printf "%-14s %18s %18s\n" page "main raw/gzip" "off raw/gzip"
for p in / /about /review /docs/fw9 /view/fw9 /inspect/fw9; do
  row="$p"
  for s in main off; do
    srcs=$(curl -s "http://127.0.0.1:${PORT[$s]}$p" | grep -o '/_next/static/[^"]*\.js' | sort -u)
    raw=0; gz=0
    for u in $srcs; do
      f="${DIR[$s]}/web/.next/static/$(printf '%b' "${u#/_next/static/}" | sed 's/%5B/[/g; s/%5D/]/g; s/%28/(/g; s/%29/)/g')"
      [ -f "$f" ] || { echo "missing: $f" >&2; continue; }
      raw=$((raw + $(wc -c < "$f"))); gz=$((gz + $(gzip -9c "$f" | wc -c)))
    done
    row="$row $raw/$gz"
  done
  printf "%-14s %18s %18s\n" $row
done
echo
echo "the provider's code with builds off (chunks naming /api/builds/enabled):"
for f in $(grep -l 'api/builds/enabled' /tmp/r8-ui/combined/web/.next/static/chunks/*.js /tmp/r8-ui/combined/web/.next/static/chunks/app/*.js 2>/dev/null); do
  echo "  $(basename "$f"): $(wc -c < "$f") raw, $(gzip -9c "$f" | wc -c) gzip"
done
