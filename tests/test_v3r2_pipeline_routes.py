"""Round 2 of gate v3: channel scope, stale timing, History notes and malformed YouTube answers.

What the routes and the stages around the package stage owe a creator: a
package for another channel names none of the connected channel's titles, a
channel field holding only "@" is refused in plain words, a posting-time note
saved under the older method is never served as today's advice, and a YouTube
answer that is not the documented object is a failed lookup, never a 500.
"""

from __future__ import annotations

import json
import logging
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from unittest.mock import MagicMock, patch

import requests
from fastapi.testclient import TestClient
from pydantic import ValidationError

from win_engine.analysis.creator_brief import build_creator_brief, channel_fields, resolve_channel_scope
from win_engine.analysis.strategy_layer import TIMING_RULES_VERSION, timing_is_current
from win_engine.api import routes, video_check_routes
from win_engine.api.app import create_app
from win_engine.core.config import Settings
from win_engine.core.schemas import (
    TARGET_CHANNEL_EMPTY_NAME,
    AiShortsGenerateRequest,
    AnalyzeRequest,
    GenerateFromDemandRequest,
    GenerateIdeaRequest,
)
from win_engine.feedback.history_store import HistoryStore
from win_engine.generation import ai_shorts_seo, strategy_engine
from win_engine.generation.seo_generator import generate_seo_suggestions, runs_scope_fields
from win_engine.ingestion import youtube_client
from win_engine.ingestion.research_service import upload_timing_for_channel
from win_engine.ingestion.youtube_client import MalformedYouTubeResponse, YouTubeClient, well_formed_payload
from win_engine.llm import fidelity_judge, gemini_client

NOW = datetime.now(timezone.utc).isoformat()
QUOTES = {"id": "UC-QUOTES-1", "title": "Kind of Lost"}
SCIENCE = "What If Lab"
SUBWAY = (
    "If every human vanished, New York's subway could start flooding on a perfectly sunny day. Look at the tracks. "
    "Water seeps in, even when it isn't raining. On a typical day, the pumps pull out about thirteen million gallons. "
    "As parts of the power grid fail, and pumps shut down, that water starts to collect."
)
VANISHED = "What if humans vanished? NYC's subway could flood on a sunny day"
SUNNY = "Why NYC Subways Could Flood on a Sunny Day"
# Titles of packages saved for the connected quotes channel.
CONNECTED_TITLES = ["It hurts because it mattered", "You were never hard to love", "Some goodbyes arrive quietly",
                    "The silence said everything", "Healing is not a straight line", "I stopped waiting at the door"]
OLD_TIMING = {"recommended_day": "Wednesday", "recommended_time": "10:00 PM - 12:00 AM", "personalized": True,
              "basis": "historical_channel_data", "confidence": "MEDIUM", "sample_size": 50,
              "today_recommendation": "Post between 10:00 PM and 12:00 AM today."}


def connect_channel(store: HistoryStore, channel: dict[str, str] = QUOTES) -> None:
    with store._connect() as connection:
        connection.execute(
            """INSERT INTO youtube_channel_connection
               (id, encrypted_refresh_token, channel_id, channel_title, connected_at, updated_at)
               VALUES (1, 'token', ?, ?, ?, ?)
               ON CONFLICT(id) DO UPDATE SET channel_id = excluded.channel_id, channel_title = excluded.channel_title""",
            (channel["id"], channel["title"], NOW, NOW),
        )


def save_run(store: HistoryStore, title: str, *, score: float = 8.0, angle: str = "story",
             channel: dict[str, str] | None = None, upload_timing: dict | None = None) -> int:
    payload: dict = {"title": title, "creator_brief": {"content": title, **(channel or {})}}
    if upload_timing is not None:
        payload["upload_timing"] = upload_timing
    return store.record_analysis_run(f"script of {title}", "SEARCH", angle, title, score, "LOW", "WORKABLE", 40,
                                     payload=payload)


def texts_in(value: Any) -> list[str]:
    """Every string anywhere in a response."""
    if isinstance(value, str):
        return [value]
    if isinstance(value, dict):
        return [text for item in value.values() for text in texts_in(item)]
    if isinstance(value, (list, tuple)):
        return [text for item in value for text in texts_in(item)]
    return []


