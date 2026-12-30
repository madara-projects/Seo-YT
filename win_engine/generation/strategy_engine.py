"""Gemini-first SEO package builder with a deterministic local fallback."""

from __future__ import annotations

import json
import logging
import re
from typing import Any

from win_engine.analysis.content_auditor import audit_content_package
from win_engine.analysis.creator_brief import CHANNEL_FIELDS, brief_channel, creator_topic, saved_for_same_channel
from win_engine.analysis.generation_quality import (
    apply_quality_gate,
    candidate_mechanism,
    evaluate_package_quality,
    evidence_trace,
    focused_short_hashtags,
    has_unsupported_instructional_framing,
    is_short_content,
    narrates_process,
    production_note_sentences,
    safe_quote_title,
    source_requires_noninstructional_framing,
)
from win_engine.analysis.package_builder import build_title_thumbnail_packages, title_gate_status
from win_engine.analysis.gap_engine import analyze_opportunity_gaps
from win_engine.analysis.language_engine import build_language_strategy
from win_engine.analysis.keyword_research import (
    hashtag_source_tags, narration_text, observed_suggestions, select_final_tags,
)
from win_engine.analysis.topic_lock import hashtag_from_phrase, source_lead_phrase, strip_lead_in
from win_engine.analysis.pacing_engine import analyze_script_pacing
from win_engine.analysis.source_cues import affirmed_feeling_words, feeling_words, source_quote, timestamp_line
from win_engine.analysis.strategy_layer import build_channel_intelligence
from win_engine.analysis.text_tokens import unicode_words
from win_engine.analysis.thumbnail_classifier import build_thumbnail_strategy
from win_engine.feedback.history_store import HistoryStore
from win_engine.feedback.channel_learning import learning_summary as channel_performance_learning
from win_engine.generation.expansion_engine import build_chapters
from win_engine.llm.seo_writer import (
    MAX_TAG_CHARS,
    clean_tags,
    last_generation_diagnostics,
    write_multilang_packages_with_source,
)


_TOPIC_STOPWORDS = {"video", "youtube", "will", "what", "days", "today", "going"}
_GRAMMAR_WORDS = {
    "that", "this", "with", "your", "they", "them", "their", "there", "have", "from", "what", "when",
    "will", "been", "were", "does", "just", "then", "than", "into", "about", "would", "could", "should",
}
logger = logging.getLogger(__name__)


