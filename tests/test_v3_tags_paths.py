"""Gate v3, tags: every path a Short's tags can take still ends with the owner's fixed yt and shorts.

The paths: the shared selector, the deterministic fallbacks used when Gemini
is off or its package is rejected, the AI Shorts tag step, and each of them
followed by the final check against search suggestions
(confirm_final_tag_demand). Everything is offline: suggestions come from a
fake client, Gemini is off or mocked.
"""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from win_engine.analysis.creator_brief import build_creator_brief
from win_engine.analysis.keyword_research import (
    DEMAND_FIXED,
    DEMAND_NOT_ASKED,
    DEMAND_SEARCHED,
    confirm_final_tag_demand,
    select_final_tags,
    synchronize_tag_evidence,
)
from win_engine.feedback.history_store import HistoryStore
from win_engine.generation import ai_shorts, ai_shorts_seo as seo
from win_engine.generation.seo_generator import generate_seo_suggestions
from win_engine.generation.strategy_engine import _content_specific_fallback, _safe_minimal_package
from win_engine.llm import gemini_client

HEART = "The best way to not get your heart broken is to pretend that you don't have one."
PROUD = "Be proud of how hard you are trying."
USEFUL = "Some people only love you when you are useful to them."
SANTA = (
    "Give Santa a sleigh that can teleport. He'd still be late. Say he has thirty-one hours, and a billion doors "
    "to visit. That's about nine thousand deliveries every second. Now give him just one second at each door. "
    "How long would that take? Almost thirty-two years. And that's with the sleigh parked."
)
FIXED = ["yt", "shorts"]


class FakeSuggest:
    """Every query is typed by viewers except those containing a word in ``untyped``."""

    def __init__(self, untyped: tuple[str, ...] = (), *, status: str = "ok") -> None:
        self.untyped = untyped
        self.status = status
        self.asked: list[str] = []

    def fetch(self, queries, *, language="english", region="global"):
        queries = list(queries)[:8]
        if self.status != "ok":
            return {"status": self.status, "queries": [], "suggestions": {}, "failed_queries": []}
        self.asked.extend(queries)
        suggestions = {query: ([] if any(word in query for word in self.untyped) else [query, f"{query} for him"])
                       for query in queries}
        return {"status": "ok", "queries": queries, "suggestions": suggestions, "failed_queries": []}


def _confirm(tags, evidence, suggest=None, **kwargs):
    return confirm_final_tag_demand(tags, evidence, language="english", region="global", short_form=True,
                                    suggest=suggest, **kwargs)


def _ai_brief(quote: str, client=None) -> dict:
    reading = seo.quote_understanding(quote, {})
    verified = seo.verify_subject_tags(reading, quote=quote, client=client or FakeSuggest())
    return {"exact_quote": quote, "ai_shorts": {**reading, **verified}}


def _plan(quote: str) -> dict:
    return {
        "quote": quote, "language": "english", "parts": 1, "total_seconds": 8,
        "mood": {"feeling": "quiet", "visual_metaphor": "a person walking alone at dusk", "keywords": []},
        "shots": [], "generation_source": "fallback", "provider": {}, "checks": {"passed": True},
    }


