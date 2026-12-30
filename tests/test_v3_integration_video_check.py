"""Video check wired into the app: the two whole-resource getters, the costly route, the quota answer.

No test here reaches YouTube: ``requests.get`` is replaced in every one, and
``tests/conftest.py`` refuses any connection a test forgets to replace.
"""
from __future__ import annotations

import sqlite3
import tempfile
import unittest
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from unittest.mock import MagicMock, call, patch

import requests
from fastapi.testclient import TestClient
from starlette.requests import Request

from win_engine.api import video_check_routes
from win_engine.api.app import create_app, is_costly
from win_engine.api.video_check_routes import YouTubeQuotaExhausted
from win_engine.core.config import Settings
from win_engine.feedback import quota_ledger
from win_engine.feedback.history_store import HistoryStore
from win_engine.feedback.quota_ledger import quota_date
from win_engine.ingestion import youtube_client
from win_engine.ingestion.youtube_client import YouTubeClient, daily_quota_exhausted
from win_engine.integrations.youtube_channel import YouTubeUnavailable

# 23:00 on 23 December in California: the quota day ends one hour later.
NOW = datetime(2026, 12, 24, 7, 0, tzinfo=timezone.utc)
NEXT_RESET = "2026-12-24T08:00:00+00:00"
VIDEO_ID = "ySFJOI7G5a0"
CHANNEL_ID = "UCnewchannel0000000000000"
UPLOADS = "UUnewchannel"
KEY, SECOND_KEY = "test-key-never-sent-anywhere", "second-test-key-never-sent"
VIDEOS, CHANNELS, PLAYLIST_ITEMS = YouTubeClient._VIDEOS_URL, YouTubeClient._CHANNELS_URL, YouTubeClient._PLAYLIST_ITEMS_URL
VIDEO_PARTS = "snippet,statistics,contentDetails,status,topicDetails"
CHANNEL_PARTS = "snippet,statistics,contentDetails,brandingSettings,status"
QUOTA_SENTENCE = (
    "The YouTube Data API daily quota is used up, so this video cannot be looked up right now. "
    "The quota resets at midnight Pacific time."
)


def video_item() -> dict:
    return {
        "kind": "youtube#video", "etag": "abc", "id": VIDEO_ID,
        "snippet": {
            "publishedAt": "2026-12-23T18:00:00Z", "channelId": CHANNEL_ID, "channelTitle": "New Facts Channel",
            "title": "What an all-nighter does inside your body #shorts",
            "description": "One night without sleep changes more than your mood.\n\n#sleep #shorts",
            "tags": ["all nighter", "yt", "shorts"], "categoryId": "22",
            "defaultLanguage": "en", "defaultAudioLanguage": "ta",
        },
        "statistics": {"viewCount": "2", "likeCount": "0", "commentCount": "0"},
        "contentDetails": {"duration": "PT48S", "caption": "false"},
        "status": {"privacyStatus": "public", "madeForKids": False},
        "topicDetails": {"topicCategories": ["https://en.wikipedia.org/wiki/Health"]},
    }


def channel_item(videos: str = "37") -> dict:
    return {
        "kind": "youtube#channel", "id": CHANNEL_ID,
        "snippet": {"title": "New Facts Channel", "description": "", "country": "IN"},
        "statistics": {"subscriberCount": "8", "videoCount": videos},
        "contentDetails": {"relatedPlaylists": {"uploads": UPLOADS}},
        "brandingSettings": {"channel": {"keywords": "facts sleep"}},
        "status": {"madeForKids": False},
    }


def uploads_pages() -> tuple[dict, dict]:
    playlist = {"items": [{"contentDetails": {"videoId": f"other{i:06d}"}} for i in range(3)]}
    videos = {"items": [
        {"id": f"other{i:06d}", "snippet": {"channelId": CHANNEL_ID, "title": "t", "publishedAt": "2026-11-01T00:00:00Z"},
         "statistics": {"viewCount": str(views)}, "contentDetails": {"duration": "PT30S"}}
        for i, views in enumerate([50, 400, 900])
    ]}
    return playlist, videos


def ok(payload: dict) -> MagicMock:
    response = MagicMock(status_code=200)
    response.json.return_value = payload
    return response


def refusal(status: int, reason: str | None = None, *, detail: str | None = None) -> MagicMock:
    """A Google API error answer; with no reason it is an HTML page, as a proxy or an outage sends."""

    response = MagicMock(status_code=status)
    if reason is None:
        response.json.side_effect = ValueError("not JSON")
    else:
        error: dict[str, Any] = {"code": status, "message": "refused", "errors": [{"reason": reason}]}
        if detail:
            error["details"] = [{"@type": "type.googleapis.com/google.rpc.ErrorInfo", "reason": detail}]
        response.json.return_value = {"error": error}
    response.raise_for_status.side_effect = requests.HTTPError(response=response)
    return response


