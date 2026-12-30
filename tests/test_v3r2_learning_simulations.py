"""Round 2 (REVIEW2 M1): how often channel learning reports a pattern when no video is special.

Round 1 called the leading three a pattern when their lead beat a simulated
log-normal spread. On cohorts of ordinary videos whose views are not
log-normal that test passed far more often than its stated 5%, and more often
the larger the cohort (2,000 cohorts a cell, REVIEW2):

    views                         n=20    n=46    n=150
    log-normal (its own null)     6.0%    4.2%     4.7%
    log-Laplace                  18.9%   41.9%    84.3%
    Pareto(1.5)                  55.8%   84.5%    99.6%
    resampled live 7-day views   22.2%   54.5%    81.7%

Now the leading three are never a pattern, and the attribute test that can
report one reads ranks only. The same cohorts, with attributes dealt at
random, are bounded here at a few hundred runs; the 2,000-run table is in the
round 2 report (every cell at or under 0.3%).
"""

from __future__ import annotations

import math
import random
import unittest
from datetime import datetime, timedelta, timezone
from statistics import median

from win_engine.analysis.strategy_layer import TIMING_CONFIRM_LAG, TIMING_MIN_SLOT_VIDEOS, timing_alpha
from win_engine.analysis import strategy_layer
from win_engine.feedback.channel_learning import (
    _with_chance_test, attribute_pattern_test, leading_group_chance, video_attributes,
)
from win_engine.feedback.evidence_policy import pattern_signal

START = datetime(2026, 1, 1, tzinfo=timezone.utc)


def log_normal(generator: random.Random) -> float:
    return generator.lognormvariate(7.0, 1.0)


def log_laplace(generator: random.Random) -> float:
    return math.exp(7 + generator.choice((-1, 1)) * generator.expovariate(2.0))


def pareto(generator: random.Random) -> float:
    return 300 * generator.paretovariate(1.5)


def live_like(generator: random.Random) -> float:
    """The shape of the connected channel's Shorts: a tight core, a low tail and a few standouts."""
    draw = generator.random()
    if draw < 0.7:
        return generator.lognormvariate(7.05, 0.08)
    return generator.lognormvariate(5.8, 0.7) if draw < 0.9 else generator.lognormvariate(7.4, 0.3)


SPREADS = {"log-normal": log_normal, "log-Laplace": log_laplace, "Pareto(1.5)": pareto, "live-like": live_like}


def cohort(generator: random.Random, count: int, views) -> list[dict]:
    """``count`` daily uploads whose attributes are dealt at random, so none of them matters."""
    return [{
        "comparison_value": float(int(views(generator))),
        "published_at": (START + timedelta(days=index)).isoformat(),
        "title": "Why does it happen?" if generator.random() < 0.4 else "It happens",
        "title_used": generator.random() < 0.7,
        "comparable_metadata": {"duration_bucket": generator.choice(("under_30s", "30_to_60s")),
                                "topic_category": generator.choice(("quotes", "story", "facts"))},
    } for index in range(count)]


def round_one_called_it_a_pattern(outcomes: list[float], null: list[float]) -> bool:
    """Round 1's rule, kept here only to show what it did: a 25% lead that beats a log-normal null at 5%."""
    logs = sorted((math.log1p(value) for value in outcomes), reverse=True)
    if median(outcomes[:3]) < 1.25 * median(outcomes[3:]):
        return False
    return sum(1 for ratio in null if ratio >= _lead_ratio(logs)) / len(null) < 0.05


def _lead_ratio(descending: list[float]) -> float:
    centre = median(descending)
    spread = 1.4826 * median(abs(value - centre) for value in descending)
    return (median(descending[:3]) - median(descending[3:])) / spread if spread > 0 else float("inf")


def log_normal_null(count: int, generator: random.Random, draws: int = 400) -> list[float]:
    return [_lead_ratio(sorted((generator.gauss(0, 1) for _ in range(count)), reverse=True)) for _ in range(draws)]


class FalsePatternRateTests(unittest.TestCase):
    def test_cohorts_where_no_attribute_matters_are_rarely_called_a_pattern(self):
        generator = random.Random("no attribute matters")
        by_size: dict[int, int] = {}
        runs = 120
        for count in (20, 46, 150):
            by_size[count] = 0
            for name, views in SPREADS.items():
                found = sum(attribute_pattern_test(cohort(generator, count, views), comparable=True)["status"] == "passed"
                            for _ in range(runs))
                self.assertLessEqual(found / runs, 0.025, f"{found} of {runs}: {name}, n={count}")
                by_size[count] += found
        total_runs = runs * len(SPREADS)
        for count, found in by_size.items():
            self.assertLessEqual(found / total_runs, 0.0125, f"{found} of {total_runs} at n={count}")
        # 20 videos cannot pass at all: the group must also have passed ten uploads earlier.
        self.assertEqual(by_size[20], 0)

    def test_round_ones_rule_on_the_same_kind_of_cohorts_for_comparison(self):
        generator = random.Random("round one")
        rates = {}
        for count in (20, 46, 150):
            null = log_normal_null(count, generator)
            for name in ("log-Laplace", "Pareto(1.5)"):
                found = 0
                for _ in range(120):
                    outcomes = sorted((float(int(SPREADS[name](generator))) for _ in range(count)), reverse=True)
                    found += round_one_called_it_a_pattern(outcomes, null)
                    # The shipped code never calls the leading three a pattern.
                    self.assertFalse(leading_group_chance(outcomes)["passes"])
                    self.assertNotEqual(
                        _with_chance_test(pattern_signal(outcomes, comparable=True), outcomes)["status"], "pattern")
                rates[(name, count)] = found / 120
        # Far over its stated 5%, and rising with the size of the cohort.
        self.assertGreater(rates[("log-Laplace", 46)], 0.25)
        self.assertGreater(rates[("Pareto(1.5)", 46)], 0.6)
        for name in ("log-Laplace", "Pareto(1.5)"):
            self.assertGreater(rates[(name, 150)], rates[(name, 46)])
            self.assertGreater(rates[(name, 46)], rates[(name, 20)])

    def test_a_growing_cohort_is_rarely_called_a_pattern_at_any_look(self):
        # The summary is built for every package, so the attribute test is looked at after every upload too.
        generator = random.Random("every look")
        given = 0
        for number in range(160):
            rows = cohort(generator, 100, (pareto, live_like)[number % 2])
            outcomes = [row["comparison_value"] for row in rows]
            labels = [video_attributes(row) for row in rows]
            passing: dict[int, set] = {}
            for size in range(16, 101):
                found = strategy_layer._look_candidates(
                    outcomes[:size], labels[:size], TIMING_MIN_SLOT_VIDEOS, timing_alpha(size), describe=False)
                passing[size] = {key for key, item in found.items() if item["passes_this_look"]}
                if passing[size] & passing.get(size - TIMING_CONFIRM_LAG, set()):
                    given += 1
                    break
        self.assertLessEqual(given / 160, 0.05, f"{given} of 160")

    def test_a_real_attribute_effect_is_found(self):
        generator = random.Random("real attribute")
        found = 0
        for _ in range(60):
            rows = cohort(generator, 80, live_like)
            for row in rows:
                if row["title"].endswith("?"):
                    row["comparison_value"] *= 1.6
            result = attribute_pattern_test(rows, comparable=True)
            found += result["status"] == "passed" and result["winner"]["value"] == "question"
        self.assertGreaterEqual(found / 60, 0.8, found)
