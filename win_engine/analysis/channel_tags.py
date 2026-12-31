"""Fill a video's approved tag list up to the channel's target.

The final tag list is accurate but can be very short. This module asks
YouTube's own search suggestions what viewers type about the same subject and
adds the phrases that are about the video's subject. Places still empty are
filled with the channel's standing tags, up to its minimum. It never drops an
approved tag to make room for a new one.

Not every video is a quote Short, so the caller says what the video is:

* ``short``: whether the video is a Short. Only a Short carries the channel's
  fixed tags (``yt``, ``shorts``), always last. A long video carries no Shorts
  tag: not the label ``shorts``, and not a tag such as "emotional shorts" that
  the creator did not type. Its last tags are the channel's ``fixed_last_long``
  and a fixed tag the creator typed that is not a Shorts label (``yt``).
* ``quote``: whether the video is a quote. Only a quote is searched with the
  quote words and filled with the quote standing tags. A suggestion with a
  quote word is not added to a video that is not a quote, and a long video
  that is not a quote loses the quote tags that arrive ("friends quotes").

And what the creator and the app's own review said about this video:

* ``own``: the tags the creator typed. They are never left out for being a
  Shorts tag, a quote tag or a kept-back name, and only they and the angle can
  allow quote suggestions on a video that is not a quote.
* ``rejected``: tags the app's review removed from this package. They are not
  brought back from YouTube's suggestions or the standing tags.
* ``keep_back``: words or names the creator asked not to be named ("his
  mother", "Kabir"). No tag names them, except one the creator typed.

The channel's rules are in ``profile["tags"]``; a missing key is empty:

* ``min``, ``max``: how many subject tags the channel aims for.
* ``fixed_last``: the fixed last tags of a Short.
* ``fixed_last_long``: the fixed last tags of a long video.
* ``seed_extra``: words added to the searches of every video.
* ``seed_extra_quote``: words added to the searches of a quote only.
* ``standing_quote``, ``standing``, ``standing_short``: standing tags of a
  quote only, of every video, and of a Short only. They are used in this order.
"""

from __future__ import annotations

import logging
import re
from collections import Counter
from typing import Any, Callable, Iterable, Sequence

from win_engine.analysis.text_tokens import normalize_unicode
from win_engine.ingestion.search_suggest import normalize_phrase

logger = logging.getLogger(__name__)

DEFAULT_MIN = 8
DEFAULT_MAX = 11
MAX_SEEDS = 8
MAX_TAG_LENGTH = 60
# YouTube allows 500 characters and counts two more for every tag with a space.
MAX_TOTAL_LENGTH = 470
# How many kept-back words or names are read.
MAX_KEEP_BACK = 20
# After this many failed lookups in a row the default client is not asked again:
# each one can wait for the full timeout.
_GIVE_UP_AFTER = 3

_STOP_WORDS = frozenset(
    """
    a about after again all also am an and any are as at be because been before being but by can could did do
    does doing dont down for from get gets got had has have having he her here hers him his how i if in into
    is isnt it its just me more most my no nor not of off on once only or our out over own really she should so
    some still such than that thats the their them then there these they this those through to too under until up
    us very was we were what when where which while who whom why will with would you your youre yours
    """.split()
)

# Words on one line mean the same thing to a searcher.
_SYNONYMS = {
    word: group[0]
    for group in (
        ("mom", "moms", "mother", "mothers", "mum", "mums"),
        ("baby", "babies", "pup", "pups"),
    )
    for word in group
}


def _bare(word: str) -> str:
    return word.replace("’", "'").removesuffix("'s").replace("'", "")


def _singular(word: str) -> str:
    """One word without its possessive or plural "s". Only for finding repeats: "woods" is not "wood"."""

    word = _bare(word)
    if len(word) > 4 and word.endswith("ies"):
        return word[:-3] + "y"
    if len(word) > 3 and word.endswith("s") and not word.endswith(("ss", "us", "is")):
        return word[:-1]
    return word


