"""Which channel a package is for (GATE_V3_PLAN 3.6, WP6a).

The app stores one connected channel. A package for another channel must not
be written from the connected channel's learning examples, compared with its
titles, or given its upload timing; the brief records the channel so History
keeps it and later packages for the same channel are compared with each other.
"""

from __future__ import annotations

import os
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import MagicMock, patch

from fastapi.testclient import TestClient
from pydantic import ValidationError

from win_engine.analysis.creator_brief import (
    CHANNEL_FIELDS,
    apply_channel_scope,
    brief_channel,
    build_creator_brief,
    channel_fields,
    channel_key,
    resolve_channel_scope,
    saved_for_same_channel,
)
from win_engine.analysis.strategy_layer import build_upload_timing
from win_engine.api import routes
from win_engine.api.app import create_app
from win_engine.core.config import Settings
from win_engine.core.schemas import (
    AiShortsGenerateRequest,
    AnalyzeRequest,
    AnalyzeResponse,
    AnalyzeUploadResponse,
    GenerateFromDemandRequest,
    GenerateIdeaRequest,
)
from win_engine.feedback.history_store import HistoryStore
from win_engine.feedback.intelligence_store import IntelligenceStore
from win_engine.generation import strategy_engine
from win_engine.generation.seo_generator import generate_seo_suggestions
from win_engine.ingestion import cache as cache_module
from win_engine.ingestion import research_service
from win_engine.ingestion.research_service import ResearchService, upload_timing_for_channel
from win_engine.llm import seo_writer

NOW = datetime.now(timezone.utc).isoformat()
QUOTES = {"id": "UC-QUOTES-1", "title": "Kind of Lost"}
SCIENCE = "What If Lab"
SUBWAY = (
    "If every human vanished, New York's subway could start flooding on a perfectly sunny day. Look at the tracks. "
    "Water seeps in, even when it isn't raining. On a typical day, the pumps pull out about thirteen million gallons. "
    "As parts of the power grid fail, and pumps shut down, that water starts to collect."
)
CHENNAI = (
    "Imagine leaving footprints in snow on Marina Beach. A December night in Chennai usually gets down to around "
    "22 degrees Celsius. In this version, the air gets cold enough for snow. The first flakes vanish on the warm road."
)
# What the connected quotes channel's learning looks like when it has a pattern
# to show: the summary and cohort that put "3 leading videos from 39 comparable
# linked videos" on five science packages.
QUOTE_LEADER = "It hurts because it mattered 💔"
QUOTES_LEARNING = {
    "learning_allowed": True, "confidence": "early_signal", "confidence_label": "Early signal",
    "sample_size": 39, "linked_video_count": 39,
    "best_videos": [{"title": QUOTE_LEADER, "views": 5200, "average_view_percentage": 71.0,
                     "title_attribution": "observed", "actual_tags": ["sad quotes"]}],
    "pattern_signal": {"status": "pattern", "reason": "the top three lead the rest."},
    "recommendation": "Short first-person quotes led this cohort.",
}
QUOTES_COHORT = {"learning_allowed": True, "sample_size": 39, "snapshot_window": "24h",
                 "confidence_label": "Early signal"}


def connect_channel(store: HistoryStore, channel: dict[str, str] = QUOTES) -> None:
    # What YouTubeChannelService._save_connection stores, without OAuth.
    with store._connect() as connection:
        connection.execute(
            """INSERT INTO youtube_channel_connection
               (id, encrypted_refresh_token, channel_id, channel_title, connected_at, updated_at)
               VALUES (1, 'token', ?, ?, ?, ?)
               ON CONFLICT(id) DO UPDATE SET channel_id = excluded.channel_id, channel_title = excluded.channel_title""",
            (channel["id"], channel["title"], NOW, NOW),
        )


def save_run(store: HistoryStore, title: str, *, script: str | None = None, channel: dict[str, str] | None = None,
             brief: bool = True) -> int:
    """A saved package; ``channel`` is the brief's channel fields, None for a package from before the field."""
    payload: dict = {"title": title}
    if brief:
        payload["creator_brief"] = {"content": script or title, **(channel or {})}
    return store.record_analysis_run(
        script or f"script of {title}", "SEARCH", "story", title, 7, "LOW", "WORKABLE", 40, payload=payload,
    )


class _StoreCase(unittest.TestCase):
    def setUp(self) -> None:
        self.dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.dir.cleanup)
        self.path = str(Path(self.dir.name) / "channel.db")
        self.store = HistoryStore(self.path)


class ScopeResolutionTests(unittest.TestCase):
    def test_scope_table(self):
        cases = [
            # target, connected channel, scope
            ("", QUOTES, "connected"),
            ("   ", QUOTES, "connected"),
            # Round 2 (REVIEW2 m5): only the handle sign names no channel. The request schema refuses it
            # (422); a caller past the schema gets "other", never the connected channel's history.
            ("@", QUOTES, "other"),
            ("@ ", QUOTES, "other"),
            ("Kind of Lost", QUOTES, "connected"),
            ("kind of lost", QUOTES, "connected"),
            ("KIND  OF\tLOST", QUOTES, "connected"),
            ("@KindOfLost", QUOTES, "connected"),            # the handle of a title, spaces ignored
            ("@ kind of lost", QUOTES, "connected"),
            ("UC-QUOTES-1", QUOTES, "connected"),
            ("uc-quotes-1", QUOTES, "connected"),
            ("https://www.youtube.com/@kindoflost", QUOTES, "connected"),
            ("https://youtube.com/@KindOfLost/shorts", QUOTES, "connected"),
            ("youtube.com/channel/UC-QUOTES-1", QUOTES, "connected"),
            ("m.youtube.com/channel/UC-QUOTES-1?si=abc", QUOTES, "connected"),
            (SCIENCE, QUOTES, "other"),
            ("Kind of Lost 2", QUOTES, "other"),              # a near name is another channel
            ("Lost", QUOTES, "other"),
            ("Kind of", QUOTES, "other"),
            ("https://www.youtube.com/@whatiflab", QUOTES, "other"),
            ("", None, "none_connected"),
            ("  ", {}, "none_connected"),
            ("", {"id": None, "title": None}, "none_connected"),   # a connection not identified yet
            ("", {"id": "", "title": "   "}, "none_connected"),
            (SCIENCE, None, "other"),
            ("Kind of Lost", None, "other"),                  # no channel is connected to be it
            ("@mychannel", {"id": "UC1", "title": "Something Else", "handle": "@MyChannel"}, "connected"),
            ("mychannel", {"id": "UC1", "title": "Something Else", "custom_url": "@mychannel"}, "connected"),
        ]
        for target, connected, expected in cases:
            with self.subTest(target=target, connected=connected):
                self.assertEqual(resolve_channel_scope(target, connected), expected)

    def test_values_that_are_not_text_do_not_raise(self):
        for target in (None, 0, 42, ["Kind of Lost"], {"title": "x"}):
            with self.subTest(target=target):
                self.assertIn(resolve_channel_scope(target, QUOTES), {"connected", "other"})
        self.assertEqual(resolve_channel_scope("", "Kind of Lost"), "none_connected")
        self.assertEqual(resolve_channel_scope(None, None), "none_connected")

    def test_channel_key_ignores_case_spaces_and_the_handle_sign_only(self):
        self.assertEqual(channel_key("  @Kind Of  Lost "), "kindoflost")
        self.assertEqual(channel_key("Kind-of-Lost"), "kind-of-lost")   # punctuation is part of a name
        self.assertNotEqual(channel_key("Kind of Lost"), channel_key("Kind of Lost!"))
        self.assertEqual(channel_key(None), "")

    def test_channel_fields_name_the_channel_as_it_was_known(self):
        self.assertEqual(channel_fields("", QUOTES), {
            "target_channel": "", "channel_scope": "connected", "channel_id": "UC-QUOTES-1", "channel_title": "Kind of Lost"})
        self.assertEqual(channel_fields("@kindoflost", QUOTES), {
            "target_channel": "@kindoflost", "channel_scope": "connected", "channel_id": "UC-QUOTES-1",
            "channel_title": "Kind of Lost"})
        self.assertEqual(channel_fields(f"  {SCIENCE}\n", QUOTES), {
            "target_channel": SCIENCE, "channel_scope": "other", "channel_id": "", "channel_title": SCIENCE})
        self.assertEqual(channel_fields("", None), {
            "target_channel": "", "channel_scope": "none_connected", "channel_id": "", "channel_title": ""})
        # A name far past the request limit is cut, never stored whole.
        self.assertEqual(len(channel_fields("x" * 500, QUOTES)["target_channel"]), 120)


