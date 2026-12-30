"""Round 2: what the Gemini client sends to each model family, and what it does when a field is refused."""

from __future__ import annotations

import json
import os
import unittest
from unittest.mock import MagicMock, patch

import httpx
from pydantic import ValidationError

from win_engine.core.config import Settings
from win_engine.llm import gemini_client
from win_engine.llm.gemini_client import model_capabilities

KEY_ENV = {"WIN_ENGINE_GEMINI_API_KEY": "test-key-not-real"}
SCHEMA = {"type": "object", "properties": {"ok": {"type": "boolean"}}, "required": ["ok"]}


def env(model: str, **extra: str) -> dict[str, str]:
    return {**KEY_ENV, "WIN_ENGINE_GEMINI_MODEL": model, "WIN_ENGINE_GEMINI_FALLBACK_MODEL": "", **extra}


def success(text: str = '{"ok": true}', **body: object) -> MagicMock:
    response = MagicMock(status_code=200, headers={})
    response.json.return_value = {"candidates": [{"content": {"parts": [{"text": text}]}, "finishReason": "STOP"}],
                                  **body}
    return response


def refusal(message: str) -> httpx.Response:
    """An HTTP 400 as Gemini sends it: the field is named in error.message."""
    return httpx.Response(400, json={"error": {"code": 400, "status": "INVALID_ARGUMENT", "message": message}})


class Recorder:
    """Stands in for httpx.post: keeps every generationConfig and URL, answers from a list or a function."""

    def __init__(self, answer=None):
        self.configs: list[dict] = []
        self.urls: list[str] = []
        self.answer = answer or (lambda config, url: success())

    def __call__(self, url, **kwargs):
        config = json.loads(json.dumps(kwargs["json"]["generationConfig"]))
        self.configs.append(config)
        self.urls.append(url)
        return self.answer(config, url)


def call(recorder: Recorder, environment: dict[str, str], **kwargs):
    with patch("win_engine.llm.gemini_client.httpx.post", side_effect=recorder), \
            patch("win_engine.llm.gemini_client.time.sleep"), patch.dict(os.environ, environment):
        return gemini_client.generate_with_diagnostics("prompt", "system", **kwargs)


class CapabilityTableTests(unittest.TestCase):
    def test_families_named_by_google_are_read_from_one_table(self):
        cases = {
            # model: (temperature is sent, thinking levels)
            "gemini-3.5-flash-lite": (False, ("minimal", "low", "medium", "high")),
            "gemini-3.6-flash": (False, ("minimal", "low", "medium", "high")),
            "gemini-3.8-flash": (False, ("low", "medium", "high")),
            "gemini-helium": (False, ("minimal", "low", "medium", "high", "xhigh")),
            "gemini-4-carbon": (False, ("low", "medium", "high")),
            "gemini-4-neon": (False, ("low", "medium", "high", "xhigh")),
            "gemini-3.1-flash-lite": (True, ("minimal", "low", "medium", "high")),
            "gemini-3.1-pro-preview": (True, ("low", "medium", "high")),
            "gemini-2.5-flash-lite": (True, ()),
        }
        for model, (sampling, levels) in cases.items():
            with self.subTest(model=model):
                family = model_capabilities(model)
                self.assertEqual((family.sampling, family.levels), (sampling, levels))
        # The name ListModels gives, and capitals, are the same model.
        self.assertEqual(model_capabilities("models/Gemini-Helium"), model_capabilities("gemini-helium"))

    def test_a_name_the_table_does_not_know_is_placed_by_its_number(self):
        newer = model_capabilities("gemini-5-quartz")
        self.assertFalse(newer.sampling)
        self.assertEqual(newer.levels, ("low", "medium", "high"))
        self.assertEqual(model_capabilities("gemini-3.9-flash"), newer)
        self.assertEqual(model_capabilities("gemini-flash-latest"), newer)   # a named model or an alias
        self.assertTrue(model_capabilities("gemini-3.2-flash").sampling)
        self.assertEqual(model_capabilities("gemini-3.2-flash").levels, ("low", "medium", "high"))
        # An old Gemini or something that is not Gemini at all: the request this client always sent.
        for legacy in ("gemini-1.5-pro", "test", "thinker", ""):
            with self.subTest(model=legacy):
                family = model_capabilities(legacy)
                self.assertTrue(family.sampling)
                self.assertEqual(family.levels, ())


