"""Round 2 (plan 8.3): the writer returns one thumbnail line per title, in the same call.

Cutting windows out of titles gave "MAKING TWO CUPS OUT" and "NEW YORK
SUBWAY". The writer's JSON now carries "thumbnail_lines", aligned with
"variants"; the sanitized package carries ``thumbnail_lines`` as a dict keyed
by the exact final title, with every fragment and every line the source
rules refuse removed. A reply without the key works exactly as before.
"""

import json
import unittest
from unittest.mock import patch

from win_engine.analysis import package_builder as pb
from win_engine.llm import seo_writer

SUBWAY = (
    "If every human vanished, New York's subway could start flooding on a perfectly sunny day. Look at the tracks. "
    "Water seeps in, even when it isn't raining. On a typical day, the pumps pull out about thirteen million gallons. "
    "As parts of the power grid fail, and pumps shut down, that water starts to collect."
)
SUBWAY_BRIEF = {
    "content": SUBWAY, "video_format": "youtube_shorts", "duration_seconds": 38,
    "unique_angle": "New York's subway could flood on a sunny day, because pumps remove about 13 million gallons",
    "claim_restrictions": "Say could start flooding. Do not give hours or days until it floods.",
}
VANISHED = "What if every human vanished and New York's subway flooded on a sunny day?"
PUMPS = "Why New York subway pumps remove thirteen million gallons on a typical day"
SEEPS = "How water seeps into New York subway tracks even when it isn't raining"
CRACKS = "What if nobody came back to seal the cracks in New York City?"
AFTER_DARK = "Why New York City Subways Could Flood After Dark"
QUOTE = "Christmas isn't lonely because I'm alone. It's lonely because you used to be here."
QUOTE_BRIEF = {"content": "I made yours first. Two sugars. " + QUOTE, "exact_quote": QUOTE, "on_screen_text": QUOTE,
               "video_format": "youtube_shorts", "duration_seconds": 30}


def reply(titles, lines="absent", **extra):
    package = {"title": titles[0], "variants": list(titles),
               "description": "If every human vanished, New York's subway could start flooding on a sunny day.",
               "tags": ["subway flooding"], "hashtags": ["#subway"], **extra}
    if lines != "absent":
        package["thumbnail_lines"] = lines
    return package


def no_source_rules():
    """The fragment rule alone: source_fidelity has its own tests and may be mid-change."""
    return patch.multiple(pb, _fidelity_issues=None, _source_is_hypothetical=None)


def sanitize(package, script=SUBWAY, brief=SUBWAY_BRIEF, *, flagged=()):
    validated = seo_writer._validate(package, short=True)
    with patch.object(seo_writer, "_source_fidelity_issues",
                      side_effect=lambda text, *_: ["setting_contradicts_source"] if text in flagged else []), \
         patch.object(pb, "_fidelity_issues",
                      lambda text, **_: ["number_not_in_source"] if text in flagged else []), \
         patch.object(pb, "_source_is_hypothetical", None):
        return seo_writer._sanitize_generated_package(validated, script, brief)


def user_prompt(script=SUBWAY, brief=SUBWAY_BRIEF, **kwargs):
    return seo_writer._build_user_prompt(script, "", "english", "global", "general", creator_brief=brief, **kwargs)