class _StoreCase(unittest.TestCase):
    def setUp(self) -> None:
        self.dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.dir.cleanup)
        self.path = str(Path(self.dir.name) / "round2.db")
        self.store = HistoryStore(self.path)

    def package(self, target_channel: str = "", *, connected: dict | None = QUOTES) -> dict:
        """The whole package stage for the subway script, written by a stubbed writer and a supportive review."""
        brief = build_creator_brief(script=SUBWAY, video_format="youtube_shorts", duration_seconds=40,
                                    channel=channel_fields(target_channel, connected))
        writer = {"title": VANISHED, "variants": [VANISHED, SUNNY],
                  "description": "If every human vanished, New York's subway could start flooding on a perfectly sunny day.",
                  "tags": ["new york subway"], "hashtags": ["#Subway"]}
        research = {"history_store": self.store, "youtube_results": [], "entity_signals": [], "top_opportunities": [],
                    "upload_timing": {}, "thumbnail_intelligence": {}, "keyword_signals": [], "keyword_research": {}}
        with patch("win_engine.generation.strategy_engine.write_multilang_packages_with_source",
                   return_value=({"english": writer}, "gemini")), \
             patch("win_engine.generation.strategy_engine.last_generation_diagnostics", return_value={}), \
             patch.object(gemini_client, "is_available", return_value=True), \
             patch("win_engine.generation.quality_refinement.generate_one", return_value=None):
            return generate_seo_suggestions(SUBWAY, research, context={
                "language": "english", "video_language": "english", "region": "global", "creator_brief": brief})


class OtherChannelResponseTests(_StoreCase):
    """REVIEW2 m4."""

    def setUp(self) -> None:
        super().setUp()
        connect_channel(self.store)
        for index, title in enumerate(CONNECTED_TITLES):
            save_run(self.store, title, score=9.5 - index * 0.2, channel=channel_fields("", QUOTES))

    def test_no_title_of_the_connected_channel_is_anywhere_in_another_channels_package(self):
        response = self.package(SCIENCE)
        self.assertEqual(response["creator_brief"]["channel_scope"], "other")
        everything = "\n".join(texts_in(response))
        for title in CONNECTED_TITLES:
            self.assertNotIn(title, everything)
        self.assertEqual(response["learning_engine"]["recent_runs"], [])
        self.assertEqual(response["winning_patterns"]["best_title_so_far"], "")
        self.assertIsNone(response["winning_patterns"]["highest_scored_title"])
        # The saved run is the same.
        saved = self.store.history_run(response["history_run_id"])["package"]
        saved_text = "\n".join(texts_in(saved))
        for title in CONNECTED_TITLES:
            self.assertNotIn(title, saved_text)

    def test_every_block_that_reads_earlier_runs_says_which_runs(self):
        for target in (SCIENCE, ""):
            with self.subTest(target=target or "connected"):
                response = self.package(target)
                for block in ("learning_engine", "winning_patterns", "performance_sync", "internal_scorecard",
                              "historical_comparison"):
                    self.assertEqual(response[block]["runs_scope"], "all_saved_packages", block)
                    self.assertIn("whichever channel it was for", response[block]["runs_scope_note"], block)
                    self.assertEqual("left out here" in response[block]["runs_scope_note"], bool(target), block)
        # The averages are still numbers; only the titles are withheld.
        self.assertIn("historical_title_score_avg", self.package(SCIENCE)["performance_sync"])

    def test_the_connected_channels_own_package_still_lists_its_runs(self):
        response = self.package("")
        listed = [row["title"] for row in response["learning_engine"]["recent_runs"]]
        self.assertTrue(set(listed) & set(CONNECTED_TITLES), listed)

    def test_the_posting_time_on_a_package_is_empty_or_says_it_is_not_stale(self):
        from win_engine.generation.seo_generator import _current_timing

        self.assertEqual(self.package("")["upload_timing"], {})
        current = upload_timing_for_channel([], region="global", creator_brief=None, short_form=True,
                                            timezone_name="Asia/Kolkata", history=None)
        self.assertIs(current["stale"], False)
        without_key = {key: value for key, value in current.items() if key != "stale"}
        self.assertIs(_current_timing(without_key)["stale"], False)
        self.assertEqual(_current_timing(current), current)
        # An answer of another method is never saved as it came: it is neutralised and marked stale.
        old = _current_timing(dict(OLD_TIMING))
        self.assertIs(old["stale"], True)
        self.assertEqual(old["pattern_status"], "stale_saved_result")
        self.assertEqual(old["saved_result"], OLD_TIMING)
        self.assertEqual(_current_timing(None), {})
        self.assertEqual(_current_timing("junk"), {})

    def test_runs_scope_fields(self):
        self.assertEqual(runs_scope_fields()["runs_scope"], "all_saved_packages")
        self.assertNotIn("left out", runs_scope_fields("connected")["runs_scope_note"])
        self.assertIn("another channel", runs_scope_fields("other")["runs_scope_note"])


