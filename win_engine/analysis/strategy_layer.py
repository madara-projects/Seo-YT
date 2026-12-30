from __future__ import annotations

from collections import Counter
from datetime import datetime, timedelta, timezone
from functools import lru_cache
from math import erfc, isfinite, sqrt
from typing import Any
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from win_engine.analysis.numbers import optional_number
from win_engine.analysis.source_cues import is_short_video
from win_engine.core.iso_duration import duration_seconds


def build_channel_intelligence(youtube_results: list[dict[str, Any]]) -> dict[str, Any]:
    """Summarize repeated patterns across the channels in the current result set."""

    if not youtube_results:
        return {
            "dominant_channel_size": "unknown",
            "dominant_video_length": "unknown",
            "dominant_packaging_style": "unknown",
            "summary": "Not enough YouTube results yet to infer channel-level patterns.",
        }

    size_counter: Counter[str] = Counter()
    length_counter: Counter[str] = Counter()
    packaging_counter: Counter[str] = Counter()

    for item in youtube_results:
        # A hidden subscriber count or a failed channel lookup is unknown, not
        # 0, which made every such channel "small".
        size_counter[_channel_size_bucket(optional_number(item.get("subscriber_count")))] += 1
        length_counter[_duration_bucket(item.get("duration"))] += 1
        packaging_counter[_packaging_style(str(item.get("title") or ""))] += 1

    dominant_channel_size = size_counter.most_common(1)[0][0]
    dominant_video_length = length_counter.most_common(1)[0][0]
    dominant_packaging_style = packaging_counter.most_common(1)[0][0]

    size_phrase = "channels of unknown size" if dominant_channel_size == "unknown" else f"{dominant_channel_size} channels"
    length_phrase = "videos of unknown length" if dominant_video_length == "unknown" else f"{dominant_video_length} videos"
    summary = (
        f"Most visible competitors in this topic are {size_phrase} using "
        f"{length_phrase} with a {dominant_packaging_style} packaging style."
    )

    return {
        "dominant_channel_size": dominant_channel_size,
        "dominant_video_length": dominant_video_length,
        "dominant_packaging_style": dominant_packaging_style,
        "summary": summary,
    }


# YouTube's own position on posting time, paraphrased from its Help page (the
# guidance sheet, docs/YOUTUBE_SHORTS_GUIDANCE.md section 10). Every timing
# answer carries it, so a window is never read as a promise.
YOUTUBE_PUBLISH_TIME_STATEMENT = (
    "YouTube's own guidance says publish time is not known to affect a video's long-term performance; "
    "posting when your audience is active can help early views only."
)
YOUTUBE_PUBLISH_TIME_SOURCE = "https://support.google.com/youtube/answer/141805"

# The chance test behind a personal window (slot_separation_test) and behind
# any other "these videos did better" claim (group_separation_test). The bar
# is strict on purpose: YouTube itself says publish time is not known to
# matter, so a slot is named only when chance, the channel growing and a
# changed schedule are all poor explanations, and a missed real pattern costs
# far less than a false one.
TIMING_MIN_SLOT_VIDEOS = 8
# The bar for the adjusted two-sided p at the first looks; timing_alpha halves
# it each time the history doubles. It was 0.05 at every look, and since the
# test runs again at every package that gave a slot to about one channel in
# six with no slot effect at all over its first 150 uploads (REVIEW2, M4).
TIMING_ALPHA = 0.02
TIMING_BLOCK_HOURS = 3
# Uploads are compared only inside stretches of about this many consecutive
# uploads, so a channel that grew is not read as a better slot.
TIMING_PERIOD_UPLOADS = 10
# A group must pass now and on the history as it stood this many uploads ago.
TIMING_CONFIRM_LAG = 10
# A group whose uploads sit in one part of the history (rank-sum of upload
# order, group against the rest, below this p) cannot be told from that period.
TIMING_PERIOD_ALPHA = 0.01
TIMING_TEST_METHOD = "period_stratified_rank_sum_two_sided_bonferroni_confirmed_at_two_looks"
# Saved with every timing answer; timing_is_current reads it back.
TIMING_RULES_VERSION = "timing-v2-2026-12"
TIMING_STALE_NOTE = "computed with the older method"
# What the repeated looks add up to, measured by simulation (the tables are in
# tests/test_v3r2_timing_simulations.py): channels with no slot effect that
# were given any slot at any look. 0.7% to 1.4% by 150 uploads over 1,000
# channels a schedule, 0.7% to 2.0% by 600 over 200 to 600.
TIMING_LIFETIME_NOTE = (
    "The test runs again after every upload, so its bar halves each time the history doubles. In simulated "
    "channels with no slot effect at all, about 1 in 100 was given a slot at any point in its first 150 uploads "
    "and about 2 in 100 in its first 600."
)
# A first measured window is 24 to 48 hours long depending on the hour of
# upload. Shorts are compared on its total only when the channel's own 7-day
# totals show the views have nearly all arrived by then: the median 7-day
# total of the uploads that have both is at most this many times the first
# window's.
TIMING_FIRST_WINDOW_MAX_GROWTH = 1.10
# With this many values or fewer the rank-sum p-value is exact.
RANK_SUM_EXACT_MAX_TOTAL = 40
# Above that size, ties that remove at least this share of the rank variance
# (roughly: fewer than ten distinct values) are broken against the group.
RANK_SUM_HEAVY_TIES = 0.005
_SHORT_FORMAT_KEYS = frozenset({"youtube_shorts", "quote"})
# Long videos keep gaining views for days, so a first window (24 to 48 hours
# by upload hour) and views per covered day (a 7-day window covers 168 to 192
# hours) both favour some upload hours with no hour effect at all: in
# simulated long-form channels a slot was named in 4% of histories of 400 and
# 17% of 800 on 7-day views per covered day, and in 22% of 150 on the first
# window (REVIEW4, A5). Long videos are therefore compared on 7-day totals
# only, and only when the channel's own numbers show the week holds nearly
# all the views: the median 7-day total of the compared uploads is at most
# this many times their first window's. Above it views are still arriving at
# the end of the week, and the hours with the longer 7-day window would win.
TIMING_LONG_WEEK_MAX_GROWTH = 2.0
# Every status build_upload_timing can save. A saved answer is current only
# with one of these (timing_is_current), and names a slot only with "passed".
TIMING_PATTERN_STATUSES = frozenset({
    "passed", "no_history", "history_not_applicable", "coverage_unknown", "first_window_depends_on_upload_hour",
    "long_form_needs_week_windows", "long_form_views_still_arriving", "not_enough_history", "no_slot_separates",
    "not_yet_confirmed", "slot_confounded_with_period",
})
# The fields of a timing answer that say nothing about a slot: a neutralised
# answer keeps these and moves everything else under ``saved_result``.
_TIMING_NEUTRAL_KEYS = frozenset({
    "timezone", "today_timezone", "timezone_source", "calculated_for_date", "target_region", "rules_version",
    "owned_history_applicable", "youtube_statement", "youtube_statement_source",
})
ANY_DAY, ANY_TIME = "Any day", "Any time"


