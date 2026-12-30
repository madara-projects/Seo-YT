"""Arrange approved text into a channel's upload-ready YouTube description.

The writer and the quality gate decide what a description may say; this module
only puts that text, and the creator's own facts, sources and credits, into the
shape the channel uploads: lead, body, sources, hashtags, credits. It never
writes a sentence of its own. Pure and deterministic: no network, no files.
"""

from __future__ import annotations

import re
import unicodedata
from bisect import bisect_left, bisect_right
from typing import Any

MAX_DESCRIPTION_LENGTH = 4900
DEFAULT_HASHTAG_COUNT = 3
DEFAULT_SOURCES_LABEL = "Sources:"
SHORTS_HASHTAG = "#shorts"
# A hashtag joining this many words, or longer than this, is not one anybody follows.
MADE_UP_HASHTAG_CAPITALS = 3
LONGEST_HASHTAG = 18
# A lead sentence with this share of its words in one fact sentence says the same thing.
NEAR_REPEAT_SHARE = 0.8

# How many neighbouring sentences are compared as one.
_LONGEST_RUN = 8
_CLOSERS = "\"'”’»)\\]"
# Every pattern here is read in time that grows with the text, not with its square: a script may be
# 12,000 characters of anything, and a slow pattern on the way to the answer cannot be stopped.
# A sentence stop, any closing quotes, then a space. It starts only at the first mark of a run: started
# again at every mark, 12,000 of them with no space after took seconds.
_STOP_RE = re.compile(rf"(?<![.!?…।])[.!?…।]+[{_CLOSERS}]*(?=\s)")
_ABBREVIATION_RE = re.compile(
    r"(?:\b(?:dr|mr|mrs|ms|prof|st|vs|no|fig|approx|etc|e\.g|i\.e)|(?<![^\W_])[^\W\d_])\.$", re.IGNORECASE
)
# The longest abbreviation is "approx."; only this many characters before a stop are read for one.
_ABBREVIATION_REACH = 8
# A line break with the spaces around it, started only where the spaces start.
_LINE_BREAK_RE = re.compile(r"(?<!\s)\s*\n\s*")
_WORD_RE = re.compile(r"\S+")
_NOT_SPACE_RE = re.compile(r"\S")
# Emoji and pictographs, with their joiners, skin tones and keycaps, at the very start.
_LEADING_EMOJI_RE = re.compile(
    "^(?:(?:[0-9*]\ufe0f?\u20e3|[\u203c\u2049\u2190-\u21ff\u2300-\u23ff\u24c2\u25a0-\u275a\u275f-\u2767\u2794-\u27bf"
    "\u2900-\u297f\u2b00-\u2bff\u3030\u303d\u3297\u3299\U0001f000-\U0001faff])"
    "[\ufe0e\ufe0f\u200d\u20e3\U000e0020-\U000e007f]*\\s*)+"
)
# "#" at the start of a word, so a link's "#section" is not read as a hashtag.
_HASHTAG_RE = re.compile(r"(?<![^\s(\[\"'“‘,;:.!?])((?:#[^\s#.,;:!?()\[\]\"'“”‘’…।]+)+)")

# Hashtags one after another as a line may end with them; "you are my #1" ends with a rank, not a
# hashtag. Neither pattern has a "$": the run is read once, and where it stops decides.
_ENDING_HASHTAGS_RE = re.compile(r"(?:#(?!\d+(?:[\s#,;|]|$))[^\s#.,;:!?()\[\]\"'“”‘’…।|]+[\s,;|]*)+")
_ENDING_HASHTAGS_START_RE = re.compile(r"(?<![^\s,;|])#")
# What may stand between two hashtags, and a run of hashtags with it.
_SEPARATORS_RE = re.compile(r"[\s,;|]*")
_HASHTAG_RUN_RE = re.compile(r"(?:#\S+[\s,;|]*)+")
# Read from the end of the line: the commas a "#one , #two" list leaves behind.
_ENDING_COMMAS_RE = re.compile(r"(?:[,;|]\s+)*")


