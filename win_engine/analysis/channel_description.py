"""Arrange approved text into a channel's upload-ready YouTube description.

The writer and the quality gate decide what a description may say; this module
only puts that text, and the creator's own facts, sources and credits, into the
shape the channel uploads: lead, body, sources, hashtags, credits. It never
writes a sentence of its own. It leaves text out in four cases only: a sentence
said twice, a body too long for YouTube, a writer's sentence that names what the
creator asked to keep back, and, for a channel that asks for it, a writer's
sentence that tells how a story ends (``_Ending``). Every sentence left out for
one of the last two reasons is handed back, so the creator can see it.
Pure and deterministic: no network, no files.
"""

from __future__ import annotations

import re
import unicodedata
from bisect import bisect_left, bisect_right
from typing import Any, Sequence

MAX_DESCRIPTION_LENGTH = 4900
DEFAULT_HASHTAG_COUNT = 3
DEFAULT_SOURCES_LABEL = "Sources:"
SHORTS_HASHTAG = "#shorts"
# The other ways a hashtag calls a video a Short. A long video carries none of them.
SHORTS_LABELS = frozenset({
    SHORTS_HASHTAG, "#short", "#ytshorts", "#ytshort", "#youtubeshorts", "#youtubeshort", "#shortsfeed", "#shortsvideo",
})
# A hashtag joining this many words, or longer than this, is not one anybody follows.
MADE_UP_HASHTAG_CAPITALS = 3
LONGEST_HASHTAG = 18
# A lead sentence with this share of its words in one fact sentence says the same thing.
NEAR_REPEAT_SHARE = 0.8

# Keeping a story's ending back (see ``_Ending``).
# A script with fewer sentences than this has no ending that can be told apart from the rest.
STORY_FEWEST_SENTENCES = 6
# Somebody the first third of the script's sentences never speaks of is a person the film keeps back.
PEOPLE_SHARE = 3
# The ending is the last quarter of the script's sentences, and never fewer than two.
ENDING_SHARE = 4
ENDING_FEWEST_SENTENCES = 2
# A word shorter than this says too little to give an ending away; a name may be shorter ("Raj").
ENDING_WORD_LENGTH = 4
NAME_LENGTH = 2
# A word the script has only as the first word of sentences is somebody when it opens this many of them.
NAME_OPENINGS = 2
# This many different words that only the ending uses, in one sentence, tell the ending.
ENDING_WORDS_THAT_TELL = 2
# A sentence of the ending with fewer words than this ("She smiled.") may be said again.
ENDING_REPEAT_WORDS = 3

