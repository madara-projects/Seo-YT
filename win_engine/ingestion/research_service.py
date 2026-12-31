from __future__ import annotations

import inspect
import logging
import json
import re
import threading
from contextlib import contextmanager
from datetime import datetime, timezone
from hashlib import sha256
from typing import Any, Iterator

from win_engine.analysis.creator_brief import CHANNEL_FIELDS, brief_channel
from win_engine.analysis.entity_extractor import extract_entity_signals
from win_engine.analysis.generation_quality import is_short_content
from win_engine.analysis.keyword_extractor import extract_keyword_signals
from win_engine.analysis.research_insights import build_research_decision
from win_engine.analysis.semantic_research import analyze_script_semantics, refine_research_semantics, quote_is_the_content, usable_research_topic
from win_engine.analysis.source_relevance import quote_result_support, semantic_subject, subject_terms
from win_engine.analysis.quote_research_screen import screen_quote_results
from win_engine.analysis.keyword_research import build_keyword_research, demand_seed_phrases
from win_engine.analysis.numbers import optional_number
from win_engine.analysis.search_opportunities import discover_search_opportunities
from win_engine.analysis.source_cues import is_short_duration
from win_engine.analysis.research_planner import brief_research_text, plan_research_queries
from win_engine.analysis.strategy_layer import build_upload_timing
from win_engine.analysis.text_tokens import unicode_words
from win_engine.analysis.thumbnail_intelligence import analyze_thumbnails
from win_engine.analysis.transliteration import has_tamil, phonetic_keys, phonetic_match
from win_engine.core.config import Settings
from win_engine.core.iso_duration import duration_seconds
from win_engine.feedback.history_store import HistoryStore
from win_engine.feedback.quota_ledger import quota_warnings
from win_engine.ingestion.cache import shared_cache
from win_engine.ingestion.search_suggest import SearchSuggestClient
from win_engine.ingestion.youtube_client import YouTubeClient, youtube_language_code, youtube_region_code
from win_engine.scoring.outlier_engine import score_outliers


logger = logging.getLogger(__name__)

# Words that say nothing about a result's topic. Three-letter words are query
# terms, so the common function words among them are listed too.
_GENERIC_QUERY_TERMS = frozenset({
    "about", "after", "all", "and", "any", "are", "before", "but", "can", "could", "did", "don't", "for",
    "from", "had", "has", "have", "her", "him", "his", "how", "its", "just", "not", "our", "she", "the",
    "too", "was", "who", "why", "yet", "you",
    "quote", "quotes", "reflective", "short", "shorts", "someone", "their", "there", "these", "this", "video",
    "what", "when", "where", "which", "with", "would", "youtube",
})
_MAX_REFINEMENT_QUERIES = 2
# A Short gets the primary search and the two best others, refinement
# included: search.list has its own bucket of 100 calls a day per project.
_SHORT_MAX_SEARCHES = 3
# YouTube's videoDuration bands meet at 4 and 20 minutes. A length this close
# to an edge has rivals in both bands, and one search can ask for only one.
_BAND_EDGES_SECONDS = (4 * 60, 20 * 60)
_BAND_EDGE_MARGIN_SECONDS = 3 * 60
_UNKNOWN_TIME = datetime.min.replace(tzinfo=timezone.utc)
_NO_TOPIC_WARNING = (
    "No usable research topic survived semantic validation. Review the supplied topic before relying on "
    "this package's SEO research."
)
_WRITER_RESERVE_WARNING = (
    "Semantic research stopped before a usable Gemini answer: this request's remaining calls were left to the "
    "writer, so the searches came from the brief's own words."
)
# One YouTube search in flight per cache key in this process. Routes build a
# service per request, so the registry lives here: each entry is the key's own
# lock and how many requests hold or wait for it, dropped with the last one.
_FLIGHTS: dict[str, tuple[threading.Lock, int]] = {}
_FLIGHTS_LOCK = threading.Lock()


@contextmanager
def _single_flight(key: str) -> Iterator[None]:
    """Hold ``key``'s own lock for the block; the registry lock is held only to find it.

    Two identical requests that miss the cache at once used to each pay for
    the same search. The second now waits for the first and reads its answer.
    """

    with _FLIGHTS_LOCK:
        lock, holders = _FLIGHTS.get(key) or (threading.Lock(), 0)
        _FLIGHTS[key] = (lock, holders + 1)
    try:
        with lock:
            yield
    finally:
        with _FLIGHTS_LOCK:
            lock, holders = _FLIGHTS[key]
            if holders > 1:
                _FLIGHTS[key] = (lock, holders - 1)
            else:
                del _FLIGHTS[key]


