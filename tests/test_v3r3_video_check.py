"""Review 4: a malformed answer from YouTube is a 502 or a partial report, never a 500; and three checklist wordings.

The route tests run the real client with only the HTTP call replaced, on the review's exact inputs.
"""
from __future__ import annotations

import json
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import patch

import requests
from fastapi.testclient import TestClient

from win_engine.analysis.creator_brief import build_creator_brief
from win_engine.analysis.public_video_check import _int, check_public_video, clean_record
from win_engine.analysis.upload_checklist import build_upload_checklist
from win_engine.api import video_check_routes
from win_engine.api.app import create_app
from win_engine.core.config import Settings
from win_engine.core.iso_duration import duration_seconds
from win_engine.ingestion import youtube_client
from win_engine.ingestion.youtube_client import YouTubeClient

NOW = datetime(2026, 12, 24, 7, 0, tzinfo=timezone.utc)
V, C = "ySFJOI7G5a0", "UCnewchannel0000000000000"
VIDEOS, CHANNELS, PLAYLIST = YouTubeClient._VIDEOS_URL, YouTubeClient._CHANNELS_URL, YouTubeClient._PLAYLIST_ITEMS_URL
INF = float("inf")
BIG = int("9" * 400)
DEEP = b'{"a":' * 50000 + b"1" + b"}" * 50000


def video_item() -> dict:
    return {
        "id": V,
        "snippet": {"publishedAt": "2026-12-19T07:00:00Z", "channelId": C, "title": "What an all-nighter does",
                    "description": "One night without sleep changes more than your mood.", "tags": ["a b", "yt", "shorts"],
                    "categoryId": "22", "defaultLanguage": "en", "defaultAudioLanguage": "en"},
        "statistics": {"viewCount": "300", "likeCount": "4", "commentCount": "0"},
        "contentDetails": {"duration": "PT14S", "caption": "false"},
        "status": {"privacyStatus": "public", "madeForKids": False},
    }


def channel_item() -> dict:
    return {"id": C, "snippet": {"title": "Ch", "description": "About", "country": "IN"},
            "statistics": {"subscriberCount": "80", "videoCount": "46"},
            "contentDetails": {"relatedPlaylists": {"uploads": "UUx"}}, "brandingSettings": {"channel": {"keywords": "k"}}}


def upload_item(index: int, views: object) -> dict:
    return {"id": f"other{index:06d}", "snippet": {"channelId": C, "title": "t", "publishedAt": "2026-11-01T00:00:00Z"},
            "statistics": {"viewCount": views}, "contentDetails": {"duration": "PT30S"}}


def good() -> dict[str, bytes]:
    return {
        "video": json.dumps({"items": [video_item()]}).encode(),
        "channel": json.dumps({"items": [channel_item()]}).encode(),
        "playlist": json.dumps({"items": [{"contentDetails": {"videoId": f"other{i:06d}"}} for i in range(4)]}).encode(),
        "uploads": json.dumps({"items": [upload_item(i, str(v)) for i, v in enumerate([50, 400, 900, 120])]}).encode(),
    }


def body_of(kind: str, mutate) -> bytes:
    """The good answer for one call with its first item changed. Python's json writes Infinity as YouTube could."""

    payload = json.loads(good()[kind])
    mutate(payload["items"][0])
    return json.dumps(payload).encode()


def _response(body: bytes, status: int = 200) -> requests.Response:
    response = requests.Response()
    response.status_code, response._content, response.url = status, body, "https://www.googleapis.com/youtube/v3/x"
    return response


