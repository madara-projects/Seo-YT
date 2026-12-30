"""Round 2 (REVIEW2 M1 and the learning minors): what channel learning may call a pattern.

The leading videos are the top of a sorted list and are never a pattern. A
pattern is a stated attribute (the title's form, whether the generated title
was uploaded unchanged, the duration bucket, the topic category) whose videos
rank higher than the rest by upload timing's own test. The writer is handed
no example video either way. Saved timing notes from older builds are marked
stale when History serves them.
"""

from __future__ import annotations

import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

from win_engine.analysis.strategy_layer import TIMING_RULES_VERSION, build_upload_timing, timing_is_current
from win_engine.feedback.channel_learning import (
    PATTERN_ATTRIBUTES, RECENT_EXAMPLES_LABEL, RECENT_WITH_PATTERN_LABEL, TOP_VIDEOS_LABEL, attribute_pattern_test,
    learning_summary, video_attributes,
)
from win_engine.feedback.history_store import ANALYTICS_ZONE, HistoryStore
from win_engine.feedback.score_calibration import calibrate_opportunity_score
from win_engine.llm import seo_writer

NOW = datetime(2026, 12, 20, tzinfo=timezone.utc)
FIRST_DAY = datetime(2026, 9, 1, 12, tzinfo=timezone.utc)
PROMISES = ("guarantee", "promising", "winning", "will perform", "boost", "viral", "high-ctr", "more reach",
            "predicted to", "best time", "proven", "formula")


class PatternFixture(unittest.TestCase):
    def setUp(self) -> None:
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = str(Path(folder.name) / "patterns.db")
        self.store = HistoryStore(self.path)
        self.counter = 0
        self.run_ids: dict[str, int] = {}
        with self.store._connect() as connection:
            connection.execute(
                "INSERT INTO youtube_channel_connection (id, encrypted_refresh_token, channel_id, channel_title, "
                "connected_at, updated_at) VALUES (1, 'token', 'owner', 'Owner', '2026-08-01T00:00:00Z', "
                "'2026-08-01T00:00:00Z')"
            )

    def linked(self, views: int, *, title: str | None = None, week_views: int | None = None,
               labels: dict | None = None, video_format: str = "youtube_shorts",
               upload_timing: dict | None = None) -> str:
        """A verified linked Short with a completed 24h window (and a 7-day one when given), a day after the last."""
        self.counter += 1
        video_id = f"r2learn{self.counter:04d}"
        published = FIRST_DAY + timedelta(days=self.counter)
        title = title or f"Upload number {self.counter}"
        payload = {"title": title}
        if upload_timing is not None:
            payload["upload_timing"] = upload_timing
        run_id = self.store.record_analysis_run(
            f"query {self.counter}", "SEARCH", "story", title, 7, "LOW", "WORKABLE", 50, payload=payload,
        )
        self.run_ids[video_id] = run_id
        link_id = self.store.link_published_video(
            run_id, video_id, published.isoformat(), selected_title=title, format_val=video_format,
            language="english", ownership_state="verified", ownership_verified=True, verified_channel_id="owner",
            ownership_verified_at=NOW.isoformat(),
        )
        self.store.update_linked_video_metadata(link_id, {"title": title})
        if labels:
            self.store.update_comparable_metadata(link_id, labels)
        for window, hours, covered, count in (("24h", 24, 40.0, views), ("7d", 168, 180.0, week_views)):
            if count is None:
                continue
            end = (published + timedelta(hours=hours)).astimezone(ANALYTICS_ZONE).date().isoformat()
            self.store.record_performance_snapshot(
                video_id, hours, views=count, likes=5, comments=1, avg_view_percentage=60.0, snapshot_window=window,
                source_end_date=end,
            )
            with self.store._connect() as connection:
                connection.execute(
                    "UPDATE video_performance_snapshots SET covered_hours = ?, source_end_date = ? "
                    "WHERE youtube_video_id = ? AND snapshot_window = ?", (covered, end, video_id, window),
                )
        return video_id

    def questions_ahead(self, count: int = 30, *, week: bool = False, week_gap: bool = True) -> None:
        """Every other Short is titled as a question and gets about three times the views."""
        for index in range(count):
            question = index % 2 == 0
            views = (3000 if question else 1000) + (index * 37) % 200
            week_views = None
            if week:
                week_views = ((3300 if question else 1100) if week_gap else 1500) + (index * 53) % 300
            self.linked(views, title=f"Why does tide {index} never stop?" if question else f"Tide {index} at dusk",
                        week_views=week_views)

    @staticmethod
    def prompt_block(summary: dict) -> str:
        return seo_writer._build_channel_learning_block(
            {**summary, "cohort": {"learning_allowed": True, "sample_size": summary["sample_size"]}}
        )