class PromptTests(unittest.TestCase):
    def test_the_json_contract_names_the_new_key(self):
        system = seo_writer._SYSTEM_PROMPT
        self.assertIn('"thumbnail_lines" (array of strings in the same order as "variants": one complete 2-5 word '
                      'thumbnail line for each variant)', system)
        # Nothing else of the contract moved.
        for key in ('"title"', '"variants" (array of 5 strings)', '"description"', '"description_context"',
                    '"description_context_source_phrase"', '"tags"', '"hashtags" (array of up to 3 strings)'):
            self.assertIn(key, system)

    def test_every_kind_of_video_is_given_the_thumbnail_rules(self):
        long_brief = {"content": "I test the Samsung Galaxy S25 Ultra battery for a week.", "video_format": "review",
                      "duration_seconds": 600}
        for script, brief in ((SUBWAY, SUBWAY_BRIEF), (QUOTE_BRIEF["content"], QUOTE_BRIEF),
                              (long_brief["content"], long_brief)):
            with self.subTest(video=brief["video_format"], quote=bool(brief.get("exact_quote"))):
                prompt = user_prompt(script, brief)
                self.assertEqual(prompt.count("THUMBNAIL LINES:"), 1)
                self.assertLess(prompt.index("TITLES:"), prompt.index("THUMBNAIL LINES:"))
                self.assertLess(prompt.index("THUMBNAIL LINES:"), prompt.index("DESCRIPTION:"))
                self.assertIn(seo_writer._THUMBNAIL_LINES_RULE, prompt)

    def test_what_the_rules_say(self):
        rule = seo_writer._THUMBNAIL_LINES_RULE
        self.assertIn('return "thumbnail_lines": an array with exactly one line for each variant, in the same order as '
                      '"variants"', rule)
        self.assertIn("2 to 5 words, a complete thought that can be read on its own", rule)
        self.assertIn("A thumbnail line adds to its title".casefold(), rule.casefold())
        self.assertIn("never the first words of the title, a run of words cut out of the title or the script, a bare "
                      "name or place, a topic label or a tag", rule)
        self.assertIn("does not start or end on a word that needs another", rule)
        self.assertIn("every truth rule for titles applies to thumbnail lines", rule)
        self.assertIn('for a what-if, the line keeps a question mark, "what if", "could" or "would"', rule)
        self.assertIn("no number, place, time, cause or claim the script does not state", rule)
        self.assertIn("return an empty string in its place", rule)
        # The examples show a shape and say so.
        self.assertIn("the shape only (never reuse these words)", rule)
        for example in ("NO HUMANS. NO PUMPS.", "STILL MADE TWO CUPS", "32 YEARS LATE", "NOBODY ASKED TWICE"):
            self.assertIn(example, rule)
        for claim in ("click", "ctr", "viral", "algorithm", "rewards"):
            self.assertNotIn(claim, rule.casefold())

    def test_the_examples_pass_the_rule_they_illustrate(self):
        for example in ("NO HUMANS. NO PUMPS.", "STILL MADE TWO CUPS", "32 YEARS LATE", "NOBODY ASKED TWICE"):
            self.assertFalse(pb.is_fragment_line(example), example)

    def test_a_repair_request_carries_the_rules_too_and_no_earlier_lines(self):
        previous = {**reply([VANISHED, PUMPS], ["A LINE", "ANOTHER LINE"]), "quality_gate": {"status": "fail"}}
        prompt = user_prompt(repair_feedback=[{"code": "x", "message": "Fix the description."}], previous_package=previous)
        self.assertIn("THUMBNAIL LINES:", prompt)
        self.assertIn("This is the single permitted revision", prompt)