class BriefTests(unittest.TestCase):
    def test_the_brief_keeps_the_channel_and_its_completeness_does_not_change(self):
        plain = build_creator_brief(script=SUBWAY)
        scoped = build_creator_brief(script=SUBWAY, channel=channel_fields(SCIENCE, QUOTES))
        self.assertEqual((scoped["target_channel"], scoped["channel_scope"]), (SCIENCE, "other"))
        self.assertEqual({key: scoped[key] for key in CHANNEL_FIELDS}, channel_fields(SCIENCE, QUOTES))
        # Where the video goes is not a fact about the video.
        self.assertEqual(scoped["completeness"], plain["completeness"])
        self.assertEqual(scoped["field_provenance"], plain["field_provenance"])
        self.assertEqual({key: value for key, value in scoped.items() if key not in CHANNEL_FIELDS}, plain)

    def test_a_brief_that_states_no_channel_stays_as_it_was(self):
        plain = build_creator_brief(script=SUBWAY)
        self.assertFalse(set(CHANNEL_FIELDS) & set(plain))
        self.assertEqual(brief_channel(plain)["channel_scope"], "")
        self.assertEqual(brief_channel(None), dict.fromkeys(CHANNEL_FIELDS, ""))

    def test_an_invalid_scope_is_not_stored_or_read(self):
        brief = build_creator_brief(script=SUBWAY, channel={"target_channel": SCIENCE, "channel_scope": "everyone"})
        self.assertNotIn("channel_scope", brief)
        self.assertEqual(brief_channel({"channel_scope": "OTHER", "target_channel": SCIENCE})["channel_scope"], "")
        self.assertEqual(brief_channel({"channel_scope": ["other"]})["channel_scope"], "")

    def test_apply_channel_scope_returns_a_copy(self):
        plain = build_creator_brief(script=SUBWAY)
        scoped = apply_channel_scope(plain, SCIENCE, QUOTES)
        self.assertNotIn("channel_scope", plain)
        self.assertEqual(scoped["channel_scope"], "other")


class SameChannelTests(unittest.TestCase):
    def test_which_saved_packages_count_for_which_request(self):
        science = channel_fields(SCIENCE, QUOTES)
        science_handle = channel_fields("@whatiflab", QUOTES)
        other_science = channel_fields("Deep Sea Facts", QUOTES)
        quotes = channel_fields("", QUOTES)
        quotes_named = channel_fields("@kindoflost", QUOTES)
        none = channel_fields("", None)
        legacy = None
        science_connected = channel_fields("", {"id": "UC-SCI-9", "title": SCIENCE})
        cases = [
            # saved, current, counted
            (science, science, True),
            (science_handle, science, True),          # the same channel, written as a handle
            (other_science, science, False),
            (quotes, science, False),
            (legacy, science, False),                  # a package that never said is not claimed for another channel
            (none, science, False),
            (science_connected, science, True),        # saved while that channel was the connected one
            (science_connected, channel_fields("UC-SCI-9", QUOTES), True),
            (quotes, quotes, True),
            (quotes_named, quotes, True),
            (legacy, quotes, True),                    # as before the field existed
            (none, quotes, True),
            (science, quotes, False),
            (science, science_connected, True),        # that channel is connected now
            (quotes, science_connected, False),        # a different connected channel's packages
            (legacy, none, True),
            (quotes, none, True),
            (science, none, False),
        ]
        for saved, current, expected in cases:
            with self.subTest(saved=saved, current=current):
                self.assertIs(saved_for_same_channel(saved, current), expected)