class _HttpTestCase(unittest.TestCase):
    """Replaces the HTTP call only; rotation state is process-wide, so each test starts clean."""

    def setUp(self) -> None:
        rotations = patch.dict(youtube_client._ROTATIONS, clear=True)
        rotations.start()
        self.addCleanup(rotations.stop)
        # A retried burst limit waits between attempts; no test needs the wait itself.
        sleep = patch.object(youtube_client.time, "sleep")
        self.sleep = sleep.start()
        self.addCleanup(sleep.stop)

    def http(self, *answers: Any) -> MagicMock:
        """Answers in order; an exception in the list is raised in place of an answer."""

        patcher = patch("win_engine.ingestion.youtube_client.requests.get", side_effect=list(answers))
        get = patcher.start()
        self.addCleanup(patcher.stop)
        return get

    def http_by_key(self, answers: dict[str, Any]) -> MagicMock:
        """One answer per API key however often it is asked, so a test can say which key met what."""

        def send(url, params=None, headers=None, timeout=None):
            answer = answers[headers["X-Goog-Api-Key"]]
            if isinstance(answer, Exception):
                raise answer
            return answer

        patcher = patch("win_engine.ingestion.youtube_client.requests.get", side_effect=send)
        get = patcher.start()
        self.addCleanup(patcher.stop)
        return get

    @staticmethod
    def keys_asked(get: MagicMock) -> list[str]:
        return [sent.kwargs["headers"]["X-Goog-Api-Key"] for sent in get.call_args_list]


class _ClientTestCase(_HttpTestCase):
    def client(self, *keys: str) -> YouTubeClient:
        # The ledger is replaced so these tests read each count as it is made; LedgerTests uses the real one.
        with patch.object(youtube_client, "QuotaLedger"):
            client = YouTubeClient(list(keys), timeout_seconds=5, database_path="unused.db")
        self.record = client._ledger.record
        return client


class VideoResourceTests(_ClientTestCase):
    def test_it_asks_for_every_part_the_check_reads_and_returns_the_resource_untouched(self):
        get = self.http(ok({"items": [video_item()]}))

        video = self.client(KEY).get_video_resource(VIDEO_ID)

        self.assertEqual(video, video_item())
        get.assert_called_once_with(VIDEOS, params={"part": VIDEO_PARTS, "id": VIDEO_ID},
                                    headers={"X-Goog-Api-Key": KEY}, timeout=5)
        # The parts get_video's flat row drops are all still there.
        self.assertEqual(video["snippet"]["tags"], ["all nighter", "yt", "shorts"])
        self.assertEqual(video["snippet"]["categoryId"], "22")
        self.assertEqual(video["contentDetails"]["caption"], "false")
        self.assertIs(video["status"]["madeForKids"], False)
        self.assertIn("topicDetails", video)

    def test_one_lookup_is_one_unit_on_the_key_that_sent_it(self):
        self.http(ok({"items": [video_item()]}))
        self.client(KEY).get_video_resource(VIDEO_ID)
        self.assertEqual(self.record.call_args_list, [call("key1", "videos.list")])

    def test_the_key_is_never_part_of_the_address(self):
        get = self.http(ok({"items": [video_item()]}))
        self.client(KEY).get_video_resource(VIDEO_ID)
        sent = get.call_args
        prepared = requests.Request("GET", sent.args[0], params=sent.kwargs["params"]).prepare()
        self.assertNotIn(KEY, prepared.url)
        self.assertNotIn("key", sent.kwargs["params"])

    def test_an_id_youtube_does_not_know_is_none_not_an_empty_record(self):
        for payload in ({"items": []}, {}, {"kind": "youtube#videoListResponse"}):
            with self.subTest(payload=payload):
                self.http(ok(payload))
                self.assertIsNone(self.client(KEY).get_video_resource(VIDEO_ID))

    def test_only_the_first_item_is_returned(self):
        other = {**video_item(), "id": "other000001"}
        self.http(ok({"items": [video_item(), other]}))
        self.assertEqual(self.client(KEY).get_video_resource(VIDEO_ID)["id"], VIDEO_ID)

    def test_without_a_key_nothing_is_sent_and_the_warning_says_why(self):
        get = self.http()
        client = self.client()

        self.assertIsNone(client.get_video_resource(VIDEO_ID))
        self.assertIsNone(client.get_video_resource(VIDEO_ID, raise_on_error=True))

        get.assert_not_called()
        self.record.assert_not_called()
        self.assertEqual(client.runtime_state()["warning"], "YouTube API key is missing.")

    def test_a_refusal_is_none_by_default_and_still_counted(self):
        self.http(refusal(403, "quotaExceeded"))
        client = self.client(KEY)

        self.assertIsNone(client.get_video_resource(VIDEO_ID))

        self.assertEqual(client.runtime_state()["warning"], "YouTube API request failed: quotaExceeded")
        # YouTube counts a refused request too.
        self.assertEqual(self.record.call_args_list, [call("key1", "videos.list")])

    def test_a_refusal_is_raised_when_the_caller_asks_and_carries_no_key(self):
        self.http(refusal(403, "quotaExceeded"))
        with self.assertRaises(requests.HTTPError) as raised:
            self.client(KEY).get_video_resource(VIDEO_ID, raise_on_error=True)
        self.assertNotIn(KEY, str(raised.exception))
        self.assertEqual(YouTubeClient._error_reasons(raised.exception.response), ["quotaExceeded"])

    def test_a_network_failure_is_none_by_default_and_raised_on_request(self):
        for failure in (requests.ConnectionError("no route"), requests.ReadTimeout("slow")):
            with self.subTest(failure=type(failure).__name__):
                self.http(failure)
                client = self.client(KEY)
                self.assertIsNone(client.get_video_resource(VIDEO_ID))
                self.assertEqual(client.runtime_state()["warning"], "YouTube API request failed. Check the network connection.")
                self.http(failure)
                with self.assertRaises(requests.RequestException):
                    self.client(KEY).get_video_resource(VIDEO_ID, raise_on_error=True)

    def test_a_spent_key_hands_over_to_the_next_one(self):
        get = self.http(refusal(403, "quotaExceeded"), ok({"items": [video_item()]}))
        client = self.client(KEY, SECOND_KEY)

        self.assertEqual(client.get_video_resource(VIDEO_ID)["id"], VIDEO_ID)

        self.assertEqual(self.keys_asked(get), [KEY, SECOND_KEY])
        self.assertEqual(self.record.call_args_list, [call("key1", "videos.list"), call("key2", "videos.list")])
        self.assertEqual(client.runtime_state()["active_key_index"], 2)
        self.assertIn("API key 1 hit quotaExceeded", client.runtime_state()["warning"])

    def test_a_short_window_limit_is_retried_on_the_same_key(self):
        get = self.http(refusal(403, "rateLimitExceeded"), ok({"items": [video_item()]}))

        self.assertEqual(self.client(KEY).get_video_resource(VIDEO_ID)["id"], VIDEO_ID)

        self.assertEqual(get.call_count, 2)
        self.sleep.assert_called_once()
        self.assertEqual(self.record.call_count, 2)