# What the creator asked to keep back (``keep_back``): this many terms are read, each of at least this many letters.
KEEP_BACK_MOST = 20
KEEP_BACK_LETTERS = 2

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
    short: bool = True,
    quote: bool = False,
    keep_back: Sequence[str] = (),
) -> dict:
    """Arrange already-approved text into the channel's upload-ready description. Writes no new claims.

    ``description`` is the writer's text. ``exact_quote``, ``viewer_line`` (who the film is for),
    ``facts``, ``sources`` and ``credits`` are the creator's own words and are never judged or cut
    for what they say. ``script`` gives the opening when nothing else does, and shows the guard
    below who appears late and where the ending is.

    ``short`` says whether the video is a Short. A long video (``short=False``) gets no "#shorts":
    it is not put first, and it is not kept when it arrives among the package's hashtags, the
    description's or the creator's own (theirs is left out with a note). The same goes for the other
    Shorts labels in ``SHORTS_LABELS``, and for a hashtag of the package or the description that ends
    in "shorts" ("#emotionalshorts"; "#shortfilm" and "#shortstory" stay). Every place of the line is
    then free for other hashtags.

    ``quote`` says whether the video is a quote, not a story.

    ``profile["description"]`` may hold, each of them optional:

    * ``lead``: "quote" opens with ``exact_quote``; anything else opens with the writer's first paragraph.
    * ``hashtags``: how many hashtags the line has (3 when missing).
    * ``shorts_first``: whether a Short's line opens with "#shorts" (yes when missing).
    * ``standing_hashtags``: hashtags that fill the places left empty, for every video.
    * ``standing_hashtags_quote``: the same, used only when ``quote`` is true; they come before
      ``standing_hashtags``.
    * ``sources_label``: the word before the sources.
    * ``keep_ending_back``: the channel's stories must not have their ending told here.

    What the creator asked to keep back. ``keep_back`` holds words or names the description must
    not name ("his mother", "Kabir", "the call"). It works for every channel, every format, a quote
    or a story, and any script. A sentence of the writer's text that has one of the terms is left
    out. A term is found as whole words, whatever the case; a plain plural and "'s" count
    ("mothers", "Kabir's"); a term of several words must stand as that run of words; a leading
    "his", "her", "my", "the", "a", "an", "their", "our" or "your" in a term is not compared, so
    "his mother" also finds "my mother" and "mother". A hashtag of the package or the description
    that is a term written as one word ("#kabir", "#schoolfriend") is left out too. Empty terms and
    terms of fewer than ``KEEP_BACK_LETTERS`` letters are not read, and no more than
    ``KEEP_BACK_MOST`` terms are. One item may hold several terms with commas between them. Only
    these words are compared: "his mum" is not "his mother".

    Keeping the ending back. Only when ``keep_ending_back`` is set, ``quote`` is false and the
    script has at least ``STORY_FEWEST_SENTENCES`` sentences, the writer's sentences that tell how
    the story ends are left out. A writer's sentence does when it

    * names somebody the film keeps back. That is a family word ("mother", "uncle"; see
      ``_FAMILY_WORDS``) or a name that no sentence of the script's first third uses and a later
      sentence does. A family word counts however it is written. A name is a word the later
      sentences write with a capital letter, and it counts only when the writer's sentence writes
      it with a capital too: "a new story" does not name the "New Year" of the film
      (``_Ending`` has the exact rule); or
    * uses two or more different words that only the ending uses. The ending is the last quarter
      of the script's sentences (at least two). The words must have at least
      ``ENDING_WORD_LENGTH`` letters; "the", "because" and the like do not count, and a plain
      plural is the same word as its singular; or
    * says a sentence of the ending again (one of at least ``ENDING_REPEAT_WORDS`` words that the
      earlier sentences do not say).

    A hashtag of the package or the description that is such a family word or name ("#mother",
    "#kabir") is left out as well.

    This compares words. It does not understand the story. It cannot notice an ending told in
    other words ("his mum" for "his mother", "the woman who raised him"), or told only in words the
    film already used early. It can leave out a harmless sentence: one that speaks of a person the
    film brings in after its first third although that person is no secret, or one that shares
    two words with the ending, such as a "follow for more" line the film itself ends with. A capital
    letter is all it knows of a name, so a place or a festival first heard after the first third
    ("Christmas") counts as one when the writer names it too. Where the script writes no capital
    letters (a name typed small, or a script in Tamil or Hindi) there are no names: only the family
    words, which are English, the two-word rule and the repeated sentence work. A script typed all
    in small letters is not even cut into sentences, so nothing is kept back from it. That is why
    every sentence left out is handed back in ``left_out``, and why ``keep_back`` exists: there the
    creator says what the secret is.

    Both checks read only the writer's text. The creator's quote, ``viewer_line``, ``facts``,
    ``sources`` and ``credits`` are kept as written even when they name the ending or a term, and
    so are the hashtags the creator typed at the end of their line and the channel's standing
    hashtags. A sentence of the writer that only says one of the creator's lines again is not
    counted as left out. When nothing else gives an opening, the script's first two sentences do;
    one of them that names a ``keep_back`` term is not used.

    Returns ``{"description", "hashtags", "notes", "left_out"}``. The notes are short sentences for
    the creator. ``left_out`` is the list of the writer's sentences left out for one of the two
    reasons above, as they were written and in the order they stood; it is empty when there were none.
    """

    settings = (profile or {}).get("description") or {}
    notes: list[str] = []

    text, found_hashtags = _take_hashtags(_clean(description))
    # The writer sometimes opens with a stray emoji; emoji further on are kept.
    text = _LEADING_EMOJI_RE.sub("", text)
    exact = _LEADING_EMOJI_RE.sub("", _one_line(exact_quote))
    viewer_line, own_hashtags = _take_ending_hashtags(_clean(viewer_line))
    facts, credits = _clean(facts), _clean(credits)

    lead = ""
    if settings.get("lead") == "quote":
        lead = exact
        if not exact:
            notes.append("No exact quote was given, so the description starts with its opening line.")

    asked = _asked_terms(keep_back)
    story: list[str] | None = None
    ending: _Ending | None = None
    if settings.get("keep_ending_back") and not quote:
        story = _story_sentences(script)
        if len(story) >= STORY_FEWEST_SENTENCES:
            ending = _Ending(story)

    left_out: list[str] = []
    if text and (asked or ending is not None):
        # What the creator wrote stays, also where the writer says it again.
        text, dropped = _without_what_is_kept_back(text, ending, asked, (lead, viewer_line, facts))
        if dropped:
            # The paragraph that now opens the text may bring a stray emoji of its own.
            text = _LEADING_EMOJI_RE.sub("", text)
            left_out = [sentence for sentence, _ in dropped]
            told = sum(reason == _TELLS_THE_ENDING for _, reason in dropped)
            named = len(dropped) - told
            if told:
                notes.append(f"Left out {told} sentence{' that tells' if told == 1 else 's that tell'} how the film ends.")
            if named:
                notes.append(
                    f"Left out {named} sentence{' that names' if named == 1 else 's that name'} what you asked to keep back."
                )

    rest = text
    if not lead:
        lead, _, rest = text.partition("\n\n")
    if not lead:
        opening = (_story_sentences(script) if story is None else story)[:2]
        lead = " ".join(sentence for sentence in opening if not _names_asked(sentence, asked))

    body = _without_repeats(rest, (lead, facts))
    if lead != exact:
        lead = _without_near_repeats(lead, facts)
    if viewer_line and not _contains(f"{lead}\n{body}\n{facts}", viewer_line):
        body = _join(body, viewer_line)
    body = _join(body, facts)

    sources_block = _sources_block(sources, settings.get("sources_label"))
    if not any((lead, body, sources_block, credits, own_hashtags)) and not _normalised_hashtags(hashtags):
        notes.append("There was no text to arrange, so the description is empty.")
        return {"description": "", "hashtags": [], "notes": notes, "left_out": left_out}
    if not lead:
        notes.append("No opening text was given, so the description has no lead line.")

    tags = _hashtag_line(
        own_hashtags, hashtags, found_hashtags, settings, notes, short=bool(short), quote=bool(quote),
        asked=_as_hashtags(asked), people=ending.people if ending is not None else frozenset(),
    )
    closing = _join(sources_block, " ".join(tags), credits)

    room = MAX_DESCRIPTION_LENGTH - len(_join(lead, closing)) - len("\n\n")
    if body and len(_join(lead, body, closing)) > MAX_DESCRIPTION_LENGTH:
        body = _shorten(body, room)
        notes.append(f"The body was shortened to keep the description within {MAX_DESCRIPTION_LENGTH:,} characters.")
    result = _join(lead, body, closing)
    if len(result) > MAX_DESCRIPTION_LENGTH:
        notes.append(
            f"The description is still over {MAX_DESCRIPTION_LENGTH:,} characters: "
            "the lead, sources, hashtags and credits are never cut."
        )
    return {"description": result, "hashtags": tags, "notes": notes, "left_out": left_out}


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


