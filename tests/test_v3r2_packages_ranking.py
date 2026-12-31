"""Round 2 (ROUND1 L5): a Short that is not a quote is led by the title that keeps its opening hook.

Live, 24 Dec 2026: the subway Short was led by "Why New York subway pumps
remove thirteen million gallons on a typical day" although its script opens
"If every human vanished, New York's subway could start flooding on a
perfectly sunny day."; the Santa Short by "What if Santa had a teleporting
sleigh?" although its hook is "Give Santa a sleigh that can teleport. He'd
still be late." The titles and briefs here are the real ones
(tests/fixtures/live_24dec_packages.json); the gate is a stub that accepts
every title with the same scores, so only the ranking keys decide.
"""

import itertools
import json
import unittest
from pathlib import Path
from unittest.mock import patch

from win_engine.generation import quality_refinement as qr
from win_engine.generation.quality_refinement import (
    enforce_quality_target, hook_coverage, limiting_codes, opening_hook, refine_package, target_fields,
)

LIVE = json.loads((Path(__file__).parent / "fixtures" / "live_24dec_packages.json").read_text(encoding="utf-8"))["runs"]
SUBWAY_LEAD = "What if every human vanished and New York's subway flooded on a sunny day?"
SUBWAY_LIVE_LEAD = "Why New York subway pumps remove thirteen million gallons on a typical day"
SANTA_LEAD = "Why a teleporting Santa would still be late 🎅"
SANTA_LIVE_LEAD = "What if Santa had a teleporting sleigh?"


def level_gate(scores=None):
    """A gate that accepts every title; ``scores`` gives a title its own title score (100 otherwise)."""

    def evaluate(package, **_kwargs):
        titles = list(dict.fromkeys([package["title"], *package.get("variants", [])]))
        return {
            "passed": True, "issues": [], "warnings": [], "accepted_candidates": [{"title": title} for title in titles],
            "rejected_candidates": [],
            "final_seo_quality": {"title_score": (scores or {}).get(titles[0], 100), "description_score": 100,
                                  "tag_score": 100, "warnings": []},
            "verdict": "GREEN",
        }

    return evaluate


def refine(name, titles=None, *, brief=None, gate=None, package=None, **kwargs):
    item = LIVE[name]
    brief = item["creator_brief"] if brief is None else brief
    titles = list(titles or item["titles"])
    package = package or {"title": titles[0], "variants": titles, "description": item["description"],
                          "tags": item["tags"], "hashtags": item["hashtags"]}
    with patch.object(qr.gemini_client, "is_available", return_value=False), \
         patch.object(qr.gemini_client, "provider_health", return_value={}), \
         patch.object(qr, "evaluate_package_quality", side_effect=gate or level_gate()), \
         patch.object(qr, "_fidelity_issues", lambda text, **_: []):
        return refine_package(package, script=brief["content"], brief=brief, language="english", region="india",
                              evidence={}, competitors=[], **kwargs)


class OpeningHookTests(unittest.TestCase):
    def test_the_hook_is_two_sentences_or_about_25_words_whichever_is_longer(self):
        subway = opening_hook(LIVE["humans-disappeared"]["creator_brief"]["content"])
        self.assertEqual(subway[:2], ["If every human vanished, New York's subway could start flooding on a perfectly "
                                      "sunny day.", "Look at the tracks."])
        self.assertEqual(sum(len(part.split()) for part in subway), 25)      # 19 words, so it runs on to 25
        self.assertEqual(subway[2], "Water seeps in, even when it")
        santa = opening_hook(LIVE["santa-32-years"]["creator_brief"]["content"])
        self.assertEqual(santa[:2], ["Give Santa a sleigh that can teleport.", "He'd still be late."])
        self.assertEqual(sum(len(part.split()) for part in santa), 25)
        long_opening = ("This first sentence of the script is deliberately a long one that runs well past twenty-five "
                        "words before it finally reaches its full stop at the very end of the line. A second one "
                        "follows. A third is not part of it.")
        self.assertEqual(len(opening_hook(long_opening)), 2)
        self.assertEqual(opening_hook("Only one sentence here"), ["Only one sentence here"])
        self.assertEqual(opening_hook(""), [])
        self.assertEqual(opening_hook(None), [])

    def test_coverage_counts_the_hooks_words_then_the_sentences_touched(self):
        hook = opening_hook(LIVE["santa-32-years"]["creator_brief"]["content"])
        names = {"santa"}
        self.assertEqual(hook_coverage(SANTA_LIVE_LEAD, hook, names), (2, 1))     # teleport, sleigh: the setup only
        self.assertEqual(hook_coverage(SANTA_LEAD, hook, names), (2, 2))          # teleport and late: setup and turn
        self.assertEqual(hook_coverage("Nine reindeer facts", hook, names), (1, 1))
        self.assertEqual(hook_coverage("Something else entirely", hook, names), (0, 0))
        self.assertEqual(hook_coverage(SANTA_LEAD, [], names), (0, 0))
        subway = opening_hook(LIVE["humans-disappeared"]["creator_brief"]["content"])
        self.assertGreater(hook_coverage(SUBWAY_LEAD, subway, {"new", "york"}),
                           hook_coverage(SUBWAY_LIVE_LEAD, subway, {"new", "york"}))


