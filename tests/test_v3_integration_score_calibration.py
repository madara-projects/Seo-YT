"""The Opportunity Score calibration compares each format on history_store's measure.

A Short's views arrive within about a day, so dividing them by the hours its
completed window covers (25 to 47 for a "24h" window) ranked a Short higher
only because its window was shorter. A group of Shorts is therefore compared
on the window's total views, a long-form group on views per covered day, and
the two are never compared with each other. These tests pin that, and that
every sentence and key in the result names the measure that was really used.
"""

import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

from win_engine.api import routes
from win_engine.api.app import create_app
from win_engine.core.config import Settings
from win_engine.feedback.history_store import (
    ANALYTICS_ZONE, FORMAT_VALUES, MEASURE_LABELS, MEASURE_MIXED, MEASURE_PER_COVERED_DAY, MEASURE_REASONS,
    MEASURE_WINDOW_TOTAL, SHORT_FORMATS, HistoryStore, comparison_measure, window_outcome,
)
from win_engine.feedback.score_calibration import (
    _RECOMMENDATIONS, _VERDICT_LABELS, _group_result, calibrate_opportunity_score, opportunity_score_calibration,
)

TOTAL_LABEL = MEASURE_LABELS[MEASURE_WINDOW_TOTAL]
PER_DAY_LABEL = MEASURE_LABELS[MEASURE_PER_COVERED_DAY]

# Ten videos whose scores rise while their windows shorten from 47 to 25 hours.
SCORES = [30 + 5 * index for index in range(10)]
HOURS = [47, 44.5, 42, 39.5, 37, 34.5, 32, 29.5, 27, 25]
# The total falls a little with each step, yet the views per covered day rise
# (510.6 for the first, 873.6 for the last): the shorter window flatters it.
FALLING_TOTALS = [1000 - 10 * index for index in range(10)]


def _sample(index, score, views, hours, fmt="youtube_shorts", language="english"):
    """A sample as given directly: views, coverage and the per-day figure, no compared value."""
    return {
        "analysis_run_id": index + 1, "youtube_video_id": f"video{index:06d}", "opportunity_score": float(score),
        "views": float(views), "covered_hours": hours, "views_per_covered_day": round(views * 24 / hours, 2),
        "format": fmt, "language": language,
    }


def _samples(totals, fmt="youtube_shorts", language="english", start=0, scores=SCORES, hours=HOURS):
    return [
        _sample(start + index, score, views, covered, fmt, language)
        for index, (score, views, covered) in enumerate(zip(scores, totals, hours))
    ]


def _visible_text(result):
    """Every sentence of a result that a creator reads."""
    parts = [
        result["summary"], result["verdict_label"], result["outcome_label"], result["needed"],
        result["recommendation_text"], result["comparison_measure_label"], result["comparison_measure_reason"],
        *result["caveats"],
    ]
    return " ".join(part for part in parts if part)


