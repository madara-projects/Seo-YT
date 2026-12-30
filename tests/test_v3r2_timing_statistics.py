"""Round 2 (REVIEW2 M2, M3, M4 and the timing minors): the chance test behind a posting slot.

A slot is named only when its uploads rank higher than the others of their own
stretch of the history, after allowing for the slots looked at, at two looks
ten uploads apart, at a bar that tightens as the history grows. Nothing else
is ever put in the recommended fields. The rates these rules give on channels
with no slot effect are bounded in test_v3r2_timing_simulations.py.
"""

from __future__ import annotations

import itertools
import math
import random
import unittest
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from win_engine.analysis import strategy_layer
from win_engine.analysis.strategy_layer import (
    RANK_SUM_EXACT_MAX_TOTAL, TIMING_ALPHA, TIMING_CONFIRM_LAG, TIMING_MIN_SLOT_VIDEOS, TIMING_RULES_VERSION,
    YOUTUBE_PUBLISH_TIME_SOURCE, build_upload_timing, group_separation_test, rank_sum_test, slot_separation_test,
    stale_timing_view, timing_alpha, timing_is_current, upload_stretches,
)

IST = ZoneInfo("Asia/Kolkata")
NOW = datetime(2026, 12, 23, 10, tzinfo=IST)  # a Wednesday morning in India
START = datetime(2026, 6, 3, tzinfo=IST)  # a Wednesday
PROMISES = ("best time", "best upload", "best window", "best day", "best slot", "optimal", "strongest", "stronger",
            "guarantee", "boost", "maximi", "will get", "will perform better", "more reach")


def upload(day: int, hour: int, views: float, *, week_views: float | None | str = "same", minute: int = 10) -> dict:
    """One Short as owned_performance_summary lists it, published ``day`` days after 3 Jun 2026 at ``hour`` IST.

    Its 7-day window holds the same views as its first one unless ``week_views`` says otherwise (None: no
    7-day window yet).
    """
    if week_views == "same":
        week_views = views
    local = START + timedelta(days=day, hours=hour, minutes=minute)
    return {
        "video_id": f"v{day}-{hour}-{minute}",
        "published_at": local.astimezone(timezone.utc).isoformat(),
        "views": 5,
        "format": "youtube_shorts",
        "first_window": "24h",
        "first_window_views": int(views),
        "first_window_covered_hours": 30.0,
        "first_window_outcome": float(views),
        "first_window_measure": "window_total_views",
        "week_window": "7d" if week_views is not None else None,
        "week_window_views": None if week_views is None else int(week_views),
        "week_window_covered_hours": 180.0 if week_views is not None else None,
        "week_window_outcome": None if week_views is None else float(week_views),
    }


def timing(history: list[dict], **kwargs) -> dict:
    kwargs.setdefault("timezone_name", "Asia/Kolkata")
    kwargs.setdefault("now", NOW)
    kwargs.setdefault("short_form", True)
    return build_upload_timing([], historical_videos=history, **kwargs)


def slot_fields(result: dict) -> tuple:
    return (result["recommended_day"], result["recommended_time"], result["confidence"], result["personalized"],
            result["today_recommendation"])


def texts(result: dict) -> str:
    return " ".join(str(result.get(key) or "") for key in (
        "explanation", "reasoning", "today_recommendation", "recommended_day", "recommended_time")).casefold()


def brute_force_p(group: list[float], rest: list[float]) -> float:
    """The exact two-sided permutation p by listing every way to deal the values (mid-ranks for ties)."""
    values = group + rest
    ordered = sorted(values)
    doubled = [ordered.index(value) + (len(values) - ordered[::-1].index(value)) + 1 for value in values]
    mean = len(group) * (len(values) + 1)
    observed = abs(sum(doubled[:len(group)]) - mean)
    as_far = total = 0
    for picked in itertools.combinations(range(len(values)), len(group)):
        total += 1
        as_far += abs(sum(doubled[index] for index in picked) - mean) >= observed
    return as_far / total


