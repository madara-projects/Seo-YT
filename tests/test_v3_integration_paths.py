"""Gate v3 integration: every path that makes a package, the channel it is for, and the Gemini allowance.

A Short's package always ends its tags with the owner's fixed ``yt`` and
``shorts`` and its hashtags with ``#shorts``, whichever page asked for it:
Creator (Gemini or the local fallback), AI Shorts, Ideas and Demand. A package
for another channel takes nothing from the connected one. The model review is
one more Gemini call and stays inside the request's allowance.
"""

import json
import os
import re
import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest
from fastapi.testclient import TestClient

from win_engine.analysis.creator_brief import build_creator_brief, channel_fields
from win_engine.analysis.semantic_research import writer_reserve_reached
from win_engine.api import routes
from win_engine.api.app import create_app
from win_engine.core.config import Settings, get_settings
from win_engine.feedback.history_store import HistoryStore
from win_engine.feedback.intelligence_store import IntelligenceStore
from win_engine.generation import ai_shorts, ai_shorts_seo, strategy_engine
from win_engine.generation.seo_generator import generate_seo_suggestions
from win_engine.ingestion.research_service import upload_timing_for_channel
from win_engine.llm import fidelity_judge, gemini_client

FIXED = ["yt", "shorts"]
NOW = "2026-12-24T06:00:00+00:00"
SUBWAY = (
    "If every human vanished, New York's subway could start flooding on a perfectly sunny day. Look at the tracks. "
    "Water seeps in, even when it isn't raining. On a typical day, the pumps pull out about thirteen million gallons. "
    "As parts of the power grid fail, and pumps shut down, that water starts to collect."
)
VANISHED = "What if humans vanished? NYC's subway could flood on a sunny day"
SUNNY = "Why NYC Subways Could Flood on a Sunny Day"
SUBWAY_DESCRIPTION = (
    "If every human vanished, New York's subway could start flooding on a perfectly sunny day. Water seeps into the "
    "tunnels even when it isn't raining, and on a typical day the pumps pull out about thirteen million gallons."
)
QUOTE = "Some people only love you when you are useful to them."
KETTLE = (
    "In this video I show how to descale a kettle with citric acid. Fill it halfway, add two spoons of citric acid, "
    "boil it once and leave it for twenty minutes before rinsing twice."
)
GEMINI_ENV = {"WIN_ENGINE_GEMINI_API_KEY": "test", "WIN_ENGINE_GEMINI_MODEL": "test"}


def plan_for(quote: str, parts: int = 1) -> dict:
    return {
        "quote": quote, "language": "english", "parts": parts, "total_seconds": 8 * parts,
        "mood": {"feeling": "quiet", "visual_metaphor": "a person walking alone at dusk", "keywords": []},
        "shots": [], "generation_source": "fallback", "provider": {}, "checks": {"passed": True},
    }


def research(store: HistoryStore) -> dict:
    return {"history_store": store, "youtube_results": [], "keyword_signals": [], "entity_signals": [],
            "top_opportunities": [], "upload_timing": {}, "thumbnail_intelligence": {}}


def creator_run(script: str, writer, *, video_format="youtube_shorts", available=True, store=None, **brief_fields):
    """The Creator package stage with the writer stubbed (None: the local fallback writes the package)."""

    brief = build_creator_brief(script=script, video_format=video_format, **brief_fields)
    with patch.object(strategy_engine, "write_multilang_packages_with_source",
                      return_value=({"english": writer}, "gemini" if writer else "fallback")), \
         patch.object(strategy_engine, "last_generation_diagnostics", return_value={}), \
         patch.object(gemini_client, "is_available", return_value=available), \
         patch("win_engine.generation.quality_refinement.generate_one", return_value=None):
        return generate_seo_suggestions(script, research(store or HistoryStore(":memory:")), context={
            "language": "english", "video_language": "english", "region": "global", "creator_brief": brief,
        })


