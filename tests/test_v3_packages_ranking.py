"""Gate v3, work package 4: which title leads, and what the 90-point target may decide.

Run 98 (a Short: New York's subway could flood "on a perfectly sunny day" if
every human vanished) shipped "Why New York City Subways Could Flood After
Dark". Two accurate titles sat beside it with the same score; the tie went to
the title holding the most words of the longest search phrase ("new york
city"). Run 96 shipped snow in Chennai as a fact, and run 97 led with half of
a quote that fits a title whole. These tests pin the order that replaces
that: the gate's verdict on the title, the source rules, the creator's angle,
the scores, and a search phrase last and never for a Short.
"""

import itertools
import unittest
from unittest.mock import patch

from win_engine.generation import quality_refinement as qr
from win_engine.generation.quality_refinement import (
    NEVER_GREEN_WARNINGS, enforce_quality_target, is_part_of_quote, is_whole_quote_title, refine_package,
    target_fields,
)

try:  # WP1's module; the ranking must also work without it (see MissingRulesTests).
    from win_engine.analysis.source_fidelity import fidelity_issues as real_fidelity_issues
except Exception:  # pragma: no cover - only while that package is absent
    real_fidelity_issues = None

SUBWAY = (
    "If every human vanished, New York's subway could start flooding on a perfectly sunny day. Look at the tracks. "
    "Water seeps in, even when it isn't raining. On a typical day, the pumps pull out about thirteen million gallons. "
    "As parts of the power grid fail, and pumps shut down, that water starts to collect. Above ground, traffic lights "
    "go dark. Over the years, plants take root in cracks nobody comes back to seal. The city looked like it ran "
    "itself. Millions of people were keeping it that way."
)
SUBWAY_BRIEF = {
    "content": SUBWAY, "video_format": "youtube_shorts",
    "unique_angle": ("New York's subway could flood on a sunny day, because pumps remove about 13 million gallons "
                     "of water on a typical day"),
    "claim_restrictions": "Say could start flooding. Do not give hours or days until it floods.",
}
AFTER_DARK = "Why New York City Subways Could Flood After Dark"
SUNNY = "Why NYC Subways Could Flood on a Sunny Day"
WHAT_HAPPENS = "What Happens When New York Subways Flood on a Sunny Day?"
VANISHED = "What if humans vanished? NYC's subway could flood on a sunny day"
PLACE_ONLY = "New York City Subway Facts You Should Know"
HONEST_SUBWAY = (SUNNY, WHAT_HAPPENS, VANISHED)

CHENNAI = (
    "Imagine leaving footprints in snow on Marina Beach. A December night in Chennai usually gets down to around 22 "
    "degrees Celsius. In this version, the air gets cold enough for snow. The first flakes vanish on the warm road. "
    "Then they start sticking to car roofs. If the cold holds, even the sand starts turning white. Then the warmth "
    "returns. And your snowman on Marina Beach is just a carrot in the sand."
)
CHENNAI_BRIEF = {"content": CHENNAI, "video_format": "youtube_shorts",
                 "claim_restrictions": "The snow is imaginary. Never suggest it really snowed or is forecast."}
SNOW_FACT = "Snow in Chennai transforming Marina Beach for Christmas"
SNOW_LAST_NIGHT = "It Snowed on Marina Beach Chennai Last Night"
SNOW_WHAT_IF = "What if it actually snowed on Marina Beach?"

QUOTE = "Christmas isn't lonely because I'm alone. It's lonely because you used to be here."
HALF = "It's lonely because you used to be here."
PARAPHRASE = "Do you miss someone who used to be here at Christmas?"
QUOTE_BRIEF = {"content": QUOTE, "exact_quote": QUOTE, "on_screen_text": QUOTE, "video_format": "youtube_shorts"}

# The search phrase that decided run 98, as the keyword research reported it.
NYC_EVIDENCE = {"search_demand": {"validated_keywords": ["new york city"], "grounded_suggestions": ["new york city subway"]}}


