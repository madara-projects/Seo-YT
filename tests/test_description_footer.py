"""The channel-wide description footer: saved in Settings, appended to every copied description.

The footer (music credit, subscribe line, links) is kept out of the generated
package: History stores the generated description alone, the quality gate
checks that alone, and ``upload_description`` joins the footer on at response
time, so editing it changes every package. A published description that ends
with the footer is compared without it.
"""

from __future__ import annotations

import copy
import json
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient
from pydantic import ValidationError

from win_engine.analysis.audit_experiment import build_published_audit
from win_engine.api import routes
from win_engine.api.app import create_app
from win_engine.core.config import Settings
from win_engine.core.schemas import DescriptionFooterRequest
from win_engine.feedback.history_store import HistoryStore
from win_engine.feedback.settings_store import (
    DESCRIPTION_FOOTER_MAX_LENGTH,
    FOOTER_UNREADABLE_WARNING,
    SettingsStore,
    read_description_footer,
    upload_description,
    with_upload_description,
    without_description_footer,
)
from win_engine.generation import ai_shorts
from win_engine.ingestion.research_service import ResearchService
from win_engine.ingestion.youtube_client import YouTubeClient
from win_engine.llm import gemini_client

CREDIT = (
    'Piano: "Salamander Grand Piano V3" by Alexander Holm, licensed under CC BY 3.0 '
    "(https://creativecommons.org/licenses/by/3.0/)"
)
FOOTER = f"{CREDIT}\nSubscribe for a quote every day: https://youtube.com/@kindoflost #KindOfLost"
QUOTE = "Stop explaining yourself to people who already decided to misunderstand you."
UPLOAD_FIELDS = {"upload_description", "description_footer", "upload_description_warning"}


class SettingsStoreTests(unittest.TestCase):
    def setUp(self) -> None:
        self.dir = tempfile.TemporaryDirectory()
        self.store = SettingsStore(HistoryStore(str(Path(self.dir.name) / "settings.db")))

    def tearDown(self) -> None:
        # Fails on Windows (WinError 32) if any connection was left open.
        self.dir.cleanup()

    def test_round_trip_and_clear(self):
        self.assertEqual(self.store.description_footer(), {"footer": "", "updated_at": None})

        saved = self.store.set_description_footer(FOOTER)
        self.assertEqual(saved["footer"], FOOTER)
        datetime.fromisoformat(saved["updated_at"])
        self.assertEqual(self.store.description_footer(), saved)

        replaced = self.store.set_description_footer("Subscribe for more.")
        self.assertEqual(self.store.description_footer()["footer"], "Subscribe for more.")
        self.assertGreaterEqual(replaced["updated_at"], saved["updated_at"])

        # Clearing removes the row, so "no footer" has one form.
        self.assertEqual(self.store.set_description_footer(""), {"footer": "", "updated_at": None})
        self.assertIsNone(self.store.get("description_footer"))
        self.assertEqual(self.store.description_footer(), {"footer": "", "updated_at": None})

    def test_an_in_memory_database_works_too(self):
        store = SettingsStore(HistoryStore(":memory:"))
        store.set_description_footer(FOOTER)
        self.assertEqual(store.description_footer()["footer"], FOOTER)

    def test_a_reset_keeps_the_footer_like_the_channel_connection(self):
        self.store.set_description_footer(FOOTER)
        self.store.history.reset_database()
        self.assertEqual(self.store.description_footer()["footer"], FOOTER)

    def test_an_unreadable_footer_is_none_not_an_error(self):
        with patch.object(SettingsStore, "description_footer", side_effect=RuntimeError("locked")):
            self.assertIsNone(read_description_footer(self.store.history))
        self.assertEqual(read_description_footer(self.store.history), "")


class FooterValidationTests(unittest.TestCase):
    def test_trims_normalizes_line_breaks_and_makes_angle_brackets_youtube_safe(self):
        raw = "  \r\n<3 Piano credit -> CC BY 3.0   \r\n\r\nSubscribe\rLinks More\x07  \n  "
        self.assertEqual(
            DescriptionFooterRequest(footer=raw).footer,
            "‹3 Piano credit -› CC BY 3.0\n\nSubscribe\nLinks\nMore",
        )

    def test_empty_clears(self):
        self.assertEqual(DescriptionFooterRequest(footer="   \n  ").footer, "")

    def test_the_maximum_length_is_counted_after_cleaning(self):
        self.assertEqual(len(DescriptionFooterRequest(footer="x" * DESCRIPTION_FOOTER_MAX_LENGTH).footer), 1500)
        # 2,250 characters sent; "\r\n" becomes one and the last is trimmed, so this fits.
        self.assertEqual(len(DescriptionFooterRequest(footer="x\r\n" * 750).footer), 1499)
        with self.assertRaises(ValidationError) as caught:
            DescriptionFooterRequest(footer="x" * (DESCRIPTION_FOOTER_MAX_LENGTH + 1))
        self.assertIn("Keep the footer to 1,500 characters or fewer; this one has 1,501.", str(caught.exception))

    def test_the_footer_is_required_and_unknown_fields_are_refused(self):
        for body in ({}, {"text": FOOTER}, {"footer": None}, {"footer": 5}, {"footer": FOOTER, "extra": 1}):
            with self.subTest(body=body), self.assertRaises(ValidationError):
                DescriptionFooterRequest(**body)