def assert_fixed_tags(case: unittest.TestCase, package: dict) -> None:
    """yt and shorts close the list once each, as fixed rows, and #shorts closes the hashtags."""

    tags = list(package["tags"])
    case.assertEqual(tags[-2:], FIXED, tags)
    case.assertEqual((tags.count("yt"), tags.count("shorts")), (1, 1), tags)
    rows = package["keyword_research"]["selected_keywords"]
    case.assertEqual([row["keyword"] for row in rows], tags)
    for row in rows[-2:]:
        case.assertEqual(row["classification"], "platform_format", row)
        case.assertEqual(row["demand_state"], "fixed", row)
    gate = package["generation_quality"]
    case.assertEqual(gate["sections"]["tags"]["fixed"], FIXED)
    case.assertIs(gate["required_shorts_tags_checked"], True)
    case.assertNotIn("missing_fixed_shorts_tags", [item["code"] for item in gate["issues"]])
    hashtags = list(package["hashtags"])
    case.assertEqual(hashtags[-1], "#shorts", hashtags)
    case.assertEqual([item.casefold() for item in hashtags].count("#shorts"), 1)
    case.assertLessEqual(len(hashtags), 3)
    case.assertEqual(package["description"].splitlines()[-1].split(), hashtags)
    case.assertEqual(package["generation_trace"]["final_tags"], tags)
    fixed_item = [item for item in package["upload_checklist"] if item["id"] == "fixed_tags"]
    case.assertEqual(len(fixed_item), 1)


class CreatorPathTests(unittest.TestCase):
    def test_a_gemini_short_ends_with_the_fixed_tags_whatever_the_writer_sent(self):
        for writer_tags in (["new york subway", "subway flooding"], ["yt", "shorts", "new york subway"],
                            ["Shorts", "subway flooding", "YT", "shorts"], []):
            with self.subTest(writer_tags=writer_tags):
                writer = {"title": VANISHED, "variants": [VANISHED, SUNNY], "description": SUBWAY_DESCRIPTION,
                          "tags": writer_tags, "hashtags": ["#shorts", "#Subway", "#NewYork"]}
                assert_fixed_tags(self, creator_run(SUBWAY, writer))

    def test_the_local_fallback_short_ends_with_them_too(self):
        for script in (SUBWAY, QUOTE):
            with self.subTest(script=script[:20]):
                response = creator_run(script, None, available=False)
                self.assertEqual(response["generation_source"], "fallback")
                assert_fixed_tags(self, response)
                # Nobody read this copy against the script, so it is not GREEN.
                self.assertNotEqual(response["generation_quality"]["verdict"], "GREEN")

    def test_a_long_video_gets_neither_the_tags_nor_the_hashtag(self):
        writer = {"title": "How to descale a kettle with citric acid",
                  "variants": ["How to descale a kettle with citric acid"],
                  "description": "Descale a kettle with citric acid: fill it halfway, add two spoons of citric acid, "
                                 "boil it once, leave it for twenty minutes and rinse twice.",
                  "tags": ["descale kettle", "citric acid", "yt", "shorts"], "hashtags": ["#Kettle", "#shorts"]}
        for package in (creator_run(KETTLE, writer, video_format="tutorial"),
                        creator_run(KETTLE, None, video_format="tutorial", available=False)):
            self.assertFalse({"yt", "shorts"} & set(package["tags"]), package["tags"])
            self.assertNotIn("#shorts", [item.casefold() for item in package["hashtags"]])
            self.assertEqual(package["generation_quality"]["sections"]["tags"]["fixed"], [])
            self.assertIs(package["generation_quality"]["required_shorts_tags_checked"], False)


