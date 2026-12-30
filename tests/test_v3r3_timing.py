"""Round-3 timing rules (REVIEW4): long videos on 7-day totals only, and every saved timing note neutralised.

* A5: a long video's first window (24 to 48 hours by upload hour) and its views per covered day over 7 days
  (168 to 192 hours) both favour some upload hours with no hour effect. Long videos are compared on 7-day
  totals only, and not at all without enough completed 7-day windows or while views are still arriving.
* A saved answer is current only with this build's rules version AND a status this build writes; it keeps a
  slot only with ``pattern_status == "passed"``. Everything else has one neutral shape.
* HistoryStore hands out idea evidence and research snapshots with their saved timing note neutralised.
"""

from __future__ import annotations

import json
import math
import random
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

from win_engine.analysis.strategy_layer import (
    TIMING_LONG_WEEK_MAX_GROWTH, TIMING_PATTERN_STATUSES, TIMING_RULES_VERSION, build_upload_timing,
    stale_timing_view, timing_is_current,
)
from win_engine.feedback.history_store import (
    _NO_WEEK_WINDOW, HistoryStore, _first_window_fields, _week_window_fields, _with_stale_timing_marked,
    reportable_window,
)

IST = ZoneInfo("Asia/Kolkata")
NOW = datetime(2026, 12, 24, 8, tzinfo=timezone.utc)
START = datetime(2026, 6, 3, tzinfo=IST)
SLOT_WORDS = ("Wednesday", "10:00 PM", "10 PM", "9 PM", "9:00 PM", "16:30")


def long_upload(day: int, hour: int, week_views: float | None, *, first_views: float | None = None,
                week_hours: float = 180.0, per_day: bool = False) -> dict:
    """One long video published ``day`` days after 3 Jun 2026 at ``hour`` IST, as owned_performance_summary lists it."""
    local = START + timedelta(days=day, hours=hour, minutes=10)
    if first_views is None:
        first_views = 0 if week_views is None else week_views / 1.2
    row = {
        "video_id": f"v{day}", "published_at": local.astimezone(timezone.utc).isoformat(), "views": 5,
        "format": "tutorial", "first_window": "24h", "first_window_views": int(first_views),
        "first_window_covered_hours": 30.0, "first_window_outcome": round(first_views * 24 / 30.0, 2),
        "first_window_measure": "views_per_covered_day", **_NO_WEEK_WINDOW,
    }
    if week_views is not None:
        row.update({"week_window": "7d", "week_window_views": int(week_views), "week_window_covered_hours": week_hours,
                    "week_window_outcome": round(week_views * 24 / week_hours, 2) if per_day else float(week_views)})
    return row


def timing(rows: list[dict], **kwargs) -> dict:
    kwargs.setdefault("timezone_name", "Asia/Kolkata")
    kwargs.setdefault("now", NOW)
    kwargs.setdefault("short_form", False)
    kwargs.setdefault("video_format", "tutorial")
    return build_upload_timing([], historical_videos=rows, **kwargs)


def slot_history(count: int = 60, *, weeks: int | None = None, growth: float = 1.2) -> list[dict]:
    """Daily long uploads alternating 18:00 and 21:00 IST; the 21:00 ones get about twice the 7-day views."""
    rng = random.Random(11)
    rows = []
    for day in range(count):
        late = day % 2 == 1
        views = (2000 if late else 1000) * rng.uniform(0.9, 1.1)
        known = weeks is None or day < weeks
        rows.append(long_upload(day, 21 if late else 18, views if known else None, first_views=views / growth))
    return rows


def shown(view: dict) -> str:
    return json.dumps({key: value for key, value in view.items() if key != "saved_result"})


