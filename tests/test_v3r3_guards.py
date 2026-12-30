"""Round 3 guards: three changes the round-2 tests let through (REVIEW4, finding A8).

Each test here fails when one small piece of the package stage is broken on
purpose:

* ``seo_generator._fixed_tags_last`` handing its input back unchanged;
* ``fidelity_judge.rejected_texts(review, "thumbnail")`` always answering
  with an empty set;
* a Short leaving the final gate without the owner's fixed tags ``yt`` and
  ``shorts``, or with them anywhere but last.

Nothing reaches the network: the gate is called for real, and the one stage
test stubs the writer and the model review.
"""

from __future__ import annotations

import unittest
from unittest.mock import patch

from win_engine.analysis.creator_brief import build_creator_brief, channel_fields
from win_engine.analysis.generation_quality import apply_quality_gate, evaluate_package_quality
from win_engine.feedback.history_store import HistoryStore
from win_engine.generation import seo_generator
from win_engine.llm import fidelity_judge, gemini_client

FIXED = ["yt", "shorts"]

SUBWAY = (
    "If every human vanished, New York's subway could start flooding on a perfectly sunny day. Look at the tracks. "
    "Water seeps in, even when it isn't raining. On a typical day, the pumps pull out about thirteen million gallons. "
    "As parts of the power grid fail, and pumps shut down, that water starts to collect. Above ground, traffic lights "
    "go dark. Over the years, plants take root in cracks nobody comes back to seal. The city looked like it ran "
    "itself. Millions of people were keeping it that way."
)
ANGLE = ("New York's subway could flood on a sunny day, because pumps remove about 13 million gallons "
         "of water on a typical day")
RESTRICTIONS = "Say could start flooding. Do not give hours or days until it floods."
SUBWAY_BRIEF = {
    "content": SUBWAY, "unique_angle": ANGLE, "claim_restrictions": RESTRICTIONS,
    "exact_quote": "", "on_screen_text": "", "video_format": "youtube_shorts", "duration_seconds": 38.0,
}
TITLES = ["Why NYC Subways Could Flood on a Sunny Day", "What Happens When New York Subways Flood on a Sunny Day?"]
PROSE = (
    "On a typical day, New York City pumps about thirteen million gallons of water out of the subway. "
    "What happens when those pumps finally go dark?"
)
GROUNDED = ["new york subway flooding", "subway flooding"]
OFF_TOPIC = "football highlights"


def fixed_last_once(tags: list[str]) -> bool:
    """True when the list ends with yt, shorts and holds neither anywhere else, in any letter case."""

    return tags[-2:] == FIXED and not [tag for tag in tags[:-2] if str(tag).casefold() in FIXED]


class FixedTagsLastTests(unittest.TestCase):
    """seo_generator._fixed_tags_last: the last word on a Short's tags before they ship."""

    def test_the_review_example(self):
        self.assertEqual(seo_generator._fixed_tags_last(["a", "Shorts", "yt", "b"], True), ["a", "b", "yt", "shorts"])

    def test_a_short_gets_both_fixed_tags_once_lower_case_and_last(self):
        cases = {
            "absent": (["a", "b"], ["a", "b"]),
            "empty": ([], []),
            "only the fixed pair, reversed": (["shorts", "yt"], []),
            "one of them": (["a", "yt", "b"], ["a", "b"]),
            "first": (["yt", "shorts", "a", "b"], ["a", "b"]),
            "repeated and in capitals": (["YT", "a", "Shorts", "yt", "b", "SHORTS"], ["a", "b"]),
        }
        for name, (given, others) in cases.items():
            with self.subTest(case=name):
                before = list(given)
                shipped = seo_generator._fixed_tags_last(given, True)
                self.assertEqual(shipped, [*others, "yt", "shorts"])
                self.assertTrue(fixed_last_once(shipped))
                self.assertEqual(given, before, "the caller's list is not changed in place")

    def test_the_other_tags_keep_their_order_and_spelling(self):
        shipped = seo_generator._fixed_tags_last(["Zebra Crossing", "yt", "apple pie", "NYC Subway", "shorts"], True)
        self.assertEqual(shipped, ["Zebra Crossing", "apple pie", "NYC Subway", "yt", "shorts"])

    def test_a_long_video_gets_nothing_added_and_nothing_moved(self):
        for given in (["a", "b"], [], ["kettle descaling", "how to descale a kettle"]):
            with self.subTest(tags=given):
                shipped = seo_generator._fixed_tags_last(given, False)
                self.assertEqual(shipped, given)
                self.assertFalse({"yt", "shorts"} & {tag.casefold() for tag in shipped})
                self.assertIsNot(shipped, given)


def review_item(kind: str, text: str, verdict: str, reason: str) -> dict:
    return {"kind": kind, "text": text, "verdict": verdict, "claim": "", "reason": reason,
            "source_span": "", "span_verified": verdict == "supported"}


