"""The posting-time plan: what past uploads show, what to test, and no claim of a best time."""

import re
from datetime import datetime, timedelta, timezone

import pytest

from win_engine.analysis.strategy_layer import build_upload_timing
from win_engine.analysis.timing_ideas import build_timing_ideas

KEYS = {"timezone", "uploads_per_day", "slots", "tested", "plan", "how_to_judge", "verdict", "evidence_videos"}
NO_PATTERN = {"personalized": False, "confidence": "NONE", "basis": "no_reliable_pattern",
              "recommended_day": "Any day", "recommended_time": "Any time", "timezone": "Asia/Kolkata"}
NAMED = {"personalized": True, "confidence": "LOW", "basis": "historical_channel_data",
         "recommended_day": "Any day", "recommended_time": "9:00 PM - 12:00 AM", "timezone": "Asia/Kolkata"}


def _profile(slots=(("Morning", "09:00"), ("Night", "22:00")), per_day=2, zone="Asia/Kolkata"):
    return {"timing": {"timezone": zone, "uploads_per_day": per_day,
                       "slots": [{"label": label, "time": time, "why": f"why {label}"} for label, time in slots]}}


def _night_videos(count=45):
    # 17:24 UTC is 22:54 in India; views run 1178..1222 with a median of 1200.
    first = datetime(2026, 10, 28, 17, 24, tzinfo=timezone.utc)
    return [{"published_at": (first - timedelta(days=i)).strftime("%Y-%m-%dT%H:%M:%SZ"),
             "views": 1200 + i - count // 2, "title": f"Short {i}"} for i in range(count)]


def _text(result):
    return " ".join([*result["plan"], *result["how_to_judge"], result["verdict"]])


def test_night_channel_gets_a_plan_that_tests_the_morning():
    result = build_timing_ideas(NO_PATTERN, profile=_profile(), videos=_night_videos())

    morning, night = result["slots"]
    assert morning == {"label": "Morning", "time_local": "09:00", "window": "08:00-09:59", "why": "why Morning",
                       "tested_videos": 0, "median_views": None, "status": "never tried"}
    assert night == {"label": "Night", "time_local": "22:00", "window": "22:00-23:59", "why": "why Night",
                     "tested_videos": 45, "median_views": 1200, "status": "tried"}
    assert result["tested"] == [{"window": "22:00-23:59", "videos": 45, "median_views": 1200,
                                 "best_title": "Short 44"}]
    assert result["evidence_videos"] == 45
    plan = " ".join(result["plan"])
    assert "09:00" in plan and "22:00" in plan and "India time" in plan
    assert "never published around 09:00 (Morning)" in plan
    assert "10 days" in plan and "at least 10 uploads" in plan


def test_no_slot_is_called_better_without_a_measured_pattern():
    result = build_timing_ideas(NO_PATTERN, profile=_profile(), videos=_night_videos())
    assert "No posting time is proven better" in result["verdict"] and "not a forecast" in result["verdict"]
    assert "%" not in _text(result)
    assert not re.search(r"\b(best time|favours|peak|optimal|recommended)\b", _text(result))


@pytest.mark.parametrize("profile", [_profile(), _profile(slots=()), _profile(slots=(("Night", "22:00"),)), {}, None])
@pytest.mark.parametrize("videos", [None, [], _night_videos(3)])
def test_shape_is_always_the_same(profile, videos):
    result = build_timing_ideas(None, profile=profile, videos=videos)
    assert set(result) == KEYS
    assert 3 <= len(result["plan"]) <= 6 and 2 <= len(result["how_to_judge"]) <= 3
    assert all(isinstance(line, str) and line.endswith(".") for line in [*result["plan"], *result["how_to_judge"]])
    assert isinstance(result["verdict"], str)


def test_channel_without_videos():
    result = build_timing_ideas(NO_PATTERN, profile=_profile(), videos=[])
    assert result["tested"] == [] and result["evidence_videos"] == 0
    assert "no measured uploads yet" in " ".join(result["plan"])
    assert [slot["status"] for slot in result["slots"]] == ["never tried", "never tried"]


def test_utc_evening_lands_in_the_next_local_day_window():
    videos = [
        {"published_at": "2026-10-28T18:29:00Z", "views": 5, "title": "23:59 India"},
        {"published_at": "2026-10-28T18:30:00Z", "views": 7, "title": "00:00 India"},
        {"published_at": "2026-10-28T20:31:00+00:00", "views": 9, "title": "02:01 India"},
        {"published_at": "2026-10-29T01:15:00+05:30", "views": 11, "title": "01:15 India"},
    ]
    result = build_timing_ideas(NO_PATTERN, profile=_profile(), videos=videos)
    assert [(row["window"], row["videos"]) for row in result["tested"]] == [
        ("00:00-01:59", 2), ("02:00-03:59", 1), ("22:00-23:59", 1)]
    assert result["tested"][0]["best_title"] == "01:15 India"


def test_timezone_with_daylight_saving():
    videos = [{"published_at": "2026-07-01T13:30:00Z", "views": 1}, {"published_at": "2026-12-01T13:30:00Z", "views": 1}]
    result = build_timing_ideas(None, profile=_profile(zone="America/New_York"), videos=videos)
    assert [row["window"] for row in result["tested"]] == ["08:00-09:59"]  # 09:30 in summer, 08:30 in winter


def test_a_named_slot_changes_only_the_verdict():
    plain = build_timing_ideas(NO_PATTERN, profile=_profile(), videos=_night_videos())
    named = build_timing_ideas(NAMED, profile=_profile(), videos=_night_videos())
    assert "favours" in named["verdict"] and "9:00 PM - 12:00 AM" in named["verdict"]
    assert {k: v for k, v in named.items() if k != "verdict"} == {k: v for k, v in plain.items() if k != "verdict"}


@pytest.mark.parametrize("claim", [{"personalized": True}, {"confidence": "MEDIUM"}, {"basis": "historical_channel_data"}])
def test_any_single_claim_field_counts_as_a_named_slot(claim):
    timing = {**NO_PATTERN, "recommended_day": "Friday", "recommended_time": "6:00 PM - 9:00 PM", **claim}
    assert "Friday, 6:00 PM - 9:00 PM" in build_timing_ideas(timing, profile=_profile())["verdict"]


def test_accepts_the_real_upload_timing_answer():
    timing = build_upload_timing([], timezone_name="Asia/Kolkata", now=datetime(2026, 12, 29, tzinfo=timezone.utc))
    result = build_timing_ideas(timing, profile={}, videos=_night_videos(2))
    assert result["timezone"] == "Asia/Kolkata"
    assert "No posting time is proven better" in result["verdict"]


def test_unreadable_times_are_skipped_and_missing_views_do_not_count_as_zero():
    videos = [
        {"published_at": "yesterday", "views": 9}, {"published_at": None, "views": 9}, {"views": 9}, None,
        {"published_at": "2026-10-28", "views": 9},  # a date without a time of day
        {"published_at": "2026-10-28T17:24:00Z", "title": "No views"},
        {"published_at": "2026-10-28T17:25:00Z", "views": 101, "title": "Known"},
        {"published_at": "2026-10-28T17:26:00Z", "views": 102, "title": "Known too"},
    ]
    result = build_timing_ideas(NO_PATTERN, profile=_profile(), videos=videos)
    assert result["evidence_videos"] == 3
    assert result["tested"] == [{"window": "22:00-23:59", "videos": 3, "median_views": 102, "best_title": "Known too"}]
    assert isinstance(result["tested"][0]["median_views"], int)


def test_window_with_no_known_views_has_no_median():
    result = build_timing_ideas(None, profile=_profile(), videos=[{"published_at": "2026-10-28T17:24:00Z", "title": "A"}])
    assert result["tested"] == [{"window": "22:00-23:59", "videos": 1, "median_views": None, "best_title": ""}]
    assert result["slots"][1]["status"] == "tried"


def test_missing_profile_keys_fall_back():
    result = build_timing_ideas({"timezone": "Asia/Kolkata"}, profile={"timing": {}}, videos=_night_videos(1))
    assert (result["timezone"], result["uploads_per_day"], result["slots"]) == ("Asia/Kolkata", 1, [])
    assert "No posting-time plan is configured" in result["plan"][0]
    assert not re.search(r"publish (one|at)", " ".join(result["plan"]).lower())
    assert build_timing_ideas(None, profile={})["timezone"] == "UTC"
    assert build_timing_ideas(None, profile=_profile(zone="Not/AZone"))["timezone"] == "UTC"


def test_slot_with_an_unreadable_time_is_left_out():
    result = build_timing_ideas(None, profile=_profile(slots=(("Broken", "late"), ("Morning", "9:00"))))
    assert [(slot["label"], slot["time_local"]) for slot in result["slots"]] == [("Morning", "09:00")]
    assert "nothing to compare it with" in " ".join(result["plan"])


@pytest.mark.parametrize("per_day, days", [(1, "20 days"), (2, "10 days"), (3, "7 days"), (4, "5 days"), (20, "1 day")])
def test_uploads_per_day_argument_overrides_the_profile(per_day, days):
    result = build_timing_ideas(NO_PATTERN, profile=_profile(per_day=2), uploads_per_day=per_day)
    assert result["uploads_per_day"] == per_day
    assert f"for {days}:" in " ".join(result["plan"])


def test_now_only_adds_from_tomorrow_and_input_order_does_not_matter():
    videos = _night_videos()
    dated = build_timing_ideas(NO_PATTERN, profile=_profile(), videos=videos, now=datetime(2026, 12, 29, 8, 0))
    plain = build_timing_ideas(NO_PATTERN, profile=_profile(), videos=list(reversed(videos)))
    assert dated["plan"][0].startswith("From tomorrow, publish")
    assert "tomorrow" not in _text(plain)
    assert {**dated, "plan": dated["plan"][1:]} == {**plain, "plan": plain["plan"][1:]}


@pytest.mark.parametrize("now", [
    datetime(2026, 12, 29, 23, 59, tzinfo=timezone.utc), datetime(2026, 12, 29, 0, 0), datetime(1999, 1, 1, 12, 0),
    datetime(2031, 6, 15, 3, 30, tzinfo=timezone(timedelta(hours=5, minutes=30))),
])
def test_what_time_now_is_never_changes_the_plan(now):
    # The live answer passes the real clock (channel_package), so the plan must not depend on its value.
    first = build_timing_ideas(NO_PATTERN, profile=_profile(), videos=_night_videos(), now=datetime(2026, 12, 29, 8, 0))
    assert build_timing_ideas(NO_PATTERN, profile=_profile(), videos=_night_videos(), now=now) == first


@pytest.mark.parametrize("slots, per_day, start", [
    ((("Night", "22:00"),), 1, "From tomorrow, publish at 22:00 (Night), India time."),
    ((("Morning", "09:00"), ("Night", "22:00")), 2,
     "From tomorrow, publish one video at each of these times every day: 09:00 (Morning) and 22:00 (Night), India time."),
    ((("Morning", "09:00"), ("Night", "22:00")), 4,
     "From tomorrow, share your 4 uploads a day evenly between 09:00 (Morning) and 22:00 (Night), India time."),
    ((("Morning", "09:00"), ("Night", "22:00")), 1,
     "From tomorrow, take turns between 09:00 (Morning) and 22:00 (Night), India time: with 1 upload a day, "
     "move on to the next time with each upload."),
])
def test_each_opening_sentence_with_and_without_the_time(slots, per_day, start):
    profile = _profile(slots=slots, per_day=per_day)
    dated = build_timing_ideas(NO_PATTERN, profile=profile, now=datetime(2026, 12, 29, 8, 0))["plan"][0]
    plain = build_timing_ideas(NO_PATTERN, profile=profile)["plan"][0]
    assert dated == start
    rest = start.removeprefix("From tomorrow, ")
    assert plain == rest[0].upper() + rest[1:]


def test_a_channel_without_planned_times_is_not_told_from_tomorrow():
    result = build_timing_ideas(NO_PATTERN, profile=_profile(slots=()), now=datetime(2026, 12, 29, 8, 0))
    assert "tomorrow" not in _text(result)
    assert result["plan"][0].startswith("No posting-time plan is configured")


def test_when_every_slot_was_used_before_the_plan_does_not_call_one_untried():
    videos = [*_night_videos(5), {"published_at": "2026-10-28T03:30:00Z", "views": 50, "title": "Morning one"}]
    plan = " ".join(build_timing_ideas(NO_PATTERN, profile=_profile(), videos=videos)["plan"])
    assert "around all of these times before" in plan and "never published" not in plan


def _uploads(hour_utc, count, views):
    return [{"published_at": f"2026-10-{day:02d}T{hour_utc:02d}:45:00Z", "views": views, "title": "T"}
            for day in range(1, count + 1)]


def _unplanned_lines(videos, profile=None):
    plan = build_timing_ideas(NO_PATTERN, profile=profile or _profile(), videos=videos)["plan"]
    assert 3 <= len(plan) <= 6
    assert not any("did best" in line for line in plan[:-1])
    return [line for line in plan if "did best" in line]


def test_a_better_window_outside_the_plan_is_pointed_out_as_the_next_test():
    # 14:45 UTC is 20:15 in India, 16:45 UTC is 22:15.
    assert _unplanned_lines([*_uploads(16, 31, 1098), *_uploads(14, 5, 1323)]) == [
        "Of the times you have used at least 3 times, 20:00-21:59 did best: typically 1,323 views over 5 uploads, "
        "against 1,098 over 31 uploads at 22:00-23:59. 5 uploads are too few to trust, "
        "so make it the next time to test once this test is finished."]


@pytest.mark.parametrize("videos", [
    [*_uploads(16, 31, 1098), *_uploads(14, 2, 5000)],  # too few uploads
    [*_uploads(16, 31, 1098), *_uploads(14, 5, 1098)],  # not higher
    [*_uploads(16, 31, 1098), *_uploads(14, 5, 900)],  # lower
    [*_uploads(14, 5, 1323)],  # no planned window was ever tried
    [*_uploads(16, 31, None), *_uploads(14, 5, 1323)],  # the planned window has no known views
    _uploads(16, 31, 1098),
])
def test_no_line_when_the_data_does_not_support_one(videos):
    assert _unplanned_lines(videos) == []


def test_unplanned_line_wording_follows_the_upload_count_and_the_number_of_slots():
    videos = [*_uploads(16, 1, 1098), *_uploads(14, 12, 1323)]
    line, = _unplanned_lines(videos)
    assert "over 1 upload at 22:00-23:59. That does not prove it is better, so" in line and "too few" not in line
    single, = _unplanned_lines(videos, _profile(slots=(("Night", "22:00"),)))
    assert single.endswith("so add it as the second time to test.")
