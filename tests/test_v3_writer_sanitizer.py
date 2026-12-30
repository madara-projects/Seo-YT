"""Gate v3, writer (WP5): titles that misstate the source leave before the gate sees them.

The deterministic source checks live in win_engine.analysis.source_fidelity
(WP1). Most tests here put a stand-in for that module in place, so they pin
what the writer does with its answers whatever state that module is in; the
last class runs the real checks on the day's fixtures and skips cleanly while
the module is absent. Gemini is always faked (tests/conftest.py blocks the
network).
"""

import ast
import importlib
import json
import sys
import types
import unittest
from contextlib import contextmanager
from pathlib import Path
from unittest.mock import patch

from win_engine.llm import seo_writer

MODULE = "win_engine.analysis.source_fidelity"
SUBWAY = (
    "If every human vanished, New York's subway could start flooding on a perfectly sunny day. Look at the tracks. "
    "Water seeps in, even when it isn't raining. On a typical day, the pumps pull out about thirteen million gallons. "
    "As parts of the power grid fail, and pumps shut down, that water starts to collect. Above ground, traffic lights "
    "go dark. Over the years, plants take root in cracks nobody comes back to seal. The city looked like it ran "
    "itself. Millions of people were keeping it that way."
)
SUBWAY_BRIEF = {
    "video_format": "youtube_shorts",
    "unique_angle": ("New York's subway could flood on a sunny day, because pumps remove about 13 million gallons "
                     "of water on a typical day"),
    "claim_restrictions": "Say could start flooding. Do not give hours or days until it floods.",
}
CHENNAI = (
    "Imagine leaving footprints in snow on Marina Beach. A December night in Chennai usually gets down to around 22 "
    "degrees Celsius. In this version, the air gets cold enough for snow. The first flakes vanish on the warm road. "
    "Then they start sticking to car roofs. If the cold holds, even the sand starts turning white. Then the warmth "
    "returns. And your snowman on Marina Beach is just a carrot in the sand."
)
CHENNAI_BRIEF = {
    "video_format": "youtube_shorts",
    "claim_restrictions": "The snow is imaginary. Never suggest it really snowed or is forecast.",
}
AFTER_DARK = "Why New York City Subways Could Flood After Dark"
SUNNY = "Why NYC Subways Could Flood on a Sunny Day"
VANISHED = "What if humans vanished? NYC's subway could flood on a sunny day"
NINETY = "New York Subway Pumps Remove Ninety Million Gallons"
SNOW_FACT = "Snow in Chennai transforming Marina Beach for Christmas"
SNOW_WHAT_IF = "What if it snowed in Chennai? Marina Beach turns white"
SNOW_IMAGINE = "Imagine snow on Marina Beach this Christmas"
SUBWAY_DESCRIPTION = "If every human vanished, New York's subway could start flooding on a sunny day.\n\nWould you notice?"
FLAGGED = {
    AFTER_DARK: ["setting_contradicts_source"],
    NINETY: ["number_not_in_source"],
    SNOW_FACT: ["hypothetical_stated_as_fact"],
}


@contextmanager
def source_checks(flagged=FLAGGED, *, hypothetical=False, raises=False):
    """A stand-in for the source-check module with the contract's two functions; yields its recorded calls."""
    calls = []

    def fidelity_issues(text, *, script, brief, kind):
        calls.append({"text": text, "script": script, "brief": brief, "kind": kind})
        if raises:
            raise RuntimeError("check crashed")
        return list(flagged.get(text, []))

    def source_is_hypothetical(script, brief):
        if raises:
            raise RuntimeError("check crashed")
        return hypothetical

    module = types.ModuleType(MODULE)
    module.fidelity_issues = fidelity_issues
    module.source_is_hypothetical = source_is_hypothetical
    with patch.dict(sys.modules, {MODULE: module}):
        yield calls


def without_source_checks():
    """The module is missing: importing it raises ImportError."""
    return patch.dict(sys.modules, {MODULE: None})


def package(*titles, description=SUBWAY_DESCRIPTION):
    return {"title": titles[0], "variants": list(titles), "description": description,
            "tags": ["subway flooding", "yt", "shorts"], "hashtags": ["#subway"]}


def sanitize(pkg, script=SUBWAY, brief=SUBWAY_BRIEF):
    return seo_writer._sanitize_generated_package(dict(pkg), script, brief)


