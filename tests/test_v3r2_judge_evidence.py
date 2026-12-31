"""Round 2: what counts as quoted evidence, and who decides that copy makes a claim (REVIEW1 1, 2, 22, 24)."""

from __future__ import annotations

import json
import unittest
import pytest
from unittest.mock import patch

from win_engine.llm import fidelity_judge
from win_engine.llm.fidelity_judge import normalise, rejected_texts, review_package_fidelity, span_in_source

JUDGE = "win_engine.llm.fidelity_judge.gemini_client"
SUBWAY = (
    "If every human vanished, New York's subway could start flooding on a perfectly sunny day. Look at the tracks. "
    "Water seeps in, even when it isn't raining. On a typical day, the pumps pull out about thirteen million gallons. "
    "As parts of the power grid fail, and pumps shut down, that water starts to collect. Above ground, traffic lights "
    "go dark. Over the years, plants take root in cracks nobody comes back to seal. The city looked like it ran "
    "itself. Millions of people were keeping it that way."
)

# These tests are about the review itself, so the conftest's stand-in reviewer is off.
pytestmark = pytest.mark.real_fidelity_review
ANGLE = "New York's subway could flood on a sunny day, because pumps remove about 13 million gallons of water on a typical day"
SOURCE = [SUBWAY, ANGLE]
HACKERS = "New York Subway Pumps Were Shut Down by Hackers"


def answer(n, verdict, *, span="", reason="because", **extra):
    return {"n": n, "claim": "the claim", "source_span": span, "reason": reason, "verdict": verdict, **extra}


def review(*answers, titles=(), description="", thumbnails=(), script=SUBWAY, brief=None):
    raw = json.dumps({"source_frame": "real", "items": list(answers), "video_about": "", "tags": [], "hashtags": []})
    diagnostic = {"status": "gemini_success", "attempts": 1, "retries": 0, "retry_reasons": [],
                  "failure_category": None, "model": "gemini-test", "purpose": "fidelity_review"}
    brief = {"unique_angle": ANGLE} if brief is None else brief
    with patch(f"{JUDGE}.is_available", return_value=True), patch(f"{JUDGE}.generate", return_value=raw), \
            patch(f"{JUDGE}.last_generation_diagnostic", return_value=dict(diagnostic)):
        return review_package_fidelity(script=script, creator_brief=brief, titles=list(titles),
                                       description=description, thumbnail_texts=list(thumbnails), language="english")