class ChannelResourceTests(_ClientTestCase):
    def test_it_asks_for_every_part_the_check_reads_and_returns_the_resource_untouched(self):
        get = self.http(ok({"items": [channel_item()]}))

        channel = self.client(KEY).get_channel_resource(CHANNEL_ID)

        self.assertEqual(channel, channel_item())
        get.assert_called_once_with(CHANNELS, params={"part": CHANNEL_PARTS, "id": CHANNEL_ID},
                                    headers={"X-Goog-Api-Key": KEY}, timeout=5)
        self.assertEqual(self.record.call_args_list, [call("key1", "channels.list")])
        self.assertEqual(channel["snippet"]["country"], "IN")
        self.assertEqual(channel["brandingSettings"]["channel"]["keywords"], "facts sleep")

    def test_the_uploads_playlist_is_remembered_so_listing_uploads_costs_two_units_not_three(self):
        get = self.http(ok({"items": [channel_item()]}), *[ok(page) for page in uploads_pages()])
        client = self.client(KEY)

        client.get_channel_resource(CHANNEL_ID)
        uploads = client.list_channel_videos(CHANNEL_ID, 20)

        self.assertEqual([sent.args[0] for sent in get.call_args_list], [CHANNELS, PLAYLIST_ITEMS, VIDEOS])
        self.assertEqual(get.call_args_list[1].kwargs["params"]["playlistId"], UPLOADS)
        self.assertEqual([row["video_id"] for row in uploads], ["other000000", "other000001", "other000002"])
        self.assertEqual(self.record.call_count, 3)

    def test_a_channel_without_an_uploads_playlist_is_returned_and_nothing_is_remembered(self):
        for details in ({}, {"relatedPlaylists": {}}, None):
            with self.subTest(details=details):
                item = {**channel_item(), "contentDetails": details}
                self.http(ok({"items": [item]}))
                client = self.client(KEY)
                self.assertEqual(client.get_channel_resource(CHANNEL_ID), item)
                self.assertEqual(client._uploads_playlists, {})

    def test_an_id_youtube_does_not_know_is_none(self):
        self.http(ok({"items": []}))
        client = self.client(KEY)
        self.assertIsNone(client.get_channel_resource(CHANNEL_ID))
        self.assertEqual(client._uploads_playlists, {})

    def test_without_a_key_nothing_is_sent(self):
        get = self.http()
        client = self.client()
        self.assertIsNone(client.get_channel_resource(CHANNEL_ID))
        get.assert_not_called()
        self.assertEqual(client.runtime_state()["warning"], "YouTube API key is missing.")

    def test_a_failure_is_none_by_default_and_raised_on_request(self):
        for failure in (refusal(403, "quotaExceeded"), refusal(403, "forbidden"), requests.ConnectionError("down")):
            with self.subTest(failure=failure):
                self.http(failure)
                client = self.client(KEY)
                self.assertIsNone(client.get_channel_resource(CHANNEL_ID))
                self.assertTrue(client.runtime_state()["warning"])
                self.http(failure)
                with self.assertRaises(requests.RequestException):
                    self.client(KEY).get_channel_resource(CHANNEL_ID, raise_on_error=True)

    def test_a_server_error_that_never_clears_is_given_up_after_two_retries(self):
        get = self.http(*[refusal(503, "backendError")] * 3)
        client = self.client(KEY)
        self.assertIsNone(client.get_channel_resource(CHANNEL_ID))
        self.assertEqual(get.call_count, 3)
        self.assertEqual(self.record.call_args_list, [call("key1", "channels.list")] * 3)


