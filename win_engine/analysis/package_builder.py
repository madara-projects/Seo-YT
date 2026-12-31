"""Create usable title-and-thumbnail choices from validated title variants."""

from __future__ import annotations

import re
from typing import Any

from win_engine.ai_enhancement import find_content_similarity
from win_engine.analysis.generation_quality import candidate_mechanism, is_short_content, title_body
from win_engine.analysis.source_cues import has_short_cue
from win_engine.analysis.text_tokens import normalize_unicode, unicode_words, word_spans

# The gate's deterministic source rules (plan 3.1). This module still loads
# and works without them: no line is then filtered by them, and whether a
# source is hypothetical is read from the brief by a simpler rule below.
try:
    from win_engine.analysis.source_fidelity import fidelity_issues as _fidelity_issues
    from win_engine.analysis.source_fidelity import source_is_hypothetical as _source_is_hypothetical
except Exception:  # the module is missing or broken; never the creator's problem
    _fidelity_issues = None
    _source_is_hypothetical = None
try:
    from win_engine.analysis.source_fidelity import fidelity_findings as _fidelity_findings
except Exception:
    _fidelity_findings = None


def _folded(*words: str) -> list[str]:
    return [normalize_unicode(word).casefold() for word in words]


def _either(words: list[str]) -> str:
    return "|".join(map(re.escape, words))


# Narration about the video itself ("இந்த வீடியோவில்", "इस वीडियो में", "in this
# video") and process words ("walk through") are no search and no thumbnail text.
# "This" or "video" inside a subject is: "यह भी गुजर जाएगा", "वीडियो एडिटिंग".
_THIS_WORDS = _folded("this", "இந்த", "இந்தக்", "इस", "यह", "ये")
_MEDIA_WORDS = _folded("video", "videos", "vlog", "channel")
_MEDIA_STEMS = _folded("வீடியோ", "காணொளி", "காணொலி", "சேனல", "वीडियो", "विडियो", "चैनल")
_HINDI_POSTPOSITIONS = _folded("में", "मे", "को", "के", "की", "का", "पर", "से")
# Matched against words joined by single spaces.
_THIS_VIDEO_RE = re.compile(
    rf"(?<![^ ])(?:{_either(_THIS_WORDS)}) (?:{_either(_MEDIA_WORDS)}|(?:{_either(_MEDIA_STEMS)})[^ ]*)"
    rf"(?: (?:{_either(_HINDI_POSTPOSITIONS)}))?(?![^ ])"
)
_WALK_THROUGH_RE = re.compile(r"\bwalk(?:ing)?\s+(?:you\s+)?through\b")
# "வீடியோவில் வீட்டிலேயே சுலபமாக" is "in this video" with its "this" cut off.
_IN_THE_VIDEO = set(_folded("வீடியோவில்", "வீடியோவுல", "வீடியோல", "காணொளியில்", "காணொலியில்"))
# A tag of these words alone ("#இந்த", "#वीडियो"); "#वीडियोएडिटिंग" is a subject.
_THIS_OR_VIDEO = {*_IN_THE_VIDEO, *_folded("இந்த", "இந்தக்", "इस", "यह", "ये", "வீடியோ", "வீடியோக்கள்",
                                            "காணொளி", "காணொலி", "वीडियो", "वीडियोज", "विडियो")}


def _is_this_video(words: list[str]) -> bool:
    return bool(words) and (
        bool(_THIS_VIDEO_RE.search(" ".join(words)))
        or words[0] in _IN_THE_VIDEO
        or all(word in _THIS_OR_VIDEO for word in words)
    )


def is_filler_phrase(text: Any) -> bool:
    """Whether a tag or thumbnail phrase is narration about the video rather than its subject."""

    words = unicode_words(text, min_length=1)
    return _is_this_video(words) or bool(_WALK_THROUGH_RE.search(" ".join(words)))


def _this_video_positions(words: list[str]) -> set[int]:
    joined = " ".join(words)
    positions: set[int] = set()
    for match in _THIS_VIDEO_RE.finditer(joined):
        first = joined.count(" ", 0, match.start())
        positions.update(range(first, first + match.group(0).count(" ") + 1))
    return positions


_GENERIC_WORDS = {
    "amazing", "best", "crazy", "epic", "life", "movie", "new", "video", "vlog", "wow",
    "today", "update", "watch", "must", "viral", "everything", "things",
}
_CONTEXT_STOPWORDS = {"about", "after", "and", "are", "for", "from", "have", "into", "my", "of", "our", "the", "this", "to", "with", "your"}
# Gate codes for a title that claims something the creator never said. Other
# rejections (a near-duplicate, a missing #shorts) are not misleading.
_MISLEADING_CODES = {
    "relationship_event", "invented_loss_event", "invented_outcome", "invented_evidence",
    "invented_relationship", "invented_causality", "invented_message_content", "unsupported_context",
    "invented_story_detail", "unsupported_action", "invented_timescale", "dropped_number",
    "unsupported_instructional_framing",
    # Gate v3: the source rules and the model review (plan 3.1-3.3).
    "hypothetical_stated_as_fact", "setting_contradicts_source", "number_not_in_source", "restricted_claim",
    "breaking_news_framing", "claim_not_in_source", "contradicts_source", "misleading_framing",
}
# The three of those that only the model review writes (generation_quality._REVIEW_CODES).
_MODEL_REVIEW_CODES = {"claim_not_in_source", "contradicts_source", "misleading_framing"}
SHORTS_INTENT = "Shorts feed"
# Phrases viewers type into search, and the question, tease or first-person
# openings of a title written to be noticed while browsing. YouTube names
# both styles (searchable, intriguing) and ranks neither above the other.
_SEARCH_CUES = re.compile(
    r"\bhow to\b|\btutorial\b|\bguide\b|\breview\b|\brecipe\b|\bexplained\b|\bstep[- ]by[- ]step\b|\btips?\b|"
    r"\bsetup\b|\bchecklist\b|\bvs\.?\b|\bversus\b|\bwhat is\b|\bbest\b.*\bfor\b|\btop \d+\b",
    re.IGNORECASE,
)
_BROWSE_CUES = re.compile(
    r"\?|^(?:i|we|my)\b|\b(?:why|what nobody|truth|secret|hidden|hiding|nobody|no one|mistakes?|wrong|myth|"
    r"finally|never|always|silently|real reason|inside)\b",
    re.IGNORECASE,
)


def package_intent_for_title(title: str, creator_brief: dict[str, Any] | None = None) -> str:
    """The style a title is written in: "Search", "Browse", "Search and browse" or "Shorts feed".

    The writer stage used to label its variants by position (first Search,
    second Browse, third "Existing audience"), so a how-to in second place
    read "Browse". A phrase viewers would type is Search, and so is a title that
    opens with the video's subject in its topic's words; a question, tease or
    first-person story is Browse. A Short is found in the feed, where search
    is minor, so it carries no search-or-browse label.
    """

    brief = creator_brief or {}
    if is_short_content("", brief) or has_short_cue(title):
        return SHORTS_INTENT
    if _SEARCH_CUES.search(title):
        return "Search"
    if _BROWSE_CUES.search(title):
        return "Browse"
    if _opens_with_subject(title, brief):
        return "Search"
    return "Search and browse"


def _opens_with_subject(title: str, brief: dict[str, Any]) -> bool:
    """Whether the title's first meaningful words are the brief's topic words ("Chennai street food...")."""

    topic = set(unicode_words(brief.get("topic")))
    opening = _meaningful_words(title)[:3]
    return len(opening) >= 2 and set(opening) <= topic


def title_gate_status(title: str, gate: dict[str, Any] | None, *, source: str) -> dict[str, Any]:
    """This title's verdict in a quality gate, or not_evaluated when the gate never judged it.

    A v3 gate also says how accuracy was checked (``sections.accuracy``); that
    travels with the verdict so the package can say "not checked" when only
    the rules ran (see ``_misleading_risk_and_basis``).
    """

    key = " ".join(unicode_words(title))
    accuracy = _gate_accuracy(gate)
    extra = {"accuracy": accuracy} if accuracy else {}
    for item in (gate or {}).get("accepted_candidates") or []:
        if isinstance(item, dict) and " ".join(unicode_words(item.get("title"))) == key:
            # The model review can reject a title the rules accepted.
            codes = _accuracy_rejections(gate, title)
            if codes:
                return {"status": "fail", "source": source, "issues": codes, **extra}
            return {"status": "pass", "source": source, **extra}
    for item in (gate or {}).get("rejected_candidates") or []:
        if isinstance(item, dict) and " ".join(unicode_words(item.get("title"))) == key:
            codes = [
                str(reason.get("code") or "quality_failure")
                for reason in item.get("issues") or [] if isinstance(reason, dict)
            ]
            return {"status": "fail", "source": source, "issues": list(dict.fromkeys(codes)), **extra}
    return {"status": "not_evaluated", "source": source}


def _accuracy_section(gate: dict[str, Any] | None) -> dict[str, Any]:
    sections = (gate or {}).get("sections")
    section = sections.get("accuracy") if isinstance(sections, dict) else None
    return section if isinstance(section, dict) else {}


def _gate_accuracy(gate: dict[str, Any] | None) -> dict[str, Any]:
    """How the gate checked accuracy: its status and who checked ("rules", "model")."""

    section = _accuracy_section(gate)
    if not section:
        return {}
    checked_by = section.get("checked_by")
    return {"status": str(section.get("status") or ""),
            "checked_by": [str(item) for item in checked_by] if isinstance(checked_by, list) else []}


def _accuracy_rejections(gate: dict[str, Any] | None, title: str) -> list[str]:
    key = _line_key(title)
    rejected = _accuracy_section(gate).get("rejected")
    return list(dict.fromkeys(
        str(item.get("code") or "misleading_framing") for item in (rejected if isinstance(rejected, list) else [])
        if isinstance(item, dict) and item.get("kind") == "title" and _line_key(item.get("text")) == key
    ))


# What a Short's package says beside its thumbnail text. YouTube: Shorts are
# mostly watched in the feed, where the thumbnail is not shown (guidance
# sheet, section 9), so this line is a minor item for a Short.
SHORTS_THUMBNAIL_NOTE = (
    "A Short's thumbnail is not shown in the Shorts feed, where most Shorts are watched. "
    "This text is seen only where thumbnails appear, such as your channel page and search results."
)
# What a package says when no clean line exists for its title (its
# ``thumbnail_text`` is then "" and its ``thumbnail_source`` "none").
NO_THUMBNAIL_LINE_NOTE = (
    "No thumbnail line is suggested for this title: nothing short and complete could be said without cutting a "
    "sentence. Write your own line, or leave the image without text."
)
# Never shipped. ``fallback_thumbnail_text`` returns it to say "this title has
# no clause that can stand as a line"; callers compare with it.
LAST_RESORT_THUMBNAIL_TEXT = "WATCH THIS"


