"""ISO-8601 durations as YouTube reports them (PT4M13S, P1DT2H)."""

from __future__ import annotations

import re

_DURATION = re.compile(
    r"P(?:(?P<days>\d{1,9})D)?(?:T(?:(?P<hours>\d{1,9})H)?(?:(?P<minutes>\d{1,9})M)?(?:(?P<seconds>\d{1,9})S)?)?",
    re.ASCII,
)
# No real duration is longer than this; a longer text is not parsed at all.
_MAX_LENGTH = 48


def duration_seconds(value: object) -> int | None:
    """Seconds in a YouTube duration, or None when it is missing or zero.

    Live and upcoming broadcasts report P0D, which says nothing about length.
    Only a string is read, and only one of a believable size: a number run of
    thousands of digits is a malformed record, not a length, and is None too.
    """

    if not isinstance(value, str) or len(value) > _MAX_LENGTH:
        return None
    match = _DURATION.fullmatch(value.strip().upper())
    if not match:
        return None
    parts = {name: int(raw or 0) for name, raw in match.groupdict().items()}
    total = parts["days"] * 86400 + parts["hours"] * 3600 + parts["minutes"] * 60 + parts["seconds"]
    return total or None
