"""set_lines: a block whose author broke every line keeps its lines (rendered with <br>)."""

from reflow.analyze.blocks import Block, set_lines
from reflow.extract.lines import Line


def _block(texts, x1s, x0=54.0, top=107.0, pitch=13.7, size=12.0):
    return Block([Line(1, (x0, top + pitch * i, x1, top + pitch * i + 17), t, size, True, False,
                       "Arial-BoldMT") for i, (t, x1) in enumerate(zip(texts, x1s))])


def test_a_list_of_drug_names_keeps_one_name_per_line():
    # The pharmacy guideline, p1: a heading line (the widest) over one drug per line.
    texts = ["BIOLOGIC AND IMMUNOLOGICAL AGENTS – INJECTION:", "ACTEMRA® (tocilizumab) IV & SQ",
             "AMJEVITA™ (adalimumab-atto) SQ", "CIMZIA® (certolizumab pegol) SQ",
             "ENBREL® (etanercept) SQ"]
    assert set_lines(_block(texts, [386, 248, 255, 246, 205])) == texts