def _named(tags: list[str]) -> str:
    return tags[0] if len(tags) == 1 else f"{', '.join(tags[:-1])} and {tags[-1]}"


def _shorts_labels(short: bool) -> frozenset[str]:
    """The hashtags that are not judged as hashtags of the film: "#shorts" on a Short, every Shorts label on a long video."""

    return frozenset({SHORTS_HASHTAG}) if short else SHORTS_LABELS


def _own_hashtag_notes(own: list[str], tags: list[str], wanted: int, shorts_first: bool, short: bool = True) -> list[str]:
    """Where the creator's own hashtags stand in the line, and which of them did not fit.

    On a long video (``short`` false) nothing is said about "#shorts" standing in the line, because it
    does not: the creator's own Shorts label is named as left out, with the reason.
    """

    used = {tag.casefold() for tag in tags}
    labels = _shorts_labels(short)
    mine = [tag for tag in own if tag.casefold() not in labels]
    kept = [tag for tag in mine if tag.casefold() in used]
    left_out = [tag for tag in mine if tag.casefold() not in used]
    notes: list[str] = []
    if not short:
        shorts_labels = [tag for tag in own if tag.casefold() in labels]
        if shorts_labels:
            notes.append(f"Left out {_named(shorts_labels)}: this is a long video.")
    if kept:
        subject = "Your own hashtag comes" if len(kept) == 1 else "Your own hashtags come"
        notes.append(f"{subject} {'right after #shorts' if shorts_first else 'first'}.")
    if left_out:
        reason = f"this channel uses {wanted} hashtag{'' if wanted == 1 else 's'}"
        if shorts_first and tags:
            reason += " and #shorts is always the first"
        notes.append(f"Left out your own hashtag{'' if len(left_out) == 1 else 's'} {_named(left_out)}: {reason}.")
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
    own: list[str], hashtags: Any, found: list[str], settings: dict, notes: list[str],
    *, short: bool = True, quote: bool = False, asked: frozenset[str] = frozenset(), people: frozenset[str] = frozenset(),
) -> list[str]:
    """The hashtags of the line, in order; what was left out and why goes to ``notes``.

    A long video (``short`` false) never gets a Shorts label, wherever it came from, and no hashtag of
    the package or the description that ends in "shorts". The channel's ``standing_hashtags_quote``
    are used only for a quote, and come before its ``standing_hashtags``.

    ``asked`` (what the creator asked to keep back, each term as one word) and ``people`` (the family
    words and names a story keeps back) take a hashtag of the package or the description out of the
    line, with a note that names it. A plural is its singular here too ("#mothers"). The creator's own
    hashtags and the channel's standing ones are never judged.
    """

    try:
        wanted = max(0, int(settings.get("hashtags", DEFAULT_HASHTAG_COUNT)))
    except (TypeError, ValueError):
        wanted = DEFAULT_HASHTAG_COUNT
    # The creator's own come first and are never judged. The app's follow; the description's, then the
    # channel's standing ones, only fill places left empty.
    chosen = {tag.casefold() for tag in own}
    arrived: list[str] = []
    kept_back: dict[str, tuple[str, str]] = {}
    for tag in [*_normalised_hashtags(hashtags), *found]:
        folded = tag.casefold()
        if folded not in chosen:
            if not short and folded.endswith("shorts"):
                continue
            word = "".join(_key(tag).split())
            reason = (
                _NAMES_WHAT_WAS_ASKED if word in asked or _stem(word) in asked
                else _TELLS_THE_ENDING if _stem(word) in people else ""
            )
            if reason:
                kept_back.setdefault(folded, (tag, reason))
                continue
        arrived.append(tag)
    made_up = {
        tag.casefold(): tag for tag in reversed(arrived) if _is_made_up(tag) and tag.casefold() not in chosen
    }
    standing = [
        *(_normalised_hashtags(settings.get("standing_hashtags_quote")) if quote else []),
        *_normalised_hashtags(settings.get("standing_hashtags")),
    ]
    available = _normalised_hashtags([*own, *(tag for tag in arrived if tag.casefold() not in made_up), *standing])
    labels = _shorts_labels(short)
    tags = [tag for tag in available if tag.casefold() not in labels]
    shorts_first = short and bool(settings.get("shorts_first", True))
    if shorts_first:
        tags.insert(0, SHORTS_HASHTAG)
    tags = tags[:wanted]
    notes.extend(_own_hashtag_notes(own, tags, wanted, shorts_first, short))
    notes.extend(
        f"Left out a hashtag you asked to keep back: {tag}." if reason == _NAMES_WHAT_WAS_ASKED
        else f"Left out a hashtag that tells how the film ends: {tag}."
        for tag, reason in kept_back.values()
    )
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