def build_title_thumbnail_packages(
    title_variants: list[dict[str, Any]],
    creator_brief: dict[str, Any] | None = None,
    competitor_titles: list[str] | None = None,
    validated: bool = False,
    focus_phrases: list[str] | None = None,
    thumbnail_review: dict[str, Any] | None = None,
    writer_lines: dict[str, str] | None = None,
) -> list[dict[str, Any]]:
    """Return only clear, non-duplicated packages a creator can compare.

    ``focus_phrases`` are the video's final subject tags. A tag is never a
    thumbnail line; they only rule out a written line that repeats one.
    A variant's ``quality_gate`` (see ``title_gate_status``) decides its
    approval and misleading-risk labels; ``validated`` only skips this
    module's own checks, so an unjudged title reads "not evaluated".

    ``writer_lines`` is the writer package's ``thumbnail_lines``: the line the
    writer wrote for each title, keyed by title. Each package's
    ``thumbnail_text`` is chosen in this order (plan 8.3): the creator's own
    overlay text (package A only), the writer's line for the title when it is
    a complete thought and passes the source rules, a complete clause of the
    title, nothing. ``thumbnail_source`` says which: "creator_direction",
    "writer", "title" or "none". With "none" the text is "" and
    ``thumbnail_note`` says no line was suggested; a fragment, a bare name, a
    tag or "WATCH THIS" is never shipped.

    The creator's own overlay text (round 3) ALWAYS ships on package A as it
    was written: the creator chose it. When the rules or the review object,
    the line stays and the package carries ``thumbnail_concern`` (``code``,
    ``reason``, ``found_by`` "rules" or "model review", ``contradiction``)
    and a ``thumbnail_note`` that opens by saying so (``creator_line_concern``).

    ``thumbnail_review`` is the model review of plan 3.3 (its ``items``), and
    may also carry the gate's own rejections under ``rejected`` (rows of
    ``sections.accuracy.rejected``; see ``refused_thumbnail_rows``). A line it
    refused is replaced by the next line of that package the review read and
    supported, or by nothing; a title it judged decides that package's
    misleading-risk label.
    """

    brief = creator_brief or {}
    kept: list[tuple[dict[str, Any], str, dict[str, Any]]] = []
    seen: set[str] = set()
    for variant in title_variants:
        title = str(variant.get("title") or "").strip()
        key = title.casefold()
        if not title or key in seen:
            continue
        seen.add(key)
        issues = [] if validated else _quality_issues(title, brief, competitor_titles or [])
        if issues:
            continue
        gate = variant.get("quality_gate") if isinstance(variant.get("quality_gate"), dict) else (
            {"status": "not_evaluated", "source": "none"} if validated
            else {"status": "pass", "source": "package_builder_checks"}
        )
        kept.append((variant, title, gate))
    # Each option gets its own thumbnail text: three options all reading
    # "SAD LOVE QUOTES" gave the creator nothing to choose between.
    lines = _assign_thumbnail_lines([title for _, title, _ in kept], brief, focus_phrases, thumbnail_review,
                                    writer_lines)
    # The model's own verdict on each title. The gate's rows (rules and model
    # alike) already reach a title through its ``quality_gate`` issues.
    rejected_titles = _review_texts(thumbnail_review, "title", rejecting=True, gate_rows=False)
    supported_titles = _review_texts(thumbnail_review, "title", rejecting=False) - rejected_titles
    packages: list[dict[str, Any]] = []
    for (variant, title, gate), line in zip(kept, lines):
        style = _title_style(title)
        # Labelled by what the title does; the variant's own label is positional.
        package_intent = package_intent_for_title(title, brief)
        title_key = _line_key(title)
        model_verdict = ("rejected" if title_key in rejected_titles
                         else "supported" if title_key in supported_titles else "")
        risk, basis = _misleading_risk_and_basis(gate, model_verdict)
        package = {
            "package_id": f"package-{chr(97 + len(packages))}",
            "package": chr(65 + len(packages)),
            "title": title,
            "thumbnail_text": line["text"],
            "thumbnail_source": line["source"],
            "thumbnail_visual": str(brief.get("thumbnail_idea") or _default_visual(brief)).strip(),
            # The creator's own promise, or nothing: a stock line ("A clear,
            # source-faithful look at ...") was a claim nobody had made.
            "viewer_promise": str(brief.get("viewer_promise") or "").strip(),
            "why_click": _why_click(title, brief, package_intent),
            "approach": style,
            "package_intent": package_intent,
            "best_for": _best_for(package_intent),
            "misleading_risk": risk,
            "misleading_risk_basis": basis,
            "quality_status": _quality_status(gate),
            "mechanism": str(variant.get("mechanism") or candidate_mechanism(title)),
            "reason": str(variant.get("reason") or "A distinct packaging option."),
            "discovery_surface": package_intent,
            "evidence_used": variant.get("evidence_used") or {"status": "insufficient_evidence"},
            "tradeoffs": variant.get("tradeoffs") or ["Generated suggestion; publishing outcome is not guaranteed."],
            "quality_gate": gate,
            "provenance": "generated_suggestion",
        }
        if line.get("replaced"):
            # The line the review rejected, so the change can be shown.
            package["thumbnail_text_replaced"] = line["replaced"]
        notes = [NO_THUMBNAIL_LINE_NOTE] if line["source"] == "none" else []
        if isinstance(line.get("concern"), dict):
            # The creator's own line, kept as written; what the check said about it comes first.
            package["thumbnail_concern"] = dict(line["concern"])
            notes.insert(0, creator_concern_sentence(line["concern"]))
        if package_intent == SHORTS_INTENT:
            notes.append(SHORTS_THUMBNAIL_NOTE)
        if notes:
            package["thumbnail_note"] = " ".join(notes)
        packages.append(package)
    return packages[:8]


def _quality_status(gate: dict[str, Any]) -> str:
    status = gate.get("status")
    return "approved" if status == "pass" else "rejected" if status == "fail" else "not evaluated"


def _misleading_risk_and_basis(gate: dict[str, Any], model_verdict: str = "") -> tuple[str, str]:
    """("high" | "low" | "not checked", what that rests on).

    "low" used to mean only that the title passed the rules, and the rules do
    not read meaning: five titles that contradicted their script all passed.
    It is now said only when the model review read this title against the
    source and supported it. A title only the rules saw is "not checked".
    """

    status = gate.get("status")
    accuracy = gate.get("accuracy") if isinstance(gate.get("accuracy"), dict) else {}
    by_model = "model" in (accuracy.get("checked_by") or [])
    # Who found the fault is named, not who was asked: a title the rules
    # refused ("...After Dark", setting_contradicts_source) was never shown to
    # the model, so its basis is "rules" even in a package the model reviewed.
    faults = _MISLEADING_CODES & set(gate.get("issues") or []) if status == "fail" else set()
    found_by_model = model_verdict == "rejected" or bool(faults & _MODEL_REVIEW_CODES)
    found_by_rules = bool(faults - _MODEL_REVIEW_CODES)
    if found_by_model or found_by_rules:
        return "high", ("rules and model review" if found_by_model and found_by_rules
                        else "model review" if found_by_model else "rules")
    if model_verdict == "supported" or (by_model and status in {"pass", "fail"}):
        return "low", "rules and model review" if status in {"pass", "fail"} else "model review"
    if status in {"pass", "fail"}:
        return "not checked", "rules only; the meaning was not reviewed against the script"
    return "not checked", "no check ran"


def _quality_issues(title: str, brief: dict[str, Any], competitor_titles: list[str]) -> list[str]:
    issues: list[str] = []
    # YouTube's own limit is the only length rule: a 28-70 character band
    # used to drop a whole-quote title (82 characters) from the options.
    if len(title) > 100:
        issues.append("title is longer than YouTube's 100 characters")
    lowered = title.lower()
    if any(term in lowered for term in ("guaranteed", "100%", "secret trick", "get rich quick", "you won't believe")):
        issues.append("misleading claim")
    title_words = _meaningful_words(title)
    if len(title_words) < 3 or all(word in _GENERIC_WORDS for word in title_words):
        issues.append("title is too vague")
    context_words = _meaningful_words(" ".join(str(brief.get(field) or "") for field in ("content", "unique_angle", "viewer_promise", "proof")))
    if context_words and not set(title_words).intersection(context_words):
        issues.append("title is not connected to the video brief")
    if any(find_content_similarity(title, competitor) >= 0.78 for competitor in competitor_titles if competitor):
        issues.append("title is too similar to a competitor")
    return issues


def _meaningful_words(value: str) -> list[str]:
    return [word for word in unicode_words(value) if len(word) >= 3 and word not in _CONTEXT_STOPWORDS]


# Words a thumbnail phrase may contain but must not start or end with: a
# preposition, pronoun, auxiliary or negation leaves "LOVE QUOTES WHEN IT".
_EDGE_WORDS = {
    "of", "in", "on", "at", "for", "with", "and", "or", "but", "to", "from", "by", "than", "that", "is", "are",
    "was", "were", "be", "been", "being", "it", "its", "when", "what", "which", "who", "about", "can", "cannot",
    "can't", "never", "not", "so", "very", "more", "most", "there", "this", "these", "those", "them", "they",
    # Adverbs and pronouns that leave a phrase hanging ("YOURSELF WHEN THEY ALREADY").
    "already", "still", "just", "even", "only", "ever", "anyone", "someone", "everyone", "where", "while", "if",
    "how", "my", "your", "you", "me", "we", "us", "i", "he", "she", "him", "her", "our", "their",
    "have", "has", "had", "do", "does", "did", "will", "would", "could", "should", "may", "might", "must",
    # A comparison or a direction needs what follows: "EVERYWHERE ELSE FEELS
    # LIKE", "CARRYING THIS ONE INTO" were live thumbnail lines. "Own" needs
    # its noun and its owner: "OWN FRIENDS", "UNSEEN BY YOUR OWN".
    "like", "as", "else", "into", "onto", "upon", "own",
}
# Words a line may open with but never end on: the verb, negation or
# conjunction still waits for its object ("KNOWING YOU DON'T TRULY", "FEEL
# LIKE", "BEFORE YOU KNEW I'D" were live thumbnail lines). "DON'T CARRY IT"
# and "FEEL SEEN" open with them and are complete.
_TRAILING_EDGE_WORDS = {
    "truly", "really", "actually", "suddenly", "literally", "almost", "simply", "because", "until", "unless", "although", "whether", "every", "each", "some", "any",
    "before", "after", "since", "without", "toward", "towards", "against", "between", "during", "within",
    "feel", "feels", "felt", "knowing", "get", "gets", "keep", "keeps", "let", "lets", "make", "makes",
    "don't", "doesn't", "didn't", "won't", "wouldn't", "couldn't", "shouldn't", "isn't", "aren't", "wasn't",
    "weren't", "haven't", "hasn't", "hadn't", "ain't", "mustn't", "dont", "doesnt", "didnt", "cant", "wont",
    "i'm", "i'd", "i'll", "i've", "you're", "you'd", "you'll", "you've", "we're", "we'd", "we'll", "we've",
    "they're", "they'd", "they'll", "they've", "he's", "she's", "he'd", "she'd", "it's", "that's", "there's",
    "no", "nobody", "nothing", "nowhere", "none", "neither", "nor",
}
# A negation scopes over the words after it. A line that starts just after
# one says the opposite ("SAID GOODBYE" from "who never said goodbye"), so it
# is dropped; the line may start with the negation instead ("NEVER SAID
# GOODBYE", "CAN'T HEAL"), as long as a word that carries meaning follows it.
_NEGATIONS = {
    "never", "not", "no", "nobody", "nothing", "nowhere", "none", "neither", "nor", "cannot", "can't", "cant",
    "don't", "doesn't", "didn't", "won't", "wouldn't", "couldn't", "shouldn't", "isn't", "aren't", "wasn't",
    "weren't", "haven't", "hasn't", "hadn't", "ain't", "mustn't", "dont", "doesnt", "didnt", "wont",
}


def _negation(word: str) -> bool:
    folded = word.casefold().replace("’", "'")
    return folded in _NEGATIONS or folded.endswith("n't")


def _ends_badly(word: str) -> bool:
    folded = word.casefold().replace("’", "'")
    return folded in _EDGE_WORDS or folded in _TRAILING_EDGE_WORDS or _negation(folded)