class VideoAttributeTests(unittest.TestCase):
    def test_attributes_are_stated_facts_and_unknown_stays_unknown(self):
        known = video_attributes({
            "title": "Why does the tide never stop?", "title_used": True,
            "comparable_metadata": {"duration_bucket": "under_60s", "topic_category": "story"},
        })
        self.assertEqual(known, {"title_form": "question", "generated_title": "uploaded_unchanged",
                                 "duration_bucket": "under_60s", "topic_category": "story"})
        self.assertEqual(set(known), set(PATTERN_ATTRIBUTES))
        other = video_attributes({"title": "The tide at dusk", "title_used": False,
                                  "comparable_metadata": {"duration_bucket": "unknown", "topic_category": ""}})
        self.assertEqual(other, {"title_form": "statement", "generated_title": "edited_before_upload",
                                 "duration_bucket": None, "topic_category": None})
        # A title that was not known for the measured window is not guessed, and no view count is read.
        blank = video_attributes({"title": None, "title_used": None, "views": 9_999_999, "comparison_value": 9e9})
        self.assertEqual(set(blank.values()), {None})
        self.assertEqual(video_attributes({"title": "\u0b8f\u0ba9\u0bcd \u0b87\u0ba4\u0bc1\uff1f"})["title_form"], "question")