class GroupMeasureTests(unittest.TestCase):
    """What one format-and-language group is compared on."""

    def test_two_shorts_with_equal_totals_are_not_ranked_apart_by_their_windows(self):
        # 1,000 views over 25 hours is 960 a day, over 47 hours 510.64: equal as Shorts.
        members = [_sample(0, 80, 1000, 25), _sample(1, 40, 1000, 47), _sample(2, 60, 1000, 36)]
        self.assertNotEqual(members[0]["views_per_covered_day"], members[1]["views_per_covered_day"])
        group = _group_result("youtube_shorts", "english", members)
        self.assertEqual(group["direction"], None)
        self.assertEqual(group["higher_scoring"]["comparison_median"], group["lower_scoring"]["comparison_median"])
        self.assertEqual(group["higher_scoring"]["comparison_median"], 1000.0)
        # The same three as long videos are still ranked per covered day.
        long_group = _group_result("long_form", "english", members)
        self.assertEqual(long_group["higher_scoring"]["comparison_median"], 960.0)
        self.assertEqual(long_group["lower_scoring"]["comparison_median"], 510.64)

    def test_equal_shorts_give_no_relationship_where_per_day_gave_a_perfect_one(self):
        equal = [1000] * 10
        shorts = calibrate_opportunity_score(_samples(equal), snapshot_window="24h")
        # Ten equal totals have no order at all, so nothing is claimed.
        self.assertEqual(shorts["status"], "insufficient_evidence")
        self.assertIsNone(shorts["spearman_rho"])
        self.assertIsNone(shorts["recommendation"])
        self.assertIsNone(shorts["groups"][0]["direction"])
        # Per covered day the same ten read as a perfect relationship: the bias.
        long_form = calibrate_opportunity_score(_samples(equal, fmt="long_form"), snapshot_window="24h")
        self.assertEqual((long_form["status"], long_form["spearman_rho"]), ("higher_scores_did_better", 1.0))

    def test_a_short_with_fewer_views_and_a_shorter_window_does_not_beat_one_with_more(self):
        result = calibrate_opportunity_score(_samples(FALLING_TOTALS), snapshot_window="24h")
        self.assertEqual(result["status"], "lower_scores_did_better")
        self.assertEqual(result["spearman_rho"], -1.0)
        group = result["groups"][0]
        self.assertEqual(group["direction"], "lower")
        self.assertEqual(group["comparison_measure"], MEASURE_WINDOW_TOTAL)
        self.assertEqual(group["comparison_measure_label"], TOTAL_LABEL)
        higher, lower = group["higher_scoring"], group["lower_scoring"]
        self.assertLess(higher["comparison_median"], lower["comparison_median"])
        # The compared median of a Short is its raw total; the per-day median is
        # still reported, and still points the other way.
        self.assertEqual((higher["comparison_median"], lower["comparison_median"]), (930.0, 980.0))
        self.assertEqual((higher["median_views"], lower["median_views"]), (930.0, 980.0))
        self.assertGreater(higher["median_views_per_covered_day"], lower["median_views_per_covered_day"])

    def test_long_form_keeps_the_per_covered_day_comparison(self):
        result = calibrate_opportunity_score(_samples(FALLING_TOTALS, fmt="long_form"), snapshot_window="24h")
        self.assertEqual(result["status"], "higher_scores_did_better")
        self.assertEqual(result["spearman_rho"], 1.0)
        group = result["groups"][0]
        self.assertEqual(group["direction"], "higher")
        self.assertEqual(group["comparison_measure"], MEASURE_PER_COVERED_DAY)
        self.assertEqual(group["comparison_measure_label"], PER_DAY_LABEL)
        for half in (group["higher_scoring"], group["lower_scoring"]):
            self.assertEqual(half["comparison_median"], half["median_views_per_covered_day"])
            self.assertNotEqual(half["comparison_median"], half["median_views"])

    def test_the_direction_of_shorts_follows_totals_when_both_figures_are_given(self):
        # The members of test_score_calibration's long-form test: fewer raw
        # views and more per covered day for the higher scores.
        members = [
            {"opportunity_score": score, "views": views, "views_per_covered_day": per_day}
            for score, views, per_day in ((90, 300, 288.0), (80, 310, 290.0), (50, 400, 260.0), (20, 470, 240.0), (10, 480, 245.0))
        ]
        group = _group_result("youtube_shorts", "english", members)
        self.assertEqual(group["direction"], "lower")
        self.assertEqual(group["spearman_rho"], -1.0)
        self.assertEqual((group["higher_scoring"]["comparison_median"], group["lower_scoring"]["comparison_median"]), (305.0, 475.0))

    def test_a_collected_value_is_used_as_given(self):
        # _collect stores each video's value on its measure; the group does not
        # recompute it from another figure.
        members = [
            {"opportunity_score": score, "views": 1.0, "views_per_covered_day": 1.0, "comparison_value": value}
            for score, value in ((10, 5.0), (20, 4.0), (30, 3.0), (40, 2.0), (50, 1.0))
        ]
        for fmt in ("youtube_shorts", "long_form"):
            with self.subTest(fmt=fmt):
                self.assertEqual(_group_result(fmt, "english", members)["spearman_rho"], -1.0)

    def test_every_format_gets_the_measure_history_store_gives_it(self):
        members = _samples(FALLING_TOTALS)
        for fmt in sorted(FORMAT_VALUES - {"unknown"}):
            with self.subTest(fmt=fmt):
                group = _group_result(fmt, "english", members)
                self.assertEqual(group["comparison_measure"], comparison_measure([fmt]))
                # One format is one measure: a group is never the mixed cohort.
                self.assertNotEqual(group["comparison_measure"], MEASURE_MIXED)
                expected = MEASURE_WINDOW_TOTAL if fmt in SHORT_FORMATS else MEASURE_PER_COVERED_DAY
                self.assertEqual(group["comparison_measure"], expected)
                self.assertEqual(group["direction"], "lower" if fmt in SHORT_FORMATS else "higher")


