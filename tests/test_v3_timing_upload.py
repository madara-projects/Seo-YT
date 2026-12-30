"""Gate v3: upload timing gives a personal window only when the channel's own history earns one.

A window is recommended when one posting slot's videos did better than the
rest by more than chance (strategy_layer.slot_separation_test). Everything
else is ``no_reliable_pattern``: no slot, YouTube's own statement, and the
hours the viewers are online offered as exactly that.
"""

from __future__ import annotations

import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

from win_engine.analysis.strategy_layer import (
    TIMING_MIN_SLOT_VIDEOS, YOUTUBE_PUBLISH_TIME_SOURCE, build_upload_timing, rank_sum_test, slot_separation_test,
)
from win_engine.feedback.history_store import ANALYTICS_ZONE, HistoryStore

IST = ZoneInfo("Asia/Kolkata")
NOW = datetime(2026, 12, 24, 6, tzinfo=timezone.utc)  # 11:30 on a Thursday in India
# Every key the interface and the history exports read; none may disappear.
LEGACY_KEYS = {
    "recommended_day", "recommended_time", "timezone", "confidence", "basis", "today_recommendation", "today_time",
    "today_timezone", "explanation", "sample_size", "personalized", "timezone_source", "calculated_for_date",
    "recommended_time_utc", "recommended_time_ist", "target_region", "reasoning", "public_publication_observation",
}
NEW_KEYS = {
    "pattern_status", "timing_test", "owned_history_applicable", "audience_activity_hint", "audience_activity_window",
    "youtube_statement", "youtube_statement_source",
}
# Words that would turn an observation into a promise.
PROMISES = ("best time", "best upload", "best window", "best day", "best slot", "optimal", "strongest", "stronger",
            "guarantee", "boost", "maximi", "will get", "will perform better", "more reach")
AUDIENCE = {
    "timezone": "Asia/Kolkata",
    "audience_activity": {
        "reliable": True, "sample_size": 30,
        "windows": [{"day": "Friday", "start_hour": 19, "end_hour": 21, "activity": 92}],
    },
}


def video(index: int, hour: int, views: float | None, *, video_format: str | None = "youtube_shorts",
          covered: float | None = 30.0, lifetime: int = 5) -> dict:
    """One upload as owned_performance_summary lists it, published at ``hour`` local time on day ``index``.

    Its 7-day window holds the same views as its first window (round 2: upload timing compares the 7-day
    window, and reads first-window totals of Shorts only once 7-day totals show the views arrive that early).
    """
    local = datetime(2026, 9, 1, hour, 30, tzinfo=IST) + timedelta(days=index)
    known = views is not None and covered is not None and covered >= 24
    return {
        "week_window": "7d" if known else None,
        "week_window_views": views if known else None,
        "week_window_covered_hours": 180.0 if known else None,
        "week_window_outcome": float(views) if known else None,
        "video_id": f"v{index}-{hour}",
        "published_at": local.astimezone(timezone.utc).isoformat(),
        # The lifetime count: never comparable between uploads of different ages.
        "views": lifetime,
        "format": video_format,
        "first_window": "24h",
        "first_window_views": views,
        "first_window_covered_hours": covered,
        "first_window_outcome": float(views) if known else None,
        "first_window_measure": "window_total_views",
    }


def evening_wins() -> list[dict]:
    """Twelve evening Shorts far ahead of fourteen morning ones."""
    evening = [video(index, 19, 2000 + 100 * index) for index in range(12)]
    morning = [video(index, 9, 900 + 15 * index) for index in range(14)]
    return evening + morning


def interleaved() -> list[dict]:
    """Two slots whose views alternate: nothing separates them."""
    evening = [video(index, 19, 1000 + 100 * index) for index in range(12)]
    morning = [video(index, 9, 1050 + 100 * index) for index in range(12)]
    return evening + morning


def timing(history: list[dict] | None = None, **kwargs) -> dict:
    kwargs.setdefault("video_format", "youtube_shorts")
    kwargs.setdefault("timezone_name", "Asia/Kolkata")
    kwargs.setdefault("now", NOW)
    return build_upload_timing([], historical_videos=history or [], **kwargs)


def texts(result: dict) -> str:
    window = result.get("audience_activity_window") or {}
    return " ".join(str(value) for value in (
        result["explanation"], result["reasoning"], result["today_recommendation"], result["recommended_day"],
        result["recommended_time"], result["youtube_statement"], result.get("audience_activity_hint") or "",
        window.get("note", ""), window.get("label", ""),
    )).casefold()


