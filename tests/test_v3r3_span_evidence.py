"""Round 3 (REVIEW3 M2): three ways a careless "supported" still verified its evidence."""

from __future__ import annotations

import json
import unittest
import pytest
from unittest.mock import patch

from win_engine.llm.fidelity_judge import rejected_texts, review_package_fidelity, span_in_source

JUDGE = "win_engine.llm.fidelity_judge.gemini_client"
# These tests are about the review itself, so the conftest's stand-in reviewer is off.
pytestmark = pytest.mark.real_fidelity_review

SUBWAY = (
    "If every human vanished, New York's subway could start flooding on a perfectly sunny day. Look at the tracks. "
    "Water seeps in, even when it isn't raining. On a typical day, the pumps pull out about thirteen million gallons. "
    "As parts of the power grid fail, and pumps shut down, that water starts to collect. Above ground, traffic lights "
    "go dark. Over the years, plants take root in cracks nobody comes back to seal. The city looked like it ran "
    "itself. Millions of people were keeping it that way."
)
HACKERS = "New York Subway Pumps Were Shut Down by Hackers"
NEVER_FLOODS = "The subway never floods. When it rains the pumps work harder. They pull out thirteen million gallons."


def answer(n, verdict="supported", *, span="", reason="because"):
    return {"n": n, "claim": "the claim", "source_span": span, "reason": reason, "verdict": verdict}


def review(*answers, titles=(), description="", script=SUBWAY, brief=None):
    raw = json.dumps({"source_frame": "real", "items": list(answers), "video_about": "", "tags": [], "hashtags": []})
    diagnostic = {"status": "gemini_success", "attempts": 1, "retries": 0, "retry_reasons": [],
                  "failure_category": None, "model": "gemini-test", "purpose": "fidelity_review"}
    with patch(f"{JUDGE}.is_available", return_value=True), patch(f"{JUDGE}.generate", return_value=raw), \
            patch(f"{JUDGE}.last_generation_diagnostic", return_value=dict(diagnostic)):
        return review_package_fidelity(script=script, creator_brief=brief or {}, titles=list(titles),
                                       description=description, thumbnail_texts=[], language="english")


class SpanWeightTests(unittest.TestCase):
    def test_three_words_with_one_content_word_are_not_evidence(self):
        for span in ("parts of the", "of the power", "on a typical"):
            with self.subTest(span=span):
                self.assertFalse(span_in_source(span, [SUBWAY]))
                result = review(answer(1, span=span), titles=[HACKERS])
                item = result["items"][0]
                self.assertEqual((item["verdict"], item["span_verified"]), ("unsupported", False))
                self.assertEqual(rejected_texts(result, "title"), {HACKERS})

    def test_two_content_words_or_four_words_still_are(self):
        for span in ("pumps shut down", "on a typical day", "about 13 million gallons", "parts of the power grid fail",
                     "keeping it that way", "The city looked like it ran itself",
                     "As parts of the power grid fail, and pumps shut down, that water starts to collect"):
            with self.subTest(span=span):
                self.assertTrue(span_in_source(span, [SUBWAY]))
        self.assertTrue(span_in_source("more than eight billion", ["By night thirty-three, there are more than eight billion."]))

    def test_a_whole_one_word_field_is_not_evidence(self):
        self.assertFalse(span_in_source("Hackers", [SUBWAY, "Hackers"]))
        self.assertFalse(span_in_source("hackers.", ["Hackers"]))
        result = review(answer(1, span="Hackers"), titles=[HACKERS], brief={"proof": "Hackers"})
        self.assertFalse(result["items"][0]["span_verified"])
        # Two words that are a whole field still count.
        self.assertTrue(span_in_source("Keep going.", ["Keep going."]))