class _Route(unittest.TestCase):
    def setUp(self) -> None:
        self.dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.dir.cleanup)
        settings = Settings(
            database_path=str(Path(self.dir.name) / "v.db"), allowed_hosts="testserver", app_environment="development",
            youtube_api_key="K" * 30, analyze_rate_limit_max_requests=1000, rate_limit_max_requests=1000,
        )
        for target in (
            patch.object(video_check_routes, "get_settings", return_value=settings),
            patch("win_engine.core.config.get_settings", return_value=settings),
            patch.object(video_check_routes, "_utcnow", return_value=NOW),
            patch.dict(youtube_client._ROTATIONS, clear=True),
            patch.object(youtube_client, "QuotaLedger"),
            patch.object(youtube_client.time, "sleep"),
        ):
            target.start()
            self.addCleanup(target.stop)
        video_check_routes.clear_cache()
        self.addCleanup(video_check_routes.clear_cache)
        self.client = TestClient(create_app(), raise_server_exceptions=False)

    def run_check(self, **bodies: bytes):
        """Two checks of the same video with some of the four answers replaced; (first, second, calls)."""

        video_check_routes.clear_cache()
        youtube_client._ROTATIONS.clear()
        answers = {**good(), **bodies}
        seen: list[str] = []

        def get(url, params=None, **_):
            kind = ("channel" if url == CHANNELS else "playlist" if url == PLAYLIST
                    else "video" if params["id"] == V else "uploads")
            seen.append(kind)
            return _response(answers[kind])

        with patch("win_engine.ingestion.youtube_client.requests.get", side_effect=get):
            first = self.client.post("/api/video-check", json={"url": V})
            second = self.client.post("/api/video-check", json={"url": V})
        return first, second, seen

    def assert_502(self, name: str, **bodies: bytes) -> None:
        first, second, _ = self.run_check(**bodies)
        for response in (first, second):
            self.assertEqual(response.status_code, 502, f"{name}: {response.text[:200]}")
            self.assertEqual(response.json()["error"]["code"], "youtube_unavailable", name)
        self.assertEqual(video_check_routes._CACHE.get(V), None, f"{name}: a failed lookup was cached")

    def assert_partial(self, name: str, missing: str, **bodies: bytes) -> dict:
        first, second, _ = self.run_check(**bodies)
        self.assertEqual(first.status_code, 200, f"{name}: {first.text[:200]}")
        self.assertEqual(second.status_code, 200, f"{name}: {second.text[:200]}")
        body = first.json()
        self.assertEqual(body["video"]["title"], "What an all-nighter does", name)
        ids = {finding["id"] for finding in body["findings"]}
        if missing == "channel":
            self.assertIsNone(body["channel"]["title"], name)
        self.assertNotIn("views_vs_channel", ids, name)
        return body


class MalformedVideoAnswerTests(_Route):
    def test_the_baseline_is_a_full_report(self):
        first, second, seen = self.run_check()
        self.assertEqual(first.status_code, 200, first.text)
        self.assertEqual(seen, ["video", "channel", "playlist", "uploads"])
        self.assertIs(second.json()["cached"], True)
        self.assertIn("views_vs_channel", {finding["id"] for finding in first.json()["findings"]})

    def test_a_video_answer_this_app_cannot_read_is_a_502_and_is_never_cached(self):
        cases = {
            "deeply nested body": DEEP,
            "deep list": b"[" * 100000,
            "deep object inside the snippet": b'{"items": [{"id": "ySFJOI7G5a0", "snippet": ' + DEEP + b"}]}",
            "moderately deep snippet field": body_of("video", lambda item: item["snippet"].__setitem__(
                "tags", json.loads("[" * 200 + "]" * 200))),
            "snippet is a string": body_of("video", lambda item: item.__setitem__("snippet", "x")),
            "snippet is null": body_of("video", lambda item: item.__setitem__("snippet", None)),
            "title is null": body_of("video", lambda item: item["snippet"].__setitem__("title", None)),
            "title is a list": body_of("video", lambda item: item["snippet"].__setitem__("title", ["x"])),
            "item is {'kind': []} only": b'{"items": [{"kind": []}]}',
            "items [null]": b'{"items": [null]}',
            "items ['x']": b'{"items": ["x"]}',
            "another video's id": body_of("video", lambda item: item.__setitem__("id", "zzzzzzzzzzz")),
            "no id": body_of("video", lambda item: item.pop("id")),
        }
        for name, body in cases.items():
            with self.subTest(name=name):
                self.assert_502(name, video=body)

    def test_a_count_that_is_not_a_count_is_read_as_unknown(self):
        cases = {
            "viewCount Infinity": ("viewCount", INF), "viewCount 1e999 literal": ("viewCount", "RAW"),
            "viewCount NaN": ("viewCount", float("nan")), "viewCount 400 digits": ("viewCount", BIG),
            "viewCount 400-digit text": ("viewCount", "9" * 400), "likeCount Infinity": ("likeCount", INF),
            "commentCount -Infinity": ("commentCount", -INF),
        }
        for name, (field, value) in cases.items():
            with self.subTest(name=name):
                body = body_of("video", lambda item: item["statistics"].__setitem__(field, 0 if value == "RAW" else value))
                if value == "RAW":
                    body = body.replace(b'"viewCount": 0', b'"viewCount": 1e999')
                    self.assertIn(b"1e999", body)
                first, second, _ = self.run_check(video=body)
                self.assertEqual((first.status_code, second.status_code), (200, 200), f"{name}: {first.text[:200]}")
                key = {"viewCount": "views", "likeCount": "likes", "commentCount": "comments"}[field]
                self.assertIsNone(first.json()["video"][key], name)

    def test_a_duration_of_five_thousand_digits_is_no_duration(self):
        body = body_of("video", lambda item: item["contentDetails"].__setitem__("duration", "PT" + "9" * 5000 + "S"))
        first, second, _ = self.run_check(video=body)
        self.assertEqual((first.status_code, second.status_code), (200, 200), first.text[:200])
        self.assertIsNone(first.json()["video"]["duration_seconds"])
        self.assertIsNone(first.json()["video"]["is_short"])

    def test_a_lone_surrogate_in_the_text_is_replaced_and_the_report_is_sent(self):
        for field in ("title", "description", "channelTitle", "defaultAudioLanguage"):
            with self.subTest(field=field):
                body = body_of("video", lambda item: item["snippet"].__setitem__(field, "bad \ud83d title"))
                self.assertIn(b"\\ud83d", body)
                first, second, _ = self.run_check(video=body)
                self.assertEqual((first.status_code, second.status_code), (200, 200), first.text[:200])
                self.assertIs(second.json()["cached"], True)
                if field in ("title", "description"):
                    self.assertEqual(first.json()["video"][field], "bad \ufffd title")
        body = body_of("video", lambda item: item["snippet"].__setitem__("tags", ["ok", "t\udc00ag"]))
        first, _, _ = self.run_check(video=body)
        self.assertEqual(first.status_code, 200, first.text[:200])
        self.assertEqual(first.json()["video"]["tags"], ["ok", "t\ufffdag"])

    def test_a_report_that_cannot_be_built_or_encoded_is_a_502_and_is_not_cached(self):
        for failure in (OverflowError("int too large"), ValueError("bad"), TypeError("bad"), RecursionError("deep"),
                        ZeroDivisionError("0"), KeyError("x")):
            with self.subTest(failure=type(failure).__name__):
                with patch.object(video_check_routes, "check_public_video", side_effect=failure):
                    self.assert_502(type(failure).__name__)
        for value in ("lone \ud800 surrogate", float("nan"), {1, 2}):
            with self.subTest(value=repr(value)):
                report = check_public_video(video_item(), None, now=NOW)
                report["video"]["title"] = value
                with patch.object(video_check_routes, "check_public_video", return_value=report):
                    self.assert_502(repr(value))


