from __future__ import annotations

import inspect
import logging
import re
from typing import Any, Dict

from win_engine.analysis.intent_classifier import classify_intent
from win_engine.analysis.creator_brief import creator_topic
from win_engine.analysis.generation_quality import (
    apply_quality_gate,
    description_chapter_labels,
    description_prose,
    description_review_text,
    evaluate_package_quality,
    filter_source_hashtags,
    focused_short_hashtags,
    is_short_content,
    recount_tag_section,
    refresh_verdict_text,
)
from win_engine.analysis.package_builder import (
    NO_THUMBNAIL_LINE_NOTE,
    build_title_thumbnail_packages,
    creator_concern_sentence,
    creator_line_concern,
    creator_overlay_text,
    is_filler_phrase,
    package_thumbnail_texts,
    refused_thumbnail_rows,
    shipped_thumbnail_texts,
    thumbnail_text_candidates,
    title_clause_lines,
    title_gate_status,
)
from win_engine.analysis.strategy_layer import build_content_graph_strategy
from win_engine.analysis.retention_assistant import analyze_retention_assistant
from win_engine.analysis.keyword_research import (
    confirm_final_tag_demand, hashtag_source_tags, narration_text, observed_suggestions, select_final_tags,
    synchronize_tag_evidence,
)
from win_engine.analysis.research_planner import brief_research_text
from win_engine.analysis.source_cues import source_quote, timestamp_line
from win_engine.analysis.text_tokens import normalize_unicode, unicode_words
from win_engine.analysis.upload_checklist import build_upload_checklist
from win_engine.analysis.topic_lock import (
    is_junk_tag,
    extract_main_topic,
    force_hashtags,
    force_topic_in_description,
    force_topic_in_title,
    infer_category,
    normalize_hashtag,
    normalize_risk_terms,
    source_casing_map,
    unsupported_risk_terms,
)
from win_engine.core.schemas import AnalyzeResponse
from win_engine.feedback.evidence_policy import EARLY_SIGNAL_MIN_SAMPLES
from win_engine.feedback.history_store import HistoryStore
from win_engine.feedback.learning_engine import build_feedback_package
from win_engine.generation.automation_engine import build_automation_workflow
from win_engine.generation.expansion_engine import build_binge_bridge, build_session_expansion, chapter_block
from win_engine.generation.strategy_engine import (
    build_seo_package, description_refusal, resolve_output_language, source_only_description,
    source_only_fallbacks, title_quality_score,
)
from win_engine.generation.quality_refinement import refine_package, enforce_quality_target
from win_engine.ingestion.youtube_client import DETAIL_FIELDS
from win_engine.llm import fidelity_judge
from win_engine.llm.seo_writer import with_extra_call


logger = logging.getLogger(__name__)

# Why the writer used its local package, keyed by the provider status or the
# strategy stage's fallback reason. A quality rejection is the only case where
# Gemini actually produced a package.
_QUALITY_FALLBACK_REASONS = {
    "quality_gate_rejection", "gemini_invalid_repair_response",
    "final_quality_red", "final_quality_red_after_deterministic_fallback",
}
_PROVIDER_FALLBACK_CAUSES = {
    "gemini_unavailable": "Gemini is not configured",
    "gemini_cooldown": "Gemini is paused after repeated failures",
    "gemini_rate_limited": "Gemini rate-limited the request",
    "gemini_timeout": "Gemini timed out",
    "gemini_transport_error": "Gemini could not be reached",
    "gemini_permanent_error": "Gemini rejected the request (check the API key and model)",
    "gemini_invalid_response": "Gemini returned an unusable response",
    "gemini_truncated": "Gemini's response was cut off",
    "gemini_application_error": "The Gemini request failed",
    # Research runs first on the same per-request allowance (it leaves the
    # writer a reserve), and the writer's own repairs share it; the generic
    # warning hid that the writer was refused a call.
    "gemini_budget_exhausted": "This request's Gemini call allowance ran out before the writer produced a package",
}


def _without_risk_terms(titles: list[str], source: str) -> list[str]:
    """Titles that add no risk phrase; reworded only when none is clean.

    Rewording mid-title reads badly ("Get earn diamonds safely?"), so a clean
    alternative is preferred whenever one exists.
    """

    clean = [title for title in titles if not unsupported_risk_terms(title, source)]
    return clean or [normalize_risk_terms(title, source=source) for title in titles]


def _youtube_safe(text: str) -> str:
    """YouTube rejects "<" and ">" in a title or description ("<3", "->")."""

    return text.replace("<", "‹").replace(">", "›")


def _fallback_warning(trace: dict[str, Any]) -> str:
    """Why this run shipped the local package, as the writer's diagnostics recorded it."""

    status = str(trace.get("status") or "")
    reason = str(trace.get("fallback_reason") or "")
    # A rejected local package rewrites the fallback reason to
    # "final_quality_red", but the provider status still says why Gemini
    # produced nothing in the first place.
    if trace.get("initial_quality_rejection") or (
        reason in _QUALITY_FALLBACK_REASONS and status not in _PROVIDER_FALLBACK_CAUSES
    ):
        cause = "No Gemini package passed the local validation checks"
    else:
        cause = (_PROVIDER_FALLBACK_CAUSES.get(status) or _PROVIDER_FALLBACK_CAUSES.get(reason)
                 or "Gemini did not return a usable package")
    return f"{cause}, so this run used the content-specific local fallback."


# The owner's fixed tags: on every Short, last, and never a thumbnail or follow-up phrase.
_FIXED_TAGS = ("yt", "shorts")
_SHORTS_HASHTAGS = {"#shorts", "#short", "#ytshorts", "#youtubeshorts"}
# The model review reads at most this many texts in one request
# (fidelity_judge refuses a longer list): the titles and the description
# first, then the thumbnail lines.
_REVIEW_MAX_ITEMS = 24
_REVIEW_MAX_TITLES = 12
# How many of a title's own thumbnail lines the review reads besides the one
# assigned to it, so the line that moves up when a title is rejected was read too.
_REVIEW_SPARE_LINES = 3
# Titles an earlier stage refused that the final result still lists, with their reasons.
_LISTED_REJECTED_TITLES = 6
_NO_TITLE_TO_PICK = "No title passed the final accuracy and format checks, so there is none to pick or to test."
_NO_OTHER_CHANNEL_RETENTION = (
    "This package is for another channel, so the connected channel's retention history was not applied."
)
# The feedback blocks average the wording score of every package saved in this
# tool. They are not one channel's results, and say so.
_RUNS_SCOPE_NOTE = (
    "Averages cover every package saved in this tool, whichever channel it was for. "
    "They compare wording scores only; no published video's result is read."
)
_OTHER_CHANNEL_TITLES_NOTE = (
    " Titles of earlier packages are left out here, because this package is for another channel and "
    "they were written for a different one."
)
# How many times the gate may judge replaced thumbnail lines before the stage
# stops replacing and ships no line for a package that still has none clean.
_THUMBNAIL_ROUNDS = 4
# Model review requests per package: the one review, and one more for copy the
# tool put in after it (source-only titles, a recovered description).
_MAX_REVIEW_REQUESTS = 2
# What the writer stage's own verdict is, said beside it in the trace: five
# tests (and a reader of the trace) took "GREEN" there for the package's verdict.
_WRITER_VERDICT_STAGE = "writer_stage_rules_and_format"
_WRITER_VERDICT_NOTE = (
    "The writer stage's own reading of rules and format, before refinement, the model review and the final "
    "tag check. It is not the package's verdict: that is final_quality_verdict."
)


def runs_scope_fields(channel_scope: str = "") -> dict[str, str]:
    """``runs_scope`` and ``runs_scope_note`` for a block that averages or lists earlier saved packages."""

    note = _RUNS_SCOPE_NOTE + (_OTHER_CHANNEL_TITLES_NOTE if channel_scope == "other" else "")
    return {"runs_scope": "all_saved_packages", "runs_scope_note": note}


def _current_timing(upload_timing: Any) -> dict[str, Any]:
    """The posting-time answer of this request, saying outright that it is not a stale one.

    An answer computed with today's method carries ``stale: False`` from
    strategy_layer.build_upload_timing; one that reached this stage without
    the key (a caller's own research payload) gains it, so a reader never has
    to guess. An empty answer (a path that computes no timing) stays empty.
    An answer from another method (an old slot passed in with the research)
    is never saved as it came: it is neutralised and marked stale
    (strategy_layer.stale_timing_view), so an old "Wednesday 10 PM" is a
    record and not advice.
    """

    if not isinstance(upload_timing, dict) or not upload_timing:
        return {}
    try:
        from win_engine.analysis.strategy_layer import stale_timing_view, timing_is_current
    except ImportError:  # pragma: no cover - only on a partial install
        return upload_timing
    if timing_is_current(upload_timing):
        return upload_timing if "stale" in upload_timing else {**upload_timing, "stale": False}
    return stale_timing_view(upload_timing)


def _line_key(text: Any) -> str:
    """A line as package_builder compares it: its words, whatever the punctuation or case."""

    return " ".join(unicode_words(text, min_length=1))


def _words_of(text: Any) -> tuple[str, ...]:
    return tuple(unicode_words(text, min_length=1))


def _writer_lines(*sources: Any) -> dict[str, str]:
    """The writer's thumbnail line per title, later sources (the repair request) over earlier ones."""

    lines: dict[str, str] = {}
    for source in sources:
        if isinstance(source, dict):
            lines.update({key: line for key, line in source.items()
                          if isinstance(key, str) and isinstance(line, str) and line.strip()})
    return lines


