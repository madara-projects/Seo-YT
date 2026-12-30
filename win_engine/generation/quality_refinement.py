"""Bounded editorial refinement with explicit, measured acceptance targets."""
from __future__ import annotations

import re
from copy import deepcopy
from typing import Any

from win_engine.analysis.generation_quality import (
    evaluate_package_quality, is_short_content, short_title_fit, title_body,
)
from win_engine.analysis.package_builder import content_stems, opening_sentence, source_name_words
from win_engine.analysis.source_cues import source_quote
from win_engine.analysis.text_tokens import normalize_unicode, unicode_words
from win_engine.llm import gemini_client
from win_engine.llm.seo_writer import generate_one

# The gate's deterministic source rules (plan 3.1). Refinement still works
# without them: every title then counts as unflagged and the gate's own
# verdict on each title decides.
try:
    from win_engine.analysis.source_fidelity import fidelity_issues as _fidelity_issues
except Exception:  # missing or broken module; never the creator's problem
    _fidelity_issues = None

TARGET = 90.0
SCORE_FIELDS = ("title_score", "description_score", "tag_score")
# A tag this weak is dropped even from a small package.
_WEAK_TAG_SCORE = 60.0
# Only a tag under this score (or with no research row) is ever pruned: dropping
# grounded 80s to lift the average cut a good eight-tag list to two.
_PRUNE_BELOW = 75.0
# A Short prunes weaker tags only beside this many strong or searched ones.
_SHORT_STRONG_TAGS_BEFORE_PRUNING = 4
# Minimum title score for search-phrase presence to decide between titles.
_KEYWORD_TITLE_FLOOR = 70.0
# YouTube's title limit: the whole quote may be a quote Short's title up to here.
WHOLE_QUOTE_MAX_CHARS = 100
# Warnings that say the package's meaning was not, or not fully, verified
# (plan 3.2). A package carrying one is never GREEN, whatever its scores.
NEVER_GREEN_WARNINGS = frozenset({"claims_not_verified", "thumbnail_text_rejected"})
# Gate codes that say copy states something the script does not (plan 3.1, 3.3).
SOURCE_FIDELITY_CODES = frozenset({
    "hypothetical_stated_as_fact", "setting_contradicts_source", "number_not_in_source", "restricted_claim",
    "breaking_news_framing", "claim_not_in_source", "contradicts_source", "misleading_framing",
})
# What every repair request repeats, in the writer's own terms.
_SOURCE_RULES = (
    "Never add a time of day, weather, place, number, cause or outcome the script does not state. "
    "If the script describes something imagined or conditional (\"what if\", \"imagine\", \"could\"), every title "
    "and the description must say so too (\"What if ...\", \"could\", \"would\"): never state it as something "
    "that happened, is happening or is forecast. Follow the creator's claim restrictions exactly."
)


def title_demand_words(title: str, evidence: dict[str, Any] | None) -> int:
    """Length in words of the longest real search phrase the title carries verbatim.

    Titles that pass every check often tie on score; between "Step-by-step
    cold brew coffee with a paper filter" and "Making cold brew coffee at home
    without special gear", the one containing what viewers actually type
    ("making cold brew coffee at home") should lead.
    """

    demand = (evidence or {}).get("search_demand") or {}
    phrases = {*(demand.get("grounded_suggestions") or []), *(demand.get("validated_keywords") or [])}
    folded = f" {' '.join(unicode_words(title, min_length=1))} "
    best = 0
    for phrase in phrases:
        words = unicode_words(phrase, min_length=1)
        if len(words) >= 2 and f" {' '.join(words)} " in folded:
            best = max(best, len(words))
    return best


def target_fields(short_form: bool = False, quote_short: bool = False) -> tuple[str, ...]:
    """The scores the 90-point target counts.

    A Short's tag score is reported, not targeted: tags play a minimal role
    in its discovery (support.google.com/youtube/answer/146402). A Short's
    title score is not targeted either. It counts how many of the title's
    words the script or the search phrases also use, and loses points when
    the main search phrase is missing, so an accurate title in its own words
    ("What if the Moon disappeared tonight?", 72) read as a shortfall; a
    Short is found in the feed, where typed phrases play a small part. Its
    title passes or fails the gate's accuracy and format checks instead, and
    a title too far from the source still fails there
    (``low_title_usefulness``). A long video keeps all three targets.
    """

    skipped = {"tag_score", "title_score"} if short_form else set()
    if quote_short:
        skipped.add("title_score")
    return tuple(field for field in SCORE_FIELDS if field not in skipped)