class SamplingTests(unittest.TestCase):
    def test_temperature_is_not_sent_to_families_that_ignore_it(self):
        for model in ("gemini-3.5-flash-lite", "gemini-3.8-flash", "gemini-helium", "gemini-4-carbon"):
            with self.subTest(model=model):
                recorder = Recorder()
                text, _ = call(recorder, env(model), temperature=0.0)
                self.assertTrue(text)
                self.assertNotIn("temperature", recorder.configs[0])
                for dead in ("topP", "topK", "candidateCount"):
                    self.assertNotIn(dead, recorder.configs[0])

    def test_temperature_still_reaches_the_families_that_read_it(self):
        for model, temperature in (("gemini-3.1-flash-lite", 0.0), ("gemini-2.5-flash-lite", 0.4), ("test", 0.7)):
            with self.subTest(model=model):
                recorder = Recorder()
                call(recorder, env(model), temperature=temperature)
                self.assertEqual(recorder.configs[0]["temperature"], temperature)

    def test_the_backup_model_gets_the_request_its_own_family_takes(self):
        def answer(config, url):
            return MagicMock(status_code=503, headers={}) if "gemini-3.5-flash-lite" in url else success()
        recorder = Recorder(answer)
        environment = env("gemini-3.5-flash-lite", WIN_ENGINE_GEMINI_FALLBACK_MODEL="gemini-3.1-flash-lite",
                          WIN_ENGINE_GEMINI_TRANSIENT_RETRIES="0")
        text, trace = call(recorder, environment, temperature=0.2, thinking_level="xhigh")
        self.assertTrue(text)
        self.assertTrue(trace["backup_model_used"])
        self.assertNotIn("temperature", recorder.configs[0])
        self.assertEqual(recorder.configs[1]["temperature"], 0.2)
        self.assertEqual(recorder.configs[1]["thinkingConfig"], {"thinkingLevel": "high"})


class ThinkingTests(unittest.TestCase):
    def assert_one_thinking_field(self, config: dict) -> None:
        thinking = config.get("thinkingConfig", {})
        self.assertLessEqual(len(thinking), 1, thinking)
        self.assertFalse({"thinkingLevel", "thinkingBudget"} <= set(thinking))

    def test_a_level_replaces_the_budget_and_the_two_are_never_sent_together(self):
        for model in ("gemini-3.5-flash-lite", "gemini-helium", "gemini-4-carbon", "gemini-3.1-flash-lite",
                      "gemini-2.5-flash-lite", "test"):
            for level in (None, "minimal", "low", "medium", "high", "xhigh"):
                for budget in ("-1", "0", "1024"):
                    with self.subTest(model=model, level=level, budget=budget):
                        recorder = Recorder()
                        call(recorder, env(model, WIN_ENGINE_GEMINI_THINKING_BUDGET=budget), thinking_level=level)
                        self.assert_one_thinking_field(recorder.configs[0])

    def test_a_level_is_sent_as_thinking_level_where_the_family_has_levels(self):
        recorder = Recorder()
        _, trace = call(recorder, env("gemini-3.5-flash-lite", WIN_ENGINE_GEMINI_THINKING_BUDGET="1024"),
                        thinking_level="High")
        self.assertEqual(recorder.configs[0]["thinkingConfig"], {"thinkingLevel": "high"})
        self.assertEqual(trace["thinking"], "level:high")

    def test_a_level_the_family_lacks_becomes_the_nearest_one_it_has(self):
        cases = (("gemini-3.5-flash-lite", "xhigh", "high"), ("gemini-3.8-flash", "minimal", "low"),
                 ("gemini-4-carbon", "xhigh", "high"), ("gemini-helium", "xhigh", "xhigh"),
                 ("gemini-3-pro-preview", "medium", "low"), ("gemini-5-quartz", "minimal", "low"))
        for model, asked, sent in cases:
            with self.subTest(model=model, asked=asked):
                recorder = Recorder()
                call(recorder, env(model), thinking_level=asked)
                self.assertEqual(recorder.configs[0]["thinkingConfig"], {"thinkingLevel": sent})

    def test_a_family_with_budgets_only_gets_the_budget_of_that_level(self):
        for model in ("gemini-2.5-flash-lite", "test"):
            with self.subTest(model=model):
                recorder = Recorder()
                call(recorder, env(model), thinking_level="medium")
                self.assertEqual(recorder.configs[0]["thinkingConfig"], {"thinkingBudget": 4096})

    def test_without_a_level_the_configured_budget_is_sent_as_before(self):
        recorder = Recorder()
        _, trace = call(recorder, env("gemini-3.5-flash-lite", WIN_ENGINE_GEMINI_THINKING_BUDGET="1024"))
        self.assertEqual(recorder.configs[0]["thinkingConfig"], {"thinkingBudget": 1024})
        self.assertEqual(trace["thinking"], "budget:1024")
        recorder = Recorder()
        _, trace = call(recorder, env("gemini-3.5-flash-lite", WIN_ENGINE_GEMINI_THINKING_BUDGET="-1"))
        self.assertNotIn("thinkingConfig", recorder.configs[0])
        self.assertEqual(trace["thinking"], "default")

    def test_a_word_that_is_no_level_is_ignored(self):
        for level in ("", "  ", "maximum", "HIGHEST", 3, True):
            with self.subTest(level=level):
                recorder = Recorder()
                call(recorder, env("gemini-3.5-flash-lite", WIN_ENGINE_GEMINI_THINKING_BUDGET="512"),
                     thinking_level=level)
                self.assertEqual(recorder.configs[0]["thinkingConfig"], {"thinkingBudget": 512})