class LiveLeadTests(unittest.TestCase):
    def test_the_subway_short_is_led_by_the_title_that_says_what_its_hook_says(self):
        titles = LIVE["humans-disappeared"]["titles"]
        self.assertEqual(titles[0], SUBWAY_LIVE_LEAD)                    # what shipped first on the day
        for order in itertools.permutations(titles):
            with self.subTest(first=order[0]):
                refined, _ = refine("humans-disappeared", order)
                self.assertEqual(refined["title"], SUBWAY_LEAD)
                self.assertEqual(refined["variants"][0], SUBWAY_LEAD)
        refined, _ = refine("humans-disappeared")
        self.assertLess(refined["variants"].index(SUBWAY_LEAD), refined["variants"].index(SUBWAY_LIVE_LEAD))

    def test_the_santa_short_is_led_by_the_title_that_keeps_the_turn_of_its_hook(self):
        self.assertEqual(LIVE["santa-32-years"]["titles"], [SANTA_LIVE_LEAD, SANTA_LEAD])
        for order in ([SANTA_LIVE_LEAD, SANTA_LEAD], [SANTA_LEAD, SANTA_LIVE_LEAD]):
            with self.subTest(first=order[0]):
                refined, _ = refine("santa-32-years", order)
                self.assertEqual(refined["variants"], [SANTA_LEAD, SANTA_LIVE_LEAD])

    def test_the_hook_decides_before_the_scores_and_before_the_angle(self):
        # The live lead even with a higher title score: the hook is asked first.
        refined, _ = refine("humans-disappeared", gate=level_gate({SUBWAY_LIVE_LEAD: 100, SUBWAY_LEAD: 91}))
        self.assertEqual(refined["title"], SUBWAY_LEAD)
        # An angle that favours the pumps title ("pumps remove ... million gallons ... typical day") does not either.
        brief = LIVE["humans-disappeared"]["creator_brief"]
        self.assertIn("pumps remove", brief["unique_angle"])
        self.assertEqual(refine("humans-disappeared", [SUBWAY_LIVE_LEAD, SUBWAY_LEAD])[0]["title"], SUBWAY_LEAD)

    def test_the_angle_breaks_a_tie_on_the_hook(self):
        brief = {"content": "Honey never spoils. Jars found in old tombs were still safe to eat.",
                 "unique_angle": "Tomb honey thousands of years old is still edible because it has almost no water",
                 "video_format": "youtube_shorts", "duration_seconds": 30}
        first, second = "Why honey never spoils in a kitchen", "Why honey never spoils: almost no water"
        for order in ([first, second], [second, first]):
            refined, _ = refine("humans-disappeared", order, brief=brief)
            self.assertEqual(refined["title"], second)

    def test_a_title_the_gate_refuses_still_never_leads(self):
        def gate(package, **_kwargs):
            result = level_gate()(package)
            result["accepted_candidates"] = [item for item in result["accepted_candidates"] if item["title"] != SUBWAY_LEAD]
            result["rejected_candidates"] = [{"title": SUBWAY_LEAD, "issues": [{"code": "misleading_framing"}]}]
            return result

        refined, _ = refine("humans-disappeared", gate=gate)
        self.assertNotEqual(refined["title"], SUBWAY_LEAD)

    def test_quote_shorts_are_ranked_as_before_the_whole_quote_leads(self):
        for name in ("two-cups", "im-good", "hide-and-seek"):
            with self.subTest(run=name):
                item = LIVE[name]
                quote = item["creator_brief"]["exact_quote"]
                self.assertEqual(item["titles"][0], quote)
                refined, _ = refine(name)
                self.assertEqual(refined["title"], quote)
                # A part of the quote never leads the whole of it, whatever the hook of the script.
                part = quote.split(". ")[-1]
                refined, _ = refine(name, [part, *item["titles"]])
                self.assertEqual(refined["title"], quote)

    def test_a_long_video_keeps_its_ranking(self):
        # Two titles level on the old measure (the angle and the first sentence together: four words each)
        # and apart on the hook (five words against six). A long video keeps the writer's order between
        # them, as before; only a Short is reordered by the hook.
        brief = {"content": ("Cold brew takes twelve hours. I steep coarse coffee in cold water overnight, then filter "
                             "it twice through paper."),
                 "unique_angle": "Twelve hours in cold water with a paper filter", "video_format": "tutorial",
                 "duration_seconds": 600}
        by_filter, by_hours = "Cold brew coffee at home with a paper filter", "How I steep cold brew for twelve hours overnight"
        for order in ([by_filter, by_hours], [by_hours, by_filter]):
            with self.subTest(first=order[0]):
                self.assertEqual(refine("humans-disappeared", order, brief=brief)[0]["variants"], order)
                short = {**brief, "video_format": "youtube_shorts", "duration_seconds": 40}
                self.assertEqual(refine("humans-disappeared", order, brief=short)[0]["title"], by_hours)