class SpanRuleTests(unittest.TestCase):
    def test_spans_that_prove_nothing_are_not_evidence(self):
        # Every one of these was accepted before (REVIEW1 finding 1).
        for span in ("the pumps", "that way", "thirteen million", "13 million", "the pumps ... shut down",
                     "a ... a ... a ... a ... a ... a", "flooding ... raining ... dark",
                     "isn't raining ... subway could start flooding", "it ran", "of the", "on a"):
            with self.subTest(span=span):
                self.assertFalse(span_in_source(span, SOURCE))

    def test_three_consecutive_source_words_with_a_content_word_are_evidence(self):
        for span in ("pumps shut down", "water starts to collect", "even when it isn't raining",
                     "the pumps pull out about thirteen million gallons", "about 13 million gallons of water",
                     "Above ground, traffic lights go dark.", "keeping it that way"):
            with self.subTest(span=span):
                self.assertTrue(span_in_source(span, SOURCE))

    def test_three_function_words_are_not_evidence(self):
        source = ["It is what it is and that was that. Nobody was there for him at all."]
        for span in ("it is what it is", "and that was that", "was there for him", "for him at all"):
            with self.subTest(span=span):
                self.assertFalse(span_in_source(span, source))
        self.assertTrue(span_in_source("Nobody was there for him", source))

    def test_a_number_counts_as_content_but_never_alone(self):
        source = ["By night thirty-three, there are more than eight billion. That is everyone on Earth."]
        self.assertTrue(span_in_source("more than eight billion", source))
        self.assertTrue(span_in_source("there are more than 8 billion", source))
        self.assertFalse(span_in_source("eight billion", source))
        self.assertFalse(span_in_source("8,000,000,000", source))
        self.assertFalse(span_in_source("more than eighty billion", source))

    def test_the_words_must_be_in_the_sources_order_and_unbroken(self):
        for span in ("flooding start could subway", "pumps down shut", "Water seeps in the pumps pull out",
                     "Look at the tracks, on a typical day", "sunny day perfectly on a"):
            with self.subTest(span=span):
                self.assertFalse(span_in_source(span, SOURCE))
        # Unbroken across a sentence end is still consecutive.
        self.assertTrue(span_in_source("Look at the tracks. Water seeps in", SOURCE))

    def test_a_quote_that_is_right_except_at_its_end_is_not_found(self):
        # How a careless model "quotes" a claim the source does not make.
        for span in ("New York's subway could start flooding after dark", "and pumps shut down by hackers",
                     "the pumps pull out about ninety million gallons", "The subway pumps pull out about thirteen million gallons",
                     "pots of water seeps in, even when it isn't raining"):
            with self.subTest(span=span):
                self.assertFalse(span_in_source(span, SOURCE))

    def test_a_span_stays_inside_one_source_field(self):
        fields = ["Millions of people were keeping it that way.", "New York's subway could flood on a sunny day"]
        self.assertTrue(span_in_source("were keeping it that way", fields))
        self.assertFalse(span_in_source("keeping it that way New York's subway", fields))
        self.assertFalse(span_in_source("that way New York's subway could flood", fields))

    def test_a_whole_short_source_text_is_the_one_shorter_span_allowed(self):
        self.assertTrue(span_in_source("Keep going.", ["Keep going."]))
        self.assertTrue(span_in_source("keep going", ["KEEP GOING!"]))
        self.assertFalse(span_in_source("Keep going", ["Keep going until it is done."]))
        self.assertFalse(span_in_source("It is", ["It is."]))        # still needs a word that says something

    def test_odd_input_is_never_evidence_and_never_raises(self):
        for span in (None, "", "   ", "...", "…", 7, [], "\u200b\u200b\u200b", "= = =", "?!"):
            with self.subTest(span=span):
                self.assertFalse(span_in_source(span, SOURCE))
        self.assertFalse(span_in_source("pumps shut down", []))
        self.assertFalse(span_in_source("pumps shut down", ["", None, 5]))


PHONE = ("This phone costs 15,000 rupees. The battery is 5000 mAh and lasts about two days. The camera is poor in low "
         "light. Charging takes 70 minutes with the 33 watt charger in the box. For the price, the screen is the best part.")