class OutputCapTests(unittest.TestCase):
    def cap(self, model: str, max_tokens: int = 2000, **kwargs) -> int:
        recorder = Recorder()
        environment = kwargs.pop("environment", {})
        call(recorder, env(model, **environment), max_tokens=max_tokens, **kwargs)
        return recorder.configs[0]["maxOutputTokens"]

    def test_thinking_room_is_added_on_top_of_the_callers_size(self):
        self.assertEqual(self.cap("gemini-3.5-flash-lite", thinking_level="minimal"), 2000 + 512)
        self.assertEqual(self.cap("gemini-3.5-flash-lite", thinking_level="low"), 2000 + 2048)
        self.assertEqual(self.cap("gemini-3.5-flash-lite", thinking_level="medium"), 2000 + 4096)
        self.assertEqual(self.cap("gemini-3.5-flash-lite", thinking_level="high"), 2000 + 8192)
        # The default ceiling leaves a call at "high" its whole answer.
        self.assertGreaterEqual(Settings.model_fields["gemini_output_token_ceiling"].default, 6000 + 8192)

    def test_a_model_left_to_its_own_default_still_gets_room_to_think(self):
        environment = {"WIN_ENGINE_GEMINI_THINKING_BUDGET": "-1"}
        # gemini-helium thinks at "high" when nothing is sent; flash-lite at "minimal".
        self.assertEqual(self.cap("gemini-helium", environment=environment), 2000 + 8192)
        self.assertEqual(self.cap("gemini-3.5-flash-lite", environment=environment), 2000 + 512)
        self.assertEqual(self.cap("test", environment=environment), 2000)

    def test_the_ceiling_still_bounds_the_cap(self):
        environment = {"WIN_ENGINE_GEMINI_OUTPUT_TOKEN_CEILING": "4096"}
        self.assertEqual(self.cap("gemini-helium", thinking_level="xhigh", environment=environment), 4096)

    def test_a_truncated_answer_is_retried_at_the_ceiling_with_the_same_thinking_field(self):
        truncated = success('{"ok": ')
        truncated.json.return_value["candidates"][0]["finishReason"] = "MAX_TOKENS"
        queue = [truncated, success()]
        recorder = Recorder(lambda config, url: queue.pop(0))
        environment = env("gemini-3.5-flash-lite", WIN_ENGINE_GEMINI_OUTPUT_TOKEN_CEILING="16384",
                          WIN_ENGINE_GEMINI_TRANSIENT_RETRIES="1")
        text, trace = call(recorder, environment, max_tokens=1000, thinking_level="low")
        self.assertTrue(text)
        self.assertEqual([config["maxOutputTokens"] for config in recorder.configs], [1000 + 2048, 16384])
        self.assertEqual([config["thinkingConfig"] for config in recorder.configs], [{"thinkingLevel": "low"}] * 2)
        self.assertIn("output_token_limit", trace["retry_reasons"])