def _story_sentences(script: Any) -> list[str]:
    """The sentences of the script as given, without its hashtags and without a stray emoji at the start."""

    return _script_sentences(_LEADING_EMOJI_RE.sub("", _take_hashtags(_clean(script))[0]))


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

    return _without_sentences(text, set().union(*(_runs(_sentences(item)) for item in already)))[0]


def _without_sentences(text: str, said: set[str], why: Any = None) -> tuple[str, list[tuple[str, str]]]:
    """The text without the sentences whose words are in ``said``, and each sentence left out with the reason.

    ``said`` holds keys as ``_runs`` makes them, so sentences punctuated differently still match.
    ``why(sentence, key, repeated)``, when given, is asked about every sentence: ``repeated`` says
    whether ``said`` already takes it out, and the answer is the reason to leave it out, or "" to
    keep it (a repeated sentence goes in any case). The sentences left out come back in the order
    they stood. Lines and paragraphs stay as they were; a paragraph nothing is taken from is not
    touched at all.
    """

    paragraphs = []
    left_out: list[tuple[str, str]] = []
    for paragraph in text.split("\n\n"):
        lines = [_sentences(line) for line in paragraph.split("\n")]
        flat = [(row, sentence) for row, line in enumerate(lines) for sentence in line]
        keys = [_key(sentence) for _, sentence in flat]
        dropped: dict[int, str] = {}
        start = 0
        while start < len(flat):
            for end in range(min(start + _LONGEST_RUN, len(flat)), start, -1):
                if " ".join(filter(None, keys[start:end])) in said:
                    for index in range(start, end):
                        dropped[index] = (why(flat[index][1], keys[index], True) if why is not None else "") or _SAID_AGAIN
                    start = end
                    break
            else:
                reason = why(flat[start][1], keys[start], False) if why is not None else ""
                if reason:
                    dropped[start] = reason
                start += 1
        if dropped:
            left_out.extend((flat[index][1], dropped[index]) for index in sorted(dropped))
            kept: list[list[str]] = [[] for _ in lines]
            for index, (row, sentence) in enumerate(flat):
                if index not in dropped:
                    kept[row].append(sentence)
            paragraph = "\n".join(" ".join(line) for line in kept if line)
        paragraphs.append(paragraph)
    return _join(*paragraphs), left_out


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