def build_description(
    description: str,
    *,
    hashtags: list[str],
    profile: dict,
    exact_quote: str = "",
    script: str = "",
    viewer_line: str = "",
    facts: str = "",
    sources: str = "",
    credits: str = "",
) -> dict:
    """Arrange already-approved text into the channel's upload-ready description. Writes no new claims."""

    settings = (profile or {}).get("description") or {}
    notes: list[str] = []

    text, found_hashtags = _take_hashtags(_clean(description))
    # The writer sometimes opens with a stray emoji; emoji further on are kept.
    text = _LEADING_EMOJI_RE.sub("", text)
    quote = _LEADING_EMOJI_RE.sub("", _one_line(exact_quote))
    viewer_line, own_hashtags = _take_ending_hashtags(_clean(viewer_line))
    facts, credits = _clean(facts), _clean(credits)

    lead = ""
    rest = text
    if settings.get("lead") == "quote":
        lead = quote
        if not quote:
            notes.append("No exact quote was given, so the description starts with its opening line.")
    if not lead:
        lead, _, rest = text.partition("\n\n")
    if not lead:
        lead = " ".join(_script_sentences(_LEADING_EMOJI_RE.sub("", _take_hashtags(_clean(script))[0]))[:2])

    body = _without_repeats(rest, (lead, facts))
    if lead != quote:
        lead = _without_near_repeats(lead, facts)
    if viewer_line and not _contains(f"{lead}\n{body}\n{facts}", viewer_line):
        body = _join(body, viewer_line)
    body = _join(body, facts)

    sources_block = _sources_block(sources, settings.get("sources_label"))
    if not any((lead, body, sources_block, credits, own_hashtags)) and not _normalised_hashtags(hashtags):
        notes.append("There was no text to arrange, so the description is empty.")
        return {"description": "", "hashtags": [], "notes": notes}
    if not lead:
        notes.append("No opening text was given, so the description has no lead line.")

    tags = _hashtag_line(own_hashtags, hashtags, found_hashtags, settings, notes)
    ending = _join(sources_block, " ".join(tags), credits)

    room = MAX_DESCRIPTION_LENGTH - len(_join(lead, ending)) - len("\n\n")
    if body and len(_join(lead, body, ending)) > MAX_DESCRIPTION_LENGTH:
        body = _shorten(body, room)
        notes.append(f"The body was shortened to keep the description within {MAX_DESCRIPTION_LENGTH:,} characters.")
    result = _join(lead, body, ending)
    if len(result) > MAX_DESCRIPTION_LENGTH:
        notes.append(
            f"The description is still over {MAX_DESCRIPTION_LENGTH:,} characters: "
            "the lead, sources, hashtags and credits are never cut."
        )
    return {"description": result, "hashtags": tags, "notes": notes}


def _clean(value: Any) -> str:
    """The text as given, without angle brackets, trailing spaces or extra blank lines."""

    text = str(value or "").replace("\r\n", "\n").replace("\r", "\n")
    text = re.sub(r"[<>]", "", text)
    text = "\n".join(line.rstrip() for line in text.split("\n"))
    return re.sub(r"\n{3,}", "\n\n", text).strip()


def _one_line(value: Any) -> str:
    return _LINE_BREAK_RE.sub(" ", _clean(value))


def _join(*blocks: str) -> str:
    return "\n\n".join(block for block in blocks if block)


def _sources_block(sources: Any, label: Any) -> str:
    label = _one_line(DEFAULT_SOURCES_LABEL if label is None else label)
    text = _one_line(sources)
    if label and text.casefold().startswith(label.casefold()):
        text = text[len(label):].lstrip()
    return f"{label} {text}".strip() if text else ""


# --- Hashtags -------------------------------------------------------------


def _is_tag_character(character: str) -> bool:
    # Marks are the vowel signs of Tamil and Hindi: without them the word breaks.
    return unicodedata.category(character)[0] in "LMN"


