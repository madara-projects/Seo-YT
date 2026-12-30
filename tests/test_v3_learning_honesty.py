"""Gate v3: channel learning compares windows fairly and reports a pattern only when chance cannot explain it.

A Short's first window is compared on its total views once it covers 24
hours, so a 25-hour window no longer leads for being short; long videos stay
per covered day. The leading three are never a "pattern" (round 2: the top of
a sorted list is ahead of the rest whatever the videos are; the tests of what
can be a pattern are in test_v3r2_learning_patterns.py). The local learning
engine's rankings say what they are: a wording heuristic, never a result.
"""

from __future__ import annotations

import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

from win_engine.feedback.channel_learning import (
    RECENT_EXAMPLES_LABEL, TOP_VIDEOS_LABEL, leading_group_chance, learning_summary,
)
from win_engine.feedback.history_store import (
    ANALYTICS_ZONE, MEASURE_MIXED, MEASURE_PER_COVERED_DAY, MEASURE_WINDOW_TOTAL, HistoryStore, comparison_measure,
    window_outcome,
)
from win_engine.feedback.learning_engine import build_feedback_package
from win_engine.llm import seo_writer

NOW = datetime(2026, 12, 20, tzinfo=timezone.utc)
FIRST_DAY = datetime(2026, 10, 1, 12, tzinfo=timezone.utc)
SHORT_LABELS = {"format": "youtube_shorts", "language": "english", "duration_bucket": "under_60s", "topic_category": "story"}
# An ordinary spread: each video 18% above the one below. Sorted, the top three
# beat the rest's median by 169%, as the top three of any such cohort do.
ORDINARY_SPREAD = (400, 480, 560, 660, 780, 920, 1080, 1280, 1500, 1780, 2100, 2500)
# Real standouts: nine ordinary videos and three far outside their spread.
STANDOUTS = (1000, 1020, 1040, 1060, 1080, 1100, 1120, 1140, 1160, 3900, 4200, 4500)
PROMISES = ("guarantee", "promising", "stronger opening", "stronger angle", "will perform", "boost", "viral",
            "high-ctr", "more reach", "predicted to")


class LearningFixture(unittest.TestCase):
    def setUp(self) -> None:
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = str(Path(folder.name) / "learning.db")
        self.store = HistoryStore(self.path)
        self.counter = 0
        self.run_ids: dict[str, int] = {}
        with self.store._connect() as connection:
            connection.execute(
                "INSERT INTO youtube_channel_connection (id, encrypted_refresh_token, channel_id, channel_title, "
                "connected_at, updated_at) VALUES (1, 'token', 'owner', 'Owner', '2026-08-01T00:00:00Z', "
                "'2026-08-01T00:00:00Z')"
            )

    def linked(self, views: int, covered_hours: float | None = 40.0, *, video_format: str = "youtube_shorts",
               language: str = "english", labels: dict | None = None, known_end: bool = True,
               payload: dict | None = None, retention: float = 60.0) -> str:
        """A verified linked video with a completed 24h window; each is published a day after the last."""
        self.counter += 1
        video_id = f"v3learn{self.counter:03d}"
        published = FIRST_DAY + timedelta(days=self.counter)
        title = f"Upload {self.counter}"
        run_id = self.store.record_analysis_run(
            f"query {self.counter}", "SEARCH", "story", title, 7, "LOW", "WORKABLE", 50,
            payload={"title": title, **(payload or {})},
        )
        self.run_ids[video_id] = run_id
        link_id = self.store.link_published_video(
            run_id, video_id, published.isoformat(), selected_title=title, format_val=video_format, language=language,
            ownership_state="verified", ownership_verified=True, verified_channel_id="owner",
            ownership_verified_at=NOW.isoformat(),
        )
        self.store.update_linked_video_metadata(link_id, {"title": title})
        if labels:
            self.store.update_comparable_metadata(link_id, labels)
        end = (published + timedelta(hours=24)).astimezone(ANALYTICS_ZONE).date().isoformat()
        self.store.record_performance_snapshot(
            video_id, 24, views=views, likes=5, comments=1, avg_view_percentage=retention, snapshot_window="24h",
            source_end_date=end,
        )
        with self.store._connect() as connection:
            connection.execute(
                "UPDATE video_performance_snapshots SET covered_hours = ?, source_end_date = ? WHERE youtube_video_id = ?",
                (covered_hours, end if known_end else None, video_id),
            )
        return video_id

    def summary(self, **filters) -> dict:
        return learning_summary(self.path, **filters)

    @staticmethod
    def prompt_block(summary: dict) -> str:
        return seo_writer._build_channel_learning_block(
            {**summary, "cohort": {"learning_allowed": True, "sample_size": summary["sample_size"]}}
        )