# Words that join two phrases ("talking TO people WHO refuse"): inside a
# thumbnail line they make it a sentence fragment; a pronoun ("made up THEIR
# minds") does not.
_GLUE_WORDS = {
    "of", "in", "on", "at", "for", "with", "and", "or", "but", "to", "from", "by", "than", "that", "when",
    "what", "which", "who", "about", "so", "where", "while", "if", "because",
}


# Punctuation that ends a thought or a clause inside a title ("Life doesn't
# get easier. You just get quieter", "Have you ever gone quiet, and nobody
# asked why?", "यह भी गुजर जाएगा | राजा और फकीर की कहानी").
_SENTENCE_BREAK_RE = re.compile(r"[.!?;|…]|[,:]\s|\s[-–—]\s|[–—]")


def _title_words(title: str, ignored: set[str], *, min_length: int = 2) -> tuple[list[str], list[int]]:
    """The title's words as unicode_words reads them, less ``ignored``, with the sentence each is in."""

    text = normalize_unicode(title)
    words: list[str] = []
    sentences: list[int] = []
    sentence, previous_end = 0, 0
    for word, start, end in _number_spans(text):
        if words and _SENTENCE_BREAK_RE.search(text[previous_end:start]):
            sentence += 1
        previous_end = end
        if len(word.replace("_", "")) < min_length or word in ignored:
            continue
        words.append(word)
        sentences.append(sentence)
    return words, sentences


def _stem(word: str) -> str:
    folded = word.casefold()
    for suffix in ("ing", "ed", "es", "s"):
        if folded.endswith(suffix) and len(folded) - len(suffix) >= 3:
            folded = folded[: -len(suffix)]
            break
    return folded.rstrip("e")


def _fold(word: Any) -> str:
    return str(word or "").casefold().replace("’", "'")


def _bare(word: Any) -> str:
    """A word as it is compared: folded, without a possessive ("York's" is "york")."""

    folded = _fold(word).strip("'")
    return folded[:-2] if folded.endswith("'s") else folded


_ARTICLES = {"the", "a", "an"}


def _is_function_word(word: str) -> bool:
    folded = _fold(word)
    return (folded in _EDGE_WORDS or folded in _GLUE_WORDS or folded in _TRAILING_EDGE_WORDS
            or folded in _ARTICLES or folded in _CONTEXT_STOPWORDS or _negation(folded))


def content_stems(text: Any) -> set[str]:
    """The stems of the words of ``text`` that carry meaning ("flooding" and "flood" are one)."""

    return {
        _stem(_bare(word)) for word in unicode_words(text)
        if _bare(word) and not _is_function_word(_bare(word))
    }


def opening_sentence(text: Any, *, max_words: int = 40) -> str:
    """The first sentence of a script: the premise a viewer hears first."""

    flat = " ".join(normalize_unicode(text).split())
    match = re.search(r"(?<=[.!?।])\s", flat)
    return " ".join((flat[:match.start()] if match else flat).split()[:max_words])


# Punctuation around a word in running text.
_TOKEN_EDGES = " \t\"'“”‘’()[]{}<>,.!?;:…—–-*#/"
_SOURCE_SENTENCE_RE = re.compile(r"(?<=[.!?:;।])\s+|\n+")
# A common noun that completes a place name ("New York City", "Marina Beach").
_PLACE_NOUNS = {
    "city", "town", "village", "state", "country", "county", "beach", "island", "river", "lake", "mountain",
    "mountains", "street", "road", "avenue", "bridge", "park", "bay", "coast", "district", "province", "airport",
}


def source_name_words(*texts: Any) -> set[str]:
    """Words the source writes as names: capitalised inside a sentence ("Chennai", "New York's", "NYC").

    A capital at the start of a sentence says nothing, so a first word counts
    only when a capitalised word follows it ("Marina Beach turns white") and
    the source never writes it in lower case. Text with no lower-case letters
    says nothing either.
    """

    names: set[str] = set()
    lowercase: set[str] = set()
    sentence_openers: set[str] = set()
    for text in texts:
        flat = normalize_unicode(text)
        if not flat or not any(char.islower() for char in flat):
            continue
        for sentence in _SOURCE_SENTENCE_RE.split(flat):
            run: list[tuple[int, str]] = []

            def close() -> None:
                if run and run[0][0] > 0:
                    names.update(word for _, word in run)
                elif len(run) >= 2:
                    names.update(word for _, word in run[1:])
                    sentence_openers.add(run[0][1])
                run.clear()

            for index, raw in enumerate(sentence.split()):
                core = raw.strip(_TOKEN_EDGES)
                bare = _bare(core)
                first = core[:1]
                is_name = (first.isalpha() and first.isupper() and len(bare) >= 2
                           and not _fold(core).startswith("i'"))
                if is_name:
                    run.append((index, bare))
                else:
                    if first.islower():
                        lowercase.add(bare)
                    close()
                # A comma or bracket after the word ends the name.
                if raw.rstrip("\"'”’") != raw.rstrip("\"'”’,;:)]"):
                    close()
            close()
    names |= {word for word in sentence_openers if word not in lowercase}
    return {word for word in names if not _is_function_word(word)}


def _is_sentence_case(title: str) -> bool:
    """Whether the title's capitals mean something: a Title Case Title Capitalises Every Word."""

    return any(
        token[:1].islower() and len(token) >= 4 and not _is_function_word(token)
        for token in (raw.strip(_TOKEN_EDGES) for raw in normalize_unicode(title).split())
    )


def _name_words(title: str, brief: dict[str, Any]) -> set[str]:
    texts = [brief.get(field) for field in ("content", "unique_angle", "viewer_promise", "factual_claims", "proof")]
    if _is_sentence_case(title):
        texts.append(title)
    return source_name_words(*texts)


def _is_bare_name(line: str, names: set[str]) -> bool:
    """Whether a line only names a place or a thing ("NEW YORK CITY", "GTA 6") and says nothing about it.

    A question word in front does not change that: "WHY SANTA", "WHY NEW YORK CITY".
    """

    words = [_bare(word) for word in unicode_words(line, min_length=1)]
    if len(words) > 1 and words[0] in _QUESTION_OPENERS:
        words = words[1:]
    meaningful = [word for word in words if word not in _ARTICLES and word not in _GLUE_WORDS and not word.isdigit()]
    return bool(names) and bool(meaningful) and any(word in names for word in meaningful) and all(
        word in names or word in _PLACE_NOUNS for word in meaningful
    )


# A title or script that opens this way describes something that did not happen.
_HYPOTHETICAL_OPENERS = (
    ("what", "would", "happen", "if"), ("what", "happens", "if"), ("what", "if"), ("imagine", "if"),
    ("imagine",), ("suppose",), ("if",),
)
_HYPOTHETICAL_OPEN_RE = re.compile(
    r"^\W*(?:what\s+would\s+happen\s+if|what\s+happens\s+if|what\s+if|imagine|suppose|if)\b", re.IGNORECASE)
_MODALS = {"could", "would", "might"}
# Used only while the gate's own reading of the source is not importable.
_HYPOTHETICAL_SOURCE_RE = re.compile(
    r"\b(?:imaginary|hypothetical|fictional|thought\s+experiment|what\s+if|imagine|not\s+real|"
    r"never\s+(?:really\s+|actually\s+)?(?:happened|snowed))\b",
    re.IGNORECASE,
)
_HYPOTHETICAL_SCRIPT_RE = re.compile(
    r"^\W*(?:what\s+if|imagine|suppose|if\s+(?:every|all|the|we|humans?|people|everyone|nobody)\b[^.!?]*"
    r"\b(?:vanished|disappeared|stopped|were|was|had)\b)",
    re.IGNORECASE,
)


def _source_reads_hypothetical(brief: dict[str, Any]) -> bool:
    script = normalize_unicode(brief.get("content"))
    if _source_is_hypothetical is not None:
        try:
            return bool(_source_is_hypothetical(script, brief))
        except Exception:
            pass
    notes = " ".join(str(brief.get(field) or "") for field in ("claim_restrictions", "unique_angle", "viewer_promise"))
    return bool(_HYPOTHETICAL_SOURCE_RE.search(notes) or _HYPOTHETICAL_SCRIPT_RE.match(script))


def _keeps_hypothetical(line: str) -> bool:
    """Whether a line still says "what if" or "could", so it does not read as a report."""

    words = [_bare(word) for word in unicode_words(line, min_length=1)]
    return bool(_HYPOTHETICAL_OPEN_RE.match(line)) or any(word in _MODALS or word in {"if", "imagine"} for word in words)


def _line_is_faithful(line: str, brief: dict[str, Any]) -> bool:
    """False when the gate's source rules reject this line for this script; True when they cannot be asked."""

    script = normalize_unicode(brief.get("content"))
    if _fidelity_issues is None or not script:
        return True
    try:
        return not _fidelity_issues(line, script=script, brief=brief, kind="thumbnail")
    except Exception:
        return True


# A question word needs its answer's subject and verb: "WHY SANTA" was a live line.
_QUESTION_OPENERS = {"why", "how", "what", "when", "where", "who", "which"}
# Verbs that need an object: "DIDN'T LOSE" was a live line; "CAN'T HEAL" is complete.
_OBJECT_VERBS = {
    "lose", "loses", "need", "needs", "want", "wants", "find", "finds", "take", "takes", "give", "gives",
    "bring", "brings", "put", "puts", "tell", "tells", "owe", "owes", "deserve", "deserves", "choose", "chooses",
    "believe", "believes",
}

_OBJECT_PRONOUNS = {"them", "him", "her", "you", "me", "us", "it"}