class UploadDescriptionTests(unittest.TestCase):
    def test_description_blank_line_footer(self):
        self.assertEqual(upload_description("Words.\n\n#shorts\n", FOOTER), f"Words.\n\n#shorts\n\n{FOOTER}")
        self.assertEqual(upload_description("Words.  ", ""), "Words.  ")
        self.assertEqual(upload_description("", FOOTER), FOOTER)

    def test_fields_go_beside_every_description_without_changing_the_package(self):
        package = {"title": "T", "description": "Words.", "multilang": {
            "english": {"description": "Words."}, "tamil": {"description": "சொற்கள்."}, "broken": "x"}}
        original = copy.deepcopy(package)
        result = with_upload_description(package, FOOTER)
        self.assertEqual(package, original)
        self.assertEqual(result["upload_description"], f"Words.\n\n{FOOTER}")
        self.assertEqual(result["description_footer"], FOOTER)
        self.assertIsNone(result["upload_description_warning"])
        self.assertEqual(result["description"], "Words.")
        self.assertEqual(result["multilang"]["tamil"]["upload_description"], f"சொற்கள்.\n\n{FOOTER}")
        self.assertEqual(result["multilang"]["broken"], "x")
        self.assertIsNone(with_upload_description(None, FOOTER))

    def test_no_footer_means_the_description_itself(self):
        result = with_upload_description({"description": "Words."}, "")
        self.assertEqual(
            {key: result[key] for key in UPLOAD_FIELDS},
            {"upload_description": "Words.", "description_footer": "", "upload_description_warning": None},
        )

    def test_over_youtubes_limit_is_still_returned_with_a_warning(self):
        description = "a" * 4000
        result = with_upload_description({"description": description}, "b" * 1200)
        self.assertEqual(len(result["upload_description"]), 5202)
        self.assertIn("5,202 characters", result["upload_description_warning"])
        self.assertIn("5,000", result["upload_description_warning"])
        # A long description without a footer is not the footer's warning to give.
        self.assertIsNone(with_upload_description({"description": "a" * 5100}, "")["upload_description_warning"])

    def test_an_unreadable_footer_warns_instead_of_dropping_silently(self):
        result = with_upload_description({"description": "Words."}, None)
        self.assertEqual(result["upload_description"], "Words.")
        self.assertEqual(result["upload_description_warning"], FOOTER_UNREADABLE_WARNING)


class WithoutFooterTests(unittest.TestCase):
    def test_a_trailing_footer_is_removed_whatever_the_whitespace(self):
        published = "Words.\n\n#shorts\n\n" + FOOTER.replace("\n", "  \n\n ").replace(" by ", "\nby ") + "\n"
        self.assertEqual(without_description_footer(published, FOOTER), ("Words.\n\n#shorts", True))

    def test_anything_else_is_kept(self):
        for published in (f"{FOOTER}\n\nWords after the footer.", f"Words.x{FOOTER}", "Words."):
            with self.subTest(published=published):
                self.assertEqual(without_description_footer(published, FOOTER), (published, False))
        self.assertEqual(without_description_footer("Words.", ""), ("Words.", False))
        self.assertEqual(without_description_footer("Words.", None), ("Words.", False))
        self.assertEqual(without_description_footer(FOOTER, FOOTER), ("", True))