class MeasureRuleTests(unittest.TestCase):
    def test_shorts_are_totals_long_videos_per_covered_day_and_a_mix_is_neither(self):
        self.assertEqual(comparison_measure(["youtube_shorts"]), MEASURE_WINDOW_TOTAL)
        self.assertEqual(comparison_measure(["youtube_shorts", "quote"]), MEASURE_WINDOW_TOTAL)
        self.assertEqual(comparison_measure(["tutorial", "review"]), MEASURE_PER_COVERED_DAY)
        self.assertEqual(comparison_measure(["tutorial", "youtube_shorts"]), MEASURE_MIXED)
        self.assertEqual(comparison_measure([None, "unknown"]), MEASURE_PER_COVERED_DAY)
        self.assertEqual(comparison_measure(None), MEASURE_PER_COVERED_DAY)

    def test_a_shorts_total_does_not_change_with_the_hours_covered(self):
        self.assertEqual(window_outcome(1182, 25.5, MEASURE_WINDOW_TOTAL), 1182.0)
        self.assertEqual(window_outcome(1182, 47.3, MEASURE_WINDOW_TOTAL), 1182.0)
        self.assertEqual(window_outcome(470, 47.0, MEASURE_PER_COVERED_DAY), 240.0)

    def test_a_window_that_cannot_be_compared_has_no_outcome(self):
        # Unknown coverage is never taken as 24 hours, and under a day is not a first window.
        for measure in (MEASURE_WINDOW_TOTAL, MEASURE_PER_COVERED_DAY):
            self.assertIsNone(window_outcome(1000, None, measure))
            self.assertIsNone(window_outcome(None, 30.0, measure))
            self.assertIsNone(window_outcome(1000, 0, measure))
        self.assertIsNone(window_outcome(99999, 23.9, MEASURE_WINDOW_TOTAL))
        self.assertIsNone(window_outcome(1000, 30.0, MEASURE_MIXED))


