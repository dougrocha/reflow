"""reflow.verify.align and reflow.verify.text: the alignment's guarantees on token lists."""

import random

from reflow.verify.align import align, runs


def words(n: int, seed: int = 1) -> list[str]:
    rng = random.Random(seed)
    return [f"w{rng.randrange(40_000)}" for _ in range(n)]


def unmatched(a):
    return runs(a.s_to_c), runs(a.c_to_s)


def test_a_deleted_stretch_leaves_one_unmatched_source_run():
    s = words(300)
    a = align(s, s[:100] + s[130:])
    assert unmatched(a) == ([(100, 130)], [])


def test_moved_blocks_still_match_in_any_order():
    s = words(600)
    c = s[300:] + s[:300]
    a = align(s, c)
    assert unmatched(a) == ([], [])
    assert a.s_to_c[0] == 300 and a.s_to_c[300] == 0


def test_a_repeated_paragraph_pairs_with_the_repeat_beside_it():
    para = words(40, seed=7)
    s = words(100, seed=2) + para + words(100, seed=3) + para + words(100, seed=4)
    a = align(s, list(s))
    assert a.s_to_c == list(range(len(s)))


