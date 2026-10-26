#!/usr/bin/env python3
"""Make a mutant copy of the exported tree and apply one exact text substitution (fails if not found once)."""
import shutil, sys, pathlib
name, rel, old, new = sys.argv[1:5]
src = pathlib.Path("/tmp/ollama-r5/tree")
dst = pathlib.Path("/tmp/ollama-r5/mut") / name
if dst.exists():
    shutil.rmtree(dst)
shutil.copytree(src, dst, symlinks=True, ignore=shutil.ignore_patterns(".next"))
f = dst / rel
text = f.read_text()
old = old.encode().decode("unicode_escape"); new = new.encode().decode("unicode_escape")
if text.count(old) != 1:
    sys.exit(f"{name}: expected exactly one match, found {text.count(old)}")
f.write_text(text.replace(old, new))
print(f"{name}: mutated {rel}")
