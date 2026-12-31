"""POST /api/video-check: link parsing, the error envelope, quota cost and the cache."""
from __future__ import annotations

import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from unittest.mock import MagicMock, patch

import requests
from fastapi.testclient import TestClient

from win_engine.api import video_check_routes
from win_engine.api.app import create_app
from win_engine.api.video_check_routes import parse_video_id
from win_engine.core.config import Settings
from win_engine.ingestion import youtube_client
from win_engine.ingestion.youtube_client import YouTubeClient

NOW = datetime(2026, 12, 24, 7, 0, tzinfo=timezone.utc)
VIDEO_ID = "ySFJOI7G5a0"
CHANNEL_ID = "UCnewchannel0000000000000"
API_KEY = "test-key-never-sent-anywhere"
VIDEOS, CHANNELS, PLAYLIST_ITEMS = YouTubeClient._VIDEOS_URL, YouTubeClient._CHANNELS_URL, YouTubeClient._PLAYLIST_ITEMS_URL


def video_resource(**snippet) -> dict:
    return {
        "id": VIDEO_ID,
        "snippet": {
            "publishedAt": "2026-12-23T18:00:00Z", "channelId": CHANNEL_ID, "channelTitle": "New Facts Channel",
            "title": "What an all-nighter does inside your body #shorts",
            "description": "One night without sleep changes more than your mood.\n\n#sleep #shorts",
            "tags": ["all nighter", "தூக்கம்", "yt", "shorts"], "categoryId": "22",
            "defaultLanguage": "en", "defaultAudioLanguage": "ta", **snippet,
        },
        "statistics": {"viewCount": "2", "likeCount": "0", "commentCount": "0"},
        "contentDetails": {"duration": "PT48S", "caption": "false"},
        "status": {"privacyStatus": "public", "madeForKids": False},
    }


def channel_resource(videos: str = "1", subscribers: str = "8") -> dict:
    return {
        "id": CHANNEL_ID,
        "snippet": {"title": "New Facts Channel", "description": ""},
        "statistics": {"subscriberCount": subscribers, "videoCount": videos},
        "contentDetails": {"relatedPlaylists": {"uploads": "UUnewchannel"}},
        "brandingSettings": {"channel": {}},
    }


def flat_upload(video_id: str, views: int) -> dict:
    return {"video_id": video_id, "channel_id": CHANNEL_ID, "title": video_id, "description": "",
            "published_at": "2026-11-01T00:00:00Z", "duration": "PT40S", "view_count": str(views)}


class FakeClient:
    """Stands in for YouTubeClient; records every lookup so tests can count quota."""

    def __init__(self, video: Any = None, channel: Any = None, uploads: Any = None, *, rich: bool = True) -> None:
        self.video, self.channel, self.uploads = video, channel, uploads
        self.calls: list[str] = []
        self.warning: str | None = None
        if rich:
            self.get_video_resource = lambda video_id, *, raise_on_error=False: self._answer("video", self.video)
            self.get_channel_resource = lambda channel_id, *, raise_on_error=False: self._answer("channel", self.channel)

    def _answer(self, name: str, value: Any) -> Any:
        self.calls.append(name)
        if isinstance(value, Exception):
            raise value
        return value

    def get_video(self, video_id: str, *, raise_on_error: bool = False) -> Any:
        return self._answer("video", self.video)

    def get_channel(self, channel_id: str, *, raise_on_error: bool = False) -> Any:
        return self._answer("channel", self.channel)

    def list_channel_videos(self, channel_id: str, max_results: int = 20, *, raise_on_error: bool = False) -> Any:
        return self._answer("uploads", self.uploads)

    def runtime_state(self) -> dict[str, Any]:
        return {"warning": self.warning}


