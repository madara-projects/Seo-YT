"""Gate v3, work package 4: what a package says about its own title.

``why_click`` was one fixed sentence for every Short that is not a question:
"It names the moment plainly, which is what the Shorts feed rewards; typed
phrases play a minor part." Nothing supports a sentence about what the feed
rewards. ``best_for`` named audiences ("relatable viewers") nobody measured,
and ``misleading_risk`` read "low" for any title that passed rules which do
not read meaning. Each now says only what was checked or what is in the title.
"""

import unittest

from win_engine.analysis.package_builder import (
    _MISLEADING_CODES, build_title_thumbnail_packages, title_gate_status,
)

SUBWAY = (
    "If every human vanished, New York's subway could start flooding on a perfectly sunny day. Look at the tracks. "
    "Water seeps in, even when it isn't raining. On a typical day, the pumps pull out about thirteen million gallons."
)
SUBWAY_BRIEF = {
    "content": SUBWAY, "video_format": "youtube_shorts",
    "unique_angle": ("New York's subway could flood on a sunny day, because pumps remove about 13 million gallons "
                     "of water on a typical day"),
}
VANISHED = "What if humans vanished? NYC's subway could flood on a sunny day"
SUNNY = "Why NYC Subways Could Flood on a Sunny Day"
AFTER_DARK = "Why New York City Subways Could Flood After Dark"
QUOTE = "Christmas isn't lonely because I'm alone. It's lonely because you used to be here."
QUOTE_BRIEF = {"content": QUOTE, "exact_quote": QUOTE, "on_screen_text": QUOTE, "video_format": "youtube_shorts",
               "visual_requirements": "a man alone by a window"}
TUTORIAL = {"content": "A practical CSV parsing tutorial for Python automation.", "video_format": "tutorial"}
# A claim about what YouTube, a feed or an audience does. None of it is known for a title.
UNSUPPORTED = ("reward", "algorithm", "ctr", "click-through", "viral", "boost", "rank", "the feed", "shorts feed",
               "new viewers", "relatable viewers", "guarantee", "more views", "perform")


def packages(titles, brief, **kwargs):
    return build_title_thumbnail_packages([{"title": title} for title in titles], brief, validated=True, **kwargs)


def every_package():
    yield from packages([VANISHED, SUNNY, AFTER_DARK, "A subway story"], SUBWAY_BRIEF)
    yield from packages([QUOTE, "It's lonely because you used to be here.", "Do you miss someone at Christmas?",
                         "Empty chairs"], QUOTE_BRIEF)
    yield from packages(["How to Parse CSV Files Without Breaking Rows", "Why CSV Rows Break in Python Automation",
                         "I Finally Fixed My Most Annoying CSV Bug", "A Safer Way to Parse CSV Files in Python",
                         "Something else entirely"], TUTORIAL)
    yield from packages(["A title with no brief at all", "Is this a question?"], {})


class WhyClickTests(unittest.TestCase):
    def test_no_package_claims_what_youtube_or_a_feed_rewards(self):
        seen = 0
        for item in every_package():
            seen += 1
            with self.subTest(title=item["title"]):
                text = item["why_click"].casefold()
                for claim in UNSUPPORTED:
                    self.assertNotIn(claim, text)
                self.assertNotIn("It names the moment plainly", item["why_click"])
        self.assertGreaterEqual(seen, 15)

    def test_it_says_what_this_title_asks_or_what_of_the_script_it_keeps(self):
        # Round 2 (ROUND1 L6): one short sentence. The list of quoted word fragments
        # ("It keeps your angle's own words: “subway”, “flood”, ...") is gone.
        vanished, sunny, after_dark = packages([VANISHED, SUNNY, AFTER_DARK], SUBWAY_BRIEF)
        self.assertEqual(vanished["why_click"], "It asks: “What if humans vanished?”")
        # Neither of the other two keeps half of the opening line's key words, so nothing is said for them.
        self.assertEqual(sunny["why_click"], "")
        self.assertEqual(after_dark["why_click"], "")
        closer = packages(["Why New York's subway could start flooding on a sunny day"], SUBWAY_BRIEF)[0]
        self.assertEqual(closer["why_click"], "It keeps the key words of your opening line.")

    def test_every_quoted_word_is_in_the_title(self):
        for item in every_package():
            quoted = [part for index, part in enumerate(item["why_click"].replace("”", "“").split("“")) if index % 2]
            for phrase in quoted:
                with self.subTest(title=item["title"], phrase=phrase):
                    self.assertIn(phrase, item["title"])

    def test_a_quote_short_is_described_by_the_quote(self):
        whole, half, question, unrelated = packages(
            [QUOTE, "It's lonely because you used to be here.", "Do you miss someone at Christmas?", "Empty chairs"],
            QUOTE_BRIEF)
        # Round 2 (ROUND1 L6): one sentence each; no word list, no sentence about the background.
        self.assertEqual(whole["why_click"], "It is the quote itself, word for word.")
        self.assertEqual(half["why_click"], "It is a line of the quote, word for word.")
        self.assertEqual(question["why_click"], "It asks: “Do you miss someone at Christmas?”")
        self.assertEqual(unrelated["why_click"], "")
        for item in (whole, half, question):
            self.assertNotIn("background", item["why_click"])

    def test_nothing_specific_to_say_means_nothing_is_said(self):
        nothing, question = packages(["A title with no brief at all", "Is this a question?"], {})
        self.assertEqual(nothing["why_click"], "")
        self.assertEqual(question["why_click"], "It asks: “Is this a question?”")
        self.assertEqual(packages(["Something else entirely"], TUTORIAL)[0]["why_click"], "")

    def test_a_script_without_an_angle_lends_its_opening_line(self):
        brief = {key: value for key, value in SUBWAY_BRIEF.items() if key != "unique_angle"}
        # Round 2 (ROUND1 L6): said only of a title that keeps at least half of the opening line's key words.
        self.assertEqual(packages(["Why New York's subway could start flooding on a sunny day"], brief)[0]["why_click"],
                         "It keeps the key words of your opening line.")
        self.assertEqual(packages([SUNNY], brief)[0]["why_click"], "")

    def test_whole_sentences_only(self):
        for item in every_package():
            text = item["why_click"]
            if text:
                with self.subTest(title=item["title"]):
                    self.assertTrue(text[0].isupper())
                    self.assertTrue(text.endswith((".", "”")), text)
                    self.assertNotIn("  ", text)


