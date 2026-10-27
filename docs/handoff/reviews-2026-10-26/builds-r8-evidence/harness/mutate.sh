#!/bin/bash
# mutate.sh <name> <file> <python expression on s>: applies one mutation to a file of the scratch copy
# made by guard-mutations.sh (run from its web/ folder), runs the four test files of the r8 and r9 changes,
# prints the number of failures and the failing tests, and restores the file.
name=$1 file=$2 expr=$3
cp "$file" "$file.orig"
python3 - "$file" "$expr" <<'PY'
import sys, re
p, expr = sys.argv[1], sys.argv[2]
s = open(p).read()
new = eval(expr)
assert new != s, "mutation changed nothing"
open(p, "w").write(new)
PY
[ $? -eq 0 ] || { mv "$file.orig" "$file"; echo "$name: MUTATION NOT APPLIED"; exit 1; }
out=$( (ulimit -v 6000000; timeout 200 nice -n 19 bun test src/lib/docs-data.test.ts src/lib/builds/api.test.ts src/lib/builds/view.test.ts src/lib/builds/system.test.ts 2>&1) )
mv "$file.orig" "$file"
fails=$(echo "$out" | grep -E "^ *[0-9]+ fail" | head -1)
echo "$name: $fails"
echo "$out" | grep -E "^\(fail\)" | sed 's/ \[[0-9.]*ms\]//' | head -4 | sed 's/^/    /'