class AiShortsPathTests(unittest.TestCase):
    def generate(self, folder: str, *, available: bool, writer=None, channel=None) -> dict:
        store = HistoryStore(str(Path(folder) / "ai.db"))
        with patch.object(gemini_client, "is_available", return_value=available), \
             patch.object(ai_shorts, "_plan_flow_shots", return_value=plan_for(QUOTE)), \
             patch.object(strategy_engine, "write_multilang_packages_with_source",
                          return_value=({"english": writer}, "gemini" if writer else "fallback")), \
             patch.object(strategy_engine, "last_generation_diagnostics", return_value={}), \
             patch("win_engine.generation.quality_refinement.generate_one", return_value=None):
            options = {"channel": channel} if channel else {}
            return ai_shorts.generate_ai_short(store, quote=QUOTE, parts=1, **options)

    def test_the_saved_plan_package_carries_every_new_field_and_the_fixed_tags(self):
        writer = {"title": QUOTE, "variants": [QUOTE, "When love depends on what you can give"],
                  "description": f"“{QUOTE}”\n\nYou notice it the day you stop being needed.",
                  "tags": ["being used quotes", "self worth quotes"], "hashtags": ["#shorts", "#quotes"]}
        for available, written in ((False, None), (True, writer)):
            with self.subTest(gemini=available), tempfile.TemporaryDirectory() as folder:
                plan = self.generate(folder, available=available, writer=written,
                                     channel=channel_fields("", {"id": "UC-1", "title": "Kind of Lost"}))
                package = plan["package"]
                assert_fixed_tags(self, package)
                gate = package["generation_quality"]
                self.assertEqual(set(gate["sections"]), {"format", "accuracy", "tags"})
                self.assertTrue(gate["summary"].endswith("This says nothing about reach."))
                self.assertTrue(package["upload_checklist"])
                self.assertEqual(package["creator_brief"]["channel_scope"], "connected")
                for row in package["keyword_research"]["selected_keywords"]:
                    self.assertIn(row.get("demand_state"), {"searched", "not_found", "not_asked", "fixed"})
                self.assertEqual(package["hashtags"][-1], "#shorts")
                self.assertIn("title_wording_score", package)
                # plan.package is the whole analyze payload, which is what the AI Shorts page and History read.
                for key in ("creator_brief", "generation_trace", "upload_checklist", "generation_quality",
                            "keyword_research", "title_thumbnail_packages", "upload_timing", "personalization"):
                    self.assertIn(key, package)
                self.assertIn("fidelity_review", package["generation_trace"])
                self.assertEqual(package["source_page"], "ai_shorts")
                if not available:
                    self.assertNotEqual(gate["verdict"], "GREEN")
                    self.assertIn("claims_not_verified", [item["code"] for item in gate["warnings"]])
                # Whatever stage wrote the verdict last, the sentence and the sections agree with it.
                self.assertEqual(gate["final_seo_quality"]["verdict"], gate["verdict"])
                if gate["verdict"] == "GREEN":
                    self.assertIn("Accurate to your script", gate["summary"])
                else:
                    self.assertNotIn("Accurate to your script and within YouTube's rules.", gate["summary"])

    def test_an_ai_short_for_another_channel_says_so_in_its_checklist(self):
        with tempfile.TemporaryDirectory() as folder:
            plan = self.generate(folder, available=False,
                                 channel=channel_fields("What If Lab", {"id": "UC-1", "title": "Kind of Lost"}))
        package = plan["package"]
        self.assertEqual((package["creator_brief"]["channel_scope"], package["creator_brief"]["target_channel"]),
                         ("other", "What If Lab"))
        self.assertIn("channel_readiness", [item["id"] for item in package["upload_checklist"]])
        self.assertEqual(package["retention_assistant"]["retention_learning"]["learning_allowed"], False)
        assert_fixed_tags(self, package)

    def test_the_package_stage_has_one_call_for_the_review(self):
        self.assertEqual((ai_shorts.PLANNER_MAX_CALLS, ai_shorts.PACKAGE_MAX_CALLS, ai_shorts.MAX_GEMINI_CALLS),
                         (3, 4, 7))

    def test_finalize_gate_never_lifts_a_verdict_an_accuracy_note_limits(self):
        noise = {"code": "primary_keyword_missing_from_title", "field": "title", "severity": "info", "message": "x"}
        tags = ["self respect quotes", "misunderstood quotes", "attitude quotes", "yt", "shorts"]
        for code in ("claims_not_verified", "thumbnail_text_rejected", "non_contextual_tags"):
            with self.subTest(code=code):
                limit = {"code": code, "field": "package", "severity": "warning", "message": "not verified"}
                gate = {"verdict": "YELLOW", "passed": True, "issues": [], "warnings": [noise, limit],
                        "accepted_candidates": [{"title": QUOTE}], "rejected_candidates": [],
                        "final_seo_quality": {"verdict": "YELLOW", "warnings": [noise]},
                        "sections": {"format": {"status": "pass", "notes": []},
                                     "accuracy": {"status": "not_verified", "rejected": []},
                                     "tags": {"status": "pass", "fixed": FIXED}},
                        "summary": "stale"}
                final = ai_shorts_seo.finalize_gate(gate, QUOTE, tags, QUOTE)
                self.assertEqual((final["verdict"], final["final_seo_quality"]["verdict"]), ("YELLOW", "YELLOW"))
                self.assertNotEqual(final["summary"], "stale")
                self.assertNotIn("Accurate to your script", final["summary"])

    def test_finalize_gate_rewrites_the_sentence_when_it_changes_the_verdict(self):
        noise = {"code": "primary_keyword_missing_from_title", "field": "title", "severity": "warning", "message": "x"}
        base = {"passed": True, "issues": [], "accepted_candidates": [{"title": QUOTE}], "rejected_candidates": [],
                "sections": {"format": {"status": "warn", "notes": ["primary_keyword_missing_from_title"]},
                             "accuracy": {"status": "verified", "rejected": []},
                             "tags": {"status": "pass", "fixed": FIXED}}}
        # Lifted: the only limit was the keyword note, which means nothing for a quote title.
        lifted = ai_shorts_seo.finalize_gate(
            {**base, "verdict": "YELLOW", "warnings": [noise], "summary": "Usable, with something to look at first: x.",
             "final_seo_quality": {"verdict": "YELLOW", "warnings": [noise]}},
            QUOTE, ["self respect quotes", "misunderstood quotes", "attitude quotes", "yt", "shorts"], QUOTE)
        self.assertEqual(lifted["verdict"], "GREEN")
        self.assertIn("Accurate to your script", lifted["summary"])
        self.assertEqual(lifted["sections"]["format"], {"status": "pass", "notes": []})
        # Lowered: too few subject tags for an AI Short.
        lowered = ai_shorts_seo.finalize_gate(
            {**base, "verdict": "GREEN", "warnings": [], "summary": "Accurate to your script and within YouTube's rules.",
             "final_seo_quality": {"verdict": "GREEN", "warnings": []}},
            QUOTE, ["deep quotes", "yt", "shorts"], QUOTE)
        self.assertEqual(lowered["verdict"], "YELLOW")
        self.assertTrue(lowered["summary"].startswith("Usable, with something to look at first"))
        self.assertEqual(lowered["sections"]["tags"]["status"], "warn")
        self.assertEqual(lowered["sections"]["tags"]["notes"], ["sparse_subject_tags"])