class RankSumTests(unittest.TestCase):
    def test_complete_separation_matches_the_exact_value(self):
        # U = 0 for 8 against 8. z is the normal score, -(32 - 0.5) / sqrt(8 * 8 * 17 / 12) = -3.308. The p-value
        # is exact at this size (round 2): 2 of the 12,870 ways to deal 16 values into two eights are this far
        # apart. The normal approximation gave 0.00094.
        p_value, z_score = rank_sum_test([float(n) for n in range(1, 9)], [float(n) for n in range(9, 17)])
        self.assertAlmostEqual(z_score, -3.308, places=3)
        self.assertAlmostEqual(p_value, 2 / 12870, places=12)
        higher = rank_sum_test([float(n) for n in range(9, 17)], [float(n) for n in range(1, 9)])
        self.assertAlmostEqual(higher[1], 3.308, places=3)
        self.assertAlmostEqual(higher[0], p_value, places=12)

    def test_nothing_to_separate_is_a_p_value_of_one(self):
        self.assertEqual(rank_sum_test([], [1.0, 2.0]), (1.0, 0.0))
        self.assertEqual(rank_sum_test([5.0] * 8, [5.0] * 8), (1.0, 0.0))
        p_value, z_score = rank_sum_test([1.0, 4.0, 5.0, 8.0], [2.0, 3.0, 6.0, 7.0])
        self.assertEqual((p_value, z_score), (1.0, 0.0))

    def test_one_viral_video_does_not_carry_a_slot(self):
        # Ranks, not means: a single huge video among ordinary ones separates nothing.
        slot = [1000.0, 1010.0, 1020.0, 1030.0, 1040.0, 1050.0, 1060.0, 5_000_000.0]
        rest = [1005.0, 1015.0, 1025.0, 1035.0, 1045.0, 1055.0, 1065.0, 1075.0]
        self.assertGreater(rank_sum_test(slot, rest)[0], 0.5)

    def test_ties_share_their_rank(self):
        with_ties = rank_sum_test([3.0, 3.0, 3.0, 9.0], [3.0, 3.0, 1.0, 1.0])
        self.assertTrue(0 < with_ties[0] <= 1 and with_ties[1] > 0)


class TrulyBetterSlotTests(unittest.TestCase):
    def test_a_slot_that_is_really_better_is_recommended(self):
        result = timing(evening_wins())
        self.assertEqual(result["basis"], "historical_channel_data")
        self.assertTrue(result["personalized"])
        self.assertEqual(result["pattern_status"], "passed")
        self.assertEqual(result["recommended_time"], "6:00 PM - 9:00 PM")
        self.assertEqual(result["recommended_day"], "Any day")
        self.assertEqual(result["sample_size"], 26)
        self.assertIn(result["confidence"], {"LOW", "MEDIUM"})
        winner = result["timing_test"]["winner_hours"]
        self.assertEqual((winner["videos"], winner["other_videos"]), (12, 14))
        self.assertLess(winner["adjusted_p_value"], 0.05)
        self.assertGreater(winner["median"], winner["other_median"])
        # It names the numbers, the test and its limits.
        self.assertIn("12 Shorts published in the 6:00 PM - 9:00 PM slot", result["explanation"])
        self.assertNotIn("0.0%", result["explanation"])
        self.assertIn("rank-sum test", result["explanation"])
        self.assertIn("not a forecast", result["explanation"])
        self.assertIn("does not show that the posting time caused", result["explanation"])
        self.assertIn(YOUTUBE_PUBLISH_TIME_SOURCE, result["explanation"])

    def test_the_worse_slot_is_never_the_one_recommended(self):
        result = timing(evening_wins())
        morning = next(item for item in result["timing_test"]["candidates"] if item.get("start_hour") == 9)
        # The morning block separates too, downwards: it must not pass.
        self.assertLess(morning["adjusted_p_value"], 0.05)
        self.assertLess(morning["z_score"], 0)
        self.assertFalse(morning["passes"])

    def test_today_text_follows_the_clock(self):
        before = timing(evening_wins(), now=datetime(2026, 12, 24, 6, tzinfo=timezone.utc))
        self.assertIn("6:00 PM - 9:00 PM Asia/Kolkata today", before["today_recommendation"])
        self.assertEqual(before["recommended_time_utc"], "12:30 - 15:30 UTC")
        after = timing(evening_wins(), now=datetime(2026, 12, 24, 16, tzinfo=timezone.utc))  # 21:30 in India
        self.assertIn("has passed", after["today_recommendation"])
        self.assertIn("tomorrow", after["today_recommendation"])

    def test_a_weekday_that_is_really_better_is_named(self):
        # Thirteen Fridays ahead of twenty-six other days, every upload at the same hour. (Ten weeks were
        # enough before round 2; the slot must now also have passed ten uploads earlier.)
        history = []
        for week in range(13):
            for offset in range(3):
                index = week * 7 + offset * 2 + 3  # 1 Sep 2026 is a Tuesday; +3 is Friday
                history.append(video(index, 12, (3000 if offset == 0 else 1000) + index))
        result = timing(history)
        self.assertEqual(result["pattern_status"], "passed")
        self.assertEqual(result["recommended_day"], "Friday")
        self.assertEqual(result["recommended_time"], "Any time")
        self.assertIn("on Fridays", result["explanation"])
        self.assertIn("Friday", result["today_recommendation"])

    def test_the_same_history_always_gives_the_same_answer(self):
        self.assertEqual(timing(evening_wins()), timing(evening_wins()))