class LongFormWindowTests(unittest.TestCase):
    def test_long_videos_with_week_windows_are_compared_on_seven_day_totals(self):
        result = timing(slot_history())
        test = result["timing_test"]
        self.assertEqual(result["pattern_status"], "passed")
        self.assertEqual((test["outcome_window"], test["measure"], test["compared_videos"]),
                         ("7d", "window_total_views", 60))
        self.assertEqual(test["week_windows"], {"videos_with_week_window": 60, "needed": 30,
                                                "median_seven_day_over_first_window": 1.2,
                                                "maximum": TIMING_LONG_WEEK_MAX_GROWTH})
        self.assertEqual(result["recommended_time"], "9:00 PM - 12:00 AM")
        self.assertIn("views in their first 7 days", result["explanation"])
        self.assertNotIn("per covered day", result["explanation"])

    def test_too_few_week_windows_means_nothing_is_compared(self):
        for weeks in (0, 10, 29):
            with self.subTest(weeks=weeks):
                result = timing(slot_history(weeks=weeks))
                test = result["timing_test"]
                self.assertEqual(result["pattern_status"], "long_form_needs_week_windows")
                self.assertEqual((test["compared_videos"], test["not_compared_videos"], test["slots_tested"]), (0, 60, 0))
                self.assertEqual((test["candidates"], test["winner"]), ([], None))
                self.assertEqual((result["recommended_day"], result["recommended_time"], result["confidence"],
                                  result["personalized"], result["today_recommendation"]),
                                 ("Any day", "Any time", "NONE", False, ""))
                self.assertIn(f"{weeks} of this channel's 60 measured long-form videos have a completed 7-day window "
                              "(30 are needed)", result["explanation"])
                self.assertIn("No posting time is recommended", result["explanation"])
                self.assertTrue(timing_is_current(result))
        # Half of them is enough.
        self.assertEqual(timing(slot_history(weeks=30))["pattern_status"], "passed")
        # A history too short to test anything says that instead.
        self.assertEqual(timing(slot_history(12, weeks=0))["pattern_status"], "not_enough_history")

    def test_views_still_arriving_at_the_end_of_the_week_means_nothing_is_compared(self):
        self.assertEqual(timing(slot_history(growth=2.0))["pattern_status"], "passed")
        result = timing(slot_history(growth=2.6))
        self.assertEqual(result["pattern_status"], "long_form_views_still_arriving")
        self.assertEqual(result["timing_test"]["compared_videos"], 0)
        self.assertEqual((result["recommended_time"], result["personalized"]), ("Any time", False))
        self.assertIn("the 7-day total is a median of 2.6", result["explanation"])
        self.assertIn("(at most 2 is allowed), so views are still arriving when the week ends", result["explanation"])
        self.assertIn("No posting time is recommended", result["explanation"])
        self.assertTrue(timing_is_current(result))
        # Without first windows to check against, the week cannot be shown to hold the views.
        blind = [{**row, "first_window_views": 0} for row in slot_history()]
        self.assertEqual(timing(blind)["pattern_status"], "long_form_views_still_arriving")

    def test_a_longer_seven_day_window_does_not_make_a_slot(self):
        # Equal 7-day totals; the 18:00 uploads have a 168-hour window and the 21:00 ones 192 hours. Per
        # covered day the 18:00 slot is 14% ahead in every stretch, which the old measure passed.
        rng = random.Random(3)
        rows = []
        for day in range(80):
            late = day % 2 == 1
            rows.append(long_upload(day, 21 if late else 18, 1000 * rng.uniform(0.97, 1.03),
                                    week_hours=192.0 if late else 168.0, per_day=True))
        result = timing(rows)
        self.assertEqual(result["pattern_status"], "no_slot_separates")
        self.assertEqual((result["recommended_time"], result["personalized"]), ("Any time", False))

    def test_the_store_gives_a_long_video_its_seven_day_total(self):
        published = datetime(2026, 12, 1, 3, 0, tzinfo=timezone.utc)
        end = reportable_window(published, 168, NOW)[1].isoformat()
        for video_format in ("long_form", "youtube_shorts"):
            fields = _week_window_fields(("v", video_format, 7000, None, end, published.isoformat()))
            self.assertGreaterEqual(fields["week_window_covered_hours"], 168.0)
            self.assertEqual(fields["week_window_outcome"], 7000.0, video_format)


def simulated_history(rng: random.Random, count: int, *, tau: float, week_keep: float = 1.0) -> list[dict]:
    """``count`` daily long uploads at uniform random hours with no hour effect, shaped by the store's own code.

    Each video's views arrive as 1 - exp(-hours / tau), so a window that covers more hours holds more of them.
    """
    rows = []
    day0 = (NOW - timedelta(days=count + 5)).astimezone(IST).date()
    for index in range(count):
        local = datetime(day0.year, day0.month, day0.day, rng.randrange(24), rng.randrange(60), tzinfo=IST)
        published = (local + timedelta(days=index)).astimezone(timezone.utc)
        pick = rng.random()
        total = (rng.lognormvariate(7.05, 0.08) if pick < 0.7 else rng.lognormvariate(5.8, 0.7) if pick < 0.9
                 else rng.lognormvariate(7.4, 0.3))
        key = (f"v{index}", "long_form")
        window = reportable_window(published, 24, NOW)
        if window is None:
            continue
        end = window[1].isoformat()
        covered = _first_window_fields((*key, 0, None, end, published.isoformat()))["first_window_covered_hours"]
        fields = _first_window_fields(
            (*key, int(round(total * (1 - math.exp(-covered / tau)))), None, end, published.isoformat()))
        week = dict(_NO_WEEK_WINDOW)
        week_window = reportable_window(published, 168, NOW)
        if week_window is not None and rng.random() < week_keep:
            week_end = week_window[1].isoformat()
            covered = _week_window_fields((*key, 0, None, week_end, published.isoformat()))["week_window_covered_hours"]
            week = _week_window_fields(
                (*key, int(round(total * (1 - math.exp(-covered / tau)))), None, week_end, published.isoformat()))
        rows.append({"video_id": key[0], "published_at": published.isoformat(), "views": int(total), **fields, **week})
    return rows


