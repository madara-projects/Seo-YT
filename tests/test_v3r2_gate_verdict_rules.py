"""Gate v3, round 2: regression tests for the gate (generation_quality.py).

Every case here is an input from the first adversarial review (REVIEW1.md,
findings #2, #3, #6, #8, #12, #13 and #15 to #21), from the lead's live run
(ROUND1_FINDINGS.md, L4) or from the round-2 contract (GATE_V3_PLAN.md 8.2).
Before round 2 each of them was a false GREEN, a refusal of honest copy, an
inconsistent result or a crash.
"""

from __future__ import annotations

import unittest

from win_engine.analysis.generation_quality import (
    apply_quality_gate,
    description_chapter_labels,
    description_hashtags,
    description_prose,
    description_review_text,
    evaluate_package_quality,
    factual_contradictions,
    focused_short_hashtags,
    is_source_verbatim,
    recount_tag_section,
    refresh_verdict_text,
    title_reverses_quote,
    topic_hashtag,
)
from win_engine.analysis.text_tokens import written_hashtags

SUBWAY = (
    "If every human vanished, New York's subway could start flooding on a perfectly sunny day. Look at the tracks. "
    "Water seeps in, even when it isn't raining. On a typical day, the pumps pull out about thirteen million gallons. "
    "As parts of the power grid fail, and pumps shut down, that water starts to collect. Above ground, traffic lights "
    "go dark. Over the years, plants take root in cracks nobody comes back to seal. The city looked like it ran "
    "itself. Millions of people were keeping it that way."
)
SUBWAY_BRIEF = {
    "content": SUBWAY,
    "unique_angle": ("New York's subway could flood on a sunny day, because pumps remove about 13 million gallons "
                     "of water on a typical day"),
    "viewer_promise": "See the hidden pumps that keep a city's subway dry",
    "factual_claims": ("New York City Transit pumps about 13 million gallons of water out of the subway on a "
                       "regular day (MTA, November 2025)."),
    "claim_restrictions": "Say could start flooding. Do not give hours or days until it floods.",
    "target_audience": "curious viewers who like what if and how cities work",
    "visual_requirements": "Line-art cutaway animation",
    "thumbnail_idea": "Sunny street above a flooded station: NO HUMANS. NO PUMPS.",
    "exact_quote": "", "on_screen_text": "", "video_format": "youtube_shorts", "duration_seconds": 38.0,
}
GOOD_TITLES = [
    "Why NYC Subways Could Flood on a Sunny Day",
    "What Happens When New York Subways Flood on a Sunny Day?",
    "Why NYC Subway Water Collects Without Human Pumps",
    "The Thirteen Million Gallons Keeping New York Dry",
]
GOOD_PROSE = (
    "On a typical day, New York City pumps about thirteen million gallons of water out of the subway. "
    "What happens when those pumps finally go dark?"
)
GOOD_DESCRIPTION = GOOD_PROSE + "\n\n#newyork #subway #shorts"
SUBJECT_TAGS = ["new york subway flooding", "subway flooding", "city water pump"]
HACKERS = "New York Subway Pumps Were Shut Down by Hackers"
THUMBNAIL = ["NO HUMANS. NO PUMPS."]

CHENNAI = (
    "Imagine leaving footprints in snow on Marina Beach. A December night in Chennai usually gets down to around 22 "
    "degrees Celsius. In this version, the air gets cold enough for snow. The first flakes vanish on the warm road. "
    "Then they start sticking to car roofs. If the cold holds, even the sand starts turning white. Then the warmth "
    "returns. And your snowman on Marina Beach is just a carrot in the sand."
)
CHENNAI_BRIEF = {
    "content": CHENNAI,
    "unique_angle": "Snow falls on Marina Beach, Chennai; it opens on a footprint in snow and ends on a carrot in the sand",
    "viewer_promise": "See Marina Beach turn white for one Christmas",
    "factual_claims": "Chennai's average December minimum is about 22 C (India Meteorological Department).",
    "claim_restrictions": "The snow is imaginary. Never suggest it really snowed or is forecast.",
    "exact_quote": "", "on_screen_text": "", "video_format": "youtube_shorts", "duration_seconds": 36.0,
}
# The owner's real spec and approved upload text (santa-32-years/spec.json, UPLOAD.md).
SANTA = (
    "Give Santa a sleigh that can teleport. He'd still be late. Say he has thirty-one hours, and a billion doors to "
    "visit. That's about nine thousand deliveries every second. In the time it takes you to ring one doorbell, he's "
    "already through an entire neighbourhood. Now give him just one second at each door. Drop the gift. Move on. "
    "How long would that take? Almost thirty-two years. And that's with the sleigh parked."
)
SANTA_BRIEF = {
    "content": SANTA, "duration_seconds": 31, "visual_requirements": "Paper pop-up animation",
    "unique_angle": "Even a teleporting Santa fails: one second at each of a billion doors takes almost 32 years",
    "target_audience": "curious viewers who like quick maths and what if facts",
    "viewer_promise": "See the simple maths that makes Santa impossible",
    "thumbnail_idea": "Snowed-over parked sleigh: SANTA NEEDS 32 YEARS",
    "factual_claims": ("Assuming 1 billion stops and 31 hours: about 9,000 deliveries a second. "
                       "1 billion seconds is about 31.7 years."),
    "claim_restrictions": "1 billion stops is an assumption for the sum, not a real count of homes.",
    "content_constraints": "Fun tone, Christmas Eve release. Do not say Santa is not real.",
}
SANTA_TITLES = [
    "Why Santa would still be late with a teleporting sleigh 🎅",
    "Physics of Santa: why a teleporting sleigh still fails",
    "The physics of Santa's impossible 32-year schedule",
]
SANTA_DESCRIPTION = (
    "The physics of Santa breaks down when you run the numbers on a billion doors. Even with a teleporting sleigh, "
    "spending just one second at each stop takes almost 32 years.\n\n"
    "The maths: 1 billion stops in 31 hours is about 9,000 deliveries every second. 1 billion seconds is about "
    "31.7 years. The 1 billion stops is an assumption, not a count of real homes.\n\n"
    "#shorts #christmas #physics\n\n"
    "Voice made with Pocket TTS by Kyutai, CC BY 4.0 (https://creativecommons.org/licenses/by/4.0/), voice from "
    "the VCTK Corpus (University of Edinburgh), CC BY 4.0."
)
SANTA_TAGS = ["physics of santa", "santa math", "how does santa deliver presents", "what if santa was real",
              "santa claus facts", "christmas facts", "1 billion seconds", "how long is a billion seconds",
              "yt", "shorts"]
TITANIC = (
    "The Titanic sank in the early hours of 15 April 1912. It hit an iceberg at 11:40 at night and went under in "
    "about two hours and forty minutes. Around 1,500 people died. There were lifeboats for only about half of the "
    "people on board."
)
WHO = (
    "You don't need an hour in the gym. Twenty minutes of brisk walking a day adds up to 140 minutes a week. "
    "The WHO recommends at least 150 minutes of moderate activity a week."
)
ZENFONE = (
    "Honest review of the Zenfone budget phone after two weeks. The camera is poor, "
    "especially in low light. Battery life is six hours of screen time on a full charge. "
    "Wireless charging is not supported, so you are stuck with the cable. "
    "The display is bright and the speakers are loud enough for a small room."
)
ZENFONE_BRIEF = {"creator_intent": "An honest budget phone review that names the trade-offs.", "video_format": "review"}
ZENFONE_DESCRIPTION = (
    "The camera is poor in low light, the battery lasts 6 hours of screen time and wireless charging "
    "is not supported. The display is bright and the speakers are loud enough for a small room."
)
HONEY = (
    "Honey never spoils. Archaeologists found pots of honey in Egyptian tombs that were about three thousand years "
    "old, and it was still safe to eat. Honey is low in water and very acidic, so bacteria cannot grow in it. Keep "
    "the lid closed and it lasts for decades."
)
HONEY_BRIEF = {"content": HONEY, "unique_angle": "Three thousand year old honey from Egyptian tombs was still edible",
               "duration_seconds": 28}
# Saved runs 35 and 46: quotes whose honest paraphrases were refused as "reversed".
CLOWN_QUOTE = "don't blame the clown for acting like a clown ask yourself why you keep visiting the circus"
LINE_QUOTE = ("Sometimes, the disrespect doesn't start when they cross the line. "
              "It starts when they realize you'll let them cross it again")