def stub_gate(title_scores=None, rejected=(), issues=(), warnings=()):
    """A gate that accepts every title but ``rejected`` and scores the package by its lead title."""

    def evaluate(package, **_kwargs):
        titles = list(dict.fromkeys([package["title"], *package.get("variants", [])]))
        accepted = [{"title": title} for title in titles if title not in rejected]
        lead = accepted[0]["title"] if accepted else ""
        return {
            "passed": bool(accepted) and not issues, "issues": list(issues), "warnings": list(warnings),
            "accepted_candidates": accepted,
            "rejected_candidates": [{"title": title, "issues": [{"code": "setting_contradicts_source"}]}
                                    for title in titles if title in rejected],
            "final_seo_quality": {"title_score": (title_scores or {}).get(lead, 100), "description_score": 100,
                                  "tag_score": 100, "warnings": []},
            "verdict": "GREEN",
        }

    return evaluate


def stub_rules(flagged):
    def issues(text, *, script, brief, kind):
        return ["setting_contradicts_source"] if text in flagged else []

    return issues


def refine(titles, *, script, brief, evidence=None, gate=None, rules="real", available=False, **kwargs):
    package = {"title": titles[0], "variants": list(titles), "description": "A description.",
               "tags": ["a tag", "yt", "shorts"], "hashtags": ["#shorts"]}
    patches = [patch.object(qr.gemini_client, "is_available", return_value=available),
               patch.object(qr.gemini_client, "provider_health", return_value={}),
               patch.object(qr, "evaluate_package_quality", side_effect=gate or stub_gate())]
    if rules != "real":
        patches.append(patch.object(qr, "_fidelity_issues", rules))
    for item in patches:
        item.start()
    try:
        return refine_package(package, script=script, brief=brief, language="english", region="global",
                              evidence=evidence or {}, competitors=[], **kwargs)
    finally:
        for item in reversed(patches):
            item.stop()