class LongFormFalsePositiveSimulation(unittest.TestCase):
    """No hour effect at all: how often is a long-form channel given a slot? (REVIEW4 A5, seeded.)"""

    def rate(self, seed: int, histories: int, count: int, **shape) -> tuple[int, dict[str, int]]:
        rng = random.Random(seed)
        named, statuses = 0, {}
        for _ in range(histories):
            result = timing(simulated_history(rng, count, **shape), video_format="long_form")
            statuses[result["pattern_status"]] = statuses.get(result["pattern_status"], 0) + 1
            named += bool(result["personalized"]) or result["recommended_time"] != "Any time"
        return named, statuses

    def test_every_seven_day_window_present(self):
        # Before: 16.7% of histories of 800 were given "9:00 AM - 12:00 PM" (views per covered day).
        named, statuses = self.rate(5, 60, 800, tau=14.0)
        self.assertLessEqual(named, 1, statuses)
        self.assertNotIn("long_form_needs_week_windows", statuses)

    def test_slow_videos_with_every_seven_day_window_present(self):
        # tau 60 hours: views are still arriving when the week ends, so the totals are not compared.
        named, statuses = self.rate(6, 30, 400, tau=60.0)
        self.assertEqual(named, 0, statuses)
        self.assertEqual(set(statuses), {"long_form_views_still_arriving"})

    def test_seven_day_windows_for_under_half_the_uploads(self):
        # Before: 22% of histories of 150 were given a slot from first-window views per covered day.
        named, statuses = self.rate(7, 60, 150, tau=14.0, week_keep=0.4)
        self.assertEqual(named, 0, statuses)
        self.assertGreaterEqual(statuses.get("long_form_needs_week_windows", 0), 55, statuses)


OLD = {
    "basis": "historical_channel_data", "personalized": True, "confidence": "MEDIUM", "recommended_day": "Wednesday",
    "recommended_time": "10:00 PM - 12:00 AM", "today_recommendation": "Use 10:00 PM - 12:00 AM Asia/Kolkata today.",
    "today_time": "10:00 PM - 12:00 AM", "timezone": "Asia/Kolkata", "sample_size": 50,
    "explanation": "Based on 50 owned videos, Wednesday 10 PM - 12 AM did best.",
    "reasoning": "Based on 50 owned videos, Wednesday 10 PM - 12 AM did best.",
    "recommended_time_utc": "16:30 - 18:30 UTC",
}