IM_GOOD = (
    "I can get the smile on, before the lift doors finish opening. You good? Yeah. I'm good. I used to hope someone "
    "would ask twice. Now I answer so fast, they barely get the chance. I'm not okay. I've just gotten really good "
    "at sounding like I am."
)
IM_GOOD_QUOTE = "I'm not okay. I've just gotten really good at sounding like I am."
TAMIL_MOON = (
    "இன்னைக்கு நைட் திடீர்னு நிலா காணாம போயிட்டா, என்ன ஆகும்? மொதல்ல, நைட் ரொம்ப இருட்டா ஆயிடும். "
    "கடல் டைட்ஸ் மூணுல ஒரு பங்கா குறைஞ்சிடும்."
)
TAMIL_MOON_BRIEF = {"unique_angle": "நிலா காணாம போனா என்ன ஆகும்", "duration_seconds": 25}
MOON_TITLES = ["What if the Moon disappeared tonight?", "Without the Moon, tides shrink to a third"]
MOON_DESCRIPTION = ("What if the Moon disappeared tonight? Nights would get much darker and ocean tides would "
                    "shrink to a third.")


def tag_row(tag: str, *, provenance: str = "script_derived", support: int = 100, state: str | None = None) -> dict:
    row = {"keyword": tag, "classification": "core_topic", "source_classification": provenance,
           "source_support": "script", "source_support_score": support, "keyword_relevance_score": 100,
           "demand_validated": True}
    return {**row, "demand_state": state} if state else row


FIXED_ROWS = [
    {"keyword": tag, "classification": "platform_format", "source_classification": "creator_strategy",
     "source_support": "fixed", "source_support_score": 100, "keyword_relevance_score": 0}
    for tag in ("yt", "shorts")
]


def evidence(tags: list[str], **states: str) -> dict:
    return {"selected_keywords": [*(tag_row(tag, state=states.get(tag)) for tag in tags), *FIXED_ROWS]}


def subway_package(lead: str | None = None, **changes) -> dict:
    titles = [lead, *GOOD_TITLES] if lead else list(GOOD_TITLES)
    return {"title": titles[0], "variants": titles, "description": GOOD_DESCRIPTION,
            "tags": [*SUBJECT_TAGS, "yt", "shorts"], "hashtags": ["#newyork", "#subway", "#shorts"], **changes}


def subway_gate(package: dict | None = None, **kwargs) -> dict:
    package = package or subway_package()
    kwargs.setdefault("tag_evidence", evidence(SUBJECT_TAGS))
    return evaluate_package_quality(package, script=SUBWAY, creator_brief=SUBWAY_BRIEF, **kwargs)


def supported(kind: str, text: str, **changes) -> dict:
    return {"kind": kind, "text": text, "verdict": "supported", "claim": text, "reason": "The script says this.",
            "source_span": "could start flooding", "span_verified": True, **changes}


def review_for(package: dict, thumbnail_texts: list[str] | None = None, *, status: str = "reviewed") -> dict:
    """A model review that supports every title, the description and each thumbnail line, with evidence."""

    items = [supported("title", title) for title in dict.fromkeys([package["title"], *package["variants"]])]
    items.append(supported("description", package["description"]))
    items += [supported("thumbnail", line) for line in thumbnail_texts or []]
    return {"status": status, "reason": "", "model": "test", "items": items, "provider_call": {}}


def codes(items: list[dict]) -> list[str]:
    return [item["code"] for item in items]


def limiting(gate: dict) -> list[str]:
    return [item["code"] for item in gate["warnings"] if item.get("severity") == "warning"]


def hashtag_notes(gate: dict) -> dict[str, str]:
    return {item["hashtag"]: item["code"] for item in gate["warnings"]
            if item.get("field") == "hashtags" and item.get("hashtag")}


def not_verified(gate: dict) -> tuple[str, str, bool]:
    return (gate["verdict"], gate["sections"]["accuracy"]["status"], "claims_not_verified" in limiting(gate))


class ReviewAnswersTests(unittest.TestCase):
    """REVIEW1 #3: an item counts as read only with "supported", or a rejection that says why."""

    def hackers_gate(self, *title_items: dict) -> dict:
        package = {**subway_package(), "title": HACKERS, "variants": [HACKERS]}
        review = {"status": "reviewed", "items": [*title_items, supported("description", package["description"])]}
        return subway_gate(package, fidelity_review=review, final=True)

    def test_an_answer_that_cannot_be_used_is_not_a_reading(self):
        unusable = {
            "contradicted, reason ''": {"verdict": "contradicted", "reason": ""},
            "contradicted, reason '   '": {"verdict": "contradicted", "reason": "   "},
            "maybe": {"verdict": "maybe", "reason": "r"},
            "None": {"verdict": None, "reason": "r"},
            "rejected": {"verdict": "rejected", "reason": "r"},
            "false": {"verdict": "false", "reason": "r"},
            "no verdict key": {"reason": "r"},
        }
        for label, answer in unusable.items():
            with self.subTest(verdict=label):
                gate = self.hackers_gate({"kind": "title", "text": HACKERS, **answer})
                self.assertEqual(not_verified(gate), ("YELLOW", "not_verified", True))
                self.assertEqual(gate["sections"]["accuracy"]["not_verified_reason"], "review_answer_unusable")
                self.assertEqual(gate["rejected_candidates"], [])

    def test_a_rejection_without_a_reason_beside_an_approval_is_not_a_reading(self):
        gate = self.hackers_gate({"kind": "title", "text": HACKERS, "verdict": "contradicted", "reason": ""},
                                 supported("title", HACKERS))
        self.assertEqual(not_verified(gate), ("YELLOW", "not_verified", True))

    def test_a_rejection_with_a_reason_is_honoured_however_it_is_spelled(self):
        for verdict, code in (("CONTRADICTED", "contradicts_source"), (" Misleading ", "misleading_framing"),
                              ("Unsupported", "claim_not_in_source")):
            with self.subTest(verdict=verdict):
                gate = self.hackers_gate({"kind": "title", "text": HACKERS, "verdict": verdict,
                                          "reason": "The script says the grid fails."})
                self.assertEqual(gate["verdict"], "RED")
                self.assertEqual(codes(gate["rejected_candidates"][0]["issues"]), [code])
                self.assertEqual(gate["sections"]["accuracy"]["status"], "failed")

    def test_a_rejection_wins_over_an_approval_of_the_same_text_in_either_order(self):
        rejection = {"kind": "title", "text": HACKERS, "verdict": "contradicted", "reason": "Not hackers."}
        for label, items in (("supported first", (supported("title", HACKERS), rejection)),
                             ("rejected first", (rejection, supported("title", HACKERS)))):
            with self.subTest(order=label):
                gate = self.hackers_gate(*items)
                self.assertEqual(gate["verdict"], "RED")
                self.assertEqual(codes(gate["rejected_candidates"][0]["issues"]), ["contradicts_source"])

    def test_an_unhashable_kind_is_ignored_and_never_raises(self):
        gate = self.hackers_gate({"kind": ["title"], "text": HACKERS, "verdict": "contradicted", "reason": "x"},
                                 {"kind": {"a": 1}, "text": HACKERS, "verdict": "contradicted", "reason": "x"},
                                 supported("title", HACKERS))
        self.assertEqual(gate["rejected_candidates"], [])
        self.assertEqual(gate["sections"]["accuracy"]["status"], "verified")

    def test_approvals_of_a_review_that_did_not_finish_read_nothing(self):
        package = subway_package()
        for status in (None, "unavailable", "skipped", True):
            with self.subTest(status=status):
                review = review_for(package)
                if status is None:
                    del review["status"]
                else:
                    review["status"] = status
                gate = subway_gate(package, fidelity_review=review, final=True)
                self.assertEqual(not_verified(gate), ("YELLOW", "not_verified", True))
        self.assertEqual(subway_gate(package, fidelity_review=review_for(package), final=True)["verdict"], "GREEN")