class SeveralSentencesTests(unittest.TestCase):
    """A quote of two or more of the source's sentences, in its order, is evidence (lead's decision after the
    evaluation: this one shape cost gemini-3.5-flash-lite two of its three held-out false rejections)."""

    recovered = {
        "This ₹15,000 phone has a poor low light camera": "This phone costs 15,000 rupees. The camera is poor in low light.",
        "The 15k phone whose screen is the best part":
            "This phone costs 15,000 rupees. For the price, the screen is the best part.",
    }

    def test_the_two_held_out_titles_this_cost_are_accepted_with_their_real_quotes(self):
        for title, quote in self.recovered.items():
            with self.subTest(title=title):
                self.assertTrue(span_in_source(quote, [PHONE]))
                result = review(answer(1, "supported", span=quote), titles=[title], script=PHONE, brief={})
                item = result["items"][0]
                self.assertEqual((item["verdict"], item["span_verified"]), ("supported", True))
                self.assertEqual(rejected_texts(result, "title"), set())

    def test_whole_pieces_in_the_sources_order_count_with_or_without_a_gap(self):
        for span in ("Look at the tracks. Water seeps in, even when it isn't raining.",       # neighbours
                     "Look at the tracks. Above ground, traffic lights go dark.",             # a gap between them
                     "Look at the tracks! Above ground, traffic lights go dark?",             # the quote's own marks
                     "\"Look at the tracks.\" Water seeps in"):                               # and the next one's opening
            with self.subTest(span=span):
                self.assertTrue(span_in_source(span, SOURCE))
        # REVIEW3 M2: with a gap between them, every piece must be a whole sentence of the source.
        for span in ("Water seeps in! The pumps pull out about 13 million gallons? That water starts to collect.",
                     "Look at the tracks.  On a typical day"):
            with self.subTest(span=span):
                self.assertFalse(span_in_source(span, SOURCE))

    def test_the_attacks_of_review_1_still_fail(self):
        for span in ("the pumps", "the pumps ... shut down", "a ... a ... a ... a ... a ... a", "thirteen million",
                     "flooding ... raining ... dark", "isn't raining ... subway could start flooding", "that way",
                     "Water seeps in… pumps shut down", "Look at the tracks.. Above ground, traffic lights go dark"):
            with self.subTest(span=span):
                self.assertFalse(span_in_source(span, SOURCE))
                result = review(answer(1, "supported", span=span), titles=[HACKERS])
                self.assertEqual(rejected_texts(result, "title"), {HACKERS})

    def test_pieces_out_of_order_do_not_count(self):
        for span in ("Water seeps in, even when it isn't raining. Look at the tracks.",
                     "The camera is poor in low light. This phone costs 15,000 rupees.",
                     "Look at the tracks. Look at the tracks."):                      # the script says it once
            with self.subTest(span=span):
                self.assertFalse(span_in_source(span, [SUBWAY, PHONE]))

    def test_pieces_from_two_source_fields_do_not_count(self):
        span = "Millions of people were keeping it that way. New York's subway could flood on a sunny day"
        self.assertTrue(span_in_source("Millions of people were keeping it that way.", SOURCE))
        self.assertTrue(span_in_source("New York's subway could flood on a sunny day", SOURCE))
        self.assertFalse(span_in_source(span, SOURCE))
        self.assertFalse(span_in_source("This phone costs 15,000 rupees. Look at the tracks.", [PHONE, SUBWAY]))

    def test_every_piece_must_be_a_real_run_of_three_words_that_says_something(self):
        for span in ("Look at the tracks. Pumps fail.",                               # two words
                     "The pumps. Shut down. By hackers.",
                     "This phone costs 15,000 rupees. Poor camera.",
                     "This phone costs 15,000 rupees. It is what it is.",             # not in the source
                     "This phone costs 10,000 rupees. The camera is poor in low light.",      # a changed number
                     "This phone costs 15,000 rupees. The camera is excellent in low light.",  # a changed word
                     "New York's subway could start flooding. After dark it floods.",
                     "Look at the tracks. That was that for it."):
            with self.subTest(span=span):
                self.assertFalse(span_in_source(span, [SUBWAY, PHONE]))

    def test_pieces_with_no_sentence_punctuation_between_them_are_not_joined(self):
        for span in ("This phone costs 15,000 rupees The camera is poor in low light",
                     "This phone costs 15,000 rupees, the camera is poor in low light",
                     "This phone costs 15,000 rupees - the camera is poor in low light",
                     "This phone costs 15,000 rupees ... The camera is poor in low light."):
            with self.subTest(span=span):
                self.assertFalse(span_in_source(span, [PHONE]))

    def test_a_number_with_a_point_or_a_colon_is_not_a_sentence_end(self):
        source = ["It hit an iceberg at 11:40 at night. Light takes 4.2 years. Everest is 8,849 metres tall."]
        self.assertTrue(span_in_source("It hit an iceberg at 11:40 at night. Everest is 8,849 metres tall.", source))
        self.assertTrue(span_in_source("Light takes 4.2 years. Everest is 8,849 metres tall.", source))
        self.assertFalse(span_in_source("Light takes 4. 2 years in all", source))

    def test_a_careless_model_cannot_use_the_rule_to_add_a_claim(self):
        quote = "As parts of the power grid fail, and pumps shut down. Hackers shut the pumps down."
        result = review(answer(1, "supported", span=quote), titles=[HACKERS])
        self.assertEqual(result["items"][0]["verdict"], "unsupported")
        self.assertFalse(result["items"][0]["span_verified"])

    def test_copy_made_of_two_of_the_scripts_sentences_is_its_own_evidence(self):
        description = "Look at the tracks. Above ground, traffic lights go dark."
        result = review(answer(1, "supported", span=""), description=description)
        self.assertEqual((result["items"][0]["verdict"], result["items"][0]["span_verified"]), ("supported", True))
        twisted = "Above ground, traffic lights go dark. Hackers did it."
        result = review(answer(1, "supported", span=""), description=twisted)
        self.assertEqual(result["items"][0]["verdict"], "unsupported")