class CurrentMeansVersionAndStatusTests(unittest.TestCase):
    def assert_neutral(self, view: dict) -> None:
        self.assertIs(view["stale"], True)
        self.assertEqual(view["pattern_status"], "stale_saved_result")
        self.assertEqual((view["personalized"], view["confidence"], view["basis"]), (False, "NONE", "no_reliable_pattern"))
        self.assertEqual((view["recommended_day"], view["recommended_time"], view["today_time"],
                          view["recommended_time_utc"], view["today_recommendation"]),
                         ("Any day", "Any time", "Any time", "Any time", ""))
        self.assertIsInstance(view["saved_result"], dict)
        for word in SLOT_WORDS:
            self.assertNotIn(word, shown(view))
        self.assertFalse(timing_is_current(view))

    def test_the_current_version_without_a_known_status_is_not_current(self):
        for extra in ({}, {"pattern_status": None}, {"pattern_status": "all_good"}, {"pattern_status": ["passed"]},
                      {"pattern_status": "stale_saved_result"}):
            block = {**OLD, "rules_version": TIMING_RULES_VERSION, **extra}
            with self.subTest(extra=extra):
                self.assertFalse(timing_is_current(block))
                view = stale_timing_view(block)
                self.assert_neutral(view)
                self.assertEqual(view["saved_result"]["recommended_day"], "Wednesday")

    def test_a_slot_is_kept_only_with_the_status_passed(self):
        for status in sorted(TIMING_PATTERN_STATUSES - {"passed"}):
            block = {**OLD, "rules_version": TIMING_RULES_VERSION, "pattern_status": status, "stale": False}
            with self.subTest(status=status):
                self.assertFalse(timing_is_current(block))
                self.assert_neutral(stale_timing_view(block))
        # "passed" on the outside with a saved test that did not pass is not kept either.
        mixed = {**OLD, "rules_version": TIMING_RULES_VERSION, "pattern_status": "passed",
                 "timing_test": {"status": "no_slot_separates"}}
        self.assert_neutral(stale_timing_view(mixed))
        # "passed" without a personal answer is not a current answer.
        self.assertFalse(timing_is_current({"rules_version": TIMING_RULES_VERSION, "pattern_status": "passed"}))
        # An old version is never current, whatever it says.
        self.assert_neutral(stale_timing_view({**OLD, "pattern_status": "passed", "stale": False}))

    def test_a_real_passed_answer_and_real_refusals_stay_as_they_are(self):
        passed = timing(slot_history())
        self.assertEqual((passed["pattern_status"], passed["personalized"]), ("passed", True))
        refused = timing(slot_history(weeks=0))
        nothing = timing([])
        for answer in (passed, refused, nothing):
            self.assertTrue(timing_is_current(answer))
            self.assertIs(stale_timing_view(answer), answer)
            self.assertIn(answer["pattern_status"], TIMING_PATTERN_STATUSES)

    def test_keys_the_view_does_not_know_are_moved_and_not_shown(self):
        block = {**OLD, "best_time": "Wednesday 10 PM", "summary": "Post Wednesday 10:00 PM - 12:00 AM",
                 "timing_test": {"status": "passed", "winner_day": {"day": "Wednesday"}},
                 "audience_activity_hint": "When your viewers are online: Wednesday, 10:00 PM - 12:00 AM",
                 "personal_window": {"day": "Wednesday", "time": "10:00 PM - 12:00 AM"},
                 "timezone_source": {"day": "Wednesday"}, "next_best_window": "Wednesday, 30 Dec at 10:00 PM"}
        view = stale_timing_view(block)
        self.assert_neutral(view)
        for key in ("best_time", "summary", "personal_window", "next_best_window"):
            self.assertNotIn(key, view)
            self.assertEqual(view["saved_result"][key], block[key])
        self.assertEqual(view["timezone"], "Asia/Kolkata")
        self.assertNotIn("timezone_source", view)
        self.assertEqual(block["best_time"], "Wednesday 10 PM")

    def test_an_answer_marked_stale_by_an_earlier_build_comes_out_consistent(self):
        # Runs saved earlier today: stale true, the old pattern_status, no saved_result.
        earlier = {"recommended_day": "Any day", "recommended_time": "Any time", "confidence": "NONE",
                   "basis": "no_reliable_pattern", "personalized": False, "pattern_status": "no_slot_separates",
                   "rules_version": TIMING_RULES_VERSION, "stale": True, "stale_note": "computed with the older method",
                   "explanation": "Across 50 Shorts no slot separates.", "timing_test": {"status": "no_slot_separates"}}
        view = stale_timing_view(earlier)
        self.assert_neutral(view)
        self.assertEqual(view["saved_result"]["pattern_status"], "no_slot_separates")
        self.assertEqual(view["saved_result"]["explanation"], "Across 50 Shorts no slot separates.")
        self.assertNotIn("stale", view["saved_result"])
        # The same with a slot still in its shown fields.
        self.assert_neutral(stale_timing_view({**OLD, "stale": True, "pattern_status": "passed",
                                               "rules_version": TIMING_RULES_VERSION}))

    def test_the_view_of_a_view_is_the_same_view(self):
        view = stale_timing_view(OLD)
        again = stale_timing_view(view)
        self.assertEqual(again, view)
        self.assertNotIn("saved_result", again["saved_result"])
        self.assertEqual(again["saved_result"]["recommended_day"], "Wednesday")

    def test_odd_values_do_not_raise(self):
        for block in ({"rules_version": [TIMING_RULES_VERSION], **OLD}, {"recommended_day": 3, "personalized": 1},
                      {"rules_version": TIMING_RULES_VERSION, "pattern_status": "passed", "personalized": "true"}):
            self.assert_neutral(stale_timing_view(block))
        for value in (None, {}, [], "Wednesday", 7):
            self.assertIs(stale_timing_view(value), value)