def _rule_refused_lines(lines: list[str], script: str, brief: dict[str, Any] | None) -> list[dict[str, Any]]:
    """Rows (kind, text, code, reason) for the creator's own thumbnail lines the source rules refuse.

    The package builder leaves such a line out before any gate sees it, so
    without these rows the creator's text would vanish with no reason given.
    """

    try:
        from win_engine.analysis.source_fidelity import fidelity_findings
    except Exception as exc:  # the rules cannot be asked: nothing is refused on a guess
        logger.warning("Thumbnail lines could not be checked against the source rules: %s", type(exc).__name__)
        return []
    rows: list[dict[str, Any]] = []
    for line in lines:
        try:
            findings = fidelity_findings(line, script=script, brief=brief, kind="thumbnail")
        except Exception as exc:
            logger.warning("A thumbnail line could not be checked against the source rules: %s", type(exc).__name__)
            findings = []
        rows.extend({"kind": "thumbnail", "text": line, "code": str(item.get("code") or ""),
                     "reason": str(item.get("message") or "")} for item in findings if isinstance(item, dict))
    return rows


def _is_own_words(text: str, script: str, brief: dict[str, Any] | None) -> bool:
    """Whether copy is only whole sentences of the creator's source, as the gate decides it (is_source_verbatim)."""

    try:
        from win_engine.analysis.source_fidelity import is_source_verbatim

        return bool(is_source_verbatim(text, script, brief))
    except Exception as exc:  # cannot be decided: the review reads the text
        logger.warning("Source-verbatim check failed: %s", type(exc).__name__)
        return False


# Why a thumbnail line the review "supported" is still not used.
_THUMBNAIL_NOT_VERIFIED_REASON = (
    "The model review accepted this line without quoting words of your script that say it, so it was not used."
)


_CREATOR_LINE_NOT_VERIFIED_REASON = (
    "The model review agreed with this line but quoted no words of your script that say it. "
    "It is your own line, so it is kept."
)


def _unverified_thumbnail_rows(gate: dict[str, Any], review: dict[str, Any]) -> list[dict[str, Any]]:
    """Thumbnail lines a completed review left unverified, as rows the builder then treats as refused.

    Read from the gate's own result: its ``accepted_without_evidence`` rows
    and the ``unverified`` list of its ``claims_not_verified`` note. Only
    when the review ran to the end: with no review at all nothing was read,
    the titles say so, and taking every thumbnail line away would add nothing.
    """

    if not isinstance(review, dict) or review.get("status") != "reviewed":
        return []
    sections = gate.get("sections") if isinstance(gate.get("sections"), dict) else {}
    accuracy = sections.get("accuracy") if isinstance(sections.get("accuracy"), dict) else {}
    listed = [*(accuracy.get("accepted_without_evidence") or [])]
    for item in gate.get("warnings") or []:
        if isinstance(item, dict) and item.get("code") == "claims_not_verified":
            listed.extend(item.get("unverified") or [])
    return [
        {"kind": "thumbnail", "text": row["text"], "code": "thumbnail_not_verified",
         "reason": _THUMBNAIL_NOT_VERIFIED_REASON}
        for row in listed
        if isinstance(row, dict) and row.get("kind") == "thumbnail" and isinstance(row.get("text"), str) and row["text"]
    ]


def _refused_description_rows(gate: dict[str, Any], prose: str) -> list[dict[str, Any]]:
    """Why a gate refused the description, as rows the last gate can list once it is replaced."""

    quality = gate.get("final_seo_quality") if isinstance(gate.get("final_seo_quality"), dict) else {}
    return [
        {"kind": "description", "text": prose, "code": str(item.get("code") or ""),
         "reason": str(item.get("message") or "")}
        for item in [*(gate.get("issues") or []), *(quality.get("critical_issues") or [])]
        if isinstance(item, dict) and item.get("field") == "description" and item.get("severity", "error") == "error"
    ]


def _without_refused_lines(packages: list[dict[str, Any]], refused_keys: set[str]) -> bool:
    """Take a refused thumbnail line off every package that still carries one; True when any did."""

    changed = False
    for package in packages:
        text = str(package.get("thumbnail_text") or "")
        if not text or _line_key(text) not in refused_keys:
            continue
        if package.get("thumbnail_source") == "creator_direction":
            # The creator's own line is never taken off: it ships with its concern.
            continue
        changed = True
        package.setdefault("thumbnail_text_replaced", text)
        package["thumbnail_text"], package["thumbnail_source"] = "", "none"
        package["thumbnail_note"] = " ".join(
            part for part in (NO_THUMBNAIL_LINE_NOTE, str(package.get("thumbnail_note") or "")) if part)
    return changed


def _set_creator_concern(package: dict[str, Any], concern: dict[str, Any] | None) -> None:
    """Put the last word on the creator's own line onto its package: the concern and the note's first sentence."""

    old = package.pop("thumbnail_concern", None)
    note = str(package.get("thumbnail_note") or "")
    if isinstance(old, dict) and note.startswith(creator_concern_sentence(old)):
        note = note[len(creator_concern_sentence(old)):].strip()
    if concern:
        package["thumbnail_concern"] = dict(concern)
        note = " ".join(part for part in (creator_concern_sentence(concern), note) if part)
    if note:
        package["thumbnail_note"] = note
    else:
        package.pop("thumbnail_note", None)


def _creator_concern_note(packages: list[dict[str, Any]]) -> dict[str, Any] | None:
    """An information note when the creator's own thumbnail text ships with a concern.

    The creator chose the line, so it is on the first package exactly as
    written. When a rule or the model review objected, the creator is told
    which text, what was said and by whom; nothing is swapped or removed.
    """

    first = packages[0] if packages and isinstance(packages[0], dict) else {}
    concern = first.get("thumbnail_concern")
    if first.get("thumbnail_source") != "creator_direction" or not isinstance(concern, dict):
        return None
    line = str(first.get("thumbnail_text") or "")
    sentence = creator_concern_sentence(concern)
    told = sentence[len("You wrote this line. "):] if sentence.startswith("You wrote this line. ") else sentence
    return {"code": "creator_thumbnail_text_concern", "field": "thumbnail", "severity": "info",
            "message": f"Your own thumbnail text \"{line}\" is on package A as you wrote it. {told}",
            "thumbnail_text": line, "reason_code": str(concern.get("code") or ""),
            "found_by": str(concern.get("found_by") or ""), "contradiction": bool(concern.get("contradiction")),
            "kept": True}


def _mark_kept_by_creator(gate: dict[str, Any], kept_key: str) -> dict[str, Any]:
    """The gate result with the creator's kept line marked in ``sections.accuracy.rejected``.

    The gate lists the row as replaced because the line was not among the
    texts it judged; it was kept, not replaced: ``replaced`` False and
    ``kept_by_creator`` True.
    """

    sections = gate.get("sections") if isinstance(gate.get("sections"), dict) else None
    accuracy = sections.get("accuracy") if sections and isinstance(sections.get("accuracy"), dict) else None
    rows = accuracy.get("rejected") if accuracy else None
    if not kept_key or not isinstance(rows, list):
        return gate
    marked = [
        {**row, "replaced": False, "kept_by_creator": True}
        if isinstance(row, dict) and row.get("kind") == "thumbnail" and _line_key(row.get("text")) == kept_key
        else row
        for row in rows
    ]
    return {**gate, "sections": {**sections, "accuracy": {**accuracy, "rejected": marked}}}


def _title_key(title: Any) -> str:
    return normalize_unicode(title).casefold()


def _accepted_titles(gate: dict[str, Any]) -> list[str]:
    return [str(item["title"]) for item in gate.get("accepted_candidates") or []
            if isinstance(item, dict) and item.get("title")]


def _earlier_rejected_titles(seo_package: dict[str, Any], known: list[str]) -> list[str]:
    """Titles an earlier stage refused (the writer's own checks, the writer-stage gate), newest stage first.

    The final gate judges them again only so its result can list them with
    their reasons; they are never candidates.
    """

    trace = seo_package.get("generation_trace") if isinstance(seo_package.get("generation_trace"), dict) else {}
    gate = seo_package.get("generation_quality") if isinstance(seo_package.get("generation_quality"), dict) else {}
    seen = {_title_key(title) for title in known}
    found: list[str] = []
    for row in [*(gate.get("rejected_candidates") or []), *(trace.get("rejected_titles") or [])]:
        title = _youtube_safe(str(row.get("title") or "").strip()) if isinstance(row, dict) else ""
        if title and _title_key(title) not in seen:
            seen.add(_title_key(title))
            found.append(title)
    return found[:_LISTED_REJECTED_TITLES]


def _without_shorts_hashtag(hashtags: list[str]) -> list[str]:
    """A long video's hashtags: #shorts on a video that is not a Short would mislabel it."""

    return [tag for tag in hashtags if str(tag).casefold() not in _SHORTS_HASHTAGS]


def _fixed_tags_last(tags: list[str], short_form: bool) -> list[str]:
    """A Short's tags with yt and shorts present and last; any other video's tags as they are."""

    if not short_form:
        return list(tags)
    return [*(tag for tag in tags if str(tag).casefold() not in _FIXED_TAGS), *_FIXED_TAGS]


def _titles_for_review(candidates: list[str], rules_gate: dict[str, Any]) -> list[str]:
    """The titles the model review reads: every one the rules did not already refuse for its own wording.

    A title refused only as a near-copy of an accepted one is read too: it
    takes that title's place if the review rejects it.
    """

    refused = {
        _title_key(item.get("title")) for item in rules_gate.get("rejected_candidates") or []
        if isinstance(item, dict) and any(
            isinstance(reason, dict) and reason.get("code") != "semantic_duplicate" for reason in item.get("issues") or []
        )
    }
    return [title for title in candidates if _title_key(title) not in refused][:_REVIEW_MAX_TITLES]


def _review_thumbnail_lines(
    titles: list[str], brief: dict[str, Any] | None, focus: list[str], assigned: list[str], room: int,
    writer_lines: dict[str, str] | None = None,
) -> list[str]:
    """The thumbnail lines the model review reads, the ones most likely to ship first, ``room`` at most.

    The lines assigned to the packages, then each title's first complete
    clause, then each title's next candidates (the creator's text, the
    writer's line, further clauses): a line that takes a refused one's place
    must be one the review read.
    """

    fallbacks = [line for title in titles for line in title_clause_lines(title, brief)[:1]]
    spares = [line for title in titles
              for line in thumbnail_text_candidates(title, brief, focus, writer_lines)[:_REVIEW_SPARE_LINES]]
    return list(dict.fromkeys([*shipped_thumbnail_texts(assigned), *fallbacks, *spares]))[:max(room, 0)]