class _RouteCase(unittest.TestCase):
    def setUp(self) -> None:
        self.dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.dir.cleanup)
        self.path = str(Path(self.dir.name) / "paths.db")
        self.store = HistoryStore(self.path)
        self.settings = Settings(database_path=self.path, allowed_hosts="testserver", app_environment="development",
                                 youtube_api_key=None, gemini_api_key=None, analyze_rate_limit_max_requests=60)
        for patcher in (
            patch.object(routes, "get_settings", return_value=self.settings),
            patch("win_engine.core.config.get_settings", return_value=self.settings),
            # The local fallback writes every package here; no provider is reached.
            patch.object(strategy_engine, "write_multilang_packages_with_source",
                         side_effect=lambda script, **kwargs: ({}, "fallback")),
        ):
            patcher.start()
            self.addCleanup(patcher.stop)
        self.client = TestClient(create_app(), raise_server_exceptions=False)

    def connect_channel(self, channel_id="UC-QUOTES-1", title="Kind of Lost") -> None:
        # What the YouTube connection stores, without OAuth.
        with self.store._connect() as connection:
            connection.execute(
                """INSERT INTO youtube_channel_connection
                   (id, encrypted_refresh_token, channel_id, channel_title, connected_at, updated_at)
                   VALUES (1, 'token', ?, ?, ?, ?)""",
                (channel_id, title, NOW, NOW),
            )


class IdeasAndDemandPathTests(_RouteCase):
    def test_a_short_made_from_an_idea_ends_with_the_fixed_tags(self):
        created = self.client.post("/api/ideas", json={"topic": "What if the Moon vanished", "format": "youtube_shorts"})
        self.assertEqual(created.status_code, 201, created.text)
        response = self.client.post(f"/api/ideas/{created.json()['idea']['id']}/generate", json={})
        self.assertEqual(response.status_code, 200, response.text)
        package = response.json()["analysis"]
        assert_fixed_tags(self, package)
        saved = self.client.get(f"/api/history/runs/{package['history_run_id']}").json()["package"]
        self.assertEqual(saved["tags"][-2:], FIXED)
        self.assertEqual(saved["upload_checklist"], package["upload_checklist"])

    def test_a_short_made_from_demand_research_ends_with_the_fixed_tags(self):
        values = {"topic": "what if the moon vanished", "language": "english", "format": "youtube_shorts",
                  "region": "global"}
        research_id = IntelligenceStore(self.store).save_demand(values, "insufficient_evidence", {"public_results": []})["id"]
        response = self.client.post(f"/api/demand/research/{research_id}/generate")
        self.assertEqual(response.status_code, 200, response.text)
        package = response.json()["analysis"]
        assert_fixed_tags(self, package)
        self.assertNotEqual(package["generation_quality"]["verdict"], "GREEN")