class SanitizerTests(unittest.TestCase):
    def test_unfaithful_titles_are_dropped_and_a_clean_variant_leads(self):
        with source_checks() as calls:
            cleaned = sanitize(package(AFTER_DARK, NINETY, SUNNY, VANISHED))
        self.assertEqual(cleaned["title"], SUNNY)
        self.assertEqual(cleaned["variants"], [SUNNY, VANISHED])
        self.assertEqual(cleaned["_fidelity_rejected_titles"], [
            {"title": AFTER_DARK, "codes": ["setting_contradicts_source"]},
            {"title": NINETY, "codes": ["number_not_in_source"]},
        ])
        # Asked as the contract says: the script, the brief, and what kind of text it is.
        self.assertTrue(calls)
        for call in calls:
            self.assertEqual((call["script"], call["brief"], call["kind"]), (SUBWAY, SUBWAY_BRIEF, "title"))

    def test_the_hypothetical_stated_as_fact_is_dropped(self):
        with source_checks():
            cleaned = sanitize(package(SNOW_FACT, SNOW_WHAT_IF, SNOW_IMAGINE, description="Imagine snow on Marina Beach."),
                               CHENNAI, CHENNAI_BRIEF)
        self.assertEqual(cleaned["variants"], [SNOW_WHAT_IF, SNOW_IMAGINE])
        self.assertEqual(cleaned["_fidelity_rejected_titles"][0],
                         {"title": SNOW_FACT, "codes": ["hypothetical_stated_as_fact"]})

    def test_a_clean_package_is_untouched_and_carries_no_record(self):
        with source_checks():
            cleaned = sanitize(package(SUNNY, VANISHED))
        self.assertEqual(cleaned["variants"], [SUNNY, VANISHED])
        self.assertNotIn("_fidelity_rejected_titles", cleaned)

    def test_the_description_is_left_for_the_gate_and_its_one_repair(self):
        stated = "Snow in Chennai turns Marina Beach completely white for one unforgettable Christmas night."
        with source_checks({**FLAGGED, stated: ["hypothetical_stated_as_fact"]}) as calls:
            cleaned = sanitize(package(SNOW_WHAT_IF, SNOW_IMAGINE, description=stated), CHENNAI, CHENNAI_BRIEF)
        self.assertEqual(cleaned["description"], stated)
        self.assertEqual({call["kind"] for call in calls}, {"title"})

    def test_when_every_title_fails_they_stay_for_the_gate_to_reject(self):
        # Emptying the list would leave nothing to repair; the gate rejects them with the same checks.
        with source_checks():
            cleaned = sanitize(package(AFTER_DARK, NINETY))
        self.assertEqual(cleaned["variants"], [AFTER_DARK, NINETY])
        self.assertNotIn("_fidelity_rejected_titles", cleaned)

    def test_a_quote_short_falls_back_to_its_quote_when_every_title_fails(self):
        quote = "Christmas isn't lonely because I'm alone. It's lonely because you used to be here."
        bad = "It Snowed on Christmas and Everyone Left"
        with source_checks({bad: ["restricted_claim"]}):
            cleaned = sanitize({"title": bad, "variants": [bad], "description": quote, "tags": [], "hashtags": []},
                               quote, {"exact_quote": quote, "video_format": "youtube_shorts", "voice_over": "none"})
        self.assertNotIn(bad, cleaned["variants"])
        self.assertTrue(cleaned["variants"])
        self.assertEqual(cleaned["_fidelity_rejected_titles"], [{"title": bad, "codes": ["restricted_claim"]}])

    def test_the_same_title_twice_is_recorded_once_and_the_record_is_bounded(self):
        many = [f"Subway floods in {hours} hours" for hours in range(10, 22)]
        with source_checks({title: ["number_not_in_source", "number_not_in_source", "restricted_claim"] for title in many}):
            cleaned = sanitize(package(many[0], many[0], *many[1:], SUNNY))
        rejected = cleaned["_fidelity_rejected_titles"]
        self.assertEqual(len(rejected), 5)
        self.assertEqual(len({item["title"] for item in rejected}), 5)
        self.assertEqual(rejected[0]["codes"], ["number_not_in_source", "restricted_claim"])
        self.assertEqual(cleaned["variants"], [SUNNY])

    def test_ai_shorts_styling_is_applied_only_to_the_titles_that_survive(self):
        quote = "Christmas isn't lonely because I'm alone. It's lonely because you used to be here."
        bad = "Everyone left you this Christmas"
        brief = {"exact_quote": quote, "video_format": "youtube_shorts", "title_style": "ai_shorts:quote"}
        with source_checks({bad: ["restricted_claim"]}):
            cleaned = sanitize({"title": bad, "variants": [bad, "Lonely because you used to be here"],
                                "description": quote, "tags": [], "hashtags": []}, quote, brief)
        # Round 2 follow-up (owner's rule: the exact quote is the title): the writer left the whole quote
        # out, so it is added as the lead, styled like the title that survived.
        self.assertEqual(len(cleaned["variants"]), 2)
        self.assertTrue(cleaned["title"].startswith(quote.rstrip(".")))
        self.assertTrue(cleaned["variants"][1].startswith("Lonely because you used to be here"))
        for title in cleaned["variants"]:
            self.assertTrue(title.endswith("#shorts"))  # the owner's AI Shorts style is unchanged
        self.assertNotIn(bad, " ".join(cleaned["variants"]))

    def test_a_crashing_check_drops_nothing(self):
        with source_checks(raises=True), self.assertLogs(seo_writer.logger, level="WARNING"):
            cleaned = sanitize(package(AFTER_DARK, SUNNY))
        self.assertEqual(cleaned["variants"], [AFTER_DARK, SUNNY])
        self.assertNotIn("_fidelity_rejected_titles", cleaned)

    def test_the_writer_works_while_the_module_is_missing(self):
        with without_source_checks():
            cleaned = sanitize(package(AFTER_DARK, SUNNY))
            self.assertEqual(seo_writer._source_fidelity_issues(AFTER_DARK, SUBWAY, SUBWAY_BRIEF, "title"), [])
            self.assertFalse(seo_writer._source_is_hypothetical(CHENNAI, CHENNAI_BRIEF))
            prompt = seo_writer._build_user_prompt(CHENNAI, "", "english", "global", "general",
                                                   creator_brief=CHENNAI_BRIEF)
        self.assertEqual(cleaned["variants"], [AFTER_DARK, SUNNY])
        self.assertIn("What-if stays what-if", prompt)
        self.assertNotIn("This script IS a what-if", prompt)


    def test_the_writer_has_no_import_time_need_for_the_module(self):
        # Read from the file: other modules may import the checks at load, the writer only when it uses them.
        tree = ast.parse(Path(seo_writer.__file__).read_text(encoding="utf-8"))
        top_level = [node.module or "" for node in tree.body if isinstance(node, ast.ImportFrom)]
        top_level += [alias.name for node in tree.body if isinstance(node, ast.Import) for alias in node.names]
        self.assertTrue(top_level)
        self.assertFalse([name for name in top_level if "source_fidelity" in name])
        self.assertIn(MODULE, Path(seo_writer.__file__).read_text(encoding="utf-8"))


