"""Research-backed, atomic tag selection for generated YouTube packages.

Research queries and YouTube result text are evidence sources. They are never
copied directly into the final tag list.
"""

from __future__ import annotations

import logging
import re
import unicodedata
from functools import lru_cache
from typing import Any, Iterable

from win_engine.analysis.generation_quality import (
    label_breaks_restrictions,
    has_unsupported_instructional_framing,
    is_short_content,
    source_requires_noninstructional_framing,
)
from win_engine.analysis.search_opportunities import UNSUPPORTED_ADJACENT_CONTEXT
from win_engine.analysis.source_cues import is_known_long_video
from win_engine.analysis.source_relevance import source_matches, broad_mood_only
from win_engine.analysis.text_tokens import (
    JOINERS,
    is_word_character,
    normalize_unicode,
    strip_stray_joiners,
    unicode_words,
)
from win_engine.analysis.topic_lock import infer_category, source_casing_map
from win_engine.analysis.transliteration import has_tamil, phonetic_keys, phonetic_match
from win_engine.ingestion.search_suggest import (
    MATCH_EXACT,
    SEARCHED_RULE,
    closest_suggestion,
    demand_rank,
    match_words,
    normalize_phrase,
    suggestion_index,
)

logger = logging.getLogger(__name__)


_FORMAT_GENERIC = {"short", "shorts", "yt", "video", "videos", "youtube", "content", "viral", "trending", "fyp"}
# The owner's two fixed tags, carried by every Short in every path. They are a
# standing choice of the channel owner, not search evidence: never looked up,
# never scored, never dropped, never listed as rejected, always the last two.
_PREFERRED_SHORT_TAGS = ("yt", "shorts")
FIXED_SHORT_TAGS = _PREFERRED_SHORT_TAGS

# What YouTube's search suggestions say about one tag (confirm_final_tag_demand).
DEMAND_SEARCHED = "searched"    # the tag is a suggestion; or, for a tag of two or more words, the tag plus one word is
DEMAND_NOT_FOUND = "not_found"  # YouTube was asked about the tag and returned nothing close
DEMAND_NOT_ASKED = "not_asked"  # no lookup could be made (turned off, failed, over the limit)
DEMAND_FIXED = "fixed"          # the owner's fixed tag: never asked about
_BROAD_EMOTIONAL_TERMS = {
    "emotion", "emotional", "feelings", "healing", "hurt", "loneliness", "lonely",
    "motivation", "pain", "sad", "sadness", "selfcare", "self-care",
}
_TOPIC_GENERIC = {"quote", "quotes", "emotional", "reflection", "reflections", "melancholy", "melancholic", "mood", "moods", "relatable", "deep", "motivation", "sad", "cinematic", "aesthetics", "finding", "watching", "moody", "atmospheric", "personal", "meaningful"}
# Stopwords for relevance that still name a subject of their own: a phrase
# that adds one the creator never wrote ("stop waiting for motivation") is not
# grounded. Tone and manner words ("deep", "emotional", "personal") only
# colour a quote search; "sad" has its own check (_unvoiced_mood).
_SUBJECT_STOPWORDS = {"motivation", "reflection", "reflections"}
_STOP = _FORMAT_GENERIC | _TOPIC_GENERIC | {"the", "and", "with", "from", "that", "this", "your", "about", "in", "of", "on", "at", "into", "when", "what", "how", "was", "were", "have", "has", "for", "are", "but", "not", "just"}
_VISUAL_TERMS = {"road", "traffic", "sunset", "sunrise", "sky", "rain", "rainy", "night", "moon", "beach", "mountain", "footage", "visual", "scene", "cloud", "clouds", "tree", "trees", "background", "backgrounds", "moving", "dark", "evening"}
_NOISY_TERMS = {"instagram", "whatsapp", "status", "sadstatus", "aesthetic", "aha9a"}
_CREATOR_META_TERMS = {
    "creator", "content", "video", "concept", "script", "source", "internal", "instruction",
    "guideline", "prompt", "context", "inventing", "invent", "making", "specific", "problem",
}
_CREATOR_META_PHRASES = (
    "without inventing", "without making up", "do not invent", "video concept", "creator content",
    "according to the prompt", "without context", "no specific life problem", "silent reflective quote",
    "minimal reflection",
)
# Not "a": a letter after a noun names a thing ("vitamin a", "plan a").
_FRAGMENT_ENDINGS = {
    "near", "one", "then", "every", "same", "even", "empty", "while", "neither", "after", "before", "with",
    "without", "of", "for", "to",
    "than", "that", "their", "your", "my", "its", "an", "the", "by", "and", "or", "but", "if", "so",
}
# A phrase lifted from a brief and cut short ends on a verb that needs its
# clause ("older get", "how rare have"); after its subject, "to" or a modal it
# ends one ("who you are", "the older you get", "nice to have", "must have").
# Not "can" or "do": "trash can", "things to do".
_CLAUSE_VERB_ENDINGS = {
    "is", "are", "was", "were", "be", "been", "am", "does", "did", "will", "would", "could",
    "should", "have", "has", "had", "get", "gets", "got",
}
_SUBJECT_WORDS = {"i", "you", "we", "they", "he", "she", "it", "who", "what", "people", "someone", "everyone"}
_CLAUSE_VERB_LEADS = _SUBJECT_WORDS | {"to", "must", "will", "would", "can", "could", "should", "might", "may"}
# A question word ends a label cut short ("screen why"), not a longer phrase ("no matter what").
_WH_ENDINGS = {"why", "how", "what", "when", "where", "which", "who", "whom"}
# A tag may not open with grammar that needs a clause before it. Not "the"
# or "at": "the office", "at home workout" are what people type; nor a
# question's opening ("is iphone 16 worth it", "which iphone to buy").
_FRAGMENT_STARTS = {"and", "but", "or", "of", "with", "from", "that", "then", "also", "than", "as", "by"}
# The creator's notes about the production, which a brief's prose carries
# ("the quote on the screen", "typewriter reveal"), are not what viewers
# search unless the video is about them: "text overlay capcut" is a real
# search on a CapCut tutorial (see _production_note). Whole words and
# phrases: "screen recording" stays a real search.
_NOTE_LABEL_WORDS = {"onscreen", "overlay", "typewriter", "narration", "voiceover", "backdrop", "broll"}
_NOTE_LABEL_PHRASES = (
    "on screen", "on the screen", "quote on", "screen text", "text overlay", "typewriter reveal",
    "voice over", "no narration", "b roll", "the video is", "video is of", "background is",
)
_ABSTRACT_CONCEPTS = {"heartbreak", "loneliness", "rejection", "healing", "loss", "abandonment", "forgotten", "unseen", "erased", "distance", "absence", "grief", "betrayal"}
_PHRASE_CONCEPTS = (
    "coping with feeling forgotten", "being forgotten by someone", "feeling forgotten",
    "emotional distance", "emotional absence", "emotional loss", "emotional healing",
    "emotional reflection", "personal rejection", "deep emotional quotes", "heartbreak sayings",
)
_MAX_TAG_WORDS = 7
_MAX_TAG_CHARS = 80
_MAX_TOKEN_CHARS = 32