def _normal_word(word: str) -> str:
    """One word as it is compared with the video's text: as written, synonyms joined."""

    word = _bare(word)
    return _SYNONYMS.get(word, word)


# Words viewers add to any search. They need no support in the script.
_GENERIC_WORDS = frozenset(
    _normal_word(word)
    for word in (
        "facts quotes video videos short shorts status english explained animal animals cute sad story"
    ).split()
)

# Words too common to show that a suggestion and the video share a subject.
_COMMON_WORDS = frozenset(map(_singular, _GENERIC_WORDS)) | frozenset(
    _singular(word)
    for word in (
        "year month week day night today time moment first last second next one two three new old best good great bad "
        "big little small thing way people person man woman life world lot kind part youtube viral trending"
    ).split()
)
# Not a subject at all: "stop running" and "year ago" have one word that says something, not two.
_FILLER_WORDS = frozenset("stop start keep let make take know think say see look want need ago ever never always every".split())

# Where an added tag came from when no search returned it.
STANDING_SEED = "channel standing tag"

# Why an arriving tag was left out, as written in ``removed``.
SHORTS_REASON = "a Shorts tag, and this is a long video"
QUOTE_REASON = "a quote tag, and this video is not a quote"
KEEP_BACK_REASON = "names what you asked to keep back"

# A fixed tag with one of these words is a Shorts label, so a long video does not keep it.
_SHORTS_LABEL_WORDS = frozenset(("short", "shorts"))
# "his mother" is kept back as "mother": the small word in front is not the name.
_LEADING_WORDS = frozenset("his her my the a an their our your".split())
# Who a tag is about. "she stopped texting first" and "i stopped texting first" are not the same claim.
_PERSON_WORDS = frozenset(
    "i me my mine you your yours he him his she her hers we us our ours they them their theirs".split()
)

# Things a video made from a script is not, so a tag must not promise them.
_BLOCKED_WORDS = frozenset(
    _singular(word)
    for word in (
        "song songs movie movies lyrics download downloads full episode episodes book books game games "
        "trailer trailers cartoon cartoons series season seasons part parts"
    ).split()
)

# At either end of a search these ask for another kind of thing ("wood frog video", "four friends story").
_FORMAT_WORDS = frozenset(
    """
    video videos story stories movie movies song songs lyrics image images photo photos drawing drawings download
    meaning cartoon cartoons game games trailer trailers episode episodes full live news
    """.split()
)
_LANGUAGE_WORDS = frozenset("hindi tamil telugu malayalam kannada urdu marathi bengali".split())

# "moving on" and "letting go" lose their meaning without the small word.
_PHRASAL_RE = re.compile(
    r"\b((?:\w{2,}ing|let|move|give|hold|grow|break|wake|walk|show|come) (?:on|go|up|out|off|away|back|down|apart))\b"
)

_YEAR_RE = re.compile(r"(?<!\d)(?:19|20)\d{2}(?!\d)")
_CLAUSE_RE = re.compile(r"[.!?,;:|()\[\]\n\r\"“”…–—]+|\s-\s")


def _content_words(text: Any) -> list[tuple[str, str]]:
    """(word as written, word as compared) for each word that carries meaning."""

    pairs: list[tuple[str, str]] = []
    for word in normalize_phrase(text).split():
        bare = word.replace("'", "")
        if word in _STOP_WORDS or bare in _STOP_WORDS:
            continue
        # Short words count too: "tv", "4k" or "ex" can change what a search is about.
        if bare:
            pairs.append((word, _normal_word(word)))
    return pairs


def _clean_tag(value: Any) -> str:
    """Lower case, single spaces, and none of the characters a tag may not hold."""

    if not isinstance(value, str):
        return ""
    text = normalize_unicode(value).lower().replace("’", "'").replace("‘", "'")
    text = re.sub(r"[#\"“”„«»`<>]", "", text).replace(",", " ")
    return " ".join(word for word in (part.strip("'") for part in text.split()) if word)


