from __future__ import annotations

import html
import logging
import re
import threading
import time
from datetime import date, datetime, timezone
from typing import Any, List

import requests

from win_engine.core.config import get_settings
# Creator-facing region names as ISO 3166-1 codes, shared with request validation.
from win_engine.core.regions import REGION_CODES as _REGION_CODES
# The daily quota resets at midnight Pacific time, not UTC.
from win_engine.feedback.quota_ledger import QUOTA_ZONE as _QUOTA_ZONE
from win_engine.feedback.quota_ledger import QuotaLedger, api_key_source


logger = logging.getLogger(__name__)
_ESCAPED_TEXT_FIELDS = ("title", "description", "channel_title")
# Detail each result carries for the response only; saved runs and evidence leave it out.
DETAIL_FIELDS = ("tags", "full_description", "default_audio_language")

_MALFORMED_WARNING = "YouTube returned an answer this app could not read. Try again shortly."
# Parts of an API resource that are objects, and objects inside them. An
# answer with HTTP 200 whose "statistics" is a list or whose "snippet" is null
# raised AttributeError in whichever reader met it first, an unexplained 500.
_OBJECT_PARTS = ("snippet", "statistics", "contentDetails", "status", "brandingSettings", "topicDetails")
_NESTED_OBJECTS = {"snippet": ("thumbnails", "localized"), "contentDetails": ("relatedPlaylists",),
                   "brandingSettings": ("channel",)}


class MalformedYouTubeResponse(requests.RequestException):
    """YouTube answered 200 with a body that is not the documented JSON object.

    A RequestException, so every caller that already answers a failed lookup
    (a 502 for the page, an empty result for research) answers this the same way.
    """


def _thumbnail_url(thumbnails: Any) -> str | None:
    """The high (else default) thumbnail's address, or None when the answer holds none in that shape."""

    if not isinstance(thumbnails, dict):
        return None
    for size in ("high", "default"):
        entry = thumbnails.get(size)
        if isinstance(entry, dict) and entry.get("url"):
            return entry.get("url")
    return None


def well_formed_payload(payload: Any) -> dict[str, Any] | None:
    """An API answer made safe to read, or None when it is not an answer at all.

    None for a body that is not a JSON object, or whose "items" is not a list.
    Otherwise the same payload with entries of "items" that are not objects
    left out, and with every part that should be an object but is something
    else (a string, a list, a number) replaced by an empty one, so a reader
    finds nothing there instead of failing. A part that is null stays null:
    that is how the API says "none", and the readers take it as empty.
    """

    if not isinstance(payload, dict):
        return None
    if "items" not in payload:
        return payload
    if not isinstance(payload["items"], list):
        return None
    items: list[dict[str, Any]] = []
    for raw in payload["items"]:
        if not isinstance(raw, dict):
            continue
        item = dict(raw)
        for part in _OBJECT_PARTS:
            if item.get(part) is None:
                continue
            value = dict(item[part]) if isinstance(item[part], dict) else {}
            for nested in _NESTED_OBJECTS.get(part, ()):
                if nested in value and not isinstance(value[nested], dict):
                    value[nested] = {}
            item[part] = value
        items.append(item)
    return {**payload, "items": items}


# The language of the videos, for relevanceLanguage. Tanglish is Tamil written
# in Latin letters.
_CONTENT_LANGUAGE_CODES = {"english": "en", "tamil": "ta", "tanglish": "ta", "hindi": "hi"}


def youtube_region_code(region: str | None) -> str | None:
    """ISO 3166-1 code for a creator-facing region, or None for no regional bias."""

    return _REGION_CODES.get(str(region or "").strip().casefold())


def youtube_language_code(language: str | None) -> str | None:
    """ISO 639-1 code of the videos' language, or None when it is unknown."""

    return _CONTENT_LANGUAGE_CODES.get(str(language or "").strip().casefold())


def unescape_result(result: dict[str, Any]) -> dict[str, Any]:
    """Decode the HTML entities search.list puts in text fields.

    "Hidden Details &amp; Easter Eggs" reached the writer's prompt as-is, and
    the model copied "&amp;" into a generated title.
    """

    for field in _ESCAPED_TEXT_FIELDS:
        value = result.get(field)
        if isinstance(value, str) and "&" in value:
            result[field] = html.unescape(value)
    return result