def _search_duration(short_form: bool, creator_brief: dict[str, Any] | None) -> str | None:
    """YouTube's videoDuration band for this video's searches, or None for every length.

    The bands are "short" (under 4 minutes), "medium" (4 to 20) and "long"
    (over 20), one a search. A Short searches short videos. A long-form video
    searches every length, since a band would drop its rivals on the other
    side of an edge (a tutorial of unknown length against 25-60 minute ones),
    unless its creator stated a length more than three minutes inside the
    medium or long band. A length read out of the script is not stated.
    """

    if short_form:
        return "short"
    brief = creator_brief or {}
    source = ((brief.get("field_provenance") or {}).get("duration_seconds") or {}).get("source")
    # A number read out of the script ("for 90 seconds") is not the video's length.
    seconds = optional_number(brief.get("duration_seconds")) if source in (None, "creator_supplied") else None
    if seconds is None or any(abs(seconds - edge) <= _BAND_EDGE_MARGIN_SECONDS for edge in _BAND_EDGES_SECONDS):
        return None
    return "long" if seconds > 20 * 60 else "medium" if seconds > 4 * 60 else None


def _words(value: object) -> list[str]:
    # One apostrophe, so "don’t" is the generic "don't" and titles match either spelling.
    return unicode_words(str(value or "").replace("’", "'"))


def _captured_at(row: dict[str, object]) -> datetime:
    """When YouTube reported the row's statistics, or the earliest time when unknown."""

    try:
        value = datetime.fromisoformat(str(row.get("captured_at") or ""))
    except ValueError:
        return _UNKNOWN_TIME
    return value if value.tzinfo else value.replace(tzinfo=timezone.utc)


def _ranked(results: list[dict[str, object]]) -> list[dict[str, object]]:
    """Rows with an outlier score; a row without the statistics for one is not ranked."""

    return [row for row in results if row.get("outlier_score") is not None]


def _research_warnings(
    attempts: list[dict[str, object]], research_queries: list[dict[str, str]], settings: Settings,
) -> list[str]:
    # The client keeps only its latest call's warning, so a failed first query
    # followed by a good one used to leave the run looking clean.
    warnings = list(dict.fromkeys(str(item["warning"]) for item in attempts if item.get("warning")))
    if not research_queries:
        warnings.append(_NO_TOPIC_WARNING)
    # A key near its configured daily limit: said, never blocked.
    warnings.extend(quota_warnings(settings))
    return warnings


def _timing_takes_owned_history_flag() -> bool:
    """Whether build_upload_timing accepts ``owned_history_applicable`` (GATE_V3_PLAN 3.6).

    Asked of the function itself, each call: a build without the keyword, or a
    test double with a fixed signature, is still called the way it expects.
    """

    try:
        parameters = inspect.signature(build_upload_timing).parameters.values()
    except (TypeError, ValueError):
        return False
    return any(
        item.name == "owned_history_applicable" or item.kind is inspect.Parameter.VAR_KEYWORD
        for item in parameters
    )


def upload_timing_for_channel(
    youtube_results: list[dict[str, Any]],
    *,
    region: str,
    creator_brief: dict[str, Any] | None,
    short_form: bool,
    timezone_name: str | None,
    history: HistoryStore | None,
) -> dict[str, Any]:
    """Upload timing from the right channel's evidence.

    The stored analytics and upload history are the connected channel's. A
    package for another channel gets neither: yesterday five science-channel
    packages were each told "Wednesday 10 PM-12 AM, personalized, based on 50
    owned videos", which were the quotes channel's videos.
    """

    other_channel = brief_channel(creator_brief)["channel_scope"] == "other"
    owned_performance = {} if other_channel or history is None else history.owned_performance_summary()
    options: dict[str, Any] = {}
    if _timing_takes_owned_history_flag():
        options["owned_history_applicable"] = not other_channel
    return build_upload_timing(
        youtube_results,
        region=region,
        channel_analytics=owned_performance.get("latest_sync") or {},
        historical_videos=owned_performance.get("videos") or [],
        video_format=str((creator_brief or {}).get("video_format") or ""),
        short_form=short_form,
        strategy=str((creator_brief or {}).get("title_style") or "balanced"),
        timezone_name=timezone_name,
        **options,
    )