class ThumbnailLinesPassThroughTests(unittest.TestCase):
    def test_the_writers_lines_survive_refinement(self):
        item = LIVE["santa-32-years"]
        lines = {SANTA_LEAD: "32 YEARS LATE", SANTA_LIVE_LEAD: "STILL LATE?"}
        package = {"title": SANTA_LIVE_LEAD, "variants": list(item["titles"]), "description": item["description"],
                   "tags": item["tags"], "hashtags": item["hashtags"], "thumbnail_lines": lines}
        refined, _ = refine("santa-32-years", package=package)
        self.assertEqual(refined["title"], SANTA_LEAD)
        self.assertEqual(refined["thumbnail_lines"], lines)

    def test_the_repairs_lines_join_the_first_requests(self):
        item = LIVE["santa-32-years"]
        new_title = "Why Santa would still need almost thirty-two years"
        repaired = {"title": new_title, "variants": [new_title, SANTA_LEAD], "description": item["description"],
                    "tags": [], "hashtags": [], "thumbnail_lines": {new_title: "ONE SECOND A DOOR"},
                    "_provider_trace": {"status": "gemini_success", "attempts": 1}}
        package = {"title": SANTA_LEAD, "variants": [SANTA_LEAD], "description": item["description"],
                   "tags": item["tags"], "hashtags": item["hashtags"], "thumbnail_lines": {SANTA_LEAD: "32 YEARS LATE"}}

        def gate(pkg, **_kwargs):
            result = level_gate()(pkg)
            if len(result["accepted_candidates"]) < 3:
                result["warnings"] = [{"code": "fewer_legitimate_alternatives"}]
            return result

        brief = item["creator_brief"]
        with patch.object(qr.gemini_client, "is_available", return_value=True), \
             patch.object(qr.gemini_client, "provider_health", return_value={}), \
             patch.object(qr, "evaluate_package_quality", side_effect=gate), \
             patch.object(qr, "_fidelity_issues", lambda text, **_: []), \
             patch.object(qr, "generate_one", return_value=repaired) as writer:
            refined, trace = refine_package(package, script=brief["content"], brief=brief, language="english",
                                            region="india", evidence={}, competitors=[])
        self.assertEqual(writer.call_count, 1)
        self.assertTrue(trace["attempted"])
        self.assertEqual(refined["thumbnail_lines"], {SANTA_LEAD: "32 YEARS LATE", new_title: "ONE SECOND A DOOR"})
        self.assertIn(new_title, refined["variants"])

    def test_a_package_without_lines_gains_no_key(self):
        refined, _ = refine("santa-32-years")
        self.assertNotIn("thumbnail_lines", refined)