class RejectedThumbnailTextsTests(unittest.TestCase):
    """fidelity_judge.rejected_texts: a thumbnail line the review refused is reported as refused."""

    LINE = "SUBWAY FLOODS IN 36 HOURS"
    KEPT = "NO HUMANS. NO PUMPS."
    WHY = "The script gives no number of hours."

    def review(self, verdict: str = "contradicted", *, reason: str | None = None, status: str = "reviewed") -> dict:
        return {
            "status": status, "reason": "", "model": "test",
            "items": [
                review_item("title", TITLES[0], "supported", ""),
                review_item("description", PROSE, "supported", ""),
                review_item("thumbnail", self.KEPT, "supported", ""),
                review_item("thumbnail", self.LINE, verdict, self.WHY if reason is None else reason),
            ],
            "irrelevant_tags": [], "irrelevant_hashtags": [], "provider_call": {},
        }

    def test_every_rejecting_verdict_on_a_thumbnail_line_is_reported(self):
        self.assertEqual(sorted(fidelity_judge.REJECTING_VERDICTS), ["contradicted", "misleading", "unsupported"])
        for verdict in sorted(fidelity_judge.REJECTING_VERDICTS):
            with self.subTest(verdict=verdict):
                self.assertEqual(fidelity_judge.rejected_texts(self.review(verdict), "thumbnail"), {self.LINE})

    def test_the_rejection_stands_when_the_rest_of_the_review_went_unanswered(self):
        review = self.review(status="unavailable")
        self.assertEqual(fidelity_judge.rejected_texts(review, "thumbnail"), {self.LINE})

    def test_only_the_thumbnail_kind_and_only_a_rejection_with_a_reason(self):
        review = self.review()
        self.assertEqual(fidelity_judge.rejected_texts(review, "title"), set())
        self.assertEqual(fidelity_judge.rejected_texts(review, "description"), set())
        self.assertEqual(fidelity_judge.rejected_texts(self.review("supported"), "thumbnail"), set())
        self.assertEqual(fidelity_judge.rejected_texts(self.review(reason="  "), "thumbnail"), set())
        self.assertEqual(fidelity_judge.rejected_texts(None, "thumbnail"), set())

    def test_the_gate_lists_that_line_as_rejected_and_not_the_supported_one(self):
        package = {"title": TITLES[0], "variants": TITLES, "description": PROSE + "\n\n#newyork #subway #shorts",
                   "tags": [*GROUNDED, *FIXED], "hashtags": ["#newyork", "#subway", "#shorts"]}
        review = self.review()
        review["items"].insert(1, review_item("title", TITLES[1], "supported", ""))
        review["items"][2]["text"] = package["description"]
        gate = evaluate_package_quality(package, script=SUBWAY, creator_brief=SUBWAY_BRIEF, fidelity_review=review,
                                        thumbnail_texts=[self.KEPT, self.LINE], final=True)
        refused = {row["text"] for row in gate["sections"]["accuracy"]["rejected"] if row["kind"] == "thumbnail"}
        self.assertEqual(refused, fidelity_judge.rejected_texts(review, "thumbnail"))
        self.assertEqual(refused, {self.LINE})


class FixedTagsAfterTheGateTests(unittest.TestCase):
    """A Short's tags after the real gate and the shipping step: yt and shorts, once, last."""

    def gate(self, tags: list[str]) -> tuple[dict, dict]:
        package = {"title": TITLES[0], "variants": TITLES, "description": PROSE + "\n\n#newyork #subway #shorts",
                   "tags": list(tags), "hashtags": ["#newyork", "#subway", "#shorts"]}
        return package, evaluate_package_quality(package, script=SUBWAY, creator_brief=SUBWAY_BRIEF, final=True)

    def shipped(self, tags: list[str]) -> tuple[dict, list[str], list[str]]:
        """The gate's result, the tags it hands back and what seo_generator then ships (its line after the gate)."""

        package, gate = self.gate(tags)
        gated = apply_quality_gate(package, gate)["tags"]
        return gate, gated, seo_generator._fixed_tags_last(list(gated), bool(gate.get("short_form")))

    def test_the_gate_reads_the_package_as_a_short_and_drops_the_off_topic_tag(self):
        gate, gated, _ = self.shipped([*GROUNDED, OFF_TOPIC, *FIXED])
        self.assertIs(gate["short_form"], True)
        dropped = [item.get("tag") for item in gate["warnings"] if item.get("field") == "tags" and item.get("removed")]
        self.assertEqual(dropped, [OFF_TOPIC])
        self.assertEqual(gated, [*GROUNDED, *FIXED])

    def test_fixed_tags_are_present_once_and_last_whatever_the_gate_dropped_or_moved(self):
        cases = {
            "in place, one tag dropped": ([*GROUNDED, OFF_TOPIC, *FIXED], GROUNDED),
            "first, one tag dropped": ([*FIXED, *GROUNDED, OFF_TOPIC], GROUNDED),
            "in the middle and in capitals": (["Shorts", GROUNDED[0], "yt", OFF_TOPIC, GROUNDED[1]], GROUNDED),
            "reversed": ([*GROUNDED, "shorts", "yt"], GROUNDED),
            "repeated": (["yt", *GROUNDED, "shorts", "yt", "shorts"], GROUNDED),
            "absent, one tag dropped": ([*GROUNDED, OFF_TOPIC], GROUNDED),
            "absent, every tag dropped": ([OFF_TOPIC, "minecraft speedrun"], []),
            "only the fixed pair left": ([*FIXED, OFF_TOPIC], []),
        }
        for name, (tags, others) in cases.items():
            with self.subTest(case=name):
                _, gated, shipped = self.shipped(tags)
                self.assertEqual(shipped, [*others, *FIXED])
                self.assertTrue(fixed_last_once(shipped))
                self.assertNotIn(OFF_TOPIC, gated)
                # What the gate itself promises: the fixed tags it was given close its list, in order.
                given_fixed = [tag for tag in FIXED if tag in {item.casefold() for item in tags}]
                self.assertEqual([tag.casefold() for tag in gated][len(gated) - len(given_fixed):], given_fixed)

    def test_a_short_given_no_fixed_tags_still_ships_with_them(self):
        # The input that kills "_fixed_tags_last returns its input": the gate hands back a list without them.
        _, gated, shipped = self.shipped([*GROUNDED, OFF_TOPIC])
        # Whether or not the gate adds them itself, the grounded tags keep their order and the pair ships last.
        self.assertEqual([tag for tag in gated if tag.casefold() not in FIXED], GROUNDED)
        self.assertEqual(shipped, [*GROUNDED, *FIXED])


