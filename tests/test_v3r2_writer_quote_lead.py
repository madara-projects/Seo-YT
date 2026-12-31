"""Round 2 follow-up: on a quote Short the writer's package is led by the exact quote.

The owner's standing rule is that the exact quote is the title. The prompt
asks for it as the lead; these tests pin what the sanitizer does when the
model's answer has it further down or not at all: the quote moves to the
front, or is added there word for word, whenever it fits a title (100
characters; 90 before an AI Short's emoji and #shorts). The gate still
judges it. A quote too long to be a title changes nothing.
"""

import json
import unittest
from unittest.mock import patch

from win_engine.analysis import package_builder as pb
from win_engine.llm import seo_writer

QUOTE = "Christmas isn't lonely because I'm alone. It's lonely because you used to be here."
SCRIPT = "I made yours first. Two sugars. Then I carried both cups to the table. " + QUOTE
BRIEF = {"content": SCRIPT, "exact_quote": QUOTE, "on_screen_text": QUOTE, "video_format": "youtube_shorts",
         "duration_seconds": 30}
HURTS = "When Christmas hurts not because you're alone, but because they used to be here."
HABIT = "Making two cups out of habit because you used to be here for Christmas."
STILL = "Do you still find yourself setting down two cups out of habit?"
LONG_QUOTE = ("I kept setting the table for two long after you had gone, because some small stubborn part of me "
              "still believed the door would open. It never did.")


def sanitize(titles, lines=None, *, quote=QUOTE, brief=BRIEF, script=SCRIPT, style=None):
    brief = {**brief, "exact_quote": quote, "on_screen_text": quote}
    package = {"title": titles[0], "variants": list(titles), "description": quote, "tags": ["christmas quotes"],
               "hashtags": ["#quotes"]}
    if lines is not None:
        package["thumbnail_lines"] = lines
    validated = seo_writer._validate(package, short=True)
    patches = [patch.object(seo_writer, "_source_fidelity_issues", return_value=[]),
               patch.multiple(pb, _fidelity_issues=None, _source_is_hypothetical=None)]
    if style:
        patches.append(patch.object(seo_writer, "_style_ai_short_title", side_effect=style))
    for item in patches:
        item.start()
    try:
        return seo_writer._sanitize_generated_package(validated, script.replace(QUOTE, quote), brief)
    finally:
        for item in reversed(patches):
            item.stop()