def build_seo_package(
    intent: str,
    script: str,
    research: dict[str, object],
    history_store: HistoryStore,
) -> dict[str, object]:
    """Generate the full SEO package. Gemini is the primary generator."""

    keyword_signals = research.get("keyword_signals", []) or []
    keyword_research = research.get("keyword_research", {}) or {}
    entity_signals = research.get("entity_signals", []) or []
    top_opportunities = research.get("top_opportunities", []) or []
    language_context = research.get("language_context", {})
    if not isinstance(language_context, dict):
        language_context = {}

    creator_brief = research.get("creator_brief")
    if not isinstance(creator_brief, dict):
        creator_brief = None
    brief_topic = creator_topic(creator_brief)
    primary_topic, secondary_topic = _topic_from_signals(
        keyword_signals,
        fallback=str(research.get("main_topic") or ""),
    )
    if brief_topic:
        primary_topic = brief_topic
    angle = _select_content_angle(intent, script, top_opportunities)
    language_strategy = build_language_strategy(script, language_context)

    category = str(research.get("category") or "general")

    competitors = [
        {
            "title": r.get("title", ""),
            "views": r.get("view_count"),
            "likes": r.get("like_count"),
            "comments": r.get("comment_count"),
            "subscribers": r.get("subscriber_count"),
            "duration": r.get("duration"),
        }
        for r in (research.get("youtube_results") or [])
        if isinstance(r, dict) and r.get("title")
    ]

    region = str(language_context.get("region", "global"))
    audience_type = str(language_context.get("audience_type", "general"))
    selected_language = resolve_output_language(language_context)

    # Which channel the package is for. The stored results, cohorts and upload
    # history are the connected channel's: a package for another channel gets
    # none of them, only the titles of earlier packages saved for that channel.
    channel = channel_context(history_store, creator_brief)
    name_connected_channel(creator_brief, channel)
    other_channel = channel["channel_scope"] == "other"
    if other_channel:
        channel_learning = _other_channel_learning(channel)
    else:
        try:
            channel_learning = channel_performance_learning(
                history_store.database_path,
                format_filter=str((creator_brief or {}).get("video_format") or "").strip() or None,
                language_filter=selected_language,
                snapshot_window="24h",
            )
        except Exception as exc:
            logger.warning("Channel performance learning is unavailable: %s", type(exc).__name__)
            channel_learning = {}
    channel_learning["recent_titles"], channel_learning["published_titles"] = _titles_of_other_videos(
        history_store, script, channel=channel,
    )
    if not other_channel:
        channel_learning["cohort"] = history_store.cohort_analytics(
            format_filter=str((creator_brief or {}).get("video_format") or "").strip() or None,
            language_filter=selected_language,
        )
    # Generate only the selected language. Additional languages must be explicit
    # creator actions so a single video does not consume three Gemini requests.
    generation_brief = dict(creator_brief or {})
    # Targets are selected *before* package writing, so research can affect the
    # title/description proposal. Final tag selection still runs later and may
    # reject any target that does not survive all relevance checks.
    generation_brief["seo_research_targets"] = [
        item.get("keyword") for item in (keyword_research.get("research_targets") or [])
        if isinstance(item, dict) and item.get("keyword")
    ][:8]
    # Phrases real viewers type, most popular first. The writer is told to
    # front-load the best-fitting one; final tag selection re-validates them.
    generation_brief["search_demand_phrases"] = [
        item["keyword"] for item in sorted(
            (row for row in (keyword_research.get("candidates") or [])
             if isinstance(row, dict) and row.get("demand_validated") and row.get("keyword")),
            key=lambda row: (int(row.get("demand_rank") or 0), -int(row.get("keyword_relevance_score") or 0)),
        )
    ][:8]
    _LANGS = [selected_language]
    multilang_raw, generation_source = write_multilang_packages_with_source(
        script,
        competitors=competitors,
        languages=_LANGS,
        region=region,
        audience_type=audience_type,
        category=category,
        creator_brief=generation_brief,
        channel_learning=channel_learning,
    )
    writer_diagnostics = last_generation_diagnostics()
    fallback_languages = [lang for lang in _LANGS if not multilang_raw.get(lang)]

    def _resolve(lang: str) -> dict[str, Any]:
        generated = multilang_raw.get(lang)
        p = generated or _content_specific_fallback(primary_topic, keyword_signals, generation_brief)
        if not generated:
            diagnostic = dict(writer_diagnostics.get(lang) or {})
            events = list(diagnostic.get("events") or [])
            if not events:
                events.append(str(diagnostic.get("status") or "gemini_unavailable"))
            if "fallback_used" not in events:
                events.append("fallback_used")
            p["generation_trace"] = {
                **diagnostic,
                "events": events,
                "fallback_used": True,
                "fallback_reason": str(
                    diagnostic.get("fallback_reason")
                    or ("quality_gate_rejection" if diagnostic.get("initial_quality_rejection") else diagnostic.get("status"))
                    or "gemini_unavailable"
                ),
                "fallback_level": "deterministic",
            }
        tags, tag_evidence = select_final_tags(
            keyword_research,
            generated_tags=p.get("tags") or [],
            title=str(p.get("title") or ""),
            script=script,
            creator_brief=creator_brief,
            is_short=is_short_content(script, creator_brief),
        )
        p["tags"] = tags
        p["keyword_research"] = tag_evidence
        if is_short_content(script, creator_brief):
            p["hashtags"] = _short_hashtags(
                hashtag_source_tags(tags, tag_evidence), script, creator_brief,
                proposed=p.get("hashtags") or [], fallback=not generated, evidence=tag_evidence,
            )
        return p

    multilang = {lang: _resolve(lang) for lang in _LANGS}

    # The selected-language package backs the top-level fields and downstream analysis.
    pkg = multilang[selected_language]
    keyword_research = dict(pkg.get("keyword_research") or keyword_research)
    generation_trace = dict(pkg.get("generation_trace") or {})
    quality_gate = evaluate_package_quality(
        pkg, script=script, creator_brief=creator_brief, language=selected_language,
        recent_titles=channel_learning.get("recent_titles") or [],
        published_titles=channel_learning.get("published_titles") or [],
        competitor_titles=[str(item.get("title") or "") for item in competitors],
        tag_evidence=keyword_research,
        tag_context=[
            *(str(item.get("keyword") or "") for item in keyword_signals if isinstance(item, dict)),
            *(str(item.get("entity") or "") for item in entity_signals if isinstance(item, dict)),
        ],
    )
    # A package the rules refuse only for its description keeps its titles:
    # the description is replaced once by the creator's own opening words (or
    # the exact quote) and judged again. No provider request is made.
    if quality_gate.get("verdict") == "RED" and quality_gate.get("accepted_candidates"):
        cause = description_refusal(quality_gate)
        own_words = source_only_description(script, creator_brief, pkg.get("hashtags") or []) if cause else ""
        if own_words:
            recovered = {**pkg, "description": own_words}
            recovered_gate = evaluate_package_quality(
                recovered, script=script, creator_brief=creator_brief, language=selected_language,
                recent_titles=channel_learning.get("recent_titles") or [],
                published_titles=channel_learning.get("published_titles") or [],
                competitor_titles=[str(item.get("title") or "") for item in competitors],
                tag_evidence=keyword_research,
                tag_context=[
                    *(str(item.get("keyword") or "") for item in keyword_signals if isinstance(item, dict)),
                    *(str(item.get("entity") or "") for item in entity_signals if isinstance(item, dict)),
                ],
            )
            adopted = recovered_gate.get("verdict") != "RED"
            generation_trace["writer_description_fallback"] = {"used": adopted, "cause": cause}
            if adopted:
                pkg, quality_gate = recovered, recovered_gate
    # Gemini success is not package success.  A final RED package gets one
    # deterministic, source-only fallback pass through the exact same tag and
    # quality contracts.  This does not make another provider request.
    if quality_gate.get("verdict") == "RED":
        generation_trace["final_package_rejection"] = _quality_trace_summary(quality_gate)
        safe = _content_specific_fallback(primary_topic, keyword_signals, generation_brief)
        safe_tags, safe_evidence = select_final_tags(
            keyword_research,
            generated_tags=safe.get("tags") or [],
            title=str(safe.get("title") or ""),
            script=script,
            creator_brief=creator_brief,
            is_short=is_short_content(script, creator_brief),
        )
        safe["tags"] = safe_tags
        if is_short_content(script, creator_brief):
            safe["hashtags"] = _short_hashtags(
                hashtag_source_tags(safe_tags, safe_evidence), script, creator_brief, fallback=True,
                evidence=safe_evidence)
        safe["keyword_research"] = safe_evidence
        safe_trace = dict(generation_trace)
        safe_events = list(safe_trace.get("events") or [])
        safe_events.extend(["final_quality_red", "deterministic_quality_fallback"])
        safe["generation_trace"] = {
            **safe_trace,
            "events": list(dict.fromkeys(safe_events)),
            "fallback_used": True,
            "fallback_reason": "final_quality_red",
            "fallback_level": "deterministic",
            "final_quality_repair_attempted": True,
        }
        safe_gate = evaluate_package_quality(
            safe, script=script, creator_brief=creator_brief, language=selected_language,
            recent_titles=channel_learning.get("recent_titles") or [],
            published_titles=channel_learning.get("published_titles") or [],
            competitor_titles=[str(item.get("title") or "") for item in competitors],
            tag_evidence=safe_evidence,
            tag_context=[
                *(str(item.get("keyword") or "") for item in keyword_signals if isinstance(item, dict)),
                *(str(item.get("entity") or "") for item in entity_signals if isinstance(item, dict)),
            ],
        )
        if safe_gate.get("verdict") != "RED":
            pkg = safe
            keyword_research = dict(safe_evidence)
            generation_trace = dict(safe["generation_trace"])
            quality_gate = safe_gate
            if selected_language not in fallback_languages:
                fallback_languages.append(selected_language)
        else:
            generation_trace["deterministic_fallback_rejection"] = _quality_trace_summary(safe_gate)
            minimal = _safe_minimal_package(primary_topic, creator_brief)
            minimal_tags, minimal_evidence = select_final_tags(
                keyword_research,
                generated_tags=[],
                title=str(minimal.get("title") or ""),
                script=script,
                creator_brief=creator_brief,
                is_short=is_short_content(script, creator_brief),
            )
            minimal["tags"] = minimal_tags
            if is_short_content(script, creator_brief):
                minimal["hashtags"] = _short_hashtags(
                    hashtag_source_tags(minimal_tags, minimal_evidence), script, creator_brief, fallback=True,
                    evidence=minimal_evidence)
            minimal_gate = evaluate_package_quality(
                minimal, script=script, creator_brief=creator_brief, language=selected_language,
                recent_titles=channel_learning.get("recent_titles") or [],
                published_titles=channel_learning.get("published_titles") or [],
                competitor_titles=[str(item.get("title") or "") for item in competitors],
                tag_evidence=minimal_evidence,
                tag_context=[
                    *(str(item.get("keyword") or "") for item in keyword_signals if isinstance(item, dict)),
                    *(str(item.get("entity") or "") for item in entity_signals if isinstance(item, dict)),
                ],
            )
            minimal_trace = dict(generation_trace)
            minimal_trace["events"] = list(dict.fromkeys([
                *(minimal_trace.get("events") or []), "minimal_safe_package",
            ]))
            minimal_trace["fallback_used"] = True
            minimal_trace["fallback_reason"] = "final_quality_red_after_deterministic_fallback"
            minimal_trace["fallback_level"] = "minimal_source_only"
            minimal_trace["final_quality_repair_attempted"] = True
            minimal_trace["final_quality_repair_succeeded"] = minimal_gate.get("verdict") != "RED"
            minimal["generation_trace"] = minimal_trace
            pkg = minimal
            keyword_research = dict(minimal_evidence)
            generation_trace = minimal_trace
            quality_gate = minimal_gate
            if selected_language not in fallback_languages:
                fallback_languages.append(selected_language)
    effective_generation_source = "fallback" if selected_language in fallback_languages else generation_source
    # What the writer was actually given; a package the local fallback wrote used none of it.
    personalization = channel_evidence_used(channel, channel_learning, generation_source=effective_generation_source)
    rejected_opportunities = [
        {
            "keyword": str(item.get("keyword") or item.get("candidate") or ""),
            "reason": str(item.get("reason") or ", ".join(item.get("issues") or []) or "rejected"),
        }
        for item in (keyword_research.get("rejected_candidates") or [])
        if isinstance(item, dict)
    ][:20]
    generation_trace.update({
        "source_content_type": str((creator_brief or {}).get("video_format") or "unknown"),
        "gemini_attempted": bool(generation_trace.get("gemini_attempted") or generation_trace.get("provider_requests")),
        "gemini_call_count": int(generation_trace.get("gemini_call_count") or generation_trace.get("provider_requests") or 0),
        "retry_count": int(generation_trace.get("retry_count") or generation_trace.get("provider_retries") or 0),
        "retry_reasons": list(generation_trace.get("retry_reasons") or []),
        "provider_failure_category": generation_trace.get("provider_failure_category") or generation_trace.get("failure_category"),
        "fallback_level": generation_trace.get("fallback_level") or ("deterministic" if generation_trace.get("fallback_used") else None),
        "research_query_count": len(research.get("research_queries") or []),
        "youtube_result_count": len(research.get("youtube_results") or []),
        "relevant_evidence_count": int((keyword_research.get("diagnostics") or {}).get("relevant_youtube_results") or 0),
        "accepted_research_opportunities": len((keyword_research.get("research_contribution") or {}).get("selected_concepts") or []),
        "rejected_research_opportunity_count": len(keyword_research.get("rejected_candidates") or []),
        "rejected_research_opportunities": rejected_opportunities,
        "final_tags": list(pkg.get("tags") or []),
        "final_tag_provenance": keyword_research.get("tag_provenance") or [],
        "final_tag_scores": [
            {"keyword": item.get("tag") or item.get("keyword"), "source_support_score": item.get("source_support_score"),
             "provenance": item.get("provenance")}
            for item in (keyword_research.get("tag_provenance") or []) if isinstance(item, dict)
        ],
        "final_quality_verdict": quality_gate.get("verdict"),
        "final_quality_reasons": [item.get("code") for item in quality_gate.get("issues") or []],
        # Whose history this package was written against, for the page to show.
        "channel_scope": channel["channel_scope"],
        "channel_history": {
            **channel_history_trace(channel, channel_learning, personalization),
            "evidence_status": personalization.get("status"),
        },
    })
    pkg["generation_trace"] = generation_trace
    pkg = apply_quality_gate(pkg, quality_gate)
    multilang[selected_language] = pkg

    title = pkg["title"]
    description = pkg["description"]
    tags = pkg["tags"]
    hashtags = pkg["hashtags"]
    variant_titles = list(pkg["variants"]) or [title]

    competitor_titles = [
        str(item.get("title") or "")
        for item in research.get("youtube_results", [])
        if isinstance(item, dict) and item.get("title")
    ]
    # Kept with the package so titles changed after this stage are scored
    # against the same topic and context as the ones scored here.
    title_scoring = {
        "topic": primary_topic,
        "context_text": " ".join(
            str((creator_brief or {}).get(field) or "")
            for field in ("content", "target_audience", "viewer_promise", "unique_angle")
        ),
        "competitor_titles": competitor_titles,
    }
    title_variants_data = []
    accepted_by_title = {item["title"]: item for item in quality_gate.get("accepted_candidates", [])}
    for index, variant in enumerate(variant_titles[:5]):
        quality_score = title_quality_score(variant, title_scoring)
        mechanism = str((accepted_by_title.get(variant) or {}).get("mechanism") or candidate_mechanism(variant))
        title_variants_data.append({
            "title": variant,
            "score": quality_score,
            "estimated_ctr": None,
            "character_count": len(variant),
            # The kind of framing, not a YouTube surface: the first title was
            # labelled "Search" and the second "Browse" by their position in
            # the list, which nothing had established. The packages label
            # each title by what it does (package_builder.package_intent_for_title).
            "package_intent": mechanism,
            "mechanism": mechanism,
            # The label may already end in "framing" ("direct topic framing").
            # Says what kind of title it is and nothing more: whether it is
            # accurate to the script is the quality gate's finding, not this line's.
            "reason": f"A distinct {mechanism if mechanism.endswith('framing') else mechanism + ' framing'} of your script.",
            "discovery_surface": mechanism,
            "evidence_used": personalization,
            "tradeoffs": ["Generated suggestion, not observed performance evidence.", "No reach or CTR outcome is guaranteed."],
            "quality_gate": title_gate_status(variant, quality_gate, source="writer_quality_gate"),
        })

    title_optimization = {
        "best_title": title_variants_data[0]["title"] if title_variants_data else title,
        "scored_variants": [
            {
                "title": v["title"],
                "score": v["score"],
                "estimated_ctr": v["estimated_ctr"],
                "character_count": v["character_count"],
            }
            for v in title_variants_data
        ],
    }
    # The line the writer wrote for each title (seo_writer's "thumbnail_lines",
    # keyed by title). A local fallback package has none.
    writer_lines = {
        str(key): str(line) for key, line in (pkg.get("thumbnail_lines") or {}).items()
        if isinstance(key, str) and isinstance(line, str) and line.strip()
    } if isinstance(pkg.get("thumbnail_lines"), dict) else {}
    title_thumbnail_packages = build_title_thumbnail_packages(
        title_variants_data,
        creator_brief,
        competitor_titles=[str(item.get("title") or "") for item in research.get("youtube_results", []) if isinstance(item, dict)],
        writer_lines=writer_lines,
    )

    short_form = is_short_content(script, creator_brief)
    quote_short = short_form and bool(str((creator_brief or {}).get("exact_quote") or "").strip())
    content_audit = audit_content_package(
        script,
        title,
        primary_topic,
        secondary_topic,
        video_format="youtube_shorts" if short_form else str((creator_brief or {}).get("video_format") or ""),
        context_text=" ".join(
            str((creator_brief or {}).get(field) or "")
            for field in ("target_audience", "viewer_promise", "unique_angle")
        ),
        exact_quote=str((creator_brief or {}).get("exact_quote") or "") if quote_short else "",
    )
    opportunity_gap_analysis = analyze_opportunity_gaps(
        keyword_signals=keyword_signals,
        entity_signals=entity_signals,
        youtube_results=research.get("youtube_results", []),
        top_opportunities=top_opportunities,
        language_context=language_context,
        target_title=title,
    )
    pacing_analysis = analyze_script_pacing(
        script,
        video_format="youtube_shorts" if short_form else str((creator_brief or {}).get("video_format") or ""),
        exact_quote=str((creator_brief or {}).get("exact_quote") or ""),
    )
    channel_intelligence = build_channel_intelligence(research.get("youtube_results", []))
    # The content graph, follow-ups, publishing checklist and feedback are built
    # once, by the post-processor, from the final title and tags.
    chapters = build_chapters(script, creator_brief)
    thumbnail_strategy = build_thumbnail_strategy(
        thumbnail_intelligence=research.get("thumbnail_intelligence", {}),
        title=title,
        content_angle=angle,
        quote_short=quote_short,
        video_format=str((creator_brief or {}).get("video_format") or ""),
    )

    # Read before this run is recorded, and returned so the post-processor
    # builds the feedback for its final titles from the history before this run.
    learning_summary = history_store.learning_summary()
    internal_scorecard = history_store.internal_scorecard()

    # Recorded before refinement and the final gate; generate_seo_suggestions
    # removes this run again when the package stage fails after this point.
    history_run_id = history_store.record_analysis_run(
        query=script,
        intent=intent,
        content_angle=angle,
        title=title,
        title_score=float(title_optimization["scored_variants"][0]["score"])
        if title_optimization["scored_variants"]
        else 0.0,
        retention_risk=str(content_audit["retention_risk"]["level"]),
        opportunity_label=str(opportunity_gap_analysis["opportunity_score"]["label"]),
        # NULL when unmeasured, so History averages (SQL AVG) skip it.
        opportunity_score=(
            float(opportunity_gap_analysis["opportunity_score"]["score"])
            if opportunity_gap_analysis["opportunity_score"].get("score") is not None else None
        ),
        payload={
            "title": title, "description": description, "tags": tags, "hashtags": hashtags,
            "title_variants": title_variants_data, "title_thumbnail_packages": title_thumbnail_packages,
            "content_audit": content_audit, "opportunity_gap_analysis": opportunity_gap_analysis,
            "language_strategy": language_strategy, "pacing_analysis": pacing_analysis,
            "channel_intelligence": channel_intelligence,
            "thumbnail_strategy": thumbnail_strategy, "chapters": chapters,
            "multilang": multilang, "generation_source": effective_generation_source,
            "creator_brief": creator_brief, "generation_quality": quality_gate,
            "personalization": personalization, "generation_trace": generation_trace,
            "keyword_research": keyword_research,
        },
    )

    return {
        "title": title,
        "description": description,
        "tags": tags,
        "hashtags": hashtags,
        "title_variants": title_variants_data,
        "content_angle": angle,
        "title_optimization": title_optimization,
        "title_thumbnail_packages": title_thumbnail_packages,
        "content_audit": content_audit,
        "opportunity_gap_analysis": opportunity_gap_analysis,
        "language_strategy": language_strategy,
        "pacing_analysis": pacing_analysis,
        "channel_intelligence": channel_intelligence,
        "thumbnail_strategy": thumbnail_strategy,
        "chapters": chapters,
        "multilang": multilang,
        "fallback_languages": fallback_languages,
        "generation_source": effective_generation_source,
        "generation_quality": quality_gate,
        "personalization": personalization,
        "generation_trace": generation_trace,
        "keyword_research": keyword_research,
        "creator_brief": creator_brief,
        "history_run_id": history_run_id,
        # The channel this package is for ("connected" | "other" |
        # "none_connected"), resolved once here for every later stage.
        "channel_scope": channel["channel_scope"],
        "channel": channel,
        # Inputs the post-processor needs to judge and score its final titles
        # the way this stage did. The title history predates this run's record.
        "channel_learning": channel_learning,
        # The brief the writer was given (research targets and searched
        # phrases included), so the one refinement request and a final
        # source-only fallback are written from the same brief.
        "generation_brief": generation_brief,
        # The writer's thumbnail line per title, for the final package builder.
        "thumbnail_lines": writer_lines,
        "title_scoring": title_scoring,
        "learning_summary": learning_summary,
        "internal_scorecard": internal_scorecard,
    }