class ExactRankSumTests(unittest.TestCase):
    def test_small_samples_get_the_exact_p_value(self):
        # 8 against 8 with no overlap: 2 of C(16, 8) = 12,870 deals are this far apart.
        low, high = [float(n) for n in range(1, 9)], [float(n) for n in range(9, 17)]
        self.assertAlmostEqual(rank_sum_test(high, low)[0], 2 / 12870, places=14)
        # 3 against 3: the two extreme deals of C(6, 3) = 20.
        self.assertAlmostEqual(rank_sum_test([4.0, 5.0, 6.0], [1.0, 2.0, 3.0])[0], 2 / 20, places=14)
        # One step in from the extreme (U = 1): deals with U <= 1 or U >= 8 are 2 + 2 of 20.
        self.assertAlmostEqual(rank_sum_test([3.0, 5.0, 6.0], [1.0, 2.0, 4.0])[0], 4 / 20, places=14)
        # 2 against 4, the group on top: U = 8 of 8; only 1 of C(6, 2) = 15 deals each side.
        self.assertAlmostEqual(rank_sum_test([9.0, 8.0], [1.0, 2.0, 3.0, 4.0])[0], 2 / 15, places=14)

    def test_few_distinct_values_get_the_exact_permutation_p(self):
        # REVIEW2: seven 1s and a 0 against seven 0s and a 1. The normal approximation said 0.00445; the
        # true share of deals this lopsided is 2 * (C(8,7) * C(8,1) + 1) / C(16, 8) = 130 / 12,870 = 0.0101.
        p_value, z_score = rank_sum_test([1.0] * 7 + [0.0], [0.0] * 7 + [1.0])
        self.assertAlmostEqual(p_value, 130 / 12870, places=12)
        self.assertGreater(z_score, 0)
        # Views of 0 to 3: the same answer as listing every deal.
        generator = random.Random(11)
        for _ in range(40):
            group = [float(generator.randint(0, 3)) for _ in range(generator.randint(2, 6))]
            rest = [float(generator.randint(0, 3)) for _ in range(generator.randint(2, 7))]
            if len(set(group + rest)) == 1:
                self.assertEqual(rank_sum_test(group, rest), (1.0, 0.0))
                continue
            self.assertAlmostEqual(rank_sum_test(group, rest)[0], brute_force_p(group, rest), places=12)

    def test_untied_samples_match_every_deal_counted(self):
        generator = random.Random(5)
        for _ in range(40):
            group = [generator.random() for _ in range(generator.randint(2, 6))]
            rest = [generator.random() for _ in range(generator.randint(2, 7))]
            self.assertAlmostEqual(rank_sum_test(group, rest)[0], brute_force_p(group, rest), places=12)

    def test_the_exact_counts_are_the_number_of_deals(self):
        for smaller, larger in ((1, 1), (3, 5), (8, 8), (8, 32), (20, 20)):
            running, arrangements = strategy_layer._u_tail_counts(smaller, larger)
            self.assertEqual(arrangements, math.comb(smaller + larger, smaller))
            self.assertEqual(running[-1], arrangements)
            self.assertEqual(running[0], 1)
            # U is symmetric about its mean.
            counts = [running[0]] + [running[i] - running[i - 1] for i in range(1, len(running))]
            self.assertEqual(counts, counts[::-1])

    def test_above_the_exact_size_the_normal_approximation_is_never_below_the_exact_value(self):
        # Checked over the whole tail for sizes the tool meets (8 in a slot of 46 or 150, an even split).
        for size, other in ((8, 38), (8, 142), (23, 23), (15, 135)):
            running, arrangements = strategy_layer._u_tail_counts(min(size, other), max(size, other))
            variance = size * other * (size + other + 1) / 12
            for u_value in range(size * other // 2):
                exact = 2 * running[u_value] / arrangements
                if not 1e-7 < exact < 0.05:
                    continue
                z_score = (size * other / 2 - u_value - 0.5) / math.sqrt(variance)
                self.assertGreaterEqual(math.erfc(z_score / math.sqrt(2)), exact * 0.999, (size, other, u_value))
        self.assertGreater(8 + 38, RANK_SUM_EXACT_MAX_TOTAL)

    def test_heavy_ties_in_a_large_sample_are_counted_against_the_group(self):
        # Sixty videos with views of 0 or 1: the group has more 1s, but every tie is counted against it.
        group = [1.0] * 14 + [0.0] * 6
        rest = [1.0] * 14 + [0.0] * 26
        p_value, z_score = rank_sum_test(group, rest)
        self.assertGreater(z_score, 2.4)  # the usual tie-corrected score would call this 1 in 70
        self.assertEqual(p_value, 1.0)
        # With no ties the same split is found.
        clear = rank_sum_test([float(100 + n) for n in range(20)], [float(n) for n in range(40)])
        self.assertLess(clear[0], 1e-6)

    def test_degenerate_inputs_separate_nothing(self):
        self.assertEqual(rank_sum_test([], [1.0, 2.0]), (1.0, 0.0))
        self.assertEqual(rank_sum_test([1.0], []), (1.0, 0.0))
        self.assertEqual(rank_sum_test([7.0] * 30, [7.0] * 30), (1.0, 0.0))


class TighteningBarTests(unittest.TestCase):
    def test_the_bar_halves_each_time_the_history_doubles(self):
        self.assertEqual(TIMING_ALPHA, 0.02)
        expected = {16: 0.02, 31: 0.02, 32: 0.01, 46: 0.01, 63: 0.01, 64: 0.005, 127: 0.005, 128: 0.0025,
                    150: 0.0025, 255: 0.0025, 256: 0.00125, 511: 0.00125, 512: 0.000625, 1000: 0.000625}
        for videos, bar in expected.items():
            self.assertAlmostEqual(timing_alpha(videos), bar, places=12, msg=str(videos))
        self.assertEqual(timing_alpha(0), 0.02)
        bars = [timing_alpha(videos) for videos in range(0, 3000, 7)]
        self.assertEqual(bars, sorted(bars, reverse=True))
        # Every doubling spends half of what the one before it could, so a channel's whole life adds up to
        # less than twice the first bar however long it uploads.
        self.assertLess(sum(timing_alpha(16 * 2 ** doubling) for doubling in range(40)), 2 * TIMING_ALPHA)

    def test_uploads_are_cut_into_stretches_of_about_ten(self):
        self.assertEqual([len(cut) for cut in upload_stretches(16)], [16])
        self.assertEqual([len(cut) for cut in upload_stretches(19)], [19])
        self.assertEqual([len(cut) for cut in upload_stretches(20)], [10, 10])
        self.assertEqual([len(cut) for cut in upload_stretches(46)], [12, 12, 11, 11])
        self.assertEqual([len(cut) for cut in upload_stretches(150)], [10] * 15)
        self.assertEqual([len(cut) for cut in upload_stretches(3)], [3])
        for count in (1, 9, 10, 25, 99, 100, 101, 257):
            cuts = upload_stretches(count)
            self.assertEqual([index for cut in cuts for index in cut], list(range(count)))
            self.assertTrue(all(len(cut) >= min(count, 10) for cut in cuts))


def two_slot_labels(count: int) -> list[dict]:
    return [{"hours": 6 if index % 2 else 7} for index in range(count)]


class GroupSeparationTests(unittest.TestCase):
    def test_a_group_ahead_in_every_stretch_passes_at_both_looks(self):
        outcomes = [float(3000 + index if index % 2 == 0 else 1000 + index) for index in range(40)]
        found = group_separation_test(outcomes, two_slot_labels(40))
        self.assertEqual(found["status"], "passed")
        self.assertEqual(found["alpha"], 0.01)
        winner = next(item for item in found["candidates"] if item["passes"])
        self.assertEqual((winner["family"], winner["value"], winner["videos"], winner["other_videos"]),
                         ("hours", 7, 20, 20))
        self.assertTrue(winner["passes_this_look"] and winner["passed_earlier_look"])
        self.assertGreater(winner["relative_median"], winner["other_relative_median"])
        self.assertEqual(found["earlier_look"], {"confirm_lag_uploads": 10, "videos": 30, "groups_tested": 2})
        # The group that ranks lower never passes, however far apart the two are.
        loser = next(item for item in found["candidates"] if item["value"] == 6)
        self.assertLess(loser["adjusted_p_value"], 0.001)
        self.assertFalse(loser["separates"] or loser["passes"])

    def test_the_same_history_always_gives_the_same_answer(self):
        generator = random.Random(3)
        outcomes = [generator.lognormvariate(7, 1) for _ in range(60)]
        labels = [{"hours": generator.randrange(3), "day": index % 7} for index in range(60)]
        self.assertEqual(group_separation_test(outcomes, labels), group_separation_test(list(outcomes), list(labels)))

    def test_one_viral_video_does_not_carry_a_group(self):
        outcomes = [float(1000 + (index * 37) % 200) for index in range(40)]
        outcomes[7] = 50_000_000.0
        found = group_separation_test(outcomes, two_slot_labels(40))
        self.assertEqual(found["status"], "no_group_separates")

    def test_a_lead_seen_only_at_this_look_is_not_yet_confirmed(self):
        # The even uploads lead only from the eighteenth upload on: over the bar now, not ten uploads ago.
        outcomes = [float(1000 + (index * 37) % 200) for index in range(18)]
        outcomes += [float(9000 + index if index % 2 == 0 else 1000 + index) for index in range(18, 40)]
        found = group_separation_test(outcomes, two_slot_labels(40))
        ahead = next(item for item in found["candidates"] if item["value"] == 7)
        self.assertTrue(ahead["passes_this_look"])
        self.assertFalse(ahead["passed_earlier_look"])
        self.assertFalse(ahead["passes"])
        self.assertEqual(found["status"], "not_yet_confirmed")

    def test_a_history_too_short_for_the_earlier_look_cannot_pass(self):
        outcomes = [float(3000 + index if index % 2 == 0 else 1000 + index) for index in range(24)]
        found = group_separation_test(outcomes, two_slot_labels(24))
        self.assertEqual(found["status"], "not_yet_confirmed")
        self.assertEqual(found["earlier_look"]["groups_tested"], 0)
        # 26 uploads leave 16 at the earlier look, eight a side: the first size that can pass.
        longer = [float(3000 + index if index % 2 == 0 else 1000 + index) for index in range(26)]
        self.assertEqual(group_separation_test(longer, two_slot_labels(26))["status"], "passed")

    def test_fewer_than_eight_a_side_is_not_tested(self):
        labels = [{"hours": 7 if index < 7 else 6} for index in range(40)]
        found = group_separation_test([float(index) for index in range(40)], labels)
        self.assertEqual((found["status"], found["groups_tested"], found["candidates"]), ("not_enough_history", 0, []))
        self.assertEqual(TIMING_MIN_SLOT_VIDEOS, 8)

    def test_unknown_labels_are_left_out_of_that_family_only(self):
        outcomes = [float(3000 + index if index % 2 == 0 else 1000 + index) for index in range(60)]
        labels = [{"form": ("question" if index % 2 == 0 else "statement") if index % 3 else None, "all": "x"}
                  for index in range(60)]
        found = group_separation_test(outcomes, labels)
        question = next(item for item in found["candidates"] if item["value"] == "question")
        # Forty uploads have a known form; the twenty unknown ones are on neither side.
        self.assertEqual((question["videos"], question["other_videos"]), (20, 20))
        self.assertTrue(question["passes"])
        self.assertFalse(any(item["family"] == "all" for item in found["candidates"]))

    def test_a_fixed_bar_can_be_asked_for(self):
        generator = random.Random(8)
        outcomes = [generator.lognormvariate(7, 0.3) * (1.25 if index % 2 == 0 else 1.0) for index in range(60)]
        loose = group_separation_test(outcomes, two_slot_labels(60), alpha=0.5)
        strict = group_separation_test(outcomes, two_slot_labels(60), alpha=1e-9)
        self.assertEqual((loose["alpha"], strict["alpha"]), (0.5, 1e-9))
        self.assertEqual(strict["status"], "no_group_separates")
        self.assertEqual(loose["status"], "passed")


def growing_channel_with_a_schedule_change(count: int, growth: float, seed: int) -> list[dict]:
    """No slot effect: views grow over the history and the upload hour moved from 6 PM to 9 PM half-way."""
    generator = random.Random(seed)
    rows = []
    for day in range(count):
        hour = 18 if day < count / 2 else 21
        views = generator.lognormvariate(7.05, 0.08) * growth ** (day / (count - 1))
        rows.append(upload(day, hour + generator.randrange(3), views, minute=generator.randrange(60)))
    return rows


class ConfoundedScheduleTests(unittest.TestCase):
    """REVIEW2 M2: a channel that grew and changed its upload hour was told the newer hour is better."""

    def test_a_slot_used_only_in_the_newer_half_of_a_grown_channel_is_refused(self):
        for count in (46, 150):
            rows = growing_channel_with_a_schedule_change(count, 1.5, seed=count)
            result = timing(rows)
            self.assertFalse(result["personalized"], count)
            self.assertEqual(result["basis"], "no_reliable_pattern")
            test = result["timing_test"]
            late = next(item for item in test["candidates"] if item.get("start_hour") == 21)
            # On raw medians the newer slot is far ahead, and the plain rank-sum test of round 1 passed it.
            self.assertGreater(late["median"], late["other_median"] * 1.15)
            inside = [row["first_window_outcome"] for row in rows[count // 2:]]
            outside = [row["first_window_outcome"] for row in rows[:count // 2]]
            self.assertLess(rank_sum_test(inside, outside)[0] * test["slots_tested"], 0.05)
            # It is refused: its uploads and the others hardly ever share a stretch of the history.
            self.assertTrue(late["confounded_with_period"])
            self.assertLess(late["period_p_value"], 0.01)
            self.assertLess(late["videos_in_shared_stretches"], TIMING_MIN_SLOT_VIDEOS + 4)
            self.assertFalse(late["passes"] or late["passes_this_look"])
            self.assertEqual(slot_fields(result), ("Any day", "Any time", "NONE", False, ""))

    def test_the_status_says_the_slots_cannot_be_told_from_the_period(self):
        # Two slots only (no weekday has eight uploads), one per half.
        rows = [upload(day, 18 if day < 20 else 21, 1000 + 40 * day) for day in range(40)]
        result = timing(rows)
        self.assertEqual(result["pattern_status"], "slot_confounded_with_period")
        self.assertEqual(result["basis"], "no_reliable_pattern")
        self.assertIn("cannot be told apart from upload periods", result["explanation"])
        self.assertIn("No posting time is recommended", result["explanation"])
        self.assertIn(YOUTUBE_PUBLISH_TIME_SOURCE, result["explanation"])
        self.assertEqual(slot_fields(result), ("Any day", "Any time", "NONE", False, ""))
        for item in result["timing_test"]["candidates"]:
            self.assertTrue(item["confounded_with_period"])

    def test_growth_alone_does_not_hide_a_slot_that_leads_inside_every_stretch(self):
        # The channel triples; within any week the evening uploads are still well ahead of the morning ones.
        rows = []
        for day in range(60):
            level = 1000 * 3 ** (day / 59)
            rows.append(upload(day, 19 if day % 2 == 0 else 9, level * (1.6 if day % 2 == 0 else 1.0)))
        result = timing(rows)
        self.assertEqual(result["pattern_status"], "passed")
        self.assertEqual((result["recommended_day"], result["recommended_time"]), ("Any day", "6:00 PM - 9:00 PM"))
        winner = result["timing_test"]["winner"]
        self.assertFalse(winner["confounded_with_period"])
        self.assertGreater(winner["relative_median"], winner["other_relative_median"])


def weekday_and_night_winners() -> list[dict]:
    """REVIEW2 M3: every Wednesday upload at 10 AM and far ahead; other days alternate night (ahead) and morning."""
    generator = random.Random(2)
    rows = []
    for day in range(168):
        wednesday = day % 7 == 0  # 3 Jun 2026 is a Wednesday
        night = False if wednesday else day % 2 == 0
        views = generator.lognormvariate(7, 0.2) * (8 if wednesday else 2.5 if night else 1)
        rows.append(upload(day, 22 if night else 10, views))
    return rows


class JoinedSlotTests(unittest.TestCase):
    def test_a_day_winner_and_an_hour_winner_are_not_joined_into_a_slot_nobody_used(self):
        rows = weekday_and_night_winners()
        result = timing(rows)
        test = result["timing_test"]
        # Round 1 answered "Wednesday, 9:00 PM - 12:00 AM": a slot with no upload in it.
        cell = [row for row in rows
                if datetime.fromisoformat(row["published_at"]).astimezone(IST).strftime("%A %H") == "Wednesday 22"]
        self.assertEqual(cell, [])
        self.assertEqual(result["pattern_status"], "passed")
        self.assertEqual((result["recommended_day"], result["recommended_time"]), ("Wednesday", "Any time"))
        self.assertEqual(result["today_time"], "Any time")
        self.assertEqual(result["recommended_time_utc"], "Any time")
        self.assertNotIn("9:00 PM", result["today_recommendation"])
        self.assertEqual(result["today_recommendation"],
                         "Today is Wednesday, the day this channel's past uploads did better on.")
        # One slot is named: the one with the lowest adjusted p. The other is reported beside it.
        self.assertEqual((test["winner"]["family"], test["winner"]["slot"]), ("day", "Wednesday"))
        self.assertIs(test["winner_day"], test["winner"])
        self.assertIsNone(test["winner_hours"])
        self.assertEqual([item["slot"] for item in test["also_passed"]], ["9:00 PM - 12:00 AM"])
        self.assertLessEqual(test["winner"]["adjusted_p_value"], test["also_passed"][0]["adjusted_p_value"])
        self.assertEqual((test["joined_cell"]["videos"], test["joined_cell"]["tested"], test["joined_cell"]["passes"]),
                         (0, False, False))
        self.assertIn("published on Wednesdays", result["explanation"])
        self.assertIn("only 0 uploads are in both", result["explanation"])
        self.assertNotIn("Wednesday, 9:00 PM", result["explanation"])

    def test_a_joined_slot_that_is_the_worst_cell_is_not_named(self):
        # Wednesday nights exist here and are the weakest cell of the four.
        generator = random.Random(1)
        rows, cell = [], []
        for day in range(140):
            wednesday = day % 7 == 0
            night = (day // 7) % 2 == 0 if wednesday else day % 2 == 0
            views = generator.lognormvariate(7, 0.25) * (0.3 if wednesday and night else 6 if wednesday else
                                                         2.5 if night else 1)
            rows.append(upload(day, 22 if night else 10, views))
            if wednesday and night:
                cell.append(views)
        result = timing(rows)
        test = result["timing_test"]
        self.assertEqual(len(cell), 10)
        named = (result["recommended_day"], result["recommended_time"])
        self.assertNotEqual(named, ("Wednesday", "9:00 PM - 12:00 AM"))
        if result["personalized"]:
            # Whatever is named is one slot that passed on its own.
            self.assertIn("Any", " ".join(named))
            self.assertTrue(test["winner"]["passes"])
        if test["joined_cell"]:
            self.assertFalse(test["joined_cell"]["passes"])

    def test_a_day_and_an_hour_are_named_together_when_their_shared_uploads_pass_too(self):
        rows = []
        for day in range(84):
            wednesday, late = day % 7 == 0, day % 3 != 0
            rows.append(upload(day, 22 if late else 10, (900 + day) * (6 if wednesday else 1) * (3 if late else 1)))
        result = timing(rows)
        test = result["timing_test"]
        self.assertEqual((result["recommended_day"], result["recommended_time"]), ("Wednesday", "9:00 PM - 12:00 AM"))
        self.assertEqual(test["winner"]["family"], "day_and_hours")
        self.assertGreaterEqual(test["winner"]["videos"], TIMING_MIN_SLOT_VIDEOS)
        self.assertTrue(test["joined_cell"]["tested"] and test["joined_cell"]["passes"])
        self.assertEqual(test["also_passed"], [])
        self.assertIn("on Wednesdays in the 9:00 PM - 12:00 AM slot", result["explanation"])
        self.assertIn("passed as a group of their own", result["explanation"])
        self.assertIn("9:00 PM - 12:00 AM Asia/Kolkata today", result["today_recommendation"])


class RepeatedLookTests(unittest.TestCase):
    """REVIEW2 M4: the package is generated for every upload, so the test is looked at again and again."""

    def test_a_one_off_lead_is_not_recommended_and_disappears(self):
        # Evening and morning Shorts alternate with nothing between them, except five evening uploads in a row
        # that happened to do well (days 20 to 28). Round 1's single look at 5% named the evening slot.
        def history(days: int) -> list[dict]:
            rows = []
            for day in range(days):
                evening = day % 2 == 0
                lucky = evening and 20 <= day <= 28
                rows.append(upload(day, 19 if evening else 9, (2600 if lucky else 1000) + (day * 53) % 300))
            return rows

        statuses = {days: timing(history(days))["pattern_status"] for days in range(24, 61)}
        self.assertNotIn("passed", statuses.values())
        self.assertEqual(statuses[60], "no_slot_separates")
        for days in range(24, 61):
            self.assertEqual(slot_fields(timing(history(days))), ("Any day", "Any time", "NONE", False, ""))

    def test_a_lead_that_holds_is_recommended_only_once_it_has_held_for_ten_uploads(self):
        def history(days: int) -> list[dict]:
            return [upload(day, 19 if day % 2 == 0 else 9, (2600 if day % 2 == 0 else 1000) + (day * 53) % 300)
                    for day in range(days)]

        first_pass = next(days for days in range(16, 80) if timing(history(days))["personalized"])
        # Eight a side at 16 uploads; ten more before the same slot has passed twice.
        self.assertEqual(first_pass, 2 * TIMING_MIN_SLOT_VIDEOS + TIMING_CONFIRM_LAG)
        waiting = timing(history(first_pass - 1))
        self.assertEqual(waiting["pattern_status"], "not_yet_confirmed")
        self.assertIn("a lead that shows once", waiting["explanation"])
        self.assertIn("No posting time is recommended", waiting["explanation"])
        self.assertEqual(slot_fields(waiting), ("Any day", "Any time", "NONE", False, ""))
        # The slot that is ahead is not named in the text while it is unconfirmed.
        self.assertNotIn("6:00 PM", waiting["explanation"])
        for days in range(first_pass, first_pass + 30):
            self.assertTrue(timing(history(days))["personalized"], days)

    def test_the_answer_states_the_bar_it_used_and_that_the_test_is_repeated(self):
        rows = [upload(day, 19 if day % 2 == 0 else 9, 1000 + (day * 53) % 300) for day in range(140)]
        result = timing(rows)
        test = result["timing_test"]
        self.assertEqual(result["pattern_status"], "no_slot_separates")
        self.assertEqual(test["alpha"], 0.0025)
        self.assertIn("at the 0.25% bar", result["explanation"])
        self.assertIn("passes now and 10 uploads ago", result["explanation"])
        self.assertIn("runs again after every upload", test["repeated_looks_note"])
        self.assertEqual((test["confirm_lag_uploads"], test["stretch_uploads"], test["minimum_videos_per_side"]),
                         (10, 10, 8))


class WindowChoiceTests(unittest.TestCase):
    """The 7-day window is compared once enough uploads have one; a first window's length depends on the hour."""

    def history(self, weeks_known: int, total: int = 40, growth: float | None = None) -> list[dict]:
        rows = []
        for day in range(total):
            evening = day % 2 == 0
            # In the first window the evening slot is far ahead. Over 7 days nothing separates the two, unless
            # ``growth`` is given: then each 7-day total is that many times the upload's first window.
            first = (3000 if evening else 1000) + day
            week = None
            if day < weeks_known:
                week = first * growth if growth else 5000 + (day * 53) % 400
            rows.append(upload(day, 19 if evening else 9, first, week_views=week))
        return rows

    def test_the_seven_day_window_is_used_when_at_least_half_the_uploads_have_it(self):
        result = timing(self.history(weeks_known=32))
        test = result["timing_test"]
        self.assertEqual(test["outcome_window"], "7d")
        self.assertEqual((test["measured_videos"], test["compared_videos"], test["not_compared_videos"]), (40, 32, 8))
        self.assertEqual(result["sample_size"], 32)
        # On the first window the evening slot would pass; over 7 days it does not.
        self.assertEqual(result["pattern_status"], "no_slot_separates")
        self.assertIn("views in their first 7 days", result["explanation"])
        self.assertIn("The numbers compared are each upload's first 7 days.", result["explanation"])

    def test_the_first_window_is_used_and_said_so_when_few_uploads_have_seven_days(self):
        # Ten uploads have both windows and their 7-day totals are 2% over the first window's: this channel's
        # views arrive within the first window, so first-window totals may be set side by side.
        result = timing(self.history(weeks_known=10, growth=1.02))
        test = result["timing_test"]
        self.assertEqual(test["outcome_window"], "24h")
        self.assertEqual((test["compared_videos"], test["not_compared_videos"]), (40, 0))
        self.assertEqual(test["first_window_growth"], {
            "videos_with_both_windows": 10, "median_seven_day_over_first_window": 1.02, "maximum": 1.1})
        self.assertEqual(result["pattern_status"], "passed")
        self.assertIn("first-window views", result["explanation"])
        self.assertIn("covers 24 to 48 hours depending on the hour of upload", result["explanation"])
        self.assertIn("the 7-day total is a median of 1.02 times the first window's", result["explanation"])

    def test_slow_burning_shorts_are_not_compared_on_the_first_window(self):
        # REVIEW2: a first window is 24 hours for an upload at 13:25 IST and 48 for one at 13:35. When views
        # keep arriving after day one the longer window holds more of them, and half of simulated channels
        # with no hour effect were given the long-window hours. Here the 7-day total is 1.4 times the first.
        result = timing(self.history(weeks_known=10, growth=1.4))
        test = result["timing_test"]
        self.assertEqual(result["pattern_status"], "first_window_depends_on_upload_hour")
        self.assertEqual(test["first_window_growth"]["median_seven_day_over_first_window"], 1.4)
        self.assertEqual((test["slots_tested"], test["candidates"], test["winner"]), (0, [], None))
        self.assertEqual(slot_fields(result), ("Any day", "Any time", "NONE", False, ""))
        self.assertIn("the 7-day total is a median of 1.4 times the first window's", result["explanation"])
        self.assertIn("compared on 7-day totals once at least half the uploads have a completed 7-day window",
                      result["explanation"])
        self.assertIn("No posting time is recommended", result["explanation"])
        # Just inside the limit is still compared; just outside is not.
        self.assertEqual(timing(self.history(weeks_known=10, growth=1.1))["pattern_status"], "passed")
        self.assertEqual(timing(self.history(weeks_known=10, growth=1.11))["pattern_status"],
                         "first_window_depends_on_upload_hour")

    def test_without_seven_day_totals_first_windows_are_not_compared(self):
        for weeks_known in (0, 7):
            result = timing(self.history(weeks_known=weeks_known, growth=1.0))
            self.assertEqual(result["pattern_status"], "first_window_depends_on_upload_hour", weeks_known)
            self.assertEqual(result["timing_test"]["outcome_window"], "24h")
            self.assertEqual(slot_fields(result), ("Any day", "Any time", "NONE", False, ""))
            self.assertIn(f"only {weeks_known} of this channel's Shorts have a completed 7-day window",
                          result["explanation"])
        # Eight uploads with both windows are enough to know.
        self.assertEqual(timing(self.history(weeks_known=8, growth=1.0))["pattern_status"], "passed")
        # A history too short to test anything says that instead.
        self.assertEqual(timing(self.history(weeks_known=0, total=12))["pattern_status"], "not_enough_history")

    def test_long_videos_are_never_compared_on_the_first_window(self):
        # REVIEW4 A5: this history once passed on first-window views per covered day. A long video's first
        # window favours some upload hours by coverage alone, so without 7-day totals nothing is compared.
        rows = self.history(weeks_known=0)
        for row in rows:
            row.update({"format": "tutorial", "first_window_measure": "views_per_covered_day"})
        result = timing(rows, short_form=False)
        self.assertEqual(result["pattern_status"], "long_form_needs_week_windows")
        self.assertEqual(slot_fields(result), ("Any day", "Any time", "NONE", False, ""))
        self.assertEqual((result["timing_test"]["slots_tested"], result["timing_test"]["compared_videos"]), (0, 0))
        self.assertIsNone(result["timing_test"]["first_window_growth"])
        self.assertNotIn("views per covered day", result["explanation"])
        self.assertIn("No posting time is recommended", result["explanation"])

    def test_exactly_half_counts_as_enough(self):
        self.assertEqual(timing(self.history(weeks_known=20))["timing_test"]["outcome_window"], "7d")
        self.assertEqual(timing(self.history(weeks_known=19))["timing_test"]["outcome_window"], "24h")

    def test_rows_without_the_new_keys_still_work(self):
        rows = self.history(weeks_known=0)
        for row in rows:
            for key in ("week_window", "week_window_views", "week_window_covered_hours", "week_window_outcome"):
                del row[key]
        self.assertEqual(timing(rows)["pattern_status"], "first_window_depends_on_upload_hour")
        junk = [{**row, "week_window_outcome": value, "week_window_views": value} for row, value in zip(
            rows, itertools.cycle(("many", float("nan"), True, float("inf"), None)))]
        answer = timing(junk)
        self.assertEqual(answer["timing_test"]["outcome_window"], "24h")
        self.assertEqual(answer["timing_test"]["first_window_growth"]["videos_with_both_windows"], 0)
        self.assertFalse(answer["personalized"])


class ContractTests(unittest.TestCase):
    def modes(self) -> dict[str, dict]:
        confounded = [upload(day, 18 if day < 20 else 21, 1000 + 40 * day) for day in range(40)]
        waiting = [upload(day, 19 if day % 2 == 0 else 9, 2600 if day % 2 == 0 else 1000) for day in range(24)]
        return {
            "joined_refused": timing(weekday_and_night_winners()),
            "confounded": timing(confounded),
            "not_yet_confirmed": timing(waiting),
            "seven_day": timing(WindowChoiceTests().history(weeks_known=32)),
            "first_window_checked": timing(WindowChoiceTests().history(weeks_known=10, growth=1.02)),
            "first_window_refused": timing(WindowChoiceTests().history(weeks_known=10, growth=1.4)),
            "no_seven_day_totals": timing(WindowChoiceTests().history(weeks_known=0)),
            "empty": timing([]),
            "other_channel": timing(confounded, owned_history_applicable=False),
        }

    def test_every_answer_carries_the_rules_version_and_is_not_stale(self):
        for name, result in self.modes().items():
            with self.subTest(mode=name):
                self.assertEqual(result["rules_version"], TIMING_RULES_VERSION)
                self.assertEqual(result["timing_test"]["rules_version"], TIMING_RULES_VERSION)
                self.assertIs(result["stale"], False)
                self.assertTrue(timing_is_current(result))
                self.assertIs(stale_timing_view(result), result)
                for key in ("winner", "winner_hours", "winner_day", "also_passed", "joined_cell", "outcome_window",
                            "earlier_look", "alpha", "repeated_looks_note"):
                    self.assertIn(key, result["timing_test"])

    def test_a_slot_is_in_the_recommended_fields_only_with_a_pass(self):
        for name, result in self.modes().items():
            with self.subTest(mode=name):
                passed = result["pattern_status"] == "passed"
                self.assertEqual(result["personalized"], passed)
                self.assertEqual(result["basis"] == "historical_channel_data", passed)
                self.assertEqual(bool(result["today_recommendation"]), passed)
                if not passed:
                    self.assertEqual(slot_fields(result), ("Any day", "Any time", "NONE", False, ""))
                    self.assertEqual((result["today_time"], result["recommended_time_utc"]), ("Any time", "Any time"))
                    self.assertIsNone(result["timing_test"]["winner"])
                    self.assertIn("No posting time is recommended", result["explanation"])
                else:
                    self.assertIn(result["confidence"], {"LOW", "MEDIUM"})
                    self.assertIn("not a forecast", result["explanation"])
                    self.assertIn("does not show that the posting time caused", result["explanation"])

    def test_no_text_promises_a_best_time(self):
        for name, result in self.modes().items():
            with self.subTest(mode=name):
                said = texts(result)
                for promise in PROMISES:
                    self.assertNotIn(promise, said)
                self.assertIn("not known to affect a video's long-term performance", said)

    def test_slot_separation_test_reports_the_new_statuses(self):
        confounded = [upload(day, 18 if day < 20 else 21, 1000 + 40 * day) for day in range(40)]
        self.assertEqual(slot_separation_test(confounded, IST, short_form=True)["status"], "slot_confounded_with_period")
        self.assertEqual(slot_separation_test([], IST, short_form=True)["status"], "no_history")


OLD_PERSONAL = {
    "recommended_day": "Wednesday", "recommended_time": "10:00 PM - 12:00 AM", "timezone": "Asia/Kolkata",
    "confidence": "MEDIUM", "basis": "historical_channel_data",
    "today_recommendation": "Best upload window today is 10:00 PM - 12:00 AM Asia/Kolkata.",
    "today_time": "10:00 PM - 12:00 AM", "today_timezone": "Asia/Kolkata",
    "explanation": "Based on 50 owned videos, Wednesday 10 PM performs best.", "sample_size": 50, "personalized": True,
    "recommended_time_utc": "16:30 - 18:30 UTC", "recommended_time_ist": "10:00 PM - 12:00 AM Asia/Kolkata",
}
OLD_GENERAL = {
    "recommended_day": "Thursday", "recommended_time": "6:00 PM - 8:00 PM", "timezone": "Asia/Kolkata",
    "confidence": "LOW", "basis": "general_recommendation", "today_recommendation": "Upload at 6 PM today.",
    "explanation": "Shorts generally do well on Thursday evenings.", "personalized": False,
}
ROUND_ONE_NO_PATTERN = {
    "recommended_day": "Any day", "recommended_time": "Any time", "timezone": "Asia/Kolkata", "confidence": "NONE",
    "basis": "no_reliable_pattern", "today_recommendation": "", "personalized": False,
    "pattern_status": "no_slot_separates", "explanation": "This channel's history does not separate posting times.",
    "timing_test": {"status": "no_slot_separates", "alpha": 0.05},
}


class StaleTimingTests(unittest.TestCase):
    def test_only_an_answer_computed_with_these_rules_is_current(self):
        self.assertTrue(timing_is_current(timing([])))
        # The version alone is not enough (REVIEW4): the answer needs a status this build writes.
        self.assertFalse(timing_is_current({"rules_version": TIMING_RULES_VERSION}))
        self.assertTrue(timing_is_current({"rules_version": TIMING_RULES_VERSION, "pattern_status": "no_history"}))
        for older in (OLD_PERSONAL, OLD_GENERAL, ROUND_ONE_NO_PATTERN, {}, {"rules_version": "timing-v1"},
                      {"rules_version": None}, None, "Wednesday", 7, ["rules_version"]):
            self.assertFalse(timing_is_current(older), older)

    def test_an_old_personal_window_is_kept_as_a_record_and_not_served_as_advice(self):
        view = stale_timing_view(OLD_PERSONAL)
        self.assertIsNot(view, OLD_PERSONAL)
        self.assertIs(view["stale"], True)
        self.assertEqual(view["stale_note"], "computed with the older method")
        self.assertEqual((view["basis"], view["personalized"], view["confidence"]), ("no_reliable_pattern", False, "NONE"))
        self.assertEqual((view["recommended_day"], view["recommended_time"], view["today_recommendation"]),
                         ("Any day", "Any time", ""))
        self.assertEqual((view["today_time"], view["recommended_time_utc"], view["recommended_time_ist"]),
                         ("Any time", "Any time", "Any time Asia/Kolkata"))
        self.assertEqual(view["pattern_status"], "stale_saved_result")
        self.assertIn("computed with the older method", view["explanation"])
        self.assertIn("No posting time is recommended from it", view["explanation"])
        self.assertIn(YOUTUBE_PUBLISH_TIME_SOURCE, view["explanation"])
        self.assertEqual(view["reasoning"], view["explanation"])
        # What was saved is still there, under a name that says what it is.
        saved = view["saved_result"]
        self.assertEqual((saved["recommended_day"], saved["recommended_time"], saved["confidence"], saved["personalized"]),
                         ("Wednesday", "10:00 PM - 12:00 AM", "MEDIUM", True))
        self.assertEqual(saved["explanation"], OLD_PERSONAL["explanation"])
        # No field a reader shows still names the old slot.
        shown = " ".join(str(value) for key, value in view.items() if key != "saved_result")
        self.assertNotIn("Wednesday", shown)
        self.assertNotIn("10:00 PM", shown)
        self.assertNotIn("performs best", shown)
        # The stored block itself is untouched.
        self.assertEqual(OLD_PERSONAL["confidence"], "MEDIUM")
        self.assertNotIn("stale", OLD_PERSONAL)

    def test_an_old_folklore_default_is_neutralised_too(self):
        view = stale_timing_view(OLD_GENERAL)
        self.assertEqual((view["basis"], view["recommended_day"], view["recommended_time"], view["confidence"]),
                         ("no_reliable_pattern", "Any day", "Any time", "NONE"))
        self.assertEqual(view["saved_result"]["basis"], "general_recommendation")
        self.assertTrue(view["stale"])

    def test_an_old_answer_that_named_no_slot_comes_out_in_the_same_shape(self):
        # It was once only marked, keeping its old pattern_status and explanation beside "stale". Every answer
        # that is not current now has one shape: neutral fields, and what was saved under saved_result.
        view = stale_timing_view(ROUND_ONE_NO_PATTERN)
        self.assertEqual((view["stale"], view["stale_note"]), (True, "computed with the older method"))
        self.assertEqual(view["pattern_status"], "stale_saved_result")
        self.assertEqual(view["saved_result"], ROUND_ONE_NO_PATTERN)
        self.assertIsNone(view["timing_test"])
        self.assertEqual((view["recommended_day"], view["recommended_time"], view["personalized"], view["confidence"]),
                         ("Any day", "Any time", False, "NONE"))

    def test_current_answers_empty_ones_and_other_values_come_back_as_they_are(self):
        current = timing([])
        self.assertIs(stale_timing_view(current), current)
        empty: dict = {}
        self.assertIs(stale_timing_view(empty), empty)
        for value in (None, "text", 3, ["a"]):
            self.assertIs(stale_timing_view(value), value)