class SanitizerTests(unittest.TestCase):
    def test_the_whole_quote_moves_to_the_front_whatever_order_the_writer_returned(self):
        for order in ([STILL, HABIT, HURTS, QUOTE], [HURTS, QUOTE, HABIT], [QUOTE, HURTS, HABIT]):
            with self.subTest(first=order[0]):
                cleaned = sanitize(order)
                self.assertEqual(cleaned["title"], QUOTE)
                self.assertEqual(cleaned["variants"], [QUOTE, *(title for title in order if title != QUOTE)])

    def test_a_whole_quote_written_with_other_punctuation_is_recognised_not_doubled(self):
        written = QUOTE.replace("’", "'").rstrip(".") + " 🥀"
        cleaned = sanitize([HURTS, written])
        self.assertEqual(cleaned["variants"], [written, HURTS])

    def test_a_quote_the_writer_left_out_is_added_word_for_word_as_the_lead(self):
        cleaned = sanitize([HURTS, HABIT, STILL])
        self.assertEqual(cleaned["title"], QUOTE)
        self.assertEqual(cleaned["variants"], [QUOTE, HURTS, HABIT, STILL])
        # Five titles at most: the last paraphrase gives way.
        extra = ["The second cup I still set down", "Christmas with one chair empty"]
        cleaned = sanitize([HURTS, HABIT, STILL, *extra])
        self.assertEqual(cleaned["variants"], [QUOTE, HURTS, HABIT, STILL, extra[0]])

    def test_a_near_copy_gives_way_to_the_exact_quote_and_hands_it_its_line(self):
        near = "Christmas isn't lonely because I'm alone. It's lonely because you used to be there."
        cleaned = sanitize([near, HURTS], [("STILL MADE TWO CUPS"), "YOU USED TO BE HERE"])
        self.assertEqual(cleaned["variants"], [QUOTE, HURTS])
        self.assertEqual(cleaned["thumbnail_lines"], {QUOTE: "STILL MADE TWO CUPS", HURTS: "YOU USED TO BE HERE"})

    def test_every_title_keeps_its_own_thumbnail_line_through_the_move(self):
        cleaned = sanitize([HURTS, QUOTE, STILL], ["YOU USED TO BE HERE", "STILL MADE TWO CUPS", "TWO CUPS. ONE CHAIR."])
        self.assertEqual(cleaned["variants"], [QUOTE, HURTS, STILL])
        self.assertEqual(cleaned["thumbnail_lines"], {QUOTE: "STILL MADE TWO CUPS", HURTS: "YOU USED TO BE HERE",
                                                      STILL: "TWO CUPS. ONE CHAIR."})
        # An added quote has no line of its own; the others keep theirs.
        cleaned = sanitize([HURTS, STILL], ["YOU USED TO BE HERE", "TWO CUPS. ONE CHAIR."])
        self.assertEqual(cleaned["thumbnail_lines"], {HURTS: "YOU USED TO BE HERE", STILL: "TWO CUPS. ONE CHAIR."})

    def test_a_quote_over_the_limit_leaves_the_writers_titles_as_they_are(self):
        self.assertGreater(len(LONG_QUOTE), 100)
        titles = ["It never did.", "Still setting the table for two", "The door I kept believing would open"]
        for order in (titles, titles[::-1]):
            with self.subTest(first=order[0]):
                cleaned = sanitize(order, quote=LONG_QUOTE)
                self.assertEqual(cleaned["variants"], order)
                self.assertEqual(cleaned["title"], order[0])

    def test_ai_shorts_styling_is_kept_and_its_limit_is_ninety(self):
        ai_brief = {**BRIEF, "title_style": "ai_shorts:quotes"}

        def style(title, *_):
            return f"{seo_writer.title_body(title).rstrip('.?')} 🥀 #shorts"

        cleaned = sanitize([HURTS, STILL], brief=ai_brief, style=style)
        self.assertEqual(cleaned["title"], f"{QUOTE.rstrip('.')} 🥀 #shorts")     # the quote, then the style's ending
        self.assertEqual(cleaned["variants"][1:], [f"{HURTS.rstrip('.')} 🥀 #shorts", f"{STILL.rstrip('?')} 🥀 #shorts"])
        longer = "Christmas is not lonely because I am alone. It is lonely because you always used to be here with me."
        self.assertTrue(90 < len(longer) <= 100)
        # 95 characters lead a plain quote Short, and are too long once an emoji and #shorts follow.
        self.assertEqual(sanitize([HURTS], quote=longer)["title"], longer)
        self.assertEqual(sanitize([HURTS], quote=longer, brief=ai_brief, style=style)["variants"],
                         [f"{HURTS.rstrip('.')} 🥀 #shorts"])

    def test_a_short_without_a_quote_and_a_long_video_gain_no_title(self):
        subway = "If every human vanished, New York's subway could start flooding on a perfectly sunny day."
        brief = {"content": subway, "video_format": "youtube_shorts", "duration_seconds": 38}
        titles = ["Why New York's subway could flood on a sunny day", "What if every human vanished?"]
        package = seo_writer._validate({"title": titles[0], "variants": titles, "description": subway, "tags": [],
                                        "hashtags": []}, short=True)
        with patch.object(seo_writer, "_source_fidelity_issues", return_value=[]):
            self.assertEqual(seo_writer._sanitize_generated_package(package, subway, brief)["variants"], titles)
        long_brief = {**BRIEF, "video_format": "essay", "duration_seconds": 900}
        with patch.object(seo_writer, "_source_fidelity_issues", return_value=[]), \
             patch.object(seo_writer, "is_short_content", return_value=False):
            package = seo_writer._validate({"title": HURTS, "variants": [HURTS, STILL], "description": QUOTE, "tags": [],
                                            "hashtags": []})
            self.assertEqual(seo_writer._sanitize_generated_package(package, SCRIPT, long_brief)["variants"], [HURTS, STILL])


class WriterFlowTests(unittest.TestCase):
    def test_the_gate_is_shown_the_quote_first_and_still_decides(self):
        reply = {"title": HURTS, "variants": [HURTS, HABIT, STILL], "description": QUOTE, "tags": ["christmas quotes"],
                 "hashtags": ["#quotes"]}

        def run(gate):
            with patch.multiple(pb, _fidelity_issues=None, _source_is_hypothetical=None), \
                 patch.object(seo_writer, "_source_fidelity_issues", return_value=[]), \
                 patch.object(seo_writer.gemini_client, "is_available", return_value=True), \
                 patch.object(seo_writer.gemini_client, "generate", return_value=json.dumps(reply)) as generate, \
                 patch.object(seo_writer.gemini_client, "last_generation_diagnostic",
                              side_effect=lambda: {"status": "gemini_success", "attempts": 1, "retries": 0}), \
                 patch.object(seo_writer, "evaluate_package_quality", side_effect=gate) as evaluate:
                packages, _ = seo_writer.write_multilang_packages_with_source(SCRIPT, languages=["english"], creator_brief=BRIEF)
            return packages["english"], generate, evaluate

        def accepting(package, **_):
            return {"status": "pass", "passed": True, "repairable": False, "issues": [], "warnings": [],
                    "accepted_candidates": [{"title": title} for title in package["variants"]], "rejected_candidates": [],
                    "final_seo_quality": {"warnings": []}, "verdict": "GREEN"}

        def refusing_the_quote(package, **_):
            result = accepting(package)
            result["accepted_candidates"] = [item for item in result["accepted_candidates"] if item["title"] != QUOTE]
            result["rejected_candidates"] = [{"title": QUOTE, "issues": [{"code": "title_too_similar_to_recent",
                                                                          "field": "title", "message": "x"}]}]
            return result

        result, generate, evaluate = run(accepting)
        self.assertEqual(generate.call_count, 1)                                  # no extra request for it
        self.assertEqual(evaluate.call_args.args[0]["variants"], [QUOTE, HURTS, HABIT, STILL])
        self.assertEqual(result["title"], QUOTE)
        result, _, _ = run(refusing_the_quote)
        self.assertEqual(result["title"], HURTS)
        self.assertNotIn(QUOTE, result["variants"])