class ResearchService:
    """Coordinates external data lookups for SEO research."""

    def __init__(self, settings: Settings) -> None:
        self._settings = settings
        self._cache = shared_cache(
            ttl_seconds=settings.cache_ttl_evergreen_seconds,
            redis_url=settings.redis_url,
            key_prefix=settings.redis_key_prefix,
        )
        self._youtube = YouTubeClient(
            settings.youtube_api_key_pool, settings.request_timeout_seconds, database_path=settings.database_path,
        )
        self._history = HistoryStore(settings.database_path)
        self._suggest = SearchSuggestClient(
            enabled=settings.search_suggest_enabled,
            timeout_seconds=settings.search_suggest_timeout_seconds,
            max_queries=settings.search_suggest_max_queries,
            cache=self._cache,
        )

    def gather(
        self,
        script: str,
        region: str = "global",
        primary_language: str = "english",
        creator_brief: dict[str, Any] | None = None,
        *,
        results_only: bool = False,
    ) -> dict[str, object]:
        """Research the public YouTube landscape for a script.

        ``results_only`` returns the scored public results and their query record
        and nothing else: no Gemini call, suggestion lookup or keyword research.
        Demand research reads only the results, yet paid for the rest every run.
        """

        run_started = datetime.now(timezone.utc)
        # Without a semantic analysis the planner works from the creator brief,
        # as it does whenever Gemini is unavailable.
        semantic_analysis = {} if results_only else self._cached_semantics(script, creator_brief)
        short_form = is_short_content(script, creator_brief)
        max_searches = self._settings.youtube_max_research_queries
        if short_form:
            max_searches = min(max_searches, _SHORT_MAX_SEARCHES)
        research_queries = plan_research_queries(
            script=script,
            creator_brief=creator_brief,
            semantic_analysis=semantic_analysis,
            region=region,
            primary_language=primary_language,
            max_queries=max_searches,
        )
        if short_form:
            research_queries = research_queries[:max_searches]
        query = research_queries[0]["query"] if research_queries else script[:120]
        # Reported only: each query is cached for its own policy.
        cache_policy, _ = self._select_cache_policy(query)
        # A Short's searches ask YouTube for short videos: its page of long
        # videos used to be fetched and mostly dropped. See _search_duration.
        search = {"region": region, "primary_language": primary_language,
                  "video_duration": _search_duration(short_form, creator_brief)}

        youtube_results, query_diagnostics = self._search_research_queries(research_queries, **search)
        attempts = list(query_diagnostics["query_attempts"])
        source_brief = {"content": script, **(creator_brief or {})}
        quote_mode = quote_is_the_content(script, source_brief)
        youtube_results = self._filter_relevant_results(youtube_results, source_brief, primary_subject=semantic_subject(semantic_analysis))
        query_diagnostics["youtube_results_relevant"] = len(youtube_results)

        scored_results = score_outliers(youtube_results)
        if results_only:
            self._record_fresh_snapshots(scored_results, run_started)
            return {
                "youtube_results": scored_results,
                "top_opportunities": _ranked(scored_results)[:3],
                "research_queries": research_queries,
                "research_diagnostics": query_diagnostics,
                "research_warnings": _research_warnings(attempts, research_queries, self._settings),
                "cache_policy": cache_policy,
                "youtube_runtime": self._youtube.runtime_state(),
            }
        top_opportunities = _ranked(scored_results)[:3]
        research_text = brief_research_text(script, creator_brief)
        keyword_signals = extract_keyword_signals(research_text, scored_results)
        entity_signals = extract_entity_signals(research_text, scored_results)
        search_opportunities = {} if quote_mode else discover_search_opportunities(
            script=script,
            semantic=semantic_analysis,
            youtube_results=scored_results,
            creator_brief=creator_brief,
        )
        keyword_research = build_keyword_research(
            script=script,
            semantic=semantic_analysis,
            youtube_results=scored_results,
            research_queries=research_queries,
            entity_signals=entity_signals,
            creator_brief=creator_brief,
            search_opportunities=search_opportunities,
            query_diagnostics=query_diagnostics,
        )
        # Research gets one extra bounded pass; writer retries cannot invent
        # stronger evidence for weak tags. Extra queries are explicitly capped.
        strong = [row for row in keyword_research.get("candidates", [])
                  if row.get("keyword_relevance_score", 0) >= 90 and row.get("evidence_count", 0) > 0]
        # A Short's refinement spends only what its three searches leave.
        max_extra = (min(_MAX_REFINEMENT_QUERIES, max_searches - len(research_queries)) if short_form
                     else _MAX_REFINEMENT_QUERIES)
        if len(strong) < 3 and research_queries and max_extra > 0:
            refinement = refine_research_semantics(script, creator_brief or {}, research_queries)
            proposed = plan_research_queries(script=script, creator_brief=creator_brief,
                semantic_analysis=refinement, region=region, primary_language=primary_language,
                max_queries=5) if refinement else []
            previous = {item["query"].casefold() for item in research_queries}
            # The relevance filter's own terms: "grief quotes for her" is the
            # search "grief quotes" again and is not paid for twice.
            previous_terms = [self._query_terms(item["query"]) for item in research_queries]
            extra_queries = []
            for item in proposed:
                terms = self._query_terms(item["query"])
                if (item["query"].casefold() not in previous and 0 < len(terms) <= 3
                    and terms not in previous_terms):
                    extra_queries.append(item)
                    previous_terms.append(terms)
                if len(extra_queries) == max_extra:
                    break
            if extra_queries:
                extra_results, extra_diagnostics = self._search_research_queries(extra_queries, **search)
                attempts.extend(extra_diagnostics["query_attempts"])
                # A video found again keeps the queries of both passes; the
                # refinement row used to replace the first-pass row outright.
                merged = {str(row.get("video_id")): row for row in scored_results}
                for row in extra_results:
                    key = str(row.get("video_id"))
                    merged[key] = self._merge_rows(merged[key], row) if key in merged else row
                scored_results = score_outliers(self._filter_relevant_results(list(merged.values()), source_brief, primary_subject=semantic_subject(semantic_analysis)))
                # Counted over the results the gap analysis compares them with.
                keyword_signals = extract_keyword_signals(research_text, scored_results)
                entity_signals = extract_entity_signals(research_text, scored_results)
                research_queries.extend(extra_queries)
                for field in ("secondary_topics", "search_intents", "concept_evidence", "keyword_clusters"):
                    semantic_analysis[field] = [*(semantic_analysis.get(field) or []), *(refinement.get(field) or [])]
                if refinement.get("primary_topic"):
                    semantic_analysis["secondary_topics"].append(refinement["primary_topic"])
                query_diagnostics["refinement"] = {"queries": extra_queries, "diagnostics": extra_diagnostics,
                    "maximum_extra_queries": max_extra}
                top_opportunities = _ranked(scored_results)[:3]
                keyword_research = build_keyword_research(script=script, semantic=semantic_analysis,
                    youtube_results=scored_results, research_queries=research_queries, entity_signals=entity_signals,
                    creator_brief=creator_brief, search_opportunities=search_opportunities,
                    query_diagnostics=query_diagnostics)
        if quote_mode:
            quote_text = str(source_brief.get("exact_quote") or source_brief.get("on_screen_text") or script)
            material = json.dumps([quote_text, [{k: row.get(k) for k in ("video_id", "title", "description")} for row in scored_results]], sort_keys=True)
            screen_key = "quote-source-screen-v2:" + sha256(material.encode()).hexdigest()
            cached_screen = self._cache.get(screen_key)
            if isinstance(cached_screen, dict) and cached_screen.get("status") == "screened":
                scored_results, screen_status = cached_screen["rows"], "screened"
            else:
                scored_results, screen_status = screen_quote_results(quote_text, scored_results)
                if screen_status == "screened":
                    self._cache.set(screen_key, {"rows": scored_results, "status": screen_status}, ttl_seconds=86400)
            query_diagnostics["source_alignment_screen"] = screen_status
            query_diagnostics["youtube_results_relevant"] = len(scored_results)
            top_opportunities = _ranked(scored_results)[:3]
            keyword_signals = extract_keyword_signals(research_text, scored_results)
            entity_signals = extract_entity_signals(research_text, scored_results)
            keyword_research = build_keyword_research(script=script, semantic=semantic_analysis,
                youtube_results=scored_results, research_queries=research_queries, entity_signals=entity_signals,
                creator_brief=creator_brief, search_opportunities={}, query_diagnostics=query_diagnostics)
        self._record_fresh_snapshots(scored_results, run_started)
        # Demand pass: check the strongest source-grounded concepts against
        # what viewers actually type, then rebuild the research with that
        # evidence. Fails soft — without suggestions the research is unchanged.
        seeds = demand_seed_phrases(keyword_research, semantic_analysis, creator_brief)
        search_demand = self._suggest.fetch(seeds, language=primary_language, region=region)
        if search_demand.get("suggestions"):
            keyword_research = build_keyword_research(
                script=script, semantic=semantic_analysis, youtube_results=scored_results,
                research_queries=research_queries, entity_signals=entity_signals,
                creator_brief=creator_brief, search_opportunities=search_opportunities,
                query_diagnostics=query_diagnostics, search_demand=search_demand,
            )
        else:
            keyword_research["search_demand"] = {
                **(keyword_research.get("search_demand") or {}),
                "status": search_demand.get("status"),
                "queries": search_demand.get("queries") or [],
            }
        if quote_mode:
            # Raw sliding word pairs are not search concepts ("hurt it's",
            # "cut will"). Show the source-grounded candidate pool instead.
            keyword_signals = [{"keyword": row["keyword"], "mentions": int(row.get("evidence_count") or 0),
                "strength": "observed" if row.get("evidence_count") else "source-only",
                "provenance": "source_grounded_candidate"}
                for row in (keyword_research.get("candidates") or [])[:10]]
        upload_timing = upload_timing_for_channel(
            scored_results,
            region=region,
            creator_brief=creator_brief,
            short_form=is_short_content(script, creator_brief),
            timezone_name=self._settings.creator_timezone,
            history=self._history,
        )
        thumbnail_intelligence = analyze_thumbnails(scored_results)
        runtime_state = self._youtube.runtime_state()
        research_warnings = _research_warnings(attempts, research_queries, self._settings)
        if research_queries and not scored_results:
            research_warnings.append("No sampled videos passed source relevance checks; this package has no comparable public-result evidence.")
        if quote_mode and query_diagnostics.get("source_alignment_screen") in {"unavailable", "invalid_response"}:
            research_warnings.append("Quote source-alignment screening was unavailable; unverified public results were excluded from the evidence.")
        if semantic_analysis.get("fallback_reason") == "gemini_writer_reserve":
            research_warnings.append(_WRITER_RESERVE_WARNING)

        logger.info(
            "Research gathered: youtube=%s",
            len(scored_results),
        )

        return {
            "youtube_results": scored_results,
            "top_opportunities": top_opportunities,
            "keyword_signals": keyword_signals,
            "semantic_analysis": semantic_analysis,
            "keyword_research": keyword_research,
            "entity_signals": entity_signals,
            "upload_timing": upload_timing,
            "thumbnail_intelligence": thumbnail_intelligence,
            "research_queries": research_queries,
            "research_diagnostics": query_diagnostics,
            "research_decision": build_research_decision(creator_brief, scored_results),
            "research_warnings": research_warnings,
            "cache_policy": cache_policy,
            "youtube_runtime": runtime_state,
            "history_store": self._history,
        }

    def _search_research_queries(
        self,
        research_queries: list[dict[str, str]],
        *,
        region: str = "global",
        primary_language: str = "english",
        video_duration: str | None = None,
    ) -> tuple[list[dict[str, object]], dict[str, object]]:
        """Search each planned angle and de-duplicate videos across the result set.

        Each search is one search.list call for a page of YOUTUBE_MAX_RESULTS
        results, the same call whatever the page size, plus one videos.list and
        one channels.list call (1 unit each) for the page's statistics.
        ``video_duration`` is YouTube's length band (see _search_duration).
        """

        max_results = self._settings.youtube_max_results
        locale = {
            "region_code": youtube_region_code(region),
            "relevance_language": youtube_language_code(primary_language),
        }
        merged: dict[str, dict[str, object]] = {}
        attempts: list[dict[str, object]] = []
        for item in research_queries:
            query = item["query"]
            query_type = item["type"]
            attempt: dict[str, object] = {"type": query_type, "query": query, "warning": None}
            attempts.append(attempt)
            if not self._query_terms(query):
                # No word of this query can anchor a result, so the relevance
                # filter would drop everything a search, one of the day's few, returned.
                attempt.update({"cache": "skipped", "result_count": 0, "status": "skipped"})
                continue
            # The page size and the length filter are part of the key: a page of
            # 5 videos of any length is not the answer to a page of 25 short ones.
            cache_input = "|".join([
                query.casefold(), str(max_results), video_duration or "", *(value or "" for value in locale.values()),
            ])
            digest = sha256(cache_input.encode("utf-8")).hexdigest()[:20]
            # The key is the search alone, so every later run finds it, and the
            # query's own policy sets how long it is kept.
            answer_key, page_key = f"yt:{digest}", f"yt:page:{digest}"
            ttl_seconds = self._select_cache_policy(query)[1]
            # The lookup and its caching run one request at a time per key, so
            # a second identical request waits for the first's answer.
            with _single_flight(digest):
                entry = self._cache.get(answer_key)  # {"rows": [...]}, an empty answer included
                page = None if entry else self._cache.get(page_key)
                if entry:
                    results, status = entry["rows"], "success"
                else:
                    # A page kept after a failed statistics lookup costs only the
                    # two 1-unit lookups again, not another search.
                    results = (
                        self._youtube.attach_statistics(page["rows"]) if page
                        else self._youtube.search_videos(
                            query, max_results, video_duration=video_duration, **locale,
                        ) or []
                    )
                    attempt["warning"] = self._youtube.runtime_state().get("warning")
                    # A key rotation's note is no failure: the next key answered, an empty page included.
                    failed = bool(attempt["warning"]) and not str(attempt["warning"]).endswith("switched to next key.")
                    complete = [row for row in results if row.get("captured_at")]
                    status = (
                        "failed" if failed and not results
                        else "partial" if len(complete) < len(results)
                        else "success"
                    )
                    # Only a complete answer is cached as one, an empty answer
                    # included so the query is not paid for again. A partial page
                    # used to be cached as its complete rows alone, so the next run
                    # reported success and never asked for the missing statistics.
                    # Its page is kept instead: the next run repeats only the
                    # 1-unit statistics lookups and stays partial until they answer.
                    if status == "success":
                        self._cache.set(answer_key, {"rows": results}, ttl_seconds=ttl_seconds)
                    elif results and not page:
                        self._cache.set(page_key, {"rows": results}, ttl_seconds=ttl_seconds)
            attempt.update({
                "cache": "hit" if entry else "search_page" if page else "miss",
                "result_count": len(results),
                "status": status,
            })

            for result in results:
                video_id = str(result.get("video_id") or "")
                if not video_id:
                    continue
                row = {
                    **result,
                    "research_query": query,
                    "matched_queries": [query],
                    "matched_query_types": [query_type],
                    "matched_query_details": [{"query": query, "type": query_type}],
                }
                merged[video_id] = self._merge_rows(merged[video_id], row) if video_id in merged else row
        return list(merged.values()), {
            "queries_generated": len(research_queries),
            "queries_successful": sum(1 for item in attempts if item["status"] == "success"),
            "queries_partial": sum(1 for item in attempts if item["status"] == "partial"),
            "queries_failed": sum(1 for item in attempts if item["status"] == "failed"),
            "queries_skipped": sum(1 for item in attempts if item["status"] == "skipped"),
            "youtube_results_collected": sum(int(item["result_count"]) for item in attempts),
            "youtube_results_unique": len(merged),
            "page_size": max_results,
            "video_duration": video_duration,
            "query_attempts": attempts,
            "quota_policy": (
                "Queries are de-duplicated and bounded by YOUTUBE_MAX_RESEARCH_QUERIES, plus at most "
                f"{_MAX_REFINEMENT_QUERIES} refinement queries; a Short gets at most {_SHORT_MAX_SEARCHES} searches "
                "in all, refinement included. Each search is one search.list call for a page of at most "
                "YOUTUBE_MAX_RESULTS results (one call whatever the page size), of short videos for a Short and "
                "of any length for long form unless its stated length sits well inside YouTube's medium or long band, "
                "plus one videos.list and one channels.list call of 1 unit each for the page's statistics. "
                "Queries without a searchable word are skipped. Results with complete statistics are cached "
                "in Redis when configured, otherwise in this process's memory. A search with any result short of "
                "its statistics is kept as a page, so a later run repeats only the 1-unit statistics lookups."
            ),
        }

    @staticmethod
    def _merge_rows(existing: dict[str, object], incoming: dict[str, object]) -> dict[str, object]:
        """One row per video: the fresher statistics, and every query that found it."""

        fresher = _captured_at(incoming) > _captured_at(existing)
        row = {**existing, **incoming} if fresher else {**incoming, **existing}
        for field in ("matched_queries", "matched_query_types"):
            row[field] = list(dict.fromkeys([*(existing.get(field) or []), *(incoming.get(field) or [])]))
        details = [item for item in existing.get("matched_query_details") or [] if isinstance(item, dict)]
        known = {item.get("query") for item in details}
        row["matched_query_details"] = details + [
            item for item in incoming.get("matched_query_details") or []
            if isinstance(item, dict) and item.get("query") not in known
        ]
        return row

    @staticmethod
    def _query_terms(query: str) -> set[str]:
        """Words of a query that a relevant result has to echo.

        Words of any script count; an ASCII-only pattern dropped every result of
        a Tamil query. Three characters are enough for "god", "war" or "ps5". A
        word needs a letter: titles rarely repeat a year or a count ("2024"),
        and requiring one dropped relevant results.
        """

        return {
            word for word in _words(query)
            if len(word) >= 3 and word not in _GENERIC_QUERY_TERMS and any(char.isalpha() for char in word)
        }

    def _cached_semantics(self, script: str, brief: dict[str, Any] | None) -> dict[str, Any]:
        # Which channel the package is for changes nothing the model is asked
        # (see semantic_research._prompt_source), so it is not part of the key:
        # the same script for another channel reuses the answer already paid for.
        about_the_video = {key: value for key, value in (brief or {}).items() if key not in CHANNEL_FIELDS}
        material = json.dumps([script, about_the_video, self._settings.gemini_model], sort_keys=True, ensure_ascii=False)
        # v7: the prompt asks for up to 8 short search phrases about the central meaning instead of 4.
        key = "source-semantics-v7:" + sha256(material.encode()).hexdigest()
        with _single_flight(key):
            cached = self._cache.get(key)
            if (isinstance(cached, dict) and cached.get("source") == "gemini"
                and cached.get("concept_evidence_validated") is True
                and usable_research_topic(cached.get("primary_topic"))):
                return {**cached, "cache_status": "hit"}
            result = analyze_script_semantics(script, brief)
            if (result.get("source") == "gemini" and result.get("concept_evidence_validated") is True
                and usable_research_topic(result.get("primary_topic"))):
                self._cache.set(key, result, ttl_seconds=86400)
            return result

    @staticmethod
    def _filter_relevant_results(
        results: list[dict[str, object]], creator_brief: dict[str, Any] | None = None,
        *, primary_subject: str = "",
    ) -> list[dict[str, object]]:
        """Keep only results with a meaningful lexical anchor from their query.

        YouTube search can return broadly popular Shorts for sparse queries. Those
        rows must not influence scoring, tags, or generation unless their public
        title/description contains a non-generic query concept.
        """

        short_requested = bool(creator_brief) and is_short_content("", creator_brief)
        brief = creator_brief or {}
        source = str(brief.get("content") or "")
        quote = str(brief.get("exact_quote") or brief.get("on_screen_text") or source)
        quote_only = quote_is_the_content(source, brief)
        relevant: list[dict[str, object]] = []
        for result in results:
            source_anchors: set[str] = set()
            if quote_only:
                supported, source_anchors = quote_result_support(str(result.get("title") or ""), quote, primary_subject)
                if not supported:
                    continue
            if short_requested and is_short_duration(duration_seconds(result.get("duration"))) is False:
                continue
            public_words = set(_words(
                " ".join(str(result.get(field) or "") for field in ("title", "description", "channel_title"))
            ))
            public_roots = subject_terms(" ".join(public_words))
            # A Tamil word and its Latin spelling meet only through their sound.
            # The bridge stays between scripts: inside one script it would pair
            # unrelated words that share consonants, such as "chicken" and "skin".
            latin_keys = phonetic_keys([word for word in public_words if not has_tamil(word)])
            tamil_keys = phonetic_keys([word for word in public_words if has_tamil(word)])
            query_values = [
                str(item.get("query") or "")
                for item in (result.get("matched_query_details") or [])
                if isinstance(item, dict) and item.get("query")
            ] or [str(item) for item in (result.get("matched_queries") or []) if str(item).strip()]
            if not query_values:
                query_values = [str(result.get("research_query") or "")]
            matches: list[tuple[float, str, set[str], set[str]]] = []
            for query in query_values:
                query_tokens = ResearchService._query_terms(query)
                overlap = {
                    token for token in query_tokens
                    if token in public_words
                    or bool(subject_terms(token) & public_roots)
                    or phonetic_match(token, latin_keys if has_tamil(token) else tamil_keys)
                }
                required_matches = (
                    1 if len(query_tokens) == 1
                    else len(query_tokens) if len(query_tokens) == 2
                    else max(2, (len(query_tokens) * 2 + 2) // 3)
                )
                if query_tokens and len(overlap) >= required_matches:
                    matches.append((len(overlap) / len(query_tokens), query, query_tokens, overlap))
            if matches:
                _, matched_query, query_tokens, overlap = max(matches, key=lambda item: (item[0], len(item[3])))
                relevance_score = round(100 * len(overlap) / max(1, min(3, len(query_tokens))))
                if len(query_tokens) == 1:
                    # One broad word is useful discovery evidence, but an exact
                    # match is not enough to claim high-confidence relevance.
                    relevance_score = min(relevance_score, 60)
                relevant.append({
                    **result,
                    "research_query": matched_query,
                    "research_relevance_score": min(100, relevance_score),
                    "research_relevance_terms": sorted(overlap),
                    "research_query_term_count": len(query_tokens),
                    "research_query_matched_term_count": len(overlap),
                    "research_query_match_ratio": round(len(overlap) / len(query_tokens), 3),
                    "research_evidence_scope": "sampled_results_not_search_volume",
                    "format_match": "short" if short_requested else "unspecified",
                    "source_relevance_basis": "quote_or_validated_primary_title_anchor" if quote_only else "query_lexical_overlap",
                    "source_relevance_terms": sorted(source_anchors),
                })
        return relevant

    def diagnostics(self) -> dict[str, object]:
        """Return a quick health check for external integrations."""

        youtube_status = "ok" if self._settings.youtube_api_key_pool else "missing_api_key"
        youtube_error = None

        if youtube_status == "ok":
            try:
                self._youtube.ping()
            except Exception as exc:  # noqa: BLE001 - diagnostics must not expose request URLs or keys
                logger.warning("Diagnostics YouTube check failed: %s", type(exc).__name__)
                youtube_error = "YouTube request failed. Check the API key and network connection."
                youtube_status = "error"

        return {
            "youtube": {
                "status": youtube_status,
                "error": youtube_error,
                **self._youtube.runtime_state(),
            },
        }

    def _select_cache_policy(self, query: str) -> tuple[str, int]:
        lowered = query.lower()
        trending_patterns = [
            r"\b202[0-9]\b",
            r"\btoday\b",
            r"\blatest\b",
            r"\bnew\b",
            r"\bviral\b",
            r"\btrending\b",
            r"\bbreaking\b",
            r"\bnow\b",
        ]

        is_trending = any(re.search(pattern, lowered) for pattern in trending_patterns)
        if is_trending:
            return "trending", self._settings.cache_ttl_trending_seconds

        return "evergreen", self._settings.cache_ttl_evergreen_seconds

    def _record_fresh_snapshots(self, results: list[dict[str, object]], since: datetime) -> None:
        """Store this run's new YouTube observations, each under its own query.

        A cached row was stored when it was fetched; storing it again dated old
        statistics as a new observation. A row without ``captured_at`` has gaps
        from a failed lookup and is no observation at all.
        """

        by_query: dict[str, list[dict[str, object]]] = {}
        for row in results:
            if _captured_at(row) >= since:
                by_query.setdefault(str(row.get("research_query") or ""), []).append(row)
        for query, rows in by_query.items():
            self._history.record_snapshots(query, rows)