class NoReliablePatternTests(unittest.TestCase):
    def assert_no_pattern(self, result: dict, status: str) -> None:
        self.assertEqual(result["basis"], "no_reliable_pattern")
        self.assertFalse(result["personalized"])
        self.assertEqual(result["confidence"], "NONE")
        self.assertEqual(result["pattern_status"], status)
        self.assertIn(YOUTUBE_PUBLISH_TIME_SOURCE, result["explanation"])
        self.assertIn("not known to affect", result["explanation"])
        self.assertIn("No posting time is recommended", result["explanation"])

    def test_a_noisy_history_gives_no_window(self):
        result = timing(interleaved())
        self.assert_no_pattern(result, "no_slot_separates")
        self.assertEqual((result["recommended_day"], result["recommended_time"]), ("Any day", "Any time"))
        self.assertIn("does not separate posting times", result["explanation"])
        self.assertEqual(result["sample_size"], 24)
        self.assertEqual(result["timing_test"]["slots_tested"], 2)
        # Nothing is said about today when no time is recommended; the explanation says it once.
        self.assertEqual(result["today_recommendation"], "")
        self.assertIn("No posting time is recommended", result["explanation"])

    def test_the_installed_channels_shape_recommends_nothing(self):
        # The owner's data on 24 Dec 2026: 27 late-evening Shorts (median 1,071) and 19 earlier ones (1,182),
        # a gap within noise. The tool recommended the late slot for 26 runs; it holds 7 of the 8 weakest videos.
        # The two slots share the same weeks and neither leads day after day. (The round-1 fixture gave both
        # slots the same offset on every day, so the earlier slot was ahead on each single day: a real, if
        # tiny, pattern that the like-with-like test of round 2 rightly found.)
        late = [video(index, 22, 1071 + 40 * ((index * 7) % 27 - 13)) for index in range(27)]
        late[1]["first_window_outcome"] = late[1]["first_window_views"] = 121.0
        earlier = [video(round(index * 27 / 19), 16, 1182 + 45 * ((index * 5) % 19 - 9)) for index in range(19)]
        result = timing(late + earlier)
        self.assert_no_pattern(result, "no_slot_separates")
        self.assertEqual((result["recommended_day"], result["recommended_time"]), ("Any day", "Any time"))
        late_slot = next(item for item in result["timing_test"]["candidates"] if item.get("start_hour") == 21)
        self.assertEqual((late_slot["videos"], late_slot["other_videos"]), (27, 19))
        self.assertFalse(late_slot["passes"])
        self.assertLess(late_slot["median"], late_slot["other_median"])

    def test_a_gap_that_only_passes_before_allowing_for_the_slots_tested_is_not_a_pattern(self):
        # Four slots of ten Shorts whose views wander by a fixed pattern. One slot is 300 views ahead: under
        # the bar on its own, over it once the slots looked at are allowed for. (Round 2: the bar at 40 uploads
        # is 1%, and the round-1 fixture, where the slot led on every single day, is a real pattern to a test
        # that compares uploads of the same stretch.)
        history = []
        for index in range(10):
            for slot, hour in enumerate((7, 10, 13, 19)):
                wander = 25 * (((index * 4 + slot) * 17) % 40 - 20)
                history.append(video(index, hour, 1500 + wander + (300 if hour == 19 else 0)))
        result = timing(history)
        bar = result["timing_test"]["alpha"]
        self.assertEqual(bar, 0.01)
        evening = next(item for item in result["timing_test"]["candidates"] if item.get("start_hour") == 18)
        self.assertLess(evening["p_value"], bar)
        self.assertGreaterEqual(evening["adjusted_p_value"], bar)
        self.assertGreater(evening["z_score"], 0)
        # The four hour blocks, and the weekdays that hold eight Shorts too.
        self.assertGreaterEqual(result["timing_test"]["slots_tested"], 4)
        self.assert_no_pattern(result, "no_slot_separates")

    def test_a_slot_needs_eight_videos_on_each_side(self):
        # Seven evening Shorts far ahead of thirty morning ones: too few to test.
        history = [video(index, 19, 9000 + index) for index in range(TIMING_MIN_SLOT_VIDEOS - 1)]
        history += [video(index, 9, 1000 + index) for index in range(30)]
        result = timing(history)
        self.assert_no_pattern(result, "not_enough_history")
        self.assertEqual(result["timing_test"]["slots_tested"], 0)
        self.assertIn("at least 8", result["explanation"])
        # With an eighth evening video the same gap is tested and is over the bar at this look. Round 2: that
        # is not yet a pass, because the slot could not be tested ten uploads earlier.
        tested = timing(history + [video(40, 19, 9100)])
        evening = next(item for item in tested["timing_test"]["candidates"] if item.get("start_hour") == 18)
        self.assertTrue(evening["passes_this_look"])
        self.assertFalse(evening["passed_earlier_look"])
        self.assert_no_pattern(tested, "not_yet_confirmed")
        self.assertEqual((tested["recommended_day"], tested["recommended_time"]), ("Any day", "Any time"))

    def test_no_history_gives_no_window_and_no_folklore_default(self):
        result = timing([])
        self.assert_no_pattern(result, "no_history")
        self.assertEqual(result["sample_size"], 0)
        # The fixed "Shorts: Thursday 6-8 PM" window had no source.
        self.assertNotEqual(result["recommended_day"], "Thursday")
        self.assertNotIn("6:00 PM", result["recommended_time"])
        for long_form_strategy in ("browse", "search", "balanced"):
            general = timing([], video_format="tutorial", strategy=long_form_strategy)
            self.assertEqual((general["recommended_day"], general["recommended_time"]), ("Any day", "Any time"))

    def test_lifetime_views_are_never_compared(self):
        # The old rule weighted uploads by lifetime views; uploads of different ages are not comparable.
        history = [
            {"published_at": row["published_at"], "views": 10_000_000 if index < 12 else 10,
             "average_view_percentage": 90}
            for index, row in enumerate(evening_wins())
        ]
        result = timing(history)
        self.assert_no_pattern(result, "no_history")
        self.assertEqual(result["timing_test"]["measured_videos"], 0)


