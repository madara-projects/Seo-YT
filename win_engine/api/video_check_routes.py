"""POST /api/video-check: what a published video's public data shows.

Read-only and public data only: the Data API key, never the connected
channel's OAuth grant. The report is not stored; the only write is the
client's own count of the quota it spent. The report itself is built by
``win_engine.analysis.public_video_check``; this module turns a link into a
video ID, fetches the three public records and keeps the result in memory
for fifteen minutes.

Cost of one uncached check: 1 unit for the video, 1 for the channel, and 2
for the channel's recent uploads (skipped when the channel has no other
video). The client counts every request in the quota ledger as it sends it.

When the video lookup is refused because the day's quota is spent, the answer
is 429 with the code ``quota_exhausted``; every other YouTube failure stays a
502 ``youtube_unavailable``. That includes an answer with HTTP 200 whose body
is not the documented object: for the video it is the 502, for the channel or
its uploads the report says they could not be read. It is never a 500.
"""

from __future__ import annotations

import json
import logging
import re
from datetime import datetime, timezone
from typing import Any
from urllib.parse import parse_qs, urlsplit

import requests
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, ConfigDict, Field

from win_engine.analysis.public_video_check import check_public_video, clean_record
from win_engine.core.config import get_settings
from win_engine.feedback.quota_ledger import next_reset
from win_engine.ingestion.cache import TTLCache
from win_engine.ingestion.youtube_client import YouTubeClient, daily_quota_exhausted
from win_engine.integrations.youtube_channel import YouTubeUnavailable

router = APIRouter()
logger = logging.getLogger(__name__)

CACHE_SECONDS = 15 * 60
# A video that was private or mistyped a moment ago may be public soon, so "not found" is kept
# for less. So is a report whose channel or uploads lookup failed: the next try may get them.
NOT_FOUND_CACHE_SECONDS = 5 * 60
INCOMPLETE_CACHE_SECONDS = 5 * 60
# How many of the channel's latest uploads the comparison reads (one playlist page, one videos.list call).
RECENT_UPLOADS = 20

_VIDEO_ID = re.compile(r"[A-Za-z0-9_-]{11}")
_YOUTUBE_HOSTS = frozenset({"youtube.com", "m.youtube.com", "music.youtube.com", "youtube-nocookie.com"})
_ID_PATH = re.compile(r"/(?:shorts|embed|live|v)/([A-Za-z0-9_-]{11})/?", re.IGNORECASE)
# The owner's own link to a video: studio.youtube.com/video/<id>/edit (or /analytics/...).
_STUDIO_PATH = re.compile(r"/video/([A-Za-z0-9_-]{11})(?:/.*)?")
_INVALID_LINK = (
    "Enter a YouTube video link (youtube.com/watch?v=..., youtube.com/shorts/... or youtu.be/...) "
    "or an 11-character video ID."
)
_NOT_FOUND = "YouTube returned no public video for this ID. It may be private, deleted or mistyped."
_UNREADABLE = "YouTube returned an answer this app could not read. Try again shortly."
# What reading a malformed record raises: a string where an object belongs, a
# list where a number does. Caught beside a failed request, never left to
# become an unexplained 500.
# So does a record nested without end (RecursionError) or a count of "1e999"
# (OverflowError, an ArithmeticError).
_MALFORMED = (AttributeError, TypeError, ValueError, KeyError, IndexError, RecursionError, ArithmeticError)
_QUOTA_EXHAUSTED = (
    "The YouTube Data API daily quota is used up, so this video cannot be looked up right now. "
    "The quota resets at midnight Pacific time."
)

# In memory only, bounded, and each reader gets its own copy.
_CACHE = TTLCache(CACHE_SECONDS, max_entries=256)


class VideoCheckRequest(BaseModel):
    # Whitespace is stripped before the length check, so "   " cannot pass min_length=1.
    model_config = ConfigDict(str_strip_whitespace=True)

    url: str = Field(..., min_length=1, max_length=300, description="A YouTube video link or an 11-character video ID")