def _normalised_hashtags(values: Any) -> list[str]:
    """Each hashtag as "#" + letters and digits, capitals as they arrived, in order, without duplicates."""

    items = [values] if isinstance(values, str) else list(values or [])
    tags: dict[str, str] = {}
    for item in items:
        for piece in str(item or "").split("#"):
            word = "".join(filter(_is_tag_character, unicodedata.normalize("NFC", piece)))
            if word:
                tags.setdefault(word.casefold(), f"#{word}")
    return list(tags.values())


def _is_made_up(tag: str) -> bool:
    """Whether a hashtag joins three or more words; one all in capitals ("#NASA") is a single word."""

    word = tag.lstrip("#")
    capitals = sum(character.isupper() for character in word)
    return len(word) > LONGEST_HASHTAG or (capitals >= MADE_UP_HASHTAG_CAPITALS and not word.isupper())


def _own_hashtag_notes(own: list[str], tags: list[str], wanted: int, shorts_first: bool) -> list[str]:
    """Where the creator's own hashtags stand in the line, and which of them did not fit."""

    used = {tag.casefold() for tag in tags}
    mine = [tag for tag in own if tag.casefold() != SHORTS_HASHTAG]
    kept = [tag for tag in mine if tag.casefold() in used]
    left_out = [tag for tag in mine if tag.casefold() not in used]
    notes: list[str] = []
    if kept:
        subject = "Your own hashtag comes" if len(kept) == 1 else "Your own hashtags come"
        notes.append(f"{subject} {'right after #shorts' if shorts_first else 'first'}.")
    if left_out:
        names = left_out[0] if len(left_out) == 1 else f"{', '.join(left_out[:-1])} and {left_out[-1]}"
        reason = f"this channel uses {wanted} hashtag{'' if wanted == 1 else 's'}"
        if shorts_first and tags:
            reason += " and #shorts is always the first"
        notes.append(f"Left out your own hashtag{'' if len(left_out) == 1 else 's'} {names}: {reason}.")
    return notes


def _take_ending_hashtags(line: str) -> tuple[str, list[str]]:
    """The creator's line without the hashtags it ends with, and those hashtags."""

    at = 0
    while True:
        start = _ENDING_HASHTAGS_START_RE.search(line, at)
        if not start:
            return line, []
        run = _ENDING_HASHTAGS_RE.match(line, start.start())
        if run and run.end() == len(line):
            return line[: start.start()].rstrip(" \t\n,;|"), _normalised_hashtags(run.group())
        # A run that stops before the end holds no later start that reaches it either.
        at = max(run.end() if run else 0, start.end())


def _hashtag_line(
    own: list[str], hashtags: Any, found: list[str], settings: dict, notes: list[str]
) -> list[str]:
    try:
        wanted = max(0, int(settings.get("hashtags", DEFAULT_HASHTAG_COUNT)))
    except (TypeError, ValueError):
        wanted = DEFAULT_HASHTAG_COUNT
    # The creator's own come first and are never judged. The app's follow; the description's, then the
    # channel's standing ones, only fill places left empty.
    arrived = [*_normalised_hashtags(hashtags), *found]
    chosen = {tag.casefold() for tag in own}
    made_up = {
        tag.casefold(): tag for tag in reversed(arrived) if _is_made_up(tag) and tag.casefold() not in chosen
    }
    standing = _normalised_hashtags(settings.get("standing_hashtags"))
    available = _normalised_hashtags([*own, *(tag for tag in arrived if tag.casefold() not in made_up), *standing])
    tags = [tag for tag in available if tag.casefold() != SHORTS_HASHTAG]
    shorts_first = bool(settings.get("shorts_first", True))
    if shorts_first:
        tags.insert(0, SHORTS_HASHTAG)
    tags = tags[:wanted]
    notes.extend(_own_hashtag_notes(own, tags, wanted, shorts_first))
    notes.extend(f"Left out a made-up hashtag: {tag}." for tag in reversed(made_up.values()))
    if len(tags) < wanted:
        notes.append(f"Only {len(tags)} of the {wanted} hashtags this channel uses were available.")
    return tags