class Reviewer:
    """A model review that supports every item it is sent."""

    def __call__(self, *, titles, description, thumbnail_texts, tags=None, hashtags=None, **_):
        items = [{**item, "verdict": "supported", "claim": "", "reason": "", "source_span": "", "span_verified": True}
                 for item in fidelity_judge._collect_items(titles, description, thumbnail_texts)]
        return {
            "status": "reviewed", "reason": "", "model": "test-reviewer", "items": items,
            "irrelevant_tags": [], "irrelevant_hashtags": [],
            "label_review": {"tags_sent": len(tags or []), "tags_judged": len(tags or []),
                             "hashtags_sent": len(hashtags or []), "hashtags_judged": len(hashtags or [])},
            "provider_call": {"status": "ok", "attempts": 1, "retries": 0, "retry_reasons": [],
                              "purpose": "fidelity_review", "model_version": "review-model-001"},
        }


class FixedTagsThroughTheStageTests(unittest.TestCase):
    """The package stage itself: whatever the gate hands back, a Short ships with yt and shorts last."""

    WRITER = {
        "title": "What if humans vanished? NYC's subway could flood on a sunny day",
        "variants": ["What if humans vanished? NYC's subway could flood on a sunny day", TITLES[0]],
        "description": (
            "If every human vanished, New York's subway could start flooding on a perfectly sunny day. Water seeps "
            "into the tunnels even when it isn't raining, and on a typical day the pumps pull out about thirteen "
            "million gallons."
        ),
        "tags": ["new york subway", "subway flooding", "nyc subway"],
        "hashtags": ["#NewYork", "#Subway"],
    }

    def run_stage(self, *, gate_strips_fixed_tags: bool) -> dict:
        real_gate = seo_generator.apply_quality_gate

        def without_fixed(package, gate):
            cleaned = real_gate(package, gate)
            cleaned["tags"] = [tag for tag in cleaned.get("tags") or [] if str(tag).casefold() not in FIXED]
            return cleaned

        brief = build_creator_brief(
            script=SUBWAY, channel=channel_fields("", None), video_format="youtube_shorts", unique_angle=ANGLE,
            claim_restrictions=RESTRICTIONS, thumbnail_idea="Sunny street above a flooded station: NO HUMANS. NO PUMPS.",
        )
        research = {"history_store": HistoryStore(":memory:"), "youtube_results": [], "entity_signals": [],
                    "top_opportunities": [], "upload_timing": {}, "thumbnail_intelligence": {}, "keyword_signals": [],
                    "keyword_research": {}}
        with patch("win_engine.generation.strategy_engine.write_multilang_packages_with_source",
                   return_value=({"english": dict(self.WRITER)}, "gemini")), \
             patch("win_engine.generation.strategy_engine.last_generation_diagnostics", return_value={}), \
             patch.object(gemini_client, "is_available", return_value=True), \
             patch("win_engine.generation.quality_refinement.generate_one", return_value=None), \
             patch.object(fidelity_judge, "review_package_fidelity", side_effect=Reviewer()), \
             patch.object(seo_generator, "apply_quality_gate",
                          side_effect=without_fixed if gate_strips_fixed_tags else real_gate):
            return seo_generator.generate_seo_suggestions(SUBWAY, research, context={
                "language": "english", "video_language": "english", "region": "global", "creator_brief": brief,
            })

    def test_a_short_ships_with_the_fixed_tags_last(self):
        tags = self.run_stage(gate_strips_fixed_tags=False)["tags"]
        self.assertTrue(fixed_last_once(tags), tags)

    def test_a_gate_that_hands_back_no_fixed_tags_cannot_take_them_off_a_short(self):
        tags = self.run_stage(gate_strips_fixed_tags=True)["tags"]
        self.assertTrue(fixed_last_once(tags), tags)
        self.assertGreater(len(tags), 2, "the subject tags still ship before them")