class ParseVideoIdTests(unittest.TestCase):
    def test_links_and_ids_that_name_a_video(self):
        for value in (
            VIDEO_ID,
            f"  {VIDEO_ID}  ",
            f"https://youtube.com/shorts/{VIDEO_ID}?feature=share",
            f"https://www.youtube.com/shorts/{VIDEO_ID}",
            f"https://www.youtube.com/shorts/{VIDEO_ID}/",
            f"https://youtu.be/{VIDEO_ID}",
            f"https://youtu.be/{VIDEO_ID}?si=AbCdEf123&t=4",
            f"https://www.youtube.com/watch?v={VIDEO_ID}",
            f"https://www.youtube.com/watch?v={VIDEO_ID}&t=10s&list=PL123",
            f"https://www.youtube.com/watch?feature=share&v={VIDEO_ID}",
            f"https://m.youtube.com/watch?v={VIDEO_ID}",
            f"https://music.youtube.com/watch?v={VIDEO_ID}",
            f"http://youtube.com/watch?v={VIDEO_ID}",
            f"youtube.com/shorts/{VIDEO_ID}",
            f"www.youtube.com/watch?v={VIDEO_ID}#t=5",
            f"https://www.youtube.com/embed/{VIDEO_ID}",
            f"https://www.youtube.com/live/{VIDEO_ID}?si=x",
            f"HTTPS://WWW.YOUTUBE.COM/shorts/{VIDEO_ID}",
            f"https://WWW.YouTube.com/Shorts/{VIDEO_ID}",
            f"https://www.youtube.com/Watch?v={VIDEO_ID}",
            f"https://youtu.be/{VIDEO_ID}&t=5",
            f"https://studio.youtube.com/video/{VIDEO_ID}/edit",
            f"https://studio.youtube.com/video/{VIDEO_ID}/analytics/tab-reach_viewers/period-default",
        ):
            with self.subTest(value=value):
                self.assertEqual(parse_video_id(value), VIDEO_ID)

    def test_everything_else_is_refused(self):
        for value in (
            "",
            "   ",
            "short",
            VIDEO_ID + "x",                                           # twelve characters: not cut to eleven
            VIDEO_ID[:-1],
            "ySFJOI7G5a!",
            f"https://youtube.com/shorts/{VIDEO_ID}extra",
            f"https://www.youtube.com/watch?v={VIDEO_ID}extra",
            "https://www.youtube.com/watch",
            "https://www.youtube.com/watch?v=",
            "https://www.youtube.com/",
            "https://www.youtube.com/@somechannel",
            "https://www.youtube.com/channel/UCnewchannel0000000000000",
            f"https://www.youtube.com/playlist?list={VIDEO_ID}",
            f"https://www.youtube.com/results?search_query={VIDEO_ID}",
            f"https://vimeo.com/{VIDEO_ID}",
            f"https://evil.example/watch?v={VIDEO_ID}",
            f"https://evil.example/?u=https://youtu.be/{VIDEO_ID}",   # contains a YouTube link, is not one
            f"https://youtube.com.evil.example/shorts/{VIDEO_ID}",
            f"https://youtube.com@evil.example/shorts/{VIDEO_ID}",
            f"https://notyoutube.com/shorts/{VIDEO_ID}",
            f"https://youtu.be.evil.example/{VIDEO_ID}",
            f"https://youtu.be/{VIDEO_ID}/extra",
            f"https://youtu.be/{VIDEO_ID}x&t=5",
            f"https://studio.youtube.com/channel/{VIDEO_ID}",
            f"https://studio.youtube.com.evil.example/video/{VIDEO_ID}/edit",
            f"ftp://youtube.com/shorts/{VIDEO_ID}",
            f"javascript://youtube.com/shorts/{VIDEO_ID}",
            f"https://[youtube.com/shorts/{VIDEO_ID}",
            f"https://youtube.com/shorts/{VIDEO_ID} and more text",
            f"watch this https://youtu.be/{VIDEO_ID}",
            None,
        ):
            with self.subTest(value=value):
                self.assertIsNone(parse_video_id(value))


class _RouteTestCase(unittest.TestCase):
    settings_overrides: dict[str, Any] = {}

    def setUp(self) -> None:
        self.dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.dir.cleanup)
        self.database = Path(self.dir.name) / "video-check.db"
        self.settings = Settings(
            database_path=str(self.database), allowed_hosts="testserver", app_environment="development",
            youtube_api_key=API_KEY, **self.settings_overrides,
        )
        for target in (
            patch.object(video_check_routes, "get_settings", return_value=self.settings),
            patch("win_engine.core.config.get_settings", return_value=self.settings),
            patch.object(video_check_routes, "_utcnow", return_value=NOW),
        ):
            target.start()
            self.addCleanup(target.stop)
        video_check_routes.clear_cache()
        self.addCleanup(video_check_routes.clear_cache)
        app = create_app()
        # The integrator includes the router in create_app; until then the test adds it.
        if not any(getattr(route, "path", "") == "/api/video-check" for route in app.routes):
            app.include_router(video_check_routes.router)
        self.client = TestClient(app, raise_server_exceptions=False)

    def use(self, fake: FakeClient) -> FakeClient:
        patcher = patch.object(video_check_routes, "_public_client", return_value=fake)
        self.factory = patcher.start()
        self.addCleanup(patcher.stop)
        return fake

    def check(self, url: Any = f"https://youtube.com/shorts/{VIDEO_ID}?feature=share", **kwargs):
        return self.client.post("/api/video-check", json={"url": url}, **kwargs)