class MixedFormatTests(unittest.TestCase):
    """Shorts and long videos in one calibration: each on its own measure, never against each other."""

    def test_shorts_and_long_videos_are_not_compared_with_each_other(self):
        # Low-scoring Shorts with large totals and high-scoring long videos with
        # small ones: pooled, higher scores would go with far fewer views.
        shorts = _samples([50000 + 1000 * index for index in range(5)], scores=[10, 12, 14, 16, 18], hours=[47, 40, 36, 30, 25])
        long_form = _samples(
            [50 + 10 * index for index in range(5)], fmt="long_form", start=5, scores=[80, 82, 84, 86, 88], hours=[30] * 5,
        )
        result = calibrate_opportunity_score(shorts + long_form, snapshot_window="24h")
        self.assertEqual(result["status"], "higher_scores_did_better")
        self.assertEqual(result["spearman_rho"], 1.0)
        self.assertEqual(result["compared_sample_size"], 10)
        self.assertEqual(
            {group["format"]: (group["comparison_measure"], group["spearman_rho"]) for group in result["groups"]},
            {"youtube_shorts": (MEASURE_WINDOW_TOTAL, 1.0), "long_form": (MEASURE_PER_COVERED_DAY, 1.0)},
        )
        self.assertEqual(result["comparison_measure"], MEASURE_MIXED)
        self.assertEqual(result["comparison_measure_label"], MEASURE_LABELS[MEASURE_MIXED])
        self.assertEqual(result["comparison_measure_reason"], MEASURE_REASONS[MEASURE_MIXED])
        self.assertEqual(result["outcome"], "each_formats_own_measure_at_completed_window")
        for text in (result["outcome_label"], result["summary"]):
            self.assertIn("Shorts", text)
            self.assertIn("long-form", text)
            self.assertIn("views per covered day", text.lower())
            self.assertIn("total views", text.lower())
        self.assertIn(MEASURE_REASONS[MEASURE_MIXED], result["caveats"])
        self.assertIn("not compared with each other", " ".join(result["caveats"]))

    def test_each_group_disagreeing_on_its_own_measure_is_not_a_relationship(self):
        # The same videos as Shorts (totals fall) and as long videos (per day rises).
        samples = _samples(FALLING_TOTALS) + _samples(FALLING_TOTALS, fmt="long_form", start=10)
        result = calibrate_opportunity_score(samples, snapshot_window="24h")
        self.assertEqual(
            {group["format"]: group["spearman_rho"] for group in result["groups"]},
            {"youtube_shorts": -1.0, "long_form": 1.0},
        )
        self.assertEqual(result["status"], "no_clear_relationship")
        self.assertEqual(result["spearman_rho"], 0.0)

    def test_the_summary_names_only_the_measure_of_the_groups_behind_the_verdict(self):
        # Two long videos are listed with their medians but are too few to compare.
        samples = _samples(FALLING_TOTALS) + _samples([400, 900], fmt="long_form", start=10, scores=[20, 70], hours=[30, 30])
        result = calibrate_opportunity_score(samples, snapshot_window="24h")
        self.assertEqual(result["compared_sample_size"], 10)
        self.assertEqual(result["status"], "lower_scores_did_better")
        self.assertIn(f"compared on {TOTAL_LABEL}", result["summary"])
        self.assertNotIn("per covered day", result["summary"])
        self.assertIn("In 10 comparable video(s)", result["summary"])
        # Both groups are listed, so the heading and the key cover both measures.
        self.assertEqual(result["comparison_measure"], MEASURE_MIXED)
        self.assertIn("long-form", result["outcome_label"])
        long_group = next(group for group in result["groups"] if group["format"] == "long_form")
        self.assertEqual((long_group["comparison_measure"], long_group["spearman_rho"]), (MEASURE_PER_COVERED_DAY, None))

    def test_a_quote_short_and_a_shorts_group_share_one_measure(self):
        samples = _samples(FALLING_TOTALS[:5]) + _samples(FALLING_TOTALS[5:], fmt="quote", start=5, scores=SCORES[5:], hours=HOURS[5:])
        result = calibrate_opportunity_score(samples, snapshot_window="24h")
        self.assertEqual(result["comparison_measure"], MEASURE_WINDOW_TOTAL)
        self.assertEqual({group["comparison_measure"] for group in result["groups"]}, {MEASURE_WINDOW_TOTAL})
        self.assertEqual(len(result["groups"]), 2)


