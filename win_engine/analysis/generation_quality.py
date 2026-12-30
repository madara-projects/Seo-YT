"""Deterministic Phase 4 generation quality and diversity checks.

The gate is deliberately provider-independent. It accepts a generated package,
checks it against the creator's source material and recent title history, and
returns structured reasons that can be stored and rendered without claiming a
performance prediction.
"""

from __future__ import annotations

import re
from difflib import SequenceMatcher
from functools import lru_cache
from itertools import pairwise
from os.path import commonprefix
from typing import Any, Iterable

from win_engine.analysis.source_fidelity import (
    FIDELITY_CODES,
    claim_source_text,
    fidelity_findings,
    is_source_verbatim,
    rules_can_read,
    source_is_hypothetical,
    video_length_spans,
)
from win_engine.analysis.source_cues import (
    QUOTE_PHRASE_STARTS,
    affirmed_feeling_words,
    feeling_words,
    is_negator,
    is_short_video,
    quote_punchline,
    quote_title,
    source_quote,
    timestamp_line,
)
from win_engine.analysis.text_tokens import normalize_unicode, unicode_words, word_spans, written_hashtags
from win_engine.analysis.topic_lock import normalize_hashtag
from win_engine.analysis.transliteration import phonetic_key, phonetic_keys, phonetic_match


_TAMIL_RANGE = re.compile(r"[\u0B80-\u0BFF]")
_GENERIC_TITLE_PATTERNS = (
    re.compile(r"^the honest truth about\b", re.IGNORECASE),
    re.compile(r"^what .+ really means\b", re.IGNORECASE),
    re.compile(r"^.+: what you need to know\b", re.IGNORECASE),
    re.compile(r"^a different way to see\b", re.IGNORECASE),
    re.compile(r"^the most useful lesson from\b", re.IGNORECASE),
    re.compile(r"^a quiet reminder about\b", re.IGNORECASE),
    re.compile(r"^(?:how .+ works in practice|the practical side of|a closer look at|what to know about)\b", re.IGNORECASE),
    re.compile(r"^(?:best .+ tips|complete guide to|everything you need to know|learn how to|methods for|ways to|common questions about)\b", re.IGNORECASE),
    re.compile(r"^(?:a quiet look at|a moment about|reflecting on)\s*(?:your|the)?\s*(?:topic|video|story)?\s*$", re.IGNORECASE),
)
_UNSUPPORTED_CLAIMS = (
    ("relationship_event", re.compile(r"\b(?:they|he|she) (?:left|cheated|lied|returned|came back|walked away)\b", re.IGNORECASE)),
    ("invented_loss_event", re.compile(
        r"\b(?:(?:someone|somebody|a person|they|he|she) (?:is |was |are |were |has |have )?(?:gone|dead|deceased|no longer here)"
        r"|after (?:someone|somebody|a person) (?:leaves|left|is gone))\b",
        re.IGNORECASE,
    )),
    ("invented_outcome", re.compile(r"\b(?:guaranteed|proven to|will make you|will get you|100%|go viral)\b", re.IGNORECASE)),
    ("invented_evidence", re.compile(r"\b(?:studies show|research proves|scientists found|data proves)\b", re.IGNORECASE)),
    ("invented_relationship", re.compile(r"\b(?:breakup|toxic relationship|one-sided relationship|just an option)\b", re.IGNORECASE)),
    ("invented_causality", re.compile(r"\b(?:leads? to|causes?|results? in)\b", re.IGNORECASE)),
)
# Platform-format words are not subject evidence. ``yt`` and ``shorts`` may be
# retained separately as an explicit creator strategy preference for Shorts.
_PLATFORM_TAGS = {
    "short", "shorts", "yt", "youtube", "youtube shorts", "viral", "viral shorts",
    "trending", "trending shorts", "short video", "video", "fyp",
}
_PREFERRED_SHORT_TAGS = {"yt", "shorts"}
_SHORTS_TITLE_RE = re.compile(r"(?<![\w#])#shorts(?!\w)", re.IGNORECASE)
_TITLE_EMOJI_RE = re.compile(r"[\U0001F300-\U0001FAFF\u2600-\u27BF]")
_GENERIC_FORMAT_TAGS = {
    "shorts", "yt", "youtube", "youtube shorts", "viral", "viral shorts",
    "trending", "trending shorts", "short video", "video", "fyp",
}
# Context a description must never invent. The list was applied to every video,
# but most of it only makes sense for reflective quote/story content: there,
# "night", "healing", "boyfriend" or "love" invents a scene or relationship the
# creator never described. For a recipe, review, or tutorial the same words are
# ordinary copy ("you'll love this", "get the ratio right", "great for the
# family", "steep for 12 hours"), and rejecting them sent good AI output to the
# broken fallback. Clinical claims stay banned everywhere.
_CLINICAL_CONTEXT_TERMS = {
    "therapy", "therapist", "clinical", "diagnosis", "depression", "anxiety", "trauma",
}
# Words the quote's own feeling supports: a quote about loving or missing
# someone may be packaged as love, and one about healing as peace or
# comfort. They were banned outright, which rejected this channel's ordinary
# vocabulary; "right" and "wrong" are not a scene. A quote about silence or
# loneliness still cannot be sold as comfort, nor any quote as a night scene.
_LOVE_CONTEXT_TERMS = {"love", "lover", "romance", "romantic", "unrequited"}
_COMFORT_CONTEXT_TERMS = {"peace", "peaceful", "comfort", "comforting", "healing"}
_LOVE_FEELING_KEYS = {"lov", "hear", "miss"}
_COMFORT_FEELING_KEYS = {"heal"}
_REFLECTIVE_CONTEXT_TERMS = {
    "childhood", "workplace", "partner", "boyfriend", "girlfriend", "husband", "wife", "product",
    "review", "comparison", "customer", "office", "school", "family",
    "night", "nighttime", "midnight", "dark", "darkness", "empty", "deserted",
    "room", "rooms", "hour", "hours",
} | _LOVE_CONTEXT_TERMS | _COMFORT_CONTEXT_TERMS
_UNSUPPORTED_CONTEXT_TERMS = _CLINICAL_CONTEXT_TERMS | _REFLECTIVE_CONTEXT_TERMS
# Formats that cannot be inferred from what the video contains; only the
# creator can say a video is one ("In this vlog" on a talking-head script).
_SUPPLIED_ONLY_FORMATS = {"vlog", "podcast", "interview", "livestream"}
# Production terms describe the shoot, not what a viewer gets from the video.
_PRODUCTION_JARGON_RE = re.compile(r"\btalking[\s_-]*heads?\b|\bb[\s-]?roll\b", re.IGNORECASE)
# The writer's fidelity rules, narrated back to the viewer: "...honoring the
# exact emotional weight ... without adding external stories or invented
# outcomes". Legitimate copy never describes what it chose not to invent.
_PROCESS_NARRATION_RE = re.compile(
    # Not "without any context": "no context" clips are a genre of their own.
    r"\bwithout\s+(?:adding|inventing|making\s+up)\b[^.!?\n]{0,40}?"
    r"\b(?:stor(?:y|ies)|assumptions?|details?|outcomes?|events?|facts?|context|claims?|embellishments?|narratives?)\b"
    r"|\binvented\s+(?:outcomes?|stor(?:y|ies)|details?|events?|facts?|context|claims?)\b"
    r"|\b(?:external|outside)\s+(?:stor(?:y|ies)|assumptions?|narratives?|context)\b"
    r"|\b(?:exact|original)\s+emotional\s+(?:idea|weight|meaning)\b"
    # Not "source material" or "true to the original": adaptations and covers
    # use those legitimately.
    r"|\bcreator(?:['’]s)?\s+(?:source|intent|words)\b|\bsource\s+fidelity\b"
    r"|\b(?:stays?|staying|remains?|remaining)\s+(?:true|faithful)\s+to\s+the\s+(?:quote|source|creator)\b"
    r"|\bno\s+(?:invented|added|made[\s-]up)\s+(?:details?|stor(?:y|ies)|facts?|events?)\b",
    re.IGNORECASE,
)


def description_review_text(value: Any) -> str:
    """A description as the model review should read it: everything a viewer sees.

    The prose, the chapter lines and the hashtag line, with blank runs
    collapsed. ``description_prose`` is the same text without the last two;
    the gate accepts a review item written against either, and counts the
    chapter lines as read only when the item had them.
    """

    return re.sub(r"\n{3,}", "\n\n", normalize_unicode(value)).strip()


def description_chapter_labels(value: Any) -> list[str]:
    """The text of each chapter line: "The pumps shut down" from "0:05 The pumps shut down"."""

    found = (timestamp_line(line) for line in normalize_unicode(value).splitlines())
    return [item[2].strip() for item in found if item and item[2].strip()]


def description_hashtags(value: Any) -> list[str]:
    """The hashtags a description carries on its own hashtag lines, as written."""

    return [
        tag for line in normalize_unicode(value).splitlines()
        if re.fullmatch(r"\s*(?:#[^\s#]+\s*)+", line) for tag in re.findall(r"#[^\s#]+", line)
    ]


def description_prose(value: Any) -> str:
    """A description without its chapter list and its hashtag line.

    The timestamp lines are the creator's own, pasted for YouTube's chapters;
    judged as copy they read as a repeated keyword list and pushed a full
    description past its word band. The hashtags are judged as hashtags:
    read as words, "#LiveStream" called a tutorial a livestream, and a
    hashtag diluted a quote-only Short's description score.
    """

    lines = [
        line for line in normalize_unicode(value).splitlines()
        if not timestamp_line(line) and not re.fullmatch(r"\s*(?:#[^\s#]+\s*)+", line)
    ]
    return re.sub(r"\n{3,}", "\n\n", "\n".join(lines)).strip()


def narrates_process(text: Any) -> bool:
    """True when copy describes the writing rules instead of the video."""

    return bool(_PROCESS_NARRATION_RE.search(normalize_unicode(text)))


def strip_process_narration(text: str) -> str:
    """Cut rule-narrating clauses out of copy, keeping the rest of each sentence.

    "...set against a rainy road, honoring the exact emotional weight ...
    without adding external stories." keeps "...set against a rainy road."
    A sentence with nothing viewer-facing left is dropped.
    """

    kept_paragraphs: list[str] = []
    for paragraph in re.split(r"\n\s*\n", str(text or "")):
        sentences = re.split(r"(?<=[.!?])\s+", paragraph.strip())
        kept: list[str] = []
        for sentence in sentences:
            match = _PROCESS_NARRATION_RE.search(sentence)
            if not match:
                kept.append(sentence)
                continue
            head = sentence[:match.start()]
            comma = head.rfind(",")
            if comma != -1:
                head = head[:comma]
            head = re.sub(r"\s+(?:and|while|by|through|with|as|all)\s*$", "", head.rstrip(" ,;:-–—"), flags=re.IGNORECASE)
            trailing = re.findall(r"\s*[\U0001F300-\U0001FAFF☀-➿]+\s*$", sentence)
            if len(re.findall(r"[^\W\d_]+", head)) >= 4:
                kept.append(head.rstrip() + "." + (" " + trailing[0].strip() if trailing else ""))
        if kept:
            kept_paragraphs.append(" ".join(kept))
    return "\n\n".join(kept_paragraphs).strip()


# How a Short was made, which its viewers are already watching: "This video
# features a person walking alone ... in slow motion, accompanied by the exact
# on-screen text: ..." was a live Short's whole description.
_PRODUCTION_NOTE_RE = re.compile(
    r"\b(?:this|the)\s+(?:video|short|clip|reel)\s+(?:features|shows|captures|follows|opens\s+(?:on|with))\b"
    r"|\bthe\s+(?:video|clip|reel)\s+is\b"
    r"|\bon[\s-]?screen\s+(?:text|quote|caption|words?)\b|\btext\s+overlay\b"
    r"|\bthe\s+(?:video\s+)?background\s+(?:is|shows|features|has)\b"
    r"|\bslow[\s-]?motion\b|\baccompanied\s+by\b",
    re.IGNORECASE,
)


def _line_sentences(line: str) -> list[str]:
    return [part for part in re.split(r"(?<=[.!?…])\s+", line.strip()) if part]


def _is_production_note(sentence: str, subject: str) -> bool:
    # A phrase the creator's own subject uses ("slow motion lightning") is the
    # video's topic, not a note on how it was made.
    return any(match.group(0).casefold() not in subject
               for match in _PRODUCTION_NOTE_RE.finditer(normalize_unicode(sentence)))


def production_note_sentences(text: Any, subject: Any = "") -> list[str]:
    """Sentences of a description that describe the production, not what the video means."""

    folded = normalize_unicode(subject).casefold()
    return [sentence for line in str(text or "").splitlines() for sentence in _line_sentences(line)
            if _is_production_note(sentence, folded)]


def strip_production_notes(text: Any, subject: Any = "") -> str:
    """A Short's description without its production-note sentences; "" when nothing else is left."""

    folded = normalize_unicode(subject).casefold()
    lines: list[str] = []
    for line in str(text or "").splitlines():
        sentences = _line_sentences(line)
        kept = [sentence for sentence in sentences if not _is_production_note(sentence, folded)]
        if len(kept) == len(sentences):
            lines.append(line)
        elif kept:
            lines.append(" ".join(kept))
    return re.sub(r"\n{3,}", "\n\n", "\n".join(lines)).strip()


_MOVED_ON_PERSON_RE = re.compile(
    r"\b(?:(?:the|that|other|another|a)\s+)?(?:person|someone|somebody|they)\s+(?:who\s+)?(?:has\s+|have\s+)?moved\s+on(?:\s+from\s+your\s+life)?\b",
    re.IGNORECASE,
)
_DESCRIPTION_BOILERPLATE = (
    re.compile(r"\b(?:this (?:video|short) focuses on|this (?:video|short) explores|experience a brief moment of)\b", re.IGNORECASE),
    re.compile(r"\b(?:perfect for anyone who|take a moment to breathe and process)\b", re.IGNORECASE),
)
_INSTRUCTIONAL_SOURCE_RE = re.compile(
    r"\b(?:tutorial|walkthrough|step[- ]by[- ]step|practical tips?|guide|"
    r"we (?:explain|cover|break down|show)|here are|demonstrat(?:e|ion)|instructions?)\b",
    re.IGNORECASE,
)
_UNSUPPORTED_INSTRUCTIONAL_RE = re.compile(
    r"\b(?:coping with|dealing with|overcome|practical (?:tips?|ways?)|advice|"
    r"common questions?|signs (?:it is|you|of)|tips and tricks|q\s*&\s*a|tutorial|explain(?:s|ing)?|break(?:ing)? down|"
    r"step[- ]by[- ]step|beginner(?:-friendly)? guide|complete guide|guide to|lessons?|"
    r"how to (?:cope|deal|fix|make|clean|improve|handle|recover|move on)|how you can handle|"
    r"walk(?:s|ing)? through|explor(?:e|ing) (?:how|the)|"
    r"understanding (?:grief|loss|absence|silence|emotions?|feelings?))\b",
    re.IGNORECASE,
)
_INSTRUCTIONAL_CONTEXT_RE = re.compile(
    r"\b(?:tutorial|how[- ]to|walkthrough|guide|educational|explainer|comparison|review|demonstration)\b",
    re.IGNORECASE,
)
_PROCEDURAL_ACTION_RE = re.compile(
    r"\b(?:check|inspect|adjust|reduce|lower|use|remove|blow|clean|try|reposition)\b",
    re.IGNORECASE,
)


def title_similarity(left: Any, right: Any) -> float:
    """Combine Unicode sequence and token overlap similarity."""

    left_text = " ".join(unicode_words(left))
    right_text = " ".join(unicode_words(right))
    if not left_text or not right_text:
        return 0.0
    sequence = SequenceMatcher(None, left_text, right_text).ratio()
    left_tokens, right_tokens = set(left_text.split()), set(right_text.split())
    overlap = len(left_tokens & right_tokens) / max(len(left_tokens | right_tokens), 1)
    return round(max(sequence, overlap), 4)


def title_copies_quote(value: Any, exact_quote: Any) -> bool:
    """Catch full and truncated quote copies after hashtags/emoji are removed."""

    title_words = [word for word in unicode_words(value) if word != "shorts"]
    quote_words = unicode_words(exact_quote)
    if not title_words or not quote_words:
        return False
    if title_similarity(" ".join(title_words), " ".join(quote_words)) >= 0.86:
        return True
    title_set, quote_set = set(title_words), set(quote_words)
    return len(title_words) >= 5 and len(title_set & quote_set) / len(title_set) >= 0.9


# "Alone quotes for when people misunderstand you", "Heart touching sad pain
# quotes for missing someone": a search phrase with a format word, where the
# title should carry the quote's feeling. "lines" counts only near the start
# ("Deep lines for ..."); later it is ordinary ("the lines on your hands").
_KEYWORD_QUOTES_TITLE_RE = re.compile(
    r"\b(?:quotes?|status|shayari|captions?)\s+(?:for|about|on|when|that|to)\b"
    r"|^\W*(?:[^\W\d_]+[\s-]+){0,3}lines\s+(?:for|about|on|when|that|to)\b",
    re.IGNORECASE,
)
# Curly and straight marks are one character to a reader: a title typed with
# "it's" copies a quote written with "it’s". So are "‹" and "›", which
# YouTube-safe copy writes for "<" and ">".
_STRAIGHT_MARKS = str.maketrans({"’": "'", "‘": "'", "“": '"', "”": '"', "‹": "<", "›": ">"})


def _fold_marks(text: Any) -> str:
    return normalize_unicode(text).translate(_STRAIGHT_MARKS)


def _keyword_quotes_title(body: str, quote: Any) -> bool:
    """A "<keyword> quotes for ..." construction the quote's own words do not contain."""

    match = _KEYWORD_QUOTES_TITLE_RE.search(body)
    return bool(match) and match.group(0).casefold() not in _fold_marks(quote).casefold()
# The title voices the feeling or speaks to the viewer.
_VOICE_RE = re.compile(r"\b(?:you|your|yourself|you['’](?:re|ve|ll)|i|i['’]m|me|my|myself|we|us|our)\b", re.IGNORECASE)
# Labels in a creator's notes ("the quote is-", "the video is-"), not the scene.
_NOTE_LABEL_WORDS = {"quote", "video", "background", "visual", "visuals", "text", "screen", "reel", "short", "format"}


def _shares_root(word: str, roots: set[str]) -> bool:
    """Same root, or the same long stem ("misunderstood" and "misunderstand")."""

    root = _quality_root(word)
    return root in roots or any(
        len(commonprefix([root, other])) >= max(5, min(len(root), len(other)) - 3) for other in roots
    )


def _feeling_keys(text: Any) -> set[str]:
    # "betrayal" and "betrayed", "love" and "loving" name one feeling.
    return {_quality_root(word)[:4] for word in feeling_words(text)}


def title_body(title: Any) -> str:
    """A title as the viewer reads it: without #shorts, emoji and their joiners."""

    body = _TITLE_EMOJI_RE.sub(" ", _SHORTS_TITLE_RE.sub(" ", normalize_unicode(title)))
    return re.sub(r"\s+", " ", body.replace("‍", "").replace("️", "")).strip(" -|")


def _quote_tokens(text: Any) -> list[tuple[str, int, int]]:
    """(word, start, end) of each word of ``_fold_marks(text)``, so the punctuation between two words can be read.

    Words are read as unicode_words reads them: a Tamil or Hindi vowel sign
    is part of its word, not a break inside it.
    """

    return word_spans(_fold_marks(text))


def title_cuts_quote(title: Any, quote: Any) -> bool:
    """True when the title is a run of the quote's words that stops mid-phrase.

    "But it's more about who makes you seen felt heard" stops inside its
    list; "The heart has a strange habit of missing people" stops where a new
    phrase begins. A title in its own words is not judged here.
    """

    body = title_body(title)
    flat_quote = _fold_marks(quote)
    tokens = _quote_tokens(flat_quote)
    run = _quote_run(body, flat_quote)
    if _ELLIPSIS_RE.search(body) and not _quotes_own_ellipses(body, flat_quote, run):
        return True
    if not run or run[1] - run[0] < 2 or run[1] - run[0] >= len(tokens):
        return False
    end = run[1]
    if end >= len(tokens):
        return False
    gap = flat_quote[tokens[end - 1][2]:tokens[end][1]]
    # "Nothing hurts | the way your silence did": cut before its comparison, it says the opposite.
    if _opens_comparison([word for word, _, _ in tokens], end) and not re.search(r"[.;!?…]", gap):
        return True
    if run[1] - run[0] < 4:
        return False
    return not (re.search(r"[.,;:!?…—–-]", gap) or tokens[end][0] in QUOTE_PHRASE_STARTS)


_ELLIPSIS_RE = re.compile(r"\.{3}|…")


def _quotes_own_ellipses(body: str, flat_quote: str, run: tuple[int, int] | None) -> bool:
    """Whether every ellipsis in a title made of the quote's words is the quote's own, between the same words.

    "I miss you... more than words can say" is the whole quote; "I miss you..." cuts it.
    """

    if not run:
        return False
    text = _fold_marks(body)
    spans = word_spans(text)
    quote = _quote_tokens(flat_quote)
    if len(spans) != run[1] - run[0]:
        return False
    title_gaps = [text[:spans[0][1]], *(text[a[2]:b[1]] for a, b in pairwise(spans)), text[spans[-1][2]:]]
    # Before its first word and after its last, only at the quote's own start and end.
    quote_gaps = [
        flat_quote[:quote[0][1]] if run[0] == 0 else "",
        *(flat_quote[a[2]:b[1]] for a, b in pairwise(quote[run[0]:run[1]])),
        flat_quote[quote[-1][2]:] if run[1] == len(quote) else "",
    ]
    return all(not _ELLIPSIS_RE.search(gap) or _ELLIPSIS_RE.search(own) for gap, own in zip(title_gaps, quote_gaps))


_DENIAL_ENDS = {"but", "yet", "instead", "than"}
_COMPARED_SUBJECTS = {"i", "you", "we", "they", "he", "she", "it", "someone", "anyone", "everyone"}
# "and I ...", "so we ...": a new clause with its own subject, outside the denial before it.
_CLAUSE_JOINERS = {"and", "or", "so"}
_SUBJECT_ONLY_PRONOUNS = {"i", "we", "they", "he", "she"}


def _opens_comparison(words: list[str], index: int) -> bool:
    """Whether a comparison starts at ``index``: "than ...", "the way ...", "like I ...", "as you ..."."""

    word = words[index].casefold() if index < len(words) else ""
    following = words[index + 1].casefold() if index + 1 < len(words) else ""
    return (word == "than" or (word == "the" and following == "way")
            or (word in {"like", "as"} and following in _COMPARED_SUBJECTS))


def _quote_run(title: Any, quote: Any) -> tuple[int, int] | None:
    """Where a title made of the quote's own words sits in it: (first, past-last) word index, or None."""

    words = unicode_words(_fold_marks(title_body(title)), min_length=1)
    quote_words = [word for word, _, _ in _quote_tokens(quote)]
    if not words:
        return None
    for start in range(len(quote_words) - len(words) + 1):
        if quote_words[start:start + len(words)] == words:
            return start, start + len(words)
    return None


def title_stops_before_payoff(title: Any, quote: Any) -> bool:
    """True when a title made of the quote's words carries only its setup.

    "Some people keep you close enough to need you" loses "but never close
    enough to choose you". A title in new words is not judged: it may carry
    the point without the quote's own words.
    """

    # One line, as quote_punchline reads it: a quote broken over lines still has its turn.
    flat_quote = re.sub(r"\s+", " ", _fold_marks(quote))
    punchline = quote_punchline(flat_quote)
    if not punchline:
        return False
    cut = flat_quote.casefold().rfind(punchline.casefold()[:40])
    # A run of the quote's own words that ends before the punchline begins
    # stops before it, whatever words the punchline uses ("For some reason, I
    # never thought there would be an after you" | "But there was, and I was in it").
    run = _quote_run(title, flat_quote)
    if run and cut > 0:
        return run[1] <= len(_quote_tokens(flat_quote[:cut]))
    setup_roots = {_quality_root(word) for word in _meaningful_words(flat_quote[:cut] if cut > 0 else "")}
    payoff_roots = {_quality_root(word) for word in _meaningful_words(punchline)} - setup_roots
    if not setup_roots or not payoff_roots:
        return False
    title_roots = [_quality_root(word) for word in _meaningful_words(_fold_marks(title_body(title)))]
    hits = [root for root in title_roots if root in setup_roots or root in payoff_roots]
    if len(hits) < 2 or len(hits) / max(len(title_roots), 1) < 0.5:
        return False
    return not any(root in payoff_roots for root in title_roots)


# A wish or a hope states what is not so; its title may say so plainly. Only
# the verb does: "Never give up hope" denies giving up, and a title may not
# drop its "never".
_COUNTERFACTUAL_RE = re.compile(
    r"\b(?:i|we)\s+(?:(?:still|just|really|only|always|so|truly)\s+)?(?:wish(?:ed)?|hoped?)\b"
    r"|^\W*wish(?:ed)?\b|\b(?:wishing|hoping|if only)\b",
    re.IGNORECASE,
)


def _has_negator(tokens: list[str]) -> bool:
    return any(is_negator(token) for token in tokens)


def _negated_at(tokens: list[str], position: int) -> bool:
    return _has_negator(tokens[max(0, position - 2):position])


def _denial_end(words: list[str], start: int) -> int:
    """Where a denial stops: at a contrast, a comparison, or a new clause, which state what is so."""

    for index in range(start, len(words)):
        if words[index].casefold() in _DENIAL_ENDS or _opens_comparison(words, index):
            return index
        if (words[index].casefold() in _CLAUSE_JOINERS and index + 1 < len(words)
                and words[index + 1].casefold() in _SUBJECT_ONLY_PRONOUNS):
            return index
    return len(words)