class ShortWindowTests(LearningFixture):
    """The owner's case: an ordinary 1,182-view Short led because its window was 25.5 hours."""

    def test_a_short_coverage_window_no_longer_ranks_first(self):
        short_window = self.linked(1182, 25.5)
        leader = self.linked(1770, 38.6)
        for views, hours in ((1315, 39.0), (1307, 40.4), (1302, 37.1), (1281, 37.0), (1100, 44.0), (1050, 46.0),
                             (1010, 47.3), (990, 41.0), (950, 43.0), (900, 45.0)):
            self.linked(views, hours)
        summary = self.summary()
        ranked = [item["video_id"] for item in summary["linked_evidence"]]
        self.assertEqual(ranked[0], leader)
        self.assertEqual(ranked.index(short_window), 5)
        # Per covered day it would still be first (1,113 against the leader's 1,101).
        by_id = {item["video_id"]: item for item in summary["linked_evidence"]}
        self.assertGreater(by_id[short_window]["views_per_covered_day"], by_id[leader]["views_per_covered_day"])
        self.assertEqual(by_id[short_window]["comparison_value"], 1182.0)
        self.assertEqual(by_id[short_window]["comparison_measure"], MEASURE_WINDOW_TOTAL)

    def test_the_summary_states_the_measure_and_why(self):
        for views in ORDINARY_SPREAD:
            self.linked(views)
        summary = self.summary()
        self.assertEqual(summary["comparison_measure"], MEASURE_WINDOW_TOTAL)
        self.assertEqual(summary["comparison_measure_label"], "total views in the completed window")
        self.assertIn("only because its window was shorter", summary["comparison_measure_reason"])
        self.assertIn("at least 24 hours", summary["comparison_measure_reason"])
        self.assertEqual(summary["pattern_signal"]["measure"], "total views in the completed window")

    def test_a_pattern_made_only_of_short_windows_is_gone(self):
        # Twelve Shorts with the same views. Three have 25.5-hour windows: per
        # covered day they "led" the rest by 73%, and were sent to the writer.
        for index in range(3):
            self.linked(1100 + index, 25.5)
        for index in range(9):
            self.linked(1100 + index, 44.0)
        summary = self.summary()
        signal = summary["pattern_signal"]
        self.assertEqual(signal["status"], "no_pattern")
        self.assertLess(signal["margin"], 0.01)
        self.assertEqual((summary["best_videos"], summary["weakest_videos"]), ([], []))
        self.assertFalse(summary["pattern_found"])
        self.assertNotIn("linked-video pattern:", self.prompt_block(summary))

    def test_a_short_whose_window_is_under_a_day_or_unknown_is_counted_but_not_compared(self):
        for views in STANDOUTS:
            self.linked(views)
        under_a_day = self.linked(999_999, 20.0)
        unknown = self.linked(999_999, None, known_end=False)
        summary = self.summary()
        self.assertEqual((summary["sample_size"], summary["compared_sample_size"]), (14, 12))
        leading = [item["video_id"] for item in summary["top_videos"]]
        self.assertNotIn(under_a_day, leading)
        self.assertNotIn(unknown, leading)
        self.assertEqual([item["views"] for item in summary["top_videos"]], [4500, 4200, 3900])

    def test_long_videos_are_still_compared_per_covered_day(self):
        # A long video keeps gaining views, so 470 over 47 hours (240 a day) trails 300 over 25 (288).
        long_window = self.linked(470, 47.0, video_format="tutorial")
        short_window = self.linked(300, 25.0, video_format="tutorial")
        summary = self.summary()
        self.assertEqual([item["video_id"] for item in summary["linked_evidence"]], [short_window, long_window])
        self.assertEqual(summary["comparison_measure"], MEASURE_PER_COVERED_DAY)
        self.assertIn("keep gaining views", summary["comparison_measure_reason"])

    def test_a_mixed_cohort_does_not_fall_back_to_per_day_for_its_shorts(self):
        short_window = self.linked(1182, 25.5)
        leader = self.linked(1770, 38.6)
        self.linked(300, 25.0, video_format="tutorial")
        summary = self.summary()
        self.assertEqual(summary["comparison_measure"], MEASURE_MIXED)
        self.assertIn("not compared with each other", summary["comparison_measure_reason"])
        ranked = [item["video_id"] for item in summary["linked_evidence"]]
        self.assertLess(ranked.index(leader), ranked.index(short_window))
        self.assertEqual(summary["best_videos"], [])