class SchemaTests(unittest.TestCase):
    def test_a_schema_is_sent_as_response_json_schema_beside_the_json_mime_type(self):
        recorder = Recorder()
        call(recorder, env("gemini-3.5-flash-lite"), response_schema=SCHEMA)
        self.assertEqual(recorder.configs[0]["responseJsonSchema"], SCHEMA)
        self.assertEqual(recorder.configs[0]["responseMimeType"], "application/json")
        self.assertNotIn("responseSchema", recorder.configs[0])

    def test_no_schema_means_no_field(self):
        for schema in (None, {}, "not a schema", []):
            with self.subTest(schema=schema):
                recorder = Recorder()
                call(recorder, env("gemini-3.5-flash-lite"), response_schema=schema)
                self.assertNotIn("responseJsonSchema", recorder.configs[0])
                self.assertEqual(recorder.configs[0]["responseMimeType"], "application/json")


class RefusedFieldTests(unittest.TestCase):
    def setUp(self):
        gemini_client.reset_provider_health()
        self.addCleanup(gemini_client.reset_provider_health)

    def test_a_400_naming_the_thinking_field_is_retried_once_without_it(self):
        def answer(config, url):
            return refusal("Thinking level xhigh is not supported for this model.") if "thinkingConfig" in config \
                else success()
        recorder = Recorder(answer)
        text, trace = call(recorder, env("gemini-5-quartz"), thinking_level="high", response_schema=SCHEMA)
        self.assertTrue(text)
        self.assertEqual(len(recorder.configs), 2)
        self.assertNotIn("thinkingConfig", recorder.configs[1])
        # Only the field that was named is dropped.
        self.assertEqual(recorder.configs[1]["responseJsonSchema"], SCHEMA)
        self.assertEqual(trace["retry_reasons"], ["thinking_config_rejected"])
        self.assertEqual(trace["thinking"], "default")

    def test_a_400_naming_the_schema_is_retried_once_without_the_schema(self):
        def answer(config, url):
            return refusal("Invalid JSON payload: response_json_schema is too complex.") \
                if "responseJsonSchema" in config else success()
        recorder = Recorder(answer)
        text, trace = call(recorder, env("gemini-3.5-flash-lite"), thinking_level="low", response_schema=SCHEMA)
        self.assertTrue(text)
        self.assertEqual(len(recorder.configs), 2)
        self.assertNotIn("responseJsonSchema", recorder.configs[1])
        self.assertEqual(recorder.configs[1]["thinkingConfig"], {"thinkingLevel": "low"})
        self.assertEqual(recorder.configs[1]["responseMimeType"], "application/json")
        self.assertEqual(trace["retry_reasons"], ["schema_rejected"])

    def test_a_400_naming_temperature_is_retried_once_without_it(self):
        def answer(config, url):
            return refusal("Unsupported parameter: temperature may not be set for this model.") \
                if "temperature" in config else success()
        recorder = Recorder(answer)
        text, trace = call(recorder, env("gemini-3.1-flash-lite"), temperature=0.3)
        self.assertTrue(text)
        self.assertEqual(len(recorder.configs), 2)
        self.assertNotIn("temperature", recorder.configs[1])
        self.assertIn("thinkingConfig", recorder.configs[1])
        self.assertEqual(trace["retry_reasons"], ["sampling_rejected"])

    def test_each_field_is_dropped_at_most_once_and_the_request_then_fails_for_good(self):
        recorder = Recorder(lambda config, url: refusal("thinking_level and schema and temperature are all wrong"))
        text, trace = call(recorder, env("gemini-3.1-flash-lite"), thinking_level="low", response_schema=SCHEMA)
        self.assertEqual(text, "")
        # With thinking, then without it, then without the schema, then without temperature: four requests, no more.
        self.assertEqual(len(recorder.configs), 4)
        self.assertEqual(set(recorder.configs[-1]), {"maxOutputTokens", "responseMimeType"})
        self.assertEqual(trace["status"], "gemini_permanent_error")
        self.assertEqual(trace["http_status"], 400)

    def test_a_400_about_something_else_is_not_retried_when_no_thinking_field_was_sent(self):
        recorder = Recorder(lambda config, url: refusal("API key not valid. Please pass a valid API key."))
        text, trace = call(recorder, env("gemini-3.5-flash-lite", WIN_ENGINE_GEMINI_THINKING_BUDGET="-1"),
                           response_schema=SCHEMA)
        self.assertEqual(text, "")
        self.assertEqual(len(recorder.configs), 1)
        self.assertEqual(trace["failure_category"], "authentication_or_configuration")

    def test_a_refused_field_is_remembered_for_that_model_only(self):
        def answer(config, url):
            return refusal("response_json_schema: unsupported") if "responseJsonSchema" in config else success()
        recorder = Recorder(answer)
        environment = env("gemini-3.5-flash-lite")
        call(recorder, environment, response_schema=SCHEMA)
        call(recorder, environment, response_schema=SCHEMA)
        # Two requests the first time, one the second: the schema was left out at once.
        self.assertEqual(len(recorder.configs), 3)
        self.assertNotIn("responseJsonSchema", recorder.configs[2])
        other = Recorder()
        call(other, env("gemini-helium"), response_schema=SCHEMA)
        self.assertIn("responseJsonSchema", other.configs[0])

    def test_the_error_message_is_never_kept(self):
        secret = "key=AIzaSy-leaked-in-an-error-body"
        recorder = Recorder(lambda config, url: refusal(f"thinking is not supported; {secret}")
                            if "thinkingConfig" in config else success())
        with self.assertLogs("win_engine.llm.gemini_client", level="WARNING") as logs:
            _, trace = call(recorder, env("gemini-3.5-flash-lite"), thinking_level="low")
        self.assertNotIn(secret, json.dumps(trace))
        self.assertNotIn(secret, "\n".join(logs.output))
        self.assertNotIn("AIzaSy", json.dumps(gemini_client.request_diagnostics()))