class EvidenceTests(unittest.TestCase):
    """REVIEW1 #2, gate side: "supported" with no verified evidence is not verification."""

    def test_supported_without_verified_evidence_is_not_verified(self):
        package = subway_package()
        cases = {
            "title, span_verified False": ("title", GOOD_TITLES[0], 0, False),
            "title, span_verified missing": ("title", GOOD_TITLES[0], 0, None),
            "description": ("description", GOOD_PROSE, len(GOOD_TITLES), False),
            "thumbnail": ("thumbnail", THUMBNAIL[0], len(GOOD_TITLES) + 1, False),
        }
        for label, (kind, text, position, value) in cases.items():
            with self.subTest(item=label):
                review = review_for(package, THUMBNAIL)
                self.assertEqual(review["items"][position]["kind"], kind)
                if value is None:
                    del review["items"][position]["span_verified"]
                else:
                    review["items"][position]["span_verified"] = value
                gate = subway_gate(package, fidelity_review=review, final=True, thumbnail_texts=THUMBNAIL)
                accuracy = gate["sections"]["accuracy"]
                self.assertEqual(not_verified(gate), ("YELLOW", "not_verified", True))
                self.assertEqual(accuracy["not_verified_reason"], "supported_without_evidence")
                self.assertEqual(accuracy["accepted_without_evidence"],
                                 [{"kind": kind, "text": text, "note": "accepted, evidence not quoted"}])
                note = next(item for item in gate["warnings"] if item["code"] == "claims_not_verified")
                self.assertEqual(note["reason"], "supported_without_evidence")
                self.assertEqual(note["unverified"], [{"kind": kind, "text": text}])

    def test_the_scripts_own_sentence_needs_evidence_like_any_other_copy(self):
        # REVIEW3 C1: a sentence lifted from the script is not its meaning ("Sharks never get cancer
        # and their cartilage can cure yours." before "It is false."), so it is read like any copy.
        verbatim = "Water seeps in, even when it isn't raining."
        package = subway_package(verbatim)
        review = review_for(package)
        review["items"][0]["span_verified"] = False
        gate = subway_gate(package, fidelity_review=review, final=True)
        self.assertEqual((gate["verdict"], gate["sections"]["accuracy"]["status"]), ("YELLOW", "not_verified"))
        self.assertEqual(gate["sections"]["accuracy"]["not_verified_reason"], "supported_without_evidence")
        self.assertEqual(gate["sections"]["accuracy"]["accepted_without_evidence"],
                         [{"kind": "title", "text": verbatim, "note": "accepted, evidence not quoted"}])


class IrrelevantTagsAndHashtagsTests(unittest.TestCase):
    """GATE_V3_PLAN 8.2: the review's irrelevant tags and hashtags are noted with its reason and dropped."""

    def test_they_are_noted_with_the_reason_and_dropped(self):
        package = subway_package()
        review = review_for(package)
        review["irrelevant_tags"] = [{"text": "city water pump", "reason": "The video is about the subway."}]
        review["irrelevant_hashtags"] = [{"text": "#subway", "reason": "Too broad."}]
        gate = subway_gate(package, fidelity_review=review, final=True)
        notes = {item["code"]: item for item in gate["warnings"] if item["code"].startswith("irrelevant_")}
        self.assertEqual(sorted(notes), ["irrelevant_hashtag", "irrelevant_tag"])
        self.assertEqual((notes["irrelevant_tag"]["tag"], notes["irrelevant_tag"]["reason"]),
                         ("city water pump", "The video is about the subway."))
        self.assertIn("The video is about the subway.", notes["irrelevant_tag"]["message"])
        self.assertEqual((notes["irrelevant_hashtag"]["hashtag"], notes["irrelevant_hashtag"]["reason"]),
                         ("#subway", "Too broad."))
        self.assertEqual(notes["irrelevant_tag"]["checked_by"], "model")
        # Tags and hashtags are advisory: nothing but the note changes.
        self.assertEqual((gate["verdict"], gate["sections"]["accuracy"]["status"]), ("GREEN", "verified"))
        cleaned = apply_quality_gate(package, gate)
        self.assertEqual(cleaned["tags"], ["new york subway flooding", "subway flooding", "yt", "shorts"])
        self.assertEqual(cleaned["hashtags"], ["#newyork", "#shorts"])
        # The dropped hashtag leaves the description's hashtag line too.
        self.assertEqual(cleaned["description"], GOOD_PROSE + "\n\n#newyork #shorts")
        self.assertEqual(gate["sections"]["tags"]["subject"], 2)

    def test_an_entry_without_a_reason_or_outside_the_package_is_ignored(self):
        package = subway_package()
        review = review_for(package)
        review["irrelevant_tags"] = [{"text": "subway flooding", "reason": ""}, {"text": "subway flooding"},
                                     {"text": "weather in chennai", "reason": "Not this video."}, "junk",
                                     {"text": 5, "reason": "x"}, None]
        review["irrelevant_hashtags"] = [{"text": "#newyork"}, {"text": "#hope", "reason": "Absent."}, 7]
        gate = subway_gate(package, fidelity_review=review, final=True)
        self.assertFalse([item for item in gate["warnings"] if item["code"].startswith("irrelevant_")])
        self.assertEqual(apply_quality_gate(package, gate)["tags"], package["tags"])

    def test_the_fixed_tags_and_the_shorts_hashtag_are_never_dropped_this_way(self):
        package = subway_package()
        review = review_for(package)
        review["irrelevant_tags"] = [{"text": "yt", "reason": "A format word."}, {"text": "Shorts", "reason": "A format word."}]
        review["irrelevant_hashtags"] = [{"text": "#shorts", "reason": "A format word."},
                                         {"text": "#Shorts", "reason": "A format word."}]
        gate = subway_gate(package, fidelity_review=review, final=True)
        self.assertFalse([item for item in gate["warnings"] if item["code"].startswith("irrelevant_")])
        cleaned = apply_quality_gate(package, gate)
        self.assertEqual(cleaned["tags"][-2:], ["yt", "shorts"])
        self.assertEqual(cleaned["hashtags"][-1], "#shorts")
        self.assertEqual(gate["verdict"], "GREEN")


class SourceVerbatimTests(unittest.TestCase):
    """REVIEW3 C1: copy made of the source's own sentences is read by the review like any other copy.

    It used to need no review (GATE_V3_PLAN 8.2). Only a quote Short's exact quote is exempt now.
    """

    LEAD = "On a typical day, the pumps pull out about thirteen million gallons."
    SECOND = "Water seeps in, even when it isn't raining."
    THIRD = "As parts of the power grid fail, and pumps shut down, that water starts to collect."
    DESCRIPTION = (
        "Water seeps in, even when it isn't raining. On a typical day, the pumps pull out about thirteen million "
        "gallons.\n\n#newyork #subway #shorts"
    )
    LINE = ["Look at the tracks."]

    def package(self, *extra: str) -> dict:
        return {"title": self.LEAD, "variants": [self.LEAD, self.SECOND, self.THIRD, *extra],
                "description": self.DESCRIPTION, "tags": [*SUBJECT_TAGS, "yt", "shorts"],
                "hashtags": ["#newyork", "#subway", "#shorts"]}

    def test_only_the_scripts_opening_is_verbatim_now(self):
        # REVIEW3 C1 narrowed is_source_verbatim (source_fidelity) to the exact quote and the script's
        # opening: a sentence from the middle of the script, alone or reordered, is not "the source's
        # own statement". The gate itself exempts only a quote Short's exact quote from the review.
        opening = SUBWAY.split(". ")[0] + "."
        self.assertTrue(is_source_verbatim(opening, SUBWAY, SUBWAY_BRIEF))
        for text in (self.LEAD, self.SECOND, self.DESCRIPTION, self.LINE[0], self.LEAD + " 🌊 #shorts",
                     "LOOK AT THE TRACKS", self.SECOND + " " + self.LEAD,
                     "Why NYC Subways Could Flood on a Sunny Day", "the pumps pull out about thirteen million gallons",
                     "On a typical day, the pumps pull out about 13 million gallons.", "Water seeps in", "", "#shorts"):
            with self.subTest(text=text):
                self.assertFalse(is_source_verbatim(text, SUBWAY, SUBWAY_BRIEF))

    def test_a_verbatim_package_is_not_verified_without_a_review(self):
        for label, review, reason in (
                ("no review", None, "no_review"),
                ("unavailable review", {"status": "unavailable", "reason": "quota", "items": []}, "quota")):
            with self.subTest(review=label):
                gate = subway_gate(self.package(), final=True, thumbnail_texts=self.LINE, fidelity_review=review)
                self.assertEqual(not_verified(gate), ("YELLOW", "not_verified", True))
                note = next(item for item in gate["warnings"] if item["code"] == "claims_not_verified")
                self.assertEqual(note["reason"], reason)
                unverified = {(item["kind"], item["text"]) for item in note["unverified"]}
                self.assertEqual(unverified, {
                    ("title", self.LEAD), ("title", self.SECOND), ("title", self.THIRD),
                    ("description", description_prose(self.DESCRIPTION)), ("thumbnail", self.LINE[0])})
                self.assertEqual(gate["sections"]["accuracy"]["checked_by"], ["rules"])

    def test_a_verbatim_package_the_review_read_is_verified(self):
        package = self.package()
        review = review_for(package)
        review["items"].append({"kind": "thumbnail", "text": self.LINE[0], "verdict": "supported",
                                "span_verified": True})
        gate = subway_gate(package, final=True, thumbnail_texts=self.LINE, fidelity_review=review)
        self.assertEqual((gate["verdict"], gate["sections"]["accuracy"]["status"]), ("GREEN", "verified"))

    def test_a_script_sentence_added_after_the_review_is_not_verified(self):
        package = self.package()
        review = review_for({**package, "variants": [self.LEAD, self.SECOND]})
        review["items"].append({"kind": "thumbnail", "text": self.LINE[0], "verdict": "supported",
                                "span_verified": True})
        gate = subway_gate(package, final=True, thumbnail_texts=self.LINE, fidelity_review=review)
        self.assertEqual(not_verified(gate), ("YELLOW", "not_verified", True))
        note = next(item for item in gate["warnings"] if item["code"] == "claims_not_verified")
        self.assertEqual((note["reason"], note["unverified"]),
                         ("copy_changed_after_review", [{"kind": "title", "text": self.THIRD}]))

    def test_one_reworded_title_is_unverified_with_the_rest(self):
        reworded = "Why NYC Subways Could Flood on a Sunny Day"
        gate = subway_gate(self.package(reworded), final=True, thumbnail_texts=self.LINE)
        self.assertEqual(not_verified(gate), ("YELLOW", "not_verified", True))
        note = next(item for item in gate["warnings"] if item["code"] == "claims_not_verified")
        self.assertEqual(note["reason"], "no_review")
        self.assertIn({"kind": "title", "text": reworded}, note["unverified"])

    def test_before_the_final_gate_nothing_is_called_verified(self):
        gate = subway_gate(self.package(), thumbnail_texts=self.LINE)
        self.assertEqual((gate["stage"], gate["sections"]["accuracy"]["status"]), ("intermediate", "not_verified"))