class TargetChannelEdgeTests(_StoreCase):
    """REVIEW2 m5 and ROUND1 B5."""

    def test_a_name_that_is_only_the_handle_sign_is_refused_in_plain_words(self):
        for model in (AnalyzeRequest, GenerateIdeaRequest, GenerateFromDemandRequest, AiShortsGenerateRequest):
            base = {"script": SUBWAY} if model is AnalyzeRequest else (
                {"quote": "It hurts because it mattered."} if model is AiShortsGenerateRequest else {})
            for value in ("@", "@ ", " @  ", "@@", "@ @"):
                with self.subTest(model=model.__name__, value=value):
                    with self.assertRaises(ValidationError) as raised:
                        model(**base, target_channel=value)
                    self.assertIn(TARGET_CHANNEL_EMPTY_NAME, str(raised.exception))
            for value in ("", "   ", "@kindoflost", "@ kind of lost", "Kind of Lost", "♡♡♡"):
                with self.subTest(model=model.__name__, accepted=value):
                    self.assertEqual(model(**base, target_channel=value).target_channel, " ".join(value.split()))

    def test_a_caller_past_the_schema_never_gets_the_connected_channel_for_an_empty_name(self):
        for value in ("@", "@ ", "@@"):
            self.assertEqual(resolve_channel_scope(value, QUOTES), "other", value)
            self.assertEqual(resolve_channel_scope(value, None), "other", value)
        self.assertEqual(resolve_channel_scope("", QUOTES), "connected")
        self.assertEqual(resolve_channel_scope("  ", None), "none_connected")
        self.assertEqual(resolve_channel_scope("@kindoflost", QUOTES), "connected")

    def test_the_reason_does_not_speak_of_a_connected_channel_when_none_is(self):
        with patch.object(strategy_engine, "write_multilang_packages_with_source", return_value=({}, "fallback")):
            none_connected = self.package("Kind of Lost", connected=None)
            connect_channel(self.store)
            connected = self.package(SCIENCE)
        for block in (none_connected["personalization"], none_connected["generation_trace"]["channel_history"]):
            self.assertIn("No YouTube channel is connected", block["reason"])
            self.assertNotIn("not the connected one", block["reason"])
            self.assertNotIn("connected channel's", block["reason"])
            self.assertIn("Kind of Lost", block["reason"])
        self.assertIn("not the connected one", connected["personalization"]["reason"])

    def test_a_connected_brief_without_a_title_is_saved_with_the_channels_title(self):
        connect_channel(self.store)
        # As a caller that knows only the id builds it.
        response = self.package("", connected={"id": QUOTES["id"]})
        brief = response["creator_brief"]
        self.assertEqual((brief["channel_scope"], brief["channel_id"], brief["channel_title"]),
                         ("connected", QUOTES["id"], QUOTES["title"]))
        row = next(run for run in self.store.history_runs(limit=5) if run["id"] == response["history_run_id"])
        self.assertEqual((row["channel_scope"], row["channel_title"]), ("connected", QUOTES["title"]))
        self.assertIn("(Kind of Lost)", response["generation_trace"]["channel_history"]["label"])

    def test_a_brief_that_states_no_channel_is_not_given_one(self):
        connect_channel(self.store)
        brief = build_creator_brief(script=SUBWAY, video_format="youtube_shorts")
        channel = strategy_engine.channel_context(self.store, brief)
        strategy_engine.name_connected_channel(brief, channel)
        self.assertEqual((channel["channel_scope"], channel["channel_id"], channel["channel_title"]),
                         ("connected", QUOTES["id"], QUOTES["title"]))
        self.assertNotIn("channel_scope", brief)
        self.assertNotIn("channel_title", brief)

    def test_another_connected_channels_title_is_never_written_into_a_brief(self):
        connect_channel(self.store, {"id": "UC-NEW", "title": "A Different Channel"})
        brief = build_creator_brief(script=SUBWAY, channel={
            "target_channel": "", "channel_scope": "connected", "channel_id": QUOTES["id"], "channel_title": ""})
        strategy_engine.name_connected_channel(brief, strategy_engine.channel_context(self.store, brief))
        self.assertEqual(brief["channel_title"], "")


class SourceRuleFailureTests(unittest.TestCase):
    """REVIEW2 m6: a failing source rule is logged once, never silently."""

    def test_the_failure_is_logged_once_and_titles_are_still_returned(self):
        strategy_engine._SOURCE_RULE_FAILURES.clear()
        self.addCleanup(strategy_engine._SOURCE_RULE_FAILURES.clear)
        with patch("win_engine.analysis.source_fidelity.fidelity_issues", side_effect=RuntimeError("boom")), \
                patch("win_engine.analysis.source_fidelity.source_is_hypothetical", side_effect=RuntimeError("boom")), \
                self.assertLogs(strategy_engine.logger, level=logging.WARNING) as logged:
            for _ in range(3):
                titles = strategy_engine._source_faithful_titles(
                    ["How to descale a kettle", "Descale a kettle with citric acid"],
                    "Descale a kettle with citric acid in five minutes.", {})
        self.assertEqual(titles, ["How to descale a kettle", "Descale a kettle with citric acid"])
        messages = [record.getMessage() for record in logged.records]
        self.assertEqual(len([text for text in messages if "fidelity_issues" in text]), 1, messages)
        self.assertEqual(len([text for text in messages if "source_is_hypothetical" in text]), 1, messages)
        self.assertTrue(all("RuntimeError" in text and "boom" not in text for text in messages))