class SchemaTests(unittest.TestCase):
    def test_target_channel_defaults_to_empty_and_is_cleaned(self):
        self.assertEqual(AnalyzeRequest(script="A script").target_channel, "")
        self.assertEqual(AnalyzeRequest(script="A script", target_channel=f"  {SCIENCE} \n").target_channel, SCIENCE)
        self.assertEqual(AnalyzeRequest(script="A script", target_channel="What\tIf\n Lab").target_channel, SCIENCE)
        self.assertEqual(AnalyzeRequest(script="A script", target_channel="   ").target_channel, "")
        self.assertEqual(len(AnalyzeRequest(script="A script", target_channel="x" * 120).target_channel), 120)
        # Padding is stripped before the length is judged.
        self.assertEqual(len(AnalyzeRequest(script="A script", target_channel=" " * 50 + "x" * 120).target_channel), 120)

    def test_too_long_or_non_text_values_are_refused(self):
        for value in ("x" * 121, 42, None, ["Kind of Lost"], {"title": "x"}, True):
            with self.subTest(value=value):
                with self.assertRaises(ValidationError):
                    AnalyzeRequest(script="A script", target_channel=value)

    def test_every_generation_request_carries_the_field(self):
        self.assertEqual(GenerateIdeaRequest().target_channel, "")
        self.assertEqual(GenerateIdeaRequest(target_channel=f" {SCIENCE} ").target_channel, SCIENCE)
        self.assertEqual(GenerateFromDemandRequest().target_channel, "")
        self.assertEqual(GenerateFromDemandRequest(target_channel=SCIENCE).target_channel, SCIENCE)
        self.assertEqual(AiShortsGenerateRequest(quote="A quiet line to keep").target_channel, "")
        self.assertEqual(AiShortsGenerateRequest(quote="A quiet line to keep", target_channel=SCIENCE).target_channel, SCIENCE)
        for model in (GenerateIdeaRequest, GenerateFromDemandRequest):
            with self.subTest(model=model.__name__), self.assertRaises(ValidationError):
                model(target_channel="x" * 121)
        # The AI Shorts page still refuses a misspelled field.
        with self.assertRaises(ValidationError):
            AiShortsGenerateRequest(quote="A quiet line to keep", target_chanel=SCIENCE)

    def test_the_response_keeps_the_checklist_and_every_gate_field(self):
        fields = {name: field for name, field in AnalyzeResponse.model_fields.items() if field.is_required()}
        values = {}
        for name, field in fields.items():
            kind = str(field.annotation)
            values[name] = [] if "List" in kind else {} if "Dict" in kind else "text"
        gate = {
            "verdict": "YELLOW", "rules_version": "v3-2026-12", "summary": "One plain sentence.",
            "sections": {
                "format": {"status": "pass", "notes": []},
                "accuracy": {"status": "not_verified", "checked_by": ["rules"],
                             "rejected": [{"kind": "title", "text": "x", "code": "number_not_in_source", "reason": "r"}]},
                "tags": {"status": "pass", "searched": 3, "not_searched": 0, "fixed": ["yt", "shorts"]},
            },
            "required_shorts_tags_checked": True, "a_field_added_later": {"nested": [1, 2, {"deep": None}]},
        }
        checklist = [{"id": "captions", "label": "Add captions", "status": "action", "detail": "d", "source": "s"}]
        for model in (AnalyzeResponse, AnalyzeUploadResponse):
            extra = {"upload_description": "d", "description_footer": ""} if model is AnalyzeUploadResponse else {}
            with self.subTest(model=model.__name__):
                dumped = model(**values, **extra, generation_quality=gate, upload_checklist=checklist).model_dump()
                self.assertEqual(dumped["generation_quality"], gate)
                self.assertEqual(dumped["upload_checklist"], checklist)
                self.assertEqual(model(**values, **extra).model_dump()["upload_checklist"], [])


class RecentTitleTests(_StoreCase):
    def titles(self, channel=None):
        return strategy_engine._titles_of_other_videos(self.store, "a new script", channel=channel)

    def test_another_channels_request_sees_only_that_channels_packages(self):
        connect_channel(self.store)
        save_run(self.store, "Legacy quote title", brief=False)
        save_run(self.store, "Quote for the connected channel", channel=channel_fields("", QUOTES))
        save_run(self.store, "What if the Moon vanished?", channel=channel_fields(SCIENCE, QUOTES))
        save_run(self.store, "What if the Sun went dark?", channel=channel_fields("@WhatIfLab", QUOTES))
        save_run(self.store, "Deep sea pressure", channel=channel_fields("Deep Sea Facts", QUOTES))

        recent, published = self.titles(channel_fields(SCIENCE, QUOTES))
        self.assertEqual(sorted(recent), ["What if the Moon vanished?", "What if the Sun went dark?"])
        self.assertEqual(published, [])

    def test_the_connected_channels_request_leaves_other_channels_packages_out(self):
        connect_channel(self.store)
        save_run(self.store, "Legacy quote title", brief=False)
        save_run(self.store, "Quote for the connected channel", channel=channel_fields("", QUOTES))
        save_run(self.store, "What if the Moon vanished?", channel=channel_fields(SCIENCE, QUOTES))

        for current in (channel_fields("", QUOTES), channel_fields("Kind of Lost", QUOTES), None):
            with self.subTest(current=current):
                recent, _ = self.titles(current)
                self.assertEqual(sorted(recent), ["Legacy quote title", "Quote for the connected channel"])

    def test_without_any_channel_field_the_lists_are_what_they_always_were(self):
        for title in ("First", "Second", "Third"):
            save_run(self.store, title, brief=False)
        self.assertEqual(sorted(self.titles()[0]), ["First", "Second", "Third"])
        self.assertEqual(sorted(self.titles(channel_fields("", None))[0]), ["First", "Second", "Third"])

    def test_a_rerun_of_the_same_script_is_still_left_out_per_channel(self):
        science = channel_fields(SCIENCE, QUOTES)
        save_run(self.store, "What if the Moon vanished?", script="a new script", channel=science)
        save_run(self.store, "What if the Sun went dark?", channel=science)
        self.assertEqual(self.titles(science)[0], ["What if the Sun went dark?"])

    def test_published_titles_follow_the_channel_too(self):
        connect_channel(self.store)
        science = channel_fields(SCIENCE, QUOTES)
        quote_run = save_run(self.store, "Quote package", channel=channel_fields("", QUOTES))
        science_run = save_run(self.store, "Science package", channel=science)
        # Linked without the science channel's sign-in, so the link is unverified:
        # exactly the link the connected channel's list used to include.
        self.store.link_published_video(quote_run, "quotevid001", NOW, selected_title="Published quote")
        self.store.link_published_video(science_run, "sciencev001", NOW, selected_title="Published science")

        self.assertEqual(self.titles(science)[1], ["Published science"])
        self.assertEqual(self.titles(channel_fields("", QUOTES))[1], ["Published quote"])
        self.assertEqual(self.titles(None)[1], ["Published quote"])

    def test_a_package_saved_for_a_channel_that_is_connected_now_counts_as_its_own(self):
        save_run(self.store, "What if the Moon vanished?", channel=channel_fields(SCIENCE, QUOTES))
        science_connected = {"id": "UC-SCI-9", "title": SCIENCE}
        connect_channel(self.store, science_connected)
        self.assertEqual(self.titles(channel_fields("", science_connected))[0], ["What if the Moon vanished?"])

    def test_a_store_that_cannot_say_gives_another_channel_nothing(self):
        save_run(self.store, "What if the Moon vanished?", channel=channel_fields(SCIENCE, QUOTES))
        save_run(self.store, "Quote title", channel=channel_fields("", QUOTES))
        with patch.object(strategy_engine, "_saved_run_channels", return_value={}):
            # Unknown is never read as "this other channel's".
            self.assertEqual(self.titles(channel_fields(SCIENCE, QUOTES)), ([], []))

    def test_a_payload_that_is_not_json_does_not_break_the_lists(self):
        run = save_run(self.store, "Broken payload")
        save_run(self.store, "What if the Moon vanished?", channel=channel_fields(SCIENCE, QUOTES))
        with self.store._connect() as connection:
            connection.execute("UPDATE analysis_runs SET payload_json = '{not json' WHERE id = ?", (run,))
            connection.execute(
                "INSERT INTO analysis_runs (query, created_at, title) VALUES ('no payload', ?, 'No payload')", (NOW,))
        self.assertEqual(self.titles(channel_fields(SCIENCE, QUOTES))[0], ["What if the Moon vanished?"])
        self.assertEqual(sorted(self.titles(None)[0]), ["Broken payload", "No payload"])


