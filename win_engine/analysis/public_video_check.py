"""What a published video's public data shows, and what it cannot show.

The owner asked why a Short "didn't click". The tool could only grade a title,
description and tags, which YouTube names for search matching, accuracy and
policy, never for the Shorts feed. This module reads the public record of one
video and its channel and separates three things:

* facts (what the public API returns),
* findings, each with the page of YouTube's own guidance it rests on
  (docs/YOUTUBE_SHORTS_GUIDANCE.md), and
* what public data cannot show: the private Analytics figures that YouTube
  names as the Shorts-feed signals.

It never states a cause for low views. A cosmetic finding says so in words.

Everything here is a pure function over dictionaries already fetched; nothing
touches the network or the database. Videos and channels are accepted either
as YouTube Data API v3 resources (``snippet``, ``statistics``, ...) or in the
flat shape ``YouTubeClient.get_video`` / ``get_channel`` return. A field the
caller did not fetch is reported as unknown, never guessed.
"""

from __future__ import annotations

import math
import re
import statistics
import unicodedata
from datetime import datetime, timezone
from typing import Any, Iterable

from win_engine.analysis.keyword_research import youtube_tag_length as _counted_tag_length
from win_engine.analysis.text_tokens import written_hashtags
from win_engine.core.iso_duration import duration_seconds

# --- Sources: every URL below appears in docs/YOUTUBE_SHORTS_GUIDANCE.md ---

SRC_SHORTS_RANKING = "https://support.google.com/youtube/answer/11914225?co=YOUTUBE._YTVideoType%3Dshorts"
SRC_PERFORMANCE_FAQ = "https://support.google.com/youtube/answer/141805"
SRC_SHORTS_VIEWS = "https://support.google.com/youtube/answer/10059070"
SRC_TITLE_TIPS = "https://support.google.com/youtube/answer/12340300"
SRC_DESCRIPTION_TIPS = "https://support.google.com/youtube/answer/12948449"
SRC_HASHTAGS = "https://support.google.com/youtube/answer/6390658"
SRC_TAGS = "https://support.google.com/youtube/answer/146402"
SRC_VIDEO_API = "https://developers.google.com/youtube/v3/docs/videos"
SRC_SHORTS_LINKS = "https://support.google.com/youtube/answer/13748639"
SRC_SHORT_DEFINITION = "https://support.google.com/youtube/answer/15424877"
SRC_VIDEO_LANGUAGE = "https://support.google.com/youtube/answer/6304325"
SRC_TRANSLATIONS = "https://support.google.com/youtube/answer/6289575"
SRC_KIDS = "https://support.google.com/youtube/answer/9528076"
SRC_KIDS_EFFECTS = "https://support.google.com/youtube/answer/9527654"
SRC_AI_DISCLOSURE = "https://support.google.com/youtube/answer/14328491"
SRC_MONETIZATION = "https://support.google.com/youtube/answer/1311392"
SRC_RELATED_VIDEO = "https://support.google.com/youtube/answer/14075157"
# YouTube's own guide to the related video link (14 July 2026): where the closing call to action goes.
SRC_RELATED_VIDEO_GUIDE = "https://blog.youtube/creator-and-artist-stories/youtube-related-videos-traffic-guide/"
# Which features need "Advanced features" on the channel (pinning a comment is one).
SRC_ADVANCED_FEATURES = "https://support.google.com/youtube/answer/9890437"
# What each public and private count includes (TV co-viewers in public views since November 2026).
SRC_VIEW_COUNTS = "https://support.google.com/youtube/answer/12220281"
SRC_SHORTS_ANALYTICS = "https://support.google.com/youtube/answer/12942217?co=YOUTUBE._YTVideoType%3Dshorts"
# The 2022 Creator Insider Q&A on small channels, as reported; the sheet cites it from here.
SRC_SMALL_CHANNELS = "https://www.searchenginejournal.com/youtube-shorts-algorithm-explained/494671/"

# --- Limits YouTube publishes (guidance sections 2 to 5) ---

TITLE_MAX_CHARS = 100
DESCRIPTION_MAX_CHARS = 5000
HASHTAG_MAX = 60
TAGS_MAX_CHARS = 500
TAG_MAX_CHARS = 100
SHORT_MAX_SECONDS = 180
# The owner's rule for every Short made with this tool. YouTube asks for neither.
FIXED_TAGS = ("yt", "shorts")

# --- House choices. YouTube publishes no number for any of these; each finding says so. ---

# Below this age a view count says nothing yet. YouTube names no window at all.
TOO_EARLY_HOURS = 48
# "Limit emoji" is YouTube's whole rule; more than this many is flagged.
TITLE_EMOJI_LIMIT = 2
# Credits are flagged when they are at least this long and at least this share of the text.
CREDITS_MIN_CHARS = 200
CREDITS_SHARE = 0.5
# A channel this small has no audience history for personalization to use.
SMALL_CHANNEL_SUBSCRIBERS = 100
SMALL_CHANNEL_VIDEOS = 5
SMALL_CHANNEL_VIDEOS_SUBSCRIBERS = 1000
# Fewer other Shorts than this is not a baseline.
MIN_COMPARISON_SHORTS = 3
# A first line under both of these is "very short". YouTube gives no length for a first line.
FIRST_LINE_MIN_WORDS = 3
FIRST_LINE_MIN_CHARS = 20

NOT_A_CAUSE = "This would not explain low reach by itself."

_CATEGORIES = {
    "1": "Film & Animation", "2": "Autos & Vehicles", "10": "Music", "15": "Pets & Animals", "17": "Sports",
    "19": "Travel & Events", "20": "Gaming", "22": "People & Blogs", "23": "Comedy", "24": "Entertainment",
    "25": "News & Politics", "26": "Howto & Style", "27": "Education", "28": "Science & Technology",
    "29": "Nonprofits & Activism",
}
_LANGUAGE_NAMES = {
    "en": "English", "ta": "Tamil", "hi": "Hindi", "te": "Telugu", "ml": "Malayalam", "kn": "Kannada",
    "bn": "Bengali", "mr": "Marathi", "gu": "Gujarati", "pa": "Punjabi", "ur": "Urdu", "es": "Spanish",
    "fr": "French", "de": "German", "pt": "Portuguese", "it": "Italian", "id": "Indonesian", "ru": "Russian",
    "ja": "Japanese", "ko": "Korean", "ar": "Arabic", "zh": "Chinese", "tr": "Turkish", "vi": "Vietnamese",
}
# The writing system a language's title is normally written in, where this module can recognise it.
_LANGUAGE_SCRIPTS = {
    "en": "latin", "es": "latin", "fr": "latin", "de": "latin", "pt": "latin", "it": "latin", "id": "latin",
    "tr": "latin", "vi": "latin", "ta": "tamil", "hi": "devanagari", "mr": "devanagari",
}
_SCRIPT_NAMES = {"latin": "Latin letters", "tamil": "Tamil script", "devanagari": "Devanagari script", "other": "another script"}

_URL = re.compile(r"(?:https?://|www\.)[^\s<>\"']+", re.IGNORECASE)
# A link typed without "http". Only a name that ends the way a web address does counts:
#   * a name ending in .com, .org, .net, .edu, .gov, .io, .tv, .ly, .gg or .xyz, with or without
#     a path ("example.com", "Example.com/page"). None of those endings is an ordinary word, so a
#     missing space after a full stop ("the end.in fact", "wait.to see") is not taken for one;
#   * a lower-case name with a path whose ending is one links really use ("t.me/x", "youtu.be/x").
# Every other dotted word is left alone: "Node.js/Express", "Mr.Beast/Dude", "end.Next/line",
# "body.In the morning", "a.m./p.m.", "3.5", "e.g.". "dot.com" is the phrase ("the dot.com
# bubble"), not a site.
_LINK_ENDINGS = (
    "com|org|net|edu|gov|io|co|ly|be|me|ee|gg|to|gle|gl|tv|fm|in|uk|ca|au|de|fr|jp|br|nl|app|dev|ai|info|xyz|link|"
    "page|site|shop|store|online|live|bio|club|biz|cc"
)
_BARE_LINK = re.compile(
    r"(?<![\w@./-])(?![Dd]ot\.com\b)(?:"
    r"(?:[A-Za-z0-9-]+\.)+(?:com|org|net|edu|gov|io|tv|ly|gg|xyz)\b(?:/[^\s<>\"']*)?"
    rf"|(?:[a-z0-9-]+\.)+(?:{_LINK_ENDINGS})/[^\s<>\"']+"
    r")",
)
# A hashtag runs to the next space or punctuation. \w would stop at a Tamil vowel sign.
_HASHTAG = re.compile(r"(?<![\w&])#([^\s#.,;:!?()\[\]{}\"'<>|/\\@&=*\u2026\u201c\u201d\u2018\u2019\u2013\u2014\u2022]+)")
_SHORTS_HASHTAGS = frozenset({"shorts", "youtubeshorts", "ytshorts", "shortsvideo", "shortsfeed"})


# --- Text facts, shared with the upload checklist ---

def find_urls(text: Any) -> list[str]:
    """Links written out in a text, with or without "http", in the order they appear."""

    source = str(text or "")
    found = [(match.start(), match.group(0)) for match in _URL.finditer(source)]
    rest = _URL.sub(lambda match: " " * len(match.group(0)), source)
    found.extend((match.start(), match.group(0)) for match in _BARE_LINK.finditer(rest))
    return [link.rstrip(".,;:!?)") for _, link in sorted(found)]


