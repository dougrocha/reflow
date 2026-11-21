"""reflow.verify.align and reflow.verify.text: the alignment's guarantees on token lists."""

import random
import time

import pytest

from reflow.verify import text
from reflow.verify.align import align, runs


def words(n: int, seed: int = 1) -> list[str]:
    rng = random.Random(seed)
    return [f"w{rng.randrange(40_000)}" for _ in range(n)]


def unmatched(a):
    return runs(a.s_to_c), runs(a.c_to_s)


def test_identical_streams_match_completely():
    s = words(500)
    a = align(s, list(s))
    assert unmatched(a) == ([], []) and a.s_to_c == list(range(500))


def test_a_deleted_stretch_leaves_one_unmatched_source_run():
    s = words(300)
    a = align(s, s[:100] + s[130:])
    assert unmatched(a) == ([(100, 130)], [])


def test_an_inserted_stretch_leaves_one_unmatched_candidate_run():
    s = words(300)
    extra = ["x1", "x2", "x3", "x4", "x5"]
    a = align(s, s[:50] + extra + s[50:])
    assert unmatched(a) == ([], [(50, 55)])


def test_a_substituted_word_is_a_pair_between_the_same_anchors():
    s = words(300)
    c = list(s)
    c[150] = "changed"
    a = align(s, c)
    assert a.pairs == [(150, 151, 150, 151)]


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


def test_a_dropped_repeat_is_reported_once():
    para = words(40, seed=7)
    head, mid, tail = words(100, seed=2), words(100, seed=3), words(100, seed=4)
    a = align(head + para + mid + para + tail, head + para + mid + tail)
    s_runs, c_runs = unmatched(a)
    assert c_runs == [] and sum(hi - lo for lo, hi in s_runs) == 40


def test_the_same_words_in_another_order_are_matched_not_paired():
    s = words(200)
    c = list(s)
    c[100:104] = [s[103], s[102], s[101], s[100]]
    a = align(s, c)
    assert a.pairs == [] and unmatched(a) == ([], [])


def test_two_long_unrelated_gaps_are_not_cut_into_pieces_by_shared_function_words():
    head, tail = words(60, seed=2), words(60, seed=3)
    one = " ".join(["the", "plan", "covers", "and", "the", "member", "may", "choose", "any", "of",
                    "the", "doctors", "in", "the", "network", "for", "care"] * 2).split()
    two = " ".join(["zebra", "and", "the", "quartz", "of", "the", "jumbo", "in", "the", "vexing",
                    "fox", "or", "an", "hour", "for", "all"] * 2).split()
    a = align(head + one + tail, head + two + tail)
    assert a.pairs == [] and unmatched(a) == ([(60, 60 + len(one))], [(60, 60 + len(two))])


def test_it_is_near_linear():
    s = words(150_000)
    c = list(s)
    for k in range(0, 150_000, 5_000):
        c[k] = f"edit{k}"
    started = time.perf_counter()
    a = align(s, c)
    assert time.perf_counter() - started < 15
    assert len(a.pairs) == 30


def test_normalization_unifies_quotes_dashes_ligatures_and_joins_hyphen_breaks():
    assert text.normalize("‘it’s “fine” — oﬃce  ") == "'it's \"fine\" - office"
    assert text.normalize("inter-\nnational") == "international"
    assert text.normalize("well-\nKnown") == "well- Known"   # a capital after the break is not a join
    assert text.normalize("long­word​") == "longword"
    assert text.normalize("Blue Cross® Shield™") == "Blue Cross Shield"


def test_normalization_keeps_diacritics_and_case():
    assert text.normalize("Díi Kwe’é") == "Díi Kwe'é"


def test_tokens_drop_bullets_and_leaders_but_not_words_with_punctuation():
    assert text.tokens("• Item ........ 5 | $10.50 (see note)") == ["Item", "5", "$10.50", "(see", "note)"]


@pytest.mark.parametrize("a, b, kind", [
    ("Díi", "Dii", "diacritics"), ("Law", "law", "case"), ("a b", "ab", "spacing"),
    ("cost.", "cost", "punctuation"), ("$25", "$35", "numbers"), ("ninety", "thirty", "words"),
    ("Café", "cafe", "diacritics"), ("Café", "CAFE", "diacritics")])
def test_alteration_subkinds(a, b, kind):
    assert text.alter_subkind(a, b) == kind