class _WriterCase(_StoreCase):
    """build_seo_package with the connected channel's learning present and the writer captured."""

    def setUp(self) -> None:
        super().setUp()
        connect_channel(self.store)
        self.learning = MagicMock(side_effect=lambda *args, **kwargs: {**QUOTES_LEARNING})
        self.cohort = MagicMock(side_effect=lambda *args, **kwargs: dict(QUOTES_COHORT))
        self.writer_inputs: list[dict] = []
        for patcher in (
            patch.object(strategy_engine, "channel_performance_learning", self.learning),
            patch.object(HistoryStore, "cohort_analytics", self.cohort),
            patch.object(strategy_engine, "write_multilang_packages_with_source", side_effect=self.fake_writer),
        ):
            patcher.start()
            self.addCleanup(patcher.stop)

    def fake_writer(self, script, **kwargs):
        self.writer_inputs.append(kwargs)
        title = "What if humans vanished? NYC's subway could flood on a sunny day"
        return ({"english": {
            "title": title, "variants": [title, "Why NYC Subways Could Flood on a Sunny Day"],
            "description": "If every human vanished, New York's subway could start flooding on a perfectly sunny day.",
            "tags": ["new york subway"], "hashtags": ["#shorts"],
        }}, "gemini")

    def build(self, target_channel: str = "", *, connected=QUOTES, script: str = SUBWAY, stated: bool = True):
        brief = build_creator_brief(
            script=script, video_format="youtube_shorts", duration_seconds=40,
            channel=channel_fields(target_channel, connected) if stated else None,
        )
        research = {"language_context": {"language": "english"}, "creator_brief": brief,
                    "youtube_results": [], "keyword_signals": [], "entity_signals": [], "top_opportunities": []}
        return strategy_engine.build_seo_package("SEARCH", script, research, self.store)


class WriterInputTests(_WriterCase):
    def test_another_channel_gets_no_learning_examples_or_cohort(self):
        save_run(self.store, "Quote for the connected channel", channel=channel_fields("", QUOTES))
        save_run(self.store, "What if the Moon vanished?", channel=channel_fields(SCIENCE, QUOTES))
        package = self.build(SCIENCE)

        # The connected channel's learning is not even read.
        self.learning.assert_not_called()
        self.cohort.assert_not_called()
        given = self.writer_inputs[0]["channel_learning"]
        self.assertEqual(given["best_videos"], [])
        self.assertFalse(given["learning_allowed"])
        self.assertFalse(given["cohort"]["learning_allowed"])
        self.assertEqual(given["cohort"]["sample_size"], 0)
        self.assertEqual(given["recent_titles"], ["What if the Moon vanished?"])
        block = seo_writer._build_channel_learning_block(given)
        self.assertNotIn(QUOTE_LEADER, block)
        self.assertNotIn("Channel Insight", block)
        self.assertNotIn("Personal evidence", block)
        self.assertNotIn("Quote for the connected channel", block)
        self.assertIn("What if the Moon vanished?", block)

        used = package["personalization"]
        self.assertEqual(used["status"], "other_channel_not_applied")
        self.assertEqual((used["examples_supplied"], used["sample_size"], used["evidence_source"]), (0, 0, "none"))
        self.assertFalse(used["learning_allowed"])
        self.assertIn(SCIENCE, used["reason"])
        self.assertEqual(used["reason"], used["message"])
        self.assertNotIn("39", used["message"])
        self.assertNotIn("leading video", used["message"])
        for variant in package["title_variants"]:
            self.assertEqual(variant["evidence_used"]["status"], "other_channel_not_applied")
        for item in package["title_thumbnail_packages"]:
            self.assertEqual(item["evidence_used"]["status"], "other_channel_not_applied")

        trace = package["generation_trace"]
        self.assertEqual(trace["channel_scope"], "other")
        history = trace["channel_history"]
        self.assertEqual((history["scope"], history["applied"], history["target_channel"]), ("other", False, SCIENCE))
        self.assertEqual(history["label"], f"Channel history: not applied (other channel: {SCIENCE})")
        self.assertEqual(history["evidence_status"], "other_channel_not_applied")
        self.assertEqual(history["titles_compared"], {"recent_generated": 1, "published": 0})
        self.assertEqual((package["channel_scope"], package["channel"]["target_channel"]), ("other", SCIENCE))
        self.assertEqual(package["channel_learning"]["best_videos"], [])

    def test_the_connected_channel_is_written_as_before(self):
        save_run(self.store, "Quote for the connected channel", channel=channel_fields("", QUOTES))
        save_run(self.store, "What if the Moon vanished?", channel=channel_fields(SCIENCE, QUOTES))
        for target in ("", "Kind of Lost", "@kindoflost", "UC-QUOTES-1"):
            with self.subTest(target=target):
                self.writer_inputs.clear()
                package = self.build(target)
                given = self.writer_inputs[0]["channel_learning"]
                self.assertEqual(given["best_videos"], QUOTES_LEARNING["best_videos"])
                self.assertEqual(given["cohort"], QUOTES_COHORT)
                self.assertIn(QUOTE_LEADER, seo_writer._build_channel_learning_block(given))
                self.assertIn("Quote for the connected channel", given["recent_titles"])
                self.assertNotIn("What if the Moon vanished?", given["recent_titles"])
                used = package["personalization"]
                self.assertEqual((used["status"], used["examples_supplied"], used["sample_size"]),
                                 ("examples_supplied", 1, 39))
                # Exactly what evidence_trace says of the same learning: nothing added or reworded.
                self.assertEqual(used, strategy_engine.evidence_trace(given, generation_source="gemini"))
                history = package["generation_trace"]["channel_history"]
                self.assertEqual((history["scope"], history["applied"], history["evidence_status"]),
                                 ("connected", True, "examples_supplied"))
                self.assertEqual(history["label"], "Channel history: applied (Kind of Lost)")
                self.assertEqual(package["channel_scope"], "connected")
        self.assertTrue(self.learning.called and self.cohort.called)

    def test_a_brief_that_states_no_channel_is_the_connected_channels(self):
        package = self.build(stated=False)
        self.assertEqual(self.writer_inputs[0]["channel_learning"]["best_videos"], QUOTES_LEARNING["best_videos"])
        self.assertEqual(package["personalization"]["status"], "examples_supplied")
        history = package["generation_trace"]["channel_history"]
        self.assertEqual((history["scope"], history["applied"], history["channel_id"]), ("connected", True, "UC-QUOTES-1"))

    def test_no_connected_channel_and_none_named_is_todays_no_channel_behaviour(self):
        with self.store._connect() as connection:
            connection.execute("DELETE FROM youtube_channel_connection WHERE id = 1")
        for stated in (True, False):
            with self.subTest(stated=stated):
                self.writer_inputs.clear()
                package = self.build("", connected=None, stated=stated)
                given = self.writer_inputs[0]["channel_learning"]
                # The learning readers still run, as they did, and find what the store holds.
                self.assertEqual(given["cohort"], QUOTES_COHORT)
                self.assertEqual(package["personalization"],
                                 strategy_engine.evidence_trace(given, generation_source="gemini"))
                history = package["generation_trace"]["channel_history"]
                self.assertEqual((history["scope"], history["applied"]), ("none_connected", False))
                self.assertEqual(history["label"], "Channel history: none (no channel connected)")

    def test_the_local_fallback_for_another_channel_still_says_why_nothing_was_applied(self):
        with patch.object(strategy_engine, "write_multilang_packages_with_source", return_value=({}, "fallback")):
            package = self.build(SCIENCE)
        self.assertEqual(package["generation_source"], "fallback")
        self.assertEqual(package["personalization"]["status"], "other_channel_not_applied")
        self.assertEqual(package["generation_trace"]["channel_history"]["scope"], "other")
        self.learning.assert_not_called()

    def test_the_run_is_saved_with_its_channel(self):
        package = self.build(SCIENCE)
        saved = self.store.history_run(package["history_run_id"])["package"]
        self.assertEqual((saved["creator_brief"]["target_channel"], saved["creator_brief"]["channel_scope"]),
                         (SCIENCE, "other"))
        self.assertEqual(saved["personalization"]["status"], "other_channel_not_applied")
        self.assertEqual(saved["generation_trace"]["channel_history"]["scope"], "other")
        # And the next package for that channel is compared with it.
        recent, _ = strategy_engine._titles_of_other_videos(
            self.store, "another science script", channel=channel_fields("@whatiflab", QUOTES))
        self.assertEqual(recent, [package["title"]])