# ---- is this line a complete thought? ---------------------------------------
# The word lists are English. A line in another script is only counted (two
# words at least); its grammar is not read.
_PREPOSITIONS = {
    "of", "in", "on", "at", "for", "with", "to", "from", "by", "than", "into", "onto", "upon", "about", "as",
    "like", "over", "under", "through", "across", "behind", "beside", "between", "during", "within", "without",
    "toward", "towards", "against", "before", "after", "since", "until", "near", "inside", "outside", "around",
    "along", "above", "below",
}
# The prepositions a line never opens with: "OF HABIT", "TO ASK TWICE", "ON A
# SUNNY DAY" are the tail of somebody else's sentence. "BEFORE THE DOORS
# OPEN" and "WITHOUT A SOUND" open with one and are whole.
_NO_START_PREPOSITIONS = {
    "of", "in", "on", "at", "for", "with", "to", "from", "by", "than", "into", "onto", "upon", "about", "as",
}
_CONJUNCTIONS = {
    "and", "or", "but", "so", "because", "that", "which", "while", "when", "where", "if", "though", "although",
    "unless", "whether", "than", "nor", "yet", "who",
}
_NO_START_CONJUNCTIONS = {
    "and", "or", "but", "so", "because", "that", "which", "than", "nor", "yet", "though", "although", "unless",
    "whether",
}
_SUBJECT_PRONOUNS = {
    "i", "you", "we", "they", "he", "she", "it", "who", "nobody", "everybody", "everyone", "someone", "somebody",
    "anyone", "anybody", "nothing", "everything", "something",
}
# Pronouns that are only ever a subject: a line cannot stop on one.
_SUBJECT_ONLY = {"i", "we", "they", "he", "she"}
_END_PRONOUNS = _OBJECT_PRONOUNS | {
    "yourself", "myself", "himself", "herself", "itself", "ourselves", "themselves", "anyone", "someone",
    "everyone", "nobody", "nothing", "none", "everything", "something", "anything",
}
_POSSESSIVES = {"my", "your", "our", "their", "its", "his", "her"}
_FINITE_AUXILIARIES = {
    "is", "are", "was", "were", "am", "do", "does", "did", "has", "have", "had", "will", "would", "could",
    "should", "can", "may", "might", "must", "cannot",
}
_BE_FORMS = {"is", "are", "was", "were", "am", "be", "been", "being"}
_PRONOUN_CONTRACTIONS = {"it's", "he's", "she's", "that's", "there's", "what's", "who's", "here's", "let's"}
# Adverbs that may stand between a subject and its verb ("they NEVER get", "he'd STILL be").
_MID_ADVERBS = {
    "still", "just", "never", "ever", "always", "really", "already", "almost", "actually", "also", "even", "only",
    "finally", "suddenly", "slowly", "barely", "now", "then", "not", "no", "longer",
}
# Small words that carry a line's meaning, so a label is not all there is to
# it: "SANTA, STILL LATE" says something "TELEPORTING SANTA" does not.
_MEANING_ADVERBS = {
    "still", "never", "always", "again", "already", "almost", "finally", "anymore", "forever", "twice", "once",
    "late", "early", "too", "alone", "gone", "here", "nowhere", "everywhere",
}
# Words that only hold a sentence together. A line needs two words that are
# not these: "YOU'RE GOOD" has one.
_LINE_FUNCTION_WORDS = (
    _ARTICLES | _PREPOSITIONS | _CONJUNCTIONS | _SUBJECT_PRONOUNS | _OBJECT_PRONOUNS | _POSSESSIVES
    | _FINITE_AUXILIARIES | _BE_FORMS | _PRONOUN_CONTRACTIONS | _QUESTION_OPENERS
    | {"this", "that", "these", "those", "there", "very", "so", "just", "even", "only", "really", "ever", "such",
       "yourself", "myself", "himself", "herself", "itself", "ourselves", "themselves", "them", "us", "me"}
) - {"nobody", "nothing"}
_PARTICLES = {"out", "down", "up", "off", "away", "apart", "back", "over", "in", "on"}
# "-ed" words that are no verb.
_ED_NOT_VERBS = {
    "need", "seed", "feed", "weed", "deed", "reed", "shed", "sled", "speed", "breed", "indeed", "hundred",
    "sacred", "naked", "wicked", "beloved", "red", "bed", "wed", "embed", "exceed", "proceed", "succeed",
}
_IRREGULAR_PAST = {
    "came", "went", "fell", "froze", "broke", "ran", "rose", "sank", "grew", "got", "lost", "won", "stood", "left",
    "took", "gave", "made", "knew", "saw", "flew", "blew", "began", "became", "met", "kept", "held", "told", "felt",
    "slept", "spoke", "woke", "hit", "shut", "said", "found", "thought", "brought", "bought", "caught", "taught",
    "sold", "built", "sent", "spent", "paid", "meant", "heard", "wrote", "drove", "rode", "ate", "drank", "sang",
    "swam", "threw", "wore", "tore", "chose", "forgot", "forgave", "hid", "hung", "led", "lit", "shot", "stole",
    "struck", "stuck", "swept", "wept", "bled", "fed", "fled", "dug", "drew", "fought", "laid", "lay", "sat",
    "set", "put", "cut", "let", "quit", "burst", "ran", "shook", "shrank", "stung", "swore", "understood",
}
_VERB_BASES = {
    "stop", "keep", "make", "take", "need", "hurt", "feel", "happen", "mean", "fail", "seep", "remove", "start",
    "begin", "turn", "become", "come", "go", "stay", "leave", "ask", "answer", "say", "tell", "know", "think",
    "want", "try", "find", "lose", "give", "look", "seem", "live", "die", "fall", "rise", "grow", "break", "run",
    "walk", "wait", "watch", "see", "hear", "call", "hold", "bring", "carry", "send", "pay", "cost", "last",
    "change", "move", "open", "close", "shut", "kill", "save", "win", "miss", "love", "hate", "forget", "remember",
    "learn", "teach", "show", "hide", "vanish", "disappear", "flood", "freeze", "melt", "burn", "snow", "rain",
    "get", "let", "put", "set", "cut", "hit", "work", "play", "help", "use", "stand", "sit", "sleep", "wake",
    "eat", "drink", "read", "write", "speak", "talk", "laugh", "cry", "smile", "pretend", "hope", "wish",
    "believe", "matter", "exist", "survive", "end", "pull", "push", "drop", "pick", "build", "fix", "heal", "fade",
    "shine", "sound", "taste", "smell", "weigh", "reach", "cross", "land", "fly", "drive", "ride", "swim", "sink",
    "float", "collect", "flow", "spin", "explode", "collapse", "shrink", "expand", "teleport", "deliver", "visit",
    "listen", "seal", "stick", "understand", "refuse", "decide", "belong", "fit", "heal", "notice", "explain",
    "ring", "knock", "arrive", "return", "follow", "lead", "meet", "pass", "add", "count", "cover", "fill",
    "travel", "appear", "notice", "search", "pump", "choose", "deserve", "owe", "outgrow", "forgive", "trust",
}


def _third_person(base: str) -> str:
    if base.endswith(("s", "sh", "ch", "x", "o")):
        return base + "es"
    if base.endswith("y") and base[-2:-1] not in "aeiou":
        return base[:-1] + "ies"
    return base + "s"


_VERB_S_FORMS = {_third_person(base) for base in _VERB_BASES} - {"pumps"}
_PLURAL_SUBJECTS = {"people", "children", "men", "women", "humans"}
# Words a line may not stop on, beside the small words (_ends_badly): the
# verb or participle still waits for what it acts on. "IMAGINE A SNOWMAN
# LEFT" and "MAKING TWO CUPS OUT" were live lines.
_LEFT_AFTER = _SUBJECT_PRONOUNS | _MID_ADVERBS | _BE_FORMS | {
    "none", "one", "anyone", "all", "much", "little", "what's", "turn", "turned", "turns", "days", "hours",
    "minutes", "seconds", "years", "months", "weeks", "time", "day", "hour", "minute", "second", "year",
}
_OUT_AFTER = {
    "find", "finds", "found", "sold", "watch", "ran", "run", "runs", "burned", "burnt", "burn", "worked", "work",
    "works", "figure", "figured", "miss", "missed", "missing", "walked", "moved", "stand", "stands", "stood",
    "worn", "wore", "left", "locked", "freaked", "get", "got", "went", "go", "goes", "came", "come", "comes",
    "reach", "reached", "called", "call", "speak", "spoke", "check", "died", "dies", "fell", "fall", "falls",
    "broke", "break", "breaks", "blacked", "time", "way", "lights", "power", "school's",
}
# A clause cut off before one of these loses the condition that makes it true.
_CONDITIONS = {
    "because", "if", "unless", "until", "although", "though", "whether", "than", "who", "which", "that",
}
_AT_COMPLEMENTS = {"good", "bad", "better", "best", "worse", "great", "terrible", "looking", "staring", "angry", "mad"}
_STRONG_BREAK_RE = re.compile(r"[.!?;|…]+")


def _number_spans(text: str) -> list[tuple[str, int, int]]:
    """word_spans, with a number kept whole: "1,500", "4.2", "3,000".

    Read apart, "Why 1,500 people died" gave the line "500 PEOPLE DIED" and
    "4.2 years" gave "2 YEARS": numbers nobody had written.
    """

    spans: list[tuple[str, int, int]] = []
    for word, start, end in word_spans(text):
        if spans:
            previous, previous_start, previous_end = spans[-1]
            separator = text[previous_end:start]
            if (word[:1].isdigit() and re.fullmatch(r"\d[\d.,]*", previous) and (
                    separator == "." or (separator == "," and re.match(r"\d{2,3}(?!\d)", word)))):
                spans[-1] = (text[previous_start:end].casefold(), previous_start, end)
                continue
        spans.append((word, start, end))
    return spans


def _line_words(line: Any) -> list[str]:
    """A line's words as they are compared: folded, a number kept whole, a possessive kept on its word."""

    return [_fold(word) for word, _, _ in _number_spans(normalize_unicode(line))]


def _line_sentences(line: Any) -> list[list[str]]:
    """The sentences of a line ("NO HUMANS. NO PUMPS." is two); a comma does not end one."""

    text = normalize_unicode(line)
    sentences: list[list[str]] = [[]]
    previous_end = 0
    for word, start, end in _number_spans(text):
        if sentences[-1] and _STRONG_BREAK_RE.search(text[previous_end:start]):
            sentences.append([])
        sentences[-1].append(_fold(word))
        previous_end = end
    return [sentence for sentence in sentences if sentence]


def _is_number(word: str) -> bool:
    return word[:1].isdigit()


def _regular_past(word: str) -> bool:
    return len(word) >= 4 and word.endswith("ed") and word not in _ED_NOT_VERBS


def _pronoun_contraction(word: str) -> bool:
    return word in _PRONOUN_CONTRACTIONS or word.endswith(("'m", "'re", "'ve", "'ll", "'d"))


def _is_determiner(word: str) -> bool:
    return word in _ARTICLES or word in _POSSESSIVES or word in _PREPOSITIONS or _is_number(word) or word in {
        "this", "that", "these", "those", "every", "each", "some", "any", "no", "two", "three", "four", "five"}


def _takes_an_order(following: str) -> bool:
    """Whether the word after a line's first word shows that word is a command: "STOP explaining", "LET it go".

    "LOVE quotes" and "SNOW in Chennai" open with a noun that is also a verb.
    """

    return bool(following) and (
        following in _ARTICLES or following in _POSSESSIVES or following in _END_PRONOUNS
        or following in {"up", "down", "out", "back", "away", "off", "at", "to"} or following.endswith("ing"))


def _verb_positions(words: list[str]) -> list[int]:
    """Where a line has a verb with a tense: "it SNOWED", "Santa WOULD", "friend STOPS", "STOP explaining".

    A participle or an "-ing" form is none ("MAKING TWO CUPS", "a FLOODED
    station"), and neither is the verb of "to ask".
    """

    found: list[int] = []
    for index, word in enumerate(words):
        previous = words[index - 1] if index else ""
        if word in _FINITE_AUXILIARIES or _pronoun_contraction(word) or word.endswith("n't"):
            found.append(index)
        elif previous == "to":
            continue
        elif (word in _IRREGULAR_PAST or _regular_past(word)) and not (previous in _ARTICLES or previous in _POSSESSIVES):
            found.append(index)
        elif word in _VERB_S_FORMS and index and not _is_determiner(previous):
            found.append(index)
        elif word in _VERB_BASES and (
                (index == 0 and _takes_an_order(words[1] if len(words) > 1 else ""))
                or previous in _SUBJECT_PRONOUNS or previous in _PLURAL_SUBJECTS
                or (previous in _MID_ADVERBS and index >= 2 and (
                    words[index - 2] in _SUBJECT_PRONOUNS or words[index - 2] in _PLURAL_SUBJECTS
                    # "the PUMPS never STOP": a plural noun, an adverb, its verb.
                    or (len(words[index - 2]) > 3 and words[index - 2].endswith("s")
                        and not words[index - 2].endswith(("ss", "'s"))
                        and words[index - 2] not in _LINE_FUNCTION_WORDS and not _is_determiner(words[index - 2])
                        and words[index - 2] not in _VERB_S_FORMS and words[index - 2] not in _MID_ADVERBS)))
                or (previous.endswith("s") and previous not in _LINE_FUNCTION_WORDS and not _is_determiner(previous)
                    and index >= 1 and previous not in _VERB_S_FORMS)):
            found.append(index)
        elif (previous in _SUBJECT_PRONOUNS and word not in _LINE_FUNCTION_WORDS and not _negation(word)
              and word not in _MID_ADVERBS and not word.endswith("ing")):
            # "it SNOWED", "nobody CAME": whatever follows the subject is its verb.
            found.append(index)
    return found