def build_upload_timing(
    youtube_results: list[dict[str, Any]],
    region: str = "global",
    *,
    channel_analytics: dict[str, Any] | None = None,
    historical_videos: list[dict[str, Any]] | None = None,
    video_format: str = "",
    strategy: str = "balanced",
    timezone_name: str | None = None,
    now: datetime | None = None,
    short_form: bool | None = None,
    owned_history_applicable: bool = True,
) -> dict[str, Any]:
    """Say what this channel's own uploads show about posting time, and nothing more.

    A personal window is given only when the channel's measured history
    separates one time slot from the rest beyond chance, twice
    (slot_separation_test). Otherwise the answer is
    ``basis = "no_reliable_pattern"``: no slot is recommended, YouTube's own
    statement is given with its source, and the hours the channel's viewers
    are online are offered as exactly that. The old fixed windows ("Shorts:
    Thursday 6-8 PM") had no source and are gone.

    ``short_form`` is the caller's Short decision; without one the format
    decides. Shorts are compared only with Shorts and long videos with long
    videos. ``owned_history_applicable=False`` means the video is for a channel
    other than the connected one, so neither that channel's history nor its
    audience activity nor its timezone is used. ``region`` and ``strategy`` are
    labels only: neither changes the answer.
    """

    analytics = channel_analytics if owned_history_applicable else None
    zone_name, zone, timezone_source = _resolve_timezone(timezone_name, analytics)
    local_now = _aware_now(now).astimezone(zone)
    if short_form is None:
        short_form = is_short_video("", {"video_format": video_format})
    kind = "Shorts" if short_form else "long-form videos"

    if owned_history_applicable:
        test = slot_separation_test(historical_videos or [], zone, short_form=bool(short_form))
    else:
        test = _empty_test("history_not_applicable")
    audience = _reliable_audience_window(analytics)
    hint = _audience_hint(audience, zone_name)

    passed = test["status"] == "passed"
    day: str | None = None
    hours: tuple[int, int] | None = None
    if passed:
        # Only what was itself tested is named: one slot, or a day and an hour
        # block together when the uploads in both passed as a group of their own.
        day = (test["winner_day"] or {}).get("day")
        block = test["winner_hours"]
        hours = (block["start_hour"], block["end_hour"]) if block else None
        # Never more than MEDIUM: this is an association in past uploads.
        confidence = "MEDIUM" if test["winner"]["adjusted_p_value"] < test["alpha"] / 10 else "LOW"
        basis = "historical_channel_data"
        explanation = _passed_explanation(test, kind)
    else:
        # No slot is recommended, so none is put in the recommended fields:
        # when the viewers are online travels in its own keys, as a fact about
        # the audience and never as a claim about the video's results.
        confidence = "NONE"
        basis = "no_reliable_pattern"
        explanation = _no_pattern_explanation(test, kind)
    explanation += f" {YOUTUBE_PUBLISH_TIME_STATEMENT} (Source: {YOUTUBE_PUBLISH_TIME_SOURCE})"
    if hint:
        explanation += f" {hint['note']}"
    if timezone_source == "fallback_utc":
        explanation += " Channel or application timezone could not be resolved, so this result uses an explicit UTC fallback."

    recommended_day = day or ANY_DAY
    recommended_time = _format_hour_window(*hours) if hours else ANY_TIME
    today_recommendation = _today_recommendation(
        passed=passed, day=day, hours=hours, local_now=local_now, zone_name=zone_name,
    )
    result = {
        "recommended_day": recommended_day,
        "recommended_time": recommended_time,
        "timezone": zone_name,
        "confidence": confidence,
        "basis": basis,
        "today_recommendation": today_recommendation,
        "today_time": recommended_time,
        "today_timezone": zone_name,
        "explanation": explanation,
        # The measured videos whose posting times were compared.
        "sample_size": test["compared_videos"],
        "personalized": passed,
        "timezone_source": timezone_source,
        "calculated_for_date": local_now.date().isoformat(),
        # Backward-compatible display fields used by existing history exports.
        "recommended_time_utc": _window_in_utc(local_now, day, hours, zone) if hours else ANY_TIME,
        "recommended_time_ist": f"{recommended_time} {zone_name}",
        "target_region": region.upper() if region else "GLOBAL",
        "reasoning": explanation,
        # Why there is or is not a personal window, and the test behind it.
        "pattern_status": test["status"],
        "timing_test": test,
        # The rules this answer was computed with; an answer saved under other
        # rules is stale (timing_is_current).
        "rules_version": TIMING_RULES_VERSION,
        "stale": False,
        "owned_history_applicable": bool(owned_history_applicable),
        # When the channel's viewers are online: a hint for early views only.
        # The sentence, and the same facts as fields; both None without data.
        "audience_activity_hint": hint["note"] if hint else None,
        "audience_activity_window": hint,
        "youtube_statement": YOUTUBE_PUBLISH_TIME_STATEMENT,
        "youtube_statement_source": YOUTUBE_PUBLISH_TIME_SOURCE,
    }
    public_window = _publication_window(youtube_results, zone)
    result["public_publication_observation"] = (
        {
            "day": public_window[0],
            "time": _format_hour_window(public_window[1], public_window[2]),
            "sample_size": public_window[3],
            "recommendation_evidence": False,
            "note": "Descriptive competitor publication pattern only; it is not used to recommend upload timing.",
        }
        if public_window and public_window[3] >= 5 else None
    )
    return result


def _claims_slot(upload_timing: dict[str, Any]) -> bool:
    """Whether a timing answer's shown fields name a slot, a confidence or a personal basis."""
    return (
        bool(upload_timing.get("personalized"))
        or str(upload_timing.get("basis") or "no_reliable_pattern") != "no_reliable_pattern"
        or str(upload_timing.get("confidence") or "NONE").upper() != "NONE"
        or str(upload_timing.get("recommended_day") or ANY_DAY) != ANY_DAY
        or str(upload_timing.get("recommended_time") or ANY_TIME) != ANY_TIME
        or str(upload_timing.get("today_time") or ANY_TIME) != ANY_TIME
        or str(upload_timing.get("recommended_time_utc") or ANY_TIME) != ANY_TIME
        or bool(str(upload_timing.get("today_recommendation") or "").strip())
    )


def timing_is_current(upload_timing: dict[str, Any] | None) -> bool:
    """Whether a timing answer was computed with the rules this build uses and may be shown as it is.

    A saved answer from an older build carries no ``rules_version`` (or another
    one). Its slot, if it names one, came from a test that a growing channel, a
    changed schedule or repeated looks could pass with no slot effect at all,
    so it must not be shown as a recommendation (stale_timing_view).

    The version alone is not enough: the answer must also carry a
    ``pattern_status`` this build writes, must not already be marked stale,
    and may name a slot, a confidence or a personal basis only when that
    status is ``passed`` and its saved test (when it has one) passed too.
    """

    if not isinstance(upload_timing, dict) or upload_timing.get("rules_version") != TIMING_RULES_VERSION:
        return False
    status = upload_timing.get("pattern_status")
    if not isinstance(status, str) or status not in TIMING_PATTERN_STATUSES or upload_timing.get("stale"):
        return False
    test = upload_timing.get("timing_test")
    if isinstance(test, dict) and test.get("status") != status:
        return False
    if status == "passed":
        return upload_timing.get("personalized") is True
    return not _claims_slot(upload_timing)


def stale_timing_view(upload_timing: Any) -> Any:
    """A saved timing answer as it may be shown today.

    A current answer (timing_is_current), an empty one and anything that is
    not an answer come back unchanged. Every other answer is neutralised: it
    is marked ``stale: true`` with the note "computed with the older method",
    its ``pattern_status`` becomes ``stale_saved_result``, the fields a reader
    shows say "no posting time is recommended", and everything it held (the
    slot, the confidence, the test, the explanation, any other key) is kept
    only under ``saved_result``. So an old "Wednesday 10 PM, MEDIUM" is a
    record and never advice, whatever keys it was written with. An answer an
    earlier build already marked stale comes out in the same shape.
    """

    if not isinstance(upload_timing, dict) or not upload_timing or timing_is_current(upload_timing):
        return upload_timing
    earlier = upload_timing.get("saved_result")
    if upload_timing.get("pattern_status") == "stale_saved_result" and isinstance(earlier, dict):
        # Already a neutralised view: its record is the one it carries.
        saved = dict(earlier)
    else:
        saved = {key: value for key, value in upload_timing.items()
                 if key not in {"saved_result", "stale", "stale_note"}}
    zone_name = str(upload_timing.get("timezone") or upload_timing.get("today_timezone") or "").strip()
    explanation = (
        "This saved posting-time note was computed with the older method, which could name a slot that chance, "
        "a growing channel or a changed upload schedule explains. It is kept as a record only. "
        f"No posting time is recommended from it. {YOUTUBE_PUBLISH_TIME_STATEMENT} "
        f"(Source: {YOUTUBE_PUBLISH_TIME_SOURCE})"
    )
    view = {key: value for key, value in upload_timing.items()
            if key in _TIMING_NEUTRAL_KEYS and isinstance(value, (str, bool, int, float, type(None)))}
    view.update({
        "stale": True,
        "stale_note": TIMING_STALE_NOTE,
        "saved_result": saved,
        "basis": "no_reliable_pattern",
        "personalized": False,
        "confidence": "NONE",
        "recommended_day": ANY_DAY,
        "recommended_time": ANY_TIME,
        "today_recommendation": "",
        "today_time": ANY_TIME,
        "recommended_time_utc": ANY_TIME,
        "recommended_time_ist": f"{ANY_TIME} {zone_name}".strip(),
        "pattern_status": "stale_saved_result",
        "sample_size": 0,
        "timing_test": None,
        "audience_activity_hint": None,
        "audience_activity_window": None,
        "public_publication_observation": None,
        "explanation": explanation,
        "reasoning": explanation,
        "youtube_statement": YOUTUBE_PUBLISH_TIME_STATEMENT,
        "youtube_statement_source": YOUTUBE_PUBLISH_TIME_SOURCE,
    })
    return view