_OUTPUT_LANGUAGES = {"english", "tamil", "tanglish", "hindi"}


def resolve_output_language(context: dict[str, Any] | None) -> str:
    """The language a package is written in; "auto" is the video's spoken language.

    Anything unsupported is written in English. The React UI resolves "auto"
    the same way to choose the package it shows.
    """

    context = context or {}
    language = str(context.get("language") or "english").strip().lower()
    if language == "auto":
        language = str(context.get("video_language") or "english").strip().lower()
    return language if language in _OUTPUT_LANGUAGES else "english"


def _script_key(value: Any) -> str:
    return " ".join(str(value or "").split()).casefold()


def channel_context(history_store: HistoryStore, creator_brief: dict[str, Any] | None) -> dict[str, str]:
    """The channel a package is for: the brief's own statement, else what the store shows.

    A brief that states no channel (a caller that does not ask, a package from
    before the field existed) is for the connected channel when there is one,
    as every package used to be.
    """

    channel = brief_channel(creator_brief)
    connected_id, connected_title = _connected_channel_now(history_store)
    if not channel["channel_scope"]:
        channel = {**channel, "channel_scope": "connected" if connected_id else "none_connected",
                   "channel_id": connected_id}
    if channel["channel_scope"] == "connected" and not channel["channel_title"] and (
            not channel["channel_id"] or channel["channel_id"] == connected_id):
        # A package for the connected channel names it, so History can.
        channel = {**channel, "channel_id": channel["channel_id"] or connected_id, "channel_title": connected_title}
    if channel["channel_scope"] == "other":
        # Whether any channel is connected, for the sentence that explains
        # why no history was applied ("not the connected one" is untrue when
        # none is connected).
        channel = {**channel, "connected_now": "yes" if connected_id else "no"}
    return channel


def _connected_channel_now(history_store: HistoryStore) -> tuple[str, str]:
    """(id, title) of the channel connected now; ("", "") when none is, or the store cannot say."""

    try:
        connected_id = str(history_store.connected_channel_id() or "").strip()
    except Exception as exc:
        logger.warning("The connected channel could not be read: %s", type(exc).__name__)
        return "", ""
    if not connected_id:
        return "", ""
    try:
        with history_store._connect() as connection:
            row = connection.execute(
                "SELECT channel_title FROM youtube_channel_connection WHERE id = 1 AND channel_id = ?",
                (connected_id,)).fetchone()
    except Exception as exc:  # the title is only a name to show; the id decides
        logger.warning("The connected channel's title could not be read: %s", type(exc).__name__)
        row = None
    return connected_id, str(row[0] or "").strip() if row else ""


def name_connected_channel(creator_brief: dict[str, Any] | None, channel: dict[str, str]) -> None:
    """Write the connected channel's id and title into a brief that says "connected" without them.

    The brief is saved with the run. One saved as "connected" with no title
    gave a History row that could not name its channel, and a later run could
    not tell which connected channel the package had been for. Only a brief
    that itself states the connected channel is completed; nothing is added
    to one that states no channel.
    """

    if not isinstance(creator_brief, dict) or channel.get("channel_scope") != "connected":
        return
    if brief_channel(creator_brief)["channel_scope"] != "connected":
        return
    for field in ("channel_id", "channel_title"):
        if channel.get(field) and not str(creator_brief.get(field) or "").strip():
            creator_brief[field] = channel[field]


def _other_channel_learning(channel: dict[str, str]) -> dict[str, Any]:
    """What the writer may learn from when the package is for a channel that is not connected: nothing.

    The keys the writer's learning block and the title checks read are all
    present and empty, so no example video, pattern finding or cohort size of
    the connected channel can reach a prompt. The title lists are filled in
    afterwards from packages saved for this same channel.
    """

    return {
        "channel_scope": "other",
        "target_channel": channel.get("target_channel") or "",
        "learning_allowed": False,
        "best_videos": [],
        "top_videos": [],
        "recommendation": "",
        "sample_size": 0,
        "linked_video_count": 0,
        "pattern_signal": {},
        "cohort": {"learning_allowed": False, "sample_size": 0, "status": "other_channel_not_applied"},
    }


def _other_channel_reason(channel: dict[str, str]) -> str:
    name = str(channel.get("target_channel") or channel.get("channel_title") or "").strip()
    if channel.get("connected_now") == "no":
        # After a disconnect there is no "connected one" to contrast with.
        return (
            f"This package is for the channel you named{f' ({name})' if name else ''}. No YouTube channel is "
            "connected, so this tool holds no video results, title examples or upload history for it, and none "
            "were used."
        )
    return (
        f"This package is for another channel{f' ({name})' if name else ''}, not the connected one. "
        "The connected channel's video results, title examples and upload history describe a different "
        "audience, so none of them were used."
    )


