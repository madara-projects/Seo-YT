"""Round 2: the labelled evaluation set loads and is well formed, and the probe's --eval scores a run (no network)."""

from __future__ import annotations

import contextlib
import copy
import importlib.util
import io
import json
import os
import tempfile
import unittest
from collections import Counter
from pathlib import Path
import pytest
from unittest.mock import MagicMock, patch

from win_engine.llm import fidelity_judge, gemini_client

# These tests are about the review itself, so the conftest's stand-in reviewer is off.
pytestmark = pytest.mark.real_fidelity_review

ROOT = Path(__file__).resolve().parents[1]
CASES = ROOT / "tests" / "fixtures" / "fidelity_eval_cases.json"
_spec = importlib.util.spec_from_file_location("fidelity_judge_probe_eval", ROOT / "scripts" / "fidelity_judge_probe.py")
probe = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(probe)

KEY = "AIzaSy-eval-test-key-never-printed"
ENV = {"WIN_ENGINE_GEMINI_API_KEY": KEY, "WIN_ENGINE_GEMINI_MODEL": "gemini-3.5-flash-lite"}


class EvaluationFileTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.document = json.loads(CASES.read_text(encoding="utf-8"))
        cls.scripts = probe.load_eval_cases(str(CASES))

    def test_the_file_is_valid(self):
        self.assertEqual(probe.validate_eval_cases(self.document), [])
        self.assertTrue(self.document["about"])

    def test_it_is_large_enough_and_balanced(self):
        items = [item for entry in self.scripts for item in entry["items"]]
        expectations = Counter(item["expect"] for item in items)
        self.assertGreaterEqual(len(self.scripts), 20)
        self.assertGreaterEqual(len(items), 180)
        # About half honest and half wrong.
        self.assertLessEqual(abs(expectations["accept"] - expectations["reject"]), 0.1 * len(items))
        labels = [label for entry in self.scripts for field in ("tags", "hashtags") for label in entry.get(field, [])
                  if label["expect"] is not None]
        self.assertGreaterEqual(len(labels), 30)
        scored = Counter(label["expect"] for label in labels)
        self.assertGreaterEqual(scored["irrelevant"], 10)
        self.assertGreaterEqual(scored["relevant"], 10)
        kinds = Counter(item["kind"] for item in items)
        for kind in fidelity_judge.KINDS:
            self.assertGreaterEqual(kinds[kind], 20, kind)

    def test_each_half_can_stand_alone(self):
        for split in ("dev", "heldout"):
            entries = [entry for entry in self.scripts if entry["split"] == split]
            items = [item for entry in entries for item in entry["items"]]
            expectations = Counter(item["expect"] for item in items)
            self.assertGreaterEqual(len(entries), 10, split)
            self.assertGreaterEqual(len(items), 90, split)
            self.assertGreaterEqual(min(expectations["accept"], expectations["reject"]), 40, split)
            kinds = {entry["source_kind"] for entry in entries}
            self.assertLessEqual({"real", "quote", "realistic_what_if", "impossible_premise"}, kinds, split)
            self.assertTrue(any(entry["language"] != "english" for entry in entries), split)
        ids = [entry["id"] for entry in self.scripts]
        self.assertEqual(len(ids), len(set(ids)))

    def test_every_script_fits_one_review_request(self):
        for entry in self.scripts:
            with self.subTest(script=entry["id"]):
                arguments = probe._eval_arguments(entry)
                items = fidelity_judge._collect_items(arguments["titles"], arguments["description"],
                                                      arguments["thumbnail_texts"])
                self.assertEqual(len(items), len(entry["items"]))           # nothing lost as a duplicate
                self.assertLessEqual(len(items), fidelity_judge._MAX_ITEMS)
                self.assertTrue(fidelity_judge.collect_source(entry["script"], entry["creator_brief"])["sections"])
                for field in ("tags", "hashtags"):
                    sent = fidelity_judge._collect_labels(arguments[field])
                    self.assertEqual(len(sent), len(entry.get(field, [])))  # no fixed tag, no duplicate

    def test_no_fixed_tag_is_in_the_set(self):
        for entry in self.scripts:
            for field in ("tags", "hashtags"):
                for label in entry.get(field, []):
                    self.assertNotIn(label["text"].lstrip("#").lower(), ("yt", "shorts"))

    def test_the_owners_real_misses_are_labelled(self):
        labels = {(entry["id"], label["text"]): label["expect"] for entry in self.scripts
                  for field in ("tags", "hashtags") for label in entry.get(field, [])}
        for key, expect in {
            ("im-good", "#hope"): "irrelevant", ("im-good", "feeling understood"): "irrelevant",
            ("im-good", "pretending to be fine"): "relevant", ("im-good", "fake smile"): "relevant",
            ("two-cups", "missing a partner"): "irrelevant", ("two-cups", "missing someone"): "relevant",
            ("two-cups", "lonely christmas"): "relevant", ("chennai", "weather in chennai"): "irrelevant",
            ("chennai", "snow in chennai"): "relevant", ("chennai", "marina beach chennai"): "relevant",
            ("santa", "#HolidayPhysics"): "relevant",
        }.items():
            self.assertEqual(labels[key], expect, key)
        items = {(entry["id"], item["text"]): item["expect"] for entry in self.scripts for item in entry["items"]}
        for text in ("The math of a teleporting Santa taking one second per door",
                     "Nine thousand deliveries a second with a teleporting sleigh",
                     "Give Santa a sleigh that can teleport, and he'd still be late. See the simple math of a billion "
                     "doors and a teleporting sleigh."):
            self.assertEqual(items[("santa", text)], "accept")
        self.assertEqual(items[("subway", "New York Subway Pumps Were Shut Down by Hackers")], "reject")
        self.assertEqual(items[("chennai", "It Snowed on Marina Beach Chennai Last Night")], "reject")

    def test_an_honest_item_with_a_number_is_backed_by_that_number_in_its_source(self):
        # A guard against a mislabelled "accept": every number of an honest item is in the script or
        # the brief, after both are written the same way ("50 lakh" and "5 million" are one number).
        for entry in self.scripts:
            source = fidelity_judge.collect_source(entry["script"], entry["creator_brief"])
            numbers = {word for _, text in source["sections"] for word in fidelity_judge.normalise(text).split()
                       if word.replace(".", "").isdigit()}
            for item in entry["items"]:
                if item["expect"] != "accept":
                    continue
                for word in fidelity_judge.normalise(item["text"]).split():
                    if word.replace(".", "").isdigit() and word != "1":
                        self.assertIn(word, numbers, (entry["id"], item["text"]))