class ChanceTestTests(LearningFixture):
    def test_the_top_three_of_an_ordinary_spread_are_not_a_pattern(self):
        for views in ORDINARY_SPREAD:
            self.linked(views)
        summary = self.summary()
        signal = summary["pattern_signal"]
        # The old rule alone called this a pattern: the margin is far over 25%.
        self.assertGreater(signal["margin"], 1.0)
        self.assertEqual(signal["status"], "no_pattern")
        self.assertFalse(signal["chance_test"]["passes"])
        # Round 2: the lead is not weighed against an assumed spread of views any more; it is never a pattern.
        self.assertIsNone(signal["chance_test"]["p_value"])
        self.assertIn("as the top of any sorted list is", signal["reason"])
        self.assertIn("No linked-video pattern was applied", summary["recommendation"])
        self.assertTrue(summary["learning_allowed"])
        self.assertFalse(summary["pattern_found"])
        self.assertEqual((summary["best_videos"], summary["weakest_videos"]), ([], []))
        self.assertNotIn("linked-video pattern:", self.prompt_block(summary))

    def test_without_a_pattern_the_examples_are_recent_videos_labelled_as_such(self):
        ids = [self.linked(views) for views in ORDINARY_SPREAD[::-1]]  # the newest uploads have the fewest views
        summary = self.summary()
        self.assertEqual(summary["examples_label"], RECENT_EXAMPLES_LABEL)
        self.assertEqual(summary["examples_label"], "recent videos, no reliable pattern")
        # Chosen by date, newest first, never by result.
        self.assertEqual([item["video_id"] for item in summary["recent_videos"]], ids[::-1][:3])
        self.assertEqual([item["views"] for item in summary["recent_videos"]], [400, 480, 560])

    def test_real_standouts_are_listed_as_top_videos_and_are_still_not_a_pattern(self):
        # Round 2 (REVIEW2 M1). Round 1 passed these three through a chance test built on a log-normal spread
        # of views; the same test passed 19% to 99% of no-pattern cohorts whose spread was heavier-tailed.
        # Three videos far ahead are three videos far ahead: nothing says what they share.
        for views in STANDOUTS:
            self.linked(views)
        summary = self.summary()
        signal = summary["pattern_signal"]
        self.assertGreater(signal["margin"], 1.0)
        self.assertEqual(signal["status"], "no_pattern")
        self.assertFalse(signal["chance_test"]["passes"])
        self.assertFalse(summary["pattern_found"])
        self.assertEqual((summary["best_videos"], summary["weakest_videos"]), ([], []))
        self.assertEqual([item["views"] for item in summary["top_videos"]], [4500, 4200, 3900])
        self.assertEqual(summary["top_videos_label"], TOP_VIDEOS_LABEL)
        self.assertEqual(summary["top_videos_label"], "top videos by views (no claim that anything they share caused it)")
        self.assertEqual(summary["examples_label"], RECENT_EXAMPLES_LABEL)
        self.assertIn("No linked-video pattern was applied", summary["recommendation"])
        self.assertIn("total views in the completed window", summary["recommendation"])
        self.assertNotIn("linked-video pattern:", self.prompt_block(summary))

    def test_the_leading_three_never_pass_whatever_they_are(self):
        cohorts = (
            [float(value) for value in ORDINARY_SPREAD[::-1]],
            [float(value) for value in STANDOUTS[::-1]],
            [900.0, 800.0, 700.0, 10.0, 9.0],
            [500.0] * 12,
            [90.0, 80.0, 70.0, *([0.0] * 9)],
            [5_000_000.0, 1300.0, 1250.0, 1200.0, 1150.0, 1100.0, 1050.0, 1000.0, 950.0, 900.0, 850.0, 800.0],
        )
        for cohort in cohorts:
            chance = leading_group_chance(cohort)
            self.assertEqual((chance["p_value"], chance["passes"]), (None, False))
            self.assertEqual(chance["sample_size"], len(cohort))
            self.assertEqual(chance, leading_group_chance(cohort))
        # No random numbers are drawn any more.
        self.assertNotIn("simulations", leading_group_chance(cohorts[0]))

    def test_no_text_promises_a_result(self):
        for views in STANDOUTS:
            self.linked(views)
        with_pattern = self.summary()
        said = " ".join((with_pattern["recommendation"], with_pattern["pattern_signal"]["reason"],
                         with_pattern["comparison_measure_reason"], with_pattern["examples_label"],
                         with_pattern["top_videos_label"],
                         with_pattern["pattern_signal"]["attribute_test"]["finding"])).casefold()
        for promise in PROMISES:
            self.assertNotIn(promise, said)