class TimingTests(unittest.TestCase):
    OWNED = {
        "latest_sync": {"timezone": "Asia/Kolkata", "audience_activity": {"status": "available", "hours": [22, 23]}},
        "videos": [{"video_id": f"v{index}", "published_at": "2026-12-16T17:00:00Z", "views": 1000 + index}
                   for index in range(50)],
    }

    def timing(self, brief):
        history = MagicMock()
        history.owned_performance_summary.return_value = self.OWNED
        with patch.object(research_service, "build_upload_timing", wraps=build_upload_timing) as timing:
            result = upload_timing_for_channel(
                [], region="india", creator_brief=brief, short_form=True, timezone_name="Asia/Kolkata", history=history,
            )
        return result, timing.call_args.kwargs, history

    def test_another_channel_gets_no_owned_analytics_or_history(self):
        brief = build_creator_brief(script=SUBWAY, video_format="youtube_shorts", channel=channel_fields(SCIENCE, QUOTES))
        result, kwargs, history = self.timing(brief)
        history.owned_performance_summary.assert_not_called()
        self.assertEqual((kwargs["channel_analytics"], kwargs["historical_videos"]), ({}, []))
        self.assertIs(kwargs["owned_history_applicable"], False)
        self.assertIs(result["personalized"], False)
        self.assertEqual(result["sample_size"], 0)
        self.assertNotIn("50 owned", str(result))

    def test_the_connected_channel_gets_its_own_history_as_before(self):
        for brief in (
            build_creator_brief(script=SUBWAY, video_format="youtube_shorts", channel=channel_fields("", QUOTES)),
            build_creator_brief(script=SUBWAY, video_format="youtube_shorts", channel=channel_fields("", None)),
            build_creator_brief(script=SUBWAY, video_format="youtube_shorts"),
            None,
        ):
            with self.subTest(scope=(brief or {}).get("channel_scope")):
                _, kwargs, history = self.timing(brief)
                history.owned_performance_summary.assert_called_once()
                self.assertEqual(kwargs["channel_analytics"], self.OWNED["latest_sync"])
                self.assertEqual(kwargs["historical_videos"], self.OWNED["videos"])
                self.assertIs(kwargs["owned_history_applicable"], True)

    def test_a_timing_function_without_the_keyword_is_still_called_correctly(self):
        calls: list[dict] = []

        def old_timing(youtube_results, region="global", *, channel_analytics=None, historical_videos=None,
                       video_format="", strategy="balanced", timezone_name=None, now=None, short_form=None):
            calls.append({"channel_analytics": channel_analytics, "historical_videos": historical_videos})
            return {"personalized": bool(historical_videos)}

        brief = build_creator_brief(script=SUBWAY, channel=channel_fields(SCIENCE, QUOTES))
        history = MagicMock()
        history.owned_performance_summary.return_value = self.OWNED
        with patch.object(research_service, "build_upload_timing", old_timing):
            result = upload_timing_for_channel(
                [], region="india", creator_brief=brief, short_form=True, timezone_name=None, history=history)
        self.assertEqual(calls, [{"channel_analytics": {}, "historical_videos": []}])
        self.assertFalse(result["personalized"])

    def gather(self, brief):
        patcher = patch.dict(cache_module._SHARED_CACHES, clear=True)
        patcher.start()
        self.addCleanup(patcher.stop)
        service = ResearchService(Settings(database_path=":memory:"))
        service._youtube = MagicMock()
        service._youtube.search_videos.return_value = []
        service._youtube.runtime_state.return_value = {}
        service._history = MagicMock()
        service._history.owned_performance_summary.return_value = self.OWNED
        service._suggest = MagicMock(fetch=MagicMock(return_value={"status": "disabled"}))
        timing = MagicMock(return_value={"basis": "stub"})
        local = {name: MagicMock(return_value=value) for name, value in {
            "analyze_script_semantics": {}, "refine_research_semantics": {},
            "discover_search_opportunities": {}, "build_keyword_research": {"candidates": []},
            "demand_seed_phrases": [], "extract_keyword_signals": [], "extract_entity_signals": [],
            "analyze_thumbnails": {}, "build_research_decision": {},
            "plan_research_queries": [{"type": "primary", "query": "new york subway flooding"}],
        }.items()}
        with patch.multiple(research_service, build_upload_timing=timing, **local):
            research = service.gather(SUBWAY, creator_brief=brief)
        return research, timing.call_args.kwargs, service._history, local

    def test_research_reads_the_scope_from_the_brief(self):
        other = build_creator_brief(script=SUBWAY, channel=channel_fields(SCIENCE, QUOTES))
        research, kwargs, history, _ = self.gather(other)
        self.assertEqual(research["upload_timing"], {"basis": "stub"})
        history.owned_performance_summary.assert_not_called()
        self.assertEqual((kwargs["channel_analytics"], kwargs["historical_videos"], kwargs["owned_history_applicable"]),
                         ({}, [], False))

        connected = build_creator_brief(script=SUBWAY, channel=channel_fields("", QUOTES))
        _, kwargs, history, _ = self.gather(connected)
        history.owned_performance_summary.assert_called_once()
        self.assertEqual((kwargs["historical_videos"], kwargs["owned_history_applicable"]), (self.OWNED["videos"], True))

    def test_the_semantic_answer_is_shared_across_channels(self):
        # The channel changes nothing the model is asked, so it must not cost a second call.
        patcher = patch.dict(cache_module._SHARED_CACHES, clear=True)
        patcher.start()
        self.addCleanup(patcher.stop)
        service = ResearchService(Settings(database_path=":memory:"))
        answer = {"source": "gemini", "concept_evidence_validated": True, "primary_topic": "new york subway flooding"}
        with patch.object(research_service, "analyze_script_semantics", return_value=answer) as semantics:
            for target in ("", SCIENCE, "Deep Sea Facts"):
                brief = build_creator_brief(script=SUBWAY, channel=channel_fields(target, QUOTES))
                service._cached_semantics(SUBWAY, brief)
            service._cached_semantics(SUBWAY, build_creator_brief(script=SUBWAY))
        self.assertEqual(semantics.call_count, 1)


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
        self.briefs: list[dict] = []
        self.research_inputs: list[dict] = []

    def fake_generate(self, script, research, context):
        """Stands in for the package stage: records what it was given and saves a run with the brief."""
        brief = context["creator_brief"]
        self.briefs.append(brief)
        self.research_inputs.append(research)
        run_id = research["history_store"].record_analysis_run(
            script, "SEARCH", "story", "Title", 8, "LOW", "UNMEASURED", None,
            {"title": "Title", "creator_brief": brief},
        )
        return {"history_run_id": run_id, "title": "Title", "description": "Body", "creator_brief": brief,
                "upload_timing": research.get("upload_timing") or {}}