class TraceTests(unittest.TestCase):
    def test_the_answering_model_version_and_token_counts_are_recorded(self):
        reply = success(modelVersion="gemini-3.5-flash-lite-002",
                        usageMetadata={"promptTokenCount": 3100, "candidatesTokenCount": 1200,
                                       "thoughtsTokenCount": 400, "totalTokenCount": 4700})
        recorder = Recorder(lambda config, url: reply)
        _, trace = call(recorder, env("gemini-3.5-flash-lite"), thinking_level="low")
        self.assertEqual(trace["model"], "gemini-3.5-flash-lite")
        self.assertEqual(trace["model_version"], "gemini-3.5-flash-lite-002")
        self.assertEqual((trace["prompt_tokens"], trace["output_tokens"], trace["thoughts_tokens"]), (3100, 1200, 400))
        self.assertEqual(gemini_client.last_generation_diagnostic()["model_version"], "gemini-3.5-flash-lite-002")

    def test_a_missing_or_odd_model_version_is_none_or_a_plain_name(self):
        for value, expected in ((None, None), (17, None), ("", None), ("models/gemini-helium", "models/gemini-helium"),
                                ("gemini-x\n<script>alert(1)</script>" + "y" * 200, None)):
            with self.subTest(value=value):
                reply = success(modelVersion=value) if value is not None else success()
                _, trace = call(Recorder(lambda config, url: reply), env("gemini-helium"))
                if expected is None and isinstance(value, str) and value:
                    self.assertNotIn("<", trace["model_version"])
                    self.assertNotIn("\n", trace["model_version"])
                    self.assertLessEqual(len(trace["model_version"]), 80)
                else:
                    self.assertEqual(trace["model_version"], expected)

    def test_a_model_given_by_the_caller_replaces_the_configured_one_for_that_call(self):
        recorder = Recorder()
        _, trace = call(recorder, env("gemini-3.5-flash-lite"), model="models/gemini-helium", thinking_level="low")
        self.assertIn("/models/gemini-helium:generateContent", recorder.urls[0])
        self.assertEqual(trace["model"], "gemini-helium")
        recorder = Recorder()
        call(recorder, env("gemini-3.5-flash-lite"), model="  ")
        self.assertIn("/models/gemini-3.5-flash-lite:generateContent", recorder.urls[0])

    def test_generate_passes_the_new_arguments_through(self):
        recorder = Recorder()
        with patch("win_engine.llm.gemini_client.httpx.post", side_effect=recorder), \
                patch.dict(os.environ, env("gemini-3.5-flash-lite")):
            text = gemini_client.generate("prompt", thinking_level="medium", response_schema=SCHEMA,
                                          model="gemini-helium")
        self.assertTrue(text)
        self.assertIn("/models/gemini-helium:", recorder.urls[0])
        self.assertEqual(recorder.configs[0]["thinkingConfig"], {"thinkingLevel": "medium"})
        self.assertEqual(recorder.configs[0]["responseJsonSchema"], SCHEMA)