class FactualContradictionTests(unittest.TestCase):
    """REVIEW1 #6: the creator's own stated fact is not a contradiction."""

    def test_the_owners_approved_santa_package_has_no_contradiction(self):
        package = {"title": SANTA_TITLES[0], "variants": SANTA_TITLES, "description": SANTA_DESCRIPTION,
                   "tags": SANTA_TAGS, "hashtags": ["#shorts", "#christmas", "#physics"]}
        gate = evaluate_package_quality(package, script=SANTA, creator_brief=SANTA_BRIEF, final=True)
        self.assertEqual(gate["issues"], [])
        self.assertEqual(gate["rejected_candidates"], [])
        # Without a review it is YELLOW (not read by the model), never RED.
        self.assertEqual(gate["verdict"], "YELLOW")
        self.assertGreater(gate["final_seo_quality"]["description_score"], 55)
        review = review_for({**package, "description": description_prose(SANTA_DESCRIPTION)})
        reviewed = evaluate_package_quality(package, script=SANTA, creator_brief=SANTA_BRIEF, final=True,
                                            fidelity_review=review)
        self.assertEqual((reviewed["verdict"], reviewed["sections"]["accuracy"]["status"]), ("GREEN", "verified"))

    def test_a_decimal_is_one_number(self):
        with_claims = f"{SANTA}\n{SANTA_BRIEF['factual_claims']}"
        self.assertEqual(factual_contradictions(with_claims, SANTA_TITLES[0], SANTA_DESCRIPTION), [])
        found = factual_contradictions(SANTA, "", "1 billion seconds is about 31.7 years.")
        self.assertNotIn("7 year", " ".join(item["message"] for item in found))
        self.assertEqual(found, [])

    def test_a_limit_the_source_meets_is_no_contradiction(self):
        self.assertEqual(factual_contradictions(TITANIC, "", "It sank in under three hours, and about 1,500 people died."), [])
        # A figure about the same thing still is one.
        self.assertEqual(codes(factual_contradictions(TITANIC, "The Titanic went under in five hours", "")),
                         ["factual_contradiction"])

    def test_the_sources_own_adds_up_to_figure_is_a_figure_it_gives(self):
        self.assertEqual(factual_contradictions(WHO, "140 minutes a week from a 20-minute daily walk", ""), [])

    def test_a_different_value_for_the_same_thing_is_still_a_contradiction(self):
        found = factual_contradictions(ZENFONE, "Zenfone battery test: 20 hours of screen time", "")
        self.assertEqual(codes(found), ["factual_contradiction"])
        self.assertIn('"20 hour"', found[0]["message"])
        self.assertIn('"6 hour"', found[0]["message"])


class QuoteParaphraseTests(unittest.TestCase):
    """REVIEW1 #8: honest paraphrases of a quote are not refused by the rules."""

    def test_stop_doing_says_what_do_not_do_says(self):
        for title in ("Stop blaming the clown for acting like a clown",
                      "Stop blaming the clown for acting like a clown 🎪 #shorts"):
            with self.subTest(title=title):
                self.assertFalse(title_reverses_quote(title, CLOWN_QUOTE))
        # Dropping the negation with no "stop" is still a reversal.
        self.assertTrue(title_reverses_quote("Blame the clown for acting like a clown", CLOWN_QUOTE))

    def test_a_question_built_from_the_quotes_own_clause_is_not_a_reversal(self):
        self.assertFalse(title_reverses_quote("Why do you keep visiting the circus?", CLOWN_QUOTE))
        self.assertFalse(title_reverses_quote("Are you letting them cross the line a second time?", LINE_QUOTE))

    def test_a_statement_with_a_question_mark_is_still_a_reversal(self):
        for title in ("Why I finally stopped loving you", "Why I finally stopped loving you?"):
            with self.subTest(title=title):
                self.assertTrue(title_reverses_quote(title, "I never stopped loving you"))

    def test_a_paraphrase_that_shares_no_word_is_left_to_the_model_review(self):
        quote = "You can pardon everyone else and still refuse to pardon the one in the mirror."
        paraphrase = "The hardest person to forgive is yourself"
        brief = {"content": quote, "exact_quote": quote, "on_screen_text": quote, "video_format": "youtube_shorts",
                 "duration_seconds": 20}
        package = {"title": quote, "variants": [quote, paraphrase], "description": quote + "\n\n#quotes #shorts",
                   "tags": ["forgiveness quotes", "yt", "shorts"], "hashtags": ["#quotes", "#shorts"]}
        gate = evaluate_package_quality(package, script=quote, creator_brief=brief)
        self.assertEqual([item["title"] for item in gate["accepted_candidates"]], [quote, paraphrase])
        self.assertEqual(gate["rejected_candidates"], [])
        note = next(item for item in gate["warnings"] if item["code"] == "title_paraphrase_unanchored")
        self.assertEqual((note["severity"], note["title"], note["candidate_index"]), ("info", paraphrase, 1))
        # At the final gate it is unread until the review reads it: never GREEN on the rules alone.
        final = evaluate_package_quality(package, script=quote, creator_brief=brief, final=True)
        self.assertEqual(not_verified(final), ("YELLOW", "not_verified", True))
        unverified = next(item for item in final["warnings"] if item["code"] == "claims_not_verified")["unverified"]
        self.assertEqual(unverified, [{"kind": "title", "text": paraphrase}])

    def test_a_title_about_nothing_in_a_factual_source_is_still_refused(self):
        gate = subway_gate(subway_package("The hardest person to forgive is yourself"))
        refused = {item["title"]: codes(item["issues"]) for item in gate["rejected_candidates"]}
        self.assertEqual(refused, {"The hardest person to forgive is yourself": ["title_not_source_specific"]})
        self.assertNotIn("title_paraphrase_unanchored", codes(gate["warnings"]))