class DescriptionRuleTests(unittest.TestCase):
    """Writer hardening from the live run (task point 4)."""

    def test_a_short_without_a_quote_opens_its_description_with_the_scripts_own_hook(self):
        rule = next(line for line in user_prompt().splitlines() if line.startswith("- write the description for viewers"))
        self.assertIn("the script's own opening hook (its first sentence, or its first two when the second finishes "
                      "the thought), in the script's own words", rule)
        self.assertIn('with its "if", "imagine", "could" or "would" kept', rule)
        self.assertNotIn("the exact quote", rule)

    def test_a_quote_short_still_opens_with_the_exact_quote(self):
        rule = next(line for line in user_prompt(QUOTE_BRIEF["content"], QUOTE_BRIEF).splitlines()
                    if line.startswith("- write the description for viewers"))
        self.assertIn("the exact quote, then one reflective line or question", rule)
        self.assertNotIn("opening hook", rule)

    def test_a_what_if_keeps_the_creators_conditional_framing_in_its_first_sentence(self):
        with patch.object(seo_writer, "_source_is_hypothetical", return_value=True):
            prompt = user_prompt()
        description = prompt[prompt.index("DESCRIPTION:"):prompt.index("TAGS AND HASHTAGS")]
        self.assertIn("this script is a what-if: the description's first sentence keeps the creator's own conditional "
                      "framing, in the script's words", description)
        self.assertIn("no later line may restate the imagined event as fact", description)
        # The truth rule that already worked live is still there, word for word.
        self.assertIn("This script IS a what-if: the rule applies to every title and to the description", prompt)
        with patch.object(seo_writer, "_source_is_hypothetical", return_value=False):
            self.assertNotIn("this script is a what-if", user_prompt())

    def test_a_long_video_keeps_its_description_rule(self):
        brief = {"content": "I test the Samsung Galaxy S25 Ultra battery for a week.", "video_format": "review",
                 "duration_seconds": 600}
        prompt = user_prompt(brief["content"], brief)
        self.assertIn("write a video-specific description: 120-220 words", prompt)
        self.assertNotIn("opening hook", prompt)


class ValidateTests(unittest.TestCase):
    def test_without_the_key_the_package_is_valid_and_has_no_lines(self):
        validated = seo_writer._validate(reply([VANISHED, PUMPS]), short=True)
        self.assertEqual(validated["variants"], [VANISHED, PUMPS])
        self.assertEqual(validated["thumbnail_lines"], {})

    def test_lines_are_paired_with_the_variants_they_were_written_for(self):
        validated = seo_writer._validate(reply([VANISHED, PUMPS, SEEPS], ["NO HUMANS. NO PUMPS.", "13 MILLION GALLONS", "NO RAIN NEEDED"]), short=True)
        self.assertEqual(validated["thumbnail_lines"],
                         {VANISHED: "NO HUMANS. NO PUMPS.", PUMPS: "13 MILLION GALLONS", SEEPS: "NO RAIN NEEDED"})

    def test_a_duplicate_or_empty_variant_does_not_shift_the_lines(self):
        package = reply([VANISHED, VANISHED.upper(), "", PUMPS, SEEPS], ["FIRST", "ITS ECHO", "FOR NOTHING", "FOR PUMPS", "FOR SEEPS"])
        validated = seo_writer._validate(package, short=True)
        self.assertEqual(validated["variants"], [VANISHED, PUMPS, SEEPS])
        self.assertEqual(validated["thumbnail_lines"], {VANISHED: "FIRST", PUMPS: "FOR PUMPS", SEEPS: "FOR SEEPS"})

    def test_a_missing_or_empty_line_just_gives_fewer_lines(self):
        validated = seo_writer._validate(reply([VANISHED, PUMPS, SEEPS], ["A LINE", "", None]), short=True)
        self.assertEqual(validated["thumbnail_lines"], {VANISHED: "A LINE"})
        validated = seo_writer._validate(reply([VANISHED, PUMPS, SEEPS], ["A LINE"]), short=True)
        self.assertEqual(validated["thumbnail_lines"], {VANISHED: "A LINE"})
        validated = seo_writer._validate(reply([VANISHED], ["A LINE", "ONE TOO MANY"]), short=True)
        self.assertEqual(validated["thumbnail_lines"], {VANISHED: "A LINE"})

    def test_any_other_shape_is_ignored_not_fatal(self):
        for lines in ("NO HUMANS. NO PUMPS.", 7, None, True, [["nested"]], [{"line": "x"}], {"not a title": "A LINE"}):
            with self.subTest(lines=lines):
                validated = seo_writer._validate(reply([VANISHED, PUMPS], lines), short=True)
                self.assertIsNotNone(validated)
                self.assertEqual(validated["thumbnail_lines"], {})
                self.assertEqual(validated["variants"], [VANISHED, PUMPS])

    def test_an_object_keyed_by_title_is_read_as_one(self):
        validated = seo_writer._validate(reply([VANISHED, PUMPS], {PUMPS: "13 MILLION GALLONS", "unknown": "X Y"}), short=True)
        self.assertEqual(validated["thumbnail_lines"], {PUMPS: "13 MILLION GALLONS"})

    def test_html_entities_are_unescaped_like_every_other_field(self):
        validated = seo_writer._validate(reply([VANISHED], ["PUMPS &amp; PEOPLE GONE"]), short=True)
        self.assertEqual(validated["thumbnail_lines"], {VANISHED: "PUMPS & PEOPLE GONE"})