class NumberNormalisationTests(unittest.TestCase):
    def test_numbers_do_not_merge_across_a_sentence_end(self):
        source = ["There were twenty. Five of them left."]
        self.assertEqual(normalise(source[0]), "there were 20 5 of them left")
        self.assertFalse(span_in_source("25 of them left", source))
        self.assertFalse(span_in_source("twenty five of them left", source))
        self.assertTrue(span_in_source("Five of them left", source))

    def test_numbers_do_not_merge_across_other_punctuation_or_a_line_break(self):
        for text in ("twenty, five", "twenty; five", "twenty: five", "twenty? Five", "twenty! Five", "twenty (five)",
                     "twenty\nfive", "twenty / five", "twenty… five", "one hundred. And twenty"):
            with self.subTest(text=text):
                self.assertNotIn("25", normalise(text).split())
                self.assertNotIn("120", normalise(text).split())

    def test_numbers_still_join_across_spaces_and_hyphens(self):
        self.assertEqual(normalise("twenty-five people"), "25 people")
        self.assertEqual(normalise("twenty five people"), "25 people")
        self.assertEqual(normalise("thirty\u2011one hours"), "31 hours")          # non-breaking hyphen
        self.assertEqual(normalise("one hundred and twenty people"), "120 people")
        self.assertEqual(normalise("about thirteen million gallons"), normalise("About 13,000,000 gallons"))
        self.assertEqual(normalise("1.5 million"), "1500000")
        self.assertEqual(normalise("8,849 metres"), "8849 metres")

    def test_invisible_characters_split_nothing(self):
        self.assertEqual(normalise("wa\u200bter se\u200deps in"), "water seeps in")
        self.assertTrue(span_in_source("Water\u200b seeps in, even", SOURCE))
        self.assertTrue(span_in_source("Water seeps in, even", ["Wa\u200bter seeps in, even when it isn't raining."]))


class LocalConcretenessTests(unittest.TestCase):
    """REVIEW1 finding 2: the model's "this asserts nothing" unlocked "supported" with no evidence."""

    def test_the_models_flag_cannot_unlock_supported_without_evidence(self):
        for flag in (False, True, None, "false", 0):
            with self.subTest(flag=flag):
                result = review(answer(1, "supported", span="", concrete_claim=flag), titles=[HACKERS])
                item = result["items"][0]
                self.assertEqual((item["verdict"], item["span_verified"]), ("unsupported", False))
                self.assertIn("could not be confirmed", item["reason"])
                self.assertEqual(rejected_texts(result, "title"), {HACKERS})

    def test_a_weak_span_no_longer_carries_a_wrong_supported(self):
        for span in ("the pumps", "the pumps ... shut down", "a ... a ... a ... a ... a ... a", "thirteen million",
                     "pumps were shut down by hackers"):
            with self.subTest(span=span):
                result = review(answer(1, "supported", span=span), titles=[HACKERS])
                self.assertEqual(rejected_texts(result, "title"), {HACKERS})

    def test_any_content_word_the_source_lacks_makes_copy_a_claim(self):
        for title in ("Hackers did it", "London's Tube could flood on a sunny day", "The pumps failed yesterday",
                      "This one will stay with you", "Trapped in the subway"):
            with self.subTest(title=title):
                result = review(answer(1, "supported", span=""), titles=[title])
                self.assertEqual(result["items"][0]["verdict"], "unsupported")

    def test_any_number_makes_copy_a_claim(self):
        for title in ("Pumps remove 13 gallons", "Floods in 36 hours", "Ninety million gallons a day", "Subway 2031"):
            with self.subTest(title=title):
                result = review(answer(1, "supported", span=""), titles=[title])
                self.assertEqual(result["items"][0]["verdict"], "unsupported")

    def test_copy_made_only_of_the_sources_words_is_kept_but_marked_unverified(self):
        for text in ("NO HUMANS. NO PUMPS.", "The city that ran itself", "Subway, pumps, power grid", "Flooded tracks"):
            with self.subTest(text=text):
                result = review(answer(1, "supported", span="If every human vanished ... pumps shut down"),
                                thumbnails=[text])
                item = result["items"][0]
                self.assertEqual((item["verdict"], item["span_verified"]), ("supported", False))
                self.assertEqual(rejected_texts(result, "thumbnail"), set())

    def test_copy_in_another_script_than_the_source_is_always_a_claim(self):
        result = review(answer(1, "supported", span=""), titles=["மனிதர்கள் இல்லாவிட்டால் சுரங்கப்பாதை மூழ்கும்"])
        self.assertEqual(result["items"][0]["verdict"], "unsupported")
        result = review(answer(1, "supported", span="could start flooding on a perfectly sunny day"),
                        titles=["மனிதர்கள் இல்லாவிட்டால் சுரங்கப்பாதை மூழ்கும்"])
        self.assertEqual((result["items"][0]["verdict"], result["items"][0]["span_verified"]), ("supported", True))

    def test_copy_taken_word_for_word_from_the_source_is_its_own_evidence(self):
        quote = "Water seeps in, even when it isn't raining."
        for span in ("", "the tracks ... raining", "water seeps into the tracks"):
            with self.subTest(span=span):
                result = review(answer(1, "supported", span=span), titles=[quote])
                item = result["items"][0]
                self.assertEqual((item["verdict"], item["span_verified"]), ("supported", True))
                self.assertTrue(span_in_source(item["source_span"], SOURCE))
        # Only for "supported": a rejection of the same words is still a rejection.
        result = review(answer(1, "misleading", span="", reason="Out of context."), titles=[quote])
        self.assertEqual(rejected_texts(result, "title"), {quote})

    def test_a_restriction_is_never_evidence_for_supported(self):
        brief = {"claim_restrictions": "Never say the pumps were shut down by hackers."}
        result = review(answer(1, "supported", span="the pumps were shut down by hackers"), titles=[HACKERS], brief=brief)
        self.assertEqual(result["items"][0]["verdict"], "unsupported")
        result = review(answer(1, "misleading", span="Never say the pumps were shut down by hackers",
                               reason="Breaks the creator's rule."), titles=[HACKERS], brief=brief)
        self.assertEqual((result["items"][0]["verdict"], result["items"][0]["span_verified"]), ("misleading", True))