def _has_verb(words: list[str]) -> bool:
    return bool(_verb_positions(words))


def _content_count(words: list[str]) -> int:
    """How many words of a line carry meaning; an opening "what if" or "why" counts as one."""

    count, start = 0, 0
    opener = next((item for item in _HYPOTHETICAL_OPENERS if tuple(words[:len(item)]) == item), None)
    if opener:
        count, start = 1, len(opener)
    elif words and words[0] in _QUESTION_OPENERS:
        count, start = 1, 1
    for word in words[start:]:
        if _negation(word) or word in {"nobody", "nothing", "none", "no", "nowhere"}:
            count += 1
        elif _is_number(word) or (word not in _LINE_FUNCTION_WORDS and not _pronoun_contraction(word)):
            count += 1
    return count


def _starts_badly(sentence: list[str], *, asks: bool) -> bool:
    """Whether a line's sentence opens on a word that belongs to the sentence it was cut from."""

    first = sentence[0]
    opener = next((item for item in _HYPOTHETICAL_OPENERS if tuple(sentence[:len(item)]) == item), None)
    if opener:
        rest = sentence[len(opener):]
        if opener == ("imagine",):
            # "IMAGINE SNOW HERE" and "IMAGINE A NIGHT WITHOUT STARS" say what to imagine; "IMAGINE
            # A DECEMBER NIGHT" only names a thing and waits for the rest of its sentence.
            names_a_thing = bool(rest) and rest[0] in _ARTICLES and not _has_verb(rest) and not any(
                word in _PREPOSITIONS or word in _MEANING_ADVERBS or _negation(word) or _is_number(word)
                for word in rest[1:])
            return len(sentence) < 3 or names_a_thing
        # "WHAT IF A DECEMBER NIGHT": the opening of a title with its verb missing.
        return len(rest) < 2 or not _has_verb(rest)
    if first in _QUESTION_OPENERS:
        return len(sentence) < 3 or not (asks or _has_verb(sentence[1:]))
    if first in _ARTICLES:
        # "THE CUPBOARD IS EMPTY" is a sentence; "A CARROT IN THE SAND" and "THE SUBWAY" only name a thing.
        return not _has_verb(sentence)
    if first in _NO_START_PREPOSITIONS or first in _NO_START_CONJUNCTIONS:
        return True
    if first in {"never", "ever", "still", "just"} and len(sentence) > 2 and sentence[1] in {"get", "gets"} \
            and sentence[2] == "to":
        # "NEVER GET TO ASK": whoever never gets to was left behind.
        return True
    if first in _FINITE_AUXILIARIES or first == "been":
        # "IS THIS REAL?" asks; "WOULD STILL BE LATE" lost its subject.
        return not asks
    return first in {"gets", "keeps", "makes", "lets", "feels", "else", "own"}


def _stops_badly(sentence: list[str], *, asks: bool = False) -> bool:
    """Whether a line's sentence stops on a word that still waits for another."""

    last = sentence[-1]
    before = sentence[-2] if len(sentence) > 1 else ""
    if (asks and len(sentence) >= 4 and sentence[0] in {"who", "what", "which", "where"}
            and last in {"for", "from", "to", "with", "about", "at", "of", "in", "on"}
            and before not in _ARTICLES and before not in _PREPOSITIONS and before not in _CONJUNCTIONS
            and before not in _POSSESSIVES and _has_verb(sentence[1:-1])):
        # "WHO IS THE SECOND CUP FOR?": the question word is what the preposition waits for.
        return False
    if last in _END_PRONOUNS and last not in _SUBJECT_ONLY:
        # "STOPPED LOOKING FOR ME", "DIDN'T LOSE THEM"; not "YOURSELF WHEN IT".
        return not before or (before in _LINE_FUNCTION_WORDS and before not in _PREPOSITIONS
                              and not _negation(before)) or before in _CONJUNCTIONS
    if last == "not" or last.endswith("n't"):
        # "NO, I'M NOT." and "YOU CAN'T" answer; "KNOWING YOU DON'T" (don't what?) hangs
        # only when nothing was said before it.
        return not (before in _SUBJECT_PRONOUNS or before in _FINITE_AUXILIARIES or _pronoun_contraction(before))
    if last == "left":
        return not (before in _LEFT_AFTER or _is_number(before) or _negation(before))
    if last == "out":
        return before not in _OUT_AFTER
    if last in _ARTICLES or last in {"get", "gets", "got"}:
        return True
    if last in _OBJECT_VERBS and _negation(before):
        return True
    return _ends_badly(last)


def _is_label(line: str, words: list[str], names: set[str]) -> bool:
    """Whether a line only names a place or a thing: "NEW YORK SUBWAY TRACKS", "LONELY CHRISTMAS".

    A question, a number, a negation or a small word that relates two things
    ("SNOW IN CHENNAI?", "CHRISTMAS WITHOUT YOU") makes it say something.
    """

    if "?" in line or "!" in line:
        return False
    if len(words) > 1 and words[0] in _QUESTION_OPENERS:
        words = words[1:]
    bare = [_bare(word) for word in words]
    if not any(word in names for word in bare) or _has_verb(words):
        return False
    return all(
        word in names or word in _PLACE_NOUNS
        or (word not in _LINE_FUNCTION_WORDS and not _negation(word) and not _is_number(word)
            and word not in _MEANING_ADVERBS and word not in {"nobody", "nothing", "none", "no"})
        for word in bare
    )


def _clauses(text: Any) -> list[list[str]]:
    """The clauses of a title or a script, each as its folded words with its articles."""

    words, sentences = _title_words(str(text or ""), set(), min_length=1)
    clauses: dict[int, list[str]] = {}
    for word, sentence in zip(words, sentences):
        clauses.setdefault(sentence, []).append(_fold(word))
    return list(clauses.values())


def _window_faults(line: list[str], clause: list[str], names: set[str]) -> list[str | None]:
    """For each place ``line`` sits inside ``clause``: None when it is a whole clause there, else why it is a cut.

    "" means a clean cut: the line is a clause of its own ("WHAT IF IT
    SNOWED" before "on Marina Beach").
    """

    results: list[str | None] = []
    kept = [index for index, word in enumerate(clause) if word not in _ARTICLES]
    views = [list(range(len(clause)))]
    if len(kept) != len(clause):
        views.append(kept)
    seen: set[tuple[int, int]] = set()
    for view in views:
        shown = [clause[index] for index in view]
        for offset in range(len(shown) - len(line) + 1):
            if shown[offset:offset + len(line)] != line:
                continue
            start, last = view[offset], view[offset + len(line) - 1]
            if (start, last) in seen:
                continue
            seen.add((start, last))
            before = [word for word in clause[:start] if word not in _ARTICLES]
            after = clause[last + 1:]
            if not before and not after:
                results.append(None)
                continue
            results.append(_cut_fault(line, clause, start, last, before, after, names,
                                      skipped_article=last - start + 1 != len(line)))
    return results


_HYPOTHETICAL_FIRST_WORDS = {"what", "imagine", "suppose", "if", "why", "how"}


def _cut_fault(line: list[str], clause: list[str], start: int, last: int, before: list[str], after: list[str],
               names: set[str], *, skipped_article: bool) -> str:
    """Why a run of words cut from a clause is a fragment, or "" when it is a clause of its own."""

    if skipped_article:
        # "NOBODY EVER GETS CHANCE": the article was dropped from inside it.
        return "drops a word from inside the sentence"
    if not _has_verb(line):
        if not after and before and before[-1] in _BE_FORMS and line[0] not in _HYPOTHETICAL_FIRST_WORDS:
            # What a clause says of its subject, to the clause's end, is a line: "would be | 32
            # YEARS LATE", "has been | EMPTY SINCE MARCH", "is | STILL SAFE TO EAT".
            return ""
        # "SUNNY DAY", "NEW YORK SUBWAY", "WHAT IF A DECEMBER NIGHT".
        return "has no verb of its own"
    first_is_name = _bare(line[0]) in names
    if before:
        previous = before[-1]
        starts_clause = (previous in _QUESTION_OPENERS or previous in _CONJUNCTIONS
                         or previous in {"if", "imagine", "suppose"})
        inside_name = _bare(previous) in names and (first_is_name or _bare(line[0]) in _PLACE_NOUNS)
        # "IF IT SNOWED" split "what if"; "USED TO FIND YOU" lost the "who" that is its subject.
        splits_opener = previous == "what" and line[0] == "if"
        lost_subject = previous in {"who", "which", "that"} and 0 in _verb_positions(line)
        # A name may open a line that leaves its describing words behind ("a teleporting |
        # SANTA WOULD STILL BE LATE"), not one that leaves its verb or preposition
        # ("How fast would | SANTA HAVE TO TRAVEL").
        after_name_break = first_is_name and not (
            previous in _FINITE_AUXILIARIES or previous in _PREPOSITIONS or previous in _POSSESSIVES
            or previous in _SUBJECT_PRONOUNS or _negation(previous) or _pronoun_contraction(previous))
        if inside_name or splits_opener or lost_subject or not (starts_clause or after_name_break):
            # "NEVER GET TO ASK" lost "they"; "PUMPS REMOVE ..." lost "New York subway".
            return "starts inside the sentence"
    if after:
        following = after[0]
        if _bare(line[-1]) in names and (_bare(following) in names or _bare(following) in _PLACE_NOUNS):
            return "stops inside a name"
        if line[0] == "imagine" and (len(line) < 2 or line[1] != "if"):
            # "IMAGINE A DECEMBER NIGHT | in Chennai cold enough for snow".
            return "stops before what is imagined"
        negated = any(word in {"not", "never", "cannot"} or word.endswith("n't") for word in line)
        to_a_thing = following == "to" and len(after) > 1 and (
            after[1] in _ARTICLES or after[1] in _POSSESSIVES or after[1] in _END_PRONOUNS
            or after[1] in _PLURAL_SUBJECTS or _is_number(after[1]) or _bare(after[1]) in names
            or after[1] in {"this", "that", "these", "those"})
        if following == "to" and not to_a_thing:
            # "to" and a verb. "... GETS THE CHANCE | to ask twice", "... YOU USED | to be here"
            # and "WHY DO PEOPLE DECIDE | to misunderstand you" stop short; "... CAME BACK | to
            # seal the cracks" does not.
            if not (len(line) >= 2 and line[-1] in _PARTICLES and (len(line) - 2) in _verb_positions(line)):
                return "stops before the rest of its phrase"
        elif following in _CONDITIONS:
            # "CHRISTMAS ISN'T LONELY | because I'm alone", "STOP EXPLAINING YOURSELF TO PEOPLE |
            # who refuse to listen": without what follows it says something else.
            return "stops before the condition that makes it true"
        elif negated:
            # "YOU CAN'T HEAL | in the same place that broke you": the "not" needs the rest.
            return "stops before the words its negation depends on"
        elif following == "of" or (following == "at" and line[-1] in _AT_COMPLEMENTS):
            # "TWO CUPS OUT | of habit", "REALLY GOOD | at sounding like I am".
            return "stops before the rest of its phrase"
        elif following not in _PREPOSITIONS and following not in _CONJUNCTIONS:
            return "stops before the rest of its phrase"
    return ""


def _is_latin(words: list[str]) -> bool:
    return not any(char.isalpha() and ord(char) > 0x24F for word in words for char in word)