class LedgerTests(_HttpTestCase):
    """The two getters against the real quota ledger: what lands in the table."""

    def setUp(self) -> None:
        super().setUp()
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.path = str(Path(directory.name) / "quota.db")
        HistoryStore(self.path)  # creates youtube_quota_usage

    def rows(self) -> list[tuple]:
        self.assertTrue(quota_ledger.flush())  # counts are written in the background
        with closing(sqlite3.connect(self.path)) as connection:
            return connection.execute(
                "SELECT quota_date, source, bucket, calls, units FROM youtube_quota_usage ORDER BY source, bucket"
            ).fetchall()

    def test_a_video_and_a_channel_resource_cost_one_unit_each_and_no_search(self):
        self.http(ok({"items": [video_item()]}), ok({"items": [channel_item()]}))
        client = YouTubeClient([KEY], timeout_seconds=5, database_path=self.path)

        client.get_video_resource(VIDEO_ID)
        client.get_channel_resource(CHANNEL_ID)

        self.assertEqual(self.rows(), [(quota_date().isoformat(), "key1", "default", 2, 2)])

    def test_a_refused_lookup_is_counted_against_each_key_that_was_asked(self):
        self.http(refusal(403, "quotaExceeded"), refusal(403, "quotaExceeded"))
        client = YouTubeClient([KEY, SECOND_KEY], timeout_seconds=5, database_path=self.path)

        self.assertIsNone(client.get_video_resource(VIDEO_ID))

        today = quota_date().isoformat()
        self.assertEqual(self.rows(), [(today, "key1", "default", 1, 1), (today, "key2", "default", 1, 1)])


def _raised(answer: MagicMock) -> requests.HTTPError:
    return requests.HTTPError(response=answer)


class DailyQuotaExhaustedTests(unittest.TestCase):
    def test_the_two_daily_reasons_count(self):
        for reason in ("quotaExceeded", "dailyLimitExceeded"):
            with self.subTest(reason=reason):
                self.assertTrue(daily_quota_exhausted(_raised(refusal(403, reason)), None))
                self.assertTrue(daily_quota_exhausted(None, f"YouTube API request failed: {reason}"))

    def test_a_daily_reason_listed_after_a_more_specific_detail_still_counts(self):
        error = _raised(refusal(403, "quotaExceeded", detail="RATE_LIMIT_EXCEEDED_PER_DAY"))
        # The warning names only the first reason; the answer itself has both.
        self.assertTrue(daily_quota_exhausted(error, "YouTube API request failed: RATE_LIMIT_EXCEEDED_PER_DAY"))

    def test_a_short_window_limit_does_not(self):
        for reason in ("rateLimitExceeded", "userRateLimitExceeded"):
            with self.subTest(reason=reason):
                self.assertFalse(daily_quota_exhausted(_raised(refusal(403, reason)), f"YouTube API request failed: {reason}"))
                self.assertFalse(daily_quota_exhausted(_raised(refusal(429, reason)), None))

    def test_a_pool_with_one_key_only_briefly_limited_is_not_exhausted_in_either_order(self):
        spent_then_limited = ("API key 1 hit quotaExceeded; switched to next key. "
                              "API key 2 hit rateLimitExceeded; switched to next key. All YouTube API keys failed.")
        limited_then_spent = ("API key 1 hit userRateLimitExceeded; switched to next key. "
                              "API key 2 hit quotaExceeded; switched to next key. All YouTube API keys failed.")
        self.assertFalse(daily_quota_exhausted(_raised(refusal(403, "rateLimitExceeded")), spent_then_limited))
        self.assertFalse(daily_quota_exhausted(_raised(refusal(403, "quotaExceeded")), limited_then_spent))

    def test_an_earlier_keys_spent_quota_is_read_from_the_warning(self):
        warning = ("API key 1 hit quotaExceeded; switched to next key. "
                   "API key 2 hit API_KEY_INVALID; switched to next key. All YouTube API keys failed.")
        self.assertTrue(daily_quota_exhausted(_raised(refusal(400, "badRequest", detail="API_KEY_INVALID")), warning))

    def test_other_failures_do_not(self):
        for error, warning in (
            (None, None),
            (None, ""),
            (requests.ConnectionError("no route"), "YouTube API request failed. Check the network connection."),
            (_raised(refusal(403, "forbidden")), "YouTube API request failed: forbidden"),
            (_raised(refusal(403, "accessNotConfigured")), "YouTube API request failed: accessNotConfigured"),
            (_raised(refusal(400, "badRequest", detail="API_KEY_INVALID")), "YouTube API request failed: API_KEY_INVALID"),
            (_raised(refusal(503, "backendError")), "YouTube API request failed: backendError"),
            (_raised(refusal(429)), "YouTube API request failed: HTTP 429"),
            (_raised(refusal(502)), "YouTube API request failed: HTTP 502"),
            (requests.HTTPError("no response attached"), None),
            (ValueError("not a request error"), "All YouTube API keys failed."),
        ):
            with self.subTest(warning=warning):
                self.assertFalse(daily_quota_exhausted(error, warning))

    def test_a_word_that_only_looks_like_the_reason_does_not(self):
        for warning in (
            "YouTube API request failed: you have exceeded your quota",   # Google's sentence, no reason code
            "YouTube API request failed: quotaExceededSoon",
            "YouTube API request failed: notquotaExceeded",
            "YouTube API request failed: quotaexceeded",
            "YouTube API request failed: QUOTA_EXCEEDED",
        ):
            with self.subTest(warning=warning):
                self.assertFalse(daily_quota_exhausted(None, warning))

    def test_an_answer_that_is_not_a_google_error_body_is_read_as_no_reason(self):
        for body in ([], "text", {"error": "quotaExceeded"}, {"error": {"errors": ["quotaExceeded"]}}, {"error": None}):
            with self.subTest(body=body):
                answer = MagicMock(status_code=403)
                answer.json.return_value = body
                self.assertFalse(daily_quota_exhausted(_raised(answer), None))