def extract_hashtags(text: Any) -> list[str]:
    """Hashtags as written, "#" included. A link's "#fragment" and a bare "#1" are not hashtags."""

    without_links = _URL.sub(" ", str(text or ""))
    return [f"#{tag}" for tag in _HASHTAG.findall(without_links) if any(char.isalpha() for char in tag)]


def hashtag_counts(*texts: Any) -> tuple[int, int]:
    """How many hashtags the texts carry: every one written, and how many of those are different.

    YouTube's rule is "more than 60 hashtags" on one video. Its page does not
    say whether a hashtag written twice counts once, so the limit is tested
    on every hashtag written (61 times "#shorts" is 61), which is also how
    this tool's pre-upload gate counts. The second number is only for wording.
    """

    # The one counter the pre-upload gate uses too (text_tokens.written_hashtags),
    # so a package is never over the limit in one check and under it in the other.
    written = written_hashtags(*texts)
    return len(written), len({tag.casefold() for tag in written})


def hashtag_count_words(total: int, different: int) -> str:
    """"80 hashtags (40 different)"; just "3 hashtags" when none is repeated."""

    counted = f"{total:,} hashtag" if total == 1 else f"{total:,} hashtags"
    return counted if different == total else f"{counted} ({different:,} different)"


def script_counts(text: Any) -> dict[str, int]:
    """Letters per writing system (latin, tamil, devanagari, other), links and hashtags left out."""

    plain = _HASHTAG.sub(" ", _URL.sub(" ", str(text or "")))
    counts: dict[str, int] = {}
    for char in plain:
        if "\u0b80" <= char <= "\u0bff":
            name = "tamil"
        elif "\u0900" <= char <= "\u097f":
            name = "devanagari"
        elif char.isalpha():
            name = "latin" if unicodedata.name(char, "").startswith("LATIN") else "other"
        else:
            continue
        counts[name] = counts.get(name, 0) + 1
    return counts


def dominant_script(text: Any) -> str | None:
    """The writing system most of a text's letters belong to; None when it has no letters."""

    counts = script_counts(text)
    return max(counts, key=lambda name: counts[name]) if counts else None


# Codes YouTube still returns under their old spelling.
_LANGUAGE_ALIASES = {"iw": "he", "in": "id", "ji": "yi", "jw": "jv"}
# "zxx" is a real answer: the video has no spoken words.
NO_SPEECH = "zxx"


def language_base(code: Any) -> str | None:
    """"en-IN" and "EN" are "en"; an empty or undetermined code is None."""

    base = str(code or "").strip().replace("_", "-").split("-", 1)[0].casefold()
    base = _LANGUAGE_ALIASES.get(base, base)
    return base if base and base not in {"und", "mul"} else None


def language_name(code: Any) -> str:
    base = language_base(code)
    return _LANGUAGE_NAMES.get(base or "", str(code or "").strip() or "unknown")


def clean_tags(tags: Any) -> list[str]:
    """A tag list from a list or a comma-separated string, blanks removed, order kept."""

    if isinstance(tags, str):
        tags = tags.split(",")
    if not isinstance(tags, (list, tuple)):
        return []
    # Only text is a tag: a null in the list is nothing, not the tag "None".
    return [tag.strip() for tag in tags if isinstance(tag, str) and tag.strip()]


def youtube_tag_length(tags: Any) -> int:
    """Characters YouTube counts against the 500 limit.

    The API's own rule: each separator between tags counts one character, and a
    tag containing a space counts two more, because it is treated as quoted.
    "Foo-Baz" is 7 characters and "Foo Baz" is 9. Counted by the one
    implementation the package's own tag selector uses.
    """

    return _counted_tag_length(clean_tags(tags))


def tag_facts(tags: Any) -> dict[str, Any]:
    """What YouTube's tag rules say about a tag list. Nothing here is a score."""

    cleaned = clean_tags(tags)
    seen: set[str] = set()
    duplicates: list[str] = []
    for tag in cleaned:
        key = tag.casefold()
        if key in seen and tag not in duplicates:
            duplicates.append(tag)
        seen.add(key)
    scripts = sorted({script for tag in cleaned if tag.casefold() not in FIXED_TAGS for script in [dominant_script(tag)] if script})
    return {
        "count": len(cleaned),
        "characters": youtube_tag_length(cleaned),
        "over_limit": youtube_tag_length(cleaned) > TAGS_MAX_CHARS,
        "duplicates": duplicates,
        "single_character": [tag for tag in cleaned if len(tag) == 1],
        "too_long": [tag for tag in cleaned if len(tag) > TAG_MAX_CHARS],
        "scripts": scripts,
        "fixed_present": [tag for tag in FIXED_TAGS if tag in seen],
        "fixed_missing": [tag for tag in FIXED_TAGS if tag not in seen],
        # The owner's rule puts the fixed tags at the end of a Short's list. Nothing of YouTube's reads tag order.
        "fixed_last": sorted(tag.casefold() for tag in cleaned[-len(FIXED_TAGS):]) == sorted(FIXED_TAGS),
    }


def count_emoji(text: Any) -> int:
    """Emoji a reader sees: a joined sequence, a flag or a keycap counts once, a skin tone not at all."""

    count = flags = 0
    joined = False
    characters = str(text or "")
    for index, char in enumerate(characters):
        point = ord(char)
        if point == 0x200D:
            joined = True
            continue
        if point in (0xFE0F, 0x20E3) or 0x1F3FB <= point <= 0x1F3FF:
            continue
        following = characters[index + 1] if index + 1 < len(characters) else ""
        if 0x1F1E6 <= point <= 0x1F1FF:
            flags += 1
        elif (
            0x1F000 <= point <= 0x1FAFF or 0x2600 <= point <= 0x27BF or 0x2300 <= point <= 0x23FF
            or 0x2B00 <= point <= 0x2BFF or point in (0x203C, 0x2049)
            # A plain character shown as an emoji: "1" + keycap, an arrow or "i" + the emoji selector.
            or following in ("\ufe0f", "\u20e3")
        ):
            count += 0 if joined else 1
        joined = False
    return count + (flags + 1) // 2


def longest_caps_run(text: Any) -> list[str]:
    """The longest run of consecutive ALL-CAPS words (two letters or more), hashtags left out.

    A word with a digit in it ("PS5", "CR7") is a name, not shouting, and ends a run.
    """

    plain = _HASHTAG.sub(" ", _URL.sub(" ", str(text or "")))
    best: list[str] = []
    run: list[str] = []
    for word in re.findall(r"[^\W_]+", plain):
        if len(word) >= 2 and word.isalpha() and word.isupper():
            run.append(word)
            if len(run) > len(best):
                best = list(run)
        else:
            run = []
    return best


def is_caps_run(words: list[str]) -> bool:
    """This tool's line for "too much ALL CAPS": three capitalised words in a row, or two when one is a
    full word of five letters or more. Two acronyms side by side ("NASA ISS", "IPL RCB") are not shouting."""

    return len(words) >= 3 or (len(words) == 2 and max(len(word) for word in words) >= 5)


_CREDIT_HEADER = re.compile(
    r"^\W*(?:credits?|attributions?|licen[cs]es?|licensing|sources?|references|music|audio|footage|images?|assets|"
    r"sound effects?|sfx)\W*$",
    re.IGNORECASE,
)
# Wording only a licence notice uses.
_LICENCE_TEXT = re.compile(
    r"\bcreative\s+commons\b|\bcc[\s-]?by\b|\bcc0\b|creativecommons\.org|\blicen[cs]ed\s+under\b"
    r"|\b(?:mit|apache|bsd|gpl|open\s+font|content|standard)\s+licen[cs]e\b|\blicen[cs]e\s*[:(]|\blicen[cs]e\s+\d"
    r"|\ball\s+rights\s+reserved\b",
    re.IGNORECASE,
)
# "Music: ...", "Footage by ...": a credit when what follows names a work or a maker.
_CREDIT_LABEL = re.compile(
    r"^\W*(?:credits?|sources?|courtesy|music|song|track|sound\s+effects?|sfx|footage|clips?|images?|photos?|artwork|"
    r"fonts?)\s*(?:credits?\s*)?(?:by\b|via\b|:)\s*(?P<rest>.+)$",
    re.IGNORECASE,
)
# "Music: why the tritone sounds scary" is a subject line: it goes on as a sentence.
_SENTENCE_START = re.compile(
    r"(?:why|how|what|when|where|who|the|a|an|is|are|this|that|it|we|i|my|your|in|on|if)\b", re.IGNORECASE,
)
_STOCK_LIBRARY = (
    r"(?:pixabay|pexels|unsplash|freesound|wikimedia|incompetech|bensound|epidemic\s+sound|artlist|storyblocks|envato|"
    r"mixkit|videvo|uppbeat)"
)
_FROM_LIBRARY = re.compile(rf"(?:\b(?:from|via|by|on)|:)\s+(?:the\s+)?{_STOCK_LIBRARY}\b", re.IGNORECASE)
_LIBRARY = re.compile(rf"\b{_STOCK_LIBRARY}\b", re.IGNORECASE)
# Words a credit uses and a subject can use too ("how this painting entered the public
# domain"). They mark a credit only on a line built like one: labelled, bracketed or linked.
_CREDIT_WORDS = re.compile(
    r"\bpublic\s+domain\b|\broyalty[\s-]?free\b|\battribution\b|\bfair\s+use\b|\bcopyright\b|\u00a9", re.IGNORECASE,
)
_CREDIT_SHAPE = re.compile(r"^\W*[\w ]{1,30}:|[()\[\]]|https?://|www\.", re.IGNORECASE)
_BRACKET_OR_LINK = re.compile(r"[()\[\]]|https?://|www\.", re.IGNORECASE)
# Bounded repeats: an unbounded \W* before \S+ made a line of 5,000 brackets take over a second.
_GIVEN_BY = re.compile(r"^\W{0,5}(?:\S{1,40}\s+){0,2}(?:courtesy\s+of|provided\s+by)\b", re.IGNORECASE)
_COPYRIGHT_NOTICE = re.compile(r"(?:\u00a9|\bcopyright\b)\s*(?:\(c\)\s*)?\d{4}\b", re.IGNORECASE)
# Calls to action that say nothing about the video. A single verb is not one:
# "Watch what happens to New York when the pumps stop" is a fine first line.
_CALL_TO_ACTION = re.compile(
    r"^\W*(?:please\s+)?(?:like\s*(?:,|and|&)\s*(?:share|subscribe)|subscribe\b|follow\s+(?:me|us|for\s+more)\b|"
    r"thanks?\s+for\s+watching|thank\s+you\s+for\s+watching|link\s+in\s+(?:bio|the\s+description)|don'?t\s+forget\s+to|"
    r"hit\s+the\s+(?:bell|like)|smash\s+(?:the|that)\s+like|check\s+out\s+my|watch\s+(?:till|until)\s+the\s+end)",
    re.IGNORECASE,
)
_KEYWORD_LABEL = re.compile(r"^\W*(?:tags?|keywords?|search\s+terms?|related\s+searches)\s*[:\-]", re.IGNORECASE)
# How each first_line_issue reads after "opens with" / "is".
FIRST_LINE_ISSUE_WORDS = {
    "hashtags": "only hashtags",
    "link": "only a link",
    "credit": "a credit or licence line",
    "call_to_action": "a call to action that does not say what the video is",
    "very_short": "a very short line",
}