class AuditComparisonTests(unittest.TestCase):
    DESCRIPTION = "💭 Words that stay.\n\n#shorts #quotes"

    def audit(self, published_description: str, footer: str | None) -> dict:
        context = {
            "run": {"id": 1, "title": "T", "package": {
                "title": "T", "description": self.DESCRIPTION, "tags": ["a"], "hashtags": ["#shorts", "#quotes"]}},
            "link": {"id": 1, "youtube_metadata": {"title": "T", "description": published_description, "tags": ["a"]},
                     "metadata_synced_at": "2026-12-01T00:00:00+00:00"},
            "snapshots": [],
        }
        if footer is not None:
            context["description_footer"] = footer
        return build_published_audit(context)

    @staticmethod
    def field(audit: dict, name: str) -> dict:
        return next(item for item in audit["comparisons"] if item["field"] == name)

    def test_the_footer_is_not_reported_as_a_difference(self):
        published = f"{self.DESCRIPTION}\n\n{FOOTER.replace(chr(10), '   ')}"
        audit = self.audit(published, FOOTER)
        description, hashtags = self.field(audit, "description"), self.field(audit, "hashtags")
        self.assertEqual(description["generated_to_published"], "exact_match")
        self.assertEqual(description["published"], self.DESCRIPTION)
        self.assertTrue(description["description_footer_excluded"])
        # The footer's own hashtag is not an added hashtag.
        self.assertEqual(hashtags["generated_to_published"], "exact_match")
        self.assertNotIn("published_metadata_changed", [item["code"] for item in audit["findings"]])
        # What YouTube has is still reported whole.
        self.assertEqual(audit["published_reality"]["description"], published)
        self.assertIn("#KindOfLost", audit["published_reality"]["hashtags"])
        self.assertTrue(audit["published_reality"]["description_footer_excluded"])

    def test_without_a_footer_setting_the_comparison_is_unchanged(self):
        audit = self.audit(f"{self.DESCRIPTION}\n\n{FOOTER}", None)
        self.assertEqual(self.field(audit, "description")["generated_to_published"], "changed")
        self.assertFalse(self.field(audit, "description")["description_footer_excluded"])
        self.assertFalse(audit["published_reality"]["description_footer_excluded"])

    def test_a_real_edit_is_still_a_difference(self):
        audit = self.audit(f"Rewritten by hand.\n\n{FOOTER}", FOOTER)
        self.assertEqual(self.field(audit, "description")["generated_to_published"], "changed")
        self.assertEqual(self.field(audit, "description")["published"], "Rewritten by hand.")


def _without_upload_fields(package: dict) -> dict:
    """The package as the generator made it: the three upload fields gone, from its language packages too."""
    result = {key: value for key, value in package.items() if key not in UPLOAD_FIELDS}
    if isinstance(result.get("multilang"), dict):
        result["multilang"] = {
            language: {key: value for key, value in entry.items() if key not in UPLOAD_FIELDS}
            if isinstance(entry, dict) else entry
            for language, entry in result["multilang"].items()
        }
    return result


def _plan(quote: str, parts: int, language: str) -> dict:
    """What flow_prompts.plan_flow_shots returns, in its documented shape (see test_ai_shorts_api)."""
    return {
        "quote": quote, "language": language, "parts": parts, "total_seconds": 8 * parts,
        "mood": {"feeling": "quiet resolve", "keywords": ["rain", "night"], "visual_metaphor": "a rainy street at night",
                 "palette": "deep blue", "pace": "slow"},
        "shots": [{"part": part, "seconds": 8, "title": f"Part {part}", "prompt": "Cinematic vertical shot of a rainy street.",
                   "flow_mode": "text_to_video" if part == 1 else "extend", "continuity": ""} for part in range(1, parts + 1)],
        "negative_prompt": "on-screen text", "audio": {"style": "ambient", "description": "soft rain"},
        "text_overlay_plan": [{"part": part, "seconds": 8, "lines": [quote]} for part in range(1, parts + 1)],
        "flow_steps": ["Open Google Flow."], "cautions": [], "checks": {"passed": True, "issues": [], "warnings": []},
        "generation_source": "fallback", "provider": {"status": "gemini_unavailable"},
    }