class _AppTestCase(_HttpTestCase):
    """The app exactly as create_app builds it: no router is added by the test."""

    settings_overrides: dict[str, Any] = {}

    def setUp(self) -> None:
        super().setUp()
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.database = Path(directory.name) / "video-check.db"
        settings = {"youtube_api_key": KEY, **self.settings_overrides}
        self.settings = Settings(
            database_path=str(self.database), allowed_hosts="testserver", app_environment="development", **settings,
        )
        for target in (
            patch.object(video_check_routes, "get_settings", return_value=self.settings),
            patch("win_engine.core.config.get_settings", return_value=self.settings),
            patch.object(video_check_routes, "_utcnow", return_value=NOW),
            # The ledger has its own tests above; here it must not write beside the test database.
            patch.object(youtube_client, "QuotaLedger"),
        ):
            target.start()
            self.addCleanup(target.stop)
        video_check_routes.clear_cache()
        self.addCleanup(video_check_routes.clear_cache)
        self.app = create_app()
        self.client = TestClient(self.app, raise_server_exceptions=False)

    def check(self, url: str = f"https://youtube.com/shorts/{VIDEO_ID}?feature=share"):
        return self.client.post("/api/video-check", json={"url": url})

    def error(self, response, status: int, code: str) -> dict:
        self.assertEqual(response.status_code, status, response.text)
        error = response.json()["error"]
        self.assertEqual(error["code"], code, response.text)
        self.assertTrue(error["request_id"])
        self.assertEqual(response.headers["X-Request-Id"], error["request_id"])
        return error

    def assert_names_no_address_or_key(self, response) -> None:
        for secret in (KEY, SECOND_KEY, "http", "googleapis", "www."):
            self.assertNotIn(secret, response.text)


class RouterIncludedTests(_AppTestCase):
    def test_create_app_serves_the_route_and_only_for_post(self):
        # Asked of the running app, not of app.routes: FastAPI's route layout changes between releases.
        self.http(ok({"items": []}))
        error = self.error(self.check(), 404, "http_error")
        # The route's own sentence: a path the app does not serve answers "Not Found".
        self.assertIn("private, deleted or mistyped", error["message"])
        self.assertEqual(self.client.get("/api/video-check").status_code, 405)
        self.assertEqual(self.client.post("/api/video-checks", json={"url": VIDEO_ID}).json()["error"]["message"], "Not Found")

    def test_the_real_client_fills_every_field_for_four_units(self):
        get = self.http(ok({"items": [video_item()]}), ok({"items": [channel_item()]}), *[ok(page) for page in uploads_pages()])

        response = self.check()

        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual([sent.args[0] for sent in get.call_args_list], [VIDEOS, CHANNELS, PLAYLIST_ITEMS, VIDEOS])
        self.assertEqual(get.call_args_list[0].kwargs["params"], {"part": VIDEO_PARTS, "id": VIDEO_ID})
        self.assertEqual(get.call_args_list[1].kwargs["params"], {"part": CHANNEL_PARTS, "id": CHANNEL_ID})
        for sent in get.call_args_list:
            self.assertEqual(sent.kwargs["headers"], {"X-Goog-Api-Key": KEY})
        body = response.json()
        ids = {finding["id"] for finding in body["findings"]}
        self.assertNotIn("not_fetched", ids)
        self.assertEqual(body["video"]["tags"], ["all nighter", "yt", "shorts"])
        self.assertEqual(body["video"]["category"], "People & Blogs")
        self.assertEqual(body["video"]["audio_language"], "ta")
        self.assertIs(body["video"]["captions"], False)
        self.assertEqual(body["channel"]["country"], "IN")
        self.assertIs(body["channel"]["keywords_present"], True)
        self.assertIn("views_vs_channel", ids)
        self.assertNotIn(KEY, response.text)

    def test_the_schema_lists_the_route_for_post_only(self):
        paths = self.client.get("/openapi.json").json()["paths"]
        self.assertEqual(set(paths["/api/video-check"]), {"post"})