def _asserts_denied_words(title_tokens: list[str], quote: str) -> bool:
    """Whether the title states, without a negation, three or more words a clause of the quote denies.

    "Because you stopped caring, you lose them ..." keeps "because you
    stopped caring" from "You don't lose people because you stopped caring"
    and drops its "don't". Words the quote also affirms elsewhere are its own,
    and so is what follows a contrast or a comparison: in "Not even the coldest
    winters can make me shiver the way I did when I found out it was all a
    lie", only the winters are denied.
    """

    clauses = [unicode_words(part, min_length=1) for part in re.split(r"[,.;:!?]+|\s[-–—]\s", quote)]
    affirmed_words: list[list[str]] = []
    predicates: list[list[str]] = []
    for words in clauses:
        denied_at = next((index for index, word in enumerate(words) if is_negator(word)), None)
        if denied_at is None:
            affirmed_words.append(words)
            continue
        end = _denial_end(words, denied_at + 1)
        predicates.append(words[denied_at + 1:end])
        if end < len(words):
            affirmed_words.append(words[end:])
    affirmed = [f" {' '.join(words)} " for words in affirmed_words]
    title_text = f" {' '.join(title_tokens)} "
    for predicate in predicates:
        for size in range(len(predicate), 2, -1):
            for start in range(len(predicate) - size + 1):
                phrase = " ".join(predicate[start:start + size])
                if (
                    f" {phrase} " in title_text and len(_meaningful_words(phrase)) >= 2
                    and not any(f" {phrase} " in other for other in affirmed)
                ):
                    return True
    return False


def title_reverses_quote(title: Any, quote: Any) -> bool:
    """True when the title negates, or un-negates, a verb or claim it shares with the quote.

    "Why I finally stopped loving you" reverses "I never stopped loving
    you"; "Giving up on someone never happens overnight" keeps "You don't
    give up overnight on someone", its negation carried by another word.
    A word the quote both denies and affirms ("it's not about who knows you
    ... it's more about who makes you seen") is not reversed by either use.
    A question may rephrase a question ("Did I deserve the bare minimum?"
    for "didn't I deserve ...?"), and a wish may be stated plainly.
    """

    body = _fold_marks(title_body(title))
    flat_quote = _fold_marks(quote)
    if ("?" in body and "?" in flat_quote) or _COUNTERFACTUAL_RE.search(flat_quote):
        return False
    quote_tokens = unicode_words(flat_quote, min_length=1)
    title_tokens = unicode_words(body, min_length=1)
    # A question asserts nothing. One built from the quote's own words asks
    # the viewer what the quote asks ("Why do you keep visiting the circus?"
    # for "... ask yourself why you keep visiting the circus").
    if body.rstrip().endswith("?") and _ASKED_RE.search(body) and _shares_run(title_tokens, quote_tokens, 3):
        return False
    quote_negates = _has_negator(quote_tokens)
    title_negates = _has_negator(title_tokens)
    if not title_negates and not any(token in _STOP_VERBS for token in title_tokens[:2]) and _asserts_denied_words(
            title_tokens, flat_quote):
        return True
    meaningful = set(_meaningful_words(flat_quote)) & set(_meaningful_words(body))
    for word in meaningful:
        root = _quality_root(word)
        quote_uses = [_negated_at(quote_tokens, i) for i, token in enumerate(quote_tokens) if _quality_root(token) == root]
        title_uses = [_negated_at(title_tokens, i) for i, token in enumerate(title_tokens) if _quality_root(token) == root]
        if not quote_uses or not title_uses:
            continue
        # "Stop blaming the clown" says what "don't blame the clown" says:
        # stopping is the title's negation, as long as the other side's own
        # negation is a plain one ("never stopped loving" is not).
        if all(quote_uses) and not any(title_uses) and not title_negates:
            if not (_stopped(title_tokens, root) and not _stopped(quote_tokens, root)):
                return True
        if all(title_uses) and not any(quote_uses) and not quote_negates:
            if not (_stopped(quote_tokens, root) and not _stopped(title_tokens, root)):
                return True
    return False


_STOP_VERBS = {"stop", "stops", "stopped", "stopping", "quit", "quits", "quitting"}
# A question in its grammar, not a statement with a question mark: "Why do
# you keep ...?", "Are you letting ...?"; not "Why I finally stopped loving you?".
_ASKED_RE = re.compile(
    r"^\W*(?:(?:why|how|when|where|what|who)\s+)?(?:do|does|did|are|is|am|was|were|will|would|can|could|should|"
    r"have|has)\s+(?:you|i|we|they|he|she|it|your|my|the|this|that|anyone|someone)\b",
    re.IGNORECASE,
)


def _stopped(tokens: list[str], root: str) -> bool:
    """Whether every use of the word follows "stop" or "quit" within two words: "stop blaming"."""

    uses = [index for index, token in enumerate(tokens) if _quality_root(token) == root]
    return bool(uses) and all(any(token in _STOP_VERBS for token in tokens[max(0, index - 2):index]) for index in uses)


def _shares_run(left: list[str], right: list[str], size: int) -> bool:
    """Whether two word lists share a run of ``size`` consecutive words."""

    runs = {tuple(right[start:start + size]) for start in range(len(right) - size + 1)}
    return any(tuple(left[start:start + size]) in runs for start in range(len(left) - size + 1))


def quote_title_issues(title: Any, quote: Any, *, index: int | None = None) -> list[dict[str, Any]]:
    """The pass/fail checks of a quote Short's title.

    The quote itself, its punchline clause, and a title in new words all
    pass. A title fails when it cuts the quote mid-phrase or ends in "…",
    stops before the quote's turn, reverses the quote's meaning, or is a
    "<keyword> quotes for ..." search construction. YouTube's 100-character
    limit is the only length rule. A clause of a quote that would fit whole
    still passes here; the gate notes it as ``partial_quote_title`` and
    ``short_title_fit`` ranks the whole quote above it.
    """

    issues: list[dict[str, Any]] = []
    body = title_body(title)
    love_heals = r"\blove\s+(?:(?:can|will|may)\s+)?heals?\b"
    if (re.search(love_heals, body, re.I) and re.search(r"\b(?:hurt|cut|scar)\b", str(quote), re.I)
            and not re.search(love_heals, str(quote), re.I)):
        issues.append(_issue("unsupported_causal_claim", "title",
            "Healing from hurt in love does not establish that love causes the healing.", index=index))
    if title_cuts_quote(body, quote):
        issues.append(_issue(
            "quote_title_cut", "title",
            "Title cuts the quote mid-phrase or ends in an ellipsis; use the whole quote, its punchline clause, or new words.",
            index=index,
        ))
    if title_stops_before_payoff(body, quote):
        issues.append(_issue(
            "missing_quote_payoff", "title",
            "Title stops before the quote's turn; keep the idea after it.", index=index,
        ))
    if title_reverses_quote(body, quote):
        issues.append(_issue(
            "reversed_quote_meaning", "title",
            "Title reverses the quote's meaning by negating, or dropping the negation of, a claim it shares with the quote.",
            index=index,
        ))
    if _keyword_quotes_title(body, quote):
        issues.append(_issue(
            "keyword_quotes_title", "title",
            "A quote Short's title carries the quote's feeling, not a '<keyword> quotes for ...' search phrase.",
            index=index,
        ))
    return issues


def safe_quote_title(quote: Any) -> str:
    """The quote as a title that passes this gate's own title checks.

    Whole when it fits YouTube's 100 characters, else its best complete span
    (source_cues.quote_title),
    chosen with the checks a quote Short's title is judged by here, so a
    fallback never ships a title the gate would reject as cut, stopped before
    its turn, reversed, ungrammatical or too vague.
    """

    flat = normalize_unicode(quote)
    brief = {"exact_quote": flat, "video_format": "youtube_shorts"}
    feelings = _feeling_keys(flat)

    def passes(title: str) -> bool:
        return not (
            quote_title_issues(title, flat)
            or title_fluency_issues(title, quote=flat)
            or _title_usefulness_issues(
                title, flat, brief, True, [], index=0, source_overlap_supported=True, feelings=feelings,
            )
            or (len(unicode_words(title)) < 2 and not _is_whole_quote(title, flat))
        )

    # The whole quote is the title up to YouTube's own limit: a clause of it
    # (the old 85-character cut-off) says half of what the viewer reads on screen.
    return quote_title(flat, whole_max_chars=100, accept=passes)


def _is_whole_quote(title: Any, quote: Any) -> bool:
    """Whether a title is the complete quote, emoji, #shorts and punctuation aside ("Breathe" for "Breathe.")."""

    words = unicode_words(_fold_marks(title_body(title)), min_length=1)
    return bool(words) and words == unicode_words(_fold_marks(quote), min_length=1)


def title_is_partial_quote(title: Any, quote: Any) -> bool:
    """A title that is only a run of the quote's own words, when the whole quote would fit in a title.

    "It's lonely because you used to be here." for "Christmas isn't lonely
    because I'm alone. It's lonely because you used to be here." (82
    characters): allowed as a variant, never ranked above the whole quote.
    """

    flat = re.sub(r"\s+", " ", _fold_marks(quote)).strip()
    if not flat or len(flat) > 100:
        return False
    run = _quote_run(title, flat)
    return run is not None and (run[1] - run[0]) < len(_quote_tokens(flat))


def short_title_fit(title: Any, quote: Any, source: Any = "") -> int:
    """How well a quote Short's title carries the quote, 0-100. Deterministic.

    This ranks a quote Short's own title candidates against each other; it
    predicts nothing about views. A title scores for being faithful to the
    quote's meaning (two of its words are enough), keeping the feeling it
    names, and voicing it or speaking to the viewer. Words only the scene
    supplies ("A rainy night walk"), "<keyword> quotes for ..."
    constructions, titles that cut the quote or stop before its turn rank
    lower; one that reverses it ranks lowest. Length earns nothing: YouTube
    gives no title length target below its 100-character limit, and the old
    30-70 band ranked half a quote above the whole one. A clause of a quote
    that fits whole in a title ranks below the whole quote.
    """

    body = title_body(title)
    words = _meaningful_words(body)
    quote_roots = {_quality_root(word) for word in _meaningful_words(quote)}
    if not words or not quote_roots:
        return 0
    scene_roots = {
        _quality_root(word) for word in _meaningful_words(source)
        if word not in _NOTE_LABEL_WORDS and not _shares_root(word, quote_roots)
    }
    quote_hits = sum(1 for word in words if _shares_root(word, quote_roots))
    scene_hits = sum(1 for word in words if not _shares_root(word, quote_roots) and _quality_root(word) in scene_roots)
    quote_feelings = _feeling_keys(quote)
    score = 30 * min(quote_hits / 2, 1.0)
    score += 20 if not quote_feelings or quote_feelings & _feeling_keys(body) else 0
    score += 10 if _VOICE_RE.search(body) else 0
    score += 20  # every candidate; this share used to reward a 30-70 character length
    score += 0 if title_cuts_quote(body, quote) else 20
    score -= 10 if title_is_partial_quote(body, quote) else 0
    score -= 15 * min(scene_hits, 2)
    score -= 25 if _keyword_quotes_title(body, quote) else 0
    score -= 20 if title_stops_before_payoff(body, quote) else 0
    # Faithfulness is a gate, not one part of the sum: a well-made title about
    # something else ("Why you should never text your ex again") is not this quote's.
    if not quote_hits:
        score = min(score, 30)
    if title_reverses_quote(body, quote):
        score = min(score, 20)
    return int(round(max(0.0, min(100.0, score))))


def candidate_mechanism(title: str) -> str:
    """Describe a title mechanism without pretending it predicts performance."""

    lowered = normalize_unicode(title).casefold()
    if re.search(r"\bhow (?:to|i)\b|\bguide\b|\bsteps?\b|\btips?\b", lowered):
        return "practical utility"
    if "?" in title or re.search(r"\bwhy\b|\bwhat\b|\bhow\b", lowered):
        return "explanation"
    if re.search(r"\bvs\.?\b|\bcompared?\b|\bbetter\b", lowered):
        return "comparison"
    if re.search(r"\bmistake\b|\bwrong\b|\bmyth\b|\bmisconception\b", lowered):
        return "misconception correction"
    if re.search(r"\bafter\b|\bbefore\b|\bbecame\b|\bchanged\b|\bfrom .+ to\b", lowered):
        return "transformation"
    if re.search(r"\btruth\b|\bsecret\b|\bhidden\b|\bnobody\b", lowered):
        return "hidden mechanism"
    if re.search(r"\bdeserve\b|\bhurts?\b|\bsilence\b|\bheart\b|\bfeel\b", lowered):
        return "emotional tension"
    return "direct topic framing"


def is_short_content(script: str, creator_brief: dict[str, Any] | None = None) -> bool:
    """Whether the video is a Short; see source_cues.is_short_video, the one resolver."""

    # The structured brief preserves the creator's original source; the caller's
    # `script` can be an expanded research query.
    return is_short_video(script, creator_brief)


def is_silent_quote_only_short(script: str, creator_brief: dict[str, Any] | None = None) -> bool:
    """Identify a quote-led Short that does not supply instructional content."""

    brief = creator_brief or {}
    # Prefer the creator's preserved source to the expanded request/query text.
    # The latter is a research aid, not evidence that the video teaches anything.
    source = normalize_unicode(brief.get("content") or script)
    quote = normalize_unicode(brief.get("exact_quote") or brief.get("on_screen_text")) or source_quote(source, brief)
    return bool(
        quote
        and normalize_unicode(brief.get("voice_over")).casefold() == "none"
        and is_short_content(source, brief)
        and not source_supports_instructional_framing(source, brief)
    )


def source_supports_instructional_framing(script: str, creator_brief: dict[str, Any] | None = None) -> bool:
    """Return whether the creator source actually supports teaching/advice framing."""

    brief = creator_brief or {}
    source = normalize_unicode(brief.get("content") or script)
    quote = normalize_unicode(brief.get("exact_quote") or brief.get("on_screen_text"))
    if quote and quote.casefold() == source.casefold():
        return False
    context = " ".join(normalize_unicode(brief.get(field)) for field in (
        "video_format", "creator_intent", "content_constraints", "viewer_promise",
    ))
    if _INSTRUCTIONAL_CONTEXT_RE.search(context) or _INSTRUCTIONAL_SOURCE_RE.search(source):
        return True
    # A procedural source can be instructional even when the creator labels it
    # as a Short rather than a tutorial (for example, check/inspect/adjust).
    # The quote's own verbs ("Don't try to change people who use you") are not steps.
    spoken = normalize_unicode(brief.get("exact_quote"))
    procedure = source.replace(spoken, " ") if spoken else source
    actions = _PROCEDURAL_ACTION_RE.findall(procedure)
    return len(actions) >= 2 and bool(re.search(r"\b(?:if|then|to)\b", procedure, re.IGNORECASE))


def source_requires_noninstructional_framing(script: str, creator_brief: dict[str, Any] | None = None) -> bool:
    """Identify source-bound silent, story, and reflection content that cannot become a guide."""

    brief = creator_brief or {}
    if is_silent_quote_only_short(script, brief):
        return True
    if (
        normalize_unicode(brief.get("exact_quote") or brief.get("on_screen_text"))
        and not source_supports_instructional_framing(script, brief)
    ):
        return True
    context = " ".join(normalize_unicode(brief.get(field)) for field in (
        "creator_intent", "content_constraints", "visual_requirements",
    ))
    return bool(
        re.search(r"\b(?:story|storytelling|reflection|reflective|minimal|cinematic|narrative)\b", context, re.IGNORECASE)
        or re.search(r"\bnot\s+(?:a\s+)?(?:tutorial|guide|advice|therapy)\b", context, re.IGNORECASE)
    ) and not source_supports_instructional_framing(script, brief)


def source_withholds_message_content(script: str, creator_brief: dict[str, Any] | None = None) -> bool:
    """Identify story sources that mention an unread message but do not supply its words."""

    brief = creator_brief or {}
    source = normalize_unicode(brief.get("content") or script)
    mentions_short_message = bool(re.search(
        r"\bmessage\b.*?\b(?:only|just)?\s*(?:one|two|three|four|five|six|seven|eight|nine|ten|\d+)\s+words?\b",
        source,
        re.IGNORECASE,
    ))
    quoted_content = bool(re.search(r'["\u201c][^"\u201d]{1,80}["\u201d]', source))
    return mentions_short_message and not quoted_content


def has_unsupported_instructional_framing(value: Any, source: Any = "") -> bool:
    """Return whether text promises instruction a silent quote does not contain.

    Wording carried over from the creator source is reproduction, not an added claim.
    The guard matches bare verbs such as "explain", so a quote like "easier than
    explaining why I'm sad" would otherwise be rejected for containing its own words
    while the silent-quote rules simultaneously require reproducing it verbatim.
    Mirrors the source check already used by _unsupported_claims.
    """

    text = re.sub(r"(?<=[a-z])(?=[A-Z])", " ", normalize_unicode(value).replace("#", " "))
    matches = _UNSUPPORTED_INSTRUCTIONAL_RE.findall(text)
    if not matches:
        return False
    source_text = normalize_unicode(source).casefold()
    if not source_text:
        return True
    return any(match.casefold() not in source_text for match in matches)


def filter_source_hashtags(
    hashtags: Iterable[str], script: str, creator_brief: dict[str, Any] | None = None,
) -> list[str]:
    """Drop instructional hashtags when the creator source is non-instructional."""

    values = [normalize_unicode(item) for item in _listed(hashtags, split=True) if normalize_unicode(item)]
    if not source_requires_noninstructional_framing(script, creator_brief):
        return values
    return [item for item in values if not has_unsupported_instructional_framing(item, script)]


# Platform words carry no subject; "quotes" and "sad" are the niche's own
# established hashtags (#quotes, #SadLoveQuotes) and are kept.
_SHORT_HASHTAG_GENERIC = {"short", "shorts", "yt", "youtube", "video", "viral", "trending", "fyp"}
# Search intent reads badly at the front of a hashtag, and a trailing context
# phrase adds nothing: "#HowToMakeMangoIceCream" says less than "#MangoIceCream".
_HASHTAG_LEADING_INTENT = {"how", "to", "make", "making", "easy", "instant", "best", "simple", "quick"}
_HASHTAG_CONNECTIVES = {"of", "the", "a", "an", "and", "in", "for", "with", "at", "to", "on", "my", "your"}
# The hashtag viewers of the quote niche follow for a feeling, by the root of
# the quote's own feeling word; longer roots first so "forgiv" is not "forg".
# A heart is not a broken one: "A grateful heart is a happy heart" and "Follow
# your heart" were tagged #heartbreak.
_FEELING_HASHTAGS = (
    ("heartbr", "#heartbreak"), ("heartach", "#heartbreak"), ("broken", "#heartbreak"), ("forgiv", "#forgiveness"),
    ("lov", "#love"), ("miss", "#missingyou"), ("alon", "#loneliness"),
    ("lone", "#loneliness"), ("sile", "#silence"), ("trus", "#trust"), ("betr", "#betrayal"),
    ("heal", "#healing"), ("forg", "#memories"), ("memo", "#memories"), ("good", "#goodbye"),
    ("dese", "#selfworth"), ("regr", "#regret"), ("sad", "#sadquotes"), ("cry", "#sadquotes"),
    ("tear", "#sadquotes"), ("pain", "#sadquotes"), ("hurt", "#sadquotes"), ("soul", "#deepquotes"),
    ("happ", "#happiness"),
)


def feeling_hashtag(quote: Any) -> str:
    """The established hashtag for the first feeling a quote names and does not deny ("Don't cry"), or ""."""

    feeling_words = list(affirmed_feeling_words(quote))
    # An explicit broken heart is more specific than a preceding memory verb.
    # Keep the existing negation check: a heart that is not broken is different.
    if "broken" in feeling_words and re.search(r"\bbroken\s+heart\b", str(quote), re.IGNORECASE):
        return "#heartbreak"
    for word in feeling_words:
        root = _quality_root(word)
        for prefix, hashtag in _FEELING_HASHTAGS:
            # The word as written too: "missing" has the root "mis".
            if root.startswith(prefix) or word.startswith(prefix):
                return hashtag
    return ""


def _hashtag_words(hashtag: str) -> list[str]:
    """The words of "#SadLoveQuotes" or "#heartbreak"; a PascalCase hashtag is read at its capitals."""

    body = str(hashtag or "").lstrip("#")
    return re.findall(r"[A-Z]+(?![a-z])|[A-Z]?[a-z]+|\d+", body) or ([body] if body else [])


# A lowercase hashtag cannot be read at its capitals. A single word longer than
# this is a coined phrase ("#lettinggoofthewrongperson"), not a word such as
# "#forgiveness" or "#heartbreak".
_LONGEST_HASHTAG_WORD = 14