class HypotheticalPromptTests(unittest.TestCase):
    def build(self):
        return seo_writer._build_user_prompt(CHENNAI, "", "english", "global", "general", creator_brief=CHENNAI_BRIEF)

    def test_a_detected_what_if_is_named_outright(self):
        with source_checks(hypothetical=True):
            prompt = self.build()
        rule = next(line for line in prompt.splitlines() if line.startswith("- What-if stays what-if"))
        self.assertTrue(rule.endswith("This script IS a what-if: the rule applies to every title and to the description"))

    def test_a_factual_script_keeps_only_the_general_rule(self):
        with source_checks(hypothetical=False):
            prompt = self.build()
        self.assertIn("- What-if stays what-if", prompt)
        self.assertNotIn("This script IS a what-if", prompt)

    def test_a_crashing_check_keeps_the_general_rule(self):
        with source_checks(raises=True), self.assertLogs(seo_writer.logger, level="WARNING"):
            prompt = self.build()
        self.assertIn("- What-if stays what-if", prompt)
        self.assertNotIn("This script IS a what-if", prompt)


def gate(*, passed=True, issues=(), accepted=(), rejected=()):
    """The gate's answer in the shape the writer reads."""
    return {
        "status": "pass" if passed else "fail", "passed": passed, "repairable": not passed,
        "issues": list(issues), "warnings": [],
        "accepted_candidates": [{"title": title} for title in accepted],
        "rejected_candidates": [{"title": title, "issues": [{"code": code, "field": "title", "message": code}]}
                                for title, code in rejected],
        "final_seo_quality": {"warnings": []}, "verdict": "GREEN" if passed else "RED",
    }