class ExistingCallersTests(unittest.TestCase):
    """The writer and research calls pass none of the new arguments."""

    def test_the_writers_call_on_its_model_keeps_its_thinking_budget_and_loses_only_temperature(self):
        recorder = Recorder()
        with patch("win_engine.llm.gemini_client.httpx.post", side_effect=recorder), \
                patch.dict(os.environ, env("gemini-3.5-flash-lite", WIN_ENGINE_GEMINI_THINKING_BUDGET="1024")):
            gemini_client.generate(prompt="p", system="s", max_tokens=2400, temperature=0.7)
        config = recorder.configs[0]
        self.assertEqual(config["thinkingConfig"], {"thinkingBudget": 1024})
        self.assertEqual(config["maxOutputTokens"], 2400 + 1024)
        self.assertEqual(config["responseMimeType"], "application/json")
        self.assertNotIn("temperature", config)
        self.assertNotIn("responseJsonSchema", config)

    def test_a_research_call_keeps_its_larger_floor(self):
        recorder = Recorder()
        with patch("win_engine.llm.gemini_client.httpx.post", side_effect=recorder), \
                patch.dict(os.environ, env("gemini-3.5-flash-lite", WIN_ENGINE_GEMINI_THINKING_BUDGET="0")):
            gemini_client.generate(prompt="p", max_tokens=900, temperature=0.2, purpose="research")
        self.assertEqual(recorder.configs[0]["maxOutputTokens"], 4096)


class ReviewSettingsTests(unittest.TestCase):
    def test_the_review_uses_the_writers_model_unless_one_is_set(self):
        self.assertEqual(Settings.model_fields["gemini_review_model"].default, "")
        with patch.dict(os.environ, env("gemini-3.5-flash-lite", WIN_ENGINE_GEMINI_REVIEW_MODEL="")):
            self.assertIsNone(gemini_client.review_model())
            self.assertEqual(gemini_client.diagnostics()["review_model"], "gemini-3.5-flash-lite")
        with patch.dict(os.environ, env("gemini-3.5-flash-lite", WIN_ENGINE_GEMINI_REVIEW_MODEL=" models/gemini-helium ")):
            self.assertEqual(gemini_client.review_model(), "gemini-helium")
            self.assertEqual(gemini_client.diagnostics()["review_model"], "gemini-helium")
            self.assertEqual(gemini_client.diagnostics()["model"], "gemini-3.5-flash-lite")

    def test_the_review_thinking_level_is_read_from_its_setting(self):
        for value, expected in (("high", "high"), (" Medium ", "medium"), ("", None)):
            with self.subTest(value=value):
                with patch.dict(os.environ, env("gemini-3.5-flash-lite",
                                                WIN_ENGINE_GEMINI_REVIEW_THINKING_LEVEL=value)):
                    self.assertEqual(gemini_client.review_thinking_level(), expected)

    def test_the_default_review_is_on_the_writers_model_at_a_level_it_offers(self):
        default = Settings.model_fields["gemini_review_thinking_level"].default
        self.assertIn(default, ("", *gemini_client.THINKING_LEVELS))
        writer = Settings.model_fields["gemini_model"].default
        if default:
            self.assertIn(default, model_capabilities(writer).levels)

    def test_a_level_that_does_not_exist_stops_settings_at_startup_and_falls_back_in_the_client(self):
        with patch.dict(os.environ, {"WIN_ENGINE_GEMINI_REVIEW_THINKING_LEVEL": "maximum"}):
            with self.assertRaises(ValidationError):
                Settings()
        with patch.dict(os.environ, env("gemini-3.5-flash-lite", WIN_ENGINE_GEMINI_REVIEW_THINKING_LEVEL="maximum")):
            with self.assertLogs("win_engine.llm.gemini_client", level="WARNING"):
                level = gemini_client.review_thinking_level()
        self.assertEqual(level or "", Settings.model_fields["gemini_review_thinking_level"].default)

    def test_the_example_file_documents_both_settings(self):
        from pathlib import Path
        example = (Path(__file__).resolve().parents[1] / ".env.example").read_text(encoding="utf-8")
        self.assertIn("WIN_ENGINE_GEMINI_REVIEW_MODEL=", example)
        self.assertIn("WIN_ENGINE_GEMINI_REVIEW_THINKING_LEVEL=", example)