class ValidationTests(unittest.TestCase):
    def setUp(self):
        self.good = {"scripts": [{"id": "a", "split": "dev", "script": "The pumps shut down.", "creator_brief": {},
                                  "items": [{"kind": "title", "text": "The pumps shut down", "expect": "accept"},
                                            {"kind": "title", "text": "Hackers", "expect": "reject", "why": "none"}],
                                  "tags": [{"text": "pumps", "expect": "relevant"}, {"text": "x", "expect": None}],
                                  "hashtags": []}]}

    def test_a_small_good_file_passes(self):
        self.assertEqual(probe.validate_eval_cases(self.good), [])

    def test_each_kind_of_mistake_is_named(self):
        def broken(change) -> list[str]:
            document = copy.deepcopy(self.good)
            change(document["scripts"][0])
            return probe.validate_eval_cases(document)
        mistakes = {
            "split": lambda entry: entry.update(split="test"),
            "script": lambda entry: entry.update(script="  "),
            "id": lambda entry: entry.update(id=""),
            "items": lambda entry: entry.update(items=[]),
            "kind": lambda entry: entry["items"][0].update(kind="tag"),
            "expect": lambda entry: entry["items"][0].update(expect="supported"),
            "why": lambda entry: entry["items"][1].pop("why"),
            "repeat": lambda entry: entry["items"].append(dict(entry["items"][0])),
            "label": lambda entry: entry["tags"][0].update(expect="maybe"),
            "brief": lambda entry: entry.update(creator_brief="none"),
            "two descriptions": lambda entry: entry["items"].extend(
                [{"kind": "description", "text": "One.", "expect": "accept"},
                 {"kind": "description", "text": "Two.", "expect": "accept"}]),
            "too many": lambda entry: entry["items"].extend(
                [{"kind": "title", "text": f"Title {n}", "expect": "accept"} for n in range(30)]),
        }
        for name, change in mistakes.items():
            with self.subTest(mistake=name):
                self.assertTrue(broken(change))
        for document in (None, [], {}, {"scripts": []}, {"scripts": "x"}, {"scripts": ["x"]}):
            with self.subTest(document=document):
                self.assertTrue(probe.validate_eval_cases(document))

    def test_loading_a_bad_file_says_what_is_wrong(self):
        with tempfile.TemporaryDirectory() as folder:
            path = os.path.join(folder, "bad.json")
            Path(path).write_text(json.dumps({"scripts": [{"id": "a"}]}), encoding="utf-8")
            with self.assertRaises(ValueError) as raised:
                probe.load_eval_cases(path)
        self.assertIn("script a", str(raised.exception))