def _clean_list(values: Any) -> list[str]:
    if isinstance(values, str):
        values = [values]
    if not isinstance(values, (list, tuple)):
        return []
    return list(dict.fromkeys(tag for tag in map(_clean_tag, values) if tag))


def _count(value: Any, default: int) -> int:
    try:
        return max(0, int(value))
    except (TypeError, ValueError):
        return default


def _source_phrases(sources: Iterable[str], size: int) -> list[str]:
    """Phrases of ``size`` meaningful words from the tags and the angle, the most repeated first."""

    written: dict[tuple[str, ...], str] = {}
    counts: Counter[tuple[str, ...]] = Counter()

    def count(key: tuple[str, ...], phrase: str) -> None:
        counts[key] += 1
        written.setdefault(key, phrase)

    for text in sources:
        for clause in _CLAUSE_RE.split(text):
            clause = normalize_phrase(clause)
            if size == 2:
                for phrase in _PHRASAL_RE.findall(clause):
                    count(tuple(phrase.split()), phrase)
            # Cut there, or "moving on is quieter" would also give "moving quieter".
            for part in _PHRASAL_RE.sub("|", clause).split("|"):
                pairs = _content_words(part)
                for start in range(len(pairs) - size + 1):
                    window = pairs[start : start + size]
                    count(tuple(_singular(word) for word, _ in window), " ".join(word for word, _ in window))
    # sorted() is stable, so equally frequent phrases keep the order they were written in.
    return [written[key] for key in sorted(written, key=lambda key: -counts[key])]


def _seed_phrases(topic: list[str], angle: str, extras: list[str]) -> list[str]:
    """Up to MAX_SEEDS searches: a few of every kind, the most specific (longest) first.

    Only the approved tags and the angle are searched. Phrases of the script
    and titles ("the first", "a year ago") brought back tags about nothing.
    """

    pairs = _source_phrases([*topic, angle], 2)
    triples = _source_phrases([*topic, angle], 3)
    # Only short phrases: "moving on quotes" is searched, "moving on from an ex quotes" is not.
    short_topic = [tag for tag in topic if len(tag.split()) <= 3]
    bases = [
        phrase
        for rank in range(max(len(short_topic), len(pairs)))
        for phrase in (pairs[rank : rank + 1] + short_topic[rank : rank + 1])
    ]
    combined = [
        f"{base} {extra}"
        for base in bases
        for extra in extras
        if _singular(extra) not in {_singular(word) for word in base.split()}
    ]

    # Without a quota, long phrases would use every search, and those often
    # return nothing; the short ones ("sea otter") are where most tags come from.
    groups = [(topic, 3), (pairs, 2), (combined, 2), (triples, 1)]
    chosen = [phrase for group, quota in groups for phrase in group[:quota]]
    rest = [group[quota:] for group, quota in groups]
    for rank in range(max(map(len, rest))):
        chosen.extend(group[rank] for group in rest if rank < len(group))
    unique = list(dict.fromkeys(phrase for phrase in map(normalize_phrase, chosen) if phrase))[:MAX_SEEDS]
    return sorted(unique, key=lambda phrase: -len(_content_words(phrase)))


def _subject_words(text: str) -> set[str]:
    return {
        normal
        for word, normal in _content_words(text)
        if len(word.replace("'", "")) > 2 and normal not in _FILLER_WORDS
    }


def _same_words_key(tag: str) -> frozenset[str]:
    """Tags with equal keys are one search in other words ("moving on from an ex", "moving on from your ex").

    Synonyms stay apart here: "sea otter mom" and "sea otter mother" are two searches.
    """

    words = frozenset(_singular(word) for word, _ in _content_words(tag))
    return words or frozenset([tag])


def _person_words(tag: str) -> frozenset[str]:
    return frozenset(_bare(word) for word in normalize_phrase(tag).split()) & _PERSON_WORDS