class MalformedChannelAndUploadsTests(_Route):
    def test_a_channel_answer_this_app_cannot_read_leaves_the_channel_out(self):
        cases = {
            "deeply nested body": DEEP,
            "items [null]": b'{"items": [null]}',
            "moderately deep field": body_of("channel", lambda item: item["snippet"].__setitem__(
                "tags", json.loads("[" * 200 + "]" * 200))),
        }
        for name, body in cases.items():
            with self.subTest(name=name):
                report = self.assert_partial(name, "channel", channel=body)
                self.assertIsNone(report["channel"]["subscribers"])

    def test_a_channel_count_that_is_not_a_count_is_unknown(self):
        for field, key in (("videoCount", "video_count"), ("subscriberCount", "subscribers")):
            for value in (INF, float("nan"), BIG, "9" * 400, [1], {"a": 1}):
                with self.subTest(field=field, value=str(value)[:12]):
                    body = body_of("channel", lambda item: item["statistics"].__setitem__(field, value))
                    first, second, _ = self.run_check(channel=body)
                    self.assertEqual((first.status_code, second.status_code), (200, 200), first.text[:200])
                    self.assertIsNone(first.json()["channel"][key])
                    self.assertEqual(first.json()["channel"]["title"], "Ch")

    def test_uploads_this_app_cannot_read_leave_the_comparison_out(self):
        for kind in ("playlist", "uploads"):
            for name, body in (("deeply nested body", DEEP), ("deep list", b"[" * 100000)):
                with self.subTest(kind=kind, name=name):
                    report = self.assert_partial(f"{kind} {name}", "uploads", **{kind: body})
                    self.assertEqual(report["channel"]["title"], "Ch")

    def test_upload_counts_and_durations_that_are_not_real_are_skipped_not_fatal(self):
        def every(change) -> bytes:
            payload = json.loads(good()["uploads"])
            for item in payload["items"]:
                change(item)
            return json.dumps(payload).encode()

        cases = {
            "400-digit viewCount on every upload": every(lambda item: item["statistics"].__setitem__("viewCount", BIG)),
            "Infinity viewCount on every upload": every(lambda item: item["statistics"].__setitem__("viewCount", INF)),
            "5000-digit duration on every upload": every(
                lambda item: item["contentDetails"].__setitem__("duration", "PT" + "9" * 5000 + "S")),
            "lone surrogate in every title": every(lambda item: item["snippet"].__setitem__("title", "x\ud800")),
        }
        for name, body in cases.items():
            with self.subTest(name=name):
                first, second, _ = self.run_check(uploads=body)
                self.assertEqual((first.status_code, second.status_code), (200, 200), f"{name}: {first.text[:200]}")
                self.assertEqual(first.json()["channel"]["title"], "Ch")

    def test_a_deeply_nested_error_body_is_a_502_not_a_crash(self):
        video_check_routes.clear_cache()
        with patch("win_engine.ingestion.youtube_client.requests.get", side_effect=lambda *a, **k: _response(DEEP, 403)):
            response = self.client.post("/api/video-check", json={"url": V})
        self.assertEqual(response.status_code, 502, response.text[:200])
        self.assertEqual(response.json()["error"]["code"], "youtube_unavailable")