class AttributePatternTests(PatternFixture):
    def test_a_stated_attribute_whose_videos_rank_higher_is_the_pattern(self):
        self.questions_ahead()
        summary = learning_summary(self.path)
        test = summary["pattern_signal"]["attribute_test"]
        self.assertEqual(test["status"], "passed")
        self.assertTrue(summary["pattern_found"])
        self.assertEqual(summary["pattern_signal"]["status"], "pattern")
        winner = test["winner"]
        self.assertEqual((winner["family"], winner["value"], winner["group"]),
                         ("title_form", "question", "whose title is a question"))
        self.assertEqual((winner["videos"], winner["other_videos"]), (15, 15))
        self.assertTrue(winner["passes_this_look"] and winner["passed_earlier_look"])
        self.assertLess(winner["adjusted_p_value"], test["alpha"])
        self.assertEqual((test["outcome_window"], test["compared_videos"], test["alpha"]), ("24h", 30, 0.02))
        # It is worded as an association in past uploads, with the numbers and the test.
        finding = test["finding"]
        self.assertIn("the 15 whose title is a question had a median of", finding)
        self.assertIn("against", finding)
        self.assertIn("rank-sum test", finding)
        self.assertIn("passed now and 10 uploads ago", finding)
        self.assertIn("does not show that the attribute caused the views", finding)
        self.assertIn(finding, summary["recommendation"])
        self.assertIn("not a forecast for the next one", summary["recommendation"])
        self.assertEqual(summary["pattern_signal"]["reason"], finding)

    def test_even_with_a_pattern_the_writer_is_handed_no_example_video(self):
        self.questions_ahead()
        summary = learning_summary(self.path)
        self.assertTrue(summary["pattern_found"])
        self.assertEqual((summary["best_videos"], summary["weakest_videos"]), ([], []))
        self.assertEqual(len(summary["top_videos"]), 3)
        self.assertEqual(summary["top_videos_label"], TOP_VIDEOS_LABEL)
        self.assertEqual(summary["examples_label"], RECENT_WITH_PATTERN_LABEL)
        block = self.prompt_block(summary)
        self.assertNotIn("linked-video pattern:", block)
        self.assertNotIn("Actual uploaded tags", block)
        for video in summary["top_videos"] + summary["recent_videos"]:
            self.assertNotIn(video["title"], block)
        # The finding reaches the writer as one sentence with its limits.
        self.assertIn("Channel Insight:", block)
        self.assertIn("whose title is a question", block)
        self.assertIn("does not show that the attribute caused the views", block)

    def test_a_lead_not_yet_seen_ten_uploads_ago_is_no_pattern(self):
        self.questions_ahead(count=24)
        summary = learning_summary(self.path)
        test = summary["pattern_signal"]["attribute_test"]
        self.assertEqual(test["status"], "not_yet_confirmed")
        self.assertFalse(summary["pattern_found"])
        self.assertEqual(summary["pattern_signal"]["status"], "no_pattern")
        self.assertIn("was not 10 uploads ago", test["finding"])
        self.assertIn("No linked-video pattern was applied", summary["recommendation"])
        # The group that is ahead for now is not named to the writer.
        self.assertNotIn("question", self.prompt_block(summary).replace("(a question or not)", ""))

    def test_an_attribute_that_changed_with_the_period_is_refused(self):
        # Statements first, then only questions, while the channel grew: the form and the period are one thing.
        for index in range(40):
            question = index >= 20
            self.linked(1000 + 60 * index, title=f"Why does tide {index} never stop?" if question else f"Tide {index}")
        summary = learning_summary(self.path)
        test = summary["pattern_signal"]["attribute_test"]
        self.assertEqual(test["status"], "confounded_with_period")
        self.assertFalse(summary["pattern_found"])
        self.assertIn("can be told apart from the period", test["finding"])
        question = next(item for item in test["candidates"] if item["value"] == "question")
        self.assertGreater(question["median"], question["other_median"])
        self.assertTrue(question["confounded_with_period"])

    def test_the_seven_day_window_is_used_when_the_videos_have_it(self):
        # In the first window questions are far ahead; over seven days nothing separates the two.
        self.questions_ahead(week=True, week_gap=False)
        summary = learning_summary(self.path)
        test = summary["pattern_signal"]["attribute_test"]
        self.assertEqual((test["outcome_window"], test["compared_videos"]), ("7d", 30))
        self.assertEqual(test["status"], "no_group_separates")
        self.assertFalse(summary["pattern_found"])
        # The summary's own ranking stays on the window that was asked for.
        self.assertEqual(summary["snapshot_window"], "24h")
        self.assertEqual(summary["linked_evidence"][0]["week_comparison_value"] is not None, True)

    def test_a_pattern_that_holds_over_seven_days_says_so(self):
        self.questions_ahead(week=True, week_gap=True)
        test = learning_summary(self.path)["pattern_signal"]["attribute_test"]
        self.assertEqual((test["status"], test["outcome_window"]), ("passed", "7d"))
        self.assertIn("views in their first 7 days", test["finding"])

    def test_too_few_videos_in_a_group_is_said(self):
        for index in range(12):
            self.linked(1000 + 300 * index, title="Why?" if index < 3 else f"Tide {index}")
        summary = learning_summary(self.path)
        test = summary["pattern_signal"]["attribute_test"]
        self.assertEqual((test["status"], test["groups_tested"]), ("not_enough_history", 0))
        self.assertIn("at least 8 videos inside it and 8 outside it", test["finding"])
        self.assertFalse(summary["pattern_found"])

    def test_a_mixed_cohort_is_not_tested(self):
        for index in range(30):
            self.linked(1000 + index, title=f"Why {index}?" if index % 2 else f"Tide {index}",
                        video_format="youtube_shorts" if index % 2 else "tutorial")
        summary = learning_summary(self.path)
        self.assertEqual(summary["pattern_signal"]["status"], "mixed_cohort")
        self.assertEqual(summary["pattern_signal"]["attribute_test"]["status"], "mixed_cohort")
        self.assertEqual((summary["top_videos"], summary["best_videos"]), ([], []))
        self.assertFalse(summary["pattern_found"])

    def test_the_test_itself_reads_only_the_rows_it_is_given(self):
        rows = [{"comparison_value": float((3000 if index % 2 == 0 else 1000) + index),
                 "published_at": (FIRST_DAY + timedelta(days=index)).isoformat(),
                 "title": "Why?" if index % 2 == 0 else "Tide", "title_used": None, "comparable_metadata": {}}
                for index in range(30)]
        self.assertEqual(attribute_pattern_test(rows, comparable=True)["status"], "passed")
        self.assertEqual(attribute_pattern_test(rows, comparable=False)["status"], "mixed_cohort")
        self.assertEqual(attribute_pattern_test([], comparable=True)["status"], "not_enough_history")
        # Upload order comes from the dates, whatever order the rows arrive in.
        self.assertEqual(attribute_pattern_test(rows[::-1], comparable=True)["winner"]["value"], "question")
        undated = [{**row, "published_at": None} for row in rows]
        self.assertEqual(attribute_pattern_test(undated, comparable=True)["compared_videos"], 0)