def _is_credit_line(line: str) -> bool:
    """A credit or licence line, judged by wording and by shape.

    Stock-library names, "provided by" and "copyright" also turn up in ordinary
    sentences, so they count only on a line built like a credit.
    """

    if _LICENCE_TEXT.search(line) or _FROM_LIBRARY.search(line) or _GIVEN_BY.match(line):
        return True
    words = len(line.split())
    if _COPYRIGHT_NOTICE.search(line) and words <= 8:
        return True
    label = _CREDIT_LABEL.match(line)
    if label and not _SENTENCE_START.match(label.group("rest")):
        if len(label.group("rest").split()) <= 10 or _BRACKET_OR_LINK.search(line):
            return True
    if _LIBRARY.search(line) and _BRACKET_OR_LINK.search(line):
        return True
    return bool(_CREDIT_WORDS.search(line) and _CREDIT_SHAPE.search(line))


def description_facts(description: Any) -> dict[str, Any]:
    """How a description is built: its first line, credits, links, hashtags and keyword lists.

    Each line is one of: hashtags only, a link only, a credit or licence line,
    or ordinary text. A "Credits:" heading makes the lines under it credits,
    up to the next blank line.

    ``first_line_issue`` says why a first line does not say what the video
    is: "hashtags", "link", "credit", "call_to_action" (a line such as
    "Subscribe for more"), "very_short" (under FIRST_LINE_MIN_WORDS words and
    FIRST_LINE_MIN_CHARS characters, this tool's own line), or "" when
    nothing is noted. Length is judged only for a line in Latin letters: a
    Japanese sentence has no spaces to count words by, and a Tamil word
    carries what several English words do. A short line can still name the
    topic ("Octopus anatomy"), so "very_short" is a note, not a fault.
    """

    text = str(description or "")
    kinds: list[tuple[str, str]] = []
    in_credits = False
    previous = ""
    for raw in text.splitlines():
        line = raw.strip()
        if not line:
            previous, in_credits = "", False
            continue
        without_links = _URL.sub(" ", line).strip(" \t-\u2013\u2014:|()[]")
        if all(token.startswith("#") for token in line.split()):
            kind = "hashtags"
        elif _CREDIT_HEADER.match(line):
            in_credits, kind = True, "credit"
        elif in_credits or _is_credit_line(line):
            kind = "credit"
        elif not without_links:
            kind = "credit" if previous == "credit" else "link"
        else:
            kind = "text"
        kinds.append((kind, line))
        previous = kind
    credit_chars = sum(len(line) for kind, line in kinds if kind == "credit")
    text_chars = sum(len(line) for kind, line in kinds if kind != "hashtags")
    first_kind, first_line = kinds[0] if kinds else ("", "")
    words = first_line.split()
    if first_kind != "text":
        first_issue = first_kind
    elif _CALL_TO_ACTION.match(first_line) and len(words) <= 10:
        first_issue = "call_to_action"
    elif (len(words) < FIRST_LINE_MIN_WORDS and len(first_line) < FIRST_LINE_MIN_CHARS
          and dominant_script(first_line) in (None, "latin")):
        first_issue = "very_short"
    else:
        first_issue = ""
    specific = first_kind == "text" and not first_issue
    text_lines = [line for kind, line in kinds if kind == "text"]
    labelled, inferred = _keyword_lists(text_lines)
    return {
        "length": len(text),
        "first_line": first_line,
        "first_line_kind": first_kind,
        "first_line_specific": specific,
        "first_line_issue": first_issue,
        "credit_chars": credit_chars,
        "text_chars": text_chars,
        "credit_share": (credit_chars / text_chars) if text_chars else 0.0,
        "urls": find_urls(text),
        "hashtags": extract_hashtags(text),
        "keyword_lists": [*labelled, *inferred],
        "keyword_lists_labelled": labelled,
        "repeated_sentences": _repeated_sentences(text_lines),
    }


def _shares_a_word(segments: list[str]) -> bool:
    """Three or more segments built on one word ("octopus", "octopus facts", "octopus hearts").

    That repetition is what tells a pasted list of search phrases from a list
    of ingredients, gear, colours or names, which share no word.
    """

    seen: dict[str, int] = {}
    for segment in segments:
        for word in {word.casefold() for word in segment.split() if len(word) >= 3}:
            seen[word] = seen.get(word, 0) + 1
    return max(seen.values(), default=0) >= 3


def _keyword_lists(lines: list[str]) -> tuple[list[str], list[str]]:
    """Lines that read as bare keyword lists: those labelled as such, and those inferred.

    A line labelled "Tags:" or "Keywords:" says what it is. Anything else is
    inferred only from search phrases that repeat a word, on a line with no
    colon, digit or closing full stop: a recipe, a gear list, chapter
    timestamps, a cast list and a sentence that lists things are all left alone.
    """

    labelled: list[str] = []
    inferred: list[str] = []
    column: list[str] = []

    def close_column() -> None:
        if len(column) >= 6 and _shares_a_word(column):
            inferred.append(" / ".join(column))
        column.clear()

    for line in lines:
        if _KEYWORD_LABEL.match(line):
            segments = [part.strip() for part in re.split(r"[,|;\u2022\u00b7]", _KEYWORD_LABEL.sub("", line)) if part.strip()]
            if len(segments) >= 3 and all(len(part.split()) <= 4 for part in segments):
                labelled.append(line)
            close_column()
            continue
        plain = not re.search(r"[:@\d]", line) and not re.search(r"[.!?\u0964]$", line)
        segments = [part.strip() for part in re.split(r"[,|;\u2022\u00b7]", line) if part.strip()]
        if plain and len(segments) >= 6 and all(len(part.split()) <= 4 for part in segments) and _shares_a_word(segments):
            inferred.append(line)
            close_column()
        elif plain and len(segments) == 1 and len(line.split()) <= 3:
            # One phrase per line, six lines in a row, is the same list written downwards.
            column.append(line)
        else:
            close_column()
    close_column()
    return labelled, inferred


def _repeated_sentences(lines: list[str]) -> list[str]:
    counts: dict[str, int] = {}
    first: dict[str, str] = {}
    for line in lines:
        for sentence in re.split(r"(?<=[.!?\u0964])\s+", line):
            key = re.sub(r"\W+", " ", sentence.casefold()).strip()
            if len(key.split()) >= 4:
                counts[key] = counts.get(key, 0) + 1
                first.setdefault(key, sentence.strip())
    return [first[key] for key, count in counts.items() if count >= 3]


# --- Reading the API dictionaries ---

# No public count is near this; a larger number is a malformed record, not a count.
_MAX_COUNT = 10 ** 15
# How deep a YouTube resource may nest before it is not one (a real one is about five deep).
_MAX_DEPTH = 12
_LONE_SURROGATE = re.compile("[\ud800-\udfff]")


def clean_record(value: Any, _depth: int = 0) -> Any:
    """A copy of an API record that is safe to read and to send on as JSON.

    A lone surrogate in a string (which UTF-8 cannot encode) becomes U+FFFD, a
    number that is not finite or is absurdly large becomes None, and a record
    nested deeper than any real resource raises ValueError: it is malformed.
    """

    if isinstance(value, str):
        return _LONE_SURROGATE.sub("\ufffd", value)
    if value is None or isinstance(value, bool):
        return value
    if isinstance(value, int):
        return value if -_MAX_COUNT <= value <= _MAX_COUNT else None
    if isinstance(value, float):
        return value if math.isfinite(value) and abs(value) <= _MAX_COUNT else None
    if isinstance(value, (dict, list, tuple)):
        if _depth >= _MAX_DEPTH:
            raise ValueError("The record is nested too deeply to be a YouTube resource.")
        if isinstance(value, dict):
            return {clean_record(key, _depth + 1): clean_record(item, _depth + 1) for key, item in value.items()}
        return [clean_record(item, _depth + 1) for item in value]
    return value


def _int(value: Any) -> int | None:
    """A count, or None for anything that is not one: text, infinity, a number of hundreds of digits."""

    if isinstance(value, str) and len(value) > 20:
        return None
    try:
        number = int(value)
    except (TypeError, ValueError, OverflowError):
        return None
    return number if -_MAX_COUNT <= number <= _MAX_COUNT else None


