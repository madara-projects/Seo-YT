"""Gate v3 integration: what the screens read, said truthfully.

Small contracts between the backend and the frontend that were wrong or
missing when the parts were joined: who found a misleading title, what the
90-point note says, which channel a History row was made for, what "channel
history applied" means, no stock viewer promise, grouped video-check findings,
the retry time in a rate-limit answer, and a checklist that reads the
description with the channel footer on it.
"""

import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

from win_engine.analysis.package_builder import build_title_thumbnail_packages, title_gate_status
from win_engine.analysis.public_video_check import check_public_video
from win_engine.analysis.strategy_layer import build_upload_timing
from win_engine.analysis.upload_checklist import build_upload_checklist, with_upload_description_checked
from win_engine.api import routes
from win_engine.api.app import create_app
from win_engine.core.config import Settings
from win_engine.feedback.history_store import HistoryStore
from win_engine.generation.quality_refinement import enforce_quality_target
from win_engine.generation.strategy_engine import _deterministic_score, channel_history_trace
from win_engine.analysis.generation_quality import evaluate_package_quality, refresh_verdict_text

SUBWAY = (
    "If every human vanished, New York's subway could start flooding on a perfectly sunny day. Look at the tracks. "
    "Water seeps in, even when it isn't raining. On a typical day, the pumps pull out about thirteen million gallons."
)
SUBWAY_BRIEF = {"content": SUBWAY, "video_format": "youtube_shorts"}
VANISHED = "What if humans vanished? NYC's subway could flood on a sunny day"
AFTER_DARK = "Why New York City Subways Could Flood After Dark"
HACKERS = "New York Subway Pumps Were Shut Down by Hackers"
QUOTE = "Christmas isn't lonely because I'm alone. It's lonely because you used to be here."


class MisleadingBasisTests(unittest.TestCase):
    """The basis names who found the fault, as the pipeline passes the gate's rows to the builder."""

    def build(self, gate, review):
        rows = [{"title": title, "quality_gate": title_gate_status(title, gate, source="final_quality_gate")}
                for title in (VANISHED, AFTER_DARK, HACKERS)]
        built = build_title_thumbnail_packages(
            rows, SUBWAY_BRIEF, validated=True,
            thumbnail_review={**review, "rejected": gate["sections"]["accuracy"]["rejected"]})
        return {item["title"]: (item["misleading_risk"], item["misleading_risk_basis"]) for item in built}

    def test_a_rule_finding_is_not_credited_to_the_model(self):
        why = "The script never mentions hackers."
        review = {"status": "reviewed", "items": [
            {"kind": "title", "text": VANISHED, "verdict": "supported", "reason": "", "span_verified": True},
            {"kind": "title", "text": HACKERS, "verdict": "contradicted", "reason": why, "span_verified": False},
        ]}
        gate = evaluate_package_quality(
            {"title": VANISHED, "variants": [VANISHED, AFTER_DARK, HACKERS], "description": SUBWAY,
             "tags": ["new york subway", "yt", "shorts"], "hashtags": ["#Subway", "#shorts"]},
            script=SUBWAY, creator_brief=SUBWAY_BRIEF, fidelity_review=review, final=True)
        labels = self.build(gate, review)
        self.assertEqual(labels[AFTER_DARK], ("high", "rules"))
        self.assertEqual(labels[HACKERS], ("high", "model review"))
        self.assertEqual(labels[VANISHED], ("low", "rules and model review"))