def _scope(method: str, path: str) -> Request:
    return Request({"type": "http", "method": method, "path": path, "headers": []})


class CostlyPathTests(unittest.TestCase):
    def test_only_the_post_spends_quota(self):
        self.assertTrue(is_costly(_scope("POST", "/api/video-check")))
        self.assertFalse(is_costly(_scope("GET", "/api/video-check")))
        self.assertFalse(is_costly(_scope("POST", "/api/video-check/")))
        self.assertFalse(is_costly(_scope("POST", "/api/video-checks")))


class CostlyBudgetTests(_AppTestCase):
    # The general budget is far away, so a refusal here can only come from the costly one.
    settings_overrides = {"rate_limit_max_requests": 50, "analyze_rate_limit_max_requests": 2}

    def test_the_route_draws_on_the_costly_budget(self):
        self.http(ok({"items": [video_item()]}), ok({"items": [channel_item(videos="1")]}))

        statuses = [self.check().status_code for _ in range(3)]

        self.assertEqual(statuses, [200, 200, 429])
        limited = self.check()
        self.assertEqual(limited.json()["error"]["code"], "rate_limit_exceeded")
        # Another costly route keeps its own budget; the limit is per route.
        self.assertNotEqual(self.client.post("/api/demand/research", json={}).status_code, 429)

    def test_a_refused_link_and_a_cached_report_count_too(self):
        # The limiter runs before the route, so it cannot know a request will cost nothing.
        get = self.http(ok({"items": [video_item()]}), ok({"items": [channel_item(videos="1")]}))
        self.assertEqual(self.check("https://vimeo.com/12345678901").status_code, 422)
        self.assertEqual(self.check().status_code, 200)
        self.error(self.check(), 429, "rate_limit_exceeded")
        self.assertEqual(get.call_count, 2)


class GeneralBudgetTests(_AppTestCase):
    settings_overrides = {"rate_limit_max_requests": 1, "analyze_rate_limit_max_requests": 3}

    def test_the_general_budget_does_not_apply_to_the_route(self):
        self.http(ok({"items": [video_item()]}), ok({"items": [channel_item(videos="1")]}))
        self.assertEqual([self.check().status_code for _ in range(4)], [200, 200, 200, 429])