def fragment_reason(text: Any, title: Any = "", brief: dict[str, Any] | None = None) -> str:
    """Why a thumbnail line is not a complete thought, in plain words; "" when it is one.

    One rule for a line the writer wrote and for a clause taken from a title.
    A line is refused when it:

    - has fewer than two words, or fewer than two that carry meaning ("YOU'RE GOOD");
    - opens on a word left over from another sentence ("of", "to", "and", an
      auxiliary that asks nothing, an article with no verb after it) or stops
      on one ("... TWO CUPS OUT", "... A SNOWMAN LEFT", "... NEVER GET");
    - opens with "what if", "why" or "how" and never reaches its verb ("WHAT
      IF A DECEMBER NIGHT");
    - only names a place or a thing ("NEW YORK SUBWAY TRACKS");
    - is a run of words cut out of the title or the script that is not a
      clause of its own: no verb ("SUNNY DAY"), its subject left behind
      ("NEVER GET TO ASK"), an article dropped from inside it ("NOBODY EVER
      GETS CHANCE"), or stopped before the words that finish it ("IMAGINE A
      DECEMBER NIGHT").

    ``title`` is the title the line is for and ``brief`` the creator brief
    (its script, quote and names); both may be missing.
    """

    brief = brief or {}
    line = " ".join(normalize_unicode(text).split())
    words = _line_words(line)
    if len(words) < 2:
        return "fewer than two words"
    if line.upper().strip(" .!?") == LAST_RESORT_THUMBNAIL_TEXT or is_filler_phrase(line):
        return "says nothing about the video"
    if not _is_latin(words):
        return ""
    asks = line.rstrip(" \"'”’").endswith("?")
    # A question is itself part of what a line says: "IS THIS REAL?".
    if _content_count(words) + (1 if asks else 0) < 2:
        return "fewer than two words that carry meaning"
    for sentence in _line_sentences(line):
        if _starts_badly(sentence, asks=asks):
            return "opens on a word left over from another sentence"
        if _stops_badly(sentence, asks=asks):
            return "stops on a word that waits for another"
    names = _name_words(str(title or ""), brief)
    if _is_label(line, words, names) or _is_bare_name(line, names):
        return "only names a place or a thing"
    sources = [title_body(title), brief.get("content"), brief.get("exact_quote"), brief.get("on_screen_text")]
    faults: list[str | None] = []
    for source in sources:
        for clause in _clauses(source):
            if len(clause) >= len(words):
                faults.extend(_window_faults(words, clause, names))
    if asks and words[0] not in _ARTICLES:
        # "SNOW ON MARINA BEACH?" asks about words the script only says: the question is the line's own.
        faults = ["" if fault == "has no verb of its own" else fault for fault in faults]
    if faults and None not in faults and "" not in faults:
        return "is cut out of a sentence: it " + next(fault for fault in faults if fault)
    return ""


def is_fragment_line(text: Any, title: Any = "", brief: dict[str, Any] | None = None) -> bool:
    """Whether a thumbnail line is a fragment, a bare name or filler (see ``fragment_reason``)."""

    return bool(fragment_reason(text, title, brief))


def _line_key(text: Any) -> str:
    """A line as it is compared between packages and with the review: its words, whatever the punctuation."""

    return " ".join(unicode_words(text, min_length=1))


# ---- the creator's own overlay text ----------------------------------------
_QUOTED_SPAN_RE = re.compile(
    r"\"([^\"\n]{2,90})\"|“([^”\n]{2,90})”|‘([^’\n]{2,90})’|(?<![\w'])'([^'\n]{2,90})'(?![\w'])")
# Words that say the direction is giving text for the image.
_TEXT_CUE_RE = re.compile(
    r"\b(?:text|caption|captions|captioned|headline|overlay|lettering|wording|words?|says|reads|saying|reading|"
    r"written)\b", re.IGNORECASE)
_CUE_THEN_TEXT_RE = re.compile(
    r"\b(?:text|caption|headline|overlay|lettering|wording|words)\b[^.:\n]{0,24}?"
    r"(?::|\s[-–—]\s|\b(?:says?|reads?|saying|reading)\b\s*:?)\s*(?P<text>[^\n]+)"
    r"|\b(?:thumbnail|image|cover|sign|banner|poster|card|screen|it)\s+(?:says|reads)\s*:?\s*(?P<said>[^\n]+)",
    re.IGNORECASE,
)
# Where unquoted overlay text stops and the picture's description resumes.
_OVERLAY_END_RE = re.compile(
    r"[;(\n]|\s[-–—]\s|[.!?](?=\s|$)|,?\s+(?:over|above|below|under|across|against|beside|behind|next\s+to|"
    r"in\s+front\s+of|on\s+top\s+of|on\s+(?:a|an|the|my|top|screen)|at\s+the|with\s+(?:a|an|the|my)|"
    r"in\s+(?:big|bold|large|small|white|red|yellow|black|caps|capitals?|capital))\b",
    re.IGNORECASE,
)
_OVERLAY_SENTENCE_END_RE = re.compile(r"[;(\n]|[.!?](?=\s|$)")
_NO_TEXT_RE = re.compile(r"^(?:no|without|zero)\s+(?:text|words?|captions?|overlay|titles?|lettering)\b", re.IGNORECASE)
_OVERLAY_MAX_WORDS = 8


def _is_caps_word(core: str) -> bool:
    letters = [char for char in core if char.isalpha()]
    return len(letters) >= 2 and all(char.isupper() for char in letters)


# A number after one of these is a date in the direction ("on December 25"), not the text's first word.
_MONTH_WORDS = {
    "january", "february", "march", "april", "may", "june", "july", "august", "september", "october",
    "november", "december", "jan", "feb", "mar", "apr", "jun", "jul", "aug", "sep", "sept", "oct", "nov", "dec",
}


def _is_number_token(core: str) -> bool:
    """A number as it is written on a thumbnail: "32", "15,000", "4.2", "$5", "50%"."""

    return any(char.isdigit() for char in core) and not any(char.isalpha() for char in core)


def _caps_runs(idea: str) -> list[str]:
    """Runs of two or more ALL-CAPS words, full stops and all ("NO HUMANS. NO PUMPS.").

    A number opens a run when a caps word follows it directly: "32 YEARS
    LATE" and "13 MILLION GALLONS" lost their number, which is the point of
    the line. A number and one caps word ("1,500 DIED over the ship") are a
    run when they stand apart from the direction: at its end, before a
    punctuation mark, or before the words that place the text ("over",
    "in yellow"). "3 people near a BIG wave" and "2 USB ports" give nothing.
    """

    tokens = idea.split()
    runs: list[tuple[int, list[str]]] = []
    current: list[str] = []
    for index, raw in enumerate(tokens):
        core = raw.strip(_TOKEN_EDGES)
        neutral = bool(core) and not any(char.isalpha() for char in core)   # "13", "&"
        if _is_caps_word(core) or (neutral and current) or (core in {"A", "I"} and current):
            current.append(raw)
            continue
        if current:
            runs.append((index, current))
            current = []
        if _is_number_token(core):
            previous = tokens[index - 1] if index else ""
            if previous.strip(_TOKEN_EDGES).casefold() not in _MONTH_WORDS or previous[-1:] in ".!?;:":
                current = [raw]
    if current:
        runs.append((len(tokens), current))
    found = []
    for end, run in runs:
        caps = sum(_is_caps_word(raw.strip(_TOKEN_EDGES)) for raw in run)
        opens_with_number = _is_number_token(run[0].strip(_TOKEN_EDGES))
        after_numbers = next((raw.strip(_TOKEN_EDGES) for raw in run if not _is_number_token(raw.strip(_TOKEN_EDGES))), "")
        if opens_with_number and caps and not _is_caps_word(after_numbers):
            # "3 - BIG WAVE": the number is not the text's first word.
            run, opens_with_number = run[1:], False
            while run and not _is_caps_word(run[0].strip(_TOKEN_EDGES)):
                run = run[1:]
        stands_apart = (end >= len(tokens) or run[-1][-1:] in ".!?;:,"
                        or bool(_OVERLAY_END_RE.match(" " + " ".join(tokens[end:]))))
        if caps >= 2 or (caps == 1 and opens_with_number and stands_apart):
            found.append(" ".join(run))
    return found


def creator_overlay_text(thumbnail_idea: Any) -> list[str]:
    """The text the creator's thumbnail direction asks to put on the image, if it clearly gives any.

    "Sunny street above a flooded station: NO HUMANS. NO PUMPS." gives "NO
    HUMANS. NO PUMPS."; 'big text "NEVER FIT IN?" over a torn photo' gives
    "NEVER FIT IN?". A plain direction ("Show me holding the phone with the
    battery graph behind me") gives nothing: its first words became the
    thumbnail text "show me holding the". Text counts when it is in capitals
    beside lower-case direction, inside quotation marks (in capitals, ending
    in "?" or "!", or beside a word such as "text" or "caption"), or follows
    "text:", "caption says", "reads".
    """

    idea = " ".join(normalize_unicode(thumbnail_idea).split())
    if not idea:
        return []
    found: list[str] = []
    has_cue = bool(_TEXT_CUE_RE.search(idea))
    mixed_case = any(char.islower() for char in idea)
    for match in _QUOTED_SPAN_RE.finditer(idea):
        span = next(group for group in match.groups() if group).strip()
        if has_cue or span.endswith(("?", "!")) or (mixed_case and not any(char.islower() for char in span)):
            found.append(span)
    unquoted = _QUOTED_SPAN_RE.sub(" ", idea)
    capitals: list[str] = []
    if mixed_case:
        capitals = _caps_runs(unquoted)
    elif len(idea.split()) <= _OVERLAY_MAX_WORDS and any(char.isupper() for char in idea):
        # The whole direction is a few words in capitals: it is the text.
        capitals = [idea]
    after_cue: list[str] = []
    for match in _CUE_THEN_TEXT_RE.finditer(unquoted):
        text = (match.group("text") or match.group("said") or "").strip()
        # After a colon the text is given outright ("text: flood on a sunny
        # day"); after "says" it runs until the picture is described again.
        given_outright = ":" in unquoted[match.start():match.start("text")] if match.group("text") else False
        end = (_OVERLAY_SENTENCE_END_RE if given_outright else _OVERLAY_END_RE).search(text)
        if end:
            # A question or exclamation mark belongs to the text.
            text = text[:end.end() if end.group(0)[:1] in "?!" else end.start()]
        if 1 <= len(text.split()) <= 6:
            after_cue.append(text)
    # The first text found is the one that ships, as the creator wrote it. What follows "text
    # reads" comes before a run of capitals that is only its last words ("text reads Santa is
    # 32 YEARS LATE" is not "32 YEARS LATE"); a run of capitals comes before a cue's text that
    # stopped at the run's first full stop or ran on into the picture ("caption says 15,000
    # RUPEES. WORTH IT?").
    runs = [f" {_line_key(run)}" for run in capitals]
    leading = [text for text in after_cue
               if any(f" {_line_key(text)}".endswith(run) and len(f" {_line_key(text)}") > len(run) for run in runs)]
    found.extend([*leading, *capitals, *(text for text in after_cue if text not in leading)])
    lines: list[str] = []
    for text in found:
        line = " ".join(text.upper().split()).strip(" ,;:-–—\"'“”‘’")
        words = unicode_words(line, min_length=1)
        if not words or _NO_TEXT_RE.match(line) or is_filler_phrase(line):
            continue
        sentences = [part.strip() for part in re.findall(r"[^.!?]+[.!?]*", line) if unicode_words(part, min_length=1)]
        whole = [line] if len(words) <= _OVERLAY_MAX_WORDS else []
        # Each sentence of a longer overlay is a line of its own.
        parts = [part.rstrip(".") for part in sentences if len(sentences) > 1 and len(part.split()) <= 6]
        for candidate in [*whole, *parts]:
            if candidate and _line_key(candidate) not in {_line_key(item) for item in lines}:
                lines.append(candidate)
    return lines