class TargetNoteTests(unittest.TestCase):
    GATE = {"verdict": "GREEN", "passed": True, "issues": [], "warnings": [],
            "accepted_candidates": [{"title": "A title"}], "rejected_candidates": [],
            "sections": {"format": {"status": "pass", "notes": []}, "accuracy": {"status": "verified", "rejected": []},
                         "tags": {"status": "pass", "fixed": []}},
            "summary": "Accurate to your script and within YouTube's rules. This says nothing about reach."}

    def result(self, **scores):
        gate = {**self.GATE, "final_seo_quality": {"verdict": "GREEN", "warnings": [], **scores}}
        return refresh_verdict_text(enforce_quality_target(gate))

    def test_the_note_is_in_plain_words_and_names_no_internal_field(self):
        cases = {
            "one": self.result(title_score=95, description_score=84, tag_score=96),
            "two": self.result(title_score=70, description_score=95, tag_score=80),
            "unmeasured": self.result(title_score=None, description_score=95, tag_score=95),
        }
        for name, result in cases.items():
            with self.subTest(case=name):
                note = next(item for item in result["warnings"] if item["code"] == "quality_target_not_met")
                for text in (note["message"], result["summary"]):
                    for internal in ("tag_score", "title_score", "description_score", "90/90", "target not met",
                                     "Manual review required"):
                        self.assertNotIn(internal, text)
                self.assertIn("wording heuristic", note["message"])
                self.assertRegex(note["message"], r"not (?:a view prediction|view predictions)")
                self.assertEqual(result["verdict"], "YELLOW")
                self.assertTrue(result["summary"].startswith("Usable, with something to look at first: The "))
                self.assertNotIn("..", result["summary"])
                self.assertTrue(result["summary"].endswith("This says nothing about reach."))
        self.assertIn("The description wording scores below this tool's own 90-point mark.",
                      cases["one"]["warnings"][0]["message"])
        self.assertIn("title wording and tag relevance score below", cases["two"]["warnings"][0]["message"])
        # A score that could not be measured is not called low.
        self.assertTrue(cases["unmeasured"]["warnings"][0]["message"].startswith(
            "The title wording could not be measured against this tool's own 90-point mark."))
        mixed = self.result(title_score=None, description_score=70, tag_score=95)
        self.assertTrue(mixed["warnings"][0]["message"].startswith(
            "The description wording scores below this tool's own 90-point mark, and the title wording could not "
            "be measured."))

    def test_a_package_that_meets_the_mark_keeps_its_sentence(self):
        result = self.result(title_score=95, description_score=95, tag_score=95)
        self.assertEqual((result["verdict"], result["summary"]), ("GREEN", self.GATE["summary"]))


class HistoryRowChannelTests(unittest.TestCase):
    def test_each_row_says_which_channel_it_was_made_for(self):
        store = HistoryStore(":memory:")

        def save(title, brief):
            payload = {"title": title, **({"creator_brief": brief} if brief is not None else {})}
            return store.record_analysis_run(title, "SEARCH", "story", title, 7, "LOW", "WORKABLE", 40, payload=payload)

        save("Other", {"target_channel": "What If Lab", "channel_scope": "other", "channel_title": "What If Lab"})
        save("Mine", {"target_channel": "", "channel_scope": "connected", "channel_title": "Kind of Lost"})
        save("Old", None)
        save("Odd", {"target_channel": "   ", "channel_scope": "sideways", "channel_title": 7})
        store.record_analysis_run("No payload", "SEARCH", "story", "No payload", 7, "LOW", "WORKABLE", 40)
        rows = {row["title"]: (row["target_channel"], row["channel_scope"], row["channel_title"])
                for row in store.history_runs()}
        self.assertEqual(rows["Other"], ("What If Lab", "other", "What If Lab"))
        self.assertEqual(rows["Mine"], (None, "connected", "Kind of Lost"))
        self.assertEqual(rows["Old"], (None, None, None))
        self.assertEqual(rows["Odd"], (None, None, None))
        self.assertEqual(rows["No payload"], (None, None, None))


class ChannelHistoryLabelTests(unittest.TestCase):
    CHANNEL = {"channel_scope": "connected", "channel_title": "Kind of Lost", "channel_id": "UC-1"}

    def test_applied_is_said_only_when_examples_reached_the_writer(self):
        expected = {
            "examples_supplied": (True, "Channel history: applied (Kind of Lost)"),
            "context_only": (False, "Channel history: available, no reliable pattern, examples not used (Kind of Lost)"),
            "insufficient_evidence": (False, "Channel history: too few comparable videos, not used (Kind of Lost)"),
            "not_applied": (False, "Channel history: not used (the local fallback wrote this package) (Kind of Lost)"),
        }
        for status, (applied, label) in expected.items():
            with self.subTest(status=status):
                trace = channel_history_trace(self.CHANNEL, {}, {"status": status})
                self.assertEqual((trace["applied"], trace["label"]), (applied, label))
                self.assertTrue(trace["reason"].startswith("This package is for the connected channel."))
        # Nothing known about what was used is never read as "applied".
        self.assertIs(channel_history_trace(self.CHANNEL, {}, None)["applied"], False)
        self.assertIs(channel_history_trace(self.CHANNEL, {})["applied"], False)

    def test_other_and_no_channel_are_as_before(self):
        other = channel_history_trace({"channel_scope": "other", "target_channel": "What If Lab"}, {},
                                      {"status": "other_channel_not_applied"})
        self.assertEqual((other["applied"], other["label"]),
                         (False, "Channel history: not applied (other channel: What If Lab)"))
        none = channel_history_trace({"channel_scope": "none_connected"}, {}, {"status": "insufficient_evidence"})
        self.assertEqual((none["applied"], none["label"]), (False, "Channel history: none (no channel connected)"))