class OtherChannelTests(_RouteCase):
    def analyze(self, body: dict):
        store, settings = self.store, self.settings

        class Research:
            def __init__(self, _settings):
                pass

            def gather(self, script, region="global", primary_language="english", creator_brief=None, **_):
                return {"youtube_results": [], "entity_signals": [], "top_opportunities": [],
                        "thumbnail_intelligence": {}, "keyword_signals": [], "research_queries": [],
                        "research_decision": {}, "research_warnings": [], "cache_policy": "evergreen",
                        "history_store": store, "upload_timing": upload_timing_for_channel(
                            [], region=region, creator_brief=creator_brief, short_form=True,
                            timezone_name=settings.creator_timezone, history=store)}

        with patch.object(routes, "ResearchService", Research):
            return self.client.post("/analyze", json=body)

    def test_a_package_for_another_channel_takes_nothing_from_the_connected_one(self):
        self.connect_channel()
        with patch.object(strategy_engine, "channel_performance_learning") as learning, \
                patch.object(HistoryStore, "retention_learning_summary") as retention, \
                patch.object(HistoryStore, "owned_performance_summary") as owned:
            response = self.analyze({"script": SUBWAY, "video_format": "youtube_shorts", "duration_seconds": 40,
                                     "target_channel": "What If Lab"})
        self.assertEqual(response.status_code, 200, response.text)
        body = response.json()
        learning.assert_not_called()
        retention.assert_not_called()
        owned.assert_not_called()
        self.assertEqual((body["creator_brief"]["channel_scope"], body["creator_brief"]["target_channel"]),
                         ("other", "What If Lab"))
        self.assertEqual(body["personalization"]["status"], "other_channel_not_applied")
        learned = body["retention_assistant"]["retention_learning"]
        self.assertEqual((learned["learning_allowed"], learned["sample_size"]), (False, 0))
        self.assertIn("another channel", learned["message"])
        timing = body["upload_timing"]
        self.assertIs(timing["personalized"], False)
        self.assertIn(timing.get("basis"), {"no_reliable_pattern", "not_applicable"})
        # The checklist says in plain words that no history of that channel was used.
        item = next(item for item in body["upload_checklist"] if item["id"] == "channel_readiness")
        self.assertIn("What If Lab", item["label"])
        self.assertEqual(item["status"], "check")
        # The blocks that average saved runs say they are not one channel's results.
        for block in ("learning_engine", "internal_scorecard", "historical_comparison"):
            self.assertEqual(body[block]["runs_scope"], "all_saved_packages")
            self.assertIn("whichever channel", body[block]["runs_scope_note"])
        # Every package row says whose evidence it was written from, also when the writer stage never saw the title.
        for package in body["title_thumbnail_packages"]:
            self.assertEqual(package["evidence_used"]["status"], "other_channel_not_applied")
        assert_fixed_tags(self, body)
        saved = self.client.get(f"/api/history/runs/{body['history_run_id']}").json()["package"]
        self.assertEqual(saved["creator_brief"]["channel_scope"], "other")
        self.assertIn("channel_readiness", [item["id"] for item in saved["upload_checklist"]])
        self.assertEqual(saved["generation_quality"]["sections"], body["generation_quality"]["sections"])

    def test_the_connected_channel_still_reads_its_own_history(self):
        self.connect_channel()
        with patch.object(HistoryStore, "retention_learning_summary", return_value={
            "status": "insufficient_evidence", "learning_allowed": False, "sample_size": 2, "minimum_samples": 5,
        }) as retention:
            response = self.analyze({"script": SUBWAY, "video_format": "youtube_shorts", "duration_seconds": 40})
        self.assertEqual(response.status_code, 200, response.text)
        body = response.json()
        retention.assert_called_once()
        self.assertEqual(body["creator_brief"]["channel_scope"], "connected")
        self.assertNotIn("channel_readiness", [item["id"] for item in body["upload_checklist"]])
        self.assertEqual(body["retention_assistant"]["retention_learning"]["sample_size"], 2)


def gemini_reply(text: str) -> MagicMock:
    response = MagicMock(status_code=200, headers={})
    response.json.return_value = {"candidates": [{"content": {"parts": [{"text": text}]}, "finishReason": "STOP"}]}
    return response


