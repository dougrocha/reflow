#!/bin/bash
# F2: the same production build with builds off and on, against main. For each page: status,
# Cache-Control, x-nextjs-cache, raw bytes, gzip bytes on the wire, and what of the builds the HTML
# names. Then the gated routes and the probe. Servers: serve.sh main 3449, off 3450, on 3451.
set -u
declare -A PORT=([main]=3449 [off]=3450 [on]=3451)
pages=(/ /about /review /docs/fw9 /docs/resnet /docs/p17 /view/fw9 /inspect/fw9)
printf "%-6s %-14s %-4s %-45s %-6s %8s %8s  %s\n" server page code cache-control x-cache raw gzip "builds names in HTML"
for s in main off on; do
  for p in "${pages[@]}"; do
    url="http://127.0.0.1:${PORT[$s]}$p"
    curl -s -o /dev/null "$url" # warm: the first request after start may regenerate
    h=$(curl -s -D - -o /tmp/r8-ui/page.html "$url")
    code=$(echo "$h" | head -1 | awk '{print $2}')
    cc=$(echo "$h" | grep -i '^cache-control:' | cut -d' ' -f2- | tr -d '\r')
    xc=$(echo "$h" | grep -i '^x-nextjs-cache:' | cut -d' ' -f2- | tr -d '\r')
    gz=$(curl -s -H 'accept-encoding: gzip' "$url" | wc -c)
    names=$(grep -o 'BuildsProvider\|RenderedGenerations\|EnableBuilds\|BuildsSwitch\|Build status\|x-reflow-builds' /tmp/r8-ui/page.html | sort | uniq -c | awk '{printf "%s×%s ", $2, $1}')
    printf "%-6s %-14s %-4s %-45s %-6s %8s %8s  %s\n" "$s" "$p" "$code" "${cc:--}" "${xc:--}" "$(wc -c < /tmp/r8-ui/page.html)" "$gz" "${names:--}"
  done
done
echo
echo "gated routes and the probe (status, then body):"
for s in off on; do
  for r in "GET /builds" "GET /builds/x" "GET /api/builds" "POST /api/builds" "POST /api/builds/0000000aa-deadbeef/cancel" "GET /api/builds/enabled"; do
    m=${r%% *}; u=${r#* }
    out=$(curl -s -X "$m" -H 'content-type: application/json' -H 'sec-fetch-site: same-origin' -d '{"slug":"zzz"}' -o /tmp/r8-ui/body -w "%{http_code}" "http://127.0.0.1:${PORT[$s]}$u")
    [ "$m" = GET ] && out=$(curl -s -o /tmp/r8-ui/body -w "%{http_code}" "http://127.0.0.1:${PORT[$s]}$u")
    body=$(head -c 80 /tmp/r8-ui/body | tr '\n' ' ')
    [ "$u" = /builds ] || [ "$u" = /builds/x ] && body=$(grep -o '<title>[^<]*</title>' /tmp/r8-ui/body | head -1)
    printf "%-4s %-48s %s  %s\n" "$s" "$r" "$out" "$body"
  done
done