class PackageFieldTests(unittest.TestCase):
    def test_no_viewer_promise_is_made_up(self):
        for brief in (SUBWAY_BRIEF, {"exact_quote": QUOTE, "video_format": "youtube_shorts"}, {}):
            built = build_title_thumbnail_packages([{"title": VANISHED}], brief, validated=True)
            self.assertEqual(built[0]["viewer_promise"], "")
        given = {**SUBWAY_BRIEF, "viewer_promise": "  See why the tunnels need people.  "}
        built = build_title_thumbnail_packages([{"title": VANISHED}], given, validated=True)
        self.assertEqual(built[0]["viewer_promise"], "See why the tunnels need people.")

    def test_the_wording_score_rewards_neither_length_nor_hook_words(self):
        topic, context = "cold brew coffee", "how to make cold brew coffee at home"
        plain = _deterministic_score("Cold brew coffee at home", topic, context_text=context)
        hooked = _deterministic_score("The secret truth: never make cold brew coffee at home", topic, context_text=context)
        self.assertEqual(plain, hooked)
        short = _deterministic_score("Cold brew coffee", topic, context_text=context)
        long = _deterministic_score("Cold brew coffee " + "made slowly in a mason jar at home " * 2, topic, context_text=context)
        self.assertEqual(short, long)
        # A title that says what the source says, such as a whole quote, is not marked down for it.
        whole = _deterministic_score(QUOTE, "christmas lonely", context_text=QUOTE)
        part = _deterministic_score("It's lonely because you used to be here.", "christmas lonely", context_text=QUOTE)
        self.assertGreaterEqual(whole, part)
        self.assertEqual(_deterministic_score("", topic), 0.0)
        self.assertLessEqual(plain, 10.0)


class VideoCheckGroupTests(unittest.TestCase):
    def test_every_finding_says_whether_it_is_context_or_a_check(self):
        now = datetime(2026, 12, 24, 12, 0, tzinfo=timezone.utc)
        video = {"id": "abc123def45", "snippet": {"title": "What if humans vanished?", "description": "",
                                                  "publishedAt": "2026-12-24T06:00:00Z", "channelId": "UC-1"},
                 "contentDetails": {"duration": "PT40S"}, "statistics": {"viewCount": "120"}}
        channel = {"id": "UC-1", "snippet": {"title": "What If Lab", "description": ""},
                   "statistics": {"subscriberCount": "12", "videoCount": "3"}}
        report = check_public_video(video, channel, channel_videos=[], now=now)
        groups = {finding["id"]: finding["group"] for finding in report["findings"]}
        self.assertTrue(report["too_early"])
        self.assertEqual({finding["group"] for finding in report["findings"]} - {"context", "check"}, set())
        for context_id in ("too_early", "views_are_starts"):
            self.assertEqual(groups[context_id], "context")
        for finding_id, group in groups.items():
            if finding_id.startswith(("channel_", "views_")) or finding_id == "too_early":
                self.assertEqual(group, "context", finding_id)
        self.assertIn("check", groups.values())
        # Context comes first, so the page can render the groups in order.
        order = [finding["group"] for finding in report["findings"]]
        self.assertEqual(order, sorted(order, key=["context", "check"].index))


class TimingTodayTests(unittest.TestCase):
    def test_no_pattern_says_nothing_about_today(self):
        result = build_upload_timing([], short_form=True, timezone_name="Asia/Kolkata",
                                     now=datetime(2026, 12, 24, 6, tzinfo=timezone.utc))
        self.assertEqual((result["basis"], result["today_recommendation"]), ("no_reliable_pattern", ""))
        other = build_upload_timing([], short_form=True, timezone_name="Asia/Kolkata", owned_history_applicable=False,
                                    now=datetime(2026, 12, 24, 6, tzinfo=timezone.utc))
        self.assertEqual((other["personalized"], other["today_recommendation"]), (False, ""))
        self.assertIn("No posting time is recommended", other["explanation"])