def limiting_codes(gate: dict[str, Any]) -> list[str]:
    """Codes of the warnings on this gate result that keep it from GREEN (see NEVER_GREEN_WARNINGS)."""

    quality = gate.get("final_seo_quality") if isinstance(gate.get("final_seo_quality"), dict) else {}
    found: list[str] = []
    for item in [*(gate.get("warnings") or []), *(quality.get("warnings") or [])]:
        if not isinstance(item, dict):
            continue
        code = str(item.get("code") or "")
        if (code in NEVER_GREEN_WARNINGS or item.get("limiting") is True) and code not in found:
            found.append(code)
    return found


def enforce_quality_target(gate: dict[str, Any], *, short_form: bool = False, quote_short: bool | None = None,
                           tag_score_before_pruning: float | None = None) -> dict[str, Any]:
    """Annotate shortfalls without replacing scores or treating missing data as zero evidence.

    ``tag_score_before_pruning`` is the tag score before refinement dropped weak
    tags; the reported score stays the average of the tags kept, but a target
    reached only by dropping tags is not met.
    """
    result = deepcopy(gate)
    quality = result.setdefault("final_seo_quality", {})
    if quote_short is None:
        quote_short = bool(short_form and gate.get("exact_quote_checked"))
    fields = target_fields(short_form, quote_short)
    # An unmeasured score cannot show the target was met; it is named as not
    # measured rather than read as a low score.
    unmeasured = [field for field in fields if quality.get(field) is None]
    shortfalls = [field for field in fields
                  if quality.get(field) is None or float(quality[field]) < TARGET]
    pruned_only = ["tag_score"] if (
        "tag_score" in fields and "tag_score" not in shortfalls
        and tag_score_before_pruning is not None and float(tag_score_before_pruning) < TARGET
    ) else []
    shortfalls += pruned_only
    result["quality_target"] = {"minimum": TARGET, "met": not shortfalls,
                                "shortfalls": shortfalls, "not_measured": unmeasured,
                                "basis": "local_heuristic_not_performance"}
    if pruned_only:
        result["quality_target"]["tag_score_before_pruning"] = float(tag_score_before_pruning)
    if short_form:
        result["quality_target"]["not_counted"] = {
            "tag_score": "Tags play a minimal role in a Short's discovery; the score is reported, not targeted.",
            "title_score": (
                "A Short's title passes or fails the accuracy and format checks; this score counts words shared "
                "with the script and the search phrases, so it is reported, not targeted."
            ),
        }
    if quote_short:
        result["quality_target"].setdefault("not_counted", {})["title_score"] = (
            "A quote Short's title passes or fails its checks (the quote kept whole or to its punchline, "
            "no cut, no reversed meaning); the score is reported, not targeted."
        )
    if shortfalls:
        issue = {"code": "quality_target_not_met", "field": "package", "severity": "warning",
                 "message": _target_message(shortfalls, unmeasured, pruned_only)}
        result.setdefault("warnings", []).append(issue)
        quality.setdefault("warnings", []).append(issue)
        if result.get("verdict") != "RED":
            result["verdict"] = quality["verdict"] = "YELLOW"
    # Meeting the scores never makes up for meaning nobody verified. The gate
    # already limits such a result; this holds it there whatever wrote the
    # verdict before it reached this point.
    limited = limiting_codes(result)
    if limited:
        result["quality_target"]["limited_by"] = limited
        if result.get("verdict") == "GREEN":
            result["verdict"] = "YELLOW"
        if quality.get("verdict") == "GREEN":
            quality["verdict"] = "YELLOW"
    return result


# What each targeted score measures, in words a creator reads.
_SCORE_NAMES = {"title_score": "title wording", "description_score": "description wording",
                "tag_score": "tag relevance"}


def _target_message(shortfalls: list[str], unmeasured: list[str], pruned_only: list[str]) -> str:
    """The note for a package under the 90-point mark, in plain words.

    The scores are this tool's own wording heuristics (how closely the copy
    follows the script), so the note says that and makes no claim about views.
    A score that could not be measured is named as that, never as a low score.
    """

    def listed(names: list[str]) -> str:
        return names[0] if len(names) == 1 else ", ".join(names[:-1]) + " and " + names[-1]

    def name(field: str) -> str:
        return _SCORE_NAMES.get(field, field.replace("_", " "))

    below = [name(field) + (" (reached only after weak tags were dropped)" if field in pruned_only else "")
             for field in shortfalls if field not in unmeasured]
    missing = [name(field) for field in shortfalls if field in unmeasured]
    mark = f"this tool's own {int(TARGET)}-point mark"
    if below and missing:
        first = (f"The {listed(below)} {'score' if len(below) > 1 else 'scores'} below {mark}, "
                 f"and the {listed(missing)} could not be measured.")
    elif below:
        first = f"The {listed(below)} {'score' if len(below) > 1 else 'scores'} below {mark}."
    else:
        first = f"The {listed(missing)} could not be measured against {mark}."
    several = len(below) + len(missing) > 1
    return (
        f"{first} {'Those are wording heuristics' if several else 'That is a wording heuristic'} measured against "
        f"your script, not {'view predictions' if several else 'a view prediction'}; read "
        f"{'those parts' if several else 'that part'} once before uploading."
    )