class _RouteCase(_StoreCase):
    def setUp(self) -> None:
        super().setUp()
        self.settings = Settings(database_path=self.path, allowed_hosts="testserver", app_environment="development",
                                 youtube_api_key=None, gemini_api_key=None)
        for patcher in (
            patch.object(routes, "get_settings", return_value=self.settings),
            patch("win_engine.core.config.get_settings", return_value=self.settings),
        ):
            patcher.start()
            self.addCleanup(patcher.stop)
        self.client = TestClient(create_app(), raise_server_exceptions=False)


class HistoryRouteTests(_RouteCase):
    def test_the_history_summary_says_which_runs_its_blocks_cover(self):
        save_run(self.store, CONNECTED_TITLES[0])
        body = self.client.get("/api/history").json()
        for block in ("scorecard", "learning"):
            self.assertEqual(body[block]["runs_scope"], "all_saved_packages", block)
            self.assertEqual(body[block]["runs_scope_note"], runs_scope_fields()["runs_scope_note"], block)
        # The blocks themselves are unchanged beside the note.
        self.assertEqual(body["scorecard"]["total_runs"], 1)
        self.assertIn("recent_runs", body["learning"])

    def test_a_saved_posting_time_from_the_older_method_is_labelled_not_served_as_advice(self):
        run_id = save_run(self.store, CONNECTED_TITLES[0], upload_timing=dict(OLD_TIMING))
        timing = self.client.get(f"/api/history/runs/{run_id}").json()["package"]["upload_timing"]
        self.assertIs(timing["stale"], True)
        self.assertIs(timing["personalized"], False)
        self.assertEqual((timing["basis"], timing["confidence"]), ("no_reliable_pattern", "NONE"))
        self.assertEqual(timing["today_recommendation"], "")
        self.assertNotEqual(timing["recommended_day"], "Wednesday")
        # The saved answer is kept as a record.
        self.assertEqual(timing["saved_result"]["recommended_day"], "Wednesday")
        self.assertIn("older method", timing["stale_note"])
        # The stored run itself is not rewritten: the label is put on when it is read.
        with self.store._connect() as connection:
            raw = connection.execute("SELECT payload_json FROM analysis_runs WHERE id = ?", (run_id,)).fetchone()[0]
        self.assertEqual(json.loads(raw)["upload_timing"], OLD_TIMING)

    def test_a_current_or_empty_posting_time_is_served_as_saved(self):
        current = upload_timing_for_channel([], region="global", creator_brief=None, short_form=True,
                                            timezone_name="Asia/Kolkata", history=None)
        self.assertTrue(timing_is_current(current))
        for timing in (current, {}):
            run_id = save_run(self.store, f"run {len(timing)}", upload_timing=json.loads(json.dumps(timing)))
            served = self.client.get(f"/api/history/runs/{run_id}").json()["package"]["upload_timing"]
            self.assertEqual(served, json.loads(json.dumps(timing)))
        # A run saved before the field existed has none to label.
        run_id = save_run(self.store, "no timing at all")
        self.assertNotIn("upload_timing", self.client.get(f"/api/history/runs/{run_id}").json()["package"])

    def test_an_only_handle_sign_target_channel_is_a_422_with_the_plain_sentence(self):
        for path, body in (("/analyze", {"script": SUBWAY, "target_channel": "@"}),
                           ("/api/ai-shorts/generate", {"quote": "It hurts because it mattered.", "target_channel": "@ "})):
            with self.subTest(path=path):
                response = self.client.post(path, json=body)
                self.assertEqual(response.status_code, 422, response.text)
                error = response.json()["error"]
                self.assertEqual(error["code"], "validation_error")
                self.assertEqual(error["message"], f"target_channel: {TARGET_CHANNEL_EMPTY_NAME}")


