"""What the creator asked the channel package not to name.

A story's twist is often in the creator's own brief ("the test shows him who
had been writing all along: his mother, his school friend"), so the writer
puts it in the description. The app cannot know what the twist is. The
creator can say it: ``keep_back`` in the request is a short list of people or
things, separated by commas ("his mother, Kabir, the call"), that the title,
the written description, the tags and the hashtags of the channel package
must not name. The creator's own lines are never changed.
"""

from __future__ import annotations

import re
from typing import Any, Iterable

MAX_TERMS = 20
# "his mother" and "my mother" are the same person to keep back.
_LEADING_WORDS = frozenset({"his", "her", "my", "the", "a", "an", "their", "our", "your"})
_WORD = re.compile(r"[^\W_]+(?:['\u2019][^\W_]+)*")
_SEPARATORS = re.compile(r"[,;\n]")


def _plain(word: str) -> str:
    """One word as it is compared: no case, no "'s", no plain plural "s"."""
    word = word.casefold().replace("\u2019", "'")
    if word.endswith("'s"):
        word = word[:-2]
    word = word.replace("'", "")
    return word[:-1] if len(word) >= 4 and word.endswith("s") and not word.endswith("ss") else word


def words_of(text: Any) -> list[str]:
    """The words of a text, as they are compared."""
    return [plain for plain in (_plain(match.group(0)) for match in _WORD.finditer(str(text or ""))) if plain]


def parse_terms(value: Any) -> list[str]:
    """The creator's list as terms: trimmed, a leading "his" or "the" dropped, each once, at most twenty."""
    parts: Iterable[Any] = _SEPARATORS.split(value) if isinstance(value, str) else (value or [])
    terms: list[str] = []
    seen: set[tuple[str, ...]] = set()
    for part in parts:
        raw = [match.group(0) for match in _WORD.finditer(str(part or ""))]
        while len(raw) > 1 and raw[0].casefold() in _LEADING_WORDS:
            raw = raw[1:]
        key = tuple(_plain(word) for word in raw)
        if not key or key in seen or len("".join(key)) < 2:
            continue
        seen.add(key)
        terms.append(" ".join(raw))
        if len(terms) == MAX_TERMS:
            break
    return terms


def named_term(text: Any, terms: Iterable[str]) -> str:
    """The first term the text names, as whole words in a row, or "" when it names none."""
    words = words_of(text)
    if not words:
        return ""
    places: dict[str, list[int]] = {}
    for at, word in enumerate(words):
        places.setdefault(word, []).append(at)
    for term in terms:
        key = words_of(term)
        if key and any(words[at:at + len(key)] == key for at in places.get(key[0], ())):
            return term
    return ""