def _str(value: Any) -> str | None:
    """A text field as the API should send it: a non-empty string, else None."""

    return value if isinstance(value, str) and value else None


def _scalar(value: Any) -> str | int | None:
    """A category ID as text or a whole number; anything else (a list, an object) is None."""

    return value if isinstance(value, (str, int)) and not isinstance(value, bool) else None


def _flag(value: Any) -> bool | None:
    """YouTube writes some booleans as the strings "true" and "false"."""

    if isinstance(value, bool):
        return value
    text = str(value).strip().casefold() if value is not None else ""
    return True if text == "true" else False if text == "false" else None


def _parse_time(value: Any) -> datetime | None:
    try:
        moment = datetime.fromisoformat(str(value).strip().replace("Z", "+00:00"))
    except (TypeError, ValueError):
        return None
    return moment if moment.tzinfo else moment.replace(tzinfo=timezone.utc)


def _part(resource: dict[str, Any], name: str) -> dict[str, Any] | None:
    """One part of an API resource, or None when it was not requested or is not an object."""

    value = resource.get(name)
    return value if isinstance(value, dict) else None


def _video_facts(video: dict[str, Any]) -> dict[str, Any]:
    """One shape for a video, whichever way it was fetched. None means "not known"."""

    if any(part in video for part in ("snippet", "statistics", "contentDetails", "status")):
        snippet, details, status = _part(video, "snippet"), _part(video, "contentDetails"), _part(video, "status")
        stats = _part(video, "statistics") or {}
        topics = (_part(video, "topicDetails") or {}).get("topicCategories")
        return {
            "id": video.get("id") if isinstance(video.get("id"), str) else None,
            "channel_id": _str((snippet or {}).get("channelId")),
            "title": _str((snippet or {}).get("title")) or "",
            "description": _str((snippet or {}).get("description")) or "",
            # With the snippet fetched, no "tags" key means the video has none.
            "tags": clean_tags(snippet.get("tags")) if snippet is not None else None,
            "published_at": _str((snippet or {}).get("publishedAt")),
            "category_id": str(_scalar(snippet.get("categoryId")) or "") if snippet is not None else None,
            "languages_known": snippet is not None,
            "audio_language": _str((snippet or {}).get("defaultAudioLanguage")),
            "text_language": _str((snippet or {}).get("defaultLanguage")),
            "live": _str((snippet or {}).get("liveBroadcastContent")),
            "duration": _str((details or {}).get("duration")),
            "caption": _flag(details.get("caption")) if details is not None else None,
            "made_for_kids": _flag(status.get("madeForKids")) if status is not None else None,
            "privacy": _str(status.get("privacyStatus")) if status is not None else None,
            "synthetic": _flag(status.get("containsSyntheticMedia")) if status is not None else None,
            "topics": [str(topic).rsplit("/", 1)[-1].replace("_", " ") for topic in topics] if isinstance(topics, list) else [],
            "views": _int(stats.get("viewCount")),
            "likes": _int(stats.get("likeCount")),
            "comments": _int(stats.get("commentCount")),
        }
    # The flat shape of YouTubeClient.get_video. Its "default_language" is the
    # text language or, failing that, the audio language, so it answers neither question.
    separate_languages = "default_audio_language" in video or "default_text_language" in video
    return {
        "id": _str(video.get("video_id")),
        "channel_id": _str(video.get("channel_id")),
        "title": _str(video.get("title")) or "",
        "description": _str(video.get("full_description")) or _str(video.get("description")) or "",
        "tags": clean_tags(video.get("tags")) if video.get("tags") is not None else None,
        "published_at": _str(video.get("published_at")),
        "category_id": str(_scalar(video.get("category_id")) or "") if "category_id" in video else None,
        "languages_known": separate_languages,
        "audio_language": _str(video.get("default_audio_language")),
        "text_language": _str(video.get("default_text_language")),
        "live": _str(video.get("live_broadcast_content")),
        "duration": _str(video.get("duration")),
        "caption": _flag(video.get("caption")),
        "made_for_kids": _flag(video.get("made_for_kids")),
        "privacy": _str(video.get("privacy_status")),
        "synthetic": _flag(video.get("contains_synthetic_media")),
        "topics": [],
        "views": _int(video.get("view_count")),
        "likes": _int(video.get("like_count")),
        "comments": _int(video.get("comment_count")),
    }


def _channel_facts(channel: dict[str, Any] | None) -> dict[str, Any] | None:
    """One shape for a channel. ``*_known`` is false for a field the caller did not fetch."""

    if not isinstance(channel, dict) or not channel:
        return None
    if any(part in channel for part in ("snippet", "statistics", "brandingSettings")):
        snippet, branding = _part(channel, "snippet"), _part(channel, "brandingSettings")
        stats = _part(channel, "statistics") or {}
        brand = _part(branding or {}, "channel") or {}
        hidden = bool(_flag(stats.get("hiddenSubscriberCount")))
        return {
            "title": _str((snippet or {}).get("title")) or _str(brand.get("title")),
            "subscribers": None if hidden else _int(stats.get("subscriberCount")),
            "video_count": _int(stats.get("videoCount")),
            "profile_known": snippet is not None,
            "description": (_str((snippet or {}).get("description")) or _str(brand.get("description")) or "").strip(),
            "country": _str((snippet or {}).get("country")) or _str(brand.get("country")),
            "country_known": snippet is not None,
            "keywords_known": branding is not None,
            "keywords": (_str(brand.get("keywords")) or "").strip(),
        }
    hidden = bool(channel.get("hidden_subscriber_count"))
    return {
        "title": _str(channel.get("title")),
        "subscribers": None if hidden else _int(channel.get("subscriber_count")),
        "video_count": _int(channel.get("video_count")),
        "profile_known": "description" in channel,
        "description": (_str(channel.get("description")) or "").strip(),
        "country": _str(channel.get("country")),
        "country_known": "country" in channel,
        "keywords_known": "keywords" in channel,
        "keywords": (_str(channel.get("keywords")) or "").strip(),
    }


# --- Wording helpers ---

def _finding(finding_id: str, severity: str, title: str, detail: str, source: str) -> dict[str, str]:
    return {"id": finding_id, "severity": severity, "title": title, "detail": detail, "source": source}


def _plural(count: int, word: str) -> str:
    return f"{count:,} {word}" if count == 1 else f"{count:,} {word}s"


def _ordinal(number: int) -> str:
    suffix = "th" if 10 <= number % 100 <= 20 else {1: "st", 2: "nd", 3: "rd"}.get(number % 10, "th")
    return f"{number}{suffix}"