class _LineWords:
    """What stands before and after a place in one line, once the hashtags around that place are set aside.

    The line is read once. Asking with a pattern for every hashtag read the line again each time,
    and "(?:#\\S+\\s*)+$" could not settle where a run of joined hashtags ("#a#b#c…") began: 24 of
    them took seconds, and each one more doubled it.
    """

    def __init__(self, line: str) -> None:
        self.line = line
        self.starts: list[int] = []
        self.ends: list[int] = []
        # For each word, the last word up to it that is not a hashtag ("#" and at least one more character).
        self.plain: list[int] = []
        last = -1
        for index, word in enumerate(_WORD_RE.finditer(line)):
            self.starts.append(word.start())
            self.ends.append(word.end())
            if not self._is_hashtag(word.start(), word.end()):
                last = index
            self.plain.append(last)
        runs = [run.span() for run in _HASHTAG_RUN_RE.finditer(line)]
        self.run_starts = [start for start, _ in runs]
        self.run_ends = [end for _, end in runs]

    def _is_hashtag(self, start: int, end: int) -> bool:
        return self.line[start] == "#" and end - start >= 2

    def last_before(self, at: int) -> str:
        """The last character before ``at`` that is not part of the hashtags standing there; "" when there is none."""

        index = bisect_left(self.starts, at) - 1
        if index < 0:
            return ""
        start, end = self.starts[index], min(self.ends[index], at)
        if self._is_hashtag(start, end):
            index = self.plain[index - 1] if index else -1
            if index < 0:
                return ""
            start, end = self.starts[index], self.ends[index]
        # "word#tag": the hashtag begins inside the word, and the word before it is what is left.
        inner = self.line.find("#", start + 1, end - 1)
        return self.line[inner - 1 if inner != -1 else end - 1]

    def first_after(self, at: int) -> str:
        """The first character after ``at`` that is not part of the hashtags standing there; "" when there is none."""

        line = self.line
        start = _SEPARATORS_RE.match(line, at).end()
        if line[start:start + 1] == "#" and line[start + 1:start + 2].strip():
            # Every "#" with a character after it lies in one of the runs.
            end = self.run_ends[bisect_right(self.run_starts, start) - 1]
            return line[end:end + 1]
        following = _NOT_SPACE_RE.search(line, at)
        return following.group() if following else ""


def _take_hashtags(text: str) -> tuple[str, list[str]]:
    """The text without its hashtags, and the hashtags it had.

    A hashtag standing in for a word inside a sentence ("Watch #otters sleep")
    keeps the word, so the sentence still reads. "#1" is a rank, not a hashtag.
    """

    found: list[str] = []
    lines: list[str] = []
    for line in text.split("\n"):
        words: list[_LineWords] = []

        def replace(match: re.Match[str], line: str = line, words: list[_LineWords] = words) -> str:
            tags = match.group(1)
            if tags[1:].isdigit():
                return tags
            found.append(tags)
            if not words:
                words.append(_LineWords(line))
            before, after = words[0].last_before(match.start()), words[0].first_after(match.end())
            inside = bool(before) and before not in ".!?…।"
            if (inside and after) or after.islower():
                return tags.lstrip("#").replace("#", " ")
            return ""

        kept = _HASHTAG_RE.sub(replace, line) if "#" in line else line
        if kept != line:
            # The commas of a "#one, #two" list go with it.
            kept = re.sub(r"[ \t]{2,}", " ", kept).strip()
            kept = re.sub(r"^[\s,;|]+", "", kept)
            kept = kept[: len(kept) - _ENDING_COMMAS_RE.match(kept[::-1]).end()]
            if not kept:
                continue
        lines.append(kept)
    return _clean("\n".join(lines)), _normalised_hashtags(found)


# --- Sentences ------------------------------------------------------------