class SubwayRankingTests(unittest.TestCase):
    """Run 98: every title scores 100, so only the order of the ranking keys decides."""

    RULES = staticmethod(stub_rules({AFTER_DARK}))

    def test_the_title_that_contradicts_the_script_never_leads(self):
        # The live order, and every other order the writer could have returned.
        for order in itertools.permutations([AFTER_DARK, SUNNY, WHAT_HAPPENS, VANISHED]):
            with self.subTest(order=order):
                refined, _ = refine(list(order), script=SUBWAY, brief=SUBWAY_BRIEF, evidence=NYC_EVIDENCE,
                                    rules=self.RULES)
                self.assertEqual(refined["title"], VANISHED)
                self.assertEqual(refined["variants"][-1], AFTER_DARK)

    def test_a_search_phrase_never_decides_a_shorts_lead(self):
        # "After Dark" carries all three words of "new york city"; with the phrase
        # in the evidence or without it, the lead is the same accurate title.
        orders = []
        for evidence in (NYC_EVIDENCE, {}, {"search_demand": {"validated_keywords": ["subways could flood after dark"]}}):
            refined, _ = refine([AFTER_DARK, SUNNY, WHAT_HAPPENS], script=SUBWAY, brief=SUBWAY_BRIEF,
                                evidence=evidence, rules=self.RULES)
            orders.append(refined["variants"])
            self.assertIn(refined["title"], HONEST_SUBWAY)
        self.assertEqual(orders[0], orders[1])
        self.assertEqual(orders[0], orders[2])

    def test_a_higher_score_does_not_buy_back_a_source_rule(self):
        # The old gate scored a title up for holding the main search phrase:
        # here the contradicting title scores 100 and the accurate ones 72.
        gate = stub_gate({AFTER_DARK: 100, SUNNY: 72, WHAT_HAPPENS: 72, VANISHED: 72})
        refined, _ = refine([AFTER_DARK, SUNNY, WHAT_HAPPENS, VANISHED], script=SUBWAY, brief=SUBWAY_BRIEF,
                            evidence=NYC_EVIDENCE, gate=gate, rules=self.RULES)
        self.assertEqual(refined["title"], VANISHED)
        self.assertNotEqual(refined["variants"][0], AFTER_DARK)

    def test_a_title_the_gate_rejects_ranks_below_one_it_accepts_whatever_the_rules_say(self):
        # The model review can reject what the rules miss ("...Shut Down by Hackers").
        hackers = "New York Subway Pumps Were Shut Down by Hackers"
        refined, _ = refine([hackers, SUNNY], script=SUBWAY, brief=SUBWAY_BRIEF, gate=stub_gate(rejected={hackers}),
                            rules=stub_rules(set()))
        self.assertEqual(refined["title"], SUNNY)

    def test_the_premise_outranks_the_place_name(self):
        # No rule flags either title and both score 100: the one that keeps
        # "humans vanished" and "sunny day" leads the one that keeps "New York City".
        for order in ([PLACE_ONLY, VANISHED], [VANISHED, PLACE_ONLY]):
            with self.subTest(order=order):
                refined, _ = refine(order, script=SUBWAY, brief=SUBWAY_BRIEF, evidence=NYC_EVIDENCE,
                                    rules=stub_rules(set()))
                self.assertEqual(refined["title"], VANISHED)

    def test_the_angle_counts_without_a_creator_angle_too(self):
        brief = {key: value for key, value in SUBWAY_BRIEF.items() if key != "unique_angle"}
        refined, _ = refine([PLACE_ONLY, SUNNY], script=SUBWAY, brief=brief, rules=stub_rules(set()))
        self.assertEqual(refined["title"], SUNNY)  # the script's first sentence says "sunny day"

    def test_the_alternatives_follow_the_angle_too(self):
        # Package B is the next most accurate title, whatever order the writer used.
        for order in itertools.permutations([AFTER_DARK, SUNNY, VANISHED, PLACE_ONLY]):
            with self.subTest(order=order):
                refined, _ = refine(list(order), script=SUBWAY, brief=SUBWAY_BRIEF, rules=self.RULES)
                self.assertEqual(refined["variants"], [VANISHED, SUNNY, PLACE_ONLY, AFTER_DARK])

    def test_the_order_is_the_same_every_time(self):
        runs = [refine([AFTER_DARK, SUNNY, WHAT_HAPPENS, VANISHED], script=SUBWAY, brief=SUBWAY_BRIEF,
                       evidence=NYC_EVIDENCE, rules=self.RULES)[0] for _ in range(3)]
        self.assertEqual(runs[0], runs[1])
        self.assertEqual(runs[1], runs[2])

    @unittest.skipIf(real_fidelity_issues is None, "source_fidelity is not importable")
    def test_the_real_source_rules_put_an_accurate_title_first(self):
        self.assertTrue(real_fidelity_issues(AFTER_DARK, script=SUBWAY, brief=SUBWAY_BRIEF, kind="title"))
        for title in (SUNNY, VANISHED):
            self.assertEqual(real_fidelity_issues(title, script=SUBWAY, brief=SUBWAY_BRIEF, kind="title"), [])
        for evidence in (NYC_EVIDENCE, {}):
            refined, _ = refine([AFTER_DARK, SUNNY, WHAT_HAPPENS, VANISHED], script=SUBWAY, brief=SUBWAY_BRIEF,
                                evidence=evidence)
            self.assertEqual(refined["title"], VANISHED)
            self.assertEqual(refined["variants"][-1], AFTER_DARK)


class ChennaiRankingTests(unittest.TestCase):
    """Run 96: the snow is imaginary, and the title that said so lost to one that stated it."""

    EVIDENCE = {"search_demand": {"validated_keywords": ["snow in chennai"]}}

    def test_the_what_if_title_leads_the_title_that_states_the_snow_as_fact(self):
        rules = stub_rules({SNOW_FACT, SNOW_LAST_NIGHT})
        # The fact title held the whole search phrase and the higher score.
        gate = stub_gate({SNOW_FACT: 100, SNOW_LAST_NIGHT: 100, SNOW_WHAT_IF: 72})
        for evidence in (self.EVIDENCE, {}):
            for order in itertools.permutations([SNOW_FACT, SNOW_LAST_NIGHT, SNOW_WHAT_IF]):
                with self.subTest(order=order, evidence=bool(evidence)):
                    refined, _ = refine(list(order), script=CHENNAI, brief=CHENNAI_BRIEF, evidence=evidence,
                                        gate=gate, rules=rules)
                    self.assertEqual(refined["title"], SNOW_WHAT_IF)
                    self.assertEqual(refined["variants"][0], SNOW_WHAT_IF)

    @unittest.skipIf(real_fidelity_issues is None, "source_fidelity is not importable")
    def test_the_real_source_rules_agree(self):
        gate = stub_gate({SNOW_FACT: 100, SNOW_WHAT_IF: 72})
        refined, _ = refine([SNOW_FACT, SNOW_LAST_NIGHT, SNOW_WHAT_IF], script=CHENNAI, brief=CHENNAI_BRIEF,
                            evidence=self.EVIDENCE, gate=gate)
        self.assertEqual(refined["title"], SNOW_WHAT_IF)


