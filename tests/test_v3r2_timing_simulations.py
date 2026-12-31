"""Round 2: how often the posting-slot test names a slot when no slot is any better.

Seeded simulations, small enough to run with the suite and large enough to
bound the rates. Each history is a channel in which the upload hour changes
nothing; the test is looked at after every upload, as the app does when it
builds a package. The full tables are in the round 2 report; these runs repeat
them at a few hundred histories.

What the rules were measured to give: channels with no slot effect that were
given a slot at any look from 16 to 150 uploads (1,000 histories a cell,
log-normal views; uploads at uniform hours / in two slots):

    5% bar, one look (round 1's bar)                  20.4% / 22.2%
    5% bar, passed again ten uploads later            10.0% / 11.1%
    2% bar that halves, one look                       2.7% /  4.8%
    2% bar that halves, passed at two looks (shipped)   1.1% /  1.4%

The shipped rule elsewhere: 0.7% with 70% of uploads in one slot, 1.4% with
Pareto views, 0.2% to 1.4% when the channel grew and the schedule moved or
drifted, 0.4% to 2.2% when views run in streaks. By 600 uploads (200 to 600
histories): 0.7% uniform hours, 2.0% one dominant slot, 2.0% Pareto views,
1.0% long streaks; a fixed 1% bar with the second look had reached 6.8%.
"""

from __future__ import annotations

import math
import random
import unittest

from win_engine.analysis import strategy_layer
from win_engine.analysis.strategy_layer import (
    TIMING_CONFIRM_LAG, TIMING_MIN_SLOT_VIDEOS, group_separation_test, rank_sum_test, timing_alpha,
)


def uniform_hours(generator: random.Random, index: int, count: int) -> int:
    return generator.randrange(8)


def live_like_hours(generator: random.Random, index: int, count: int) -> int:
    """About 70% of uploads in one block, as on the connected channel."""
    draw = generator.random()
    return 7 if draw < 0.70 else 6 if draw < 0.83 else 5 if draw < 0.94 else 4 if draw < 0.98 else 3


def two_slots(generator: random.Random, index: int, count: int) -> int:
    return generator.choice((6, 7))


def moved_half_way(generator: random.Random, index: int, count: int) -> int:
    return 6 if index < count / 2 else 7


def log_normal(generator: random.Random) -> float:
    return generator.lognormvariate(7.0, 1.0)


def pareto(generator: random.Random) -> float:
    return 200 * generator.paretovariate(1.2)


def live_like_views(generator: random.Random) -> float:
    """A tight core near 1,200 views with a low tail and a few standouts."""
    draw = generator.random()
    if draw < 0.7:
        return generator.lognormvariate(7.05, 0.08)
    return generator.lognormvariate(5.8, 0.7) if draw < 0.9 else generator.lognormvariate(7.4, 0.3)


def history(generator: random.Random, count: int, hours, views, *, growth: float = 1.0,
            effect: tuple[int, float] | None = None) -> tuple[list[float], list[dict]]:
    """Daily uploads: whole-number views in upload order, and each upload's hour block and weekday."""
    labels = [{"hours": hours(generator, index, count), "day": index % 7} for index in range(count)]
    outcomes = []
    for index, label in enumerate(labels):
        value = views(generator) * growth ** (index / max(1, count - 1))
        if effect and label["hours"] == effect[0]:
            value *= effect[1]
        outcomes.append(float(int(value)))
    return outcomes, labels


def passing_groups(candidates: dict, size: int) -> set:
    return {key for key, item in candidates.items() if item["passes_this_look"]}


def first_size_given_a_slot(outcomes: list[float], labels: list[dict], first: int = 16) -> int | None:
    """The first history size at which a slot passes, looking after every upload.

    The same decision group_separation_test makes at each size (a group that
    passes at that size's bar and passed ten uploads earlier at the earlier
    size's bar), with each look computed once instead of twice.
    """
    passing: dict[int, set] = {}
    for size in range(first, len(outcomes) + 1):
        found = strategy_layer._look_candidates(
            outcomes[:size], labels[:size], TIMING_MIN_SLOT_VIDEOS, timing_alpha(size), describe=False)
        passing[size] = passing_groups(found, size)
        if passing[size] & passing.get(size - TIMING_CONFIRM_LAG, set()):
            return size
    return None