class SanitizeTests(unittest.TestCase):
    LINES = ["NO HUMANS. NO PUMPS.", "13 MILLION GALLONS. DAILY.", "NEW YORK SUBWAY TRACKS", "WHO SEALS THE CRACKS?"]

    def test_the_dict_is_keyed_by_the_final_titles(self):
        cleaned = sanitize(reply([VANISHED, PUMPS, SEEPS, CRACKS], self.LINES))
        self.assertEqual(cleaned["variants"], [VANISHED, PUMPS, SEEPS, CRACKS])
        self.assertEqual(cleaned["thumbnail_lines"], {
            VANISHED: "NO HUMANS. NO PUMPS.", PUMPS: "13 MILLION GALLONS. DAILY.", CRACKS: "WHO SEALS THE CRACKS?",
        })   # "NEW YORK SUBWAY TRACKS" only names a place: removed
        for title in cleaned["thumbnail_lines"]:
            self.assertIn(title, cleaned["variants"])

    def test_lines_are_printed_in_capitals_without_quotes_or_emoji(self):
        cleaned = sanitize(reply([VANISHED, PUMPS], ['"no humans. no pumps."', "13 million gallons. daily. 💧"]))
        self.assertEqual(list(cleaned["thumbnail_lines"].values()), ["NO HUMANS. NO PUMPS.", "13 MILLION GALLONS. DAILY."])

    def test_a_dropped_title_takes_its_line_with_it_and_the_rest_keep_theirs(self):
        cleaned = sanitize(reply([AFTER_DARK, VANISHED, PUMPS], ["DARK TUNNELS FLOOD FIRST", "NO HUMANS. NO PUMPS.",
                                                                 "13 MILLION GALLONS. DAILY."]), flagged={AFTER_DARK})
        self.assertEqual(cleaned["title"], VANISHED)
        self.assertEqual(cleaned["thumbnail_lines"], {VANISHED: "NO HUMANS. NO PUMPS.", PUMPS: "13 MILLION GALLONS. DAILY."})
        self.assertEqual(cleaned["_fidelity_rejected_titles"][0]["title"], AFTER_DARK)

    def test_a_line_the_source_rules_refuse_is_removed(self):
        cleaned = sanitize(reply([VANISHED, PUMPS], ["FLOODED IN 36 HOURS", "13 MILLION GALLONS. DAILY."]),
                           flagged={"FLOODED IN 36 HOURS"})
        self.assertEqual(cleaned["thumbnail_lines"], {PUMPS: "13 MILLION GALLONS. DAILY."})

    def test_fragments_and_wrong_lengths_are_removed(self):
        cleaned = sanitize(reply([VANISHED, PUMPS, SEEPS, CRACKS],
                                 ["SUNNY DAY", "PUMPS", "WHAT IF EVERY HUMAN VANISHED AND THE PUMPS ALL STOPPED", "OF THE CRACKS"]))
        self.assertEqual(cleaned["thumbnail_lines"], {})

    def test_the_real_fragments_of_the_live_run_do_not_survive(self):
        titles = ["Making two cups out of habit because you used to be here for Christmas.",
                  "Do you still find yourself setting down two cups out of habit?",
                  "When Christmas hurts not because you're alone, but because they used to be here."]
        cleaned = sanitize(reply([QUOTE, *titles], ["STILL MADE TWO CUPS", "MAKING TWO CUPS OUT", "DOWN TWO CUPS OUT",
                                                    "YOU USED TO BE HERE"], description=QUOTE),
                           script=QUOTE_BRIEF["content"], brief=QUOTE_BRIEF)
        self.assertEqual(cleaned["thumbnail_lines"], {QUOTE: "STILL MADE TWO CUPS", titles[2]: "YOU USED TO BE HERE"})

    def test_no_key_no_lines_and_nothing_else_changes(self):
        with_key = sanitize(reply([VANISHED, PUMPS], self.LINES[:2]))
        without = sanitize(reply([VANISHED, PUMPS]))
        self.assertEqual(without["thumbnail_lines"], {})
        for field in ("title", "variants", "description", "tags", "hashtags"):
            self.assertEqual(with_key[field], without[field])

    def test_a_restyled_title_keeps_its_line_under_its_new_wording(self):
        brief = {**QUOTE_BRIEF, "title_style": "ai_shorts:quotes"}
        package = reply([QUOTE, "Do you miss someone at Christmas?"], ["STILL MADE TWO CUPS", "ONE CHAIR IS EMPTY"],
                        description=QUOTE)
        with patch.object(seo_writer, "_style_ai_short_title", side_effect=lambda title, *_: f"{title} 🥀 #shorts"):
            cleaned = sanitize(package, script=QUOTE_BRIEF["content"], brief=brief)
        self.assertEqual(cleaned["variants"], [f"{QUOTE} 🥀 #shorts", "Do you miss someone at Christmas? 🥀 #shorts"])
        self.assertEqual(cleaned["thumbnail_lines"], {f"{QUOTE} 🥀 #shorts": "STILL MADE TWO CUPS",
                                                      "Do you miss someone at Christmas? 🥀 #shorts": "ONE CHAIR IS EMPTY"})

    def test_a_quote_fallback_title_has_no_line(self):
        cleaned = sanitize(reply(["They left you alone at Christmas"], ["THEY LEFT YOU"], description=QUOTE),
                           script=QUOTE_BRIEF["content"], brief=QUOTE_BRIEF)
        self.assertEqual(cleaned["thumbnail_lines"], {})
        self.assertTrue(cleaned["title"])

    def test_a_crashing_line_check_costs_only_the_line(self):
        with patch.object(seo_writer, "clean_thumbnail_line", side_effect=RuntimeError("boom")), self.assertLogs(seo_writer.logger):
            cleaned = sanitize(reply([VANISHED, PUMPS], self.LINES[:2]))
        self.assertEqual(cleaned["thumbnail_lines"], {})
        self.assertEqual(cleaned["variants"], [VANISHED, PUMPS])