class HashtagRuleTests(unittest.TestCase):
    """REVIEW1 #12, ROUND1 L4 and the format-hashtag note from REVIEW2."""

    def gate(self, hashtags, *, script=SUBWAY, brief=SUBWAY_BRIEF, titles=None, description=None, tags=None,
             tag_evidence=None, **kwargs):
        titles = list(titles or GOOD_TITLES)
        package = {"title": titles[0], "variants": titles, "description": description or GOOD_PROSE,
                   "tags": tags or [*SUBJECT_TAGS, "yt", "shorts"], "hashtags": hashtags}
        return evaluate_package_quality(package, script=script, creator_brief=brief, tag_evidence=tag_evidence,
                                        **kwargs), package

    def test_established_genre_labels_are_not_fragments(self):
        for hashtag in ("#whatif", "#didyouknow", "#howitworks", "#onthisday", "#youarenotalone", "#iamenough",
                        "#foryou"):
            with self.subTest(hashtag=hashtag):
                gate, package = self.gate([hashtag, "#newyork", "#shorts"])
                self.assertEqual(hashtag_notes(gate), {})
                self.assertEqual(apply_quality_gate(package, gate)["hashtags"], [hashtag, "#newyork", "#shorts"])

    def test_what_if_is_kept_only_on_a_what_if(self):
        gate, package = self.gate(
            ["#whatif", "#honey", "#shorts"], script=HONEY, brief=HONEY_BRIEF,
            titles=["Why 3,000 year old honey is still safe to eat"],
            description=("Honey never spoils. Archaeologists found pots of honey in Egyptian tombs that were about "
                         "three thousand years old, and it was still safe to eat."),
            tags=["honey never spoils", "egyptian tombs honey", "yt", "shorts"])
        self.assertEqual(hashtag_notes(gate), {"#whatif": "hashtag_not_in_source"})
        self.assertEqual(apply_quality_gate(package, gate)["hashtags"], ["#honey", "#shorts"])

    def test_an_apostrophe_in_the_script_does_not_hide_the_hashtag(self):
        rest = "It's okay to rest. You ran all week, answered every message, and showed up for everyone. It's okay."
        gate, _ = self.gate(["#itsokay", "#rest", "#shorts"], script=rest,
                            brief={"content": rest, "video_format": "youtube_shorts", "duration_seconds": 20},
                            titles=["It's okay to rest after a long week"],
                            description="It's okay to rest. The laundry can wait.", tags=["rest day", "yt", "shorts"])
        self.assertEqual(hashtag_notes(gate), {})
        eve = "Every New Year's Eve, I wait for you here. The year is ending, and so is my habit of waiting for you."
        gate, _ = self.gate(["#newyearseve", "#waiting", "#shorts"], script=eve,
                            brief={"content": eve, "video_format": "youtube_shorts", "duration_seconds": 20},
                            titles=["Every New Year's Eve I waited for you"],
                            description="Every New Year's Eve, I wait for you here.",
                            tags=["new year's eve", "yt", "shorts"])
        self.assertEqual(hashtag_notes(gate), {})
        # On a quote Short too: the script writes the occasion as a name.
        quote = "The year is ending, and so is my habit of waiting for you."
        gate, _ = self.gate(["#quotes", "#newyearseve", "#shorts"], script=eve,
                            brief={"content": eve, "exact_quote": quote, "video_format": "youtube_shorts"},
                            titles=[quote], description=quote, tags=["new year quotes", "yt", "shorts"])
        self.assertEqual(hashtag_notes(gate), {})

    def test_a_quote_short_keeps_the_authors_name_and_says_truthfully_why_a_coined_one_goes(self):
        quote = "Until you make the unconscious conscious, it will direct your life and you will call it fate."
        script = (f'The quote is by Carl Jung: "{quote}" The video is a man walking on an empty road. '
                  "It is about setting boundaries with yourself.")
        brief = {"content": script, "exact_quote": quote, "on_screen_text": quote, "video_format": "youtube_shorts",
                 "duration_seconds": 20}
        for spelled in (["#CarlJung", "#SettingBoundaries"], ["#carljung", "#settingboundaries"]):
            with self.subTest(hashtags=spelled):
                package = {"title": quote, "variants": [quote],
                           "description": f"{quote}\n\n{' '.join(spelled)} #shorts",
                           "tags": ["carl jung quotes", "yt", "shorts"], "hashtags": [*spelled, "#shorts"]}
                gate = evaluate_package_quality(package, script=script, creator_brief=brief)
                self.assertEqual(hashtag_notes(gate), {spelled[1]: "hashtag_not_established"})
                message = next(item["message"] for item in gate["warnings"] if item.get("hashtag") == spelled[1])
                self.assertNotIn("must name something in the title", message)
                self.assertIn("viewers already follow or type it", message)
                cleaned = apply_quality_gate(package, gate)
                self.assertEqual(cleaned["hashtags"], [spelled[0], "#shorts"])
                self.assertEqual(cleaned["description"], f"{quote}\n\n{spelled[0]} #shorts")

    def test_a_place_the_script_names_is_a_label_of_its_own(self):
        gate, package = self.gate(["#whatif", "#newyork", "#shorts"])
        self.assertEqual(hashtag_notes(gate), {})
        title = "What if it snowed in Chennai? Marina Beach turns white"
        gate, package = self.gate(
            ["#chennai", "#marinabeach", "#shorts"], script=CHENNAI, brief=CHENNAI_BRIEF, titles=[title],
            description=("What if it snowed in Chennai for one Christmas? Imagine leaving footprints in the snow on "
                         "Marina Beach before the warmth returns."),
            tags=["snow in chennai", "marina beach", "yt", "shorts"])
        self.assertEqual(hashtag_notes(gate), {})
        self.assertEqual(apply_quality_gate(package, gate)["hashtags"], ["#chennai", "#marinabeach", "#shorts"])

    def test_a_coined_compound_is_held_against_the_search_suggestions(self):
        suggestions = {"selected_keywords": [], "search_demand": {"suggestions": {
            "physics of santa": ["physics of santa", "physics of santa claus"], "santa math": ["santa math problems"]}}}
        package = dict(
            titles=["Why Santa would still be late with a teleporting sleigh"],
            description=("The physics of Santa breaks down. Even with a teleporting sleigh, one second at each door "
                         "takes almost 32 years, and it is a holiday physics problem."),
            tags=["physics of santa", "santa math", "holiday physics", "yt", "shorts"], script=SANTA, brief=SANTA_BRIEF,
            enforce_final_tag_rules=False)
        gate, _ = self.gate(["#HolidayPhysics", "#PhysicsOfSanta", "#shorts"], tag_evidence=suggestions, **package)
        self.assertEqual(hashtag_notes(gate), {"#HolidayPhysics": "hashtag_not_established"})
        # Words viewers were seen typing, joined: kept.
        gate, _ = self.gate(["#SantaMath", "#santamathproblems", "#shorts"], tag_evidence=suggestions, **package)
        self.assertEqual(hashtag_notes(gate), {})
        # With no suggestions at all there is nothing to hold it against.
        gate, _ = self.gate(["#HolidayPhysics", "#PhysicsOfSanta", "#shorts"], tag_evidence=None, **package)
        self.assertNotIn("hashtag_not_established", hashtag_notes(gate).values())

    def test_format_hashtags_other_than_shorts_are_dropped(self):
        gate, package = self.gate(["#ytshorts", "#shortsfeed", "#youtubeshorts", "#shorts"])
        self.assertEqual(hashtag_notes(gate), {"#ytshorts": "format_hashtag", "#shortsfeed": "format_hashtag",
                                               "#youtubeshorts": "format_hashtag"})
        self.assertEqual(apply_quality_gate(package, gate)["hashtags"], ["#shorts"])
        gate, package = self.gate(["#YTShorts", "#newyork", "#shorts"])
        self.assertEqual(apply_quality_gate(package, gate)["hashtags"], ["#newyork", "#shorts"])

    def test_the_builder_never_returns_a_format_hashtag(self):
        built = focused_short_hashtags(["new york", "subway flooding"], context=SUBWAY,
                                       proposed=["#ytshorts", "#Subway", "#shortsfeed", "#youtubeshorts", "#shortsvideo"])
        self.assertEqual(built, ["#Subway", "#NewYork", "#shorts"])

    def test_the_builder_replaces_a_coined_compound_with_a_real_topic_word(self):
        tags = ["holiday physics", "santa math", "santa claus facts"]
        for label, searched in (("suggestions seen", ["santa tracker"]), ("no suggestions", [])):
            with self.subTest(searched=label):
                built = focused_short_hashtags(tags, proposed=["#HolidayPhysics"], context=SANTA, searched=searched)
                self.assertEqual(built, ["#santa", "#shorts"])
        # A compound viewers type is kept, and the topic word joins it.
        built = focused_short_hashtags(["physics of santa", "santa math", "holiday physics", "santa claus facts"],
                                       proposed=["#HolidayPhysics"], context=SANTA,
                                       searched=["physics of santa claus", "santa math problems"])
        self.assertEqual(built, ["#PhysicsOfSanta", "#santa", "#shorts"])

    def test_a_feeling_hashtag_needs_the_quote_to_name_the_feeling(self):
        tags = ["pretending to be okay", "fake smile", "hiding your feelings", "feeling understood", "sad quotes",
                "yt", "shorts"]
        built = focused_short_hashtags(tags, quote=IM_GOOD_QUOTE, context=IM_GOOD)
        self.assertNotIn("#hope", built)
        self.assertEqual(built, ["#quotes", "#sadquotes", "#shorts"])
        self.assertNotIn("#hope", focused_short_hashtags(["hope quotes", "yt", "shorts"], quote=IM_GOOD_QUOTE,
                                                         context=IM_GOOD))
        # The script's "I used to hope someone would ask twice" is not the quote's topic.
        self.assertEqual(topic_hashtag(IM_GOOD_QUOTE, ["pretending to be okay"], IM_GOOD), "")
        # A feeling the quote itself names is still its topic, and a relation may still come from a tag.
        self.assertEqual(topic_hashtag("I still hope you come back."), "#hope")
        self.assertEqual(topic_hashtag("You can't heal in the same place that broke you."), "#healing")
        self.assertEqual(topic_hashtag(IM_GOOD_QUOTE, ["childhood friends"], IM_GOOD), "#friendship")