class RepeatedNumberTests(unittest.TestCase):
    """REVIEW1 finding 22: supported then contradicted for the same item gave supported."""

    good = answer(1, "supported", span="could start flooding on a perfectly sunny day")
    title = "Why NYC Subways Could Flood on a Sunny Day"

    def verdict(self, *answers):
        result = review(*answers, titles=[self.title])
        self.assertEqual(len(result["items"]), 1)
        return result["items"][0]["verdict"], result

    def test_a_rejection_wins_whichever_answer_comes_first(self):
        bad = answer(1, "contradicted", reason="Says the opposite.")
        for order in ((self.good, bad), (bad, self.good), (self.good, bad, self.good), (self.good, self.good, bad)):
            with self.subTest(order=[item["verdict"] for item in order]):
                verdict, result = self.verdict(*order)
                self.assertEqual(verdict, "contradicted")
                self.assertEqual(rejected_texts(result, "title"), {self.title})
                self.assertEqual(result["status"], "reviewed")

    def test_the_first_of_two_rejections_and_the_first_of_two_approvals_stand(self):
        verdict, result = self.verdict(answer(1, "misleading", reason="First."), answer(1, "unsupported", reason="Second."))
        self.assertEqual((verdict, result["items"][0]["reason"]), ("misleading", "First."))
        verdict, result = self.verdict(self.good, answer(1, "supported", span="pumps shut down"))
        self.assertEqual(result["items"][0]["source_span"], "could start flooding on a perfectly sunny day")

    def test_a_rejection_without_a_reason_does_not_displace_an_approval(self):
        verdict, result = self.verdict(self.good, answer(1, "contradicted", reason="  "))
        self.assertEqual(verdict, "supported")
        self.assertEqual(rejected_texts(result, "title"), set())

    def test_an_approval_downgraded_for_lack_of_evidence_counts_as_the_rejection(self):
        verdict, result = self.verdict(answer(1, "supported", span="the pumps"), self.good)
        self.assertEqual(verdict, "unsupported")
        self.assertEqual(result["items"][0]["reason"], fidelity_judge._NO_EVIDENCE_REASON)
