"""The manual probe script: prints the review or the prompt, never a key, and no request in tests."""

from __future__ import annotations

import contextlib
import importlib.util
import io
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

from win_engine.llm import fidelity_judge

_SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "fidelity_judge_probe.py"
_spec = importlib.util.spec_from_file_location("fidelity_judge_probe", _SCRIPT)
probe = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(probe)

KEY = "AIzaSy-probe-test-key-never-printed"
ENV = {"WIN_ENGINE_GEMINI_API_KEY": KEY, "WIN_ENGINE_GEMINI_MODEL": "test"}


def run(argv: list[str]) -> tuple[int, str]:
    out = io.StringIO()
    # The script reconfigures a real console for Tamil; a StringIO has nothing to reconfigure.
    with contextlib.redirect_stdout(out):
        code = probe.main(argv)
    return code, out.getvalue()


def http_reply(items: list[dict]) -> MagicMock:
    response = MagicMock(status_code=200, headers={})
    response.json.return_value = {"candidates": [{"content": {"parts": [{"text": json.dumps({"items": items})}]},
                                                  "finishReason": "STOP"}]}
    return response


class ProbeTests(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        self.path = os.path.join(self.folder.name, "package.json")
        Path(self.path).write_text(json.dumps({
            "script": "Honey found in old tombs was still safe to eat.",
            "creator_brief": {"claim_restrictions": "Do not give medical advice."},
            "titles": ["Why honey lasts", "தேன் ஏன் கெடாது?"], "description": "Honey keeps.",
            "thumbnail_texts": ["HONEY NEVER SPOILS?"], "language": "tamil",
            "expect_rejected": ["Why honey lasts"],
        }, ensure_ascii=False), encoding="utf-8")

    def test_no_arguments_prints_the_usage(self):
        code, output = run([])
        self.assertEqual(code, 2)
        self.assertIn("--show-prompt", output)

    @patch("win_engine.llm.gemini_client.httpx.post")
    def test_show_prompt_prints_the_exact_prompt_and_sends_nothing(self, post):
        with patch.dict(os.environ, ENV):
            code, output = run(["--show-prompt", self.path])
        post.assert_not_called()
        self.assertEqual(code, 0)
        self.assertIn(fidelity_judge.SYSTEM_INSTRUCTION, output)
        self.assertIn("Honey found in old tombs", output)
        self.assertIn("Do not give medical advice.", output)
        self.assertIn("தேன் ஏன் கெடாது?", output)
        self.assertNotIn(KEY, output)

    @patch("win_engine.llm.gemini_client.httpx.post")
    def test_the_review_is_printed_as_json_without_the_key(self, post):
        post.return_value = http_reply([
            {"n": 1, "verdict": "unsupported", "reason": "No reason is given in the source.", "source_span": ""},
            {"n": 2, "verdict": "supported", "source_span": "Honey found in old tombs was still safe to eat"},
            {"n": 3, "verdict": "supported", "source_span": "was still safe to eat"},
            {"n": 4, "verdict": "misleading", "reason": "Says never.", "source_span": "still safe to eat"},
        ])
        with patch.dict(os.environ, ENV):
            code, output = run([self.path])
        self.assertEqual(post.call_count, 1)
        self.assertNotIn(KEY, output)
        review = json.loads(output[:output.index("\n}") + 2])
        self.assertEqual((review["status"], review["model"], review["file"]), ("reviewed", "test", self.path))
        self.assertEqual([item["verdict"] for item in review["items"]],
                         ["unsupported", "supported", "supported", "misleading"])
        # One text was expected to be rejected; the thumbnail rejection was not expected.
        self.assertIn("OK          want rejected", output)
        self.assertIn("DISAGREES   want accepted  got misleading", output)
        self.assertIn("1 text(s) not judged as expected.", output)
        self.assertEqual(code, 1)

    @patch("win_engine.llm.gemini_client.httpx.post")
    def test_an_unavailable_review_is_reported_not_raised(self, post):
        code, output = run([self.path])     # no key configured in tests
        post.assert_not_called()
        self.assertIn('"status": "unavailable"', output)
        self.assertIn('"reason": "provider_not_configured"', output)
        self.assertIn("NO VERDICT", output)
        self.assertEqual(code, 1)

    @patch("win_engine.llm.gemini_client.httpx.post")
    def test_the_built_in_fixtures_are_the_plan_fixtures(self, post):
        code, output = run(["--fixtures", "--show-prompt"])
        post.assert_not_called()
        self.assertEqual(code, 0)
        self.assertEqual(output.count("=====BEGIN SOURCE"), 3)
        for text in ("Why New York City Subways Could Flood After Dark", "The snow is imaginary.",
                     "It's lonely because you used to be here."):
            self.assertIn(text, output)
        for package in probe.FIXTURES:
            texts = [*package["titles"], package["description"], *package["thumbnail_texts"]]
            self.assertTrue(set(package["expect_rejected"]) <= set(texts), package["label"])