class UnreadableHistoryTests(unittest.TestCase):
    def test_garbage_rows_are_skipped_not_fatal(self):
        junk = [
            None, "a string", 7, {}, {"published_at": "not a date", "first_window_views": 10, "format": "youtube_shorts"},
            {"published_at": "2026-09-01T10:00:00Z", "first_window_views": "many", "first_window_outcome": "lots",
             "format": "youtube_shorts"},
            {"published_at": "2026-09-01T10:00:00Z", "first_window_views": 10, "first_window_outcome": float("nan"),
             "format": "youtube_shorts"},
            {"published_at": "2026-09-01T10:00:00Z", "first_window_views": 10, "first_window_outcome": True,
             "format": ["youtube_shorts"]},
            {"published_at": "2026-09-01T10:00:00Z", "first_window_views": 10, "first_window_outcome": float("inf"),
             "format": "youtube_shorts"},
        ]
        result = timing(junk + interleaved())
        self.assertEqual(result["basis"], "no_reliable_pattern")
        self.assertEqual(result["sample_size"], 24)
        # Read as measured but not comparable, never as a number.
        self.assertEqual(result["timing_test"]["not_compared_videos"], 3)
        still_found = timing(junk + evening_wins())
        self.assertEqual(still_found["pattern_status"], "passed")