class NoPatternWordingTests(PatternFixture):
    def test_without_a_pattern_the_writer_gets_no_examples_and_no_formula(self):
        # Three far ahead, as the top three of a heavy-tailed spread are.
        for index, views in enumerate((1000, 1020, 1040, 1060, 1080, 1100, 1120, 1140, 1160, 3900, 4200, 4500,
                                       1010, 1030, 1050, 1070, 1090, 1110, 1130, 1150)):
            self.linked(views, title=f"Why {index}?" if index % 2 else f"Tide number {index}")
        summary = learning_summary(self.path)
        self.assertFalse(summary["pattern_found"])
        self.assertEqual((summary["best_videos"], summary["weakest_videos"]), ([], []))
        self.assertEqual([item["views"] for item in summary["top_videos"]], [4500, 4200, 3900])
        self.assertEqual(summary["examples_label"], RECENT_EXAMPLES_LABEL)
        block = self.prompt_block(summary)
        self.assertNotIn("linked-video pattern:", block)
        for video in summary["top_videos"]:
            self.assertNotIn(video["title"], block)
            self.assertNotIn(f"{video['views']:,} views", block)
        self.assertIn("No linked-video pattern was applied", block)
        self.assertIn("as the top of any sorted list is", block)
        said = " ".join((summary["recommendation"], summary["pattern_signal"]["reason"], summary["top_videos_label"],
                         summary["examples_label"], summary["pattern_signal"]["attribute_test"]["finding"],
                         block)).casefold()
        for promise in PROMISES:
            self.assertNotIn(promise, said)

    def test_the_labels_claim_nothing(self):
        self.assertEqual(TOP_VIDEOS_LABEL, "top videos by views (no claim that anything they share caused it)")
        self.assertEqual(RECENT_EXAMPLES_LABEL, "recent videos, no reliable pattern")
        self.assertIn("examples only", RECENT_WITH_PATTERN_LABEL)