def _hashtag_length(hashtag: str) -> int:
    """Words in a hashtag, numbers aside: "#2IngredientIceCream" has three, "#WaitingOnAnEmptyRoad" five.

    An unreadable run of lowercase letters is counted at about seven letters a
    word: "#relationshipquotes" is a compound, "#lettinggoofthewrongperson" too long.
    """

    words = [word for word in _hashtag_words(hashtag) if not word.isdigit()]
    if len(words) == 1 and words[0].isascii() and len(words[0]) > _LONGEST_HASHTAG_WORD:
        return -(-len(words[0]) // 7)
    return len(words)


# Topic hashtags quote viewers follow, by the words that name the topic. A live
# December quote shipped only "#shorts #quotes", and quotes without a feeling
# word got a hashtag coined from a tag ("#GradualDeparture",
# "#DifficultYearReflection") that nobody follows. Longer patterns first.
_MONTHS = r"january|february|april|june|july|september|october|november|december"
_TOPIC_HASHTAGS = (
    (r"new\s+years?(?:['’]s)?", "#newyear"),
    (rf"(?:{_MONTHS})", None),  # the month's own hashtag, "#december"
    (r"friend(?:s|ship)?", "#friendship"),
    (r"break\s?ups?", "#breakup"),
    (r"relationships?|partners?", "#relationship"),
    (r"(?:grow(?:s|ing)?|grew|grown)\s+up", "#growingup"),
    (r"(?:move[sd]?|moving)\s+on", "#movingon"),
    (r"let(?:s|ting)?\s+(?:it\s+|them\s+|you\s+)?go", "#lettinggo"),
    (r"self[\s-]?worth|(?:your|my|own)\s+worth|value[sd]?\s+(?:you|me)", "#selfworth"),
    (r"self[\s-]?love", "#selflove"),
    (r"lonel(?:y|ier|iest|iness)|alone", "#loneliness"),
    (r"heal(?:s|ed|ing)?", "#healing"),
    (r"miss(?:es|ed|ing)?", "#missingyou"),
    (r"good-?byes?", "#goodbye"),
    (r"famil(?:y|ies)", "#family"),
    (r"mother|mom|mum", "#mother"),
    (r"father|dad", "#father"),
    (r"memor(?:y|ies)", "#memories"),
    (r"overthink(?:s|ing)?", "#overthinking"),
    (r"strength|strong(?:er)?|resilien(?:ce|t)", "#strength"),
    (r"growth", "#selfgrowth"),
    (r"hope", "#hope"),
    (r"peace", "#peace"),
    (r"trust", "#trust"),
    (r"silen(?:ce|t)", "#silence"),
    (r"lov(?:e[sd]?|ing)", "#love"),
    (r"life", "#lifequotes"),
)
_TOPIC_HASHTAG_RE = [(re.compile(rf"(?<![\w'’])(?:{pattern})(?![\w'’])", re.IGNORECASE), hashtag)
                     for pattern, hashtag in _TOPIC_HASHTAGS]
# A time of year is the topic only when the quote names it: the narration's
# "In January, they couldn't wait to see you" is no January quote.
_QUOTE_ONLY_TOPICS = {"#newyear", None}
# A feeling the text denies is not its topic ("I don't love you anymore",
# "never said goodbye"); a topic stays one ("You can't heal in the same place
# that broke you" is about healing).
_DENIABLE_TOPICS = {"#love", "#missingyou", "#loneliness", "#hope", "#peace", "#strength", "#goodbye"}
# A feeling is the video's topic only when the quote itself names it. The
# script and the tags use the same words in passing: "I used to hope someone
# would ask twice" put #hope on a quote about not being okay. A relation or
# an occasion (#friendship, #family, #breakup) may still come from them.
_FEELING_TOPICS = {
    "#love", "#missingyou", "#loneliness", "#hope", "#peace", "#strength", "#goodbye", "#healing", "#trust",
    "#silence", "#memories", "#selfworth", "#selflove", "#overthinking", "#selfgrowth", "#lifequotes",
    "#movingon", "#lettinggo",
}
# Hashtags quote viewers follow, so a quote Short may carry them as written
# even when they join two words ("#missingyou", "#newyear"). Any other joined
# hashtag must be one viewers are seen typing (see focused_short_hashtags).
ESTABLISHED_QUOTE_HASHTAGS = frozenset({
    *(hashtag for _, hashtag in _FEELING_HASHTAGS),
    *(hashtag for _, hashtag in _TOPIC_HASHTAGS if hashtag),
    *(f"#{month}" for month in _MONTHS.split("|")),
    "#brokenheart", "#lovehurts", "#selfrespect", "#motivation", "#lovequotes", "#sadlovequotes", "#gratitude",
    "#positivevibes", "#attitude", "#tamilquotes", "#hindiquotes", "#shayari", "#positivity",
    "#inspiration", "#discipline", "#mindset", "#success", "#selfcare", "#karma", "#faith", "#kindness",
    "#happiness", "#goodvibes", "#lifequotes", "#deepquotes", "#sadquotes",
})


def topic_hashtag(*sources: Any) -> str:
    """The established topic hashtag of the first topic the sources name and do not deny, or "".

    Sources are read in order (the quote, then the package's subject tags,
    then the creator's own script; a month or the new year only from the
    first), and within one the earliest mention wins:
    "December doesn't ask what you achieved" is #december, "I'm not scared of
    the new year" #newyear, "Life doesn't get easier" #lifequotes. "I don't
    love you anymore" names no love (_DENIABLE_TOPICS).
    """

    from win_engine.analysis.source_cues import denied_before

    for position, source in enumerate(sources):
        text = normalize_unicode(" ; ".join(str(item) for item in _listed(source)) if not isinstance(source, str)
                                 else source).replace("’", "'")
        found: list[tuple[int, str]] = []
        for pattern, hashtag in _TOPIC_HASHTAG_RE:
            if position and (hashtag in _QUOTE_ONLY_TOPICS or hashtag in _FEELING_TOPICS):
                continue
            for match in pattern.finditer(text):
                if hashtag not in _DENIABLE_TOPICS or not denied_before(text[:match.start()]):
                    found.append((match.start(), hashtag or f"#{match.group(0).casefold()}"))
                    break
        if found:
            return min(found)[1]
    return ""


def _searched_words(searched: Iterable[str]) -> set[str]:
    return {word.casefold() for phrase in _listed(searched) for word in unicode_words(phrase, min_length=1)}


def _searched_labels(searched: Iterable[str]) -> set[str]:
    """What viewers were seen typing, as a hashtag would spell it.

    Each word of each suggestion, and each whole suggestion of up to four
    words joined ("subway flooding" is "#subwayflooding"), with or without a
    leading "how to", and without its last word: the tag rule's own measure
    of "searched" is a suggestion that equals the phrase or adds one word to
    it ("santa math problems" for "santa math"). A piece cut out of the
    middle of a longer suggestion is not what anyone typed: "will you take"
    out of "will you take the risk quotes".
    """

    labels: set[str] = set()
    for phrase in _listed(searched):
        words = [word.casefold() for word in unicode_words(phrase, min_length=1)]
        labels.update(words)
        subject = words[:]
        while subject and subject[0] in _HASHTAG_LEADING_INTENT:
            subject = subject[1:]
        for run in (words, subject, words[:-1], subject[:-1]):
            if 2 <= len(run) <= 4:
                labels.add("".join(run))
    return labels


# Labels that say only "this is a Short" or name the platform. #shorts is the
# one the owner keeps, last; the rest add nothing and took a visible slot.
_FORMAT_HASHTAG_RE = re.compile(
    r"(?:yt|youtube)?shorts?(?:feed|video|videos|viral|youtube|yt|clip|clips)?|(?:viral|trending|new|daily|best)shorts?"
    r"|yt|youtube|shortvideos?|(?:yt|youtube)(?:video|videos|feed|viral)"
)
# Labels of a genre or a feeling that viewers follow as written. Read at
# their words they look like a piece of a sentence ("what if", "did you
# know", "you are not alone"), which is what the fragment rule refuses, so
# they are checked first.
ESTABLISHED_GENRE_HASHTAGS = frozenset({
    "#whatif", "#whatifs", "#didyouknow", "#howitworks", "#howitsmade", "#onthisday", "#thisdayinhistory",
    "#funfacts", "#funfact", "#factoftheday", "#todayilearned", "#foryou", "#foryoupage", "#behindthescenes",
    "#beforeandafter", "#thenandnow", "#dayinthelife", "#storytime", "#lifehacks", "#lifehack", "#howto", "#diy",
    "#pov", "#explained", "#mindblown", "#youarenotalone", "#iamenough", "#youareenough", "#youmatter",
    "#itsokay", "#itsokaytonotbeokay", "#bekind", "#nevergiveup", "#keepgoing", "#noregrets", "#thisisus",
    "#whoami", "#notetoself", "#realtalk", "#deepthoughts", "#quoteoftheday", "#thoughtoftheday",
    "#wordsofwisdom", "#mentalhealth",
})


def _names_proper_noun(hashtag: Any, texts: Iterable[str], source_words: Iterable[str] = ()) -> bool:
    """Whether a joined hashtag is a name the source writes with capitals: "Carl Jung", "Marina Beach", "New York".

    Every word must start with a capital where the source has it, so a
    sentence's first word does not make "Green tea" a name.
    """

    label = normalize_hashtag(str(hashtag or ""))
    words = [word for word in _hashtag_words(label) if not word.isdigit()]
    if len(words) < 2:
        words = _split_on_source(label.lstrip("#"), list(source_words))
    if len(words) < 2:
        return False
    # A name holds no grammar word: "Will You Take" and "People I Love" are a title's capitals.
    if any(word.casefold() in _HASHTAG_EDGE_WORDS for word in words):
        return False
    # "New Year's Eve" is the name #newyearseve joins: an "s" may carry its apostrophe.
    spelled = [re.escape(word[:-1]) + "['’]?s" if len(word) > 2 and word.casefold().endswith("s") else re.escape(word)
               for word in words]
    pattern = re.compile(r"(?<![\w'’])" + r"\s+".join(spelled) + r"(?:['’]s)?(?![\w])", re.IGNORECASE)
    for text in texts:
        flat = str(text or "")
        for match in pattern.finditer(flat):
            if not all(part[:1].isupper() for part in match.group(0).split()):
                continue
            # In a line written In Title Case every word has a capital and
            # none is a name: some other word of the line must be in lower
            # case (or the name stands alone, as in a quote's "- Carl Jung").
            line_start = flat.rfind("\n", 0, match.start()) + 1
            line_end = flat.find("\n", match.end())
            others = re.findall(r"[^\W\d_]{3,}", flat[line_start:match.start()] + " " + flat[match.end():line_end if line_end >= 0 else len(flat)])
            if not others or any(word[:1].islower() for word in others):
                return True
    return False


# A hashtag is a label, not a piece of a sentence. These shipped:
# #BeingMisunderstoodIs, #WillYouTake, #AboutChangingPerspective,
# #TheEmotionalDualityOfSolitude. A label does not open or close on a grammar
# word, and has no helping verb or subject pronoun inside it.
_HASHTAG_VERB_WORDS = {
    "is", "are", "was", "were", "will", "would", "can", "could", "should", "do", "does", "did",
    "you", "i", "we", "they", "he", "she",
}
_HASHTAG_EDGE_WORDS = _HASHTAG_VERB_WORDS | {
    "the", "a", "an", "of", "in", "for", "with", "at", "to", "on", "about", "from", "by", "into",
    "and", "but", "or", "if", "so", "as", "than", "when", "why", "what", "how", "who", "it", "that", "this",
}
_HASHTAG_TRAILING_WORDS = _HASHTAG_EDGE_WORDS | {"my", "your", "our", "their", "his", "her", "not", "no", "very", "more", "most"}


_APOSTROPHE_RE = re.compile(r"['’]")


def _bare_word(word: Any) -> str:
    """A source word without its possessive: "york's" names york."""

    return _APOSTROPHE_RE.split(str(word).casefold(), maxsplit=1)[0]


def _split_on_source(body: str, source_words: list[str]) -> list[str]:
    """A lowercase hashtag as the run of source words it joins ("newyork" -> new, york), or [].

    A word with an apostrophe joins either way: "york's" as "york" in
    #newyork, "it's" as "its" in #itsokay, "year's" as "years" in #newyearseve.
    """

    target = body.casefold()
    forms: list[tuple[str, str]] = []
    for word in source_words:
        low = str(word).casefold()
        # Nearly every word has one spelling; only one with an apostrophe has two.
        forms.append((_bare_word(low), _APOSTROPHE_RE.sub("", low)) if "'" in low or "’" in low else (low, low))
    for start in range(len(forms)):
        # Every way the words from here can be spelled so far, with the words used.
        runs: list[tuple[str, list[str]]] = [("", [])]
        for end in range(start, min(start + 5, len(forms))):
            runs = [
                (joined + form, [*used, form]) for joined, used in runs for form in dict.fromkeys(forms[end])
                if form and target.startswith(joined + form)
            ]
            if not runs:
                break
            for joined, used in runs:
                if joined == target:
                    return used
    return []


def hashtag_fragment(hashtag: Any, source_words: Iterable[str] = ()) -> bool:
    """Whether a hashtag is a piece of a sentence rather than a label.

    Read at its capitals ("#WillYouTake"), or, for a lowercase hashtag, as
    the source words it joins ("#beingmisunderstoodis"). A hashtag viewers
    already follow ("#missingyou") is a label whatever words it joins.
    """

    label = normalize_hashtag(str(hashtag or ""))
    if label.casefold() in ESTABLISHED_QUOTE_HASHTAGS or label.casefold() in ESTABLISHED_GENRE_HASHTAGS:
        return False
    words = [word.casefold() for word in _hashtag_words(label) if not word.isdigit()]
    if len(words) == 1:
        words = _split_on_source(words[0], list(source_words)) or words
    if len(words) < 2:
        return False
    return (words[0] in _HASHTAG_EDGE_WORDS or words[-1] in _HASHTAG_TRAILING_WORDS
            or any(word in _HASHTAG_VERB_WORDS for word in words))


def hashtag_names_source(hashtag: Any, source_words: Iterable[str]) -> bool:
    """Whether a hashtag names something the given words contain.

    Every word of "#SubwayFlooding" must be there ("subway", "flooding" or
    another form of it); a lowercase hashtag is one word of the source
    ("#chennai") or a run of its words joined ("#newyork").
    """

    written = list(source_words)
    listed = [_bare_word(word) for word in written]
    if not listed:
        return False
    roots = {_quality_root(word) for word in listed}
    words = [word.casefold() for word in _hashtag_words(normalize_hashtag(str(hashtag or ""))) if not word.isdigit()]
    if not words:
        return False
    if len(words) == 1 and not _shares_root(words[0], roots):
        # The words as written, so "it's okay" is found by #itsokay.
        return bool(_split_on_source(words[0], written))
    return all(word in _HASHTAG_CONNECTIVES or _shares_root(word, roots) for word in words)


def focused_short_hashtags(
    tags: Iterable[str], casing: dict[str, str] | None = None, *, quote: Any = "", proposed: Iterable[str] = (),
    context: Any = "", searched: Iterable[str] = (),
) -> list[str]:
    """At most two hashtags that name this video, then #shorts last.

    YouTube shows the first three hashtags by the title and does not need
    #shorts to recognise a Short, so the specific ones lead and #shorts,
    kept as the owner's habit, closes the list.

    For a quote Short the two are #quotes and the quote's feeling (#heartbreak,
    #selfworth), or the writer's proposal when it is a real word. A compound
    coined from a tag ("#VulnerabilityHangover", "#HowToKnowIfSomeoneValuesYou")
    is one nobody follows: at most one compound is used, never longer than
    three words, and only when no established hashtag fills the slot.

    A quote Short's hashtags are lowercase, and its second is always a real
    topic: the quote's feeling, else a topic hashtag (topic_hashtag) read from
    the quote, then ``tags``, then ``context`` (the creator's script), else
    #lifequotes. A hashtag that joins two words is used only when it is
    established (ESTABLISHED_QUOTE_HASHTAGS) or the joined word appears in
    ``searched``, the search suggestions research observed: "#GradualDeparture"
    built from the tag "gradual departure" is neither.

    Any other Short gets the same care: a hashtag the writer proposed must
    name something in ``context`` or the validated ``tags``; one built from a
    tag must name something in ``context`` when the script is given; and a
    piece of a sentence ("#WillYouTake", "#AboutChangingPerspective") is
    never a hashtag (hashtag_fragment). On every Short a hashtag that joins
    words is used only when it is established, seen in ``searched``, or a
    name the script writes with capitals (#MarinaBeach): "#HolidayPhysics"
    is none of these, and a single real topic word from the tags takes its
    place (#santa). A format label other than #shorts (#ytshorts,
    #shortsfeed) is never used.
    """

    result: list[str] = []
    compound_used = False
    compound_refused = False
    quote_text = normalize_unicode(quote)
    # A quote Short's joined hashtag must be typed joined; any other Short's may be a search phrase.
    typed = _searched_words(searched) if quote_text else _searched_labels(searched)
    context_texts = [str(item) for item in _listed(context)] if not isinstance(context, str) else [context]
    tag_list = [str(tag) for tag in _listed(tags)]
    context_words = unicode_words(
        " ".join(str(item) for item in _listed(context)) if not isinstance(context, str) else context, min_length=1,
    )
    quote_source_words = unicode_words(quote_text, min_length=1)
    tag_words = [word for tag in tag_list for word in unicode_words(tag, min_length=1)]

    def push(hashtag: str, *, grounding: list[str] | None = None) -> None:
        nonlocal compound_used, compound_refused
        hashtag = normalize_hashtag(hashtag)
        words = _hashtag_words(hashtag)
        if not hashtag or not words or len(hashtag) > 30 or len(result) >= 2:
            return
        if any(word.casefold() in _SHORT_HASHTAG_GENERIC for word in words) or _FORMAT_HASHTAG_RE.fullmatch(hashtag.casefold()[1:]):
            return
        length = _hashtag_length(hashtag)
        if length > 3 or (length > 1 and compound_used):
            return
        if hashtag_fragment(hashtag, [*quote_source_words, *context_words]):
            return
        label = hashtag.casefold()
        joined = length > 1 or len(_split_on_source(label[1:], [*quote_source_words, *context_words, *tag_words])) > 1
        established = label in ESTABLISHED_QUOTE_HASHTAGS or label in ESTABLISHED_GENRE_HASHTAGS or label[1:] in typed
        if quote_text:
            hashtag = label
            if length > 1 and not established:
                return
        else:
            # A hashtag that joins words is one viewers follow or type, or a
            # name the script itself writes; never one coined from a tag
            # (#HolidayPhysics). With the search suggestions at hand that is
            # checked against them; without them the words must at least be
            # the script's own, not merely a tag's.
            if joined and not established and not _names_proper_noun(hashtag, context_texts, context_words):
                if typed or (context_words and not hashtag_names_source(hashtag, context_words)):
                    compound_refused = True
                    return
            if grounding is not None and label[1:] not in typed and not hashtag_names_source(hashtag, grounding):
                return
        if any(_hashtag_overlaps(hashtag, item) for item in result):
            return
        result.append(hashtag)
        compound_used = compound_used or length > 1

    proposals = [str(item) for item in _listed(proposed, split=True) if str(item or "").strip()]
    if quote_text:
        push("#quotes")
        # A writer's proposal names a feeling the quote must carry: "#Heartbreak"
        # on "Didn't I deserve the bare minimum?" is a theme nobody chose.
        quote_words = unicode_words(quote_text)
        quote_stems = {word[:4] for word in quote_words if len(word) >= 3}
        quote_roots = {_quality_root(word) for word in quote_words}
        proposals = [
            item for item in proposals
            if any(word.casefold()[:4] in quote_stems for word in _hashtag_words(item) if len(word) >= 3)
            # A run of lowercase letters reads as one word, so "#leaveslowly"
            # passed as a real word on "they leave a little more every day".
            # One a quote Short may use is established, typed, or the quote's own word.
            and (normalize_hashtag(item).casefold() in ESTABLISHED_QUOTE_HASHTAGS
                 or normalize_hashtag(item).casefold()[1:] in typed
                 or _quality_root(normalize_hashtag(item)[1:]) in quote_roots)
        ]
    # What a proposal may name: the creator's script and the validated tags.
    # With neither given there is nothing to hold it against.
    proposal_grounding = [*context_words, *tag_words] or None
    # The feeling the quote names first (#selfworth, #heartbreak), then a single
    # real word the writer proposed, then its compound, then one from a validated tag.
    push(feeling_hashtag(quote))
    for item in proposals:
        if _hashtag_length(item) == 1:
            push(item, grounding=proposal_grounding)
    for item in proposals:
        push(item, grounding=proposal_grounding)
    if quote_text:
        # A topic viewers follow before anything built from a tag's words.
        push(topic_hashtag(quote_text, [tag for tag in tag_list if tag not in _PREFERRED_SHORT_TAGS], context))
    for tag in tag_list:
        words = [word for word in re.findall(r"[A-Za-z0-9]+", str(tag)) if word.casefold() not in _SHORT_HASHTAG_GENERIC]
        while words and words[0].casefold() in _HASHTAG_LEADING_INTENT:
            words = words[1:]
        if len(words) >= 3 and words[-2].casefold() in {"at", "in", "for", "with"}:
            words = words[:-2]  # "... at home", "... in tamil"
        # A phrase of more than three words is skipped, not truncated
        # ("#LettingGoOfTheWrongPerson" is coined; cutting "2 ingredient ice
        # cream" would give #2IngredientIce). push() applies the limit.
        content_words = [word for word in words if word.casefold() not in _HASHTAG_CONNECTIVES]
        if not content_words:
            continue
        words = [(casing or {}).get(word.casefold(), word) for word in words]
        # A tag is a search phrase; as a hashtag it must still name something
        # the script says ("holiday physics" on a script with neither word does not).
        push("#" + "".join(word if word[:1].isupper() or word[:1].isdigit() else word[:1].upper() + word[1:] for word in words),
             grounding=context_words or None)
    if quote_text:
        # True of nearly every reflective quote, so only when nothing else named its topic.
        push("#lifequotes")
    elif compound_refused:
        # A coined compound was refused: one real topic word stands in for
        # it, the word most of the tags share that the script also says.
        for word in _topic_words(tag_list, context_words):
            push(f"#{word}", grounding=context_words or None)
    return [*result, "#shorts"]


# Words that are in many tags and name no topic.
_NOT_A_TOPIC_WORD = {
    "facts", "fact", "tips", "tip", "quotes", "quote", "videos", "review", "reviews", "explained", "guide",
    "tutorial", "things", "ways", "best", "real", "new", "old", "long", "many", "much", "does", "what", "when",
    "where", "which", "who", "why", "how", "after", "before", "without", "about", "life", "people", "really",
    "status", "story", "stories", "reasons", "reason", "every", "never", "always", "still", "just", "like",
    "billion", "million", "thousand", "hundred", "second", "seconds", "minute", "minutes", "hour", "hours",
    "day", "days", "week", "weeks", "month", "months", "year", "years", "percent",
}


# Verbs, particles and pronouns that end or fill a tag and name no topic.
_NOT_A_HASHTAG_WORD = frozenset({
    "down", "out", "off", "over", "away", "back", "into", "onto", "through", "around", "again", "itself", "yourself",
    "myself", "himself", "herself", "themselves", "ourselves", "way", "take", "takes", "took", "shut", "shuts", "make",
    "makes", "made", "get", "gets", "got", "goes", "went", "gone", "put", "puts", "pull", "pulls", "start", "starts",
    "stop", "stops", "keep", "keeps", "kept", "keeping", "look", "looks", "come", "comes", "came", "run", "runs", "ran",
    "let", "lets", "turn", "turns", "give", "gives", "gave", "see", "sees", "saw", "say", "says", "said", "happen",
    "happens", "become", "becomes", "became", "leave", "leaves", "left", "seem", "seems", "want", "wants", "need",
    "needs", "know", "knows", "knew", "think", "thinks", "thought", "feel", "feels", "felt", "find", "finds", "found",
    "collect", "collects", "seeps", "seep", "fail", "fails", "them", "they", "their", "there", "here", "then", "than",
    "that", "these", "those", "some", "any", "all", "not", "could", "would",
})


def _topic_words(tags: Iterable[str], context_words: Iterable[str]) -> list[str]:
    """Single words that name the video's topic: in the most tags, and said by the script (or by two tags)."""

    counts: dict[str, int] = {}
    heads: set[str] = set()
    tags = [str(tag) for tag in tags]
    for tag in tags:
        words = list(dict.fromkeys(unicode_words(tag, min_length=3)))
        heads.update(words[-1:])
        for word in words:
            if (word.isascii() and word.isalpha() and word not in _NOT_MEANINGFUL and word not in _NOT_A_TOPIC_WORD
                    and word not in _HASHTAG_EDGE_WORDS and word not in _HASHTAG_LEADING_INTENT
                    and word not in _SHORT_HASHTAG_GENERIC and word not in _NOT_A_HASHTAG_WORD
                    and not word.endswith("ed")):
                counts[word] = counts.get(word, 0) + 1
    said = {_quality_root(_bare_word(word)) for word in context_words}
    ranked = sorted(counts, key=lambda word: -counts[word])
    # A word from the middle of one tag is as often its verb as its topic
    # ("#shut" from "pumps shut down", "#take" from "plants take root"): the
    # stand-in is the word a tag ends on, or one two tags share.
    return [word for word in ranked
            if (word in heads and _quality_root(word) in said) or counts[word] >= 2]


def _hashtag_overlaps(left: str, right: str) -> bool:
    a, b = left.casefold().lstrip("#"), right.casefold().lstrip("#")
    return a == b or a.startswith(b) or b.startswith(a)


def title_emojis(value: Any) -> list[str]:
    """Return visible emoji bases for deterministic count/template checks."""

    return _TITLE_EMOJI_RE.findall(normalize_unicode(value))


# A skin tone and a ZWJ-joined part belong to the emoji before them: "❤️‍🩹" and "🙏🏽" are one emoji each.
_EMOJI_PART_RE = re.compile(r"[\U0001F3FB-\U0001F3FF]|\u200d[\U0001F300-\U0001FAFF\u2600-\u27BF]")


def _visible_emojis(value: Any) -> list[str]:
    return title_emojis(_EMOJI_PART_RE.sub("", normalize_unicode(value)))


RULES_VERSION = "v3-2026-12"
# The owner's fixed tags: on every Short, never scored, never dropped, exempt from every tag rule.
FIXED_SHORTS_TAGS = ("yt", "shorts")
# What a model review verdict becomes as an issue code.
_REVIEW_CODES = {
    "contradicted": "contradicts_source", "unsupported": "claim_not_in_source", "misleading": "misleading_framing",
}
_REVIEW_MESSAGES = {
    "contradicts_source": "The model review found this contradicts the script",
    "claim_not_in_source": "The model review found a claim here that the script does not make",
    "misleading_framing": "The model review found this framing could mislead a viewer about the video",
}
# Codes that say the copy's meaning is wrong, as opposed to its format. They
# fill sections.accuracy; every other title or description code is format.
ACCURACY_CODES = frozenset({
    *FIDELITY_CODES, *_REVIEW_CODES.values(), "factual_contradiction", "reversed_quote_meaning", "quote_fidelity",
    "invented_timescale", "dropped_number", "unsupported_context", "unsupported_causal_claim",
    "unsupported_permanence", "unsupported_action", "unsupported_instructional_framing", "invented_story_detail",
    "invented_format", "invented_message_content", "invented_relationship_dynamic", "voice_over_contradiction",
    "relationship_event", "invented_loss_event", "invented_outcome", "invented_evidence", "invented_relationship",
    "invented_causality",
})
# YouTube's own limits (docs/YOUTUBE_SHORTS_GUIDANCE.md section 13A).
_TITLE_MAX_CHARS = 100
_DESCRIPTION_MAX_CHARS = 5000
_TAGS_MAX_CHARS = 500
_TAG_MAX_CHARS = 100
_HASHTAGS_MAX = 60
_ANY_HASHTAG_RE = re.compile(r"(?<![\w&])#[^\s#]+")


def youtube_tag_length(tags: Iterable[str]) -> int:
    """The length YouTube counts against its 500-character tag limit.

    Each tag's characters, one for each separator between tags, and two more
    for a tag that contains a space (YouTube stores it quoted). The count is
    keyword_research's, the one the tag selector budgets with; it is imported
    on use because that module imports this one.
    """

    from win_engine.analysis.keyword_research import youtube_tag_length as counted

    return counted(tags)


def _review_key(text: Any) -> str:
    return " ".join(normalize_unicode(text).casefold().split())


def _review_items(review: dict[str, Any] | None) -> dict[str, dict[str, dict[str, Any]]]:
    """The review's items by kind and text.

    When the same text was judged twice, a rejection wins over anything, and
    an answer that cannot be used (see ``_review_reads``) wins over an
    approval: the model contradicted itself, so the text was not read.
    """

    found: dict[str, dict[str, dict[str, Any]]] = {"title": {}, "description": {}, "thumbnail": {}}
    for item in _listed(review.get("items")) if isinstance(review, dict) else []:
        kind = item.get("kind") if isinstance(item, dict) else None
        if not isinstance(kind, str) or kind not in found or not isinstance(item.get("text"), str):
            continue
        key = _review_key(item["text"])
        if not key:
            continue
        known = found[kind].get(key)
        if known is None or _review_rank(item) > _review_rank(known):
            found[kind][key] = item
    return found


def _review_supported(item: dict[str, Any] | None) -> bool:
    return bool(item) and str(item.get("verdict") or "").strip().lower() == "supported"


def _review_rank(item: dict[str, Any]) -> int:
    return 2 if _review_rejection(item) else 0 if _review_supported(item) else 1


def _review_reads(item: dict[str, Any] | None) -> bool:
    """Whether a review item is an answer: "supported", or a rejection that says why.

    A rejection with no reason, an unknown verdict ("maybe", "rejected",
    none at all) is no answer, and the text counts as not read. It used to
    count as read, which let unchecked copy reach GREEN.
    """

    return _review_supported(item) or bool(_review_rejection(item))


def _review_rejection(item: dict[str, Any] | None) -> tuple[str, str] | None:
    """(code, sentence) when the review rejected the text and said why; a rejection without a reason is none."""

    if not item:
        return None
    code = _REVIEW_CODES.get(str(item.get("verdict") or "").strip().lower())
    reason = " ".join(normalize_unicode(item.get("reason")).split())[:300]
    if not code or not reason:
        return None
    return code, f"{_REVIEW_MESSAGES[code]}: {reason}"


def _review_extras(review: dict[str, Any] | None, key: str) -> list[tuple[str, str]]:
    """(text, reason) for each tag or hashtag the review called irrelevant and said why."""

    found: list[tuple[str, str]] = []
    for entry in _listed(review.get(key)) if isinstance(review, dict) else []:
        if not isinstance(entry, dict) or not isinstance(entry.get("text"), str):
            continue
        text = normalize_unicode(entry["text"])
        reason = " ".join(normalize_unicode(entry.get("reason")).split())[:300] if isinstance(entry.get("reason"), str) else ""
        if text and reason:
            found.append((text, reason))
    return found


def label_breaks_restrictions(label: str, source: str, brief: dict[str, Any]) -> str:
    """Why a tag or hashtag says what the creator's claim restrictions ban; "" when it does not."""

    brief = brief if isinstance(brief, dict) else {}

    if not label or not (normalize_unicode(brief.get("claim_restrictions")) or normalize_unicode(brief.get("content_constraints"))):
        return ""
    try:
        findings = fidelity_findings(label, script=source, brief=brief, kind="title")
    except Exception:  # a label check never costs the package
        return ""
    for finding in findings:
        # A label is a topic, not a statement: only words the restrictions
        # ban outright count. "subway flooding" states nothing as fact, so
        # the rules that ask copy to hedge or to say "imaginary" do not read it.
        message = " ".join(str(finding.get("message") or "").split())
        if finding.get("code") == "restricted_claim" and "(the restrictions forbid" in message \
                and "forbid a duration" not in message:
            return message[:200]
    return ""


def _label_count(review: dict[str, Any], name: str) -> int:
    labels = review.get("label_review")
    value = labels.get(name) if isinstance(labels, dict) else None
    return value if isinstance(value, int) and not isinstance(value, bool) and value > 0 else 0


def _review_read_tag(review: dict[str, Any] | None, tag: str) -> bool:
    """Whether a finished review read this tag: it was sent the tags and answered for them.

    ``label_review`` counts the tags sent and the tags answered for. Every
    tag sent must have an answer; when the review names the ones it left
    unanswered (``tags_unjudged``), only those count as not read. ``review``
    is None unless the review's status is "reviewed".
    """

    if not isinstance(review, dict):
        return False
    sent, judged = _label_count(review, "tags_sent"), _label_count(review, "tags_judged")
    if not sent or not judged:
        return False
    labels = review.get("label_review")
    unjudged = labels.get("tags_unjudged") if isinstance(labels, dict) else None
    if isinstance(unjudged, (list, tuple, set)):
        return tag not in {normalize_unicode(item).casefold().lstrip("#") for item in unjudged if isinstance(item, str)}
    return judged >= sent


def _probation_unread_reason(review: dict[str, Any] | None, status: str) -> str:
    if not isinstance(review, dict):
        return "no_review"
    if status != "reviewed":
        return str(review.get("reason") or "").strip() or "review_unavailable"
    return "tags_not_sent" if not _label_count(review, "tags_sent") else "tags_not_judged"


def _text_list(value: Any) -> list[str]:
    """A list of texts, whatever was passed: one string is one text, and a number or a flag is none."""

    if isinstance(value, str):
        return [value]
    if isinstance(value, (list, tuple, set, frozenset)):
        return [item for item in value if isinstance(item, str)]
    return []


def _unquoted_sentence(count: int) -> str:
    """What happened when the review agreed with copy and quoted no words of the script for it."""

    one = count == 1
    lines = "1 line" if one else f"{count} lines" if count else "some lines"
    return (
        f"The model review agreed with {lines} but quoted no words of your script that say so, so "
        f"{'it counts' if one else 'they count'} as not verified: read {'it' if one else 'them'} against your "
        "script yourself."
    )


# How a note on a dropped tag or hashtag begins, so the creator reads that the
# label is gone from the package and then why.
_REMOVED_PREFIX = "Removed from the package. "


def _mark_removed_labels(warnings: list[dict[str, Any]], fixed_tags: set[str]) -> None:
    """Say "removed" on every note whose tag or hashtag apply_quality_gate drops.

    "Tag is not grounded in the supplied topic: x" read like advice about a
    tag still in the list; the tag was already gone. Each such note gains the
    same opening and ``removed: True``, whoever found the fault (a rule or
    the model review). The notes are changed in place: other lists hold the
    same objects. The fixed tags and #shorts are never dropped, so a note on
    them is left as it is.
    """

    for item in warnings:
        if not isinstance(item, dict) or item.get("removed"):
            continue
        tag_dropped = (item.get("field") == "tags" and item.get("code") in _DROPPED_TAG_CODES and item.get("tag")
                       and str(item.get("tag")) not in fixed_tags)
        hashtag_dropped = (item.get("field") == "hashtags" and item.get("hashtag")
                           and str(item.get("hashtag")).casefold() != "#shorts")
        if tag_dropped or hashtag_dropped:
            item["removed"] = True
            message = str(item.get("message") or "")
            if not message.startswith(_REMOVED_PREFIX):
                item["message"] = _REMOVED_PREFIX + message


def _summary_sentence(verdict: str, issues: list[dict[str, Any]], limiting: list[dict[str, Any]],
                      accuracy: dict[str, Any]) -> str:
    """One sentence a creator can read. It says what was checked, and never anything about reach."""

    reach = "This says nothing about reach."
    if verdict == "RED":
        # The first problem in its own words, without the detail in brackets.
        first = re.sub(r"\s*\([^()]*\)\s*$", "", str((issues[0] if issues else {}).get("message") or "A problem was found"))
        more = f" {len(issues) - 1} more problem(s) are listed with it." if len(issues) > 1 else ""
        return f"Not ready to upload: {first.rstrip('.')}.{more} {reach}"
    if accuracy.get("status") != "verified" and any(item.get("code") == "claims_not_verified" for item in limiting):
        others = [item for item in limiting if item.get("code") != "claims_not_verified"]
        extra = f" {len(others)} other point(s) need a look." if others else ""
        if accuracy.get("not_verified_reason") == "supported_without_evidence":
            # The review ran and agreed; it did not show its evidence.
            count = len([item for item in accuracy.get("accepted_without_evidence") or [] if isinstance(item, dict)])
            return f"No rule is broken. {_unquoted_sentence(count)}{extra} {reach}"
        return ("No rule is broken, but the wording could not be checked against your script, "
                f"so read the titles and description against it yourself.{extra} {reach}")
    if verdict == "YELLOW":
        first = str((limiting[0] if limiting else {}).get("message") or "one point needs a look").rstrip(".")
        return f"Usable, with something to look at first: {first}. {reach}"
    if accuracy.get("status") == "verified":
        return f"Accurate to your script and within YouTube's rules. {reach}"
    return (f"No broken rule and no mismatch with your script was found by the built-in checks; "
            f"the model review has not read this copy. {reach}")


def evaluate_package_quality(
    package: dict[str, Any],
    *,
    script: str,
    creator_brief: dict[str, Any] | None = None,
    language: str = "english",
    recent_titles: Iterable[str] | None = None,
    published_titles: Iterable[str] | None = None,
    tag_context: Any = None,
    tag_evidence: dict[str, Any] | None = None,
    competitor_titles: Iterable[str] | None = None,
    enforce_final_tag_rules: bool = True,
    fidelity_review: dict[str, Any] | None = None,
    thumbnail_texts: list[str] | None = None,
    final: bool = False,
    previously_rejected: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Return a structured, deterministic quality decision for one package.

    The verdict means one thing: the copy is accurate to the creator's
    script, breaks no YouTube rule and is formatted correctly. It never
    implies reach. ``fidelity_review`` is the model review of the final copy
    (llm.fidelity_judge); its verdicts are applied whatever its status.
    ``thumbnail_texts`` are the final thumbnail lines. ``final`` marks the
    last gate of a request: only there does copy the review did not read keep
    the verdict from GREEN (``claims_not_verified``). Only a quote Short's
    exact quote, as the whole title, description or thumbnail line, needs no
    review; a sentence copied from the script is read like any other copy.

    ``previously_rejected`` are rows (kind, text, code, reason) an earlier
    gate of the same request refused and the pipeline has since replaced, a
    thumbnail line for instance. They are listed in
    ``sections.accuracy.rejected`` marked ``replaced`` so the creator still
    sees them, and decide nothing. The result's ``stage`` is "final" or
    "intermediate": an intermediate result is a format-and-rules reading, not
    the package's verdict.

    Wrong container types never raise: they are read as empty.
    """

    package = package if isinstance(package, dict) else {}
    brief = creator_brief if isinstance(creator_brief, dict) else {}
    tag_evidence = tag_evidence if isinstance(tag_evidence, dict) else None
    fidelity_review = fidelity_review if isinstance(fidelity_review, dict) else None
    if thumbnail_texts is not None:
        thumbnail_texts = _text_list(thumbnail_texts)
    source = normalize_unicode(script or brief.get("content"))
    exact_quote = source_quote(source, brief)
    is_short = is_short_content(source, brief)
    silent_quote_only = is_silent_quote_only_short(source, brief)
    non_instructional = source_requires_noninstructional_framing(source, brief)
    # An emoji is optional; when one is used it matches the feeling the quote
    # names, not the footage ("🚦" for a road), so only a named feeling
    # recommends one.
    emoji_recommended = is_short and bool(feeling_words(exact_quote or source))
    quote_feelings = _feeling_keys(exact_quote or source)
    requested_language = normalize_unicode(language).casefold() or "english"
    # The phrase rules read English; other languages are left to the model review.
    rules_read_source = requested_language not in {"tamil", "tanglish", "hindi"}
    # Word overlap compares like with like. A Tamil-script script shares no
    # word with honest English copy, whatever language was asked for: that is
    # "not measured", never a failure.
    source_letters = [char for char in claim_source_text(source, brief) if char.isalpha()]
    source_is_latin = not source_letters or sum(1 for char in source_letters if char.isascii()) / len(source_letters) >= 0.5
    overlap_supported = rules_read_source and source_is_latin
    # Whether the phrase rules actually read this source (they return nothing for a non-English one).
    rules_did_read = rules_read_source and rules_can_read(source, brief)
    quote_short = bool(exact_quote and is_short)
    review_items = _review_items(fidelity_review)
    # A review that did not run to the end ("unavailable", "skipped", no
    # status) still has its rejections applied, but its approvals read nothing.
    review_status = str(fidelity_review.get("status") or "").strip().lower() if fidelity_review else ""
    review_ran = review_status == "reviewed"
    accuracy_rejected: list[dict[str, str]] = []
    unquoted: list[dict[str, str]] = []
    unread: list[dict[str, str]] = []

    def note_reading(kind: str, text: str, item: dict[str, Any] | None, *, verbatim_of: str | None = None) -> None:
        """Record how accepted copy was read: by the review with quoted evidence, or as the creator's exact quote.

        Only a quote Short's exact quote, whole, needs no reader. A sentence
        lifted from the script is not its meaning: "Sharks never get cancer
        and their cartilage can cure yours." opens a script that goes on "It
        is false.", and as a description it shipped GREEN with no reader.
        Every other line, the script's own sentences included, needs the
        review's answer like any other copy.
        """

        if quote_short and _is_whole_quote(text if verbatim_of is None else verbatim_of, exact_quote):
            return
        if not review_ran or not _review_reads(item):
            # No answer for this text, or one that cannot be used.
            unread.append({"kind": kind, "text": text,
                           "note": "answer unusable" if item and review_ran else "not reviewed"})
        elif _review_supported(item) and item.get("span_verified") is not True:
            # "Supported" on the model's word alone: it quoted nothing the script says.
            unquoted.append({"kind": kind, "text": text, "note": "accepted, evidence not quoted"})

    title_values = [package.get("title"), *_listed(package.get("variants"))]
    titles = _unique([normalize_unicode(item) for item in title_values if normalize_unicode(item)])
    recent = [normalize_unicode(item) for item in (recent_titles or []) if normalize_unicode(item)]
    published = [normalize_unicode(item) for item in (published_titles or []) if normalize_unicode(item)]
    competitors = [normalize_unicode(item) for item in (competitor_titles or []) if normalize_unicode(item)]

    issues: list[dict[str, Any]] = []
    warnings: list[dict[str, Any]] = []
    accepted: list[dict[str, Any]] = []
    rejected: list[dict[str, Any]] = []
    words_of_source = _source_word_sets(source, brief)
    video_seconds = _stated_seconds(brief)

    for index, title in enumerate(titles):
        reasons: list[dict[str, Any]] = []
        shorts_count = len(_SHORTS_TITLE_RE.findall(title))
        emojis = _visible_emojis(title)
        # YouTube detects a Short by its format: #shorts in the title is
        # optional, never required and never injected.
        if shorts_count > 1:
            reasons.append(_issue("duplicate_shorts_title_hashtag", "title", "The title contains #shorts more than once.", index=index))
        elif not is_short and shorts_count:
            reasons.append(_issue("unexpected_shorts_title_hashtag", "title", "A non-Short title must not be labelled #shorts.", index=index))
        if len(title) > _TITLE_MAX_CHARS:
            reasons.append(_issue("title_too_long", "title", "The upload-ready title exceeds YouTube's 100-character limit.", index=index))
        # The pipeline rewrites < and > to their lookalikes after its earlier
        # gates, so only the copy that ships (the final gate) is held to this.
        if final and ("<" in title or ">" in title):
            reasons.append(_issue("invalid_title_characters", "title", "YouTube does not allow < or > in a title.", index=index))
        if len(emojis) > 2:
            reasons.append(_issue("excessive_title_emojis", "title", "Use no more than two relevant emojis in a title.", index=index))
        if any(left == right for left, right in pairwise(emojis)):
            reasons.append(_issue("repeated_title_emoji", "title", "The title repeats the same emoji in sequence.", index=index))
        if exact_quote and is_short:
            reasons.extend(quote_title_issues(title, exact_quote, index=index))
        signature = "".join(emojis)
        recent_signatures = ["".join(_visible_emojis(old)) for old in recent[-3:]]
        if signature and len(recent_signatures) == 3 and all(item == signature for item in recent_signatures):
            reasons.append(_issue("repeated_emoji_template", "title", "The emoji pattern repeats across the three most recent generated titles.", index=index))
        # A leading emoji or #shorts does not hide the template.
        if any(pattern.search(title_body(title)) for pattern in _GENERIC_TITLE_PATTERNS):
            reasons.append(_issue("generic_template", "title", "Title uses a repeatedly generic template.", index=index))
        reasons.extend(_title_usefulness_issues(
            title, source, brief, non_instructional, competitors, index=index,
            source_overlap_supported=overlap_supported,
            feelings=quote_feelings, words_of_source=words_of_source,
        ))
        if quote_short and any(item["code"] == "title_not_source_specific" for item in reasons):
            # A paraphrase of a quote may share no word with it ("The hardest
            # person to forgive is yourself"). Word overlap cannot tell that
            # from an unrelated title, so it is not refused here: it is marked
            # for the model review, which reads meaning.
            reasons = [item for item in reasons if item["code"] != "title_not_source_specific"]
            warnings.append(_issue(
                "title_paraphrase_unanchored", "title",
                "This title shares no word with the quote; only the model review can say whether it carries its meaning.",
                severity="info", index=index, title=title,
            ))
        reasons.extend(title_fluency_issues(title, index=index, quote=exact_quote))
        reasons.extend(title_duration_issues(title, source, index=index, duration_seconds=video_seconds))
        unsupported = _unsupported_claims(title, source)
        reasons.extend(_issue(code, "title", "Title introduces a claim not supported by the creator source.", index=index) for code in unsupported)
        if non_instructional and has_unsupported_instructional_framing(title, source):
            reasons.append(_issue("unsupported_instructional_framing", "title", "A non-instructional source must not be framed as advice, a guide, or instruction.", index=index))
        duplicate_index = next(
            (other for other, item in enumerate(accepted) if title_similarity(title, item["title"]) >= 0.82),
            None,
        )
        if duplicate_index is not None:
            reasons.append(_issue("semantic_duplicate", "title", f"Title is too similar to accepted candidate {duplicate_index + 1}.", index=index))
        if any(title_similarity(title, old) >= 0.88 for old in [*recent, *published]):
            reasons.append(_issue("recent_title_repetition", "title", "Title repeats a recent generated or published title pattern.", index=index))
        if requested_language == "tamil" and not _TAMIL_RANGE.search(title):
            reasons.append(_issue("language_mismatch", "title", "Tamil output title does not contain Tamil script.", index=index))
        if requested_language == "tanglish" and not _has_latin_or_tamil(title):
            reasons.append(_issue("language_mismatch", "title", "Tanglish title has no usable Roman or Tamil text.", index=index))
        # A one-word quote ("Breathe.") is its own complete title.
        if len(unicode_words(title)) < 2 and not (exact_quote and _is_whole_quote(title, exact_quote)):
            reasons.append(_issue("title_too_vague", "title", "Title does not contain enough meaningful text.", index=index))
        # Meaning, which word overlap cannot see: the local phrase rules on
        # every gate call, then the model review's verdict when there is one.
        if rules_read_source:
            for finding in fidelity_findings(title_body(title), script=source, brief=brief, kind="title"):
                reasons.append(_issue(finding["code"], "title", finding["message"], index=index, checked_by="rules"))
        reviewed = _first_answer(review_items["title"], _review_key(title), _review_key(title_body(title)))
        rejection = _review_rejection(reviewed)
        if rejection:
            reasons.append(_issue(rejection[0], "title", rejection[1], index=index, checked_by="model"))
        accuracy_rejected.extend(
            {"kind": "title", "text": title, "code": reason["code"], "reason": reason["message"]}
            for reason in reasons if reason["code"] in ACCURACY_CODES
        )
        if reasons:
            rejected.append({"title": title, "issues": reasons})
        else:
            note_reading("title", title, reviewed, verbatim_of=title_body(title))
            accepted.append({
                "title": title,
                "mechanism": candidate_mechanism(title),
                "source": "generated_suggestion",
            })

    raw_description = normalize_unicode(package.get("description"))
    description = description_prose(package.get("description"))
    chapter_labels = description_chapter_labels(raw_description)
    # The review item may be written against the whole description or its
    # prose. Only the first has the chapter lines, so only it reads them.
    whole_keys = [_review_key(raw_description), _review_key(description_review_text(raw_description))]
    reviewed_description = _first_answer(review_items["description"], *whole_keys)
    chapters_reviewed = reviewed_description is not None or not chapter_labels
    if reviewed_description is None:
        reviewed_description = _first_answer(
            review_items["description"], _review_key(description),
            # The prose and the chapters, without the hashtag line.
            _review_key("\n".join(line for line in raw_description.splitlines()
                                  if not re.fullmatch(r"\s*(?:#[^\s#]+\s*)+", line))),
        )
    if len(raw_description) > _DESCRIPTION_MAX_CHARS:
        issues.append(_issue(
            "description_too_long", "description",
            f"The description has {len(raw_description)} characters; YouTube's limit is 5,000.",
        ))
    if final and ("<" in raw_description or ">" in raw_description):
        issues.append(_issue("invalid_description_characters", "description", "YouTube does not allow < or > in a description."))
    # YouTube counts every hashtag in the title and the description, repeats
    # included, and above 60 ignores them all. The title is the one that
    # ships (the lead accepted title, not a refused candidate), and the
    # package's own hashtags count too: they are pasted under the description
    # when it does not carry them yet.
    shipped_title = str((accepted[0] if accepted else {}).get("title") or (titles[0] if titles else ""))
    # (text_tokens.written_hashtags is the one count, shared with the public video check.)
    in_description = [item.casefold() for item in written_hashtags(raw_description)]
    still_to_paste = [item.casefold() for item in written_hashtags(
        " ".join(normalize_unicode(item) for item in _listed(package.get("hashtags"), split=True) if isinstance(item, str)))]
    for item in in_description:
        if item in still_to_paste:
            still_to_paste.remove(item)
    hashtag_total = len(in_description) + len(written_hashtags(shipped_title)) + len(still_to_paste)
    if hashtag_total > _HASHTAGS_MAX:
        issues.append(_issue(
            "too_many_hashtags", "hashtags",
            f"The title and description carry {hashtag_total} hashtags; above 60 YouTube ignores every one of them.",
        ))
    if not description:
        issues.append(_issue("missing_description", "description", "Description is empty."))
    else:
        if rules_read_source:
            found_codes: set[str] = set()
            # The chapter lines are copy too: each is read like a sentence of the description.
            for part in (description, *chapter_labels):
                for finding in fidelity_findings(part, script=source, brief=brief, kind="description"):
                    if finding["code"] not in found_codes:
                        found_codes.add(finding["code"])
                        issues.append(_issue(finding["code"], "description", finding["message"], checked_by="rules"))
        rejection = _review_rejection(reviewed_description)
        if rejection:
            issues.append(_issue(rejection[0], "description", rejection[1], checked_by="model"))
        if re.search(r"(?i)\ba\s+(?:one|a|an|the)\s+(?:person|man|woman|boy|girl)\b", description):
            issues.append(_issue("broken_description_grammar", "description", "Description contains a duplicated article or production-note fragment."))
        # "it's" and "it’s" are one quote to a reader (see _fold_marks).
        exact_quote_text = re.sub(r"\s+", " ", _fold_marks(exact_quote)).strip()
        normalized_description = re.sub(r"\s+", " ", _fold_marks(description)).strip()
        if exact_quote and exact_quote_text not in normalized_description:
            issues.append(_issue("quote_fidelity", "description", "Description does not preserve the exact on-screen quote."))
        for code in _unsupported_claims(description, source):
            issues.append(_issue(code, "description", "Description introduces a claim not supported by the creator source."))
        if non_instructional and has_unsupported_instructional_framing(description, source):
            issues.append(_issue("unsupported_instructional_framing", "description", "A non-instructional source must not claim tips, advice, explanations, or instructional content absent from the source."))
        if _looks_like_tag_list(description):
            issues.append(_issue("tag_list_contamination", "description", "Description reads like a repeated SEO tag list."))
        if is_short and production_note_sentences(description, f"{exact_quote} {normalize_unicode(brief.get('topic'))}"):
            issues.append(_issue(
                "production_notes", "description",
                "A Short's description speaks to its viewers; remove production notes such as "
                "\"This video features ...\", \"on-screen text\", \"accompanied by\" or \"slow motion\".",
            ))
        issues.extend(_description_usefulness_issues(
            description, source, brief, non_instructional,
            source_overlap_supported=overlap_supported,
            feelings=quote_feelings,
            # A short quote ("Keep going.") is a short description, not a vague one.
            carries_quote=bool(exact_quote and is_short and _carries_quote(description, exact_quote)),
            words_of_source=words_of_source,
        ))
        # The quote's own words ("listen to your heart") claim no narration.
        own_copy = normalized_description.replace(exact_quote_text, " ") if exact_quote_text else normalized_description
        if exact_quote and re.search(r"\b(?:permanent(?:ly)?|forever|irreversible|never coming back)\b", own_copy, re.I) and not re.search(
            r"\b(?:permanent(?:ly)?|forever|irreversible|never coming back)\b", source, re.I
        ):
            issues.append(_issue("unsupported_permanence", "description", "Description adds a permanent outcome that the creator's quote does not establish."))
        if normalize_unicode(brief.get("voice_over")).casefold() == "none" and re.search(
            r"\b(?:listen to|hear (?:me|the)|voice[- ]?over|narrat(?:e|ed|ion))\b", own_copy, re.IGNORECASE
        ):
            issues.append(_issue("voice_over_contradiction", "description", "Description claims narration although the brief says no voice-over."))
        if requested_language == "tamil" and not _TAMIL_RANGE.search(description):
            issues.append(_issue("language_mismatch", "description", "Tamil output description does not contain Tamil script."))
        if requested_language == "tanglish" and not _has_latin_or_tamil(description):
            issues.append(_issue("language_mismatch", "description", "Tanglish description has no usable Roman or Tamil text."))

    # Tags play a minimal role in discovery (support.google.com/youtube/answer/146402)
    # and are advisory here: a bad tag is reported with its text and dropped
    # by apply_quality_gate, never a reason to repair or replace the package.
    listed_tags = [normalize_unicode(tag).casefold().lstrip("#") for tag in _listed(package.get("tags"))]
    listed_tags = [tag for tag in listed_tags if tag]
    tags = _unique(listed_tags)
    # The owner's fixed tags are on every Short and answer to no tag rule.
    fixed_tags = [tag for tag in FIXED_SHORTS_TAGS if is_short and tag in listed_tags]
    fixed_tags_checked = bool(is_short and enforce_final_tag_rules)
    if fixed_tags_checked and len(fixed_tags) < len(FIXED_SHORTS_TAGS):
        missing = [tag for tag in FIXED_SHORTS_TAGS if tag not in fixed_tags]
        issues.append(_issue(
            "missing_fixed_shorts_tags", "tags",
            f"Every Short carries the fixed tags yt and shorts; missing: {', '.join(missing)}.",
        ))
    # YouTube's own tag limits; a tag that breaks one is silently dropped by
    # YouTube, so it is dropped here and said.
    seen_tags: set[str] = set()
    for tag in listed_tags:
        if tag in seen_tags and not any(item.get("code") == "duplicate_tag" and item.get("tag") == tag for item in warnings):
            warnings.append(_tag_note("duplicate_tag", f"Tag appears more than once; YouTube keeps one: {tag}", tag=tag))
        seen_tags.add(tag)
    for tag in dict.fromkeys(listed_tags):
        if len(tag) < 2:
            warnings.append(_tag_note("tag_too_short", f"YouTube drops a one-character tag: {tag}", tag=tag))
    if fixed_tags and listed_tags[-len(fixed_tags):] != fixed_tags:
        # apply_quality_gate puts them back at the end, in this order.
        warnings.append(_issue(
            "fixed_tags_not_last", "tags", "The fixed tags yt and shorts close the tag list; they are moved to the end.",
            severity="info",
        ))
    running: list[str] = list(fixed_tags)
    for tag in tags:
        if tag in fixed_tags:
            continue
        if len(tag) > _TAG_MAX_CHARS:
            warnings.append(_tag_note("tag_too_long", f"YouTube drops a tag over 100 characters: {tag[:40]}...", tag=tag))
        elif youtube_tag_length([*running, tag]) > _TAGS_MAX_CHARS:
            warnings.append(_tag_note(
                "tags_over_500_characters", f"Tags together exceed YouTube's 500 characters, so this one is left out: {tag}", tag=tag,
            ))
        else:
            running.append(tag)
    for tag in tags:
        if tag in fixed_tags:
            continue
        if len(unicode_words(tag)) > 8 or "," in tag:
            warnings.append(_tag_note("tag_list_contamination", f"Tag is not one focused phrase: {tag}", tag=tag))
        if non_instructional and has_unsupported_instructional_framing(tag, source):
            warnings.append(_tag_note("unsupported_instructional_framing", f"Tag implies instruction not present in this source: {tag}", tag=tag))
        preferred_short_tag = is_short and tag in _PREFERRED_SHORT_TAGS
        if tag in _PLATFORM_TAGS and not preferred_short_tag:
            warnings.append(_tag_note("platform_tag_filler", f"Platform-format filler is not a useful video tag: {tag}", tag=tag))
    context_text = " ".join(normalize_unicode(item) for item in tag_context) if isinstance(tag_context, (list, tuple, set)) else normalize_unicode(tag_context)
    source_tokens = set(unicode_words(" ".join([
        source,
        *(normalize_unicode(brief.get(field)) for field in (
            "content", "exact_quote", "on_screen_text", "visual_requirements",
            "viewer_promise", "unique_angle", "topic", "creator_intent", "content_constraints",
        )),
    ]))) | set(unicode_words(context_text))
    source_tokens |= set(unicode_words(" ".join(
        str(item) for item in _listed(brief.get("seo_research_targets")) if str(item).strip()
    )))
    selected_tag_evidence = {
        normalize_unicode(item.get("keyword")).casefold(): item
        for item in _listed((tag_evidence or {}).get("selected_keywords"))
        if isinstance(item, dict) and normalize_unicode(item.get("keyword"))
    }

    # A Latin search tag ("chettinad chicken biryani") is grounded in a Tamil
    # script (செட்டிநாடு சிக்கன் பிரியாணி) when it sounds the same. Literal
    # comparison made every English tag "unrelated" for Tamil sources, while the
    # prompt told the model to write English tags: Tamil videos could never pass.
    source_phonetic_keys = phonetic_keys([
        source, context_text,
        *(normalize_unicode(brief.get(field)) for field in ("content", "exact_quote", "on_screen_text", "topic")),
    ])

    source_token_roots = {_quality_root(word) for word in source_tokens if len(word) > 2}

    def _tag_has_grounding(tag: str) -> bool:
        tag_words = set(unicode_words(tag))
        if tag_words & source_tokens:
            return True
        # Another form of a source word grounds a tag as it grounds a title:
        # "childhood friends" for "his friend", "lost friendship", "hiding
        # your feelings" for "hide how you feel".
        if any(_shares_root(word, source_token_roots) for word in tag_words
               if len(word) > 3 and word not in _NOT_MEANINGFUL):
            return True
        if any(phonetic_match(word, source_phonetic_keys) for word in tag_words):
            return True
        row = selected_tag_evidence.get(normalize_unicode(tag).casefold())
        return bool(row and int(row.get("source_support_score") or 0) >= 70)

    # Tags on probation (keyword_research.select_final_tags): fitting topic
    # phrases that share too few words with the script. Word overlap is not
    # their judge, so the overlap rules below leave them alone at every gate;
    # the final gate ships one only when the model review read it.
    probation_tags = [
        tag for tag in tags
        if tag not in FIXED_SHORTS_TAGS and tag not in _GENERIC_FORMAT_TAGS
        and (selected_tag_evidence.get(tag) or {}).get("probation") is True
    ]
    for tag in tags:
        if tag not in _GENERIC_FORMAT_TAGS and tag not in probation_tags and not _tag_has_grounding(tag):
            warnings.append(_tag_note("unrelated_tag", f"Tag is not grounded in the supplied topic: {tag}", tag=tag))
    if enforce_final_tag_rules:
        warnings.extend(_tag_provenance_issues(
            [tag for tag in tags if tag not in fixed_tags], tag_evidence, on_probation=set(probation_tags)))
    # Tags the model review called irrelevant, with its reason. The fixed
    # tags are the owner's and are never dropped this way, whatever it says.
    for text, reason in _review_extras(fidelity_review, "irrelevant_tags"):
        key = text.casefold().lstrip("#")
        if key in tags and key not in FIXED_SHORTS_TAGS and not any(
                item.get("code") == "irrelevant_tag" and item.get("tag") == key for item in warnings):
            warnings.append({**_tag_note(
                "irrelevant_tag", f"The model review found this tag does not fit the video: {key} ({reason})", tag=key,
            ), "reason": reason, "checked_by": "model"})
    # The creator's own restrictions bind the labels like any other copy:
    # "cure diabetes naturally" shipped as a tag beside "Never say it cures
    # or treats diabetes." No tag rule read the restrictions.
    restricted_tags: set[str] = set()
    for tag in tags:
        if tag in FIXED_SHORTS_TAGS or tag in _GENERIC_FORMAT_TAGS:
            continue
        broken = label_breaks_restrictions(tag, source, brief)
        if broken:
            restricted_tags.add(tag)
            warnings.append({**_tag_note(
                "restricted_tag", f"This tag does what your claim restrictions forbid: {tag} ({broken})", tag=tag,
            ), "reason": broken, "checked_by": "rules"})
    # A probation tag ships only when this is the final gate and the model
    # review read the tags and did not call it irrelevant. No review, a
    # review that did not finish, or tags it was not sent or did not answer
    # for: the tag was never read by anyone, and it goes. Earlier gates decide
    # nothing about it, so it reaches the review.
    probation_kept: set[str] = set()
    if probation_tags:
        already_dropped = {item.get("tag") for item in warnings
                           if item.get("field") == "tags" and item.get("code") in _DROPPED_TAG_CODES}
        for tag in probation_tags:
            if tag in already_dropped:
                continue
            if not final or _review_read_tag(fidelity_review if review_ran else None, tag):
                probation_kept.add(tag)
                continue
            warnings.append({**_tag_note(
                "probation_tag_not_reviewed",
                "This tag shares few words with the script and was kept only for the model review to judge; "
                f"the review did not read it, so it is not shipped: {tag}", tag=tag,
            ), "reason": _probation_unread_reason(fidelity_review, review_status)})
    # What is left once the noted tags are dropped (apply_quality_gate).
    dropped_tags = {item.get("tag") for item in warnings if item.get("field") == "tags" and item.get("code") in _DROPPED_TAG_CODES}
    contextual_tags = [
        tag for tag in tags
        if tag not in _GENERIC_FORMAT_TAGS and tag not in dropped_tags
        and (_tag_has_grounding(tag) or (final and tag in probation_kept))
    ]
    if tags and not contextual_tags:
        # Sparse, not unsafe: the package is usable, but not a GREEN one.
        warnings.append(_issue(
            "non_contextual_tags", "tags",
            "No useful subject tag survived; creator-preferred platform tags do not substitute for topic evidence.",
            severity="warning",
        ))
    generic_count = sum(
        1 for tag in tags
        if tag in _GENERIC_FORMAT_TAGS and not (is_short and tag in _PREFERRED_SHORT_TAGS)
    )
    if generic_count and generic_count >= max(2, len(contextual_tags) + 1):
        warnings.append(_issue(
            "generic_tag_filler", "tags",
            "Generic platform tags outnumber subject-specific tags; the filler is dropped rather than the package padded.",
            severity="warning",
        ))

    # Hashtags are rebuilt from the validated tags and the quote's feeling for
    # a Short (focused_short_hashtags); a faulty one is dropped, not repaired.
    hashtags = [normalize_unicode(item) for item in _listed(package.get("hashtags"), split=True) if normalize_unicode(item)]
    normalized_hashtags = [item.casefold().lstrip("#") for item in hashtags]
    if len(normalized_hashtags) != len(set(normalized_hashtags)):
        warnings.append(_issue("duplicate_hashtag", "hashtags", "Hashtags contain duplicates.", severity="warning"))
    if len(hashtags) > 3:
        warnings.append(_issue("excessive_hashtags", "hashtags", "Use no more than three focused hashtags.", severity="warning"))
    # A Short's hashtags are labels viewers follow (focused_short_hashtags).
    hashtag_word_limit = 3 if is_short else 4
    if is_short and "shorts" in normalized_hashtags and normalized_hashtags[-1] != "shorts":
        warnings.append(_issue(
            "shorts_hashtag_not_last", "hashtags",
            "YouTube shows the first three hashtags by the title, so the ones that name the video go first and #shorts last.",
            severity="info",
        ))
    # What a Short's hashtag may name: the copy, the script and the tags
    # chosen from them (guidance 13 B4), or a phrase viewers were seen typing.
    hashtag_source_words = unicode_words(" ".join([
        *titles, description, source, tag_context_text(tag_context), " ; ".join(tags),
        *(normalize_unicode(brief.get(field)) for field in ("content", "topic", "exact_quote", "on_screen_text",
                                                            "viewer_promise", "unique_angle", "factual_claims")),
    ]), min_length=1) if is_short else []
    demand = tag_evidence.get("search_demand") if tag_evidence else None
    suggestions = demand.get("suggestions") if isinstance(demand, dict) else None
    typed_labels = _searched_labels(
        phrase for rows in suggestions.values() for phrase in _listed(rows) if isinstance(phrase, str)
    ) if is_short and isinstance(suggestions, dict) else set()
    typed_words = _searched_words(
        phrase for rows in suggestions.values() for phrase in _listed(rows) if isinstance(phrase, str)
    ) if is_short and isinstance(suggestions, dict) else set()
    # Whether what viewers type is known at all: with no suggestions there is nothing to hold a coined hashtag against.
    typing_known = isinstance(suggestions, dict) and bool(suggestions)
    # Only what the creator wrote: a generated topic line is often In Title Case.
    name_texts = [source, *(normalize_unicode(brief.get(field)) for field in (
        "content", "exact_quote", "on_screen_text", "unique_angle", "factual_claims", "proof",
    ))] if is_short else []
    hypothetical_copy = is_short and (
        source_is_hypothetical(source, brief) or "what if" in " ".join(hashtag_source_words))
    # The hashtag lines of the description are hashtags too: read by the same rules.
    in_description_only = [item for item in description_hashtags(raw_description)
                           if item.casefold() not in {tag.casefold() for tag in hashtags}]
    for hashtag in [*hashtags, *dict.fromkeys(in_description_only)]:
        label = normalize_hashtag(hashtag).casefold()
        if is_short and label and label != "#shorts" and _FORMAT_HASHTAG_RE.fullmatch(label[1:]):
            # #ytshorts, #shortsfeed, #youtubeshorts say only "this is a Short", which #shorts already says.
            warnings.append(_issue(
                "format_hashtag", "hashtags",
                f"A format label names nothing in the video; #shorts is the only one kept: {hashtag}",
                severity="warning", hashtag=hashtag,
            ))
        elif is_short and label and label.lstrip("#") not in _SHORT_HASHTAG_GENERIC:
            joined = _hashtag_length(hashtag) > 1 or len(_split_on_source(label[1:], hashtag_source_words)) > 1
            genre = label in ESTABLISHED_GENRE_HASHTAGS and (label not in {"#whatif", "#whatifs"} or hypothetical_copy)
            # A search phrase is evidence for another Short's label (#subwayflooding
            # for "subway flooding"); a quote Short's joined hashtag must be one
            # viewers type as a hashtag, joined, as it always had to be.
            typed = label[1:] in (typed_words if exact_quote else typed_labels)
            known = (
                genre or label in ESTABLISHED_QUOTE_HASHTAGS
                or (exact_quote and label in {"#quotes", "#quote"})
                # A person or a place the script names is a label of its own: #CarlJung, #marinabeach, #newyork.
                or (joined and _names_proper_noun(hashtag, name_texts, hashtag_source_words))
                # The quote niche's own pattern, one source word and "quotes": #lonelyquotes beside #sadquotes.
                or (exact_quote and label.endswith("quotes") and len(label) > 8 and _hashtag_length(hashtag) == 1
                    and hashtag_names_source(label[:-6], hashtag_source_words))
            )
            if known:
                pass
            elif hashtag_fragment(hashtag, hashtag_source_words):
                warnings.append(_issue(
                    "hashtag_fragment", "hashtags",
                    f"A hashtag is a label, not a piece of a sentence: {hashtag}", severity="warning", hashtag=hashtag,
                ))
            elif typed:
                pass
            elif rules_read_source and hashtag.isascii() and joined and (exact_quote or typing_known):
                # A hashtag that joins words is one viewers already follow or
                # type, never one coined from a tag (#GradualDeparture,
                # #HolidayPhysics). On a quote Short always; on any other
                # Short when the search suggestions are there to check.
                warnings.append(_issue(
                    "hashtag_not_established", "hashtags",
                    f"A hashtag that joins words is kept only when viewers already follow or type it: {hashtag}",
                    severity="warning", hashtag=hashtag,
                ))
            elif rules_read_source and hashtag.isascii() and not hashtag_names_source(hashtag, hashtag_source_words):
                warnings.append(_issue(
                    "hashtag_not_in_source", "hashtags",
                    f"A hashtag must name something in the title, description or script: {hashtag}",
                    severity="warning", hashtag=hashtag,
                ))
        if non_instructional and has_unsupported_instructional_framing(hashtag, source):
            warnings.append(_issue(
                "unsupported_instructional_framing", "hashtags",
                f"Hashtag implies instruction not present in this source: {hashtag}", severity="warning", hashtag=hashtag,
            ))
        if _hashtag_length(hashtag) > hashtag_word_limit:
            warnings.append(_issue(
                "hashtag_too_long", "hashtags",
                f"A hashtag is a short label viewers follow, never a coined phrase of more than {hashtag_word_limit} words: {hashtag}",
                severity="warning", hashtag=hashtag,
            ))
    # Hashtags the model review called irrelevant, with its reason. #shorts is never dropped this way.
    listed_hashtags = {normalize_hashtag(item).casefold(): item for item in [*hashtags, *in_description_only]}
    restricted_joined = {tag.replace(" ", "") for tag in restricted_tags}
    # "#curediabetes" is read at the words the creator wrote: the script's and the restrictions' own.
    restriction_words = list(dict.fromkeys(unicode_words(" ".join(
        normalize_unicode(text) for text in (source, brief.get("claim_restrictions"), brief.get("content_constraints"))
    ))))
    # Single words the restrictions ban ("cures" bans "cure"), to find inside a joined hashtag.
    banned_words: dict[str, str] | None = None
    for label, written in listed_hashtags.items():
        if label == "#shorts":
            continue
        body = label.lstrip("#")
        broken = (
            "it is the restricted tag written as a hashtag" if body in restricted_joined
            else label_breaks_restrictions(" ".join(_hashtag_words(written)), source, brief)
            or label_breaks_restrictions(" ".join(_split_on_source(body, restriction_words)), source, brief)
        )
        if not broken:
            if banned_words is None:
                banned_words = {}
                stated = unicode_words(" ".join(normalize_unicode(brief.get(field))
                                                for field in ("claim_restrictions", "content_constraints")))
                for word in dict.fromkeys(form for word in stated for form in (word, word.removesuffix("s"))):
                    reason = label_breaks_restrictions(word, source, brief) if len(word) > 3 else ""
                    if reason:
                        banned_words[word] = reason
            broken = next((reason for word, reason in banned_words.items() if word in body), "")
        if broken:
            warnings.append(_issue(
                "restricted_hashtag", "hashtags",
                f"This hashtag does what your claim restrictions forbid: {written} ({broken})",
                severity="warning", hashtag=written, reason=broken, checked_by="rules",
            ))
    for text, reason in _review_extras(fidelity_review, "irrelevant_hashtags"):
        label = normalize_hashtag(text if text.startswith("#") else f"#{text}").casefold()
        if label in listed_hashtags and label != "#shorts" and not any(
                item.get("code") == "irrelevant_hashtag" and item.get("hashtag") == listed_hashtags[label] for item in warnings):
            warnings.append(_issue(
                "irrelevant_hashtag", "hashtags",
                f"The model review found this hashtag does not fit the video: {listed_hashtags[label]} ({reason})",
                severity="warning", hashtag=listed_hashtags[label], reason=reason, checked_by="model",
            ))

    if not accepted:
        issues.append(_issue("no_acceptable_title", "titles", "No title candidate passed the local quality gate."))
    elif len(accepted) < 3:
        warnings.append(_issue(
            "fewer_legitimate_alternatives",
            "titles",
            f"Only {len(accepted)} materially distinct title alternative(s) passed; the result was not padded.",
            severity="warning",
        ))

    semantic_quality = _final_semantic_quality(
        package=package,
        accepted=accepted,
        tags=tags,
        source=source,
        brief=brief,
        tag_evidence=tag_evidence,
        competitors=competitors,
        source_overlap_supported=overlap_supported,
    )
    issues.extend(semantic_quality["critical_issues"])
    warnings.extend(semantic_quality["warnings"])
    if exact_quote and is_short:
        for index, item in enumerate(accepted):
            if title_is_partial_quote(item["title"], exact_quote):
                warnings.append(_issue(
                    "partial_quote_title", "title",
                    "This title is one part of the quote. The whole quote fits in a title and says all of it.",
                    severity="info", index=index,
                ))

    # Thumbnail lines: the integrator replaces a refused one, so it is a
    # warning that keeps the verdict from GREEN, not a failure.
    limiting_notes: list[dict[str, Any]] = []
    thumbnail_lines = _unique([normalize_unicode(item) for item in (thumbnail_texts or []) if normalize_unicode(item)])
    for line in thumbnail_lines:
        reviewed_line = review_items["thumbnail"].get(_review_key(line))
        refusals = [
            (finding["code"], finding["message"])
            for finding in (fidelity_findings(line, script=source, brief=brief, kind="thumbnail") if rules_read_source else [])
        ]
        rejection = _review_rejection(reviewed_line)
        if rejection:
            refusals.append(rejection)
        if not refusals:
            note_reading("thumbnail", line, reviewed_line)
            continue
        accuracy_rejected.extend({"kind": "thumbnail", "text": line, "code": code, "reason": reason} for code, reason in refusals)
        limiting_notes.append(_issue(
            "thumbnail_text_rejected", "thumbnail",
            f"Thumbnail text \"{line}\" does not match the script: {refusals[0][1]}",
            severity="warning", thumbnail_text=line, reason_code=refusals[0][0],
        ))
    if thumbnail_texts is None:
        # No final lines were given: a line the review refused is still reported.
        for key, item in review_items["thumbnail"].items():
            rejection = _review_rejection(item)
            if rejection:
                accuracy_rejected.append({"kind": "thumbnail", "text": item["text"], "code": rejection[0], "reason": rejection[1]})
                limiting_notes.append(_issue(
                    "thumbnail_text_rejected", "thumbnail",
                    f"Thumbnail text \"{item['text']}\" does not match the script: {rejection[1]}",
                    severity="warning", thumbnail_text=item["text"], reason_code=rejection[0],
                ))
    accuracy_rejected.extend(
        {"kind": "description", "text": description, "code": item["code"], "reason": item["message"]}
        for item in issues if item.get("field") == "description" and item.get("code") in ACCURACY_CODES
    )
    # A fault of meaning found on the lead title after it was accepted (a
    # number the script contradicts) fails accuracy like any other.
    lead_title = str((accepted[0] if accepted else {}).get("title") or (titles[0] if titles else ""))
    accuracy_rejected.extend(
        {"kind": "title", "text": lead_title, "code": item["code"], "reason": item["message"]}
        for item in issues if item.get("field") == "title" and item.get("code") in ACCURACY_CODES
    )
    # How the description was read. Its chapter lines are part of it: a
    # review that saw only the prose did not read them.
    if description and not _review_rejection(reviewed_description):
        if chapters_reviewed or not chapter_labels or not _review_reads(reviewed_description):
            note_reading("description", description, reviewed_description)
        else:
            note_reading("description", description, reviewed_description)
            unread.append({"kind": "description", "text": "\n".join(chapter_labels), "note": "chapter lines not reviewed"})

    # Was the meaning read by the model? The review's status says whether it
    # ran; copy that changed after it ran has no verdict either. Only a
    # quote Short's exact quote needs no reader (note_reading).
    not_verified_reason = ""
    if fidelity_review is not None and review_status != "reviewed":
        if unread:
            not_verified_reason = str(fidelity_review.get("reason") or "").strip() or "review_unavailable"
    elif final and fidelity_review is None:
        if unread:
            not_verified_reason = "no_review"
    elif final and unread:
        not_verified_reason = ("review_answer_unusable" if any(item["note"] == "answer unusable" for item in unread)
                               else "copy_changed_after_review")
    if not not_verified_reason and unquoted and fidelity_review is not None:
        # The review approved it and quoted no words of the script that say so.
        not_verified_reason = "supported_without_evidence"
    if not_verified_reason:
        limiting_notes.append(_issue(
            "claims_not_verified", "package",
            # The review read these lines and agreed; what is missing is its
            # evidence. "Could not be checked" would say it never ran.
            _unquoted_sentence(len(unquoted)) if not_verified_reason == "supported_without_evidence" else
            "The wording could not be checked against the script by the model review "
            f"({not_verified_reason.replace('_', ' ')}), so read the titles and description against your script yourself.",
            severity="warning", reason=not_verified_reason,
            unverified=[{"kind": item["kind"], "text": item["text"]} for item in [*unread, *unquoted]][:12],
        ))
    warnings.extend(limiting_notes)
    _mark_removed_labels(warnings, set(fixed_tags))
    # The same notes inside final_seo_quality, where callers that recompute a
    # verdict (ai_shorts_seo.finalize_gate) look for what limits it.
    semantic_quality = {**semantic_quality, "warnings": [*semantic_quality["warnings"], *limiting_notes]}

    all_errors = [*issues, *(reason for item in rejected for reason in item["issues"])]
    passed = not issues and bool(accepted)
    # RED breaks a rule or misstates the script; YELLOW is usable but has a
    # point to look at, or could not be fully checked. Advisory notes (a
    # dropped tag, an optional emoji) decide nothing.
    limited = any(item.get("code") in _LIMITING_WARNINGS and item.get("severity") == "warning" for item in warnings)
    verdict = (
        "RED" if not passed or semantic_quality["verdict"] == "RED"
        else "YELLOW" if semantic_quality["verdict"] == "YELLOW" or limited
        else "GREEN"
    )
    # Everything that keeps a passing package from GREEN, for the summary and the sections.
    limiting_all = [
        item for item in warnings
        if item.get("severity") == "warning"
        and (item.get("code") in _LIMITING_WARNINGS or any(item is other for other in semantic_quality["warnings"]))
    ]
    # With no title left, the reason the first one was refused says more than "no title passed".
    problems = [
        *(rejected[0]["issues"][:1] if not accepted and rejected else []),
        *(item for item in issues if item.get("code") != "no_acceptable_title" or not rejected),
    ]
    # Who read the meaning: the rules only when they can read this source's
    # language, the model only when its review ran.
    checked_by = [*(["rules"] if rules_did_read else []), *(["model"] if review_status == "reviewed" else [])]
    meaning_failed = any(item["kind"] == "description" for item in accuracy_rejected) or any(
        item.get("code") in ACCURACY_CODES for item in issues)
    titles_failed = not accepted and any(item["kind"] == "title" for item in accuracy_rejected)
    # Verified: every text that ships was read, by the review with quoted
    # evidence or as the source's own sentences. With no model review that is
    # true only when nothing needed one.
    read_everything = not not_verified_reason and not unread and not unquoted
    verified = read_everything and (review_status == "reviewed" or (final and bool(accepted)))
    accuracy = {
        "status": "failed" if meaning_failed or titles_failed else "verified" if verified else "not_verified",
        "checked_by": checked_by,
        "rejected": [*accuracy_rejected, *_replaced_rows(previously_rejected, accuracy_rejected)],
        # Accepted on the model's word alone: it quoted no words of the script.
        "accepted_without_evidence": unquoted,
        "review_status": review_status or "not_run",
        "not_verified_reason": not_verified_reason,
    }
    sections = {
        "format": _format_section(issues, limiting_all, accepted, rejected),
        "accuracy": accuracy,
        "tags": _tag_section(
            [tag for tag in tags if tag not in dropped_tags], tag_evidence, [*issues, *warnings], fixed_tags,
        ),
    }
    return {
        "status": "pass" if passed else "fail",
        "passed": passed,
        "repairable": bool(all_errors),
        "issues": issues,
        "warnings": warnings,
        "rejected_candidates": rejected,
        "accepted_candidates": accepted,
        "candidate_count": len(accepted),
        "requested_language": requested_language,
        "exact_quote_checked": bool(exact_quote),
        "required_shorts_tags_checked": fixed_tags_checked,
        "short_title_contract_checked": True,
        "emoji_context_recommended": emoji_recommended,
        "silent_quote_only_checked": silent_quote_only,
        "final_seo_quality": {**semantic_quality, "verdict": verdict},
        "verdict": verdict,
        "sections": _failing_section_shown(sections, verdict, issues),
        "summary": _summary_sentence(verdict, problems, limiting_all, accuracy),
        "final": bool(final),
        # "intermediate" is a reading of format and rules on the way to the
        # package; only the "final" result is the package's verdict.
        "stage": "final" if final else "intermediate",
        "short_form": bool(is_short),
        "rules_version": RULES_VERSION,
    }


def _first_answer(items: dict[str, dict[str, Any]], *keys: str) -> dict[str, Any] | None:
    """The review item under the first of these keys that has one."""

    return next((items[key] for key in keys if key and key in items), None)


def _stated_seconds(brief: dict[str, Any]) -> float | None:
    """The video's length when the creator stated it: 38, "38", "38 seconds" or "1:30"."""

    from win_engine.analysis.source_cues import stated_duration

    return stated_duration(brief)


def _replaced_rows(previous: Any, current: list[dict[str, str]]) -> list[dict[str, Any]]:
    """Rows an earlier gate refused that are no longer in the package, marked ``replaced``."""

    seen = {(row.get("kind"), row.get("text"), row.get("code")) for row in current}
    rows: list[dict[str, Any]] = []
    for row in _listed(previous):
        if not isinstance(row, dict) or not isinstance(row.get("text"), str) or not row.get("text").strip():
            continue
        key = (row.get("kind"), row.get("text"), row.get("code"))
        if key in seen:
            continue
        seen.add(key)
        rows.append({
            "kind": str(row.get("kind") or ""), "text": row["text"], "code": str(row.get("code") or ""),
            "reason": str(row.get("reason") or ""), "replaced": True,
        })
    return rows


def _tag_section(shipped: Iterable[str], tag_evidence: dict[str, Any] | None, notes: Iterable[dict[str, Any]],
                 fixed: Iterable[str]) -> dict[str, Any]:
    """``sections.tags``, counted over the tags that ship.

    A tag the gate itself drops is not counted: "searched: 3" beside one
    shipped tag was a count of tags the creator never received.
    """

    fixed_tags = list(fixed)
    tag_rows = {
        normalize_unicode(item.get("keyword")).casefold(): item
        for item in _listed((tag_evidence or {}).get("selected_keywords") if isinstance(tag_evidence, dict) else None)
        if isinstance(item, dict) and normalize_unicode(item.get("keyword"))
    }
    subject_tags = [
        tag for tag in dict.fromkeys(normalize_unicode(item).casefold().lstrip("#") for item in shipped)
        if tag and tag not in fixed_tags and tag not in _GENERIC_FORMAT_TAGS
    ]
    demand = [str((tag_rows.get(tag) or {}).get("demand_state") or "") for tag in subject_tags]
    tag_notes = [item for item in notes if isinstance(item, dict) and item.get("field") == "tags" and item.get("severity") != "info"]
    # "Nobody types it" and "could not be asked" are different findings: only
    # the first is a note on the tags. A lookup that was unavailable (search
    # suggestions off or unreachable) says nothing about the tag.
    not_found = sum(1 for state in demand if state == "not_found")
    # A Short without its fixed tags is the one tag fault that fails the package.
    failed = any(item.get("code") == "missing_fixed_shorts_tags" for item in tag_notes)
    return {
        "status": "fail" if failed else "warn" if tag_notes or not_found else "pass",
        # Subject tags that ship (the fixed tags are counted under "fixed").
        "subject": len(subject_tags),
        "searched": sum(1 for state in demand if state == "searched"),
        # Asked, and YouTube suggested nothing close (also under its own name).
        "not_searched": not_found,
        "not_found": not_found,
        # The lookup could not be made, so nothing is known either way.
        "not_asked": sum(1 for state in demand if state == "not_asked"),
        # Whether viewers search the tag was never recorded for these.
        "unknown": sum(1 for state in demand if state not in {"searched", "not_found", "not_asked"}),
        # Shipped tags that were on probation: low word overlap with the
        # script, kept because the model review read them and let them stand.
        "probation_kept": sum(1 for tag in subject_tags if (tag_rows.get(tag) or {}).get("probation") is True),
        "fixed": fixed_tags,
        # A tag kept although YouTube suggested nothing for it (the floor of
        # three subject tags) is said here and decides nothing: YouTube calls
        # tags a minimal factor, so it never keeps a package from GREEN.
        "notes": list(dict.fromkeys([
            *(str(item.get("code")) for item in tag_notes),
            *(["kept_without_search_suggestion"] if not_found else []),
        ])),
    }


def recount_tag_section(gate: dict[str, Any], shipped_tags: Iterable[str],
                        tag_evidence: dict[str, Any] | None) -> dict[str, Any]:
    """The gate result with ``sections.tags`` counted again over the tags that ship now.

    For the pipeline, after a stage that follows the gate changed the tag
    list (the demand check, the 500-character budget, a tag rule of its
    own). The notes and the verdict are left as they are.
    """

    if not isinstance(gate, dict) or not isinstance(gate.get("sections"), dict):
        return gate
    result = dict(gate)
    sections = dict(result["sections"])
    previous = sections.get("tags") if isinstance(sections.get("tags"), dict) else {}
    shipped = [normalize_unicode(item).casefold().lstrip("#") for item in _listed(shipped_tags) if isinstance(item, str)]
    fixed = [tag for tag in FIXED_SHORTS_TAGS if tag in shipped and (result.get("short_form") or previous.get("fixed"))]
    notes = [*(result.get("issues") or []), *(result.get("warnings") or [])]
    sections["tags"] = _tag_section(shipped, tag_evidence if isinstance(tag_evidence, dict) else None, notes, fixed)
    result["sections"] = sections
    return result


def _failing_section_shown(sections: dict[str, Any], verdict: str, issues: list[dict[str, Any]]) -> dict[str, Any]:
    """The sections, with a RED verdict always shown as a failure in one of them.

    A reader who sees RED and three passing sections has been told nothing.
    Whatever made the verdict RED that no section claimed is a broken rule,
    so it is shown under format.
    """

    failing = (sections["format"].get("status") == "fail" or sections["accuracy"].get("status") == "failed"
               or sections["tags"].get("status") == "fail")
    if verdict != "RED" or failing:
        return sections
    codes = [str(item.get("code")) for item in issues if isinstance(item, dict)] or ["verdict_red"]
    notes = list(dict.fromkeys([*sections["format"].get("notes", []), *codes]))
    return {**sections, "format": {**sections["format"], "status": "fail", "notes": notes}}


def tag_context_text(tag_context: Any) -> str:
    if isinstance(tag_context, (list, tuple, set)):
        return " ".join(normalize_unicode(item) for item in tag_context)
    return normalize_unicode(tag_context)


def _format_section(issues: list[dict[str, Any]], limiting: list[dict[str, Any]],
                    accepted: list[dict[str, Any]], rejected: list[dict[str, Any]]) -> dict[str, Any]:
    """Rules and formatting: what decides the verdict and is neither about meaning nor about tags.

    "fail" for a broken rule, "warn" for a point that keeps the package from
    GREEN, else "pass". Titles refused only for their meaning fail the
    accuracy section, not this one.
    """

    def is_format(item: dict[str, Any]) -> bool:
        return (item.get("field") != "tags" and item.get("code") not in ACCURACY_CODES
                and item.get("code") not in {"claims_not_verified", "thumbnail_text_rejected", "no_acceptable_title"})

    errors = [item for item in issues if is_format(item)]
    title_reasons = [reason for item in rejected for reason in item["issues"]]
    no_title = not accepted and (not title_reasons or any(is_format(reason) for reason in title_reasons))
    notes = [item for item in limiting if is_format(item)]
    codes = [str(item.get("code")) for item in [*errors, *notes]]
    return {
        "status": "fail" if errors or no_title else "warn" if notes else "pass",
        "notes": list(dict.fromkeys([*(["no_acceptable_title"] if no_title else []), *codes])),
    }


# Gate-level warnings that keep a passing package from GREEN.
_LIMITING_WARNINGS = {"non_contextual_tags", "claims_not_verified", "thumbnail_text_rejected"}
LIMITING_WARNING_CODES = frozenset(_LIMITING_WARNINGS)


def refresh_verdict_text(gate: dict[str, Any]) -> dict[str, Any]:
    """The gate result with ``summary`` and ``sections`` brought in line with its verdict and notes.

    Stages after the gate add notes and may change the verdict (the 90-point
    target, an AI Short's tag rule). The sentence and the sections were
    written for the verdict the gate gave, so they are rewritten here from
    what the result holds now. A note in LIMITING_WARNING_CODES keeps the
    verdict from GREEN whatever wrote the verdict before this point.
    """

    if not isinstance(gate.get("sections"), dict):
        return gate
    result = dict(gate)
    quality = dict(result.get("final_seo_quality") or {})
    issues = [item for item in result.get("issues") or [] if isinstance(item, dict)]
    warnings = [item for item in result.get("warnings") or [] if isinstance(item, dict)]
    accepted = [item for item in result.get("accepted_candidates") or [] if isinstance(item, dict)]
    rejected = [item for item in result.get("rejected_candidates") or [] if isinstance(item, dict)]
    semantic = {(item.get("code"), item.get("message")) for item in quality.get("warnings") or [] if isinstance(item, dict)}
    limiting = [
        item for item in warnings
        if item.get("severity") == "warning"
        and (item.get("code") in _LIMITING_WARNINGS or (item.get("code"), item.get("message")) in semantic)
    ]
    verdict = str(result.get("verdict") or "")
    if verdict == "GREEN" and any(item.get("code") in _LIMITING_WARNINGS for item in limiting):
        verdict = "YELLOW"
    result["verdict"] = verdict
    if quality:
        result["final_seo_quality"] = {**quality, "verdict": verdict}
    sections = dict(result["sections"])
    sections["format"] = _format_section(issues, limiting, accepted, rejected)
    tags = dict(sections.get("tags") or {})
    tag_notes = [item for item in [*issues, *warnings] if item.get("field") == "tags" and item.get("severity") != "info"]
    tags["status"] = ("fail" if any(item.get("code") == "missing_fixed_shorts_tags" for item in tag_notes)
                      else "warn" if tag_notes or tags.get("not_found") else "pass")
    tags["notes"] = list(dict.fromkeys([
        *(str(item.get("code")) for item in tag_notes),
        *(["kept_without_search_suggestion"] if tags.get("not_found") else []),
    ]))
    sections["tags"] = tags
    if isinstance(sections.get("accuracy"), dict):
        sections = _failing_section_shown(sections, verdict, issues)
    result["sections"] = sections
    problems = [
        *((rejected[0].get("issues") or [])[:1] if not accepted and rejected else []),
        *(item for item in issues if item.get("code") != "no_acceptable_title" or not rejected),
    ]
    accuracy = sections.get("accuracy") if isinstance(sections.get("accuracy"), dict) else {}
    result["summary"] = _summary_sentence(verdict, problems, limiting, accuracy)
    return result


# Tag notes whose tag is dropped from the package rather than repaired.
_DROPPED_TAG_CODES = {
    "tag_list_contamination", "unsupported_instructional_framing", "platform_tag_filler", "unrelated_tag",
    "missing_tag_provenance", "invalid_tag_provenance", "weak_research_tag_support", "weak_combined_tag_support",
    "missing_tag_support", "tag_too_short", "tag_too_long", "tags_over_500_characters", "irrelevant_tag",
    "probation_tag_not_reviewed", "restricted_tag",
}


def apply_quality_gate(package: dict[str, Any], gate: dict[str, Any]) -> dict[str, Any]:
    """Apply accepted candidates and drop the tags and hashtags the gate noted.

    Nothing is manufactured in their place: a package with fewer tags is
    better than one repaired or replaced over a tag. On a Short the owner's
    fixed tags ``yt`` and ``shorts`` are never dropped and always close the
    list, in that order, and ``#shorts`` is never dropped. A hashtag the gate
    dropped also leaves the description's hashtag line.
    """

    package = package if isinstance(package, dict) else {}
    gate = gate if isinstance(gate, dict) else {}
    cleaned = dict(package)
    accepted = [item["title"] for item in _listed(gate.get("accepted_candidates"))
                if isinstance(item, dict) and item.get("title")]
    if accepted:
        cleaned["title"] = accepted[0]
        cleaned["variants"] = accepted
    notes = [item for item in _listed(gate.get("warnings")) if isinstance(item, dict)]
    tag_section = (gate.get("sections") or {}).get("tags") if isinstance(gate.get("sections"), dict) else None
    fixed = [tag for tag in FIXED_SHORTS_TAGS
             if gate.get("short_form") or tag in _listed((tag_section or {}).get("fixed") if isinstance(tag_section, dict) else None)]
    dropped_tags = {
        str(item.get("tag")) for item in notes if item.get("field") == "tags" and item.get("code") in _DROPPED_TAG_CODES and item.get("tag")
    } - set(fixed)
    listed = [tag for tag in _listed(package.get("tags")) if isinstance(tag, str)]
    tag_keys = [normalize_unicode(tag).casefold().lstrip("#") for tag in listed]
    present_fixed = [tag for tag in fixed if tag in tag_keys]
    out_of_place = bool(present_fixed) and tag_keys[-len(present_fixed):] != present_fixed
    if (dropped_tags or isinstance(package.get("tags"), str) or len(tag_keys) != len(set(tag_keys)) or out_of_place
            or len(listed) != len(_listed(package.get("tags")))):
        kept: list[Any] = []
        closing: dict[str, Any] = {}
        seen_keys: set[str] = set()
        for tag, key in zip(listed, tag_keys):
            # YouTube drops a repeated tag silently; one copy stays.
            if key in dropped_tags or key in seen_keys:
                continue
            seen_keys.add(key)
            if key in present_fixed:
                closing[key] = tag
            else:
                kept.append(tag)
        cleaned["tags"] = [*kept, *(closing[key] for key in present_fixed if key in closing)]
    dropped_hashtags = {
        str(item.get("hashtag")).casefold() for item in notes if item.get("field") == "hashtags" and item.get("hashtag")
    } - {"#shorts"}
    hashtags: list[str] = []
    seen: set[str] = set()
    for item in _listed(package.get("hashtags"), split=True):
        value = normalize_unicode(item) if isinstance(item, str) else ""
        key = value.casefold()
        if not value or key in seen or key in dropped_hashtags:
            continue
        seen.add(key)
        hashtags.append(value)
    given = package.get("hashtags")
    unchanged = hashtags == (list(given) if isinstance(given, (list, tuple)) else [] if given is None else None)
    if not unchanged or len(hashtags) > 3:
        if len(hashtags) > 3 and hashtags[-1].casefold() == "#shorts":
            # #shorts closes the list; the cut takes the least specific of the others.
            hashtags = [*hashtags[:2], hashtags[-1]]
        cleaned["hashtags"] = hashtags[:3]
    if dropped_hashtags and isinstance(package.get("description"), str):
        cleaned["description"] = _without_hashtags(package["description"], dropped_hashtags)
    cleaned["quality_gate"] = gate
    return cleaned


def _without_hashtags(description: str, dropped: set[str]) -> str:
    """The description with the dropped hashtags taken off its hashtag lines; nothing else is touched."""

    lines: list[str] = []
    changed = False
    for line in description.split("\n"):
        if re.fullmatch(r"\s*(?:#[^\s#]+\s*)+", line):
            kept = [tag for tag in re.findall(r"#[^\s#]+", line) if normalize_unicode(tag).casefold() not in dropped]
            if len(kept) != len(re.findall(r"#[^\s#]+", line)):
                changed = True
                if not kept:
                    continue
                line = " ".join(kept)
        lines.append(line)
    return re.sub(r"\n{3,}", "\n\n", "\n".join(lines)).strip() if changed else description


_WHAT_IF_FRAME_RE = re.compile(r"^\W*(?:what\s+if|imagine)\b", re.IGNORECASE)
_QUESTION_WORD_RE = re.compile(r"^\W*(?:what|why|how|when|where|who)\b", re.IGNORECASE)
_FINITE_VERBS = frozenset({
    "is", "are", "am", "was", "were", "does", "do", "did", "has", "have", "had", "can", "could", "will", "would",
    "should", "must", "might", "may", "isn't", "aren't", "wasn't", "doesn't", "don't", "didn't", "can't", "won't",
})


def _too_few_topic_words(title: str, meaningful: list[str]) -> bool:
    """Whether a title says too little to name a topic.

    Three meaningful words, as before; but a what-if frame ("What if it
    snowed in Chennai?") and a short named subject ("AI") count as one each,
    a question or what-clause counts its frame ("What stillness does"), and
    a complete question or clause ("Your mind is listening") needs only two.
    "Watch this", "So true" and "The truth" still say nothing.
    """

    tokens = unicode_words(title, min_length=1)
    lowered = [token.casefold() for token in tokens]
    is_question = title.rstrip().rstrip("\"'”’)").endswith("?")
    has_verb = any(token in _FINITE_VERBS for token in lowered)
    # The frame counts beside what it frames: "Imagine" alone frames nothing.
    what_if = bool(_WHAT_IF_FRAME_RE.search(title)) and len(tokens) > 2
    count = len(meaningful)
    if what_if:
        count += 1
    elif _QUESTION_WORD_RE.search(title) and (is_question or has_verb):
        count += 1
    # A named subject too short to count as a word: "AI", "UK", "F1".
    count += sum(1 for token in re.findall(r"(?<![\w'])[A-Z][A-Z0-9](?![\w'])", title)
                 if token.casefold() not in _NOT_MEANINGFUL)
    complete = bool(meaningful) and (is_question or has_verb or what_if)
    return count < (2 if complete else 3)


def _letters_are_latin(text: str) -> bool | None:
    letters = [char for char in text if char.isalpha()]
    return None if not letters else sum(1 for char in letters if char.isascii()) / len(letters) >= 0.5


def _written_in_another_script(title: str, source: str) -> bool:
    """A title in one script on a source in another: word counts tuned for English say nothing about it."""

    title_latin, source_latin = _letters_are_latin(title), _letters_are_latin(source)
    return title_latin is not None and source_latin is not None and title_latin != source_latin


def _title_usefulness_issues(
    title: str,
    source: str,
    brief: dict[str, Any],
    non_instructional: bool,
    competitors: Iterable[str],
    *,
    index: int,
    source_overlap_supported: bool,
    feelings: set[str] | None = None,
    words_of_source: "_SourceWordSets | None" = None,
) -> list[dict[str, Any]]:
    """Reject valid-looking titles that do not describe this actual video."""

    issues: list[dict[str, Any]] = []
    clean = re.sub(r"(?<![\w#])#shorts(?!\w)", "", normalize_unicode(title), flags=re.IGNORECASE)
    words = _meaningful_words(clean)
    # The source's word sets are the same for every title: the gate reads them once.
    sets = words_of_source or _source_word_sets(source, brief)
    source_words = sets.source
    sparse_source = sets.sparse
    if re.search(r"(?i)^\s*(?:how\s+to\s+)?(?:the\s+)?(?:quote\s+)?is\s*[-:]", clean):
        issues.append(_issue("malformed_title_fragment", "title", "Title starts with a creator-input marker instead of natural viewer-facing language.", index=index))
    if re.search(r"(?i)\b(?:used\s+talk\s+every\s+then|quote\s+on\s+(?:the\s+)?(?:reel|screen)|background\s+(?:of\s+the\s+video\s+)?is)\b", clean):
        issues.append(_issue("creator_instruction_leakage", "title", "Title contains parsed input instructions or an unnatural keyword fragment.", index=index))
    # A short quote kept whole ("Keep going.") is its own complete title.
    if (_too_few_topic_words(clean, words) and not (sparse_source and words)
            and not _is_whole_quote(clean, source_quote(source, brief))
            and not _written_in_another_script(clean, f"{source} {source_quote(source, brief)}")):
        issues.append(_issue("title_too_vague", "title", "Title is too short to identify a useful topic.", index=index))
    if words and words[0] in {"and", "but", "or", "with", "from", "about", "the"}:
        issues.append(_issue("title_fragment", "title", "Title starts like a sentence fragment.", index=index))
    if (words and words[-1] in {"and", "but", "or", "with", "from", "about", "to", "for"}
            and not _ends_quote_phrase(clean, source_quote(source, brief))):
        issues.append(_issue("title_fragment", "title", "Title ends like a sentence fragment.", index=index))
    invented = _invented_context_terms(
        words, source_words, reflective=_is_reflective_source(brief, non_instructional), feelings=feelings,
    )
    if invented:
        issues.append(_issue(
            "unsupported_context", "title",
            f"Title adds context the creator source never mentions: {', '.join(invented)}.",
            index=index,
        ))
    if _MOVED_ON_PERSON_RE.search(clean) and not re.search(r"\b(?:move|moves|moved|moving) on\b", source, re.IGNORECASE):
        issues.append(_issue("invented_story_detail", "title", "Title invents that another person moved on.", index=index))
    if re.search(r"\b(?:prompt|creator instruction|video concept|without inventing|do not invent)\b", clean, re.IGNORECASE) or narrates_process(clean):
        issues.append(_issue("creator_instruction_leakage", "title", "Title exposes internal creator instructions.", index=index))
    if re.search(r"\bthinking out loud\b", clean, re.IGNORECASE) and not re.search(r"\bthinking out loud\b", source, re.IGNORECASE):
        issues.append(_issue("unsupported_action", "title", "Title invents spoken thoughts that are not supplied by the creator.", index=index))
    if re.search(r"\bheavy comfort\b", clean, re.IGNORECASE):
        issues.append(_issue("unnatural_title_phrase", "title", "Title uses an unnatural emotional phrase.", index=index))
    if re.search(r"\bheart and soul friendship\b", clean, re.IGNORECASE):
        issues.append(_issue("unnatural_title_phrase", "title", "Title combines an idiom and topic into an unnatural phrase.", index=index))
    # Another form of a source word anchors a title too ("explanation" for
    # "explaining"), as short_title_fit reads it.
    # The anchor is the creator's own statement of the video (_claim_words):
    # a title made of the audience line or the art style names nothing in it.
    claim_words = sets.claim
    source_roots = sets.claim_roots
    if source_overlap_supported and words and claim_words and not any(_shares_root(word, source_roots) for word in words):
        issues.append(_issue("title_not_source_specific", "title", "Title has no meaningful anchor in the creator source.", index=index))
    for competitor in competitors:
        if title_similarity(clean, competitor) >= 0.94:
            issues.append(_issue("competitor_title_copy", "title", "Title is too close to a researched YouTube result.", index=index))
            break
    # The source's own words are reproduction, not added framing: "people who
    # had no clue how to hold you" is a quote, not a how-to.
    framing = re.findall(r"\b(?:how to|tips?|methods?|guide|learn|complete)\b", clean, re.IGNORECASE)
    if non_instructional and any(term.casefold() not in normalize_unicode(source).casefold() for term in framing):
        issues.append(_issue("unsupported_instructional_framing", "title", "Title applies instructional framing unsupported by this source.", index=index))
    return issues


def _description_usefulness_issues(
    description: str,
    source: str,
    brief: dict[str, Any],
    non_instructional: bool,
    *,
    source_overlap_supported: bool,
    feelings: set[str] | None = None,
    carries_quote: bool = False,
    words_of_source: "_SourceWordSets | None" = None,
) -> list[dict[str, Any]]:
    """Require a concise, source-faithful description rather than harmless filler."""

    issues: list[dict[str, Any]] = []
    words = _meaningful_words(description)
    sets = words_of_source or _source_word_sets(source, brief)
    source_words = sets.source
    claim_words = sets.claim
    overlap = set(words) & claim_words
    if re.search(
        r"(?i)\b(?:the\s+)?(?:quote|background|visuals?)\s+(?:on\s+(?:the\s+)?(?:reel|screen)\s+)?is\s*[-:]",
        description,
    ):
        issues.append(_issue("creator_instruction_leakage", "description", "Description exposes creator-facing input labels instead of audience-facing copy."))
    if narrates_process(description):
        issues.append(_issue(
            "creator_instruction_leakage", "description",
            "Description narrates the writing rules ('without adding stories', 'the exact emotional idea'); describe the video instead.",
        ))
    if len(words) < 3 and not carries_quote:
        issues.append(_issue("description_too_thin", "description", "Description does not identify the actual video."))
    if source_overlap_supported and words and claim_words and not overlap:
        issues.append(_issue("description_not_source_specific", "description", "Description has no meaningful anchor in the creator source."))
    invented = _invented_context_terms(
        words, source_words, reflective=_is_reflective_source(brief, non_instructional), feelings=feelings,
    )
    if invented:
        issues.append(_issue(
            "unsupported_context", "description",
            f"Description adds context the creator source never mentions: {', '.join(invented)}. Remove or rephrase those words.",
        ))
    # A format the tool guessed is not one the creator declared.
    provenance = brief.get("field_provenance")
    format_note = provenance.get("video_format") if isinstance(provenance, dict) else None
    format_source = format_note.get("source") if isinstance(format_note, dict) else None
    declared_format = brief.get("video_format") if format_source in (None, "creator_supplied") else ""
    declared = source_words | set(_meaningful_words(declared_format))
    invented_formats = sorted(term for term in _SUPPLIED_ONLY_FORMATS if term in words and term not in declared)
    if invented_formats:
        issues.append(_issue(
            "invented_format", "description",
            f"Description calls the video a {', '.join(invented_formats)}, which the creator never said. Describe the content instead.",
        ))
    if _PRODUCTION_JARGON_RE.search(description):
        issues.append(_issue(
            "production_jargon", "description",
            "Description describes how the video was shot ('talking head', 'b-roll'); say what the viewer gets instead.",
        ))
    if _MOVED_ON_PERSON_RE.search(description) and not re.search(r"\b(?:move|moves|moved|moving) on\b", source, re.IGNORECASE):
        issues.append(_issue("invented_story_detail", "description", "Description invents that another person moved on."))
    if re.search(r"\b(?:the (?:creator|speaker) shares|my personal experience|our relationship story)\b", description, re.IGNORECASE):
        source_folded = normalize_unicode(source).casefold()
        if not any(phrase in source_folded for phrase in ("my personal experience", "our relationship", "the speaker", "the creator shares")):
            issues.append(_issue("invented_story_detail", "description", "Description invents a personal story or relationship detail."))
    if any(pattern.search(description) for pattern in _DESCRIPTION_BOILERPLATE):
        issues.append(_issue("generic_description_filler", "description", "Description uses generic AI-style framing instead of direct audience-facing copy."))
    if re.search(r"\bone[- ]sided\b", description, re.IGNORECASE) and not re.search(r"\b(?:one[- ]sided|bare minimum)\b", source, re.IGNORECASE):
        issues.append(_issue("invented_relationship_dynamic", "description", "Description invents a one-sided dynamic not stated by the creator."))
    # The quote's own "learn how to let go" is reproduction, not a promise of instruction.
    supplied = " ".join([source, normalize_unicode(brief.get("exact_quote"))]).casefold()
    claims = re.findall(r"\b(?:this (?:video|short) (?:teaches|explains|breaks down)|learn how|here are \d+|tips? for)\b", description, re.IGNORECASE)
    if non_instructional and any(claim.casefold() not in supplied for claim in claims):
        issues.append(_issue("unsupported_instructional_framing", "description", "Description claims instruction the source does not provide."))
    return issues


def _tag_provenance_issues(tags: list[str], evidence: dict[str, Any] | None,
                           on_probation: set[str] | None = None) -> list[dict[str, Any]]:
    """Ensure final tags can be explained without trusting model/result text.

    A tag ``on_probation`` still needs a row and a known provenance; its
    source-support score is not judged here: low word overlap is why it is
    on probation, and the model review is its judge.
    """

    if evidence is None:
        return []
    selected = {
        normalize_unicode(item.get("keyword")).casefold(): item
        for item in _listed(evidence.get("selected_keywords"))
        if isinstance(item, dict) and normalize_unicode(item.get("keyword"))
    }
    issues: list[dict[str, Any]] = []
    allowed = {"script_derived", "combined", "research_discovered", "creator_strategy"}
    for tag in tags:
        row = selected.get(normalize_unicode(tag).casefold())
        if not row:
            issues.append(_tag_note("missing_tag_provenance", f"Tag has no deterministic selection provenance: {tag}", tag=tag))
            continue
        provenance = str(row.get("source_classification") or "")
        if provenance not in allowed:
            issues.append(_tag_note("invalid_tag_provenance", f"Tag has unsupported provenance: {tag}", tag=tag))
        if on_probation and tag in on_probation:
            continue
        if provenance == "research_discovered" and int(row.get("source_support_score") or 0) < 70:
            issues.append(_tag_note("weak_research_tag_support", f"Research-derived tag lacks strong creator-source support: {tag}", tag=tag))
        if provenance == "combined" and int(row.get("source_support_score") or 0) < 50:
            issues.append(_tag_note("weak_combined_tag_support", f"Combined tag lacks sufficient creator-source support: {tag}", tag=tag))
        if not str(row.get("source_support") or "").strip():
            issues.append(_tag_note("missing_tag_support", f"Tag has no recorded source support: {tag}", tag=tag))
    return issues


# Words a quote Short's reflective line and soft call to action may add.
_SHORT_REFLECTION_WORDS = 10


def _carries_quote(text: str, quote: str) -> bool:
    """Whether the text contains the quote word for word (case, spacing and end punctuation aside)."""
    def flat(value: str) -> str:
        return " ".join(unicode_words(_fold_marks(value), min_length=1)).casefold()

    return bool(flat(quote)) and f" {flat(quote)} " in f" {flat(text)} "


def _final_semantic_quality(
    *,
    package: dict[str, Any],
    accepted: list[dict[str, Any]],
    tags: list[str],
    source: str,
    brief: dict[str, Any],
    tag_evidence: dict[str, Any] | None,
    competitors: list[str],
    source_overlap_supported: bool,
) -> dict[str, Any]:
    """Score usefulness separately from structural validity.

    The score is a local quality explanation, not a CTR/ranking prediction.  A
    RED verdict represents a safety/usefulness failure; YELLOW means a usable
    but conservative package with a non-critical limitation.
    """

    title = str((accepted[0] if accepted else {}).get("title") or package.get("title") or "")
    description = description_prose(package.get("description"))
    # What the copy is measured against is what the creator said: the script,
    # the quote, the angle, the promise, the stated facts. Not the visuals or
    # the audience line, and not the tags: a tag is chosen from the source, so
    # counting its words as support let a title be "grounded" in its own
    # keywords.
    source_words = _claim_words(source, brief)
    title_words = set(_meaningful_words(title))
    description_words = set(_meaningful_words(description))
    source_roots = {_quality_root(word) for word in source_words}
    supported_title_words = {word for word in title_words if _quality_root(word) in source_roots}
    # The share of the title's words that the source has. Every word counts:
    # one "free" unsupported word per title used to be forgiven, which is how
    # "... Could Flood After Dark" scored as fully grounded.
    title_overlap = min(1.0, len(supported_title_words) / max(len(title_words), 1))
    description_overlap = min(1.0, len(
        {word for word in description_words if _quality_root(word) in source_roots}
    ) / max(min(len(description_words), 12), 1))
    # No bonus for a word count: YouTube gives no title length target below
    # its 100-character limit.
    title_score = _bounded_score(
        45 + title_overlap * 45
        + (10 if not any(title_similarity(title, item) >= 0.94 for item in competitors) else 0)
    )
    quote = normalize_unicode(brief.get("exact_quote") or brief.get("on_screen_text")) or source_quote(source, brief)
    short = is_short_content(source, brief)
    if quote and short:
        # A quote Short's title passes or fails the gate's checks (the quote
        # kept whole or to its punchline, no cut, no reversed meaning) and is
        # scored by how it carries the quote. Word overlap with the brief's
        # prose is not that measure: a brief phrase ("Deep emotional resonance
        # relatable truth and life") scored 100 while the quote itself scored 68.
        scene = " ".join([source, normalize_unicode(brief.get("visual_requirements"))])
        title_score = _bounded_score(60 + short_title_fit(title, quote, scene) * 0.4)
    if quote and short and _carries_quote(description, quote):
        # A quote Short's description is the exact quote and a line of
        # reflection for viewers, in new words by design: the verbatim quote
        # grounds it (production notes and unsupported claims are checked
        # apart). A longer passage in new words is still judged by overlap.
        reflection = description_words - set(_meaningful_words(quote))
        if len(reflection) <= _SHORT_REFLECTION_WORDS:
            description_overlap = 1.0
    # 45 for a description that says something, plus the share of its words
    # the source has. The scale reaches 100: it used to stop at 90, so "90"
    # read as a target was only the top of the scale.
    description_score = _bounded_score((45 if len(description_words) >= 4 else 35) + description_overlap * 55)
    # A score the local word-overlap matcher cannot measure is reported as not
    # measured, with the reason. It used to be raised to 70 (60 for a sparse
    # source) and shown as if it had been measured.
    not_measured: dict[str, str] = {}
    if not source_overlap_supported:
        reason = "The local word-overlap check reads English word forms and cannot judge this language."
        not_measured["title_score"] = not_measured["description_score"] = reason
    elif len(source_words) <= 1 and description_words:
        not_measured["description_score"] = "The source has too few words to check the description against."
    # Overlap alone cannot tell a sentence from word salad built out of the
    # same words, so a title with broken word order is capped regardless.
    fluency_issues = title_fluency_issues(title, quote=quote) if title else []
    duration_issues = title_duration_issues(title, source, duration_seconds=_stated_seconds(brief)) if title else []
    if fluency_issues or duration_issues:
        title_score = min(title_score, 35.0)
    # Overlap cannot tell "poor camera" from "excellent camera" either: copy
    # that reverses a source fact (a negation, a number, a quality) is capped
    # and reported as a critical issue below.
    stated_facts = _text_of(brief.get("factual_claims")).strip()
    contradictions = factual_contradictions(
        f"{source}\n{stated_facts}" if stated_facts else source, title, description,
    ) if source_overlap_supported else []
    if any(item["field"] == "title" for item in contradictions):
        title_score = min(title_score, 35.0)
    if any(item["field"] == "description" for item in contradictions):
        description_score = min(description_score, 35.0)
    # Search usefulness: the strongest validated search phrase should appear in
    # the title, ideally in its first few words where it is never truncated.
    primary_phrase = primary_search_phrase(tag_evidence)
    placement = keyword_placement(title, primary_phrase)
    if placement in {"missing", "late"}:
        # "SIP vs lump sum: ..." leads with a real search that names the
        # subject; it is not missing its keyword because the single chosen
        # phrase was "nifty 50 index fund returns".
        if any(keyword_placement(title, phrase) == "front" for phrase in strong_search_phrases(tag_evidence)):
            placement = "front"
    # A Short is found in the feed far more than in search, and YouTube names
    # no search phrase a Short's title must carry: for every Short, quote or
    # not, the missing phrase is information that does not decide its verdict.
    keyword_severity = "info" if short else "warning"
    # Tags play a minimal role in discovery for every format
    # (support.google.com/youtube/answer/146402): a tag note is reported and
    # never decides the verdict.
    tag_severity = "info"
    if keyword_severity == "warning":
        # The most specific truthful title wins: one that names the subject in
        # its own words loses little for leaving out the main search phrase,
        # and nothing for placing it late. The old -12/-4 made "Download and
        # install OBS Studio for YouTube live streaming" (a 90-second section)
        # outrank "My exact OBS settings for streaming smoothly on YouTube".
        title_score -= 6 if placement == "missing" else 0
    title_score = _bounded_score(title_score)
    tag_keys = {normalize_unicode(tag).casefold() for tag in tags}
    selected_rows = [
        item for item in _listed((tag_evidence or {}).get("selected_keywords"))
        if isinstance(item, dict) and normalize_unicode(item.get("keyword")).casefold() in tag_keys
    ]
    topic_rows = [item for item in selected_rows if item.get("classification") != "platform_format"]
    # The measured relevance of each subject tag. A tag viewers search is
    # reported as such in the keyword research; raising its score to 90 here
    # reported a number that was never measured.
    tag_scores = [float(item.get("keyword_relevance_score") or 0) for item in topic_rows]
    tag_score = round(sum(tag_scores) / len(tag_scores), 1) if tag_scores else None
    if tag_score is None:
        not_measured["tag_score"] = "No subject tag was selected, so there is no tag to score."
    title_description_agree = bool(
        {_quality_root(word) for word in title_words} & {_quality_root(word) for word in description_words}
    ) or not title_words or not description_words
    supported_tags = all(int(item.get("source_support_score") or 0) >= 50 for item in selected_rows)
    # Tags are advisory: a weakly supported tag is noted, not a package failure.
    # On a quote Short whose description carries the quote, the quote is what
    # ties the package together: a title in new words shares none with it by
    # design, and whether it carries the quote's meaning is the review's to say.
    consistency = title_description_agree or bool(quote and short and _carries_quote(description, quote))
    critical: list[dict[str, Any]] = []
    warnings: list[dict[str, Any]] = []
    if not supported_tags:
        warnings.append(_issue(
            "weak_tag_support", "tags",
            "A selected tag has weak creator-source support; tags play a minimal role, so it is noted here only.",
            severity=tag_severity,
        ))
    if quote and short and title:
        # A quote Short's title passes or fails its checks above. Its length
        # is not judged: YouTube's 100 characters are the only limit, and the
        # whole quote is a title up to that.
        if accepted and all(title_copies_quote(item.get("title"), quote) for item in accepted):
            # The whole quote is this owner's standard title and leads by
            # design, so titles that all repeat it are a note, not a limit.
            warnings.append(_issue(
                "title_duplicates_on_screen_quote", "title",
                "Every title repeats the on-screen quote; one in new words that carries its feeling would add a choice.",
                severity="info",
            ))
    if fluency_issues:
        critical.append(_issue(
            "broken_title_grammar", "title",
            f"The title is not a readable sentence: {fluency_issues[0]['message']}",
        ))
    if duration_issues:
        critical.append(_issue(duration_issues[0]["code"], "title", duration_issues[0]["message"]))
    critical.extend(contradictions)
    if accepted and "title_score" not in not_measured and title_score < 55:
        critical.append(_issue("low_title_usefulness", "title", "Title is too weakly anchored to the supplied source."))
    if placement == "missing":
        warnings.append(_issue(
            "primary_keyword_missing_from_title", "title",
            f"The title does not contain the main search phrase “{primary_phrase}”.",
            severity=keyword_severity,
        ))
    if _source_is_topicless(source, brief):
        warnings.append(_issue(
            "topic_not_identified", "package",
            "The script never names its subject, so no title or tag can target a real search. "
            "Add what the video is about (the product, dish, skill, or idea) and generate again.",
            severity="warning",
        ))
    if description and not short:
        source_count = len(unicode_words(source))
        description_count = len(unicode_words(re.sub(r"#[^\s#]+", " ", description)))
        floor = min(120, max(50, int(source_count * 0.8)))
        if source_count >= 40 and description_count < floor:
            warnings.append(_issue(
                "description_too_short", "description",
                f"The description has {description_count} words; with this much source detail it should reach "
                f"about {floor} words that cover what the video actually delivers.",
                severity="warning",
            ))
    if description and "description_score" not in not_measured and description_score < 55:
        critical.append(_issue("low_description_usefulness", "description", "Description is too weakly anchored to the supplied source."))
    if not consistency:
        critical.append(_issue("package_consistency_failure", "package", "Title, description, and tags do not agree on the source-supported topic."))
    if tags and not topic_rows:
        warnings.append(_issue(
            "weak_tag_usefulness", "tags",
            "No useful subject tag survived; yt/shorts tags are retained only as the creator's format strategy.",
            severity=tag_severity,
        ))
    elif topic_rows and tag_score is not None and tag_score < 72:
        warnings.append(_issue(
            "weak_tag_usefulness", "tags",
            "Subject-tag coverage is limited; tags play a minimal role in discovery, so this note does not "
            "decide the verdict.",
            severity=tag_severity,
        ))
    rich_quote_context = bool(
        quote
        and normalize_unicode(brief.get("visual_requirements"))
        and normalize_unicode(brief.get("creator_intent"))
    )
    # Do not reward padding. Two strong, independently supported subject tags
    # are better than three tags where the third is generic or speculative.
    strong_topic_rows = [
        row for row in topic_rows
        if float(row.get("keyword_relevance_score") or 0) >= 90 and float(row.get("source_support_score") or 0) >= 70
    ]
    if short and rich_quote_context and len(topic_rows) < 2 and not strong_topic_rows:
        warnings.append(_issue(
            "sparse_tag_set", "tags",
            f"Only {len(topic_rows)} useful subject tag(s) survived without strong support; yt/shorts format tags do not count as subject tags.",
            severity=tag_severity,
        ))
    # An "info" note is reported but does not decide the verdict.
    verdict = "RED" if critical else ("YELLOW" if any(item["severity"] == "warning" for item in warnings) else "GREEN")
    return {
        "title_score": None if "title_score" in not_measured else round(title_score, 1),
        "description_score": None if "description_score" in not_measured else round(description_score, 1),
        "tag_score": tag_score,
        # Why a score above is None: not measured, which is not a low score.
        "not_measured": not_measured,
        "tag_count": len(tags),
        "package_consistency": consistency,
        "critical_issues": critical,
        "warnings": warnings,
        "verdict": verdict,
        "policy": "source fidelity + natural language + specificity + grounded search usefulness; not a performance prediction",
    }


# Talk that carries no subject: "the thing everyone gets wrong ... why it matters".
_GENERIC_TALK_WORDS = {
    "today", "want", "talk", "thing", "things", "something", "everything", "everyone",
    "everybody", "people", "gets", "get", "got", "wrong", "right", "honestly", "matters",
    "matter", "way", "more", "less", "think", "stay", "till", "until", "end", "really",
    "actually", "about", "just", "guys", "video", "watch", "let", "going", "gonna",
    "important", "thought", "thoughts", "stuff", "much", "many", "very", "know", "tell",
    "you", "your", "they", "them", "this", "that", "these", "those", "here", "there",
}


def _source_is_topicless(source: str, brief: dict[str, Any]) -> bool:
    """True when neither the script nor the brief names a concrete subject."""

    values = [source, *(normalize_unicode(brief.get(field)) for field in (
        "topic", "exact_quote", "on_screen_text", "viewer_promise", "unique_angle", "target_audience",
    ))]
    specific = {
        word for value in values for word in _meaningful_words(value)
        if word not in _GENERIC_TALK_WORDS
    }
    return len(specific) < 2


def primary_search_phrase(tag_evidence: dict[str, Any] | None) -> str:
    """The strongest selected subject tag, preferring one real searchers type."""

    rows = [
        row for row in _listed((tag_evidence or {}).get("selected_keywords"))
        if isinstance(row, dict) and row.get("keyword") and row.get("classification") != "platform_format"
    ]
    if not rows:
        return ""
    demand_backed = [row for row in rows if row.get("demand_validated")] or rows
    # Among real searches, the one naming the most of the video's subject is
    # the main phrase: "chatgpt for excel", not the generic "if function".
    subjects = {str(term).casefold() for term in _listed((tag_evidence or {}).get("subject_terms"))}
    if subjects:
        def subject_weight(row: dict[str, Any]) -> int:
            return len({word.casefold() for word in unicode_words(row.get("keyword"))} & subjects)
        best = max(subject_weight(row) for row in demand_backed)
        if best:
            demand_backed = [row for row in demand_backed if subject_weight(row) == best]
    return str(demand_backed[0]["keyword"])


def strong_search_phrases(tag_evidence: dict[str, Any] | None) -> list[str]:
    """Selected phrases viewers really type that name at least two subject words."""

    subjects = {str(term).casefold() for term in _listed((tag_evidence or {}).get("subject_terms"))}
    return [
        str(row["keyword"]) for row in _listed((tag_evidence or {}).get("selected_keywords"))
        if isinstance(row, dict) and row.get("keyword") and row.get("demand_validated")
        and len({word.casefold() for word in unicode_words(row["keyword"])} & subjects) >= 2
    ]


_PLACEMENT_FORMAT_WORDS = {"quote", "quotes", "status", "video", "videos"}


def keyword_placement(title: str, phrase: str) -> str:
    """"front", "late", "missing", or "unknown" for a search phrase in a title.

    Matching is by word root and, for Tamil or bilingual titles, by sound, so
    "செட்டிநாடு சிக்கன் பிரியாணி" satisfies "chettinad chicken biryani".
    """

    # "betrayal quotes" is searched, but a quote Short's title carries the
    # theme, not the word "quotes"; format words are not part of the match.
    phrase_words = [word for word in _meaningful_words(phrase) if word not in _PLACEMENT_FORMAT_WORDS]
    title_tokens = unicode_words(_SHORTS_TITLE_RE.sub(" ", normalize_unicode(title)))
    if not phrase_words or not title_tokens:
        return "unknown"
    title_roots = [_quality_root(token) for token in title_tokens]
    title_keys = [phonetic_key(token) for token in title_tokens]
    positions: list[int] = []
    for word in phrase_words:
        root = _quality_root(word)
        position = next((i for i, value in enumerate(title_roots) if value == root), None)
        if position is None:
            key = phonetic_key(word)
            if len(key) >= 3:
                position = next((i for i, value in enumerate(title_keys) if value == key), None)
        if position is not None:
            positions.append(position)
    if len(positions) / len(phrase_words) < 0.6:
        return "missing"
    return "front" if min(positions) <= 5 else "late"


class _SourceWordSets:
    """The source's word sets, read once for a gate call instead of once for every title."""

    __slots__ = ("source", "claim", "claim_roots", "sparse")

    def __init__(self, source: str, brief: dict[str, Any]) -> None:
        self.source = _source_words(source, brief)
        self.claim = _claim_words(source, brief)
        self.claim_roots = {_quality_root(word) for word in self.claim}
        self.sparse = len(_meaningful_words(source)) <= 2


def _source_word_sets(source: str, brief: dict[str, Any]) -> _SourceWordSets:
    return _SourceWordSets(source, brief)


def _source_words(source: str, brief: dict[str, Any]) -> set[str]:
    values = [source]
    values.extend(brief.get(field) for field in (
        "content", "topic", "exact_quote", "on_screen_text", "viewer_promise", "unique_angle", "factual_claims",
        "visual_requirements", "creator_intent", "content_constraints", "target_audience", "proof",
    ))
    return {word for value in values for word in _meaningful_words(value)}


def _claim_words(source: str, brief: dict[str, Any]) -> set[str]:
    """The words a title or description may be measured against.

    The creator's own statement of the video: the script, its topic, the
    quote, the on-screen text, the promise, the angle, the stated facts and
    the proof (GATE_V3_PLAN 3.1). The scene (``visual_requirements``), the
    audience line and the production notes are left to ``_source_words``,
    which grounds tags. A brief that says almost nothing else falls back to
    the wider set rather than judging copy against two words.
    """

    values = [source]
    values.extend(brief.get(field) for field in (
        "content", "topic", "exact_quote", "on_screen_text", "viewer_promise", "unique_angle", "factual_claims", "proof",
    ))
    words = {word for value in values for word in _meaningful_words(_text_of(value))}
    return words if len(words) >= 3 else _source_words(source, brief)


def _text_of(value: Any) -> str:
    return " ".join(str(item) for item in value) if isinstance(value, (list, tuple, set)) else str(value or "")


def _meaningful_words(value: Any) -> list[str]:
    return [word for word in unicode_words(value) if len(word) > 2 and word not in _NOT_MEANINGFUL]


# Grammar words, including modal and auxiliary verbs: "Why you should stop
# explaining yourself" names no topic with "should".
_NOT_MEANINGFUL = frozenset({
    "a", "an", "and", "are", "as", "at", "after", "before", "be", "but", "by", "for", "from", "how", "i", "in",
    "into", "is", "it", "my", "of", "on", "or", "our", "that", "the", "this", "to", "was", "we", "what", "when",
    "where", "which", "who", "whom", "why", "with", "you", "your", "shorts",
    "can", "could", "should", "would", "will", "must", "might", "may", "have", "has", "had", "been", "were",
    "does", "did",
})


def _bounded_score(value: float) -> float:
    return max(0.0, min(100.0, value))


def _quality_root(value: str) -> str:
    # A word's root depends on the word alone, and the gate asks for the same
    # few hundred roots about a thousand times in one call.
    return _root_of(str(value or ""))


@lru_cache(maxsize=16384)
def _root_of(value: str) -> str:
    word = value.casefold()
    irregular = {"chosen": "choose", "gave": "give", "given": "give"}
    if word in irregular:
        # Same trailing-"e" rule as below, or "chosen" -> "choose" stops
        # matching "choose" -> "choos".
        word = irregular[word]
        return word[:-1] if len(word) > 3 and word.endswith("e") and not word.endswith("ee") else word
    if len(word) > 5 and word.endswith("ing"):
        word = word[:-3]
        if len(word) > 2 and word[-1:] == word[-2:-1]:
            word = word[:-1]
    elif len(word) > 4 and word.endswith("ied"):
        word = word[:-3] + "y"
    elif len(word) > 4 and word.endswith("ed"):
        word = word[:-1] if word[-2:-1] == "e" else word[:-2]
    elif len(word) > 4 and word.endswith("s") and not word.endswith("ss"):
        word = word[:-1]
    # "loving" loses "ing" but "love" keeps its "e"; without this the two never
    # matched and a title opening "Loving..." missed the keyword "love quotes".
    if len(word) > 3 and word.endswith("e") and not word.endswith("ee"):
        word = word[:-1]
    return word


def evidence_trace(
    channel_learning: dict[str, Any] | None, *, generation_source: str | None = None,
) -> dict[str, Any]:
    """What channel evidence the writer was given, which a cohort's size alone does not say.

    Leading videos reach the writer's prompt only when the pattern check found
    a lead beyond noise: channel_learning.learning_summary leaves best_videos
    empty otherwise, and seo_writer._build_channel_learning_block shows them
    only when both learning_allowed flags pass, as checked here. A cohort with
    no pattern gives the writer only aggregate context and the recent titles
    to avoid, and a package the local fallback wrote used no channel evidence.
    """
    from win_engine.feedback.evidence_policy import EARLY_SIGNAL_MIN_SAMPLES

    learning = channel_learning or {}
    cohort = learning.get("cohort") if isinstance(learning.get("cohort"), dict) else {}
    signal = learning.get("pattern_signal") if isinstance(learning.get("pattern_signal"), dict) else {}
    allowed = bool(cohort.get("learning_allowed"))
    pattern_status = signal.get("status")
    sample_size = int(cohort.get("sample_size") or 0)
    window = cohort.get("snapshot_window") or "24h"
    examples = 0
    if allowed and learning.get("learning_allowed") and pattern_status == "pattern":
        examples = sum(
            1 for video in (learning.get("best_videos") or [])[:3]
            if isinstance(video, dict) and str(video.get("title") or "").strip()
        )
    reason = str(signal.get("reason") or "").strip()
    if generation_source == "fallback":
        status, examples = "not_applied", 0
        message = "The local fallback wrote this package, so no channel evidence shaped it."
    elif not allowed:
        status = "insufficient_evidence"
        message = (
            f"Fewer than {EARLY_SIGNAL_MIN_SAMPLES} comparable linked videos have a completed {window} window "
            f"({sample_size}), so no channel pattern was applied."
        )
    elif examples:
        status = "examples_supplied"
        message = (
            f"The writer was shown {examples} leading video{'' if examples == 1 else 's'} "
            f"from {sample_size} comparable linked videos"
            + (f": {reason}" if reason else ".")
        )
    else:
        status = "context_only"
        # Name only the lines the writer's learning block really held.
        given = ["the cohort's size"]
        if learning.get("learning_allowed") and str(learning.get("recommendation") or "").strip():
            given.append("the pattern check's finding")
        if any(str(title).strip() for title in (learning.get("recent_titles") or [])[:10]):
            given.append("your recent titles to avoid repeating")
        message = (
            "No example videos were shown to the writer"
            + (f": {reason}" if reason else ".")
            + " It was given only "
            + (", ".join(given[:-1]) + " and " + given[-1] if len(given) > 1 else given[0])
            + "."
        )
    return {
        "status": status,
        "pattern_status": pattern_status,
        "examples_supplied": examples,
        "generation_source": generation_source,
        "learning_allowed": allowed,
        "confidence": cohort.get("confidence_label") or learning.get("confidence_label") or "Collecting evidence",
        "sample_size": sample_size,
        "window": window,
        "evidence_source": "comparable_owned_video_cohort" if status in {"examples_supplied", "context_only"} else "none",
        "message": message,
    }


def _issue(
    code: str, field: str, message: str, *, severity: str = "error", index: int | None = None, **extra: Any,
) -> dict[str, Any]:
    result: dict[str, Any] = {"code": code, "field": field, "severity": severity, "message": message}
    if index is not None:
        result["candidate_index"] = index
    result.update(extra)
    return result


def _tag_note(code: str, message: str, *, tag: str) -> dict[str, Any]:
    """An advisory note on one tag, which apply_quality_gate drops from the package."""

    return _issue(code, "tags", message, severity="warning", tag=tag)


def _unique(values: Iterable[str]) -> list[str]:
    result: list[str] = []
    seen: set[str] = set()
    for value in values:
        key = " ".join(unicode_words(value))
        if key and key not in seen:
            seen.add(key)
            result.append(value)
    return result


def _listed(value: Any, *, split: bool = False) -> list[Any]:
    """A list field as a list. A string is one item ("#love #sad" two, with ``split``), never its characters."""

    if value is None:
        return []
    if isinstance(value, str):
        return [part for part in re.split(r"[\s,]+", value) if part] if split else [value]
    if isinstance(value, dict):
        return [value]
    try:
        return list(value)
    except TypeError:
        return [value]


_EXPLANATORY_SOURCE_RE = re.compile(
    r"\b(?:why|because|explain\w*|reasons?|compar\w*|difference|versus|vs)\b", re.IGNORECASE,
)


def _unsupported_claims(text: str, source_text: str) -> list[str]:
    source = normalize_unicode(source_text).casefold()
    codes = [code for code, pattern in _UNSUPPORTED_CLAIMS if pattern.search(text) and not pattern.search(source)]
    # "results in / leads to" is invented causality only when the source makes
    # no explanatory promise. A script that says it will "explain why cold brew
    # tastes smoother" legitimately produces "the long steep results in a
    # smoother cup".
    if "invented_causality" in codes and _EXPLANATORY_SOURCE_RE.search(source):
        codes.remove("invented_causality")
    if source_withholds_message_content(source_text) and re.search(
        r"\b(?:exact (?:text|message)|what those words reveal|find out what)\b",
        text,
        re.IGNORECASE,
    ):
        codes.append("invented_message_content")
    return codes


def _is_reflective_source(brief: dict[str, Any], non_instructional: bool) -> bool:
    """Quote, story, and reflection content, where invented context is the main risk."""

    return non_instructional or bool(normalize_unicode(brief.get("exact_quote") or brief.get("on_screen_text")))


def _invented_context_terms(
    words: Iterable[str], source_words: set[str], *, reflective: bool, feelings: set[str] | None = None,
) -> list[str]:
    """Context words the output adds that the creator never used, per content type.

    ``feelings`` are the quote's own feeling keys (see _feeling_keys): a
    quote about love or missing someone supports "love", and one about
    healing supports "comfort", "peace" and "healing".
    """

    banned = set(_UNSUPPORTED_CONTEXT_TERMS) if reflective else set(_CLINICAL_CONTEXT_TERMS)
    keys = set(feelings or ())
    if keys & _LOVE_FEELING_KEYS:
        banned -= _LOVE_CONTEXT_TERMS
    if keys & _COMFORT_FEELING_KEYS:
        banned -= _COMFORT_CONTEXT_TERMS
    present = set(words)
    return sorted(term for term in banned if term in present and term not in source_words)


# Units repeat in every ingredient or spec list ("1 cup rice, 1 cup dal, ...");
# they are not the repeated keyword that marks a tag dump.
_MEASURE_WORDS = {
    "cup", "cups", "tsp", "tbsp", "teaspoon", "teaspoons", "tablespoon", "tablespoons",
    "gram", "grams", "gms", "kg", "kgs", "litre", "liter", "litres", "liters", "pinch",
    "spoon", "spoons", "piece", "pieces", "inch", "inches", "mins", "minutes", "hours",
    "ounce", "ounces", "pound", "pounds", "gb", "tb", "mah", "hz", "watt", "watts",
}


def _looks_like_tag_list(description: str) -> bool:
    """Detect keyword stuffing, not ordinary lists.

    The old rule flagged any line with five or more commas. Every recipe that
    lists its ingredients and every review that lists specs tripped it, and an
    Indian price such as "Rs 1,29,999" alone supplied two of the five commas.
    A real tag dump is different: many short fragments that keep repeating the
    same keyword ("cold brew, cold brew coffee, cold brew recipe, ..."). An
    ingredient list is many short fragments that do *not* repeat.
    """

    lines = [line.strip() for line in description.splitlines() if line.strip()]
    for line in lines:
        cleaned = re.sub(r"(?<=\d),(?=\d)", "", line)  # digit grouping is not a separator
        segments = [seg.strip() for seg in re.split(r"[,|]", cleaned) if seg.strip()]
        if len(segments) < 5:
            continue
        short_segments = [seg for seg in segments if len(unicode_words(seg)) <= 4]
        if len(short_segments) / len(segments) < 0.8:
            continue
        counts: dict[str, int] = {}
        for segment in segments:
            for word in set(_meaningful_words(segment)) - _MEASURE_WORDS:
                counts[word] = counts.get(word, 0) + 1
        most_repeated = max(counts.values(), default=0)
        if most_repeated >= max(3, int(len(segments) * 0.4 + 0.999)):
            return True
    words = unicode_words(description)
    repeated_phrases = re.findall(r"\b([\w'’]+(?:\s+[\w'’]+){1,3})\b", description.casefold(), re.UNICODE)
    duplicates = len(repeated_phrases) - len(set(repeated_phrases))
    # Longer descriptions naturally repeat the subject; scale the allowance.
    return duplicates >= max(8, len(words) // 12)


# Grammar words that cannot end a title or follow "how to" as its verb.
_DANGLING_TITLE_ENDINGS = {
    "and", "but", "or", "with", "without", "from", "about", "to", "for", "of",
    "after", "before", "into", "than", "the", "a", "an", "your", "my", "our",
    "their", "his", "her", "its", "is", "are", "was", "were", "any", "especially",
}
_COPULAS = {"is", "are", "was", "were"}
_SUBJECT_PRONOUNS = {"i", "you", "we", "they", "he", "she", "it"}
# Only the words whose close repetition signals garbling ("How to you how
# make ..."). Articles repeat legitimately: "The Good, the Bad and the Ugly".
_REPEATABLE_FUNCTION_WORDS = {"how", "to"}
_COORDINATORS = {"and", "or", "vs", "versus", "but"}
_NOT_A_VERB_AFTER_HOW_TO = {
    "you", "i", "we", "they", "he", "she", "it", "my", "your", "our", "their",
    "the", "a", "an", "this", "that", "these", "those", "honest", "how", "to",
}


_TIME_UNITS = {
    "second": "second", "seconds": "second", "sec": "second", "secs": "second",
    "minute": "minute", "minutes": "minute", "min": "minute", "mins": "minute",
    "hour": "hour", "hours": "hour", "hr": "hour", "hrs": "hour",
    "day": "day", "days": "day", "week": "week", "weeks": "week",
    "month": "month", "months": "month", "year": "year", "years": "year",
}
_UNIT_PATTERN = "|".join(sorted(_TIME_UNITS, key=len, reverse=True))
# "after 30 days", "in minutes", "for 2 hours": a preposition, an optional
# number, then a time unit. "of the year" is not a duration claim.
_TITLE_DURATION_RE = re.compile(
    rf"\b(?:after|in|for|within|over|under)\s+(\d+(?:\.\d+)?\s*)?({_UNIT_PATTERN})\b", re.IGNORECASE,
)


def title_duration_issues(title: str, source: str, *, index: int | None = None,
                          duration_seconds: float | None = None) -> list[dict[str, Any]]:
    """A duration the source never gives, or one whose number was dropped.

    "Honest review of cold brew coffee after days" on a script that says
    "12 to 18 hours" invents a timescale; "... review after days" on a script
    that says "30 days" lost its number. Tamil sources write units in Tamil
    script, so only Latin-script sources can be judged this way. With
    ``duration_seconds`` (the creator's stated length), the video's own length
    said about the video is no claim: "explained in 30 seconds" on a
    28-second Short.
    """

    source_text = normalize_unicode(source)
    own_length = video_length_spans(normalize_unicode(title).casefold(), duration_seconds)
    if not source_text or _TAMIL_RANGE.search(source_text):
        return []
    source_units: set[str] = set()
    numbered_units: set[str] = set()
    for match in re.finditer(rf"(\d+(?:\.\d+)?\s*(?:(?:-|to)\s*\d+(?:\.\d+)?\s*)?)?\b({_UNIT_PATTERN})\b", source_text, re.IGNORECASE):
        unit = _TIME_UNITS[match.group(2).casefold()]
        source_units.add(unit)
        if match.group(1):
            numbered_units.add(unit)
    issues: list[dict[str, Any]] = []
    for match in _TITLE_DURATION_RE.finditer(normalize_unicode(title)):
        if any(start < match.end() and match.start() < end for start, end in own_length):
            continue
        unit = _TIME_UNITS[match.group(2).casefold()]
        if unit not in source_units:
            issues.append(_issue(
                "invented_timescale", "title",
                f"Title claims a timescale in {unit}s ('{match.group(0)}'), which the creator source never gives.",
                index=index,
            ))
            break
        if not match.group(1) and unit in numbered_units:
            issues.append(_issue(
                "dropped_number", "title",
                f"Title says '{match.group(0)}' but the source gives the exact number; keep it.",
                index=index,
            ))
            break
    return issues


def title_fluency_issues(title: str, *, index: int | None = None, quote: Any = "") -> list[dict[str, Any]]:
    """Catch the word-salad signatures that the source-overlap score cannot see.

    Titles assembled from stopword-stripped fragments are made entirely of
    the creator's words, so every overlap-based check rated them highly —
    "How to you how make cold brew coffee home without" scored 100/100. These
    checks look at word order instead. A phrase the ``quote`` itself repeats
    ("close enough to need you, but never close enough to choose you") is
    its parallelism, not two search phrases stuck together.
    """

    clean = _SHORTS_TITLE_RE.sub(" ", normalize_unicode(title))
    clean = _TITLE_EMOJI_RE.sub(" ", clean)
    tokens = re.findall(r"[A-Za-z0-9]+(?:['’][A-Za-z]+)?", clean.casefold())
    if len(tokens) < 2:
        return []
    issues: list[dict[str, Any]] = []
    # "…decided who you are" ends a clause; "The reason people are" does not.
    ends_clause = tokens[-1] in _COPULAS and tokens[-2] in _SUBJECT_PRONOUNS
    if tokens[-1] in _DANGLING_TITLE_ENDINGS and not ends_clause and not _ends_quote_phrase(title, quote):
        issues.append(_issue(
            "broken_title_grammar", "title",
            f"Title ends with the grammar word '{tokens[-1]}', so it reads as a cut-off phrase.",
            index=index,
        ))
    for position in range(len(tokens) - 2):
        if tokens[position] == "how" and tokens[position + 1] == "to" and tokens[position + 2] in _NOT_A_VERB_AFTER_HOW_TO:
            issues.append(_issue(
                "broken_title_grammar", "title",
                f"'how to' is followed by '{tokens[position + 2]}' instead of a verb.",
                index=index,
            ))
            break
    for position, token in enumerate(tokens):
        if token not in _REPEATABLE_FUNCTION_WORDS:
            continue
        window = tokens[position + 1:position + 4]
        if token not in window:
            continue
        repeat = position + 1 + window.index(token)
        between = tokens[position + 1:repeat]
        # Coordination ("How to Cook and How to Store") is grammatical.
        if set(between) & _COORDINATORS:
            continue
        # So is a verb between ("How to talk to your kids", "learn to listen to"),
        # unless the fragment is echoed ("to make to make").
        echoed = bool(between) and repeat + 1 < len(tokens) and tokens[repeat + 1] == between[0]
        if not echoed and any(word not in _NOT_A_VERB_AFTER_HOW_TO for word in between):
            continue
        issues.append(_issue(
            "broken_title_grammar", "title",
            f"Title repeats '{token}' within a few words, which reads as garbled wording.",
            index=index,
        ))
        break
    # Two search phrases jammed together repeat their shared words:
    # "2 ingredient ice cream instant mango ice cream".
    content = [token for token in tokens if token not in _DANGLING_TITLE_ENDINGS and len(token) > 1]
    bigrams = list(pairwise(content))
    repeated = next((pair for position, pair in enumerate(bigrams) if pair in bigrams[position + 1:]), None)
    if repeated and quote:
        quoted = list(pairwise(
            token for token in re.findall(r"[A-Za-z0-9]+(?:['’][A-Za-z]+)?", normalize_unicode(quote).casefold())
            if token not in _DANGLING_TITLE_ENDINGS and len(token) > 1
        ))
        repeated = None if quoted.count(repeated) > 1 else repeated
    if repeated:
        issues.append(_issue(
            "keyword_stuffed_title", "title",
            f"Title repeats '{' '.join(repeated)}', which reads as two search phrases stuck together.",
            index=index,
        ))
    return issues


def _ends_quote_phrase(title: Any, quote: Any) -> bool:
    """Whether a title's last two words end a phrase of the quote: "... worth fighting for" ends one."""

    words = unicode_words(_fold_marks(title_body(title)), min_length=1)
    flat = _fold_marks(quote)
    tokens = _quote_tokens(flat)
    if len(words) < 2:
        return False
    for index in range(1, len(tokens)):
        if [tokens[index - 1][0], tokens[index][0]] != words[-2:]:
            continue
        if index + 1 == len(tokens) or re.search(r"[.,;:!?…—–-]", flat[tokens[index][2]:tokens[index + 1][1]]):
            return True
    return False


def _has_latin_or_tamil(text: str) -> bool:
    return bool(re.search(r"[A-Za-z\u0B80-\u0BFF]", text))


# ---------------------------------------------------------------------------
# Factual agreement. Word overlap cannot tell "poor camera" from "excellent
# camera", "six hours" from "twenty hours", or "not supported" from
# "supported": each pair shares its words. These local checks read the source
# and the copy for those three contradiction shapes and report each one as a
# critical issue, so a package that reverses the creator's facts is never GREEN.

_NUMBER_WORDS = {
    "zero": 0, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8,
    "nine": 9, "ten": 10, "eleven": 11, "twelve": 12, "thirteen": 13, "fourteen": 14, "fifteen": 15,
    "sixteen": 16, "seventeen": 17, "eighteen": 18, "nineteen": 19, "twenty": 20, "thirty": 30,
    "forty": 40, "fifty": 50, "sixty": 60, "seventy": 70, "eighty": 80, "ninety": 90, "hundred": 100,
}
_TENS_WORDS = {"twenty", "thirty", "forty", "fifty", "sixty", "seventy", "eighty", "ninety"}
# "thirteen million gallons" is 13,000,000 gallons; without these the number
# stopped at "thirteen" and "ninety million" never met "thirteen million".
_MAGNITUDE_WORDS = {"thousand": 1e3, "million": 1e6, "billion": 1e9, "trillion": 1e12}
# Units a number is read with, each mapped to one spelling.
_CLAIM_UNITS = {
    "hour": "hour", "hours": "hour", "hr": "hour", "hrs": "hour",
    "minute": "minute", "minutes": "minute", "min": "minute", "mins": "minute",
    "second": "second", "seconds": "second", "sec": "second", "secs": "second",
    "day": "day", "days": "day", "week": "week", "weeks": "week", "month": "month", "months": "month",
    "year": "year", "years": "year", "percent": "percent", "%": "percent",
    "gb": "gb", "mb": "mb", "tb": "tb", "mp": "mp", "mah": "mah", "watt": "watt", "watts": "watt",
    "km": "km", "kg": "kg", "mm": "mm", "cm": "cm", "inch": "inch", "inches": "inch",
    "fps": "fps", "hz": "hz", "mbps": "mbps", "gbps": "gbps",
    "rupee": "rupee", "rupees": "rupee", "rs": "rupee", "dollar": "dollar", "dollars": "dollar",
    "lakh": "lakh", "lakhs": "lakh", "crore": "crore", "crores": "crore",
    "gallon": "gallon", "gallons": "gallon", "litre": "litre", "litres": "litre", "liter": "litre",
    "liters": "litre", "ml": "ml", "mile": "mile", "miles": "mile", "metre": "metre", "metres": "metre",
    "meter": "metre", "meters": "metre", "foot": "foot", "feet": "foot", "ton": "ton", "tons": "ton",
    "tonne": "ton", "tonnes": "ton", "pound": "pound", "pounds": "pound", "gram": "gram", "grams": "gram",
    "ounce": "ounce", "ounces": "ounce", "degree": "degree", "degrees": "degree", "calorie": "calorie",
    "calories": "calorie", "euro": "euro", "euros": "euro", "mph": "mph", "volt": "volt", "volts": "volt",
    "decade": "decade", "decades": "decade",
}
_CONTRACTIONS = {"can't": ["can", "not"], "cannot": ["can", "not"], "won't": ["will", "not"], "ain't": ["is", "not"]}
# "no X" / "without X" negate the phrase that follows; "not" negates a state
# ("not supported") or, after do/does/did, a verb ("does not support").
_PHRASE_NEGATIONS = {"no", "without", "lacks", "lacking", "lack"}
_NEGATED_VERBS = {
    "support", "supports", "include", "includes", "work", "works", "charge", "charges", "last", "lasts",
    "fit", "fits", "come", "comes", "have", "has", "had", "get", "got", "offer", "offers", "feature", "features",
}
_NEGATABLE_WORDS = {
    "available", "possible", "compatible", "waterproof", "free", "cheap", "ready", "safe", "working", "legal",
    "included", "supported",
}
_NEGATION_ADVERBS = {
    "yet", "even", "fully", "officially", "currently", "really", "very", "quite", "so", "too", "always",
    "actually", "being", "that", "a", "an", "the", "any",
}
_NEGATIVE_QUALITY = {"poor", "bad", "weak", "terrible", "slow", "dim", "worst", "awful", "mediocre", "horrible", "disappointing"}
_POSITIVE_QUALITY = {"excellent", "great", "good", "strong", "fast", "bright", "best", "amazing", "superb", "outstanding", "fantastic", "brilliant"}
_CLAIM_SKIP_WORDS = _NOT_MEANINGFUL | _NEGATION_ADVERBS | {
    "not", "never", "no", "its", "it's", "still", "also", "all", "some", "about", "around", "over", "under",
    "up", "than", "more", "most", "less", "much", "bit", "little", "lot", "truly", "honestly", "just", "only",
    "simply", "there", "here", "they", "them", "their", "he", "she", "his", "her", "me", "him", "us", "do",
}
_CLAIM_TOKEN_RE = re.compile(r"\d+(?:[.,]\d+)*|[^\W\d_]+(?:'[^\W\d_]+)?|%")
# A full stop or a colon between two digits is part of a number ("31.7",
# "11:40"), not the end of a clause: "31.7 years" was read as "7 years".
_CLAIM_CLAUSE_RE = re.compile(r"(?:[^.;:!?\n…]|(?<=\d)[.:](?=\d))+[.;:!?…]?")
# A limit is not a figure: "under three hours" does not contradict "two hours and forty minutes".
_CLAIM_BOUND_WORDS = {"under", "over", "below", "above", "almost", "nearly", "within"}
_CLAIM_BOUND_PAIRS = {("less", "than"), ("more", "than"), ("fewer", "than"), ("at", "least"), ("at", "most"), ("up", "to")}
_CLAIM_CONJUNCTION_RE = re.compile(r"\s(?:but|while|whereas|although|though|however)\s|,\s")


def _claim_clauses(text: Any) -> list[tuple[list[str], bool]]:
    """(tokens, is_question) per clause, contractions expanded ("isn't" -> "is", "not")."""

    folded = normalize_unicode(text).replace("’", "'").casefold()
    clauses: list[tuple[list[str], bool]] = []
    for match in _CLAIM_CLAUSE_RE.finditer(folded):
        chunk = match.group(0)
        question = chunk.rstrip().endswith("?")
        for part in _CLAIM_CONJUNCTION_RE.split(chunk):
            tokens: list[str] = []
            for raw in _CLAIM_TOKEN_RE.findall(part):
                if raw in _CONTRACTIONS:
                    tokens.extend(_CONTRACTIONS[raw])
                elif raw.endswith("n't") and len(raw) > 3:
                    tokens.extend([raw[:-3], "not"])
                else:
                    tokens.append(raw)
            if tokens:
                clauses.append((tokens, question))
    return clauses


def _claim_number(token: str) -> float | None:
    if re.fullmatch(r"\d+(?:[.,]\d+)*", token):
        try:
            return float(token.replace(",", ""))
        except ValueError:  # "1.2.3" is a version, not a number
            return None
    if token in _NUMBER_WORDS:
        return float(_NUMBER_WORDS[token])
    return None


def _is_claim_content(token: str) -> bool:
    return (
        len(token) > 2 and token not in _CLAIM_SKIP_WORDS and token not in _CLAIM_UNITS
        and token not in _NUMBER_WORDS and token not in _MAGNITUDE_WORDS and token not in _NEGATIVE_QUALITY and token not in _POSITIVE_QUALITY
        and _claim_number(token) is None
    )


def _numeric_claims(tokens: list[str], *, skip_limits: bool = False) -> list[tuple[str, float]]:
    """(unit, value) for "six hours", "20 hrs", "6-8 hours" (both ends), "twenty five percent", "13 million gallons"."""

    claims: list[tuple[str, float]] = []
    index, count = 0, len(tokens)
    while index < count:
        values: list[float] = []
        # Only in copy: the source's own "adds up to 140 minutes" is a figure it gives.
        bound = skip_limits and ((tokens[index - 1] in _CLAIM_BOUND_WORDS if index else False) or (
            index >= 2 and (tokens[index - 2], tokens[index - 1]) in _CLAIM_BOUND_PAIRS))
        while index < count:
            value = _claim_number(tokens[index])
            if value is None:
                if tokens[index] in {"to", "and", "or"} and values and index + 1 < count and _claim_number(tokens[index + 1]) is not None:
                    index += 1
                    continue
                break
            index += 1
            if tokens[index - 1] in _TENS_WORDS and index < count and tokens[index] in _NUMBER_WORDS and _NUMBER_WORDS[tokens[index]] < 10:
                value += _NUMBER_WORDS[tokens[index]]
                index += 1
            elif tokens[index - 1] != "hundred" and index < count and tokens[index] == "hundred":
                value *= 100
                index += 1
            while index < count and tokens[index] in _MAGNITUDE_WORDS:
                value *= _MAGNITUDE_WORDS[tokens[index]]
                index += 1
            values.append(value)
        if not values:
            index += 1
            continue
        if index < count and tokens[index] in _CLAIM_UNITS and not bound:
            claims.extend((_CLAIM_UNITS[tokens[index]], value) for value in values)
    return claims


def _same_figure(left: float, right: float) -> bool:
    """Equal, or one is the other rounded: "32 years" and "31.7 years"."""

    return left == right or abs(left - right) <= 0.05 * max(abs(left), abs(right))


def _claim_facts(text: Any, *, skip_limits: bool = False) -> dict[str, Any]:
    """Everything the checks compare: numbers per unit, negated and asserted terms and phrases, quality per noun."""

    numbers: dict[str, set[float]] = {}
    measured: list[tuple[str, float, frozenset[str]]] = []
    negated: dict[str, str] = {}
    asserted: dict[str, str] = {}
    negated_phrases: dict[tuple[str, str], str] = {}
    asserted_phrases: dict[tuple[str, str], str] = {}
    quality: dict[str, dict[str, tuple[str, str]]] = {}
    for tokens, question in _claim_clauses(text):
        about = frozenset(_quality_root(token) for token in tokens if _is_claim_content(token))
        for unit, value in _numeric_claims(tokens, skip_limits=skip_limits):
            numbers.setdefault(unit, set()).add(value)
            # What the figure is about: the other content words of its clause.
            measured.append((unit, value, about))
        negation_span: set[int] = set()
        for index, token in enumerate(tokens):
            if token in {"not", "never"} or token in _PHRASE_NEGATIONS:
                negation_span.update(range(index, min(index + 4, len(tokens))))
        if not question:
            for index, token in enumerate(tokens):
                following = tokens[index + 1:index + 5]
                for stop in ("and", "or", "but", "so"):
                    if stop in following:
                        following = following[:following.index(stop)]
                if token == "not":
                    candidates = [item for item in tokens[index + 1:index + 3] if item not in _NEGATION_ADVERBS]
                    candidate = candidates[0] if candidates else ""
                    auxiliary = tokens[index - 1] if index else ""
                    if candidate in _NEGATED_VERBS or candidate in _NEGATABLE_WORDS or (
                        auxiliary not in {"do", "does", "did"} and len(candidate) > 4
                        and candidate.endswith(("ed", "able", "ible")) and _is_claim_content(candidate)
                    ):
                        negated.setdefault(_quality_root(candidate), candidate)
                    if candidate in _NEGATED_VERBS:
                        following = [item for item in following if item != candidate]
                    else:
                        following = []
                elif token == "never":
                    candidates = [item for item in tokens[index + 1:index + 3] if item not in _NEGATION_ADVERBS]
                    if candidates and (candidates[0] in _NEGATED_VERBS or candidates[0] in _NEGATABLE_WORDS):
                        negated.setdefault(_quality_root(candidates[0]), candidates[0])
                    following = []
                elif token not in _PHRASE_NEGATIONS:
                    continue
                content = [item for item in following if _is_claim_content(item)]
                if len(content) >= 2:
                    negated_phrases.setdefault((_quality_root(content[0]), _quality_root(content[1])), " ".join(content[:2]))
            # Quality adjectives attached to a noun: "excellent camera" (after)
            # or "the camera is poor" (before, within three words).
            for index, token in enumerate(tokens):
                polarity = "positive" if token in _POSITIVE_QUALITY else "negative" if token in _NEGATIVE_QUALITY else ""
                if not polarity or any(item in {"not", "never", "no"} for item in tokens[max(0, index - 2):index]):
                    continue
                after = tokens[index + 1:index + 3]
                if after and _is_claim_content(after[0]):
                    nouns = [item for item in after if _is_claim_content(item)]
                else:
                    nouns = [item for item in tokens[max(0, index - 3):index] if _is_claim_content(item)]
                for noun in nouns:
                    quality.setdefault(_quality_root(noun), {}).setdefault(polarity, (token, noun))
        content_positions = [(index, token) for index, token in enumerate(tokens) if _is_claim_content(token)]
        for position, (index, token) in enumerate(content_positions):
            if index in negation_span:
                continue
            asserted.setdefault(_quality_root(token), token)
            # A phrase in a negated clause ("wireless charging is not
            # supported") is its subject, not a claim that it exists.
            if not negation_span and position + 1 < len(content_positions):
                next_index, next_token = content_positions[position + 1]
                if next_index - index <= 2:
                    asserted_phrases.setdefault((_quality_root(token), _quality_root(next_token)), f"{token} {next_token}")
    return {
        "numbers": numbers, "measured": measured, "negated": negated, "asserted": asserted,
        "negated_phrases": negated_phrases, "asserted_phrases": asserted_phrases, "quality": quality,
    }


def _format_claim_number(value: float) -> str:
    return str(int(value)) if float(value).is_integer() else f"{value:g}"


def factual_contradictions(source: str, title: str, description: str) -> list[dict[str, Any]]:
    """Issues where the title or description states a fact the source denies.

    ``source`` is the script together with the creator's stated facts
    (``factual_claims``): a figure the creator gave there is the creator's own.

    Three deterministic, local checks: a number with a unit that the source
    gives a different value for, about the same thing ("twenty hours of
    battery" against "battery life is six hours"; "1 billion seconds" does not
    contradict "one second at each door"); a term or phrase
    the source negates that the copy asserts, or the reverse ("supported"
    against "not supported", "wireless charging" against "no wireless
    charging"); and a quality adjective on a noun the source describes with
    the opposite polarity ("excellent camera" against "the camera is poor").
    A fact the source states both ways is left alone.
    """

    source_facts = _claim_facts(source)
    issues: list[dict[str, Any]] = []
    for field, text in (("title", title), ("description", description)):
        if not normalize_unicode(text):
            continue
        copy = _claim_facts(text, skip_limits=True)
        messages: list[str] = []
        for unit, value, about in sorted(copy["measured"], key=lambda item: (item[0], item[1])):
            known = source_facts["numbers"].get(unit) or set()
            if not known or any(_same_figure(value, item) for item in known):
                continue
            # Only a figure about the same thing is contradicted: the source's
            # other durations and amounts are about something else.
            rivals = sorted({other for other_unit, other, context in source_facts["measured"]
                             if other_unit == unit and about & context})
            if rivals:
                stated = ", ".join(f"{_format_claim_number(item)} {unit}" for item in rivals)
                messages.append(f'The {field} says "{_format_claim_number(value)} {unit}" where the source says "{stated}".')
        for root, word in copy["asserted"].items():
            if root in source_facts["negated"] and root not in source_facts["asserted"]:
                messages.append(f'The {field} asserts "{word}" where the source says "not {source_facts["negated"][root]}".')
        for pair, phrase in copy["asserted_phrases"].items():
            if pair in source_facts["negated_phrases"] and pair not in source_facts["asserted_phrases"]:
                messages.append(f'The {field} claims "{phrase}" where the source says "no {source_facts["negated_phrases"][pair]}".')
        for root, word in copy["negated"].items():
            if word in _NEGATED_VERBS or word in _NEGATABLE_WORDS:
                if root in source_facts["asserted"] and root not in source_facts["negated"]:
                    messages.append(f'The {field} says "not {word}" where the source says "{source_facts["asserted"][root]}".')
        for pair, phrase in copy["negated_phrases"].items():
            if pair in source_facts["asserted_phrases"] and pair not in source_facts["negated_phrases"]:
                messages.append(f'The {field} says "no {phrase}" where the source says "{source_facts["asserted_phrases"][pair]}".')
        for root, polarities in copy["quality"].items():
            stated = source_facts["quality"].get(root) or {}
            for polarity, (adjective, noun) in polarities.items():
                opposite = "negative" if polarity == "positive" else "positive"
                if opposite in stated and polarity not in stated:
                    messages.append(f'The {field} calls the {noun} "{adjective}" where the source calls it "{stated[opposite][0]}".')
        for message in dict.fromkeys(messages):
            issues.append(_issue("factual_contradiction", field, message))
    return issues