class WindowCoverageTests(unittest.TestCase):
    def test_unknown_coverage_for_most_rows_is_said_and_nothing_is_ranked(self):
        history = evening_wins()
        for row in history[:20]:
            row["first_window_covered_hours"] = None
            row["first_window_outcome"] = None
        result = timing(history)
        self.assertEqual(result["basis"], "no_reliable_pattern")
        self.assertEqual(result["pattern_status"], "coverage_unknown")
        self.assertEqual(result["sample_size"], 0)
        self.assertEqual(result["timing_test"]["candidates"], [])
        self.assertIn("for 20 of this channel's 26 measured Shorts", result["explanation"])
        self.assertIn("unknown or under 24", result["explanation"])

    def test_a_few_unknown_rows_are_left_out_and_counted(self):
        history = evening_wins() + [video(50 + index, 19, 10, covered=None) for index in range(3)]
        result = timing(history)
        self.assertEqual(result["pattern_status"], "passed")
        self.assertEqual(result["timing_test"]["not_compared_videos"], 3)
        self.assertEqual(result["sample_size"], 26)

    def test_a_window_under_24_hours_is_not_compared(self):
        short = video(1, 19, 99999, covered=20.0)
        self.assertIsNone(short["first_window_outcome"])
        test = slot_separation_test(interleaved() + [short], IST, short_form=True)
        self.assertEqual((test["compared_videos"], test["not_compared_videos"]), (24, 1))


class FormatAndChannelScopeTests(unittest.TestCase):
    def test_a_short_is_compared_only_with_shorts(self):
        # Long videos with huge views in the evening must not make an evening pattern for a Short.
        long_videos = [video(60 + index, 19, 500_000 + index, video_format="tutorial") for index in range(12)]
        unknown = [video(80 + index, 19, 500_000 + index, video_format=None) for index in range(12)]
        result = timing(interleaved() + long_videos + unknown)
        self.assertEqual(result["basis"], "no_reliable_pattern")
        self.assertEqual(result["sample_size"], 24)
        self.assertEqual(result["timing_test"]["other_format_videos"], 24)
        # And the reverse: for a long video only the long videos are read.
        long_result = timing(interleaved() + long_videos, video_format="tutorial", short_form=False)
        self.assertEqual(long_result["timing_test"]["measured_videos"], 12)
        self.assertEqual(long_result["pattern_status"], "not_enough_history")
        self.assertIn("long-form videos", long_result["explanation"])

    def test_another_channels_video_uses_no_owned_history_and_no_audience_activity(self):
        owned = timing(evening_wins(), channel_analytics=AUDIENCE)
        self.assertEqual(owned["basis"], "historical_channel_data")
        self.assertIsNotNone(owned["audience_activity_hint"])

        other = timing(evening_wins(), channel_analytics={**AUDIENCE, "timezone": "America/New_York"},
                       owned_history_applicable=False)
        self.assertEqual(other["basis"], "no_reliable_pattern")
        self.assertEqual(other["pattern_status"], "history_not_applicable")
        self.assertFalse(other["personalized"])
        self.assertFalse(other["owned_history_applicable"])
        self.assertIsNone(other["audience_activity_hint"])
        self.assertIsNone(other["audience_activity_window"])
        self.assertEqual((other["recommended_day"], other["recommended_time"]), ("Any day", "Any time"))
        self.assertEqual(other["sample_size"], 0)
        self.assertEqual(other["timing_test"]["measured_videos"], 0)
        # Not the connected channel's timezone either: the application's.
        self.assertEqual((other["timezone"], other["timezone_source"]), ("Asia/Kolkata", "application_setting"))
        self.assertIn("other than the connected one", other["explanation"])
        self.assertNotIn("Friday", texts(other))

    def test_the_default_keeps_using_owned_history(self):
        self.assertTrue(timing(evening_wins())["owned_history_applicable"])
        self.assertEqual(timing(evening_wins())["basis"], "historical_channel_data")