def build_keyword_research(
    *, script: str, semantic: dict[str, Any] | None, youtube_results: Iterable[dict[str, Any]],
    research_queries: Iterable[dict[str, Any]], entity_signals: Iterable[dict[str, Any]],
    creator_brief: dict[str, Any] | None = None,
    search_opportunities: dict[str, Any] | None = None,
    query_diagnostics: dict[str, Any] | None = None,
    search_demand: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Create classified candidate concepts and attach research evidence.

    Semantic/creator concepts make the pool. YouTube queries/results validate
    those concepts; raw competitor language cannot become a tag candidate.
    """
    sem = semantic or {}
    brief = creator_brief or {}
    quote = str(brief.get("exact_quote") or brief.get("on_screen_text") or "")
    result_rows = [item for item in youtube_results if isinstance(item, dict)]
    query_rows = [item for item in research_queries if isinstance(item, dict)]
    content_terms = _content_terms(sem, script, brief)
    source_terms = _source_terms(script, brief)
    # Semantic evidence may also quote the target audience the creator typed.
    cited_terms = source_terms | (
        set(_tokens(brief.get("target_audience"))) if _brief_field_is_creator_supplied(brief, "target_audience") else set()
    )
    entity_rows = list(entity_signals)
    reflective = bool(quote) or source_requires_noninstructional_framing(script, brief)
    quote_short = bool(quote) and is_short_content(script, brief)
    search_themes = quote_search_themes(quote) if quote_short else []
    subjects = subject_terms(
        sem,
        # Entity signals are capitalised runs of the text; in a quote Short's
        # narration they are sentence openings ("Have", "In January", "Turn").
        # As the only subjects of "Some people don't leave all at once" they
        # blocked every search-suggestion lookup, so no tag was ever checked.
        [] if quote_short else entity_rows,
        source_terms,
        themes=[*quote_themes(quote, script), *_theme_subject_words(search_themes)] if reflective else (),
    )
    # The background ("rainy road with vehicles") decorates the video; words
    # only it mentions are not what the video is about.
    visual_only = set(_tokens(brief.get("visual_requirements") or "")) - set(_tokens(script)) - set(_tokens(quote))
    subjects -= visual_only
    visual_terms = set(_tokens(brief.get("visual_requirements") or ""))
    candidates: dict[str, dict[str, Any]] = {}
    opportunities = search_opportunities or {}
    semantic_evidence = _semantic_evidence_map(sem)

    _add(candidates, sem.get("primary_topic"), "semantic", "core_topic", content_terms, visual_terms, semantic_evidence=semantic_evidence)
    for value in sem.get("secondary_topics") or []:
        _add(candidates, value, "semantic", "secondary_topic", content_terms, visual_terms, semantic_evidence=semantic_evidence)
    for value in sem.get("search_intents") or []:
        _add(candidates, value, "semantic", "search_intent", content_terms, visual_terms, semantic_evidence=semantic_evidence)
    for cluster in sem.get("keyword_clusters") or []:
        if isinstance(cluster, dict):
            for value in cluster.get("candidates") or []:
                _add(candidates, value, "semantic_cluster", "long_tail", content_terms, visual_terms, semantic_evidence=semantic_evidence)
    for entity in entity_rows:
        if isinstance(entity, dict):
            _add(candidates, entity.get("entity"), "entity", "entity", content_terms, visual_terms)
    for audience in sem.get("audience") or []:
        _add(candidates, audience, "semantic", "audience", content_terms, visual_terms, semantic_evidence=semantic_evidence)
    # The theme the quote itself names, as viewers search it ("december quotes",
    # "new year quotes"). Scored like any candidate: a broad mood ("healing
    # quotes") still needs a search suggestion or matching results.
    for theme in search_themes:
        _add(candidates, f"{theme} quotes", "quote_theme", "search_intent", content_terms, visual_terms)
    # Focused planner queries are deterministic combinations of creator-backed
    # concepts (for example ``silence in grief``).  They are often better
    # search phrases than isolated quote words, so admit them as candidates
    # only when the complete meaningful phrase is strongly source-supported.
    # Raw YouTube result wording is still never promoted into the pool.
    non_instructional = source_requires_noninstructional_framing(script, brief)
    for query in query_rows:
        query_text = _normalize(query.get("query"))
        support_score, _ = _source_support(query_text, source_terms)
        if (
            query_text
            and len(_tokens(query_text)) <= 3
            and support_score >= 70
            and not (non_instructional and has_unsupported_instructional_framing(query_text))
            and _visual_score(query_text, visual_terms) <= _content_score(query_text, content_terms)
        ):
            _add(candidates, query_text, "research_query", "long_tail", content_terms, visual_terms)
    # Creator intent and viewer promise can prove relevance, but they are prose
    # instructions rather than atomic search terms. Semantic candidates may use
    # their concepts; the full sentences must never become tags themselves.
    for value in _creator_visual_concepts(brief.get("visual_requirements") or ""):
        _add(candidates, value, "creator_visual", "contextual", content_terms, visual_terms)
    for opportunity in opportunities.get("opportunities") or []:
        if isinstance(opportunity, dict):
            _add(
                candidates, opportunity.get("concept"), "research_discovery", "opportunity",
                content_terms, visual_terms, opportunity=opportunity,
            )

    # Search suggestions are phrases real viewers type. One becomes a candidate
    # only when every word is grounded in the creator's source or declared
    # language/format — "chettinad chicken biryani in tamil" qualifies,
    # "... in malayalam" and "s25 ultra vs iphone 17" do not.
    demand_index = suggestion_index(search_demand)
    source_letters = _single_letters(script, brief.get("content"), quote)
    painful = _voices_pain(script, brief)
    grounded_suggestions = [
        phrase for phrase in demand_index
        if _suggestion_is_grounded(phrase, source_terms, content_terms) and _mentions_subject(phrase, subjects)
        and not _foreign_single_letters(phrase, source_letters) and not _unvoiced_mood(phrase, painful)
    ]
    for phrase in grounded_suggestions:
        _add(candidates, phrase, "search_demand", "long_tail", content_terms, visual_terms)
    # Scoring treats "real viewers type this" as research evidence, so the
    # rank must be known before a candidate is scored.
    for candidate in candidates.values():
        candidate["demand_rank"] = _validated_demand_rank(str(candidate.get("keyword") or ""), demand_index, subjects)
        candidate["ambiguous_predictions"] = _ambiguous_predictions(candidate["keyword"], search_demand or {}, source_terms)

    scored: list[dict[str, Any]] = []
    rejected_before_selection = 0
    subject_text = _subject_text(script, brief)
    app_roots = _app_brief_roots(script, brief) | _footage_roots(script, brief)
    for candidate in candidates.values():
        skip = candidate.get("ambiguous_predictions") or _production_note(candidate["keyword"], subject_text) or _uses_app_brief_text(candidate["keyword"], app_roots)
        entry = None if skip else _score(
            candidate, result_rows, query_rows, quote, content_terms, source_terms, visual_terms, cited_terms,
        )
        if entry and not (non_instructional and (has_unsupported_instructional_framing(entry.get("keyword")) or _quote_advice_query(entry.get("keyword"), quote))):
            if non_instructional:
                entry["intent"] = "emotional_relatable"
            _annotate_demand(entry, demand_index, subjects)
            scored.append(entry)
        else:
            rejected_before_selection += 1
    scored.sort(key=lambda item: (-item["keyword_relevance_score"], item["keyword"]))
    core_targets = [item for item in scored if item.get("classification") != "contextual"]
    visual_targets = [item for item in scored if item.get("classification") == "contextual"]
    research_targets = _diverse(core_targets, limit=7)
    if len(research_targets) < 8 and visual_targets:
        research_targets.extend(_diverse(visual_targets, limit=1))
    relevant_results = sum(1 for row in result_rows if _result_relevant(row, content_terms))
    diagnostics = {
        **(query_diagnostics or {}),
        "relevant_youtube_results": relevant_results,
        "concepts_discovered": len(opportunities.get("opportunities") or []),
        "research_discovery_rejected": int(opportunities.get("rejected_count") or 0),
        "candidates_generated": len(candidates),
        "candidates_rejected_before_selection": rejected_before_selection,
        "candidates_survived_filtering": len(scored),
        "research_target_count": len(research_targets),
    }
    demand_validated = [item["keyword"] for item in scored if item.get("demand_validated")]
    demand_summary = {
        "status": str((search_demand or {}).get("status") or "not_checked"),
        "scope": "youtube_search_suggestions_not_volume",
        "queries": list((search_demand or {}).get("queries") or []),
        "suggestions": dict((search_demand or {}).get("suggestions") or {}),
        "grounded_suggestions": grounded_suggestions,
        "validated_keywords": demand_validated,
        "explanation": (
            "Phrases marked as validated appear in YouTube search predictions. Their position is an "
            "observed suggestion order, not measured popularity, search volume, or evidence of ranking potential."
        ),
    }
    return {
        "status": "youtube_evidence" if result_rows else "semantic_only",
        "confidence": "observed_youtube_relevance" if result_rows else "limited_without_youtube_research",
        "evidence_scope": "sampled_youtube_results_not_search_volume" if result_rows else "semantic_source_only",
        "search_volume_available": False,
        "search_demand_available": bool(demand_summary["suggestions"]),
        "search_demand": demand_summary,
        "subject_terms": sorted(subjects),
        "primary_topic": "" if any(
            item["keyword"] == _normalize(sem.get("primary_topic")) and item.get("unconfirmed_interpretation") for item in scored
        ) else _normalize(sem.get("primary_topic")),
        "limitations": [
            "The YouTube Data API exposes sampled matching results, not keyword search volume.",
            "A returned result supports phrase relevance only when the required meaningful terms appear in its public metadata.",
        ],
        "semantic_source": sem.get("source", "unknown"),
        "candidate_count": len(scored), "candidates": scored[:40], "selected_keywords": [], "selected_tags": [],
        "research_targets": research_targets,
        "search_opportunities": opportunities,
        "diagnostics": diagnostics,
        "research_policy": "Source-grounded focused queries may become tag candidates; YouTube results only validate them and raw result phrases are never copied into tags.",
        "content_terms": sorted(content_terms), "visual_terms": sorted(visual_terms),
    }


def select_final_tags(
    research: dict[str, Any], *, generated_tags: Iterable[str], title: str, script: str,
    creator_brief: dict[str, Any] | None = None, is_short: bool = False,
) -> tuple[list[str], dict[str, Any]]:
    """Select only strong, diverse, atomic concepts; never pad a tag count."""
    brief = creator_brief or {}
    short_requested = bool(is_short or is_short_content(script, brief))
    quote = str(brief.get("exact_quote") or brief.get("on_screen_text") or "")
    source_letters = _single_letters(script, brief.get("content"), quote)
    non_instructional = source_requires_noninstructional_framing(script, brief)
    content_terms = set(research.get("content_terms") or _tokens(script))
    visual_terms = set(research.get("visual_terms") or [])
    indexed = {
        str(item.get("keyword") or ""): dict(item) for item in research.get("candidates") or []
        if isinstance(item, dict) and item.get("keyword")
    }
    if short_requested:
        # The owner's fixed tags are added at the end; saved or foreign research
        # that lists them as candidates must not get them judged and "rejected".
        for key in [key for key in indexed if _normalize(key) in _PREFERRED_SHORT_TAGS]:
            del indexed[key]
    # Saved or foreign research can carry anything under "search_demand" (a
    # string, a list, phrases that are not text). Only the answered queries
    # with lists of phrases are read; the rest is treated as no lookup at all.
    saved_demand = research.get("search_demand")
    demand: dict[str, Any] = (
        {**saved_demand, "suggestions": _suggestion_lists(saved_demand)}
        if isinstance(saved_demand, dict) and saved_demand else {}
    )
    demand_index = _demand_index(demand)
    subjects = set(research.get("subject_terms") or [])
    source_terms = _source_terms(script, brief)
    # What grounds a tag the writer proposed: the video's content, or what
    # the creator told the tool the video is about and who it is for. With no
    # research (a spent quota, suggestions off) the content terms are the
    # script's words alone, and "childhood friend quotes" on a script that
    # never says "friend" was refused although the creator's own angle and
    # audience say exactly that: the Short shipped with yt and shorts only.
    # A tag grounded only that way must have every word in the creator's own
    # material, so one shared word cannot bring in a subject nobody stated
    # ("missing a partner" beside "people missing someone at Christmas").
    stated_terms = _creator_stated_terms(brief)
    writer_terms = content_terms | stated_terms
    writer_source_terms = source_terms | stated_terms
    # The audience line and the viewer promise say who the video is for, not
    # what it says ("For anyone who wants to cure diabetes naturally" beside a
    # script about a walk). They ground nothing by themselves: a Short's
    # writer tag whose words are all there may go on probation, where the
    # model review of the final package decides, and nowhere else.
    audience_terms = _creator_audience_terms(brief) if short_requested else set()
    # The creator's own words, a possessive read as its noun ("York's" says "York").
    own_terms = writer_source_terms | {
        word[:-2] for word in writer_source_terms if word.endswith(("'s", "’s")) and len(word) > 3}
    negated = _negated_roots(script, quote, brief.get("on_screen_text"), brief.get("unique_angle"),
                             brief.get("claim_restrictions")) if short_requested else set()

    # Model tags are suggestions, not authority. They need semantic support and
    # cannot create an unsupported niche or bypass the same validation rules.
    rejected_candidates: list[dict[str, Any]] = []
    for raw in generated_tags:
        for text in _atomic_concepts(raw):
            key = _normalize(text)
            if not key or key in indexed:
                continue
            # The owner's fixed tags are appended below. A writer repeating
            # them proposed nothing, so they are not recorded as rejected
            # "generic" candidates beside a final list that contains them.
            if short_requested and key in _PREFERRED_SHORT_TAGS:
                continue
            in_content = _semantic_support(key, content_terms)
            # Grounded by the creator's stated angle, quote or on-screen text alone.
            stated_only = not in_content and bool(stated_terms) and _semantic_support(key, writer_terms)
            # Or only with the audience line and the viewer promise counted in.
            audience_only = (not in_content and bool(audience_terms)
                             and _semantic_support(key, writer_terms | audience_terms))
            searched = _validated_demand_rank(key, demand_index, subjects) is not None
            broad = _is_broad_emotional(key) and not searched
            entry = None
            refusal = "broad_term_without_research_evidence" if broad else "missing_semantic_support"
            if not broad and in_content:
                classification, rejected = _classify(key, "model", content_terms, visual_terms)
                if rejected:
                    refusal = rejected
                else:
                    entry = _model_entry(key, classification, content_terms, visual_terms, source_terms)
                    # One shared word made a writer's tag "in the content":
                    # "mrbeast subway", "fortnite subway tracks" and "subway
                    # terror attack" (the script: "This is not about
                    # terrorism") shipped unread when the review was down. A
                    # Short's writer tag stands by itself only when every
                    # word of it is the creator's and it names nothing the
                    # source negates; otherwise the model review is its judge.
                    if short_requested and (
                        _source_support(key, own_terms)[0] < 100 or _names_negated(key, negated)
                    ):
                        entry["grounded_by"] = _PARTLY_GROUNDED
            elif not broad and (stated_only or audience_only):
                # Grounded only that way, every word of the tag must be in the
                # creator's own material.
                refusal = "weak_source_support" if stated_only else refusal
                if stated_only:
                    classification, rejected = _classify(key, "model", writer_terms, visual_terms)
                    candidate = None if rejected else _model_entry(
                        key, classification, writer_terms, visual_terms, writer_source_terms)
                    if rejected:
                        refusal = rejected
                    elif int(candidate.get("source_support_score") or 0) >= 100:
                        entry = candidate
                        entry["grounded_by"] = "creator_brief"
                        entry["selection_reason"] = entry["reason"] = _WRITER_BRIEF_GROUNDED_REASON
                        if short_requested and _names_negated(key, negated):
                            entry["grounded_by"] = _PARTLY_GROUNDED
                if entry is None and audience_only:
                    wide = writer_terms | audience_terms
                    classification, rejected = _classify(key, "model", wide, visual_terms)
                    candidate = None if rejected else _model_entry(
                        key, classification, wide, visual_terms, writer_source_terms | audience_terms)
                    if candidate is not None and int(candidate.get("source_support_score") or 0) >= 100:
                        entry = candidate
                        # Honest numbers: its support in what the video says, which is low.
                        entry["source_support_score"], _ = _source_support(key, writer_source_terms)
                        entry["source_support"] = (
                            "words of the creator's audience line or viewer promise, not of the script")
                        entry["grounded_by"] = _AUDIENCE_GROUNDED
                        entry["selection_reason"] = entry["reason"] = _WRITER_AUDIENCE_GROUNDED_REASON
                    elif candidate is not None or not stated_only:
                        refusal = "weak_source_support" if candidate is not None else (rejected or refusal)
            if entry is None:
                rejected_candidates.append({"keyword": key or str(text), "reason": refusal, "source": "model_suggestion"})
                continue
            _annotate_demand(entry, demand_index, subjects)
            indexed[key] = entry

    eligible: list[dict[str, Any]] = []
    probation_pool: list[dict[str, Any]] = []
    rejected_count = 0
    # What the creator wrote, their audience note included ("people reflecting
    # on a hard year" grounds "year end reflection"), for _adds_unwritten_subject.
    subject_sources = source_terms | content_terms | (
        set(_words(str(brief.get("target_audience") or ""))) if _brief_field_is_creator_supplied(brief, "target_audience")
        else set()
    )
    subject_text = _subject_text(script, brief)
    painful = _voices_pain(script, brief)
    app_roots = _app_brief_roots(script, brief)
    footage_roots = _footage_roots(script, brief)
    unresearched = not research.get("candidates") and not demand
    for item in indexed.values():
        entry = dict(item)
        keyword = str(entry.get("keyword") or "")
        if non_instructional and _ambiguous_predictions(keyword, demand, source_terms):
            rejected_count += 1
            rejected_candidates.append({"keyword": keyword, "reason": "ambiguous_search_predictions", "source": entry.get("source")})
            continue
        if quote and non_instructional and keyword in {"mind quotes", "heart quotes", "life quotes", "people quotes"}:
            rejected_count += 1
            rejected_candidates.append({"keyword": keyword, "reason": "broad_quote_topic", "source": entry.get("source")})
            continue
        if quote and non_instructional:
            entry["intent"] = "emotional_relatable"
        if quote and non_instructional and _quote_advice_query(keyword, quote):
            rejected_count += 1
            rejected_candidates.append({"keyword": keyword, "reason": "advice_intent_for_quote_only_content", "source": entry.get("source")})
            continue
        if quote and non_instructional and broad_mood_only(keyword) and not source_matches(keyword, quote):
            rejected_count += 1
            rejected_candidates.append({"keyword": keyword, "reason": "broad_mood_not_named_in_quote", "source": entry.get("source")})
            continue
        if _unvoiced_mood(entry.get("keyword"), painful):
            rejected_count += 1
            rejected_candidates.append({"keyword": entry.get("keyword"), "reason": "mood_not_in_source", "source": entry.get("source")})
            continue
        if _adds_unwritten_subject(entry.get("keyword"), subject_sources):
            rejected_count += 1
            rejected_candidates.append({"keyword": entry.get("keyword"), "reason": "subject_not_in_source", "source": entry.get("source")})
            continue
        # The creator's restrictions bind a tag like any other copy ("cure
        # diabetes naturally" beside "Never say it cures or treats diabetes").
        if label_breaks_restrictions(str(entry.get("keyword") or ""), str(script or ""), brief):
            rejected_count += 1
            rejected_candidates.append({"keyword": entry.get("keyword"), "reason": "restricted_claim", "source": entry.get("source")})
            continue
        if _uses_app_brief_text(entry.get("keyword"), app_roots):
            rejected_count += 1
            rejected_candidates.append({"keyword": entry.get("keyword"), "reason": "app_brief_text", "source": entry.get("source")})
            continue
        # The quote's own words ("stop explaining yourself") reproduce the
        # source; only instructional wording it does not contain is a claim.
        if non_instructional and has_unsupported_instructional_framing(entry.get("keyword"), f"{script}\n{quote}"):
            rejected_count += 1
            rejected_candidates.append({"keyword": entry.get("keyword"), "reason": "unsupported_instructional_framing", "source": entry.get("source")})
            continue
        if _production_note(entry.get("keyword"), subject_text):
            rejected_count += 1
            rejected_candidates.append({"keyword": entry.get("keyword"), "reason": "production_note", "source": entry.get("source")})
            continue
        if _uses_app_brief_text(entry.get("keyword"), footage_roots):
            rejected_count += 1
            rejected_candidates.append({"keyword": entry.get("keyword"), "reason": "footage_not_topic", "source": entry.get("source")})
            continue
        by_audience = entry.get("grounded_by") == _AUDIENCE_GROUNDED
        # A writer tag that does not stand by itself: the model review is its judge.
        on_trial = by_audience or entry.get("grounded_by") == _PARTLY_GROUNDED
        reject_reason = _reject_reason(
            entry, title, quote, writer_terms | audience_terms if by_audience
            else writer_terms if entry.get("grounded_by") == "creator_brief" else content_terms)
        if reject_reason:
            rejected_count += 1
            rejected_candidates.append({"keyword": entry.get("keyword"), "reason": reject_reason, "source": entry.get("source")})
            continue
        # Word overlap with the script is a poor judge of a topic phrase
        # ("childhood friendship" on a script that says "my friend" and "when
        # we were little"). The candidate is still rejected here, as before;
        # when no later rule refuses it either, it is remembered as one that
        # may go on probation (see _take_probation_tags).
        weak = int(entry.get("source_support_score") or 0) < 50 or on_trial
        if weak:
            rejected_count += 1
            rejected_candidates.append({"keyword": entry.get("keyword"), "reason": "weak_source_support", "source": entry.get("source")})
            if not short_requested or "entity" in {str(entry.get("source")), *map(str, entry.get("sources") or [])}:
                continue
            # Probation is for a phrase that shares too few of the creator's
            # words, never for one that shares none ("cryptocurrency
            # investing" beside a quote about small steps is another subject).
            if _source_support(str(entry.get("keyword") or ""), own_terms | _creator_audience_terms(brief))[0] <= 0:
                continue
        # The brief's own prose ("deep emotional resonance relatable truth and
        # life", "a relatable quiet reflection about surviving life") is what
        # the creator wrote to the tool, not what viewers search; a Short's
        # tag is a short phrase.
        brief_reason = (
            "too_long_for_a_short_tag" if short_requested and tag_length(entry.get("keyword")) > MAX_SHORT_TAG_CHARS
            else "brief_fragment" if not entry.get("demand_validated") and _brief_fragment(entry.get("keyword"), brief, script)
            else None
        )
        if brief_reason:
            if not weak:
                rejected_count += 1
                rejected_candidates.append({"keyword": entry.get("keyword"), "reason": brief_reason, "source": entry.get("source")})
            continue
        # One-letter model names carry the whole difference: "xbox series s"
        # passed as grounded on a video about the Series X.
        if _foreign_single_letters(entry.get("keyword"), source_letters):
            if not weak:
                rejected_count += 1
                rejected_candidates.append({"keyword": entry.get("keyword"), "reason": "model_letter_not_in_source", "source": entry.get("source")})
            continue
        # Entity signals are lifted from competitor titles. A name the creator
        # only partly used ("No Repeat Home" from "No Repeat Home Workout")
        # names a different video, unless viewers demonstrably search it.
        # On a quote Short they are capitalised runs of the narration or of a
        # competitor's title ("Hard This Year" from "Mahadev Knows How Hard
        # This Year Has Been"), and the suggestion lookup that "confirmed" it
        # was seeded with the phrase itself, so only the creator's own words count.
        if (
            entry.get("source") == "entity"
            and int(entry.get("source_support_score") or 0) < 100
            and (not entry.get("demand_validated") or (quote and short_requested))
        ):
            rejected_count += 1
            rejected_candidates.append({"keyword": entry.get("keyword"), "reason": "entity_not_in_source", "source": entry.get("source")})
            continue
        # Without research (the AI Shorts path makes none) a writer's tag has no
        # evidence to score; one the source's own words support is kept.
        quote_grounded = unresearched and entry.get("source") == "model" and (
            int(entry.get("source_support_score") or 0) >= 50 or on_trial)
        if int(entry.get("keyword_relevance_score") or 0) < 50 and not quote_grounded and not by_audience:
            if not weak:
                rejected_count += 1
                rejected_candidates.append({"keyword": entry.get("keyword"), "reason": "below_minimum_tag_quality", "source": entry.get("source")})
            continue
        if weak:
            # Refused for low word overlap and for nothing else.
            probation_pool.append(entry)
            continue
        eligible.append(entry)
    eligible.sort(key=lambda item: (-item["keyword_relevance_score"], item["keyword"]))
    if short_requested:
        # Phrases viewers really type fill a Short's tag slots first; a
        # high-scoring interpretation such as "trust violation" had been
        # taking the slots of "betrayal quotes".
        eligible.sort(key=lambda item: not item.get("demand_validated"))
    if quote and non_instructional:
        # Descriptive modifiers are not distinct subjects: deep hurt quotes
        # and hurt quotes should not occupy two slots, even if predicted.
        distinct = []
        seen_subjects = set()
        for item in sorted(eligible, key=lambda entry: not bool(re.search(r"\bquotes?\b", entry["keyword"]))):
            subject = frozenset(_term_root(word) for word in unicode_words(item["keyword"])
                if word not in {"quote", "quotes", "sayings", "deep", "sad", "emotional", "the", "and", "of", "about"})
            if subject in seen_subjects:
                continue
            seen_subjects.add(subject)
            distinct.append(item)
        eligible = distinct
    primary_codes ={token for token in _tokens(research.get("primary_topic")) if _MODEL_CODE_RE.fullmatch(token)}
    # What the lookups made so far say about each phrase. This step makes no
    # request of its own; confirm_final_tag_demand asks about the final tags
    # nobody has asked about yet.
    answered = _answered_queries(demand)
    for item in eligible:
        _stamp_demand_state(item, *_known_demand_state(item["keyword"], demand_index, answered),
                            evidence_present=bool(demand_index or answered))
    # A phrase YouTube was asked about and has nothing close for is one nobody
    # types ("vlookup sumif if formula chatgpt", "santa delivery math").
    unsearched = {item["keyword"] for item in eligible if item.get("demand_state") == DEMAND_NOT_FOUND}
    fixed_tags = list(_PREFERRED_SHORT_TAGS) if short_requested else []
    pool, variant_reasons = eligible, {}
    if short_requested:
        # Tags play a minimal role on a Short: two phrases of one family at
        # most and no filler variants, whatever the suggestions say. Then a
        # phrase YouTube has nothing for is left out, not shipped as if
        # researched; it returns only to a list with fewer than three tags.
        pool, variant_reasons = _without_near_duplicates(eligible)
        pool = [item for item in pool if item["keyword"] not in unsearched]
    chosen = _diverse_tag_selection(pool, limit=SHORT_SUBJECT_TAG_LIMIT if short_requested else 12,
                                    subjects=subjects, primary_codes=primary_codes, unsearched=unsearched,
                                    short=short_requested, reserved=fixed_tags)
    if short_requested:
        chosen = _keep_three_subject_tags(chosen, eligible, unsearched, reserved=fixed_tags)
    # YouTube's one stated use for tags: a name viewers spell another way.
    variant = _spelling_variant_entry(
        chosen, demand, subjects, source_terms, f"{script}\n{brief.get('content') or ''}\n{quote}",
        short=short_requested, limit=SHORT_SUBJECT_TAG_LIMIT if short_requested else 12, reserved=fixed_tags,
    )
    if variant:
        chosen.append(variant)
    # The owner's fixed tags close every Short's list, in this order.
    chosen = [item for item in chosen if item["keyword"] not in fixed_tags]
    if short_requested:
        on_probation = _take_probation_tags(
            chosen, probation_pool, demand_index, _answered_queries(demand), reserved=fixed_tags,
            quote_short=bool(quote and non_instructional))
        if on_probation:
            chosen.extend(on_probation)
            taken = {item["keyword"] for item in on_probation}
            rejected_candidates = [
                item for item in rejected_candidates
                if not (item.get("keyword") in taken and item.get("reason") == "weak_source_support")
            ]
            rejected_count = max(0, rejected_count - len(taken))
    chosen.extend(_platform_tag_entry(tag) for tag in fixed_tags)
    tags = [item["keyword"] for item in chosen]
    chosen_keys = set(tags)
    for item in eligible:
        if item["keyword"] not in chosen_keys:
            reason = variant_reasons.get(item["keyword"]) or (
                "no_youtube_search_suggestion" if short_requested and item["keyword"] in unsearched
                else "duplicate_or_low_diversity"
            )
            rejected_candidates.append({"keyword": item["keyword"], "reason": reason, "source": item.get("source")})
    baseline = _diverse(
        [item for item in eligible if item.get("source_classification") == "script_derived"],
        limit=10,
    )
    contribution = [
        item for item in chosen
        if item.get("source_classification") in {"combined", "research_discovered"}
    ]
    evidence = {
        **research, "selected_keywords": chosen, "selected_tags": tags,
        "rejected_candidate_count": rejected_count,
        "rejected_candidates": rejected_candidates,
        "tag_provenance": [
            {
                "tag": item["keyword"],
                "provenance": item.get("source_classification"),
                "source_support": item.get("source_support"),
                "source_support_score": item.get("source_support_score"),
                "intent": item.get("intent"),
                "topic_cluster": item.get("cluster"),
                "specificity": item.get("specificity_score"),
                "evidence_strength": item.get("research_evidence_score"),
                "matching_result_count": item.get("evidence_count"),
                "query_alignment_score": item.get("query_alignment_score"),
                "score": item.get("keyword_relevance_score"),
                "demand_state": item.get("demand_state"),
                **({"probation": True} if item.get("probation") is True else {}),
            }
            for item in chosen
        ],
        "probation_tags": [item["keyword"] for item in chosen if item.get("probation") is True],
        "fixed_tags": fixed_tags,
        "tag_demand_summary": _demand_summary(chosen),
        "tag_demand_states": {item["keyword"]: item.get("demand_state") for item in chosen},
        "tag_field": tag_field_report(tags),
        "selected_result_evidence": {
            "tags_with_matching_results": [
                item["keyword"] for item in chosen
                if item.get("classification") != "platform_format" and int(item.get("evidence_count") or 0) > 0
            ],
            "tags_without_matching_results": [
                item["keyword"] for item in chosen
                if item.get("classification") != "platform_format" and int(item.get("evidence_count") or 0) == 0
            ],
            "scope": "sampled_youtube_results_not_search_volume",
            "search_volume_available": False,
        },
        "research_contribution": {
            "research_selected_count": len(contribution),
            "combined_selected_count": sum(1 for item in contribution if item.get("source_classification") == "combined"),
            "research_discovered_selected_count": sum(1 for item in contribution if item.get("source_classification") == "research_discovered"),
            "selected_concepts": [item["keyword"] for item in contribution],
            "script_only_tags": [item["keyword"] for item in baseline],
            "research_enhanced_tags": tags,
            "material_change": bool(set(tags) - {item["keyword"] for item in baseline}),
            "summary": (
                "Research contributed validated concepts to the final tag set."
                if contribution else "No research-backed concept cleared the final relevance and diversity checks."
            ),
        },
        "diagnostics": {
            **(research.get("diagnostics") or {}),
            "candidates_rejected_at_selection": rejected_count,
            "candidates_selected": len(chosen),
        },
        "selection_policy": (
            "Tags are few, source-grounded phrases; YouTube says tags play a minimal role and mainly help with "
            "misspellings, so the list is never padded and no count is a target. " + SEARCHED_RULE + " "
            "A Short left with fewer than three subject tags takes its best phrases that were refused only for low "
            "word overlap with the script: they are on probation, marked as such, and ship only when the model "
            "review of the final package read them and did not call them irrelevant. "
            "On a Short, a phrase YouTube was asked about and has no close suggestion for is left out unless fewer "
            "than three subject tags would remain; at most two tags share one head phrase, and a tag that only adds "
            "a filler word to another is dropped. Multi-word result evidence requires strict phrase-term coverage "
            "and is never represented as search volume. Weak generic, visual-only, title-copy, quote-copy, "
            "malformed, duplicate, competitor-derived, and unsupported candidates are excluded; visual context is "
            "capped at one tag. The whole field stays under YouTube's 500-character limit, counted YouTube's way. "
            "Every Short ends with the owner's fixed tags yt and shorts: they are not search evidence and are "
            "never scored, looked up or dropped."
        ),
    }
    return tags, evidence


def synchronize_tag_evidence(evidence: dict[str, Any], tags: Iterable[str]) -> dict[str, Any]:
    """Rebuild every selected-tag view from one authoritative final tag list."""

    result = dict(evidence or {})
    final_tags = list(dict.fromkeys(_normalize(tag) for tag in tags if _normalize(tag)))
    indexed = {
        _normalize(item.get("keyword")): dict(item)
        for item in [*(result.get("selected_keywords") or []), *(result.get("candidates") or [])]
        if isinstance(item, dict) and _normalize(item.get("keyword"))
    }
    # What an earlier step already learned about a tag stays with it: a
    # candidate row replacing the selected one would otherwise forget that
    # YouTube was asked about the phrase.
    learned = {
        _normalize(item.get("keyword")): item for item in result.get("selected_keywords") or []
        if isinstance(item, dict) and item.get("demand_state")
    }
    demand_index = _demand_index(result.get("search_demand"))
    answered = _answered_queries(result.get("search_demand"))
    # A tag on probation stays marked whichever row describes it from here on.
    on_probation = {
        _normalize(item.get("keyword")): item for item in result.get("selected_keywords") or []
        if isinstance(item, dict) and item.get("probation") is True
        and _normalize(item.get("keyword")) not in _PREFERRED_SHORT_TAGS
    }
    selected: list[dict[str, Any]] = []
    for tag in final_tags:
        row = indexed.get(tag)
        if tag in _PREFERRED_SHORT_TAGS and (row is None or row.get("classification") != "platform_format"):
            row = _platform_tag_entry(tag)
        if row is None:
            continue
        if tag in on_probation:
            row["probation"] = True
            row["probation_reason"] = on_probation[tag].get("probation_reason") or PROBATION_REASON
        elif "probation" in row:
            row.pop("probation", None)
            row.pop("probation_reason", None)
        if row.get("classification") != "platform_format":
            prior = learned.get(tag)
            state, match = _remembered_demand_state(tag, demand_index, answered, prior)
            _stamp_demand_state(row, state, match, evidence_present=bool(demand_index or answered))
            if prior and prior.get("demand_state") == state:
                # The final check validated the selected row; the candidate row
                # that replaces it here never saw that lookup.
                if state == DEMAND_SEARCHED and prior.get("demand_validated") and not row.get("demand_validated"):
                    row["demand_validated"], row["demand_rank"] = True, prior.get("demand_rank")
                    row["search_demand"] = prior.get("search_demand") or "youtube_search_suggestion"
                if state == DEMAND_NOT_FOUND and prior.get("kept_without_search_evidence"):
                    row["kept_without_search_evidence"] = True
        selected.append(row)
    check = result.get("tag_demand_check")
    if isinstance(check, dict):
        # The final check's own lists name tags that were on the list it
        # checked. A tag a later step dropped (the gate, the model review) is
        # no longer "kept": left there, the page would list a tag that did
        # not ship. What was asked and what was dropped stay: both happened.
        shipped = set(final_tags)
        result["tag_demand_check"] = {
            **check,
            **{name: [tag for tag in check[name] if isinstance(tag, str) and _normalize(tag) in shipped]
               for name in ("kept_without_suggestion", "without_research_row") if isinstance(check.get(name), list)},
        }
    fixed_tags = [tag for tag in _PREFERRED_SHORT_TAGS if tag in final_tags]
    if fixed_tags and result.get("rejected_candidates"):
        # A final list that carries the owner's fixed tags never lists them as rejected.
        result["rejected_candidates"] = [
            item for item in result["rejected_candidates"]
            if not (isinstance(item, dict) and _normalize(item.get("keyword")) in fixed_tags)
        ]
    # A probation tag a later step took off the list is a rejected candidate again, and said.
    left_out = [key for key in on_probation if key not in final_tags]
    if left_out:
        listed_rejections = [item for item in result.get("rejected_candidates") or []] \
            if isinstance(result.get("rejected_candidates"), list) else []
        known = {_normalize(item.get("keyword")) for item in listed_rejections if isinstance(item, dict)}
        result["rejected_candidates"] = [
            *listed_rejections,
            *({"keyword": key, "reason": "probation_not_kept", "source": on_probation[key].get("source")}
              for key in left_out if key not in known),
        ]
    subject = [item for item in selected if item.get("classification") != "platform_format"]
    contribution = [item for item in subject if item.get("source_classification") in {"combined", "research_discovered"}]
    result.update({
        "probation_tags": [item["keyword"] for item in selected if item.get("probation") is True],
        "selected_keywords": selected,
        "selected_tags": [item["keyword"] for item in selected],
        "tag_provenance": [{
            "tag": item["keyword"], "provenance": item.get("source_classification"),
            "source_support": item.get("source_support"),
            "source_support_score": item.get("source_support_score"), "intent": item.get("intent"),
            "topic_cluster": item.get("cluster"), "specificity": item.get("specificity_score"),
            "evidence_strength": item.get("research_evidence_score"),
            "matching_result_count": item.get("evidence_count"),
            "query_alignment_score": item.get("query_alignment_score"),
            "score": item.get("keyword_relevance_score"),
            "demand_state": item.get("demand_state"),
            **({"probation": True} if item.get("probation") is True else {}),
        } for item in selected],
        "fixed_tags": fixed_tags,
        "tag_demand_summary": _demand_summary(selected),
        "tag_demand_states": {item["keyword"]: item.get("demand_state") for item in selected},
        "tag_field": tag_field_report(item["keyword"] for item in selected),
        "selected_result_evidence": {
            "tags_with_matching_results": [item["keyword"] for item in subject if int(item.get("evidence_count") or 0) > 0],
            "tags_without_matching_results": [item["keyword"] for item in subject if int(item.get("evidence_count") or 0) == 0],
            "scope": "sampled_youtube_results_not_search_volume", "search_volume_available": False,
        },
    })
    previous = dict(result.get("research_contribution") or {})
    previous.update({
        "research_selected_count": len(contribution),
        "combined_selected_count": sum(item.get("source_classification") == "combined" for item in contribution),
        "research_discovered_selected_count": sum(item.get("source_classification") == "research_discovered" for item in contribution),
        "selected_concepts": [item["keyword"] for item in contribution],
        "research_enhanced_tags": [item["keyword"] for item in selected],
    })
    result["research_contribution"] = previous
    return result


# Extra search-suggestion lookups one package may spend on its final tags.
FINAL_TAG_LOOKUP_LIMIT = 8
# More tags than this cannot fit YouTube's 500 characters; a longer list is cut before any work.
_MAX_FINAL_TAGS = 170


def confirm_final_tag_demand(
    tags: Iterable[Any], keyword_research: dict[str, Any] | None, *, language: str, region: str,
    short_form: bool, suggest: Any = None, max_lookups: int = FINAL_TAG_LOOKUP_LIMIT,
) -> tuple[list[str], dict[str, Any]]:
    """Check the final tags against YouTube's search suggestions and say honestly what was found.

    Call it after the last change to the tag list. It returns the list to
    ship (tags in this module's normal form, as select_final_tags returns
    them) and the evidence that explains it. Each final subject tag gets one
    ``demand_state`` on its selected row:

    * ``"searched"``: the tag is a suggestion, or, for a tag of two or more
      words, a suggestion is the tag with one word added before or after it.
      A one-word tag needs the exact suggestion: "subway surfers" says
      nothing about "subway" (search_suggest.suggestion_match holds the rule).
    * ``"not_found"``: YouTube was asked about the tag and returned nothing close.
    * ``"not_asked"``: no lookup could be made: suggestions are turned off,
      the request failed, or the lookup limit was spent.

    A tag nobody asked about yet is looked up now: at most ``max_lookups``
    requests (never more than FINAL_TAG_LOOKUP_LIMIT) for one package across
    every call (the count travels in the evidence), through the same cache,
    timeout and on/off settings research uses. ``suggest`` replaces the
    configured client: an object with ``fetch(queries, language=...,
    region=...)`` or a callable of that shape.

    On a Short a ``"not_found"`` tag is dropped, unless fewer than three
    subject tags would remain: then the best by source support stay, still
    marked ``"not_found"``. ``"not_asked"`` tags stay. A Short also keeps at
    most two tags built on one phrase (the same two opening words, or one
    tag inside the other), at most three that open with the same word, and
    never a tag that only adds a filler word to another. Long-form tags are kept and labelled. In every format a repeated
    tag, a tag outside YouTube's 2-100 characters and whatever would push
    the field past the character budget is left out.

    A Short's list always ends with the owner's fixed tags ``yt`` and
    ``shorts``. They are never looked up, never dropped and never counted.

    The evidence gains ``tag_demand_summary`` ({"searched", "not_found",
    "not_asked"} over the final subject tags), ``tag_demand_states`` (every
    final tag's state), ``tag_demand_check`` (what was asked, dropped and
    kept), ``fixed_tags`` and ``tag_field``; lookups are merged into
    ``search_demand``. Calling it again with its own result returns the same
    list and asks nothing. The evidence passed in is not changed. It never
    raises: on any failure the list comes back unchanged apart from the
    fixed tags.
    """

    listed = _listed_tags(tags)
    try:
        short_form = bool(short_form)
    except Exception:
        short_form = False
    try:
        return _confirm_final_tag_demand(
            listed, keyword_research if isinstance(keyword_research, dict) else {},
            language=str(language or "english"), region=str(region or "global"),
            short_form=short_form, suggest=suggest, max_lookups=max_lookups,
        )
    except Exception as exc:  # a tag check must never cost the package
        logger.warning("Final tag check against search suggestions failed: %s", type(exc).__name__)
        evidence = dict(keyword_research) if isinstance(keyword_research, dict) else {}
        # The failure may have come after the lookups were made: the limit
        # counts as spent, so a check that keeps failing cannot keep asking.
        check = evidence.get("tag_demand_check")
        evidence["tag_demand_check"] = {
            **(check if isinstance(check, dict) else {}),
            "status": "check_failed", "lookups_used": FINAL_TAG_LOOKUP_LIMIT,
        }
        try:
            kept = _clean_final_tags(listed, short_form)[0]
        except Exception:
            kept = []
        final = [*kept, *(_PREFERRED_SHORT_TAGS if short_form else ())]
        try:
            return final, synchronize_tag_evidence(evidence, final)
        except Exception:
            return final, evidence


def _listed_tags(tags: Any) -> list[str]:
    """The tags as a list of text, read once: a generator is not read twice, and what is not text is not a tag."""

    if isinstance(tags, str):
        return [tags]
    if tags is None or isinstance(tags, (bytes, dict)):
        return []
    listed: list[str] = []
    try:
        for tag in tags:
            if isinstance(tag, str):
                listed.append(tag)
            if len(listed) >= 4 * _MAX_FINAL_TAGS:
                break
    except Exception:  # not iterable, or a generator that fails midway: what was read is kept
        pass
    return listed


def _format_filler(key: str) -> bool:
    """A tag made only of format words ("yt shorts", "youtube shorts", "viral video"): it names no subject."""

    words = key.replace("-", " ").split()
    return bool(words) and all(word in _FORMAT_GENERIC for word in words)


def _clean_final_tags(tags: list[str], short_form: bool) -> tuple[list[str], list[dict[str, str]]]:
    """The subject tags, once each, in this module's normal form and inside YouTube's per-tag limits.

    A Short's fixed tags are set aside (they are re-added last), and a tag
    that only repeats format words beside them is not a subject tag.
    """

    kept: list[str] = []
    dropped: list[dict[str, str]] = []
    seen: set[str] = set()
    for raw in tags:
        key = _normalize(raw)
        if not key or (short_form and key in _PREFERRED_SHORT_TAGS) or key in seen:
            continue  # YouTube drops a repeated tag
        seen.add(key)
        if not YOUTUBE_TAG_MIN_CHARS <= len(key) <= YOUTUBE_TAG_MAX_CHARS:
            dropped.append({"keyword": key, "reason": "outside_youtube_tag_length"})
        elif short_form and _format_filler(key):
            dropped.append({"keyword": key, "reason": "format_filler"})
        elif len(kept) < _MAX_FINAL_TAGS:
            kept.append(key)
    return kept, dropped


def _ask_suggestions(suggest: Any, queries: list[str], *, language: str, region: str, limit: int) -> dict[str, Any]:
    """One bounded, fail-soft lookup. ``suggest`` None means the app's configured client."""

    try:
        client = suggest
        if client is None:
            from win_engine.ingestion.search_suggest import configured_client

            client = configured_client(max_queries=limit)
        fetch = getattr(client, "fetch", None) or client
        result = fetch(queries[:limit], language=language, region=region)
    except Exception as exc:
        logger.warning("Search suggestions for the final tags are unavailable: %s", type(exc).__name__)
        return {"status": "unavailable", "suggestions": {}, "failed_queries": list(queries[:limit])}
    return result if isinstance(result, dict) else {"status": "unavailable", "suggestions": {}}


def _confirm_final_tag_demand(
    tags: list[str], keyword_research: dict[str, Any], *, language: str, region: str,
    short_form: bool, suggest: Any, max_lookups: Any,
) -> tuple[list[str], dict[str, Any]]:
    evidence = dict(keyword_research or {})
    had_demand = isinstance(evidence.get("search_demand"), dict) and bool(evidence["search_demand"])
    demand = dict(evidence["search_demand"]) if had_demand else {}
    suggestions = _suggestion_lists(demand)
    check = dict(evidence["tag_demand_check"]) if isinstance(evidence.get("tag_demand_check"), dict) else {}
    earlier_drops = [item for item in check.get("dropped") or [] if isinstance(item, dict)] \
        if isinstance(check.get("dropped"), list) else []
    earlier_drop_keys = {(str(item.get("keyword")), str(item.get("reason"))) for item in earlier_drops}
    subject, dropped = _clean_final_tags(tags, short_form)

    def row_list(name: str) -> list[dict[str, Any]]:
        value = evidence.get(name)
        return [item for item in value if isinstance(item, dict)] if isinstance(value, list) else []

    rows = {_normalize(item.get("keyword")): item for item in [*row_list("candidates"), *row_list("selected_keywords")]
            if _normalize(item.get("keyword"))}
    # What an earlier check learned stays known when another step replaced the suggestions on record.
    learned = {_normalize(item.get("keyword")): item for item in row_list("selected_keywords")
               if item.get("demand_state") in {DEMAND_SEARCHED, DEMAND_NOT_FOUND}}

    def read_states() -> dict[str, tuple[str, dict[str, Any] | None]]:
        index = suggestion_index({"suggestions": suggestions})
        answered = _answered_queries({"suggestions": suggestions})
        return {tag: _remembered_demand_state(tag, index, answered, learned.get(tag)) for tag in subject}

    # 1. Ask about the tags nobody asked about yet, inside what is left of the limit.
    states = read_states()
    pending = [tag for tag in subject if states[tag][0] == DEMAND_NOT_ASKED and tag not in _PREFERRED_SHORT_TAGS]
    limit = min(FINAL_TAG_LOOKUP_LIMIT, max(0, _as_int(max_lookups, FINAL_TAG_LOOKUP_LIMIT)))
    used = max(0, _as_int(check.get("lookups_used"), 0))
    allowance = max(0, limit - used)
    asked_now: list[str] = []
    failed_now: list[str] = []
    status = "not_needed"
    if pending and allowance <= 0:
        status = "lookup_limit_spent"
    elif pending:
        queries = list(dict.fromkeys(normalize_phrase(tag) for tag in pending))[:allowance]
        result = _ask_suggestions(suggest, queries, language=language, region=region, limit=allowance)
        status = str(result.get("status") or "unavailable")
        returned = _suggestion_lists(result)
        answered_now = {match_words(query): rows_ for query, rows_ in returned.items()}
        failed = result.get("failed_queries")
        failed_words = {match_words(query) for query in failed if isinstance(query, str)} \
            if isinstance(failed, (list, tuple, set)) else set()
        for query in queries:
            words = match_words(query)
            if words in answered_now:
                suggestions[query] = [text for text in map(normalize_phrase, answered_now[words]) if text][:10]
                asked_now.append(query)
            elif words in failed_words:
                failed_now.append(query)
        used += len(asked_now) + len(failed_now)
        states = read_states()

    def number(tag: str, field: str) -> int:
        return _as_int(rows.get(tag, {}).get(field), 0)

    # 2. A Short keeps few tags: no near-duplicates, and nothing YouTube was asked about and has nothing for.
    kept = list(subject)
    if short_form:
        survivors, reasons = _without_near_duplicates([
            {**rows.get(tag, {}), "keyword": tag, "demand_state": states[tag][0],
             "demand_match": (states[tag][1] or {}).get("match")}
            for tag in kept
        ])
        surviving = {item["keyword"] for item in survivors}
        dropped.extend({"keyword": tag, "reason": reasons.get(tag, "near_duplicate_tag")}
                       for tag in kept if tag not in surviving)
        kept = [tag for tag in kept if tag in surviving]
        position = {tag: place for place, tag in enumerate(kept)}
        found = [tag for tag in kept if states[tag][0] != DEMAND_NOT_FOUND]
        missing = [tag for tag in kept if states[tag][0] == DEMAND_NOT_FOUND]
        spare = max(0, _SHORT_SPARSE_TAG_COUNT - len(found))
        best = set(sorted(missing, key=lambda tag: (
            -number(tag, "source_support_score"), -number(tag, "keyword_relevance_score"), position[tag],
        ))[:spare])
        dropped.extend({"keyword": tag, "reason": "no_youtube_search_suggestion"} for tag in missing if tag not in best)
        kept = [tag for tag in kept if states[tag][0] != DEMAND_NOT_FOUND or tag in best]

    # 3. YouTube's limit for the whole field, counted its way, fixed tags included.
    fixed = list(_PREFERRED_SHORT_TAGS) if short_form else []
    if youtube_tag_length([*kept, *fixed]) > _TAG_CHARACTER_BUDGET:
        # The least supported goes first: nothing found, then never asked, then the last one listed.
        order = {DEMAND_NOT_FOUND: 0, DEMAND_NOT_ASKED: 1, DEMAND_SEARCHED: 2}
        place = {tag: index for index, tag in enumerate(kept)}
        length = youtube_tag_length([*kept, *fixed])
        removed: set[str] = set()
        for tag in sorted(kept, key=lambda tag: (order[states[tag][0]], -place[tag])):
            if length <= _TAG_CHARACTER_BUDGET:
                break
            length -= youtube_tag_length([tag]) + 1
            removed.add(tag)
            dropped.append({"keyword": tag, "reason": "over_youtube_tag_field_budget"})
        kept = [tag for tag in kept if tag not in removed]

    final = [*kept, *fixed]

    # 4. The evidence: lookups merged, one state on every selected row, an honest summary.
    if had_demand or asked_now:
        demand["suggestions"] = suggestions
        queries_before = demand.get("queries") if isinstance(demand.get("queries"), list) else []
        demand["queries"] = list(dict.fromkeys([*(query for query in queries_before if isinstance(query, str)), *asked_now]))
        demand.setdefault("scope", "youtube_search_suggestions_not_volume")
        if asked_now and str(demand.get("status") or "not_checked") in {
            "not_checked", "disabled", "unavailable", "no_seed_queries",
        }:
            # Research found no suggestions (or never looked); this check did.
            demand["status"] = "ok" if not failed_now else "partial"
        evidence["search_demand"] = demand
        evidence["search_demand_available"] = bool(suggestions)
    result = synchronize_tag_evidence(evidence, final)
    index = suggestion_index({"suggestions": suggestions})
    subject_terms = result.get("subject_terms")
    subjects = {term for term in subject_terms if isinstance(term, str)} if isinstance(subject_terms, list) else set()
    selected_rows = {_normalize(item.get("keyword")): item for item in result.get("selected_keywords") or []}
    for tag in kept:
        row = selected_rows.get(tag)
        if row is None or row.get("classification") == "platform_format":
            continue
        state, match = states[tag]
        _stamp_demand_state(row, state, match, evidence_present=bool(suggestions))
        if state == DEMAND_SEARCHED and not row.get("demand_validated"):
            # The same test every other step applies before calling a phrase validated.
            rank = _validated_demand_rank(tag, index, subjects)
            if rank is not None:
                row["demand_validated"], row["demand_rank"] = True, rank
                row["search_demand"] = "youtube_search_suggestion"
    # On long-form "yt" or "shorts" may arrive as ordinary tags: never asked about, never counted.
    counted = [tag for tag in kept if tag not in _PREFERRED_SHORT_TAGS]
    final_states = {tag: (states[tag][0] if tag in counted else DEMAND_FIXED) for tag in kept}
    final_states.update({tag: DEMAND_FIXED for tag in fixed})
    summary = {state: sum(1 for tag in counted if states[tag][0] == state)
               for state in (DEMAND_SEARCHED, DEMAND_NOT_FOUND, DEMAND_NOT_ASKED)}
    for item in result.get("tag_provenance") or []:
        if isinstance(item, dict) and item.get("tag") in selected_rows:
            item["demand_state"] = selected_rows[item["tag"]].get("demand_state")
    if isinstance(result.get("search_demand"), dict) and result["search_demand"]:
        validated_before = demand.get("validated_keywords") if isinstance(demand.get("validated_keywords"), list) else []
        result["search_demand"] = {
            **result["search_demand"],
            "validated_keywords": list(dict.fromkeys([
                *(keyword for keyword in validated_before
                  if isinstance(keyword, str) and closest_suggestion(keyword, index) is not None),
                *(row["keyword"] for row in result.get("selected_keywords") or [] if row.get("demand_validated")),
            ])),
        }
    rejected_before = [item for item in result.get("rejected_candidates") or [] if isinstance(item, dict)] \
        if isinstance(result.get("rejected_candidates"), list) else []
    already = {(_normalize(item.get("keyword")), str(item.get("reason"))) for item in rejected_before}
    result["rejected_candidates"] = [
        *rejected_before,
        *({**item, "source": "final_tag_check"} for item in dropped if (item["keyword"], item["reason"]) not in already),
    ]
    result["tag_demand_summary"] = summary
    result["tag_demand_states"] = final_states
    result["fixed_tags"] = fixed
    result["tag_field"] = tag_field_report(final)
    asked_before = [query for query in check.get("asked") or [] if isinstance(query, str)] \
        if isinstance(check.get("asked"), list) else []
    result["tag_demand_check"] = {
        "rule": SEARCHED_RULE,
        "status": status,
        "lookup_limit": limit,
        "lookups_used": used,
        "asked": list(dict.fromkeys([*asked_before, *asked_now])),
        "failed": list(dict.fromkeys(failed_now)),
        "dropped": [*earlier_drops, *(item for item in dropped
                                      if (item["keyword"], item["reason"]) not in earlier_drop_keys)],
        "kept_without_suggestion": [tag for tag in counted if states[tag][0] == DEMAND_NOT_FOUND],
        "without_research_row": [tag for tag in counted if tag not in selected_rows],
        "short_form": short_form,
    }
    return final, result


def _add(
    target: dict[str, dict[str, Any]], value: Any, source: str, hint: str,
    content_terms: set[str], visual_terms: set[str], opportunity: dict[str, Any] | None = None,
    semantic_evidence: dict[str, dict[str, str]] | None = None,
) -> None:
    for raw in _atomic_concepts(value):
        text = _normalize(raw)
        if not text:
            continue
        classification, rejected = _classify(text, hint, content_terms, visual_terms)
        if rejected:
            continue
        proof = (semantic_evidence or {}).get(text)
        actual_source = "semantic_visual" if proof and proof.get("source_scope") == "visual" else source
        if actual_source == "semantic_visual":
            classification = "contextual"
        entry = target.setdefault(text, {"keyword": text, "sources": set(), "classification": classification})
        entry["sources"].add(actual_source)
        if proof:
            entry["semantic_evidence"] = dict(proof)
        if opportunity:
            entry["opportunity"] = dict(opportunity)
        if _class_rank(classification) < _class_rank(str(entry.get("classification") or "generic")):
            entry["classification"] = classification


def _score(candidate: dict[str, Any], results: list[dict[str, Any]], queries: list[dict[str, Any]], quote: str, content_terms: set[str], source_terms: set[str], visual_terms: set[str], cited_terms: set[str]) -> dict[str, Any] | None:
    text = str(candidate["keyword"])
    classification = str(candidate.get("classification") or "generic")
    opportunity = candidate.get("opportunity") if isinstance(candidate.get("opportunity"), dict) else {}
    semantic_evidence = candidate.get("semantic_evidence") if isinstance(candidate.get("semantic_evidence"), dict) else {}
    # The cited phrase must be the creator's words; one leaning on app-written
    # brief text ("loved preserve") proves nothing.
    if semantic_evidence and _source_support(str(semantic_evidence.get("source_phrase") or ""), cited_terms)[0] < 100:
        semantic_evidence = {}
    semantic_confirmation = bool(opportunity.get("semantic_confirmed")) and int(opportunity.get("script_relevance_score") or 0) >= 70
    # Gemini confirmation may score and describe an opportunity, but it cannot
    # replace an actual anchor in the creator source/semantic core. This stops
    # a related-result theme from inventing a new situation, diagnosis, or
    # relationship event around the video.
    creator_visual = "creator_visual" in (candidate.get("sources") or [])
    if not _semantic_support(text, content_terms) and not (creator_visual and _visual_score(text, visual_terms)):
        return None
    source_support_score, source_support = _source_support(text, source_terms)
    # A one-word reading that shares no word with the creator's text ("daters" for
    # "Be with someone") is Gemini's alone until results or a search suggestion
    # confirm it. Phrased meanings ("protecting your energy") keep their support.
    unconfirmed = bool(
        semantic_evidence and semantic_evidence.get("relationship") != "direct" and not source_support_score
        and len(text.split()) == 1
        and not _evidence_count(text, results) and candidate.get("demand_rank") is None
    )
    if semantic_evidence and not unconfirmed:
        # The same rule as semantic_research._reading_is_grounded: a reading of
        # one phrase within the source ("nostalgia" for "wish I could go back")
        # is grounded without a shared word; one that cites the whole source
        # as a metaphor for something else is not.
        cited = set(_tokens(semantic_evidence.get("source_phrase")))
        # Measured against the quote itself when there is one: the brief adds
        # words around a quote, so a citation of the whole quote would otherwise
        # look like a sub-span of the source.
        whole = set(_tokens(quote)) or set(source_terms)
        grounded = _shares_source_root(text, source_terms) or (bool(cited) and cited < whole)
        if grounded:
            source_support_score = max(source_support_score, 85)
            source_support = (
                f"validated {semantic_evidence.get('relationship', 'semantic')} interpretation of creator phrase: "
                f"{semantic_evidence.get('source_phrase', '')}"
            )[:300]
        else:
            # The citation proves the creator's phrase exists, not that this
            # reading of it is theirs: "cryptocurrency investing" cited a quote
            # about small steps as its metaphor and shipped with 85 support.
            source_support_score = min(source_support_score, 40)
            source_support = "interpretation shares no word with the creator source"
    if "research_discovery" in (candidate.get("sources") or []) and source_support_score < 70:
        return None
    content_relevance = max(
        _content_score(text, content_terms),
        min(42, int(opportunity.get("script_relevance_score") or 0) // 2) if semantic_confirmation else 0,
    )
    visual_relevance = _visual_score(text, visual_terms)
    evidence_count = _evidence_count(text, results)
    tokens = set(_tokens(text))
    if evidence_count >= 1 and tokens and len(tokens & content_terms) == len(tokens) and len(tokens) >= 2:
        content_relevance = max(content_relevance, 42)
    # A broad emotional phrase needs evidence that people look for it. Two
    # matching results were the only accepted proof; appearing in YouTube's
    # own search suggestions ("betrayal quotes") is stronger proof of exactly that.
    if _is_broad_emotional(text) and evidence_count < 2 and candidate.get("demand_rank") is None:
        return None
    if classification == "entity" and content_relevance < 28:
        return None
    if classification == "audience" and (content_relevance < 42 or _evidence_count(text, results) == 0):
        return None
    if classification == "contextual" and (
        source_support_score < 70 or evidence_count < 1
    ):
        return None
    query_support = _query_support(text, queries)
    opportunity_evidence = int(opportunity.get("research_relevance_score") or 0)
    evidence_score = min(24, evidence_count * 8)
    if semantic_confirmation and evidence_count:
        evidence_score = max(evidence_score, min(24, opportunity_evidence // 4))
    query_alignment_score = min(4, query_support * 2)
    intent_score = _intent_score(classification)
    specificity = _specificity_score(text)
    if "quote_theme" in (candidate.get("sources") or []):
        # "december quotes" is two typed words; "quotes" only drops out as a
        # relevance stopword, which scored it as vague as a lone word.
        specificity = max(specificity, 12)
    focused_evidence_phrase = bool(
        "research_query" in (candidate.get("sources") or [])
        and evidence_count >= 1
        and 1 < len(_tokens(text)) <= 4
    )
    grounded_paraphrase = bool(semantic_evidence and semantic_evidence.get("source_scope") != "visual"
        and 1 < len(_tokens(text)) <= 4 and _normalize(text) not in _normalize(quote))
    named_theme = "quote_theme" in (candidate.get("sources") or []) and _normalize(text) not in _normalize(quote)
    quote_copy_penalty = 18 if _quote_like(text, quote) and not (focused_evidence_phrase or grounded_paraphrase or named_theme) else 0
    total = max(0, min(100, content_relevance + evidence_score + query_alignment_score + intent_score + specificity + source_support_score // 7 - quote_copy_penalty))
    if total < 28:
        return None
    sources = sorted(candidate.get("sources") or [])
    source_classification = _source_classification(sources, evidence_count, semantic_confirmation)
    return {
        "keyword": text, "sources": sources, "source": "+".join(sources), "source_classification": source_classification,
        "classification": classification,
        "content_relevance_score": content_relevance, "visual_relevance_score": visual_relevance,
        "source_support_score": source_support_score, "source_support": source_support,
        "research_evidence_score": evidence_score, "query_alignment_score": query_alignment_score,
        "intent_score": intent_score, "specificity_score": specificity,
        "diversity_score": None, "keyword_relevance_score": total, "evidence_count": evidence_count,
        "semantic_confirmed": semantic_confirmation,
        "semantic_evidence": semantic_evidence or None, "unconfirmed_interpretation": unconfirmed,
        "cluster": str(opportunity.get("cluster") or _family(text)),
        "intent": str(opportunity.get("intent") or _intent_label(classification)),
        "selection_reason": _reason(classification, evidence_count, query_support, source_classification),
        "reason": _reason(classification, evidence_count, query_support, source_classification),
    }


def _semantic_evidence_map(semantic: dict[str, Any]) -> dict[str, dict[str, str]]:
    """Expose only evidence that passed semantic_research's creator-source checks."""

    if semantic.get("concept_evidence_validated") is not True:
        return {}
    result: dict[str, dict[str, str]] = {}
    for item in semantic.get("concept_evidence") or []:
        if not isinstance(item, dict):
            continue
        concept = _normalize(item.get("concept"))
        phrase = str(item.get("source_phrase") or "").strip()
        relationship = str(item.get("relationship") or "").strip().casefold()
        source_scope = str(item.get("source_scope") or "content").strip().casefold()
        if concept and phrase and relationship in {"direct", "paraphrase", "metaphor"}:
            result[concept] = {
                "concept": concept, "source_phrase": phrase, "relationship": relationship,
                "source_scope": "visual" if source_scope == "visual" else "content",
            }
    return result


_FIXED_TAG_REASON = (
    "The owner's fixed tag, added to every Short. It is not search evidence: it is never looked up, "
    "earns no score and is never dropped."
)


def _platform_tag_entry(text: str) -> dict[str, Any]:
    return {
        "keyword": text, "sources": ["creator_strategy"], "source": "creator_strategy",
        "source_classification": "creator_strategy", "classification": "platform_format",
        "content_relevance_score": 0, "visual_relevance_score": 0,
        "source_support_score": 100, "source_support": "the owner's fixed tag on every Short",
        "research_evidence_score": 0, "intent_score": 0, "specificity_score": 0,
        "diversity_score": 100.0, "keyword_relevance_score": 0, "evidence_count": 0,
        "cluster": "platform", "intent": "owner_fixed_tag",
        "fixed": True, "demand_state": DEMAND_FIXED,
        "selection_reason": _FIXED_TAG_REASON,
        "reason": _FIXED_TAG_REASON,
    }


def _model_entry(
    text: str, classification: str, content_terms: set[str], visual_terms: set[str], source_terms: set[str],
) -> dict[str, Any]:
    content = _content_score(text, content_terms)
    visual = _visual_score(text, visual_terms)
    intent = _intent_score(classification)
    specificity = _specificity_score(text)
    # Measured like every other candidate. A flat 100 let "startup hiring
    # mistakes" pass as fully grounded on a script that never says "mistakes".
    support_score, support = _source_support(text, source_terms)
    return {
        "keyword": text, "sources": ["model"], "source": "model", "source_classification": "script_derived", "classification": classification,
        "content_relevance_score": content, "visual_relevance_score": visual, "research_evidence_score": 0,
        "source_support_score": support_score, "source_support": support,
        "intent_score": intent, "specificity_score": specificity, "diversity_score": None,
        "keyword_relevance_score": content + intent + specificity, "evidence_count": 0,
        "cluster": _family(text), "intent": _intent_label(classification),
        # Who proposed it, in plain words ("source" keeps its older value for existing readers).
        "origin": "writer",
        "selection_reason": "Model suggestion retained only because it matches the semantic topic; it has no independent YouTube evidence.",
        "reason": "Model suggestion retained only because it matches the semantic topic; it has no independent YouTube evidence.",
    }


def _atomic_concepts(value: Any) -> list[str]:
    """Split only clear multi-concept lists; preserve legitimate long-tail phrases."""
    text = _normalize(value)
    if not text:
        return []
    # Commas and separators commonly mean a generated list.  Plain ``and``
    # does not: it can be essential grammar in a comparison such as "manual
    # and burr coffee grinders".
    pieces = [piece.strip() for piece in re.split(r"\s*(?:[,;|/])\s*", text) if piece.strip()]
    if len(pieces) > 1 and all(_tokens(piece) for piece in pieces):
        return pieces
    words = _tokens(text)
    raw_word_count = len(re.findall(r"[a-z0-9]+(?:'[a-z0-9]+)?", text))
    hits = sum(1 for token in words if token in _ABSTRACT_CONCEPTS)
    if " and " in text and hits >= 2:
        abstract_pieces = [piece.strip() for piece in re.split(r"\s+and\s+", text) if piece.strip()]
        if len(abstract_pieces) > 1 and all(any(token in _ABSTRACT_CONCEPTS for token in _tokens(piece)) for piece in abstract_pieces):
            return abstract_pieces
    phrases = [phrase for phrase in _PHRASE_CONCEPTS if phrase in text]
    if raw_word_count >= 4 and hits + len(phrases) >= 3 and not text.startswith(("how to", "ways to", "signs of", "coping with", "why ")):
        found: list[str] = []
        remaining = text
        for phrase in _PHRASE_CONCEPTS:
            if phrase in remaining:
                found.append(phrase)
                remaining = remaining.replace(phrase, " ")
        found.extend(token for token in _tokens(remaining) if token in _ABSTRACT_CONCEPTS)
        return list(dict.fromkeys(found)) or [text]
    return [text]


def _classify(text: str, hint: str, content_terms: set[str], visual_terms: set[str]) -> tuple[str, str | None]:
    if not _tokens(text) or _is_generic(text):
        return "generic", "generic"
    if _malformed(text):
        return "malformed", "malformed"
    words = text.split()
    # A named entity never starts with a bare verb. "make chettinad chicken"
    # is a capitalised run lifted out of a competitor title
    # ("How To Make Chettinad Chicken Biryani"), not an entity.
    if hint == "entity" and words and words[0] in _ENTITY_VERB_STARTS:
        return "malformed", "malformed_entity"
    if _repeats_a_word(text):
        return "malformed", "repeated_word"
    if _noisy(text):
        return "irrelevant", "noisy_competitor_phrase"
    if _ungrounded_number(text, content_terms):
        return "irrelevant", "number_not_in_source"
    if _creator_instruction_leak(text):
        return "irrelevant", "creator_instruction_leakage"
    if _fragmented(text):
        return "malformed", "fragmented_phrase"
    if hint == "search_intent" and _tokens(text) and _tokens(text)[0] in {"discover", "explore", "find", "watch", "lovers"}:
        return "malformed", "non_search_instruction"
    if _visual_score(text, visual_terms) > _content_score(text, content_terms):
        return "contextual", None
    return {"core_topic": "core_topic", "secondary_topic": "secondary_topic", "search_intent": "search_intent", "long_tail": "long_tail", "opportunity": "long_tail", "entity": "entity", "audience": "audience"}.get(hint, "secondary_topic"), None


def _reject_reason(entry: dict[str, Any], title: str, quote: str, content_terms: set[str]) -> str | None:
    text = str(entry.get("keyword") or "")
    classification = str(entry.get("classification") or "generic")
    if classification in {"generic", "malformed", "irrelevant"} or _is_generic(text) or _malformed(text) or _noisy(text):
        return classification
    words = _tokens(text)
    if quote and _normalize(text) in {"heart and soul"}:
        return "ambiguous_quote_fragment"
    if quote and re.match(r"^(?:why|how) am i\b", _normalize(text)) and not re.search(r"\b(?:i|i'm|i am)\b", quote, re.IGNORECASE):
        return "unsupported_perspective_shift"
    if words and words[0] in {"discover", "embracing", "finding", "explore", "watch"} and words[0] not in content_terms:
        return "unsupported_action_framing"
    if classification == "contextual" and (
        int(entry.get("source_support_score") or 0) < 70
        or int(entry.get("research_evidence_score") or 0) < 8
    ):
        return "visual_only"
    if classification != "contextual" and not _semantic_support(text, content_terms):
        return "irrelevant"
    evidence = int(entry.get("research_evidence_score") or 0)
    # Search evidence can validate a source-grounded concept, but it cannot
    # turn a chopped portion of the on-screen quote into a useful tag.  Exact
    # quote fragments are both weak search language and a common source of
    # malformed endings such as "some people only value when".
    focused_query_phrase = bool(
        "research_query" in (entry.get("sources") or [])
        and int(entry.get("evidence_count") or 0) >= 1
        and 1 < len(words) <= 4
    )
    grounded_paraphrase = bool(entry.get("semantic_evidence")
        and 1 < len(words) <= 4 and _normalize(text) not in _normalize(quote))
    # "painful love" reuses two quote words but is not a chopped span of the
    # quote, and viewers really search it; only contiguous fragments are copies.
    # Raw words: "betrayal quotes" is two typed words even though "quotes" is
    # a stopword for relevance scoring.
    searched_recombination = bool(entry.get("demand_validated")
        and 1 < len(_normalize(text).split()) <= 4 and _normalize(text) not in _normalize(quote))
    # "new year quotes" names the theme of "I'm not scared of the new year";
    # it shares the quote's words without copying a run of it.
    named_theme = "quote_theme" in (entry.get("sources") or []) and _normalize(text) not in _normalize(quote)
    if _quote_like(text, quote) and not (focused_query_phrase or grounded_paraphrase or searched_recombination
                                         or named_theme):
        return "quote_copy"
    independently_supported = classification in {"core_topic", "secondary_topic", "search_intent", "long_tail"} and int(entry.get("content_relevance_score") or 0) >= 28
    if _title_copy(text, title) and evidence < 12 and not independently_supported:
        return "title_copy"
    return None


def _diverse(items: list[dict[str, Any]], *, limit: int) -> list[dict[str, Any]]:
    selected: list[dict[str, Any]] = []
    families: set[str] = set()
    for item in items:
        family = _family(item["keyword"])
        overlap = max((_similar(item["keyword"], chosen["keyword"]) for chosen in selected), default=0.0)
        if overlap >= 0.45 or family in families:
            continue
        chosen = dict(item)
        chosen["diversity_score"] = round(max(0.0, 100.0 - overlap * 100.0), 1)
        selected.append(chosen)
        families.add(family)
        if len(selected) >= limit:
            break
    return selected


# YouTube's own limits for the tag field (developers.google.com/youtube/v3/docs/videos,
# snippet.tags[]): 500 characters in all, where each separator between tags
# counts one and a tag containing a space counts two more (it is stored
# quoted); a tag of one character, a tag over 100 and a repeated tag are
# dropped without an error.
YOUTUBE_TAG_FIELD_LIMIT = 500
YOUTUBE_TAG_MIN_CHARS = 2
YOUTUBE_TAG_MAX_CHARS = 100
# The tool stays this far under the limit: nothing is gained by filling it.
_TAG_CHARACTER_BUDGET = 450


def youtube_tag_length(tags: Iterable[Any]) -> int:
    """The length of a tag list as YouTube counts it against its 500-character limit.

    Every character of every tag, one for each separator between two tags,
    and two more for each tag that contains a space. "new york subway, yt,
    shorts" is 15 + 2 + 1 + 2 + 1 + 6 = 27.
    """

    if tags is None or isinstance(tags, (str, bytes)):
        tags = [tags] if isinstance(tags, str) else []
    # YouTube trims a tag; an empty entry or one that is not text is not a tag.
    values = [text for text in (normalize_unicode(tag) for tag in tags if isinstance(tag, str)) if text]
    return sum(len(text) + (2 if " " in text else 0) for text in values) + max(0, len(values) - 1)


def tag_field_report(tags: Iterable[Any]) -> dict[str, Any]:
    """The tag field's length for the gate and the page: YouTube's count, its limit, and the tool's margin."""

    length = youtube_tag_length(tags)
    return {
        "youtube_length": length, "youtube_limit": YOUTUBE_TAG_FIELD_LIMIT, "budget": _TAG_CHARACTER_BUDGET,
        "within_limit": length <= YOUTUBE_TAG_FIELD_LIMIT,
    }


def _tag_field_length(tags: Iterable[str]) -> int:
    return youtube_tag_length(tags)


def _tag_modifiers(keyword: str, subjects: set[str] | None) -> list[str]:
    """Words that narrow a search without naming the subject ("price", "india").

    Format and intent words ("tutorial", "review", "beginners") are how people
    search a subject at all, so they are not counted.
    """

    if not subjects:
        return []
    return [
        token for token in dict.fromkeys(_tokens(keyword))
        if token not in _GENERIC_SUBJECT_WORDS
        and token not in _FUNCTION_WORDS
        and not _mentions_subject(token, subjects)
    ]


# A Short's subject tags, before the creator's yt and shorts tags. Five slots
# left live quote Shorts with one to five tags ("quiet resilience, yt, shorts")
# even when more real searches existed; the 450-character budget still
# applies. Each tag must still pass every check: the slots are never padded.
SHORT_SUBJECT_TAG_LIMIT = 10
# An unconfirmed phrase this weak ("understanding stuckness", 58) fills a
# Short's slot only while it has fewer than three subject tags; the same
# line refinement drops a weak tag at (quality_refinement._WEAK_TAG_SCORE).
_SHORT_WEAK_TAG_SCORE = 60
_SHORT_SPARSE_TAG_COUNT = 3
# Past five subject tags a Short takes only a phrase viewers are seen typing
# or a strong one: five strong tags beat the same five padded with "wrong
# person" (68) and "quiet comfort" (72).
_SHORT_CORE_TAG_COUNT = 5
_SHORT_STRONG_TAG_SCORE = 85


def _diverse_tag_selection(
    items: list[dict[str, Any]], *, limit: int, subjects: set[str] | None = None,
    primary_codes: set[str] | None = None, unsearched: set[str] | None = None, short: bool = False,
    reserved: Iterable[str] = (),
) -> list[dict[str, Any]]:
    """Select diverse subject tags while allowing at most one visual-context tag.

    ``reserved``: tags added after this selection (a Short's fixed yt and
    shorts), counted in the character budget so the finished field fits.

    Variants of the main keyword that real viewers type ("cold brew coffee",
    "cold brew coffee recipe", "how to make cold brew coffee at home") are
    different searches, not duplicates. Demand-validated variants may share a
    topic family; unvalidated near-duplicates are still pruned.

    ``short``: a Short's tag score is reported, not targeted (see
    quality_refinement.target_fields), so a grounded tag is not refused for
    lowering a 90-point average. A weak unconfirmed phrase only fills a
    sparse list, and past five tags only real searches and strong phrases
    are added.
    """

    selected: list[dict[str, Any]] = []
    family_counts: dict[str, int] = {}
    modifier_counts: dict[str, int] = {}
    other_model_count = 0
    visual_count = 0
    # When real searches are available, they fill the tag field first and
    # unvalidated phrases only top it up. Script wording such as "just
    # starting out" or "keep your knees safe" is grounded, but nobody searches it.
    validated_available = sum(
        1 for item in items if item.get("demand_validated") and item.get("classification") != "contextual"
    )
    demand_rich = validated_available >= 3
    unvalidated_cap = 4 if demand_rich else limit
    unvalidated_count = 0
    # A Short's weak unconfirmed phrase fills a slot only when the pool has
    # too few others to fill three; the pool is not in score order here.
    def short_weak(item: dict[str, Any]) -> bool:
        # The theme the quote names ("december quotes") is its own words as
        # viewers search them, never a weak reading.
        return (not item.get("demand_validated") and "quote_theme" not in (item.get("sources") or [])
                and int(item.get("keyword_relevance_score") or 0) < _SHORT_WEAK_TAG_SCORE)

    short_sparse = short and sum(1 for item in items if not short_weak(item)) < _SHORT_SPARSE_TAG_COUNT
    reserved_tags = list(reserved)
    for item in items:
        contextual = item.get("classification") == "contextual"
        if contextual and visual_count >= 1:
            continue
        if youtube_tag_length([*(chosen["keyword"] for chosen in selected), item["keyword"], *reserved_tags]) > _TAG_CHARACTER_BUDGET:
            continue
        # A review that asks "worth upgrading from the S24 Ultra?" once earned
        # four S24 tags; one comparison tag helps, more dilute the S25 targeting.
        keyword_tokens = set(_tokens(item["keyword"]))
        other_model = bool(primary_codes) and not (keyword_tokens & primary_codes) and any(
            _MODEL_CODE_RE.fullmatch(token) for token in keyword_tokens
        )
        if other_model and other_model_count >= 1:
            continue
        # Only prune once enough real searches exist to fill the space, and
        # never prune a semantically validated interpretation ("new
        # beginnings" for "doors closing are protection").
        if demand_rich and not contextual and not item.get("demand_validated"):
            if subjects and not item.get("semantic_evidence") and not _mentions_subject(item["keyword"], subjects):
                continue  # names nothing this video is about
            if unvalidated_count >= unvalidated_cap:
                continue
            if _normalize(item["keyword"]) in (unsearched or set()):
                continue  # YouTube was asked and has nothing close to it
        if item.get("demand_validated") and not contextual:
            # Five "... price in india" variants crowd a review's tag field
            # with one sub-intent; a non-subject modifier may recur only twice.
            modifiers = _tag_modifiers(item["keyword"], subjects)
            if any(modifier_counts.get(modifier, 0) >= 2 for modifier in modifiers):
                continue
            family = _family(item["keyword"])
            # Compare the words viewers type: relevance tokens drop "sad" and
            # "quotes", which made "sad betrayal quotes" a copy of "betrayal quotes".
            exact_overlap = max((_typed_similarity(item["keyword"], chosen["keyword"]) for chosen in selected), default=0.0)
            if family_counts.get(family, 0) < 4 and exact_overlap < 0.9:
                chosen = dict(item)
                chosen["diversity_score"] = round(max(0.0, 100.0 - exact_overlap * 100.0), 1)
                selected.append(chosen)
                family_counts[family] = family_counts.get(family, 0) + 1
                other_model_count += int(other_model)
                for modifier in modifiers:
                    modifier_counts[modifier] = modifier_counts.get(modifier, 0) + 1
                if len(selected) >= limit:
                    break
                continue
        backed_count = sum(
            1 for chosen in selected
            if chosen.get("classification") != "contextual" and int(chosen.get("evidence_count") or 0) > 0
        )
        # Once two subject phrases have genuine matching-result support, do
        # not lower the whole package by padding it with a sub-threshold,
        # source-only phrase. Fewer strong tags are preferable to more weak
        # ones, while source-only fallback remains available when research is
        # sparse for a niche script.
        if (
            not contextual
            and backed_count >= 2
            and int(item.get("evidence_count") or 0) == 0
            and int(item.get("keyword_relevance_score") or 0) < 72
        ):
            continue
        family = _family(item["keyword"])
        overlap = max((_evidence_similarity(item["keyword"], chosen["keyword"]) for chosen in selected), default=0.0)
        family_count = family_counts.get(family, 0)
        subject_scores = [
            int(chosen.get("keyword_relevance_score") or 0) for chosen in selected
            if chosen.get("classification") != "contextual"
        ]
        item_score = int(item.get("keyword_relevance_score") or 0)
        projected_average = (sum(subject_scores) + item_score) / max(len(subject_scores) + 1, 1)
        evidence_backed_extension = bool(
            int(item.get("evidence_count") or 0) > 0 and projected_average >= 72
        )
        if short:
            unconfirmed = not contextual and not item.get("demand_validated")
            lowers_average = unconfirmed and (
                (short_weak(item) and (not short_sparse or len(subject_scores) >= _SHORT_SPARSE_TAG_COUNT))
                or (item_score < _SHORT_STRONG_TAG_SCORE and len(subject_scores) >= _SHORT_CORE_TAG_COUNT)
            )
        else:
            lowers_average = (len(subject_scores) >= 3 and (sum(subject_scores) / len(subject_scores)) >= 90.0
                              and projected_average < 90.0)
        if (
            overlap >= 0.67
            or family_count >= 2
            or (family_count == 1 and item_score < 72 and not evidence_backed_extension)
            or lowers_average
        ):
            continue
        chosen = dict(item)
        chosen["diversity_score"] = round(max(0.0, 100.0 - overlap * 100.0), 1)
        selected.append(chosen)
        family_counts[family] = family_counts.get(family, 0) + 1
        other_model_count += int(other_model)
        visual_count += int(contextual)
        unvalidated_count += int(not contextual and not item.get("demand_validated"))
        if len(selected) >= limit:
            break
    return selected


def _is_broad_emotional(text: str) -> bool:
    words = set(_tokens(text))
    return bool(words & _BROAD_EMOTIONAL_TERMS) and len(words) <= 3


def _content_terms(semantic: dict[str, Any], script: str, brief: dict[str, Any]) -> set[str]:
    # Only creator source and the semantic core establish relevance. Search
    # intents and cluster candidates are proposals to validate, never proof of
    # themselves.
    values: list[Any] = [semantic.get("primary_topic"), *(semantic.get("secondary_topics") or [])]
    if _brief_field_is_creator_supplied(brief, "creator_intent"):
        values.append(brief.get("creator_intent"))
    if _brief_field_is_creator_supplied(brief, "viewer_promise"):
        values.append(brief.get("viewer_promise"))
    values.append(script)
    # Only the creator's own visual notes are set aside. A visual requirement
    # the brief read out of the script ("Visual Studio Code tutorial", "this
    # video is about budgeting") took the subject's words out of the content.
    supplied_visual = brief.get("visual_requirements") if _brief_field_is_creator_supplied(brief, "visual_requirements") else ""
    visual_context = set(_tokens(supplied_visual or "")) | _VISUAL_TERMS
    quote = str(brief.get("exact_quote") or brief.get("on_screen_text") or "")
    if quote and supplied_visual:
        # A word the quote or its narration says is the subject even when the
        # visual notes show it too: "December doesn't ask what you achieved"
        # lost "december" to "a goals list in December" and so had no tag.
        # The footage the creator described stays out (narration_text).
        visual_context -= set(_tokens(f"{quote} {narration_text(script, brief)}")) - _VISUAL_TERMS
    # Declared language/format terms are deliberately NOT content terms: they
    # may complete a phrase ("... in tamil") but must never make a tag relevant
    # on their own ("tamil songs" on a biryani video).
    return {token for value in values for token in _tokens(value) if token not in visual_context}


_LANGUAGE_SEARCH_WORDS = {
    "tamil": {"tamil", "tamizh", "thamizh"},
    "tanglish": {"tamil", "tamizh", "thamizh"},
    "hindi": {"hindi"},
    "hinglish": {"hindi"},
}
_FORMAT_SEARCH_WORDS = {
    "tutorial": {"tutorial"}, "review": {"review"}, "unboxing": {"unboxing"},
    "vlog": {"vlog"}, "comparison": {"comparison", "vs"}, "educational": {"explained"},
}


def _declared_context_terms(script: str, brief: dict[str, Any]) -> set[str]:
    """Facts the creator declared about the video rather than said in it.

    "chicken biryani recipe in tamil" is how Tamil viewers search, and "tamil"
    is true of a video the creator marked as Tamil even though the script
    never says the word. The same holds for the declared format.
    """

    terms: set[str] = set()
    language = str(brief.get("language") or brief.get("video_language") or "").casefold()
    terms |= _LANGUAGE_SEARCH_WORDS.get(language, set())
    if has_tamil(script) or has_tamil(brief.get("content")):
        terms |= _LANGUAGE_SEARCH_WORDS["tamil"]
    video_format = str(brief.get("video_format") or "").casefold().strip()
    terms |= _FORMAT_SEARCH_WORDS.get(video_format, set())
    return terms


# Said of a writer's tag whose words are the creator's own, from the brief.
_WRITER_BRIEF_GROUNDED_REASON = (
    "Proposed by the writer. Every word of it is in your script or in what you told the tool about the video "
    "(its angle, its promise, who it is for). It has no independent YouTube evidence."
)


def _creator_stated_terms(brief: dict[str, Any]) -> set[str]:
    """Words of what the creator told the tool the video says: its angle, its quote and its on-screen text.

    Not the audience line or the viewer promise: those are marketing
    sentences, not what the video is about. "For anyone who wants to cure
    diabetes naturally" grounded the tag "cure diabetes naturally" on a
    script about a walk after dinner whose restrictions forbid that claim.

    Only fields the creator filled in themselves; the app's own inferred
    wording never grounds a tag (see _APP_FILLED_FIELDS).
    """

    return {
        token for field in ("unique_angle", "exact_quote", "on_screen_text")
        if _brief_field_is_creator_supplied(brief, field) for token in _tokens(brief.get(field))
    }


_AUDIENCE_GROUNDED = "creator_audience"
# A writer tag with words the creator never wrote, or naming what the source negates.
_PARTLY_GROUNDED = "partly_in_source"
_NEGATION_RE = re.compile(
    r"(?:\b(?:not|never|no|without|nobody|nothing)\b|n['’]t\b)((?:\s+[\w'’-]+){1,4})", re.IGNORECASE)
_NEGATION_FILLER = frozenset({
    "about", "just", "really", "even", "that", "this", "the", "any", "some", "more", "have", "been", "being",
    "going", "with", "from", "your", "their", "there", "here", "what", "when", "because", "only", "ever", "them",
})


# "Hackers are a myth", "the ten percent claim is false": the subject is denied without a "not".
_DENIAL_RE = re.compile(
    r"((?:[\w'’-]+\s+){1,3})(?:is|are|was|were)\s+(?:(?:a|an|just|only|simply)\s+)*"
    r"(?:myths?|lies?|hoax|false|fake|untrue|rumou?rs?|nonsense)\b", re.IGNORECASE)


def _negated_roots(*sources: Any) -> set[str]:
    """Words the source says it is NOT about: "terrorism" in "This is not about terrorism", "hackers" in "hackers are a myth"."""

    roots: set[str] = set()
    for source in sources:
        text = str(source or "")
        for match in _NEGATION_RE.finditer(text):
            for word in _tokens(match.group(1)):
                if len(word) > 3 and word not in _NEGATION_FILLER:
                    roots.add(word)
                    break
        for match in _DENIAL_RE.finditer(text):
            named = [word for word in _tokens(match.group(1)) if len(word) > 3 and word not in _NEGATION_FILLER]
            roots.update(named[-1:])
    return roots


def _names_negated(text: Any, negated: set[str]) -> bool:
    """Whether a tag names something the source negates ("subway terror attack" for "not about terrorism")."""

    if not negated:
        return False
    return any(
        word == other or _same_long_stem(word, other) or _term_root(word) == _term_root(other)
        for word in _tokens(text) if len(word) > 3 for other in negated
    )
_WRITER_AUDIENCE_GROUNDED_REASON = (
    "Writer suggestion whose words are the creator's audience line or viewer promise, not the script's; it has no "
    "independent YouTube evidence and ships only if the model review finds it fits the video."
)


def _creator_audience_terms(brief: dict[str, Any]) -> set[str]:
    """Words of who the creator says the video is for and what it promises them. They ground no tag by themselves."""

    return {
        token for field in ("target_audience", "viewer_promise")
        if _brief_field_is_creator_supplied(brief, field) for token in _tokens(brief.get(field))
    }


def _source_terms(script: str, brief: dict[str, Any]) -> set[str]:
    """Use only creator supplied material to prove a research-derived tag."""
    return {token for value in _creator_texts(script, brief) for token in _tokens(value)} | _declared_context_terms(script, brief)


def _creator_texts(script: str, brief: dict[str, Any]) -> list[Any]:
    values = [script]
    values.extend(brief.get(field) for field in (
        "content", "exact_quote", "on_screen_text", "topic", "factual_claims", "visual_requirements",
    ))
    # The app fills these when the creator leaves them empty ("Preserve and package
    # the exact emotional idea..."); that text gave "loved preserve" full support.
    values.extend(brief.get(field) for field in _APP_FILLED_FIELDS if _brief_field_is_creator_supplied(brief, field))
    return values


_APP_FILLED_FIELDS = ("viewer_promise", "unique_angle", "creator_intent", "content_constraints")
# Words of the app's inferred intents ("Preserve and package the exact emotional
# idea without inventing events.", "Explain the described process truthfully and
# clearly.") that no tag needs. Their common words ("process", "idea") are not refused.
_APP_BRIEF_WORDS = {"preserve", "package", "invent", "truthfully", "describe"}


def _app_brief_roots(script: str, brief: dict[str, Any]) -> set[Any]:
    """The app's own brief wording the creator never used: its distinctive roots and its word pairs ("emotional idea")."""

    written = " ".join(
        str(brief.get(field) or "") for field in _APP_FILLED_FIELDS if not _brief_field_is_creator_supplied(brief, field)
    )
    if not written.strip():
        return set()
    words = {_term_root(token) for token in _tokens(written)} & _APP_BRIEF_WORDS
    creator_pairs = {pair for value in _creator_texts(script, brief) for pair in _word_pairs(value)}
    return (words - {_term_root(token) for token in _source_terms(script, brief)}) | (_word_pairs(written) - creator_pairs)


def _word_pairs(value: Any) -> set[tuple[str, str]]:
    roots = [_term_root(word) for word in _normalize(value).split() if word not in _TYPED_FILLER]
    return set(zip(roots, roots[1:]))


def _uses_app_brief_text(text: Any, app_roots: set[Any]) -> bool:
    return bool(app_roots) and (
        any(_term_root(token) in app_roots for token in _tokens(text)) or bool(_word_pairs(text) & app_roots)
    )


# A quote Short's footage ("the video is of road, recorded from the car front
# window") is presentation; it shipped as the tag "car front window". It is read
# sentence by sentence, without the whole-line scan that took minutes on 12,000
# unpunctuated characters.
_SENTENCE_RE = re.compile(r"[^.?!;\n।॥]+")
_FOOTAGE_CUE_RE = re.compile(
    r"\b(?:(?P<intro>the\s+video\s+is|video\s+is\s+of|background\s+is|recorded\s+from|footage)|in\s+(?:the\s+)?background)\b",
    re.IGNORECASE,
)
# "missing my father with rain in the background" is footage of rain.
_FOOTAGE_JOIN_RE = re.compile(r",|\b(?:with|and|while|but|about|as|of|over)\b", re.IGNORECASE)
# Keywords pasted after the footage (", self worth quotes, shorts, yt") are not footage.
_PASTED_KEYWORD_RE = re.compile(r"#|\b(?:quotes?|shorts?|yt|youtube|viral|trending|fyp|reels?)\b", re.IGNORECASE)


def _footage_spans(text: str) -> list[tuple[int, int]]:
    """Where the text describes footage: after "the video is", or just before "in the background"."""

    spans: list[tuple[int, int]] = []
    for sentence in _SENTENCE_RE.finditer(text):
        pos, end = sentence.span()
        while cue := _FOOTAGE_CUE_RE.search(text, pos, end):
            if not cue.group("intro"):
                joins = [join.end() for join in _FOOTAGE_JOIN_RE.finditer(text, pos, cue.start())]
                lead = joins[-1] if joins else pos
                if text[lead:cue.start()].strip():
                    spans.append((lead, cue.end()))
                    pos = cue.end()
                    continue
            pos = _footage_end(text, cue.end(), end)
            spans.append((cue.start(), pos))
    return spans


def _footage_end(text: str, start: int, end: int) -> int:
    # A description runs on past commas ("rain weather ,someone taking cup of tea").
    comma = text.find(",", start, end)
    while comma >= 0:
        following = text.find(",", comma + 1, end)
        if _PASTED_KEYWORD_RE.search(text, comma + 1, following if following >= 0 else end):
            return comma
        comma = following
    return end


def _footage_text(script: str, brief: dict[str, Any]) -> tuple[list[str], str]:
    """The footage a quote Short's creator described, and the rest of their text."""

    visual = str(brief.get("visual_requirements") or "")
    words = _normalize(visual).split()
    # A visual note read out of the script ("Background: rainy road") is footage there too.
    note = re.compile(r"\W+".join(map(re.escape, words)), re.IGNORECASE) if words else None
    footage, rest = [visual], []
    for text in dict.fromkeys(str(value or "") for value in (script, brief.get("content"))):
        spans = [*_footage_spans(text), *(match.span() for match in (note.finditer(text) if note else ()))]
        chars = list(text)
        for start, end in spans:
            footage.append(text[start:end])
            chars[start:end] = " " * (end - start)
        rest.append("".join(chars))
    return footage, "\n".join(rest)


def narration_text(script: str, brief: dict[str, Any] | None) -> str:
    """The creator's script and content without the footage they described ("the video is of road ...")."""

    return _footage_text(script, brief or {})[1]


def hashtag_source_tags(tags: Iterable[Any], evidence: dict[str, Any] | None) -> list[str]:
    """The tags a hashtag may be built from: every tag except a misspelling kept for search.

    A row with ``spelling_variant_of`` is another spelling viewers type
    ("subwey"); it belongs in the hidden tag field and never by the title.
    """

    variants = {
        _normalize(item.get("keyword"))
        for item in [*((evidence or {}).get("selected_keywords") or []), *((evidence or {}).get("candidates") or [])]
        if isinstance(item, dict) and item.get("spelling_variant_of")
    }
    return [str(tag) for tag in tags if _normalize(tag) not in variants]


def observed_suggestions(evidence: dict[str, Any] | None) -> list[str]:
    """Every search suggestion research observed, for checking that viewers type a phrase."""

    demand = (evidence or {}).get("search_demand") or {}
    return [str(phrase) for rows in (demand.get("suggestions") or {}).values() for phrase in rows or []]


def _footage_roots(script: str, brief: dict[str, Any]) -> set[str]:
    """Roots of words only a quote Short's footage description uses, never its quote, topic or other lines."""

    quote = str(brief.get("exact_quote") or brief.get("on_screen_text") or "")
    if not quote or not is_short_content(script, brief):
        return set()
    footage, rest = _footage_text(script, brief)
    kept = {_term_root(token) for token in [*_tokens(f"{quote} {brief.get('topic') or ''} {rest}"), *_FUNCTION_WORDS]}
    return {_term_root(token) for text in footage for token in _tokens(text)} - kept


def _creator_visual_concepts(value: Any) -> list[str]:
    """Extract only explicit, searchable visual actions/settings from creator notes."""

    text = _normalize(value)
    concepts: list[str] = []
    if re.search(r"\b(?:person|man|woman|boy|girl)\s+(?:is\s+)?walking\s+alone\b", text):
        concepts.append("walking alone")
    if re.search(r"\bquiet\s+streets?\b", text):
        concepts.append("quiet streets")
    if "rain" in _tokens(text) or "rainy" in _tokens(text):
        concepts.append("walking in rain" if "walking" in _tokens(text) else "rainy scene")
    return concepts


def _source_support(text: str, source_terms: set[str]) -> tuple[int, str]:
    words = set(_grounding_words(text))
    if not words:
        return 0, "no source concept"
    source_roots = {_term_root(word) for word in source_terms}
    cross_script = _cross_script_keys(source_terms)
    matched = {
        word for word in words
        if word in source_terms or _term_root(word) in source_roots or _sounds_grounded(word, cross_script)
        or (len(word) >= 7 and any(_same_long_stem(word, source) for source in source_terms if len(source) >= 7))
    }
    # A related search result cannot add an unrelated domain, use case, or
    # decision frame merely because it is popular in YouTube search.
    if any(word in UNSUPPORTED_ADJACENT_CONTEXT and word not in source_terms for word in words):
        return 0, "unsupported adjacent context"
    ratio = len(matched) / len(words)
    if ratio >= 1.0:
        return 100, "direct creator-source support"
    # A product phrase names one variant. "samsung galaxy s24 ultra" shared
    # three words with a Galaxy S24 source and passed; the qualifier the
    # source never mentions makes it a different product, so a phrase with a
    # model token gets no partial credit.
    if any(_model_token(word, matched - {word}) for word in words):
        return min(int(round(ratio * 100)), 40), "unsupported product qualifier"
    # Support is the share of the phrase the creator's source contains. Word
    # lists written for particular test scripts ("feeling forgotten" for
    # "erased", "know your worth", tcp/udp, keyboards) granted support to any
    # source that shared one word with them.
    return int(round(ratio * 100)), "partial creator-source overlap"


def _model_token(word: str, other_matched: set[str]) -> bool:
    """A model-number token: "s24", "rtx4070", or a multi-digit number beside a supported word ("iphone 15").

    A one-digit count ("5 habits") is a list, not a product.
    """

    if not any(char.isdigit() for char in word):
        return False
    if any(char.isalpha() for char in word):
        return True
    return len(word) >= 2 and bool(other_matched)


def _shares_source_root(text: str, source_terms: set[str]) -> bool:
    """Whether any meaningful word of the phrase, or an inflection of one, is a creator word.

    "changing" (chang) meets "change"; "investing" meets nothing in a quote
    about small steps, however well its citation reads.
    """

    words = _tokens(text)
    if not words or not source_terms:
        return False
    source_roots = {_term_root(term) for term in source_terms}
    for word in words:
        root = _term_root(word)
        if word in source_terms or root in source_roots:
            return True
        if len(root) >= 5 and any(
            len(source) >= 5 and (source.startswith(root) or root.startswith(source)) for source in source_roots
        ):
            return True
        if len(word) >= 7 and any(_same_long_stem(word, source) for source in source_terms if len(source) >= 7):
            return True
    keys = _cross_script_keys(source_terms)
    return bool(keys) and any(_sounds_grounded(word, keys) for word in words)


def _result_relevant(row: dict[str, Any], content_terms: set[str]) -> bool:
    terms = set(_tokens(f"{row.get('title') or ''} {row.get('description') or ''}"))
    return len(terms & content_terms) >= 2


def _content_score(text: str, content_terms: set[str]) -> int:
    tokens = set(_tokens(text))
    matched = tokens & content_terms
    matched |= {
        token for token in tokens if len(token) >= 7
        and any(_same_long_stem(token, term) for term in content_terms if len(term) >= 7)
    }
    keys = _cross_script_keys(content_terms)
    if keys:
        matched |= {token for token in tokens if _sounds_grounded(token, keys)}
    return min(42, len(matched) * 14)


def _visual_score(text: str, visual_terms: set[str]) -> int:
    return min(24, len(set(_tokens(text)) & (visual_terms | _VISUAL_TERMS)) * 12)


def _evidence_count(text: str, results: list[dict[str, Any]]) -> int:
    """Count strict public-result matches without pretending they are search volume.

    Two-word phrases require both meaningful words. Longer phrases require at
    least 75% of their meaningful words (and never fewer than two). This stops
    a broad anchor such as ``grief`` from validating ``absence in grief`` by
    itself.
    """

    words = set(_evidence_tokens(text))
    if not words:
        return 0
    required = 1 if len(words) == 1 else max(2, (len(words) * 3 + 3) // 4)
    return sum(
        1
        for row in results
        if len(words & set(_evidence_tokens(f"{row.get('title') or ''} {row.get('description') or ''}"))) >= required
    )


def _query_support(text: str, queries: list[dict[str, Any]]) -> int:
    words = set(_evidence_tokens(text))
    if not words:
        return 0
    return sum(
        1 for item in queries
        if words <= set(_evidence_tokens(item.get("query") or ""))
    )


def _intent_score(classification: str) -> int:
    return {"core_topic": 16, "secondary_topic": 15, "search_intent": 20, "long_tail": 18, "entity": 12, "audience": 8, "contextual": 3}.get(classification, 0)


def _specificity_score(text: str) -> int:
    count = len(_tokens(text))
    return 12 if 2 <= count <= 5 else (7 if count == 1 else 0)


# Generic like "motivation", but kept out of _STOP: there grounding would stop
# seeing them and "motivational love quotes" would pass on a heartbreak quote.
_GENERIC_MOODS = {"motivational", "inspirational"}


def _is_generic(text: str) -> bool:
    words = _tokens(text)
    return not words or all(word in _TOPIC_GENERIC | _FORMAT_GENERIC | _GENERIC_MOODS for word in words)


def _malformed(text: str) -> bool:
    words = _tokens(text)
    return len(text) > _MAX_TAG_CHARS or len(words) > _MAX_TAG_WORDS or any(len(word) > _MAX_TOKEN_CHARS for word in words)


def _noisy(text: str) -> bool:
    return any(token in _NOISY_TERMS for token in _tokens(text))


def _ungrounded_number(text: str, grounded_terms: set[str]) -> bool:
    """A number the creator never wrote, such as a stale year from a competitor title.

    Any token containing a digit used to be rejected outright, which removed
    the terms tech and gaming viewers actually search: "galaxy s25 ultra",
    "iphone 16", "windows 11", "ps5". Model numbers and figures that appear in
    the creator's own source are grounded and kept.
    """

    return any(
        any(char.isdigit() for char in token) and token not in grounded_terms
        for token in _tokens(text)
    )


def _creator_instruction_leak(text: str) -> bool:
    folded = _normalize(text)
    if any(phrase in folded for phrase in _CREATOR_META_PHRASES):
        return True
    words = set(_tokens(folded))
    return bool(words & _CREATOR_META_TERMS) and bool(words & {"without", "no", "not", "must", "should"})


def _fragmented(text: str) -> bool:
    folded = _normalize(text)
    words = _tokens(folded)
    if not words:
        return False
    # The words as typed, grammar words included: "is- older get more realise
    # how rare have" and "screen why" were lifted from a creator's notes.
    typed = folded.split()
    if typed[-1] in {"this", "that", "it", "them"} and re.match(r"^(?:going to|remember(?:ing)?|you|i|we)\b", folded):
        return True
    if any(word.startswith("-") or word.endswith("-") for word in typed):
        return True
    if typed[0] in _FRAGMENT_STARTS or typed[-1] in _FRAGMENT_ENDINGS:
        return True
    if typed[-1] in _CLAUSE_VERB_ENDINGS and (len(typed) < 2 or typed[-2] not in _CLAUSE_VERB_LEADS):
        return True
    if typed[-1] in _WH_ENDINGS and len(typed) <= 2:
        return True
    # A phrase cannot end on a connective ("fast near"). A list of fragments
    # from particular test scripts ("between tcp", "udp user") caught nothing else.
    if words[-1] in _FRAGMENT_ENDINGS and len(words) <= 6:
        return True
    temporal_word_soup = {"used", "talk", "every", "then", "neither", "same", "kept", "checking"}
    return len(words) <= 7 and len(set(words) & temporal_word_soup) >= 4


def natural_tag_phrase(text: Any) -> bool:
    """Whether a tag reads as a phrase someone might type: no label fragments, no cut-off grammar."""

    value = _normalize(text)
    return bool(value) and not _malformed(value) and not _fragmented(value) and not _creator_instruction_leak(value)


def _subject_text(script: str, brief: dict[str, Any]) -> str:
    """The creator's own words about what the video shows: a quote Short's quote, else its script.

    A quote Short's script is the creator's notes on how it is made ("the
    quote on the screen is ...", "typewriter reveal, no voiceover"); a
    tutorial's script names what it teaches ("add a text overlay in CapCut").
    """

    quote = str(brief.get("exact_quote") or brief.get("on_screen_text") or "")
    if quote and is_short_content(script, brief):
        return quote
    return f"{script} {brief.get('content') or ''}"


def _production_note(text: Any, subject: str) -> bool:
    """A note on how the video is made ("text overlay", "on the screen") that its subject never names."""

    spaced = " " + re.sub(r"[\s-]+", " ", _normalize(text)) + " "
    named = re.sub(r"[\s-]+", "", _normalize(subject))
    labels = [
        *(word for word in spaced.split() if word in _NOTE_LABEL_WORDS),
        *(phrase for phrase in _NOTE_LABEL_PHRASES if f" {phrase} " in spaced),
    ]
    return any(label.replace(" ", "") not in named for label in labels)


# A Short's tag is a short search phrase; tags play a minimal role there. A
# long-form tag may name a whole search ("samsung galaxy s25 ultra review").
MAX_SHORT_TAG_CHARS = 30
MAX_LONG_TAG_CHARS = 60


def tag_length(tag: Any) -> int:
    """The letters of a tag as a viewer reads them.

    Tamil and Devanagari write a vowel as a sign on its consonant: counted as
    code points, "செட்டிநாடு சிக்கன் பிரியாணி செய்முறை" has 36 characters and
    no ordinary Tamil search fitted a 30-character cap.
    """

    return sum(
        1 for char in normalize_unicode(tag)
        if not unicodedata.category(char).startswith("M") and char not in JOINERS
    )
# The brief's prose fields: what the creator told the tool, not the video's words.
_BRIEF_PROSE_FIELDS = (
    "viewer_promise", "unique_angle", "target_audience", "proof", "creator_intent", "content_constraints",
    "thumbnail_idea",
)


def _brief_fragment(text: Any, brief: dict[str, Any], script: str) -> bool:
    """A run of four or more words from the brief's prose that the script and quote never use."""

    key = _normalize(text)
    if len(key.split()) < 4:
        return False
    source = f" {_normalize(' '.join([script, str(brief.get('content') or ''), str(brief.get('exact_quote') or '')]))} "
    if f" {key} " in source:
        return False
    return any(f" {key} " in f" {_normalize(brief.get(field))} " for field in _BRIEF_PROSE_FIELDS)


def _semantic_support(text: str, content_terms: set[str]) -> bool:
    roots = {_term_root(term) for term in content_terms}
    tokens = _tokens(text)
    if set(tokens) & content_terms or any(_term_root(term) in roots for term in tokens):
        return True
    # Another form of a long source word: "misunderstood" for "misunderstand",
    # which no suffix rule joins. Both words share all but their last few letters.
    if any(_same_long_stem(term, word) for term in tokens if len(term) >= 7 for word in content_terms if len(word) >= 7):
        return True
    keys = _cross_script_keys(content_terms)
    return any(_sounds_grounded(term, keys) for term in tokens)


def _same_long_stem(left: str, right: str) -> bool:
    shared = 0
    for a, b in zip(left, right):
        if a != b:
            break
        shared += 1
    return shared >= max(6, min(len(left), len(right)) - 3)


def _term_root(value: str) -> str:
    """Small deterministic inflection bridge; this is not synonym expansion."""

    word = str(value or "").casefold()
    if word in {"rarity", "rarities"}:
        return "rare"
    # "lonely quotes" is how viewers search a quote about "loneliness" or "the
    # loneliest feeling"; no suffix rule joins the three.
    if word in {"lonely", "lonelier", "loneliest", "loneliness"}:
        return "lonely"
    if word in {"valued", "values", "valuing"}:
        return "value"
    if word in {"appreciated", "appreciates", "appreciating"}:
        return "appreciate"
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
    return word


def _brief_field_is_creator_supplied(brief: dict[str, Any], field: str) -> bool:
    row = ((brief.get("field_provenance") or {}).get(field) or {})
    return bool(brief.get(field)) and (not row or row.get("source") == "creator_supplied")


def _quote_like(text: str, quote: str) -> bool:
    normalized, normalized_quote = _normalize(text), _normalize(quote)
    # A compact state/concept such as ``being misunderstood`` is a useful
    # search phrase even when those exact two words occur in the quote.  This
    # exception is deliberately narrow; long copied clauses remain blocked.
    words = _tokens(text)
    if len(words) == 2 and words[0] in {"being", "feeling"} and words[1] in {
        "misunderstood", "genuine", "valued", "chosen",
    }:
        return False
    if len(normalized) >= 8 and normalized in normalized_quote:
        return True
    word_set, quote_words = set(words), set(_tokens(quote))
    return len(word_set) >= 2 and bool(word_set) and len(word_set & quote_words) / len(word_set) >= 0.8


def _title_copy(text: str, title: str) -> bool:
    words, title_words = set(_tokens(text)), set(_tokens(title))
    return len(words) >= 2 and bool(words) and len(words & title_words) / len(words) >= 0.8


def _family(text: str) -> str:
    words = set(_tokens(text))
    if words & {"forgotten", "unseen", "erased", "abandoned", "abandonment", "rejection", "absence", "distance", "invisible"}:
        return "emotional_absence"
    if "silence" in words:
        return "silence"
    if words & {"heartbreak", "betrayal", "grief", "loss"}:
        return "emotional_loss"
    if words & {"loneliness", "alone", "isolated"}:
        return "loneliness"
    if words & _VISUAL_TERMS:
        return "visual"
    return " ".join(sorted(words)[:2]) or "generic"


def _similar(left: str, right: str) -> float:
    a, b = set(_tokens(left)), set(_tokens(right))
    return len(a & b) / max(len(a | b), 1)


_TYPED_FILLER = {"the", "a", "an", "of", "in", "for", "to", "and", "on", "with"}


def _typed_similarity(left: str, right: str) -> float:
    a = _search_forms(re.split(r"[\s-]+", _normalize(left)), _TYPED_FILLER)
    b = _search_forms(re.split(r"[\s-]+", _normalize(right)), _TYPED_FILLER)
    if a and "".join(a) == "".join(b):
        return 1.0  # "break up quotes" / "breakup quotes"
    return _form_overlap(a, b)


def _evidence_similarity(left: str, right: str) -> float:
    """Compare final tags while retaining intent words such as quote/quotes."""

    return _form_overlap(_search_forms(_evidence_tokens(left)), _search_forms(_evidence_tokens(right)))


def _search_forms(words: Iterable[str], skip: Iterable[str] = ()) -> list[str]:
    # One form per word: "self love quote" and "self-love quotes" are one search, not two tags.
    return [_term_root(word) for word in words if word and word not in skip]


def _form_overlap(left: list[str], right: list[str]) -> float:
    a = set(left)
    # Another form of a long word ("motivation"/"motivational") is the same word.
    b = {next((word for word in a if min(len(word), len(other)) >= 7 and _same_long_stem(word, other)), other) for other in right}
    return len(a & b) / max(len(a | b), 1)


def _class_rank(value: str) -> int:
    return {"core_topic": 0, "search_intent": 1, "long_tail": 2, "secondary_topic": 3, "entity": 4, "audience": 5, "contextual": 6, "generic": 7}.get(value, 7)


def _source_classification(sources: list[str], evidence_count: int, semantic_confirmed: bool) -> str:
    if "research_discovery" in sources and not any(source in {"semantic", "semantic_cluster", "creator_brief", "entity"} for source in sources):
        return "research_discovered" if semantic_confirmed else "script_derived"
    if evidence_count or "research_discovery" in sources:
        return "combined"
    return "script_derived"


def _intent_label(classification: str) -> str:
    return {
        "search_intent": "problem_solving", "long_tail": "search_intent",
        "core_topic": "topic", "secondary_topic": "emotional_relatable",
        "entity": "entity", "audience": "audience",
    }.get(classification, "topic")


def _reason(classification: str, evidence_count: int, query_support: int, source_classification: str) -> str:
    label = classification.replace("_", " ").title()
    if source_classification == "research_discovered":
        return f"{label} was Gemini-confirmed against the creator source and supported by matching sampled YouTube result metadata; this is not search-volume evidence."
    if evidence_count:
        return f"{label} supported by semantic analysis and matching sampled YouTube result metadata; this is not search-volume evidence."
    if query_support:
        return f"{label} derived from semantic analysis and aligned with a planned query; no matching-result or search-volume claim is made."
    return f"{label} derived from semantic analysis; no search-volume claim is made."


def _normalize(value: Any) -> str:
    return _normalized_text(str(value or ""))


# Research scoring normalizes the same result titles and descriptions once per
# candidate, so both steps are memoized; without it Unicode handling made tag
# selection about ten times slower.
@lru_cache(maxsize=4096)
def _normalized_text(text: str) -> str:
    # Letters, vowel signs and digits of every script are kept. An allow-list
    # of ASCII plus the Tamil block turned "Pokémon cards" into the final tag
    # "pok mon cards" and a Hindi phrase into an empty string.
    if text.isascii():
        kept = re.sub(r"[^a-z0-9' -]", " ", text.casefold())
    else:
        # Emoji variation selectors are dropped with their emoji ("cold brew" after a coffee emoji
        # became a tag with an invisible U+FE0F); a joiner stays only inside a word.
        # A typographic apostrophe is the same letter: "valentine’s day" was
        # the tag "valentine s day", a phrase nobody types.
        kept = strip_stray_joiners("".join(
            char if char in "' -" or is_word_character(char) else " "
            for char in normalize_unicode(text).casefold().replace("’", "'")
        ))
    # Quotation marks around a word ("'sad' quotes") are not apostrophes.
    return " ".join(word for word in (part.strip("'") for part in kept.split()) if word).strip(" -")


@lru_cache(maxsize=4096)
def _words(text: str) -> tuple[str, ...]:
    return tuple(unicode_words(_normalized_text(text)))


def _tokens(value: Any) -> list[str]:
    return [word for word in _words(str(value or "")) if word not in _STOP]


def _cross_script_keys(terms: Iterable[str]) -> set[str]:
    """Phonetic keys of the source, only when it contains Tamil script.

    Sound-alike matching is what lets an English search tag be grounded in a
    Tamil script. It is not applied to Latin-only sources: literal matching
    already works there, and phonetic keys would let unrelated sound-alikes
    ("bitter"/"better") pass as grounded.
    """

    words = list(terms)
    if not any(has_tamil(word) for word in words):
        return set()
    return phonetic_keys(words)


def _sounds_grounded(word: str, keys: set[str]) -> bool:
    return bool(keys) and phonetic_match(word, keys)


# Words that describe *how* a video treats its subject, not the subject itself.
# A phrase made only of these ("hidden details", "trailer breakdown") matches
# searches about every other video, so it proves nothing about this one.
_GENERIC_SUBJECT_WORDS = {
    "video", "videos", "tutorial", "review", "guide", "tips", "tip", "details", "detail",
    "hidden", "breakdown", "analysis", "comparison", "compare", "trailer", "map", "new",
    "best", "easy", "how", "make", "beginners", "beginner", "full", "complete", "part",
    "episode", "things", "thing", "people", "city", "series", "missed", "every", "explained",
    "recipe", "home", "simple", "quick", "top", "ultimate", "honest", "way", "ways",
}


# A product or model code such as "s24", "ps5" or "m3". Spec tokens that start
# with a digit ("200mp", "5g", "4k") are not models.
_MODEL_CODE_RE = re.compile(r"[a-z]+\d+[a-z0-9]*")
# A standalone letter or digit ("Series X", "GTA 5"); the "s" of "game's" is not one.
_SINGLE_CHAR_RE = re.compile(r"(?<![\w'’])[a-z0-9](?![\w'’])")


def _single_letters(*sources: Any) -> set[str]:
    return {char for source in sources for char in _SINGLE_CHAR_RE.findall(str(source or "").casefold())}


def _foreign_single_letters(keyword: Any, source_letters: set[str]) -> set[str]:
    """Standalone letters/digits in a phrase that the creator's source never uses.

    _tokens drops one-character words, so "xbox series s" looked fully
    grounded in a script about the Series X. "a" and "i" are ordinary words.
    """

    return set(_SINGLE_CHAR_RE.findall(str(keyword or "").casefold())) - source_letters - {"a", "i"}
# Pronouns and function words survive _tokens but never name a subject: a
# quote's only extracted "subject" was once "you", which blocked every seed.
_FUNCTION_WORDS = {
    "you", "your", "yours", "they", "them", "their", "we", "our", "us", "he", "him", "his",
    "she", "her", "it", "its", "me", "my", "mine", "is", "be", "been", "being", "am",
    "if", "so", "or", "an", "as", "by", "to", "do", "did", "does", "done", "would", "could",
    "should", "will", "can", "may", "might", "must", "never", "ever", "who", "whom", "which",
    "there", "then", "than", "no", "yes", "all", "any", "some", "one", "out", "up", "down",
    "off", "over", "only", "also", "too", "very", "even", "still", "yet", "didn't", "don't",
    "won't", "can't", "isn't", "wasn't", "that's", "it's", "you're", "they're", "i'm",
}
# Themes people search quote videos by ("betrayal quotes"). Semantic topics
# tend to paraphrase them away ("hidden deceit"), so a quote's own theme word
# is read from the creator's source directly.
# Words that mostly appear in idioms ("it's time to", "by heart") are left out.
_QUOTE_THEMES = {
    "alone", "attitude", "betrayal", "breakup", "cheating", "dreams", "ego", "faith", "fake",
    "family", "father", "friends", "friendship", "happiness", "heartbreak", "hope", "hurt",
    "karma", "kindness", "lies", "life", "loneliness", "love", "loyalty", "memories",
    "mother", "pain", "patience", "peace", "regret", "relationship", "relationships",
    "respect", "sacrifice", "silence", "strength", "success", "trust", "truth",
}


_PAIN_WORDS = (
    r"pain(?:ful)?|hurts?|hurting|cry(?:ing)?|cried|cries|tears?|broken|heartbroken|lonely|alone|"
    r"miss(?:ed|es|ing)?|sad(?:ness)?|heartbreak(?:ing)?|regrets?|lost|grief|griev(?:e|es|ed|ing)|"
    r"betray(?:al|ed|s)?|cheat(?:ed|ing)|breakup|loneliness|left\s+me|(?:you|he|she|they)\s+left"
)
_PAIN_WORDS_RE = re.compile(rf"\b(?:{_PAIN_WORDS})\b", re.IGNORECASE)
_PAINFUL_QUOTE_RE = re.compile(
    rf"\b(?:{_PAIN_WORDS})\b"
    # "Never give up" is encouragement; "you never loved me", "they would have
    # never told you" and "never again" are loss. "You never know" is an idiom,
    # and "you never fail until you stop trying" encouragement again.
    r"|\b(?:i|you|he|she|they|we|it)(?:['’](?:ll|d|ve)|\s+(?:will|would|could|can|did|have|had)){0,2}\s+never\b"
    r"(?!\s+(?:knows?|fails?|loses?|quits?|gives?\s+up)\b)"
    r"|\bnever\s+again\b",
    re.IGNORECASE,
)
# "sad" is a stopword, so grounding never checked it: "sad love quotes" passed on
# "Never give up on the people you love". It needs a quote that voices pain.
_SAD_WORDS = {"sad"}


def _voices_pain(script: str, brief: dict[str, Any]) -> bool:
    """Whether the quote (else the script) voices pain, or is in words this English check cannot read.

    The creator's own word for the mood ("Sad love quote in Hindi: ...") counts
    too, but not a production note ("sad piano in the background").
    """

    quote = str(brief.get("exact_quote") or brief.get("on_screen_text") or "")
    text = quote or f"{script} {brief.get('content') or ''}"
    if _PAINFUL_QUOTE_RE.search(text) or not _reads_as_english(text, brief):
        return True
    return bool(quote) and bool(_PAIN_WORDS_RE.search(f"{_footage_text(script, brief)[1]} {brief.get('topic') or ''}"))


def _reads_as_english(text: str, brief: dict[str, Any]) -> bool:
    language = str(brief.get("language") or brief.get("video_language") or "english").casefold()
    return language.startswith("en") and not any(
        char.isalpha() and not char.isascii() and not unicodedata.name(char, "").startswith("LATIN") for char in text
    )


def _unvoiced_mood(text: Any, painful: bool) -> bool:
    return not painful and bool(_SAD_WORDS & set(_normalize(text).split()))


def quote_themes(*sources: Any) -> list[str]:
    """Searchable theme words the creator's own words use, in source order."""

    found: list[str] = []
    for source in sources:
        for token in _tokens(source):
            if token in _QUOTE_THEMES and token not in found:
                found.append(token)
    return found


# Themes viewers search quote videos by, named by the quote in another form of
# the word or as a time of year: "heal" is searched as "healing quotes",
# "loneliest" as "loneliness quotes", "December doesn't ask what you achieved"
# as "december quotes". Live quote Shorts ended with one or two subject tags
# because nothing turned these words into a search phrase. Read from the quote
# alone: the narration's "In January, they couldn't wait to see you" does not
# make a January quote. "May", "March" and "August" are left out (a verb, an
# adjective).
_QUOTE_SEARCH_THEMES = (
    (r"new\s+years?(?:['’]s)?", "new year"),
    (r"(?:january|february|april|june|july|september|october|november|december)", None),
    (r"heal(?:s|ed|ing)?", "healing"),
    (r"lonel(?:y|ier|iest|iness)", "loneliness"),
    (r"miss(?:es|ed|ing)?\s+(?:someone|somebody|people)", "missing someone"),
    (r"miss(?:es|ed|ing)?", "missing you"),
    (r"good-?byes?", "goodbye"),
    (r"(?:grow(?:s|ing)?|grew|grown)\s+up", "growing up"),
    (r"(?:move[sd]?|moving)\s+on", "moving on"),
    (r"let(?:s|ting)?\s+(?:it\s+|them\s+|you\s+)?go", "letting go"),
    (r"friend(?:s|ship)?", "friendship"),
    (r"freedom", "freedom"),
    (r"forgiv(?:e[ns]?|ing|eness)", "forgiveness"),
    (r"overthink(?:s|ing)?", "overthinking"),
    (r"self[\s-]?love", "self love"),
    (r"self[\s-]?worth", "self worth"),
    (r"grat(?:eful|itude)", "gratitude"),
)
_QUOTE_SEARCH_THEME_RE = [(re.compile(rf"(?<![\w'’]){pattern}(?![\w'’])", re.IGNORECASE), theme)
                          for pattern, theme in _QUOTE_SEARCH_THEMES]


# A feeling the quote denies is not its theme ("I don't miss you anymore",
# "I'm not lonely"); a topic stays one: "You can't heal in the same place that
# broke you" is still about healing.
_DENIABLE_THEMES = {"missing you", "missing someone", "loneliness"}


def quote_search_themes(quote: Any) -> list[str]:
    """Search themes the quote names, in the order it names them; a feeling only when it is not denied."""

    from win_engine.analysis.source_cues import denied_before

    text = normalize_unicode(quote).replace("’", "'")
    found: list[tuple[int, str]] = []
    taken: set[int] = set()  # "miss someone" is "missing someone", not also "missing you"
    for pattern, theme in _QUOTE_SEARCH_THEME_RE:
        for match in pattern.finditer(text):
            if match.start() in taken or (theme in _DENIABLE_THEMES and denied_before(text[:match.start()])):
                continue
            taken.add(match.start())
            found.append((match.start(), theme or match.group(0).casefold()))
            break
    return list(dict.fromkeys(theme for _, theme in sorted(found)))


def _theme_subject_words(themes: Iterable[str]) -> list[str]:
    """The words of a search theme that name a subject: "year" of "new year", "missing" of "missing you"."""

    return [
        word for theme in themes for word in _tokens(theme)
        if word not in _GENERIC_SUBJECT_WORDS and word not in _FUNCTION_WORDS and word not in _SUBJECT_WORDS
    ]


def _mentions_subject(text: str, subjects: set[str]) -> bool:
    if not subjects:
        return True  # no subject evidence available: do not filter
    tokens = set(_tokens(text))
    if tokens & subjects or {_term_root(token) for token in tokens} & {_term_root(term) for term in subjects}:
        return True
    keys = _cross_script_keys(subjects)
    return any(_sounds_grounded(token, keys) for token in tokens)


def subject_terms(
    semantic: dict[str, Any] | None, entity_signals: Iterable[Any], source_terms: set[str],
    *, themes: Iterable[str] = (),
) -> set[str]:
    """Words naming what this video is about, each grounded in the creator's source.

    Built from the semantic topic and entities plus extracted entity signals,
    keeping only words the creator actually used. Entity signals alone are
    unreliable — they are lifted from competitor titles and can name other
    videos entirely ("Avengers Doomsday") — so grounding is mandatory.
    ``themes`` are quote themes already read from the creator's own words.
    """

    sem = semantic or {}
    phrases: list[Any] = [sem.get("primary_topic"), *(sem.get("secondary_topics") or [])[:2]]
    # semantic_research already reduces entity objects to their names.
    phrases.extend(sem.get("entities") or [])
    for row in entity_signals or []:
        if isinstance(row, dict):
            phrases.append(row.get("entity"))
    roots = {_term_root(term) for term in source_terms}
    keys = _cross_script_keys(source_terms)
    terms: set[str] = set(themes)
    for phrase in phrases:
        for token in _tokens(phrase):
            if token in _GENERIC_SUBJECT_WORDS or token in _FUNCTION_WORDS:
                continue
            if token in source_terms or _term_root(token) in roots or _sounds_grounded(token, keys):
                terms.add(token)
    return terms


def _written_as_name(word: str, source: str) -> bool:
    """True for a model code or a word the creator writes as a name.

    "FastAPI" and "GTA" read as names wherever they stand; "Munnar" counts
    when the source capitalises it mid-sentence, which "cold" never is.
    """

    if any(char.isdigit() for char in word):
        return True
    for match in re.finditer(rf"(?<![\w'’]){re.escape(word)}(?![\w'’])", source, re.IGNORECASE):
        form = match.group(0)
        if form[1:] != form[1:].lower():
            return True
    return source_casing_map(source).get(word.casefold(), "")[:1].isupper()


def demand_seed_phrases(
    research: dict[str, Any], semantic: dict[str, Any] | None, creator_brief: dict[str, Any] | None,
    *, limit: int = 6,
) -> list[str]:
    """Short, subject-anchored phrases to check against YouTube search suggestions.

    Seeds must name the video's subject. Generic seeds ("hidden details",
    "trailer breakdown") return suggestions about other videos entirely.
    Shorter heads return the richest variants: "fastapi tutorial" surfaces
    "fastapi tutorial in tamil", while "fastapi rest api tutorial" returns
    only itself.
    """

    subjects = set(research.get("subject_terms") or [])
    brief = creator_brief or {}
    video_format = str(brief.get("video_format") or "").casefold().strip()
    format_word = next(iter(_FORMAT_SEARCH_WORDS.get(video_format, set()) - {"vs"}), "")
    if format_word == "tutorial" and infer_category(f"{brief.get('content') or ''} {brief.get('topic') or ''}") == "cooking":
        format_word = "recipe"  # cooking viewers search "<dish> recipe", not "<dish> tutorial"
    seeds: list[str] = []

    def add(value: Any) -> None:
        phrase = _normalize(value)
        words = phrase.split()
        if not 1 <= len(words) <= 5 or phrase in seeds:
            return
        if any(phrase in seed for seed in seeds) or not _mentions_subject(phrase, subjects):
            return
        seeds.append(phrase)

    quote = brief.get("exact_quote") or brief.get("on_screen_text")
    # Words on screen do not make a long video a quote video. A 4-minute story
    # film with "WHO TEXTS YOU FIRST?" on screen was searched as "relationship
    # quotes" and "friends quotes", and six quote tags came back (30 December 2026).
    if quote and not is_known_long_video(brief):
        # Quote viewers search by theme: "betrayal quotes", "trust quotes".
        themes = quote_themes(quote, brief.get("content"))[:2]
        for theme in themes:
            add(f"{theme} quotes")
        # A painful quote is searched as "sad love quotes"; only a quote that
        # actually voices pain earns the "sad" seed.
        if themes and _PAINFUL_QUOTE_RE.search(str(quote)):
            add(f"sad {themes[0]} quotes")
        # The theme the quote names in another form ("heal", "December"):
        # checked here, or it could never be confirmed as a real search.
        for theme in quote_search_themes(quote)[:2]:
            add(f"{theme} quotes")
    primary = _normalize((semantic or {}).get("primary_topic"))
    if primary:
        # The head without trailing format words ("gta 6 trailer 2 breakdown"
        # -> "gta 6 trailer 2"), then the full topic.
        words = primary.split()
        while len(words) > 1 and words[-1] in _GENERIC_SUBJECT_WORDS:
            words = words[:-1]
        head = " ".join(words)
        add(head)
        if format_word:
            # "<subject> <format>" is how most people search tutorials and
            # reviews: "fastapi tutorial", "galaxy s25 ultra review".
            if len(words) <= 3:
                add(f"{head} {format_word}")
            # The first word alone must be a name ("fastapi tutorial"). An
            # adjective head ("cold" from "cold brew coffee") seeded "cold
            # recipe", whose suggestions shipped as the tag "cold recipes".
            first = words[0]
            if first in subjects and len(first) >= 4 and _written_as_name(first, str(brief.get("content") or "")):
                add(f"{first} {format_word}")
        add(primary)
    for candidate in research.get("candidates") or []:
        if len(seeds) >= limit:
            break
        if not isinstance(candidate, dict) or candidate.get("classification") == "contextual":
            continue
        # A quote Short's partial entity run ("hard this year" from a competitor
        # title) can never be a tag there (select_final_tags); no lookup on it.
        if (quote and set(candidate.get("sources") or []) == {"entity"}
                and int(candidate.get("source_support_score") or 0) < 100):
            continue
        add(candidate.get("keyword"))
    return seeds[:limit]


_ENTITY_VERB_STARTS = {
    "make", "making", "cook", "cooking", "how", "watch", "try", "learn", "build", "get",
    "see", "check", "do", "use", "buy", "best", "top", "easy", "quick",
}


# Words a searcher adds that describe the *kind* of video rather than claim a
# new fact about it. A suggestion may carry at most one of these beyond the
# words grounded in the creator's source.
_NEUTRAL_SEARCH_MODIFIERS = {
    "recipe", "recipes", "easy", "simple", "homemade", "home", "beginners", "beginner",
    "tutorial", "explained", "review", "quotes", "quote", "make", "making", "step",
    "steps", "method", "full", "complete", "tips", "guide",
}


def _repeats_a_word(text: str) -> bool:
    """A content word used twice, as in the real (but garbled) suggestion
    "chettinad biryani chicken biryani". "step by step" style idioms are fine."""

    words = _normalize(text).split()
    counts: dict[str, int] = {}
    for position, word in enumerate(words):
        if word in _STOP or len(word) <= 2:
            continue
        idiom = 0 < position < len(words) and words[position - 1] == "by"
        if not idiom:
            counts[word] = counts.get(word, 0) + 1
    return any(count > 1 for count in counts.values())


def _grounding_words(text: Any) -> list[str]:
    """The words of a phrase that must come from the creator: its tokens and the subjects hidden among stopwords.

    "motivation" is a relevance stopword, so "stop waiting for motivation" read
    as "stop waiting" and shipped as a fully supported tag on a quote that never
    mentions motivation.
    """

    return [*_tokens(text), *(word for word in _words(str(text or "")) if word in _SUBJECT_STOPWORDS)]


def _adds_unwritten_subject(text: Any, terms: set[str]) -> bool:
    """Whether a phrase names a subject among the stopwords that no form of the creator's words gives.

    Writer tags and suggestions arrive by other routes than _suggestion_is_grounded:
    "stop waiting for motivation" came back as the writer's tag too.
    """

    def written(word: str) -> bool:
        root = _term_root(word)
        return any(
            term == word or _term_root(term) == root
            or (len(_term_root(term)) >= 5 and word.startswith(_term_root(term)))
            for term in terms
        )

    return any(word in _SUBJECT_STOPWORDS and not written(word) for word in _words(str(text or "")))


def _suggestion_is_grounded(phrase: str, source_terms: set[str], content_terms: set[str]) -> bool:
    tokens = _tokens(phrase)
    if not tokens or len(tokens) > _MAX_TAG_WORDS or not _semantic_support(phrase, content_terms):
        return False
    if _repeats_a_word(phrase):
        return False
    roots = {_term_root(term) for term in source_terms}
    keys = _cross_script_keys(source_terms)
    ungrounded = [
        token for token in _grounding_words(phrase)
        if token not in source_terms and _term_root(token) not in roots and not _sounds_grounded(token, keys)
    ]
    return not ungrounded or (len(ungrounded) == 1 and ungrounded[0] in _NEUTRAL_SEARCH_MODIFIERS)


def _validated_demand_rank(
    keyword: str, index: dict[str, dict[str, Any]], subjects: set[str] | None = None,
) -> int | None:
    """Suggestion rank, but only for phrases specific enough for it to mean anything.

    A single generic word ("perspective", "importance") prefixes countless
    suggestions, and a subject-less phrase ("hidden details") is typed by
    people looking for other videos — neither says anything about this one.
    """

    # Count the words actually typed: "betrayal quotes" is two words even
    # though "quotes" is a stopword for relevance scoring.
    if not index or len(_normalize(keyword).split()) < 2 or not _mentions_subject(keyword, subjects or set()):
        return None
    return demand_rank(keyword, index)


# Words of a search prediction that place a quote in time or greet with it
# ("hello", "welcome", "1st", "month", "new year"): they qualify a subject, never replace it.
_OCCASION_WORDS = {
    "hello", "welcome", "goodbye", "bye", "happy", "first", "last", "month", "week", "day", "days", "year",
    "years", "new", "end", "start", "beginning", "eve", "morning", "night", "today", "status", "wishes",
}


def _ambiguous_predictions(keyword: str, demand: dict[str, Any], source_terms: set[str]) -> bool:
    """Do not treat predictions dominated by foreign subjects as confirmation.

    Applies to broad single-subject phrases; qualified phrases keep their
    disambiguating context. Prediction presence alone never proves meaning.
    """
    neutral = {"quote", "quotes", "in", "for", "and", "of", "the", "a", "on", "about", "with",
        "english", "tamil", "telugu", "hindi", "malayalam", "kannada", "bengali", "marathi", "urdu",
        "status", "whatsapp", "shorts", "video", "videos", "sayings", "him", "her", "husband", "wife",
        "friend", "friends", "friendship", "relationship", "relationships", "deep", "sad", "emotional"}
    base = set(unicode_words(keyword)) - neutral
    if len(base) != 1:
        return False
    predictions = (demand.get("suggestions") or {}).get(_normalize(keyword), [])
    expansions = [str(p) for p in predictions if _normalize(p) != _normalize(keyword)]
    if len(expansions) < 2:
        return False
    supported = {_term_root(w) for w in source_terms | base | neutral | _OCCASION_WORDS}
    # A date or a greeting says when a quote is shared, not what it means:
    # "december 2026 quotes", "hello december quotes" and "december month
    # quotes" are all December. Read as foreign, they made a live December
    # quote's confirmed "december quotes" ambiguous, so it was never a tag.
    # "scar quotes lion king" and "scarface quotes" still name another Scar.
    foreign = sum(
        bool({_term_root(w) for w in unicode_words(p) if not any(char.isdigit() for char in w)} - supported)
        for p in expansions
    )
    return foreign / len(expansions) > 0.5


def _quote_advice_query(value: Any, quote: str) -> bool:
    """A prediction about a problem is not evidence a quote answers it."""
    text = _normalize(value)
    if not quote or text in _normalize(quote) or re.search(r"\b(?:quotes?|sayings?|poetry|poems?)\b", text):
        return False
    return bool(re.match(r"^(?:why|how|ways to|tips for)\b", text))


def _annotate_demand(
    entry: dict[str, Any], index: dict[str, dict[str, Any]], subjects: set[str] | None = None,
) -> None:
    """Mark a keyword that real viewers type and lift it by its suggestion rank."""

    if not index or entry.get("classification") == "platform_format":
        return
    rank = _validated_demand_rank(str(entry.get("keyword") or ""), index, subjects)
    if rank is None:
        return
    # Weighted like result evidence (which scores up to 24): real viewers
    # typing the phrase is at least as strong a relevance signal as a few
    # sampled results containing it.
    boost = max(10, 22 - 2 * rank)
    entry["demand_validated"] = True
    entry["demand_rank"] = rank
    entry["search_demand"] = "youtube_search_suggestion"
    entry["keyword_relevance_score"] = min(100, int(entry.get("keyword_relevance_score") or 0) + boost)
    seen = closest_suggestion(entry.get("keyword"), index) or {}
    if seen.get("match") == MATCH_EXACT:
        note = f"; observed YouTube search prediction (position {rank + 1}; not measured volume)"
    else:
        # The phrase itself is not in the list: say which prediction was seen.
        note = (f'; a YouTube search prediction is this phrase plus one word ("{seen.get("suggestion")}", '
                f"position {int(seen.get('rank') or 0) + 1}; not measured volume)")
    entry["reason"] = f"{entry.get('reason') or ''}{note}".lstrip("; ")
    entry["selection_reason"] = entry["reason"]


_EVIDENCE_STOP = {
    "a", "an", "and", "as", "at", "by", "for", "from", "how", "in", "into",
    "is", "of", "on", "or", "the", "this", "to", "with", "you", "your",
}


def _evidence_tokens(value: Any) -> list[str]:
    """Keep topic and search-intent words while removing only grammar words."""

    return [word for word in _words(str(value or "")) if word not in _EVIDENCE_STOP]


# ---------------------------------------------------------------------------
# What YouTube's search suggestions say about a tag, and near-duplicate tags.
# ---------------------------------------------------------------------------


def _as_int(value: Any, default: int = 0) -> int:
    """A number from evidence that may be saved, foreign or hand-written; anything else is ``default``."""

    try:
        return int(value)
    except (TypeError, ValueError, OverflowError):
        return default


def _suggestion_lists(demand: Any) -> dict[str, list[str]]:
    """The answered queries of a demand record, each with its list of phrases; malformed entries are left out."""

    lists = demand.get("suggestions") if isinstance(demand, dict) else None
    if not isinstance(lists, dict):
        return {}
    return {
        str(query): [row for row in rows if isinstance(row, str)]
        for query, rows in lists.items() if isinstance(query, str) and isinstance(rows, (list, tuple))
    }


def _demand_index(demand: Any) -> dict[str, dict[str, Any]]:
    """suggestion_index for evidence that may be malformed: it never raises."""

    return suggestion_index({"suggestions": _suggestion_lists(demand)})


def _answered_queries(demand: Any) -> set[tuple[str, ...]]:
    """The phrases YouTube was asked about and answered, even with an empty list. A failed request is not here."""

    return {match_words(query) for query in _suggestion_lists(demand)}


def _known_demand_state(
    keyword: Any, index: dict[str, dict[str, Any]], answered: set[tuple[str, ...]],
) -> tuple[str, dict[str, Any] | None]:
    """A tag's state from the lookups on record, with the suggestion that supports it. No request is made."""

    match = closest_suggestion(keyword, index)
    if match is not None:
        return DEMAND_SEARCHED, match
    return (DEMAND_NOT_FOUND if match_words(keyword) in answered else DEMAND_NOT_ASKED), None


def _remembered_demand_state(
    keyword: Any, index: dict[str, dict[str, Any]], answered: set[tuple[str, ...]], prior: dict[str, Any] | None,
) -> tuple[str, dict[str, Any] | None]:
    """The state on record, or the one an earlier check wrote on the tag's row.

    Another step may replace the suggestions on record (the AI Shorts tag
    step keeps only its own). A tag already answered is then still known as
    searched or not found, and is not asked about a second time.
    """

    state, match = _known_demand_state(keyword, index, answered)
    if state == DEMAND_NOT_ASKED and prior and prior.get("demand_state") in {DEMAND_SEARCHED, DEMAND_NOT_FOUND}:
        state = prior["demand_state"]
        match = ({"suggestion": prior.get("matched_suggestion"), "match": prior.get("demand_match")}
                 if state == DEMAND_SEARCHED else None)
    return state, match


def _stamp_demand_state(
    row: dict[str, Any], state: str, match: dict[str, Any] | None = None, *, evidence_present: bool = True,
) -> None:
    """Write the state on a tag row and keep ``demand_validated`` true only for a searched tag.

    A row "validated" under the old prefix rule ("new york" by "new york
    subway flooding") loses the mark once the suggestions on record do not
    support it. Without any answer from YouTube on record there is nothing
    to contradict the row, so it is left as it came.
    """

    row["demand_state"] = state
    if state == DEMAND_SEARCHED and match and match.get("suggestion"):
        row["matched_suggestion"] = match.get("suggestion")
        row["demand_match"] = match.get("match")
    else:
        row.pop("matched_suggestion", None)
        row.pop("demand_match", None)
    if row.get("demand_validated") and (state == DEMAND_NOT_FOUND or (state == DEMAND_NOT_ASKED and evidence_present)):
        row["demand_validated"] = False
        row["demand_rank"] = None
        row.pop("search_demand", None)


def _demand_summary(rows: Iterable[dict[str, Any]]) -> dict[str, int]:
    """How many final subject tags are searched, not found and not asked. The fixed tags are not counted."""

    states = [str(item.get("demand_state") or DEMAND_NOT_ASKED) for item in rows
              if isinstance(item, dict) and item.get("classification") != "platform_format"]
    return {state: states.count(state) for state in (DEMAND_SEARCHED, DEMAND_NOT_FOUND, DEMAND_NOT_ASKED)}


# Words that turn one tag into a near-copy of another without naming anything
# new. Grammar and the words of a quote search are always filler. A format
# or intent word ("recipe", "review", "today", "video") is filler only beside
# two or more words that name something: "chicken biryani recipe" is "chicken
# biryani" again, but "full moon", "short film", "video game" and "visa
# status" are not "moon", "film", "game" and "visa". An adjective can be half
# a name ("top gun", "deep sea", "new york") and a year can be the whole
# difference ("world cup 2022", "world cup 2026"), so neither is filler.
_ALWAYS_FILLER_WORDS = _TYPED_FILLER | {
    "how", "at", "is", "are", "about", "from", "by", "quote", "quotes", "sayings", "sad", "emotional",
}
_MODIFIER_FILLER_WORDS = {
    "make", "making", "video", "videos", "short", "shorts", "yt", "youtube", "status", "tutorial", "review",
    "explained", "guide", "tips", "tip", "recipe", "recipes", "full", "complete", "official", "today", "now", "latest",
}
# A Short carries at most two tags built on the same phrase: two that open
# with the same two words ("new york city", "new york subway flooding"), or
# two where one contains the other ("betrayal quotes", "best betrayal
# quotes", then no "deep betrayal quotes"). And at most three that open with
# the same word ("subway flooding", "subway pumps", "subway tunnels").
_SHORT_FAMILY_LIMIT = 2
_SHORT_LEAD_WORD_LIMIT = 3
# Words that end in "s" without being a plural, and plurals no rule below reads.
_NOT_PLURALS = {"news", "lens", "series", "species", "christmas", "physics", "maths", "mathematics", "politics",
                "economics", "always", "perhaps"}
_IRREGULAR_PLURALS = {"buses": "bus", "gases": "gas", "lenses": "lens", "quizzes": "quiz"}


def _variant_form(word: str) -> str:
    """One form for a word, its plural and its possessive, accents folded.

    "stories"/"story", "heroes"/"hero", "exercises"/"exercise", "valentine's"/
    "valentines", "pokémon"/"pokemon". Only that: "staring" is not "star" and
    "caring" is not "car", which the wider _term_root would join; "news" is
    not "new" and "1990s" is not "1990".
    """

    word = "".join(match_words(word)) or word
    if word.endswith("'s"):
        word = word[:-2]
    if len(word) <= 3 or word in _NOT_PLURALS or any(char.isdigit() for char in word):
        return word
    if word in _IRREGULAR_PLURALS:
        return _IRREGULAR_PLURALS[word]
    if len(word) > 4 and word.endswith("ies"):
        return word[:-3] + "y"
    if len(word) > 4 and word.endswith("ie"):
        return word[:-2] + "y"  # "movie" beside "movies"
    if word.endswith(("sses", "shes", "ches", "xes")) or (len(word) > 5 and word.endswith("oes")):
        return word[:-2]
    if word.endswith("s") and not word.endswith(("ss", "us", "is")):
        return word[:-1]
    return word


@lru_cache(maxsize=4096)
def _variant_forms(keyword: str) -> tuple[str, ...]:
    words = [word for word in re.split(r"[\s-]+", _normalized_text(keyword)) if word]
    naming = [word for word in words if word not in _ALWAYS_FILLER_WORDS and word not in _MODIFIER_FILLER_WORDS]
    if len(naming) < 2:
        # One naming word or none: a modifier beside it is part of what is searched.
        naming = [word for word in words if word not in _ALWAYS_FILLER_WORDS] or words
    return tuple(_variant_form(word) for word in naming)


def _variant_words(keyword: Any) -> tuple[str, ...]:
    """The words of a tag that name something, each in one form, in typed order (all its words when none does)."""

    return _variant_forms(str(keyword or ""))


def _head_family(keyword: Any) -> str:
    """The head phrase a tag opens with: its first two naming words ("new york" of "new york city flooding")."""

    return " ".join(_variant_words(keyword)[:2])


def _filler_variant(left: Any, right: Any) -> bool:
    """Two tags that differ only by filler, plural, word order or spacing.

    "betrayal quotes" / "sad betrayal quotes", "city water pump" / "city water
    pumps", "physics of santa" / "santa physics", "breakup quotes" / "break up
    quotes" are each one search written twice.
    """

    a, b = _variant_words(left), _variant_words(right)
    return bool(a) and bool(b) and (set(a) == set(b) or "".join(a) == "".join(b))


def _near_duplicate_reason(keyword: Any, kept: Iterable[Any]) -> str | None:
    """Why a Short may not add this tag beside the ones kept, or None when it may."""

    words = _variant_words(keyword)
    if not words:
        return None
    mine = set(words)
    family, lead = " ".join(words[:2]), words[0]
    same_family = same_lead = 0
    kept_sets: list[set[str]] = []
    for other in kept:
        theirs = _variant_words(other)
        if not theirs:
            continue
        if set(theirs) == mine or "".join(theirs) == "".join(words):
            return "near_duplicate_tag"
        kept_sets.append(set(theirs))
        same_family += " ".join(theirs[:2]) == family
        same_lead += theirs[0] == lead
    if same_family >= _SHORT_FAMILY_LIMIT:
        return "same_head_phrase_as_two_tags"
    # The same phrase with a word in front or behind ("best betrayal quotes",
    # "betrayal quotes in english"): the shortest phrase they share is the
    # core, and two tags built on one core are enough.
    cores = [core for core in kept_sets if core < mine]
    if any(core > mine for core in kept_sets):
        cores.append(mine)
    if any(sum(1 for other in kept_sets if other >= core) >= _SHORT_FAMILY_LIMIT for core in cores):
        return "same_core_phrase_as_two_tags"
    if same_lead >= _SHORT_LEAD_WORD_LIMIT:
        return "same_first_word_as_three_tags"
    return None


def _variant_preference(row: dict[str, Any]) -> tuple[int, int, int, int]:
    """Which of two near-copies stays: the searched one, the exact suggestion, the main topic, the higher score."""

    state = row.get("demand_state")
    searched = state == DEMAND_SEARCHED or (state is None and bool(row.get("demand_validated")))
    return (
        0 if searched else 2 if state == DEMAND_NOT_FOUND else 1,
        0 if row.get("demand_match") == MATCH_EXACT else 1,
        _class_rank(str(row.get("classification") or "generic")),
        -_as_int(row.get("keyword_relevance_score"), 0),
    )


def _without_near_duplicates(rows: list[dict[str, Any]]) -> tuple[list[dict[str, Any]], dict[str, str]]:
    """A Short's subject tags without near-copies: the rows kept, in their order, and why each other one went.

    Run 98 shipped "new york", "new york city", "new york city flooding" and
    "new york subway flooding" because each was a "validated variant". At most
    two tags may open with the same head phrase and three with the same word,
    validated or not, and a tag that only adds a filler word to another is
    the same tag. Of two copies the better supported stays, wherever it is listed.
    """

    ranked = sorted(range(len(rows)), key=lambda position: (_variant_preference(rows[position]), position))
    kept: list[int] = []
    kept_keywords: list[str] = []
    reasons: dict[str, str] = {}
    for position in ranked:
        keyword = str(rows[position].get("keyword") or "")
        reason = _near_duplicate_reason(keyword, kept_keywords)
        if reason:
            reasons[keyword] = reason
            continue
        kept.append(position)
        kept_keywords.append(keyword)
    return [rows[position] for position in sorted(kept)], reasons


# A Short left with fewer than three subject tags may carry candidates on
# probation up to that floor; never more than this many, whatever the floor.
PROBATION_TAG_LIMIT = 5
PROBATION_REASON = "kept for the model review: word overlap with the script was low"
_PROBATION_DEMAND_ORDER = {DEMAND_SEARCHED: 0, DEMAND_NOT_ASKED: 1, DEMAND_NOT_FOUND: 2}
_QUOTE_SUBJECT_FILLER = {"quote", "quotes", "sayings", "deep", "sad", "emotional", "the", "and", "of", "about"}


def _quote_subject(keyword: Any) -> frozenset[str]:
    return frozenset(_term_root(word) for word in unicode_words(str(keyword or "")) if word not in _QUOTE_SUBJECT_FILLER)


def _take_probation_tags(
    chosen: list[dict[str, Any]], pool: list[dict[str, Any]], demand_index: dict[str, dict[str, Any]],
    answered: set[tuple[str, ...]], *, reserved: Iterable[str] = (), quote_short: bool = False,
) -> list[dict[str, Any]]:
    """The candidates a Short with fewer than three subject tags keeps on probation.

    "childhood friendship", "growing apart quotes" and "lost connections"
    were all refused for a quote about a childhood friend because they share
    too few words with the script, and the Short shipped ``yt`` and
    ``shorts`` alone. Word overlap is the wrong judge of a topic phrase; the
    model review of the final package reads every subject tag. So the best
    candidates refused ONLY for low word overlap (``pool``: every other rule
    passed them) fill the list up to three: phrases viewers are seen typing
    first, then by relevance score, never a near-copy of a tag already kept,
    never past the tag field's character budget. Each row is marked
    ``probation`` and keeps its own provenance and scores; the quality gate
    ships it only when the review read it and did not call it irrelevant.
    """

    subject = [item for item in chosen if item.get("classification") != "platform_format"]
    room = min(_SHORT_SPARSE_TAG_COUNT - len(subject), PROBATION_TAG_LIMIT)
    if room <= 0 or not pool:
        return []
    ranked: list[tuple[tuple[int, int, str], dict[str, Any], str, dict[str, Any] | None]] = []
    for item in pool:
        keyword = str(item.get("keyword") or "")
        if not keyword or _normalize(keyword) in _PREFERRED_SHORT_TAGS:
            continue
        state, match = _known_demand_state(keyword, demand_index, answered)
        ranked.append(((_PROBATION_DEMAND_ORDER.get(state, 1), -_as_int(item.get("keyword_relevance_score"), 0), keyword),
                       item, state, match))
    ranked.sort(key=lambda entry: entry[0])
    kept = [item["keyword"] for item in subject]
    subjects_seen = {_quote_subject(keyword) for keyword in kept} if quote_short else set()
    reserved_tags = list(reserved)
    taken: list[dict[str, Any]] = []
    for _, item, state, match in ranked:
        if len(taken) >= room:
            break
        keyword = item["keyword"]
        if keyword in kept or _near_duplicate_reason(keyword, kept):
            continue
        if quote_short and _quote_subject(keyword) in subjects_seen:
            continue
        if item.get("classification") == "contextual" and any(
                other.get("classification") == "contextual" for other in [*subject, *taken]):
            continue
        if youtube_tag_length([*kept, keyword, *reserved_tags]) > _TAG_CHARACTER_BUDGET:
            continue
        overlap = max((_evidence_similarity(keyword, other) for other in kept), default=0.0)
        row = dict(item)
        row["diversity_score"] = round(max(0.0, 100.0 - overlap * 100.0), 1)
        _stamp_demand_state(row, state, match, evidence_present=bool(demand_index or answered))
        row["probation"] = True
        row["probation_reason"] = PROBATION_REASON
        taken.append(row)
        kept.append(keyword)
        subjects_seen.add(_quote_subject(keyword))
    return taken


def probation_tags(keyword_research: Any) -> list[str]:
    """The final tags that are on probation, in list order; never the fixed tags.

    These must be among the tags sent to the model review: the final gate
    drops every probation tag the review did not read.
    """

    rows = keyword_research.get("selected_keywords") if isinstance(keyword_research, dict) else None
    found: list[str] = []
    for row in rows if isinstance(rows, list) else []:
        if not isinstance(row, dict) or row.get("probation") is not True:
            continue
        key = _normalize(row.get("keyword"))
        if key and key not in _PREFERRED_SHORT_TAGS and key not in found:
            found.append(key)
    return found


def _keep_three_subject_tags(
    chosen: list[dict[str, Any]], eligible: list[dict[str, Any]], unsearched: set[str], *, reserved: Iterable[str] = (),
) -> list[dict[str, Any]]:
    """A Short left with fewer than three subject tags takes back its best phrases YouTube had nothing for.

    The best by the creator's own source support, never a near-copy. They
    keep ``demand_state`` "not_found", so the gate and the page can say that
    nobody is seen typing them. This is a floor of three, not a count to
    reach: nothing else is ever added.
    """

    result = list(chosen)
    if len(result) >= _SHORT_SPARSE_TAG_COUNT or not unsearched:
        return result
    taken = {item["keyword"] for item in result}
    spare = sorted(
        (item for item in eligible if item["keyword"] in unsearched and item["keyword"] not in taken),
        key=lambda item: (-_as_int(item.get("source_support_score"), 0),
                          -_as_int(item.get("keyword_relevance_score"), 0), item["keyword"]),
    )
    reserved_tags = list(reserved)
    for item in spare:
        if len(result) >= _SHORT_SPARSE_TAG_COUNT:
            break
        keyword = item["keyword"]
        if _near_duplicate_reason(keyword, [kept["keyword"] for kept in result]):
            continue
        if item.get("classification") == "contextual" and any(kept.get("classification") == "contextual" for kept in result):
            continue
        if youtube_tag_length([*(kept["keyword"] for kept in result), keyword, *reserved_tags]) > _TAG_CHARACTER_BUDGET:
            continue
        overlap = max((_evidence_similarity(keyword, kept["keyword"]) for kept in result), default=0.0)
        row = dict(item)
        row["diversity_score"] = round(max(0.0, 100.0 - overlap * 100.0), 1)
        row["kept_without_search_evidence"] = True
        result.append(row)
    return result


# Why a tag YouTube had nothing for is on a Short's list at all.
NOT_FOUND_KEPT_NOTE = (
    "YouTube was asked about this phrase and suggested nothing close, so nobody is seen typing it; it is kept "
    "only so the Short has three subject tags"
)


def ai_short_tag_floor(
    kept: Iterable[Any], asked_and_empty: Iterable[Any], *, floor: int = _SHORT_SPARSE_TAG_COUNT,
) -> list[str]:
    """The asked-and-empty phrases a Short takes back so that three subject tags remain.

    The AI Shorts tag step dropped every theme YouTube had no suggestion
    for before the final check saw the list, so a quote whose themes all came
    back empty shipped ``yt`` and ``shorts`` alone and the dropped themes were
    recorded nowhere. The rule everywhere else (confirm_final_tag_demand): a
    phrase YouTube was asked about and has nothing for is left out, unless
    fewer than three subject tags would remain.

    ``kept`` is the subject tags already chosen (searched, or never asked).
    ``asked_and_empty`` is the phrases YouTube was asked about and answered
    with nothing close, best first: the caller's order is the priority.
    Returns the phrases to take back, in that order: at most enough to reach
    ``floor`` (three; never more than three, whatever is passed), never the
    fixed tags, never a repeat or near-copy of a tag already on the list,
    never one outside YouTube's 2-100 characters, and never one that would
    push the tag field past its character budget with ``yt`` and ``shorts``
    counted. This is a floor, not a count to reach: with too few phrases the
    list simply stays short, and with ``floor`` tags already kept it is empty.

    It asks nothing and marks nothing. Give each returned phrase's row to
    ``mark_tag_not_found`` and leave the lookup's empty answer on record in
    ``search_demand["suggestions"]``: confirm_final_tag_demand then labels
    the tag ``not_found`` and lists it under ``kept_without_suggestion``.
    """

    chosen = [key for key in (_normalize(tag) for tag in _listed_tags(kept))
              if key and key not in _PREFERRED_SHORT_TAGS]
    limit = min(_SHORT_SPARSE_TAG_COUNT, max(0, _as_int(floor, _SHORT_SPARSE_TAG_COUNT)))
    taken_back: list[str] = []
    for key in (_normalize(tag) for tag in _listed_tags(asked_and_empty)):
        if len(chosen) >= limit:
            break
        if not key or key in _PREFERRED_SHORT_TAGS or key in chosen or _format_filler(key):
            continue
        if not YOUTUBE_TAG_MIN_CHARS <= len(key) <= YOUTUBE_TAG_MAX_CHARS:
            continue
        if _near_duplicate_reason(key, chosen):
            continue
        if youtube_tag_length([*chosen, key, *_PREFERRED_SHORT_TAGS]) > _TAG_CHARACTER_BUDGET:
            continue
        chosen.append(key)
        taken_back.append(key)
    return taken_back


def mark_tag_not_found(row: dict[str, Any]) -> dict[str, Any]:
    """A copy of a tag row saying what the lookup said: YouTube was asked and suggested nothing close.

    For a row built before the answer was read ("not checked against YouTube
    search suggestions" would be untrue: it was checked, and nothing came
    back). The row keeps its source support; it is no longer validated.
    """

    marked = dict(row) if isinstance(row, dict) else {}
    support = str(marked.get("source_support") or "").strip().rstrip(".;")
    reason = f"{support}; {NOT_FOUND_KEPT_NOTE}." if support else f"{NOT_FOUND_KEPT_NOTE}."
    marked.update({
        "demand_state": DEMAND_NOT_FOUND, "demand_validated": False, "demand_rank": None,
        "kept_without_search_evidence": True, "reason": reason, "selection_reason": reason,
    })
    for field in ("matched_suggestion", "demand_match", "search_demand"):
        marked.pop(field, None)
    return marked


_SPELLING_VOWELS = set("aeiouy")


def _alternative_spelling(own: str, other: str, *, name: bool) -> bool:
    """Whether ``other`` could be another spelling of the creator's word ``own`` rather than another word.

    One letter more or less, and that letter is a vowel or doubles its
    neighbour: "biryani"/"biriyani", "chettinad"/"chettinadu", "Claus"/
    "Clause". The same first letter; never a plural; never a change of
    consonants ("brooklyn"/"brookline", "messi"/"messiah"). Ordinary words
    come in such pairs too ("diner"/"dinner", "morning"/"mourning"), so a
    word needs seven letters, or five when the creator writes it as a name
    ("rome"/"romeo" and "delhi"/"deli" are too short), and this test alone
    is never enough: _spelling_variant_entry also requires that YouTube
    itself answered the creator's spelling with the other one.
    """

    if not (own.isascii() and other.isascii() and own.isalpha() and other.isalpha()) or own[0] != other[0]:
        return False
    shorter, longer = sorted((own, other), key=len)
    if len(longer) != len(shorter) + 1 or len(shorter) < (5 if name else 7):
        return False
    if _variant_form(own) == _variant_form(other) or _term_root(own) == _term_root(other):
        return False
    for place, letter in enumerate(longer):
        if longer[:place] + longer[place + 1:] != shorter:
            continue
        doubled = (place > 0 and longer[place - 1] == letter) or (place + 1 < len(longer) and longer[place + 1] == letter)
        if letter in _SPELLING_VOWELS or doubled:
            return True
    return False


def _spelling_variant_entry(
    chosen: list[dict[str, Any]], demand: Any, subjects: set[str], source_terms: set[str],
    source_text: str, *, short: bool, limit: int, reserved: Iterable[str] = (),
) -> dict[str, Any] | None:
    """One tag for a spelling of the topic's name that viewers type and the creator did not write.

    YouTube names one use for tags: a topic that is commonly misspelled. The
    spelling is never invented here, and a look-alike word is not taken for
    one. All of this must hold:

    * YouTube was asked about a selected tag in the creator's own spelling
      and answered with the same phrase, one word spelled another way;
    * the answer is not simply the tag typed further ("rome" completing to
      "romeo"): YouTube offered it although the letters differ;
    * the word names this video's subject, the creator never wrote the other
      form, and the two pass _alternative_spelling.

    At most one is added, after the creator's own spellings.
    """

    lists = _suggestion_lists(demand)
    subject_rows = [item for item in chosen if item.get("classification") not in {"contextual", "platform_format"}]
    if not lists or not subjects or not subject_rows or len(chosen) >= limit:
        return None
    asked = {match_words(query): rows for query, rows in lists.items()}
    taken = {match_words(item["keyword"]) for item in chosen}
    source_roots = {_term_root(term) for term in source_terms}
    best: tuple[int, str, dict[str, Any], str, str] | None = None
    for item in subject_rows:
        words = match_words(item["keyword"])
        for rank, suggestion in enumerate(asked.get(words) or []):
            typed = match_words(suggestion)
            if len(typed) != len(words) or typed in taken or _normalize(suggestion) != " ".join(typed):
                continue
            changed = [(place, own, other) for place, (own, other) in enumerate(zip(words, typed)) if own != other]
            if len(changed) != 1:
                continue
            place, own, other = changed[0]
            if place == len(words) - 1 and other.startswith(own):
                continue  # the tag typed further, not another spelling of it
            if other in source_terms or _term_root(other) in source_roots or not _mentions_subject(own, subjects):
                continue
            if not _alternative_spelling(own, other, name=_written_as_name(own, source_text)):
                continue
            if best is None or (rank, suggestion) < (best[0], best[1]):
                best = (rank, suggestion, item, own, other)
    if best is None:
        return None
    rank, suggestion, original, own, other = best
    keyword = _normalize(suggestion)
    if short and (tag_length(keyword) > MAX_SHORT_TAG_CHARS
                  or _near_duplicate_reason(keyword, [item["keyword"] for item in chosen])):
        return None
    if youtube_tag_length([*(item["keyword"] for item in chosen), keyword, *reserved]) > _TAG_CHARACTER_BUDGET:
        return None
    reason = (
        f'Another spelling of "{own}" that viewers type ("{other}", seen in YouTube search suggestions). '
        "YouTube says tags mainly help when a topic is commonly misspelled; the spelling was observed, not invented, "
        "and is not search volume."
    )
    row = dict(original)
    row.update({
        "keyword": keyword, "sources": ["search_demand", "spelling_variant"], "source": "search_demand+spelling_variant",
        "source_classification": "combined", "classification": "long_tail",
        "spelling_variant_of": original["keyword"],
        "source_support": f'alternative spelling of the creator\'s own "{own}", observed in YouTube search suggestions',
        "demand_validated": len(keyword.split()) >= 2, "demand_rank": rank,
        "search_demand": "youtube_search_suggestion",
        "demand_state": DEMAND_SEARCHED, "matched_suggestion": suggestion, "demand_match": MATCH_EXACT,
        "diversity_score": 50.0, "reason": reason, "selection_reason": reason,
    })
    return row