class SentenceTests(unittest.TestCase):
    """Every sentence and key names the measure that was used."""

    def test_shorts_are_described_on_total_views_everywhere(self):
        result = calibrate_opportunity_score(_samples(FALLING_TOTALS), snapshot_window="24h")
        self.assertEqual(result["comparison_measure"], MEASURE_WINDOW_TOTAL)
        self.assertEqual(result["comparison_measure_label"], TOTAL_LABEL)
        self.assertEqual(result["comparison_measure_reason"], MEASURE_REASONS[MEASURE_WINDOW_TOTAL])
        self.assertEqual(result["outcome"], "total_views_at_completed_window")
        self.assertEqual(result["outcome_label"], "Total views in the completed 24h window")
        self.assertIn(f"compared on {TOTAL_LABEL}", result["summary"])
        self.assertIn(MEASURE_REASONS[MEASURE_WINDOW_TOTAL], result["caveats"])
        # Nothing a creator reads says a Short was compared per covered day.
        self.assertNotIn("per covered day", _visible_text(result).lower())
        self.assertNotIn("per_covered_day", result["outcome"])

    def test_long_form_is_described_per_covered_day_everywhere(self):
        result = calibrate_opportunity_score(_samples(FALLING_TOTALS, fmt="tutorial"), snapshot_window="7d")
        self.assertEqual(result["comparison_measure"], MEASURE_PER_COVERED_DAY)
        self.assertEqual(result["comparison_measure_label"], PER_DAY_LABEL)
        self.assertEqual(result["outcome"], "views_per_covered_day_at_completed_window")
        self.assertEqual(result["outcome_label"], "Views per covered day at the completed 7d window")
        self.assertIn(f"compared on {PER_DAY_LABEL}", result["summary"])
        self.assertIn(MEASURE_REASONS[MEASURE_PER_COVERED_DAY], result["caveats"])
        self.assertNotIn(MEASURE_REASONS[MEASURE_WINDOW_TOTAL], result["caveats"])

    def test_each_status_names_its_measure(self):
        cases = {
            "higher_scores_did_better": [100 + 50 * index for index in range(10)],
            "lower_scores_did_better": FALLING_TOTALS,
            "no_clear_relationship": [1000, 100, 900, 200, 800, 300, 700, 400, 600, 500],
        }
        for status, totals in cases.items():
            # Equal windows, so both measures give the same order.
            for fmt, label, other in (("youtube_shorts", TOTAL_LABEL, PER_DAY_LABEL), ("long_form", PER_DAY_LABEL, TOTAL_LABEL)):
                with self.subTest(status=status, fmt=fmt):
                    result = calibrate_opportunity_score(_samples(totals, fmt=fmt, hours=[30] * 10), snapshot_window="24h")
                    self.assertEqual(result["status"], status)
                    self.assertIn(f"compared on {label}", result["summary"])
                    self.assertNotIn(other, result["summary"])
                    self.assertIn("association, not causation", result["summary"])

    def test_nothing_compared_names_no_measure(self):
        result = calibrate_opportunity_score([], snapshot_window="24h")
        self.assertEqual(result["status"], "insufficient_evidence")
        for key in ("comparison_measure", "comparison_measure_label", "comparison_measure_reason", "outcome", "outcome_label"):
            self.assertIsNone(result[key], key)
        # The method is still stated, for both kinds of video.
        method = result["caveats"][-1]
        self.assertIn(TOTAL_LABEL, method)
        self.assertIn(PER_DAY_LABEL, method)
        self.assertIn("never compared with each other", method)
        for reason in MEASURE_REASONS.values():
            self.assertNotIn(reason, result["caveats"])

    def test_too_few_videos_still_name_the_measure_of_the_groups_shown(self):
        result = calibrate_opportunity_score(_samples(FALLING_TOTALS[:3]), snapshot_window="24h")
        self.assertEqual(result["status"], "insufficient_evidence")
        self.assertEqual(result["comparison_measure"], MEASURE_WINDOW_TOTAL)
        self.assertEqual(result["outcome_label"], "Total views in the completed 24h window")
        self.assertNotIn("per covered day", _visible_text(result).lower())
        self.assertIn("at least 24 for a Short", result["needed"])

    def test_no_verdict_or_recommendation_implies_predicted_reach(self):
        claims = ("will ", "predicts", "expect", "reach", "guarantee", "likely", "forecasts", "should get", "algorithm")
        for text in (*_RECOMMENDATIONS.values(), *_VERDICT_LABELS.values()):
            for claim in claims:
                self.assertNotIn(claim, text.lower(), text)
        # A recommendation is about past results, and "keep" says it is no forecast.
        self.assertIn("not a forecast", _RECOMMENDATIONS["keep"])
        self.assertIn("in your own results", _RECOMMENDATIONS["retire"])
        for fmt in ("youtube_shorts", "long_form"):
            retired = calibrate_opportunity_score(
                # Equal windows: the totals and the per-day figures fall together.
                _samples(FALLING_TOTALS, fmt=fmt, hours=[30] * 10), snapshot_window="24h",
            )
            with self.subTest(fmt=fmt):
                self.assertEqual(retired["recommendation"], "retire")
                text = _visible_text(retired).lower()
                self.assertIn("not a prediction of views", text)
                self.assertIn("association", text)
                for claim in ("will ", "predicts", "expect", "guarantee", "likely", "should get", "algorithm"):
                    self.assertNotIn(claim, text)

    def test_the_new_keys_sit_beside_the_old_ones(self):
        result = calibrate_opportunity_score(_samples(FALLING_TOTALS), snapshot_window="24h")
        for key in (
            "status", "verdict_label", "interpretation", "snapshot_window", "outcome", "outcome_label", "sample_size",
            "compared_sample_size", "minimum_group_samples", "evidence_level", "confidence_label", "spearman_rho",
            "association_threshold", "groups", "recommendation", "recommendation_text", "summary", "needed", "caveats",
            "comparison_measure", "comparison_measure_label", "comparison_measure_reason",
        ):
            self.assertIn(key, result)
        group = result["groups"][0]
        for key in ("format", "language", "sample_size", "enough_samples", "median_score", "higher_scoring", "lower_scoring",
                    "spearman_rho", "direction", "comparison_measure", "comparison_measure_label"):
            self.assertIn(key, group)
        self.assertEqual(
            set(group["higher_scoring"]), {"sample_size", "median_views", "median_views_per_covered_day", "comparison_median"},
        )