def slot_separation_test(
    videos: list[dict[str, Any]], zone: ZoneInfo, *, short_form: bool,
) -> dict[str, Any]:
    """Whether any posting slot's videos did better than the rest by more than chance.

    The rule, chosen to be hard to fool rather than quick to answer:

    * Outcome: each video's views in the 7 days after publication
      (``week_window_outcome``) when at least half the comparable videos have
      that window, otherwise in its first window (``first_window_outcome``,
      24 to 48 hours depending on the upload hour). ``outcome_window`` says
      which. A first window's length is set by the hour of upload, so views
      that keep arriving after hour 24 favour the hours with the longer
      window: with slow-burning Shorts and no hour effect at all, half of
      simulated channels were given a slot (REVIEW2). The 7-day window covers
      168 to 192 hours and a Short's views have nearly all arrived by then.
      Shorts are therefore compared on first-window totals only when the
      channel's own data show its views arrive within that window: at least
      TIMING_MIN_SLOT_VIDEOS uploads have both windows and their median 7-day
      total is within TIMING_FIRST_WINDOW_MAX_GROWTH of the first window's.
      Otherwise the status is ``first_window_depends_on_upload_hour`` and
      nothing is compared until the 7-day windows exist. A row without the
      outcome is not compared, and when most measured rows lack it nothing is.
    * Long videos are compared on 7-day totals only: never on a first window
      and never on views per covered day. Fewer completed 7-day windows than
      half the measured uploads (or than 2 x TIMING_MIN_SLOT_VIDEOS) gives
      ``long_form_needs_week_windows``; a median 7-day total above
      TIMING_LONG_WEEK_MAX_GROWTH times the first window's, or no first
      windows to check it against, gives ``long_form_views_still_arriving``.
      Nothing is compared in either case.
    * Slots: the creator's local clock in three-hour blocks, and the seven
      weekdays. A slot is tested only with TIMING_MIN_SLOT_VIDEOS videos in it
      and as many outside it.
    * The rest is group_separation_test: uploads are ranked only against
      the other uploads of their own stretch of about ten, every p-value is
      multiplied by the number of slots tested, a slot used mostly in one
      part of the history is refused, the bar tightens as the history grows,
      and a slot passes only when it passes now and on the history as it
      stood ten uploads ago.
    * One slot is named: the passing slot with the lowest adjusted p. A day
      and an hour block are named together only when the uploads that are in
      both number at least TIMING_MIN_SLOT_VIDEOS and pass as a group of their
      own. A weekday winner and an hour winner were once simply joined, which
      could name a day-and-hour that held no upload at all.

    This finds an association in past uploads. It cannot show that the hour
    caused the views: topics differ between slots too.
    """

    measured: list[dict[str, Any]] = []
    other_format = 0
    for item in videos:
        if not isinstance(item, dict) or item.get("first_window_views") is None:
            continue
        published = _parse_datetime(item.get("published_at"))
        if published is None:
            continue
        # A Short is compared only with Shorts; a video whose format is not
        # known belongs to neither group.
        row_format = str(item.get("format") or "").strip()
        if row_format in {"", "unknown"} or (row_format in _SHORT_FORMAT_KEYS) != short_form:
            other_format += 1
            continue
        measured.append({"published": published, "local": published.astimezone(zone),
                         "outcome": item.get("first_window_outcome"), "week": item.get("week_window_outcome"),
                         "measure": item.get("first_window_measure"),
                         "first_views": item.get("first_window_views"), "week_views": item.get("week_window_views")})
    first_rows = [row for row in measured if _is_number(row["outcome"])]
    week_rows = [row for row in measured if _is_number(row["week"])]
    # The 7-day window once at least half the comparable uploads have it: a
    # channel that uploads daily crosses that line once, about two weeks in,
    # and does not flip back, so the choice of window is not one more look.
    use_week = bool(week_rows) and len(week_rows) * 2 >= len(first_rows)
    if not short_form:
        # Long videos: 7-day totals or nothing. Never the first window and
        # never views per covered day (TIMING_LONG_WEEK_MAX_GROWTH).
        week_rows = [row for row in week_rows if _is_number(row["week_views"])]
        use_week = True
    rows = week_rows if use_week else first_rows
    result = _empty_test("no_history")
    result.update({
        "measured_videos": len(measured),
        "compared_videos": len(rows),
        "not_compared_videos": len(measured) - len(rows),
        "other_format_videos": other_format,
        "measure": (next((str(row["measure"]) for row in rows if row["measure"]), None) if short_form
                    else "window_total_views"),
        "outcome_window": "7d" if use_week else "24h",
    })
    if not measured:
        return result
    if not short_form and len(measured) >= 2 * TIMING_MIN_SLOT_VIDEOS:
        needed = max(2 * TIMING_MIN_SLOT_VIDEOS, (len(measured) + 1) // 2)
        growth = [float(row["week_views"]) / float(row["first_views"]) for row in rows
                  if _is_number(row["first_views"]) and row["first_views"] > 0]
        middle = _median(growth)
        result["week_windows"] = {
            "videos_with_week_window": len(rows), "needed": needed,
            "median_seven_day_over_first_window": None if middle is None else round(middle, 3),
            "maximum": TIMING_LONG_WEEK_MAX_GROWTH,
        }
        refused = {"compared_videos": 0, "not_compared_videos": len(measured)}
        if len(rows) < needed:
            return {**result, **refused, "status": "long_form_needs_week_windows"}
        if len(growth) * 2 < len(rows) or middle is None or middle > TIMING_LONG_WEEK_MAX_GROWTH:
            return {**result, **refused, "status": "long_form_views_still_arriving"}
    if short_form and len(first_rows) * 2 < len(measured):
        # Most windows have no usable coverage: ranking the few that do would
        # present a hand-picked minority as the channel's history.
        return {**result, "status": "coverage_unknown", "compared_videos": 0,
                "not_compared_videos": len(measured) - len(first_rows), "outcome_window": "24h"}

    if not use_week and result["measure"] == "window_total_views" and len(rows) >= 2 * TIMING_MIN_SLOT_VIDEOS:
        # First-window totals of Shorts: usable only if this channel's views
        # are known to arrive inside the first window.
        growth = [float(row["week_views"]) / float(row["first_views"]) for row in measured
                  if _is_number(row["week"]) and _is_number(row["week_views"]) and _is_number(row["first_views"])
                  and row["first_views"] > 0]
        middle = _median(growth)
        result["first_window_growth"] = {
            "videos_with_both_windows": len(growth),
            "median_seven_day_over_first_window": None if middle is None else round(middle, 3),
            "maximum": TIMING_FIRST_WINDOW_MAX_GROWTH,
        }
        if len(growth) < TIMING_MIN_SLOT_VIDEOS or middle is None or middle > TIMING_FIRST_WINDOW_MAX_GROWTH:
            return {**result, "status": "first_window_depends_on_upload_hour"}

    rows.sort(key=lambda row: row["published"])
    if short_form:
        outcomes = [float(row["week"] if use_week else row["outcome"]) for row in rows]
    else:
        outcomes = [float(row["week_views"]) for row in rows]
    labels = [{"hours": row["local"].hour // TIMING_BLOCK_HOURS, "day": row["local"].strftime("%A")} for row in rows]
    found = group_separation_test(outcomes, labels)
    candidates = [_slot_candidate(item) for item in found["candidates"]]
    result.update({"slots_tested": found["groups_tested"], "candidates": candidates,
                   "alpha": found["alpha"], "earlier_look": found["earlier_look"]})
    if found["status"] == "not_enough_history":
        return {**result, "status": "not_enough_history"}

    def best(family: str) -> dict[str, Any] | None:
        passing = [item for item in candidates if item["family"] == family and item["passes"]]
        return min(passing, key=lambda item: (item["adjusted_p_value"], -item["z_score"])) if passing else None

    best_hours, best_day = best("hours"), best("day")
    result["status"] = {
        "passed": "passed", "not_yet_confirmed": "not_yet_confirmed",
        "confounded_with_period": "slot_confounded_with_period",
    }.get(found["status"], "no_slot_separates")
    if not (best_hours or best_day):
        return result
    if best_hours and best_day:
        # Both a weekday and an hour block passed. Together they are a third
        # slot, which is named only if its own uploads pass.
        joined = _joined_cell(outcomes, labels, best_day, best_hours, found["groups_tested"], found["alpha"])
        result["joined_cell"] = joined
        if joined["passes"]:
            result.update({"winner_hours": best_hours, "winner_day": best_day, "winner": joined})
            return result
    single = min((item for item in (best_hours, best_day) if item),
                 key=lambda item: (item["adjusted_p_value"], -item["z_score"]))
    result.update({
        "winner": single,
        "winner_hours": single if single["family"] == "hours" else None,
        "winner_day": single if single["family"] == "day" else None,
        # Passed too, on their own, and are not part of what is named.
        "also_passed": [item for item in candidates if item["passes"] and item is not single],
    })
    return result


def _slot_candidate(item: dict[str, Any]) -> dict[str, Any]:
    """A group_separation_test candidate with the slot's own fields (hours or weekday)."""
    candidate = {key: value for key, value in item.items() if key != "value"}
    if item["family"] == "hours":
        start = int(item["value"]) * TIMING_BLOCK_HOURS
        candidate.update({"start_hour": start, "end_hour": start + TIMING_BLOCK_HOURS,
                          "slot": _format_hour_window(start, start + TIMING_BLOCK_HOURS)})
    else:
        candidate.update({"day": str(item["value"]), "slot": str(item["value"])})
    return candidate


def _joined_cell(
    outcomes: list[float], labels: list[dict[str, Any]], day: dict[str, Any], hours: dict[str, Any], tested: int,
    alpha: float,
) -> dict[str, Any]:
    """The uploads that are in both the passing weekday and the passing hour block, tested as their own slot."""
    block = hours["start_hour"] // TIMING_BLOCK_HOURS
    members = [index for index, label in enumerate(labels) if label["day"] == day["day"] and label["hours"] == block]
    cell: dict[str, Any] = {
        "family": "day_and_hours", "day": day["day"], "start_hour": hours["start_hour"], "end_hour": hours["end_hour"],
        "slot": f"{day['day']}, {hours['slot']}", "videos": len(members), "other_videos": len(outcomes) - len(members),
        "tested": False, "passes": False,
    }
    if min(cell["videos"], cell["other_videos"]) < TIMING_MIN_SLOT_VIDEOS:
        return cell
    # One more comparison than the slots already tested.
    look = _Look(outcomes)
    cell.update(look.candidate(members, list(range(len(outcomes))), tested + 1, alpha))
    cell["tested"] = True
    cell["passes"] = bool(cell.pop("passes_this_look"))
    return cell


def timing_alpha(videos: int) -> float:
    """The bar for the adjusted p in a history of this many compared uploads.

    TIMING_ALPHA up to 31 uploads, and half as much each time the history
    doubles: 1% from 32 uploads, 0.5% from 64, 0.25% from 128, 0.125% from
    256. The test is run again after every upload, and with a fixed bar the
    share of no-effect channels that are ever given a slot keeps climbing for
    as long as the channel uploads (a fixed 1% bar with the second look gave
    7% by 600 uploads). Halving it at each doubling makes the chances spent
    over a channel's whole life add up to a small number however long it
    runs; the simulations are in the tests. A real effect is not lost by
    this, only found a little later: its lead over chance grows with every
    upload, the bar's height only with their logarithm.
    """
    bar, size = TIMING_ALPHA, 4 * TIMING_MIN_SLOT_VIDEOS
    while videos >= size:
        bar, size = bar / 2, size * 2
    return bar


def group_separation_test(
    outcomes: list[float],
    labels: list[dict[str, Any]],
    *,
    minimum: int = TIMING_MIN_SLOT_VIDEOS,
    alpha: float | None = None,
    confirm_lag: int = TIMING_CONFIRM_LAG,
) -> dict[str, Any]:
    """Whether the uploads that share a stated label did better than the others by more than chance.

    ``outcomes`` are the uploads' results in upload order, oldest first, and
    ``labels[i]`` gives upload i's value in each label family ({"hours": 7,
    "day": "Friday"}); None means unknown. A group is one value of one family,
    compared with the family's other uploads whose value is known.

    * Like with like: the history is cut into stretches of about
      TIMING_PERIOD_UPLOADS consecutive uploads and each upload is ranked only
      among the uploads of its own stretch. A channel that grew, had a good
      month, or changed its schedule half-way therefore hands nothing to the
      group it happened to use then: a stretch in which the group is absent,
      or is everything, says nothing either way.
    * Test: the group's ranks inside the stretches against what chance gives
      (a rank-sum test stratified by stretch, van Elteren's). Ranks, because
      views are heavy-tailed and one viral video must not carry a group; and
      a rank test holds whatever the spread of views is. Tied values are
      counted against the group. No random numbers, so the same history
      always gives one answer.
    * Many groups: each two-sided p-value is multiplied by the number of
      groups tested (Bonferroni). A group separates at an adjusted p below the
      bar with its uploads ranking higher than the rest.
    * Period: a group is ``confounded_with_period`` and cannot pass when
      fewer than ``minimum`` of its uploads, or of the others, sit in
      stretches that hold both, or when its uploads sit in one part of the
      history (rank-sum of upload order below TIMING_PERIOD_ALPHA): the group
      and the period cannot be told apart.
    * Repeated looks: histories are looked at after every upload. The bar is
      ``timing_alpha`` of the history's size (``alpha`` fixes it instead), and
      the test is run again on the history without its newest ``confirm_lag``
      uploads, at that size's bar. A group passes only when it separates at
      both looks: a lead that shows at one look and was not there ten uploads
      earlier is what chance does.

    Status: "passed", "not_yet_confirmed" (separates now, did not ten uploads
    ago), "confounded_with_period" (the only groups that separate, or all the
    groups there are, cannot be told from a period), "no_group_separates", or
    "not_enough_history" (no group has ``minimum`` uploads inside and outside).

    A pass is an association in past uploads. It does not show the label
    caused the views, and it is not a forecast.
    """

    size = min(len(outcomes), len(labels))
    outcomes, labels = list(outcomes[:size]), list(labels[:size])
    bar = timing_alpha(size) if alpha is None else alpha
    now = _look_candidates(outcomes, labels, minimum, bar)
    earlier_size = size - confirm_lag
    earlier = (
        _look_candidates(outcomes[:earlier_size], labels[:earlier_size], minimum,
                         timing_alpha(earlier_size) if alpha is None else alpha, describe=False)
        if earlier_size >= 2 * minimum else {}
    )
    for key, candidate in now.items():
        before = earlier.get(key)
        candidate["passed_earlier_look"] = bool(before and before["passes_this_look"])
        candidate["passes"] = bool(candidate["passes_this_look"] and candidate["passed_earlier_look"])
    candidates = list(now.values())
    if not candidates:
        status = "not_enough_history"
    elif any(item["passes"] for item in candidates):
        status = "passed"
    elif any(item["passes_this_look"] for item in candidates):
        status = "not_yet_confirmed"
    elif (any(item["separates"] for item in candidates)
          or all(item["confounded_with_period"] for item in candidates)):
        # A group that separates and is not passing this look is confounded.
        status = "confounded_with_period"
    else:
        status = "no_group_separates"
    return {
        "status": status,
        "alpha": bar,
        "groups_tested": len(candidates),
        "candidates": candidates,
        "earlier_look": {
            "confirm_lag_uploads": confirm_lag,
            "videos": max(0, earlier_size),
            "groups_tested": len(earlier),
        },
    }


def upload_stretches(count: int, size: int = TIMING_PERIOD_UPLOADS) -> list[range]:
    """``count`` uploads in order, cut into consecutive stretches of about ``size`` (never fewer).

    As many stretches as whole ``size``s fit, the remainder spread over them:
    16 uploads are one stretch, 26 are two of 13, 46 are four of 11 or 12.
    """
    stretches = max(1, count // size)
    base, extra = divmod(count, stretches)
    cuts, start = [], 0
    for index in range(stretches):
        length = base + (1 if index < extra else 0)
        cuts.append(range(start, start + length))
        start += length
    return cuts


class _Ranked:
    """Values ranked once, so each group's rank-sum is a sum over its members."""

    __slots__ = ("size", "rank2", "ties", "tie_term")

    def __init__(self, values: list[float]) -> None:
        order = sorted(range(len(values)), key=values.__getitem__)
        self.size = len(values)
        # Twice the mid-rank, so tied values keep whole numbers.
        self.rank2 = [0] * self.size
        # The positions of each run of equal values.
        self.ties: list[list[int]] = []
        self.tie_term = 0
        start = 0
        while start < self.size:
            end = start
            while end + 1 < self.size and values[order[end + 1]] == values[order[start]]:
                end += 1
            for position in range(start, end + 1):
                self.rank2[order[position]] = start + end + 2
            if end > start:
                tied = end - start + 1
                self.ties.append(order[start:end + 1])
                self.tie_term += tied ** 3 - tied
            start = end + 1


def _rank_sum(ranked: _Ranked, members: list[int]) -> tuple[float, float, str]:
    """(two-sided p, z, method) for the values at ``members`` against the other ranked values."""
    size, total = len(members), ranked.size
    other = total - size
    if not size or not other:
        return 1.0, 0.0, "nothing_to_compare"
    variance = size * other / 12 * ((total + 1) - ranked.tie_term / (total * (total - 1)))
    if variance <= 0:
        return 1.0, 0.0, "all_values_equal"
    rank2_sum = sum(ranked.rank2[index] for index in members)
    # Twice (U - its mean): whole numbers, positive when the group ranks higher.
    distance2 = rank2_sum - size * (size + 1) - size * other
    corrected = max(0.0, abs(distance2) / 2 - 0.5)
    z_score = (corrected if distance2 >= 0 else -corrected) / sqrt(variance)
    cross_ties = 0
    if ranked.ties:
        inside = set(members)
        for run in ranked.ties:
            held = sum(1 for index in run if index in inside)
            cross_ties += held * (len(run) - held)
    if total <= RANK_SUM_EXACT_MAX_TOTAL:
        if not ranked.ties:
            return _exact_p(size, other, abs(distance2)), z_score, "exact"
        return _exact_tied_p(ranked.rank2, rank2_sum, size), z_score, "exact_with_ties"
    if cross_ties and ranked.tie_term / (total ** 3 - total) >= RANK_SUM_HEAVY_TIES:
        # Few distinct values in a larger sample: the normal curve is too kind
        # here, so every tie between the two sides is counted against the
        # group. Never smaller than the p-value of any way of breaking the ties.
        nearest = max(0.0, abs(distance2) / 2 - cross_ties / 2 - 0.5)
        return (
            min(1.0, erfc(nearest / sqrt(size * other * (total + 1) / 12) / sqrt(2))), z_score,
            "normal_approximation_ties_against_the_group",
        )
    return min(1.0, erfc(abs(z_score) / sqrt(2))), z_score, "normal_approximation"


@lru_cache(maxsize=512)
def _u_tail_counts(smaller: int, larger: int) -> tuple[tuple[int, ...], int]:
    """Running counts of the Mann-Whitney U values 0..smaller*larger, and how many arrangements there are.

    Entry u is the number of ways the smaller side's values can be placed
    among the others with a U of at most u, when no two values are equal: the
    coefficients of the Gaussian binomial, built by multiplying by
    (1 - q^(larger + i)) and dividing by (1 - q^i) for i = 1..smaller.
    """
    top = smaller * larger
    counts = [0] * (top + 1)
    counts[0] = 1
    for step in range(1, smaller + 1):
        shift = larger + step
        for degree in range(top, shift - 1, -1):
            counts[degree] -= counts[degree - shift]
        for degree in range(step, top + 1):
            counts[degree] += counts[degree - step]
    running, cumulative = 0, []
    for count in counts:
        running += count
        cumulative.append(running)
    return tuple(cumulative), running


def _exact_p(size: int, other: int, distance2: int) -> float:
    """Exact two-sided p for a U that is ``distance2 / 2`` from its mean, with no ties."""
    if distance2 <= 0:
        return 1.0
    cumulative, arrangements = _u_tail_counts(min(size, other), max(size, other))
    # U is symmetric about its mean, so both tails hold the same count.
    low = (size * other - distance2) // 2
    return min(1.0, 2 * cumulative[low] / arrangements) if low >= 0 else 0.0


def _exact_tied_p(rank2: list[int], rank2_sum: int, size: int) -> float:
    """Exact two-sided permutation p when values are tied: every way to pick ``size`` of the mid-ranks."""
    total = len(rank2)
    if size * 2 > total:
        # The other side's rank-sum is as far from its mean; fewer picks to count.
        size, rank2_sum = total - size, sum(rank2) - rank2_sum
    ways: list[dict[int, int]] = [{} for _ in range(size + 1)]
    ways[0][0] = 1
    for seen, rank in enumerate(rank2):
        for picked in range(min(size - 1, seen), -1, -1):
            target = ways[picked + 1]
            for total_rank, count in ways[picked].items():
                target[total_rank + rank] = target.get(total_rank + rank, 0) + count
    mean2 = size * (total + 1)
    distance = abs(rank2_sum - mean2)
    arrangements = sum(ways[size].values())
    as_far = sum(count for total_rank, count in ways[size].items() if abs(total_rank - mean2) >= distance)
    return min(1.0, as_far / arrangements)


class _Look:
    """One look at a history: its uploads ranked inside their own stretches, once per pool."""

    def __init__(self, outcomes: list[float], minimum: int = TIMING_MIN_SLOT_VIDEOS) -> None:
        self.outcomes = outcomes
        self.minimum = minimum
        self._pools: dict[tuple[int, ...], dict[str, Any]] = {}

    def _pool(self, pool: list[int]) -> dict[str, Any]:
        key = tuple(pool)
        if key not in self._pools:
            stretches = []
            place: dict[int, tuple[int, int]] = {}
            relative: dict[int, float] = {}
            for number, cut in enumerate(upload_stretches(len(pool))):
                members = [pool[position] for position in cut]
                values = [self.outcomes[index] for index in members]
                middle = _median(values) or 0.0
                for position, index in enumerate(members):
                    place[index] = (number, position)
                    # Against its own stretch: 1.3 is 30% over that stretch's median.
                    relative[index] = (max(0.0, self.outcomes[index]) + 1.0) / (max(0.0, middle) + 1.0)
                stretches.append(_Ranked(values))
            self._pools[key] = {
                "stretches": stretches, "place": place, "relative": relative,
                "order": _Ranked([float(n) for n in range(len(pool))]),
                "position": {index: position for position, index in enumerate(pool)},
            }
        return self._pools[key]

    def candidate(
        self, members: list[int], pool: list[int], multiplier: int, alpha: float, describe: bool = True,
    ) -> dict[str, Any]:
        """The group at ``members`` against the rest of ``pool`` (both in upload order).

        ``describe=False`` leaves out the medians, which only a reader needs.
        """
        data = self._pool(pool)
        stretches: list[_Ranked] = data["stretches"]
        held: list[list[int]] = [[] for _ in stretches]
        for index in members:
            number, position = data["place"][index]
            held[number].append(position)
        shared = [(ranked, positions) for ranked, positions in zip(stretches, held)
                  if 0 < len(positions) < ranked.size]
        inside_shared = sum(len(positions) for _, positions in shared)
        outside_shared = sum(ranked.size - len(positions) for ranked, positions in shared)
        if len(stretches) == 1:
            # One stretch is the plain rank-sum test, exact at this size.
            p_value, z_score, method = _rank_sum(stretches[0], held[0])
        else:
            p_value, z_score, method = _stratified_rank_sum(shared)
        period_p, period_z, _ = _rank_sum(data["order"], [data["position"][index] for index in members])
        adjusted = min(1.0, p_value * multiplier)
        confounded = period_p < TIMING_PERIOD_ALPHA or min(inside_shared, outside_shared) < self.minimum
        separates = adjusted < alpha and z_score > 0
        described: dict[str, Any] = {}
        if describe:
            relative = data["relative"]
            inside_set = set(members)
            rest = [index for index in pool if index not in inside_set]
            described = {
                "median": _median([self.outcomes[index] for index in members]),
                "other_median": _median([self.outcomes[index] for index in rest]),
                # The same two groups with each upload over its own stretch's median.
                "relative_median": round(_median([relative[index] for index in members]) or 0.0, 3),
                "other_relative_median": round(_median([relative[index] for index in rest]) or 0.0, 3),
            }
        return {
            "videos": len(members),
            "other_videos": len(pool) - len(members),
            **described,
            "z_score": round(z_score, 3),
            "p_value": round(p_value, 5),
            "adjusted_p_value": round(adjusted, 5),
            "p_value_method": method,
            "alpha": alpha,
            # How much of the comparison is like with like, and whether the
            # group's uploads sit in one part of the history.
            "stretches": len(stretches),
            "videos_in_shared_stretches": inside_shared,
            "other_videos_in_shared_stretches": outside_shared,
            "period_p_value": round(period_p, 5),
            "period_z_score": round(period_z, 3),
            "confounded_with_period": bool(confounded),
            "separates": bool(separates),
            "passes_this_look": bool(separates and not confounded),
        }


def _stratified_rank_sum(shared: list[tuple[_Ranked, list[int]]]) -> tuple[float, float, str]:
    """(two-sided p, z, method) for a group's ranks inside the stretches that hold it and others.

    Van Elteren's statistic: each stretch's rank-sum for the group, less what
    chance gives, divided by the stretch's size plus one, summed. Under "the
    hour changes nothing" the ranks inside a stretch are a random deal, so the
    sum has mean 0 and a known variance whatever the views look like, and
    whatever pattern the group's uploads follow over time. The p-value is the
    normal one, made safer three ways: the variance is the largest it can be
    (no tie correction), every tie between the group and the others is
    counted against the group, and half the largest step is taken off.
    """
    if not shared:
        return 1.0, 0.0, "no_shared_stretch"
    statistic2 = variance = tie_penalty = step = 0.0
    for ranked, positions in shared:
        size, total = len(positions), ranked.size
        weight = 1.0 / (total + 1)
        statistic2 += (sum(ranked.rank2[position] for position in positions) - size * (total + 1)) * weight
        variance += size * (total - size) * weight / 12
        if ranked.ties:
            inside = set(positions)
            for run in ranked.ties:
                tied = sum(1 for position in run if position in inside)
                tie_penalty += tied * (len(run) - tied) * weight / 2
        step = max(step, weight)
    if variance <= 0:
        return 1.0, 0.0, "nothing_to_compare"
    corrected = max(0.0, abs(statistic2) / 2 - tie_penalty - step / 2)
    z_score = (corrected if statistic2 >= 0 else -corrected) / sqrt(variance)
    return min(1.0, erfc(abs(z_score) / sqrt(2))), z_score, "stratified_normal_approximation"


def _look_candidates(
    outcomes: list[float], labels: list[dict[str, Any]], minimum: int, alpha: float, describe: bool = True,
) -> dict[tuple[str, Any], dict[str, Any]]:
    """Every testable group at one look, keyed by (family, value)."""
    pools: dict[str, list[int]] = {}
    groups: dict[tuple[str, Any], list[int]] = {}
    for index, label in enumerate(labels):
        for family, value in (label or {}).items():
            if value is None:
                continue
            pools.setdefault(family, []).append(index)
            groups.setdefault((family, value), []).append(index)
    eligible = {
        key: members for key, members in groups.items()
        if len(members) >= minimum and len(pools[key[0]]) - len(members) >= minimum
    }
    if not eligible:
        return {}
    look = _Look(outcomes, minimum)
    found: dict[tuple[str, Any], dict[str, Any]] = {}
    for key in sorted(eligible, key=lambda pair: (pair[0], str(pair[1]))):
        family, value = key
        found[key] = {"family": family, "value": value,
                      **look.candidate(eligible[key], pools[family], len(eligible), alpha, describe)}
    return found


def rank_sum_test(group: list[float], rest: list[float]) -> tuple[float, float]:
    """Two-sided Mann-Whitney rank-sum p-value and z (positive when ``group`` ranks higher).

    The p-value is exact when the two sides hold RANK_SUM_EXACT_MAX_TOTAL
    values or fewer between them: the Mann-Whitney distribution itself, or,
    when values are tied, every way of dealing the tied ranks to the two
    sides. A handful of distinct values (views of 0 to 5) made the normal
    approximation call 1 in 100 a 1 in 225. Above that size the normal
    approximation with the tie and continuity corrections is used, which is
    never below the exact value when no values are tied; with heavy ties
    there, every tie is counted against ``group``. z is always the normal
    score, for the direction and for display. Returns (1.0, 0.0) when either
    side is empty or every value is the same: nothing separates them.
    """

    values = [float(value) for value in group] + [float(value) for value in rest]
    p_value, z_score, _ = _rank_sum(_Ranked(values), list(range(len(group))))
    return p_value, z_score


def _empty_test(status: str) -> dict[str, Any]:
    return {
        "status": status,
        "method": TIMING_TEST_METHOD,
        "rules_version": TIMING_RULES_VERSION,
        # The bar at this history's size (timing_alpha); TIMING_ALPHA before any upload.
        "alpha": TIMING_ALPHA,
        "minimum_videos_per_side": TIMING_MIN_SLOT_VIDEOS,
        "block_hours": TIMING_BLOCK_HOURS,
        "stretch_uploads": TIMING_PERIOD_UPLOADS,
        "confirm_lag_uploads": TIMING_CONFIRM_LAG,
        "period_alpha": TIMING_PERIOD_ALPHA,
        "repeated_looks_note": TIMING_LIFETIME_NOTE,
        "measured_videos": 0,
        "compared_videos": 0,
        "not_compared_videos": 0,
        "other_format_videos": 0,
        "measure": None,
        # "7d" or "24h": the window the compared outcomes come from.
        "outcome_window": None,
        # Set when Shorts were to be compared on first-window totals: how
        # much the 7-day total exceeds the first window's on this channel.
        "first_window_growth": None,
        # Set for long videos: how many have a completed 7-day window, how
        # many are needed, and how much the week exceeds the first window.
        "week_windows": None,
        "slots_tested": 0,
        "candidates": [],
        "earlier_look": None,
        # What is named: one slot, or a day and an hour block whose shared
        # uploads passed as their own group ("day_and_hours").
        "winner": None,
        "winner_hours": None,
        "winner_day": None,
        "also_passed": [],
        "joined_cell": None,
    }


def _share(p_value: float) -> str:
    """A p-value as a percentage a creator can read; a tiny one is not printed as 0.0%."""
    return "under 0.1%" if p_value < 0.001 else f"{p_value:.1%}"


def _bar(alpha: float) -> str:
    """The bar as a percentage: 2%, 1%, 0.5%, 0.25%, 0.125%."""
    return f"{alpha * 100:.4f}".rstrip("0").rstrip(".") + "%"


def _measure_words(measure: Any, window: Any = None) -> str:
    if measure == "views_per_covered_day":
        return "views per covered day over their first 7 days" if window == "7d" else "views per covered day"
    return "views in their first 7 days" if window == "7d" else "first-window views"


def _window_words(test: dict[str, Any]) -> str:
    """Which window the compared numbers come from, and what that leaves open."""
    if test.get("outcome_window") == "7d":
        return "The numbers compared are each upload's first 7 days."
    growth = test.get("first_window_growth") or {}
    checked = (
        f" (on this channel the 7-day total is a median of {growth['median_seven_day_over_first_window']:g} times "
        "the first window's, so the views have nearly all arrived by then)"
        if growth.get("median_seven_day_over_first_window") is not None else ""
    )
    return (
        "The numbers compared are each upload's first measured window, which covers 24 to 48 hours depending on "
        f"the hour of upload{checked}; the 7-day window is used once at least half the uploads have one."
    )


def _slots(count: int) -> str:
    return f"{count} slot{'s' if count != 1 else ''}"


def _where(slot: dict[str, Any]) -> str:
    if slot["family"] == "hours":
        return f"in the {slot['slot']} slot"
    if slot["family"] == "day":
        return f"on {slot['slot']}s"
    return f"on {slot['day']}s in the {_format_hour_window(slot['start_hour'], slot['end_hour'])} slot"


def _passed_explanation(test: dict[str, Any], kind: str) -> str:
    words = _measure_words(test.get("measure"), test.get("outcome_window"))
    winner = test["winner"]
    compared = test["slots_tested"] + (1 if winner["family"] == "day_and_hours" else 0)
    text = (
        f"On this channel, the {winner['videos']} {kind} published {_where(winner)} had a median of "
        f"{winner['median']:,.0f} {words} against {winner['other_median']:,.0f} for the other "
        f"{winner['other_videos']}. Uploads were compared only with the others of their own stretch of about "
        f"{TIMING_PERIOD_UPLOADS} consecutive uploads, so a channel that grew is not read as a better slot, and on "
        "that footing a rank-sum test puts the slot's uploads above the rest (chance of a gap this large with no "
        f"real difference: {_share(winner['adjusted_p_value'])} after allowing for the {_slots(compared)} compared; "
        f"the bar at this history's size is under {_bar(test['alpha'])}). "
    )
    if winner["family"] == "day_and_hours":
        text += (
            f"{winner['day']} and the {_format_hour_window(winner['start_hour'], winner['end_hour'])} slot each passed "
            f"at two looks {TIMING_CONFIRM_LAG} uploads apart, and the uploads that are in both passed as a group of "
            "their own. "
        )
    else:
        text += f"The same slot also passed {TIMING_CONFIRM_LAG} uploads ago. "
    others = test.get("also_passed") or []
    if others:
        text += f"Also above the rest on their own: uploads {', '.join(_where(item) for item in others)}. "
        joined = test.get("joined_cell")
        if joined:
            why = (
                "the uploads that are in both did not" if joined.get("tested")
                else f"only {joined.get('videos', 0)} uploads are in both, too few to test"
            )
            text += (
                "A day and a time are named together only when the uploads that are in both pass as a group of "
                f"their own; here {why}. "
            )
    return (
        f"{text}{_window_words(test)} This is an association in {test['compared_videos']} past uploads. "
        "It does not show that the posting time caused the views, and it is not a forecast for the next video."
    )


def _no_pattern_explanation(test: dict[str, Any], kind: str) -> str:
    status = test["status"]
    compared, measured = test["compared_videos"], test["measured_videos"]
    if status == "history_not_applicable":
        return (
            "This video is for a channel other than the connected one, so the connected channel's history and "
            "audience activity were not used. No posting time is recommended."
        )
    if status == "coverage_unknown":
        return (
            f"Posting times were not compared: for {test['not_compared_videos']} of this channel's {measured} measured "
            f"{kind} the hours covered by the first measured window are unknown or under 24, so their view counts "
            "cannot be set side by side. No posting time is recommended."
        )
    if status == "first_window_depends_on_upload_hour":
        growth = test.get("first_window_growth") or {}
        both, middle = growth.get("videos_with_both_windows") or 0, growth.get("median_seven_day_over_first_window")
        why = (
            f"on this channel the 7-day total is a median of {middle:g} times the first window's, so views keep "
            "arriving after it and the hours with the longer window would look better"
            if both >= TIMING_MIN_SLOT_VIDEOS and middle is not None else
            f"only {both} of this channel's {kind} have a completed 7-day window to show whether their views have "
            f"all arrived by then ({TIMING_MIN_SLOT_VIDEOS} are needed)"
        )
        return (
            f"Posting times were not compared: the first measured window of {compared} {kind} is 24 to 48 hours long "
            f"depending on the hour of upload, and {why}. They will be compared on 7-day totals once at least half "
            "the uploads have a completed 7-day window. No posting time is recommended."
        )
    if status == "long_form_needs_week_windows":
        weeks = test.get("week_windows") or {}
        return (
            f"Posting times were not compared: long-form videos are compared only on their 7-day view totals, and "
            f"{weeks.get('videos_with_week_window', 0)} of this channel's {measured} measured {kind} have a completed "
            f"7-day window ({weeks.get('needed', 2 * TIMING_MIN_SLOT_VIDEOS)} are needed). A first window is 24 to 48 "
            "hours long depending on the hour of upload, so it is not used for long videos. No posting time is "
            "recommended."
        )
    if status == "long_form_views_still_arriving":
        weeks = test.get("week_windows") or {}
        middle = weeks.get("median_seven_day_over_first_window")
        why = (
            f"on this channel the 7-day total is a median of {middle:g} times the first window's (at most "
            f"{TIMING_LONG_WEEK_MAX_GROWTH:g} is allowed), so views are still arriving when the week ends"
            if middle is not None else
            "too few of them have a first window to show whether their views have arrived by the end of the week"
        )
        return (
            f"Posting times were not compared: long-form videos are compared only on their 7-day view totals, and "
            f"{why}. A 7-day window covers 168 to 192 hours depending on the hour of upload, so the hours with the "
            "longer window would look better. No posting time is recommended."
        )
    if status == "not_enough_history":
        return (
            f"This channel's history cannot separate posting times yet: a time slot is compared only when at least "
            f"{TIMING_MIN_SLOT_VIDEOS} measured {kind} were published inside it and {TIMING_MIN_SLOT_VIDEOS} outside it "
            f"({compared} measured so far). No posting time is recommended."
        )
    words = _measure_words(test.get("measure"), test.get("outcome_window"))
    method = (
        f"Uploads are compared only with the others of their own stretch of about {TIMING_PERIOD_UPLOADS} consecutive "
        f"uploads, with a rank-sum test at the {_bar(test['alpha'])} bar, allowing for the number of slots; a slot "
        f"counts only when it passes now and {TIMING_CONFIRM_LAG} uploads ago."
    )
    if status == "no_slot_separates":
        return (
            f"This channel's history does not separate posting times: across {compared} measured {kind}, no time slot's "
            f"{words} differ from the rest by more than chance ({_slots(test['slots_tested'])} tested). {method} "
            f"{_window_words(test)} No posting time is recommended."
        )
    if status == "not_yet_confirmed":
        return (
            f"This channel's history does not separate posting times reliably: across {compared} measured {kind}, a "
            f"slot is ahead at this look but was not {TIMING_CONFIRM_LAG} uploads ago, and a lead that shows once is "
            f"what chance looks like ({_slots(test['slots_tested'])} tested). {method} {_window_words(test)} "
            "No posting time is recommended."
        )
    if status == "slot_confounded_with_period":
        return (
            f"Posting times cannot be told apart from upload periods on this channel: across {compared} measured "
            f"{kind}, the slots that could be compared were used mostly in different parts of the channel's "
            "history (an earlier schedule and a later one, for example), so a gap between them may be the channel "
            f"changing over time and not the hour ({_slots(test['slots_tested'])} tested). {method} "
            f"{_window_words(test)} No posting time is recommended."
        )
    return (
        f"No measured first-window results for this channel's {kind} are available, so posting times cannot be "
        "compared. No posting time is recommended."
    )


def _audience_hint(audience: tuple[str, int, int, int] | None, zone_name: str) -> dict[str, Any] | None:
    if not audience:
        return None
    day, start, end, sample_size = audience
    window = _format_hour_window(start, end)
    return {
        "label": "When your viewers are online",
        "day": day,
        "time": window,
        "timezone": zone_name,
        "sample_size": sample_size,
        "performance_evidence": False,
        "note": (
            f"When your viewers are online: YouTube Analytics shows them most active on {day}, {window} {zone_name} "
            f"({sample_size} observations). That can help early views only; it says nothing about how the video "
            "will perform."
        ),
    }


def _today_recommendation(
    *, passed: bool, day: str | None, hours: tuple[int, int] | None, local_now: datetime, zone_name: str,
) -> str:
    if not passed:
        # Nothing to say about today: the explanation already says that no
        # posting time is recommended and, once, when the viewers are online.
        # A third wording of the same window here read as a recommendation.
        return ""
    window = f"{_format_hour_window(*hours)} {zone_name}" if hours else ""
    today = local_now.strftime("%A")
    if day and today != day:
        next_date = _next_weekday(local_now, day)
        return (
            f"Today is {today}. In this channel's past uploads {day}{f', {window},' if window else ''} did better; "
            f"the next one is {next_date.strftime('%A, %d %b')}."
        )
    if not hours:
        return f"Today is {day}, the day this channel's past uploads did better on."
    if local_now.hour >= hours[1]:
        following = _next_weekday(local_now, day).strftime("%A, %d %b") if day else "tomorrow"
        return f"Today's {window} slot has passed; the next one is {following}."
    return f"The slot this channel's past uploads did better in is {window} today."


def _resolve_timezone(name: str | None, analytics: dict[str, Any] | None) -> tuple[str, ZoneInfo, str]:
    analytics_name = str((analytics or {}).get("timezone") or "").strip()
    candidates = ((analytics_name, "connected_channel"), (str(name or "").strip(), "application_setting"))
    for candidate, source in candidates:
        if not candidate:
            continue
        try:
            return candidate, ZoneInfo(candidate), source
        except ZoneInfoNotFoundError:
            continue
    return "UTC", ZoneInfo("UTC"), "fallback_utc"


def _aware_now(value: datetime | None) -> datetime:
    current = value or datetime.now(timezone.utc)
    return current.replace(tzinfo=timezone.utc) if current.tzinfo is None else current


def _parse_datetime(value: Any) -> datetime | None:
    try:
        parsed = datetime.fromisoformat(str(value or "").replace("Z", "+00:00"))
        return parsed.replace(tzinfo=timezone.utc) if parsed.tzinfo is None else parsed
    except (TypeError, ValueError):
        return None


def _finite(value: Any) -> float:
    # An unreadable, NaN or infinite figure counts as 0 instead of crashing the timing.
    number = optional_number(value)
    return number if number is not None and isfinite(number) else 0.0


def _reliable_audience_window(analytics: dict[str, Any] | None) -> tuple[str, int, int, int] | None:
    activity = (analytics or {}).get("audience_activity")
    if not isinstance(activity, dict) or activity.get("reliable") is not True:
        return None
    sample_size = int(_finite(activity.get("sample_size")))
    rows = activity.get("windows") or activity.get("rows") or []
    if sample_size < 7 or not isinstance(rows, list):
        return None
    valid = [row for row in rows if isinstance(row, dict) and str(row.get("day") or "").title() in _DAY_NAMES]
    if not valid:
        return None
    best = max(valid, key=lambda row: _finite(row.get("activity") or row.get("score")))
    try:
        start = max(0, min(23, int(best.get("start_hour") or 0)))
        end = max(start + 1, min(24, int(best.get("end_hour") or start + 2)))
    except (TypeError, ValueError, OverflowError):
        return None
    return str(best["day"]).title(), start, end, sample_size


def _publication_window(items: list[dict[str, Any]], zone: ZoneInfo) -> tuple[str, int, int, int] | None:
    rows = [parsed.astimezone(zone) for parsed in (_parse_datetime(item.get("published_at")) for item in items) if parsed]
    if not rows:
        return None
    return _weighted_window([(row, 1.0) for row in rows], len(rows))


def _weighted_window(rows: list[tuple[datetime, float]], sample_size: int) -> tuple[str, int, int, int]:
    window_scores: Counter[tuple[str, int]] = Counter()
    for parsed, weight in rows:
        window_scores[(parsed.strftime("%A"), parsed.hour)] += weight
    (best_day, best_hour), _ = window_scores.most_common(1)[0]
    return best_day, max(0, best_hour - 1), min(24, best_hour + 2), sample_size


def _format_hour(hour: int) -> str:
    bounded = hour % 24
    return f"{bounded % 12 or 12}:00 {'PM' if bounded >= 12 else 'AM'}"


def _format_hour_window(start: int, end: int) -> str:
    return f"{_format_hour(start)} - {_format_hour(end)}"


_DAY_NAMES = ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday")


def _next_weekday(now: datetime, day_name: str) -> datetime:
    target = _DAY_NAMES.index(day_name)
    days_ahead = (target - now.weekday()) % 7 or 7
    return now + timedelta(days=days_ahead)


def _window_in_utc(now: datetime, day: str | None, hours: tuple[int, int], zone: ZoneInfo) -> str:
    """The next occurrence of the local window, in UTC. Without a day it is today's, or tomorrow's once passed."""
    start, end = hours
    if day:
        date = _next_weekday(now, day).date() if now.strftime("%A") != day else now.date()
    else:
        date = now.date() + timedelta(days=1) if now.hour >= end else now.date()
    start_local = datetime(date.year, date.month, date.day, start, tzinfo=zone).astimezone(timezone.utc)
    end_date = date + timedelta(days=1) if end >= 24 else date
    end_local = datetime(end_date.year, end_date.month, end_date.day, end % 24, tzinfo=zone).astimezone(timezone.utc)
    return f"{start_local:%H:%M} - {end_local:%H:%M} UTC"


def _is_number(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool) and isfinite(value)


def _median(values: list[float]) -> float | None:
    ordered = sorted(values)
    if not ordered:
        return None
    middle = len(ordered) // 2
    return float(ordered[middle]) if len(ordered) % 2 else (ordered[middle - 1] + ordered[middle]) / 2.0


def diverse_followups(hub: str, phrases: list[str], limit: int = 2) -> list[str]:
    """Follow-up topics that are different searches, not variants of the hub.

    "cold brew" -> "cold brew coffee" is the same video twice; "mason jar
    coffee" or "coffee brewing methods" is a real next video.
    """

    def overlap(phrase: str) -> float:
        return overlap_between(phrase, hub)

    candidates = [phrase for phrase in phrases if phrase.casefold() != hub.casefold()]
    distinct = [phrase for phrase in candidates if overlap(phrase) < 0.5]
    if len(distinct) < limit:
        distinct += [phrase for phrase in sorted(candidates, key=overlap)
                     if phrase not in distinct and overlap(phrase) < 0.8]
    chosen: list[str] = []
    for phrase in distinct:
        if all(overlap_between(phrase, other) < 0.6 for other in chosen):
            chosen.append(phrase)
        if len(chosen) >= limit:
            break
    return chosen


def overlap_between(left: str, right: str) -> float:
    a, b = set(left.casefold().split()), set(right.casefold().split())
    return len(a & b) / max(len(a | b), 1)


def build_content_graph_strategy(
    primary_topic: str,
    *,
    related_phrases: list[str] | None = None,
    short_form: bool = False,
) -> dict[str, Any]:
    """Suggest how this video can branch into a small content graph.

    Spokes come only from ``related_phrases``, the video's validated search
    phrases. Script n-gram keyword signals turned a quote into a series on
    "There Nothing" and "More Painful", and without phrases the old path
    invented "<topic> mistakes" and "<topic> tutorial" spokes.
    """

    phrases = [" ".join(str(item).split()) for item in (related_phrases or []) if str(item).strip()]
    # The strongest validated phrase names the hub; the creator's lead
    # sentence ("how to make cold brew coffee at home without any special
    # equipment", or a whole Tamil sentence) is not a series name.
    hub = (phrases[0] if phrases else primary_topic).strip()
    spokes = diverse_followups(hub, phrases)
    if short_form:
        series = [f"{hub}: this Short"] + [f"{spoke}: a companion Short on the same theme" for spoke in spokes]
        bridge = ("Group these Shorts into one series so a viewer who finishes one is shown the next."
                  if spokes else "Group this Short with others on the same theme so viewers move from one to the next.")
    else:
        series = [f"{hub}: this video"] + [f"{spoke}: a follow-up video" for spoke in spokes]
        bridge = (f"Link the follow-ups from this video's end screen and description to keep viewers around {hub}."
                  if spokes else f"Plan the next video on a closely related search to keep viewers around {hub}.")
    return {
        "hub_topic": hub,
        "supporting_topics": spokes,
        "series_plan": series,
        "bridge_strategy": bridge,
        "basis": "validated_search_phrases",
    }


def _channel_size_bucket(subscriber_count: float | None) -> str:
    if subscriber_count is None:
        return "unknown"
    if subscriber_count < 10000:
        return "small"
    if subscriber_count < 100000:
        return "mid-sized"
    return "large"


def _duration_bucket(duration: Any) -> str:
    seconds = duration_seconds(duration)
    if seconds is None:
        return "unknown"
    if seconds < 120:
        return "short-form"
    if seconds < 540:
        return "mid-length"
    return "long-form"


def _packaging_style(title: str) -> str:
    lower = title.lower()
    if any(token in lower for token in ["i tried", "i tested", "for 30 days", "for 7 days"]):
        return "experiment"
    if any(token in lower for token in ["how to", "guide", "tutorial"]):
        return "search-led"
    if any(token in lower for token in ["why", "shocking", "secret", "mistake"]):
        return "curiosity-led"
    return "hybrid"
