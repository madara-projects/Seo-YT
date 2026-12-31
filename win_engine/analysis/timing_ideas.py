"""A posting-time plan to test, built from the channel's own uploads.

``build_upload_timing`` (strategy_layer) answers one question: has the channel
proven that a posting slot does better? Usually the honest answer is no, and
then it names nothing. This module gives the creator something to do about
that: the planned slots, what past uploads show for each two-hour window, and
how to find out which slot is better. It describes and plans; it never ranks
the slots itself. Only ``upload_timing`` can name one.
"""

from __future__ import annotations

from datetime import datetime, timezone
from math import ceil, isfinite
from statistics import median
from typing import Any
from zoneinfo import ZoneInfo

from win_engine.analysis.strategy_layer import ANY_DAY, ANY_TIME

WINDOW_HOURS = 2
# Uploads each slot needs before comparing the slots says anything at all.
UPLOADS_PER_SLOT = 10
# More windows than this are counted in the plan instead of listed.
MAX_LISTED_WINDOWS = 4
# Uploads an unplanned window needs before the plan points it out.
MIN_NOTABLE_UPLOADS = 3

_NO_PATTERN = "no_reliable_pattern"
_ZONE_WORDS = {"Asia/Kolkata": "India time", "Asia/Calcutta": "India time", "UTC": "UTC"}


def build_timing_ideas(
    upload_timing: dict[str, Any] | None,
    *,
    profile: dict[str, Any],
    videos: list[dict[str, Any]] | None = None,
    uploads_per_day: int = 0,
    now: datetime | None = None,
) -> dict[str, Any]:
    """A posting-time plan to test, built from the channel's own uploads. Never names a best time by itself.

    ``profile["timing"]`` holds the channel's timezone, uploads a day and
    planned slots. ``videos`` are its published videos; one without a readable
    publication time is skipped, and one without views counts as an upload but
    not towards a median. ``now`` only adds "From tomorrow" to the plan: the
    live answer passes the time it is made (channel_package), and which time
    that is never changes the result.
    """

    timing = upload_timing if isinstance(upload_timing, dict) else {}
    settings = (profile or {}).get("timing")
    settings = settings if isinstance(settings, dict) else {}
    zone_name, zone = _zone(settings.get("timezone"), timing.get("timezone"))
    per_day = _positive_int(uploads_per_day) or _positive_int(settings.get("uploads_per_day")) or 1

    windows = _history(videos, zone)
    evidence = sum(len(rows) for rows in windows.values())
    tested = [
        {"window": _window(start), "videos": len(rows), "median_views": _median_views(rows),
         "best_title": _best_title(rows)}
        for start, rows in sorted(windows.items())
    ]
    slots = _slots(settings.get("slots"), windows)
    return {
        "timezone": zone_name,
        "uploads_per_day": per_day,
        "slots": slots,
        "tested": tested,
        "plan": _plan(slots, tested, evidence, per_day, _ZONE_WORDS.get(zone_name, f"{zone_name} time"), now),
        "how_to_judge": _how_to_judge(slots),
        "verdict": _verdict(timing),
        "evidence_videos": evidence,
    }


def _zone(*names: Any) -> tuple[str, ZoneInfo]:
    """The first name that is a real timezone, else UTC."""
    for name in names:
        candidate = str(name or "").strip()
        if not candidate:
            continue
        try:
            return candidate, ZoneInfo(candidate)
        except (KeyError, ValueError, OSError):  # unknown, malformed, or a folder of the zone database
            continue
    return "UTC", ZoneInfo("UTC")


def _positive_int(value: Any) -> int:
    try:
        return max(0, int(value or 0))
    except (TypeError, ValueError, OverflowError):
        return 0


def _published(value: Any) -> datetime | None:
    """An aware publication time, or None. A bare date has no time of day, so it is not readable here."""
    text = value.isoformat() if isinstance(value, datetime) else str(value or "").strip()
    if ":" not in text:
        return None
    try:
        parsed = datetime.fromisoformat(text)
    except ValueError:
        return None
    return parsed.replace(tzinfo=timezone.utc) if parsed.tzinfo is None else parsed