class WriterFlowTests(unittest.TestCase):
    """One writer call, at most one repair; dropped titles are on the record."""

    def run_writer(self, replies, gates, script=SUBWAY, brief=SUBWAY_BRIEF, flagged=FLAGGED):
        replies = [json.dumps(reply) if reply is not None else None for reply in replies]
        with source_checks(flagged), \
             patch.object(seo_writer.gemini_client, "is_available", return_value=True), \
             patch.object(seo_writer.gemini_client, "generate", side_effect=replies) as generate, \
             patch.object(seo_writer.gemini_client, "last_generation_diagnostic",
                          side_effect=lambda: {"status": "gemini_success", "attempts": 1, "retries": 0}), \
             patch.object(seo_writer, "evaluate_package_quality", side_effect=list(gates)) as evaluate:
            packages, source = seo_writer.write_multilang_packages_with_source(
                script, languages=["english"], creator_brief=brief)
        return packages["english"], source, generate, evaluate

    def test_a_dropped_title_never_reaches_the_gate_and_is_recorded(self):
        result, source, generate, evaluate = self.run_writer(
            [package(AFTER_DARK, SUNNY, VANISHED)], [gate(accepted=[SUNNY, VANISHED])])
        self.assertEqual(generate.call_count, 1)
        judged = evaluate.call_args.args[0]
        self.assertEqual(judged["variants"], [SUNNY, VANISHED])
        self.assertNotIn("_fidelity_rejected_titles", judged)
        self.assertEqual(source, "gemini")
        self.assertEqual(result["title"], SUNNY)
        self.assertNotIn(AFTER_DARK, result["variants"])
        self.assertEqual(result["generation_trace"]["rejected_titles"],
                         [{"title": AFTER_DARK, "codes": ["setting_contradicts_source"]}])
        self.assertEqual(result["generation_trace"]["gemini_call_count"], 1)
        self.assertFalse(result["generation_trace"]["repair_attempted"])
        self.assertFalse(any(key.startswith("_") for key in result))

    def test_the_gates_own_rejections_follow_the_writers(self):
        echo = "Why NYC Subways Could Flood"
        result, _, _, _ = self.run_writer(
            [package(AFTER_DARK, SUNNY, VANISHED, echo)],
            [gate(accepted=[SUNNY, VANISHED], rejected=[(echo, "near_duplicate")])])
        self.assertEqual(result["generation_trace"]["rejected_titles"], [
            {"title": AFTER_DARK, "codes": ["setting_contradicts_source"]},
            {"title": echo, "codes": ["near_duplicate"]},
        ])

    def test_a_clean_package_records_no_rejection(self):
        result, _, generate, _ = self.run_writer([package(SUNNY, VANISHED)], [gate(accepted=[SUNNY, VANISHED])])
        self.assertEqual(generate.call_count, 1)
        self.assertNotIn("rejected_titles", result["generation_trace"])

    def test_a_description_fault_gets_exactly_one_repair_that_names_it(self):
        stated = "Snow in Chennai turns Marina Beach completely white for one unforgettable Christmas night."
        fault = {"code": "hypothetical_stated_as_fact", "field": "description", "message": "hypothetical_stated_as_fact"}
        result, source, generate, evaluate = self.run_writer(
            [package(SNOW_FACT, SNOW_WHAT_IF, SNOW_IMAGINE, description=stated),
             package(SNOW_WHAT_IF, SNOW_IMAGINE, description="Imagine snow on Marina Beach. Would you build a snowman?")],
            [gate(passed=False, issues=[fault], accepted=[SNOW_WHAT_IF, SNOW_IMAGINE]),
             gate(accepted=[SNOW_WHAT_IF, SNOW_IMAGINE])],
            CHENNAI, CHENNAI_BRIEF)
        self.assertEqual(generate.call_count, 2)
        self.assertEqual(evaluate.call_count, 2)
        first_prompt, repair_prompt = (call.kwargs["prompt"] for call in generate.call_args_list)
        self.assertNotIn("single permitted revision", first_prompt)
        revision = repair_prompt[repair_prompt.index("This is the single permitted revision"):]
        self.assertIn("The description states an imagined, what-if event as if it really happened. "
                      "Keep the what-if framing in the words themselves", revision)
        self.assertIn(f'The title "{SNOW_FACT}" states an imagined, what-if event as if it really happened', revision)
        self.assertNotIn("- hypothetical_stated_as_fact", revision)
        self.assertIn(stated, revision)  # the copy to correct
        self.assertEqual(source, "gemini")
        self.assertEqual(result["description"], "Imagine snow on Marina Beach. Would you build a snowman?")
        trace = result["generation_trace"]
        self.assertTrue(trace["repair_attempted"] and trace["repair_succeeded"])
        self.assertEqual(trace["gemini_call_count"], 2)
        self.assertEqual(trace["rejected_titles"], [{"title": SNOW_FACT, "codes": ["hypothetical_stated_as_fact"]}])

    def test_a_rejected_candidates_fault_names_its_title_in_the_repair(self):
        _, _, generate, _ = self.run_writer(
            [package(SUNNY, "New York's Subway Floods in 36 Hours Without Humans"), package(SUNNY, VANISHED)],
            [gate(passed=False, issues=[{"code": "too_few_titles", "field": "package", "message": "Too few titles."}],
                  rejected=[("New York's Subway Floods in 36 Hours Without Humans", "number_not_in_source")]),
             gate(accepted=[SUNNY, VANISHED])],
            flagged={})
        revision = generate.call_args_list[1].kwargs["prompt"].split("This is the single permitted revision")[1]
        self.assertIn("- Too few titles.", revision)
        self.assertIn('The title "New York\'s Subway Floods in 36 Hours Without Humans" contains a number the script '
                      "does not state", revision)

    def test_a_failed_repair_falls_back_without_a_third_call(self):
        fault = {"code": "hypothetical_stated_as_fact", "field": "description", "message": "x"}
        bad = package(SNOW_FACT, SNOW_WHAT_IF, description="Snow in Chennai turns Marina Beach white.")
        result, source, generate, _ = self.run_writer(
            [bad, bad], [gate(passed=False, issues=[fault]), gate(passed=False, issues=[fault])], CHENNAI, CHENNAI_BRIEF)
        self.assertEqual(generate.call_count, 2)
        self.assertIsNone(result)
        self.assertEqual(source, "fallback")
        diagnostics = seo_writer.last_generation_diagnostics()["english"]
        self.assertTrue(diagnostics["fallback_used"])
        self.assertEqual(diagnostics["gemini_call_count"], 2)
        self.assertEqual(diagnostics["rejected_titles"], [{"title": SNOW_FACT, "codes": ["hypothetical_stated_as_fact"]}])

    def test_an_unanswered_repair_keeps_the_record_of_what_was_dropped(self):
        fault = {"code": "hypothetical_stated_as_fact", "field": "description", "message": "x"}
        result, _, generate, _ = self.run_writer(
            [package(SNOW_FACT, SNOW_WHAT_IF, description="Snow in Chennai turns Marina Beach white."), None],
            [gate(passed=False, issues=[fault])], CHENNAI, CHENNAI_BRIEF)
        self.assertEqual(generate.call_count, 2)
        self.assertIsNone(result)
        diagnostics = seo_writer.last_generation_diagnostics()["english"]
        self.assertEqual(diagnostics["rejected_titles"], [{"title": SNOW_FACT, "codes": ["hypothetical_stated_as_fact"]}])

    def test_generate_one_keeps_the_record_in_the_provider_trace_only(self):
        with source_checks(), \
             patch.object(seo_writer.gemini_client, "generate",
                          return_value=json.dumps(package(AFTER_DARK, SUNNY, VANISHED))), \
             patch.object(seo_writer.gemini_client, "last_generation_diagnostic",
                          side_effect=lambda: {"status": "gemini_success", "attempts": 1, "retries": 0}):
            result = seo_writer.generate_one(
                SUBWAY, None, language="english", region="global", audience_type="general", category=None,
                creator_brief=SUBWAY_BRIEF, temperature=0.2, max_tokens=800)
        self.assertEqual(result["_provider_trace"]["fidelity_rejected_titles"],
                         [{"title": AFTER_DARK, "codes": ["setting_contradicts_source"]}])
        self.assertEqual([key for key in result if key.startswith("_")], ["_provider_trace"])
        self.assertEqual(result["variants"], [SUNNY, VANISHED])