class HappyPathTests(_RouteTestCase):
    def test_a_shorts_link_returns_the_report(self):
        fake = self.use(FakeClient(video_resource(), channel_resource()))

        response = self.check()

        self.assertEqual(response.status_code, 200, response.text)
        body = response.json()
        self.assertEqual(set(body), {"video", "channel", "findings", "too_early", "unknowable", "checked_at", "cached"})
        self.assertEqual(body["video"]["id"], VIDEO_ID)
        self.assertEqual(body["video"]["age_hours"], 13.0)
        self.assertIs(body["too_early"], True)
        self.assertIs(body["cached"], False)
        self.assertEqual(body["channel"]["subscribers"], 8)
        ids = {finding["id"] for finding in body["findings"]}
        self.assertLessEqual({"too_early", "language_mismatch", "title_hashtag_shorts", "channel_new_or_small"}, ids)
        self.assertNotIn("not_fetched", ids)
        self.assertEqual(body["video"]["tags"], ["all nighter", "தூக்கம்", "yt", "shorts"])
        # One public video on the channel: there is nothing to compare with, so no uploads are listed.
        self.assertEqual(fake.calls, ["video", "channel"])
        self.assertIn("views_vs_channel", ids)

    def test_a_channel_with_more_videos_gets_its_recent_uploads_compared(self):
        uploads = [flat_upload(f"other{i:06d}", views) for i, views in enumerate([40, 90, 300, 1200])]
        fake = self.use(FakeClient(video_resource(), channel_resource(videos="37", subscribers="900"), uploads))

        body = self.check().json()

        self.assertEqual(fake.calls, ["video", "channel", "uploads"])
        comparison = next(finding for finding in body["findings"] if finding["id"] == "views_vs_channel")
        self.assertIn("ranks 5th of 5", comparison["detail"])
        self.assertIn("says little yet", comparison["detail"])

    def test_every_accepted_spelling_of_the_link_reaches_the_same_video(self):
        self.use(FakeClient(video_resource(), channel_resource()))
        for url in (VIDEO_ID, f"https://youtu.be/{VIDEO_ID}?si=abc", f"https://www.youtube.com/watch?v={VIDEO_ID}&t=3s"):
            with self.subTest(url=url):
                response = self.check(url)
                self.assertEqual(response.status_code, 200, response.text)
                self.assertEqual(response.json()["video"]["id"], VIDEO_ID)

    def test_the_flat_rows_of_todays_client_still_give_a_report_with_the_gaps_named(self):
        flat_video = {
            "video_id": VIDEO_ID, "channel_id": CHANNEL_ID, "channel_title": "New Facts Channel",
            "title": "What an all-nighter does inside your body #shorts", "description": "One night without sleep.",
            "published_at": "2026-12-23T18:00:00Z", "default_language": "en", "duration": "PT48S",
            "view_count": "2", "like_count": "0", "comment_count": "0", "thumbnails": {},
        }
        flat_channel = {"channel_id": CHANNEL_ID, "title": "New Facts Channel", "description": "",
                        "subscriber_count": "8", "video_count": "1", "hidden_subscriber_count": None}
        fake = self.use(FakeClient(flat_video, flat_channel, rich=False))

        body = self.check().json()

        self.assertEqual(fake.calls, ["video", "channel"])
        ids = {finding["id"] for finding in body["findings"]}
        self.assertIn("not_fetched", ids)
        self.assertIsNone(body["video"]["tags"])
        self.assertIsNone(body["video"]["audio_language"])
        self.assertIs(body["too_early"], True)

    def test_the_report_is_not_stored_anywhere_but_the_memory_cache(self):
        self.use(FakeClient(video_resource(), channel_resource()))
        self.assertEqual(self.check().status_code, 200)
        self.assertFalse(self.database.exists())
        # The module has no way to reach the app's tables: the only database write is the client's quota count.
        for store in ("HistoryStore", "IntelligenceStore", "SettingsStore", "AiShortsStore"):
            self.assertFalse(hasattr(video_check_routes, store), store)

    def test_the_client_is_built_from_api_keys_only(self):
        with patch.object(video_check_routes, "YouTubeClient") as client_class:
            client_class.return_value = FakeClient(video_resource(), channel_resource())
            self.assertEqual(self.check().status_code, 200)
        client_class.assert_called_once_with([API_KEY], self.settings.request_timeout_seconds, database_path=str(self.database))
        self.assertFalse(hasattr(video_check_routes, "YouTubeChannelService"))