def _quota_date() -> date:
    return datetime.now(_QUOTA_ZONE).date()


class _KeyRotation:
    """Which key of a pool to try first, shared by every client of that pool.

    Clients are built per request. While each kept its own index, every request
    spent a failing call on an exhausted key 1 before moving on to key 2.
    Concurrent updates need no lock: a lost one costs at most one failing call.
    """

    def __init__(self) -> None:
        self.active_index = 0
        self.quota_date = _quota_date()


_ROTATIONS: dict[tuple[str, ...], _KeyRotation] = {}
_ROTATIONS_LOCK = threading.Lock()


class YouTubeClient:
    """YouTube Data API v3 client with key rotation and quota-aware fallback."""

    _SEARCH_URL = "https://www.googleapis.com/youtube/v3/search"
    _VIDEOS_URL = "https://www.googleapis.com/youtube/v3/videos"
    _CHANNELS_URL = "https://www.googleapis.com/youtube/v3/channels"
    _PLAYLIST_ITEMS_URL = "https://www.googleapis.com/youtube/v3/playlistItems"
    _REGIONS_URL = "https://www.googleapis.com/youtube/v3/i18nRegions"
    # Short-window limits clear within seconds; the daily quota does not, so
    # only these reasons are retried.
    _BURST_LIMIT_REASONS = {"rateLimitExceeded", "userRateLimitExceeded"}
    # The project's daily quota is spent: nothing but the reset at midnight Pacific time clears these.
    _DAILY_QUOTA_REASONS = {"quotaExceeded", "dailyLimitExceeded"}
    # Google's transient server errors ("backendError", "serviceUnavailable"), also retried.
    _SERVER_ERRORS = {500, 502, 503, 504}
    # Reasons that condemn the key or its project rather than the request, so
    # another key can succeed. Every "API_KEY_*" detail reason counts too. A bare
    # 403 "forbidden" is about the request and would fail on every key.
    _KEY_REASONS = {
        "quotaExceeded", "dailyLimitExceeded", "rateLimitExceeded", "userRateLimitExceeded",
        "accessNotConfigured", "keyInvalid", "keyExpired", "ipRefererBlocked", "SERVICE_DISABLED",
    }
    _RATE_LIMIT_RETRIES = 2
    # Each search attempt is one of the day's 100 searches, failed or not.
    _SEARCH_SERVER_ERROR_RETRIES = 1
    _RATE_LIMIT_BACKOFF_SECONDS = 1.0
    _MAX_REASON_LENGTH = 120

    def __init__(self, api_keys: List[str], timeout_seconds: int, *, database_path: str | None = None) -> None:
        self._api_keys = list(api_keys)
        self._timeout = timeout_seconds
        # Every request sent is counted against its key's quota, by default in the app's database.
        self._ledger = QuotaLedger(database_path or get_settings().database_path)
        self._last_warning: str | None = None
        self._uploads_playlists: dict[str, str] = {}
        with _ROTATIONS_LOCK:
            self._rotation = _ROTATIONS.setdefault(tuple(self._api_keys), _KeyRotation())

    def search_videos(
        self,
        query: str,
        max_results: int = 25,
        raise_on_error: bool = False,
        *,
        region_code: str | None = None,
        relevance_language: str | None = None,
        video_duration: str | None = None,
    ) -> List[dict[str, Any]]:
        """Search results with their video and channel statistics.

        One search.list call whatever the page size (up to 50), then one
        videos.list and one channels.list call of 1 unit each for the whole
        page. ``video_duration`` is YouTube's videoDuration filter ("short" is
        under four minutes, "medium" 4-20, "long" over 20; one value a call):
        a page of long videos used to be fetched for a Short and mostly dropped.

        ``captured_at`` on a row says when both lookups returned its statistics.
        A row without it has gaps from a failed lookup, which are not zeros.
        """

        self._last_warning = None

        if not self._api_keys:
            logger.warning("YouTube API key not set; returning empty results")
            self._last_warning = "YouTube API key is missing."
            return []

        params: dict[str, Any] = {
            "part": "snippet",
            "q": query,
            "type": "video",
            # Above 50 search.list fails with HTTP 400, and the failure still counts as a search.
            "maxResults": max(1, min(int(max_results), 50)),
            "order": "relevance",
        }
        if region_code:
            params["regionCode"] = region_code
        if relevance_language:
            params["relevanceLanguage"] = relevance_language
        if video_duration:
            params["videoDuration"] = video_duration
        payload = self._request_json(self._SEARCH_URL, params, raise_on_error=raise_on_error)
        if not payload:
            return []

        items = payload.get("items", [])
        results: List[dict[str, Any]] = []

        for item in items:
            # A search result's id is an object; anything else names no video.
            item_id = item.get("id")
            video_id = item_id.get("videoId") if isinstance(item_id, dict) else None
            snippet = item.get("snippet") or {}

            if not video_id:
                continue
            # A scheduled premiere or stream has no views yet; its zero would read as a topic nobody watches.
            if snippet.get("liveBroadcastContent") == "upcoming":
                continue

            results.append(unescape_result(
                {
                    "video_id": video_id,
                    "channel_id": snippet.get("channelId"),
                    "title": snippet.get("title"),
                    "description": snippet.get("description"),
                    "channel_title": snippet.get("channelTitle"),
                    "published_at": snippet.get("publishedAt"),
                    "thumbnails": snippet.get("thumbnails", {}),
                }
            ))

        return self._attach_statistics(results, raise_on_error=raise_on_error)

    def attach_statistics(self, rows: List[dict[str, Any]]) -> List[dict[str, Any]]:
        """Rows of an earlier search with their statistics looked up again.

        Two 1-unit lookups: a search whose statistics lookup failed no longer
        has to be repeated, spending another of the day's searches, to fill the gaps.
        """

        self._last_warning = None
        results = [dict(row) for row in rows]
        if not self._api_keys:
            self._last_warning = "YouTube API key is missing."
            return results
        return self._attach_statistics(results)

    def _attach_statistics(
        self,
        results: List[dict[str, Any]],
        raise_on_error: bool = False,
    ) -> List[dict[str, Any]]:
        video_ids = [entry["video_id"] for entry in results]
        channel_ids = [entry["channel_id"] for entry in results if entry.get("channel_id")]
        stats = self._fetch_video_stats(video_ids, raise_on_error=raise_on_error)
        # Without video statistics no row can be complete and the next run looks
        # both up again, so a channel lookup now would spend a unit for nothing.
        channel_stats = None if stats is None else self._fetch_channel_stats(channel_ids, raise_on_error=raise_on_error)
        captured_at = datetime.now(timezone.utc).isoformat()
        for entry in results:
            stats_entry = stats.get(entry["video_id"]) if stats is not None else None
            channel_entry = channel_stats.get(entry.get("channel_id")) if channel_stats is not None else None
            entry["view_count"] = (stats_entry or {}).get("viewCount")
            entry["like_count"] = (stats_entry or {}).get("likeCount")
            entry["comment_count"] = (stats_entry or {}).get("commentCount")
            entry["duration"] = (stats_entry or {}).get("duration")
            # Kept beside the search's own short "description", which every reader still uses.
            entry["tags"] = (stats_entry or {}).get("tags")
            entry["full_description"] = (stats_entry or {}).get("full_description")
            entry["default_audio_language"] = (stats_entry or {}).get("default_audio_language")
            # A hidden subscriber count is unknown, not zero subscribers.
            hidden = bool((channel_entry or {}).get("hiddenSubscriberCount"))
            entry["subscriber_count"] = None if hidden else (channel_entry or {}).get("subscriberCount")
            entry["channel_video_count"] = (channel_entry or {}).get("videoCount")
            entry["captured_at"] = captured_at if stats_entry is not None and channel_entry is not None else None

        return results

    def get_channel(self, channel_id: str, *, raise_on_error: bool = False) -> dict[str, Any] | None:
        """Resolve one public channel using the read-only Data API key."""
        if not self._api_keys:
            self._last_warning = "YouTube API key is missing."
            return None
        payload = self._request_json(self._CHANNELS_URL, {
            "part": "snippet,statistics,contentDetails", "id": channel_id,
        }, raise_on_error=raise_on_error)
        items = payload.get("items", []) if payload else []
        if not items:
            return None
        item = items[0]
        snippet, stats = item.get("snippet") or {}, item.get("statistics") or {}
        uploads = ((item.get("contentDetails") or {}).get("relatedPlaylists") or {}).get("uploads")
        if uploads:
            self._uploads_playlists[channel_id] = uploads
        return {
            "channel_id": item.get("id"), "title": snippet.get("title"),
            "description": snippet.get("description"), "thumbnail_url": _thumbnail_url(snippet.get("thumbnails")),
            # A hidden subscriber count is unknown, not zero subscribers.
            "subscriber_count": None if stats.get("hiddenSubscriberCount") else stats.get("subscriberCount"),
            "video_count": stats.get("videoCount"),
            "view_count": stats.get("viewCount"), "hidden_subscriber_count": stats.get("hiddenSubscriberCount"),
            "uploads_playlist_id": uploads,
        }

    def get_video(self, video_id: str, *, raise_on_error: bool = False) -> dict[str, Any] | None:
        """Resolve one public video and its currently visible public metrics."""
        if not self._api_keys:
            self._last_warning = "YouTube API key is missing."
            return None
        videos = self._get_videos([video_id], raise_on_error=raise_on_error)
        return videos[0] if videos else None

    def get_video_resource(self, video_id: str, *, raise_on_error: bool = False) -> dict[str, Any] | None:
        """One public video as the API returns it, or None when YouTube has none for the ID.

        ``get_video`` flattens the record and drops its tags, category, the two
        language settings, the captions flag and the made-for-kids status. The
        video check reads those, and videos.list is 1 unit whatever the parts.
        """
        if not self._api_keys:
            self._last_warning = "YouTube API key is missing."
            return None
        payload = self._request_json(self._VIDEOS_URL, {
            "part": "snippet,statistics,contentDetails,status,topicDetails", "id": video_id,
        }, raise_on_error=raise_on_error, object_items=True)
        items = payload.get("items", []) if payload else []
        if not items:
            return None
        item = items[0]
        snippet = item.get("snippet")
        if item.get("id") != video_id or not isinstance(snippet, dict) or not isinstance(snippet.get("title"), str):
            # A record without a snippet and title, or one for another video, is not this video's
            # record: a failed lookup, never a report on "a video with no title".
            self._last_warning = _MALFORMED_WARNING
            if raise_on_error:
                raise MalformedYouTubeResponse(_MALFORMED_WARNING)
            return None
        return item

    def get_channel_resource(self, channel_id: str, *, raise_on_error: bool = False) -> dict[str, Any] | None:
        """One public channel as the API returns it (1 unit), or None when it cannot be read.

        Adds what ``get_channel`` leaves out: the country, and the keywords in brandingSettings.
        """
        if not self._api_keys:
            self._last_warning = "YouTube API key is missing."
            return None
        payload = self._request_json(self._CHANNELS_URL, {
            "part": "snippet,statistics,contentDetails,brandingSettings,status", "id": channel_id,
        }, raise_on_error=raise_on_error)
        items = payload.get("items", []) if payload else []
        if not items:
            return None
        uploads = ((items[0].get("contentDetails") or {}).get("relatedPlaylists") or {}).get("uploads")
        if uploads:
            # list_channel_videos then needs no second channels.list call.
            self._uploads_playlists[channel_id] = uploads
        return items[0]

    def _get_videos(self, video_ids: list[str], *, raise_on_error: bool = False) -> list[dict[str, Any]]:
        if not video_ids:
            return []
        payload = self._request_json(self._VIDEOS_URL, {
            "part": "snippet,statistics,contentDetails", "id": ",".join(video_ids),
        }, raise_on_error=raise_on_error)
        items = payload.get("items", []) if payload else []
        results = []
        for item in items:
            snippet, stats, details = (item.get("snippet") or {}, item.get("statistics") or {},
                                       item.get("contentDetails") or {})
            results.append({
            "video_id": item.get("id"), "channel_id": snippet.get("channelId"),
            "channel_title": snippet.get("channelTitle"), "title": snippet.get("title"),
            "description": snippet.get("description"), "published_at": snippet.get("publishedAt"),
            "default_language": snippet.get("defaultLanguage") or snippet.get("defaultAudioLanguage"),
            "duration": details.get("duration"), "view_count": stats.get("viewCount"),
            "like_count": stats.get("likeCount"), "comment_count": stats.get("commentCount"),
            "thumbnails": snippet.get("thumbnails", {}),
            })
        return results

    def list_channel_videos(self, channel_id: str, max_results: int = 20, *, raise_on_error: bool = False) -> list[dict[str, Any]]:
        """Return recent public uploads for an observational channel baseline.

        Reads the channel's uploads playlist, newest first, for 1 unit a page.
        search.list by channelId spent one of the day's searches and is known to miss uploads.
        """
        if not self._api_keys:
            self._last_warning = "YouTube API key is missing."
            return []
        playlist_id = self._uploads_playlists.get(channel_id) or self._uploads_playlist(channel_id, raise_on_error=raise_on_error)
        if not playlist_id:
            return []
        payload = self._request_json(self._PLAYLIST_ITEMS_URL, {
            "part": "contentDetails", "playlistId": playlist_id, "maxResults": max(1, min(max_results, 50)),
        }, raise_on_error=raise_on_error)
        items = payload.get("items", []) if payload else []
        ids = [str((item.get("contentDetails") or {}).get("videoId") or "") for item in items]
        return self._get_videos([video_id for video_id in ids if video_id], raise_on_error=raise_on_error)

    def _uploads_playlist(self, channel_id: str, *, raise_on_error: bool = False) -> str | None:
        # get_channel remembers the playlist; this lookup serves callers that skip it.
        payload = self._request_json(self._CHANNELS_URL, {
            "part": "contentDetails", "id": channel_id,
        }, raise_on_error=raise_on_error)
        items = payload.get("items", []) if payload else []
        uploads = ((items[0].get("contentDetails") or {}).get("relatedPlaylists") or {}).get("uploads") if items else None
        if uploads:
            self._uploads_playlists[channel_id] = uploads
        return uploads

    def ping(self) -> None:
        """Prove that a key and the network work, for one quota unit.

        Raises on failure. The health check used to run a search, one of the day's few.
        """

        self._last_warning = None
        self._request_json(self._REGIONS_URL, {"part": "snippet"}, raise_on_error=True)

    def _fetch_video_stats(
        self,
        video_ids: List[str],
        raise_on_error: bool = False,
    ) -> dict[str, dict[str, Any]] | None:
        """Statistics by video ID, or None when the lookup failed."""

        if not video_ids:
            return {}

        payload = self._request_json(
            self._VIDEOS_URL,
            {
                # snippet costs nothing extra: videos.list is 1 unit whatever the parts.
                "part": "snippet,statistics,contentDetails",
                "id": ",".join(video_ids),
            },
            raise_on_error=raise_on_error,
        )
        if not payload:
            return None

        stats_map: dict[str, dict[str, Any]] = {}
        for item in payload.get("items", []):
            video_id = item.get("id")
            statistics = item.get("statistics") or {}
            content_details = item.get("contentDetails") or {}
            snippet = item.get("snippet") or {}
            if video_id:
                stats_map[video_id] = {
                    **statistics,
                    "duration": content_details.get("duration"),
                    "tags": snippet.get("tags"),
                    "full_description": snippet.get("description"),
                    "default_audio_language": snippet.get("defaultAudioLanguage"),
                }

        return stats_map

    def _fetch_channel_stats(
        self,
        channel_ids: List[str],
        raise_on_error: bool = False,
    ) -> dict[str, dict[str, Any]] | None:
        """Statistics by channel ID, or None when the lookup failed."""

        if not channel_ids:
            return {}

        unique_channel_ids = list(dict.fromkeys(channel_ids))
        payload = self._request_json(
            self._CHANNELS_URL,
            {
                "part": "statistics",
                "id": ",".join(unique_channel_ids),
            },
            raise_on_error=raise_on_error,
        )
        if not payload:
            return None

        stats_map: dict[str, dict[str, Any]] = {}
        for item in payload.get("items", []):
            channel_id = item.get("id")
            statistics = item.get("statistics") or {}
            if channel_id:
                stats_map[channel_id] = statistics

        return stats_map

    def _request_json(
        self,
        url: str,
        params: dict[str, Any],
        raise_on_error: bool = False,
        *,
        object_items: bool = False,
    ) -> dict[str, Any]:
        """The JSON object YouTube answered with, or {} for a failed request.

        ``object_items`` is for a lookup of one named record: an ``items`` entry
        that is not an object (null, a string) then makes the whole answer
        malformed instead of being skipped, so it is not read as "no such video".
        """

        self._refresh_quota_window()
        last_error: Exception | None = None
        warnings: list[str] = []
        start_index = self._rotation.active_index

        for offset in range(len(self._api_keys)):
            key_index = (start_index + offset) % len(self._api_keys)

            try:
                response = self._get_with_backoff(url, params, key_index)
                self._rotation.active_index = key_index
                if warnings:
                    self._last_warning = " ".join(warnings)
                try:
                    raw = response.json()
                    payload = well_formed_payload(raw)
                    if object_items and payload is not None and isinstance(raw.get("items"), list) and any(
                        not isinstance(item, dict) for item in raw["items"]
                    ):
                        payload = None
                except RecursionError:  # JSON nested deeper than the parser will follow
                    payload = None
                except ValueError as exc:  # not JSON at all (a captive portal's page, a cut-off body)
                    if isinstance(exc, requests.RequestException):
                        raise
                    payload = None
                if payload is None:
                    # HTTP 200, but not the documented object: a failed lookup, never a crash.
                    raise MalformedYouTubeResponse(_MALFORMED_WARNING)
                return payload
            except requests.HTTPError as exc:
                last_error = exc
                reason = self._extract_error_reason(exc.response)
                if self._should_rotate_key(exc.response, self._error_reasons(exc.response)):
                    warnings.append(
                        f"API key {key_index + 1} hit {reason or 'a quota/access issue'}; switched to next key."
                    )
                    logger.warning("Rotating YouTube API key due to %s", reason or "quota/access issue")
                    continue
                # A 4xx Response is falsy, so test for None explicitly.
                status = exc.response.status_code if exc.response is not None else "unknown"
                logger.warning("YouTube request failed with HTTP status %s: %s", status, reason or "unknown error")
                self._last_warning = f"YouTube API request failed: {reason or 'unknown error'}"
                if raise_on_error:
                    raise
                return {}
            except requests.RequestException as exc:
                last_error = exc
                logger.warning("YouTube request failed: %s", type(exc).__name__)
                self._last_warning = (
                    _MALFORMED_WARNING if isinstance(exc, MalformedYouTubeResponse)
                    else "YouTube API request failed. Check the network connection."
                )
                if raise_on_error:
                    raise
                return {}

        # Each key's note says "switched to next key"; the last one had none to switch to.
        self._last_warning = " ".join([*warnings, "All YouTube API keys failed."])
        if raise_on_error and last_error is not None:
            raise last_error
        return {}

    def _get_with_backoff(self, url: str, params: dict[str, Any], key_index: int) -> requests.Response:
        """GET once, retrying briefly when YouTube reports a burst rate limit or a server error.

        A research run fires several searches back to back; without a retry a
        momentary "rateLimitExceeded" silently dropped that query's evidence.
        A search gets one retry for a server error, the 1-unit lookups two.
        The key travels in a header: in the URL, requests copied it into the
        text of every exception.

        Every request sent is counted against its key's slot, refusals and retries included.
        """

        headers = {"X-Goog-Api-Key": self._api_keys[key_index]}
        source = api_key_source(key_index + 1)
        method = f"{url.rsplit('/', 1)[-1]}.list"  # ".../youtube/v3/search" -> "search.list"
        for attempt in range(self._RATE_LIMIT_RETRIES + 1):
            try:
                response = requests.get(url, params=params, headers=headers, timeout=self._timeout)
            except requests.ReadTimeout:
                # Sent, but the answer never came: YouTube may well have counted it.
                self._ledger.record(source, method)
                raise
            self._ledger.record(source, method)
            server_error = response.status_code in self._SERVER_ERRORS
            retries = (self._SEARCH_SERVER_ERROR_RETRIES if server_error and method == "search.list"
                       else self._RATE_LIMIT_RETRIES)
            if response.status_code in {403, 429, *self._SERVER_ERRORS} and attempt < retries:
                if response.status_code != 403 or self._BURST_LIMIT_REASONS & set(self._error_reasons(response)):
                    time.sleep(self._RATE_LIMIT_BACKOFF_SECONDS * (attempt + 1))
                    continue
            response.raise_for_status()
            return response
        raise AssertionError("unreachable")  # the final attempt returns or raises

    def _refresh_quota_window(self) -> None:
        current_date = _quota_date()
        if current_date > self._rotation.quota_date:
            self._rotation.active_index = 0
            self._rotation.quota_date = current_date
            # Logged, not warned: a new quota day says nothing about this research.
            logger.info("YouTube quota day rolled over; API key 1 is tried first again.")

    @staticmethod
    def _error_reasons(response: requests.Response | None) -> list[str]:
        """Reason codes in a Google API error body, the most specific first.

        An invalid or expired key is HTTP 400 "badRequest" in the classic
        ``errors`` list; only the ErrorInfo detail ("API_KEY_INVALID") names it.
        """

        try:
            error = response.json().get("error")
        except (AttributeError, ValueError, RecursionError):  # no response, a list, an HTML error page, endless nesting
            return []
        if not isinstance(error, dict):
            return []
        items = [*(error.get("details") or []), *(error.get("errors") or [])]
        return [str(item["reason"]) for item in items if isinstance(item, dict) and item.get("reason")]

    def _extract_error_reason(self, response: requests.Response | None) -> str | None:
        """A short reason fit for a log line or a user-facing warning."""

        if response is None:
            return None
        reasons = self._error_reasons(response)
        if reasons:
            return reasons[0]
        try:
            message = str((response.json().get("error") or {}).get("message") or "")
        except (AttributeError, ValueError, RecursionError):
            # Proxies and outages answer with an HTML page, which no warning should repeat.
            return f"HTTP {response.status_code}"
        return message[: self._MAX_REASON_LENGTH] or None

    def _should_rotate_key(self, response: requests.Response | None, reasons: list[str]) -> bool:
        if response is None or len(self._api_keys) <= 1:
            return False
        if response.status_code == 429:
            return True
        # An invalid or expired key answers HTTP 400, so a 400 can be the key's fault too.
        return response.status_code in {400, 403} and any(
            reason in self._KEY_REASONS or reason.startswith("API_KEY_") for reason in reasons
        )

    def runtime_state(self) -> dict[str, Any]:
        return {
            "active_key_index": self._rotation.active_index + 1 if self._api_keys else None,
            "available_key_count": len(self._api_keys),
            "warning": self._last_warning,
            "quota_date": self._rotation.quota_date.isoformat(),
        }


def daily_quota_exhausted(error: BaseException | None, warning: str | None) -> bool:
    """Whether a failed request ended because the day's quota is used up.

    ``error`` is what a ``raise_on_error`` call raised and ``warning`` is
    ``runtime_state()["warning"]`` straight after it. The error carries the
    reasons of the last key tried; the warning names the reason of each key
    tried before it ("API key 1 hit quotaExceeded; switched to next key.").
    A key that met a short-window limit may answer again within seconds, so a
    failure with one of those is not an exhausted day.
    """

    reasons = set(YouTubeClient._error_reasons(getattr(error, "response", None)))
    reasons.update(re.findall(r"[A-Za-z_]+", warning or ""))
    if reasons & YouTubeClient._BURST_LIMIT_REASONS:
        return False
    return bool(reasons & YouTubeClient._DAILY_QUOTA_REASONS)