class BestForTests(unittest.TestCase):
    def test_it_names_a_surface_and_nothing_else(self):
        labels = {item["best_for"] for item in every_package()}
        self.assertEqual(labels, {"Shorts feed", "Search", "Home and suggested", "Search and browse"})
        for label in labels:
            self.assertNotIn("viewers", label)
            self.assertNotIn("/", label)

    def test_a_short_is_labelled_by_where_shorts_are_watched(self):
        for item in packages([VANISHED, SUNNY], SUBWAY_BRIEF):
            self.assertEqual((item["best_for"], item["package_intent"]), ("Shorts feed", "Shorts feed"))


class MisleadingRiskTests(unittest.TestCase):
    TITLES = [VANISHED, SUNNY, AFTER_DARK]

    def gate(self, accuracy=None, rejected_code="setting_contradicts_source"):
        gate = {"accepted_candidates": [{"title": VANISHED}, {"title": SUNNY}],
                "rejected_candidates": [{"title": AFTER_DARK, "issues": [{"code": rejected_code}]}]}
        if accuracy is not None:
            gate["sections"] = {"accuracy": accuracy}
        return gate

    def labels(self, gate, review=None, titles=None):
        rows = [{"title": title, "quality_gate": title_gate_status(title, gate, source="final_quality_gate")}
                for title in (titles or self.TITLES)]
        built = build_title_thumbnail_packages(rows, SUBWAY_BRIEF, validated=True, thumbnail_review=review)
        return [(item["quality_status"], item["misleading_risk"], item["misleading_risk_basis"]) for item in built]

    def test_every_new_source_code_counts_as_misleading(self):
        for code in ("hypothetical_stated_as_fact", "setting_contradicts_source", "number_not_in_source",
                     "restricted_claim", "breaking_news_framing", "claim_not_in_source", "contradicts_source",
                     "misleading_framing"):
            with self.subTest(code=code):
                self.assertIn(code, _MISLEADING_CODES)
                self.assertEqual(self.labels(self.gate(rejected_code=code))[2][:2], ("rejected", "high"))

    def test_a_title_only_the_rules_saw_is_not_called_low_risk(self):
        rules_only = "rules only; the meaning was not reviewed against the script"
        for gate in (self.gate(), self.gate({"status": "not_verified", "checked_by": ["rules"], "rejected": []})):
            self.assertEqual(self.labels(gate), [
                ("approved", "not checked", rules_only), ("approved", "not checked", rules_only),
                ("rejected", "high", "rules"),
            ])

    def test_a_title_the_model_review_read_and_supported_is_low_risk(self):
        verified = self.gate({"status": "verified", "checked_by": ["rules", "model"], "rejected": []})
        self.assertEqual(self.labels(verified), [
            ("approved", "low", "rules and model review"), ("approved", "low", "rules and model review"),
            # Found by a rule; the basis names who found the fault, not everyone who was asked.
            ("rejected", "high", "rules"),
        ])
        for code, basis in (("contradicts_source", "model review"), ("claim_not_in_source", "model review"),
                            ("misleading_framing", "model review"), ("number_not_in_source", "rules")):
            with self.subTest(code=code):
                self.assertEqual(self.labels(self.gate(verified["sections"]["accuracy"], rejected_code=code))[2],
                                 ("rejected", "high", basis))

    def test_the_review_itself_decides_when_it_is_passed_in(self):
        review = {"status": "reviewed", "items": [
            {"kind": "title", "text": VANISHED, "verdict": "supported", "reason": ""},
            {"kind": "title", "text": SUNNY, "verdict": "misleading", "reason": "the script says could, not will"},
        ]}
        labels = self.labels(self.gate(), review)
        self.assertEqual(labels[0][:2], ("approved", "low"))
        self.assertEqual(labels[1][1:], ("high", "model review"))     # the rules passed it; the review did not
        self.assertEqual(labels[2][:2], ("rejected", "high"))

    def test_a_review_that_could_not_run_leaves_the_title_unchecked(self):
        unavailable = {"status": "unavailable", "reason": "quota", "items": []}
        self.assertEqual([label[1] for label in self.labels(self.gate(), unavailable)],
                         ["not checked", "not checked", "high"])

    def test_a_rejection_without_a_reason_is_not_a_verdict(self):
        review = {"items": [{"kind": "title", "text": VANISHED, "verdict": "misleading", "reason": " "}]}
        self.assertEqual(self.labels(self.gate(), review)[0][1], "not checked")

    def test_a_title_no_gate_judged_is_not_checked(self):
        built = packages(["A Title No Gate Saw"], {})
        self.assertEqual((built[0]["quality_status"], built[0]["misleading_risk"], built[0]["misleading_risk_basis"]),
                         ("not evaluated", "not checked", "no check ran"))

    def test_a_title_rejected_for_another_reason_is_not_called_misleading(self):
        gate = self.gate({"status": "verified", "checked_by": ["rules", "model"], "rejected": []},
                         rejected_code="semantic_duplicate")
        self.assertEqual(self.labels(gate)[2], ("rejected", "low", "rules and model review"))
        self.assertEqual(self.labels(self.gate(rejected_code="semantic_duplicate"))[2][:2], ("rejected", "not checked"))