def _thumbnail_titles(
    line_titles: list[str], assigned: list[str], titles: list[str], sent: list[str],
    brief: dict[str, Any] | None, focus: list[str], writer_lines: dict[str, str] | None,
) -> dict[str, str]:
    """For each thumbnail line sent to the review, the title it sits beside (``thumbnail_titles``).

    ``assigned`` are the lines of ``package_thumbnail_texts(line_titles)``,
    one per distinct title: the creator's own line belongs to the first
    title, package A. A spare line belongs to the title it was made for. The
    review reads a line together with its title, which carries the framing.
    """

    seen: set[str] = set()
    distinct = [title for title in (str(item or "").strip() for item in line_titles)
                if title and not (title.casefold() in seen or seen.add(title.casefold()))]
    beside: dict[str, str] = {}
    for title, line in zip(distinct, assigned):
        if line:
            beside.setdefault(line, title)
    for title in dict.fromkeys([*distinct, *titles]):
        for line in [*title_clause_lines(title, brief)[:1],
                     *thumbnail_text_candidates(title, brief, focus, writer_lines)]:
            beside.setdefault(line, title)
    return {line: beside[line] for line in sent if line in beside}


def _takes_keyword(function: Any, name: str) -> bool:
    """Whether a callable accepts the keyword: an older review function (or a stand-in for it) may not."""

    target = getattr(function, "side_effect", None) if hasattr(function, "mock_calls") else None
    target = target if callable(target) else function
    try:
        parameters = inspect.signature(target).parameters
    except (TypeError, ValueError):
        return False
    return name in parameters or any(item.kind is item.VAR_KEYWORD for item in parameters.values())


def _label_key(label: Any) -> str:
    """A tag or hashtag as its letters and digits only: "hide and seek" and "#HideAndSeek" are one label."""

    return "".join(unicode_words(label, min_length=1)).casefold()


def _merged_review(first: dict[str, Any], second: dict[str, Any]) -> dict[str, Any]:
    """Two reviews of one package as one result: every item of both, "reviewed" only when both were.

    The first review's answers for the tags and hashtags (``label_review``,
    ``irrelevant_tags``, ``irrelevant_hashtags``) are kept as they are: the
    second request sends no labels, and the final gate ships a tag on
    probation only when the review read it. When the second request could
    not be answered the result is "unavailable" with that request's reason,
    which is the plain reason the creator reads; the gate then also drops
    the tags on probation, as it does after any review that did not finish.
    """

    both = first.get("status") == "reviewed" and second.get("status") == "reviewed"
    return {
        **first,
        "status": "reviewed" if both else "unavailable",
        "reason": "" if both else str(second.get("reason") or first.get("reason") or "review_unavailable"),
        "model": second.get("model") or first.get("model"),
        "items": [*(first.get("items") or []), *(second.get("items") or [])],
    }


def package_upload_checklist(
    *, creator_brief: dict[str, Any] | None, title: str, description: str, tags: list[str], hashtags: list[str],
    packages: list[dict[str, Any]], gate: dict[str, Any], channel_scope: str, video_language: str = "",
) -> list[dict[str, Any]]:
    """The before-upload checklist for a finished package (analysis.upload_checklist)."""

    brief = dict(creator_brief) if isinstance(creator_brief, dict) else {}
    if video_language:
        brief.setdefault("video_language", video_language)
    return build_upload_checklist(
        creator_brief=brief,
        package={"title": title, "description": description, "tags": tags, "hashtags": hashtags,
                 # A package with no thumbnail line (thumbnail_source "none") has no text to list.
                 "thumbnail_texts": shipped_thumbnail_texts([item for item in packages if isinstance(item, dict)])},
        gate=gate,
        channel_scope=channel_scope or str(brief.get("channel_scope") or "connected"),
    )


def generate_seo_suggestions(
    script: str,
    research: dict[str, object],
    context: dict[str, Any] | None = None,
) -> Dict[str, object]:
    """Generate first-pass SEO suggestions from local research signals.

    The writer stage records its run before refinement and the final gate
    have judged the package, so a failure after that point left an
    intermediate package in History (a forced refinement failure left one
    saved run). A run recorded by a stage that then fails is removed again,
    as the AI Shorts stage already does for its own runs.
    """
    history_store = research.get("history_store")
    if not isinstance(history_store, HistoryStore):
        raise ValueError("History store missing from research payload.")
    with history_store.recording_runs() as recorded:
        try:
            return _generate_seo_suggestions(script, research, context)
        except Exception:
            if recorded:
                logger.exception("The package stage failed; its History runs %s are removed.", recorded)
                history_store.delete_analysis_runs(recorded)
            raise