class AudienceHintTests(unittest.TestCase):
    def test_audience_activity_is_a_hint_about_viewers_not_a_personal_window(self):
        result = timing(interleaved(), channel_analytics=AUDIENCE)
        self.assertEqual(result["basis"], "no_reliable_pattern")
        self.assertFalse(result["personalized"])
        self.assertEqual(result["confidence"], "NONE")
        # The sentence the interface shows, and the same facts as fields.
        self.assertTrue(result["audience_activity_hint"].startswith("When your viewers are online"))
        self.assertIn("early views only", result["audience_activity_hint"])
        hint = result["audience_activity_window"]
        self.assertEqual(hint["label"], "When your viewers are online")
        self.assertEqual((hint["day"], hint["time"], hint["timezone"]), ("Friday", "7:00 PM - 9:00 PM", "Asia/Kolkata"))
        self.assertFalse(hint["performance_evidence"])
        self.assertEqual(hint["note"], result["audience_activity_hint"])
        self.assertIn("When your viewers are online", result["explanation"])
        # The viewers' hours are never put in the recommended fields: no slot is recommended.
        self.assertEqual((result["recommended_day"], result["recommended_time"]), ("Any day", "Any time"))
        self.assertEqual((result["today_time"], result["recommended_time_utc"]), ("Any time", "Any time"))
        # The audience window is stated once, in the explanation and its own fields, not a third time here.
        self.assertEqual(result["today_recommendation"], "")
        self.assertEqual(result["explanation"].count("7:00 PM - 9:00 PM"), 1)

    def test_unreliable_audience_activity_gives_no_hint(self):
        weak = {"audience_activity": {"reliable": False, "sample_size": 30,
                                      "windows": [{"day": "Friday", "start_hour": 19, "end_hour": 21, "activity": 92}]}}
        result = timing([], channel_analytics=weak)
        self.assertIsNone(result["audience_activity_hint"])
        self.assertIsNone(result["audience_activity_window"])
        self.assertEqual(result["recommended_time"], "Any time")

    def test_a_history_backed_window_wins_over_the_hint_and_still_mentions_it(self):
        result = timing(evening_wins(), channel_analytics=AUDIENCE)
        self.assertEqual(result["recommended_time"], "6:00 PM - 9:00 PM")
        self.assertIn("When your viewers are online", result["explanation"])


class ContractTests(unittest.TestCase):
    def modes(self) -> dict[str, dict]:
        return {
            "passed": timing(evening_wins()),
            "passed_with_hint": timing(evening_wins(), channel_analytics=AUDIENCE),
            "noisy": timing(interleaved()),
            "hint_only": timing([], channel_analytics=AUDIENCE),
            "empty": timing([]),
            "other_channel": timing(evening_wins(), owned_history_applicable=False),
            "utc_fallback": build_upload_timing([], now=NOW),
            "long_form": timing([], video_format="tutorial", strategy="search"),
        }

    def test_every_key_the_interface_reads_is_always_present(self):
        for name, result in self.modes().items():
            with self.subTest(mode=name):
                self.assertTrue(LEGACY_KEYS <= set(result), LEGACY_KEYS - set(result))
                self.assertTrue(NEW_KEYS <= set(result), NEW_KEYS - set(result))
                for key in ("recommended_day", "recommended_time", "timezone", "today_time", "today_timezone",
                            "basis", "explanation", "confidence"):
                    self.assertIsInstance(result[key], str)
                    self.assertTrue(result[key].strip(), key)
                # Always a string; empty exactly when no posting time is recommended.
                self.assertIsInstance(result["today_recommendation"], str)
                self.assertEqual(bool(result["today_recommendation"].strip()), result["personalized"])
                self.assertEqual(result["reasoning"], result["explanation"])
                self.assertIn(result["basis"], {"historical_channel_data", "no_reliable_pattern"})
                self.assertEqual(result["personalized"], result["basis"] == "historical_channel_data")

    def test_no_text_promises_a_best_time(self):
        for name, result in self.modes().items():
            with self.subTest(mode=name):
                said = texts(result)
                for promise in PROMISES:
                    self.assertNotIn(promise, said)
                # YouTube's own statement and its source travel with every answer.
                self.assertIn("not known to affect a video's long-term performance", said)
                self.assertEqual(result["youtube_statement_source"], "https://support.google.com/youtube/answer/141805")
                self.assertIn(result["youtube_statement_source"], result["explanation"])

    def test_timezones_are_still_explicit(self):
        analytics = timing([], channel_analytics={"timezone": "Europe/Berlin"}, timezone_name="Asia/Kolkata")
        self.assertEqual((analytics["timezone"], analytics["timezone_source"]), ("Europe/Berlin", "connected_channel"))
        fallback = build_upload_timing([], now=NOW)
        self.assertEqual((fallback["timezone"], fallback["timezone_source"]), ("UTC", "fallback_utc"))
        self.assertIn("explicit UTC fallback", fallback["explanation"])

    def test_competitor_publication_times_never_drive_the_answer(self):
        results = [{"published_at": f"2026-08-{day:02d}T23:30:00Z"} for day in (5, 12, 19, 26)] + [
            {"published_at": "2026-09-02T23:30:00Z"}]
        result = build_upload_timing(results, timezone_name="Asia/Kolkata", now=NOW)
        self.assertEqual(result["basis"], "no_reliable_pattern")
        self.assertEqual(result["recommended_day"], "Any day")
        self.assertEqual(result["public_publication_observation"]["day"], "Thursday")
        self.assertFalse(result["public_publication_observation"]["recommendation_evidence"])