class CohortAndBaselineTests(LearningFixture):
    def test_a_shorts_cohort_reports_its_median_on_totals(self):
        for views, hours in ((300, 25.0), (470, 47.0), (400, 48.0)):
            self.linked(views, hours, labels=SHORT_LABELS)
        cohort = self.store.cohort_analytics(format_filter="youtube_shorts", language_filter="english")
        self.assertEqual(cohort["comparison_measure"], MEASURE_WINDOW_TOTAL)
        self.assertEqual((cohort["comparison_median"], cohort["comparison_sample_size"]), (400.0, 3))
        self.assertIn("only because its window was shorter", cohort["comparison_measure_reason"])
        # The older fields are still there for existing readers.
        self.assertEqual((cohort["median_views"], cohort["median_views_per_covered_day"]), (400.0, 240.0))

    def test_a_long_form_cohort_reports_per_covered_day_and_a_mixed_one_no_median(self):
        tutorial = {**SHORT_LABELS, "format": "tutorial", "duration_bucket": "3_to_10m"}
        for views, hours in ((300, 25.0), (470, 47.0), (400, 48.0)):
            self.linked(views, hours, video_format="tutorial", labels=tutorial)
        long_form = self.store.cohort_analytics(format_filter="tutorial", language_filter="english")
        self.assertEqual((long_form["comparison_measure"], long_form["comparison_median"]), (MEASURE_PER_COVERED_DAY, 240.0))
        self.linked(1000, 30.0, labels=SHORT_LABELS)
        pooled = self.store.cohort_analytics(language_filter="english")
        self.assertEqual((pooled["comparison_measure"], pooled["comparison_median"], pooled["comparison_sample_size"]),
                         (MEASURE_MIXED, None, 0))

    def test_an_empty_cohort_still_names_its_measure(self):
        empty = self.store.cohort_analytics(format_filter="youtube_shorts", language_filter="english")
        self.assertEqual((empty["comparison_measure"], empty["comparison_median"]), (MEASURE_WINDOW_TOTAL, None))

    def diagnosis(self, video_format: str, labels: dict) -> dict:
        """One video with 300 views in 25 hours among five peers with 470 in 47."""
        video_id = self.linked(300, 25.0, video_format=video_format, labels=labels)
        for _ in range(5):
            self.linked(470, 47.0, video_format=video_format, labels=labels)
        return self.store.linked_package_report(self.run_ids[video_id])["diagnosis"]

    def test_a_shorts_verdict_reads_totals_so_the_short_window_does_not_win(self):
        diagnosis = self.diagnosis("youtube_shorts", SHORT_LABELS)
        self.assertEqual(diagnosis["verdict"], "BELOW BASELINE")
        below = next(note for note in diagnosis["needs_improvement"] if "comparable median" in note)
        self.assertIn("Views are below the 24h comparable median (470)", below)
        self.assertIn("does not say why", below)

    def test_a_long_videos_verdict_reads_views_per_covered_day(self):
        tutorial = {**SHORT_LABELS, "format": "tutorial", "duration_bucket": "3_to_10m"}
        diagnosis = self.diagnosis("tutorial", tutorial)
        # 300 in 25 hours is 288 a day; the peers' 470 in 47 hours is 240.
        self.assertEqual(diagnosis["verdict"], "ABOVE BASELINE")
        self.assertIn("Views per covered day are at or above the 24h comparable median (240).", diagnosis["what_worked"])

    def test_a_diagnosis_makes_no_promise_and_cites_no_folklore_benchmark(self):
        for video_format, labels in (("youtube_shorts", SHORT_LABELS),):
            diagnosis = self.diagnosis(video_format, labels)
            said = " ".join([diagnosis["verdict"], *diagnosis["what_worked"], *diagnosis["needs_improvement"]]).casefold()
            for promise in PROMISES:
                self.assertNotIn(promise, said)
        # A lone video has no peers: its percentage viewed is reported, neither praised nor faulted.
        lone = self.linked(500, 30.0, language="tamil", labels={**SHORT_LABELS, "language": "tamil"})
        alone = self.store.linked_package_report(self.run_ids[lone])["diagnosis"]
        said = " ".join([*alone["what_worked"], *alone["needs_improvement"]])
        self.assertIn("YouTube publishes no benchmark", said)
        self.assertNotIn("promising", said)