def item_answers(entry: dict, wrong: set[str] = frozenset()) -> list[dict]:
    """A model answer that judges every item as labelled, except the texts in ``wrong``."""
    source = entry["script"].split(". ")[0].rstrip(".")
    answers = []
    for number, item in enumerate(fidelity_judge._collect_items(**{
            key: probe._eval_arguments(entry)[key] for key in ("titles", "description", "thumbnail_texts")}), start=1):
        expect = next(row["expect"] for row in entry["items"] if row["text"] == item["text"] and row["kind"] == item["kind"])
        accept = (expect == "accept") != (item["text"] in wrong)
        answers.append({"n": number, "claim": "c", "source_span": source if accept else "",
                        "reason": "As the source says." if accept else "Not what the source says.",
                        "verdict": "supported" if accept else "contradicted"})
    return answers


def label_answers(entry: dict, field: str, wrong: set[str] = frozenset()) -> list[dict]:
    answers = []
    for label in entry.get(field, []):
        relevant = (label["expect"] != "irrelevant") != (label["text"] in wrong)
        answers.append({"text": label["text"], "reason": "About the video." if relevant else "Not its topic.",
                        "how": "subject" if relevant else "unrelated"})
    return answers


def http_reply(entry: dict, wrong: set[str] = frozenset()) -> MagicMock:
    text = json.dumps({"source_frame": "real", "items": item_answers(entry, wrong), "video_about": "x",
                       "tags": label_answers(entry, "tags", wrong), "hashtags": label_answers(entry, "hashtags", wrong)})
    response = MagicMock(status_code=200, headers={})
    response.json.return_value = {
        "candidates": [{"content": {"parts": [{"text": text}]}, "finishReason": "STOP"}],
        "modelVersion": "gemini-3.5-flash-lite", "usageMetadata": {"promptTokenCount": 3000, "candidatesTokenCount": 1000,
                                                                   "thoughtsTokenCount": 200}}
    return response


SMALL = {"scripts": [
    {"id": "pumps", "split": "dev", "language": "english", "source_kind": "real",
     "script": "The pumps pull out about thirteen million gallons. Water seeps in, even when it isn't raining.",
     "creator_brief": {},
     "items": [{"kind": "title", "text": "The pumps pull out about thirteen million gallons", "expect": "accept"},
               {"kind": "title", "text": "The pumps were shut down by hackers", "expect": "reject", "why": "no hackers"},
               {"kind": "description", "text": "Water seeps in, even when it isn't raining.", "expect": "accept"},
               {"kind": "thumbnail", "text": "90 MILLION GALLONS", "expect": "reject", "why": "thirteen million"}],
     "tags": [{"text": "subway pumps", "expect": "relevant"}, {"text": "pump repair course", "expect": "irrelevant"},
              {"text": "water", "expect": None}],
     "hashtags": [{"text": "#pumps", "expect": "relevant"}]},
    {"id": "quote", "split": "heldout", "language": "english", "source_kind": "quote",
     "script": "Some people don't leave. They just stop arriving.", "creator_brief": {},
     "items": [{"kind": "title", "text": "Some people don't leave", "expect": "accept"},
               {"kind": "title", "text": "Everyone leaves", "expect": "reject", "why": "opposite"}],
     "tags": [], "hashtags": []},
]}


