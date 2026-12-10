"""A block read from a page pickles with the text it has now."""

import pickle

from reflow.analyze.blocks import Block
from reflow.extract.lines import Line


def _line(text: str, top: float) -> Line:
    return Line(1, (10, top, 90, top + 12), text, 12.0, False, False, "Helvetica")


def test_a_block_changed_after_it_was_read_pickles_with_its_current_text():
    lines = [_line("alpha beta", 10), _line("gamma", 24)]
    block = Block(lines=lines)
    assert pickle.loads(pickle.dumps(block)).text == block.text == "alpha beta gamma"
    block.lines.append(lines[0])
    assert pickle.loads(pickle.dumps(block)).text == block.text == "alpha beta alpha beta gamma"