def _sentence_ends(text: str) -> list[int]:
    """Where each sentence ends; a line break ends one unless the next line carries it on."""

    ends = {len(text)} if text else set()
    for match in _STOP_RE.finditer(text):
        following = _NOT_SPACE_RE.search(text, match.end())
        continues = bool(following) and following.group().islower()
        # Read in place: a copy of the text up to every stop made a long text slow.
        if not continues and not _ABBREVIATION_RE.search(text, max(0, match.end() - _ABBREVIATION_REACH), match.end()):
            ends.add(match.end())
    for match in _LINE_BREAK_RE.finditer(text):
        if "\n\n" in match.group() or not text[match.end():match.end() + 1].islower():
            ends.add(match.start())
    return sorted(ends)


def _sentences(text: str) -> list[str]:
    parts, start = [], 0
    for end in _sentence_ends(text):
        parts.append(text[start:end].strip())
        start = end
    return [part for part in parts if part]


def _script_sentences(script: str) -> list[str]:
    return [re.sub(r"\s+", " ", sentence) for sentence in _sentences(script)]


def _key(text: str) -> str:
    """The words alone, so case and punctuation do not hide a repeat."""

    folded = re.sub(r"['’‘`]", "", unicodedata.normalize("NFKC", text)).casefold()
    return " ".join("".join(c if _is_tag_character(c) else " " for c in folded).split())


def _contains(text: str, wanted: str) -> bool:
    key = _key(wanted)
    return bool(key) and f" {key} " in f" {_key(text)} "


def _runs(sentences: list[str]) -> set[str]:
    """The key of every run of neighbouring sentences: a quote may be punctuated as one sentence or two."""

    keys = [_key(sentence) for sentence in sentences]
    return {
        " ".join(filter(None, keys[start:end]))
        for start in range(len(keys)) for end in range(start + 1, min(start + _LONGEST_RUN, len(keys)) + 1)
    } - {""}


def _without_repeats(text: str, already: tuple[str, ...]) -> str:
    """The text without the sentences ``already`` says."""

    said = set().union(*(_runs(_sentences(item)) for item in already))
    paragraphs = []
    for paragraph in text.split("\n\n"):
        lines = [_sentences(line) for line in paragraph.split("\n")]
        flat = [(row, sentence) for row, line in enumerate(lines) for sentence in line]
        keys = [_key(sentence) for _, sentence in flat]
        dropped: set[int] = set()
        start = 0
        while start < len(flat):
            for end in range(min(start + _LONGEST_RUN, len(flat)), start, -1):
                if " ".join(filter(None, keys[start:end])) in said:
                    dropped.update(range(start, end))
                    start = end
                    break
            else:
                start += 1
        if dropped:
            kept: list[list[str]] = [[] for _ in lines]
            for index, (row, sentence) in enumerate(flat):
                if index not in dropped:
                    kept[row].append(sentence)
            paragraph = "\n".join(" ".join(line) for line in kept if line)
        paragraphs.append(paragraph)
    return _join(*paragraphs)


def _without_near_repeats(lead: str, facts: str) -> str:
    """The lead without the sentences one of the facts already says in nearly the same words.

    When the facts say all of it, the first sentence stays: a description needs its opening line.
    """

    said = [set(_key(sentence).split()) for sentence in _sentences(facts)]

    def repeated(sentence: str) -> bool:
        words = _key(sentence).split()
        return bool(words) and any(
            sum(word in fact for word in words) >= NEAR_REPEAT_SHARE * len(words) for fact in said
        )

    lines = [_sentences(line) for line in lead.split("\n")]
    kept = [[sentence for sentence in line if not repeated(sentence)] for line in lines]
    if kept == lines:
        return lead
    return "\n".join(" ".join(line) for line in kept if line) or _sentences(lead)[0]


def _shorten(body: str, room: int) -> str:
    """The longest start of ``body`` that ends with a sentence and fits."""

    fitting = [end for end in _sentence_ends(body) if end <= room]
    return body[: fitting[-1]].rstrip() if fitting else ""