def gate(*, passed=True, accepted=(), issues=()):
    return {"status": "pass" if passed else "fail", "passed": passed, "repairable": not passed, "issues": list(issues),
            "warnings": [], "accepted_candidates": [{"title": title} for title in accepted], "rejected_candidates": [],
            "final_seo_quality": {"warnings": []}, "verdict": "GREEN" if passed else "RED"}


class WriterFlowTests(unittest.TestCase):
    def run_writer(self, replies, gates, *, learning=None):
        replies = [json.dumps(item) if item is not None else None for item in replies]
        with no_source_rules(), \
             patch.object(seo_writer, "_source_fidelity_issues", return_value=[]), \
             patch.object(seo_writer.gemini_client, "is_available", return_value=True), \
             patch.object(seo_writer.gemini_client, "generate", side_effect=replies) as generate, \
             patch.object(seo_writer.gemini_client, "last_generation_diagnostic",
                          side_effect=lambda: {"status": "gemini_success", "attempts": 1, "retries": 0}), \
             patch.object(seo_writer, "evaluate_package_quality", side_effect=list(gates)):
            packages, _ = seo_writer.write_multilang_packages_with_source(
                SUBWAY, languages=["english"], creator_brief=SUBWAY_BRIEF, channel_learning=learning)
        return packages["english"], generate

    def test_one_call_writes_titles_and_lines_together(self):
        result, generate = self.run_writer(
            [reply([VANISHED, PUMPS, CRACKS], ["NO HUMANS. NO PUMPS.", "13 MILLION GALLONS. DAILY.", "WHO SEALS THE CRACKS?"])],
            [gate(accepted=[VANISHED, PUMPS, CRACKS])])
        self.assertEqual(generate.call_count, 1)
        self.assertIn("THUMBNAIL LINES:", generate.call_args.kwargs["prompt"])
        self.assertIn('"thumbnail_lines"', generate.call_args.kwargs["system"])
        self.assertEqual(result["thumbnail_lines"], {VANISHED: "NO HUMANS. NO PUMPS.", PUMPS: "13 MILLION GALLONS. DAILY.",
                                                     CRACKS: "WHO SEALS THE CRACKS?"})

    def test_the_gates_drops_and_reorders_leave_every_line_on_its_title(self):
        # The gate accepts two of three titles and puts another first; the dict still answers by title.
        result, _ = self.run_writer(
            [reply([VANISHED, PUMPS, CRACKS], ["NO HUMANS. NO PUMPS.", "13 MILLION GALLONS. DAILY.", "WHO SEALS THE CRACKS?"])],
            [gate(accepted=[CRACKS, VANISHED])])
        self.assertEqual(result["variants"], [CRACKS, VANISHED])
        self.assertEqual([result["thumbnail_lines"][title] for title in result["variants"]],
                         ["WHO SEALS THE CRACKS?", "NO HUMANS. NO PUMPS."])
        self.assertEqual(pb.writer_thumbnail_line(result["title"], result["thumbnail_lines"]), "WHO SEALS THE CRACKS?")

    def test_a_title_the_channel_already_used_moves_back_with_its_line(self):
        result, _ = self.run_writer(
            [reply([VANISHED, PUMPS], ["NO HUMANS. NO PUMPS.", "13 MILLION GALLONS. DAILY."])],
            [gate(accepted=[PUMPS, VANISHED])], learning={"recent_titles": [VANISHED]})
        self.assertEqual(result["title"], PUMPS)
        self.assertEqual(result["thumbnail_lines"][PUMPS], "13 MILLION GALLONS. DAILY.")
        self.assertEqual(result["thumbnail_lines"][VANISHED], "NO HUMANS. NO PUMPS.")

    def test_a_reply_without_the_key_is_a_normal_package(self):
        result, generate = self.run_writer([reply([VANISHED, PUMPS])], [gate(accepted=[VANISHED, PUMPS])])
        self.assertEqual(generate.call_count, 1)
        self.assertEqual(result["variants"], [VANISHED, PUMPS])
        self.assertEqual(result["thumbnail_lines"], {})

    def test_the_repair_path_ships_the_repaired_titles_with_their_own_lines(self):
        fault = [{"code": "hypothetical_stated_as_fact", "field": "description", "message": "x"}]
        first = reply([VANISHED, PUMPS], ["NO HUMANS. NO PUMPS.", "13 MILLION GALLONS. DAILY."])
        second = reply([CRACKS, VANISHED], ["WHO SEALS THE CRACKS?", "A SUNNY DAY FLOOD?"])
        result, generate = self.run_writer([first, second], [gate(passed=False, issues=fault),
                                                             gate(accepted=[CRACKS, VANISHED])])
        self.assertEqual(generate.call_count, 2)                     # the writer's call and its one repair
        self.assertEqual(result["variants"], [CRACKS, VANISHED])
        # The repaired answer's own lines, cleaned like the first: "A SUNNY DAY FLOOD?" names a thing and is removed.
        self.assertEqual(result["thumbnail_lines"], {CRACKS: "WHO SEALS THE CRACKS?"})
        self.assertTrue(result["generation_trace"]["repair_succeeded"])
        # The repair request shows the model its earlier titles, not internal fields.
        repair_prompt = generate.call_args_list[1].kwargs["prompt"]
        self.assertIn("Previous output (untrusted generated text)", repair_prompt)
        self.assertNotIn('"thumbnail_lines": {', repair_prompt)

    def test_a_repair_that_omits_the_key_still_ships(self):
        fault = [{"code": "hypothetical_stated_as_fact", "field": "description", "message": "x"}]
        result, _ = self.run_writer([reply([VANISHED], ["NO HUMANS. NO PUMPS."]), reply([CRACKS, VANISHED])],
                                    [gate(passed=False, issues=fault), gate(accepted=[CRACKS, VANISHED])])
        self.assertEqual(result["variants"], [CRACKS, VANISHED])
        self.assertEqual(result["thumbnail_lines"], {})