class ShortTagScoreTests(unittest.TestCase):
    """A Short's tag score is reported, never a reason for YELLOW (the live quote run showed it as info only)."""

    def gate(self, **quality):
        return {"verdict": "GREEN", "passed": True, "issues": [], "warnings": [
            {"code": "weak_tag_usefulness", "field": "tags", "severity": "info", "message": "Tags are sparse."}],
            "final_seo_quality": {"title_score": 100, "description_score": 96, "tag_score": 41, "verdict": "GREEN",
                                  "warnings": [], **quality}}

    def test_a_weak_tag_score_alone_leaves_a_short_green(self):
        for quote_short in (False, True):
            with self.subTest(quote_short=quote_short):
                result = enforce_quality_target(self.gate(), short_form=True, quote_short=quote_short)
                self.assertEqual(result["verdict"], "GREEN")
                self.assertEqual(result["final_seo_quality"]["verdict"], "GREEN")
                self.assertTrue(result["quality_target"]["met"])
                self.assertEqual(result["quality_target"]["shortfalls"], [])
                self.assertIn("tag_score", result["quality_target"]["not_counted"])
                self.assertNotIn("quality_target_not_met", [item["code"] for item in result["warnings"]])
                self.assertNotIn("limited_by", result["quality_target"])
        self.assertNotIn("tag_score", target_fields(True))
        self.assertEqual(limiting_codes(self.gate()), [])

    def test_not_even_an_unmeasured_tag_score_or_one_reached_by_pruning(self):
        result = enforce_quality_target(self.gate(tag_score=None), short_form=True)
        self.assertEqual(result["verdict"], "GREEN")
        result = enforce_quality_target(self.gate(tag_score=95), short_form=True, tag_score_before_pruning=40)
        self.assertEqual(result["verdict"], "GREEN")
        self.assertNotIn("tag_score_before_pruning", result["quality_target"])

    def test_a_long_video_still_answers_for_its_tags(self):
        result = enforce_quality_target(self.gate(), short_form=False)
        self.assertEqual(result["verdict"], "YELLOW")
        self.assertEqual(result["quality_target"]["shortfalls"], ["tag_score"])

    def test_a_note_that_limits_still_limits_a_short(self):
        gate = self.gate()
        gate["warnings"].append({"code": "claims_not_verified", "field": "package", "message": "x"})
        result = enforce_quality_target(gate, short_form=True)
        self.assertEqual(result["verdict"], "YELLOW")
        self.assertEqual(result["quality_target"]["limited_by"], ["claims_not_verified"])


if __name__ == "__main__":
    unittest.main()