class SoftFailureTests(_RouteTestCase):
    def test_a_channel_that_cannot_be_read_does_not_fail_the_check_or_spend_more_quota(self):
        for channel in (None, requests.ConnectionError("down")):
            with self.subTest(channel=channel):
                video_check_routes.clear_cache()
                fake = self.use(FakeClient(video_resource(), channel, [flat_upload("other000001", 5)]))
                body = self.check().json()
                self.assertEqual(fake.calls, ["video", "channel"])
                self.assertIn("channel_unavailable", {finding["id"] for finding in body["findings"]})
                self.assertIsNone(body["channel"]["subscribers"])

    def test_uploads_that_cannot_be_listed_are_reported_as_unknown_not_as_none(self):
        for uploads in ([], requests.Timeout("slow")):
            with self.subTest(uploads=uploads):
                video_check_routes.clear_cache()
                self.use(FakeClient(video_resource(), channel_resource(videos="37"), uploads))
                body = self.check().json()
                self.assertNotIn("views_vs_channel", {finding["id"] for finding in body["findings"]})
                self.assertTrue(any("were not available" in line for line in body["unknowable"]))

    def test_a_report_with_a_failed_lookup_is_kept_for_five_minutes_not_fifteen(self):
        fake = self.use(FakeClient(video_resource(), None))
        with patch("win_engine.ingestion.cache.time.time", return_value=3_000_000.0):
            first = self.check().json()
        self.assertIn("channel_unavailable", {finding["id"] for finding in first["findings"]})
        fake.channel = channel_resource()
        with patch("win_engine.ingestion.cache.time.time", return_value=3_000_000.0 + 5 * 60 - 1):
            self.assertIs(self.check().json()["cached"], True)
        with patch("win_engine.ingestion.cache.time.time", return_value=3_000_000.0 + 5 * 60):
            again = self.check().json()
        self.assertIs(again["cached"], False)
        self.assertEqual(again["channel"]["subscribers"], 8)

    def test_an_answer_that_is_not_a_record_is_not_found_rather_than_a_crash(self):
        self.use(FakeClient(["x"], channel_resource()))
        self.assertEqual(self.check().status_code, 404)
        video_check_routes.clear_cache()
        self.use(FakeClient(video_resource(), ["x"]))
        body = self.check().json()
        self.assertIn("channel_unavailable", {finding["id"] for finding in body["findings"]})

    def test_a_video_without_a_channel_id_skips_the_channel(self):
        video = video_resource()
        del video["snippet"]["channelId"]
        fake = self.use(FakeClient(video, channel_resource()))
        self.assertEqual(self.check().status_code, 200)
        self.assertEqual(fake.calls, ["video"])