class ClientTests(unittest.TestCase):
    def setUp(self) -> None:
        for target in (patch.dict(youtube_client._ROTATIONS, clear=True), patch.object(youtube_client, "QuotaLedger")):
            target.start()
            self.addCleanup(target.stop)
        self.client = YouTubeClient(["k"], timeout_seconds=5)

    def answer(self, body: bytes, status: int = 200):
        return patch("win_engine.ingestion.youtube_client.requests.get", return_value=_response(body, status))

    def test_get_video_resource_refuses_a_record_that_is_not_the_video(self):
        for name, body in (
            ("items [null]", b'{"items": [null]}'),
            ("snippet string", json.dumps({"items": [{**video_item(), "snippet": "x"}]}).encode()),
            ("other id", json.dumps({"items": [{**video_item(), "id": "zzzzzzzzzzz"}]}).encode()),
            ("deep", DEEP),
        ):
            with self.subTest(name=name), self.answer(body):
                with self.assertRaises(requests.RequestException):
                    self.client.get_video_resource(V, raise_on_error=True)
                self.assertIsNone(self.client.get_video_resource(V))
                self.assertIn("could not read", self.client.runtime_state()["warning"])

    def test_get_video_resource_still_returns_a_real_record_and_none_for_no_video(self):
        with self.answer(json.dumps({"items": [video_item()]}).encode()):
            self.assertEqual(self.client.get_video_resource(V, raise_on_error=True)["id"], V)
        with self.answer(b'{"items": []}'):
            self.assertIsNone(self.client.get_video_resource(V, raise_on_error=True))

    def test_a_search_answer_with_a_null_item_is_still_read(self):
        with self.answer(b'{"items": [null, {"id": "a"}]}'):
            self.assertEqual(self.client._request_json(VIDEOS, {}), {"items": [{"id": "a"}]})

    def test_error_reasons_survive_a_deeply_nested_error_body(self):
        self.assertEqual(YouTubeClient._error_reasons(_response(DEEP, 403)), [])
        self.assertEqual(self.client._extract_error_reason(_response(DEEP, 403)), "HTTP 403")