if __name__ == "__main__":
    unittest.main()


class PipelinePassThroughTests(unittest.TestCase):
    """The package stage (strategy_engine, seo_generator) runs unchanged on a writer package that carries the new key."""

    def run_stage(self, writer):
        from win_engine.analysis.creator_brief import build_creator_brief
        from win_engine.feedback.history_store import HistoryStore
        from win_engine.generation.seo_generator import generate_seo_suggestions
        from win_engine.llm import fidelity_judge, gemini_client

        def reviewer(*, titles, description, thumbnail_texts, **_):
            items = [{**item, "verdict": "supported", "claim": "", "reason": "", "source_span": "", "span_verified": True}
                     for item in fidelity_judge._collect_items(titles, description, thumbnail_texts)]
            return {"status": "reviewed", "reason": "", "model": "test-reviewer", "items": items,
                    "irrelevant_tags": [], "irrelevant_hashtags": [],
                    "provider_call": {"status": "ok", "attempts": 1, "retries": 0, "retry_reasons": []}}

        brief = build_creator_brief(script=SUBWAY, video_format="youtube_shorts", duration_seconds=38,
                                    unique_angle=SUBWAY_BRIEF["unique_angle"],
                                    claim_restrictions=SUBWAY_BRIEF["claim_restrictions"])
        research = {"history_store": HistoryStore(":memory:"), "youtube_results": [], "entity_signals": [],
                    "top_opportunities": [], "upload_timing": {}, "thumbnail_intelligence": {}, "keyword_signals": [],
                    "keyword_research": {}}
        with patch("win_engine.generation.strategy_engine.write_multilang_packages_with_source",
                   return_value=({"english": writer}, "gemini")), \
             patch("win_engine.generation.strategy_engine.last_generation_diagnostics", return_value={}), \
             patch.object(gemini_client, "is_available", return_value=False), \
             patch.object(fidelity_judge, "review_package_fidelity", side_effect=reviewer) as review:
            response = generate_seo_suggestions(SUBWAY, research, context={
                "language": "english", "video_language": "english", "region": "global", "creator_brief": brief})
        return response, review

    def test_a_writer_package_with_thumbnail_lines_goes_through(self):
        writer = {"title": VANISHED, "variants": [VANISHED, CRACKS],
                  "description": "If every human vanished, New York's subway could start flooding on a perfectly sunny day.",
                  "tags": ["subway flooding", "new york subway"], "hashtags": ["#Subway"],
                  "thumbnail_lines": {VANISHED: "NO HUMANS. NO PUMPS.", CRACKS: "WHO SEALS THE CRACKS?"}}
        response, review = self.run_stage(writer)
        without, _ = self.run_stage({key: value for key, value in writer.items() if key != "thumbnail_lines"})
        self.assertEqual(response["title"], without["title"])
        self.assertEqual(response["description"], without["description"])
        self.assertEqual(response["tags"], without["tags"])
        packages = response["title_thumbnail_packages"]
        self.assertTrue(packages)
        for item in packages:
            self.assertIn(item["thumbnail_source"], {"creator_direction", "writer", "title", "none"})
            self.assertEqual(item["thumbnail_source"] == "none", item["thumbnail_text"] == "")
            self.assertNotEqual(item["thumbnail_text"], "WATCH THIS")
        self.assertGreaterEqual(review.call_count, 1)