def _views(value: Any) -> float | None:
    if value is None or isinstance(value, bool):
        return None
    try:
        number = float(value)
    except (TypeError, ValueError, OverflowError):
        return None
    return number if isfinite(number) and number >= 0 else None


def _history(videos: Any, zone: ZoneInfo) -> dict[int, list[dict[str, Any]]]:
    """The uploads grouped by the starting hour of their local two-hour window."""
    windows: dict[int, list[dict[str, Any]]] = {}
    for item in videos or []:
        published = _published(item.get("published_at")) if isinstance(item, dict) else None
        if published is None:
            continue
        try:
            hour = published.astimezone(zone).hour
        except (OverflowError, ValueError):
            continue
        windows.setdefault(_window_start(hour), []).append(
            {"published": published, "views": _views(item.get("views")), "title": str(item.get("title") or "").strip()})
    return windows


def _window_start(hour: int) -> int:
    return hour - hour % WINDOW_HOURS


def _window(start: int) -> str:
    return f"{start:02d}:00-{start + WINDOW_HOURS - 1:02d}:59"


def _median_views(rows: list[dict[str, Any]]) -> int | None:
    known = [row["views"] for row in rows if row["views"] is not None]
    return int(median(known) + 0.5) if known else None


def _best_title(rows: list[dict[str, Any]]) -> str:
    """The most viewed video's title; the older one on a tie, so input order never matters."""
    known = [row for row in rows if row["views"] is not None]
    return min(known, key=lambda row: (-row["views"], row["published"], row["title"]))["title"] if known else ""


def _slots(planned: Any, windows: dict[int, list[dict[str, Any]]]) -> list[dict[str, Any]]:
    slots = []
    for item in planned if isinstance(planned, (list, tuple)) else []:
        try:
            clock = datetime.strptime(str(item["time"]).strip(), "%H:%M")
        except (KeyError, TypeError, ValueError):
            continue  # a slot without a readable time cannot be planned
        start = _window_start(clock.hour)
        rows = windows.get(start, [])
        slots.append({
            "label": str(item.get("label") or "").strip() or f"Slot {len(slots) + 1}",
            "time_local": clock.strftime("%H:%M"),
            "window": _window(start),
            "why": str(item.get("why") or "").strip(),
            "tested_videos": len(rows),
            "median_views": _median_views(rows),
            "status": "tried" if rows else "never tried",
        })
    return slots


def _plan(
    slots: list[dict[str, Any]], tested: list[dict[str, Any]], evidence: int, per_day: int, zone_words: str,
    now: datetime | None,
) -> list[str]:
    history = _history_sentence(tested, evidence, zone_words)
    if not slots:
        return [
            "No posting-time plan is configured for this channel, so no times are suggested here.",
            history,
            "Add two posting times to the channel's profile to get a plan that tests them against each other.",
        ]
    lines = [_publish_sentence(slots, per_day, zone_words, now), history]
    unplanned = _unplanned_window_sentence(slots, tested)
    if len(slots) == 1:
        lines.append("Only one time is planned, so there is nothing to compare it with; "
                     "add a second time to turn this into a test.")
        return lines + unplanned
    if evidence:
        lines.append(_test_sentence(slots))
    lines.append("Swap which kind of video gets which time from day to day, "
                 "so no time ends up with all the stronger ideas and the comparison stays fair.")
    days = ceil(UPLOADS_PER_SLOT * len(slots) / per_day)
    lines.append(f"Keep this up for {_count(days, 'day')}: that gives each time at least {UPLOADS_PER_SLOT} uploads, "
                 "the fewest worth comparing.")
    return lines + unplanned


def _publish_sentence(slots: list[dict[str, Any]], per_day: int, zone_words: str, now: datetime | None) -> str:
    times = _join([f"{slot['time_local']} ({slot['label']})" for slot in slots])
    if len(slots) == 1:
        text = f"publish at {times}, {zone_words}."
    elif per_day == len(slots):
        text = f"publish one video at each of these times every day: {times}, {zone_words}."
    elif per_day > len(slots):
        text = f"share your {per_day} uploads a day evenly between {times}, {zone_words}."
    else:
        text = (f"take turns between {times}, {zone_words}: with {_count(per_day, 'upload')} a day, "
                "move on to the next time with each upload.")
    return f"From tomorrow, {text}" if now is not None else text[0].upper() + text[1:]


