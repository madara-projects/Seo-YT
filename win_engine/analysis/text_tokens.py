"""Unicode-aware text helpers shared by every analysis step.

Tamil, Devanagari and most Indic scripts write vowels as combining marks,
which Python's ``\\w`` does not match. Splitting on them tears words apart,
so the word pattern here adds every combining mark to ``\\w``.
"""

from __future__ import annotations

import re
import unicodedata
from functools import lru_cache
from typing import Any

# Zero-width non-joiner and joiner (U+200C, U+200D) select conjunct forms
# inside Indic words, such as a half form of "क्ष"; they belong to the word.
JOINERS = chr(0x200C) + chr(0x200D)


def _is_symbol_mark(code: int) -> bool:
    # Emoji variation selectors and the marks that decorate symbols (keycaps)
    # are category M but never part of a word: U+FE0F after a heart emoji
    # turned "Love" into a different word.
    return 0x20D0 <= code <= 0x20FF or 0xFE00 <= code <= 0xFE0F or 0xE0100 <= code <= 0xE01EF


def is_word_character(char: str) -> bool:
    """A letter, digit, vowel sign or joiner of any script."""

    return char in JOINERS or (
        unicodedata.category(char)[0] in "LMN" and not _is_symbol_mark(ord(char))
    )


def _combining_mark_class() -> str:
    ranges: list[tuple[int, int]] = []
    for code in range(0x10000):
        if unicodedata.category(chr(code))[0] == "M" and not _is_symbol_mark(code):
            if ranges and ranges[-1][1] == code - 1:
                ranges[-1] = (ranges[-1][0], code)
            else:
                ranges.append((code, code))
    return "".join(
        f"\\u{start:04x}" if start == end else f"\\u{start:04x}-\\u{end:04x}" for start, end in ranges
    )


_MARKS = _combining_mark_class()
_LETTER = rf"[\w{_MARKS}]"
# A joiner counts only between letters, so emoji ZWJ sequences stay non-words.
_WORD = rf"{_LETTER}+(?:[{JOINERS}]+{_LETTER}+)*"
_WORD_RE = re.compile(rf"{_WORD}(?:['’]{_WORD})?")
# A run of joiners without a letter on one side; a run is judged whole.
_STRAY_JOINERS_RE = re.compile(
    rf"(?<![\w{_MARKS}{JOINERS}])[{JOINERS}]+|[{JOINERS}]+(?![\w{_MARKS}{JOINERS}])"
)


def strip_stray_joiners(text: str) -> str:
    """Drop joiners that do not sit between two letters."""

    return _STRAY_JOINERS_RE.sub("", text)


# ASCII control characters other than newline and tab: what the slow path drops from ASCII text.
_ASCII_CONTROL_RE = re.compile(r"[\x00-\x08\x0b-\x1f\x7f]")


def _normalize_text(text: str) -> str:
    # ASCII is already NFKC and has no joiners or format characters, so only
    # control characters can change it: most English copy returns here.
    if text.isascii():
        return (_ASCII_CONTROL_RE.sub("", text) if _ASCII_CONTROL_RE.search(text) else text).strip()
    text = unicodedata.normalize("NFKC", text)
    return "".join(
        char for char in text
        if char in "\n\t" or char in JOINERS or not unicodedata.category(char).startswith("C")
    ).strip()


# The quality gate normalises the same script, brief fields and titles
# hundreds of times in one call (57% of its time when measured). The result
# depends on the text alone, so it is remembered. Bounded: 2,048 texts.
_normalize_cached = lru_cache(maxsize=2048)(_normalize_text)


def normalize_unicode(value: Any) -> str:
    """Return stable printable Unicode without invisible control characters."""

    if type(value) is str:
        return _normalize_cached(value)
    return _normalize_text(str(value or ""))


@lru_cache(maxsize=2048)
def _words_of(text: str, min_length: int) -> tuple[str, ...]:
    return tuple(
        token.casefold()
        for token in _WORD_RE.findall(text)
        if len(token.replace("_", "")) >= min_length
    )


def unicode_words(value: Any, *, min_length: int = 2) -> list[str]:
    """Casefolded words of at least `min_length` characters, from every script."""

    # The same script is split into words for every title of a package, so
    # the split is remembered; each caller still gets a list of its own.
    return list(_words_of(normalize_unicode(value), min_length))


def word_spans(text: str) -> list[tuple[str, int, int]]:
    """(casefolded word, start, end) of each word in ``text``, read as unicode_words reads it.

    The positions index ``text`` itself, so pass it already normalized.
    """

    return [
        (match.group(0).casefold(), match.start(), match.end())
        for match in _WORD_RE.finditer(text) if match.group(0).replace("_", "")
    ]


# A hashtag runs to the next space or punctuation. \w would stop at a Tamil vowel sign.
_HASHTAG_RE = re.compile(
    r"(?<![\w&])#([^\s#.,;:!?()\[\]{}\"'<>|/\\@&=*\u2026\u201c\u201d\u2018\u2019\u2013\u2014\u2022]+)"
)
_LINK_RE = re.compile(r"(?:https?://|www\.)\S+", re.IGNORECASE)


def written_hashtags(*texts: Any) -> list[str]:
    """Every hashtag written in the texts, in order, repeats included, "#" kept.

    A link's "#fragment" and a bare "#1" are not hashtags. This is the one
    count behind YouTube's "more than 60 hashtags and all are ignored" rule:
    the pre-upload gate and the public video check both use it, so a package
    is never over the limit in one and under it in the other.
    """

    found: list[str] = []
    for text in texts:
        without_links = _LINK_RE.sub(" ", str(text or ""))
        found.extend(f"#{tag}" for tag in _HASHTAG_RE.findall(without_links) if any(char.isalpha() for char in tag))
    return found