class LongVideoRankingTests(unittest.TestCase):
    """A long video keeps the search-phrase tie-break, as the last key only."""

    SCRIPT = ("Cold brew coffee at home: coarse grounds steep in a mason jar of cold water for 12 to 18 hours, "
              "then strain through a paper filter for a smooth, less bitter cup.")
    BRIEF = {"content": SCRIPT, "video_format": "tutorial"}
    EVIDENCE = {"search_demand": {"validated_keywords": ["cold brew coffee at home"]}}
    WITH_PHRASE = "Cold brew coffee at home in a mason jar"
    # The same words of the script in another order, so only the phrase differs.
    WITHOUT_PHRASE = "Cold brew coffee in a mason jar at home"

    def test_a_search_phrase_breaks_a_tie_between_level_titles(self):
        for order in ([self.WITHOUT_PHRASE, self.WITH_PHRASE], [self.WITH_PHRASE, self.WITHOUT_PHRASE]):
            with self.subTest(order=order):
                refined, _ = refine(order, script=self.SCRIPT, brief=self.BRIEF, evidence=self.EVIDENCE,
                                    rules=stub_rules(set()))
                self.assertEqual(refined["title"], self.WITH_PHRASE)

    def test_but_never_against_a_source_rule(self):
        refined, _ = refine([self.WITH_PHRASE, self.WITHOUT_PHRASE], script=self.SCRIPT, brief=self.BRIEF,
                            evidence=self.EVIDENCE, rules=stub_rules({self.WITH_PHRASE}))
        self.assertEqual(refined["title"], self.WITHOUT_PHRASE)

    def test_nor_against_the_words_of_the_script(self):
        # "steeped" is the script's word; one more of them outranks the phrase.
        closer = "Mason jar cold brew: coffee steeped at home"
        refined, _ = refine([self.WITH_PHRASE, closer], script=self.SCRIPT, brief=self.BRIEF,
                            evidence=self.EVIDENCE, rules=stub_rules(set()))
        self.assertEqual(refined["title"], closer)