def _history_sentence(tested: list[dict[str, Any]], evidence: int, zone_words: str) -> str:
    if not evidence:
        return "The channel has no measured uploads yet, so there is no history to learn from."
    if len(tested) > MAX_LISTED_WINDOWS:
        where = f"are spread over {len(tested)} of the {24 // WINDOW_HOURS} two-hour windows in a day"
    else:
        where = f"went out between {', or between '.join(row['window'].replace('-', ' and ') for row in tested)}"
    rest = "" if len(tested) == 24 // WINDOW_HOURS else "; the other times of day have never been tried"
    return f"Your {_count(evidence, 'past upload')} {where}, {zone_words}{rest}."


def _test_sentence(slots: list[dict[str, Any]]) -> str:
    untried = [slot for slot in slots if slot["status"] == "never tried"]
    if not untried:
        return ("You have published around all of these times before, "
                "but new uploads made side by side are a fairer comparison than old ones.")
    if len(untried) == len(slots):
        return "You have never published around any of these times, so all of them are a test."
    names = _join([f"{slot['time_local']} ({slot['label']})" for slot in untried])
    return (f"You have never published around {names}, so that is the test; "
            "nobody can say yet whether it will do better or worse.")


def _unplanned_window_sentence(slots: list[dict[str, Any]], tested: list[dict[str, Any]]) -> list[str]:
    """One line on a tried window that is not planned and did better than every planned one; else nothing.

    A pointer to what to test next, not a claim: the line says so itself.
    """
    planned = {slot["window"] for slot in slots}
    known = [row for row in tested if row["median_views"] is not None]
    compared = [row for row in known if row["window"] in planned]
    notable = [row for row in known if row["videos"] >= MIN_NOTABLE_UPLOADS]
    if not compared or not notable:
        return []

    def rank(row: dict[str, Any]) -> tuple[int, int]:
        return row["median_views"], row["videos"]

    top, base = max(notable, key=rank), max(compared, key=rank)
    if top["window"] in planned or top["median_views"] <= base["median_views"]:
        return []
    doubt = (f"{top['videos']} uploads are too few to trust" if top["videos"] < UPLOADS_PER_SLOT
             else "That does not prove it is better")
    follow_up = ("make it the next time to test once this test is finished" if len(slots) > 1
                 else "add it as the second time to test")
    return [
        f"Of the times you have used at least {MIN_NOTABLE_UPLOADS} times, {top['window']} did best: "
        f"typically {top['median_views']:,} views over {top['videos']:,} uploads, against {base['median_views']:,} "
        f"over {_count(base['videos'], 'upload')} at {base['window']}. {doubt}, so {follow_up}."
    ]


def _how_to_judge(slots: list[dict[str, Any]]) -> list[str]:
    first = ("For each upload, note the views in its first 24 hours and how many viewers stayed to watch, "
             "then compare the planned times with each other.")
    if len(slots) == 1:
        first = ("For each upload, note the views in its first 24 hours and how many viewers stayed to watch, "
                 "so you have figures to compare once a second time is added.")
    return [
        first,
        "Count a difference only when this app's own timing check says it is larger than chance; "
        "that check is strict and can need more uploads than the plan above.",
    ]


def _verdict(timing: dict[str, Any]) -> str:
    """Repeats the slot ``upload_timing`` names, if it names one; never picks one."""
    named = (
        bool(timing.get("personalized"))
        or str(timing.get("confidence") or "NONE").upper() != "NONE"
        or str(timing.get("basis") or _NO_PATTERN) != _NO_PATTERN
    )
    if not named:
        return "No posting time is proven better for this channel yet; this is a plan to test, not a forecast."
    day = str(timing.get("recommended_day") or ANY_DAY)
    time = str(timing.get("recommended_time") or ANY_TIME)
    slot = time if day == ANY_DAY else f"{day}, {time}"
    return f"Your channel's own data already favours one posting slot: {slot}."


def _count(number: int, noun: str) -> str:
    return f"{number} {noun}" if number == 1 else f"{number} {noun}s"


def _join(parts: list[str]) -> str:
    return parts[0] if len(parts) == 1 else f"{', '.join(parts[:-1])} and {parts[-1]}"