class FooterChecklistTests(unittest.TestCase):
    GENERATED = "If every human vanished, New York's subway could start flooding on a sunny day.\n\n#Subway #shorts"
    FOOTER = "Music: https://example.com/track by Someone (CC BY 3.0)\nSubscribe: https://example.com/subscribe"

    def payload(self, footer=FOOTER, **extra):
        brief = dict(SUBWAY_BRIEF)
        checklist = build_upload_checklist(
            creator_brief=brief,
            package={"title": VANISHED, "description": self.GENERATED, "tags": ["new york subway", "yt", "shorts"],
                     "hashtags": ["#Subway", "#shorts"], "thumbnail_texts": []},
            gate={"verdict": "GREEN"}, channel_scope="connected")
        upload = f"{self.GENERATED}\n\n{footer}" if footer else self.GENERATED
        return {"title": VANISHED, "description": self.GENERATED, "creator_brief": brief,
                "upload_checklist": checklist, "upload_description": upload, "description_footer": footer or "",
                **extra}

    def item(self, payload):
        return next(item for item in payload["upload_checklist"] if item["id"] == "description")

    def test_the_description_item_reads_the_footer_the_creator_pastes(self):
        payload = self.payload()
        self.assertEqual(self.item(payload)["status"], "ok")
        checked = with_upload_description_checked(payload)
        item = self.item(checked)
        self.assertEqual(item["status"], "check")
        self.assertIn("2 links", item["detail"])
        self.assertIn("not clickable", item["detail"])
        # Only that item changed, the order rule still holds, and the saved payload is untouched.
        self.assertEqual({entry["id"] for entry in checked["upload_checklist"]},
                         {entry["id"] for entry in payload["upload_checklist"]})
        self.assertEqual(self.item(payload)["status"], "ok")
        ids = [entry["id"] for entry in checked["upload_checklist"]]
        self.assertEqual((ids[0], ids[-1]), ("first_seconds", "after_upload"))
        statuses = [entry["status"] for entry in checked["upload_checklist"][1:-1]]
        self.assertEqual(statuses, sorted(statuses, key=["action", "check", "ok", "info"].index))
        for entry in checked["upload_checklist"]:
            if entry["id"] != "description":
                self.assertIn(entry, payload["upload_checklist"])

    def test_nothing_changes_without_a_footer_or_a_checklist(self):
        plain = self.payload(footer="")
        self.assertIs(with_upload_description_checked(plain), plain)
        no_list = {**self.payload(), "upload_checklist": []}
        self.assertEqual(with_upload_description_checked(no_list)["upload_checklist"], [])
        for odd in (None, "text", [], {"description_footer": "x"}, {"description_footer": "x", "upload_checklist": "no"}):
            self.assertEqual(with_upload_description_checked(odd), odd)

    def test_the_route_serves_the_checked_item_and_history_keeps_the_generated_one(self):
        with tempfile.TemporaryDirectory() as folder:
            path = str(Path(folder) / "footer.db")
            store = HistoryStore(path)
            saved = self.payload(footer="")
            del saved["upload_description"], saved["description_footer"]
            run_id = store.record_analysis_run(SUBWAY, "SEARCH", "story", VANISHED, 7, "LOW", "WORKABLE", 40, payload=saved)
            settings = Settings(database_path=path, allowed_hosts="testserver", app_environment="development",
                                youtube_api_key=None, gemini_api_key=None)
            with patch.object(routes, "get_settings", return_value=settings), \
                    patch("win_engine.core.config.get_settings", return_value=settings):
                client = TestClient(create_app(), raise_server_exceptions=False)
                before = client.get(f"/api/history/runs/{run_id}").json()["package"]
                self.assertEqual(self.item(before)["status"], "ok")
                self.assertEqual(client.put("/api/settings/description-footer", json={"footer": self.FOOTER}).status_code, 200)
                after = client.get(f"/api/history/runs/{run_id}").json()["package"]
            self.assertEqual(self.item(after)["status"], "check")
            self.assertIn("not clickable", self.item(after)["detail"])
            # The stored run still holds the checklist for the generated description alone.
            self.assertEqual(self.item(store.history_run(run_id)["package"])["status"], "ok")


class RateLimitDetailsTests(unittest.TestCase):
    def test_the_wait_is_in_the_body_as_well_as_the_header(self):
        with tempfile.TemporaryDirectory() as folder:
            settings = Settings(database_path=str(Path(folder) / "limit.db"), allowed_hosts="testserver",
                                app_environment="development", youtube_api_key=None, gemini_api_key=None,
                                analyze_rate_limit_max_requests=1)
            with patch.object(routes, "get_settings", return_value=settings), \
                    patch("win_engine.core.config.get_settings", return_value=settings):
                client = TestClient(create_app(), raise_server_exceptions=False)
                client.post("/api/video-check", json={"url": "not a link"})
                limited = client.post("/api/video-check", json={"url": "not a link"})
        self.assertEqual(limited.status_code, 429)
        error = limited.json()["error"]
        self.assertEqual(error["code"], "rate_limit_exceeded")
        self.assertEqual(error["details"], {"retry_after_seconds": int(limited.headers["Retry-After"])})
        self.assertGreaterEqual(error["details"]["retry_after_seconds"], 1)