# --- Keeping back what the creator asked, and a story's ending -----------

# Why a sentence or a hashtag was left out.
_SAID_AGAIN = "said again"
_TELLS_THE_ENDING = "tells the ending"
_NAMES_WHAT_WAS_ASKED = "names what was asked"


def _stem(word: str) -> str:
    """A plain plural and its singular as one word ("friends", "friend")."""

    return word[:-1] if len(word) >= 4 and word.endswith("s") and not word.endswith("ss") else word


# Words every text uses; they say nothing about an ending. Read without apostrophes, as the words are.
_COMMON_WORDS = frozenset(_stem(word) for word in """
a about above after again against all almost alone along already also although always am among an and another any
anybody anyone anything anyway are around as at away back be became because become been before behind being below
beside between both but by came can cannot cant come could couldnt did didnt do does doesnt doing done dont down
during each either else enough even ever every everybody everyone everything for from get gets getting go goes going
gone got had hadnt has hasnt have havent having he hed hell her here hers herself hes him himself his how however
i id if ill im in into is isnt it its itself ive just keep kept knew know later least less let lets like made make
many may maybe me might mine more most much must my myself near need never next no nobody none nor not nothing now
of off often oh ok okay on once one only onto or other others our ours ourselves out over own perhaps put quite
rather really said same saw say says see seen shall she shed shell shes should shouldnt since so some somebody
someone something sometimes soon still such take than that thats the their theirs them themselves then there theres
these they theyd theyll theyre theyve thing things this those though through till to today together told tonight too
took toward towards under until up upon us very was wasnt we wed well went were werent weve what whatever whats when
where whether which while who whoever whom whose why will with within without wont would wouldnt yes yet you youd
youll your youre yours yourself youve
monday tuesday wednesday thursday friday saturday sunday january february march april june july august september
october november december mr mrs ms dr sir madam
""".split())
# Somebody the first third of a story never speaks of and a later part does is a person the film keeps back.
_FAMILY_WORDS = frozenset(_stem(word) for word in """
mother mom mum mommy mummy mama amma maa father dad daddy papa appa parent parents brother sister wife husband
son daughter grandmother grandma grandfather grandpa grandson granddaughter uncle aunt aunty cousin niece nephew
""".split())