def _keep_back_words(text: Any) -> list[str]:
    """The words of a tag or a kept-back term as they are compared: no plural, no "'s", synonyms joined."""

    return [_SYNONYMS.get(word, word) for word in map(_singular, normalize_phrase(text).split())]


def _keep_back_terms(values: Any) -> list[str]:
    """Up to MAX_KEEP_BACK kept-back terms, each with a space on both sides so only whole words match."""

    if isinstance(values, str):
        values = [values]
    if not isinstance(values, (list, tuple)):
        return []
    terms: list[str] = []
    for value in values:
        if not isinstance(value, str):
            continue
        words = normalize_phrase(value).split()
        start = 0
        # A term that is only such a word ("her") is taken as the creator wrote it.
        while start < len(words) - 1 and _bare(words[start]) in _LEADING_WORDS:
            start += 1
        term = " ".join(_keep_back_words(" ".join(words[start:])))
        if sum(char.isalnum() for char in term) < 2 or f" {term} " in terms:
            continue
        terms.append(f" {term} ")
        if len(terms) >= MAX_KEEP_BACK:
            break
    return terms


def _names_kept_back(tag: str, terms: list[str]) -> bool:
    """Whether a tag says one of the kept-back terms as whole words, in that order."""

    if not terms:
        return False
    words = f" {' '.join(_keep_back_words(tag))} "
    return any(term in words for term in terms)


def _is_broken_cut(suggestion: str, topic: list[str]) -> bool:
    """Whether a suggestion only shortens an approved tag and loses what it is about.

    "group chat" keeps the end of "old group chat", the word that names the
    thing. "old group" and "frog winter" (of "wood frog winter survival") do not.
    """

    words = [_singular(word) for word, _ in _content_words(suggestion)]
    broken = False
    for tag in topic:
        whole = [_singular(word) for word, _ in _content_words(tag)]
        if words and set(words) < set(whole):
            if whole[-len(words) :] == words:
                return False
            broken = True
    return broken


def _is_about_video(suggestion: str, vocabulary: set[str], topic: list[str], angle: str, language: str) -> bool:
    """Whether the video's text covers every word, and at least two of them are its subject.

    The subject is what the approved tags and the angle say.
    """

    spoken = normalize_phrase(suggestion).split()
    if not spoken or "@" in suggestion or _YEAR_RE.search(suggestion):
        return False
    if any(_singular(word) in _BLOCKED_WORDS for word in spoken):
        return False
    subject_texts = [*topic, angle]
    own_words = {word for text in subject_texts for word in normalize_phrase(text).split()}
    foreign = (_FORMAT_WORDS | _LANGUAGE_WORDS) - own_words - {language}
    if spoken[0] in foreign or spoken[-1] in foreign:
        return False
    words = {normal for _, normal in _content_words(suggestion)}
    if not words <= vocabulary | _GENERIC_WORDS | ({language} & _LANGUAGE_WORDS):
        return False
    shared = _subject_words(suggestion) & {word for text in subject_texts for word in _subject_words(text)}
    if len(shared) < 2 or {_singular(word) for word in shared} <= _COMMON_WORDS:
        return False
    return not _is_broken_cut(suggestion, topic)


def _default_suggest(
    region: str, language: str, failures: list[str], turned_off: list[str] | None = None
) -> Callable[[str], list[str]]:
    """The app's own suggestion client, one phrase at a time. It never raises.

    A lookup that could not be answered is added to ``failures``, so the
    creator is not told that YouTube had nothing to suggest. A lookup that was
    not made because suggestions are turned off in the settings is added to
    ``turned_off`` instead: waiting and running it again would not help.
    """

    in_a_row = 0

    def suggest(seed: str) -> list[str]:
        nonlocal in_a_row
        if in_a_row < _GIVE_UP_AFTER:
            try:
                from win_engine.ingestion.search_suggest import configured_client

                result = configured_client(max_queries=1).fetch([seed], language=language, region=region)
                if result.get("status") == "ok":
                    in_a_row = 0
                    return [phrase for phrases in result["suggestions"].values() for phrase in phrases]
                if result.get("status") == "disabled" and turned_off is not None:
                    turned_off.append(seed)
                    return []
            except Exception as exc:
                logger.warning("Search suggestions for the channel's tags are unavailable: %s", type(exc).__name__)
            in_a_row += 1
        failures.append(seed)
        return []

    return suggest