class QuoteRankingTests(unittest.TestCase):
    """Run 97: the whole quote is 82 characters and fits a title; its second half led instead."""

    def fit(self, scores):
        return patch.object(qr, "short_title_fit", side_effect=lambda title, *_: scores.get(title, 50))

    def test_whole_and_part_are_told_apart(self):
        self.assertEqual(len(QUOTE), 82)
        self.assertTrue(is_whole_quote_title(QUOTE, QUOTE))
        self.assertTrue(is_whole_quote_title(QUOTE + " 🎄 #shorts", QUOTE))
        self.assertTrue(is_whole_quote_title(QUOTE.replace("'", "’"), QUOTE))
        self.assertFalse(is_whole_quote_title(HALF, QUOTE))
        self.assertTrue(is_part_of_quote(HALF, QUOTE))
        self.assertTrue(is_part_of_quote("Christmas isn't lonely because I'm alone", QUOTE))
        self.assertFalse(is_part_of_quote(QUOTE, QUOTE))
        self.assertFalse(is_part_of_quote(PARAPHRASE, QUOTE))
        long_quote = "word " * 30
        self.assertFalse(is_whole_quote_title(long_quote, long_quote))  # over YouTube's 100 characters

    def test_the_whole_quote_outranks_its_half_even_when_the_half_scores_higher(self):
        # The score that ranked run 97 gave the 40-character half more points
        # than the 82-character quote for its length alone.
        with self.fit({HALF: 100, QUOTE: 80}):
            for order in ([HALF, QUOTE], [QUOTE, HALF], [HALF, PARAPHRASE, QUOTE]):
                with self.subTest(order=order):
                    refined, _ = refine(order, script=QUOTE, brief=QUOTE_BRIEF, rules=stub_rules(set()))
                    self.assertEqual(refined["title"], QUOTE)
                    self.assertLess(refined["variants"].index(QUOTE), refined["variants"].index(HALF))

    def test_the_whole_quote_leads_a_paraphrase_that_fits_better_and_the_half_goes_last(self):
        # Round 2 follow-up (owner's rule: the exact quote is the title). A paraphrase with a higher
        # fit used to lead ([PARAPHRASE, QUOTE, HALF]); the whole quote now leads whenever it fits a
        # title and the gate accepts it. The paraphrase stays as a variant.
        with self.fit({PARAPHRASE: 100, HALF: 95, QUOTE: 80}):
            refined, _ = refine([HALF, QUOTE, PARAPHRASE], script=QUOTE, brief=QUOTE_BRIEF, rules=stub_rules(set()))
        self.assertEqual(refined["variants"], [QUOTE, PARAPHRASE, HALF])

    def test_a_whole_quote_that_is_not_on_offer_is_added_and_leads(self):
        # Round 2 follow-up: the half used to lead here. The quote the writer left out is now added,
        # word for word, and judged by the gate like any other title.
        with self.fit({PARAPHRASE: 70, HALF: 95, QUOTE: 80}):
            refined, trace = refine([PARAPHRASE, HALF], script=QUOTE, brief=QUOTE_BRIEF, rules=stub_rules(set()))
            self.assertEqual(refined["title"], QUOTE)
            self.assertTrue(trace["whole_quote_added"])
            # When the gate refuses it, nothing is added and the half leads as before.
            refined, trace = refine([PARAPHRASE, HALF], script=QUOTE, brief=QUOTE_BRIEF, rules=stub_rules(set()),
                                    gate=stub_gate(rejected={QUOTE}))
        self.assertEqual(refined["title"], HALF)
        self.assertNotIn(QUOTE, refined["variants"])
        self.assertNotIn("whole_quote_added", trace)

    def test_a_whole_quote_the_gate_rejected_does_not_demote_its_half(self):
        with self.fit({HALF: 95, QUOTE: 80}):
            refined, _ = refine([QUOTE, HALF], script=QUOTE, brief=QUOTE_BRIEF, gate=stub_gate(rejected={QUOTE}),
                                rules=stub_rules(set()))
        self.assertEqual(refined["title"], HALF)

    def test_a_quote_too_long_for_a_title_leaves_its_punchline_in_front(self):
        long_quote = ("Christmas isn't lonely because I'm alone in this small quiet apartment at the end of the year. "
                      "It's lonely because you used to be here.")
        self.assertGreater(len(long_quote), 100)
        brief = {**QUOTE_BRIEF, "content": long_quote, "exact_quote": long_quote, "on_screen_text": long_quote}
        with self.fit({HALF: 95, long_quote: 60}):
            refined, _ = refine([long_quote, HALF], script=long_quote, brief=brief, rules=stub_rules(set()))
        self.assertEqual(refined["title"], HALF)

    def test_a_search_phrase_plays_no_part_in_a_quote_shorts_order(self):
        evidence = {"search_demand": {"validated_keywords": ["lonely because you used to be here"]}}
        with self.fit({HALF: 80, QUOTE: 80}):
            with_phrase, _ = refine([HALF, QUOTE], script=QUOTE, brief=QUOTE_BRIEF, evidence=evidence,
                                    rules=stub_rules(set()))
            without, _ = refine([HALF, QUOTE], script=QUOTE, brief=QUOTE_BRIEF, rules=stub_rules(set()))
        self.assertEqual(with_phrase["variants"], without["variants"])
        self.assertEqual(with_phrase["title"], QUOTE)

    def test_the_real_gate_lets_the_whole_quote_lead(self):
        package = {"title": HALF, "variants": [HALF, QUOTE, PARAPHRASE],
                   "description": f"“{QUOTE}”\n\nWho is missing from your table this year?",
                   "tags": ["christmas quotes", "lonely christmas", "yt", "shorts"], "hashtags": ["#shorts", "#quotes"]}
        with patch.object(qr.gemini_client, "is_available", return_value=False):
            refined, _ = refine_package(package, script=QUOTE, brief=QUOTE_BRIEF, language="english", region="global",
                                        evidence={}, competitors=[])
        self.assertEqual(refined["title"], QUOTE)
        self.assertLess(refined["variants"].index(QUOTE), refined["variants"].index(HALF))