class ReadingTests(unittest.TestCase):
    def test_int_takes_only_believable_counts(self):
        for value in (INF, -INF, float("nan"), BIG, "9" * 400, "1e999", "abc", None, [1], {"a": 1}):
            with self.subTest(value=str(value)[:12]):
                self.assertIsNone(_int(value))
        self.assertEqual([_int("300"), _int(7), _int("0")], [300, 7, 0])

    def test_duration_parsing_is_bounded(self):
        for value in ("PT" + "9" * 5000 + "S", "PT" + "9" * 30 + "S", "P" + "1" * 10 + "D", ["PT5S"], 5, None, ""):
            with self.subTest(value=str(value)[:12]):
                self.assertIsNone(duration_seconds(value))
        self.assertEqual([duration_seconds("PT14S"), duration_seconds("PT1H2M3S"), duration_seconds("P1DT1S"),
                          duration_seconds("pt48s"), duration_seconds("P0D")], [14, 3723, 86401, 48, None])

    def test_clean_record_replaces_what_json_cannot_carry(self):
        cleaned = clean_record({"a": "x\ud800y", "b": [INF, float("nan"), BIG, 5, 1.5, True, None], "c\udfff": {"d": "ok"}})
        self.assertEqual(cleaned, {"a": "x\ufffdy", "b": [None, None, None, 5, 1.5, True, None], "c\ufffd": {"d": "ok"}})
        json.dumps(cleaned, ensure_ascii=False, allow_nan=False).encode("utf-8")
        with self.assertRaises(ValueError):
            clean_record(json.loads("[" * 200 + "]" * 200))

    def test_the_report_itself_survives_the_reviews_inputs(self):
        video = video_item()
        video["snippet"]["title"] = "bad \ud83d title"
        video["statistics"] = {"viewCount": INF, "likeCount": BIG, "commentCount": "1e999"}
        video["contentDetails"]["duration"] = "PT" + "9" * 5000 + "S"
        channel = channel_item()
        channel["statistics"] = {"subscriberCount": INF, "videoCount": BIG}
        uploads = [upload_item(i, BIG) for i in range(5)] + [upload_item(9, INF)]
        report = check_public_video(video, channel, channel_videos=uploads, now=NOW)
        json.dumps(report, ensure_ascii=False, allow_nan=False).encode("utf-8")
        self.assertEqual(report["video"]["title"], "bad \ufffd title")
        self.assertEqual([report["video"]["views"], report["video"]["likes"], report["video"]["comments"]], [None] * 3)
        self.assertEqual([report["channel"]["subscribers"], report["channel"]["video_count"]], [None, None])
        # A channel or uploads record nested without end is "not fetched"; such a video record is refused.
        deep = json.loads("[" * 200 + "]" * 200)
        partial = check_public_video(video_item(), {**channel_item(), "x": deep}, channel_videos=[{"x": deep}], now=NOW)
        self.assertIsNone(partial["channel"]["title"])
        with self.assertRaises(ValueError):
            check_public_video({**video_item(), "x": deep}, None, now=NOW)


# --- The upload checklist ---

WHATIF = "What if it snowed in Chennai? Imagine snow on Marina Beach."
SLEEP = ("Staying awake for a whole night changes your body within hours. Your reaction time slows the way it does "
         "after a few drinks. Your brain starts taking tiny naps you do not notice. One good night of sleep fixes most of it.")
TANGLISH = "Oru naal thoongaama irundha enna aagum theriyuma. Un udambu maara aarambikkum. Athu romba mukkiyam."
HINGLISH = "Agar aap ek raat nahi sote to kya hota hai. Aapka dimaag dheere kaam karta hai. Yeh bahut zaroori hai."


def brief(script=SLEEP, visuals="2D animated explainer with an illustrated body diagram", fmt="youtube_shorts",
          language="english", video_language="english", dur=48, **extra) -> dict:
    built = build_creator_brief(script=script, video_format=fmt, language=language, duration_seconds=dur,
                                voice_over="present", visual_requirements=visuals, **extra)
    return {**built, "video_language": video_language, "channel_scope": "connected"}


def package(title="What an all-nighter does inside your body") -> dict:
    return {"title": title, "description": "One night without sleep changes more than your mood.\n\n#sleep #science #shorts",
            "tags": ["all nighter", "sleep science", "yt", "shorts"], "hashtags": ["#sleep"], "thumbnail_texts": ["X"]}


def items(creator_brief: dict, title: str | None = None) -> dict[str, dict]:
    rows = build_upload_checklist(creator_brief=creator_brief, package=package(title) if title else package(), gate={},
                                  channel_scope="connected")
    return {row["id"]: row for row in rows}