def _total_length(tags: list[str]) -> int:
    return len(",".join(tags))


def _plural(count: int, noun: str) -> str:
    return f"{count} {noun}" if count == 1 else f"{count} {noun}s"


def top_up_tags(
    tags: list[str],
    *,
    script: str,
    angle: str = "",
    titles: list[str] = (),
    profile: dict,
    suggest: Callable[[str], list[str]] | None = None,
    region: str = "",
    language: str = "english",
    short: bool = True,
    quote: bool = False,
    own: Sequence[str] = (),
    rejected: Sequence[str] = (),
    keep_back: Sequence[str] = (),
) -> dict:
    """Fill an approved tag list up to the channel's target with real YouTube search suggestions about this video.

    ``own`` holds the tags the creator typed themselves; they are also in
    ``tags``. They are compared as this function writes a tag ("#Peace " is
    "peace"). An own tag is never left out for being a Shorts tag, a quote tag
    or a kept-back name.

    ``short`` says whether the video is a Short. A Short ends with the
    channel's fixed tags (``fixed_last``) and may be filled with its
    ``standing_short`` tags. A long video is not a Short:

    * It ends with the channel's ``fixed_last_long`` tags, and with a fixed
      tag the creator typed that is not a Shorts label ("yt"). A Shorts label
      ("shorts"), typed or not, and a fixed tag nobody typed are left out.
    * A tag with the word "shorts" that the creator did not type ("emotional
      shorts") is left out, and none is added. "short film" stays.

    ``quote`` says whether the video is a quote. Only then are the
    ``seed_extra_quote`` words searched and the ``standing_quote`` tags used.
    A story or a fact film gets neither, and a suggestion with one of those
    words ("friendship quotes") is not added to it unless the creator's own
    tags or the angle say the word themselves. A tag of the app's package
    does not count for that. On a long video that is not a quote, an arriving
    tag with one of those words that the creator did not type is left out. On
    a Short it stays.

    ``rejected`` holds the tags the app's own review removed from this
    package. A suggestion or a standing tag that is the same search as one of
    them (the same words in any order) is not added. When the rejected tag
    names a person ("she stopped texting first"), only tags that name the same
    person are held back, so "i stopped texting first" can still be added.

    ``keep_back`` holds words or names the creator asked not to be named, at
    most MAX_KEEP_BACK. No suggestion or standing tag that says one of them is
    added, and an arriving tag that says one is left out unless the creator
    typed it. Whole words are compared without case; a plural, "'s" and the
    module's synonyms ("mom" for "mother") count; a small word in front of a
    term ("his mother") is ignored; an empty term and one of a single letter
    are not read.

    Returns ``tags`` (topic tags, then the fixed last tags), ``added``
    (``tag`` and the ``seed`` search that returned it), ``removed`` (``tag``
    and ``reason``) and ``notes`` for the creator. A standing tag has
    STANDING_SEED as its seed. It never raises for a failed lookup.
    """

    settings = (profile or {}).get("tags") or {}
    minimum = _count(settings.get("min"), DEFAULT_MIN)
    maximum = _count(settings.get("max"), DEFAULT_MAX)
    # The fixed tags are Shorts labels ("yt", "shorts"), not subject tags.
    labels = _clean_list(settings.get("fixed_last"))
    long_fixed = [] if short else _clean_list(settings.get("fixed_last_long"))
    own_tags = _clean_list(own)
    own_set = set(own_tags)
    kept_back = _keep_back_terms(keep_back)
    quote_extras = _clean_list(settings.get("seed_extra_quote"))
    # The words that make a tag a quote tag. None on a quote: there they belong.
    quote_block = set() if quote else {_singular(word) for extra in quote_extras for word in extra.split()}
    extras = _clean_list([*_clean_list(settings.get("seed_extra")), *(quote_extras if quote else [])])
    standing = _clean_list(
        [
            *(_clean_list(settings.get("standing_quote")) if quote else []),
            *_clean_list(settings.get("standing")),
            *(_clean_list(settings.get("standing_short")) if short else []),
        ]
    )

    removed: list[dict[str, str]] = []
    notes: list[str] = []
    topic: list[str] = []
    typed_fixed: list[str] = []
    left_out: Counter[str] = Counter()
    told: set[str] = set()

    def leave_out(tag: str, reason: str) -> None:
        if tag not in told:  # a repeat of a tag that was left out is not counted twice
            told.add(tag)
            removed.append({"tag": tag, "reason": reason})
            left_out[reason] += 1

    for value in tags or []:
        tag = _clean_tag(value)
        if not tag:
            continue
        mine = tag in own_set
        if tag in labels or tag in long_fixed:
            # It moves to the end of a Short, and of a long video when the channel puts it there.
            if short or tag in long_fixed:
                continue
            # A long video keeps the creator's own fixed tag ("yt"), but not a Shorts label.
            if mine and not _SHORTS_LABEL_WORDS & set(normalize_phrase(tag).split()):
                if tag not in typed_fixed:
                    typed_fixed.append(tag)
            else:
                leave_out(tag, SHORTS_REASON)
            continue
        if not mine:
            words = normalize_phrase(tag).split()
            if _names_kept_back(tag, kept_back):
                leave_out(tag, KEEP_BACK_REASON)
                continue
            if not short and "shorts" in words:
                leave_out(tag, SHORTS_REASON)
                continue
            if not short and quote_block & {_singular(word) for word in words}:
                leave_out(tag, QUOTE_REASON)
                continue
        if tag in topic:
            removed.append({"tag": tag, "reason": "duplicate"})
        elif len(tag) > MAX_TAG_LENGTH:
            removed.append({"tag": tag, "reason": f"longer than {MAX_TAG_LENGTH} characters"})
        else:
            topic.append(tag)
    fixed = labels if short else [*long_fixed, *typed_fixed]

    title_list = [titles] if isinstance(titles, str) else list(titles or [])
    angle = str(angle or "")
    texts = [str(text) for text in [script, *title_list, angle, *topic] if text]
    vocabulary = {normal for text in texts for _, normal in _content_words(text)}
    spoken_language = str(language or "").strip().casefold()

    failures: list[str] = []
    turned_off: list[str] = []
    ask = suggest or _default_suggest(region, language, failures, turned_off)
    added: list[dict[str, str]] = []
    asked = 0
    # The fixed tags are never added as a subject tag, on a long video either.
    taken = {_same_words_key(tag) for tag in [*topic, *labels, *long_fixed]}
    shorts_words = {"shorts", *labels}
    # "one sided friendship quotes" is a search for quotes: not a tag for a story,
    # unless the creator's own tags or the angle say the word themselves. A quote tag
    # written by the app's package does not open that door.
    own_words = {_singular(word) for text in [*own_tags, angle] for word in normalize_phrase(text).split()}
    quote_words = quote_block - own_words
    # What the app's review removed, and who each of those tags was about.
    turned_down: dict[frozenset[str], list[frozenset[str]]] = {}
    for tag in _clean_list(rejected):
        turned_down.setdefault(_same_words_key(tag), []).append(_person_words(tag))

    def add(tag: str, seed: str) -> None:
        key = _same_words_key(tag)
        if not tag or len(tag) > MAX_TAG_LENGTH or key in taken:
            return
        # The review said no to this search. Another person in it ("i", not "she") makes it another claim.
        if key in turned_down and any(who <= _person_words(tag) for who in turned_down[key]):
            return
        if _names_kept_back(tag, kept_back):
            return
        taken.add(key)
        added.append({"tag": tag, "seed": seed})

    seeds = _seed_phrases(topic, angle, extras)
    for seed in seeds:
        # Turned off in the settings: the next search would get the same answer.
        if len(topic) + len(added) >= maximum or turned_off:
            break
        asked += 1
        try:
            found = list(ask(seed) or [])
        except Exception as exc:
            logger.warning("Search suggestions for the channel's tags failed: %s", type(exc).__name__)
            failures.append(seed)
            continue
        for suggestion in found:
            if len(topic) + len(added) >= maximum:
                break
            if not isinstance(suggestion, str):
                continue
            # "sea otter shorts" is a search for Shorts: not a tag for a long video.
            spoken = set(normalize_phrase(suggestion).split())
            if not short and shorts_words & spoken:
                continue
            if quote_words & {_singular(word) for word in spoken}:
                continue
            if _is_about_video(suggestion, vocabulary, topic, angle, spoken_language):
                add(_clean_tag(suggestion), seed)

    for tag in standing:
        if len(topic) + len(added) >= min(minimum, maximum):
            break
        if not short and "shorts" in normalize_phrase(tag).split():
            continue
        add(tag, STANDING_SEED)

    # Too long: the newest additions go first, then the last approved tags, never the fixed ones.
    # A long video without fixed tags gives that room to the subject tags.
    over_budget = 0
    while (added or topic) and _total_length([*topic, *(row["tag"] for row in added), *fixed]) > MAX_TOTAL_LENGTH:
        dropped = added.pop()["tag"] if added else topic.pop()
        removed.append({"tag": dropped, "reason": f"over the {MAX_TOTAL_LENGTH}-character limit for all tags"})
        over_budget += 1

    if left_out[SHORTS_REASON]:
        which = "tag" if left_out[SHORTS_REASON] == 1 else "tags"
        notes.append(f"Left out the Shorts {which}: this is a long video.")
    if left_out[QUOTE_REASON]:
        notes.append(f"Left out {_plural(left_out[QUOTE_REASON], 'quote tag')}: this video is a story, not a quote.")
    if left_out[KEEP_BACK_REASON]:
        names = "tag that names" if left_out[KEEP_BACK_REASON] == 1 else "tags that name"
        notes.append(f"Left out {left_out[KEEP_BACK_REASON]} {names} what you asked to keep back.")
    filled = sum(row["seed"] == STANDING_SEED for row in added)
    if len(added) > filled:
        notes.append(f"Added {_plural(len(added) - filled, 'tag')} from YouTube's search suggestions about this video.")
    if filled:
        notes.append(f"Filled {_plural(filled, 'place')} with this channel's standing tags.")
    if over_budget:
        notes.append(f"Left out {_plural(over_budget, 'tag')} to stay inside YouTube's length limit for tags.")
    if turned_off:
        notes.append("YouTube was not asked for more tags: search suggestions are turned off in this app's settings.")
    elif failures:
        notes.append(f"YouTube's search suggestions could not be read for {len(failures)} of {asked} searches.")
    total = len(topic) + len(added)
    if total < minimum:
        # Each ending says what happened; "YouTube suggested nothing" is only said when it was asked and answered.
        found_note = f"Only {_plural(total, 'topic tag')} found; this channel aims for at least {minimum}"
        if over_budget or turned_off:
            notes.append(f"{found_note}.")
        elif not seeds:
            notes.append(f"{found_note}. YouTube was not asked: there is no topic tag and no angle to search with.")
        elif not asked:  # the list was full before the first search
            notes.append(f"{found_note}.")
        elif len(failures) >= asked:
            notes.append(f"{found_note}. Run it again when YouTube's suggestions are available.")
        elif failures:
            notes.append(f"{found_note}. The searches that worked suggested nothing else about this video; "
                         "run it again when YouTube's suggestions are available.")
        else:
            notes.append(f"{found_note}. YouTube suggested nothing else about this video.")

    return {"tags": [*topic, *(row["tag"] for row in added), *fixed], "added": added, "removed": removed, "notes": notes}