def _iso(days_ago: float) -> str:
    return (datetime.now(timezone.utc) - timedelta(days=days_ago)).isoformat()


class StoredWindowTests(unittest.TestCase):
    """The same rules on videos read from the history database."""

    def setUp(self) -> None:
        self.dir = tempfile.TemporaryDirectory()
        # HistoryStore closes each connection it opens, so the folder can go.
        self.addCleanup(self.dir.cleanup)
        self.path = str(Path(self.dir.name) / "calibration.db")
        self.store = HistoryStore(self.path)
        with self.store._connect() as connection:
            connection.execute(
                "INSERT INTO youtube_channel_connection (id, encrypted_refresh_token, channel_id, channel_title, connected_at, updated_at) "
                "VALUES (1, 'token', ?, 'Owner', '2026-08-01T00:00:00Z', '2026-08-01T00:00:00Z')",
                ("UC-owner",),
            )

    def video(self, video_id, score, views, hours, *, fmt="Short", language="english"):
        """A verified video with a completed 24h window covering `hours` (None: coverage unknown)."""
        run_id = self.store.record_analysis_run(video_id, "browse", "emotion", video_id, 7.0, "LOW", "WORKABLE", score, {})
        published = _iso(40)
        self.store.link_published_video(
            run_id, video_id, published, format_val=fmt, language=language, ownership_state="verified",
            ownership_verified=True, verified_channel_id="UC-owner", ownership_verified_at=_iso(39),
        )
        last_day = (datetime.fromisoformat(published) + timedelta(hours=24)).astimezone(ANALYTICS_ZONE).date().isoformat()
        self.store.record_performance_snapshot(video_id, 48, views=views, snapshot_window="24h", source_end_date=last_day)
        with self.store._connect() as connection:
            # Unknown coverage: none stored and no range end to work it out from.
            connection.execute(
                "UPDATE video_performance_snapshots SET covered_hours = ?, source_end_date = CASE WHEN ? IS NULL THEN NULL ELSE source_end_date END "
                "WHERE youtube_video_id = ?",
                (hours, hours, video_id),
            )

    def videos(self, totals, *, fmt="Short", prefix="short", scores=SCORES, hours=HOURS):
        for index, (score, views, covered) in enumerate(zip(scores, totals, hours)):
            self.video(f"{prefix}{index:06d}", score, views, covered, fmt=fmt)

    def test_stored_shorts_are_compared_on_their_totals(self):
        self.videos(FALLING_TOTALS)
        result = opportunity_score_calibration(self.store, snapshot_window="24h")
        self.assertEqual(result["sample_size"], 10)
        self.assertEqual((result["status"], result["spearman_rho"]), ("lower_scores_did_better", -1.0))
        self.assertEqual(result["comparison_measure"], MEASURE_WINDOW_TOTAL)
        self.assertEqual(result["outcome_label"], "Total views in the completed 24h window")
        self.assertEqual(result["recommendation"], "retire")
        self.assertNotIn("per covered day", _visible_text(result).lower())
        self.assertEqual(set(result["excluded"].values()), {0})

    def test_the_same_stored_videos_as_long_form_are_compared_per_covered_day(self):
        self.videos(FALLING_TOTALS, fmt="long_form", prefix="longv")
        result = opportunity_score_calibration(self.store, snapshot_window="24h")
        self.assertEqual((result["status"], result["spearman_rho"]), ("higher_scores_did_better", 1.0))
        self.assertEqual(result["comparison_measure"], MEASURE_PER_COVERED_DAY)
        self.assertEqual(result["outcome"], "views_per_covered_day_at_completed_window")
        self.assertEqual(result["recommendation"], "keep")

    def test_equal_stored_shorts_do_not_read_as_a_relationship(self):
        self.videos([1000] * 10)
        result = opportunity_score_calibration(self.store, snapshot_window="24h")
        self.assertEqual(result["sample_size"], 10)
        self.assertEqual(result["status"], "insufficient_evidence")
        self.assertIsNone(result["spearman_rho"])
        group = result["groups"][0]
        self.assertEqual(group["higher_scoring"]["comparison_median"], group["lower_scoring"]["comparison_median"])
        # The per-day medians differ only because the windows do.
        self.assertGreater(group["higher_scoring"]["median_views_per_covered_day"], group["lower_scoring"]["median_views_per_covered_day"])

    def test_unknown_coverage_leaves_out_a_short_and_a_long_video_alike(self):
        # history_store compares a Short's total only when its window is known
        # to cover a day, so unknown coverage excludes it as it does a long video.
        self.assertIsNone(window_outcome(99999, None, MEASURE_WINDOW_TOTAL))
        self.assertIsNone(window_outcome(99999, None, MEASURE_PER_COVERED_DAY))
        self.video("shortknown1", 40, 500, 30)
        self.video("shortnocov1", 90, 99999, None)
        self.video("longknown01", 40, 500, 30, fmt="long_form")
        self.video("longnocov01", 90, 99999, None, fmt="long_form")
        result = opportunity_score_calibration(self.store, snapshot_window="24h")
        self.assertEqual(result["sample_size"], 2)
        self.assertEqual(result["excluded"]["coverage_unknown"], 2)
        self.assertEqual(result["excluded"]["window_under_24_hours"], 0)
        self.assertEqual(result["windows"]["24h"], 2)
        self.assertEqual(sorted(group["format"] for group in result["groups"]), ["long_form", "youtube_shorts"])
        self.assertEqual({group["sample_size"] for group in result["groups"]}, {1})

    def test_a_short_whose_window_is_known_to_be_under_a_day_is_left_out_and_said_so(self):
        self.assertIsNone(window_outcome(99999, 23.9, MEASURE_WINDOW_TOTAL))
        self.assertEqual(window_outcome(700, 24, MEASURE_WINDOW_TOTAL), 700.0)
        self.video("shortbrief1", 90, 99999, 23.9)
        self.video("shortfull01", 40, 700, 24)
        # A long video's per-day figure needs no minimum, as before.
        self.video("longbrief01", 60, 480, 12, fmt="long_form")
        result = opportunity_score_calibration(self.store, snapshot_window="24h")
        self.assertEqual(result["excluded"]["window_under_24_hours"], 1)
        self.assertEqual(result["excluded"]["coverage_unknown"], 0)
        self.assertEqual(result["sample_size"], 2)
        groups = {group["format"]: group for group in result["groups"]}
        self.assertEqual(groups["youtube_shorts"]["sample_size"], 1)
        self.assertEqual(groups["long_form"]["sample_size"], 1)
        self.assertEqual(result["links_considered"], 3)

    def test_the_endpoint_reports_the_measure(self):
        self.videos(FALLING_TOTALS[:5], scores=SCORES[:5], hours=HOURS[:5])
        settings = Settings(database_path=self.path, allowed_hosts="testserver", app_environment="development")
        with patch.object(routes, "get_settings", return_value=settings), \
             patch("win_engine.core.config.get_settings", return_value=settings):
            client = TestClient(create_app(), raise_server_exceptions=False)
            response = client.get("/api/opportunity-score/calibration?window=24h")
        self.assertEqual(response.status_code, 200)
        body = response.json()
        self.assertEqual(body["comparison_measure"], MEASURE_WINDOW_TOTAL)
        self.assertEqual(body["comparison_measure_label"], TOTAL_LABEL)
        self.assertEqual(body["outcome_label"], "Total views in the completed 24h window")
        self.assertEqual(body["groups"][0]["comparison_measure"], MEASURE_WINDOW_TOTAL)
        self.assertEqual(body["groups"][0]["higher_scoring"]["comparison_median"], body["groups"][0]["higher_scoring"]["median_views"])
        self.assertEqual(body["status"], "lower_scores_did_better")
        # Five videos are an early signal: reported, with no recommendation.
        self.assertIsNone(body["recommendation"])