class TitleGateStatusTests(unittest.TestCase):
    def test_a_v3_gate_says_how_accuracy_was_checked(self):
        gate = {"accepted_candidates": [{"title": SUNNY}], "rejected_candidates": [],
                "sections": {"accuracy": {"status": "not_verified", "checked_by": ["rules"], "rejected": []}}}
        self.assertEqual(title_gate_status(SUNNY, gate, source="final_quality_gate"), {
            "status": "pass", "source": "final_quality_gate",
            "accuracy": {"status": "not_verified", "checked_by": ["rules"]},
        })

    def test_an_older_gate_result_reads_as_before(self):
        gate = {"accepted_candidates": [{"title": SUNNY}],
                "rejected_candidates": [{"title": AFTER_DARK, "issues": [{"code": "unsupported_context"}]}]}
        self.assertEqual(title_gate_status(SUNNY, gate, source="g"), {"status": "pass", "source": "g"})
        self.assertEqual(title_gate_status(AFTER_DARK, gate, source="g"),
                         {"status": "fail", "source": "g", "issues": ["unsupported_context"]})
        self.assertEqual(title_gate_status("Unknown", gate, source="g"), {"status": "not_evaluated", "source": "g"})
        self.assertEqual(title_gate_status(SUNNY, None, source="g"), {"status": "not_evaluated", "source": "g"})

    def test_an_accepted_title_the_accuracy_section_rejects_fails(self):
        gate = {"accepted_candidates": [{"title": SUNNY}], "rejected_candidates": [], "sections": {"accuracy": {
            "status": "failed", "checked_by": ["rules", "model"],
            "rejected": [{"kind": "title", "text": SUNNY, "code": "claim_not_in_source", "reason": "x"},
                         {"kind": "thumbnail", "text": "SUNNY DAY", "code": "restricted_claim", "reason": "x"}]}}}
        status = title_gate_status(SUNNY, gate, source="g")
        self.assertEqual((status["status"], status["issues"]), ("fail", ["claim_not_in_source"]))

    def test_malformed_sections_are_ignored(self):
        for sections in ("x", {"accuracy": "x"}, {"accuracy": {"checked_by": "model", "rejected": "x"}}, None):
            gate = {"accepted_candidates": [{"title": SUNNY}], "sections": sections}
            with self.subTest(sections=sections):
                self.assertEqual(title_gate_status(SUNNY, gate, source="g")["status"], "pass")