class OtherScriptTests(unittest.TestCase):
    """REVIEW1 #13 and #20: a Tamil-script script with English copy is "not measured", and no rule read it."""

    def package(self) -> dict:
        return {"title": MOON_TITLES[0], "variants": MOON_TITLES, "description": MOON_DESCRIPTION,
                "tags": ["moon disappeared", "ocean tides", "yt", "shorts"], "hashtags": []}

    def test_overlap_is_not_measured_and_nothing_is_refused_for_it(self):
        gate = evaluate_package_quality(self.package(), script=TAMIL_MOON, creator_brief=TAMIL_MOON_BRIEF,
                                        language="english", final=True)
        found = {*codes(gate["issues"]), *(code for item in gate["rejected_candidates"] for code in codes(item["issues"]))}
        self.assertFalse(found & {"title_not_source_specific", "description_not_source_specific",
                                  "low_description_usefulness", "low_title_usefulness"})
        self.assertEqual(gate["rejected_candidates"], [])
        quality = gate["final_seo_quality"]
        self.assertEqual((quality["title_score"], quality["description_score"]), (None, None))
        self.assertIn("title_score", quality["not_measured"])
        self.assertIn("description_score", quality["not_measured"])
        self.assertNotEqual(gate["verdict"], "RED")
        # Never GREEN either: nobody read the meaning.
        self.assertEqual(not_verified(gate), ("YELLOW", "not_verified", True))

    def test_checked_by_names_only_who_read(self):
        package = self.package()
        gate = evaluate_package_quality(package, script=TAMIL_MOON, creator_brief=TAMIL_MOON_BRIEF,
                                        language="english", final=True)
        self.assertEqual(gate["sections"]["accuracy"]["checked_by"], [])
        reviewed = evaluate_package_quality(package, script=TAMIL_MOON, creator_brief=TAMIL_MOON_BRIEF,
                                            language="english", final=True, fidelity_review=review_for(package))
        self.assertEqual(reviewed["sections"]["accuracy"]["checked_by"], ["model"])
        self.assertEqual(reviewed["sections"]["accuracy"]["status"], "verified")
        english = subway_package()
        self.assertEqual(subway_gate(english)["sections"]["accuracy"]["checked_by"], ["rules"])
        self.assertEqual(subway_gate(english, fidelity_review=review_for(english), final=True)
                         ["sections"]["accuracy"]["checked_by"], ["rules", "model"])