class AiUseOnAnimatedWorkTests(unittest.TestCase):
    def test_an_animated_look_that_rules_out_photorealism_is_never_a_flat_yes(self):
        for visuals in (
            "Flat 2D animation, avoid a photorealistic look", "2D cartoon, without photorealistic textures",
            "Cartoon style rather than photorealistic", "Hand-drawn animation; nothing photorealistic",
            "Stylised animation, far from lifelike", "Low-poly animation that never looks real",
            "Animated; must not be mistaken for real footage, no photoreal shots",
            "Anime style. Reference: photorealistic lighting only", "Pixel art, deliberately unrealistic",
            "Watercolour illustration instead of photorealistic renders", "2D animation, avoiding realism",
        ):
            with self.subTest(visuals=visuals):
                item = items(brief(script=WHATIF, visuals=visuals))["ai_disclosure"]
                self.assertIn(item["status"], {"ok", "check"}, item["detail"])
                self.assertFalse(item["detail"].startswith("Answer: Yes."), item["detail"])
                self.assertNotIn("That is a realistic-looking picture", item["detail"])
                self.assertIn("support.google.com", item["source"])

    def test_the_plainly_negated_looks_are_a_no(self):
        for visuals in ("Flat 2D animation, avoid a photorealistic look", "2D cartoon, without photorealistic textures",
                        "Cartoon style rather than photorealistic", "Hand-drawn animation; nothing photorealistic",
                        "Stylised animation, far from lifelike"):
            with self.subTest(visuals=visuals):
                item = items(brief(script=WHATIF, visuals=visuals))["ai_disclosure"]
                self.assertEqual(item["status"], "ok", item["detail"])
                self.assertTrue(item["detail"].startswith("Answer: No"), item["detail"])

    def test_a_photorealistic_what_if_is_still_a_yes(self):
        item = items(brief(script=WHATIF, visuals="Photorealistic AI video of Marina Beach covered in snow"))["ai_disclosure"]
        self.assertEqual(item["status"], "action")
        self.assertTrue(item["detail"].startswith("Answer: Yes."), item["detail"])


class SpokenLanguageFromThePackageTests(unittest.TestCase):
    def test_a_tanglish_or_hinglish_package_is_not_told_its_narration_is_english(self):
        for language, script, title, name in (
            ("tanglish", TANGLISH, "Oru naal thoongaama irundha enna aagum", "Tamil"),
            ("hinglish", HINGLISH, "Agar insaan gayab ho jaye to kya hoga", "Hindi"),
        ):
            for video_language in ("auto", "", "english"):
                with self.subTest(language=language, video_language=video_language):
                    item = items(brief(script=script, language=language, video_language=video_language), title)["language"]
                    self.assertNotIn("English", item["label"])
                    self.assertIn(name, item["label"])
                    self.assertIn("assumed from the package language", item["detail"])

    def test_tamil_and_hindi_packages_too(self):
        for language, script, name in (("tamil", TANGLISH, "Tamil"), ("hindi", HINGLISH, "Hindi")):
            with self.subTest(language=language):
                item = items(brief(script=script, language=language, video_language="auto"))["language"]
                self.assertIn(f"narration in {name}", item["label"])
                self.assertIn("assumed", item["detail"])

    def test_a_language_the_creator_chose_is_not_overridden(self):
        item = items(brief(script=TANGLISH, language="tanglish", video_language="tamil"),
                     "Oru naal thoongaama irundha enna aagum")["language"]
        self.assertNotIn("assumed", item["detail"])
        item = items(brief(script=SLEEP, language="hindi", video_language="tamil"))["language"]
        self.assertIn("narration in Tamil", item["label"])
        self.assertNotIn("assumed", item["detail"])
        english = items(brief(script=SLEEP, language="english", video_language="english"))["language"]
        self.assertIn("both English", english["label"])
        self.assertNotIn("assumed", english["detail"])


class OriginalityTests(unittest.TestCase):
    def test_an_explainer_or_tutorial_is_not_said_to_be_built_on_a_quotation(self):
        for name, creator_brief in (
            ("explainer", brief()),
            ("explainer whose words mention quoting nothing", brief(
                script="AI can now clone a voice in three seconds. Kids love it, and music labels hate it.")),
            ("gameplay tutorial", brief(
                script="Today we speedrun the first world. Watch the wall clip at the start.",
                visuals="Screen-recorded gameplay with my face-cam in the corner", fmt="tutorial", dur=600)),
        ):
            with self.subTest(name=name):
                item = items(creator_brief).get("originality")
                self.assertNotIn("quotation", item["detail"] if item else "")

    def test_a_quote_short_still_is(self):
        supplied = brief(script='"The obstacle is the way." Marcus Aurelius wrote that two thousand years ago.',
                         visuals="Stock footage of mountains with the quote as on-screen text",
                         exact_quote="The obstacle is the way.")
        inferred = brief(script='"The obstacle is the way." - Marcus Aurelius', visuals="Stock footage of mountains")
        for name, creator_brief in (("supplied", supplied), ("inferred", inferred)):
            with self.subTest(name=name):
                self.assertIn("it is built on a quotation", items(creator_brief)["originality"]["detail"])
        by_hand = items({"content": "The obstacle is the way.", "exact_quote": "The obstacle is the way.",
                         "video_format": "youtube_shorts", "duration_seconds": 20})
        self.assertIn("it is built on a quotation", by_hand["originality"]["detail"])