class RetentionPatternChanceTests(LearningFixture):
    """A structure's median percentage viewed is marked as different only when chance cannot explain it."""

    @staticmethod
    def assistant(clear: bool) -> dict:
        return {"retention_assistant": {
            "rule_version": "phase5-v1", "opening": {"clarity": "clear" if clear else "unclear"},
            "pacing": {"format_assessment": "steady"}, "quote_presentation": {},
        }}

    def hook_patterns(self) -> dict[str, dict]:
        summary = self.store.retention_learning_summary(format_filter="youtube_shorts", language_filter="english")
        self.assertEqual(summary["status"], "observed_correlations")
        self.assertIn("only when a rank-sum test separates them", summary["message"])
        return {item["value"]: item for item in summary["patterns"] if item["feature"] == "hook_structure"}

    def test_a_group_that_really_differs_is_marked_and_the_rest_are_not(self):
        # Thirteen of each: round 2 marks a group only when it also passed ten uploads earlier, which needs
        # eight of each then. (Ten of each were enough for the single look of round 1.)
        for index in range(13):
            self.linked(1000, payload=self.assistant(True), retention=80.0 + index)
            self.linked(1000, payload=self.assistant(False), retention=50.0 + index)
        patterns = self.hook_patterns()
        clear = patterns["subject_clear"]
        self.assertTrue(clear["differs_from_other_videos"])
        self.assertLess(clear["chance_test"]["adjusted_p_value"], clear["chance_test"]["alpha"])
        self.assertTrue(clear["chance_test"]["passed_earlier_look"])
        self.assertEqual((clear["other_videos"], clear["other_median_average_viewed_percentage"]), (13, 56.0))
        self.assertIn("an association, not a cause", clear["observation"])
        # The group that ranks lower is the other side of the same gap; it is not marked as a pattern.
        self.assertFalse(patterns["subject_needs_review"]["differs_from_other_videos"])

    def test_a_gap_seen_at_one_look_only_is_not_marked(self):
        # Ten of each: testable now (ten against ten), not ten uploads ago (five against five).
        for index in range(10):
            self.linked(1000, payload=self.assistant(True), retention=80.0 + index)
            self.linked(1000, payload=self.assistant(False), retention=50.0 + index)
        clear = self.hook_patterns()["subject_clear"]
        self.assertTrue(clear["chance_test"]["passes_this_look"])
        self.assertFalse(clear["chance_test"]["passed_earlier_look"])
        self.assertFalse(clear["differs_from_other_videos"])
        self.assertIn("treated as chance", clear["observation"])

    def test_interleaved_groups_are_reported_as_chance(self):
        for index in range(10):
            self.linked(1000, payload=self.assistant(True), retention=60.0 + 2 * index)
            self.linked(1000, payload=self.assistant(False), retention=61.0 + 2 * index)
        for pattern in self.hook_patterns().values():
            self.assertFalse(pattern["differs_from_other_videos"])
            self.assertTrue(pattern["chance_test"]["tested"])
            self.assertIn("a difference chance explains", pattern["observation"])

    def test_too_few_videos_on_a_side_is_never_marked(self):
        for index in range(6):
            self.linked(1000, payload=self.assistant(True), retention=95.0 + index / 10)
            self.linked(1000, payload=self.assistant(False), retention=20.0 + index / 10)
        for pattern in self.hook_patterns().values():
            self.assertFalse(pattern["differs_from_other_videos"])
            self.assertEqual((pattern["chance_test"]["tested"], pattern["chance_test"]["p_value"]), (False, None))
            self.assertIn("Too few videos on each side", pattern["observation"])


def _package(score: float = 7.5, opportunity: float | None = 50.0) -> dict:
    return {
        "title": "Current title", "content_angle": "Story",
        "title_optimization": {"scored_variants": [{"title": "Current title", "score": score},
                                                   {"title": "Second title", "score": score - 1}]},
        "opportunity_gap_analysis": {"opportunity_score": {"score": opportunity}},
    }


ANGLES = [
    {"content_angle": "Story", "run_count": 1, "avg_title_score": 9.5},
    {"content_angle": "Tutorial", "run_count": 30, "avg_title_score": 8.0},
    {"content_angle": "Listicle", "run_count": 12, "avg_title_score": 7.0},
]


def _feedback(angles: list | None = None, scorecard: dict | None = None, score: float = 7.5) -> dict:
    learning = {"angle_effectiveness": ANGLES if angles is None else angles,
                "winning_titles": [{"title": "Highest scored title"}]}
    return build_feedback_package(
        _package(score), {"youtube_results": []}, learning,
        scorecard or {"total_runs": 43, "avg_title_score": 7.0, "avg_opportunity_score": 40.0},
    )