class ConsistencyTests(unittest.TestCase):
    """REVIEW1 #15 to #19."""

    def test_a_red_verdict_always_shows_in_a_failing_section(self):
        # 15: a Short without its fixed tags.
        gate = subway_gate(subway_package(tags=SUBJECT_TAGS))
        self.assertEqual((gate["verdict"], gate["sections"]["tags"]["status"]), ("RED", "fail"))
        self.assertIn("missing_fixed_shorts_tags", gate["sections"]["tags"]["notes"])
        self.assertEqual(refresh_verdict_text(gate)["sections"]["tags"]["status"], "fail")
        # A fact reversed on the lead title, found after the title was accepted.
        title = "The Zenfone camera is excellent"
        package = {"title": title, "variants": [title], "description": ZENFONE_DESCRIPTION, "tags": ["zenfone review"],
                   "hashtags": []}
        gate = evaluate_package_quality(package, script=ZENFONE, creator_brief=ZENFONE_BRIEF)
        self.assertEqual((gate["verdict"], gate["sections"]["accuracy"]["status"]), ("RED", "failed"))
        rows = [row for row in gate["sections"]["accuracy"]["rejected"] if row["code"] == "factual_contradiction"]
        self.assertEqual([(row["kind"], row["text"]) for row in rows], [("title", title)])
        # A later stage that sets RED and names no issue: shown under format, never three passes.
        clean = subway_gate()
        self.assertEqual(clean["verdict"], "GREEN")
        later = refresh_verdict_text({**clean, "verdict": "RED"})
        self.assertEqual(later["sections"]["format"]["status"], "fail")
        self.assertTrue(later["sections"]["format"]["notes"])

    def test_every_red_result_of_the_attack_cases_has_a_failing_section(self):
        packages = {
            "wrong lead only": {**subway_package(), "title": HACKERS, "variants": [HACKERS]},
            "missing fixed tags": subway_package(tags=SUBJECT_TAGS),
            "no tags": subway_package(tags=[]),
            "empty description": subway_package(description=""),
            "rule-breaking description": subway_package(description="New York's subway floods in 36 hours."),
            "too many hashtags": subway_package(description=GOOD_PROSE + "\n\n" + " ".join(f"#tag{n}" for n in range(61))),
            "setting contradicted": {**subway_package(), "title": "Why New York City Subways Could Flood After Dark",
                                     "variants": ["Why New York City Subways Could Flood After Dark"]},
        }
        for label, package in packages.items():
            rejection = {"status": "reviewed", "items": [
                {"kind": "title", "text": package["title"], "verdict": "contradicted", "reason": "x"},
                supported("description", package["description"])]}
            for review_label, review in (("no review", None), ("supported", review_for(package)), ("rejected", rejection)):
                for final in (False, True):
                    with self.subTest(package=label, review=review_label, final=final):
                        gate = refresh_verdict_text(subway_gate(package, fidelity_review=review, final=final))
                        if gate["verdict"] == "RED":
                            sections = gate["sections"]
                            self.assertTrue(
                                sections["format"]["status"] == "fail" or sections["accuracy"]["status"] == "failed"
                                or sections["tags"]["status"] == "fail", sections)
                        else:
                            self.assertNotEqual(gate["sections"]["tags"]["status"], "fail")

    def test_the_fixed_tags_close_the_list(self):
        first, second, third = SUBJECT_TAGS
        orders = {
            "first": ["yt", "shorts", *SUBJECT_TAGS],
            "middle": [first, "shorts", "yt", second, third],
            "reversed": [*SUBJECT_TAGS, "shorts", "yt"],
            "duplicated": ["yt", *SUBJECT_TAGS, first, "yt", "shorts", "shorts"],
        }
        for label, tags in orders.items():
            with self.subTest(order=label):
                package = subway_package(tags=tags)
                gate = subway_gate(package)
                self.assertEqual(gate["verdict"], "GREEN")
                self.assertIn("fixed_tags_not_last", codes(gate["warnings"]))
                self.assertEqual(apply_quality_gate(package, gate)["tags"], [*SUBJECT_TAGS, "yt", "shorts"])
        # As the creator spelled them, still last.
        package = subway_package(tags=["YT", *SUBJECT_TAGS, "#Shorts"])
        self.assertEqual(apply_quality_gate(package, subway_gate(package))["tags"], [*SUBJECT_TAGS, "YT", "#Shorts"])
        # Already last: nothing is noted.
        self.assertNotIn("fixed_tags_not_last", codes(subway_gate()["warnings"]))

    def test_no_note_can_drop_the_fixed_tags_or_the_shorts_hashtag(self):
        package = subway_package()
        gate = subway_gate(package)
        named = [
            {"code": "unrelated_tag", "field": "tags", "severity": "warning", "tag": "yt", "message": "x"},
            {"code": "irrelevant_tag", "field": "tags", "severity": "warning", "tag": "shorts", "message": "x"},
            {"code": "irrelevant_hashtag", "field": "hashtags", "severity": "warning", "hashtag": "#shorts", "message": "x"},
        ]
        cleaned = apply_quality_gate(package, {**gate, "warnings": [*gate["warnings"], *named]})
        self.assertEqual(cleaned["tags"], [*SUBJECT_TAGS, "yt", "shorts"])
        self.assertEqual(cleaned["hashtags"], ["#newyork", "#subway", "#shorts"])
        self.assertEqual(cleaned["description"], GOOD_DESCRIPTION)

    def test_a_length_typed_with_its_unit_makes_a_short(self):
        brief = {key: value for key, value in SUBWAY_BRIEF.items() if key != "video_format"}
        for length, short in (("38 seconds", True), ("38s", True), ("0:38", True), ("1:30", True), ("2 minutes", True),
                              (38, True), ("38", True), ("4 minutes", False)):
            with self.subTest(duration_seconds=length):
                gate = evaluate_package_quality(subway_package(), script=SUBWAY,
                                                creator_brief={**brief, "duration_seconds": length},
                                                tag_evidence=evidence(SUBJECT_TAGS))
                self.assertEqual((gate["short_form"], gate["required_shorts_tags_checked"]), (short, short))
                filler = [item.get("tag") for item in gate["warnings"] if item["code"] == "platform_tag_filler"]
                self.assertEqual(filler, [] if short else ["yt", "shorts"])
                self.assertEqual(gate["sections"]["tags"]["fixed"], ["yt", "shorts"] if short else [])

    def test_the_chapter_lines_of_a_description_are_read(self):
        chapter = "The pumps were shut down by hackers and people were trapped"
        text = f"{GOOD_PROSE}\n\n0:05 {chapter}\n\n#newyork #subway #shorts"
        package = subway_package(description=text)
        self.assertEqual(description_chapter_labels(text), [chapter])
        self.assertEqual(description_hashtags(text), ["#newyork", "#subway", "#shorts"])
        self.assertEqual(description_review_text(text), text)
        self.assertEqual(description_prose(text), GOOD_PROSE)

        def reviewed_as(item_text: str) -> dict:
            review = review_for(subway_package())
            review["items"][-1]["text"] = item_text
            return subway_gate(package, fidelity_review=review, final=True)

        # A review that saw only the prose did not read the chapter line.
        gate = reviewed_as(description_prose(text))
        self.assertEqual(not_verified(gate), ("YELLOW", "not_verified", True))
        note = next(item for item in gate["warnings"] if item["code"] == "claims_not_verified")
        self.assertEqual(note["unverified"], [{"kind": "description", "text": chapter}])
        # One that was given the whole description did.
        for label, item_text in (("description_review_text", description_review_text(text)), ("as written", text)):
            with self.subTest(reviewed=label):
                gate = reviewed_as(item_text)
                self.assertEqual((gate["verdict"], gate["sections"]["accuracy"]["status"]), ("GREEN", "verified"))
        # A chapter line that is the script's own sentence needs a reader too (REVIEW3 C1).
        own = f"{GOOD_PROSE}\n\n0:05 Look at the tracks.\n\n#newyork #subway #shorts"
        review = review_for(subway_package())
        review["items"][-1]["text"] = description_prose(own)
        gate = subway_gate(subway_package(description=own), fidelity_review=review, final=True)
        self.assertEqual(not_verified(gate), ("YELLOW", "not_verified", True))
        review["items"][-1]["text"] = description_review_text(own)
        gate = subway_gate(subway_package(description=own), fidelity_review=review, final=True)
        self.assertEqual((gate["verdict"], gate["sections"]["accuracy"]["status"]), ("GREEN", "verified"))

    def test_a_chapter_line_that_breaks_a_rule_is_a_description_issue(self):
        text = f"{GOOD_PROSE}\n\n0:05 It floods in 36 hours\n\n#newyork #subway #shorts"
        gate = subway_gate(subway_package(description=text))
        self.assertEqual(gate["verdict"], "RED")
        found = {(item["code"], item["field"], item.get("checked_by")) for item in gate["issues"]}
        self.assertIn(("number_not_in_source", "description", "rules"), found)
        self.assertIn(("restricted_claim", "description", "rules"), found)
        self.assertEqual(gate["sections"]["accuracy"]["status"], "failed")

    def test_the_hashtag_line_of_a_description_is_read_by_the_hashtag_rules(self):
        text = f"{GOOD_PROSE}\n\n#newyork #WillYouTake #ytshorts #shorts"
        package = subway_package(description=text)
        gate = subway_gate(package)
        self.assertEqual(hashtag_notes(gate), {"#WillYouTake": "hashtag_fragment", "#ytshorts": "format_hashtag"})
        cleaned = apply_quality_gate(package, gate)
        self.assertEqual(cleaned["description"], f"{GOOD_PROSE}\n\n#newyork #shorts")
        self.assertEqual(cleaned["hashtags"], ["#newyork", "#subway", "#shorts"])

    def test_hashtags_are_counted_as_written_on_what_ships(self):
        def issue_codes(description: str, titles: list[str] | None = None, hashtags: list[str] | None = None) -> list[str]:
            titles = titles or GOOD_TITLES
            package = {"title": titles[0], "variants": list(titles), "description": description,
                       "tags": [*SUBJECT_TAGS, "yt", "shorts"], "hashtags": hashtags or []}
            return codes(subway_gate(package)["issues"])

        def with_tags(count: int) -> str:
            return GOOD_PROSE + "\n\n" + " ".join(f"#tag{number}" for number in range(count))

        self.assertEqual(issue_codes(with_tags(59)), [])
        self.assertEqual(issue_codes(with_tags(60)), [])
        self.assertEqual(issue_codes(with_tags(61)), ["too_many_hashtags"])
        # 19: the title that ships is counted, a refused candidate is not.
        self.assertEqual(issue_codes(with_tags(59), [GOOD_TITLES[0] + " #shorts #nyc", *GOOD_TITLES[1:]]),
                         ["too_many_hashtags"])
        self.assertEqual(issue_codes(with_tags(59), ["New York Subway Pumps Remove Ninety Million Gallons #a #b",
                                                     *GOOD_TITLES]), [])
        # The package's own hashtags are pasted under the description: counted, once.
        self.assertEqual(issue_codes(GOOD_PROSE, hashtags=[f"#tag{number}" for number in range(70)]),
                         ["too_many_hashtags"])
        self.assertEqual(issue_codes(with_tags(60), hashtags=["#tag0", "#tag1", "#tag2"]), [])
        # Occurrences, not different hashtags.
        self.assertEqual(issue_codes(GOOD_PROSE + "\n\n" + " ".join(["#subway"] * 61)), ["too_many_hashtags"])
        # "#1" and a link's "#fragment" are not hashtags.
        self.assertEqual(issue_codes(GOOD_PROSE + " We are #1. See https://example.com/page#section-2\n\n"
                                     + " ".join(f"#tag{number}" for number in range(60))), [])
        self.assertEqual(written_hashtags("We are #1 #shorts #shorts https://x.com/a#frag #top10"),
                         ["#shorts", "#shorts", "#top10"])