class FooterApiTests(unittest.TestCase):
    def setUp(self) -> None:
        self.dir = tempfile.TemporaryDirectory()
        self.path = str(Path(self.dir.name) / "footer.db")
        self.settings = Settings(database_path=self.path, allowed_hosts="testserver", app_environment="development",
                                 analyze_rate_limit_max_requests=50)
        self.patches = [
            patch.object(routes, "get_settings", return_value=self.settings),
            patch("win_engine.core.config.get_settings", return_value=self.settings),
            # Gemini is off: every package is the local writer's, with no call.
            patch.object(gemini_client, "is_available", return_value=False),
            patch.object(YouTubeClient, "__init__", side_effect=AssertionError("no YouTube client in these tests")),
        ]
        for item in self.patches:
            item.start()
        self.client = TestClient(create_app(), raise_server_exceptions=False)
        self.store = HistoryStore(self.path)

    def tearDown(self) -> None:
        for item in self.patches:
            item.stop()
        self.dir.cleanup()

    def put_footer(self, footer: str) -> dict:
        response = self.client.put("/api/settings/description-footer", json={"footer": footer})
        self.assertEqual(response.status_code, 200, response.text)
        return response.json()

    def test_get_and_put(self):
        self.assertEqual(
            self.client.get("/api/settings/description-footer").json(),
            {"footer": "", "updated_at": None, "max_length": 1500},
        )
        saved = self.put_footer(f"  {CREDIT}\r\n<3 Subscribe  ")
        self.assertEqual(saved["footer"], f"{CREDIT}\n‹3 Subscribe")
        self.assertEqual(saved["max_length"], 1500)
        datetime.fromisoformat(saved["updated_at"])
        self.assertEqual(self.client.get("/api/settings/description-footer").json(), saved)

        self.assertEqual(self.put_footer(""), {"footer": "", "updated_at": None, "max_length": 1500})
        self.assertEqual(self.client.get("/api/settings/description-footer").json()["footer"], "")

    def test_invalid_footers_are_refused_and_nothing_changes(self):
        self.put_footer(FOOTER)
        cases = {
            "too long": ({"footer": "x" * 1501}, "footer: Keep the footer to 1,500 characters or fewer; this one has 1,501."),
            "misspelled field": ({"text": "new"}, None),
            "null": ({"footer": None}, None),
        }
        for name, (body, message) in cases.items():
            with self.subTest(case=name):
                response = self.client.put("/api/settings/description-footer", json=body)
                self.assertEqual(response.status_code, 422, response.text)
                self.assertEqual(response.json()["error"]["code"], "validation_error")
                if message:
                    self.assertEqual(response.json()["error"]["message"], message)
        self.assertEqual(self.client.get("/api/settings/description-footer").json()["footer"], FOOTER)

    def test_analyze_returns_the_upload_description_and_the_gate_sees_only_the_generated_one(self):
        self.put_footer(FOOTER)
        research = {
            "history_store": self.store, "youtube_results": [], "entity_signals": [], "top_opportunities": [],
            "upload_timing": {}, "thumbnail_intelligence": {}, "keyword_signals": [], "research_queries": [],
            "research_decision": {}, "research_warnings": [], "cache_policy": "evergreen",
        }
        generated: list[dict] = []
        real_generate = routes.generate_seo_suggestions

        def spy(*args, **kwargs):
            result = real_generate(*args, **kwargs)
            generated.append(copy.deepcopy(result))
            return result

        # The research service is replaced whole: building it builds a YouTube client.
        with patch.object(routes, "ResearchService") as service, \
                patch.object(routes, "generate_seo_suggestions", side_effect=spy):
            service.return_value.gather.return_value = research
            response = self.client.post("/analyze", json={
                "script": "How to make cold brew coffee at home with a mason jar and cold water, steeped overnight.",
            })
        self.assertEqual(response.status_code, 200, response.text)
        body = response.json()
        package = generated[0]

        self.assertTrue(body["description"])
        self.assertEqual(body["description"], package["description"])
        self.assertEqual(body["upload_description"], f"{package['description'].rstrip()}\n\n{FOOTER}")
        self.assertEqual(body["description_footer"], FOOTER)
        self.assertIsNone(body["upload_description_warning"])
        # The route adds the three fields and the channel package, and nothing
        # else: the gate's verdict is the one made on the generated description.
        # No channel of this app has a house profile here, so that package is empty.
        self.assertEqual(body.pop("channel_package"), {})
        self.assertEqual(_without_upload_fields(body), json.loads(json.dumps(package)))
        self.assertNotIn("Salamander", json.dumps(package))
        for language, entry in body["multilang"].items():
            if isinstance(entry, dict) and isinstance(entry.get("description"), str):
                with self.subTest(language=language):
                    self.assertEqual(entry["upload_description"], f"{entry['description'].rstrip()}\n\n{FOOTER}")
        # History keeps the generated package only.
        saved = self.store.history_run(body["history_run_id"])["package"]
        self.assertNotIn("upload_description", saved)
        self.assertNotIn("Salamander", json.dumps(saved))

    def test_ai_shorts_generate_and_plan_carry_the_upload_description(self):
        self.put_footer(FOOTER)
        with patch.object(ResearchService, "gather", side_effect=AssertionError("no research on the AI Shorts path")), \
                patch.object(ai_shorts, "_plan_flow_shots", side_effect=lambda quote, **kw: _plan(quote, kw["parts"], kw["language"])):
            response = self.client.post("/api/ai-shorts/generate", json={"quote": QUOTE})
        self.assertEqual(response.status_code, 200, response.text)
        package = response.json()["package"]
        self.assertIn("#shorts", package["description"])
        self.assertEqual(package["upload_description"], f"{package['description'].rstrip()}\n\n{FOOTER}")
        self.assertEqual(package["description_footer"], FOOTER)

        plan_id = response.json()["id"]
        self.put_footer("Subscribe for more.")
        reread = self.client.get(f"/api/ai-shorts/plans/{plan_id}").json()["package"]
        # Computed from the footer as it is now, not the one at generation time.
        self.assertEqual(reread["upload_description"], f"{package['description'].rstrip()}\n\nSubscribe for more.")
        saved = self.store.history_run(response.json()["analysis_run_id"])["package"]
        self.assertNotIn("upload_description", saved)

    def record_run(self, description: str) -> int:
        run_id = self.store.record_analysis_run(
            query="q", intent="emotional", content_angle="quote", title="A title", title_score=80.0,
            retention_risk="low", opportunity_label="UNMEASURED", opportunity_score=None,
            payload={"title": "A title", "description": description, "tags": ["a"], "hashtags": ["#shorts"],
                     "title_thumbnail_packages": [{"package_id": "package-a", "title": "A title"}],
                     "multilang": {"english": {"title": "A title", "description": description}}},
        )
        self.store.select_generated_package(run_id, "package-a")
        return run_id

    def test_history_detail_follows_the_current_footer(self):
        run_id = self.record_run("Words.\n\n#shorts")
        no_footer = self.client.get(f"/api/history/runs/{run_id}").json()
        self.assertEqual(no_footer["package"]["upload_description"], "Words.\n\n#shorts")
        self.assertEqual(no_footer["package"]["description_footer"], "")

        self.put_footer(FOOTER)
        run = self.client.get(f"/api/history/runs/{run_id}").json()
        expected = f"Words.\n\n#shorts\n\n{FOOTER}"
        self.assertEqual(run["package"]["description"], "Words.\n\n#shorts")
        self.assertEqual(run["package"]["upload_description"], expected)
        self.assertEqual(run["package"]["multilang"]["english"]["upload_description"], expected)
        self.assertEqual(run["selected_package"]["package"]["upload_description"], expected)
        self.assertEqual(run["selected_package"]["package"]["description_footer"], FOOTER)
        self.assertNotIn("upload_description", self.store.history_run(run_id)["package"])

    def test_history_detail_warns_when_the_footer_makes_it_too_long(self):
        run_id = self.record_run("a" * 4000)
        self.put_footer("b" * 1200)
        package = self.client.get(f"/api/history/runs/{run_id}").json()["package"]
        self.assertEqual(len(package["upload_description"]), 5202)
        self.assertIn("YouTube allows 5,000", package["upload_description_warning"])

    def test_a_footer_that_cannot_be_read_still_returns_the_package(self):
        run_id = self.record_run("Words.")
        with patch.object(SettingsStore, "description_footer", side_effect=RuntimeError("database is locked")):
            response = self.client.get(f"/api/history/runs/{run_id}")
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(response.json()["package"]["upload_description"], "Words.")
        self.assertEqual(response.json()["package"]["upload_description_warning"], FOOTER_UNREADABLE_WARNING)

    def test_settings_status_reports_a_refused_sign_in(self):
        status = {"configured": True, "connected": True, "reconnect_required": True,
                  "auth_failed_at": "2026-11-07T03:00:00+00:00", "channel": {"title": "Kind of Lost"}}
        with patch.object(routes.YouTubeChannelService, "status", return_value=status):
            oauth = self.client.get("/api/settings/status").json()["youtube_oauth"]
        self.assertTrue(oauth["connected"])
        self.assertTrue(oauth["reconnect_required"])
        self.assertEqual(oauth["auth_failed_at"], "2026-11-07T03:00:00+00:00")
        self.assertEqual(oauth["channel_title"], "Kind of Lost")

        # A status without the keys (an older service) reads as unknown, not an error.
        with patch.object(routes.YouTubeChannelService, "status", return_value={"configured": False, "connected": False}):
            oauth = self.client.get("/api/settings/status").json()["youtube_oauth"]
        self.assertIsNone(oauth["reconnect_required"])
        self.assertIsNone(oauth["auth_failed_at"])

        # The real service with nothing connected: no refusal known.
        oauth = self.client.get("/api/settings/status").json()["youtube_oauth"]
        self.assertFalse(oauth["connected"])
        self.assertIs(oauth["reconnect_required"], False)
        self.assertIsNone(oauth["auth_failed_at"])


if __name__ == "__main__":
    unittest.main()