class QuotaExhaustedTests(_AppTestCase):
    def test_a_spent_daily_quota_is_429_with_its_own_code_and_a_fixed_sentence(self):
        for reason in ("quotaExceeded", "dailyLimitExceeded"):
            with self.subTest(reason=reason):
                get = self.http(refusal(403, reason))

                response = self.check()

                error = self.error(response, 429, "quota_exhausted")
                self.assertEqual(response.json(), {"error": {
                    "code": "quota_exhausted", "message": QUOTA_SENTENCE,
                    "request_id": error["request_id"], "details": {"resets_at": NEXT_RESET},
                }})
                self.assert_names_no_address_or_key(response)
                # A spent day is not retried: one request, no waiting.
                self.assertEqual(get.call_count, 1)
                self.sleep.assert_not_called()

    def test_the_answer_is_not_the_apps_own_rate_limit(self):
        self.http(refusal(403, "quotaExceeded"))
        response = self.check()
        self.assertNotEqual(response.json()["error"]["code"], "rate_limit_exceeded")
        # The app's limiter says when to come back in seconds; the quota answer names the reset instead.
        self.assertNotIn("Retry-After", response.headers)
        self.assertEqual(response.headers["Cache-Control"], "no-store")

    def test_it_is_not_remembered_so_the_next_request_asks_again(self):
        get = self.http(refusal(403, "quotaExceeded"), ok({"items": [video_item()]}), ok({"items": [channel_item(videos="1")]}))
        self.error(self.check(), 429, "quota_exhausted")
        self.assertEqual(self.check().status_code, 200)
        self.assertEqual(get.call_count, 3)

    def test_the_reset_time_is_the_next_pacific_midnight(self):
        self.http(refusal(403, "quotaExceeded"), refusal(403, "quotaExceeded"))
        # 00:30 in California on 24 December (PST, UTC-8): the reset is the following midnight.
        with patch.object(video_check_routes, "_utcnow", return_value=datetime(2026, 12, 24, 8, 30, tzinfo=timezone.utc)):
            self.assertEqual(self.check().json()["error"]["details"], {"resets_at": "2026-12-25T08:00:00+00:00"})
        # In July California is on daylight time (UTC-7).
        with patch.object(video_check_routes, "_utcnow", return_value=datetime(2026, 7, 1, 12, 0, tzinfo=timezone.utc)):
            self.assertEqual(self.check().json()["error"]["details"], {"resets_at": "2026-07-02T07:00:00+00:00"})

    def test_a_short_window_limit_stays_a_502(self):
        for reason in ("rateLimitExceeded", "userRateLimitExceeded"):
            with self.subTest(reason=reason):
                get = self.http(*[refusal(403, reason)] * 3)

                response = self.check()

                error = self.error(response, 502, "youtube_unavailable")
                self.assertEqual(error["message"], f"YouTube API request failed: {reason}")
                self.assertNotIn("details", error)
                self.assert_names_no_address_or_key(response)
                # It was retried twice before giving up, unlike a spent day.
                self.assertEqual(get.call_count, 3)

    def test_a_429_from_youtube_without_a_daily_reason_stays_a_502(self):
        for answer in (refusal(429), refusal(429, "rateLimitExceeded", detail="RATE_LIMIT_EXCEEDED")):
            with self.subTest(answer=answer):
                self.http(*[answer] * 3)
                self.error(self.check(), 502, "youtube_unavailable")

    def test_other_failures_stay_a_502(self):
        for label, answers in (
            ("forbidden", [refusal(403, "forbidden")]),
            ("api off", [refusal(403, "accessNotConfigured")]),
            ("bad key", [refusal(400, "badRequest", detail="API_KEY_INVALID")]),
            ("server error", [refusal(503, "backendError")] * 3),
            ("html outage page", [refusal(502)] * 3),
            ("no network", [requests.ConnectionError("no route")]),
            ("timeout", [requests.ReadTimeout("slow")]),
        ):
            with self.subTest(label=label):
                self.http(*answers)
                response = self.check()
                error = self.error(response, 502, "youtube_unavailable")
                self.assertNotIn("details", error)
                self.assertNotIn("quota", error["message"].lower())
                self.assert_names_no_address_or_key(response)

    def test_a_quota_refusal_of_the_channel_lookup_does_not_fail_the_check(self):
        # The video was read with the day's last unit: the report still comes, with the channel marked unavailable.
        self.http(ok({"items": [video_item()]}), refusal(403, "quotaExceeded"))
        response = self.check()
        self.assertEqual(response.status_code, 200, response.text)
        self.assertIn("channel_unavailable", {finding["id"] for finding in response.json()["findings"]})

    def test_no_key_is_still_503_not_the_quota_answer(self):
        settings = Settings(database_path=str(self.database), allowed_hosts="testserver", app_environment="development")
        with patch.object(video_check_routes, "get_settings", return_value=settings):
            self.error(self.check(), 503, "youtube_unavailable")


class QuotaExhaustedPoolTests(_AppTestCase):
    settings_overrides = {"youtube_api_key": None, "youtube_api_keys": f"{KEY},{SECOND_KEY}"}

    def test_every_key_spent_is_the_quota_answer_after_each_was_asked_once(self):
        get = self.http_by_key({KEY: refusal(403, "quotaExceeded"), SECOND_KEY: refusal(403, "dailyLimitExceeded")})

        response = self.check()

        error = self.error(response, 429, "quota_exhausted")
        self.assertEqual(error["message"], QUOTA_SENTENCE)
        self.assertEqual(self.keys_asked(get), [KEY, SECOND_KEY])
        self.assert_names_no_address_or_key(response)

    def test_a_spent_key_beside_a_working_one_is_no_error_at_all(self):
        self.http_by_key({KEY: refusal(403, "quotaExceeded"), SECOND_KEY: ok({"items": []})})
        self.error(self.check(), 404, "http_error")

    def test_a_spent_key_beside_a_briefly_limited_one_is_a_502_in_either_order(self):
        for first, second in (("quotaExceeded", "rateLimitExceeded"), ("userRateLimitExceeded", "quotaExceeded")):
            with self.subTest(first=first, second=second):
                youtube_client._ROTATIONS.clear()
                self.http_by_key({KEY: refusal(403, first), SECOND_KEY: refusal(403, second)})
                response = self.check()
                error = self.error(response, 502, "youtube_unavailable")
                self.assertTrue(error["message"].endswith("All YouTube API keys failed."))
                self.assert_names_no_address_or_key(response)

    def test_a_spent_key_beside_an_invalid_one_is_the_quota_answer(self):
        # Waiting for the reset is what makes the lookup work again, so the sentence is true.
        for answers in (
            {KEY: refusal(403, "quotaExceeded"), SECOND_KEY: refusal(400, "badRequest", detail="API_KEY_INVALID")},
            {KEY: refusal(400, "badRequest", detail="API_KEY_INVALID"), SECOND_KEY: refusal(403, "quotaExceeded")},
        ):
            with self.subTest(first=answers[KEY].status_code):
                youtube_client._ROTATIONS.clear()
                self.http_by_key(answers)
                self.error(self.check(), 429, "quota_exhausted")

    def test_a_spent_key_followed_by_a_failure_of_the_request_itself_is_a_502(self):
        for label, answer in (("no network", requests.ConnectionError("no route")),
                              ("server error", refusal(503, "backendError")),
                              ("forbidden", refusal(403, "forbidden"))):
            with self.subTest(label=label):
                youtube_client._ROTATIONS.clear()
                self.http_by_key({KEY: refusal(403, "quotaExceeded"), SECOND_KEY: answer})
                # The second key was never refused for quota, so the day is not known to be spent.
                self.error(self.check(), 502, "youtube_unavailable")