class SentenceEndTests(unittest.TestCase):
    def test_a_run_may_not_start_inside_one_sentence_and_run_into_the_next(self):
        for span in ("floods. When it rains", "floods when it rains", "floods. When it rains the pumps work harder.",
                     "never floods. When it rains the pumps work harder"):
            with self.subTest(span=span):
                self.assertFalse(span_in_source(span, [NEVER_FLOODS]))
        title = "The subway floods when it rains"
        for span in ("floods. When it rains", "floods when it rains"):
            with self.subTest(span=span):
                # Every word of the title is in the script, so the review cannot refuse it for a new
                # claim; what it no longer does is call the claim verified.
                result = review(answer(1, span=span), titles=[title], script=NEVER_FLOODS)
                self.assertFalse(result["items"][0]["span_verified"])

    def test_whole_sentences_and_a_run_inside_one_sentence_still_count(self):
        for span in ("The subway never floods.", "When it rains the pumps work harder",
                     "The subway never floods. When it rains the pumps work harder.",
                     "The subway never floods. When it rains the pumps",       # opens a sentence, keeps its "never"
                     "the pumps work harder", "They pull out 13 million gallons"):
            with self.subTest(span=span):
                self.assertTrue(span_in_source(span, [NEVER_FLOODS]))

    def test_a_semicolon_and_an_ellipsis_in_the_source_are_sentence_ends_for_a_quote(self):
        source = ["The subway never floods; when it rains the pumps work harder… they never stop for long."]
        self.assertFalse(span_in_source("floods when it rains", source))
        self.assertFalse(span_in_source("harder they never stop", source))
        self.assertTrue(span_in_source("when it rains the pumps work harder", source))
        self.assertTrue(span_in_source("The subway never floods; when it rains the pumps work harder", source))

    def test_an_abbreviation_does_not_end_a_sentence(self):
        source = ["It is not true that the U.S. Army lost the war in a single day. Mr. Beast gave away a house."]
        self.assertTrue(span_in_source("the U.S. Army lost the war", source))
        self.assertTrue(span_in_source("Mr. Beast gave away a house", source))
        self.assertTrue(span_in_source("It hit an iceberg at 11:40 at night", ["It hit an iceberg at 11:40 at night. It sank."]))

    def test_stitched_pieces_must_each_be_a_whole_sentence(self):
        for span in ("If every human vanished. Millions of people were",
                     "and pumps shut down. nobody comes back to seal.",
                     "subway could start flooding. traffic lights go dark.",
                     "flooding on a perfectly sunny day. On a typical day",
                     "plants take root. pumps shut down.",
                     "it ran itself. it that way."):
            with self.subTest(span=span):
                self.assertFalse(span_in_source(span, [SUBWAY]))
        for span in ("Look at the tracks. Above ground, traffic lights go dark.",
                     "Look at the tracks. The city looked like it ran itself. Millions of people were keeping it that way."):
            with self.subTest(span=span):
                self.assertTrue(span_in_source(span, [SUBWAY]))
        # Out of the source's order, or the same sentence twice, is still not a quote.
        self.assertFalse(span_in_source("Above ground, traffic lights go dark. Look at the tracks.", [SUBWAY]))


class OwnEvidenceTests(unittest.TestCase):
    """Copy that the model backs with no usable quote is its own evidence only as whole source sentences.

    Such copy is made of the source's own words, so the review does not turn
    it into "unsupported"; it is left unverified (``span_verified`` False),
    which is what stops the gate from calling the package verified.
    """

    tails = (
        ("It is a myth that goldfish have a three second memory. Goldfish remember things for months.",
         "Goldfish have a three second memory"),
        ("Honey does not spoil after a year in the jar. Archaeologists found three thousand year old honey that was "
         "safe to eat.", "Spoil after a year in the jar"),
        ("Nobody was hurt when the subway flooded last spring? Wrong. The subway never flooded. The pumps ran all night.",
         "The subway flooded last spring"),
        ("Scientists once thought the Sun orbits the Earth. Copernicus showed the Earth orbits the Sun.",
         "The Sun orbits the Earth"),
    )

    def test_a_tail_of_a_source_sentence_is_not_its_own_evidence(self):
        for script, title in self.tails:
            for span in ("", "some words the model made up"):
                with self.subTest(title=title, span=span):
                    result = review(answer(1, span=span), titles=[title], script=script)
                    self.assertFalse(result["items"][0]["span_verified"])

    def test_a_piece_after_a_semicolon_an_ellipsis_or_an_abbreviation_is_not_a_whole_sentence(self):
        for script, title in (
            ("People once believed this; the Sun orbits the Earth. Copernicus showed the Earth orbits the Sun.",
             "The Sun orbits the Earth."),
            ("They told us for years... the Sun orbits the Earth. Copernicus showed the Earth orbits the Sun.",
             "The Sun orbits the Earth."),
            ("It is not true that the U.S. Army lost the war in a single day. It took years.",
             "Army lost the war in a single day."),
            ("People used to say\nThe Earth is flat\nIt is round.", "The Earth is flat"),
        ):
            with self.subTest(title=title):
                result = review(answer(1, span=""), titles=[title], script=script)
                self.assertFalse(result["items"][0]["span_verified"])

    def test_a_source_question_is_not_evidence_for_the_statement(self):
        script = "Santa is real? Not quite. He would need thirty-two years."
        result = review(answer(1, span=""), titles=["Santa is real"], script=script)
        self.assertFalse(result["items"][0]["span_verified"])
        result = review(answer(1, span=""), titles=["Santa is real?"], script=script)
        self.assertEqual((result["items"][0]["verdict"], result["items"][0]["span_verified"]), ("supported", True))

    def test_whole_source_sentences_are_still_their_own_evidence(self):
        for text in ("Water seeps in, even when it isn't raining.", "water seeps in even when it isnt raining",
                     "Look at the tracks. Water seeps in, even when it isn't raining.",
                     "Look at the tracks. Above ground, traffic lights go dark."):
            with self.subTest(text=text):
                result = review(answer(1, span=""), description=text)
                item = result["items"][0]
                self.assertEqual((item["verdict"], item["span_verified"]), ("supported", True))
                self.assertTrue(span_in_source(item["source_span"], [SUBWAY]))

    def test_a_real_quote_from_the_model_still_verifies_a_tail(self):
        # The rule is about copy with no evidence; a model that quotes the whole sentence is believed as before.
        script, title = self.tails[3][0], "Copernicus showed the Earth orbits the Sun"
        result = review(answer(1, span="Copernicus showed the Earth orbits the Sun"), titles=[title], script=script)
        self.assertEqual((result["items"][0]["verdict"], result["items"][0]["span_verified"]), ("supported", True))