def _review_texts(review: dict[str, Any] | None, kind: str, *, rejecting: bool, gate_rows: bool = True) -> set[str]:
    """Keys of the texts of ``kind`` a review rejected (with a reason), or supported.

    With ``gate_rows`` the gate's own rejections count as rejected too, whoever
    found them; without, only the model's verdicts do.
    """

    if not isinstance(review, dict):
        return set()
    found: set[str] = set()
    items = review.get("items")
    for item in items if isinstance(items, list) else []:
        if not isinstance(item, dict) or item.get("kind") != kind or not isinstance(item.get("text"), str):
            continue
        verdict = str(item.get("verdict") or "")
        if rejecting and verdict in _REJECTING_VERDICTS and str(item.get("reason") or "").strip():
            found.add(_line_key(item["text"]))
        elif not rejecting and verdict == "supported":
            found.add(_line_key(item["text"]))
    if rejecting and gate_rows:
        # The gate's own rejections: rows {"kind", "text", "code", "reason"}.
        rows = [review.get("rejected"), _accuracy_section(review).get("rejected")]
        for item in (row for group in rows if isinstance(group, list) for row in group):
            if isinstance(item, dict) and item.get("kind") == kind and isinstance(item.get("text"), str):
                found.add(_line_key(item["text"]))
    return found - {""}


_REJECTING_VERDICTS = {"unsupported", "contradicted", "misleading"}


def _creator_lines(brief: dict[str, Any]) -> list[str]:
    """The creator's overlay line: the first text their thumbnail direction gives, as written.

    Never filtered: the creator chose it, so it ships on package A whatever a
    check says about it (``creator_line_concern`` carries what a check said).
    """

    return creator_overlay_text(brief.get("thumbnail_idea"))[:1]


# A rule finding that says the line goes against the script or a restriction outright.
CREATOR_LINE_CONTRADICTION_CODES = ("number_not_in_source", "setting_contradicts_source", "restricted_claim")
_UNVERIFIED_CODE = "thumbnail_not_verified"
_UNVERIFIED_CONCERN_REASON = "The model review agreed with this line but quoted no words of your script that say it"
_VERDICT_CODES = {"unsupported": "claim_not_in_source", "contradicted": "contradicts_source",
                  "misleading": "misleading_framing"}


def creator_line_concern(
    line: Any, brief: dict[str, Any] | None = None, review: dict[str, Any] | None = None,
) -> dict[str, Any] | None:
    """What the rules or the model review said against the creator's own thumbnail line, or None.

    {"code", "reason", "found_by": "rules" | "model review", "contradiction": bool}.
    The line is never taken away over it. ``review`` is the ``thumbnail_review``
    of ``build_title_thumbnail_packages``: the model's ``items`` and the gate's
    ``rejected`` rows. A rule contradiction (a number or place the script does
    not give, a restriction the creator set) is reported before anything else;
    a review that could not be reached says nothing, so there is no concern.
    """

    brief = brief if isinstance(brief, dict) else {}
    key = _line_key(line)
    if not key:
        return None
    found: list[tuple[str, str, str]] = []
    script = normalize_unicode(brief.get("content"))
    if _fidelity_findings is not None and script:
        try:
            findings = _fidelity_findings(str(line), script=script, brief=brief, kind="thumbnail")
        except Exception:
            findings = []
        found.extend((str(item.get("code") or ""), str(item.get("message") or ""), "rules")
                     for item in findings if isinstance(item, dict))
    if isinstance(review, dict):
        rows = [review.get("rejected"), _accuracy_section(review).get("rejected")]
        for item in (row for group in rows if isinstance(group, list) for row in group):
            if not (isinstance(item, dict) and item.get("kind") == "thumbnail" and _line_key(item.get("text")) == key):
                continue
            code = str(item.get("code") or "")
            by_model = code in _MODEL_REVIEW_CODES or code == _UNVERIFIED_CODE
            reason = _UNVERIFIED_CONCERN_REASON if code == _UNVERIFIED_CODE else str(item.get("reason") or "")
            found.append((code, reason, "model review" if by_model else "rules"))
        items = review.get("items")
        for item in items if isinstance(items, list) else []:
            if not (isinstance(item, dict) and item.get("kind") == "thumbnail" and _line_key(item.get("text")) == key):
                continue
            verdict, reason = str(item.get("verdict") or ""), " ".join(str(item.get("reason") or "").split())
            if verdict in _REJECTING_VERDICTS and reason:
                found.append((_VERDICT_CODES.get(verdict, "misleading_framing"), reason, "model review"))
    found = [row for row in found if row[0] or row[1]]
    if not found:
        return None
    # A plain contradiction first, then any other rule, then the review; an
    # objection (it says why) before "no evidence was quoted".
    def rank(row: tuple[str, str, str]) -> int:
        return (0 if row[0] in CREATOR_LINE_CONTRADICTION_CODES else 1 if row[2] == "rules"
                else 3 if row[0] == _UNVERIFIED_CODE else 2)
    code, reason, found_by = min(found, key=rank)
    reason = " ".join(reason.split()).rstrip(" .") or "it did not pass the checks for a thumbnail line"
    return {"code": code, "reason": reason, "found_by": found_by,
            "contradiction": code in CREATOR_LINE_CONTRADICTION_CODES}


def creator_concern_sentence(concern: dict[str, Any]) -> str:
    """The plain sentence a package's ``thumbnail_note`` opens with when the creator's line has a concern."""

    reason = str(concern.get("reason") or "").rstrip(" .")
    code = str(concern.get("code") or "")
    if code == "restricted_claim":
        said = f"It goes against a restriction you set: {reason}."
    elif code in CREATOR_LINE_CONTRADICTION_CODES:
        said = f"It contradicts your script: {reason}."
    else:
        said = f"The check raised a concern: {reason}."
    return f"You wrote this line. {said} It is your call."


# A thumbnail line is two to five words; a whole short sentence of a title may run to six.
THUMBNAIL_LINE_MIN_WORDS = 2
THUMBNAIL_LINE_MAX_WORDS = 5
_TITLE_CLAUSE_MAX_WORDS = 6
_LINE_STRIP = " \t\"'“”‘’,;:-–—*#_|/\\()[]"


def clean_thumbnail_line(
    line: Any, title: Any = "", brief: dict[str, Any] | None = None, *,
    focus_phrases: list[str] | None = None, max_words: int = THUMBNAIL_LINE_MAX_WORDS,
) -> str:
    """A written thumbnail line as it would be printed (capitals), or "" when it may not ship.

    Used for the line the writer returns beside each title. It is refused
    when it is not two to five words, is a fragment or a bare name (see
    ``fragment_reason``), repeats a tag, or fails the gate's source rules for
    a thumbnail line (a what-if stated as fact, a number or place the script
    does not give).
    """

    brief = brief or {}
    if not isinstance(line, str):
        return ""
    text = " ".join(title_body(line).split()).strip(_LINE_STRIP).upper()
    words = _line_words(text)
    if not THUMBNAIL_LINE_MIN_WORDS <= len(words) <= max_words:
        return ""
    key = _line_key(text)
    if key in {_line_key(phrase) for phrase in focus_phrases or []}:
        return ""
    if is_fragment_line(text, title, brief) or not _line_is_faithful(text, brief):
        return ""
    return text


def _title_lookup_key(title: Any) -> str:
    return _line_key(title_body(title))


def writer_thumbnail_line(title: Any, writer_lines: Any) -> str:
    """The line the writer returned for this title ("" when it wrote none).

    ``writer_lines`` is the writer package's ``thumbnail_lines``: a dict keyed
    by title. The title is found as written, and failing that by its words,
    so a title that later gained an emoji, "#shorts" or different capitals
    still finds its line.
    """

    if not isinstance(writer_lines, dict) or not writer_lines:
        return ""
    wanted = str(title or "")
    if isinstance(writer_lines.get(wanted), str):
        return writer_lines[wanted]
    key = _title_lookup_key(wanted)
    for candidate, line in writer_lines.items():
        if key and isinstance(line, str) and _title_lookup_key(candidate) == key:
            return line
    return ""


def title_clause_lines(title: Any, brief: dict[str, Any] | None = None) -> list[str]:
    """The complete clauses of a title that fit a thumbnail, best first; often none.

    "What if it snowed on Marina Beach in Chennai?" gives "WHAT IF IT
    SNOWED"; "Why a teleporting Santa would still be late" gives "SANTA WOULD
    STILL BE LATE". A run of title words that is not a clause of its own
    ("MAKING TWO CUPS OUT", "NEW YORK SUBWAY") is never offered: every line is
    passed through ``is_fragment_line``, the gate's source rules for a
    thumbnail line and, for a what-if script, must still say "what if",
    "could" or "would". A number keeps its separators ("1,500 PEOPLE DIED").
    """

    brief = brief or {}
    body = title_body(title)
    words, sentences = _title_words(body, {"shorts"}, min_length=1)
    if not words:
        return []
    narration = _this_video_positions(words)
    hypothetical = _source_reads_hypothetical(brief)
    latin = _is_latin(words)
    ranked: list[tuple[tuple[int, int, int], str]] = []
    for sentence in sorted(set(sentences)):
        positions = [index for index, value in enumerate(sentences) if value == sentence]
        if narration.intersection(positions):
            continue
        clause = [words[index] for index in positions]
        opening = 0
        while opening < len(clause) and _fold(clause[opening]) in _ARTICLES:
            opening += 1
        for start in range(opening, len(clause)):
            if start > opening and not latin:
                break   # only a whole clause is read in a script whose grammar is not
            for size in range(min(_TITLE_CLAUSE_MAX_WORDS, len(clause) - start), THUMBNAIL_LINE_MIN_WORDS - 1, -1):
                whole = start == opening and start + size == len(clause)
                if (size > THUMBNAIL_LINE_MAX_WORDS or not latin) and not whole:
                    continue
                window = clause[start:start + size]
                if _fold(window[0]) in _ARTICLES or _fold(window[-1]) in _ARTICLES:
                    continue
                if latin and not (
                        _has_verb([_fold(word) for word in window])
                        or any(_is_number(_fold(word)) or _fold(word) in _NUMBER_WORDS for word in window)):
                    # A title, or a part of one, that only names its topic ("Octopus
                    # Facts: ...", "The heavy weight of impossible love") is a label, not a
                    # clause; "THREE HEARTS" beside it is a fact.
                    continue
                # A whole clause first, then a clause's opening, then the rest in the
                # title's order, longer before shorter.
                kind = 0 if whole else 1 if start == opening else 2
                ranked.append(((kind, positions[start], -size), " ".join(window).upper()))
    lines: list[str] = []
    for _, line in sorted(ranked, key=lambda item: item[0]):
        if line in lines or is_fragment_line(line, body, brief):
            continue
        if hypothetical and not _keeps_hypothetical(line):
            # "POWER GRID FAILS" would report what the script only imagines.
            continue
        if _line_is_faithful(line, brief):
            lines.append(line)
    return lines


def thumbnail_text_candidates(
    title: str, brief: dict[str, Any] | None = None, focus_phrases: list[str] | None = None,
    writer_lines: dict[str, str] | None = None,
) -> list[str]:
    """Every line this title's package may carry, best first; possibly none.

    The creator's own overlay text (see ``creator_overlay_text``), then the
    writer's line for this title when it is clean (``clean_thumbnail_line``),
    then the title's complete clauses (``title_clause_lines``). A tag is never
    a line; ``focus_phrases`` (the video's tags) only rule out a writer line
    that repeats one.
    """

    brief = brief or {}
    written = clean_thumbnail_line(writer_thumbnail_line(title, writer_lines), title, brief,
                                   focus_phrases=focus_phrases)
    return list(dict.fromkeys(
        [*_creator_lines(brief), *([written] if written else []), *title_clause_lines(title, brief)]))