class OwnedWindowRowsTests(PatternFixture):
    """owned_performance_summary hands upload timing each upload's 7-day window beside its first one."""

    def upload_row(self, video_id: str, published: datetime) -> None:
        with self.store._connect() as connection:
            connection.execute(
                "INSERT INTO owned_video_snapshots (video_id, channel_id, captured_at, published_at, title, views) "
                "VALUES (?, 'owner', '2026-12-01T00:00:00+00:00', ?, ?, 7777)", (video_id, published.isoformat(), video_id),
            )

    def test_each_upload_carries_its_seven_day_window_or_none(self):
        with_week = self.linked(1100, week_views=1180)
        without_week = self.linked(900)
        short_week = self.linked(800, week_views=850)
        long_video = self.linked(480, week_views=3600, video_format="tutorial")
        with self.store._connect() as connection:
            connection.execute(
                "UPDATE video_performance_snapshots SET covered_hours = 150.0 WHERE youtube_video_id = ? "
                "AND snapshot_window = '7d'", (short_week,),
            )
        for index, video_id in enumerate((with_week, without_week, short_week, long_video), start=1):
            self.upload_row(video_id, FIRST_DAY + timedelta(days=index))
        self.upload_row("not-linked", FIRST_DAY)
        rows = {row["video_id"]: row for row in self.store.owned_performance_summary()["videos"]}

        self.assertEqual((rows[with_week]["week_window"], rows[with_week]["week_window_views"]), ("7d", 1180))
        self.assertEqual((rows[with_week]["week_window_outcome"], rows[with_week]["week_window_covered_hours"]),
                         (1180.0, 180.0))
        # The first window is still there, unchanged.
        self.assertEqual((rows[with_week]["first_window_views"], rows[with_week]["first_window_outcome"]), (1100, 1100.0))
        for video_id in (without_week, "not-linked"):
            self.assertIsNone(rows[video_id]["week_window"])
            self.assertIsNone(rows[video_id]["week_window_outcome"])
        # A "7-day" window known to cover less than 168 hours is measured but not compared.
        self.assertEqual((rows[short_week]["week_window_views"], rows[short_week]["week_window_outcome"]), (850, None))
        # A long video's 7-day outcome is its total, never views per covered day (REVIEW4 A5).
        self.assertEqual(rows[long_video]["week_window_outcome"], 3600.0)

    def test_timing_built_from_the_stored_rows_uses_the_seven_day_window(self):
        for index in range(30):
            evening = index % 2 == 0
            video_id = self.linked((3000 if evening else 1000) + index, week_views=5000 + (index * 53) % 400)
            published = (FIRST_DAY + timedelta(days=index + 1)).replace(hour=13 if evening else 3)
            with self.store._connect() as connection:
                connection.execute("UPDATE published_video_links SET published_at = ? WHERE youtube_video_id = ?",
                                   (published.isoformat(), video_id))
            self.upload_row(video_id, published)
        result = build_upload_timing([], historical_videos=self.store.owned_performance_summary()["videos"],
                                     short_form=True, timezone_name="Asia/Kolkata", now=NOW)
        self.assertEqual(result["timing_test"]["outcome_window"], "7d")
        self.assertEqual(result["sample_size"], 30)
        # Ahead in the first window only: over seven days no slot separates.
        self.assertEqual(result["pattern_status"], "no_slot_separates")
        self.assertEqual((result["recommended_day"], result["recommended_time"]), ("Any day", "Any time"))


OLD_TIMING = {
    "recommended_day": "Wednesday", "recommended_time": "10:00 PM - 12:00 AM", "timezone": "Asia/Kolkata",
    "confidence": "MEDIUM", "basis": "historical_channel_data", "personalized": True, "sample_size": 50,
    "today_recommendation": "Best upload window today is 10:00 PM - 12:00 AM Asia/Kolkata.",
    "explanation": "Based on 50 owned videos.",
}