def round_one_names_a_slot(outcomes: list[float], labels: list[dict]) -> bool:
    """Round 1's rule at one look: plain rank-sum of a slot against the rest, Bonferroni, 5%."""
    groups: dict[tuple, list[int]] = {}
    for index, label in enumerate(labels):
        for family, value in label.items():
            groups.setdefault((family, value), []).append(index)
    eligible = {key: members for key, members in groups.items()
                if len(members) >= 8 and len(outcomes) - len(members) >= 8}
    for members in eligible.values():
        inside = set(members)
        p_value, z_score = rank_sum_test([outcomes[index] for index in members],
                                         [value for index, value in enumerate(outcomes) if index not in inside])
        if p_value * len(eligible) < 0.05 and z_score > 0:
            return True
    return False


class RepeatedLookRateTests(unittest.TestCase):
    def test_the_shortcut_used_here_is_the_real_decision(self):
        generator = random.Random("equivalence")
        sizes = []
        for hours, effect in ((uniform_hours, 1.8), (two_slots, 4.0), (two_slots, 1.0), (live_like_hours, 3.0)):
            outcomes, labels = history(generator, 70, hours, log_normal, effect=(7, effect))
            shortcut = first_size_given_a_slot(outcomes, labels)
            real = next((size for size in range(16, 71)
                         if group_separation_test(outcomes[:size], labels[:size])["status"] == "passed"), None)
            self.assertEqual(shortcut, real)
            sizes.append(real)
        # A slot with four times the views is found, so the comparison is not None against None throughout.
        self.assertIsNotNone(sizes[1])
        self.assertGreaterEqual(sizes[1], 2 * TIMING_MIN_SLOT_VIDEOS + TIMING_CONFIRM_LAG)

    def test_channels_with_no_slot_effect_are_rarely_given_a_slot_at_any_look(self):
        generator = random.Random("no effect, every look")
        runs = given = round_one = round_one_runs = 0
        for hours in (uniform_hours, live_like_hours, two_slots):
            for views in (log_normal, pareto):
                for number in range(35):
                    outcomes, labels = history(generator, 100, hours, views)
                    runs += 1
                    given += first_size_given_a_slot(outcomes, labels) is not None
                    if number < 15:
                        # The same history under round 1's rule, looked at only every sixth upload.
                        round_one_runs += 1
                        round_one += any(round_one_names_a_slot(outcomes[:size], labels[:size])
                                         for size in range(18, 101, 6))
        self.assertEqual(runs, 210)
        # Measured 0.7% to 1.4% at 1,000 histories a schedule; 5% is the design limit.
        self.assertLessEqual(given / runs, 0.05, f"{given} of {runs}")
        # Round 1 gave 12% to 17% when looked at after every upload (REVIEW2 M4); even at every sixth look it
        # names a slot far more often than the rule that replaced it.
        self.assertGreater(round_one / round_one_runs, 0.05, f"{round_one} of {round_one_runs}")
        self.assertGreater(round_one / round_one_runs, 3 * given / runs)

    def test_the_rate_at_one_look_does_not_grow_with_the_history(self):
        generator = random.Random("single look")
        for count in (26, 46, 150):
            given = 0
            for _ in range(300):
                outcomes, labels = history(generator, count, live_like_hours, live_like_views)
                given += group_separation_test(outcomes, labels)["status"] == "passed"
            self.assertLessEqual(given / 300, 0.02, f"{given} of 300 at {count} uploads")