class IdeaTimingTests(_RouteCase):
    """REVIEW2 "Stale timing": an idea snapshot's stored posting time is never reused as current."""

    def idea_with_research(self, upload_timing: dict) -> int:
        idea = self.client.post("/api/ideas", json={"topic": "What if the Moon vanished", "format": "youtube_shorts"})
        self.assertEqual(idea.status_code, 201, idea.text)
        idea_id = idea.json()["idea"]["id"]
        self.store.save_content_idea_research(idea_id, {
            "youtube_results": [], "research_queries": [], "upload_timing": upload_timing})
        return idea_id

    def generate(self, idea_id: int, body: dict) -> tuple[Any, dict]:
        given: dict = {}

        def fake_generate(script, research, context):
            given.update(research=research, brief=context["creator_brief"])
            run_id = research["history_store"].record_analysis_run(
                script, "SEARCH", "story", "Title", 8, "LOW", "UNMEASURED", None,
                {"title": "Title", "creator_brief": context["creator_brief"]})
            return {"history_run_id": run_id, "title": "Title", "description": "Body",
                    "upload_timing": research.get("upload_timing") or {}}

        with patch.object(routes, "generate_seo_suggestions", side_effect=fake_generate):
            return self.client.post(f"/api/ideas/{idea_id}/generate", json=body), given

    def test_the_package_gets_a_posting_time_computed_now_for_either_channel(self):
        connect_channel(self.store)
        for body, reads_history in (({}, True), ({"target_channel": "Kind of Lost"}, True),
                                    ({"target_channel": SCIENCE}, False)):
            with self.subTest(body=body):
                idea_id = self.idea_with_research(dict(OLD_TIMING))
                with patch.object(HistoryStore, "owned_performance_summary", return_value={}) as owned:
                    response, given = self.generate(idea_id, body)
                self.assertEqual(response.status_code, 200, response.text)
                timing = given["research"]["upload_timing"]
                self.assertEqual(timing["rules_version"], TIMING_RULES_VERSION)
                self.assertTrue(timing_is_current(timing))
                # Said outright, so no reader has to guess whether this is a stale answer.
                self.assertIs(timing["stale"], False)
                self.assertNotEqual(timing, OLD_TIMING)
                self.assertNotEqual(timing.get("recommended_day"), "Wednesday")
                self.assertIs(timing["personalized"], False)
                self.assertEqual(owned.called, reads_history)

    def test_the_idea_page_shows_the_saved_snapshot_labelled(self):
        idea_id = self.idea_with_research(dict(OLD_TIMING))
        timing = self.client.get(f"/api/ideas/{idea_id}").json()["idea"]["latest_research"]["evidence"]["upload_timing"]
        self.assertIs(timing["stale"], True)
        self.assertIs(timing["personalized"], False)
        self.assertEqual(timing["saved_result"]["recommended_day"], "Wednesday")


class AiShortTagFloorTests(unittest.TestCase):
    """REVIEW2 M5: an AI Short never ships with only the fixed tags when themes existed."""

    QUOTE = "Christmas isn't lonely because I'm alone. It's lonely because you used to be here."

    class Suggest:
        def __init__(self, typed: dict[str, list[str]] | None = None, status: str = "ok") -> None:
            self.typed, self.status, self.asked = typed or {}, status, []

        def fetch(self, queries, language="english", region="global"):
            self.asked = list(queries)
            return {"status": self.status, "queries": list(queries), "failed_queries": [],
                    "suggestions": {query: list(self.typed.get(query, [])) for query in queries}}

    def reading(self) -> dict:
        return ai_shorts_seo.quote_understanding(self.QUOTE, {}, language="english")

    def test_three_themes_are_kept_and_labelled_when_youtube_suggests_nothing(self):
        suggest = self.Suggest()
        result = ai_shorts_seo.verify_subject_tags(self.reading(), quote=self.QUOTE, client=suggest)
        self.assertGreaterEqual(len(suggest.asked), 4, suggest.asked)
        kept = result["subject_tags"]
        # Three of the themes asked about, the ones that lead for this quote first.
        self.assertEqual(len(kept), 3)
        self.assertTrue({row["keyword"] for row in kept} <= set(suggest.asked))
        for row in kept:
            self.assertEqual(row["demand_state"], "not_found")
            self.assertFalse(row["demand_validated"])
            self.assertTrue(row["kept_without_search_evidence"])
        dropped = [row for row in result["rejected_themes"] if row["reason"] == "no_youtube_search_suggestion"]
        # Every other theme is on record as left out, with the reason: none vanishes.
        self.assertEqual(sorted([*(row["keyword"] for row in kept), *(row["keyword"] for row in dropped)]),
                         sorted(suggest.asked))
        self.assertTrue(dropped)
        self.assertIn("kept and labelled not found", result["tag_note"])
        self.assertNotIn("nobody types were dropped", result["tag_note"])

    def test_the_final_check_ships_them_with_the_fixed_tags_last(self):
        suggest = self.Suggest()
        reading = {**self.reading(), **ai_shorts_seo.verify_subject_tags(self.reading(), quote=self.QUOTE, client=suggest)}
        tags, evidence = ai_shorts_seo.final_tags({"ai_shorts": reading}, [], {}, quote=self.QUOTE)
        self.assertEqual(tags[-2:], ["yt", "shorts"])
        self.assertEqual(len(tags), 5)
        from win_engine.analysis.keyword_research import confirm_final_tag_demand

        confirmed, evidence = confirm_final_tag_demand(tags, evidence, language="english", region="global",
                                                       short_form=True, suggest=suggest)
        self.assertEqual(confirmed, tags)
        states = {row["keyword"]: row.get("demand_state") for row in evidence["selected_keywords"]
                  if row["keyword"] not in ("yt", "shorts")}
        self.assertEqual(set(states.values()), {"not_found"}, states)

    def test_found_themes_are_not_displaced_and_the_floor_is_three_not_more(self):
        asked = self.Suggest()
        ai_shorts_seo.verify_subject_tags(self.reading(), quote=self.QUOTE, client=asked)
        found = asked.asked[1]
        suggest = self.Suggest({found: [found]})
        result = ai_shorts_seo.verify_subject_tags(self.reading(), quote=self.QUOTE, client=suggest)
        rows = result["subject_tags"]
        self.assertEqual(rows[0]["keyword"], found)
        self.assertTrue(rows[0]["demand_validated"])
        self.assertEqual(len(rows), 3)
        self.assertEqual([row.get("demand_state") for row in rows[1:]], ["not_found", "not_found"])
        # With three found, nothing unfound is taken back.
        typed = {query: [query] for query in asked.asked[:3]}
        full = ai_shorts_seo.verify_subject_tags(self.reading(), quote=self.QUOTE, client=self.Suggest(typed))
        self.assertTrue(all(row["demand_validated"] for row in full["subject_tags"]))
        self.assertIn("were left out", full["tag_note"])

    def test_an_unreachable_lookup_is_still_unknown_not_not_found(self):
        result = ai_shorts_seo.verify_subject_tags(
            self.reading(), quote=self.QUOTE, client=self.Suggest(status="unavailable"))
        self.assertTrue(result["subject_tags"])
        self.assertFalse([row for row in result["subject_tags"] if row.get("demand_state") == "not_found"])
        self.assertFalse([row for row in result["rejected_themes"] if row["reason"] == "no_youtube_search_suggestion"])