def _generate_seo_suggestions(
    script: str,
    research: dict[str, object],
    context: dict[str, Any] | None = None,
) -> Dict[str, object]:
    """The package stage proper; generate_seo_suggestions removes its History run when it fails."""

    # The creator's words reach analysis, the prompts and History as written.
    # Rewriting risky phrases here turned "never install a mod apk" into
    # "never install a official method"; the generated copy is constrained
    # after refinement instead.
    script_text = (script or "").strip()

    ctx = context or {}
    # "auto" is resolved to the video's language exactly as the writer stage
    # resolves it: the literal "auto" matched no package, so the one the UI
    # shows kept the writer's copy, unrefined and never risk-filtered or gated.
    selected_language = resolve_output_language(ctx)
    creator_brief = ctx.get("creator_brief")
    topic_source = brief_research_text(
        script_text,
        creator_brief if isinstance(creator_brief, dict) else None,
    )
    category = infer_category(topic_source, hint=ctx.get("category"))
    main_topic = creator_topic(creator_brief if isinstance(creator_brief, dict) else None) or extract_main_topic(topic_source)
    # The brief's format (or a stated length) decides, never the topic category:
    # "lessons" or "thoughts" made a startup talk "quotes", and then a Short
    # with #shorts and yt/shorts tags.
    short_form = is_short_content(script_text, creator_brief if isinstance(creator_brief, dict) else None)
    # A quote Short's hashtags are #quotes and the quote's feeling, which
    # viewers follow, rather than compounds coined from its tags.
    short_quote = source_quote(script_text, creator_brief if isinstance(creator_brief, dict) else None) if short_form else ""

    intent = classify_intent(script_text)
    history_store = research.get("history_store")
    if not isinstance(history_store, HistoryStore):
        raise ValueError("History store missing from research payload.")

    research_payload = dict(research)
    if context:
        research_payload["language_context"] = context
    research_payload["category"] = category
    research_payload["main_topic"] = main_topic
    if isinstance(creator_brief, dict):
        research_payload["creator_brief"] = creator_brief

    # With no YouTube results and no script phrases there are no keyword
    # signals, and none are made up: category presets ("tech review", "study
    # tips") were shown as research and then grounded tags, named chapters and
    # fed the gap analysis.
    yt_results = research_payload.get("youtube_results") or []
    keyword_signals_unavailable = not yt_results and not research_payload.get("keyword_signals")
    competitor_titles = [str(item.get("title") or "") for item in yt_results if isinstance(item, dict)]

    seo_package = build_seo_package(intent, script_text, research_payload, history_store)
    # Recent and published titles as they stood before this run was recorded,
    # so the final title is not compared with this run's own writer title.
    channel_learning = seo_package.get("channel_learning") or {}

    # ---- Topic-lock post-process ---------------------------------------
    # force_topic_in_title only regenerates a title that is missing or shorter
    # than six characters; any other generated title is kept as written.
    # force_hashtags accepts the LLM's hashtags and only tops up if missing.
    locked_title = force_topic_in_title(seo_package["title"], main_topic, category, short_form=short_form)
    locked_description = force_topic_in_description(seo_package["description"], main_topic)
    creator_content = str(creator_brief.get("content") or "") if isinstance(creator_brief, dict) else ""
    # Hashtags are built from lowercase tags; names keep the creator's casing.
    casing = source_casing_map(script_text, creator_content)
    # A risky phrase the creator wrote is their subject; one the copy adds is not.
    risk_source = f"{script_text}\n{creator_content}"
    tag_context = [script_text]
    if isinstance(creator_brief, dict):
        tag_context.extend(str(creator_brief.get(field) or "") for field in (
            "content", "target_audience", "viewer_promise", "unique_angle", "proof",
            "visual_requirements", "creator_intent", "content_constraints",
        ))
    tag_context.extend(
        str(item.get(key) or "")
        for item in (research_payload.get("keyword_signals") or [])
        if isinstance(item, dict)
        for key in ("keyword", "entity")
    )
    locked_tags, keyword_research = select_final_tags(
        seo_package.get("keyword_research") or research_payload.get("keyword_research") or {},
        generated_tags=seo_package.get("tags") or [],
        title=locked_title,
        script=script_text,
        creator_brief=creator_brief if isinstance(creator_brief, dict) else None,
        is_short=short_form,
    )
    locked_hashtags = filter_source_hashtags(
        force_hashtags(seo_package.get("hashtags") or [], main_topic, category,
                       tags=hashtag_source_tags(locked_tags, keyword_research), casing=casing),
        script_text,
        creator_brief if isinstance(creator_brief, dict) else None,
    )
    # A quote Short's topic hashtag may come from the creator's own words
    # (never the footage they described), and a hashtag joining two words is
    # used only when viewers are seen typing it (focused_short_hashtags).
    hashtag_context = narration_text(script_text, creator_brief if isinstance(creator_brief, dict) else None)

    def short_hashtags(tags: list[str], evidence: dict[str, Any], proposed: list[str]) -> list[str]:
        """A Short's hashtags from its tags (never a misspelling kept for search) and the writer's proposals."""
        return focused_short_hashtags(
            hashtag_source_tags(tags, evidence), casing, quote=short_quote, proposed=proposed,
            context=hashtag_context, searched=observed_suggestions(evidence))

    if short_form:
        # The writer's hashtags are proposals only once the source supports
        # them: "#Heartbreak" on "Didn't I deserve the bare minimum?" is not.
        locked_hashtags = short_hashtags(locked_tags, keyword_research, locked_hashtags)
    # Every description the creator can copy carries the chapters; a Short has none.
    chapters = [] if short_form else list(seo_package.get("chapters") or [])
    locked_description = format_upload_ready_description(
        locked_description,
        locked_hashtags,
        category=category,
        topic=main_topic,
        chapters=chapters,
    )
    # Unusable variants all fall back to the same topic title; keep it once.
    locked_variants = list(dict.fromkeys(
        force_topic_in_title(v["title"], main_topic, category, variant_index=i, short_form=short_form)
        for i, v in enumerate(seo_package["title_variants"])
    ))
    generation_source = str(seo_package.get("generation_source") or "fallback")
    generation_brief = seo_package.get("generation_brief") if isinstance(seo_package.get("generation_brief"), dict) else None
    refined, refinement_trace = refine_package(
        {"title": locked_title, "variants": locked_variants, "description": locked_description,
         "tags": locked_tags, "hashtags": locked_hashtags,
         # The writer's thumbnail line per title; refinement adds its repair request's lines.
         "thumbnail_lines": dict(seo_package.get("thumbnail_lines") or {})},
        script=script_text, brief=creator_brief if isinstance(creator_brief, dict) else {},
        language=selected_language, region=str(ctx.get("region") or "global"),
        evidence=keyword_research, competitors=yt_results,
        channel_learning=channel_learning, local_fallback=generation_source == "fallback",
        rejected_titles=(seo_package.get("generation_trace") or {}).get("rejected_titles") or [],
        # The one repair request is written under the writer's own brief
        # (research targets and searched phrases included), category and audience.
        generation_brief=generation_brief, category=category,
        audience_type=str(ctx.get("audience_type") or "general"),
    )
    # Generated copy may not add an exploit promise ("unlimited diamonds") the
    # creator never made. Tags keep their research provenance, so an offending
    # tag is dropped rather than reworded.
    locked_title = _without_risk_terms([refined["title"], *refined["variants"]], risk_source)[0]
    locked_variants = _without_risk_terms(refined["variants"], risk_source)
    locked_tags = [
        tag for tag in (refined.get("tags") or locked_tags)
        if not unsupported_risk_terms(tag, risk_source) and not is_filler_phrase(tag)
    ]
    keyword_research = synchronize_tag_evidence(keyword_research, locked_tags)
    # Kept: a Short's hashtags are rebuilt from these proposals if the final tag check drops a tag.
    hashtag_proposals = filter_source_hashtags(
        refined.get("hashtags") or locked_hashtags, script_text,
        creator_brief if isinstance(creator_brief, dict) else None) if short_form else []
    locked_hashtags = (short_hashtags(locked_tags, keyword_research, hashtag_proposals) if short_form
                       else _without_shorts_hashtag(refined.get("hashtags") or locked_hashtags))
    locked_hashtags = [tag for tag in locked_hashtags if not unsupported_risk_terms(tag, risk_source)]
    locked_description = format_upload_ready_description(
        normalize_risk_terms(refined["description"], source=risk_source), locked_hashtags,
        category=category, topic=main_topic, chapters=chapters)
    trace = seo_package["generation_trace"] = {**(seo_package.get("generation_trace") or {}),
                                               "quality_refinement": refinement_trace}
    if refinement_trace.get("attempted"):
        # The repair request is a Gemini call like the writer's own, with its
        # own attempts and retries.
        trace.update(with_extra_call(trace, refinement_trace.get("provider_call") or {}))
        trace["gemini_attempted"] = True
    # Refinement and local fallback can replace writer titles. Apply the
    # scoped creator preference before final validation and History persistence.
    # Only the AI Shorts page sets this title style; every Creator package skips both branches.
    ai_short = short_form and str((creator_brief or {}).get("title_style") or "").startswith("ai_shorts:")
    from win_engine.generation import ai_shorts_seo

    if ai_short:
        # The AI Shorts package follows the quote's reading: titles end with an
        # emoji of its tone (the whole quote leads when it fits), the tags are
        # the theme phrases viewers search, and the hashtags name its feeling.
        # The final gate below judges all of it, so its verdict is current.
        recent = channel_learning.get("recent_titles") or []
        ordered_titles = ai_shorts_seo.order_titles(
            [locked_title, *locked_variants], short_quote, creator_brief, recent)
        locked_title, locked_variants = ordered_titles[0], ordered_titles
        locked_tags, keyword_research = ai_shorts_seo.final_tags(
            creator_brief, locked_tags, keyword_research, quote=short_quote)
        locked_hashtags = ai_shorts_seo.ai_short_hashtags(creator_brief, short_quote)
        locked_description = format_upload_ready_description(
            ai_shorts_seo.with_reflection(locked_description, short_quote, creator_brief), locked_hashtags,
            category=category, topic=main_topic, chapters=chapters)
    # ---- Final tags ------------------------------------------------------
    # The last change to the tag list has been made. Any subject tag nobody
    # asked YouTube's search suggestions about is looked up now (bounded,
    # cached, fail-soft) and every tag is labelled searched, not found or not
    # asked; yt and shorts close every Short's list. They are a Short's fixed
    # tags only: on a long video they would label it as something it is not,
    # so a writer that proposed them there has them taken off before the check.
    if not short_form and any(str(tag).casefold() in _FIXED_TAGS for tag in locked_tags):
        locked_tags = [tag for tag in locked_tags if str(tag).casefold() not in _FIXED_TAGS]
        keyword_research = synchronize_tag_evidence(keyword_research, locked_tags)
    confirmed_tags, keyword_research = confirm_final_tag_demand(
        locked_tags, keyword_research, language=selected_language,
        region=str(ctx.get("region") or "global"), short_form=short_form,
        suggest=ai_shorts_seo.suggest_client(selected_language) if ai_short else None,
    )
    if list(confirmed_tags) != list(locked_tags):
        locked_tags = list(confirmed_tags)
        if short_form and not ai_short:
            # A dropped tag's hashtag goes with it. An AI Short's hashtags
            # come from the quote's reading, not from its tags.
            locked_hashtags = [
                tag for tag in short_hashtags(locked_tags, keyword_research, hashtag_proposals)
                if not unsupported_risk_terms(tag, risk_source)
            ]
            locked_description = format_upload_ready_description(
                locked_description, locked_hashtags, category=category, topic=main_topic, chapters=chapters)

    # ---- Final copy --------------------------------------------------------
    # Every title source (writer, refinement, fallback, AI Shorts) ends here.
    # The copy is made YouTube-safe first, so what is judged is what ships.
    locked_title = _youtube_safe(locked_title)
    locked_variants = list(dict.fromkeys(_youtube_safe(title) for title in locked_variants))
    locked_description = _youtube_safe(locked_description)
    brief = creator_brief if isinstance(creator_brief, dict) else None
    candidate_titles = [title for title in dict.fromkeys([locked_title, *locked_variants]) if title]
    # The thumbnail line the writer (or its one repair) wrote for each title.
    writer_lines = _writer_lines(seo_package.get("thumbnail_lines"), refined.get("thumbnail_lines"))
    # What every final gate call judges. The tags, hashtags and evidence stay
    # as they are here, so each call notes the same tag and hashtag drops.
    gate_package = {"title": locked_title, "variants": candidate_titles, "description": locked_description,
                    "tags": list(locked_tags), "hashtags": list(locked_hashtags)}
    gate_evidence = keyword_research
    # Copy a gate of this request refused and the stage then replaced: a
    # thumbnail line, the written description. The last gate lists these rows
    # as replaced, so the creator still sees what was refused and why. The
    # creator's own overlay text is among them when the rules refuse it.
    #
    # Round 3: the creator's own overlay text is never replaced or removed.
    # It ships on package A as written. A concern about it (a rule, the
    # review) is carried as a row like any refusal, so the gate lists it, and
    # the line is then left out of the texts the gate judges: the creator's
    # choice is theirs to make and does not limit the verdict.
    creator_lines = creator_overlay_text((brief or {}).get("thumbnail_idea"))[:1]
    creator_key = _line_key(creator_lines[0]) if creator_lines else ""
    carried: list[dict[str, Any]] = _rule_refused_lines(creator_lines, script_text, brief)
    judged_lines: list[str] = []

    def creator_has_concern() -> bool:
        return bool(creator_key) and any(
            row.get("kind") == "thumbnail" and _line_key(row.get("text")) == creator_key for row in carried)

    def gate_lines(lines_or_packages: Any) -> list[str]:
        """The lines the gate judges: every line that ships, less the creator's own once it has a concern."""
        shipped = shipped_thumbnail_texts(lines_or_packages)
        if creator_has_concern():
            return [line for line in shipped if _line_key(line) != creator_key]
        return shipped

    def judge(package: dict[str, Any], **review_options: Any) -> dict[str, Any]:
        return evaluate_package_quality(
            package, script=script_text, creator_brief=brief, language=selected_language,
            recent_titles=channel_learning.get("recent_titles") or [],
            published_titles=channel_learning.get("published_titles") or [],
            tag_context=tag_context, tag_evidence=gate_evidence, competitor_titles=competitor_titles,
            **review_options,
        )

    def judge_final(package: dict[str, Any], lines: Any) -> dict[str, Any]:
        """The final gate: the review's answer, the lines that would ship, and what was replaced so far."""
        nonlocal judged_lines
        judged_lines = gate_lines(lines)
        return judge(package, fidelity_review=review, thumbnail_texts=list(judged_lines), final=True,
                     previously_rejected=list(carried))

    def carry(rows: list[dict[str, Any]]) -> None:
        seen = {(row.get("kind"), row.get("text"), row.get("code")) for row in carried}
        for row in rows:
            key = (row.get("kind"), row.get("text"), row.get("code"))
            if key not in seen:
                seen.add(key)
                carried.append({field: row.get(field) for field in ("kind", "text", "code", "reason")})

    def carry_thumbnail_refusals(gate: dict[str, Any]) -> None:
        """Remember every thumbnail line this gate result will not vouch for.

        The lines it refuses, and the lines the review called supported
        without quoting words of the script that say so. Left on a package,
        such a line would keep the whole package from GREEN on its own; a
        thumbnail line is replaced or left out instead, so only a title or
        the description can limit the verdict that way.
        """
        carry(refused_thumbnail_rows(gate))
        # The creator's own line is kept whatever the review quoted, so its row does not say "not used".
        carry([{**row, "reason": _CREATOR_LINE_NOT_VERIFIED_REASON}
               if creator_key and _line_key(row.get("text")) == creator_key else row
               for row in _unverified_thumbnail_rows(gate, review)])

    def source_only_titles(review_so_far: dict[str, Any] | None) -> tuple[str, list[str], dict[str, Any]]:
        """Titles built only from the creator's words, for when no generated title is left.

        The writer stage's own two local fallbacks, richest first: the first
        whose titles pass the rules is returned as (level, passing titles,
        the package to judge). No provider request is made here.
        """
        known = {_title_key(title) for title in candidate_titles}
        levels = ("deterministic", "minimal_source_only")
        packages = source_only_fallbacks(
            str((seo_package.get("title_scoring") or {}).get("topic") or main_topic),
            research_payload.get("keyword_signals") or [], generation_brief, brief)
        for level, candidate in zip(levels, packages):
            titles = [_youtube_safe(str(title).strip())
                      for title in [candidate.get("title"), *(candidate.get("variants") or [])] if str(title or "").strip()]
            if ai_short:
                titles = ai_shorts_seo.order_titles(
                    titles, short_quote, creator_brief, channel_learning.get("recent_titles") or [])
            titles = [title for title in dict.fromkeys(titles) if _title_key(title) not in known]
            if not titles:
                continue
            package = {**gate_package, "title": titles[0], "variants": [*titles, *gate_package["variants"]]}
            own = {_title_key(title) for title in titles}
            passing = [title for title in _accepted_titles(judge(package, fidelity_review=review_so_far))
                       if _title_key(title) in own]
            if passing:
                return level, passing, package
        return "", [], gate_package

    # 8.4 The description, recovered once. When the rules or the review refuse
    # the written description and a title is left, the description becomes the
    # creator's own words (the exact quote, or the script's opening hook) and
    # the gate runs again. Being the source's own sentences it needs no model
    # review. The package is RED over its description only if this fails too.
    description_fallback: dict[str, Any] = {"used": False, "cause": "", "attempted": False, "stage": ""}
    writer_fallback = trace.get("writer_description_fallback")
    own_words = source_only_description(script_text, brief, [])
    if isinstance(writer_fallback, dict) and writer_fallback.get("used") and own_words and (
            _words_of(description_prose(locked_description)) == _words_of(own_words)):
        # The writer stage already made this replacement and nothing rewrote it since.
        description_fallback = {"used": True, "cause": str(writer_fallback.get("cause") or ""),
                                "attempted": True, "stage": "writer"}

    def own_words_description(hashtags: list[str]) -> str:
        """The source-only description as it is uploaded: the creator's chapters and the hashtag line with it."""
        if not own_words:
            return ""
        return format_upload_ready_description(own_words, hashtags, category="general", chapters=chapters)

    def recover_description(gate: dict[str, Any], stage: str, rejudge: Any) -> dict[str, Any]:
        nonlocal gate_package, locked_description, description_fallback
        cause = description_refusal(gate)
        if not cause or description_fallback["attempted"] or not _accepted_titles(gate):
            return gate
        replacement = own_words_description(locked_hashtags)
        description_fallback = {"used": False, "cause": cause, "attempted": True, "stage": stage}
        if not replacement or _words_of(description_prose(replacement)) == _words_of(description_prose(locked_description)):
            return gate
        before = list(carried)
        carry(_refused_description_rows(gate, description_prose(locked_description)))
        package = {**gate_package, "description": replacement}
        retried = rejudge(package)
        if description_refusal(retried) or not _accepted_titles(retried):
            # The creator's own words were refused too: the written description stays, under its verdict.
            carried[:] = before
            return gate
        description_fallback["used"] = True
        gate_package, locked_description = package, replacement
        return retried

    reviews_made = 0
    review_requests = 0
    review_models: list[str] = []

    def is_exact_quote(prose: str) -> bool:
        """Whether a description is a quote Short's exact quote, whole: the one copy that needs no reader."""
        return bool(short_quote) and bool(_words_of(prose)) and _words_of(prose) == _words_of(short_quote)
    labels_sent = {"tags": 0, "hashtags": 0}

    def model_review(titles: list[str], description: str, lines: list[str],
                     tags: list[str] | None = None, hashtags: list[str] | None = None,
                     line_titles: list[str] | None = None) -> dict[str, Any]:
        """One model review of final copy (llm.fidelity_judge), counted in the trace like any Gemini call.

        ``line_titles`` are the titles ``lines`` were chosen for, in order:
        each thumbnail line is sent with the title it sits beside.
        """
        nonlocal reviews_made, review_requests
        review_requests += 1
        sent_lines = _review_thumbnail_lines(
            titles, brief, focus, lines, _REVIEW_MAX_ITEMS - len(titles) - (1 if description else 0), writer_lines)
        options: dict[str, Any] = {}
        if sent_lines and _takes_keyword(fidelity_judge.review_package_fidelity, "thumbnail_titles"):
            options["thumbnail_titles"] = _thumbnail_titles(
                list(line_titles or titles), lines, titles, sent_lines, brief, focus, writer_lines)
        result = fidelity_judge.review_package_fidelity(
            script=script_text, creator_brief=brief, titles=titles, description=description,
            thumbnail_texts=sent_lines,
            language=selected_language, tags=list(tags or []), hashtags=list(hashtags or []), **options,
        )
        labels_sent["tags"] += len(tags or [])
        labels_sent["hashtags"] += len(hashtags or [])
        call = result.get("provider_call") if isinstance(result.get("provider_call"), dict) else {}
        if int(call.get("attempts") or 0):
            reviews_made += 1
            trace.update(with_extra_call(trace, call))
            trace["gemini_attempted"] = True
            # The model that answered, as the provider named it (its version
            # can differ from the configured name).
            review_models.append(str(call.get("model_version") or ""))
        return result

    # The rules alone first, with no model call: the titles they already
    # refuse are not sent to the review, and the tags the gate drops decide
    # which thumbnail lines the surviving titles get. Titles an earlier stage
    # refused ("...Could Flood After Dark") are judged with them, after them,
    # so the result the creator reads lists each with its reason; one the
    # rules would now accept is left out rather than brought back.
    earlier = _earlier_rejected_titles(seo_package, candidate_titles)
    rules_gate = judge({**gate_package, "variants": [*candidate_titles, *earlier]})
    still_refused = {_title_key(item.get("title")) for item in rules_gate.get("rejected_candidates") or []
                     if isinstance(item, dict)}
    listed = [title for title in earlier if _title_key(title) in still_refused]
    gate_package = {**gate_package, "variants": [*candidate_titles, *listed]}
    if listed != earlier:
        rules_gate = judge(gate_package)
    title_fallback: dict[str, Any] = {}
    fallback_titles: list[str] = []
    if not _accepted_titles(rules_gate):
        level, passing, package = source_only_titles(None)
        if passing:
            title_fallback = {"used": True, "level": level, "cause": "rules_rejected_every_title"}
            gate_package, candidate_titles, fallback_titles = package, [*passing, *candidate_titles], passing
            rules_gate = judge(gate_package)
    # A description the rules refuse is replaced before the review is asked,
    # so the review is not spent on text that will not ship.
    rules_gate = recover_description(rules_gate, "rules", judge)
    rules_gated = apply_quality_gate(gate_package, rules_gate)
    focus = [tag for tag in rules_gated["tags"] if tag not in _FIXED_TAGS]
    rule_titles = _accepted_titles(rules_gate)
    thumbnail_lines = package_thumbnail_texts(rule_titles or candidate_titles, brief, focus, writer_lines=writer_lines)
    # ONE model review of the final titles, description and thumbnail lines
    # against the script and brief, and of the subject tags and hashtags the
    # rules kept (8.1; never the fixed tags yt and shorts, never #shorts). It
    # fails soft: when it cannot run, the gate says the wording was not
    # verified and the verdict cannot be GREEN. With no title left under the
    # rules the package is RED whatever a review would say, so no call is
    # spent on it. Only a quote Short's exact quote, whole, is not sent: it is
    # the creator's statement as it stands. The script's own opening put in
    # for a refused description is read like any other copy (REVIEW3 C1: an
    # opening the script goes on to deny shipped GREEN with no reader).
    review_description = description_prose(locked_description)
    if is_exact_quote(review_description):
        review_description = ""
    elif description_chapter_labels(locked_description):
        # A long video's chapter lines are copy too. The gate counts them as
        # read only when the review was given the whole description.
        review_description = description_review_text(locked_description)
    review: dict[str, Any] = {"status": "skipped", "reason": "no_title_passed_the_rules", "model": None, "items": []}
    # Every subject tag goes to the review, the tags on probation included
    # (keyword_research.probation_tags): the final gate ships a probation tag
    # only when the review read it, and drops it otherwise.
    review_tags = list(focus)
    try:
        from win_engine.analysis.keyword_research import probation_tags

        held = {str(tag).casefold() for tag in gate_package["tags"]}
        review_tags = list(dict.fromkeys([*review_tags, *(
            tag for tag in probation_tags(keyword_research)
            if tag.casefold() in held and tag.casefold() not in _FIXED_TAGS)]))
    except Exception as exc:  # no probation list: the tags the rules kept are sent as before
        logger.warning("Probation tags could not be listed for the review: %s", type(exc).__name__)
    if rule_titles:
        review = model_review(
            _titles_for_review(candidate_titles, rules_gate), review_description, thumbnail_lines,
            tags=review_tags,
            hashtags=[tag for tag in rules_gated["hashtags"] if str(tag).casefold() not in _SHORTS_HASHTAGS],
            line_titles=rule_titles or candidate_titles,
        )
    final_gate = judge_final(gate_package, thumbnail_lines)
    if _accepted_titles(final_gate) and _accepted_titles(final_gate) != rule_titles:
        # The review rejected a title the rules let through, so the lines the
        # remaining titles carry are the ones to judge.
        carry_thumbnail_refusals(final_gate)
        thumbnail_lines = package_thumbnail_texts(_accepted_titles(final_gate), brief, focus, writer_lines=writer_lines)
        final_gate = judge_final(gate_package, thumbnail_lines)
    # The second review request, at most one (two requests per package in
    # all, never more). It reads copy the tool put in after the first review:
    # the creator's own words in place of a description the review refused,
    # and the source-only titles when the review rejected every title, both
    # in the one request, with no tags or hashtags. When it cannot be made
    # the gate says the wording was not verified and the verdict is not GREEN.
    pending_description = ""
    if (description_refusal(final_gate) and not description_fallback["attempted"] and own_words
            and review.get("status") == "reviewed"):
        candidate = description_prose(own_words_description(locked_hashtags))
        if candidate and not is_exact_quote(candidate) and (
                _words_of(candidate) != _words_of(description_prose(locked_description))):
            pending_description = candidate
    if not _accepted_titles(final_gate) and rule_titles and not title_fallback:
        # The review rejected every title. The source-only titles take their
        # place once; they were not read by the review, so one more review
        # reads them when the first one worked. Otherwise the gate says the
        # wording was not verified. Nothing here repeats.
        level, passing, package = source_only_titles(review)
        if passing:
            title_fallback = {"used": True, "level": level, "cause": "review_rejected_every_title"}
            carry_thumbnail_refusals(final_gate)
            thumbnail_lines = package_thumbnail_texts(passing, brief, focus, writer_lines=writer_lines)
            if review.get("status") == "reviewed" and review_requests < _MAX_REVIEW_REQUESTS:
                review = _merged_review(
                    review, model_review(passing, pending_description, thumbnail_lines, line_titles=passing))
                pending_description = ""
            gate_package, candidate_titles, fallback_titles = package, [*passing, *candidate_titles], passing
            final_gate = judge_final(gate_package, thumbnail_lines)
            if _accepted_titles(final_gate) and _accepted_titles(final_gate) != passing:
                carry_thumbnail_refusals(final_gate)
                thumbnail_lines = package_thumbnail_texts(
                    _accepted_titles(final_gate), brief, focus, writer_lines=writer_lines)
                final_gate = judge_final(gate_package, thumbnail_lines)
    # The review (or a rule that reads the review's answer) refused the description.
    final_gate = recover_description(final_gate, "review", lambda package: judge_final(package, thumbnail_lines))
    if (pending_description and description_fallback["used"] and description_fallback["stage"] == "review"
            and review.get("status") == "reviewed" and review_requests < _MAX_REVIEW_REQUESTS
            and _words_of(description_prose(locked_description)) == _words_of(pending_description)):
        # The creator's own opening is in place and nobody has read it as a description yet.
        review = _merged_review(review, model_review([], pending_description, []))
        final_gate = judge_final(gate_package, thumbnail_lines)

    gated = apply_quality_gate(gate_package, final_gate)
    # A title the gate rejected never leads while another passed; when the lead
    # changes here that is fine, because the review read every candidate. With
    # no title left the candidates ship as they are, under a RED verdict.
    shipped_titles = _accepted_titles(final_gate) or candidate_titles
    locked_title = _youtube_safe(shipped_titles[0])
    locked_variants = list(dict.fromkeys(_youtube_safe(title) for title in shipped_titles))
    # A tag or hashtag the final gate noted is dropped, never shipped: a rule's
    # finding, or the review's (it is not what the video is about). The
    # evidence and the description's hashtag line follow the final lists.
    # yt and shorts stay on every Short, last, whatever was dropped.
    shipped_tags = _fixed_tags_last(list(gated["tags"]), short_form)
    final_hashtags = list(gated["hashtags"])
    if shipped_tags != locked_tags:
        # A hashtag made from a tag the gate dropped (a probation tag the
        # review did not read, a tag it called irrelevant) goes with it,
        # unless a tag that ships says the same. #shorts is no tag's hashtag.
        kept_labels = {_label_key(tag) for tag in shipped_tags}
        gone_labels = {_label_key(tag) for tag in locked_tags} - kept_labels
        final_hashtags = [tag for tag in final_hashtags
                          if _label_key(tag) not in gone_labels or str(tag).casefold() in _SHORTS_HASHTAGS]
        locked_tags = shipped_tags
        keyword_research = synchronize_tag_evidence(keyword_research, locked_tags)
    if final_hashtags != locked_hashtags:
        locked_hashtags = final_hashtags
        locked_description = (
            own_words_description(locked_hashtags)
            if description_fallback["used"] and description_fallback["stage"] != "writer"
            else format_upload_ready_description(
                locked_description, locked_hashtags, category=category, topic=main_topic, chapters=chapters)
        )

    # One package per final title. Filtering the writer-stage variants by the
    # final list left a single package whenever refinement produced new titles
    # (1 of 4 for a quote Short), and packages are what the creator picks from.
    # Each final title is scored and judged here: writer-stage scores belonged
    # to titles refinement may have replaced (a new title showed 0), and every
    # package was labelled approved even when the final gate rejected it.
    # Keyed like the delivered titles, which were made YouTube-safe.
    writer_variants = {
        _youtube_safe(str(item.get("title") or "")).casefold(): item
        for item in (seo_package.get("title_variants") or []) if isinstance(item, dict)
    }
    personalization = seo_package.get("personalization") or {}

    def variant_rows(gate: dict[str, Any]) -> list[dict[str, Any]]:
        rows = []
        for title in dict.fromkeys([locked_title, *locked_variants]):
            if not title:
                continue
            # A title the writer stage never saw (refinement, the AI Shorts
            # order, a fallback) was written from the same channel evidence.
            row = dict(writer_variants.get(title.casefold()) or {
                "estimated_ctr": None, "package_intent": "Alternative", "evidence_used": personalization})
            row.update(
                title=title, character_count=len(title),
                score=title_quality_score(title, seo_package.get("title_scoring")),
                quality_gate=title_gate_status(title, gate, source="final_quality_gate"),
            )
            rows.append(row)
        return rows

    # The final gate has already judged every title, so the package builder's
    # own checks are skipped and each package carries that gate's verdict. A
    # thumbnail line the rules or the review refused, in any round, is never
    # put back: the builder is given every refusal so far, and the gate judges
    # the lines that would ship until the two agree (no new model call).
    def build_packages(gate: dict[str, Any]) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
        rows = variant_rows(gate)
        return rows, build_title_thumbnail_packages(
            rows, brief, competitor_titles=competitor_titles, validated=True, focus_phrases=focus,
            thumbnail_review={**review, "rejected": refused_thumbnail_rows(gate, carried)},
            writer_lines=writer_lines,
        )

    carry_thumbnail_refusals(final_gate)
    if fidelity_judge.rejected_texts(review, "thumbnail"):
        # Every line the review refused, the spare ones it read included, in
        # the gate's own words: with no lines given, the gate reports each
        # refused line of the review. None of them may ship, and each is listed.
        carry(refused_thumbnail_rows(judge(gate_package, fidelity_review=review, final=True)))
    final_variants_data, final_packages = build_packages(final_gate)
    for _ in range(_THUMBNAIL_ROUNDS):
        if gate_lines(final_packages) == judged_lines:
            break
        # A line was replaced (or the titles left are not the ones the lines
        # were chosen for, or the creator's own line now has a concern): the
        # gate judges the lines that ship. What it refuses now is refused in
        # the rebuild too.
        final_gate = judge_final(gate_package, final_packages)
        carry_thumbnail_refusals(final_gate)
        final_variants_data, final_packages = build_packages(final_gate)
    # Whatever the rounds left: a line a gate of this request refused does not
    # ship. Its package carries no line, and the gate's last word is on what ships.
    # Twice at most: the second pass only takes lines away, and a gate cannot
    # refuse on a second reading a line it accepted on the first.
    rejudged = False
    for _ in range(2):
        refused_keys = {_line_key(row.get("text")) for row in carried if row.get("kind") == "thumbnail"}
        blanked = _without_refused_lines(final_packages, refused_keys)
        if not blanked and gate_lines(final_packages) == judged_lines:
            break
        final_gate = judge_final(gate_package, final_packages)
        carry_thumbnail_refusals(final_gate)
        rejudged = True
    # The creator's own line, last: it is on package A whatever was said about
    # it. Its concern is what every round found; a concern is carried as a row
    # and the line is not among the texts the last gate judged.
    creator_concern: dict[str, Any] | None = None
    if creator_lines and final_packages and final_packages[0].get("thumbnail_source") == "creator_direction":
        creator_concern = creator_line_concern(
            creator_lines[0], brief, {**review, "rejected": refused_thumbnail_rows(final_gate, carried)})
        if creator_concern and not creator_has_concern():
            carry([{"kind": "thumbnail", "text": creator_lines[0], "code": creator_concern["code"],
                    "reason": creator_concern["reason"]}])
        if creator_has_concern() and gate_lines(final_packages) != judged_lines:
            final_gate = judge_final(gate_package, final_packages)
            rejudged = True
        _set_creator_concern(final_packages[0], creator_concern)
    if rejudged:
        # The packages keep their lines; only the title verdict each carries is the last gate's.
        gate_rows = {row["title"]: row["quality_gate"] for row in variant_rows(final_gate)}
        for package in final_packages:
            if package.get("title") in gate_rows:
                package["quality_gate"] = gate_rows[package["title"]]
    # The creator's own thumbnail text with a concern: said in so many words,
    # with the reason; the line itself is never swapped or removed.
    creator_note = _creator_concern_note(final_packages)
    if creator_note:
        final_gate = {**final_gate, "warnings": [*(final_gate.get("warnings") or []), creator_note]}
    final_gate = enforce_quality_target(final_gate, short_form=short_form,
                                        tag_score_before_pruning=refinement_trace.get("tag_score_before_pruning"))
    if ai_short:
        # A Short's sparse tags are only a note to the shared gate; an AI Short
        # without enough specific subject tags is not GREEN (see
        # ai_shorts_seo.finalize_gate, which never lifts a verdict an accuracy note limits).
        final_gate = ai_shorts_seo.finalize_gate(final_gate, locked_title, locked_tags, short_quote)
    # The target and the AI Shorts rule may have changed the verdict; the
    # sentence and sections the creator reads are written for the final one.
    # The tag counts are of the tags that ship, after every drop.
    final_gate = recount_tag_section(refresh_verdict_text(final_gate), locked_tags, keyword_research)
    kept_key = creator_key if creator_concern else ""
    final_gate = _mark_kept_by_creator(final_gate, kept_key)
    # ---- Trace -------------------------------------------------------------
    review_items = [item for item in review.get("items") or [] if isinstance(item, dict)]
    shipped_copy = {
        *(("title", _line_key(title)) for title in locked_variants),
        ("description", _line_key(description_prose(locked_description))),
        *(("thumbnail", _line_key(line)) for line in shipped_thumbnail_texts(final_packages)),
    }
    shipped_items = [item for item in review_items
                     if (item.get("kind"), _line_key(item.get("text"))) in shipped_copy]
    irrelevant_tags = fidelity_judge.rejected_texts(review, "tag")
    irrelevant_hashtags = fidelity_judge.rejected_texts(review, "hashtag")
    trace["fidelity_review"] = {
        "status": review.get("status"), "reason": review.get("reason"), "model": review.get("model"),
        # The model as the provider named it in its answer (None when no answer came).
        "model_version": next((name for name in reversed(review_models) if name), None),
        "requests": reviews_made,
        # Every text the review answered for in this request, over both
        # requests when the titles were replaced once, and how many it rejected.
        "items": len(review_items),
        "rejected": sum(1 for item in review_items if item.get("verdict") in fidelity_judge.REJECTING_VERDICTS),
        # The same counts for the copy that ships. A rejected text ships only under a RED verdict.
        "shipped_items": len(shipped_items),
        # The creator's own thumbnail line, kept on package A with its concern, is counted apart.
        "shipped_rejected": sum(
            1 for item in shipped_items if item.get("verdict") in fidelity_judge.REJECTING_VERDICTS
            and not (kept_key and item.get("kind") == "thumbnail" and _line_key(item.get("text")) == kept_key)),
        "creator_line_kept_with_concern": bool(kept_key),
        # Subject tags and hashtags sent to the review (never yt, shorts or
        # #shorts), and how many it found are not what the video is about;
        # those were dropped from the package.
        "tags_sent": labels_sent["tags"],
        "hashtags_sent": labels_sent["hashtags"],
        "irrelevant_tags": len(irrelevant_tags),
        "irrelevant_hashtags": len(irrelevant_hashtags),
    }
    if title_fallback:
        # "used" says the source-only titles were put in; "passed" says the
        # final gate accepted at least one of them.
        own_titles = {_title_key(title) for title in fallback_titles}
        title_fallback["passed"] = any(_title_key(title) in own_titles for title in _accepted_titles(final_gate))
        trace["final_title_fallback"] = title_fallback
    description_fallback["passed"] = bool(description_fallback["used"]) and not description_refusal(final_gate)
    trace["description_fallback"] = description_fallback
    # The writer stage's trace recorded its own tags. Refinement, the risk
    # filter and the final gate trim them afterwards (a Creator run delivered
    # five tags beside seven in its trace) and the AI Shorts tag step replaces
    # them, so every path rewrites the trace to the tags this package delivers.
    ai_shorts_seo.sync_trace(trace, locked_tags, keyword_research)
    # The writer stage recorded its own gate's result under "final_quality_verdict".
    # That gate reads rules and format only, before refinement, the model
    # review and the final tag check: it is kept under a name that says so and
    # is not the package's verdict. The package's verdict is the one judged here.
    trace["writer_quality_verdict"] = trace.get("final_quality_verdict")
    trace["writer_quality_verdict_stage"] = _WRITER_VERDICT_STAGE
    trace["writer_quality_verdict_note"] = _WRITER_VERDICT_NOTE
    trace["final_quality_verdict"] = final_gate.get("verdict")
    trace["final_quality_stage"] = str(final_gate.get("stage") or "final")
    trace["final_quality_reasons"] = [
        item.get("code") for item in final_gate.get("issues") or [] if isinstance(item, dict)
    ]
    no_title_passed = not _accepted_titles(final_gate)
    title_opt = {
        "best_title": locked_title,
        "scored_variants": [
            {field: row.get(field) for field in ("title", "score", "estimated_ctr", "character_count")}
            for row in final_variants_data
        ],
    }
    if no_title_passed:
        # Nothing here is a title to pick: every one was refused.
        title_opt["note"] = _NO_TITLE_TO_PICK
    # Rebuilt from the final titles with the history the writer stage read, so
    # the CTR guidance and A/B pair describe what the creator receives.
    feedback_package = build_feedback_package(
        seo_package={
            "title": locked_title,
            "content_angle": seo_package["content_angle"],
            "title_optimization": title_opt,
            "opportunity_gap_analysis": seo_package["opportunity_gap_analysis"],
        },
        research=research_payload,
        learning_summary=seo_package.get("learning_summary") or {},
        internal_scorecard=seo_package.get("internal_scorecard") or {},
    )
    if no_title_passed:
        # An A/B pair is an invitation to pick between two titles. With every
        # title refused there is no pair to offer: a RED package still
        # proposed two of its rejected titles as the test.
        feedback_package["ab_test_pack"] = {"variation_a": "", "variation_b": "", "note": _NO_TITLE_TO_PICK}

    # Strip junk from any keyword_signals that came back from research.
    locked_signals = [
        s for s in (research_payload.get("keyword_signals") or [])
        if not is_junk_tag(str(s.get("keyword") or ""))
    ]

    # ---- Selected-language package -------------------------------------
    def _lock_pkg(p: dict[str, Any], lang: str) -> dict[str, Any]:
        if not isinstance(p, dict):
            return {}
        title = force_topic_in_title(p.get("title") or "", main_topic, category, short_form=short_form)
        variants = list(dict.fromkeys(
            force_topic_in_title(v, main_topic, category, variant_index=i, short_form=short_form)
            for i, v in enumerate(p.get("variants", []) or [])
        ))
        # Every language package gets the risk filter the selected one gets.
        title = _youtube_safe(_without_risk_terms([title, *variants], risk_source)[0])
        variants = [_youtube_safe(variant) for variant in _without_risk_terms(variants, risk_source)]
        tags = locked_tags if lang == selected_language else [
            tag for tag in p.get("tags", []) or []
            if not unsupported_risk_terms(tag, risk_source) and not is_filler_phrase(tag)
        ]
        hashtags = filter_source_hashtags(
            force_hashtags(p.get("hashtags", []) or [], main_topic, category, tags=tags, casing=casing),
            script_text,
            creator_brief if isinstance(creator_brief, dict) else None,
        )
        hashtags = short_hashtags(tags, keyword_research, hashtags) if short_form else _without_shorts_hashtag(hashtags)
        hashtags = [tag for tag in hashtags if not unsupported_risk_terms(tag, risk_source)]
        description = normalize_risk_terms(p.get("description", "") or "", source=risk_source)
        # Only English gets the topic-presence fallback; Tamil / Tanglish
        # descriptions stay in their own language, untouched.
        if lang == "english":
            description = force_topic_in_description(description, main_topic)
        description = format_upload_ready_description(
            description,
            hashtags,
            category=category,
            topic=main_topic,
            chapters=chapters,
        )
        return {
            "title": title,
            "variants": variants,
            "description": description,
            "tags": tags,
            "hashtags": hashtags,
        }

    multilang_packages = {
        lang: _lock_pkg(p, lang)
        for lang, p in (seo_package.get("multilang") or {}).items()
    }

    if selected_language in multilang_packages:
        multilang_packages[selected_language].update(title=locked_title, variants=locked_variants,
            description=locked_description, tags=locked_tags, hashtags=locked_hashtags)

    # Honest warning when a non-English language falls back to the English template.
    research_warnings = list(research_payload.get("research_warnings", []) or [])
    if isinstance(creator_brief, dict):
        research_warnings.extend(creator_brief.get("warnings", []))
    if keyword_signals_unavailable:
        research_warnings.append(
            "Keyword signals are unavailable: YouTube returned no results and no phrases could be "
            "extracted from the script."
        )
    non_english_fallback = [
        lang for lang in (seo_package.get("fallback_languages") or []) if lang != "english"
    ]
    if generation_source == "fallback":
        # The reason matters: "no package passed validation" was reported when
        # Gemini was not configured, cooling down, rate-limited or timed out.
        research_warnings.append(_fallback_warning(trace))
    if title_fallback:
        research_warnings.append(
            "No generated title passed the final accuracy and format checks, so the title options were "
            "replaced by ones built only from your script's own words."
            if _accepted_titles(final_gate) else
            "No generated title passed the final accuracy and format checks, and neither did a title built "
            "only from your script's own words, so this package is not ready to upload."
        )
    if description_fallback["used"]:
        research_warnings.append(
            "The written description did not pass the accuracy and format checks, so it was replaced by "
            + ("your exact quote." if short_quote else "the opening of your own script.")
            + " Add a line of your own if you want more than that."
        )
    if non_english_fallback:
        provider_hint = "Gemini" if generation_source == "fallback" else "the configured AI provider"
        research_warnings.append(
            ", ".join(sorted(non_english_fallback)).title()
            + " fell back to an English template because " + provider_hint
            + " returned no native output."
        )
    # --------------------------------------------------------------------

    # Whose history applies: the connected channel's retention evidence says
    # nothing about a video made for another channel, so none is read for one.
    channel_scope = str(seo_package.get("channel_scope") or (creator_brief or {}).get("channel_scope") or "connected")
    no_pattern = {"status": "insufficient_evidence", "learning_allowed": False,
                  "sample_size": 0, "minimum_samples": EARLY_SIGNAL_MIN_SAMPLES}
    if channel_scope == "other":
        retention_learning = {**no_pattern, "status": "other_channel_not_applied",
                              "message": _NO_OTHER_CHANNEL_RETENTION}
    else:
        try:
            retention_learning = history_store.retention_learning_summary(
                format_filter=str((creator_brief or {}).get("video_format") or "").strip() or None,
                language_filter=selected_language,
                snapshot_window="24h",
            )
        except Exception as exc:
            logger.warning("Retention learning is unavailable: %s", type(exc).__name__)
            retention_learning = {
                **no_pattern,
                "message": "Retention evidence could not be evaluated for this run; no historical pattern was applied.",
            }
    retention_assistant = analyze_retention_assistant(
        script_text,
        creator_brief=creator_brief if isinstance(creator_brief, dict) else None,
        content_angle=str(seo_package.get("content_angle") or ""),
        packages=final_packages,
        retention_learning=retention_learning,
    )

    # Follow-up suggestions are rebuilt from what the creator will actually
    # publish: the locked title, the validated final tags and hashtags.
    related_phrases = [tag for tag in locked_tags if tag not in _FIXED_TAGS]
    content_graph_strategy = build_content_graph_strategy(
        main_topic, related_phrases=related_phrases, short_form=short_form,
    )
    session_expansion = build_session_expansion(related_phrases=related_phrases, short_form=short_form)
    binge_bridge = build_binge_bridge(related_phrases=related_phrases, short_form=short_form)
    automation_workflow = build_automation_workflow(
        title=locked_title, hashtags=locked_hashtags, chapters=seo_package["chapters"],
        content_graph_strategy=content_graph_strategy, short_form=short_form,
    )

    # What the title, description and tags cannot do: the steps before upload
    # that matter for this video (analysis.upload_checklist).
    upload_checklist = package_upload_checklist(
        creator_brief=brief, title=locked_title, description=locked_description, tags=locked_tags,
        hashtags=locked_hashtags, packages=final_packages, gate=final_gate, channel_scope=channel_scope,
        video_language=str(ctx.get("video_language") or ""),
    )
    # The same note on each block that averages earlier runs, so none reads
    # as one channel's results (least of all for a package made for another channel).
    runs_scope = runs_scope_fields(channel_scope)
    learning_block = dict(feedback_package["learning_engine"])
    winning_patterns = dict(feedback_package["winning_patterns"])
    if channel_scope == "other":
        # A package for another channel names no earlier package's title: the
        # lists hold every saved package, most of them the connected
        # channel's, and three of that channel's titles were shown beside a
        # package for a different one.
        learning_block["recent_runs"] = []
        winning_patterns.update(best_title_so_far="", highest_scored_title=None)

    response = AnalyzeResponse(
        title=locked_title,
        description=locked_description,
        tags=locked_tags,
        hashtags=locked_hashtags,
        intent=intent,
        content_angle=seo_package["content_angle"],
        title_variants=locked_variants,
        title_optimization=title_opt,
        title_thumbnail_packages=final_packages,
        content_audit=seo_package["content_audit"],
        cache_policy=research_payload.get("cache_policy", "evergreen"),
        research_warnings=research_warnings,
        generation_source=generation_source,
        creator_brief=creator_brief if isinstance(creator_brief, dict) else {},
        research_queries=research_payload.get("research_queries", []),
        research_decision=research_payload.get("research_decision", {}),
        multilang=multilang_packages,
        youtube_results=research_payload.get("youtube_results", []),
        top_opportunities=research_payload.get("top_opportunities", []),
        keyword_signals=locked_signals,
        keyword_research=keyword_research,
        entity_signals=research_payload.get("entity_signals", []),
        upload_timing=_current_timing(research_payload.get("upload_timing")),
        thumbnail_intelligence=research_payload.get("thumbnail_intelligence", {}),
        opportunity_gap_analysis=seo_package["opportunity_gap_analysis"],
        competitor_shadow=seo_package["opportunity_gap_analysis"].get("competitor_shadow", {}),
        language_strategy=seo_package["language_strategy"],
        pacing_analysis=seo_package["pacing_analysis"],
        channel_intelligence=seo_package["channel_intelligence"],
        content_graph_strategy=content_graph_strategy,
        thumbnail_strategy=seo_package["thumbnail_strategy"],
        chapters=seo_package["chapters"],
        session_expansion=session_expansion,
        binge_bridge=binge_bridge,
        automation_workflow=automation_workflow,
        performance_sync={**feedback_package["performance_sync"], **runs_scope},
        learning_engine={**learning_block, **runs_scope},
        winning_patterns={**winning_patterns, **runs_scope},
        ctr_prediction=feedback_package["ctr_prediction"],
        title_wording_score=feedback_package.get("title_wording_score") or {},
        ab_test_pack=feedback_package["ab_test_pack"],
        internal_scorecard={**feedback_package["internal_scorecard"], **runs_scope},
        historical_comparison={**feedback_package["historical_comparison"], **runs_scope},
        history_run_id=seo_package.get("history_run_id"),
        generation_quality=final_gate,
        personalization=personalization,
        generation_trace=seo_package.get("generation_trace") or {},
        retention_assistant=retention_assistant,
        upload_checklist=upload_checklist,
    ).model_dump()
    from win_engine.llm.gemini_client import request_diagnostics
    response["generation_trace"]["request_provider_diagnostics"] = request_diagnostics()
    response["generation_trace"]["provider_counter_scope"] = "package_writer"
    history_store = research_payload.get("history_store")
    history_run_id = seo_package.get("history_run_id")
    if isinstance(history_store, HistoryStore) and isinstance(history_run_id, int):
        # The run was recorded with the writer-stage score; refinement may have
        # replaced that title, so the score of the one delivered goes with it.
        # The saved run is cloud-synced; research-only detail on each result stays in the response.
        # Everything else in the response is saved as it is, so History shows
        # the same gate sections, tag evidence, channel scope and checklist.
        saved = {**response, **{
            field: [{key: value for key, value in row.items() if key not in DETAIL_FIELDS}
                    if isinstance(row, dict) else row for row in response.get(field) or []]
            for field in ("youtube_results", "top_opportunities")
        }}
        history_store.update_analysis_payload(
            history_run_id, response["title"], saved,
            title_score=(response.get("ctr_prediction") or {}).get("title_quality_score"),
        )
    return response