class SelectorPathTests(unittest.TestCase):
    def test_a_short_with_no_research_and_no_writer_tags_still_has_the_fixed_tags(self):
        brief = {"video_format": "youtube_shorts", "content": SANTA}
        tags, evidence = select_final_tags({}, generated_tags=[], title="Santa", script=SANTA, creator_brief=brief,
                                           is_short=True)
        self.assertEqual(tags, FIXED)
        self.assertEqual(evidence["fixed_tags"], FIXED)
        self.assertEqual(evidence["rejected_candidates"], [])
        final, checked = _confirm(tags, evidence, FakeSuggest())
        self.assertEqual(final, FIXED)
        self.assertEqual([row["classification"] for row in checked["selected_keywords"]], ["platform_format"] * 2)

    def test_the_format_is_read_from_the_brief_when_the_flag_is_not_passed(self):
        brief = {"video_format": "youtube_shorts", "content": SANTA}
        tags, _ = select_final_tags({}, generated_tags=["santa sleigh"], title="Santa", script=SANTA, creator_brief=brief)
        self.assertEqual(tags, ["santa sleigh", "yt", "shorts"])

    def test_writer_tags_in_any_order_end_with_the_fixed_tags(self):
        brief = {"video_format": "youtube_shorts", "content": SANTA}
        for generated in (["shorts", "santa sleigh", "yt"], ["YT", "Shorts", "#shorts", "santa sleigh"],
                          ["yt", "shorts"], ["yt shorts", "santa sleigh"]):
            with self.subTest(generated=generated):
                tags, evidence = select_final_tags({}, generated_tags=generated, title="Santa", script=SANTA,
                                                   creator_brief=brief, is_short=True)
                self.assertEqual(tags[-2:], FIXED)
                self.assertEqual(tags.count("yt"), 1)
                self.assertEqual(tags.count("shorts"), 1)
                self.assertFalse({"yt", "shorts"} & {item["keyword"] for item in evidence["rejected_candidates"]})

    def test_the_deterministic_fallback_packages_end_with_the_fixed_tags(self):
        script = ("the quote is- Stop explaining yourself to people who already decided to misunderstand you. "
                  "and the video is- a person walking alone on a rainy street at night, neon reflections, slow motion")
        brief = build_creator_brief(script=script, video_format="youtube_shorts")
        for package in (_content_specific_fallback(brief.get("topic") or "", [], brief),
                        _safe_minimal_package(brief.get("topic") or "", brief)):
            with self.subTest(title=package.get("title")):
                tags, evidence = select_final_tags({}, generated_tags=package.get("tags") or [],
                                                   title=str(package.get("title") or ""), script=script,
                                                   creator_brief=brief, is_short=True)
                self.assertEqual(tags[-2:], FIXED)
                final, checked = _confirm(tags, evidence)  # suggestions are off in tests: nothing can be asked
                self.assertEqual(final, tags)
                self.assertIn(checked["tag_demand_check"]["status"], {"disabled", "not_needed"})
                for tag in final[:-2]:
                    self.assertEqual(checked["tag_demand_states"][tag], DEMAND_NOT_ASKED)

    def test_synchronising_to_any_final_list_keeps_fixed_rows_as_fixed_rows(self):
        brief = {"video_format": "youtube_shorts", "content": SANTA}
        tags, evidence = select_final_tags({}, generated_tags=["santa sleigh"], title="Santa", script=SANTA,
                                           creator_brief=brief, is_short=True)
        # Evidence where a candidate row for "shorts" exists must not turn the fixed tag into a subject tag.
        evidence["candidates"] = [{"keyword": "shorts", "classification": "long_tail", "keyword_relevance_score": 80,
                                   "source_support_score": 100}]
        synced = synchronize_tag_evidence(evidence, ["yt", "shorts"])
        self.assertEqual([(row["keyword"], row["classification"], row["demand_state"]) for row in synced["selected_keywords"]],
                         [("yt", "platform_format", DEMAND_FIXED), ("shorts", "platform_format", DEMAND_FIXED)])
        self.assertEqual(synced["tag_demand_summary"], {"searched": 0, "not_found": 0, "not_asked": 0})