_APOSTROPHES = "'’‘`"
_CLOSING_MARKS = "\"'”’»)]"
# After one of these the next word has a capital whatever it is.
_FRESH_AFTER = ".!?…।:—–"
# "Kabir's" is "Kabir". The letter before and the end of the word after are read in place.
_POSSESSIVE_RE = re.compile(r"(?<=[^\W\d_])['’]s(?![^\W_])")


def _marked_words(sentence: str) -> list[tuple[str, str]]:
    """Each word of a sentence as the comparison reads it, with what its capital says.

    "inside": a capital where only a name has one. "start": a capital where any word has one (the
    first word of the sentence or of a speech, or after a colon or a dash). "loud": the whole word
    in capitals, which says nothing about a name. "": no capital. The sentence is read once.
    """

    marked: list[tuple[str, str]] = []
    fresh = True
    for chunk in _POSSESSIVE_RE.sub("", unicodedata.normalize("NFKC", sentence)).split():
        first = next((index for index, character in enumerate(chunk) if _is_tag_character(character)), -1)
        if first < 0:
            # No word here: a dash or dots start afresh, and so does a quote mark standing alone.
            marks = chunk.rstrip(_CLOSING_MARKS)
            fresh = fresh or not marks or marks[-1] in _FRESH_AFTER
            continue
        last = len(chunk) - next(index for index, character in enumerate(reversed(chunk)) if _is_tag_character(character))
        core = chunk[first:last]
        if core.isalnum():
            words = [core]
        else:
            words = "".join(
                character if _is_tag_character(character) else "" if character in _APOSTROPHES else " " for character in core
            ).split()
        for index, word in enumerate(words):
            if len(word) > 1 and word.isupper():
                mark = "loud"
            elif word[0].isupper():
                # A quote or bracket before the word opens a speech, as the start of the sentence does.
                mark = "start" if index == 0 and (fresh or first > 0) else "inside"
            else:
                mark = ""
            marked.append((_stem(word.casefold()), mark))
        tail = chunk[last:].rstrip(_CLOSING_MARKS)
        # "Dr." and "J." end no sentence: the name after them is a name.
        fresh = (
            bool(tail) and tail[-1] in _FRESH_AFTER
            and not (tail == "." and bool(_ABBREVIATION_RE.search(chunk[:last + 1])))
        )
    return marked