class LearningEngineLabelTests(unittest.TestCase):
    def test_winning_patterns_say_they_rank_a_wording_heuristic(self):
        patterns = _feedback()["winning_patterns"]
        self.assertEqual(patterns["basis"], "wording_heuristic_ranking")
        self.assertFalse(patterns["performance_evidence"])
        self.assertTrue(patterns["label"].startswith("Wording-heuristic ranking"))
        self.assertIn("never from views", patterns["label"])
        self.assertTrue(patterns["observation"].startswith("Wording-heuristic ranking"))
        self.assertIn("not a record of what performed", patterns["observation"])
        self.assertIn("not a CTR prediction", patterns["observation"])
        self.assertIn("not a views prediction", patterns["observation"])
        self.assertNotIn("winning angle", patterns["observation"])
        # The old names stay for existing readers, beside names that say what they hold.
        self.assertEqual((patterns["best_angle_so_far"], patterns["highest_scored_angle"]), ("Tutorial", "Tutorial"))
        self.assertEqual((patterns["best_title_so_far"], patterns["highest_scored_title"]),
                         ("Highest scored title", "Highest scored title"))

    def test_too_few_runs_is_still_labelled(self):
        patterns = _feedback(angles=[{"content_angle": "Story", "run_count": 2, "avg_title_score": 8.0}])["winning_patterns"]
        self.assertEqual((patterns["best_angle_so_far"], patterns["highest_scored_angle"]), ("UNKNOWN", None))
        self.assertEqual(patterns["basis"], "wording_heuristic_ranking")
        self.assertFalse(patterns["performance_evidence"])
        self.assertIn("not a CTR prediction", patterns["observation"])

    def test_the_learning_engine_block_is_labelled_too(self):
        engine = _feedback()["learning_engine"]
        self.assertEqual(engine["basis"], "wording_heuristic_ranking")
        self.assertFalse(engine["performance_evidence"])
        self.assertIn("not a record of what performed", engine["note"])
        for key in ("current_angle", "angle_effectiveness", "retention_pattern", "recent_runs"):
            self.assertIn(key, engine)

    def test_ctr_prediction_keeps_its_key_and_gains_an_honest_twin(self):
        feedback = _feedback(score=8.4)
        self.assertEqual(feedback["title_wording_score"], feedback["ctr_prediction"])
        self.assertIsNot(feedback["title_wording_score"], feedback["ctr_prediction"])
        score = feedback["ctr_prediction"]
        self.assertEqual(score["title_quality_score"], 8.4)
        self.assertIsNone(score["actual_ctr_percent"])
        self.assertFalse(score["is_prediction"])
        self.assertEqual(score["kind"], "title_wording_heuristic")
        for key in ("label", "title_quality_score", "actual_ctr_percent", "confidence", "expected_band", "reason"):
            self.assertIn(key, score)

    def test_every_text_in_the_score_says_it_predicts_neither_ctr_nor_views(self):
        for score_value in (9.0, 7.0, 3.0):
            score = _feedback(score=score_value)["title_wording_score"]
            for key in ("reason", "label_meaning"):
                self.assertIn("not a CTR prediction", score[key])
                self.assertIn("not a views prediction", score[key])
            self.assertIn("No CTR or views band is predicted", score["expected_band"])
            self.assertNotIn("predicted_ctr_percent", score)

    def test_a_history_comparison_never_reads_as_a_forecast(self):
        cases = {
            "above": _feedback(score=9.0),
            "below": _feedback(score=5.0, scorecard={"total_runs": 43, "avg_title_score": 7.0, "avg_opportunity_score": 90.0}),
            "mixed": _feedback(score=9.0, scorecard={"total_runs": 43, "avg_title_score": 7.0, "avg_opportunity_score": 90.0}),
        }
        for name, feedback in cases.items():
            with self.subTest(case=name):
                summary = feedback["historical_comparison"]["summary"]
                self.assertIn("not predictions of views", summary)
                self.assertNotIn("stronger angle", summary)
                self.assertNotIn("needs work", summary)
        collecting = _feedback(scorecard={"total_runs": 0})["historical_comparison"]["summary"]
        self.assertIn("still collecting history", collecting)

    def test_no_text_in_the_package_implies_predicted_reach(self):
        feedback = _feedback()

        def strings(value):
            if isinstance(value, str):
                yield value
            elif isinstance(value, dict):
                for item in value.values():
                    yield from strings(item)
            elif isinstance(value, list):
                for item in value:
                    yield from strings(item)

        said = " ".join(strings({key: feedback[key] for key in (
            "winning_patterns", "ctr_prediction", "title_wording_score", "historical_comparison")})).casefold()
        for promise in PROMISES + ("winning angle", "expected ctr", "likely to"):
            self.assertNotIn(promise, said)