# The opening hook of a script: its first two sentences, or more of it when
# those are short, up to about this many words.
HOOK_MIN_SENTENCES = 2
HOOK_ABOUT_WORDS = 25
_HOOK_SENTENCE_RE = re.compile(r"(?<=[.!?।…])[\"'”’)\]]*\s+")


def opening_hook(script: Any) -> list[str]:
    """The sentences of a script's opening hook: the first two, or about 25 words, whichever is longer.

    "Give Santa a sleigh that can teleport. He'd still be late." is the hook
    of its script; a first sentence alone would be only the setup. When two
    sentences are short, the 25 words run on into the next sentence and stop
    there, mid-sentence if need be.
    """

    flat = " ".join(normalize_unicode(script).split())
    sentences = [part.strip() for part in _HOOK_SENTENCE_RE.split(flat) if part.strip()]
    hook = sentences[:HOOK_MIN_SENTENCES]
    words = sum(len(sentence.split()) for sentence in hook)
    for sentence in sentences[HOOK_MIN_SENTENCES:]:
        room = HOOK_ABOUT_WORDS - words
        if room <= 0:
            break
        part = sentence.split()[:room]
        hook.append(" ".join(part))
        words += len(part)
    return hook


def hook_coverage(title: Any, hook: list[str], ignored: set[str] | frozenset[str] = frozenset()) -> tuple[int, int]:
    """(how many of the hook's content words the title keeps, how many of its sentences it touches).

    The count decides. The second number separates two titles that keep
    equally many words: "Why a teleporting Santa would still be late" keeps
    words of both sentences of its hook, the setup and the turn; "What if
    Santa had a teleporting sleigh?" keeps the setup alone. ``ignored`` are
    stems that are no premise (the names of places and things).
    """

    stems = content_stems(title_body(title)) - set(ignored)
    per_sentence = [content_stems(sentence) - set(ignored) for sentence in hook]
    kept = stems & set().union(*per_sentence) if per_sentence else set()
    return len(kept), sum(1 for sentence in per_sentence if stems & sentence)


def _folded_words(text: Any) -> list[str]:
    return unicode_words(normalize_unicode(text).replace("’", "'").replace("‘", "'"), min_length=1)


def is_whole_quote_title(title: Any, quote: Any) -> bool:
    """Whether a title is the complete quote (emoji, #shorts and punctuation aside) within YouTube's title limit."""

    body = title_body(title)
    words = _folded_words(body)
    return bool(words) and words == _folded_words(quote) and len(body) <= WHOLE_QUOTE_MAX_CHARS


def is_part_of_quote(title: Any, quote: Any) -> bool:
    """Whether a title is a run of the quote's own words that leaves some of the quote out."""

    words, whole = _folded_words(title_body(title)), _folded_words(quote)
    return 0 < len(words) < len(whole) and any(
        whole[start:start + len(words)] == words for start in range(len(whole) - len(words) + 1)
    )


def _whole_quote_chars(brief: dict[str, Any]) -> int:
    """The longest quote that is still the whole title under this brief's title style."""

    if str(brief.get("title_style") or "").startswith("ai_shorts:"):
        from win_engine.generation import ai_shorts_seo

        return int(ai_shorts_seo.WHOLE_QUOTE_TITLE_CHARS)
    return WHOLE_QUOTE_MAX_CHARS


def whole_quote_title(quote: Any, brief: dict[str, Any] | None = None) -> str:
    """The exact quote on one line when it fits a title under this brief's style, else "".

    100 characters, or 90 where the title style adds an emoji and #shorts
    after it (the AI Shorts page): the measure the writer's prompt uses.
    """

    line = " ".join(normalize_unicode(quote).split())
    return line if line and len(line) <= _whole_quote_chars(brief or {}) else ""


def _lead_with(title: str, variants: list[str]) -> list[str]:
    """The chosen title first, then every other alternative once."""

    ordered: list[str] = []
    seen: set[str] = set()
    for value in [title, *variants]:
        key = " ".join(str(value or "").casefold().split())
        if key and key not in seen:
            seen.add(key)
            ordered.append(value)
    return ordered