class _Ending:
    """What a story keeps back, read once from the sentences of its script.

    People. The first third of the sentences (``PEOPLE_SHARE``) is where a story sets out who it is
    about. A person is kept back when no sentence of that first third uses the word and a later
    sentence does, and the word is

    * a family word (``_FAMILY_WORDS``). It counts in a writer's sentence however it is written; or
    * a name: a word of at least ``NAME_LENGTH`` letters, not one of the common words, that the later
      sentences write with a capital letter. A name counts in a writer's sentence only when that
      sentence writes it with a capital letter too, so "a new story" does not name the "New Year" the
      film ends on. How sure the script is decides which capital is enough:

      - The later sentences write the word with a capital inside a sentence ("It was Kabir.") and
        never in lower case: any capital in the writer's sentence counts, also the first word
        ("Kabir comes back.") and the word shouted ("KABIR IS BACK.").
      - They write it with a capital inside a sentence and also in lower case ("Happy New Year",
        "a new phone"): only a capital inside the writer's sentence counts.
      - They have it only as the first word of sentences or speeches ("Arjun was ill."), where any
        word has a capital: a capital inside the writer's sentence counts ("It was Arjun."). As the
        first word of the writer's sentence it counts only when the word opens at least
        ``NAME_OPENINGS`` of the later sentences ("Arjun had been ill. Arjun never told anybody."):
        somebody a story is about is named again, and a word that opens one sentence ("Peace is not
        when they stop calling.") is mostly no name.

    The ending. The last quarter of the sentences (``ENDING_SHARE``, at least
    ``ENDING_FEWEST_SENTENCES``). A writer's sentence tells it when it holds
    ``ENDING_WORDS_THAT_TELL`` or more different words that only the ending uses, each of at least
    ``ENDING_WORD_LENGTH`` letters and not one of the common words, or when it says again a sentence
    of the ending of at least ``ENDING_REPEAT_WORDS`` words that the earlier sentences do not say
    (``said`` holds those sentences as ``_runs`` keys).

    It is a comparison of words: an ending told in other words, or in words the story used early,
    passes. Where the script writes no capital letters there are no names, and only the family words,
    the two words of the ending and the repeated sentence are found.
    """

    def __init__(self, story: list[str]) -> None:
        marked = [_marked_words(sentence) for sentence in story]

        third = len(story) // PEOPLE_SHARE
        early = {word for sentence in marked[:third] for word, _ in sentence}
        written: dict[str, set[str]] = {}
        opens: dict[str, int] = {}
        for sentence in marked[third:]:
            for word, mark in sentence:
                if word not in early and word not in _COMMON_WORDS:
                    written.setdefault(word, set()).add("" if mark == "loud" else mark)
                    if mark == "start":
                        opens[word] = opens.get(word, 0) + 1
        self.family = frozenset(word for word in written if word in _FAMILY_WORDS)
        names = {word: marks for word, marks in written.items() if len(word) >= NAME_LENGTH and word not in _FAMILY_WORDS}
        # Names for any capital in the writer's sentence, for a capital inside it, and for one as its first word.
        self.names = frozenset(word for word, marks in names.items() if "inside" in marks and "" not in marks)
        self.names_inside = frozenset(
            word for word, marks in names.items() if marks == {"start"} or ("inside" in marks and "" in marks)
        )
        self.names_opening = frozenset(
            word for word, marks in names.items() if marks == {"start"} and opens[word] >= NAME_OPENINGS
        )
        # A hashtag has no capital to go by: only the words that are surely somebody.
        self.people = self.family | self.names

        count = max(ENDING_FEWEST_SENTENCES, -(-len(story) // ENDING_SHARE))
        known = {word for sentence in marked[:-count] for word, _ in sentence}
        self.only_ending = frozenset(
            word for sentence in marked[-count:] for word, _ in sentence
            if len(word) >= ENDING_WORD_LENGTH and word not in known and word not in _COMMON_WORDS
        )
        self.said = {
            key for key in _runs(story[-count:]) - _runs(story[:-count]) if key.count(" ") >= ENDING_REPEAT_WORDS - 1
        }

    def tells(self, sentence: str) -> bool:
        """Whether a writer's sentence names a person kept back or holds enough words of the ending."""

        found: set[str] = set()
        for word, mark in _marked_words(sentence):
            if word in self.family:
                return True
            if mark and (
                word in self.names
                or (mark == "inside" and word in self.names_inside)
                or (mark == "start" and word in self.names_opening)
            ):
                return True
            if word in self.only_ending:
                found.add(word)
        return len(found) >= ENDING_WORDS_THAT_TELL


# A term the creator asked to keep back is compared without these at its start: "his mother" is "my mother".
_LEADING_WORDS = frozenset("his her my the a an their our your".split())
_TERM_BREAK_RE = re.compile(r"[,;\n]")


def _plain_words(text: str) -> list[str]:
    """The words of a text as terms are compared: no case, "Kabir's" as "Kabir", a plain plural as its singular."""

    return [_stem(word) for word in _key(_POSSESSIVE_RE.sub("", text)).split()]


def _asked_terms(keep_back: Any) -> list[str]:
    """What the creator asked to keep back: each term once, the first ``KEEP_BACK_MOST`` of them.

    A term comes back as its plain words with a space before, between and after them
    (" school friend "), so that looking for it in a sentence written the same way finds whole
    words only, and is one search however long the term is. A leading "his", "the" and the like is
    taken off while another word follows it. One item may hold several terms with commas,
    semicolons or line breaks between them.
    """

    items = [keep_back] if isinstance(keep_back, str) else list(keep_back or ())
    terms: dict[str, None] = {}
    for item in items:
        for piece in _TERM_BREAK_RE.split(str(item or "")):
            words = _plain_words(piece)
            start = 0
            while start < len(words) - 1 and words[start] in _LEADING_WORDS:
                start += 1
            words = words[start:]
            if sum(map(len, words)) >= KEEP_BACK_LETTERS:
                terms.setdefault(f" {' '.join(words)} ")
                if len(terms) == KEEP_BACK_MOST:
                    return list(terms)
    return list(terms)


def _names_asked(sentence: str, asked: list[str]) -> bool:
    """Whether the sentence has one of the terms as whole words standing together."""

    if not asked:
        return False
    words = f" {' '.join(_plain_words(sentence))} "
    return any(term in words for term in asked)


def _as_hashtags(asked: list[str]) -> frozenset[str]:
    """Each term as the one word a hashtag would make of it ("school friend" as "schoolfriend")."""

    return frozenset(term.replace(" ", "") for term in asked)


def _without_what_is_kept_back(
    text: str, ending: _Ending | None, asked: list[str], own: tuple[str, ...],
) -> tuple[str, list[tuple[str, str]]]:
    """The writer's text without the sentences that are kept back, and each of those with the reason.

    A sentence that names a term of ``asked`` is left out for that reason, also when it tells the
    ending too. With ``ending`` given, a sentence that tells how the story ends is left out
    (``_Ending``). A sentence that ``own`` (the creator's own lines) says is never left out for what
    it names: it is the creator's, and it stays in the description in any case. Every text is read once.
    """

    mine = set().union(*(_runs(_sentences(item)) for item in own))
    said = ending.said - mine if ending is not None else set()

    def why(sentence: str, key: str, repeated: bool) -> str:
        if key not in mine and _names_asked(sentence, asked):
            return _NAMES_WHAT_WAS_ASKED
        if repeated:
            return _TELLS_THE_ENDING
        if ending is None or key in mine:
            return ""
        return _TELLS_THE_ENDING if ending.tells(sentence) else ""

    return _without_sentences(text, said, why)