class YouTubeQuotaExhausted(YouTubeUnavailable):
    """The day's YouTube Data API quota is spent; only the reset at midnight Pacific time helps.

    Answered as HTTP 429 with its own code, so the page can tell it from the
    app's request limit ("rate_limit_exceeded"), which clears within a minute.
    The sentence is fixed: nothing from YouTube's answer is repeated in it.
    """

    code = "quota_exhausted"

    def __init__(self, resets_at: datetime) -> None:
        super().__init__(_QUOTA_EXHAUSTED, status_code=429)
        # The exact moment, so the page can show it in the creator's own time zone.
        self.details = {"resets_at": resets_at.isoformat()}


def parse_video_id(value: str) -> str | None:
    """The 11-character video ID in a YouTube link, or the ID itself; anything else is None.

    Only YouTube's own hosts count, so a link that merely contains a YouTube
    address ("https://example.com/?u=https://youtu.be/...") is refused, and a
    longer ID is refused rather than cut to 11 characters. Extra query
    parameters ("?feature=share", "&t=10s") are ignored.
    """

    candidate = str(value or "").strip()
    if _VIDEO_ID.fullmatch(candidate):
        return candidate
    if re.search(r"\s", candidate):
        return None
    try:
        parts = urlsplit(candidate if "://" in candidate else f"https://{candidate}")
        host = (parts.hostname or "").lower().removeprefix("www.")
    except ValueError:  # a stray "[" or "]" reads as a malformed IPv6 host
        return None
    if parts.scheme not in {"http", "https"}:
        return None
    if host == "youtu.be":
        # A share link pasted with "&t=5" in place of "?t=5" still names the video.
        match = re.fullmatch(r"/([A-Za-z0-9_-]{11})(?:/|&.*)?", parts.path)
        return match.group(1) if match else None
    if host == "studio.youtube.com":
        match = _STUDIO_PATH.fullmatch(parts.path)
        return match.group(1) if match else None
    if host not in _YOUTUBE_HOSTS:
        return None
    if parts.path.rstrip("/").lower() == "/watch":
        video_id = parse_qs(parts.query).get("v", [""])[0]
        return video_id if _VIDEO_ID.fullmatch(video_id) else None
    match = _ID_PATH.fullmatch(parts.path)
    return match.group(1) if match else None


def clear_cache() -> None:
    """Forget every cached report (tests, and a manual refresh if one is ever wanted)."""

    global _CACHE
    _CACHE = TTLCache(CACHE_SECONDS, max_entries=256)


def _public_client(settings) -> YouTubeClient:
    # API keys only. The connected channel's OAuth grant is never used here.
    return YouTubeClient(
        settings.youtube_api_key_pool, settings.request_timeout_seconds, database_path=settings.database_path,
    )


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _fetch_video(client: Any, video_id: str) -> dict[str, Any] | None:
    """The video's public record, for 1 unit.

    ``get_video`` returns a flat row without tags, category, the two language
    settings, the captions flag or the made-for-kids status; the report marks
    those "not read". A client that also offers ``get_video_resource`` (the
    whole API resource, same cost) is asked for that instead.
    """

    fetch = getattr(client, "get_video_resource", None) or client.get_video
    return fetch(video_id, raise_on_error=True)


def _fetch_channel(client: Any, channel_id: str) -> dict[str, Any] | None:
    """The channel's public record, for 1 unit; None when it cannot be read.

    A failure here does not fail the check: the report says the channel was
    not available. ``get_channel_resource`` adds the country and keywords.
    """

    fetch = getattr(client, "get_channel_resource", None) or client.get_channel
    try:
        channel = fetch(channel_id, raise_on_error=False)
    except requests.RequestException:
        return None
    except _MALFORMED as exc:
        logger.warning("Video check: the channel record could not be read (%s).", type(exc).__name__)
        return None
    try:
        channel = clean_record(channel)
    except _MALFORMED:
        return None
    return channel if isinstance(channel, dict) and channel else None