class ConfoundedHistoryRateTests(unittest.TestCase):
    """REVIEW2 M2: the channel grew and the upload hour moved half-way; no hour is any better."""

    def test_growth_with_a_changed_schedule_is_not_read_as_a_better_slot(self):
        generator = random.Random("growth and a moved hour")
        for count in (46, 150):
            for growth in (1.25, 1.5, 3.0):
                given = round_one = 0
                for _ in range(100):
                    outcomes, labels = history(generator, count, moved_half_way, live_like_views, growth=growth)
                    given += group_separation_test(outcomes, labels)["status"] == "passed"
                    round_one += round_one_names_a_slot(outcomes, labels)
                self.assertLessEqual(given, 3, f"{given} of 100 at {count} uploads, growth x{growth}")
                # Round 1 named the newer hour in most of these.
                self.assertGreater(round_one, 30, f"{round_one} of 100 at {count} uploads, growth x{growth}")

    def test_the_moved_hour_itself_is_always_refused(self):
        generator = random.Random("refused")
        for _ in range(60):
            outcomes, labels = history(generator, 80, moved_half_way, live_like_views, growth=2.0)
            found = group_separation_test(outcomes, labels)
            for item in found["candidates"]:
                if item["family"] == "hours":
                    self.assertTrue(item["confounded_with_period"])
                    self.assertFalse(item["passes"])

    def test_a_gradual_change_of_schedule_in_a_growing_channel_stays_rare(self):
        def drifting(generator: random.Random, index: int, count: int) -> int:
            return 7 if generator.random() < 0.2 + 0.6 * index / count else 6

        generator = random.Random("drift")
        given = 0
        for _ in range(150):
            outcomes, labels = history(generator, 100, drifting, live_like_views, growth=1.5)
            given += first_size_given_a_slot(outcomes, labels) is not None
        self.assertLessEqual(given / 150, 0.05, f"{given} of 150")


class DistributionFreeTests(unittest.TestCase):
    def test_only_the_order_of_the_views_matters_never_their_spread(self):
        # The same history with its views stretched into a far heavier tail, or squeezed flat, gives the same
        # p-values: the test reads ranks inside stretches. So no shape of the channel's views can raise the rate.
        generator = random.Random("ranks only")
        for hours in (uniform_hours, live_like_hours, two_slots):
            labels = [{"hours": hours(generator, index, 90), "day": index % 7} for index in range(90)]
            outcomes = [generator.lognormvariate(7.0, 1.0) for _ in range(90)]
            plain = group_separation_test(outcomes, labels)
            for reshape in (lambda value: value ** 4, math.log, lambda value: value + (1e9 if value > 3000 else 0)):
                other = group_separation_test([reshape(value) for value in outcomes], labels)
                self.assertEqual(other["status"], plain["status"])
                for mine, theirs in zip(plain["candidates"], other["candidates"]):
                    for key in ("family", "value", "p_value", "adjusted_p_value", "z_score", "passes",
                                "confounded_with_period"):
                        self.assertEqual(mine[key], theirs[key])


class PowerTests(unittest.TestCase):
    """The test is strict, not blind: a slot that really is far ahead is found."""

    def test_a_large_real_effect_is_found(self):
        generator = random.Random("power")
        found_60 = found_150 = 0
        for _ in range(80):
            outcomes, labels = history(generator, 150, two_slots, live_like_views, effect=(7, 1.5))
            found_60 += group_separation_test(outcomes[:60], labels[:60])["status"] == "passed"
            result = group_separation_test(outcomes, labels)
            found_150 += result["status"] == "passed"
            if result["status"] == "passed":
                winner = min((item for item in result["candidates"] if item["passes"]),
                             key=lambda item: item["adjusted_p_value"])
                self.assertEqual((winner["family"], winner["value"]), ("hours", 7))
        # Measured at 300 histories on views spread like the connected channel's: a slot with half the uploads
        # and 1.5 times the views is recommended in 7 of 10 channels by 46 uploads and in all of them by 150.
        self.assertGreaterEqual(found_60 / 80, 0.7, found_60)
        self.assertGreaterEqual(found_150 / 80, 0.9, found_150)

    def test_a_small_real_effect_is_mostly_missed_and_that_is_said_not_hidden(self):
        # A 10% edge on a channel whose views vary by a factor of two or three cannot be told from noise at
        # 46 uploads; the answer is "no reliable pattern", which claims nothing about small effects.
        generator = random.Random("small effect")
        found = 0
        for _ in range(80):
            outcomes, labels = history(generator, 46, two_slots, log_normal, effect=(7, 1.1))
            found += group_separation_test(outcomes, labels)["status"] == "passed"
        self.assertLessEqual(found / 80, 0.1, found)