VIDEO_ID = "ySFJOI7G5a0"
CHANNEL_ID = "UCnewchannel0000000000000"
VIDEOS, CHANNELS, PLAYLIST_ITEMS = YouTubeClient._VIDEOS_URL, YouTubeClient._CHANNELS_URL, YouTubeClient._PLAYLIST_ITEMS_URL


def video_item(**overrides) -> dict:
    return {
        "id": VIDEO_ID,
        "snippet": {"publishedAt": "2026-12-23T18:00:00Z", "channelId": CHANNEL_ID, "channelTitle": "New Facts",
                    "title": "What an all-nighter does inside your body", "description": "One night without sleep.",
                    "tags": ["all nighter", "yt", "shorts"], "categoryId": "22"},
        "statistics": {"viewCount": "2", "likeCount": "0", "commentCount": "0"},
        "contentDetails": {"duration": "PT48S", "caption": "false"},
        "status": {"privacyStatus": "public", "madeForKids": False},
        **overrides,
    }


def channel_item(**overrides) -> dict:
    return {"id": CHANNEL_ID, "snippet": {"title": "New Facts", "description": ""},
            "statistics": {"subscriberCount": "8", "videoCount": "5"},
            "contentDetails": {"relatedPlaylists": {"uploads": "UUnewchannel"}},
            "brandingSettings": {"channel": {}}, **overrides}


def reply(body: Any, status: int = 200) -> MagicMock:
    response = MagicMock(spec=requests.Response)
    response.status_code = status
    response.json.return_value = body
    response.raise_for_status.return_value = None
    return response


class WellFormedPayloadTests(unittest.TestCase):
    def test_what_is_not_an_answer_at_all(self):
        for body in (None, [1, 2], "text", 7, {"items": "x"}, {"items": {"a": 1}}, {"items": None}):
            self.assertIsNone(well_formed_payload(body), body)

    def test_an_answer_is_made_safe_to_read_and_otherwise_left_alone(self):
        self.assertEqual(well_formed_payload({}), {})
        self.assertEqual(well_formed_payload({"kind": "x"}), {"kind": "x"})
        good = {"items": [video_item()], "nextPageToken": "t"}
        self.assertEqual(well_formed_payload(good), good)
        cleaned = well_formed_payload({"items": [
            "junk", None, 3,
            {"id": "a", "snippet": None, "statistics": [1], "contentDetails": "x", "status": 0},
            {"id": "b", "contentDetails": {"relatedPlaylists": "zz"}, "snippet": {"thumbnails": 5, "title": "T"},
             "brandingSettings": {"channel": "name"}},
            {"id": {"videoId": "v"}},
        ]})
        self.assertEqual(cleaned["items"], [
            # A part that is null stays null (the API's own "none"); anything else that is not an object is emptied.
            {"id": "a", "snippet": None, "statistics": {}, "contentDetails": {}, "status": {}},
            {"id": "b", "contentDetails": {"relatedPlaylists": {}}, "snippet": {"thumbnails": {}, "title": "T"},
             "brandingSettings": {"channel": {}}},
            {"id": {"videoId": "v"}},
        ])