class WholeQuoteLeadsTests(unittest.TestCase):
    """The owner's rule: on a quote Short the exact quote is the title, whenever it fits one and the gate accepts it."""

    QUOTE = LIVE["two-cups"]["creator_brief"]["exact_quote"]
    PARAPHRASES = LIVE["two-cups"]["titles"][1:]
    LONG_QUOTE = ("I kept setting the table for two long after you had gone, because some small stubborn part of me "
                  "still believed the door would open. It never did.")

    def test_the_whole_quote_leads_whatever_order_the_writer_returned(self):
        titles = LIVE["two-cups"]["titles"]
        self.assertEqual(titles[0], self.QUOTE)
        for order in itertools.permutations(titles):
            with self.subTest(first=order[0]):
                refined, trace = refine("two-cups", order)
                self.assertEqual(refined["title"], self.QUOTE)
                self.assertEqual(refined["variants"][0], self.QUOTE)
                self.assertEqual(sorted(refined["variants"]), sorted(titles))      # paraphrases stay as variants
                self.assertNotIn("whole_quote_added", trace)

    def test_a_paraphrase_with_a_higher_score_does_not_take_the_lead(self):
        paraphrase = self.PARAPHRASES[0]
        refined, _ = refine("two-cups", [paraphrase, self.QUOTE, *self.PARAPHRASES[1:]],
                            gate=level_gate({paraphrase: 100, self.QUOTE: 62}))
        self.assertEqual(refined["title"], self.QUOTE)

    def test_a_quote_the_writer_left_out_is_added_word_for_word_and_leads(self):
        refined, trace = refine("two-cups", self.PARAPHRASES)
        self.assertEqual(refined["title"], self.QUOTE)
        self.assertEqual(refined["variants"], [self.QUOTE, *self.PARAPHRASES])
        self.assertTrue(trace["whole_quote_added"])
        # Five titles at most: with five paraphrases the quote takes the last one's place.
        five = [*self.PARAPHRASES, "The second cup I still set down", "Christmas with one chair empty"]
        refined, _ = refine("two-cups", five)
        self.assertEqual(refined["title"], self.QUOTE)
        self.assertEqual(len(refined["variants"]), 5)
        self.assertEqual(refined["variants"][1:], five[:4])

    def test_the_gate_still_judges_the_added_quote(self):
        def refusing(package, **_kwargs):
            result = level_gate()(package)
            result["accepted_candidates"] = [item for item in result["accepted_candidates"] if item["title"] != self.QUOTE]
            result["rejected_candidates"] = [{"title": self.QUOTE, "issues": [{"code": "title_too_similar_to_recent"}]}]
            return result

        refined, trace = refine("two-cups", self.PARAPHRASES, gate=refusing)
        self.assertNotIn(self.QUOTE, refined["variants"])
        self.assertNotIn("whole_quote_added", trace)
        self.assertEqual(refined["title"], self.PARAPHRASES[0])
        # And a quote the gate refuses does not lead when the writer did return it.
        refined, _ = refine("two-cups", [self.QUOTE, *self.PARAPHRASES], gate=refusing)
        self.assertNotEqual(refined["title"], self.QUOTE)

    def test_a_quote_too_long_for_a_title_changes_nothing(self):
        self.assertGreater(len(self.LONG_QUOTE), 100)
        self.assertEqual(qr.whole_quote_title(self.LONG_QUOTE), "")
        brief = {**LIVE["two-cups"]["creator_brief"], "exact_quote": self.LONG_QUOTE, "on_screen_text": self.LONG_QUOTE,
                 "content": self.LONG_QUOTE}
        titles = ["It never did.", "Still setting the table for two", "The door I kept believing would open"]
        for order in (titles, titles[::-1]):
            with self.subTest(first=order[0]):
                refined, trace = refine("two-cups", order, brief=brief)
                self.assertNotIn("whole_quote_added", trace)
                self.assertEqual(sorted(refined["variants"]), sorted(titles))
                self.assertFalse([title for title in refined["variants"] if qr.is_whole_quote_title(title, self.LONG_QUOTE)])
                # The order is the one the ranking gave before this rule existed (checked against
                # the module as it was at the start of the round): by how each title carries the quote.
                self.assertEqual(refined["variants"], ["The door I kept believing would open", "It never did.",
                                                       "Still setting the table for two"])

    def test_the_limit_is_ninety_on_the_ai_shorts_page_and_the_styling_is_kept(self):
        ai_brief = {**LIVE["two-cups"]["creator_brief"], "title_style": "ai_shorts:quotes"}
        self.assertEqual(qr.whole_quote_title(self.QUOTE, ai_brief), self.QUOTE)          # 82 characters
        styled = [f"{title.rstrip('.?')} 🥀 #shorts" for title in self.PARAPHRASES]
        refined, trace = refine("two-cups", styled, brief=ai_brief)
        self.assertTrue(trace["whole_quote_added"])
        lead = refined["title"]
        self.assertTrue(qr.is_whole_quote_title(lead, self.QUOTE))
        self.assertTrue(lead.startswith(self.QUOTE.rstrip(".")), lead)                    # word for word
        self.assertTrue(lead.endswith("#shorts"), lead)
        self.assertRegex(lead, r"[^\w\s.,'’#]\s*#shorts$")                               # its emoji, then #shorts
        self.assertEqual(refined["variants"][1:], styled)                                 # the others keep theirs
        # A styled whole quote that is already there is recognised, moved to the front and not added twice.
        already = [styled[0], f"{self.QUOTE} 💔 #shorts", styled[1]]
        refined, trace = refine("two-cups", already, brief=ai_brief)
        self.assertEqual(refined["title"], f"{self.QUOTE} 💔 #shorts")
        self.assertNotIn("whole_quote_added", trace)
        self.assertEqual(len(refined["variants"]), 3)
        # 95 characters fit YouTube's 100 but not the 90 left before an emoji and #shorts.
        longer = "Christmas is not lonely because I am alone. It is lonely because you always used to be here with me."
        self.assertTrue(90 < len(longer) <= 100, len(longer))
        self.assertEqual(qr.whole_quote_title(longer), longer)
        self.assertEqual(qr.whole_quote_title(longer, ai_brief), "")
        brief = {**ai_brief, "exact_quote": longer, "on_screen_text": longer, "content": longer}
        refined, trace = refine("two-cups", styled, brief=brief)
        self.assertNotIn("whole_quote_added", trace)
        self.assertEqual(sorted(refined["variants"]), sorted(styled))

    def test_a_short_that_is_not_a_quote_gains_no_title(self):
        refined, trace = refine("santa-32-years")
        self.assertNotIn("whole_quote_added", trace)
        self.assertEqual(sorted(refined["variants"]), sorted(LIVE["santa-32-years"]["titles"]))