class MissingRulesTests(unittest.TestCase):
    """The source rules are another package's module: refinement works without it and when it fails."""

    def test_without_the_rules_module_the_gate_and_the_angle_still_decide(self):
        refined, _ = refine([AFTER_DARK, SUNNY, VANISHED], script=SUBWAY, brief=SUBWAY_BRIEF, evidence=NYC_EVIDENCE,
                            gate=stub_gate(rejected={AFTER_DARK}), rules=None)
        self.assertEqual(refined["title"], VANISHED)

    def test_a_rule_that_raises_flags_nothing_and_breaks_nothing(self):
        def broken(*_args, **_kwargs):
            raise RuntimeError("rules failed")

        refined, _ = refine([PLACE_ONLY, VANISHED], script=SUBWAY, brief=SUBWAY_BRIEF, rules=broken)
        self.assertEqual(refined["title"], VANISHED)

    def test_an_empty_or_missing_brief_does_not_crash(self):
        for brief in ({}, None):
            with self.subTest(brief=brief):
                refined, trace = refine(["A plain title about cold brew coffee"], script="Cold brew coffee at home.",
                                        brief=brief, rules=stub_rules(set()))
                self.assertEqual(refined["title"], "A plain title about cold brew coffee")
                self.assertFalse(trace["attempted"])


class QualityTargetTests(unittest.TestCase):
    """The 90-point target: what it may turn YELLOW, and what it may never turn GREEN."""

    @staticmethod
    def gate(title=95.0, description=95.0, tag=95.0, verdict="GREEN", warnings=(), quality_warnings=()):
        return {"verdict": verdict, "warnings": list(warnings),
                "final_seo_quality": {"title_score": title, "description_score": description, "tag_score": tag,
                                      "verdict": verdict, "warnings": list(quality_warnings)}}

    def test_an_accurate_shorts_title_in_its_own_words_is_not_a_shortfall(self):
        # Run 91: "What if the Moon disappeared tonight?" scored 72 for lacking
        # the search phrase and its package turned YELLOW.
        result = enforce_quality_target(self.gate(title=72.0), short_form=True)
        self.assertTrue(result["quality_target"]["met"])
        self.assertEqual(result["verdict"], "GREEN")
        self.assertEqual(result["final_seo_quality"]["title_score"], 72.0)  # still reported
        self.assertIn("title_score", result["quality_target"]["not_counted"])
        self.assertNotIn("quality_target_not_met", [item["code"] for item in result["warnings"]])
        self.assertEqual(target_fields(short_form=True), ("description_score",))

    def test_a_shorts_description_is_still_targeted(self):
        result = enforce_quality_target(self.gate(description=70.0), short_form=True)
        self.assertEqual(result["verdict"], "YELLOW")
        self.assertEqual(result["quality_target"]["shortfalls"], ["description_score"])

    def test_a_long_video_keeps_all_three_targets(self):
        self.assertEqual(target_fields(), ("title_score", "description_score", "tag_score"))
        result = enforce_quality_target(self.gate(title=72.0))
        self.assertEqual(result["verdict"], "YELLOW")
        self.assertEqual(result["quality_target"]["shortfalls"], ["title_score"])

    def test_unverified_meaning_is_never_green(self):
        for code in sorted(NEVER_GREEN_WARNINGS):
            warning = {"code": code, "field": "package", "severity": "warning", "message": "not verified"}
            for short_form in (True, False):
                # Whatever wrote GREEN before this point, perfect scores included.
                for gate in (self.gate(warnings=[warning]), self.gate(quality_warnings=[warning])):
                    with self.subTest(code=code, short_form=short_form):
                        result = enforce_quality_target(gate, short_form=short_form)
                        self.assertEqual(result["verdict"], "YELLOW")
                        self.assertEqual(result["final_seo_quality"]["verdict"], "YELLOW")
                        self.assertEqual(result["quality_target"]["limited_by"], [code])
                        self.assertTrue(result["quality_target"]["met"])  # the scores were met; it is still not GREEN
                        self.assertEqual(gate["verdict"], "GREEN")  # the input is not changed

    def test_a_warning_the_gate_marks_limiting_holds_too(self):
        marked = {"code": "some_future_limit", "severity": "warning", "limiting": True}
        self.assertEqual(enforce_quality_target(self.gate(warnings=[marked]), short_form=True)["verdict"], "YELLOW")
        advisory = {"code": "optional_emoji", "severity": "info"}
        self.assertEqual(enforce_quality_target(self.gate(warnings=[advisory]), short_form=True)["verdict"], "GREEN")

    def test_a_limited_or_red_verdict_is_never_raised(self):
        warning = {"code": "claims_not_verified", "severity": "warning"}
        for verdict in ("YELLOW", "RED"):
            with self.subTest(verdict=verdict):
                result = enforce_quality_target(self.gate(verdict=verdict, warnings=[warning]), short_form=True)
                self.assertEqual(result["verdict"], verdict)