def format_upload_ready_description(
    description: str,
    hashtags: list[str],
    *,
    category: str = "general",
    topic: str = "",
    chapters: list[dict[str, str]] | None = None,
) -> str:
    """Add restrained visual structure, the creator's chapters and the selected hashtags to a description.

    ``chapters`` are the creator's own timestamps (never a Short's). They are
    checked against YouTube's rules again here and pasted as one block before
    the hashtags; a creator who copied the description got no chapters. Any
    other timestamp line is removed, since YouTube would read it as a chapter.
    """

    text = (description or "").strip()
    if not text:
        return text
    block = chapter_block(chapters)

    # Gemini may put hashtags in its prose even though hashtags are returned
    # separately. Remove hashtag-only lines so we can render one clean final line.
    # Hashtags are matched as "#" followed by any non-space run, not
    # [A-Za-z0-9_]: an ASCII-only pattern missed Tamil hashtags, so a
    # Tamil hashtag line survived here and was appended a second time below.
    prose_lines = [
        line for line in text.splitlines()
        if not re.fullmatch(r"\s*(?:#[^\s#]+\s*)+", line)
        and not re.fullmatch(r"\s*(?:yt|shorts?|youtube(?:\s+shorts?)?)\s*", line, re.IGNORECASE)
        # Only the creator's validated list may become chapters: timestamp lines
        # already here (the writer's, or this block from an earlier pass) go,
        # with their heading, so none is invented and none appears twice.
        and not timestamp_line(line)
        and not re.fullmatch(r"\s*(?:chapters|timestamps)\s*:?\s*", line, re.IGNORECASE)
    ]
    text = re.sub(r"\n{3,}", "\n\n", "\n".join(prose_lines)).strip()

    emoji_by_category = {
        "gaming": "🎮",
        "cooking": "🍽️",
        "tech": "💻",
        "finance": "📈",
        "fitness": "💪",
        "quotes": "💭",
        "shorts": "🎬",
        "youtube_shorts": "🎬",
    }
    category_key = category.lower()
    if (
        category_key in emoji_by_category
        and not re.search(r"[\U0001F300-\U0001FAFF\u2600-\u27BF]", text)
    ):
        lowered = f"{topic} {category}".lower()
        # Whole words: "sad" inside "Sadhguru" or "ambassador" is no heartbreak.
        if re.search(r"\b(?:heartbreak|unrequited|sad(?:ness|der|dest|ly)?\b|betrayal)", lowered):
            emoji = "💔"
        else:
            emoji = emoji_by_category[category_key]
        text = f"{emoji} {text}"
    if block:
        text = f"{text}\n\n{block}"

    selected: list[str] = []
    existing = {match.casefold().rstrip(".,!?;:") for match in re.findall(r"#[^\s#]+", text)}
    for raw in hashtags or []:
        hashtag = normalize_hashtag(raw)
        if not hashtag:
            continue
        if hashtag.casefold() not in existing:
            selected.append(hashtag)
            existing.add(hashtag.casefold())
    if selected:
        text = f"{text}\n\n{' '.join(selected)}"
    return _youtube_safe(text)