def _is_video_record(video: dict[str, Any], video_id: str) -> bool:
    """Whether a record is a readable video record for the ID that was asked for.

    An API resource must carry that ID and a snippet with a text title; the
    flat row of ``get_video`` must carry a text title, and that ID when it
    names one. ``snippet: "x"`` or another video's record is neither: it is a
    malformed answer (502), never a report on "a video with no title".
    """

    if any(part in video for part in ("id", "snippet", "statistics", "contentDetails", "status")):
        snippet = video.get("snippet")
        return video.get("id") == video_id and isinstance(snippet, dict) and isinstance(snippet.get("title"), str)
    return isinstance(video.get("title"), str) and video.get("video_id", video_id) == video_id


def _build_report(
    video: dict[str, Any], channel: dict[str, Any] | None, channel_videos: list[dict[str, Any]] | None,
) -> dict[str, Any]:
    """The report, proven to be sendable as JSON; raises one of _MALFORMED when it cannot be built."""

    report = check_public_video(video, channel, channel_videos=channel_videos, now=_utcnow())
    # The response is encoded the same way: no NaN, and UTF-8 (which a lone surrogate cannot be).
    encoded = json.dumps(report, ensure_ascii=False, allow_nan=False).encode("utf-8")
    return json.loads(encoded)


def _channel_video_count(channel: dict[str, Any]) -> int | None:
    if "statistics" in channel:
        statistics = channel.get("statistics")
        raw = statistics.get("videoCount") if isinstance(statistics, dict) else None
    else:
        raw = channel.get("video_count")
    if isinstance(raw, str) and len(raw) > 20:
        return None
    try:
        return int(raw)
    except (TypeError, ValueError, OverflowError):  # OverflowError: infinity, from "1e999"
        return None


def _recent_uploads(client: Any, channel_id: str, channel: dict[str, Any]) -> list[dict[str, Any]] | None:
    """The channel's latest uploads for the comparison (2 units), or None when they cannot be read.

    A channel with one public video has nothing to compare with, so nothing is
    fetched for it. An empty answer for a channel that has more videos is a
    failed lookup, not "no videos".
    """

    count = _channel_video_count(channel)
    if count is not None and count <= 1:
        return []
    try:
        videos = client.list_channel_videos(channel_id, RECENT_UPLOADS, raise_on_error=False)
    except requests.RequestException:
        return None
    except _MALFORMED as exc:
        logger.warning("Video check: the channel's uploads could not be read (%s).", type(exc).__name__)
        return None
    if not isinstance(videos, list):
        return None
    try:
        videos = clean_record(videos)
    except _MALFORMED:
        return None
    return [video for video in videos if isinstance(video, dict)] or None



_PLAIN_REASON_RE = re.compile(r"[A-Za-z0-9 ._:,;()'-]{1,160}")


def _plain_reason(warning: object) -> str:
    """The client's warning when it is a short reason with no link, number run or odd character; else ""."""

    text = " ".join(str(warning or "").split())
    if not text or "http" in text.casefold() or "www." in text.casefold() or re.search(r"\d{6,}", text):
        return ""
    return text if _PLAIN_REASON_RE.fullmatch(text) else ""

def _unavailable(client: Any, error: BaseException) -> YouTubeUnavailable:
    """The answer for a video lookup that failed: the day's quota is used up, or YouTube was unavailable."""

    state = getattr(client, "runtime_state", None)
    warning = (state() or {}).get("warning") if callable(state) else None
    # A spent day and a short-window limit are different waits (midnight Pacific time, or seconds),
    # so only the first gets the quota answer; the second stays a 502 like any other failure.
    if daily_quota_exhausted(error, warning if isinstance(warning, str) else None):
        return YouTubeQuotaExhausted(next_reset(_utcnow()))
    # The client's warning usually names a short reason code ("forbidden"), but it can fall back to
    # the opening of Google's own message, which may hold a project number or a console link. Only a
    # short, plain reason is passed on; anything else becomes the fixed sentence.
    return YouTubeUnavailable(_plain_reason(warning) or "YouTube could not be reached. Try again shortly.")