class RouteTests(_RouteCase):
    RESEARCH = {
        "youtube_results": [], "entity_signals": [], "top_opportunities": [], "thumbnail_intelligence": {},
        "keyword_signals": [], "research_queries": [], "research_decision": {}, "research_warnings": [],
        "cache_policy": "evergreen",
    }

    def analyze(self, body: dict, *, writer=None):
        """POST /analyze with research replaced by a stub that still computes timing the real way."""
        store, settings, gathered = self.store, self.settings, self.research_inputs

        class Research:
            def __init__(self, _settings):
                pass

            def gather(self, script, region="global", primary_language="english", creator_brief=None, **_):
                gathered.append({"creator_brief": creator_brief})
                return {**RouteTests.RESEARCH, "history_store": store, "upload_timing": upload_timing_for_channel(
                    [], region=region, creator_brief=creator_brief, short_form=True,
                    timezone_name=settings.creator_timezone, history=store)}

        with patch.object(routes, "ResearchService", Research), \
                patch.object(strategy_engine, "write_multilang_packages_with_source",
                             side_effect=writer or (lambda script, **kwargs: ({}, "fallback"))):
            return self.client.post("/analyze", json=body)

    def test_analyze_for_another_channel_end_to_end(self):
        connect_channel(self.store)
        learning = MagicMock(return_value={**QUOTES_LEARNING})
        given: list[dict] = []

        def writer(script, **kwargs):
            given.append(kwargs["channel_learning"])
            return ({}, "fallback")

        with patch.object(strategy_engine, "channel_performance_learning", learning), \
                patch.object(HistoryStore, "cohort_analytics", MagicMock(return_value=dict(QUOTES_COHORT))) as cohort, \
                patch.object(HistoryStore, "owned_performance_summary") as owned:
            response = self.analyze({"script": SUBWAY, "video_format": "youtube_shorts", "duration_seconds": 40,
                                     "target_channel": f"  {SCIENCE} "}, writer=writer)
        self.assertEqual(response.status_code, 200, response.text)
        body = response.json()

        learning.assert_not_called()
        cohort.assert_not_called()
        owned.assert_not_called()
        self.assertEqual(given[0]["best_videos"], [])
        self.assertEqual((body["creator_brief"]["target_channel"], body["creator_brief"]["channel_scope"]),
                         (SCIENCE, "other"))
        self.assertEqual(self.research_inputs[0]["creator_brief"]["channel_scope"], "other")
        self.assertEqual(body["personalization"]["status"], "other_channel_not_applied")
        self.assertIn(SCIENCE, body["personalization"]["message"])
        self.assertEqual(body["generation_trace"]["channel_scope"], "other")
        self.assertEqual(body["generation_trace"]["channel_history"]["label"],
                         f"Channel history: not applied (other channel: {SCIENCE})")
        self.assertIs(body["upload_timing"]["personalized"], False)
        # The field is always in the answer; its items are built by the integration stage.
        self.assertIsInstance(body["upload_checklist"], list)
        # A what-if script keeps its framing even when the local fallback writes the title.
        self.assertRegex(body["title"], r"(?i)\b(?:if|what if|could|imagine)\b")

        saved = self.client.get(f"/api/history/runs/{body['history_run_id']}").json()["package"]
        self.assertEqual((saved["creator_brief"]["target_channel"], saved["creator_brief"]["channel_scope"]),
                         (SCIENCE, "other"))
        self.assertEqual(saved["personalization"]["status"], "other_channel_not_applied")
        self.assertEqual(saved["generation_trace"]["channel_history"]["scope"], "other")

    def test_analyze_without_the_field_is_for_the_connected_channel(self):
        connect_channel(self.store)
        for body in ({"script": SUBWAY}, {"script": SUBWAY, "target_channel": ""},
                     {"script": SUBWAY, "target_channel": "@kindoflost"}):
            with self.subTest(body=body.get("target_channel")):
                response = self.analyze(body)
                self.assertEqual(response.status_code, 200, response.text)
                data = response.json()
                brief = data["creator_brief"]
                self.assertEqual((brief["channel_scope"], brief["channel_id"], brief["channel_title"]),
                                 ("connected", "UC-QUOTES-1", "Kind of Lost"))
                self.assertNotEqual(data["personalization"]["status"], "other_channel_not_applied")
                # The local fallback wrote this package, so the label says the history was not used:
                # "applied" is said only when the channel's results really reached the writer.
                history = data["generation_trace"]["channel_history"]
                self.assertEqual((history["scope"], history["applied"], history["evidence_status"]),
                                 ("connected", False, "not_applied"))
                self.assertEqual(history["label"],
                                 "Channel history: not used (the local fallback wrote this package) (Kind of Lost)")

    def test_analyze_with_no_channel_connected(self):
        unnamed = self.analyze({"script": SUBWAY}).json()
        self.assertEqual(unnamed["creator_brief"]["channel_scope"], "none_connected")
        self.assertEqual(unnamed["generation_trace"]["channel_history"]["scope"], "none_connected")
        named = self.analyze({"script": CHENNAI, "target_channel": SCIENCE}).json()
        self.assertEqual(named["creator_brief"]["channel_scope"], "other")
        self.assertEqual(named["personalization"]["status"], "other_channel_not_applied")

    def test_a_database_that_cannot_name_the_channel_never_applies_the_wrong_one(self):
        with patch.object(routes.YouTubeChannelService, "status", side_effect=RuntimeError("locked")):
            self.assertIsNone(routes._connected_channel(self.settings))
            self.assertEqual(routes._request_channel(self.settings, "Kind of Lost")["channel_scope"], "other")
            self.assertEqual(routes._request_channel(self.settings, "")["channel_scope"], "none_connected")

    def test_invalid_target_channels_are_refused(self):
        for value in ("x" * 121, 42, ["Kind of Lost"], {"a": 1}, None):
            with self.subTest(value=value):
                response = self.client.post("/analyze", json={"script": SUBWAY, "target_channel": value})
                self.assertEqual(response.status_code, 422, response.text)
                self.assertEqual(response.json()["error"]["code"], "validation_error")

    def test_the_settings_status_names_the_connected_channel(self):
        self.assertIsNone(self.client.get("/api/settings/status").json()["youtube_oauth"]["channel_title"])
        connect_channel(self.store)
        status = self.client.get("/api/settings/status").json()["youtube_oauth"]
        self.assertEqual((status["connected"], status["channel_title"]), (True, "Kind of Lost"))
        channel = self.client.get("/youtube/channel/status").json()["channel"]
        self.assertEqual((channel["id"], channel["title"]), ("UC-QUOTES-1", "Kind of Lost"))

    def idea_with_research(self, upload_timing: dict) -> int:
        idea = self.client.post("/api/ideas", json={"topic": "What if the Moon vanished", "format": "youtube_shorts"})
        self.assertEqual(idea.status_code, 201, idea.text)
        idea_id = idea.json()["idea"]["id"]
        self.store.save_content_idea_research(idea_id, {
            "youtube_results": [], "research_queries": [], "upload_timing": upload_timing,
        })
        return idea_id

    PERSONAL_TIMING = {"recommended_day": "Wednesday", "recommended_time": "10 PM-12 AM", "personalized": True,
                       "basis": "owned_history", "sample_size": 50}

    def test_idea_generation_carries_the_channel_and_drops_the_connected_timing(self):
        connect_channel(self.store)
        idea_id = self.idea_with_research(self.PERSONAL_TIMING)
        with patch.object(routes, "generate_seo_suggestions", side_effect=self.fake_generate), \
                patch.object(HistoryStore, "owned_performance_summary") as owned:
            response = self.client.post(f"/api/ideas/{idea_id}/generate", json={"target_channel": SCIENCE})
        self.assertEqual(response.status_code, 200, response.text)
        owned.assert_not_called()
        self.assertEqual((self.briefs[0]["target_channel"], self.briefs[0]["channel_scope"]), (SCIENCE, "other"))
        timing = self.research_inputs[0]["upload_timing"]
        self.assertIs(timing["personalized"], False)
        self.assertNotEqual(timing.get("recommended_day"), "Wednesday")
        run = self.client.get(f"/api/history/runs/{response.json()['analysis']['history_run_id']}").json()
        self.assertEqual(run["package"]["creator_brief"]["channel_scope"], "other")

    def test_idea_generation_for_the_connected_channel_keeps_its_research(self):
        connect_channel(self.store)
        for body in ({}, {"target_channel": "Kind of Lost"}):
            with self.subTest(body=body):
                self.briefs.clear()
                self.research_inputs.clear()
                idea_id = self.idea_with_research(self.PERSONAL_TIMING)
                with patch.object(routes, "generate_seo_suggestions", side_effect=self.fake_generate):
                    response = self.client.post(f"/api/ideas/{idea_id}/generate", json=body)
                self.assertEqual(response.status_code, 200, response.text)
                self.assertEqual(self.briefs[0]["channel_scope"], "connected")
                # Round 2: the snapshot's saved posting time is never reused as current, also for the
                # connected channel. It is worked out again from that channel's history (none here).
                timing = self.research_inputs[0]["upload_timing"]
                self.assertNotEqual(timing, self.PERSONAL_TIMING)
                self.assertIs(timing["owned_history_applicable"], True)
                self.assertIs(timing["personalized"], False)
                self.assertNotEqual(timing.get("recommended_day"), "Wednesday")

    def demand(self, idea_id: int | None = None) -> int:
        values = {"topic": "what if the moon vanished", "language": "english", "format": "youtube_shorts",
                  "region": "global"}
        if idea_id is not None:
            values["idea_id"] = idea_id
        return IntelligenceStore(self.store).save_demand(values, "insufficient_evidence", {"public_results": []})["id"]

    def test_demand_generation_carries_the_channel(self):
        connect_channel(self.store)
        research_id = self.demand()
        with patch.object(routes, "generate_seo_suggestions", side_effect=self.fake_generate):
            named = self.client.post(f"/api/demand/research/{research_id}/generate", json={"target_channel": SCIENCE})
            # No body at all is the request the page sends today.
            bare = self.client.post(f"/api/demand/research/{research_id}/generate")
            empty = self.client.post(f"/api/demand/research/{research_id}/generate", json={})
        for response in (named, bare, empty):
            self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual([brief["channel_scope"] for brief in self.briefs], ["other", "connected", "connected"])
        self.assertEqual(self.briefs[0]["target_channel"], SCIENCE)
        too_long = self.client.post(f"/api/demand/research/{research_id}/generate", json={"target_channel": "x" * 121})
        self.assertEqual(too_long.status_code, 422, too_long.text)

    def test_demand_generation_for_an_idea_passes_the_channel_on(self):
        connect_channel(self.store)
        idea_id = self.idea_with_research({})
        research_id = self.demand(idea_id)
        with patch.object(routes, "generate_seo_suggestions", side_effect=self.fake_generate):
            response = self.client.post(f"/api/demand/research/{research_id}/generate", json={"target_channel": SCIENCE})
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual((self.briefs[0]["target_channel"], self.briefs[0]["channel_scope"]), (SCIENCE, "other"))

    def test_ai_shorts_hands_the_channel_over_only_to_a_generator_that_takes_it(self):
        connect_channel(self.store)
        seen: list[dict] = []

        def takes_channel(history, *, quote, language="english", parts=2, mood_hint="", region="global",
                          deadline_seconds=None, channel=None):
            seen.append({"channel": channel})
            return {"id": 1, "package": {"description": "Body"}}

        def older(history, *, quote, language="english", parts=2, mood_hint="", region="global",
                  deadline_seconds=None):
            seen.append({"channel": "not offered"})
            return {"id": 1, "package": {"description": "Body"}}

        body = {"quote": "It hurts because it mattered.", "target_channel": SCIENCE}
        with patch.object(routes, "generate_ai_short", takes_channel):
            self.assertEqual(self.client.post("/api/ai-shorts/generate", json=body).status_code, 200)
        with patch.object(routes, "generate_ai_short", older):
            self.assertEqual(self.client.post("/api/ai-shorts/generate", json=body).status_code, 200)
        self.assertEqual(seen[0]["channel"]["channel_scope"], "other")
        self.assertEqual(seen[0]["channel"]["target_channel"], SCIENCE)
        self.assertEqual(seen[1], {"channel": "not offered"})