def fallback_thumbnail_text(title: str, brief: dict[str, Any] | None = None) -> str:
    """The title's first complete clause, or ``LAST_RESORT_THUMBNAIL_TEXT`` when it has none.

    "What if it actually snowed on Marina Beach?" gives "WHAT IF IT ACTUALLY
    SNOWED"; "Why NYC Subways Could Flood on a Sunny Day" gives "WHY NYC
    SUBWAYS COULD FLOOD". The last-resort value only says "no line": the
    package builder never ships it (a package without a clean line carries an
    empty ``thumbnail_text``), and a caller must not ship it either.
    """

    lines = title_clause_lines(title, brief)
    return lines[0] if lines else LAST_RESORT_THUMBNAIL_TEXT


def _line_options(
    title: str, brief: dict[str, Any], focus_phrases: list[str] | None, writer_lines: dict[str, str] | None,
    *, first: bool,
) -> list[tuple[str, str]]:
    """(line, source) for one package, in the order of choice."""

    # ``first`` is kept for callers; package A's creator line is assigned before this is asked.
    options: list[tuple[str, str]] = []
    written = clean_thumbnail_line(writer_thumbnail_line(title, writer_lines), title, brief,
                                   focus_phrases=focus_phrases)
    if written:
        options.append((written, "writer"))
    options += [(line, "title") for line in title_clause_lines(title, brief)]
    seen: set[str] = set()
    return [option for option in options
            if _line_key(option[0]) and not (_line_key(option[0]) in seen or seen.add(_line_key(option[0])))]


def _assign_thumbnail_lines(
    titles: list[str], brief: dict[str, Any], focus_phrases: list[str] | None,
    review: dict[str, Any] | None = None, writer_lines: dict[str, str] | None = None,
) -> list[dict[str, Any]]:
    """One entry per title: {"text", "source"} and, when the first choice was refused, "replaced".

    Order of choice: the creator's overlay text (first package only), the
    writer's line for the title, a complete clause of the title, nothing
    (``text`` "" and ``source`` "none"). No two packages share a line. A line
    the review or the gate refused is never used; the line that takes its
    place must be one the review read and supported, otherwise the package
    carries none.

    The one exception is the creator's own overlay text: it is always the
    first package's line, exactly as written. What a check said against it is
    the entry's ``concern`` (``creator_line_concern``), never a replacement.
    """

    rejected = _review_texts(review, "thumbnail", rejecting=True)
    supported = _review_texts(review, "thumbnail", rejecting=False) - rejected
    used: set[str] = set()
    assigned: list[dict[str, Any]] = []
    own = _creator_lines(brief)
    for index, title in enumerate(titles):
        if index == 0 and own:
            entry: dict[str, Any] = {"text": own[0], "source": "creator_direction"}
            concern = creator_line_concern(own[0], brief, review)
            if concern:
                entry["concern"] = concern
            used.add(_line_key(own[0]))
            assigned.append(entry)
            continue
        free = [option for option in _line_options(title, brief, focus_phrases, writer_lines, first=index == 0)
                if _line_key(option[0]) not in used]
        entry = {"text": "", "source": "none"}
        if free and _line_key(free[0][0]) not in rejected:
            entry = {"text": free[0][0], "source": free[0][1]}
        elif free:
            # Any other line is as unread as the refused one was, unless the
            # review itself read it and supported it.
            replacement = next((option for option in free[1:]
                                if _line_key(option[0]) in supported), None)
            if replacement:
                entry = {"text": replacement[0], "source": replacement[1]}
            entry["replaced"] = free[0][0]
        if entry["text"]:
            used.add(_line_key(entry["text"]))
        assigned.append(entry)
    return assigned


def package_thumbnail_texts(
    titles: list[str], brief: dict[str, Any] | None = None, focus_phrases: list[str] | None = None,
    writer_lines: dict[str, str] | None = None,
) -> list[str]:
    """The thumbnail line each title's package will carry, in order, before any review.

    For the caller that sends the lines to the gate and the model review and
    then builds the packages with their answer (``thumbnail_review``). A
    package without a clean line has "" here: leave it out of what is sent to
    be judged (``shipped_thumbnail_texts`` does).
    """

    seen: set[str] = set()
    distinct = [title for title in (str(item or "").strip() for item in titles)
                if title and not (title.casefold() in seen or seen.add(title.casefold()))]
    return [line["text"] for line in _assign_thumbnail_lines(distinct, brief or {}, focus_phrases,
                                                             writer_lines=writer_lines)]


def shipped_thumbnail_texts(lines_or_packages: Any) -> list[str]:
    """The lines that actually ship, for the gate to judge: no empty line, no last-resort text.

    Takes ``package_thumbnail_texts``'s list or the built packages.
    """

    texts = [str(item.get("thumbnail_text") or "") if isinstance(item, dict) else str(item or "")
             for item in (lines_or_packages or [])]
    return list(dict.fromkeys(text for text in texts if text.strip() and text != LAST_RESORT_THUMBNAIL_TEXT))


def refused_thumbnail_rows(gate: dict[str, Any] | None, *earlier: Any) -> list[dict[str, Any]]:
    """Every thumbnail line a gate result refuses, as rows for ``thumbnail_review["rejected"]``.

    Pass the rows of earlier rounds too: a line refused once must stay
    refused when the packages are rebuilt after a second judgement, or the
    rebuild puts it back (the stale-list fault of the first review).
    """

    rows: list[dict[str, Any]] = []
    seen: set[str] = set()
    groups = [*earlier, _accuracy_section(gate).get("rejected")]
    for item in (row for group in groups if isinstance(group, list) for row in group):
        if not (isinstance(item, dict) and item.get("kind") == "thumbnail" and isinstance(item.get("text"), str)):
            continue
        key = _line_key(item["text"])
        if key and key not in seen:
            seen.add(key)
            rows.append(dict(item))
    return rows


def _thumbnail_text(
    title: str, focus_phrases: list[str] | None = None, *, used: set[str] | None = None, hook: bool = False,
    brief: dict[str, Any] | None = None,
) -> str:
    """The title's first complete clause that no other option uses, or "" when it has none.

    ``focus_phrases`` and ``hook`` are kept for callers written when a tag or
    a window of the title could be the line; neither is one any more.
    """

    taken = {_line_key(item) for item in used or set()}
    return next((line for line in title_clause_lines(title, brief) if _line_key(line) not in taken), "")


def _default_visual(brief: dict[str, Any]) -> str:
    proof = str(brief.get("proof") or "").strip()
    if proof:
        return proof
    visual = str(brief.get("visual_requirements") or "").strip(" .")
    if visual:
        return f"Use a wide, uncluttered frame showing {visual[:1].lower() + visual[1:]}; keep the subject and text readable."
    return "Use one clear real frame from the video with a readable emotional focal point."


def _title_style(title: str) -> str:
    lowered = title.lower()
    if lowered.startswith("how to") or any(word in lowered for word in ("guide", "tips", "step-by-step")):
        return "searchable"
    if "?" in title or any(word in lowered for word in ("real", "truth", "inside", "what nobody")):
        return "curiosity-led"
    return "balanced"


def _question_in(body: str) -> str:
    """The first question a title asks, as written ("What if humans vanished?")."""

    for sentence in re.findall(r"[^.!?…|]+[.!?…]*", body):
        text = sentence.strip(" -–—|")
        if text.endswith("?") and len(unicode_words(text, min_length=1)) >= 2:
            return text
    return ""


def _same_words(left: Any, right: Any) -> bool:
    words = unicode_words(left, min_length=1)
    return bool(words) and words == unicode_words(right, min_length=1)


_NUMBER_WORDS = {
    "one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten", "eleven", "twelve", "thirteen",
    "fourteen", "fifteen", "sixteen", "seventeen", "eighteen", "nineteen", "twenty", "thirty", "forty", "fifty",
    "sixty", "seventy", "eighty", "ninety", "hundred", "thousand", "million", "billion", "trillion", "lakh",
    "crore", "half", "dozen",
}
# A lone small number word is rarely the fact a title leads with ("one day", "two cups").
_WEAK_NUMBER_WORDS = {"one", "two", "half"}


def _figure_in(body: str, source: str) -> str:
    """The first figure of a title that the source also states, with the thing it counts ("thirteen million gallons")."""

    spans = _number_spans(body)
    folded_source = " " + " ".join(_line_words(source)) + " "
    index = 0
    while index < len(spans):
        word = _fold(spans[index][0])
        if not (_is_number(word) or word in _NUMBER_WORDS):
            index += 1
            continue
        last = index
        while last + 1 < len(spans) and (
                _is_number(_fold(spans[last + 1][0])) or _fold(spans[last + 1][0]) in _NUMBER_WORDS
        ) and not _SENTENCE_BREAK_RE.search(body[spans[last][2]:spans[last + 1][1]]):
            last += 1
        run = [_fold(span[0]) for span in spans[index:last + 1]]
        strong = any(_is_number(item) for item in run) or len(run) > 1 or run[0] not in _WEAK_NUMBER_WORDS
        if strong and f" {' '.join(run)} " in folded_source:
            end = last
            following = spans[last + 1] if last + 1 < len(spans) else None
            if (following and not _SENTENCE_BREAK_RE.search(body[spans[last][2]:following[1]])
                    and _fold(following[0]) not in _LINE_FUNCTION_WORDS):
                end = last + 1
            return body[spans[index][1]:spans[end][2]]
        index = last + 1
    return ""


def _why_click(title: str, brief: dict[str, Any], package_intent: str = "") -> str:
    """One short true sentence about what this title does, or "" when nothing specific can be said.

    It names the question the title asks, or the fact it leads with: that it
    is the quote, a figure the script states, or the script's opening line.
    It says nothing about what any YouTube surface rewards, lists no word
    fragments and adds no sentence about the background or the proof.
    """

    body = title_body(title)
    quote = normalize_unicode(brief.get("exact_quote") or brief.get("on_screen_text"))
    if quote and _same_words(body, quote):
        return "It is the quote itself, word for word."
    question = _question_in(body)
    if question:
        return f"It asks: “{question}”"
    words = _line_words(body)
    quote_words = _line_words(quote)
    if quote_words and 2 <= len(words) < len(quote_words) and any(
            quote_words[start:start + len(words)] == words for start in range(len(quote_words) - len(words) + 1)):
        return "It is a line of the quote, word for word."
    source = " ".join(str(brief.get(field) or "") for field in ("content", "factual_claims", "unique_angle", "proof"))
    figure = _figure_in(body, source)
    if figure:
        return f"It gives a figure your script states: {figure}."
    stems = content_stems(body)
    for source_stems, sentence in (
        (content_stems(quote), "It keeps the quote's key words."),
        (content_stems(opening_sentence(brief.get("content"))), "It keeps the key words of your opening line."),
    ):
        if len(source_stems) >= 2 and len(stems & source_stems) >= max(2, (len(source_stems) + 1) // 2):
            return sentence
    return ""


def _best_for(package_intent: str) -> str:
    """Where this kind of title is mostly seen. It names a surface, never an audience or a result."""

    if package_intent == SHORTS_INTENT:
        return "Shorts feed"
    if package_intent == "Search":
        return "Search"
    if package_intent == "Browse":
        return "Home and suggested"
    return "Search and browse"