@router.post("/api/video-check")
def video_check(payload: VideoCheckRequest):
    """Facts, sourced findings and the limits of public data for one published video."""

    video_id = parse_video_id(payload.url)
    if not video_id:
        raise HTTPException(status_code=422, detail=_INVALID_LINK)

    cached = _CACHE.get(video_id)
    if cached is not None:
        if cached.get("not_found"):
            raise HTTPException(status_code=404, detail=_NOT_FOUND)
        return {**cached, "cached": True}

    settings = get_settings()
    if not settings.youtube_api_key_pool:
        raise YouTubeUnavailable(
            "No YouTube Data API key is configured, so a public video cannot be looked up.", status_code=503,
        )
    client = _public_client(settings)
    try:
        video = _fetch_video(client, video_id)
    except requests.RequestException as exc:
        logger.warning("Video check: the lookup of %s failed (%s).", video_id, type(exc).__name__)
        raise _unavailable(client, exc) from exc
    except _MALFORMED as exc:
        # The body was JSON but not a video record this app can read: a failed lookup, not a crash.
        logger.warning("Video check: the answer for %s could not be read (%s).", video_id, type(exc).__name__)
        raise YouTubeUnavailable(_UNREADABLE) from exc
    if not isinstance(video, dict) or not video:
        # (The real client raises for an answer that is not the documented
        # object, which is the 502 above; anything else that is not a record
        # is read as "no such video", as before.)
        _CACHE.set(video_id, {"not_found": True}, ttl_seconds=NOT_FOUND_CACHE_SECONDS)
        raise HTTPException(status_code=404, detail=_NOT_FOUND)
    try:
        video = clean_record(video)
        readable = _is_video_record(video, video_id)
    except _MALFORMED as exc:
        logger.warning("Video check: the record for %s could not be read (%s).", video_id, type(exc).__name__)
        raise YouTubeUnavailable(_UNREADABLE) from exc
    if not readable:
        # Not a record of this video (no snippet or title, or another video's ID). Nothing is cached.
        logger.warning("Video check: the answer for %s is not a record of that video.", video_id)
        raise YouTubeUnavailable(_UNREADABLE)

    snippet = video.get("snippet") if isinstance(video.get("snippet"), dict) else {}
    channel_id = video.get("channel_id") or snippet.get("channelId")
    if not isinstance(channel_id, str):
        channel_id = None
    channel = _fetch_channel(client, str(channel_id)) if channel_id else None
    # Checked before listing uploads, so a failed channel lookup spends no more quota.
    channel_videos = _recent_uploads(client, str(channel_id), channel) if channel else None

    # A channel or uploads record the report cannot be built from is left out ("could not be
    # read"); a video record it cannot be built from is the 502. Never a 500, and nothing that
    # cannot be sent as JSON is ever cached.
    report = None
    for with_channel, with_uploads in ((channel, channel_videos), (channel, None), (None, None)):
        try:
            report = _build_report(video, with_channel, with_uploads)
        except _MALFORMED as exc:
            logger.warning("Video check: the report for %s could not be built (%s).", video_id, type(exc).__name__)
            continue
        channel, channel_videos = with_channel, with_uploads
        break
    if report is None:
        raise YouTubeUnavailable(_UNREADABLE)
    complete = channel is not None and channel_videos is not None
    _CACHE.set(video_id, report, ttl_seconds=None if complete or not channel_id else INCOMPLETE_CACHE_SECONDS)
    return {**report, "cached": False}