def _alternatives_request(kept: list[str], rejected: list[dict[str, Any]], *, quote_short: bool,
                          whole_quote_chars: int = WHOLE_QUOTE_MAX_CHARS) -> str:
    """The repair instruction when fewer than three distinct titles passed the gate.

    ``whole_quote_chars`` is how long a quote may be and still be the whole
    title: YouTube's 100 characters, or less where the title style adds an
    emoji and #shorts after it (the AI Shorts page).
    """

    angles = (f": the whole quote when it fits {whole_quote_chars} characters or its punchline clause, its core "
              "line in new words, speaking to the viewer, the feeling it names, a question the viewer asks themselves"
              if quote_short else "")
    faults = [*(["cut the quote mid-phrase, end in '...', stop before the quote's turn, or reverse its meaning"]
                if quote_short else []),
              "read almost like another title",
              "promise advice or a how-to the source does not give",
              "state as fact something the source only imagines or says could happen",
              "add a feeling, time of day, weather, place, number, cause, outcome or claim the source does not state"]
    discarded = "; ".join(
        f"\"{item['title']}\" ({', '.join(item.get('codes') or []) or 'rejected'})"
        for item in rejected[:5] if isinstance(item, dict) and item.get("title")
    )
    return (
        f"Only {len(kept)} distinct title(s) passed the checks: " + "; ".join(f"\"{title}\"" for title in kept)
        + f". Keep them and return five distinct variants in total, each from a different angle{angles}. "
        "Every title keeps one of the source's own key words, in the form the source uses it. No title may "
        + ", ".join(faults[:-1]) + ", or " + faults[-1] + "."
        + (f" These titles were discarded; do not return them: {discarded}." if discarded else "")
    )