def channel_evidence_used(
    channel: dict[str, str], channel_learning: dict[str, Any] | None, *, generation_source: str | None = None,
) -> dict[str, Any]:
    """What channel evidence shaped the package, in the shape evidence_trace returns.

    For the connected channel (or none) that is evidence_trace itself. For
    another channel the answer is that nothing was applied, and why: five
    science-channel packages were each stamped "The writer was shown 3 leading
    videos from 39 comparable linked videos", which were quote videos.
    """

    if channel.get("channel_scope") != "other":
        return evidence_trace(channel_learning, generation_source=generation_source)
    learning = channel_learning or {}
    reason = _other_channel_reason(channel)
    kept = sum(1 for title in (learning.get("recent_titles") or [])[:10] if str(title).strip())
    if kept and generation_source != "fallback":
        reason += (
            f" The writer was given only the title{'' if kept == 1 else 's'} of {kept} earlier "
            f"package{'' if kept == 1 else 's'} saved for this channel, to avoid repeating "
            f"{'it' if kept == 1 else 'them'}."
        )
    return {
        "status": "other_channel_not_applied",
        "pattern_status": None,
        "examples_supplied": 0,
        "generation_source": generation_source,
        "learning_allowed": False,
        "confidence": "Not applied",
        "sample_size": 0,
        "window": "24h",
        "evidence_source": "none",
        "reason": reason,
        "message": reason,
        "channel_scope": "other",
        "target_channel": str(channel.get("target_channel") or ""),
    }


# What the connected channel's history did for a package, by what the writer
# was really given (the personalization block's status, see evidence_trace):
# (what the label says, what the reason adds).
_CONNECTED_HISTORY_USE = {
    "examples_supplied": (
        "applied",
        "Its leading videos were shown to the writer as examples, and its earlier titles were checked for repetition.",
    ),
    "context_only": (
        "available, no reliable pattern, examples not used",
        "No tested pattern was found in its results, so no example video was shown to the writer. The writer "
        "was told that no pattern applies, and the channel's earlier titles were checked for repetition.",
    ),
    "insufficient_evidence": (
        "too few comparable videos, not used",
        "Too few of its videos have a completed window to compare, so nothing was learned from them; "
        "only its earlier titles were checked for repetition.",
    ),
    "not_applied": (
        "not used (the local fallback wrote this package)",
        "The local fallback wrote this package from your script alone; only the channel's earlier titles "
        "were checked for repetition.",
    ),
}
# A tested finding about the channel's videos reached the writer as one
# sentence. No example video does any more: the leading videos of a channel
# are never taken for a pattern (channel_learning.learning_summary).
_CONNECTED_FINDING_USE = (
    "one tested finding given to the writer, no example video",
    "One finding about its videos passed the tool's test and was given to the writer as a sentence, with its "
    "limits. No example video was shown, and the channel's earlier titles were checked for repetition.",
)