class _StubClient:
    """A client that fails the video lookup; what it exposes is up to each test."""

    def __init__(self, failure: Exception, warning: Any = None) -> None:
        self.failure, self.warning = failure, warning

    def get_video(self, video_id: str, *, raise_on_error: bool = False) -> Any:
        raise self.failure

    def runtime_state(self) -> dict[str, Any]:
        return {"warning": self.warning}


class QuotaDetectionAtTheRouteTests(_AppTestCase):
    def stub(self, client: Any) -> None:
        patcher = patch.object(video_check_routes, "_public_client", return_value=client)
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_the_reason_on_the_error_is_enough_without_a_warning(self):
        self.stub(_StubClient(_raised(refusal(403, "quotaExceeded"))))
        self.error(self.check(), 429, "quota_exhausted")

    def test_the_reason_in_the_warning_is_enough_without_an_answer_on_the_error(self):
        self.stub(_StubClient(requests.HTTPError("403"), "YouTube API request failed: quotaExceeded"))
        self.error(self.check(), 429, "quota_exhausted")

    def test_a_client_that_exposes_nothing_gets_the_plain_502(self):
        class Bare:
            def get_video(self, video_id: str, *, raise_on_error: bool = False) -> Any:
                raise requests.ConnectionError("no route")

        self.stub(Bare())
        error = self.error(self.check(), 502, "youtube_unavailable")
        self.assertIn("could not be reached", error["message"])

    def test_a_warning_that_is_not_text_is_not_read_as_a_reason(self):
        self.stub(_StubClient(requests.ConnectionError("no route"), ["quotaExceeded"]))
        self.error(self.check(), 502, "youtube_unavailable")


class TwoKindsOf429Tests(_AppTestCase):
    """What the page can rely on to tell the two apart."""

    settings_overrides = {"analyze_rate_limit_max_requests": 1}

    def test_the_bodies_differ_by_code_and_only_the_limiter_sends_retry_after(self):
        self.http(refusal(403, "quotaExceeded"))

        quota = self.check()
        limited = self.check()

        self.assertEqual((quota.status_code, limited.status_code), (429, 429))
        self.assertEqual(quota.json(), {"error": {
            "code": "quota_exhausted", "message": QUOTA_SENTENCE,
            "request_id": quota.headers["X-Request-Id"], "details": {"resets_at": NEXT_RESET},
        }})
        # The limiter's wait is in the body as well as the header, for a page that cannot read headers.
        self.assertEqual(limited.json(), {"error": {
            "code": "rate_limit_exceeded", "message": "Too many requests. Please retry shortly.",
            "request_id": limited.headers["X-Request-Id"],
            "details": {"retry_after_seconds": int(limited.headers["Retry-After"])},
        }})
        self.assertNotIn("Retry-After", quota.headers)
        self.assertTrue(1 <= int(limited.headers["Retry-After"]) <= 60)


class QuotaExhaustedErrorTests(unittest.TestCase):
    def test_it_is_a_youtube_unavailable_so_existing_handlers_and_callers_still_catch_it(self):
        error = YouTubeQuotaExhausted(datetime(2026, 12, 24, 8, 0, tzinfo=timezone.utc))
        self.assertIsInstance(error, YouTubeUnavailable)
        self.assertEqual((error.status_code, error.code, str(error)), (429, "quota_exhausted", QUOTA_SENTENCE))
        self.assertEqual(error.details, {"resets_at": NEXT_RESET})

    def test_a_plain_youtube_unavailable_has_neither_a_code_nor_details(self):
        # The app's handler falls back to "youtube_unavailable" and sends no details for it.
        error = YouTubeUnavailable("YouTube could not be reached.")
        self.assertFalse(hasattr(error, "code"))
        self.assertFalse(hasattr(error, "details"))