class RepairRequestTests(unittest.TestCase):
    """The one repair request: what it tells the writer, and whose instructions it is written under."""

    def repair(self, titles, *, script, brief, gate, **kwargs):
        with patch.object(qr, "generate_one", return_value=None) as generate:
            _, trace = refine(titles, script=script, brief=brief, gate=gate, rules=stub_rules(set()), available=True,
                              **kwargs)
        return generate, trace

    def feedback(self, generate):
        return " ".join(item["message"] for item in generate.call_args.kwargs["repair_feedback"])

    def test_the_request_states_the_source_rules_and_makes_no_reach_claim(self):
        low_description = stub_gate()
        def gate(package, **kwargs):
            result = low_description(package, **kwargs)
            result["final_seo_quality"]["description_score"] = 60
            return result

        generate, trace = self.repair([SUNNY, WHAT_HAPPENS, VANISHED], script=SUBWAY, brief=SUBWAY_BRIEF, gate=gate)
        generate.assert_called_once()
        text = self.feedback(generate)
        self.assertIn("Never add a time of day, weather, place, number, cause or outcome the script does not state", text)
        self.assertIn("imagined or conditional", text)
        self.assertIn("never state it as something that happened", text)
        for claim in ("CTR", "click-through", "rewards", "algorithm", "viral", "quote-copy"):
            self.assertNotIn(claim.casefold(), text.casefold())
        self.assertEqual(trace["repair_reasons"], ["below_target"])

    def test_a_shorts_title_score_alone_does_not_cost_a_request(self):
        generate, trace = self.repair([SUNNY, WHAT_HAPPENS, VANISHED], script=SUBWAY, brief=SUBWAY_BRIEF,
                                      gate=stub_gate({SUNNY: 72, WHAT_HAPPENS: 72, VANISHED: 72}))
        generate.assert_not_called()
        self.assertFalse(trace["attempted"])

    def test_copy_rejected_against_the_script_gets_the_repair(self):
        issue = {"code": "hypothetical_stated_as_fact", "field": "description", "severity": "error", "message": "x"}
        generate, trace = self.repair([SNOW_WHAT_IF, "Imagine snow on Marina Beach this Christmas",
                                       "What if it snowed in Chennai? Marina Beach turns white"],
                                      script=CHENNAI, brief=CHENNAI_BRIEF, gate=stub_gate(issues=[issue]))
        generate.assert_called_once()
        self.assertEqual(trace["repair_reasons"], ["source_fidelity"])
        text = self.feedback(generate)
        self.assertIn("hypothetical stated as fact", text)
        self.assertEqual(text.count("Never add a time of day"), 1)

    def test_too_few_titles_asks_for_alternatives_under_the_same_rules(self):
        generate, _ = self.repair([QUOTE], script=QUOTE, brief=QUOTE_BRIEF, gate=self.few(stub_gate()))
        text = self.feedback(generate)
        self.assertIn("Only 1 distinct title(s) passed", text)
        self.assertIn("the whole quote when it fits 100 characters", text)
        self.assertIn("state as fact something the source only imagines", text)
        self.assertIn("Never add a time of day", text)

    @staticmethod
    def few(base):
        def gate(package, **kwargs):
            result = base(package, **kwargs)
            result["warnings"].append({"code": "fewer_legitimate_alternatives", "severity": "warning"})
            return result

        return gate

    def repaired_with(self, description_score, *, gate_before):
        """One repair that returns VANISHED with a description scoring ``description_score``."""
        repaired = {"title": VANISHED, "variants": [VANISHED], "description": "REPAIRED", "tags": [], "hashtags": []}

        def gate(package, **kwargs):
            result = gate_before(package, **kwargs)
            if package["description"] == "REPAIRED":
                result = stub_gate()(package, **kwargs)
                result["final_seo_quality"]["description_score"] = description_score
            return result

        with patch.object(qr, "generate_one", return_value=dict(repaired)):
            return refine([SUNNY], script=SUBWAY, brief=SUBWAY_BRIEF, gate=gate, rules=stub_rules(set()),
                          available=True)

    def test_a_title_closer_to_the_angle_is_not_bought_with_a_weaker_description(self):
        refined, trace = self.repaired_with(70, gate_before=self.few(stub_gate()))
        self.assertTrue(trace["attempted"])
        # The repair's title is kept as an alternative and leads on its angle;
        # its description, which scored under the target, is not taken.
        self.assertEqual(refined["description"], "A description.")
        self.assertEqual(refined["variants"], [VANISHED, SUNNY])
        self.assertEqual(trace["alternatives_added"], 1)
        # The same repair with a description that holds the target is taken.
        refined, trace = self.repaired_with(95, gate_before=self.few(stub_gate()))
        self.assertEqual((refined["title"], refined["description"]), (VANISHED, "REPAIRED"))
        self.assertTrue(trace["accepted"])

    def test_a_repair_that_makes_a_rejected_package_pass_is_taken_whatever_its_score(self):
        issue = {"code": "hypothetical_stated_as_fact", "field": "description", "severity": "error", "message": "x"}
        refined, trace = self.repaired_with(70, gate_before=stub_gate(issues=[issue]))
        self.assertEqual(refined["description"], "REPAIRED")
        self.assertTrue(trace["accepted"])

    def test_the_repair_is_written_under_the_writers_brief_category_and_audience(self):
        writer_brief = {**SUBWAY_BRIEF, "seo_research_targets": ["subway flooding"], "search_demand_phrases": ["nyc subway"]}
        generate, _ = self.repair([SUNNY], script=SUBWAY, brief=SUBWAY_BRIEF, gate=self.few(stub_gate()),
                                  generation_brief=writer_brief, category="education", audience_type="curious adults")
        sent = generate.call_args.kwargs
        self.assertEqual(sent["creator_brief"], writer_brief)
        self.assertEqual(sent["category"], "education")
        self.assertEqual(sent["audience_type"], "curious adults")

    def test_without_them_it_falls_back_to_what_it_knows(self):
        generate, _ = self.repair([SUNNY], script=SUBWAY, brief=SUBWAY_BRIEF, gate=self.few(stub_gate()))
        sent = generate.call_args.kwargs
        self.assertEqual(sent["creator_brief"], SUBWAY_BRIEF)
        self.assertIsNone(sent["category"])  # the caller should pass the run's category
        self.assertEqual(sent["audience_type"], "general")
        generate, _ = self.repair([QUOTE], script=QUOTE, brief=QUOTE_BRIEF, gate=self.few(stub_gate()),
                                  generation_brief={}, category="", audience_type="")
        sent = generate.call_args.kwargs
        self.assertEqual((sent["creator_brief"], sent["category"], sent["audience_type"]),
                         (QUOTE_BRIEF, "quotes", "general"))