class MalformedYouTubeAnswerTests(unittest.TestCase):
    """REVIEW2 "Malformed 200 payloads": the client and the video check never raise on them."""

    def setUp(self) -> None:
        self.dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.dir.cleanup)
        self.path = str(Path(self.dir.name) / "yt.db")
        self.settings = Settings(database_path=self.path, allowed_hosts="testserver", app_environment="development",
                                 youtube_api_key="test-key-never-sent", gemini_api_key=None)
        for patcher in (
            patch.object(video_check_routes, "get_settings", return_value=self.settings),
            patch("win_engine.core.config.get_settings", return_value=self.settings),
            patch.object(routes, "get_settings", return_value=self.settings),
        ):
            patcher.start()
            self.addCleanup(patcher.stop)
        video_check_routes.clear_cache()
        self.addCleanup(video_check_routes.clear_cache)
        self.client = TestClient(create_app(), raise_server_exceptions=False)

    def check(self, answers: dict[str, list[Any]]):
        """POST /api/video-check with YouTube's answers given per endpoint, in order."""
        queues = {url: list(items) for url, items in answers.items()}

        def get(url, params=None, headers=None, timeout=None):
            queue = queues.get(url) or []
            return reply(queue.pop(0) if queue else {"items": []})

        with patch.object(youtube_client.requests, "get", side_effect=get):
            return self.client.post("/api/video-check", json={"url": VIDEO_ID})

    def test_the_client_raises_its_own_failure_or_returns_nothing(self):
        client = YouTubeClient(["key"], 5, database_path=self.path)
        for body in ([1, 2], None, "page", {"items": "x"}):
            with self.subTest(body=body):
                with patch.object(youtube_client.requests, "get", return_value=reply(body)):
                    with self.assertRaises(MalformedYouTubeResponse):
                        client.get_video_resource(VIDEO_ID, raise_on_error=True)
                    self.assertIn("could not read", client.runtime_state()["warning"])
                    self.assertIsNone(client.get_video_resource(VIDEO_ID))
                    self.assertIsNone(client.get_channel(CHANNEL_ID))
                    self.assertEqual(client.list_channel_videos(CHANNEL_ID), [])
                    self.assertEqual(client.search_videos("subway flooding"), [])
        self.assertTrue(issubclass(MalformedYouTubeResponse, requests.RequestException))

    def test_odd_inner_shapes_are_read_as_missing(self):
        client = YouTubeClient(["key"], 5, database_path=self.path)
        with patch.object(youtube_client.requests, "get",
                          return_value=reply({"items": [channel_item(contentDetails={"relatedPlaylists": "zz"},
                                                                       statistics=[1], snippet="x")]})):
            channel = client.get_channel(CHANNEL_ID)
        self.assertEqual((channel["channel_id"], channel["title"], channel["uploads_playlist_id"]),
                         (CHANNEL_ID, None, None))
        with patch.object(youtube_client.requests, "get", return_value=reply(
                {"items": ["junk", {"id": "a", "snippet": None, "statistics": None, "contentDetails": None}]})):
            videos = client._get_videos(["a"])
        self.assertEqual([(row["video_id"], row["title"], row["view_count"]) for row in videos], [("a", None, None)])
        with patch.object(youtube_client.requests, "get", return_value=reply(
                {"items": [{"id": "not-an-object", "snippet": {"title": "x"}}, 5]})):
            self.assertEqual(client.search_videos("subway"), [])

    def test_a_malformed_video_answer_is_the_documented_502(self):
        for body in ([1, 2], None, {"items": "x"}):
            with self.subTest(body=body):
                video_check_routes.clear_cache()
                response = self.check({VIDEOS: [body]})
                self.assertEqual(response.status_code, 502, response.text)
                error = response.json()["error"]
                self.assertEqual(error["code"], "youtube_unavailable")
                self.assertIn("could not read", error["message"])
                self.assertNotIn("test-key", response.text)

    def test_a_malformed_channel_or_uploads_answer_keeps_the_video_report(self):
        cases = {
            "channel body is a list": {CHANNELS: [[1]]},
            "relatedPlaylists is a string": {CHANNELS: [{"items": [channel_item(contentDetails={"relatedPlaylists": "zz"})]}]},
            "statistics is a list": {CHANNELS: [{"items": [channel_item(statistics=[1])]}]},
            "snippet is a string": {CHANNELS: [{"items": [channel_item(snippet="x")]}]},
            "brandingSettings.channel is a string": {CHANNELS: [{"items": [channel_item(brandingSettings={"channel": "x"})]}]},
            "playlist items hold a non-object": {CHANNELS: [{"items": [channel_item()]}],
                                                 PLAYLIST_ITEMS: [{"items": ["junk", 3]}]},
            "playlist body is a string": {CHANNELS: [{"items": [channel_item()]}], PLAYLIST_ITEMS: ["page"]},
        }
        for name, answers in cases.items():
            with self.subTest(case=name):
                video_check_routes.clear_cache()
                response = self.check({VIDEOS: [{"items": [video_item()]}], **answers})
                self.assertEqual(response.status_code, 200, f"{name}: {response.text}")
                self.assertEqual(response.json()["video"]["id"], VIDEO_ID)

    def test_uploads_whose_records_are_malformed_do_not_fail_the_check(self):
        uploads = {"items": [{"contentDetails": {"videoId": "a"}}, {"contentDetails": {"videoId": "b"}}]}
        for name, body in (("non-object entries", {"items": ["junk", video_item(id="a")]}),
                           ("null parts", {"items": [{"id": "a", "snippet": None, "statistics": None,
                                                      "contentDetails": None}]})):
            with self.subTest(case=name):
                video_check_routes.clear_cache()
                response = self.check({VIDEOS: [{"items": [video_item()]}, body],
                                       CHANNELS: [{"items": [channel_item()]}], PLAYLIST_ITEMS: [uploads]})
                self.assertEqual(response.status_code, 200, f"{name}: {response.text}")

    def test_a_video_record_with_odd_parts_is_reported_not_crashed_on(self):
        for name, item in (("snippet is a string", video_item(snippet="x")),
                           ("statistics is a list", video_item(statistics=[1])),
                           ("channelId is a number", video_item(snippet={"channelId": 7, "title": "T"}))):
            with self.subTest(case=name):
                video_check_routes.clear_cache()
                response = self.check({VIDEOS: [{"items": [item]}]})
                self.assertIn(response.status_code, (200, 502), f"{name}: {response.text}")
                self.assertNotEqual(response.json().get("error", {}).get("code"), "internal_server_error")

    def test_a_fake_clients_malformed_records_are_caught_in_the_route(self):
        class Client:
            def __init__(self, video=None, channel=None, uploads=None):
                self.video, self.channel, self.uploads = video, channel, uploads

            def get_video(self, video_id, *, raise_on_error=False):
                if isinstance(self.video, Exception):
                    raise self.video
                return self.video

            def get_channel(self, channel_id, *, raise_on_error=False):
                if isinstance(self.channel, Exception):
                    raise self.channel
                return self.channel

            def list_channel_videos(self, channel_id, max_results=20, *, raise_on_error=False):
                if isinstance(self.uploads, Exception):
                    raise self.uploads
                return self.uploads

            def runtime_state(self):
                return {"warning": None}

        flat = {"video_id": VIDEO_ID, "channel_id": CHANNEL_ID, "title": "T", "description": "",
                "published_at": "2026-12-23T18:00:00Z", "duration": "PT48S", "view_count": "2"}
        cases = (
            (Client(video=AttributeError("'str' object has no attribute 'get'")), 502),
            (Client(video="not a record"), 404),
            (Client(video=None), 404),
            (Client(video=flat, channel=TypeError("list indices")), 200),
            (Client(video=flat, channel={"channel_id": CHANNEL_ID, "video_count": "9"}, uploads=AttributeError("x")), 200),
            (Client(video=flat, channel={"channel_id": CHANNEL_ID, "statistics": [1]}, uploads="junk"), 200),
        )
        for client, status in cases:
            with self.subTest(status=status, video=type(client.video).__name__, channel=type(client.channel).__name__):
                video_check_routes.clear_cache()
                with patch.object(video_check_routes, "_public_client", return_value=client):
                    response = self.client.post("/api/video-check", json={"url": VIDEO_ID})
                self.assertEqual(response.status_code, status, response.text)
                if status == 502:
                    self.assertEqual(response.json()["error"]["code"], "youtube_unavailable")


if __name__ == "__main__":
    unittest.main()


class VideoCheckReasonEchoTests(unittest.TestCase):
    """A provider message is passed to the page only when it is a short plain reason."""

    def test_a_short_reason_passes_and_anything_with_a_link_or_number_run_does_not(self) -> None:
        from win_engine.api.video_check_routes import _plain_reason

        self.assertEqual(_plain_reason("YouTube API request failed: forbidden"), "YouTube API request failed: forbidden")
        for text in (
            "YouTube API request failed: YouTube Data API v3 has not been used in project 123456789012 before",
            "See https://console.developers.google.com/apis/api/youtube.googleapis.com/overview?project=1",
            "failed <script>alert(1)</script>",
            "x" * 200,
            "",
            None,
        ):
            with self.subTest(text=text):
                self.assertEqual(_plain_reason(text), "")