def refine_package(package: dict[str, Any], *, script: str, brief: dict[str, Any],
                   language: str, region: str, evidence: dict[str, Any],
                   competitors: list[dict[str, Any]],
                   channel_learning: dict[str, Any] | None = None,
                   local_fallback: bool = False,
                   rejected_titles: list[dict[str, Any]] | None = None,
                   generation_brief: dict[str, Any] | None = None,
                   category: str | None = None,
                   audience_type: str | None = None) -> tuple[dict[str, Any], dict[str, Any]]:
    """Rank existing alternatives, then attempt one repair; retain the stronger valid result.

    ``channel_learning`` carries the recent and published titles a refined
    title must not repeat. ``local_fallback`` marks a package the writer built
    locally; it is ranked but never sent to Gemini, since the writer's own
    request has just failed or been rejected. ``rejected_titles`` are the
    writer's titles its quality gate discarded, with their reason codes; when
    fewer than three titles passed, the repair asks for alternatives that
    avoid them.

    ``generation_brief`` is the brief the writer was given (the creator brief
    plus the research targets and searched phrases chosen for this run) and
    ``category`` and ``audience_type`` are the ones it wrote for; the repair
    request uses them so it is written under the same instructions. Without
    them it falls back to ``brief``, to "quotes" for a quote and no category
    otherwise, and to a general audience. Every check still reads ``brief``.

    Titles are ranked by, in order: the gate passing the package; the gate
    accepting this title; (quote Short) the title being the whole exact quote
    when the quote fits a title; no source rule flagging it; then
    - a quote Short: the whole quote before a part of it, how it carries the
      quote, how much of the creator's angle and first sentence it keeps;
    - any other Short: how much of the script's opening hook it keeps (see
      ``opening_hook`` and ``hook_coverage``), then how much of the creator's
      stated angle;
    - a long video: how much of the creator's angle and the script's first
      sentence it keeps;
    then the scores; and only for a long video, last, the search phrase it
    carries. A Short's order never depends on a search phrase.

    The owner's standing rule for a quote Short is that the exact quote is
    the title. So when the whole quote fits (``whole_quote_title``) and the
    gate accepts it, it leads whatever order the titles came in and whatever
    a paraphrase scores; and when no title is the whole quote, it is added as
    a candidate, word for word, for the gate to judge like any other
    (``trace["whole_quote_added"]``). A quote too long to be a title changes
    nothing here.

    A package's ``thumbnail_lines`` (the writer's line per title) is carried
    through, joined with the lines the one repair request wrote.
    """
    learning = channel_learning or {}
    brief = brief if isinstance(brief, dict) else {}
    short_form = is_short_content(script, brief)
    # A quote Short's titles are ranked by how well they carry the quote
    # (see short_title_fit); a search phrase plays no part in a Short's order.
    short_quote = source_quote(script, brief) if short_form else ""
    scene = " ".join(str(brief.get(field) or "") for field in ("content", "visual_requirements")).strip() or script

    def title_fit(title: Any) -> int:
        return short_title_fit(title, short_quote, scene)

    def evaluate(value: dict[str, Any]) -> dict[str, Any]:
        return evaluate_package_quality(value, script=script, creator_brief=brief,
            language=language, tag_evidence=evidence,
            recent_titles=learning.get("recent_titles") or [],
            published_titles=learning.get("published_titles") or [],
            competitor_titles=[str(row.get("title") or "") for row in competitors])

    def same_title(value: Any) -> str:
        return " ".join(unicode_words(value))

    faithful: dict[str, bool] = {}

    def is_faithful(title: Any) -> bool:
        """No deterministic source rule flags this title; True when the rules cannot be asked."""
        text = normalize_unicode(title)
        if text not in faithful:
            try:
                faithful[text] = _fidelity_issues is None or not _fidelity_issues(
                    text, script=script, brief=brief, kind="title")
            except Exception:
                faithful[text] = True
        return faithful[text]

    # What the video is about, in the creator's words: the stated angle and the
    # first sentence of the script. A place or thing's name is counted apart,
    # so a title that keeps the premise ("humans vanished", "sunny day")
    # leads one that keeps only "New York City".
    angle_sources = [brief.get("unique_angle"), opening_sentence(script or brief.get("content"))]
    name_stems = content_stems(" ".join(source_name_words(script or brief.get("content"), brief.get("unique_angle"))))
    premise_stems = set().union(*(content_stems(text) for text in angle_sources)) - name_stems

    def angle_fit(title: Any) -> tuple[int, int]:
        stems = content_stems(title_body(title))
        return len(stems & premise_stems), len(stems & name_stems)

    # A Short that is not a quote is ranked by its opening hook first: ranked
    # by the angle text and the first sentence together, "Why New York subway
    # pumps remove thirteen million gallons on a typical day" led the title
    # that says what the hook says ("If every human vanished, New York's
    # subway could start flooding on a perfectly sunny day"), and "What if
    # Santa had a teleporting sleigh?" led "Why a teleporting Santa would
    # still be late".
    hook = opening_hook(script or brief.get("content"))
    stated_angle_stems = content_stems(brief.get("unique_angle")) - name_stems
    ranks_by_hook = short_form and not short_quote and bool(hook)

    def hook_fit(title: Any) -> tuple[tuple[int, int], tuple[int, int]]:
        stems = content_stems(title_body(title))
        return hook_coverage(title, hook, name_stems), (len(stems & stated_angle_stems), len(stems & name_stems))

    # The exact quote as a title, when it fits one ("" otherwise).
    quote_title = whole_quote_title(short_quote, brief) if short_quote else ""

    def is_the_quote(title: Any) -> bool:
        return bool(quote_title) and is_whole_quote_title(title, short_quote)

    def quote_order(title: Any, others: list[Any]) -> int:
        """-1 for a part of the quote while the whole quote is on offer and fits a title; 0 otherwise."""
        if not short_quote or not is_part_of_quote(title, short_quote):
            return 0
        return -1 if any(is_whole_quote_title(other, short_quote) for other in others) else 0

    def rank(gate: dict[str, Any], pkg: dict[str, Any]) -> tuple[Any, ...]:
        scores = gate.get("final_seo_quality", {})
        title = float(scores.get("title_score") or 0)
        description = float(scores.get("description_score") or 0)
        tag = float(scores.get("tag_score") or 0)
        lead = normalize_unicode(pkg.get("title"))
        # The title the gate lets through first is the one the creator gets;
        # a package led by a title the gate rejects ("Alone quotes for ...")
        # ranks below the same titles led by one it accepts.
        judged = isinstance(gate.get("accepted_candidates"), list)
        accepted = [item.get("title") for item in gate.get("accepted_candidates") or [] if isinstance(item, dict)]
        leads = not judged or same_title(lead) in {same_title(item) for item in accepted}
        shown = lead if leads or not accepted else accepted[0]
        others = accepted if judged else [lead, *(pkg.get("variants") or [])]
        ranked: list[Any] = [bool(gate.get("passed")), leads]
        if short_quote:
            # The exact quote is the title: led by a paraphrase that scored the
            # same on every other key, the package kept whichever came first.
            ranked.append(is_the_quote(shown))
        ranked.append(is_faithful(shown))
        if short_quote:
            ranked += [quote_order(shown, others), title_fit(shown)]
        ranked += [hook_fit(shown) if ranks_by_hook else angle_fit(shown),
                   min(title, description, tag), title + description + tag]
        if not short_form:
            # Between a long video's titles that are otherwise level, one that
            # carries the phrase viewers search leads. It used to outrank
            # every score, which made the title that led with the main keyword
            # win over a more specific, truthful one ("Download and install
            # OBS Studio..." over "My exact OBS settings..."), and for a Short
            # it put "...Could Flood After Dark" (three words of "new york
            # city") ahead of the titles that said what the script says.
            carries_keyword = title >= _KEYWORD_TITLE_FLOOR and not any(
                isinstance(item, dict) and item.get("code") == "primary_keyword_missing_from_title"
                for item in scores.get("warnings") or []
            )
            ranked += [carries_keyword, title_demand_words(str(pkg.get("title") or ""), evidence)]
        return tuple(ranked)

    def refine_tags_locally(pkg: dict[str, Any]) -> dict[str, Any]:
        pkg_tags = list(pkg.get("tags") or [])
        if not pkg_tags or not evidence:
            return pkg
        selected_keywords = {
            str(item.get("keyword") or "").casefold(): item
            for item in evidence.get("selected_keywords", [])
            if isinstance(item, dict) and item.get("keyword")
        }
        platform_tags = [t for t in pkg_tags if t.lower() in {"yt", "shorts"}]
        # Phrases viewers demonstrably search are kept whatever their heuristic
        # score: pruning "love quotes" (77) to lift the average toward 90
        # improved the number and made the package worse.
        protected = [
            t for t in pkg_tags
            if t.lower() not in {"yt", "shorts"} and selected_keywords.get(t.lower(), {}).get("demand_validated")
        ]
        topic_tags = [t for t in pkg_tags if t.lower() not in {"yt", "shorts"} and t not in protected]
        scored_topics = []
        for t in topic_tags:
            row = selected_keywords.get(t.lower(), {})
            score = float(row.get("keyword_relevance_score") or 0)
            scored_topics.append((t, score))
        avg = sum(s for _, s in scored_topics) / max(len(scored_topics), 1)
        if avg >= TARGET:
            return pkg
        # A Short's tag score is reported, not targeted (target_fields). Its
        # grounded 60s and 70s go only when four strong or searched tags carry
        # it: pruning a December quote's [86, 81, 72, 60] to its top two to
        # lift the average left it as thin as before.
        strong = len(protected) + sum(1 for _, score in scored_topics if score >= _PRUNE_BELOW)
        prune_below = (_WEAK_TAG_SCORE if short_form and strong < _SHORT_STRONG_TAGS_BEFORE_PRUNING
                       else _PRUNE_BELOW)
        # Sort ascending to prune the lowest scoring tags pulling down the average
        scored_topics.sort(key=lambda x: x[1])
        pruned = False
        # At least two grounded tags beyond the validated ones are kept: pruning
        # everything under 90 left a travel vlog with three tags. Below that
        # floor only a genuinely weak interpretation ("forbidden love", 51) goes,
        # and only when validated searches are there to carry the package.
        while scored_topics and (sum(s for _, s in scored_topics) / len(scored_topics)) < TARGET:
            lowest = scored_topics[0][1]
            if lowest >= prune_below:
                break
            if len(scored_topics) > 2 or (protected and lowest < _WEAK_TAG_SCORE):
                scored_topics.pop(0)
                pruned = True
            else:
                break
        # A package still under target keeps its tags. Raw candidates include
        # phrases the final selector rejected; promoting one here would bypass
        # its relevance, quote-copy and diversity checks.
        if not pruned:
            return pkg
        kept = {t for t, _ in scored_topics} | set(protected) | set(platform_tags)
        return {**pkg, "tags": [t for t in pkg_tags if t in kept]}

    def fit_order(pkg: dict[str, Any], pkg_gate: dict[str, Any]) -> tuple[dict[str, Any], dict[str, Any]]:
        """The chosen title first, then the alternatives a source rule does not flag before any it does.

        A quote Short's alternatives also follow how they carry the quote,
        the whole quote before a part of it; any other Short's follow how much
        of the opening hook, then of the creator's angle, they keep, so the
        second option is the next most accurate title. A long video's keep
        the writer's order.
        """
        variants = list(pkg.get("variants") or [])

        def order(title: Any) -> tuple[Any, ...]:
            if short_quote:
                return is_the_quote(title), is_faithful(title), quote_order(title, variants), title_fit(title)
            if ranks_by_hook:
                return is_faithful(title), hook_fit(title)
            return (is_faithful(title), angle_fit(title)) if short_form else (is_faithful(title),)

        ordered = sorted(variants, key=order, reverse=True)
        reordered = {**pkg, "variants": _lead_with(pkg.get("title", ""), ordered)}
        return (pkg, pkg_gate) if reordered["variants"] == pkg.get("variants") else (reordered, evaluate(reordered))

    def keeps_description(new_gate: dict[str, Any], old_gate: dict[str, Any]) -> bool:
        """A repaired title is never bought with a description that drops under the target.

        The repair rewrites both; titles are ranked by accuracy and angle
        before the scores, so without this a title one word closer to the
        angle could bring a weaker description with it.
        """
        if not old_gate.get("passed"):
            return True
        old = (old_gate.get("final_seo_quality") or {}).get("description_score")
        new = (new_gate.get("final_seo_quality") or {}).get("description_score")
        return old is None or new is None or float(new) >= min(float(old), TARGET)

    def best_lead(pkg: dict[str, Any], pkg_gate: dict[str, Any]) -> tuple[dict[str, Any], dict[str, Any]]:
        """``pkg`` led by whichever of its own titles ranks highest; the first keeps a tie."""
        for title in dict.fromkeys([pkg.get("title", ""), *(pkg.get("variants") or [])]):
            candidate = {**pkg, "title": title, "variants": _lead_with(title, pkg.get("variants") or [])}
            candidate_gate = evaluate(candidate)
            if rank(candidate_gate, candidate) > rank(pkg_gate, pkg):
                pkg, pkg_gate = candidate, candidate_gate
        return pkg, pkg_gate

    def accepted_titles(pkg_gate: dict[str, Any]) -> list[str]:
        return [item["title"] for item in pkg_gate.get("accepted_candidates") or []
                if isinstance(item, dict) and item.get("title")]

    def with_alternatives(pkg: dict[str, Any], pkg_gate: dict[str, Any],
                          extra: list[str]) -> tuple[dict[str, Any], dict[str, Any]]:
        """``pkg`` with the titles of ``extra`` that pass beside its own, five at most.

        Kept only when more titles pass and the package ranks no lower: the
        repair's alternatives were discarded whenever its whole package did not
        outrank the current one, which left a quote Short with two titles.
        """
        merged = {**pkg, "variants": _lead_with(pkg.get("title", ""), [*(pkg.get("variants") or []), *extra])}
        merged_gate = evaluate(merged)
        passing = accepted_titles(merged_gate)
        if len(passing) <= len(accepted_titles(pkg_gate)) or rank(merged_gate, merged) < rank(pkg_gate, pkg):
            return pkg, pkg_gate
        merged = {**pkg, "title": passing[0], "variants": passing[:5]}
        return merged, evaluate(merged)

    def with_whole_quote(pkg: dict[str, Any], pkg_gate: dict[str, Any]) -> tuple[dict[str, Any], dict[str, Any], bool]:
        """``pkg`` with the exact quote among its titles when it fits one, none is it yet and the gate accepts it."""
        titles = [pkg.get("title", ""), *(pkg.get("variants") or [])]
        if not quote_title or any(is_the_quote(title) for title in titles):
            return pkg, pkg_gate, False
        candidate_title = quote_title
        if str(brief.get("title_style") or "").startswith("ai_shorts:"):
            # The AI Shorts page ends every title with an emoji and #shorts.
            from win_engine.generation import ai_shorts_seo

            candidate_title = ai_shorts_seo.style_title(quote_title, short_quote, brief, learning.get("recent_titles") or [])
        # Five titles at most: the quote takes the last alternative's place.
        kept = _lead_with(pkg.get("title", ""), pkg.get("variants") or [])[:4]
        candidate = {**pkg, "variants": [*kept, candidate_title]}
        candidate_gate = evaluate(candidate)
        if same_title(candidate_title) not in {same_title(title) for title in accepted_titles(candidate_gate)}:
            return pkg, pkg_gate, False
        return candidate, candidate_gate, True

    best = deepcopy(package)
    gate = evaluate(best)
    original_tag_score = (gate.get("final_seo_quality") or {}).get("tag_score")
    # Check local tag refinement first
    candidate_tag_pkg = refine_tags_locally(best)
    if candidate_tag_pkg != best:
        candidate_tag_gate = evaluate(candidate_tag_pkg)
        if rank(candidate_tag_gate, candidate_tag_pkg) > rank(gate, best):
            best, gate = candidate_tag_pkg, candidate_tag_gate
    best, gate, quote_added = with_whole_quote(best, gate)
    best, gate = best_lead(best, gate)
    best, gate = fit_order(best, gate)
    trace: dict[str, Any] = {"target": TARGET, "attempted": False, "accepted": False,
                             "before": deepcopy(gate.get("final_seo_quality", {}))}
    if quote_added:
        trace["whole_quote_added"] = True
    scores = gate.get("final_seo_quality", {})
    # Only a measured shortfall is worth a repair request: a score the local
    # check cannot measure (a Tamil title) would not show any improvement,
    # a Short's tag score is not targeted at all, and a quote Short's title
    # is judged by its pass/fail checks rather than a word-overlap score.
    targeted = target_fields(short_form, bool(short_quote))
    below_target = any(scores.get(field) is not None and float(scores[field]) < TARGET for field in targeted)
    # The writer asks for five titles; when fewer than three passed, the one
    # repair asks for the missing alternatives rather than accepting two.
    few_titles = any(isinstance(item, dict) and item.get("code") == "fewer_legitimate_alternatives"
                     for item in gate.get("warnings") or [])
    # Copy the gate rejected for what it says against the script (a description
    # that states an imagined event as fact) gets the one repair too.
    source_faults = list(dict.fromkeys(
        str(item.get("code")) for item in gate.get("issues") or []
        if isinstance(item, dict) and item.get("code") in SOURCE_FIDELITY_CODES
    ))
    needs_repair = below_target or few_titles or bool(source_faults)
    if needs_repair and local_fallback:
        trace["skipped_reason"] = "writer_used_local_fallback"
    elif needs_repair and not gemini_client.is_available():
        trace["skipped_reason"] = "provider_not_configured"
    elif needs_repair and gemini_client.provider_health().get("cooldown_active"):
        trace["skipped_reason"] = "provider_cooling_down"
    elif needs_repair:
        trace["attempted"] = True
        feedback = []
        if source_faults:
            feedback.append({"message":
                "The previous copy was rejected for what it says against the script ("
                + ", ".join(code.replace("_", " ") for code in source_faults)
                + "). Rewrite the title and description so every statement is one the script makes. " + _SOURCE_RULES})
        if below_target:
            feedback.append({"message":
                "Rewrite the title and description so every statement is one the script makes, in natural wording, "
                "and so the two say complementary things. " + ("" if source_faults else _SOURCE_RULES + " ")
                + "Keep exact on-screen text in the description, followed by one useful non-repetitive sentence. "
                "Avoid vague hooks, invented claims and keyword stuffing. "
                "Measured scores: " + ", ".join(
                    f"{label}={'not measured' if scores.get(field) is None else scores.get(field)}"
                    for label, field in (("title", "title_score"), ("description", "description_score"), ("tags", "tag_score"))
                    if field in targeted
                ) + "; target 90 each."})
        if few_titles:
            feedback.append({"message": _alternatives_request(accepted_titles(gate), rejected_titles or [],
                                                              quote_short=bool(short_quote),
                                                              whole_quote_chars=_whole_quote_chars(brief))
                             + ("" if source_faults or below_target else " " + _SOURCE_RULES)})
        trace["repair_reasons"] = [name for name, wanted in (
            ("source_fidelity", bool(source_faults)), ("below_target", below_target), ("few_titles", few_titles),
        ) if wanted]
        unrepaired = best
        written_lines: dict[str, str] = {}
        # The repair is written under the writer's own instructions: its brief
        # (research targets and searched phrases included), category and
        # audience. It used to get the bare creator brief and no category
        # unless the video was a quote.
        writer_brief = generation_brief if isinstance(generation_brief, dict) and generation_brief else brief
        repaired = generate_one(script, competitors, language=language, region=region,
            audience_type=str(audience_type or "general"),
            category=category or ("quotes" if brief.get("exact_quote") else None),
            creator_brief=writer_brief, channel_learning=learning, temperature=0.2, max_tokens=2200,
            repair_feedback=feedback, previous_package=best)
        # Attempts, retries and status of this request, so the caller can add
        # it to the package's Gemini totals whether or not it succeeded.
        trace["provider_call"] = dict(
            (repaired or {}).pop("_provider_trace", None) or gemini_client.last_generation_diagnostic()
        )
        if repaired:
            if isinstance(repaired.get("thumbnail_lines"), dict):
                written_lines = dict(repaired["thumbnail_lines"])
            # Writer suggestions cannot bypass the research tag selector.
            repaired["tags"], repaired["hashtags"] = best["tags"], best["hashtags"]
            repaired_tag_pkg = refine_tags_locally(repaired)
            for title in dict.fromkeys([repaired_tag_pkg.get("title", ""), *(repaired_tag_pkg.get("variants") or [])]):
                candidate = {**repaired_tag_pkg, "title": title,
                             "variants": _lead_with(title, repaired_tag_pkg.get("variants") or [])}
                cand_gate = evaluate(candidate)
                if keeps_description(cand_gate, gate) and rank(cand_gate, candidate) > rank(gate, best):
                    best, gate = candidate, cand_gate
                    trace["accepted"] = True
            if few_titles:
                count = len(accepted_titles(gate))
                best, gate = with_alternatives(best, gate, [
                    unrepaired.get("title", ""), *(unrepaired.get("variants") or []),
                    repaired_tag_pkg.get("title", ""), *(repaired_tag_pkg.get("variants") or []),
                ])
                if len(accepted_titles(gate)) > count:
                    trace["accepted"] = True
                    trace["alternatives_added"] = len(accepted_titles(gate)) - count
                    # An added alternative may be the most accurate title of all.
                    best, gate = best_lead(best, gate)
            if trace["accepted"]:
                # The repaired titles may have come back without the quote.
                best, gate, added_again = with_whole_quote(best, gate)
                if added_again:
                    trace["whole_quote_added"] = True
                    best, gate = best_lead(best, gate)
                best, gate = fit_order(best, gate)
        if written_lines or isinstance(package.get("thumbnail_lines"), dict):
            # The writer's thumbnail line for each title, whichever request
            # wrote the title: the package may end with titles of both.
            best = {**best, "thumbnail_lines": {**(package.get("thumbnail_lines") or {}), **written_lines}}
    trace["after"] = deepcopy(gate.get("final_seo_quality", {}))
    pruned = [tag for tag in package.get("tags") or [] if tag not in (best.get("tags") or [])]
    if pruned:
        # Lets the final target see the score before pruning (see enforce_quality_target).
        trace["pruned_tags"] = pruned
        trace["tag_score_before_pruning"] = original_tag_score
    return best, trace