class RealSourceCheckTests(unittest.TestCase):
    """The day's fixtures through the real checks (docs/GATE_V3_PLAN.md section 6)."""

    @classmethod
    def setUpClass(cls):
        try:
            importlib.import_module(MODULE)
        except ImportError:
            raise unittest.SkipTest(f"{MODULE} is not in the tree yet (WP1 writes it)")

    def kept(self, titles, script, brief, description):
        cleaned = seo_writer._sanitize_generated_package(package(*titles, description=description), script, brief)
        return cleaned, [item["title"] for item in cleaned.get("_fidelity_rejected_titles", [])]

    def test_the_subway_answer_loses_after_dark_and_the_wrong_numbers(self):
        hours = "New York's Subway Floods in 36 Hours Without Humans"
        cleaned, dropped = self.kept([AFTER_DARK, VANISHED, NINETY, SUNNY, hours], SUBWAY, SUBWAY_BRIEF, SUBWAY_DESCRIPTION)
        self.assertEqual(cleaned["title"], VANISHED)
        self.assertEqual(cleaned["variants"], [VANISHED, SUNNY])
        self.assertEqual(dropped, [AFTER_DARK, NINETY, hours])

    def test_the_chennai_answer_loses_the_snow_stated_as_fact(self):
        last_night = "It Snowed on Marina Beach Chennai Last Night"
        cleaned, dropped = self.kept([SNOW_FACT, SNOW_WHAT_IF, last_night, SNOW_IMAGINE], CHENNAI, CHENNAI_BRIEF,
                                     "Imagine leaving footprints in snow on Marina Beach.")
        self.assertEqual(cleaned["title"], SNOW_WHAT_IF)
        self.assertEqual(cleaned["variants"], [SNOW_WHAT_IF, SNOW_IMAGINE])
        self.assertEqual(dropped, [SNOW_FACT, last_night])

    def test_the_real_checks_name_the_chennai_script_a_what_if(self):
        prompt = seo_writer._build_user_prompt(CHENNAI, "", "english", "global", "general", creator_brief=CHENNAI_BRIEF)
        self.assertIn("This script IS a what-if", prompt)
        subway = seo_writer._build_user_prompt(SUBWAY, "", "english", "global", "general", creator_brief=SUBWAY_BRIEF)
        self.assertIn("- What-if stays what-if", subway)

    def write(self, replies, script, brief):
        """The writer with the real gate and the real checks; only Gemini is faked."""
        with patch.object(seo_writer.gemini_client, "is_available", return_value=True), \
             patch.object(seo_writer.gemini_client, "generate",
                          side_effect=[json.dumps(reply) for reply in replies]) as generate, \
             patch.object(seo_writer.gemini_client, "last_generation_diagnostic",
                          side_effect=lambda: {"status": "gemini_success", "attempts": 1, "retries": 0}):
            packages, _ = seo_writer.write_multilang_packages_with_source(
                script, languages=["english"], creator_brief=brief)
        return packages["english"], generate

    def test_the_real_gate_never_sees_after_dark(self):
        reply = package(AFTER_DARK, VANISHED, NINETY, SUNNY, "Could New York's subway flood without any rain?")
        result, generate = self.write([reply, reply], SUBWAY, SUBWAY_BRIEF)
        self.assertLessEqual(generate.call_count, 2)
        recorded = seo_writer.last_generation_diagnostics()["english"]["rejected_titles"]
        self.assertEqual([item["title"] for item in recorded][:2], [AFTER_DARK, NINETY])
        if result is not None:
            self.assertFalse({AFTER_DARK, NINETY} & {result["title"], *result["variants"]})

    def test_a_description_stating_the_snow_as_fact_gets_the_one_repair(self):
        from win_engine.analysis.generation_quality import evaluate_package_quality

        stated = "Snow in Chennai turns Marina Beach completely white for one unforgettable Christmas night."
        first = package(SNOW_WHAT_IF, SNOW_IMAGINE, "Could it ever snow on Marina Beach?", description=stated)
        probe = evaluate_package_quality(first, script=CHENNAI, creator_brief=CHENNAI_BRIEF, language="english",
                                         enforce_final_tag_rules=False)
        if not str(probe.get("rules_version") or "").startswith("v3"):
            self.skipTest("the gate does not run the source checks yet (WP1 wires them in generation_quality.py)")
        fixed = {**first, "description": "Imagine leaving footprints in snow on Marina Beach.\n\nWould you build a snowman?"}
        _, generate = self.write([first, fixed], CHENNAI, CHENNAI_BRIEF)
        self.assertEqual(generate.call_count, 2)  # the one repair, never a third request
        revision = generate.call_args_list[1].kwargs["prompt"].split("This is the single permitted revision")[1]
        self.assertIn("The description states an imagined, what-if event as if it really happened", revision)
