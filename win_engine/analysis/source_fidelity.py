"""Deterministic checks that copy means what the creator's source says.

Word overlap cannot see meaning. A script that says New York's subway *could*
flood "on a perfectly sunny day" also contains "traffic lights go dark", so a
bag-of-words test passes the title "... Could Flood After Dark", and a script
that calls its snow imaginary shares every word with "It snowed in Chennai".
These checks read phrases and senses instead:

- ``hypothetical_stated_as_fact``: the source is a "what if"; the copy states
  the imagined event as fact, with no "what if", "could", "imagine" or "?".
- ``setting_contradicts_source``: the copy gives a time of day, weather or
  season the source denies or states the opposite of.
- ``number_not_in_source``: a number the source never gives ("ninety million"
  against "thirteen million"; "13 million" equals "thirteen million").
- ``restricted_claim``: the copy does what ``claim_restrictions`` forbids,
  where that can be read (a duration after "do not give hours or days").
- ``breaking_news_framing``: "breaking", "just happened", "last night" on a
  source that reports no such thing.

Everything here is pure, local and fast: the quality gate calls it for every
candidate title on every gate call. The rules are built to stay silent when
unsure (the model review, ``llm.fidelity_judge``, is the second reader), and
they read English only: for other languages they return nothing rather than
guess.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from functools import lru_cache
from typing import Any, Iterable

from win_engine.analysis.source_cues import is_negator, length_seconds, source_quote, timestamp_line
from win_engine.analysis.text_tokens import normalize_unicode

FIDELITY_CODES = (
    "hypothetical_stated_as_fact",
    "setting_contradicts_source",
    "number_not_in_source",
    "restricted_claim",
    "breaking_news_framing",
)
# One plain sentence per code, written for the creator who reads the result.
FIDELITY_MESSAGES = {
    "hypothetical_stated_as_fact": (
        "The script is a what-if, but this states the imagined event as if it happened. "
        "Say it is hypothetical: what if, imagine, could, or a question."
    ),
    "setting_contradicts_source": "This gives a time of day, weather or season that the script contradicts.",
    "number_not_in_source": "This states a number the script never gives.",
    "restricted_claim": "This does what the creator's claim restrictions forbid.",
    "breaking_news_framing": "This is framed as fresh news (breaking, just happened, last night), which the script is not.",
}
# The fields a claim may rest on (GATE_V3_PLAN 3.1). The scene, the audience,
# the thumbnail idea and the tags describe the video; they state no facts.
CLAIM_SOURCE_FIELDS = ("exact_quote", "on_screen_text", "unique_angle", "viewer_promise", "factual_claims", "proof")

_MARKS = str.maketrans({"’": "'", "‘": "'", "“": '"', "”": '"', "‐": "-", "‑": "-", "–": "-", "—": "-"})
_WORD_RE = re.compile(r"[a-z]+(?:'[a-z]+)?|\d[\d,]*(?:\.\d+)?")
_SENTENCE_SPLIT_RE = re.compile(r"(?<=[.!?;])\s+|\n+")
_CLAUSE_SPLIT_RE = re.compile(r",?\s+(?:because|but|while|since|so that)\s+|;\s+")


def _flat(value: Any) -> str:
    """Casefolded text with straight marks, so "isn’t" is "isn't" and "–" is "-"."""

    return re.sub(r"[ \t]+", " ", normalize_unicode(value).translate(_MARKS)).casefold()


def _field_text(value: Any) -> str:
    if isinstance(value, (list, tuple, set)):
        return ". ".join(str(item) for item in value if str(item or "").strip())
    return str(value or "")


def claim_source_text(script: Any, brief: dict[str, Any] | None) -> str:
    """Everything a claim in the copy may rest on, as one text.

    The script (and the brief's own copy of it), the exact quote, the
    on-screen text, the unique angle, the viewer promise, the stated facts
    and the proof. Not the visuals, the audience, the thumbnail idea or tags.
    """

    data = brief if isinstance(brief, dict) else {}
    parts = [_field_text(script)]
    content = _field_text(data.get("content"))
    if content and normalize_unicode(content) != normalize_unicode(parts[0]):
        parts.append(content)
    parts.extend(_field_text(data.get(name)) for name in CLAIM_SOURCE_FIELDS)
    return "\n".join(part.strip() for part in parts if part and part.strip())


def _is_english(text: str) -> bool:
    """Mostly Latin letters. Tamil, Hindi and other scripts are not judged here."""

    letters = [char for char in text if char.isalpha()]
    return bool(letters) and sum(1 for char in letters if char.isascii()) / len(letters) >= 0.85


def _sentences(text: str) -> list[str]:
    return [part.strip() for part in _SENTENCE_SPLIT_RE.split(text) if part and part.strip()]


def _words(text: str) -> list[str]:
    return _WORD_RE.findall(text)


# ---------------------------------------------------------------------------
# Word roots. Enough to match "flooding", "floods" and "flooded", or "snow"
# and "snowy", without a dictionary.

_STOP_WORDS = frozenset({
    "a", "an", "and", "are", "as", "at", "after", "before", "be", "but", "by", "for", "from", "how", "i", "in",
    "into", "is", "it", "its", "it's", "my", "of", "on", "or", "our", "that", "the", "this", "to", "was", "we",
    "what", "when", "where", "which", "who", "whom", "why", "with", "you", "your", "can", "could", "should",
    "would", "will", "must", "might", "may", "have", "has", "had", "been", "were", "does", "did", "do", "not",
    "never", "no", "if", "then", "than", "there", "here", "they", "them", "their", "he", "she", "his", "her",
    "him", "us", "me", "so", "too", "very", "just", "only", "even", "still", "also", "all", "every", "each",
    "any", "some", "about", "around", "over", "under", "up", "down", "out", "off", "these", "those", "say",
    "imagine", "suppose", "version", "scenario", "let's", "he'd", "she'd", "it'd", "they'd", "that's",
})
# Verbs and fillers too general to name an event: "could start flooding" is
# about flooding, not about starting.
_GENERIC_WORDS = frozenset({
    "start", "starts", "started", "starting", "begin", "begins", "began", "get", "gets", "got", "getting",
    "take", "takes", "took", "make", "makes", "made", "go", "goes", "went", "come", "comes", "came", "become",
    "becomes", "became", "happen", "happens", "happened", "keep", "keeps", "kept", "turn", "turns", "turned",
    "turning", "look", "looks", "looked", "thing", "things", "way", "time", "day", "days", "enough", "long",
    "really", "actually", "finally", "perfectly", "almost", "like", "one", "first", "new", "more", "most",
    "much", "many", "back", "know", "see", "give", "gives", "gave", "put", "let", "need", "want",
})


def _root(word: str) -> str:
    value = word.casefold().split("'")[0]
    if len(value) > 5 and value.endswith("ing"):
        value = value[:-3]
        if len(value) > 2 and value[-1:] == value[-2:-1]:
            value = value[:-1]
    elif len(value) > 4 and value.endswith("ied"):
        value = value[:-3] + "y"
    elif len(value) > 4 and value.endswith("ed"):
        value = value[:-1] if value[-2:-1] == "e" else value[:-2]
        if len(value) > 3 and value[-1:] == value[-2:-1] and value[-1:] not in "sl":
            value = value[:-1]
    elif len(value) > 4 and value.endswith("es") and value[-3:-2] in "sxz":
        value = value[:-2]
    elif len(value) > 3 and value.endswith("s") and not value.endswith("ss"):
        value = value[:-1]
    if len(value) > 3 and value.endswith("e") and not value.endswith("ee"):
        value = value[:-1]
    return value


def _same_root(left: str, right: str) -> bool:
    """Equal roots, or one continues the other ("snow" in "snowy", "snowman", "snowfall")."""

    if left == right:
        return True
    short, long = sorted((left, right), key=len)
    return len(short) >= 4 and long.startswith(short)


def _content_roots(text: str) -> set[str]:
    return {
        _root(word) for word in _words(text)
        if len(word) > 2 and not word[0].isdigit() and word not in _STOP_WORDS and word not in _GENERIC_WORDS
        and word not in _NUMBER_VOCABULARY
    }


def _negated_before(words: list[str], index: int, *, window: int = 4) -> bool:
    """A negator among the few words before ``index``: "isn't raining", "without rain", "no snow"."""

    return any(is_negator(word) for word in words[max(0, index - window):index])


def _negated_at(text: str, position: int) -> bool:
    """Whether what starts at ``position`` of one sentence is denied by the words just before it."""

    before = _words(text[:position])
    return _negated_before(before, len(before))


_PREVENTERS = frozenset({"stop", "stops", "stopped", "stopping", "prevent", "prevents", "prevented", "preventing",
                         "avoid", "avoids", "keep", "keeps", "keeping", "kept", "block", "blocks"})


def _not_asserted(words: list[str], index: int) -> bool:
    """The word at ``index`` is denied or prevented: "never floods", "stops it from flooding"."""

    if _negated_before(words, index, window=3):
        return True
    before = words[max(0, index - 6):index]
    if not before:
        return False
    return before[-1] in _PREVENTERS or ("from" in before[-2:] and any(word in _PREVENTERS for word in before))


def _asserted_roots(words: list[str], roots: Iterable[str]) -> set[str]:
    wanted = set(roots)
    found: set[str] = set()
    if not wanted:
        return found
    for index, word in enumerate(words):
        if len(word) < 3 or word[0].isdigit() or word in _STOP_WORDS:
            continue
        root = _root(word)
        match = next((item for item in wanted if _same_root(root, item)), None)
        if match is not None and not _not_asserted(words, index):
            found.add(match)
    return found


# ---------------------------------------------------------------------------
# Numbers, in digits or words.

_ONES = {
    "zero": 0, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8,
    "nine": 9, "ten": 10, "eleven": 11, "twelve": 12, "thirteen": 13, "fourteen": 14, "fifteen": 15,
    "sixteen": 16, "seventeen": 17, "eighteen": 18, "nineteen": 19,
}
_TENS = {"twenty": 20, "thirty": 30, "forty": 40, "fifty": 50, "sixty": 60, "seventy": 70, "eighty": 80, "ninety": 90}
MAGNITUDE_WORDS = {
    "thousand": 1e3, "million": 1e6, "billion": 1e9, "trillion": 1e12, "lakh": 1e5, "lakhs": 1e5,
    "crore": 1e7, "crores": 1e7,
}
# "millions of people", "thousands of homes": a size, not a figure.
_VAGUE_MAGNITUDES = {
    "hundreds": 1e2, "thousands": 1e3, "millions": 1e6, "billions": 1e9, "trillions": 1e12,
}
_DIGIT_SUFFIXES = {"k": 1e3, "m": 1e6, "mn": 1e6, "b": 1e9, "bn": 1e9}
_NUMBER_VOCABULARY = frozenset({*_ONES, *_TENS, *MAGNITUDE_WORDS, *_VAGUE_MAGNITUDES, "hundred"})
_TIME_UNIT_WORDS = {
    "second": "second", "seconds": "second", "sec": "second", "secs": "second",
    "minute": "minute", "minutes": "minute", "min": "minute", "mins": "minute",
    "hour": "hour", "hours": "hour", "hr": "hour", "hrs": "hour",
    "day": "day", "days": "day", "week": "week", "weeks": "week",
    "month": "month", "months": "month", "year": "year", "years": "year",
    "decade": "decade", "decades": "decade", "century": "century", "centuries": "century",
    "millennium": "millennium", "millennia": "millennium",
}
# Seconds in each time unit, so "30 centuries" can be read as "3,000 years"
# and "under three hours" held against "two hours and forty minutes".
_UNIT_SECONDS = {
    "second": 1.0, "minute": 60.0, "hour": 3600.0, "day": 86400.0, "week": 604800.0, "month": 2629800.0,
    "year": 31557600.0, "decade": 315576000.0, "century": 3155760000.0, "millennium": 31557600000.0,
}
# What a number can be a measure of. A small number in words counts as a
# claim only before one of these ("two hours", "three percent"); "two hearts"
# and "three words" are ordinary language.
_UNIT_WORDS = frozenset({
    *_TIME_UNIT_WORDS, "percent", "%", "times", "x", "gallon", "gallons", "litre", "litres", "liter", "liters",
    "ml", "mile", "miles", "km", "kilometre", "kilometres", "kilometer", "kilometers", "metre", "metres",
    "meter", "meters", "foot", "feet", "inch", "inches", "cm", "mm", "kg", "kgs", "gram", "grams", "pound",
    "pounds", "lb", "lbs", "ton", "tons", "tonne", "tonnes", "ounce", "ounces", "degree", "degrees", "celsius",
    "fahrenheit", "calorie", "calories", "dollar", "dollars", "rupee", "rupees", "rs", "euro", "euros", "usd",
    "inr", "gb", "mb", "tb", "mp", "mah", "watt", "watts", "volt", "volts", "fps", "hz", "mph", "kmh", "mbps",
    "gbps", "people", "views", "subscribers", "followers", "deaths", "homes", "doors",
})
# Nouns that count things rather than measure them. "1,500 deaths" and "1,500
# people" are one figure, so two count nouns are never held against each other;
# a count noun against a measure ("13 million people" for "13 million gallons") is.
_COUNT_NOUNS = frozenset({"people", "views", "subscribers", "followers", "deaths", "homes", "doors"})
# One spelling per unit, so "litres" meets "liters" and "%" meets "percent".
_UNIT_SPELLINGS = {
    **_TIME_UNIT_WORDS, "%": "percent", "liter": "litre", "liters": "litre", "litres": "litre", "meter": "metre",
    "meters": "metre", "metres": "metre", "kilometre": "km", "kilometres": "km", "kilometer": "km",
    "kilometers": "km", "feet": "foot", "inches": "inch", "kgs": "kg", "lb": "pound", "lbs": "pound",
    "pounds": "pound", "tonne": "ton", "tonnes": "ton", "tons": "ton", "usd": "dollar", "dollars": "dollar",
    "rs": "rupee", "inr": "rupee", "rupees": "rupee", "euros": "euro", "x": "times", "celsius": "degree",
    "fahrenheit": "degree", "degrees": "degree", "times": "times",
}


def _unit_name(word: str) -> str:
    """The unit a word names, in one spelling, or "" when it is no unit."""

    if word not in _UNIT_WORDS:
        return ""
    return _UNIT_SPELLINGS.get(word) or (word[:-1] if word.endswith("s") and len(word) > 3 else word)
# "5 tips", "3 mistakes": the count of a list the video makes. The script
# lists them without saying the count, so it is checked only against a
# different count the script does give for the same noun.
_LIST_NOUNS = frozenset({
    "tip", "tips", "way", "ways", "mistake", "mistakes", "step", "steps", "reason", "reasons", "thing", "things",
    "sign", "signs", "hack", "hacks", "idea", "ideas", "lesson", "lessons", "rule", "rules", "habit", "habits",
    "fact", "facts", "secret", "secrets", "trick", "tricks", "type", "types", "kind", "kinds", "example",
    "examples", "tool", "tools", "app", "apps", "method", "methods", "feature", "features", "setting",
    "settings", "ingredient", "ingredients", "question", "questions", "word", "words", "truth", "truths",
    "reminder", "reminders", "quote", "quotes", "line", "lines", "stage", "stages", "phase", "phases", "point",
    "points", "change", "changes", "item", "items", "food", "foods", "exercise", "exercises", "move", "moves",
    "book", "books", "movie", "movies", "song", "songs", "place", "places", "trait", "traits", "myth", "myths",
    "benefit", "benefits", "recipe", "recipes", "shortcut", "shortcuts", "prompt", "prompts", "game", "games",
    "moment", "moments", "part", "parts", "option", "options", "pick", "picks", "essential", "essentials",
})
# A number after one of these is a label ("part 2", "day 5", "top 10"), not a claim.
_LABEL_WORDS = frozenset({
    "part", "pt", "ep", "episode", "day", "vol", "volume", "chapter", "season", "no", "number", "lesson",
    "week", "round", "level", "take", "step", "version", "top", "rule", "tip", "reason", "fact", "sign",
    "phase", "stage", "option", "class", "grade", "act", "scene", "page", "series", "issue", "test",
    "video", "short", "clip", "post", "pages", "pp", "edition", "figure", "fig", "table", "section",
})
# "3 000" and "15 000" are one number: thumbnail lines and European copy write
# the thousands separator as a space. Read first, so the pieces are not two numbers.
_NUMBER_TOKEN_RE = re.compile(
    r"(?<![\d.,])\d{1,3}(?: \d{3})+(?![\d,])|\d[\d,]*(?:\.\d+)?|[a-z]+(?:'[a-z]+)?|[%/:#]"
)
_MONTH_WORDS = frozenset({
    "january", "february", "march", "april", "may", "june", "july", "august", "september", "october",
    "november", "december", "jan", "feb", "mar", "apr", "jun", "jul", "aug", "sep", "sept", "oct", "nov", "dec",
})
# What places a year in a date: "in 1912", "on 15 April 1921", "since 2013".
_DATE_LEADS = frozenset({"in", "on", "of", "since", "until", "till", "by", "from", "during", "to", "year"}) | _MONTH_WORDS
# Words that make a number a limit rather than a figure: "under three hours", "more than 700".
_UPPER_BOUNDS = frozenset({"under", "below", "within", "almost", "nearly"})
_LOWER_BOUNDS = frozenset({"over", "above"})
# An age rating ("18+") is a label on the audience, not a figure about the video.
_AGE_RATINGS = frozenset({13.0, 16.0, 18.0, 21.0})


@dataclass(frozen=True)
class _Number:
    """One number read from text. ``values`` holds every reading ("13m" is 13 or 13 million)."""

    values: tuple[float, ...]
    raw: str
    digits: bool            # written in digits
    scaled: bool            # carries "million", "thousand", "k" ...
    vague: float = 0.0      # "millions": the size, when no figure is given
    indefinite: bool = False  # "a billion"
    following: tuple[str, ...] = ()
    previous: str = ""
    exempt: str = ""        # why the number is not a claim ("ordinal", "label", ...)
    figure: float | None = None  # the figure before "million"/"thousand": 13 in "13 million"
    before: tuple[str, ...] = ()  # the two tokens before it, nearest last
    start: int = -1         # where it starts in the text it was read from
    end: int = -1           # where it ends
    parts: tuple[float, ...] = ()  # "3 000" read apart, as 3 and 0, when the one number is not the source's

    @property
    def unit(self) -> str:
        """The unit named right after the number ("gallon" in "13 million gallons"), or ""."""

        return _unit_name(self.following[0]) if self.following else ""


def _digit_value(token: str) -> float | None:
    try:
        return float(token.rstrip(",").replace(",", "").replace(" ", ""))
    except ValueError:
        return None


def _read_numbers(text: str) -> list[_Number]:
    """Every number in ``text``: "13 million", "thirteen million", "9,000", "thirty-two", "millions"."""

    tokens = [(match.group(0), match.start(), match.end()) for match in _NUMBER_TOKEN_RE.finditer(text)]
    count = len(tokens)
    numbers: list[_Number] = []
    index = 0

    def word(position: int) -> str:
        return tokens[position][0] if 0 <= position < count else ""

    def after(position: int, size: int = 3) -> tuple[str, ...]:
        return tuple(tokens[item][0] for item in range(position, min(position + size, count)))

    def before(position: int) -> tuple[str, ...]:
        return tuple(tokens[item][0] for item in range(max(0, position - 2), position))

    while index < count:
        token, start, end = tokens[index]
        previous = word(index - 1)
        if token[0].isdigit():
            value = _digit_value(token)
            position = index + 1
            if value is None:
                index = position
                continue
            exempt = ""
            readings = [value]
            scaled = False
            # A digit glued to letters before it is a model name: "s24", "mp4", "b12".
            if start and text[start - 1].isalpha():
                exempt = "identifier"
            if position < count and tokens[position][1] == end and tokens[position][0].isalpha():
                suffix = tokens[position][0]
                if suffix in {"st", "nd", "rd", "th"}:
                    exempt = exempt or "ordinal"
                    position += 1
                elif suffix in _DIGIT_SUFFIXES:
                    readings.append(value * _DIGIT_SUFFIXES[suffix])
                    scaled = True
                    position += 1
            while position < count and (word(position) in MAGNITUDE_WORDS or word(position) == "hundred"):
                factor = 100.0 if word(position) == "hundred" else MAGNITUDE_WORDS[word(position)]
                readings = [item * factor for item in readings]
                scaled = True
                position += 1
            # "24/7", "1/2", "5:30": a ratio, a fraction or a clock time.
            joined_before = (previous in {"/", ":"} and word(index - 2)[:1].isdigit()
                             and tokens[index - 1][1] == tokens[index - 2][2])
            joined_after = (word(position) in {"/", ":"} and word(position + 1)[:1].isdigit()
                            and tokens[position][1] == tokens[position - 1][2])
            if joined_before or joined_after:
                exempt = exempt or "ratio"
            if previous in _LABEL_WORDS or previous == "#":
                exempt = exempt or "label"
            # "Streaming 101": the beginner's course, not a count.
            if token == "101" and previous.isalpha() and word(position) not in _UNIT_WORDS:
                exempt = exempt or "label"
            if (not scaled and re.fullmatch(r"\d{4}", token) and 1900 <= value <= 2099
                    and word(position) not in _UNIT_WORDS):
                exempt = exempt or "year"
            # "18+ only": the audience's age, when no unit follows the sign.
            if (not exempt and not scaled and value in _AGE_RATINGS and text[end:end + 1] == "+"
                    and word(position) not in _UNIT_WORDS):
                exempt = "rating"
            # "the night of 14 to 15 April": the day before the date the source gives.
            if (not exempt and not scaled and word(position) in {"to", "and"} and word(position + 1)[:1].isdigit()
                    and word(position + 2) in _MONTH_WORDS
                    and abs((_digit_value(word(position + 1)) or 0.0) - value) == 1):
                exempt = "date range"
            parts = tuple(float(piece) for piece in token.split(" ")) if " " in token else ()
            numbers.append(_Number(
                values=tuple(dict.fromkeys(readings)), raw=text[start:tokens[position - 1][2]], digits=True,
                scaled=scaled, following=after(position), previous=previous, exempt=exempt,
                figure=value if scaled else None, before=before(index), start=start,
                end=tokens[position - 1][2], parts=parts,
            ))
            index = position
            continue
        if token in _VAGUE_MAGNITUDES:
            numbers.append(_Number(values=(), raw=token, digits=False, scaled=True, vague=_VAGUE_MAGNITUDES[token],
                                   following=after(index + 1), previous=previous, before=before(index),
                                   start=start, end=end))
            index += 1
            continue
        indefinite = token in {"a", "an"} and (word(index + 1) in MAGNITUDE_WORDS or word(index + 1) == "hundred")
        if not (token in _ONES or token in _TENS or token in MAGNITUDE_WORDS or token == "hundred" or indefinite):
            index += 1
            continue
        position = index + 1 if indefinite else index
        total, current, used = 0.0, None, 0
        figure: float | None = None
        scaled = False
        last_was_tens = False
        while position < count:
            item = word(position)
            if item in _ONES:
                if current is None:
                    current = float(_ONES[item])
                elif last_was_tens and _ONES[item] < 10:
                    current += _ONES[item]
                elif current >= 100 and current % 100 == 0:
                    current += _ONES[item]
                else:
                    break
                last_was_tens = False
            elif item in _TENS:
                if current is None:
                    current = float(_TENS[item])
                elif current >= 100 and current % 100 == 0:
                    current += _TENS[item]
                else:
                    break
                last_was_tens = True
            elif item == "hundred":
                current = (current if current is not None else 1.0) * 100
                scaled = True
                last_was_tens = False
            elif item in MAGNITUDE_WORDS:
                if not total and current is not None:
                    figure = current
                total += (current if current is not None else 1.0) * MAGNITUDE_WORDS[item]
                current = None
                scaled = True
                last_was_tens = False
            elif (item == "and" and (current is not None or total)
                  and (word(position + 1) in _ONES or word(position + 1) in _TENS)):
                position += 1
                continue
            else:
                break
            position += 1
            used += 1
        if not used:
            index += 1
            continue
        value = total + (current or 0.0)
        numbers.append(_Number(
            values=(value,), raw=text[tokens[index][1]:tokens[position - 1][2]], digits=False, scaled=scaled,
            indefinite=indefinite, following=after(position), previous=previous,
            exempt="label" if previous in _LABEL_WORDS else "", figure=figure, before=before(index),
            start=tokens[index][1], end=tokens[position - 1][2],
        ))
        index = position
    return numbers


def _significant_digits(value: float) -> int:
    text = f"{value:.6f}".rstrip("0").rstrip(".").replace(".", "").lstrip("0")
    return len(text.rstrip("0")) or 1


def _rounds_to(value: float, source: float) -> bool:
    """Honest rounding: "32 years" for "31.7 years", "1.3 lakh" for "1,29,999".

    The copy's figure must be the rounder one. Two figures of the same
    precision that differ are two figures: "1476" is not "1453" rounded.
    """

    return bool(source) and abs(value - source) <= 0.05 * abs(source) and (
        _significant_digits(value) < _significant_digits(source)
    )


@dataclass(frozen=True)
class _SourceNumbers:
    values: frozenset[float]
    bare: frozenset[float]          # the figure before "million"/"thousand"
    sizes: frozenset[float]         # "millions", "thousands"
    counted: tuple[tuple[float, str], ...]  # (count, noun root) for "three tips", "three hearts"
    units: tuple[tuple[float, str], ...] = ()  # (value, unit) for every figure the source gives with a unit
    years: frozenset[float] = frozenset()   # the years the source names
    times: tuple[float, ...] = ()   # every duration in seconds; "two hours and forty minutes" as one

    def matches(self, number: _Number) -> set[float]:
        """The source's figures this number can be: the same value, or the value it rounds."""

        found: set[float] = set()
        for value in number.values:
            if value in self.values:
                found.add(value)
            found.update(source for source in self.values if _rounds_to(value, source))
            # "13" for "13 million" is the source's figure only while it claims no unit
            # of its own: "13 gallons" is not "13 million gallons".
            if not number.scaled and not number.unit and value in self.bare:
                found.add(value)
        return found

    def has(self, number: _Number) -> bool:
        if number.vague:
            return number.vague in self.sizes or any(
                number.vague <= value < number.vague * 1000 for value in self.values
            )
        return bool(self.matches(number))

    def units_of(self, values: Iterable[float]) -> set[str]:
        wanted = set(values)
        return {unit for value, unit in self.units if value in wanted}


def _durations(numbers: list[_Number]) -> list[float]:
    """Every duration in seconds, and each run of them as one: "two hours and forty minutes" is 9,600."""

    found: list[float] = []
    run = 0.0
    last: _Number | None = None
    for number in numbers:
        seconds = _UNIT_SECONDS.get(number.unit) if number.values and not number.exempt else None
        if seconds is None:
            run, last = 0.0, None
            continue
        amount = number.values[0] * seconds
        found.append(amount)
        # The next part of the same length follows its unit closely: "hours and forty".
        joined = last is not None and 0 <= number.start - last.end <= 16
        run = run + amount if joined else amount
        if joined:
            found.append(run)
        last = number
    return found


def _source_numbers(text: str) -> _SourceNumbers:
    values: set[float] = set()
    bare: set[float] = set()
    sizes: set[float] = set()
    counted: list[tuple[float, str]] = []
    units: list[tuple[float, str]] = []
    years: set[float] = set()
    numbers = _read_numbers(text)
    for number in numbers:
        if number.vague:
            sizes.add(number.vague)
            continue
        values.update(number.values)
        if number.exempt == "year":
            years.update(number.values)
        if number.figure is not None:
            bare.add(number.figure)
        if number.unit:
            units.extend((value, number.unit) for value in number.values)
        for noun in number.following[:2]:
            if noun in _LIST_NOUNS:
                counted.extend((value, _root(noun)) for value in number.values)
                break
        else:
            # "three hearts": what a small count counts, so "nine hearts" can be held against it.
            noun = number.following[0] if number.following else ""
            if (len(noun) > 2 and noun.isalpha() and noun not in _STOP_WORDS and noun not in _UNIT_WORDS
                    and noun not in _NUMBER_VOCABULARY):
                counted.extend((value, _root(noun)) for value in number.values)
    return _SourceNumbers(
        frozenset(values), frozenset(bare), frozenset(sizes), tuple(counted), tuple(units), frozenset(years),
        tuple(_durations(numbers)),
    )


_CTA_RE = re.compile(
    r"\b(?:subscribe|follow|like and|comment|share this|watch (?:more|next|the full)|link in|playlist|channel|"
    r"new (?:video|short)s?|upload(?:s|ed)?|every (?:day|week)|daily|weekly|turn on notifications)\b"
)
# A credit, a licence or a citation says who made something or where a fact
# was read. Its numbers are a licence version, a page, a date of publication:
# "CC BY 4.0", "SIL OFL 1.1", "Source: MTA, November 2025, page 27". Three of
# the owner's approved descriptions were refused for the "4.0" of their
# voice credit.
_CREDIT_RE = re.compile(
    r"^\W*(?:music|song|track|audio|sounds?|sound effects|sfx|voices?|voice[- ]?over|narration|piano|fonts?|"
    r"typeface|footage|images?|photos?|pictures?|art|artwork|illustrations?|animation|sources?|references?|"
    r"credits?|courtesy|contact|business|e-?mail|whatsapp)\s*:"
    r"|^\W*(?:(?:voice|music|video|animation|art|artwork|thumbnail)\s+)?(?:made|created|built|generated|"
    r"rendered|animated|narrated|composed|drawn|designed)\s+(?:with|in|by|using)\b"
    r"|^\W*(?:edited|shot|filmed|recorded)\s+(?:in|on|with|using)\b"
    r"|\bcc[ -]?(?:by|0)\b|\bcreative ?commons\b|\blicen[cs]e[ds]?\b|\bofl\b|\bpublic domain\b|"
    r"\broyalty[- ]free\b|\N{COPYRIGHT SIGN}|\(c\) ?\d{4}|\bcopyright\b|\ball rights reserved\b"
)
# A version after a product's name: "Blender 4.2", "CC BY 4.0", "iOS 18.1".
# Read before the text is lower-cased, because the capital is what marks a name.
_VERSION_RE = re.compile(r"(?<![\w.])((?:[A-Z][\w+#-]*|[a-z]+[A-Z][\w+#-]*))\s+(v?\d+\.\d+(?:\.\d+)*)(?![\d.]*\d)\s*([A-Za-z%]*)")
_NOT_A_PRODUCT = frozenset({
    "about", "around", "almost", "nearly", "roughly", "approximately", "only", "just", "over", "under", "exactly",
    "rated", "rating", "scored", "score", "costs", "cost", "at", "by", "to", "from", "is", "was", "of", "than",
    "takes", "took", "weighs", "measures", "in", "for", "the", "a", "an", "and", "with", "plus", "minus",
})
# The video's own length, said about the video: "explained in 30 seconds",
# "..., in 28 seconds", "1 minute history". Not "sank in 30 seconds".
_LENGTH_UNITS = r"seconds?|secs?|minutes?|mins?"
_LENGTH_NUMBER = r"(?:\d+(?:\.\d+)?|an?|one|two|three|ten|fifteen|twenty|thirty|forty|forty-five|fifty|sixty|ninety)"
_VIDEO_LENGTH_RE = re.compile(
    rf"(?:\b(?:explain\w*|told|summari[sz]ed|covered|answered|learn\w*|understand|everything|recap\w*)\s+in\s+"
    rf"|[,:(|–—-]\s*in\s+|^\W*in\s+)(?:under\s+|just\s+|only\s+|about\s+|less than\s+)?"
    rf"{_LENGTH_NUMBER}[\s-]*(?:{_LENGTH_UNITS})\b"
    rf"|\b{_LENGTH_NUMBER}[\s-]*(?:{_LENGTH_UNITS})[\s-]+(?:history|explainer|explanation|facts?|story|summary|"
    rf"recap|lesson|video|short|read|guide|version|breakdown|tour|crash course|challenge)\b"
)


def without_versions(text: str) -> str:
    """The text without version numbers that follow a product's name ("Blender 4.2", "CC BY 4.0")."""

    def blank(match: re.Match[str]) -> str:
        name, following = match.group(1), match.group(3).casefold()
        if name.casefold() in _NOT_A_PRODUCT or following in _UNIT_WORDS or following in MAGNITUDE_WORDS:
            return match.group(0)
        return f"{name} {match.group(3)}"

    return _VERSION_RE.sub(blank, text)


def video_length_spans(text: str, duration: float | None) -> list[tuple[int, int]]:
    """Where ``text`` (lower case) gives the video's own length, when that length is about right.

    A 28-second Short may be called "30 seconds" or "1 minute"; it may not be
    called "10 seconds" or "2 minutes". With no stated length nothing is exempt.
    """

    if not duration or duration <= 0:
        return []
    spans: list[tuple[int, int]] = []
    for match in _VIDEO_LENGTH_RE.finditer(text):
        said = _durations([number for number in _read_numbers(match.group(0)) if number.unit in {"second", "minute"}])
        if not said and re.search(r"\b(?:an?)[\s-]*(?:minutes?|mins?)\b", match.group(0)):
            said = [60.0]
        if said and 0.75 * duration <= said[0] <= max(60.0, 1.34 * duration):
            spans.append((match.start(), match.end()))
    return spans


def _number_problem(number: _Number, source: "_Source") -> str:
    """Why the source does not give this number, in a few words; "" when it does."""

    numbers = source.numbers
    if number.vague:
        return "" if numbers.has(number) else number.raw
    matched = numbers.matches(number)
    unit = number.unit
    seconds = _UNIT_SECONDS.get(unit)
    if not matched:
        value = number.values[0]
        if seconds is not None:
            length = value * seconds
            # The same length in another unit: "30 centuries" for "three thousand years".
            if any(abs(length - known) <= 0.02 * known for known in numbers.times):
                return ""
            # A limit the source's own figure meets and is near: "under three
            # hours" for "two hours and forty minutes". Not for "twenty
            # minutes", and not a moved threshold: "less than eight hours"
            # is not the source's "less than six hours".
            lead = set(number.before)
            if (lead & _UPPER_BOUNDS or number.before[-2:] in {("less", "than"), ("fewer", "than")}) and any(
                    0.8 * length <= known < length for known in numbers.times):
                return ""
            if (lead & _LOWER_BOUNDS or number.before[-2:] == ("more", "than")) and any(
                    length < known <= 1.25 * length for known in numbers.times):
                return ""
        if number.parts and all(part in numbers.values for part in number.parts):
            return ""  # "15 256 GB" was two numbers after all
        return number.raw
    if not unit:
        return ""
    given = numbers.units_of(matched)
    if not given or unit in given:
        return ""
    # Two count nouns are one figure ("1,500 deaths", "1,500 people").
    if number.following[0] in _COUNT_NOUNS and given & {_unit_name(noun) for noun in _COUNT_NOUNS}:
        return ""
    return f"{number.raw} {number.following[0]}: the script gives this figure in {', '.join(sorted(given))}s"


def _unsupported_numbers(text: str, source: "_Source", *, sentences: bool) -> list[str]:
    """Numbers the copy states that the source never gives, as written.

    A number is held against the source with its unit when both have one:
    "13 million litres" is not "13 million gallons", and "8 hours" is not
    "eight minutes".
    """

    found: list[str] = []
    parts = _sentences(text) if sentences else [text]
    for part in parts:
        # A call to action ("3 new videos a week") says nothing about this video.
        if sentences and _CTA_RE.search(part):
            continue
        # Neither does a credit, a licence or a citation.
        if _CREDIT_RE.search(part):
            continue
        own_length = video_length_spans(part, source.duration)
        for number in _read_numbers(part):
            if number.exempt and number.exempt != "year":
                continue
            if any(start <= number.start < end for start, end in own_length):
                continue
            if number.exempt == "year":
                # A year in a date is a claim when the source dates its events:
                # "sank on 15 April 1921" against "15 April 1912". "2026" as a
                # label, or any year when the source names none, is not.
                if (numbers_years := source.numbers.years) and number.previous in _DATE_LEADS and not (
                        set(number.values) & numbers_years):
                    found.append(number.raw)
                continue
            unit_follows = bool(number.following) and number.following[0] in _UNIT_WORDS
            if not number.digits and not number.scaled and not number.vague:
                # "one" is a pronoun as often as a count; a small number in
                # words is a claim only when it measures something, or counts
                # what the source counts differently ("nine hearts" for "three hearts").
                counts_source_noun = bool(number.following) and any(
                    noun == _root(number.following[0]) for _count, noun in source.numbers.counted
                )
                if number.raw == "one" or (number.values[0] <= 12 and not unit_follows and not counts_source_noun):
                    continue
            if source.quote and not (number.digits and (unit_follows or number.scaled)):
                # A quote Short's copy is feeling, not figures ("a thousand
                # times", "two hearts"): only a measure in digits is read as a claim.
                continue
            list_noun = next((noun for noun in number.following[:2] if noun in _LIST_NOUNS), "")
            if list_noun and not number.scaled and not unit_follows and number.values and number.values[0] <= 25:
                same = [count for count, noun in source.numbers.counted if noun == _root(list_noun)]
                if not same or number.values[0] in same:
                    continue
            problem = _number_problem(number, source)
            if problem:
                found.append(problem)
    return found


# ---------------------------------------------------------------------------
# Setting: time of day, weather, season. Each sense has the phrases that
# assert it in copy ("claim") and a wider set that shows the source speaks of
# it at all ("mention"). "Dark" alone is no night: "traffic lights go dark".

def _sense(claim: str, mention: str = "") -> tuple[re.Pattern[str], re.Pattern[str]]:
    wide = f"{claim}|{mention}" if mention else claim
    return re.compile(rf"\b(?:{claim})\b"), re.compile(rf"\b(?:{wide})\b")


_SEASON_LEADS = r"in|in the|this|last|every|each|next|by|until|till|come|during|late|early"
_SENSES: dict[str, tuple[re.Pattern[str], re.Pattern[str]]] = {
    "night": _sense(
        r"after dark|nights?|tonight|midnight|overnight|night-?time|nightfall|after sunset|after sundown|"
        r"once the sun (?:sets|goes down)|when the sun (?:sets|goes down)|in the dead of night",
        r"evenings?|dusk|sunset|moonlight|moonlit",
    ),
    "day": _sense(
        r"sunny|sunshine|sunlit|daylight|daytime|during the day|by day|in broad daylight|at noon|midday|"
        r"in the (?:morning|afternoon)|this (?:morning|afternoon)|at dawn|at sunrise",
        r"mornings?|afternoons?|noon|sunrise|dawn",
    ),
    "rain": _sense(
        r"rain|rains|rainy|raining|rained|rainfall|rainstorms?|downpours?|pouring rain",
        r"monsoon|drizzl\w+|thunderstorms?",
    ),
    "sunny": _sense(r"sunny|sunshine|clear sk(?:y|ies)|cloudless|dry day"),
    "snow": _sense(r"snow|snows|snowy|snowing|snowed|snowfall|snowstorms?|blizzards?"),
    "winter": _sense(r"winter|winters|wintertime|wintry"),
    "summer": _sense(r"summer|summers|summertime"),
    # "Spring" and "fall" are also a coil and a tumble, so copy states the
    # season only with a word that places it in the year. The source is read
    # more widely ("By spring, it all melts", "come spring", "until fall"):
    # a script that speaks of the season at all contradicts no copy that names it.
    "autumn": _sense(
        rf"autumn|(?:{_SEASON_LEADS}) fall",
        r"(?:by|until|till|come|before|after|since|during|late|early|mid|next|each) fall",
    ),
    "spring": _sense(
        rf"(?:{_SEASON_LEADS}) spring|springtime",
        r"(?:by|until|till|come|before|after|since|during|late|early|mid|next|each) spring|spring (?:comes|arrives|returns|thaw|melt)",
    ),
    "monsoon": _sense(r"monsoon|monsoons"),
}
_SEASONS = ("winter", "summer", "autumn", "spring", "monsoon")
_OPPOSITES: dict[str, tuple[str, ...]] = {
    "night": ("day",), "day": ("night",), "rain": ("sunny",), "sunny": ("rain",), "snow": (),
    **{season: tuple(other for other in _SEASONS if other != season) for season in _SEASONS},
}
# Fixed phrases that name no setting.
_SETTING_IDIOM_RE = re.compile(
    r"\b(?:day and night|night and day|good ?night|date night|night owls?|night mode|"
    r"overnight (?:oats|success|sensation)|saturday night live|rain or (?:shine|not)|rain check|make it rain|"
    r"winter soldier|snow white|with or without rain|one night stand|silent night|holy night|starry night)\b"
)
_YES_NO_QUESTION_RE = re.compile(
    r"^\W*(?:do|does|did|is|are|was|were|can|could|will|would|should|has|have)\b[^.!]*\?"
)


def _sense_uses(text: str, pattern: re.Pattern[str]) -> tuple[bool, bool]:
    """(affirmed, denied): whether the text states the sense, and whether it denies it."""

    affirmed = denied = False
    for sentence in _sentences(_SETTING_IDIOM_RE.sub(" ", text)):
        for match in pattern.finditer(sentence):
            if _negated_at(sentence, match.start()):
                denied = True
            else:
                affirmed = True
    return affirmed, denied


@dataclass(frozen=True)
class _Settings:
    affirmed: frozenset[str] = frozenset()   # the source speaks of it without denying it
    denied: frozenset[str] = frozenset()     # "even when it isn't raining"
    stated: frozenset[str] = frozenset()     # stated in the strict phrases copy is read with


def _source_settings(text: str) -> _Settings:
    affirmed: set[str] = set()
    denied: set[str] = set()
    stated: set[str] = set()
    for name, (claim, mention) in _SENSES.items():
        yes, no = _sense_uses(text, mention)
        if yes:
            affirmed.add(name)
        elif no:
            denied.add(name)
        if _sense_uses(text, claim)[0]:
            stated.add(name)
    return _Settings(frozenset(affirmed), frozenset(denied), frozenset(stated))


# "Tonight" and "overnight" say when the speaker is talking, or how suddenly
# the premise starts: "If humans vanished tonight, the subway could flood",
# "What if humans vanished overnight?", "Watch this before you sleep tonight".
# Inside the if-clause, or in a line that tells the viewer what to do, they
# are not the setting of what the video shows.
_PREMISE_WHEN_RE = re.compile(r"\b(?:what if|if|suppose|imagine)\b[^,.?!:;]*")
_VIEWER_LINE_RE = re.compile(
    r"\b(?:watch|see|read|listen|save|share|remember|think about)\b[^,.?!:;]*\b(?:tonight|before (?:you |)(?:sleep|bed))\b[^,.?!:;]*"
)
_DEICTIC_NIGHT_RE = re.compile(r"\b(?:tonight|overnight)\b")


def _without_premise_timing(text: str) -> str:
    def blank(match: re.Match[str]) -> str:
        return _DEICTIC_NIGHT_RE.sub(" ", match.group(0))

    return _VIEWER_LINE_RE.sub(blank, _PREMISE_WHEN_RE.sub(blank, text))


def _setting_conflicts(text: str, source: "_Source") -> list[str]:
    """Senses the copy states that the source denies or states the opposite of."""

    conflicts: list[str] = []
    for sentence in _sentences(_without_premise_timing(_SETTING_IDIOM_RE.sub(" ", text))):
        # "Does it only flood when it rains?" asks; it does not state.
        if _YES_NO_QUESTION_RE.search(sentence):
            continue
        for name, (claim, _mention) in _SENSES.items():
            if name in source.settings.affirmed or name in conflicts:
                continue
            if not _sense_uses(sentence, claim)[0]:
                continue
            opposite_stated = any(other in source.settings.stated for other in _OPPOSITES.get(name, ()))
            if name in source.settings.denied or opposite_stated:
                conflicts.append(name)
    return conflicts


# ---------------------------------------------------------------------------
# Hypothetical sources.

_PERSONAL = frozenset({"i", "you", "we", "he", "she", "they"})
_FIRST_PERSON = frozenset({"i", "i'm", "i've", "i'd", "i'll", "my", "me", "myself", "we", "our", "we're", "we'd"})
_MODALS = frozenset({"could", "would", "might"})
_PAST_RE = re.compile(
    r"\b(?:[a-z]{3,}ed|were|was|had|went|fell|froze|ran|lost|died|broke|stood|came|became|got|took|left|hit|"
    r"shut|rose|sank|grew|blew|flew|woke|vanished|disappeared|stopped|snowed|melted)\b"
)
_WHAT_IF_RE = re.compile(
    r"\bwhat if\b(?!\s+(?:i|we)\s+(?:told|said|tell|say|showed|show)\b)(?!\s+(?:you|i|we)\s+could\b)"
    r"(?!\s+there\s+(?:was|were|is)\s+an?\b)([^.!?;]*)"
)
_IMAGINE_RE = re.compile(r"^\W*(?:(?:now|just|so|and)[,\s]+)?imagine\b(?!\s+if\s+(?:you|i|we)\s+could\b)")
_SUPPOSE_RE = re.compile(
    r"\bin this (?:version|scenario|world|timeline|universe|reality)\b|\bsuppos(?:e|ing)\b|"
    r"\blet'?s (?:say|pretend|suppose)\b|\blet us say\b|\bpretend (?:that|for)\b|\bhypothetical(?:ly)?\b|"
    r"\bthought experiment\b|"
    r"(?:^|[,:]\s*|\bnow\s+|\bso\s+)\W*say\s+(?:he|she|it|they|we|you|there|the \w+|\w+)\s+"
    r"(?:has|have|had|is|are|were|was|gets?|got)\b"
)
_GENRE_RE = re.compile(r"\bwhat[- ]ifs?\b|\bhypothetical\w*\b|\bthought experiments?\b|\bimaginary\b")
# "The snow is imaginary", "this is a thought experiment": the creator's own
# statement that the event is not real. "Do not say Santa is not real" is not
# one, and neither is "this is not real estate advice".
_DECLARED_RE = re.compile(
    r"\b(?:is|are|was|were|it's|stays?|remains?)\s+(?:purely |entirely |completely |all |just |only |an? )?"
    r"(?:imaginary|hypothetical|fictional|fiction|made[- ]up|not real(?! estate)|unreal|a thought experiment|a what[- ]if|"
    r"pretend|speculative|speculation|a simulation|imagined)\b"
    r"|\b(?:never|do not|don't|must not|cannot|can't)\s+(?:suggest|imply|say|claim|state|pretend)\s+(?:that\s+)?"
    r"(?:it|this|they|that|any of (?:it|this))\s+(?:(?:has|have|had)\s+)?(?:really|actually|truly|ever)\b"
    r"|\b(?:did not|didn't|never)\s+(?:really |actually )?happen(?:ed)?\b|\bthought experiment\b|\bnot a real event\b"
)
_SAYING_BAN_RE = re.compile(r"\b(?:do not|don't|never|must not|avoid)\s+(?:say|saying|mention|mentioning|call|write)\b")
_HABITUAL_RE = re.compile(
    r"\b(?:usually|typically|normally|on average|on a (?:typical|normal|regular|usual) day|"
    r"every (?:day|year|week|month)|each (?:day|year|week|month)|always|average|per (?:day|year|week|month)|"
    r"in reality|in real life|today)\b"
)
# What marks copy as hypothetical. A premise ("what if", "imagine", "could",
# "he'd") frames its own sentence and the ones after it: "What if it snowed?
# Marina Beach turns white." A question mark, a wish, "can", "may", "without"
# and "unless" frame only the sentence they are in: "Can you believe it? Snow
# fell on Marina Beach." states the snow.
_PREMISE_MARKER_RE = re.compile(
    r"\b(?:what if|if|imagin\w+|could|would|might|suppos\w+|pretend\w*|hypothetical\w*|thought experiment|"
    r"scenario|in theory|theoretical\w*|fiction\w*|simulat\w+|were to|let'?s say|picture this|"
    r"in this (?:version|world|timeline|universe|reality))\b|\b[a-z]+'d\b"
    r"|(?:^|[,:]\s*|\bnow\s+|\bso\s+)\W*(?:say|give)\s+(?:he|she|it|they|we|you|there|him|her|them|the \w+|\w+)\s+"
    r"(?:has|have|had|is|are|were|was|gets?|got|an?|the|just|one)\b"
)
# "May" the month and "without warning" frame nothing.
_SENTENCE_MARKER_RE = re.compile(
    r"\?|\b(?:can|unless|dream\w*|wish\w*|fantasy)\b"
    r"|(?<!\bin )(?<!\bof )(?<!\bthis )(?<!\blast )(?<!\bnext )(?<!\bsince )(?<!\buntil )(?<!\bby )(?<!\d )\bmay\b(?! \d)"
    r"|\bwithout\b(?! (?:warning|notice|a doubt|doubt|question|fail|a trace|exception|hesitation|a word|a sound))"
)
_HYPOTHETICAL_MARKER_RE = re.compile(f"{_PREMISE_MARKER_RE.pattern}|{_SENTENCE_MARKER_RE.pattern}")
# Ways of speaking to the viewer that sound like a frame and assert instead:
# "What if I told you it really snowed", "Would you believe it?", "If you
# missed it: snow fell on Marina Beach". They are taken out before a marker is looked for.
_RHETORICAL_RE = re.compile(
    r"\bwhat if (?:i|we) (?:told|said|tell|say|showed|show)(?: you)?\b"
    r"|\b(?:would|could|can|will) you (?:believe|look|guess|imagine that|credit)\b[^.?!]*[?]?"
    r"|\bbelieve it or not\b|\b(?:if|in case) you (?:missed|haven't seen|have not seen|haven't heard|didn't know)\b[^,:.?!]*"
    r"|\byou (?:won't|will not|wouldn't|would not) believe\b|\bguess what\b|\bif you can believe it\b"
)
_POSSIBILITY_MARKER_RE = re.compile(r"\?|\b(?:what if|if|could|would|might|may|can|imagin\w+)\b")
# A subject no viewer takes for a report: "a teleporting Santa" cannot be
# mistaken for an event that happened. The rule exists to stop a viewer
# believing a realistic imagined event; copy that names the impossible thing
# itself needs no "what if". Kept to beings and powers that are fiction in
# every use; "magic" and "ghost" are also ordinary figures of speech.
_IMPOSSIBLE_RE = re.compile(
    r"\b(?:santa(?:'s)?|santa claus|teleport\w*|time[- ]travel\w*|time machines?|dragons?|unicorns?|zombies?|"
    r"vampires?|werewol(?:f|ves)|wizards?|superhero(?:es)?|superpowers?|mermaids?|tooth fairy|easter bunny|"
    r"genies?|godzilla|superman|batman|spider-?man|thanos|pokemon|jedi|lightsabers?|hogwarts)\b"
)


def _impossible_key(word: str) -> str:
    """One spelling for "Santa's", "santa claus", "zombies", "teleporting" and "teleport"."""

    word = re.sub(r"'s$", "", word.casefold()).replace("-", " ")
    if word.startswith("santa"):
        return "santa"
    if word.startswith("teleport"):
        return "teleport"
    if word.startswith("time travel") or word.startswith("time machine"):
        return "time travel"
    if word.startswith("werewol"):
        return "werewolf"
    return re.sub(r"(?:es|s)$", "", word) if len(word) > 4 else word


def _impossible_words(text: str) -> frozenset[str]:
    return frozenset(_impossible_key(match.group(0)) for match in _IMPOSSIBLE_RE.finditer(_flat(text)))


# Where a clause of a title ends, to tell "Santa needs 32 years" from "Snow
# buried Marina Beach, and Santa loved it".
_COPY_CLAUSE_RE = re.compile(r"\s*[,;:]\s+|\s+-\s+|\s+(?:and|but|as|while|because|so|then|for|like)\s+")


# "need" and "hundred" end in "ed" and are no past tense.
_NOT_PAST = frozenset({
    "need", "speed", "feed", "seed", "hundred", "indeed", "weed", "breed", "bleed", "exceed", "proceed", "succeed",
    "red", "bed", "shed", "sacred", "naked", "wicked", "embed", "biped", "moped",
})
_PARTICLES = frozenset({"out", "up", "away", "off", "down", "over"})


def _is_past(word: str) -> bool:
    return word not in _NOT_PAST and bool(_PAST_RE.fullmatch(word))


def _what_if_strength(sentence: str) -> int:
    """2 for a counterfactual premise ("What if humans vanished?"), 1 for another "what if", else 0."""

    match = _WHAT_IF_RE.search(sentence)
    if not match:
        return 0
    clause = match.group(1)
    subject = (_words(clause) or [""])[0]
    if subject not in {"i", "he", "she", "they", "we", "my", "his", "her"} and _PAST_RE.search(clause):
        return 2
    return 1


def _counterfactual_if(sentence: str) -> bool:
    """A second conditional about the world: "If every human vanished, the subway could flood"."""

    words = _words(sentence)
    for index, word in enumerate(words):
        if word != "if" or (index and words[index - 1] == "what"):
            continue
        subject = words[index + 1] if index + 1 < len(words) else ""
        if not subject or subject in _PERSONAL:
            continue
        modal = next((item for item in range(index + 2, len(words)) if words[item] in _MODALS), None)
        if modal is None:
            continue
        if _PAST_RE.search(" ".join(words[index + 1:modal])):
            return True
    return False


def _third_person_modal(sentence: str) -> bool:
    words = _words(sentence)
    for index, word in enumerate(words):
        if word in _MODALS and (not index or words[index - 1] not in {"i", "you", "we"}):
            return True
        if word.endswith("'d") and word.split("'")[0] in {"he", "she", "it", "that", "this", "there", "they"}:
            return True
    return False


_AFTER_MODAL_SKIP = frozenset({
    "start", "begin", "still", "be", "have", "been", "even", "ever", "really", "actually", "also", "just",
    "easily", "finally", "soon", "then", "get", "become", "not", "never", "all", "simply", "suddenly", "only",
})


def _modal_predicates(sentence: str) -> set[str]:
    """The word a modal governs: "flood" in "could start flooding"."""

    words = _words(sentence)
    found: set[str] = set()
    for index, word in enumerate(words):
        if word not in _MODALS:
            continue
        for item in words[index + 1:index + 5]:
            if item in _AFTER_MODAL_SKIP or item in _STOP_WORDS:
                continue
            if item not in _GENERIC_WORDS and len(item) > 2 and not item[0].isdigit():
                found.add(_root(item))
            break
    return found


@dataclass(frozen=True)
class _Restrictions:
    imaginary: bool = False
    forecast_banned: bool = False
    banned_units: frozenset[str] = frozenset()
    required_modal_roots: frozenset[str] = frozenset()
    requires_modal: bool = False
    banned_phrases: tuple[str, ...] = ()
    # One or two words the creator forbids ("guaranteed", "weight loss"), as
    # (roots, hedge_allowed): hedge_allowed for "do not promise ...", which a "may" answers.
    banned_terms: tuple[tuple[tuple[str, ...], bool], ...] = ()
    # The roots of a longer banned phrase, in order ("green tea burns fat").
    banned_root_runs: tuple[tuple[str, ...], ...] = ()
    modal: str = ""                 # the hedge the creator asked for: "could", "may", "might"
    hedged_pairs: tuple[tuple[str, str], ...] = ()   # what the source itself hedges: ("lower", "blood")
    hedged_figures: frozenset[float] = frozenset()   # the figures it hedges: 50 lakh in "could be close to 50 lakh"


_BAN_CLAUSE_RE = re.compile(r"\b(?:do not|don't|never|no|avoid|without|must not)\b([^.;!?]*)")
_PLURAL_UNITS = ("seconds", "minutes", "hours", "days", "weeks", "months", "years")
_ANY_DURATION_RE = re.compile(r"\b(?:how long|durations?|time ?scales?|timelines?|time ?frames?|countdowns?|exact times?)\b")
_REQUIRED_MODAL_RE = re.compile(r"\b(?:say|use|write|keep)\s+[\"']?(could|might|may|would)\b([^.;!?\"']{0,60})")
# "Never say X", "do not claim X", "do not promise X", "avoid implying X".
_BANNED_PHRASE_RE = re.compile(
    r"\b(?:do not|don't|never|must not|avoid)\s+"
    r"(say|saying|write|writing|mention|mentioning|call it|claim|claiming|state|stating|promise|promising|"
    r"imply|implying|guarantee|guaranteeing)\s+(?:that\s+)?([^.;!?]{2,80})"
)
_HEDGEABLE_BANS = frozenset({"promise", "promising", "imply", "implying", "guarantee", "guaranteeing"})
# A list of forbidden things: "it cures or treats diabetes", "burns fat, or causes weight loss".
_BAN_LIST_SPLIT_RE = re.compile(r"\s*,\s*(?:or\s+|nor\s+)?|\s+or\s+|\s+nor\s+")
_SOMEONE = frozenset({"he", "she", "they", "i", "we", "you"})
_NEUTRAL_SUBJECTS = frozenset({"it", "this", "that", "these", "those", "there"})
# "lose weight" breaks "do not promise weight loss".
_BAN_WORD_FORMS = {"lose": "loss", "loses": "loss", "losing": "loss", "lost": "loss"}
_LIGHT_VERBS = frozenset({"help", "helps", "start", "begin", "be", "become", "get", "have", "still", "even", "also",
                          "just", "really", "actually", "easily", "eventually", "soon", "then", "all"})


def _ban_roots(text: str) -> tuple[str, ...]:
    """The content roots of a few words, in order, with "lose" read as "loss"."""

    return tuple(
        _root(_BAN_WORD_FORMS.get(word, word)) for word in _words(text)
        if len(word) > 2 and not word[0].isdigit() and word not in _STOP_WORDS and word not in _GENERIC_WORDS
    )


def _banned_wording(text: str) -> tuple[list[str], list[tuple[tuple[str, ...], bool]], list[tuple[str, ...]]]:
    """(whole phrases, short terms, root runs) the restrictions forbid saying.

    A phrase of three or more words is matched whole, as it always was, and
    also by its roots in order when it holds no "not" of its own ("green tea
    burns fat" is broken by "... and it burns fat"). One or two words are a
    term: "guaranteed", "weight loss", "cures". A subject is carried along a
    list: "whether she died or left" forbids "she died" and "she left", and
    never the word "left" alone.
    """

    phrases: list[str] = []
    terms: list[tuple[tuple[str, ...], bool]] = []
    runs: list[tuple[str, ...]] = []
    for match in _BANNED_PHRASE_RE.finditer(text):
        hedge_allowed = match.group(1) in _HEDGEABLE_BANS
        body = re.sub(r"^(?:whether|if|that)\s+", "", " ".join(_words(match.group(2))))
        subject = ""
        for position, part in enumerate(part for part in _BAN_LIST_SPLIT_RE.split(match.group(2)) if part.strip()):
            words = _words(re.sub(r"^\s*(?:whether|if|that)\s+", "", part))
            # "it is a cure", "it is proven": the claim is the last word or two.
            if len(words) > 2 and words[0] in _NEUTRAL_SUBJECTS:
                claim = [word for word in words[1:] if word not in {"is", "are", "was", "were", "a", "an", "the"}]
                if 1 <= len(claim) <= 2:
                    words = claim
            if not words:
                continue
            if words[0] in _SOMEONE:
                subject = words[0]
            elif subject and position:
                words = [subject, *words]
            phrase = " ".join(words)
            if len(words) >= 3 or words[0] in _SOMEONE:
                if phrase not in phrases:
                    phrases.append(phrase)
                roots = _ban_roots(phrase)
                if len(words) >= 3 and len(roots) >= 2 and not any(is_negator(word) for word in words):
                    runs.append(roots)
                continue
            kept = [word for word in words if word not in _NEUTRAL_SUBJECTS]
            roots = _ban_roots(" ".join(kept))
            # One short word says too little to forbid ("it", "so").
            if roots and all(len(word) >= 4 for word in kept if word not in _STOP_WORDS):
                terms.append((roots, hedge_allowed))
        # The whole clause too, as before, when it is one phrase with no list in it.
        if len(body.split()) >= 3 and " or " not in f" {body} " and body not in phrases:
            phrases.append(body)
    return phrases, terms, runs


def _hedged_by_source(sentences: Iterable[str], modal: str) -> tuple[set[tuple[str, str]], set[float]]:
    """What the source itself says with the hedge the creator asked for.

    "A ten minute walk may help lower your blood sugar" hedges lowering blood
    sugar; "The total could be close to 50 lakh" hedges the figure. Copy that
    states either without a hedge does what "say may" forbids.
    """

    pairs: set[tuple[str, str]] = set()
    figures: set[float] = set()
    for sentence in sentences:
        words = _words(sentence)
        for index, word in enumerate(words):
            if word != modal:
                continue
            rest = words[index + 1:index + 9]
            verb_at = next((item for item, value in enumerate(rest)
                            if value not in _LIGHT_VERBS and value not in _STOP_WORDS and len(value) > 2
                            and not value[0].isdigit() and value not in _NUMBER_VOCABULARY), None)
            if verb_at is not None and rest[verb_at] not in _GENERIC_WORDS:
                target = next((value for value in rest[verb_at + 1:verb_at + 5]
                               if len(value) > 2 and not value[0].isdigit() and value not in _STOP_WORDS
                               and value not in _GENERIC_WORDS and value not in _NUMBER_VOCABULARY), "")
                if target:
                    pairs.add((_root(rest[verb_at]), _root(target)))
            # Only the modal's own clause: "could flood ..., because pumps remove 13 million gallons" hedges no figure.
            position = sentence.find(f" {modal} ")
            clause = re.split(r"[,;:]|\bbecause\b|\bbut\b", sentence[max(position, 0):], maxsplit=1)[0]
            for number in _read_numbers(clause):
                if not number.exempt and not number.vague and (number.scaled or number.unit or number.digits):
                    figures.update(number.values)
    return pairs, figures


def _read_restrictions(text: str, predicates: Iterable[str], source_sentences: Iterable[str] = ()) -> _Restrictions:
    if not text:
        return _Restrictions()
    units: set[str] = set()
    for match in _BAN_CLAUSE_RE.finditer(text):
        clause = match.group(1)
        named = {_TIME_UNIT_WORDS[word] for word in _words(clause) if word in _PLURAL_UNITS}
        if named:
            units |= named
        elif _ANY_DURATION_RE.search(clause):
            units |= set(_TIME_UNIT_WORDS.values())
    required: set[str] = set()
    requires_modal = False
    modal = ""
    pairs: set[tuple[str, str]] = set()
    figures: set[float] = set()
    sentences = list(source_sentences)
    for match in _REQUIRED_MODAL_RE.finditer(text):
        requires_modal = True
        modal = modal or match.group(1)
        required |= _content_roots(match.group(2)) or set(predicates)
        found_pairs, found_figures = _hedged_by_source(sentences, match.group(1))
        pairs |= found_pairs
        figures |= found_figures
    declared = any(_declared_matches(sentence) for sentence in _sentences(text))
    phrases, terms, runs = _banned_wording(text)
    return _Restrictions(
        imaginary=declared, forecast_banned=declared and bool(re.search(r"\bforecast|\bpredict", text)),
        banned_units=frozenset(units), required_modal_roots=frozenset(required), requires_modal=requires_modal,
        banned_phrases=tuple(phrases), banned_terms=tuple(terms), banned_root_runs=tuple(runs), modal=modal,
        hedged_pairs=tuple(sorted(pairs)), hedged_figures=frozenset(figures),
    )


def _declared_matches(sentence: str) -> list[re.Match[str]]:
    """The statements in one sentence that something is imaginary, not those a "do not say" governs.

    "Do not say Santa is not real" declares nothing. A declaration counts
    when no saying-ban ends before it. Every match starts at a word, so "ends
    before it" is one comparison with the first ban's end: the search used to
    be repeated over a longer prefix for each match, which made a
    restriction of n declarations cost n squared.
    """

    ban = _SAYING_BAN_RE.search(sentence)
    limit = ban.end() if ban else len(sentence) + 1
    return [match for match in _DECLARED_RE.finditer(sentence) if match.start() < limit]


def _declared_roots(text: str) -> set[str]:
    """What the restrictions call imaginary: "snow" in "The snow is imaginary. Never suggest it really snowed"."""

    roots: set[str] = set()
    for sentence in _sentences(text):
        matches = _declared_matches(sentence)
        if not matches:
            continue
        # The words before any declaration are the words before the last one,
        # and the words after any are the words after the first: read once.
        before = _content_roots(sentence[:matches[-1].start()])
        after = _content_roots(sentence[matches[0].end():])
        roots |= before | {root for root in after if root not in {"forecast", "predict", "suggest", "real"}}
    return roots


@dataclass(frozen=True)
class _Source:
    text: str
    english: bool
    quote: str
    hypothetical: bool
    declared: frozenset[str]
    predicates: frozenset[str]   # what a "could" governs, or a root two premise clauses share: one is enough
    events: frozenset[str]       # other words of the premise: two are needed
    numbers: _SourceNumbers
    settings: _Settings
    restrictions: _Restrictions = field(default_factory=_Restrictions)
    duration: float | None = None            # the video's stated length in seconds
    names: frozenset[str] = frozenset()      # places and names the script uses
    premise_cores: tuple[str, ...] = ()      # "the sun went out", "every human vanished"
    real_roots: frozenset[str] = frozenset() # words the source uses outside its premise
    scenario: frozenset[str] = frozenset()   # for a declared-imaginary source: the words of the imagined scene
    premise_impossible: frozenset[str] = frozenset()  # impossible beings and powers named in the first two sentences
    timeless: bool = True                    # the source reports nothing recent


_PROPER_RE = re.compile(r"(?<=[a-z,;:] )[A-Z][a-z]+(?:'s)?")


def _proper_roots(text: str) -> set[str]:
    """Roots of words capitalised inside a sentence: places and names."""

    return {_root(match.group(0).casefold()) for match in _PROPER_RE.finditer(normalize_unicode(text).translate(_MARKS))}


def _strip_quote(text: str, quote: str) -> str:
    return text.replace(quote, " ") if quote else text


# Units and fillers name no event: "minutes", "seconds", "right now".
_NOT_EVENTS = frozenset({
    *(_root(word) for word in _UNIT_WORDS if len(word) > 2),
    *(_root(word) for word in ("now", "right", "away", "ago", "later", "soon", "again", "moment", "instant",
                               "today", "tonight", "tomorrow", "yesterday", "long", "same", "spot")),
})


def _premise_core(clause: str) -> str:
    """The subject and verb of a premise: "the sun went out" in "the Sun went out right now".

    Copy that says these words with no "if" before them states the premise as
    something that happened.
    """

    words = _words(clause)
    for index, word in enumerate(words):
        if index and _is_past(word):
            end = index + 2 if index + 1 < len(words) and words[index + 1] in _PARTICLES else index + 1
            core = words[:end]
            return " ".join(core) if words[0] not in _PERSONAL and len(core) >= 2 else ""
    return ""


def _duration_seconds(value: str) -> float | None:
    """A stated length as seconds: "38", "38 seconds", "1:30", "2 minutes" (source_cues.length_seconds)."""

    amount = length_seconds(value)
    return amount if amount and amount > 0 else None


# What shows a source reports something recent. Without any of it the source
# is timeless: honey that never spoils was not "found yesterday".
_SOURCE_RECENCY_RE = re.compile(
    r"\byesterday\b|\btoday\b|\blast (?:night|week|month|year)\b|\bthis (?:morning|week|month|year)\b|"
    r"\brecent(?:ly)?\b|\bjust (?:found|discovered|announced|confirmed|released|launched|happened|dropped|opened)\b|"
    r"\bannounc\w+\b|\blaunch\w*\b|\breleas\w+\b|\bbreaking\b|\bnews\b|\blatest\b|\bupdate[sd]?\b|"
    r"\bnew (?:study|research|report|discovery|update|version|model|finding|evidence)\b|"
    r"\b(?:hours|minutes|moments|days) ago\b"
)


@lru_cache(maxsize=128)
def _analyse(script: str, fields: tuple[tuple[str, str], ...], has_brief: bool) -> _Source:
    brief = dict(fields)
    claim_text = _flat(claim_source_text(script, brief))
    quote = _flat(source_quote(script, brief if has_brief else None))
    content = brief.get("content", "")
    own_script = "\n".join(dict.fromkeys(
        normalize_unicode(part) for part in (script, content) if part and part.strip()
    ))
    narrative = _strip_quote(_flat(own_script), quote)
    angle = _strip_quote(_flat(brief.get("unique_angle", "")), quote)
    restriction_text = _flat("\n".join(
        part for part in (brief.get("claim_restrictions", ""), brief.get("content_constraints", "")) if part
    ))
    english = _is_english(claim_text) if claim_text else False

    cue_sentences: list[str] = []
    cores: list[str] = []
    points = 0
    strong = False
    premise = False  # a "what if" or a supposition, which a later "would" continues
    weak = False
    narrative_sentences = list(dict.fromkeys(_sentences(narrative)))
    for sentence in narrative_sentences:
        strength = _what_if_strength(sentence)
        if strength == 2 or _counterfactual_if(sentence):
            points += 2
            strong = premise = True
            cue_sentences.append(sentence)
            opened = re.search(r"\b(?:what if|if)\b\s*([^,.!?;:]*)", sentence)
            core = _premise_core(opened.group(1)) if opened else ""
            if core:
                cores.append(core)
        elif strength == 1:
            points += 1
            premise = True
            cue_sentences.append(sentence)
        elif _SUPPOSE_RE.search(sentence):
            points += 1
            premise = True
            cue_sentences.append(sentence)
        elif _IMAGINE_RE.search(sentence):
            points += 1
            cue_sentences.append(sentence)
        elif _third_person_modal(sentence):
            weak = True
    if weak and premise:
        points += 1
    genre_text = _flat(" ".join(brief.get(name, "") for name in (
        "target_audience", "creator_intent", "content_constraints", "viewer_promise", "unique_angle", "topic",
    )))
    if _GENRE_RE.search(genre_text):
        points += 1
    restrictions_first = _read_restrictions(restriction_text, ())
    if restrictions_first.requires_modal:
        points += 1
    first_person = sum(1 for word in _words(narrative) if word in _FIRST_PERSON)
    # A personal story asks "what if" about its own real events.
    personal = first_person >= 3
    hypothetical = english and (
        restrictions_first.imaginary or (points >= (3 if personal else 2) and (strong or not personal))
    )

    declared: set[str] = set()
    predicates: set[str] = set()
    events: set[str] = set()
    names: set[str] = set()
    real_roots: set[str] = set()
    scenario: set[str] = set()
    if hypothetical:
        declared = _declared_roots(restriction_text)
        factual: set[str] = _content_roots(_flat(brief.get("factual_claims", "")))
        real_roots = {_root(word) for word in _words(_flat(brief.get("factual_claims", "")))}
        hypothetical_clauses: list[str] = []
        script_clauses: set[str] = set()
        for origin, sentence in [*(("script", item) for item in narrative_sentences),
                                 *(("angle", item) for item in _sentences(angle))]:
            for clause in _CLAUSE_SPLIT_RE.split(sentence):
                if not clause:
                    continue
                if _HABITUAL_RE.search(clause):
                    factual |= _content_roots(clause)
                    real_roots |= {_root(word) for word in _words(clause)}
                elif origin == "script" and sentence in cue_sentences:
                    hypothetical_clauses.append(clause)
                    script_clauses.add(clause)
                elif origin == "angle" and _third_person_modal(clause):
                    hypothetical_clauses.append(clause)
        seen: dict[str, int] = {}
        for clause in hypothetical_clauses:
            roots = _content_roots(clause)
            events |= roots
            predicates |= _modal_predicates(clause)
            if clause in script_clauses:
                for root in roots:
                    seen[root] = seen.get(root, 0) + 1
        # What the premise keeps returning to is its event: "snow" in "Imagine
        # ... footprints in snow" and "cold enough for snow".
        predicates |= {root for root, times in seen.items() if times >= 2}
        # A place or a name is where it happens, not what happens: "MARINA
        # BEACH" on a thumbnail states nothing.
        names = _proper_roots("\n".join(part for part in (own_script, brief.get("unique_angle", "")) if part))
        # "Minutes", "seconds" and "right now" are how long and when, not what
        # happens: a script that says "eight minutes and twenty seconds" as a
        # fact had "Sunlight takes 8 minutes 20 seconds" refused as its premise.
        events -= factual | names | _NOT_EVENTS
        predicates -= factual | names | _NOT_EVENTS
        if restrictions_first.imaginary:
            # The creator called the event imaginary, so the scene the script
            # paints after it is the imagined one: the sand turning white is
            # no more real than the snow.
            for sentence in narrative_sentences:
                for clause in _CLAUSE_SPLIT_RE.split(sentence):
                    if clause and not _HABITUAL_RE.search(clause):
                        scenario |= _content_roots(clause)
            scenario -= factual | names | _NOT_EVENTS
        else:
            # What the script says outside its premise it says as fact:
            # "The city looked like it ran itself."
            for sentence in narrative_sentences:
                if sentence not in cue_sentences:
                    real_roots |= {_root(word) for word in _words(sentence)}
    source_sentences = [*narrative_sentences, *_sentences(angle)]
    restrictions = _read_restrictions(restriction_text, predicates, source_sentences) if english else _Restrictions()
    return _Source(
        text=claim_text, english=english, quote=quote, hypothetical=bool(hypothetical),
        declared=frozenset(declared), predicates=frozenset(predicates), events=frozenset(events),
        numbers=_source_numbers(claim_text), settings=_source_settings(claim_text), restrictions=restrictions,
        duration=_duration_seconds(brief.get("duration_seconds", "")), names=frozenset(names),
        premise_cores=tuple(dict.fromkeys(cores)), real_roots=frozenset(real_roots), scenario=frozenset(scenario),
        timeless=not _SOURCE_RECENCY_RE.search(claim_text),
        premise_impossible=_impossible_words(" ".join(_script_sentences(own_script)[:2])),
    )


_BRIEF_FIELDS = (
    "content", "topic", *CLAIM_SOURCE_FIELDS, "claim_restrictions", "content_constraints", "target_audience",
    "creator_intent", "video_format", "visual_requirements", "duration_seconds", "field_provenance",
)


def _source(script: Any, brief: dict[str, Any] | None) -> _Source:
    has_brief = isinstance(brief, dict) and bool(brief)
    fields = tuple(
        (name, _field_text(brief.get(name))) for name in _BRIEF_FIELDS
        if name in brief and not isinstance(brief.get(name), dict)
    ) if has_brief else ()
    if has_brief:
        # A length the tool read out of the script ("microwave it for 90
        # seconds") is not the video's length; only the creator's own counts.
        provenance = brief.get("field_provenance")
        noted = provenance.get("duration_seconds") if isinstance(provenance, dict) else None
        if isinstance(noted, dict) and noted.get("source") not in (None, "creator_supplied"):
            fields = tuple(item for item in fields if item[0] != "duration_seconds")
    return _analyse(normalize_unicode(_field_text(script)), fields, has_brief)


def source_is_hypothetical(script: str, brief: dict | None) -> bool:
    """Whether the video's main event is imagined rather than reported.

    True when the creator says so in ``claim_restrictions`` ("the snow is
    imaginary", "never suggest it really ..."), or when the script frames its
    event as a premise: "what if" with a past-tense event, "if every human
    vanished ... could", or two of "imagine", "in this version", "suppose",
    "say he has" and a later "would". One rhetorical "what if I told you" or
    "imagine" in a tutorial, or a personal story's "what if", is not enough.
    """

    return _source(script, brief).hypothetical


def rules_can_read(script: Any, brief: dict | None) -> bool:
    """Whether these rules read this source at all: it has text, and the text is English.

    For a Tamil or Hindi script they return nothing whatever the copy says,
    so a result that lists "rules" as a reader would be untrue.
    """

    source = _source(script, brief)
    return bool(source.text) and source.english


# Where one sentence of a script ends, for the one purpose of deciding what
# "the script's own opening" is: at ". ", "! " or "? " before a word that does
# not start in lower case. Not at ";", an ellipsis or a line break, and not
# after an abbreviation ("U.S. Army", "Mr. Beast", "No. 5"): a cut there once
# made "Army lost the war in a single day." a sentence of a script that says
# it is not true.
_OPENING_END_RE = re.compile(r"([.!?]+)[\"')\]]*\s+(?=[\"'(\[]*(\S))")
_ABBREVIATION_RE = re.compile(r"([A-Za-z]+(?:\.[A-Za-z]+)*)$")
_ABBREVIATIONS = frozenset({
    "mr", "mrs", "ms", "dr", "st", "jr", "sr", "vs", "etc", "no", "mt", "ft", "co", "inc", "ltd", "gen", "col", "lt",
    "sgt", "rev", "prof", "approx", "fig", "est", "dept", "govt", "capt", "gov", "sen", "rep", "ave", "blvd",
})
# What the sentence after an opening says when it takes the opening back or
# turns it into a what-if: "It is false.", "That is what everyone says.",
# "That claim sold millions of pills.", "Imagine that.", "What if that really
# happened?". Wide on purpose: a match only means the opening is sent to a
# reader like any other copy.
_DENIES_RE = re.compile(
    r"\b(?:false|untrue|wrong|incorrect|myths?|lies?|lied|lying|hoax|fake|debunked|misconception|nonsense|rumou?rs?|"
    r"not (?:quite|really|exactly|true|so|the case|real|right)|"
    r"(?:isn't|wasn't|aren't|weren't|is not|was not) (?:quite |really |actually )?(?:true|real|right|so|the case)|"
    r"never happened|didn't happen|did not happen|"
    r"imagine|what if|suppose|pretend|picture (?:that|this)|"
    r"(?:that|this|which)(?: is| was|'s) what (?:\w+ ){0,3}(?:says?|said|thinks?|thought|believes?|believed|claims?|"
    r"claimed|tells?|told|hears?|heard)|"
    r"(?:that|this|the) (?:claim|idea|story|belief|line|ad|advert|headline|theory|legend|tale)|"
    r"(?:everyone|everybody|people|they|many|most|some) (?:says?|said|thinks?|thought|believes?|believed|claims?|claimed)|"
    r"or so|or is it|or (?:do|does|did|can|will|would|have|has) (?:it|they|we|you|he|she)|"
    r"sounds? (?:true|right|real|familiar)|except|actually|in reality|the truth|in truth|but (?:that|it|this))\b"
)


def _ends_in_abbreviation(before: str) -> bool:
    """Whether the words before a full stop end in an abbreviation, so the stop ends no sentence."""

    match = _ABBREVIATION_RE.search(before)
    if not match:
        return False
    token = match.group(1)
    return ("." in token or len(token) == 1 or token.casefold() in _ABBREVIATIONS
            or (len(token) <= 3 and token[0].isupper()))


def _script_sentences(script: Any) -> list[str]:
    """The whole sentences of a script, in order, as the creator wrote them (timestamp lines left out)."""

    text = normalize_unicode(_field_text(script)).translate(_MARKS)
    text = re.sub(r"\s+", " ", " ".join(line for line in text.splitlines() if line.strip() and not timestamp_line(line)))
    text = text.strip()
    sentences: list[str] = []
    start = 0
    for match in _OPENING_END_RE.finditer(text):
        marks, following = match.group(1), match.group(2)
        if following.islower() or not (following.isalpha() or following.isdigit()):
            continue
        if len(marks) > 1 and set(marks) == {"."}:
            continue
        if marks == "." and _ends_in_abbreviation(text[start:match.start()]):
            continue
        sentences.append(text[start:match.end()].strip())
        start = match.end()
    if text[start:].strip():
        sentences.append(text[start:].strip())
    return sentences


def _verbatim_tokens(text: str) -> tuple[str, ...]:
    """The words of a text in order, with every question mark kept: a question is not its statement."""

    from win_engine.analysis.text_tokens import unicode_words

    tokens: list[str] = []
    for index, piece in enumerate(_flat(text).split("?")):
        if index and tokens and tokens[-1] != "?":
            tokens.append("?")
        tokens.extend(unicode_words(piece, min_length=1))
    return tuple(tokens)


def _own_script(script: Any, brief: dict | None) -> str:
    text = _field_text(script)
    if not text.strip() and isinstance(brief, dict):
        text = _field_text(brief.get("content"))
    return text


def source_denies_next(script: Any, sentence_count: int) -> bool:
    """Whether the script takes back or reframes its first ``sentence_count`` sentences right after them.

    "Sharks never get cancer and their cartilage can cure yours. That claim
    sold millions of pills. It is false." Read are the two sentences that
    follow the opening. An opening like that is not the creator's statement
    and is never safe to ship on its own.
    """

    sentences = _script_sentences(script)
    count = max(int(sentence_count or 0), 0)
    return any(_DENIES_RE.search(_flat(sentence)) for sentence in sentences[count:count + 2])


def is_source_verbatim(text: Any, script: Any, brief: dict | None) -> bool:
    """Whether copy is the creator's own statement, word for word: the exact quote or the script's opening.

    True for the whole ``exact_quote`` of the brief, in order, and for the
    first sentence of the script or its first few consecutive sentences,
    hashtags, links, emoji, case and punctuation aside. A question stays a
    question: "Santa is real" is not "Santa is real?". Nothing else counts:
    not a sentence from the middle of the script, not sentences in another
    order, not a sentence cut short, not "13 million" for "thirteen
    million", and no other field of the brief (a viewer promise or an
    on-screen list is not a statement the script makes). An opening the
    script takes back or reframes in what follows ("It is false.", "Imagine
    that.") is not verbatim either; see ``source_denies_next``.

    The deterministic rules still read verbatim copy: a script's own line
    can state its imagined event as fact.
    """

    words = _verbatim_tokens(_NOT_COPY_RE.sub(" ", _flat(text)))
    if not words or not any(word != "?" for word in words):
        return False
    data = brief if isinstance(brief, dict) else {}
    quote = data.get("exact_quote")
    if isinstance(quote, str) and quote.strip() and _verbatim_tokens(quote) == words:
        return True
    script_text = _own_script(script, data)
    sentences = _script_sentences(script_text)
    for count in range(1, len(sentences) + 1):
        opening = _verbatim_tokens(" ".join(sentences[:count]))
        if len(opening) > len(words):
            return False
        if opening == words:
            return not source_denies_next(script_text, count)
    return False


# ---------------------------------------------------------------------------
# The checks.

_NEWS_RE = re.compile(
    r"\bbreaking news\b|^\W*breaking\s*[:!|-]|\bjust happened\b|\bjust in\b(?!\s+(?:case|time))|\bhappening (?:right )?now\b|"
    r"\bcaught on camera\b|\btoday'?s news\b|\bnews (?:alert|flash|update)\b|\blive (?:footage|updates?)\b|"
    r"\bdeveloping story\b"
)
_RECENCY_RE = re.compile(
    r"\blast night\b|\byesterday\b|\bthis morning\b|\bearlier today\b|\b(?:hours|minutes|moments) ago\b|"
    r"\bconfirmed\b|\bofficially\b|\bit'?s official\b|\bofficials? (?:say|confirm)\w*\b|\breports? (?:say|confirm)\w*\b"
)
# The voice of a report, on any source that reports nothing recent: "Found
# yesterday: 3,000 year old honey", "Scientists confirm honey never spoils",
# "Archaeologists just found ...". Narrower than _RECENCY_RE, which is kept
# for imagined events: "officially my favourite recipe" is ordinary copy, and
# so is "what are you carrying from yesterday": a day word alone reports
# nothing, so it counts only beside a verb of finding or announcing.
_REPORT_VOICE_RE = re.compile(
    r"\b(?:just|newly|recently) (?:found|discovered|announced|confirmed|revealed|released|uncovered|unearthed|"
    r"happened|opened|spotted|detected)\b|"
    r"\b(?:scientists|researchers|experts|archaeologists|astronomers|doctors|officials|authorities|police|nasa|"
    r"isro|imd|studies|(?:a )?new stud(?:y|ies)|new research)\s+(?:just |now |have |has )*"
    r"(?:confirm|announc|reveal|discover|warn)\w*\b|"
    r"\bnew (?:study|discovery|research|finding|report|evidence)\b"
)
_REPORT_DAY_RE = re.compile(
    r"\byesterday\b|\blast night\b|\bthis morning\b|\bearlier today\b|\bthis week\b|\b(?:hours|minutes|moments|days) ago\b"
)
_REPORT_VERB_RE = re.compile(
    r"\b(?:found|discovered|announced|confirmed|revealed|released|uncovered|unearthed|opened|spotted|detected|"
    r"reported|recorded|captured|filmed)\b"
)


def _report_voice(unit: str) -> list[str]:
    """The words of one sentence that give it the voice of a fresh report."""

    found = [match.group(0) for match in _REPORT_VOICE_RE.finditer(unit)]
    if _REPORT_VERB_RE.search(unit):
        found.extend(match.group(0) for match in _REPORT_DAY_RE.finditer(unit))
    return found


_REALITY_RE = re.compile(
    r"\b(?:really|actually) happened\b|\breally did\b|\btrue story\b|\breal footage\b|\bcaught on camera\b|"
    r"\bfor real\b|\b(?:this|it) (?:is|was) real\b|\bnot a drill\b"
)
# Words that say the event took place, whatever stands before them: "Snow in
# Chennai? Yes, it happened", "the dream came true", "snowfall recorded at
# Marina Beach". On an imagined event they undo any "what if" in the same copy.
_HAPPENED_RE = re.compile(
    r"\byes,? (?:it|this|that) (?:really |actually |just )?(?:happened|did|is|was|snowed)\b"
    r"|\b(?:it|this|that) (?:really |actually |just |finally |has |already )+happened\b|\bit happened\b"
    r"|\b(?:came|come|comes) true\b|\bit(?:'s| is) true\b|\bfor the first time in (?:history|\d+ years|decades)\b"
    r"|\b(?:was|were|been|is|are) recorded\b|\brecorded (?:at|in|on|over)\b|\bwhat (?:really |actually )?happened\b"
)
_REALLY_EVENT_RE = re.compile(r"\b(?:really|actually|truly|literally)\s+(?:did\s+)?([a-z]+)")
_FORECAST_RE = re.compile(r"\bforecast\w*\b|\bpredicted\b|\bexpected (?:to|this|in|on)\b|\bweather (?:alert|warning)\b")
_DURATION_LEAD = r"(?:in|within|after|under|for|just|only|takes?|took)"
_DURATION_PHRASE_RE = re.compile(
    rf"\b{_DURATION_LEAD}\s+(?:a\s+)?(?:mere\s+|just\s+|only\s+|few\s+|several\s+|couple of\s+)*"
    rf"({'|'.join(_PLURAL_UNITS)})\b"
)
_NOT_COPY_RE = re.compile(r"(?<!\w)[#@][\w-]+|https?://\S+")
# How a report opens on a named place: "The day Chennai froze", "When Marina
# Beach turned white". With no "what if", that is an event told as one that took place.
_TOLD_AS_EVENT_RE = re.compile(
    r"^\W*(?:the (?:day|night|morning|evening|moment|year|week|time|hour|winter|summer|christmas)|when|how|after|"
    r"once|since)\b"
)
_WAKES_UP_TO_RE = re.compile(r"\b(?:wakes?|woke|waking) up to\b")
# "Without warning" and "no doubt" deny nothing that follows them.
_NO_DENIAL_RE = re.compile(
    r"\bwithout (?:warning|notice|a doubt|doubt|question|fail|a trace|exception|hesitation|a word|a sound)\b"
    r"|\bno (?:doubt|wonder|joke|kidding|question)\b"
)


def _duration_units(text: str) -> set[str]:
    """The time units the copy gives a duration in: "in 36 hours", "within days", "a few weeks"."""

    units: set[str] = set()
    for number in _read_numbers(text):
        if number.following and number.following[0] in _TIME_UNIT_WORDS and not number.exempt:
            units.add(_TIME_UNIT_WORDS[number.following[0]])
    for match in _DURATION_PHRASE_RE.finditer(text):
        units.add(_TIME_UNIT_WORDS[match.group(1)])
    return units


def _framed_units(text: str, kind: str) -> list[tuple[str, bool]]:
    """(sentence, framed) for each sentence of a title, a description or a thumbnail line.

    A premise marker frames the sentence it is in and every later one: "What
    if it snowed? Marina Beach turns white." is framed, "Marina Beach turns
    white. Imagine that." is not, because the first line is what a viewer
    reads. A question mark, "can", "may", a wish or "without" frames only its
    own sentence: "Can you believe it? Snow fell on Marina Beach." states the
    snow. Phrases that sound like a frame and assert ("what if I told you",
    "if you missed it") frame nothing.
    """

    units: list[tuple[str, bool]] = []
    carried = False
    for sentence in _sentences(text):
        spoken = _RHETORICAL_RE.sub(" ", sentence)
        premise = bool(_PREMISE_MARKER_RE.search(spoken))
        units.append((sentence, carried or premise or bool(_SENTENCE_MARKER_RE.search(spoken))))
        carried = carried or premise
    return units


def _told_as_happened(unit: str, source: _Source) -> bool:
    """Whether an unframed sentence reports the imagined event as one that took place.

    Three shapes, each with no "what if" of its own: the premise restated
    ("The Sun went out for eight minutes" for "If the Sun went out"); a
    report's opening on one of the script's places ("The day Chennai froze",
    "When Marina Beach turned white"), or the place as the subject of a past
    tense ("Marina Beach turned white this Christmas"), when the script does
    not say that as fact; and "wakes up to" ("Chennai wakes up to a white
    Marina Beach").
    """

    spoken = f" {' '.join(_words(unit))} "
    for core in source.premise_cores:
        position = spoken.find(f" {core} ")
        if position >= 0 and not _negated_before(_words(spoken[:position]), len(_words(spoken[:position])), window=2):
            return True
    words = _words(unit)
    named = [index for index, word in enumerate(words) if _root(word) in source.names]
    if not named:
        return False
    if _WAKES_UP_TO_RE.search(unit):
        return True
    imagined = source.declared | source.predicates | source.events | source.scenario
    opener = bool(_TOLD_AS_EVENT_RE.search(unit))
    for index in named:
        # A past tense within two words after the name: "Chennai froze", "Marina Beach turned".
        for position in range(index + 1, min(index + 3, len(words))):
            verb = words[position]
            if _root(verb) in source.names:
                continue
            if not _is_past(verb) or verb in {"was", "were", "had"}:
                break
            root = _root(verb)
            if root in source.real_roots:
                break
            starts_unit = all(_root(word) in source.names or word in {"the", "a"} for word in words[:index])
            in_script = any(_same_root(root, known) for known in imagined) or any(
                _root(word) in imagined for word in words[position + 1:position + 4])
            # A report's opening needs no more; a bare "<place> <past tense>"
            # must also be about the imagined scene, or say what the script never says.
            if opener or (starts_unit and (in_script or f" {verb} " not in f" {source.text} ")):
                return True
            break
    return False


def _breaks_ban(unit: str, restrictions: _Restrictions) -> str:
    """What a sentence says that the restrictions forbid, in a few words; "" when nothing."""

    words = [_BAN_WORD_FORMS.get(word, word) for word in _words(unit)]
    if not words or _YES_NO_QUESTION_RE.search(unit):
        return ""
    hedged = bool(re.search(r"\b(?:may|might|could)\b", unit))
    for roots, hedge_allowed in restrictions.banned_terms:
        if hedge_allowed and hedged:
            continue
        if _asserted_roots(words, roots) == set(roots):
            # The copy's own words, not their roots ("cures", not "cur").
            said = [word for word in words if len(word) > 2 and any(_same_root(_root(word), root) for root in roots)]
            return f"the restrictions forbid '{' '.join(dict.fromkeys(said))}'"
    for run in restrictions.banned_root_runs:
        position = 0
        last = -1
        for root in run:
            found = next((index for index in range(position, len(words))
                          if len(words[index]) > 2 and _same_root(_root(words[index]), root)), None)
            if found is None:
                break
            position, last = found + 1, found
        else:
            # A "not" anywhere before the last word may deny it: left to the model review.
            if not any(is_negator(word) for word in words[:last + 1]) and "?" not in unit:
                return f"the restrictions forbid saying '{' '.join(run)}'"
    return ""


def _states_without_hedge(unit: str, source: _Source) -> bool:
    """Whether a sentence states plainly what the creator asked to be said with "could" or "may"."""

    restrictions = source.restrictions
    if _POSSIBILITY_MARKER_RE.search(unit):
        return False
    words = _words(unit)
    if restrictions.required_modal_roots and _asserted_roots(words, restrictions.required_modal_roots):
        return True
    roots = [_root(word) for word in words]
    for verb, target in restrictions.hedged_pairs:
        for index, root in enumerate(roots):
            if (_same_root(root, verb) and len(words[index]) > 2 and not _not_asserted(words, index)
                    and any(_same_root(item, target) for item in roots[index + 1:index + 5])):
                return True
    if restrictions.hedged_figures:
        for number in _read_numbers(unit):
            if not number.exempt and set(number.values) & restrictions.hedged_figures and (
                    number.scaled or number.unit or number.digits):
                # "12 lakh" you put in is not the "50 lakh" it could become: the figure itself must be the hedged one.
                return True
    return False


def _impossible_subject(unit: str, source: _Source, states_as_fact: Any) -> bool:
    """Whether an asserted sentence is about the script's own impossible premise and nothing real."""

    if not source.premise_impossible:
        return False
    impossible = {match.group(0) for match in _IMPOSSIBLE_RE.finditer(unit)}
    if not any(_impossible_key(word) in source.premise_impossible for word in impossible):
        return False
    fiction = {_root(part) for word in impossible for part in _words(word)}
    if any(_root(word) in source.names and _root(word) not in fiction for word in _words(unit)):
        return False
    clauses = [clause for clause in _COPY_CLAUSE_RE.split(unit) if clause and clause.strip()]
    rest = [clause for clause in clauses
            if not any(_impossible_key(match.group(0)) in source.premise_impossible
                       for match in _IMPOSSIBLE_RE.finditer(clause))]
    return not any(states_as_fact(clause) for clause in rest)


def fidelity_findings(text: str, *, script: str, brief: dict | None, kind: str) -> list[dict[str, str]]:
    """The issues of ``fidelity_issues``, each with a sentence a creator can read; one per code."""

    brief = brief if isinstance(brief, dict) else None
    source = _source(script, brief)
    copy = _NOT_COPY_RE.sub(" ", _flat(without_versions(normalize_unicode(text)))).strip()
    if not copy or not source.english or not source.text or not _is_english(copy):
        return []
    if source.quote:
        # The quote's own words are the source, whatever they say.
        copy = copy.replace(source.quote, " ").strip()
        if not _words(copy):
            return []
    findings: dict[str, str] = {}

    def add(code: str, detail: str = "") -> None:
        findings.setdefault(code, f"{FIDELITY_MESSAGES[code]}{f' ({detail})' if detail else ''}")

    units = _framed_units(copy, kind)
    # A thumbnail line is never seen alone: it sits beside its title, and every
    # shipped title carries the what-if framing. So a thumbnail line is not
    # asked to frame the imagined event again ("NO HUMANS. NO PUMPS.", "SAND
    # TURNING WHITE"); it is still held to the script's numbers and setting,
    # the restrictions, and news wording, and its own claim that the event is
    # real ("IT REALLY HAPPENED", "TRUE STORY") is reported as news framing.
    if source.hypothetical and kind == "thumbnail":
        for unit, _framed in units:
            spoken = _PREMISE_WHEN_RE.sub(" ", unit)
            real = [match.group(0) for pattern in (_HAPPENED_RE, _REALITY_RE) for match in pattern.finditer(spoken)
                    if not _negated_at(spoken, match.start())]
            if real:
                add("breaking_news_framing", f"'{real[0].strip()}'")
                break
    elif source.hypothetical:
        # Said to have happened: no "what if" earlier in the copy takes that back.
        for unit, _framed in units:
            spoken = _PREMISE_WHEN_RE.sub(" ", unit)
            if any(not _negated_at(spoken, match.start())
                   for pattern in (_HAPPENED_RE, _REALITY_RE) for match in pattern.finditer(spoken)):
                add("hypothetical_stated_as_fact")
                break
        def states_as_fact(unit: str) -> bool:
            unit = _NO_DENIAL_RE.sub(" ", unit)
            words = _words(unit)
            # A label before a colon hides no report: "Santa's Christmas: Marina Beach turned white".
            after_label = unit.split(": ", 1)[1] if ": " in unit else ""
            return bool(_asserted_roots(words, source.declared) or _asserted_roots(words, source.predicates)
                        or len(_asserted_roots(words, source.events)) >= 2 or _told_as_happened(unit, source)
                        or (after_label and _told_as_happened(after_label, source)))

        for unit, framed in units:
            if framed or not states_as_fact(unit):
                continue
            # Copy about the impossible thing itself ("A teleporting Santa
            # needs 32 years") is nobody's idea of a report. Only when that
            # thing is the script's premise, and it stands in the clause that
            # states the event: "Snow buried Marina Beach, and Santa loved
            # it" on a script that mentions Santa once is still a report, and
            # so is anything said to happen at one of the script's real places.
            if _impossible_subject(unit, source, states_as_fact):
                continue
            add("hypothetical_stated_as_fact")
            break

    # A quote's "not even the coldest winters" denies no winter; a quote
    # Short's title is judged against the quote by the gate's own checks.
    conflicts = [] if source.quote else _setting_conflicts(copy, source)
    if conflicts:
        add("setting_contradicts_source", f"the script does not support: {', '.join(conflicts)}")

    numbers = _unsupported_numbers(copy, source, sentences=kind == "description")
    if numbers:
        add("number_not_in_source", f"not in the script: {', '.join(dict.fromkeys(numbers))}")

    restrictions = source.restrictions
    if restrictions.banned_units:
        used = _duration_units(copy) & restrictions.banned_units
        if used:
            add("restricted_claim", f"the restrictions forbid a duration in {', '.join(sorted(used))}s")
    if restrictions.requires_modal:
        for unit, _framed in units:
            if _states_without_hedge(unit, source):
                add("restricted_claim", f"the restrictions ask for '{restrictions.modal or 'could'}', not a statement of fact")
                break
    spoken = f" {' '.join(_words(copy))} "
    for phrase in restrictions.banned_phrases:
        if f" {phrase} " in spoken:
            add("restricted_claim", f"the restrictions forbid saying '{phrase}'")
    if restrictions.banned_terms or restrictions.banned_root_runs:
        for unit, _framed in units:
            broken = _breaks_ban(unit, restrictions)
            if broken:
                add("restricted_claim", broken)
                break
    if restrictions.imaginary:
        imagined = source.declared | source.events
        for unit, framed in units:
            if _REALITY_RE.search(unit):
                add("restricted_claim", "the restrictions say this is imaginary")
            elif not framed and any(
                _same_root(_root(match.group(1)), root)
                for match in _REALLY_EVENT_RE.finditer(unit) for root in imagined
            ):
                add("restricted_claim", "the restrictions say this is imaginary")
            if restrictions.forecast_banned and any(
                not _negated_at(unit, match.start()) for match in _FORECAST_RE.finditer(unit)
            ):
                add("restricted_claim", "the restrictions say never to suggest a forecast")

    news = [match.group(0) for match in _NEWS_RE.finditer(copy) if match.group(0).strip(" :!|-") not in source.text]
    if source.hypothetical:
        news.extend(match.group(0) for match in _RECENCY_RE.finditer(copy) if match.group(0) not in source.text)
    if source.hypothetical or (source.timeless and not source.quote):
        # A call to action ("new videos this week") reports nothing, and a
        # quote Short's copy is reflection, where "yesterday" is a figure of speech.
        for unit, _framed in units:
            if kind == "description" and _CTA_RE.search(unit):
                continue
            news.extend(item for item in _report_voice(unit) if item not in source.text)
    if news:
        add("breaking_news_framing", f"'{news[0].strip()}'")
    return [{"code": code, "message": message} for code, message in findings.items()]


def fidelity_issues(text: str, *, script: str, brief: dict | None, kind: str) -> list[str]:
    """Issue codes for one title, description or thumbnail line; empty when clean.

    ``kind`` is "title", "description" or "thumbnail". Every kind is read
    sentence by sentence (the first lines are what viewers see), and a
    description's calls to action and credit lines are not read as claims.
    A thumbnail line is read beside its title, which carries the what-if
    framing: it never gets ``hypothetical_stated_as_fact``, only the number,
    setting, restriction and news checks.
    """

    return [item["code"] for item in fidelity_findings(text, script=script, brief=brief, kind=kind)]