class ErrorTests(_RouteTestCase):
    # The route is a costly path now (8 requests a minute by default); these tests send more than
    # that to read each refusal, and the limit itself is covered by RateLimitTests.
    settings_overrides = {"analyze_rate_limit_max_requests": 60}

    def assert_error(self, response, status: int, code: str) -> dict:
        self.assertEqual(response.status_code, status, response.text)
        error = response.json()["error"]
        self.assertEqual(error["code"], code)
        self.assertTrue(error["request_id"])
        self.assertEqual(response.headers["X-Request-Id"], error["request_id"])
        return error

    def test_a_link_that_is_not_a_youtube_video_is_422_before_any_lookup(self):
        fake = self.use(FakeClient(video_resource(), channel_resource()))
        for url in ("https://vimeo.com/12345678901", f"https://evil.example/watch?v={VIDEO_ID}", "not a link",
                    "https://www.youtube.com/@channel", VIDEO_ID + "x"):
            with self.subTest(url=url):
                error = self.assert_error(self.check(url), 422, "http_error")
                self.assertIn("11-character video ID", error["message"])
        self.assertEqual(fake.calls, [])
        self.factory.assert_not_called()

    def test_a_malformed_body_is_a_validation_error(self):
        self.use(FakeClient(video_resource(), channel_resource()))
        for body in ({}, {"url": ""}, {"url": "   "}, {"url": None}, {"url": 12345678901}, {"url": ["a"]},
                     {"url": "x" * 301}, {"link": VIDEO_ID}):
            with self.subTest(body=body):
                self.assert_error(self.client.post("/api/video-check", json=body), 422, "validation_error")
        json_header = {"content-type": "application/json"}
        self.assert_error(self.client.post("/api/video-check", content=b"not json", headers=json_header), 422, "validation_error")
        # Bytes that are not text at all are refused by the framework (400 or 422 by the bytes), in the same envelope.
        for raw in (b"\xff\xfe", b"\xff\xfe not json", b""):
            with self.subTest(raw=raw):
                response = self.client.post("/api/video-check", content=raw, headers=json_header)
                self.assertIn(response.status_code, {400, 422})
                self.assertIn(response.json()["error"]["code"], {"http_error", "validation_error"})
        self.factory.assert_not_called()

    def test_only_post_is_served(self):
        self.assertEqual(self.client.get("/api/video-check").status_code, 405)

    def test_an_unknown_video_is_404_and_is_not_looked_up_again_at_once(self):
        fake = self.use(FakeClient(None, channel_resource()))
        error = self.assert_error(self.check(), 404, "http_error")
        self.assertIn("private, deleted or mistyped", error["message"])
        self.assert_error(self.check(f"https://youtu.be/{VIDEO_ID}"), 404, "http_error")
        self.assertEqual(fake.calls, ["video"])

    def test_no_api_key_is_503_without_building_a_client(self):
        self.settings = Settings(database_path=str(self.database), allowed_hosts="testserver", app_environment="development")
        with patch.object(video_check_routes, "get_settings", return_value=self.settings), \
                patch.object(video_check_routes, "_public_client") as factory:
            error = self.assert_error(self.check(), 503, "youtube_unavailable")
        self.assertIn("No YouTube Data API key", error["message"])
        factory.assert_not_called()

    def test_a_youtube_failure_is_502_says_why_and_is_not_cached(self):
        failed = MagicMock(status_code=403)
        fake = self.use(FakeClient(requests.HTTPError(f"403 for url ...key={API_KEY}", response=failed), channel_resource()))
        # A spent daily quota has its own answer (429 "quota_exhausted", tests/test_v3_integration_video_check.py).
        fake.warning = "YouTube API request failed: forbidden"

        error = self.assert_error(self.check(), 502, "youtube_unavailable")

        self.assertEqual(error["message"], "YouTube API request failed: forbidden")
        self.assertNotIn(API_KEY, str(error))
        # The next request tries again: a failure is not a result.
        fake.video = video_resource()
        self.assertEqual(self.check().status_code, 200)
        self.assertEqual(fake.calls, ["video", "video", "channel"])

    def test_a_network_failure_without_a_warning_still_gets_a_plain_message(self):
        self.use(FakeClient(requests.ConnectionError("no route"), None))
        error = self.assert_error(self.check(), 502, "youtube_unavailable")
        self.assertIn("could not be reached", error["message"])

    def test_a_request_from_another_website_is_refused(self):
        fake = self.use(FakeClient(video_resource(), channel_resource()))
        self.assert_error(self.check(headers={"Sec-Fetch-Site": "cross-site"}), 403, "cross_site_request")
        self.assert_error(self.check(headers={"Origin": "https://evil.example"}), 403, "cross_site_request")
        self.assertEqual(fake.calls, [])


class RateLimitTests(_RouteTestCase):
    settings_overrides = {"rate_limit_max_requests": 2, "analyze_rate_limit_max_requests": 2}

    def test_the_apps_rate_limit_covers_the_route(self):
        self.use(FakeClient(video_resource(), channel_resource()))
        self.assertEqual([self.check().status_code for _ in range(3)], [200, 200, 429])
        self.assertEqual(self.check().json()["error"]["code"], "rate_limit_exceeded")