class FullPackageTests(_WriterCase):
    """The whole package stage, so the scope survives refinement, the final gate and the History update."""

    def package(self, target_channel: str):
        brief = build_creator_brief(script=SUBWAY, video_format="youtube_shorts", duration_seconds=40,
                                    channel=channel_fields(target_channel, QUOTES))
        research = {
            "history_store": self.store, "youtube_results": [], "keyword_signals": [], "entity_signals": [],
            "top_opportunities": [], "thumbnail_intelligence": {},
            "upload_timing": upload_timing_for_channel(
                [], region="global", creator_brief=brief, short_form=True, timezone_name=None, history=self.store),
        }
        context = {"language": "english", "region": "global", "creator_brief": brief}
        return generate_seo_suggestions(SUBWAY, research, context=context)

    def test_the_delivered_and_saved_package_say_the_history_was_not_applied(self):
        result = self.package(SCIENCE)
        self.learning.assert_not_called()
        self.cohort.assert_not_called()
        for package in (result, self.store.history_run(result["history_run_id"])["package"]):
            self.assertEqual(package["creator_brief"]["channel_scope"], "other")
            self.assertEqual(package["creator_brief"]["target_channel"], SCIENCE)
            self.assertEqual(package["personalization"]["status"], "other_channel_not_applied")
            self.assertEqual(package["generation_trace"]["channel_scope"], "other")
            self.assertIs(package["generation_trace"]["channel_history"]["applied"], False)
            self.assertIs(package["upload_timing"]["personalized"], False)
            self.assertNotIn(QUOTE_LEADER, str(package))

    def test_the_connected_channels_package_is_still_personalised(self):
        result = self.package("")
        self.assertEqual(result["personalization"]["status"], "examples_supplied")
        self.assertEqual(result["generation_trace"]["channel_history"]["label"], "Channel history: applied (Kind of Lost)")
        self.assertTrue(self.learning.called)