class SavedTimingInHistoryTests(PatternFixture):
    def test_history_marks_an_older_timing_note_stale_instead_of_serving_it_raw(self):
        video_id = self.linked(1000, upload_timing=dict(OLD_TIMING))
        run = self.store.history_run(self.run_ids[video_id])
        timing = run["package"]["upload_timing"]
        self.assertIs(timing["stale"], True)
        self.assertEqual(timing["stale_note"], "computed with the older method")
        self.assertEqual((timing["personalized"], timing["confidence"], timing["basis"]),
                         (False, "NONE", "no_reliable_pattern"))
        self.assertEqual((timing["recommended_day"], timing["recommended_time"], timing["today_recommendation"]),
                         ("Any day", "Any time", ""))
        self.assertEqual(timing["saved_result"]["recommended_day"], "Wednesday")
        self.assertFalse(timing_is_current(timing))
        # The stored row is not rewritten: serving it marks it every time, and nothing was migrated.
        with self.store._connect() as connection:
            stored = connection.execute("SELECT payload_json FROM analysis_runs WHERE id = ?",
                                        (self.run_ids[video_id],)).fetchone()[0]
        self.assertIn('"confidence": "MEDIUM"', stored)
        self.assertNotIn("stale", stored)
        self.assertEqual(self.store.history_run(self.run_ids[video_id])["package"]["upload_timing"], timing)

    def test_a_note_inside_the_saved_research_block_is_marked_too(self):
        video_id = self.linked(1000)
        self.store.update_analysis_payload(self.run_ids[video_id], "Title",
                                           {"title": "Title", "research": {"upload_timing": dict(OLD_TIMING), "x": 1}})
        package = self.store.history_run(self.run_ids[video_id])["package"]
        self.assertTrue(package["research"]["upload_timing"]["stale"])
        self.assertFalse(package["research"]["upload_timing"]["personalized"])
        self.assertEqual(package["research"]["x"], 1)

    def test_a_current_note_and_a_package_without_one_are_served_as_saved(self):
        current = build_upload_timing([], timezone_name="Asia/Kolkata", now=NOW)
        with_current = self.linked(1000, upload_timing=current)
        served = self.store.history_run(self.run_ids[with_current])["package"]["upload_timing"]
        self.assertEqual(served["rules_version"], TIMING_RULES_VERSION)
        self.assertIs(served["stale"], False)
        self.assertNotIn("saved_result", served)
        self.assertEqual(served["explanation"], current["explanation"])
        without = self.linked(1000)
        self.assertNotIn("upload_timing", self.store.history_run(self.run_ids[without])["package"])
        empty = self.linked(1000, upload_timing={})
        self.assertEqual(self.store.history_run(self.run_ids[empty])["package"]["upload_timing"], {})


def _samples(scores: list[float], views: list[float], video_format: str) -> list[dict]:
    return [{"opportunity_score": score, "views": count, "format": video_format, "language": "english"}
            for score, count in zip(scores, views)]


class CalibrationSummaryWordingTests(unittest.TestCase):
    """ROUND1 B6: with too few videos the summary said "more views" whatever the group is compared on."""

    def test_the_not_enough_videos_summary_names_each_groups_measure(self):
        shorts = calibrate_opportunity_score(_samples([40.0, 50.0], [900.0, 1000.0], "youtube_shorts"),
                                             snapshot_window="24h")
        self.assertEqual(shorts["status"], "insufficient_evidence")
        self.assertIn("went with more total views in the completed window, so no association is claimed",
                      shorts["summary"])
        long_form = calibrate_opportunity_score(_samples([40.0, 50.0], [900.0, 1000.0], "tutorial"),
                                                snapshot_window="24h")
        self.assertIn("went with more views per covered day, so no association is claimed", long_form["summary"])
        self.assertNotIn("more total views", long_form["summary"])
        mixed = calibrate_opportunity_score(
            _samples([40.0, 50.0], [900.0, 1000.0], "tutorial") + _samples([40.0], [900.0], "youtube_shorts"),
            snapshot_window="24h")
        self.assertIn("more views on each format's own measure (total views in the completed window for Shorts, "
                      "views per covered day for long-form videos)", mixed["summary"])

    def test_with_nothing_to_compare_the_summary_stays_general(self):
        empty = calibrate_opportunity_score([], snapshot_window="24h")
        self.assertEqual(
            empty["summary"],
            "There are not yet enough comparable published videos to tell whether higher Opportunity Scores "
            "went with more views, so no association is claimed.",
        )

    def test_a_verdict_summary_still_names_what_was_compared(self):
        scores = [float(value) for value in range(10, 22)]
        result = calibrate_opportunity_score(_samples(scores, [100.0 * value for value in scores], "tutorial"),
                                             snapshot_window="7d")
        self.assertEqual(result["status"], "higher_scores_did_better")
        self.assertIn("compared on views per covered day", result["summary"])
        self.assertIn("This is an association, not causation.", result["summary"])