class OddInputTests(unittest.TestCase):
    """REVIEW1 #21: a wrong container type is read as empty; it never raises."""

    def test_thumbnail_texts_of_the_wrong_type(self):
        package = subway_package()
        for value in (5, 1.5, True, b"x", {"a": 1}):
            with self.subTest(thumbnail_texts=value):
                gate = subway_gate(package, thumbnail_texts=value, final=True, fidelity_review=review_for(package))
                self.assertEqual(gate["verdict"], "GREEN")
        # One string is one line, not its characters: it was silently unchecked.
        gate = subway_gate(package, thumbnail_texts=THUMBNAIL[0], final=True, fidelity_review=review_for(package))
        note = next(item for item in gate["warnings"] if item["code"] == "claims_not_verified")
        self.assertEqual(note["unverified"], [{"kind": "thumbnail", "text": THUMBNAIL[0]}])

    def test_tag_evidence_of_the_wrong_type(self):
        for value in ("junk", ["a"], 3, ("a",), b"x", {"selected_keywords": "junk"},
                      {"selected_keywords": 5, "search_demand": "x"}, {"search_demand": {"suggestions": ["x"]}},
                      {"search_demand": {"suggestions": {"q": [{"a": 1}]}}}):
            with self.subTest(tag_evidence=value):
                gate = evaluate_package_quality(subway_package(), script=SUBWAY, creator_brief=SUBWAY_BRIEF,
                                                tag_evidence=value)
                self.assertIn(gate["verdict"], {"GREEN", "YELLOW"})

    def test_a_brief_or_its_provenance_of_the_wrong_type(self):
        for value in ("brief", ["x"], 5, True):
            with self.subTest(creator_brief=value):
                self.assertIn("verdict", evaluate_package_quality(subway_package(), script=SUBWAY, creator_brief=value))
        for value in ("x", 5, ["a"], True, None):
            for brief in ({**SUBWAY_BRIEF, "field_provenance": value},
                          {**SUBWAY_BRIEF, "field_provenance": {"duration_seconds": value, "video_format": value}}):
                with self.subTest(field_provenance=brief["field_provenance"]):
                    gate = evaluate_package_quality(subway_package(), script=SUBWAY, creator_brief=brief,
                                                    tag_evidence=evidence(SUBJECT_TAGS))
                    self.assertEqual(gate["verdict"], "GREEN")

    def test_a_package_or_its_lists_of_the_wrong_type(self):
        gate = subway_gate()
        for value in (5, 1.5, True, None, "#a #b", {"a": 1}):
            with self.subTest(value=value):
                self.assertIn("verdict", subway_gate({**subway_package(), "hashtags": value}))
                self.assertIn("verdict", subway_gate({**subway_package(), "tags": value}))
                self.assertIn("quality_gate", apply_quality_gate({**subway_package(), "hashtags": value}, gate))
        for value in (None, "package", 5, []):
            with self.subTest(package=value):
                self.assertEqual(evaluate_package_quality(value, script=SUBWAY, creator_brief=SUBWAY_BRIEF)["verdict"], "RED")
                self.assertIn("quality_gate", apply_quality_gate(value, gate))

    def test_apply_with_a_gate_of_the_wrong_type(self):
        package = subway_package()
        for value in (None, "gate", 5, ["x"], True):
            with self.subTest(gate=value):
                cleaned = apply_quality_gate(package, value)
                self.assertEqual((cleaned["title"], cleaned["tags"]), (package["title"], package["tags"]))

    def test_review_lists_and_earlier_rows_of_the_wrong_type(self):
        package = subway_package()
        review = {"status": "reviewed", "irrelevant_tags": "junk", "irrelevant_hashtags": 5,
                  "items": [{"kind": ["title"], "text": "x"}, {"kind": {"a": 1}, "text": "x"}, 5, None,
                            {"kind": "title", "text": ["x"]}]}
        self.assertEqual(subway_gate(package, final=True, fidelity_review=review)["verdict"], "YELLOW")
        for value in ("junk", 5, [5, None, {"text": 5}, {"kind": "thumbnail"}]):
            with self.subTest(previously_rejected=value):
                gate = subway_gate(package, previously_rejected=value)
                self.assertEqual((gate["verdict"], gate["sections"]["accuracy"]["rejected"]), ("GREEN", []))
        self.assertIsNone(recount_tag_section(None, None, None))
        self.assertIn("sections", recount_tag_section(subway_gate(package), 5, "x"))


class TagSectionTests(unittest.TestCase):
    """REVIEW2 (tags) and the coordinator's round-2 additions to the result."""

    def test_only_the_tags_that_ship_are_counted(self):
        tags = ["new york subway", "subway pumps", "sunny day flooding"]
        research = {"selected_keywords": [
            tag_row("new york subway", state="searched"),
            tag_row("subway pumps", provenance="research_discovered", support=60, state="searched"),
            tag_row("sunny day flooding", provenance="research_discovered", support=65, state="searched"),
            *FIXED_ROWS]}
        package = subway_package(tags=[*tags, "yt", "shorts"])
        gate = subway_gate(package, tag_evidence=research)
        self.assertEqual(apply_quality_gate(package, gate)["tags"], ["new york subway", "yt", "shorts"])
        section = gate["sections"]["tags"]
        # "searched: 3" beside one shipped tag was the stale count.
        self.assertEqual((section["subject"], section["searched"], section["fixed"]), (1, 1, ["yt", "shorts"]))
        self.assertEqual(section["notes"], ["weak_research_tag_support"])

    def test_the_section_can_be_recounted_after_a_later_stage_changes_the_tags(self):
        tags = ["new york subway", "subway flooding", "city water pump"]
        research = {"selected_keywords": [
            tag_row("new york subway", state="searched"), tag_row("subway flooding", state="not_found"),
            tag_row("city water pump", state="not_asked"), *FIXED_ROWS]}
        gate = subway_gate(subway_package(tags=[*tags, "yt", "shorts"]), tag_evidence=research)
        before = gate["sections"]["tags"]
        self.assertEqual((before["subject"], before["searched"], before["not_found"], before["not_asked"]), (3, 1, 1, 1))
        recounted = recount_tag_section(gate, ["new york subway", "yt", "shorts"], research)
        after = recounted["sections"]["tags"]
        self.assertEqual((after["subject"], after["searched"], after["not_found"], after["not_asked"], after["status"]),
                         (1, 1, 0, 0, "pass"))
        self.assertEqual(after["fixed"], ["yt", "shorts"])
        # The verdict is left alone, and the gate passed in is not changed.
        self.assertEqual(recounted["verdict"], gate["verdict"])
        self.assertEqual(gate["sections"]["tags"]["subject"], 3)

    def test_a_tag_kept_without_a_suggestion_is_a_note_and_never_stops_green(self):
        package = subway_package()
        research = evidence(SUBJECT_TAGS, **{tag: "not_found" for tag in SUBJECT_TAGS})
        gate = subway_gate(package, tag_evidence=research, fidelity_review=review_for(package), final=True)
        section = gate["sections"]["tags"]
        self.assertEqual((gate["verdict"], gate["sections"]["accuracy"]["status"]), ("GREEN", "verified"))
        self.assertEqual((section["status"], section["not_found"], section["not_searched"], section["subject"]),
                         ("warn", 3, 3, 3))
        self.assertEqual(section["notes"], ["kept_without_search_suggestion"])
        refreshed = refresh_verdict_text(gate)
        self.assertEqual((refreshed["verdict"], refreshed["sections"]["tags"]["notes"]),
                         ("GREEN", ["kept_without_search_suggestion"]))
        # With every tag searched there is no such note.
        searched = subway_gate(package, tag_evidence=evidence(SUBJECT_TAGS, **{tag: "searched" for tag in SUBJECT_TAGS}))
        self.assertEqual((searched["sections"]["tags"]["status"], searched["sections"]["tags"]["notes"]), ("pass", []))

    def test_a_row_refused_earlier_stays_visible_and_decides_nothing(self):
        package = subway_package()
        earlier = [
            {"kind": "thumbnail", "text": "SUBWAY FLOODED", "code": "restricted_claim",
             "reason": "The restrictions ask for could."},
            {"kind": "thumbnail", "text": "SUBWAY FLOODED", "code": "restricted_claim", "reason": "The same row again."},
        ]
        review = review_for(package, THUMBNAIL)
        plain = subway_gate(package, fidelity_review=review, final=True, thumbnail_texts=THUMBNAIL)
        gate = subway_gate(package, fidelity_review=review, final=True, thumbnail_texts=THUMBNAIL,
                           previously_rejected=earlier)
        self.assertEqual(gate["sections"]["accuracy"]["rejected"], [
            {"kind": "thumbnail", "text": "SUBWAY FLOODED", "code": "restricted_claim",
             "reason": "The restrictions ask for could.", "replaced": True}])
        self.assertEqual((gate["verdict"], gate["sections"]["accuracy"]["status"], limiting(gate)),
                         (plain["verdict"], plain["sections"]["accuracy"]["status"], limiting(plain)))
        self.assertEqual(gate["verdict"], "GREEN")
        # Beside a line that is refused now: the current rows first, unmarked.
        refused_now = ["SUBWAY FLOODS IN 36 HOURS"]
        gate = subway_gate(package, fidelity_review=review_for(package, refused_now), final=True,
                           thumbnail_texts=refused_now, previously_rejected=earlier)
        rows = gate["sections"]["accuracy"]["rejected"]
        self.assertEqual([(row["text"], row.get("replaced")) for row in rows if row["text"] == "SUBWAY FLOODED"],
                         [("SUBWAY FLOODED", True)])
        self.assertTrue(all("replaced" not in row for row in rows if row["text"] == refused_now[0]))
        self.assertEqual(gate["verdict"], "YELLOW")

    def test_the_result_says_which_stage_it_is_and_whether_it_is_a_short(self):
        package = subway_package()
        self.assertEqual(subway_gate(package)["stage"], "intermediate")
        self.assertEqual(subway_gate(package, final=True)["stage"], "final")
        self.assertIs(subway_gate(package)["short_form"], True)
        long_form = evaluate_package_quality(package, script=SUBWAY,
                                             creator_brief={**SUBWAY_BRIEF, "video_format": "tutorial",
                                                            "duration_seconds": 600})
        self.assertIs(long_form["short_form"], False)
