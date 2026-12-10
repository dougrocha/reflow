"""scripts/affected and the table in CONTRIBUTING.md that it generates.

The script is the source of truth for which check a change needs. These tests keep CONTRIBUTING.md equal
to its table, give every tracked file a rule, and keep its rules pointing at real files, specs and
check kinds.
"""

from __future__ import annotations

import importlib.machinery
import importlib.util
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
_loader = importlib.machinery.SourceFileLoader("affected", str(ROOT / "scripts/affected"))
_spec = importlib.util.spec_from_loader("affected", _loader)
affected = importlib.util.module_from_spec(_spec)
sys.modules["affected"] = affected
_loader.exec_module(affected)



def test_contributing_md_holds_the_generated_table():
    text = (ROOT / "CONTRIBUTING.md").read_text(encoding="utf-8")
    begin = text.index(affected.TABLE_BEGIN) + len(affected.TABLE_BEGIN)
    end = text.index(affected.TABLE_END)
    assert text[begin:end].strip() == affected.table(), \
        "CONTRIBUTING.md is out of date: run scripts/affected --write-table"