class StoredTimingLeavesTheStoreNeutralisedTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.store = HistoryStore(str(Path(self.directory.name) / "history.db"))

    def assert_no_old_slot(self, document) -> None:
        text = json.dumps(self.without_saved(document))
        for word in SLOT_WORDS:
            self.assertNotIn(word, text)

    def without_saved(self, value):
        if isinstance(value, dict):
            return {key: self.without_saved(item) for key, item in value.items() if key != "saved_result"}
        if isinstance(value, list):
            return [self.without_saved(item) for item in value]
        return value

    def test_an_idea_with_an_old_slot_in_its_research_is_served_without_it(self):
        idea = self.store.create_content_idea({"topic": "Why octopuses have three hearts"})
        evidence = {"captured_at": "2026-12-20T10:00:00+00:00", "upload_timing": dict(OLD),
                    "personal_evidence": {"status": "insufficient_evidence"}, "research": {"upload_timing": dict(OLD)}}
        saved = self.store.save_content_idea_research(idea["id"], evidence)
        self.assert_no_old_slot(saved)
        self.assertEqual(evidence["upload_timing"]["recommended_day"], "Wednesday")

        def check(served: dict) -> None:
            places = [served["evidence"], served["latest_research"]["evidence"],
                      *(snapshot["evidence"] for snapshot in served["research_snapshots"])]
            self.assertEqual(len(places), 3)
            for place in places:
                for block in (place["upload_timing"], place["research"]["upload_timing"]):
                    self.assertEqual((block["stale"], block["personalized"], block["pattern_status"]),
                                     (True, False, "stale_saved_result"))
                    self.assertEqual((block["recommended_day"], block["recommended_time"]), ("Any day", "Any time"))
                    self.assertEqual(block["saved_result"]["recommended_day"], "Wednesday")
                self.assertEqual(place["personal_evidence"], {"status": "insufficient_evidence"})
            self.assert_no_old_slot(served)

        check(self.store.content_idea(idea["id"]))
        check(self.store.update_content_idea(idea["id"], {"status": "scripted"}))
        # The stored rows are not rewritten.
        with self.store._connect() as connection:
            stored = connection.execute("SELECT evidence_json FROM content_ideas WHERE id = ?", (idea["id"],)).fetchone()[0]
            snapshot = connection.execute("SELECT evidence_json FROM content_idea_research_snapshots").fetchone()[0]
        for text in (stored, snapshot):
            self.assertIn('"recommended_day": "Wednesday"', text)
            self.assertNotIn("stale", text)
        # A changed brief drops the idea's own evidence; the snapshot that is still listed stays neutralised.
        changed = self.store.update_content_idea(idea["id"], {"notes": "An octopus has three hearts."})
        self.assertEqual(len(changed["research_snapshots"]), 1)
        self.assertIs(changed["research_snapshots"][0]["evidence"]["upload_timing"]["stale"], True)
        self.assert_no_old_slot(changed)

    def test_a_current_note_in_an_idea_is_served_as_saved(self):
        idea = self.store.create_content_idea({"topic": "Kettle descaling"})
        current = build_upload_timing([], timezone_name="Asia/Kolkata", now=NOW)
        self.store.save_content_idea_research(idea["id"], {"upload_timing": current})
        served = self.store.content_idea(idea["id"])["evidence"]["upload_timing"]
        self.assertEqual(served, json.loads(json.dumps(current)))
        self.assertIs(served["stale"], False)

    def test_every_nested_note_in_a_saved_document_is_neutralised(self):
        package = {"upload_timing": dict(OLD), "seo": {"upload_timing": dict(OLD)},
                   "packages": [{"upload_timing": dict(OLD)}, {"title": "x"}],
                   "multilang": {"english": {"upload_timing": dict(OLD)}}}
        marked = _with_stale_timing_marked(package)
        self.assert_no_old_slot(marked)
        self.assertEqual(marked["packages"][1], {"title": "x"})
        self.assertEqual(package["seo"]["upload_timing"]["recommended_day"], "Wednesday")
        clean = {"title": "x", "packages": [{"title": "y"}], "upload_timing": build_upload_timing([], now=NOW)}
        self.assertIs(_with_stale_timing_marked(clean), clean)