class FallbackFramingTests(unittest.TestCase):
    """A fallback title for an imagined scenario keeps the creator's own "what if"."""

    FRAMED = r"(?i)\b(?:what if|imagine|if|could|would)\b"

    def titles(self, script: str, **brief_fields):
        brief = build_creator_brief(script=script, video_format="youtube_shorts", duration_seconds=40, **brief_fields)
        topic = strategy_engine.creator_topic(brief)
        rich = strategy_engine._content_specific_fallback(topic, [], dict(brief))
        minimal = strategy_engine._safe_minimal_package(topic, brief)
        return rich["variants"], minimal["title"]

    def test_what_if_scripts_keep_their_framing_and_their_casing(self):
        cases = {
            SUBWAY: "If every human vanished, New York's subway could start flooding",
            CHENNAI: "Imagine leaving footprints in snow on Marina Beach",
            "What if Santa had to deliver every present in one night? He would need to visit about 800 homes "
            "every second.": "What if Santa had to deliver every present in one night?",
        }
        for script, expected in cases.items():
            with self.subTest(script=script[:30]):
                variants, minimal = self.titles(script)
                self.assertEqual(variants[0], expected)
                self.assertEqual(minimal, expected)
                for title in variants:
                    self.assertRegex(title, self.FRAMED)
                    self.assertLessEqual(len(title), 70)

    def test_a_scenario_marked_imaginary_only_in_the_brief_is_not_stated_flat(self):
        script = "Snow covers Marina Beach in Chennai tonight. The first flakes vanish on the warm road."
        variants, minimal = self.titles(script, claim_restrictions="The snow is imaginary. Never suggest it really snowed.")
        for title in (*variants, minimal):
            self.assertRegex(title, r"(?i)^imagine\b")
            self.assertNotRegex(title, r"(?i)^snow covers")

    def test_real_instructions_and_stories_are_left_as_they_were(self):
        cold_brew = "How to make cold brew coffee at home with a mason jar and cold water, steeped overnight."
        self.assertEqual(self.titles(cold_brew)[0], ["How to make cold brew coffee at home with a mason jar"])
        # An "if" that is an instruction, and "imagine" in passing, do not make a tutorial a what-if.
        obs = ("How to set up OBS Studio for streaming. If your stream drops, restart OBS. "
               "Imagine how much time a saved scene collection would save you.")
        variants, minimal = self.titles(obs)
        for title in (*variants, minimal):
            self.assertNotRegex(title, r"(?i)^(?:imagine|if)\b")

    def test_a_rejected_fallback_title_gives_way_to_a_clean_one(self):
        with patch.object(strategy_engine, "_title_fidelity_issues",
                          side_effect=lambda title, content, brief: ["number_not_in_source"] if "Bad" in title else []):
            self.assertEqual(strategy_engine._source_faithful_titles(["Bad title", "Good title"], "A plain script.", {}),
                             ["Good title"])
            # Never empty: with nothing clean, the first title stays for the gate to judge.
            self.assertEqual(strategy_engine._source_faithful_titles(["Bad title"], "A plain script.", {}), ["Bad title"])
        self.assertEqual(strategy_engine._source_faithful_titles([], SUBWAY, {}), [])

    def test_variant_reasons_claim_nothing_about_reach_or_accuracy(self):
        research = {"language_context": {"language": "english"},
                    "creator_brief": build_creator_brief(script=SUBWAY, video_format="youtube_shorts"),
                    "youtube_results": [], "keyword_signals": [], "entity_signals": [], "top_opportunities": []}
        with tempfile.TemporaryDirectory() as folder, \
                patch.object(strategy_engine, "write_multilang_packages_with_source", return_value=({}, "fallback")):
            package = strategy_engine.build_seo_package("SEARCH", SUBWAY, research, HistoryStore(os.path.join(folder, "t.db")))
        for variant in package["title_variants"]:
            text = f"{variant['reason']} {' '.join(variant['tradeoffs'])}".casefold()
            for claim in ("reward", "algorithm", "high-ctr", "high ctr", "boost", "preserving", "optimi"):
                self.assertNotIn(claim, text)
