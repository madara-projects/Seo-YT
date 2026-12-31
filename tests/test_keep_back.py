"""What the creator asked the channel package not to name (analysis.keep_back)."""

import pytest

from win_engine.analysis.keep_back import MAX_TERMS, named_term, parse_terms, words_of


def test_the_list_is_split_trimmed_and_said_once():
    assert parse_terms("his mother, Kabir ,, the call; school friend\nHis Mother") == ["mother", "Kabir", "call", "school friend"]
    assert parse_terms("") == parse_terms(None) == parse_terms(" , ; ") == []
    assert parse_terms(["my mother", "Kabir"]) == ["mother", "Kabir"]


def test_a_leading_small_word_is_dropped_but_never_the_whole_term():
    assert parse_terms("the, a, an") == ["the", "an"]  # "a" alone is one letter
    assert parse_terms("the call, her") == ["call", "her"]
    assert parse_terms("my the call") == ["call"]


def test_at_most_twenty_terms_are_read():
    assert len(parse_terms(", ".join(f"name{number}" for number in range(40)))) == MAX_TERMS


@pytest.mark.parametrize("text, term", [
    ("My mother wrote every morning.", "mother"),
    ("MOTHERS know.", "mother"),
    ("Kabir's photo of the tea stall", "Kabir"),
    ("Kabir\u2019s photo", "Kabir"),
    ("He made the call that night.", "call"),
    ("Two calls came.", "call"),
    ("An old school friend sent a photo.", "school friend"),
    ("Old school friends write back.", "school friend"),
])
def test_a_term_is_found_as_whole_words_whatever_the_case_or_ending(text, term):
    assert named_term(text, ["mother", "Kabir", "call", "school friend"]) == term


@pytest.mark.parametrize("text", [
    "", "Callum called it smothering.", "A friend from school.", "The schools were friendly.", "Kabira sang.",
])
def test_a_longer_word_or_another_order_is_not_the_term(text):
    assert named_term(text, ["mother", "Kabir", "call", "school friend"]) == ""


def test_no_terms_name_nothing_and_words_are_compared_plainly():
    assert named_term("My mother wrote.", []) == ""
    assert words_of("His Mother's letters, and Kabir\u2019s") == ["his", "mother", "letter", "and", "kabir"]
    assert words_of("glass, boss") == ["glass", "boss"]


def test_a_long_text_and_a_full_list_are_read_quickly():
    import time

    text = "the phone stayed dark and nobody wrote " * 3000
    terms = parse_terms(", ".join(f"the phone stayed dark number{number}" for number in range(MAX_TERMS)))
    start = time.perf_counter()
    assert named_term(text, terms) == ""
    assert time.perf_counter() - start < 2