class CacheTests(_RouteTestCase):
    def test_a_second_request_within_fifteen_minutes_costs_nothing(self):
        fake = self.use(FakeClient(video_resource(), channel_resource(videos="37"), [flat_upload("other000001", 5)] * 3))

        first = self.check().json()
        second = self.check(f"https://youtu.be/{VIDEO_ID}").json()

        self.assertEqual(fake.calls, ["video", "channel", "uploads"])
        self.assertIs(first["cached"], False)
        self.assertIs(second["cached"], True)
        self.assertEqual({**second, "cached": False}, first)
        self.factory.assert_called_once()

    def test_the_cache_is_per_video(self):
        fake = self.use(FakeClient(video_resource(), channel_resource()))
        self.check()
        fake.video = {**video_resource(), "id": "abcdefghijk"}  # each ID is answered with its own record
        self.check("abcdefghijk")
        self.assertEqual(fake.calls, ["video", "channel", "video", "channel"])

    def test_a_report_expires_after_fifteen_minutes(self):
        fake = self.use(FakeClient(video_resource(), channel_resource()))
        with patch("win_engine.ingestion.cache.time.time", return_value=1_000_000.0):
            self.check()
        with patch("win_engine.ingestion.cache.time.time", return_value=1_000_000.0 + 15 * 60 - 1):
            self.assertIs(self.check().json()["cached"], True)
        with patch("win_engine.ingestion.cache.time.time", return_value=1_000_000.0 + 15 * 60):
            self.assertIs(self.check().json()["cached"], False)
        self.assertEqual(fake.calls, ["video", "channel", "video", "channel"])

    def test_not_found_is_remembered_for_less_time_than_a_report(self):
        fake = self.use(FakeClient(None, None))
        with patch("win_engine.ingestion.cache.time.time", return_value=2_000_000.0):
            self.assertEqual(self.check().status_code, 404)
        fake.video, fake.channel = video_resource(), channel_resource()
        with patch("win_engine.ingestion.cache.time.time", return_value=2_000_000.0 + 5 * 60 - 1):
            self.assertEqual(self.check().status_code, 404)
        with patch("win_engine.ingestion.cache.time.time", return_value=2_000_000.0 + 5 * 60):
            self.assertEqual(self.check().status_code, 200)

    def test_a_cached_report_cannot_be_changed_by_a_reader(self):
        self.use(FakeClient(video_resource(), channel_resource()))
        self.check()
        video_check_routes._CACHE.get(VIDEO_ID)["findings"].clear()
        self.assertTrue(self.check().json()["findings"])


def _response(payload: dict) -> MagicMock:
    response = MagicMock(status_code=200)
    response.json.return_value = payload
    return response


class _ProposedClient(YouTubeClient):
    """The two methods this feature asks the integrator to add to YouTubeClient, word for word.

    Kept here so the addition is tested against the real client's request,
    rotation and quota code before it is applied.
    """

    def get_video_resource(self, video_id: str, *, raise_on_error: bool = False) -> dict[str, Any] | None:
        if not self._api_keys:
            self._last_warning = "YouTube API key is missing."
            return None
        payload = self._request_json(self._VIDEOS_URL, {
            "part": "snippet,statistics,contentDetails,status,topicDetails", "id": video_id,
        }, raise_on_error=raise_on_error)
        items = payload.get("items", []) if payload else []
        return items[0] if items else None

    def get_channel_resource(self, channel_id: str, *, raise_on_error: bool = False) -> dict[str, Any] | None:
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