def _age_words(hours: float) -> str:
    if hours < 1:
        return "less than an hour"
    if hours < 72:
        return _plural(int(hours), "hour")
    return _plural(int(hours // 24), "day")


def _quote(text: str, limit: int = 90) -> str:
    text = re.sub(r"\s+", " ", text).strip()
    return f'"{text if len(text) <= limit else text[:limit - 1].rstrip() + "…"}"'


def _quote_end(text: str, limit: int = 90) -> str:
    """A quotation that ends a sentence: no second full stop after one inside the quotation marks."""

    quoted = _quote(text, limit)
    return quoted if quoted[-2] in ".!?\u2026\u0964" else f"{quoted}."


def _join(items: Iterable[str], last: str = "and") -> str:
    items = list(items)
    if len(items) <= 1:
        return items[0] if items else ""
    return f"{', '.join(items[:-1])} {last} {items[-1]}"


# --- Findings ---

def _timing_findings(facts: dict[str, Any], age_hours: float | None, is_short: bool | None) -> list[dict[str, str]]:
    found: list[dict[str, str]] = []
    if age_hours is not None and age_hours < TOO_EARLY_HOURS:
        first_read = " and read Shown in feed in YouTube Studio first." if is_short else "."
        found.append(_finding(
            "too_early", "info", f"Too early to judge: published {_age_words(age_hours)} ago",
            f"This video is {_age_words(age_hours)} old. That is too early to judge it. YouTube names no period after "
            "which a video is finished: it says older videos can take off later, because viewers do not watch in "
            f"date order. So a {'Short' if is_short else 'video'} can still be picked up after a slow start. Look "
            f"again once it is at least {TOO_EARLY_HOURS} hours old ({TOO_EARLY_HOURS} hours is this tool's own rule "
            f"of thumb, not YouTube's){first_read}",
            SRC_PERFORMANCE_FAQ,
        ))
    elif age_hours is None:
        found.append(_finding(
            "age_unknown", "info", "Publish time unknown",
            "The public record gives no usable publish time for this video (none, or one that is still in the "
            "future), so this check cannot say whether it is too early to judge.",
            SRC_VIDEO_API,
        ))
    if facts["views"] is not None and is_short:
        found.append(_finding(
            "views_are_starts", "info", f"{_plural(facts['views'], 'public view')}: what that number counts",
            f"The public count is {_plural(facts['views'], 'view')}. Since 31 March 2025 a Shorts view is counted every "
            "time the Short starts to play or replays, with no minimum watch time. So this number says how often it "
            "started playing, not that anybody watched it. Since November 2026 the public count also includes "
            f"estimated co-viewers on TV screens ({SRC_VIEW_COUNTS}). The stricter count is engaged views (viewers "
            "who stayed past the first seconds, with replays and TV co-viewers left out), which only the channel "
            "owner sees in YouTube Studio.",
            SRC_SHORTS_VIEWS,
        ))
    return found


def _comparison_finding(
    facts: dict[str, Any], channel_videos: list[dict[str, Any]], age_hours: float | None,
) -> dict[str, str]:
    others = []
    for row in channel_videos:
        other = _video_facts(row) if isinstance(row, dict) else None
        if not other or other["id"] == facts["id"] or other["views"] is None:
            continue
        seconds = duration_seconds(other["duration"])
        if seconds is not None and seconds <= SHORT_MAX_SECONDS:
            others.append(other["views"])
    title = "Views beside the channel's other recent Shorts"
    if len(others) < MIN_COMPARISON_SHORTS:
        return _finding(
            "views_vs_channel", "info", title,
            f"The channel has {_plural(len(others), 'other recent public Short')} of up to 3 minutes among its latest "
            f"uploads. That is too few to compare with (at least {MIN_COMPARISON_SHORTS} is this check's own line), "
            "so there is no baseline for this video yet. YouTube's own advice is to compare a Short with the same "
            "channel's other Shorts.",
            SRC_SHORTS_ANALYTICS,
        )
    median = statistics.median(others)
    detail = (
        f"The channel's {len(others)} other recent Shorts have a median of {median:,.0f} public views "
        f"(lowest {min(others):,}, highest {max(others):,})."
    )
    if facts["views"] is not None:
        rank = 1 + sum(1 for views in others if views > facts["views"])
        detail += f" This video has {facts['views']:,}, which ranks {_ordinal(rank)} of {len(others) + 1}."
    if age_hours is not None and age_hours < TOO_EARLY_HOURS:
        detail += f" It is only {_age_words(age_hours)} old and the others have had longer, so the gap says little yet."
    detail += (
        " This is a rough comparison, not a verdict: public views count every start or replay, and older videos have "
        "had more time. The median is used so that one unusually big video does not set the bar."
    )
    return _finding("views_vs_channel", "info", title, detail, SRC_SHORTS_ANALYTICS)


def _channel_findings(channel: dict[str, Any] | None, is_short: bool | None) -> list[dict[str, str]]:
    if channel is None:
        return [_finding(
            "channel_unavailable", "info", "Channel details were not available",
            "The channel's public record could not be read for this check, so nothing is said about the channel.",
            SRC_VIDEO_API,
        )]
    found: list[dict[str, str]] = []
    subscribers, videos = channel["subscribers"], channel["video_count"]
    # A hidden subscriber count is unknown, so it cannot make a channel "small".
    small = subscribers is not None and (
        subscribers < SMALL_CHANNEL_SUBSCRIBERS
        or (videos is not None and videos < SMALL_CHANNEL_VIDEOS and subscribers < SMALL_CHANNEL_VIDEOS_SUBSCRIBERS)
    )
    if small:
        size = _join([_plural(subscribers, "subscriber"), *([_plural(videos, "public video")] if videos is not None else [])])
        line = (
            f"The channel has {size}. By this tool's own line (under {SMALL_CHANNEL_SUBSCRIBERS} subscribers, or under "
            f"{SMALL_CHANNEL_VIDEOS} videos on a channel with under {SMALL_CHANNEL_VIDEOS_SUBSCRIBERS:,} subscribers) "
            "that is a new or very small channel."
        )
        if is_short is False:
            found.append(_finding(
                "channel_new_or_small", "info", f"New or very small channel: {size}",
                f"{line} YouTube says one under-performing video does not by itself hurt a channel. The channel has "
                "little of its own to compare this video with yet.",
                SRC_PERFORMANCE_FAQ,
            ))
        else:
            found.append(_finding(
                "channel_new_or_small", "info", f"New or very small channel: {size}",
                f"{line} That is not a penalty: YouTube staff said in a 2022 Creator Insider Q&A, as reported by Search "
                "Engine Journal, that every Short gets a chance whatever the channel or its number of videos, and "
                "that how it does depends on people choosing to watch rather than skip. What the size does mean is "
                "that the channel has little of its own to compare this video with yet.",
                SRC_SMALL_CHANNELS,
            ))
    if channel["profile_known"]:
        missing: list[str] = []
        notes: list[str] = []
        if not channel["description"]:
            missing.append("description")
            notes.append(
                "With no description, a viewer who opens the channel from this video finds nothing that says what "
                "the channel is about. Writing one for those visitors is this tool's suggestion, not a YouTube rule."
            )
        if channel["country_known"] and not channel["country"]:
            missing.append("country")
            notes.append("No country is set; YouTube says the channel's country setting is not used for recommendations.")
        if channel["keywords_known"] and not channel["keywords"]:
            missing.append("keywords")
            notes.append("No channel keywords are set; the YouTube guidance this tool draws on says nothing about them.")
        if missing:
            found.append(_finding(
                "channel_profile_incomplete", "info", f"The channel has no {_join(missing, 'or')} set",
                f"{' '.join(notes)} {NOT_A_CAUSE}",
                SRC_PERFORMANCE_FAQ,
            ))
    return found


def _title_findings(title: str) -> list[dict[str, str]]:
    found: list[dict[str, str]] = []
    if not title.strip():
        return [_finding("title_missing", "problem", "No title", "YouTube returned no title for this video.", SRC_VIDEO_API)]
    if len(title) > TITLE_MAX_CHARS:
        found.append(_finding(
            "title_too_long", "problem", f"Title is {len(title)} characters",
            f"YouTube's limit for a title is {TITLE_MAX_CHARS} characters.", SRC_VIDEO_API,
        ))
    if "<" in title or ">" in title:
        found.append(_finding(
            "title_angle_brackets", "problem", "Title contains < or >",
            "YouTube does not allow the characters < and > in a title.", SRC_VIDEO_API,
        ))
    hashtags = extract_hashtags(title)
    format_tags = [tag for tag in hashtags if tag[1:].casefold() in _SHORTS_HASHTAGS]
    # Information, not a fault: YouTube allows hashtags in titles and calls #shorts optional.
    if format_tags:
        spent = sum(len(tag) for tag in hashtags)
        found.append(_finding(
            "title_hashtag_shorts", "info", f"{_join(format_tags)} in the title is not needed",
            f"The title contains {_join(hashtags)}. YouTube classifies a video as a Short by its shape (square or "
            "vertical) and its length (up to 3 minutes); none of its current pages on Shorts asks for a #shorts "
            f"hashtag. It is harmless and optional. Here it uses {spent} of the title's {len(title)} characters, and "
            "YouTube's title advice is to keep titles short because viewers may see only part of one. "
            f"{NOT_A_CAUSE}",
            SRC_SHORT_DEFINITION,
        ))
    elif hashtags:
        found.append(_finding(
            "title_hashtags", "info", f"{_plural(len(hashtags), 'hashtag')} inside the title",
            f"The title contains {_join(hashtags)}. Hashtags are allowed in a title and become links to a hashtag "
            f"page, so this breaks no rule. They do take up title space. {NOT_A_CAUSE}",
            SRC_HASHTAGS,
        ))
    caps = longest_caps_run(title)
    if is_caps_run(caps):
        found.append(_finding(
            "title_all_caps", "improve", "A run of words in capitals in the title",
            f"{_quote(' '.join(caps))} is written in capitals. YouTube's advice is to limit ALL CAPS and use it "
            "sparingly for emphasis. It gives no number: three words in capitals in a row, or two when one is a "
            f"full word, is this tool's own line. {NOT_A_CAUSE}",
            SRC_TITLE_TIPS,
        ))
    if re.search(r"!{2,}|\?{2,}", title):
        found.append(_finding(
            "title_repeated_punctuation", "improve", "Repeated ! or ? in the title",
            "YouTube's performance FAQ lists all-caps and repeated exclamation marks among the title styles to "
            f"avoid; this check treats repeated question marks the same way. {NOT_A_CAUSE}",
            SRC_PERFORMANCE_FAQ,
        ))
    emoji = count_emoji(title)
    if emoji > TITLE_EMOJI_LIMIT:
        found.append(_finding(
            "title_emoji", "improve", f"{emoji} emoji in the title",
            f"YouTube's advice is to limit emoji in titles. It gives no number; more than {TITLE_EMOJI_LIMIT} is "
            f"this tool's own line. {NOT_A_CAUSE}",
            SRC_TITLE_TIPS,
        ))
    if not any(item["severity"] in {"problem", "improve"} for item in found):
        found.append(_finding(
            "title_ok", "ok", "Nothing this check reads in the title breaks a rule",
            f"{len(title)} of {TITLE_MAX_CHARS} characters, no run of words in capitals, "
            f"{_plural(emoji, 'emoji') if emoji else 'no emoji'}. This check reads the title's form only; whether it is "
            "accurate to the video cannot be told from public data.",
            SRC_TITLE_TIPS,
        ))
    return found


# The language a script is written in, where the script settles it. Devanagari serves several.
_SCRIPT_LANGUAGES = {"tamil": {"ta"}, "devanagari": {"hi", "mr", "ne", "sa"}}


def _language_findings(facts: dict[str, Any]) -> list[dict[str, str]]:
    if not facts["languages_known"]:
        return []
    audio, text = language_base(facts["audio_language"]), language_base(facts["text_language"])
    title_script = dominant_script(facts["title"])
    found: list[dict[str, str]] = []
    unset = [name for name, value in (("video (spoken) language", audio), ("title and description language", text)) if not value]
    if unset:
        found.append(_finding(
            "language_fields_unset", "improve", f"The {_join(unset)} {'is' if len(unset) == 1 else 'are'} not set",
            f"This video has no {_join(unset)} set. YouTube uses the video language for captions and to help viewers "
            "find videos in their language, and the title and description language must be set before translated "
            "titles can be added. Set the video language to what is spoken and the title and description language "
            "to what is written; YouTube says the video language can be corrected later. YouTube publishes no "
            "figure for what an unset language costs.",
            SRC_VIDEO_LANGUAGE,
        ))
    written = f"written in {_SCRIPT_NAMES[title_script]}" if title_script else "without letters to read a script from"
    # English is not written in Tamil script: a title in a script its declared language never uses
    # means the setting is wrong. (Latin letters under "Tamil" can be Tanglish, so that is not certain.)
    text_script = _LANGUAGE_SCRIPTS.get(text or "")
    setting_wrong = bool(text_script and title_script and title_script != text_script and title_script != "latin")
    if setting_wrong:
        found.append(_finding(
            "language_setting_mismatch", "improve",
            f"Title language is set to {language_name(text)}, but the title is {written}",
            f"The title and description language is set to {language_name(text)}, and the title is {written}. Set it "
            "to the language the title is actually written in: YouTube uses these settings to help viewers find "
            "videos in their language, and translated titles hang on the title language being right. No YouTube "
            "page says a wrong setting lowers reach.",
            SRC_VIDEO_LANGUAGE,
        ))
    if not audio or audio == NO_SPEECH:
        return found
    audio_name = language_name(audio)
    # What the title is written in: the script when it settles the language, else the declared setting.
    script_languages = _SCRIPT_LANGUAGES.get(title_script or "")
    if script_languages:
        if audio in script_languages:
            if text == audio:
                found.append(_finding(
                    "language_ok", "ok", f"Spoken and written language agree: {audio_name}",
                    f"The video language and the title and description language are both set to {audio_name}, and "
                    f"the title is {written}.",
                    SRC_VIDEO_LANGUAGE,
                ))
            return found
        found.append(_finding(
            "language_mismatch", "improve", f"Spoken language {audio_name}, title {written}",
            f"The spoken language is set to {audio_name}, and the title is {written}. A viewer who reads the title "
            f"hears {audio_name}. YouTube documents no penalty for a title in a different language from the audio, so "
            "this cannot be named as a reason for low reach. What YouTube does offer: add a title and description "
            f"in {audio_name} as a translation, which YouTube shows to viewers who use that language and says may "
            "increase reach.",
            SRC_TRANSLATIONS,
        ))
        return found
    expected_script = _LANGUAGE_SCRIPTS.get(audio)
    script_differs = bool(expected_script and title_script and title_script != expected_script)
    if setting_wrong:
        # The finding above already says the title language setting does not match the
        # title. Nothing more is built on that setting: "a viewer who reads the English
        # title" would be untrue of a title written in Japanese.
        pass
    elif text and text != audio:
        text_name = language_name(text)
        found.append(_finding(
            "language_mismatch", "improve", f"Spoken language {audio_name}, title language {text_name}",
            f"The spoken language is set to {audio_name}, and the title and description are set as {text_name} (the "
            f"title is {written}). A viewer who reads the {text_name} title hears {audio_name}. YouTube documents no "
            "penalty for a title in a different language from the audio, so this cannot be named as a reason for "
            "low reach; whether viewers stayed is the Stayed to watch figure in YouTube Studio. What YouTube does "
            "offer: add "
            f"{_article(audio_name)} {audio_name} title and description as a translation (YouTube shows the matching "
            "version to viewers who use that language, and says translated titles and descriptions may increase "
            f"reach), and, on a channel with Advanced features, add {_article(text_name)} {text_name} audio track to "
            "the same video.",
            SRC_TRANSLATIONS,
        ))
    elif script_differs and not text and title_script == "latin":
        # Latin letters under Tamil or Hindi audio can be the same language romanised
        # (Tanglish, Hinglish): the same title with the setting filled in gets this note too.
        found.append(_finding(
            "language_script_note", "info", f"Title {written}, spoken language {audio_name}",
            f"The spoken language is set to {audio_name}, and the title is {written}. That is one language if the "
            f"title is {audio_name} spelled in those letters: then set the title and description language to "
            f"{audio_name} as well. If the title is in another language, set the title and description language to "
            "that language; YouTube documents no penalty for a title in a different language from the audio, and "
            f"what it offers is a title and description in {audio_name} added as a translation, which YouTube "
            "shows to viewers who use that language.",
            SRC_VIDEO_LANGUAGE,
        ))
    elif script_differs and not text:
        found.append(_finding(
            "language_mismatch", "improve", f"Spoken language {audio_name}, title {written}",
            f"The spoken language is set to {audio_name}, and the title is {written}, so the title is not in that "
            "language's own script. YouTube documents no penalty for this, so it cannot be named as a reason for "
            "low reach. What YouTube does offer: set the title and description language to what is actually "
            f"written, then add a title and description in {audio_name} as a translation, which YouTube shows to "
            "viewers who use that language.",
            SRC_TRANSLATIONS,
        ))
    elif script_differs:
        found.append(_finding(
            "language_script_note", "info", f"Title {written}, language set to {audio_name}",
            f"Both languages are set to {audio_name}, and the title is {written}. That is right if the title is "
            f"{audio_name} spelled in those letters. If the title is in another language, set the title and "
            "description language to that language.",
            SRC_VIDEO_LANGUAGE,
        ))
    elif text:
        found.append(_finding(
            "language_ok", "ok", f"Spoken and written language agree: {audio_name}",
            f"The video language and the title and description language are both set to {audio_name}.",
            SRC_VIDEO_LANGUAGE,
        ))
    return found


def _article(word: str) -> str:
    return "an" if word[:1].casefold() in "aeiou" else "a"


def _unique(items: Iterable[str]) -> list[str]:
    """Each item once, first spelling kept: "#shorts" in the title and again in the description is one hashtag."""

    seen: dict[str, str] = {}
    for item in items:
        seen.setdefault(item.casefold(), item)
    return list(seen.values())


def _description_findings(facts: dict[str, Any], is_short: bool | None) -> list[dict[str, str]]:
    info = description_facts(facts["description"])
    found: list[dict[str, str]] = []
    if not facts["description"].strip():
        return [_finding(
            "description_missing", "improve", "No description",
            "The video has no description. YouTube search matches a query against the description as well as the "
            "title, and says the first lines should say what the video is. YouTube names the description for "
            f"search, not for the Shorts feed. {NOT_A_CAUSE}",
            SRC_DESCRIPTION_TIPS,
        )]
    if info["first_line_issue"] == "very_short":
        # A note, not a fault: two words can name the topic ("Octopus anatomy").
        found.append(_finding(
            "description_first_line", "info", "The description opens with a very short line",
            f"The first line is {_quote_end(info['first_line'])} That is under {FIRST_LINE_MIN_WORDS} words and "
            f"{FIRST_LINE_MIN_CHARS} characters, which is this tool's own line for a very short first line; YouTube "
            "gives no length. YouTube's advice is to use the first lines to say what the video is, since that is "
            f"what viewers see first. If these words already do that, there is nothing to change. {NOT_A_CAUSE}",
            SRC_DESCRIPTION_TIPS,
        ))
    elif info["first_line_issue"]:
        kind = FIRST_LINE_ISSUE_WORDS[info["first_line_issue"]]
        found.append(_finding(
            "description_first_line", "improve", f"The description opens with {kind}",
            f"The first line is {_quote_end(info['first_line'])} YouTube's advice is to use the first lines to say what "
            f"the video is, since that is what viewers see first. {NOT_A_CAUSE}",
            SRC_DESCRIPTION_TIPS,
        ))
    if info["credit_chars"] >= CREDITS_MIN_CHARS and info["credit_share"] >= CREDITS_SHARE:
        share = round(info["credit_share"] * 100)
        found.append(_finding(
            "description_credits_share", "improve", f"About {share}% of the description is credits and licence text",
            f"About {info['credit_chars']:,} of the description's {info['text_chars']:,} characters (hashtags not "
            "counted) are credits or licence lines. Credits you owe can stay: keep them short and below the line "
            "that says what the video is. YouTube asks for a unique description for every video, and a long "
            "credit block works against that if it repeats from video to video. The line drawn here (at least "
            f"{CREDITS_MIN_CHARS} characters and {round(CREDITS_SHARE * 100)}% of the text) is this tool's own, not "
            f"YouTube's. {NOT_A_CAUSE}",
            SRC_DESCRIPTION_TIPS,
        ))
    if info["urls"] and is_short:
        # ``is_short`` is this report's reading of the length alone: the public API never
        # confirms the shape, so the Shorts rule is stated as applying if this is a Short.
        found.append(_finding(
            "description_links_not_clickable", "improve", f"{_plural(len(info['urls']), 'link')} in the description",
            f"The description contains {_plural(len(info['urls']), 'link')} (for example {_quote(info['urls'][0], 60)}). "
            "If this is a Short (the public API cannot confirm its shape), links typed into its description are not "
            "clickable; only @mentions and #hashtags are. Keep a link that a licence requires, but do not rely on "
            f"one to send viewers anywhere: a clickable route out of a Short is its related video link. {NOT_A_CAUSE}",
            SRC_SHORTS_LINKS,
        ))
    # The limit is tested on every hashtag written, repeats included, as this tool's
    # pre-upload gate does: 61 times "#shorts" is 61 hashtags, not one.
    total, different = hashtag_counts(facts["title"], facts["description"])
    counted = hashtag_count_words(total, different)
    if total > HASHTAG_MAX:
        repeats = (
            "" if different > HASHTAG_MAX else
            f" Without repeats that is {_plural(different, 'different hashtag')}. YouTube's page does not say "
            "whether a repeated hashtag counts once, so this check counts every one written, the careful reading."
        )
        found.append(_finding(
            "hashtags_over_limit", "problem", f"{counted}: over YouTube's limit of {HASHTAG_MAX}",
            f"The title and description carry {counted}. With more than {HASHTAG_MAX} hashtags on one video YouTube "
            "ignores every hashtag on it, and says over-tagging can also remove the video from uploads or search."
            f"{repeats}",
            SRC_HASHTAGS,
        ))
    if info["keyword_lists"]:
        labelled = bool(info["keyword_lists_labelled"])
        found.append(_finding(
            # A line that calls itself "Tags:" is one; anything else is this check's reading of the text.
            "description_keyword_list", "problem" if labelled else "improve",
            "The description contains what looks like a keyword list",
            f"This reads as a bare list of search keywords: {_quote(info['keyword_lists'][0], 120)}. If that is what "
            "it is, remove it: YouTube's policy prohibits lists of plain keywords in the description and says a "
            "video can be removed or penalized for it. If it is a real list (ingredients, gear, names), leave it.",
            SRC_HASHTAGS,
        ))
    if info["repeated_sentences"]:
        found.append(_finding(
            "description_repeated_sentences", "improve", "A sentence is repeated in the description",
            f"{_quote(info['repeated_sentences'][0], 120)} appears three or more times (three is this check's own "
            "line). YouTube's policy on descriptions prohibits repeated sentences and says a video can be removed "
            "or penalized for it. If this is a lyric or a quotation, leave it.",
            SRC_HASHTAGS,
        ))
    if not found:
        found.append(_finding(
            "description_ok", "ok", "Nothing this check reads in the description breaks a rule",
            f"It opens with {_quote_end(info['first_line'])} This check reads the description's form (its first line, "
            "links, credits, hashtags, keyword lists and repeated sentences); whether it is accurate to the video "
            "cannot be told from public data. YouTube names the description for search matching, not for the "
            "Shorts feed.",
            SRC_DESCRIPTION_TIPS,
        ))
    if total and total <= HASHTAG_MAX:
        found.append(_finding(
            "hashtags_count", "ok", f"{counted}, inside the limit of {HASHTAG_MAX}",
            f"The title and description carry {counted}, counting every one written; above {HASHTAG_MAX} "
            "YouTube ignores all of them. Up to three of the description's hashtags are shown by the title, and "
            "YouTube picks which. YouTube gives no ideal number, only that more hashtags make each one less relevant "
            "to searchers, and it does not require any.",
            SRC_HASHTAGS,
        ))
    return found


def _tag_findings(tags: list[str] | None, is_short: bool | None) -> list[dict[str, str]]:
    if tags is None:
        return []
    info = tag_facts(tags)
    minimal = (
        "YouTube says tags play a minimal role in discovery and help mainly when a topic is commonly misspelled, so "
        "nothing about tags is scored here."
    )
    if not tags:
        return [_finding(
            "tags_none", "info", "No tags",
            f"The video has no tags. {minimal} {NOT_A_CAUSE}", SRC_TAGS,
        )]
    found: list[dict[str, str]] = []
    if info["over_limit"]:
        found.append(_finding(
            "tags_over_limit", "problem", f"Tags use {info['characters']} of {TAGS_MAX_CHARS} characters",
            f"YouTube's limit is {TAGS_MAX_CHARS} characters, counting one for each separator between tags and two "
            "extra for each tag that contains a space.",
            SRC_VIDEO_API,
        ))
    dropped = [*info["duplicates"], *info["single_character"], *info["too_long"]]
    if dropped:
        parts = []
        if info["duplicates"]:
            parts.append(f"repeated: {_join(info['duplicates'][:5])}")
        if info["single_character"]:
            parts.append(f"one character long: {_join(info['single_character'][:5])}")
        if info["too_long"]:
            parts.append(f"{len(info['too_long'])} over {TAG_MAX_CHARS} characters")
        found.append(_finding(
            "tags_dropped", "improve", f"{_plural(len(dropped), 'tag')} YouTube drops without telling you",
            f"YouTube silently drops duplicate tags, one-character tags and tags over {TAG_MAX_CHARS} characters "
            f"({'; '.join(parts)}). {minimal} {NOT_A_CAUSE}",
            SRC_VIDEO_API,
        ))
    if len(info["scripts"]) > 1:
        names = _join([_SCRIPT_NAMES.get(script, script) for script in info["scripts"]])
        found.append(_finding(
            "tags_mixed_scripts", "info", "Tags in more than one script",
            f"The tags mix {names}. Nothing in YouTube's tag rules forbids that. {minimal}",
            SRC_TAGS,
        ))
    # The fixed tags are the owner's rule for Shorts; on a long video they are not expected.
    if is_short is not False and not info["fixed_missing"]:
        found.append(_finding(
            "tags_fixed", "info", "The fixed tags yt and shorts are present",
            "yt and shorts are in the tag list. They are the channel owner's fixed tags for every Short: an owner's "
            "rule, not YouTube's. They are harmless and, going by what YouTube says about tags, earn nothing.",
            SRC_TAGS,
        ))
    elif is_short is not False:
        missing = info["fixed_missing"]
        found.append(_finding(
            "tags_fixed", "info", f"Fixed tag{'s' if len(missing) > 1 else ''} {_join(missing)} not on this video",
            f"The owner's rule for Shorts made with this tool is to carry the tags yt and shorts; {_join(missing)} "
            f"{'is' if len(missing) == 1 else 'are'} not on this video. That only matters for the owner's own "
            "rule: YouTube asks for neither tag, and they earn nothing.",
            SRC_TAGS,
        ))
    if not info["over_limit"]:
        found.append(_finding(
            "tags_summary", "ok" if not dropped else "info",
            f"{_plural(info['count'], 'tag')}, {info['characters']} of {TAGS_MAX_CHARS} characters",
            f"The tag list is inside YouTube's {TAGS_MAX_CHARS}-character limit (a space inside a tag counts two "
            f"extra). {minimal} No YouTube source says that filling the limit helps.",
            SRC_TAGS,
        ))
    return found


def _setting_findings(
    facts: dict[str, Any], seconds: int | None, is_short: bool | None, before_three_minutes: bool,
) -> list[dict[str, str]]:
    found: list[dict[str, str]] = []
    if seconds is None:
        found.append(_finding(
            "format_unknown", "info", "Length unknown",
            "YouTube returned no length for this video (a live or upcoming broadcast reports none), so this check "
            "cannot say whether it is a Short.",
            SRC_SHORT_DEFINITION,
        ))
    elif is_short is None and before_three_minutes:
        found.append(_finding(
            "format_unknown", "info", f"{seconds} seconds, published before the 3-minute rule",
            f"The video is {seconds} seconds long and was published before 15 October 2024. The 3-minute limit for "
            "Shorts applies to videos uploaded after that date, so this check cannot say whether YouTube treats "
            "this one as a Short.",
            SRC_SHORT_DEFINITION,
        ))
    elif is_short:
        claim = (
            " It is over 1 minute: YouTube blocks a Short of that length worldwide if it has any active copyright claim."
            if seconds > 60 else ""
        )
        found.append(_finding(
            "format_short", "ok", f"{seconds} seconds: inside the 3-minute limit for a Short",
            f"A video uploaded after 15 October 2024 that is square or vertical and up to 3 minutes long is a Short. "
            f"This one is {seconds} seconds long. The public API does not report a video's shape, so this check "
            f"cannot confirm it is vertical or square and treats it as a Short.{claim}",
            SRC_SHORT_DEFINITION,
        ))
    else:
        found.append(_finding(
            "format_not_short", "info", f"{seconds} seconds: longer than a Short",
            "A Short is at most 3 minutes long, so YouTube treats this as a long video. This report is written from "
            "YouTube's guidance for Shorts; the notes on non-clickable links and the Shorts feed do not apply to it.",
            SRC_SHORT_DEFINITION,
        ))
    if facts["category_id"] is not None:
        name = _CATEGORIES.get(facts["category_id"], f"category {facts['category_id']}" if facts["category_id"] else "none")
        found.append(_finding(
            "category", "info", f"Category: {name}",
            f"The video is filed under {name}. YouTube has published nothing that ties the category to "
            "recommendations, search or reach, so choose the one that describes the video and leave it at that.",
            SRC_VIDEO_API,
        ))
    if facts["caption"] is False:
        found.append(_finding(
            # Information: none of the YouTube guidance this tool draws on ties captions to reach.
            "captions_missing", "info", "No captions track",
            "The public API reports no captions track on this video; this check cannot tell whether YouTube's "
            "automatic captions are shown on it. Captions let a viewer follow without sound, and translated "
            "captions let a viewer follow a language they do not speak; YouTube uses the video language setting "
            "to support them. Adding a captions file is this tool's suggestion: none of the YouTube guidance it "
            f"draws on says captions change Shorts reach. {NOT_A_CAUSE}",
            SRC_VIDEO_LANGUAGE,
        ))
    elif facts["caption"]:
        found.append(_finding(
            "captions_present", "ok", "A captions track is present",
            "The public API reports a captions track on this video.", SRC_VIDEO_LANGUAGE,
        ))
    if facts["made_for_kids"]:
        found.append(_finding(
            "made_for_kids", "improve", "Set as made for kids: check that this is right",
            "The video is marked as made for kids. That is right only if children are its main audience. YouTube "
            "says made-for-kids videos are more likely to be recommended beside other kids' videos and that a wrong "
            "setting can reduce recommendations; such videos also lose comments and the notification bell.",
            SRC_KIDS_EFFECTS,
        ))
    elif facts["made_for_kids"] is False:
        found.append(_finding(
            "made_for_kids", "ok", "Not made for kids",
            "The video is marked as not made for kids, the usual answer for a general audience.", SRC_KIDS,
        ))
    if facts["synthetic"]:
        found.append(_finding(
            "ai_disclosed", "info", "Altered or synthetic content is disclosed",
            "The uploader answered Yes to YouTube's altered or synthetic content question. YouTube says disclosure "
            "alone does not limit a video's audience or its monetization.",
            SRC_AI_DISCLOSURE,
        ))
    if facts["privacy"] and facts["privacy"] != "public":
        found.append(_finding(
            "not_public", "info", f"Privacy status: {facts['privacy']}",
            f"The API reports this video's privacy status as {facts['privacy']}, not public. The rest of this report "
            "is written for a public video.",
            SRC_VIDEO_API,
        ))
    return found


def _not_fetched_finding(facts: dict[str, Any]) -> dict[str, str] | None:
    missing = [
        label for label, known in (
            ("tags", facts["tags"] is not None),
            ("category", facts["category_id"] is not None),
            ("spoken and written language settings", facts["languages_known"]),
            ("captions flag", facts["caption"] is not None),
            ("made-for-kids setting", facts["made_for_kids"] is not None),
        ) if not known
    ]
    if not missing:
        return None
    return _finding(
        "not_fetched", "info", "Some public fields were not read",
        f"This check did not receive the video's {_join(missing)}. Those checks were skipped, and nothing is assumed "
        "about them. They are public fields: the limit is in how this app fetched the video, not in YouTube.",
        SRC_VIDEO_API,
    )


# Where the owner reads each figure. YouTube's Help pages name the per-video screen both
# "Analytics" and "Insights" (read 24 Dec 2026), so both names are given.
_VIDEO_ANALYTICS = "YouTube Studio > Content > this video > Analytics (named Insights on some screens)"
_UNKNOWABLE_SHORT = (
    "Shown in feed: how many times the Short was shown in the Shorts feed. It is the real measure of whether the "
    f"Short was distributed, and it is private. Read it in {_VIDEO_ANALYTICS} > Reach, or for all Shorts together "
    "in YouTube Studio > Analytics > Content > Shorts.",
    "Stayed to watch (also shown as How many chose to view): the share of times viewers stayed past the first "
    f"seconds instead of swiping away. Read it in {_VIDEO_ANALYTICS} > Reach.",
    "Engaged views: views where the viewer stayed past the first seconds. Public views count every start and replay "
    f"instead. Read it in {_VIDEO_ANALYTICS}.",
    "Average percentage viewed and average view duration, which YouTube works out only from viewers who stayed to "
    f"watch. Read them in {_VIDEO_ANALYTICS}, on the Overview or Engagement tab.",
    "The audience retention curve (where in the video viewers leave). Read it in the same place, on the Overview or "
    "Engagement tab.",
    "Traffic sources (Shorts feed, YouTube search, channel pages, browse features, external). Read them in "
    f"{_VIDEO_ANALYTICS} > Reach.",
    "Not interested taps, which YouTube does not show to creators, and viewers' survey answers. YouTube uses both, "
    "and neither is in public data.",
)
_UNKNOWABLE_SHAPE = (
    "Whether the video is vertical or square. The public API does not report a video's shape, so this report treats "
    "any video of 3 minutes or less as a Short."
)
_UNKNOWABLE_CLOSING = (
    "YouTube names two things that rank a Short in the feed. One is how viewers respond to it: whether they chose "
    "to watch, how long they stayed, the percentage viewed, likes and survey answers. The other is "
    "personalization: each viewer's own watch and search history, which public data does not show. It names the title, "
    "description, hashtags and tags only for search matching, accuracy and policy. So the figures listed here, "
    "not the metadata checks in this report, are the place to look first. YouTube adds that topic interest, "
    "competition from other channels' Shorts and seasonality change reach even when those figures are good. This "
    "report cannot name a reason for low reach."
)
_UNKNOWABLE_LONG = (
    "Impressions and how many of them led to a view, average view duration, the audience retention curve and "
    f"traffic sources. They are private: read them in {_VIDEO_ANALYTICS}.",
    "This report is written from YouTube's guidance for Shorts. Public data cannot show why a longer video, or one "
    "whose length is unknown, did or did not reach viewers, and this report cannot name a reason.",
)
_NO_BASELINE = (
    "How this video compares with the channel's other recent Shorts. The channel's recent uploads were not "
    "available to this check; in YouTube Studio compare it with the channel's own earlier Shorts."
)

_SEVERITY_ORDER = {"problem": 0, "improve": 1, "info": 2, "ok": 3}
# The day the 3-minute limit for Shorts began.
_THREE_MINUTE_SHORTS_FROM = datetime(2024, 10, 15, tzinfo=timezone.utc)
# A publish time this far ahead of the clock is a scheduled video, not a clock a little out of step.
_CLOCK_SLACK_HOURS = 10 / 60


def check_public_video(
    video: dict[str, Any],
    channel: dict[str, Any] | None,
    *,
    channel_videos: list[dict[str, Any]] | None = None,
    now: datetime | None = None,
) -> dict[str, Any]:
    """A report on one published video from public data only (contract 3.8).

    ``video`` and ``channel`` are YouTube Data API v3 resources or the flat
    dictionaries of ``YouTubeClient``. ``channel_videos`` is the channel's
    recent uploads, or None when they were not fetched. ``now`` fixes the
    clock for tests.

    The report states facts, findings with a source link, and what public data
    cannot show. It never says why views are low.
    """

    moment = now or datetime.now(timezone.utc)
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=timezone.utc)
    # A malformed video record raises ValueError here (the route answers 502); a malformed
    # channel or list of uploads is read as "not fetched".
    video = clean_record(video)
    try:
        channel = clean_record(channel)
    except (ValueError, RecursionError):
        channel = None
    try:
        channel_videos = clean_record(channel_videos)
    except (ValueError, RecursionError):
        channel_videos = None
    facts = _video_facts(video if isinstance(video, dict) else {})
    channel_facts = _channel_facts(channel)

    published = _parse_time(facts["published_at"])
    age_hours = (moment - published).total_seconds() / 3600 if published else None
    if age_hours is not None:
        # A clock a few seconds apart must not give a negative age; a time well ahead is not an age at all.
        age_hours = None if age_hours < -_CLOCK_SLACK_HOURS else max(age_hours, 0.0)
    seconds = duration_seconds(facts["duration"])
    # Between one and three minutes, a video from before the 3-minute rule may or may not be a Short.
    before_three_minutes = bool(published and published < _THREE_MINUTE_SHORTS_FROM and seconds and 60 < seconds <= SHORT_MAX_SECONDS)
    is_short = None if seconds is None or before_three_minutes else seconds <= SHORT_MAX_SECONDS
    too_early = age_hours is not None and age_hours < TOO_EARLY_HOURS

    # Anything but a list of uploads is "not fetched", the same as None.
    uploads = channel_videos if isinstance(channel_videos, list) else None
    context = _timing_findings(facts, age_hours, is_short)
    # YouTube's advice is to compare Shorts with Shorts, so a long video is not ranked against them.
    if uploads is not None and is_short:
        context.append(_comparison_finding(facts, uploads, age_hours))
    context.extend(_channel_findings(channel_facts, is_short))

    checks = [
        *_title_findings(facts["title"]),
        *_language_findings(facts),
        *_description_findings(facts, is_short),
        *_tag_findings(facts["tags"], is_short),
        *_setting_findings(facts, seconds, is_short, before_three_minutes),
    ]
    not_fetched = _not_fetched_finding(facts)
    if not_fetched:
        checks.append(not_fetched)
    # Context first (it frames everything else), then what breaks a rule, then the rest.
    checks.sort(key=lambda item: _SEVERITY_ORDER[item["severity"]])

    if is_short:
        unknowable = [*_UNKNOWABLE_SHORT, _UNKNOWABLE_SHAPE]
        if uploads is None:
            unknowable.append(_NO_BASELINE)
        unknowable.append(_UNKNOWABLE_CLOSING)
    else:
        unknowable = list(_UNKNOWABLE_LONG)

    category_id = facts["category_id"]
    return {
        "video": {
            "id": facts["id"],
            "title": facts["title"],
            "description": facts["description"],
            "tags": facts["tags"],
            "hashtags": _unique([*extract_hashtags(facts["title"]), *extract_hashtags(facts["description"])]),
            "published_at": facts["published_at"],
            # Rounded down, so a video one second short of 48 hours does not read "48.0" and "too early".
            "age_hours": math.floor(age_hours * 10) / 10 if age_hours is not None else None,
            "duration_seconds": seconds,
            "is_short": is_short,
            "category": (_CATEGORIES.get(category_id, f"Category {category_id}") if category_id else None),
            "audio_language": facts["audio_language"],
            "text_language": facts["text_language"],
            "captions": facts["caption"],
            "views": facts["views"],
            "likes": facts["likes"],
            "comments": facts["comments"],
        },
        "channel": {
            "title": channel_facts["title"] if channel_facts else None,
            "subscribers": channel_facts["subscribers"] if channel_facts else None,
            "video_count": channel_facts["video_count"] if channel_facts else None,
            "description_present": (bool(channel_facts["description"]) if channel_facts and channel_facts["profile_known"] else None),
            "country": channel_facts["country"] if channel_facts else None,
            "keywords_present": (bool(channel_facts["keywords"]) if channel_facts and channel_facts["keywords_known"] else None),
        },
        # "context" frames the video (its age, what a view counts, the channel's
        # size); "check" is something found in its own title, description or settings.
        "findings": [*({**item, "group": "context"} for item in context),
                     *({**item, "group": "check"} for item in checks)],
        "too_early": too_early,
        "unknowable": unknowable,
        "checked_at": moment.isoformat(),
    }