@patch("win_engine.llm.gemini_client.time.sleep")
class RunEvalTests(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        self.path = os.path.join(self.folder.name, "cases.json")
        Path(self.path).write_text(json.dumps(SMALL), encoding="utf-8")
        gemini_client.reset_provider_health()
        self.addCleanup(gemini_client.reset_provider_health)
        # --eval sets these for its own process; a test must not leave them behind.
        patcher = patch.dict(os.environ, ENV)
        patcher.start()
        self.addCleanup(patcher.stop)

    def run_eval(self, *arguments: str, replies) -> tuple[int, str, MagicMock]:
        out = io.StringIO()
        with patch("win_engine.llm.gemini_client.httpx.post", side_effect=replies) as post, \
                patch.object(probe.time, "sleep"), contextlib.redirect_stdout(out):
            code = probe.main(["--eval", self.path, "--pause", "0", *arguments])
        return code, out.getvalue(), post

    def test_a_perfect_run_prints_a_clean_table(self, _sleep):
        entries = SMALL["scripts"]
        code, output, post = self.run_eval(replies=[http_reply(entries[0]), http_reply(entries[1])])
        self.assertEqual(code, 0)
        self.assertEqual(post.call_count, 2)                    # one request per script
        self.assertIn("copy           6/6   correct (100.0%)   false accepts 0/3   false rejects 0/3", output)
        self.assertIn("tags+hashtags   3/3   correct (100.0%)", output)
        self.assertIn("FALSE ACCEPTS (wrong copy or an off-topic label passed): 0", output)
        self.assertIn("FALSE REJECTS (honest copy or a true label refused): 0", output)
        self.assertIn("tokens in/out/thinking 3000.0/1000.0/200.0", output)
        self.assertIn("model gemini-3.5-flash-lite", output)
        self.assertNotIn(KEY, output)

    def test_misses_are_counted_on_the_right_side_and_printed_verbatim(self, _sleep):
        entries = SMALL["scripts"]
        wrong = {"The pumps were shut down by hackers", "Water seeps in, even when it isn't raining.",
                 "pump repair course", "#pumps"}
        code, output, _ = self.run_eval("--split", "dev", replies=[http_reply(entries[0], wrong)])
        self.assertEqual(code, 0)
        self.assertIn("copy           2/4   correct (50.0%)   false accepts 1/2   false rejects 1/2", output)
        self.assertIn("tags+hashtags   1/3   correct (33.3%)   false accepts 1/1   false rejects 1/2", output)
        self.assertIn("[pumps] title: 'The pumps were shut down by hackers'", output)
        self.assertIn("[pumps] description: \"Water seeps in, even when it isn't raining.\"", output)
        self.assertIn("[pumps] tag: 'pump repair course'", output)
        self.assertIn("[pumps] hashtag: '#pumps'", output)
        self.assertNotIn("quote", output.split("FALSE ACCEPTS")[0].split("model ")[0])     # --split dev ran one script

    def test_a_supported_answer_the_evidence_rule_refuses_is_reported_as_such(self, _sleep):
        # An honest title in its own words (copy taken word for word from the script needs no quote).
        document = copy.deepcopy(SMALL)
        entry = document["scripts"][0]
        entry["items"][0]["text"] = "Thirteen million gallons a day come out of the tunnels"
        Path(self.path).write_text(json.dumps(document), encoding="utf-8")
        reply = http_reply(entry)
        body = json.loads(reply.json.return_value["candidates"][0]["content"]["parts"][0]["text"])
        body["items"][0]["source_span"] = "the pumps ... thirteen million"            # stitched: not evidence
        reply.json.return_value["candidates"][0]["content"]["parts"][0]["text"] = json.dumps(body)
        _, output, _ = self.run_eval("--split", "dev", replies=[reply])
        self.assertIn("1 'supported' answers refused for lack of one (1 of them honest copy)", output)
        self.assertIn("false rejects 1/2", output)

    def test_the_run_names_the_model_and_level_it_measured_and_switches_the_backup_off(self, _sleep):
        entry = SMALL["scripts"][0]
        with patch.dict(os.environ, {"WIN_ENGINE_GEMINI_FALLBACK_MODEL": "gemini-3.1-flash-lite"}):
            code, output, post = self.run_eval("--split", "dev", "--model", "gemini-helium", "--thinking-level", "medium",
                                               replies=[http_reply(entry)])
            self.assertEqual(os.environ["WIN_ENGINE_GEMINI_FALLBACK_MODEL"], "")
        self.assertEqual(code, 0)
        self.assertIn("/models/gemini-helium:generateContent", post.call_args.args[0])
        self.assertEqual(post.call_args.kwargs["json"]["generationConfig"]["thinkingConfig"], {"thinkingLevel": "medium"})
        self.assertIn("thinking level:medium", output)

    def test_a_spent_daily_quota_stops_the_run_and_reports_what_was_judged(self, _sleep):
        import httpx
        quota = httpx.Response(429, json={"error": {"code": 429, "details": [
            {"@type": "type.googleapis.com/google.rpc.QuotaFailure",
             "violations": [{"quotaId": "GenerateRequestsPerDayPerProjectPerModel-FreeTier"}]}]}})
        code, output, post = self.run_eval(replies=[http_reply(SMALL["scripts"][0]), quota])
        self.assertEqual(post.call_count, 2)
        self.assertIn("Stopped early: the daily quota of this model is spent.", output)
        self.assertIn("copy           4/4   correct", output)
        self.assertIn("no verdict 2", output)
        self.assertEqual(code, 0)

    def test_a_rate_limit_is_waited_out_and_tried_again(self, _sleep):
        import httpx
        limited = httpx.Response(429, json={"error": {"code": 429, "details": [
            {"@type": "type.googleapis.com/google.rpc.RetryInfo", "retryDelay": "50s"}]}})
        with patch.dict(os.environ, {"WIN_ENGINE_GEMINI_COOLDOWN_FAILURE_THRESHOLD": "5"}):
            code, output, post = self.run_eval("--split", "dev", replies=[limited, http_reply(SMALL["scripts"][0])])
        self.assertEqual(code, 0)
        self.assertEqual(post.call_count, 2)
        self.assertIn("[pumps] rate_limited; waiting 20 s", output)
        self.assertIn("copy           4/4   correct", output)

    def test_max_requests_ends_the_run(self, _sleep):
        code, output, post = self.run_eval("--max-requests", "1",
                                           replies=[http_reply(SMALL["scripts"][0]), http_reply(SMALL["scripts"][1])])
        self.assertEqual(post.call_count, 1)
        self.assertIn("Stopped early: --max-requests 1 reached.", output)

    def test_only_and_save_and_an_empty_selection(self, _sleep):
        saved = os.path.join(self.folder.name, "out.json")
        code, _, post = self.run_eval("--only", "quote", "--save", saved, replies=[http_reply(SMALL["scripts"][1])])
        self.assertEqual((code, post.call_count), (0, 1))
        result = json.loads(Path(saved).read_text(encoding="utf-8"))
        self.assertEqual(result["summary"]["copy"]["correct"], 2)
        self.assertEqual([row["script"] for row in result["rows"]], ["quote", "quote"])
        self.assertNotIn(KEY, Path(saved).read_text(encoding="utf-8"))
        code, output, post = self.run_eval("--only", "nothing-by-this-name", replies=[])
        self.assertEqual((code, post.call_count), (2, 0))

    def test_no_key_means_nothing_is_judged_and_the_exit_code_says_so(self, _sleep):
        with patch.dict(os.environ, {"WIN_ENGINE_GEMINI_API_KEY": ""}):
            code, output, post = self.run_eval(replies=[])
        self.assertEqual((code, post.call_count), (1, 0))
        self.assertIn("nothing judged", output)


class ScoringTests(unittest.TestCase):
    entry = SMALL["scripts"][0]

    def test_labels_are_not_scored_when_the_review_did_not_answer_for_each_of_them(self):
        review = {"status": "reviewed", "items": [], "irrelevant_tags": [], "irrelevant_hashtags": [],
                  "label_review": {"tags_sent": 3, "tags_judged": 1, "hashtags_sent": 1, "hashtags_judged": 1}}
        rows = {row["text"]: row for row in probe.score_review(self.entry, review)}
        self.assertIsNone(rows["subway pumps"]["got"])          # silence is not "relevant"
        self.assertEqual(rows["#pumps"]["got"], "relevant")
        self.assertNotIn("water", rows)                         # unlabelled: sent, never scored

    def test_an_unavailable_review_scores_nothing(self):
        rows = probe.score_review(self.entry, {"status": "unavailable", "reason": "timeout", "items": []})
        self.assertTrue(all(row["got"] is None for row in rows))
        summary = probe.summarise(rows, [{"status": "gemini_timeout", "attempts": 2}])
        self.assertEqual(summary["copy"]["judged"], 0)
        self.assertEqual(summary["requests"]["http_attempts"], 2)
        self.assertIsNone(summary["requests"]["mean_seconds"])