class RealClientQuotaTests(_RouteTestCase):
    """The route against the real client, with only the HTTP call replaced."""

    def setUp(self) -> None:
        super().setUp()
        rotations = patch.dict(youtube_client._ROTATIONS, clear=True)
        rotations.start()
        self.addCleanup(rotations.stop)
        # The quota ledger is exercised by its own tests; here it must not write beside the test database.
        ledger = patch.object(youtube_client, "QuotaLedger")
        self.ledger = ledger.start()
        self.addCleanup(ledger.stop)

    def http(self, *payloads: dict) -> MagicMock:
        patcher = patch("win_engine.ingestion.youtube_client.requests.get", side_effect=[_response(item) for item in payloads])
        get = patcher.start()
        self.addCleanup(patcher.stop)
        return get

    def uploads_payloads(self) -> tuple[dict, dict]:
        playlist = {"items": [{"contentDetails": {"videoId": f"other{i:06d}"}} for i in range(3)]}
        videos = {"items": [
            {"id": f"other{i:06d}", "snippet": {"channelId": CHANNEL_ID, "title": "t", "publishedAt": "2026-11-01T00:00:00Z"},
             "statistics": {"viewCount": str(views)}, "contentDetails": {"duration": "PT30S"}}
            for i, views in enumerate([50, 400, 900])
        ]}
        return playlist, videos

    def test_todays_client_costs_four_units_and_never_puts_the_key_in_a_url(self):
        get = self.http({"items": [video_resource()]}, {"items": [channel_resource(videos="37")]}, *self.uploads_payloads())

        response = self.check()

        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual([call.args[0] for call in get.call_args_list], [VIDEOS, CHANNELS, PLAYLIST_ITEMS, VIDEOS])
        self.assertEqual(self.ledger.return_value.record.call_count, 4)
        for call in get.call_args_list:
            self.assertEqual(call.kwargs["headers"], {"X-Goog-Api-Key": API_KEY})
            self.assertNotIn(API_KEY, str(call.kwargs["params"]))
        body = response.json()
        ids = {finding["id"] for finding in body["findings"]}
        # get_video's flat row drops tags, category, languages and the captions flag, and the report says
        # so. Once YouTubeClient gains get_video_resource (see _ProposedClient) the gap closes by itself.
        self.assertEqual("not_fetched" in ids, not hasattr(YouTubeClient, "get_video_resource"))
        self.assertIn("views_vs_channel", ids)
        self.assertEqual(self.check().json()["cached"], True)
        self.assertEqual(get.call_count, 4)

    def test_a_single_video_channel_costs_two_units(self):
        get = self.http({"items": [video_resource()]}, {"items": [channel_resource(videos="1")]})
        self.assertEqual(self.check().status_code, 200)
        self.assertEqual([call.args[0] for call in get.call_args_list], [VIDEOS, CHANNELS])

    def test_an_unknown_video_costs_one_unit(self):
        get = self.http({"items": []})
        self.assertEqual(self.check().status_code, 404)
        self.assertEqual(get.call_count, 1)

    def test_the_proposed_client_methods_fill_every_field_for_the_same_four_units(self):
        get = self.http({"items": [video_resource()]}, {"items": [channel_resource(videos="37")]}, *self.uploads_payloads())
        with patch.object(video_check_routes, "YouTubeClient", _ProposedClient):
            body = self.check().json()

        self.assertEqual([call.args[0] for call in get.call_args_list], [VIDEOS, CHANNELS, PLAYLIST_ITEMS, VIDEOS])
        self.assertEqual(get.call_args_list[0].kwargs["params"],
                         {"part": "snippet,statistics,contentDetails,status,topicDetails", "id": VIDEO_ID})
        self.assertEqual(get.call_args_list[1].kwargs["params"]["part"], "snippet,statistics,contentDetails,brandingSettings,status")
        ids = {finding["id"] for finding in body["findings"]}
        self.assertNotIn("not_fetched", ids)
        self.assertLessEqual({"language_mismatch", "category", "captions_missing", "tags_fixed", "views_vs_channel"}, ids)
        self.assertEqual(body["video"]["category"], "People & Blogs")
        self.assertIs(body["channel"]["keywords_present"], False)

    def test_a_quota_refusal_from_youtube_becomes_the_error_envelope(self):
        refused = MagicMock(status_code=403)
        refused.json.return_value = {"error": {"code": 403, "message": "quota", "errors": [{"reason": "quotaExceeded"}]}}
        refused.raise_for_status.side_effect = requests.HTTPError(response=refused)
        patcher = patch("win_engine.ingestion.youtube_client.requests.get", return_value=refused)
        patcher.start()
        self.addCleanup(patcher.stop)

        response = self.check()

        # Not the generic 502: the page must be able to say the day's quota is spent.
        self.assertEqual(response.status_code, 429, response.text)
        self.assertEqual(response.json()["error"]["code"], "quota_exhausted")
        self.assertIn("midnight Pacific time", response.json()["error"]["message"])
        self.assertNotIn(API_KEY, response.text)