class AiShortsPathTests(unittest.TestCase):
    def test_the_ai_shorts_tags_end_with_the_fixed_tags_before_and_after_the_final_check(self):
        for quote in (HEART, PROUD, USEFUL):
            with self.subTest(quote=quote):
                tags, evidence = seo.final_tags(_ai_brief(quote), ["pretend", "yt", "shorts"], {}, quote=quote)
                self.assertEqual(tags[-2:], FIXED)
                fake = FakeSuggest()
                final, checked = _confirm(tags, evidence, fake)
                # Every theme was already checked when the quote was read: nothing new to ask, nothing lost.
                self.assertEqual(fake.asked, [])
                self.assertEqual(final, tags)
                self.assertEqual(checked["selected_tags"], tags)
                for tag in final[:-2]:
                    self.assertEqual(checked["tag_demand_states"][tag], DEMAND_SEARCHED)
                self.assertEqual(checked["tag_demand_states"]["yt"], DEMAND_FIXED)
                self.assertEqual(checked["tag_demand_summary"]["searched"], len(final) - 2)

    def test_ai_shorts_rows_keep_their_validation_and_support_through_the_final_check(self):
        tags, evidence = seo.final_tags(_ai_brief(HEART, FakeSuggest(untyped=("hiding",))), [], {}, quote=HEART)
        final, checked = _confirm(tags, evidence, FakeSuggest())
        before = {row["keyword"]: row for row in evidence["selected_keywords"]}
        after = {row["keyword"]: row for row in checked["selected_keywords"]}
        for tag in final[:-2]:
            self.assertTrue(after[tag]["demand_validated"])
            self.assertEqual(after[tag]["source_support_score"], before[tag]["source_support_score"])
            self.assertEqual(after[tag]["keyword_relevance_score"], before[tag]["keyword_relevance_score"])

    def test_unverified_ai_shorts_tags_are_not_dropped_when_nothing_can_be_asked(self):
        for client in (FakeSuggest(status="disabled"), FakeSuggest(status="unavailable")):
            with self.subTest(status=client.status):
                tags, evidence = seo.final_tags(_ai_brief(PROUD, client), [], {}, quote=PROUD)
                self.assertGreaterEqual(len(tags), 5)
                final, checked = _confirm(tags, evidence, FakeSuggest(status=client.status))
                self.assertEqual(final, tags)
                self.assertEqual(set(checked["tag_demand_states"][tag] for tag in final[:-2]), {DEMAND_NOT_ASKED})

    def test_a_selector_phrase_that_topped_up_the_list_is_asked_about_now(self):
        # A reading with no theme tag of its own (round 2: unfound themes are otherwise kept up to three).
        brief = {"exact_quote": PROUD, "ai_shorts": {**seo.quote_understanding(PROUD, {}), "subject_tags": []}}
        tags, evidence = seo.final_tags(brief, ["useful", "hard work quotes", "yt", "shorts"], {}, quote=PROUD)
        self.assertEqual(tags, ["hard work quotes", "yt", "shorts"])
        fake = FakeSuggest()
        final, checked = _confirm(tags, evidence, fake)
        self.assertEqual(fake.asked, ["hard work quotes"])
        self.assertEqual(final, tags)
        self.assertEqual(checked["tag_demand_states"]["hard work quotes"], DEMAND_SEARCHED)

    def test_the_whole_ai_shorts_package_ends_with_the_fixed_tags_with_gemini_off(self):
        for quote in (HEART, PROUD):
            with self.subTest(quote=quote), tempfile.TemporaryDirectory() as folder, \
                    patch.object(gemini_client, "is_available", return_value=False), \
                    patch.object(seo, "suggest_client", return_value=FakeSuggest()), \
                    patch.object(ai_shorts, "_plan_flow_shots", return_value=_plan(quote)):
                package = ai_shorts.generate_ai_short(HistoryStore(str(Path(folder) / "a.db")), quote=quote, parts=1)["package"]
                self.assertEqual(list(package["tags"])[-2:], FIXED)
                self.assertEqual(list(package["tags"]).count("yt"), 1)


class GeneratedPackagePathTests(unittest.TestCase):
    """The whole Creator pipeline for a Short, with Gemini off: the local fallback ships."""

    def _run(self, script, video_format="youtube_shorts"):
        brief = build_creator_brief(script=script, video_format=video_format)
        research = {"history_store": HistoryStore(":memory:"), "youtube_results": [], "keyword_signals": [],
                    "entity_signals": [], "top_opportunities": [], "upload_timing": {}, "thumbnail_intelligence": {}}
        with patch("win_engine.generation.strategy_engine.write_multilang_packages_with_source",
                   return_value=({"english": None}, "fallback")), \
             patch("win_engine.generation.strategy_engine.last_generation_diagnostics", return_value={}), \
             patch.object(gemini_client, "is_available", return_value=False), \
             patch("win_engine.generation.quality_refinement.generate_one", return_value=None):
            return generate_seo_suggestions(script, research, context={
                "language": "english", "region": "global", "creator_brief": brief,
            })

    def test_the_fallback_short_ends_with_the_fixed_tags_and_never_lists_them_as_rejected(self):
        for script in (SANTA, "the quote is- Stop explaining yourself to people who already decided to misunderstand you."):
            with self.subTest(script=script[:30]):
                response = self._run(script)
                tags = list(response["tags"])
                self.assertEqual(tags[-2:], FIXED, tags)
                self.assertEqual(tags.count("yt"), 1)
                evidence = response["keyword_research"]
                self.assertEqual([row["keyword"] for row in evidence["selected_keywords"]][-2:], FIXED)
                self.assertFalse({"yt", "shorts"} & {str(item.get("keyword")) for item in evidence.get("rejected_candidates") or []})

    def test_a_long_form_fallback_does_not_get_them(self):
        script = ("In this video I show you how to make cold brew coffee at home without any special equipment. "
                  "You only need coarse ground coffee, a large mason jar, and cold water. Mix one cup of coffee "
                  "grounds with four cups of water, stir, and let it steep in the fridge for 12 to 18 hours. Then "
                  "strain it twice and compare it side by side with regular hot brewed coffee.")
        tags = list(self._run(script, video_format="tutorial")["tags"])
        self.assertFalse({"yt", "shorts"} & set(tags), tags)