@pytest.mark.real_fidelity_review
class GeminiAllowanceTests(unittest.TestCase):
    """The real model review, with only the HTTP request faked."""

    def run_package(self):
        writer = {"title": VANISHED, "variants": [VANISHED, SUNNY], "description": SUBWAY_DESCRIPTION,
                  "tags": ["new york subway", "subway flooding"], "hashtags": ["#Subway", "#NewYork"]}
        return creator_run(SUBWAY, writer)

    def test_the_settings_keep_a_call_for_the_review(self):
        settings = get_settings()
        self.assertEqual(settings.gemini_writer_reserved_calls, 4)
        self.assertLess(settings.gemini_writer_reserved_calls, settings.gemini_request_max_calls)
        # Research stops while the writer, its repair, the refinement and the review still have a call each.
        with patch.dict(os.environ, GEMINI_ENV), patch("win_engine.llm.gemini_client.httpx.post",
                                                       return_value=gemini_reply("{}")) as post:
            with gemini_client.request_budget(max_calls=6):
                self.assertFalse(writer_reserve_reached())
                gemini_client.generate("research one")
                self.assertFalse(writer_reserve_reached())
                gemini_client.generate("research two")
                self.assertTrue(writer_reserve_reached())
            self.assertEqual(post.call_count, 2)

    def test_the_review_is_one_counted_call_inside_the_allowance(self):
        with patch.dict(os.environ, GEMINI_ENV), patch("win_engine.llm.gemini_client.time.sleep"), \
                patch("win_engine.llm.gemini_client.httpx.post") as post:
            def answer(*args, **kwargs):
                # A verdict for every numbered item the request listed, each quoting the script.
                count = int(re.search(r"Judge ITEMS 1 to (\d+)", str(kwargs.get("json") or args)).group(1))
                items = [{"n": number, "verdict": "supported", "claim": "c", "reason": "The script says so.",
                          "source_span": "New York's subway could start flooding", "concrete_claim": True}
                         for number in range(1, count + 1)]
                return gemini_reply(json.dumps({"items": items}))

            post.side_effect = answer
            with gemini_client.request_budget(max_calls=4):
                response = self.run_package()
        trace = response["generation_trace"]
        self.assertEqual(post.call_count, 1)
        self.assertEqual(trace["fidelity_review"]["requests"], 1)
        self.assertEqual(trace["gemini_call_count"], 1)
        self.assertTrue(trace["gemini_attempted"])
        self.assertEqual(trace["fidelity_review"]["status"], "reviewed")
        self.assertEqual(trace["fidelity_review"]["model"], "test")
        self.assertEqual(response["generation_quality"]["verdict"], "GREEN", response["generation_quality"]["summary"])
        self.assertEqual(response["generation_quality"]["sections"]["accuracy"]["status"], "verified")

    def test_a_spent_allowance_gives_not_verified_and_no_further_request(self):
        with patch.dict(os.environ, GEMINI_ENV), patch("win_engine.llm.gemini_client.time.sleep"), \
                patch("win_engine.llm.gemini_client.httpx.post", return_value=gemini_reply("{}")) as post:
            with gemini_client.request_budget(max_calls=1):
                gemini_client.generate("an earlier stage used the only call")
                response = self.run_package()
        self.assertEqual(post.call_count, 1)
        gate = response["generation_quality"]
        self.assertEqual(gate["verdict"], "YELLOW")
        self.assertEqual(gate["sections"]["accuracy"]["not_verified_reason"], "request_budget_exhausted")
        self.assertEqual(response["generation_trace"]["fidelity_review"]["requests"], 0)
        self.assertTrue(response["title"])

    def test_a_failing_provider_costs_one_bounded_review_and_a_yellow_package(self):
        with patch.dict(os.environ, GEMINI_ENV), patch("win_engine.llm.gemini_client.time.sleep"), \
                patch("win_engine.llm.gemini_client.httpx.post", return_value=MagicMock(status_code=500, headers={})) as post:
            with gemini_client.request_budget(max_calls=12):
                response = self.run_package()
        # One logical call with the client's own bounded retries; never a second review.
        self.assertLessEqual(post.call_count, 1 + get_settings().gemini_transient_retries)
        self.assertNotEqual(response["generation_quality"]["verdict"], "GREEN")
        self.assertIn("claims_not_verified", [item["code"] for item in response["generation_quality"]["warnings"]])
        self.assertLessEqual(response["generation_trace"]["fidelity_review"]["requests"], 1)

    def test_no_review_request_is_made_when_gemini_is_not_configured(self):
        writer = None
        with patch("win_engine.llm.gemini_client.httpx.post") as post:
            response = creator_run(SUBWAY, writer, available=False)
        post.assert_not_called()
        self.assertEqual(response["generation_quality"]["sections"]["accuracy"]["not_verified_reason"],
                         "provider_not_configured")
        self.assertEqual(fidelity_judge.review_package_fidelity.__module__, "win_engine.llm.fidelity_judge")