class OwnedHistoryRowsTests(unittest.TestCase):
    """history_store.owned_performance_summary hands upload timing each upload's first window."""

    def setUp(self) -> None:
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = str(Path(folder.name) / "timing.db")
        self.store = HistoryStore(self.path)
        with self.store._connect() as connection:
            connection.execute(
                "INSERT INTO youtube_channel_connection (id, encrypted_refresh_token, channel_id, channel_title, "
                "connected_at, updated_at) VALUES (1, 'token', 'owner', 'Owner', '2026-08-01T00:00:00Z', "
                "'2026-08-01T00:00:00Z')"
            )

    def upload(self, video_id: str, published: datetime, *, views: int | None = 1000, lifetime: int = 7777,
               video_format: str = "youtube_shorts", covered: float | None = 30.0, channel: str = "owner",
               linked: bool = True, source_end_date: str | None = "auto", week: bool = False) -> None:
        with self.store._connect() as connection:
            connection.execute(
                "INSERT INTO owned_video_snapshots (video_id, channel_id, captured_at, published_at, title, views) "
                "VALUES (?, 'owner', '2026-12-01T00:00:00+00:00', ?, ?, ?)",
                (video_id, published.isoformat(), video_id, lifetime),
            )
        if not linked:
            return
        run_id = self.store.record_analysis_run(video_id, "SEARCH", "story", video_id, 7, "LOW", "WORKABLE", 50,
                                                payload={"title": video_id})
        self.store.link_published_video(
            run_id, video_id, published.isoformat(), selected_title=video_id, format_val=video_format,
            language="english", ownership_state="verified", ownership_verified=True, verified_channel_id=channel,
            ownership_verified_at="2026-12-01T00:00:00+00:00",
        )
        if views is None:
            return
        end = (published + timedelta(hours=24)).astimezone(ANALYTICS_ZONE).date().isoformat()
        self.store.record_performance_snapshot(
            video_id, 24, views=views, likes=1, comments=1, avg_view_percentage=60.0, snapshot_window="24h",
            source_end_date=end if source_end_date == "auto" else source_end_date,
        )
        with self.store._connect() as connection:
            connection.execute(
                "UPDATE video_performance_snapshots SET covered_hours = ?, source_end_date = ? WHERE youtube_video_id = ?",
                (covered, end if source_end_date == "auto" else source_end_date, video_id),
            )
        if week:
            # The same views a week on: a Short whose views arrived within its first window (round 2).
            week_end = (published + timedelta(hours=168)).astimezone(ANALYTICS_ZONE).date().isoformat()
            self.store.record_performance_snapshot(
                video_id, 168, views=views, likes=1, comments=1, avg_view_percentage=60.0, snapshot_window="7d",
                source_end_date=week_end,
            )
            with self.store._connect() as connection:
                connection.execute(
                    "UPDATE video_performance_snapshots SET covered_hours = 180.0, source_end_date = ? "
                    "WHERE youtube_video_id = ? AND snapshot_window = '7d'", (week_end, video_id),
                )

    def rows(self) -> dict[str, dict]:
        return {row["video_id"]: row for row in self.store.owned_performance_summary()["videos"]}

    def test_each_upload_carries_its_first_window_or_none(self):
        published = datetime(2026, 9, 1, 13, 30, tzinfo=timezone.utc)
        self.upload("short-long-window", published, views=1182, covered=47.3)
        self.upload("short-short-window", published, views=1182, covered=25.5)
        self.upload("short-under-a-day", published, views=900, covered=20.0)
        self.upload("short-unknown-coverage", published, views=900, covered=None, source_end_date=None)
        self.upload("tutorial", published, views=480, covered=48.0, video_format="tutorial")
        self.upload("not-linked", published, linked=False)
        self.upload("no-window-yet", published, views=None)
        self.upload("other-channel", published, channel="someone-else")
        rows = self.rows()

        # Two Shorts with the same views are equal, whatever hours their windows covered.
        for name in ("short-long-window", "short-short-window"):
            self.assertEqual(rows[name]["first_window_views"], 1182)
            self.assertEqual(rows[name]["first_window_outcome"], 1182.0)
            self.assertEqual(rows[name]["first_window_measure"], "window_total_views")
            self.assertEqual(rows[name]["format"], "youtube_shorts")
            # The lifetime count stays beside it, untouched.
            self.assertEqual(rows[name]["views"], 7777)
        self.assertEqual(rows["short-short-window"]["first_window_covered_hours"], 25.5)
        # Measured, but not comparable.
        for name in ("short-under-a-day", "short-unknown-coverage"):
            self.assertEqual(rows[name]["first_window_views"], 900)
            self.assertIsNone(rows[name]["first_window_outcome"])
        # A long video keeps gaining views, so its window is scaled to a covered day.
        self.assertEqual((rows["tutorial"]["first_window_outcome"], rows["tutorial"]["first_window_measure"]),
                         (240.0, "views_per_covered_day"))
        for name in ("not-linked", "no-window-yet", "other-channel"):
            self.assertIsNone(rows[name]["first_window_views"])
            self.assertIsNone(rows[name]["first_window_outcome"])
            self.assertIsNone(rows[name]["format"])

    def test_a_late_upload_with_a_short_window_no_longer_makes_its_slot_look_better(self):
        # Every Short got about the same views. The late-evening ones have 25.5-hour
        # windows, the afternoon ones 47-hour windows: per covered day the late
        # slot looked 85% better, and the tool recommended it.
        for index in range(10):
            day = datetime(2026, 9, 1, tzinfo=IST) + timedelta(days=index)
            self.upload(f"late-{index}", day.replace(hour=22, minute=30), views=1100 + 7 * index, covered=25.5,
                        week=True)
            self.upload(f"afternoon-{index}", day.replace(hour=13), views=1103 + 7 * index, covered=47.0, week=True)
        summary = self.store.owned_performance_summary()
        result = build_upload_timing([], historical_videos=summary["videos"], video_format="youtube_shorts",
                                     timezone_name="Asia/Kolkata", now=NOW)
        self.assertEqual(result["basis"], "no_reliable_pattern")
        self.assertEqual(result["pattern_status"], "no_slot_separates")
        self.assertEqual(result["timing_test"]["outcome_window"], "7d")
        self.assertEqual(result["sample_size"], 20)
        self.assertEqual(result["timing_test"]["measure"], "window_total_views")
        self.assertEqual(result["recommended_time"], "Any time")

    def test_a_real_difference_in_stored_windows_is_found(self):
        # Thirteen days, so that the slot also passed ten uploads earlier (round 2).
        for index in range(13):
            day = datetime(2026, 9, 1, tzinfo=IST) + timedelta(days=index)
            self.upload(f"late-{index}", day.replace(hour=22, minute=30), views=900 + 7 * index, covered=25.5,
                        week=True)
            self.upload(f"afternoon-{index}", day.replace(hour=13), views=2000 + 7 * index, covered=47.0, week=True)
        result = build_upload_timing([], historical_videos=self.store.owned_performance_summary()["videos"],
                                     video_format="youtube_shorts", timezone_name="Asia/Kolkata", now=NOW)
        self.assertEqual(result["basis"], "historical_channel_data")
        self.assertEqual(result["recommended_time"], "12:00 PM - 3:00 PM")

    def test_first_windows_alone_are_not_compared_for_shorts(self):
        # The same real difference with no 7-day window stored: a first window is 25.5 hours for the late
        # uploads and 47 for the afternoon ones, and nothing shows the views had all arrived by then.
        for index in range(13):
            day = datetime(2026, 9, 1, tzinfo=IST) + timedelta(days=index)
            self.upload(f"late-{index}", day.replace(hour=22, minute=30), views=900 + 7 * index, covered=25.5)
            self.upload(f"afternoon-{index}", day.replace(hour=13), views=2000 + 7 * index, covered=47.0)
        result = build_upload_timing([], historical_videos=self.store.owned_performance_summary()["videos"],
                                     video_format="youtube_shorts", timezone_name="Asia/Kolkata", now=NOW)
        self.assertEqual(result["basis"], "no_reliable_pattern")
        self.assertEqual(result["pattern_status"], "first_window_depends_on_upload_hour")
        self.assertEqual((result["recommended_day"], result["recommended_time"]), ("Any day", "Any time"))
        self.assertIn("only 0 of this channel's Shorts have a completed 7-day window", result["explanation"])