def channel_history_trace(
    channel: dict[str, str], channel_learning: dict[str, Any] | None, evidence: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """One line for the page: whose history this package was written against, and what it was used for.

    ``evidence`` is the personalization block (channel_evidence_used).
    ``applied`` is true only when the connected channel's results really
    reached the writer, as example videos or as one tested finding:
    "applied" used to be stamped on every package for the connected channel,
    also when no pattern was found and nothing but the repetition check read
    its history.
    """

    scope = str(channel.get("channel_scope") or "none_connected")
    learning = channel_learning or {}
    name = str(channel.get("channel_title") or channel.get("target_channel") or "").strip()
    applied = False
    if scope == "other":
        label = f"Channel history: not applied (other channel{f': {name}' if name else ''})"
        reason = _other_channel_reason(channel)
    elif scope == "connected":
        status = str((evidence or {}).get("status") or "")
        use, detail = _CONNECTED_HISTORY_USE.get(status, _CONNECTED_HISTORY_USE["context_only"])
        applied = status == "examples_supplied"
        signal = learning.get("pattern_signal") if isinstance(learning.get("pattern_signal"), dict) else {}
        if (status == "context_only" and signal.get("status") == "pattern" and learning.get("learning_allowed")
                and str(learning.get("recommendation") or "").strip()):
            # The pattern check's sentence was in the writer's prompt (see
            # seo_writer._build_channel_learning_block), so "no reliable
            # pattern" would be untrue of this package.
            use, detail = _CONNECTED_FINDING_USE
            applied = True
        label = f"Channel history: {use} ({name or 'connected channel'})"
        reason = f"This package is for the connected channel. {detail}"
    else:
        label = "Channel history: none (no channel connected)"
        reason = "No YouTube channel is connected, so there is no channel history to apply."
    return {
        "scope": scope,
        "applied": applied,
        "target_channel": str(channel.get("target_channel") or ""),
        "channel_title": name,
        "channel_id": str(channel.get("channel_id") or ""),
        "label": label,
        "reason": reason,
        # How many earlier titles the repetition check compared against.
        "titles_compared": {
            "recent_generated": len(learning.get("recent_titles") or []),
            "published": len(learning.get("published_titles") or []),
        },
    }


def _saved_run_channels(history_store: HistoryStore, run_ids: list[int]) -> dict[int, dict[str, Any]]:
    """The channel fields saved in each run's brief (payload ``creator_brief``), by run id.

    Read with one query that extracts only those fields: loading fifty whole
    packages to learn four short strings each is the alternative. A store that
    cannot answer gives {}, which every caller reads as "no run says".
    """

    ids = [int(run_id) for run_id in run_ids]
    if not ids:
        return {}
    paths = ", ".join(f"'$.creator_brief.{name}'" for name in CHANNEL_FIELDS)
    try:
        with history_store._connect() as connection:
            rows = connection.execute(
                f"SELECT id, CASE WHEN json_valid(payload_json) THEN json_extract(payload_json, {paths}) END "
                f"FROM analysis_runs WHERE id IN ({', '.join('?' * len(ids))})",
                ids,
            ).fetchall()
    except Exception as exc:
        logger.warning("Saved packages' channels could not be read: %s", type(exc).__name__)
        return {}
    result: dict[int, dict[str, Any]] = {}
    for run_id, raw in rows:
        try:
            values = json.loads(raw) if raw else []
        except (TypeError, ValueError):
            values = []
        if isinstance(values, list) and len(values) == len(CHANNEL_FIELDS):
            result[int(run_id)] = dict(zip(CHANNEL_FIELDS, values))
    return result


def _published_title_of_run(history_store: HistoryStore, run_id: int) -> str:
    """The live title of the video a run was published as, else the title chosen for it."""

    link = history_store.published_video_link_by_run(int(run_id)) or {}
    metadata = link.get("youtube_metadata")
    title = (metadata.get("title") if isinstance(metadata, dict) else None) or link.get("selected_title")
    return str(title or "").strip()


def _titles_of_other_videos(
    history_store: HistoryStore, script: str, limit: int = 10, *, channel: dict[str, str] | None = None,
) -> tuple[list[str], list[str]]:
    """Recent generated and published titles of this channel, leaving out runs of this same script.

    A re-run drafts the same video again, so its earlier titles are not a
    repetition across the channel. Counting them turned the third run of one
    script RED ("no_acceptable_title") while it shipped the same title.

    ``channel`` is the channel the package is for (channel_context; worked out
    from the store when not given). Titles are a channel's own: a package for
    another channel is compared only with packages saved for that channel, and
    the connected channel's lists leave those out (see saved_for_same_channel).
    """

    key = _script_key(script)
    runs = history_store.history_runs(limit=50)
    current = channel if channel is not None else channel_context(history_store, None)
    for_other_channel = current.get("channel_scope") == "other"
    saved = _saved_run_channels(history_store, [run["id"] for run in runs])
    this_channel = {run["id"] for run in runs if saved_for_same_channel(saved.get(run["id"]), current)}
    same_video = {run["id"] for run in runs if _script_key(run.get("query")) == key}
    linked = [run for run in runs if run.get("linked_video_link_id") is not None]
    if for_other_channel:
        # Only this channel's own packages. A video of theirs verified for a
        # channel that is not connected now is exactly that channel's video.
        recent = [
            str(run.get("title") or "").strip() for run in runs
            if run["id"] in this_channel and run["id"] not in same_video and str(run.get("title") or "").strip()
        ][:limit]
        published = [
            title for title in (
                _published_title_of_run(history_store, run["id"]) for run in linked
                if run["id"] in this_channel and run["id"] not in same_video
            ) if title
        ]
        return recent, list(dict.fromkeys(published))[:limit]
    # A run published as a video verified for another channel, like that
    # video's title (recent_published_titles leaves it out too), is that
    # channel's history: repeating it is no repetition on this channel. An
    # unverified link stays in both lists.
    other_channel = history_store.runs_published_on_other_channels()
    recent = [
        str(run.get("title") or "").strip() for run in runs
        if run["id"] in this_channel and run["id"] not in same_video and run["id"] not in other_channel
        and str(run.get("title") or "").strip()
    ][:limit]
    # The video an earlier run of this script was published as, and the videos
    # of packages saved for another channel: a science video linked without
    # that channel's sign-in is unverified, and its title sat in this list.
    not_this_channels: set[str] = set()
    for run in linked:
        if run["id"] in same_video or run["id"] not in this_channel:
            title = _published_title_of_run(history_store, run["id"])
            if title:
                not_this_channels.add(title.casefold())
    published = [
        title for title in history_store.recent_published_titles(limit=limit + len(not_this_channels))
        if title.casefold() not in not_this_channels
    ][:limit]
    return recent, published


def title_quality_score(title: str, scoring: dict[str, Any] | None) -> float:
    """Pre-publication title score against a stored scoring context (see build_seo_package)."""

    context = scoring or {}
    return _deterministic_score(
        title,
        str(context.get("topic") or ""),
        context_text=str(context.get("context_text") or ""),
        competitor_titles=[str(item) for item in context.get("competitor_titles") or []],
    )


def _topic_from_signals(
    keyword_signals: list[dict[str, Any]],
    fallback: str = "",
) -> tuple[str, str]:
    """Pick primary / secondary topic from research keyword signals."""
    picks: list[str] = []
    for signal in keyword_signals:
        kw = str(signal.get("keyword") or "").strip()
        if not kw or kw.lower() in _TOPIC_STOPWORDS:
            continue
        if kw.lower() in {p.lower() for p in picks}:
            continue
        picks.append(kw)
        if len(picks) >= 2:
            break
    primary = picks[0] if picks else (fallback or "your topic")
    secondary = picks[1] if len(picks) > 1 else "engagement"
    return primary, secondary


def _select_content_angle(intent: str, script: str, top_opportunities: list[dict[str, Any]]) -> str:
    """Pick a content angle from script signals."""
    lower = script.lower()
    if "case study" in lower or "tested" in lower or "i tried" in lower:
        return "Experiment"
    if "mistake" in lower or "wrong" in lower:
        return "Mistake"
    if intent == "SEARCH":
        return "Authority"
    if top_opportunities and any(
        "shocking" in str(item.get("title") or "").lower() for item in top_opportunities
    ):
        return "Curiosity"
    return "Story"


_SCORE_STOPWORDS = {
    "a", "an", "and", "are", "for", "from", "how", "in", "is", "of", "on",
    "the", "this", "to", "with", "you", "your",
}
# What every title starts from. Until 0.14.0 a title earned up to 3.5 points
# for sitting in a 30-62 character, 4-12 word band and up to 0.8 for a hook
# word ("secret", "truth", "never"). YouTube names no title length other than
# its 100-character limit and no word that earns reach, so neither is scored;
# the flat start keeps scores on the scale earlier runs were saved with.
_SCORE_BASE = 3.5


def _score_tokens(text: str) -> list[str]:
    """Words of every script. ``\\w+`` split Tamil and Hindi at each vowel sign,
    so a Tamil title had no scoring terms and an unrelated one outscored it."""

    return unicode_words(text, min_length=1)


def _score_terms(text: str) -> set[str]:
    return {word for word in _score_tokens(text) if len(word) >= 3 and word not in _SCORE_STOPWORDS}


def _scripts_differ(title_terms: set[str], source_terms: set[str]) -> bool:
    """True when title and source are written in different scripts.

    Term overlap cannot measure relevance across scripts, so a Tamil title for an
    English brief would otherwise score zero coverage no matter how good it is.
    """

    if not title_terms or not source_terms:
        return False
    title_ascii = sum(1 for term in title_terms if term.isascii()) / len(title_terms)
    source_ascii = sum(1 for term in source_terms if term.isascii()) / len(source_terms)
    return abs(title_ascii - source_ascii) >= 0.5


def _deterministic_score(
    title: str,
    topic: str,
    *,
    context_text: str = "",
    competitor_titles: list[str] | None = None,
) -> float:
    """A wording heuristic for a title before upload, 0 to 10; never a CTR or views estimate.

    It counts three things: how much of the topic the title names, whether it
    stands apart from the competitor titles research found, and whether it is
    free of production notes and repeated punctuation. Length earns nothing
    (YouTube's only limit is 100 characters, which the quality gate enforces),
    hook words earn nothing, and a title that says what the source says, such
    as a whole quote, loses nothing for it. Whether a title is accurate is the
    quality gate's finding, not this number's.
    """
    clean = re.sub(r"\s+", " ", title or "").strip()
    if not clean:
        return 0.0
    lowered = clean.casefold()
    score = _SCORE_BASE

    title_terms = _score_terms(clean)
    topic_terms = _score_terms(topic)
    source_terms = topic_terms | _score_terms(context_text)

    # Coverage of the topic, not purity of the title. The old ratio divided by the
    # title's own terms, so a verbatim copy scored perfectly and any original word
    # was a penalty. Numerator and denominator are both topic terms: counting
    # context words over the topic's size gave a title with no topic word 7.5.
    if _scripts_differ(title_terms, source_terms):
        # Unmeasurable rather than irrelevant: award neutral credit so a non-English
        # title is not ranked last purely for being non-English.
        score += 2.0
    else:
        coverage = len(title_terms & topic_terms) / len(topic_terms) if topic_terms else 0.0
        score += coverage * 3.0

    competitors = [_score_terms(item) for item in competitor_titles or [] if item]
    similarities = [len(title_terms & item) / max(len(title_terms | item), 1) for item in competitors]
    max_similarity = max(similarities, default=0.0)
    score += 1.0 if max_similarity <= 0.35 else 0.5 if max_similarity <= 0.60 else 0.0

    production_junk = ("vertical", "creator", "background footage", "cinematic dark")
    score += 1.0 if not any(term in lowered for term in production_junk) else 0.2
    score += 0.5 if clean.count("!") <= 1 and "???" not in clean else 0.0
    return round(min(max(score, 0.0), 10.0), 1)


# One emoji per feeling a quote names, by the start of the feeling word. The
# old chooser matched substrings of the footage ("car" in "carefully", "rain"
# in "train") and picked by checksum, so a title got 🚦 or 🛵 for its road.
# A heart is not a broken one: "A grateful heart is a happy heart" got 💔.
_FEELING_EMOJIS = (
    ("heartbr", "💔"), ("heartach", "💔"), ("broken", "💔"), ("lov", "🤍"), ("miss", "🥀"), ("alone", "🌙"),
    ("lonel", "🌙"), ("silen", "🌙"), ("cry", "😢"), ("tear", "😢"), ("sad", "😔"), ("pain", "😔"),
    ("hurt", "😔"), ("forgiv", "🌱"), ("heal", "🌱"), ("goodbye", "🍂"), ("forg", "🍂"), ("memor", "🍂"),
    ("betray", "🖤"), ("trust", "🖤"), ("soul", "✨"), ("deserv", "🤍"), ("regret", "🍂"), ("happi", "☀️"),
)


def _feeling_emoji(quote: str) -> str:
    """The emoji for the first feeling the quote names and does not deny ("Don't cry"), or ""."""

    for word in affirmed_feeling_words(quote):
        for prefix, emoji in _FEELING_EMOJIS:
            if word.startswith(prefix):
                return emoji
    return ""


def _short_hashtags(
    tags: list[str], script: str, creator_brief: dict[str, Any] | None, *,
    proposed: list[str] | tuple[str, ...] = (), fallback: bool = False, evidence: dict[str, Any] | None = None,
) -> list[str]:
    """A Short's hashtags: #quotes and the quote's feeling, or the writer's and the tags', then #shorts last.

    A fallback quote Short keeps #quotes, its feeling and #shorts only: a
    hashtag coined from a tag is one nobody follows. ``evidence`` is the tag
    evidence: with the creator's own words and the search suggestions it
    holds, a hashtag that joins two words is kept only when it is established
    or viewers are seen typing it, here as in the final package stage. (This
    stage used to skip that rule, so its gate judged hashtags the final stage
    would never have offered.)
    """

    quote = source_quote(script, creator_brief)
    if fallback and quote:
        return focused_short_hashtags([], quote=quote)
    return focused_short_hashtags(
        tags, quote=quote, proposed=proposed, context=narration_text(script, creator_brief),
        searched=observed_suggestions(evidence))


def _is_source_span(phrase: str, text: str) -> bool:
    """True when the phrase appears in the text word after word (hyphens allowed)."""

    words = [re.escape(word) for word in str(phrase or "").split()]
    pattern = r"(?<!\w)" + r"[\s-]+".join(words) + r"(?!\w)"
    return bool(words) and re.search(pattern, str(text or ""), re.IGNORECASE) is not None


def _visual_hashtag(value: str) -> str:
    """One hashtag in the creator's own visual words, or none when they do not fit one.

    Fixed labels ("#RoadScene", "#RainyMood") added words the creator never used.
    """

    return hashtag_from_phrase(value)


def _fallback_quote_title(quote: str, emoji: str = "") -> str:
    """The quote as a title: whole when it fits, else its best complete span.

    Never a phrase from the brief ("Deep emotional resonance relatable truth
    and life" shipped as a title), never cut mid-phrase, never "…", never
    "#shorts"; chosen with the quality gate's own title checks. The
    feeling's emoji follows when the title still fits.
    """

    title = safe_quote_title(quote) or "A Quiet Reflection"
    if emoji and len(title) + len(emoji) + 1 <= 72:
        return f"{title} {emoji}"
    return title


def _supported_reflection_line(brief: dict[str, Any], quote: str) -> str:
    """The creator's own viewer promise as the description's second line, when it is one.

    Only a creator-supplied sentence about this quote qualifies: "A relatable
    reminder that missing someone does not mean they belong in your life"
    shares the quote's words; "Deep emotional resonance, relatable truth,
    and life perspective" names nothing in it and is left out.
    """

    promise = re.sub(r"\s+", " ", str(brief.get("viewer_promise") or "")).strip()
    source = ((brief.get("field_provenance") or {}).get("viewer_promise") or {}).get("source")
    if not promise or source not in (None, "creator_supplied"):
        return ""
    words = unicode_words(promise, min_length=1)
    if not 5 <= len(words) <= 25 or set(words) & {
        "quote", "quotes", "video", "short", "shorts", "title", "package", "tag", "tags", "hashtag", "hashtags",
        "viewer", "viewers", "audience", "seo", "youtube", "screen",
    }:
        return ""
    if narrates_process(promise) or production_note_sentences(promise, quote):
        return ""
    # Two of the quote's own words ("missing", "someone"), not one shared
    # "life": a line that names nothing in the quote is the brief's prose.
    def stems(text: str) -> set[str]:
        return {word[:4] for word in unicode_words(text) if len(word) > 3 and word not in _GRAMMAR_WORDS}

    if len(stems(promise) & stems(quote)) < 2:
        return ""
    return promise.rstrip(".") + "."


def _fallback_topic_variants(topic: str, suffix: str, instructional: bool) -> list[str]:
    """Keep fallback titles source-led rather than filling five template slots."""

    clean = re.sub(r"\s+", " ", topic).strip(" .:-") or "The Video Topic"
    lower = clean.casefold()
    first_word = lower.split(" ", 1)[0]
    # "How to" is prepended only to a phrase that starts with a verb. Blindly
    # prefixing it turned "honest review samsung galaxy..." into
    # "How to honest review samsung galaxy s25 ultra after days".
    if instructional and not lower.startswith("how ") and first_word in _INSTRUCTIONAL_VERBS:
        body = f"How to {clean}"
    else:
        body = clean
    return [_uncut_title(body[:1].upper() + body[1:]) + suffix]


def _uncut_title(body: str, max_chars: int = 70) -> str:
    """A title from a source phrase: whole when it fits, else cut at a phrase boundary, never with "…".

    Either way it never ends on a dangling word: a topic cut at a word limit
    ("... every evening even after she") loses its last words, not its grammar.
    """

    return _trim_title_span(re.sub(r"\s+", " ", body).strip(" .:-"), max_chars)


def _fallback_title_topic(topic: str, content: str, video_format: str, instructional: bool = True) -> str:
    """Extract a compact source phrase for outage-mode instructional titles.

    Research signals can legitimately be full creator sentences. They remain
    useful for tags and descriptions, but turning them into ``How to ...``
    titles produces unreadable fallback output. This stays source-only and
    never asks a provider to repair the wording.
    """
    clean_content = re.sub(r"\s+", " ", content or "").strip(" .")
    format_name = (video_format or "").casefold()
    if format_name == "tutorial":
        lead = clean_content.split(":", 1)[0].strip(" .")
        if lead.casefold().startswith("how to "):
            return lead
    if format_name == "comparison" or (" while " in f" {clean_content.casefold()} " and len(re.findall(r"\b[A-Z][A-Z0-9]{1,}\b", clean_content)) >= 2):
        acronyms = re.findall(r"\b[A-Z][A-Z0-9]{1,}\b", clean_content)
        if len(acronyms) >= 2:
            return f"{acronyms[0]} vs {acronyms[1]}"
        versus = re.search(r"\b([A-Za-z][\w-]{1,30})\b.*?\bwhile\b.*?\b([A-Za-z][\w-]{1,30})\b", clean_content, re.IGNORECASE)
        if versus:
            return f"{versus.group(1)} vs {versus.group(2)}"
    if format_name in {"educational", "explanation"}:
        acronym = re.search(r"\b[A-Z][A-Z0-9]{1,}\b", clean_content)
        if acronym:
            return f"{acronym.group(0)} Explained"
        definition = re.match(r"(?:an?|the)\s+(.+?)\s+is\s+", clean_content, re.IGNORECASE)
        if definition:
            return definition.group(1).strip().title() + " Explained"
    # Story and reflection sources keep their curated topic phrase ("waiting on
    # an empty road"); the first clause of a narrative is not a title.
    if not instructional:
        return topic
    # Everything below keeps a *contiguous* span of the creator's own words.
    # The earlier path used the stopword-stripped topic, which produced titles
    # like "How to you how make cold brew coffee home without".
    body = strip_lead_in(clean_content)
    how_to = re.search(r"\bhow to\b[^.!?\n:;]*", body, re.IGNORECASE)
    if how_to:
        return _trim_title_span(how_to.group(0))
    if format_name == "review" or re.match(r"(?i)^(?:my\s+)?(?:honest\s+|full\s+)?review\b", body):
        entity = _named_entity(body)
        if entity:
            span = re.search(r"\b(?:after|in)\s+\d+\s+(?:days?|weeks?|months?|years?)\b", body, re.IGNORECASE)
            qualifier = " " + span.group(0).title() if span else ""
            return _trim_title_span(f"{entity} Review{qualifier}")
    lead = source_lead_phrase(clean_content)
    if lead:
        return _trim_title_span(_original_case_span(clean_content, lead))
    return topic


_TITLE_DANGLING = {
    "a", "an", "the", "and", "or", "but", "with", "without", "from", "about", "to", "for",
    "of", "after", "before", "into", "than", "at", "in", "on", "by", "any", "your", "my",
    "our", "their", "is", "are", "was", "were", "that", "which", "என்று",
    "she", "he", "they", "we", "i", "who", "when", "while", "if", "so", "as", "because", "even", "still",
}
_INSTRUCTIONAL_VERBS = {
    "make", "cook", "bake", "brew", "build", "create", "fix", "clean", "install", "learn",
    "use", "set", "setup", "grow", "write", "draw", "edit", "start", "earn", "save", "lose",
    "gain", "improve", "remove", "get", "repair", "replace", "test", "parse", "deploy",
    "train", "plan", "pack", "prepare", "grill", "roast", "fry", "store", "organize",
    "design", "code", "program", "configure", "connect", "upgrade", "speed", "study",
}


# Words that open a trailing phrase. When a span is too long, dropping the whole
# trailing phrase keeps grammar intact: "How to make cold brew coffee at home
# [without any special equipment]" rather than "... without any special".
_PHRASE_BOUNDARIES = {"without", "with", "in", "for", "and", "but", "or", "using", "from", "after", "before", "at", "on", "while"}


def _trim_title_span(text: str, max_chars: int = 65) -> str:
    """Cut at a phrase or word boundary without a dangling word or an ellipsis."""

    words = re.sub(r"\s+", " ", str(text or "")).strip(" .,:;-").split(" ")
    if len(" ".join(words)) > max_chars:
        boundaries = [
            index for index, word in enumerate(words)
            if index >= 3 and word.casefold() in _PHRASE_BOUNDARIES
            and len(" ".join(words[:index])) <= max_chars
        ]
        if boundaries:
            words = words[:boundaries[-1]]
    kept: list[str] = []
    for word in words:
        if kept and len(" ".join([*kept, word])) > max_chars:
            break
        kept.append(word)
    while len(kept) > 1 and kept[-1].casefold().strip(".,:;!?") in _TITLE_DANGLING:
        kept.pop()
    trimmed = " ".join(kept).strip(" ,;:-")
    return trimmed[:1].upper() + trimmed[1:] if trimmed else trimmed


def _original_case_span(content: str, phrase: str) -> str:
    """Recover the creator's casing ("Samsung Galaxy") for a folded phrase."""

    words = [re.escape(word) for word in str(phrase or "").split()]
    if not words:
        return phrase
    match = re.search(r"\s+".join(words), content or "", re.IGNORECASE)
    return match.group(0) if match else phrase


def _named_entity(text: str) -> str:
    """Longest run of capitalised words or model codes, e.g. "Samsung Galaxy S25 Ultra"."""

    token = r"(?:[A-Z][A-Za-z0-9]*|[A-Za-z]*\d+[A-Za-z0-9]*)"
    runs = re.findall(rf"{token}(?:\s+{token})+", text or "")
    runs = [run for run in runs if not re.match(r"(?i)^(?:honest|my|full|the|a|an)\b", run)]
    return max(runs, key=len, default="")


def _quality_trace_summary(gate: dict[str, Any]) -> dict[str, Any]:
    """Keep bounded final-gate reasons without storing prompts or provider text."""

    return {
        "verdict": str(gate.get("verdict") or "RED"),
        "issue_codes": [
            str(item.get("code") or "quality_failure")
            for item in (gate.get("issues") or [])[:12]
            if isinstance(item, dict)
        ],
        "rejected_titles": [
            {
                "title": str(item.get("title") or "")[:120],
                "codes": [
                    str(reason.get("code") or "quality_failure")
                    for reason in (item.get("issues") or [])[:8]
                    if isinstance(reason, dict)
                ],
            }
            for item in (gate.get("rejected_candidates") or [])[:5]
            if isinstance(item, dict)
        ],
    }


def _fallback_visual_sentence(value: str) -> str:
    """Turn creator visual notes into one natural audience-facing sentence."""

    visual = re.sub(r"\s+", " ", value or "").strip(" .,:;")
    if not visual:
        return ""
    lowered = visual.casefold()
    if re.search(r"\b(?:one|a) person walking alone\b", lowered):
        setting = "through quiet streets" if "quiet street" in lowered else "along the street" if "street" in lowered else ""
        return f"A lone person walks {setting}.".replace("  ", " ").replace(" .", ".") if setting else "A lone person walks alone."
    if lowered.startswith("person walking alone"):
        return "A lone person walks through the scene."
    if re.match(r"^[a-z-]+\s+scene\b", lowered):
        return f"A {visual} provides the visual setting."
    return f"The video follows {visual[:1].lower() + visual[1:]}."


def _fallback_description(content: str, promise: str = "", max_words: int = 220) -> str:
    """The creator's own sentences, whole, in short paragraphs.

    The previous fallback sliced the script at 220 characters and appended an
    ellipsis ("four cups of…"), which is what a viewer would have seen in
    search. Sentences are now kept whole and grouped two per paragraph. The
    creator's timestamp lines are left out: flattened into prose they read
    "0:00 Intro 0:45 Download and install OBS", and the chapters are added as
    their own block.
    """

    lines = [line for line in str(content or "").splitlines() if not timestamp_line(line)]
    text = re.sub(r"\s+", " ", " ".join(lines)).strip()
    sentences = [part.strip() for part in re.split(r"(?<=[.!?।])\s+", text) if part.strip()]
    kept: list[str] = []
    words = 0
    for sentence in sentences:
        count = len(sentence.split())
        if kept and words + count > max_words:
            break
        if count > max_words:
            # Unpunctuated text (a caption transcript) is one "sentence"; kept
            # whole it passed YouTube's 5,000-character description limit.
            sentence, count = " ".join(sentence.split()[:max_words]), max_words
        kept.append(sentence if re.search(r"[.!?।]$", sentence) else sentence + ".")
        words += count
    paragraphs = [" ".join(kept[index:index + 2]) for index in range(0, len(kept), 2)]
    if promise and promise.casefold() not in text.casefold():
        paragraphs.append(promise.rstrip(".") + ".")
    return "\n\n".join(paragraphs)


# --- Fallback titles for an imagined scenario ---------------------------------
#
# A what-if script ("If every human vanished...", "Imagine leaving footprints in
# snow on Marina Beach") describes something that has not happened. A fallback
# title must say so too: stated flat, the same words are a false report.

_HYPOTHETICAL_SOURCE = re.compile(
    r"(?i)\b(?:what if|imagine|suppose|imaginary|hypothetical(?:ly)?|in this version)\b"
)
_HYPOTHETICAL_OPENER = re.compile(r"(?i)^\W*(?:what if|imagine|suppose|picture this|if)\b")
_CONDITIONAL_VERB = re.compile(r"(?i)\b(?:could|would|might)\b")
_HYPOTHETICAL_FRAMING = re.compile(
    r"(?i)\b(?:what if|imagine|suppose|if|could|would|might|imaginary|hypothetical(?:ly)?|in this version)\b"
)


def _source_sentences(content: str) -> list[str]:
    text = re.sub(r"\s+", " ", str(content or "")).strip()
    return [part.strip() for part in re.split(r"(?<=[.!?।])\s+", text) if part.strip()]


# Source rules that failed in this process, each logged once. A failure makes
# every fallback title read as faithful at this stage (the final gate calls
# the rules itself, so nothing wrong ships GREEN), and it used to do so
# without a line in the log.
_SOURCE_RULE_FAILURES: set[str] = set()


def _log_source_rule_failure(rule: str, exc: Exception) -> None:
    key = f"{rule}:{type(exc).__name__}"
    if key in _SOURCE_RULE_FAILURES:
        return
    _SOURCE_RULE_FAILURES.add(key)
    logger.warning(
        "The source rule %s failed (%s), so fallback titles are not checked against the script at this stage; "
        "the final gate still checks them. Logged once.", rule, type(exc).__name__,
    )


# --- A description made only of the creator's own words ------------------------
#
# When the rules or the model review refuse the written description, the
# package is not lost over it: the description is replaced once by the
# script's own opening (or the exact quote of a quote Short) and judged again.

_HOOK_SHORT_SENTENCE_WORDS = 8
_HOOK_MAX_WORDS = 100
# How many sentences the hook may grow by to take in what the script says about its own opening.
_HOOK_EXTRA_SENTENCES = 4
# A sentence that takes back or reframes the one before it ("It is false.",
# "That is what everyone says.", "Imagine that."). Used only when
# analysis.source_fidelity.source_denies_next cannot be asked.
_DENIAL_SENTENCE = re.compile(
    r"(?i)\b(?:false|untrue|wrong|myths?|lies?|hoax|fake|debunked|misconception|"
    r"not (?:quite|really|exactly|true|so|the case|real|right)|"
    r"(?:isn't|wasn't|is not|was not) (?:quite |really |actually )?(?:true|real|right|so|the case)|"
    r"never happened|didn't happen|imagine|what if|suppose|pretend|"
    r"(?:that|this)(?: is| was|'s) what (?:\w+ ){0,3}(?:says?|said|thinks?|believes?|claims?)|"
    r"(?:everyone|everybody|people|they) (?:says?|said|thinks?|believes?|claims?)|in reality|the truth)\b"
)


def _opening_is_taken_back(sentences: list[str], count: int) -> bool:
    """Whether the script denies or reframes its first ``count`` sentences in the two that follow.

    "Sharks never get cancer and their cartilage can cure yours. That claim
    sold millions of pills. It is false.": the opening alone is the claim the
    script exists to deny, and a description made of it states the myth.
    """

    following = sentences[count:count + 2]
    if not following:
        return False
    try:
        from win_engine.analysis.source_fidelity import source_denies_next

        if source_denies_next(" ".join(sentences), count):
            return True
    except Exception as exc:  # the rule is absent or failed: the plain reading below decides
        _log_source_rule_failure("source_denies_next", exc)
    return any(_DENIAL_SENTENCE.search(sentence) for sentence in following)


def source_only_description(script: str, brief: dict[str, Any] | None, hashtags: list[str] | None = None) -> str:
    """A description built only from the creator's words: the exact quote, or the script's opening hook.

    A quote Short gets its exact quote. Anything else gets the script's first
    sentence, and the second with it when the first has fewer than eight
    words ("Give Santa a sleigh that can teleport." alone is only the setup).
    A blank line and the hashtag line follow when hashtags are given. "" when
    the source has no sentence to use. Nothing is added or reworded.

    Never a claim without its denial or its framing (REVIEW3 C1). When the
    script goes on to take the opening back or reframe it ("It is false.",
    "That is what everyone says.", "What if that really happened?"), the
    sentences up to and including that one come with it. For a what-if script
    whose opening does not itself say the scenario is imagined, the hook runs
    on to the first sentence that says so, or is that sentence alone when it
    comes late. Only a quote Short's exact quote is the creator's statement
    as it stands; the script's own sentences are still read by the model
    review like any other copy.
    """

    brief = brief if isinstance(brief, dict) else {}
    content = str(script or brief.get("content") or "")
    quote = ""
    if is_short_content(content, brief):
        quote = str(brief.get("exact_quote") or "").strip() or source_quote(content, brief)
    if quote:
        bare = quote.strip("“”\"")
        prose = f"“{bare}”"
    else:
        lines = [line for line in content.splitlines() if not timestamp_line(line)]
        sentences = _source_sentences(" ".join(lines))
        count = 1
        if sentences and len(sentences[0].split()) < _HOOK_SHORT_SENTENCE_WORDS:
            count = 2
        for _ in range(_HOOK_EXTRA_SENTENCES):
            if count >= len(sentences) or not _opening_is_taken_back(sentences, count):
                break
            count += 1
        hook = sentences[:count]
        if hook and not any(_is_framed_sentence(sentence) for sentence in hook) and _source_is_hypothetical(
                content, brief):
            framed = next((index for index, sentence in enumerate(sentences) if _is_framed_sentence(sentence)), None)
            if framed is not None:
                # The framing travels with the opening; one that comes late stands alone.
                hook = sentences[:framed + 1] if framed < count + _HOOK_EXTRA_SENTENCES else [sentences[framed]]
        words = " ".join(hook).split()
        # Unpunctuated text (a caption transcript) is one "sentence".
        prose = " ".join(words[:_HOOK_MAX_WORDS])
    if not prose.strip("“”"):
        return ""
    line = " ".join(dict.fromkeys(
        tag if tag.startswith("#") else f"#{tag}"
        for tag in (re.sub(r"\s+", "", str(item or "")) for item in hashtags or []) if tag.strip("#")
    ))
    return f"{prose}\n\n{line}" if line else prose


def description_refusal(gate: dict[str, Any] | None) -> str:
    """The code of the first reason a gate result refuses the description; "" when it does not.

    Reasons are the gate's errors on the description (a rule, or the model
    review's verdict), its critical quality findings on it, and the
    description rows of its accuracy section that still stand.
    """

    gate = gate if isinstance(gate, dict) else {}
    quality = gate.get("final_seo_quality") if isinstance(gate.get("final_seo_quality"), dict) else {}
    for item in [*(gate.get("issues") or []), *(quality.get("critical_issues") or [])]:
        if isinstance(item, dict) and item.get("field") == "description" and item.get("severity", "error") == "error":
            return str(item.get("code") or "description_refused")
    sections = gate.get("sections") if isinstance(gate.get("sections"), dict) else {}
    accuracy = sections.get("accuracy") if isinstance(sections.get("accuracy"), dict) else {}
    for row in accuracy.get("rejected") or []:
        if isinstance(row, dict) and row.get("kind") == "description" and not row.get("replaced"):
            return str(row.get("code") or "description_refused")
    return ""


def _is_framed_sentence(sentence: str) -> bool:
    """Whether a sentence itself says the scenario is imagined.

    A plain "If your stream drops, restart OBS" is an instruction: an opening
    "if" counts only with could, would or might in the same sentence.
    """

    if not _HYPOTHETICAL_OPENER.match(sentence):
        return False
    return not re.match(r"(?i)^\W*if\b", sentence) or bool(_CONDITIONAL_VERB.search(sentence))


def _framed_sentence(content: str) -> str:
    """The creator's first sentence that itself says the scenario is imagined, or ""."""

    return next((sentence for sentence in _source_sentences(content) if _is_framed_sentence(sentence)), "")


def _source_is_hypothetical(content: str, brief: dict[str, Any] | None) -> bool:
    """Whether the source describes an imagined scenario.

    analysis.source_fidelity decides when it is installed (GATE_V3_PLAN 3.1).
    Without it, the creator's own framing words decide.
    """

    try:
        from win_engine.analysis.source_fidelity import source_is_hypothetical

        return bool(source_is_hypothetical(content, brief))
    except Exception as exc:  # the module is absent or failed: fall back to the plain reading below
        _log_source_rule_failure("source_is_hypothetical", exc)
    # The premise opens the video ("What if...", "Imagine...") or the creator
    # says so in the brief. "Imagine how much time you'd save" in the middle of
    # a tutorial does not make the tutorial imaginary.
    stated = " ".join(str((brief or {}).get(field) or "") for field in ("claim_restrictions", "unique_angle"))
    opening = _source_sentences(content)[:1]
    return bool(_HYPOTHETICAL_SOURCE.search(stated) or (opening and _is_framed_sentence(opening[0])))


def _title_fidelity_issues(title: str, content: str, brief: dict[str, Any] | None) -> list[str]:
    """source_fidelity's issue codes for a title; none when that check is not installed or fails."""

    try:
        from win_engine.analysis.source_fidelity import fidelity_issues

        return [str(code) for code in fidelity_issues(title, script=content, brief=brief, kind="title") or []]
    except Exception as exc:
        _log_source_rule_failure("fidelity_issues", exc)
        return []


def _title_words(title: str) -> tuple[str, ...]:
    return tuple(unicode_words(title, min_length=1))


def _source_faithful_titles(variants: list[str], content: str, brief: dict[str, Any] | None) -> list[str]:
    """Fallback titles that do not state an imagined scenario as fact. Never empty when given a title.

    A title the source check rejects is dropped while another remains. For an
    imagined scenario the creator's own framed sentence leads, in their casing
    ("If every human vanished, New York's subway could start flooding"), and
    only variants that keep the framing follow it. With no framed sentence to
    use, the title is marked as imagined rather than left as a flat statement.
    """

    titles = [str(title).strip() for title in variants if str(title or "").strip()]
    if not titles:
        return titles
    clean = [title for title in titles if not _title_fidelity_issues(title, content, brief)]
    if not _source_is_hypothetical(content, brief):
        return clean or titles[:1]
    framed = [title for title in clean if _HYPOTHETICAL_FRAMING.search(title)]
    sentence = _framed_sentence(content)
    lead = _uncut_title(sentence) if sentence else ""
    if lead and not _title_fidelity_issues(lead, content, brief):
        seen = {_title_words(lead)}
        kept = [lead]
        for title in framed:
            if _title_words(title) not in seen:
                seen.add(_title_words(title))
                kept.append(title)
        return kept
    if framed:
        return framed
    marked = _uncut_title(f"Imagine: {(clean or titles)[0]}")
    return [marked]


def source_only_fallbacks(
    primary_topic: str,
    keyword_signals: list[dict[str, Any]] | None,
    generation_brief: dict[str, Any] | None,
    creator_brief: dict[str, Any] | None,
) -> list[dict[str, Any]]:
    """The two local packages this stage falls back to, richest first, for a later stage to do the same.

    The content-specific package (its titles are spans of the creator's own
    words) and then the minimal source-only one. No provider request is made.
    The final gate in seo_generator uses their titles when the model review
    rejects every generated title.
    """

    packages: list[dict[str, Any]] = []
    for build in (
        lambda: _content_specific_fallback(primary_topic, list(keyword_signals or []), generation_brief or creator_brief),
        lambda: _safe_minimal_package(primary_topic, creator_brief),
    ):
        try:
            packages.append(build())
        except Exception as exc:  # a fallback that cannot be built is skipped, never raised
            logger.warning("A source-only fallback package could not be built: %s", type(exc).__name__)
    return packages


def _safe_minimal_package(primary_topic: str, creator_brief: dict[str, Any] | None = None) -> dict[str, Any]:
    """Last-resort source-only package used when a richer fallback is RED.

    It intentionally leaves tags empty rather than smuggling in broad or
    research-only phrases. This is a conservative package, not a claim that a
    sparse source has strong search demand.
    """

    brief = creator_brief or {}
    content = str(brief.get("content") or primary_topic or "").strip()
    quote = str(brief.get("exact_quote") or brief.get("on_screen_text") or "").strip() or source_quote(content, brief)
    is_shorts = is_short_content(content or primary_topic, brief)
    if quote:
        # The quote, whole or its complete punchline, is the title: never a
        # brief phrase, never cut with "…", never "#shorts" (YouTube finds a
        # Short by its format; the description carries the hashtag).
        title = _fallback_quote_title(quote, _feeling_emoji(quote) if is_shorts else "")
        # The viewer gets the quote, never a note on how the description was
        # assembled ("built only from the words supplied..."). A Short's viewers
        # are watching the scene, so only a long video's description names it.
        scene = "" if is_shorts else _fallback_visual_sentence(str(brief.get("visual_requirements") or ""))
        description = "\n\n".join(part for part in (f"“{quote}”", scene) if part)
    else:
        body = re.sub(r"\s+", " ", primary_topic or content).strip(" .") or "The Video Topic"
        # The whole script as one paragraph ran past YouTube's 5,000-character
        # limit; the creator's sentences are bounded as the richer fallback's are.
        description = _fallback_description(content) or body.rstrip(".") + "."
        title = _source_faithful_titles([_uncut_title(body)], content or body, brief)[0]
    return {
        "title": title,
        "variants": [title],
        "description": description,
        "tags": [],
        "hashtags": focused_short_hashtags([], quote=quote) if is_shorts else [],
    }


def _content_specific_fallback(
    primary_topic: str,
    keyword_signals: list[dict[str, Any]],
    creator_brief: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Honest, content-specific package used only when Gemini is unavailable."""
    brief = creator_brief or {}
    topic = (primary_topic or "the video topic").strip()
    # Titles need a compact phrase so distinct mechanisms remain readable and
    # do not collapse into near-duplicates after the upload-length limit is
    # applied.  Keep the full ``topic`` for descriptions/tags.
    title_topic = " ".join(topic.split()[:5]) or "the video topic"
    content = str(brief.get("content") or "").strip()
    quote = str(brief.get("exact_quote") or "").strip() or source_quote(content, brief)
    seo_targets = [
        re.sub(r"\s+", " ", str(item or "")).strip(" .:-")
        for item in brief.get("seo_research_targets") or []
        if str(item or "").strip() and not has_unsupported_instructional_framing(item)
    ][:8]
    is_shorts = is_short_content(content or topic, brief)
    promise = str(brief.get("viewer_promise") or "").strip()
    video_format = str(brief.get("video_format") or "").strip().casefold()

    if quote:
        # The quote, whole or its complete punchline, is the title; a brief or
        # research phrase is not ("Deep emotional resonance relatable truth
        # and life"). No "#shorts" in the title: YouTube finds a Short by its
        # format, and the description carries the hashtag.
        variants = [_fallback_quote_title(quote, _feeling_emoji(quote) if is_shorts else "")]
        # A Short's description speaks to viewers who are watching the scene;
        # describing it there is a production note.
        visual_line = "" if is_shorts else _fallback_visual_sentence(str(brief.get("visual_requirements") or ""))
        # A second line only when the creator wrote one about this quote:
        # "A reflective moment about {keywords}" read like a template.
        reflective_line = _supported_reflection_line(brief, quote)
        description = "\n\n".join(part for part in (f"“{quote}”", visual_line, reflective_line) if part)
    else:
        instructional = not source_requires_noninstructional_framing(content or topic, brief)
        title_topic = _fallback_title_topic(topic, content, video_format, instructional)
        comparison_mode = video_format == "comparison" or (
            " while " in f" {content.casefold()} " and len(re.findall(r"\b[A-Z][A-Z0-9]{1,}\b", content)) >= 2
        )
        if comparison_mode:
            variants = [_uncut_title(f"{title_topic}: What's the Difference?")]
        else:
            variants = _fallback_topic_variants(title_topic, "", instructional)
            # Additional readable alternatives, each a contiguous source span.
            # A story's opening clause is not a title, so narratives keep one.
            entity = _named_entity(strip_lead_in(content)) if instructional else ""
            extra_bodies = [
                _trim_title_span(_original_case_span(content, source_lead_phrase(content))),
                f"{entity} Review" if entity and video_format == "review" else "",
                _trim_title_span(seo_targets[0]) if seo_targets else "",
            ] if instructional else []
            for body in extra_bodies:
                if not body or len(variants) >= 3:
                    continue
                candidate = _uncut_title(body[:1].upper() + body[1:])
                if all(candidate.casefold() != existing.casefold() for existing in variants):
                    variants.append(candidate)
        # An imagined scenario keeps its "what if" in the title; see above.
        variants = _source_faithful_titles(variants, content or topic, brief)
        description = _fallback_description(content or topic, promise)

    signals = [str(item.get("keyword") or "") for item in keyword_signals or []]
    if quote:
        # A quote video's tags come from its quote or the feeling it names
        # ("unspoken love"), not from the footage the script describes
        # ("vehicles pass", "daytime flight window").
        def stems(text: str) -> set[str]:
            return {word[:4] for word in unicode_words(text) if len(word) > 3 and word not in _GRAMMAR_WORDS}

        signals = [signal for signal in signals if stems(signal) & stems(quote) or feeling_words(signal)]
    # The first words of the brief's prose ("deep emotional resonance,
    # relatable truth, and") were offered as tags; they are not searches.
    # Tags are cleaned as the writer's are: natural phrases of 30 characters
    # at most, no fragment lifted from the creator's notes ("screen why").
    # A long how-to topic offers its opening phrase ("how to set up obs
    # studio"), and any source the name it carries ("obs studio"); the first
    # words of a statement ("manual coffee grinder needs") are no search.
    candidates = [
        topic, _trim_title_span(topic, MAX_TAG_CHARS) if topic.casefold().startswith("how to ") else "",
        "" if quote else _named_entity(strip_lead_in(content)),
        *(seo_targets if quote else []), *signals,
    ]
    tags = [
        tag for tag in clean_tags(candidates, short=is_shorts)
        if not (quote and has_unsupported_instructional_framing(tag))
    ]

    if quote and is_shorts:
        # #quotes, the hashtag of the feeling the quote names, then #shorts;
        # "#DeepThoughts #Solitude" for any quote with "silence" in it named
        # a theme no one chose.
        hashtags = focused_short_hashtags([], quote=quote)
    else:
        # A readable label of three words at most, never the topic's first
        # three words ("#TcpEstablishesA", "#SheKeptChecking").
        hashtags = [hashtag_from_phrase(topic)]
        if not quote:
            hashtags.append(_visual_hashtag(str(brief.get("visual_requirements") or "")))
        hashtags = list(dict.fromkeys(item for item in hashtags if item))
        if is_shorts:
            # YouTube shows the first three hashtags by the title, so the ones
            # that name the video lead and #shorts closes the list.
            hashtags = [*[item for item in hashtags if item.casefold() != "#shorts"][:2], "#shorts"]
    hashtags = list(dict.fromkeys(item for item in hashtags if item))[:3]
    # A keyword signal is offered only as the creator wrote it: word pairs
    # joined across a sentence break or a dropped word ("rain. On-screen" gave
    # "rain screen", "window of the train" gave "window train") are not
    # phrases anyone wrote or searches.
    joined = {signal.strip().lower() for signal in signals if not _is_source_span(signal, content or topic)}
    joined -= {value.strip().lower() for value in (topic, *seo_targets)}

    return {
        "title": variants[0],
        "variants": variants,
        "description": description,
        "tags": [tag for tag in tags[:8] if tag not in joined],
        "hashtags": hashtags,
    }
