"""The owner's six approved upload packages pass the rules exactly as written.

Each package in ``tests/fixtures/approved_upload_packages.json`` is a copy of
what the owner approved by hand for the 24 to 26 December uploads: the spec
(script and brief), the title and its alternatives, the description with its
credit lines, the tags and the hashtags. A tool that refuses or trims honest
copy is a tool the owner stops trusting, so nothing here may be refused,
dropped or reordered: three of these descriptions used to be RED for the
"4.0" of a "CC BY 4.0" credit, ``#whatif`` was dropped as a sentence
fragment, and tags such as "childhood friends" were dropped as unrelated.
"""

from __future__ import annotations

import json
import unittest
from pathlib import Path

from win_engine.analysis.generation_quality import (
    apply_quality_gate,
    description_review_text,
    evaluate_package_quality,
)
from win_engine.analysis.source_fidelity import fidelity_findings, source_is_hypothetical

PACKAGES = json.loads((Path(__file__).parent / "fixtures" / "approved_upload_packages.json").read_text(encoding="utf-8"))
HYPOTHETICAL = {"santa-32-years", "chennai-snow", "humans-disappeared"}
# The live run of 24 December: copy the rules or the review refused on the Santa script, all of it honest.
SANTA_TITLES = (
    "How long it takes a teleporting Santa to visit a billion doors",
    "Nine thousand deliveries a second with a teleporting sleigh",
    "The math of a teleporting Santa taking one second per door",
)
SANTA_DESCRIPTION = ("Give Santa a sleigh that can teleport, and he'd still be late. "
                     "See the simple math of a billion doors and a teleporting sleigh.")


def source_of(name: str) -> tuple[str, dict]:
    spec = dict(PACKAGES[name]["spec"])
    script = spec.pop("script")
    return script, {**spec, "content": script}


def package_of(name: str) -> dict:
    item = PACKAGES[name]
    titles = [item["title"], *item["other_titles"]]
    return {"title": titles[0], "variants": titles, "description": item["description"],
            "tags": list(item["tags"]), "hashtags": list(item["hashtags"])}


def full_review(package: dict) -> dict:
    """A model review that read everything and quoted the script for each text."""

    def item(kind: str, text: str) -> dict:
        return {"kind": kind, "text": text, "verdict": "supported", "claim": text, "reason": "The script says this.",
                "source_span": "quoted from the script", "span_verified": True}

    items = [item("title", title) for title in package["variants"]]
    items.append(item("description", description_review_text(package["description"])))
    return {"status": "reviewed", "reason": "", "model": "test", "items": items,
            "irrelevant_tags": [], "irrelevant_hashtags": [], "provider_call": {}}


class ApprovedPackagesTests(unittest.TestCase):
    def test_the_fixture_holds_the_six_packages(self):
        self.assertEqual(sorted(PACKAGES), sorted([
            "santa-32-years", "chennai-snow", "humans-disappeared", "im-good", "two-cups", "hide-and-seek",
        ]))
        for name in PACKAGES:
            with self.subTest(package=name):
                script, brief = source_of(name)
                self.assertEqual(source_is_hypothetical(script, brief), name in HYPOTHETICAL)
                self.assertTrue({"yt", "shorts"} <= set(PACKAGES[name]["tags"]))

    def test_the_rules_refuse_no_title_and_no_description(self):
        for name, item in PACKAGES.items():
            script, brief = source_of(name)
            for title in [item["title"], *item["other_titles"]]:
                with self.subTest(package=name, title=title):
                    self.assertEqual(fidelity_findings(title, script=script, brief=brief, kind="title"), [])
            with self.subTest(package=name, text="description"):
                # With its source line and its credit lines, as it is pasted into YouTube.
                self.assertEqual(fidelity_findings(item["description"], script=script, brief=brief, kind="description"), [])

    def test_each_package_is_green_with_a_full_review_and_nothing_is_dropped(self):
        for name in PACKAGES:
            with self.subTest(package=name):
                script, brief = source_of(name)
                package = package_of(name)
                gate = evaluate_package_quality(package, script=script, creator_brief=brief,
                                                fidelity_review=full_review(package), final=True)
                self.assertEqual(gate["issues"], [])
                self.assertEqual(gate["rejected_candidates"], [])
                self.assertEqual(gate["verdict"], "GREEN", gate["summary"])
                self.assertEqual({key: value["status"] for key, value in gate["sections"].items()},
                                 {"format": "pass", "accuracy": "verified", "tags": "pass"})
                self.assertEqual(gate["sections"]["tags"]["fixed"], ["yt", "shorts"])
                self.assertTrue(gate["required_shorts_tags_checked"])
                # No tag and no hashtag is noted for dropping.
                self.assertEqual([note for note in gate["warnings"] if note.get("tag") or note.get("hashtag")], [])
                shipped = apply_quality_gate(package, gate)
                self.assertEqual(shipped["tags"], package["tags"])
                self.assertEqual(shipped["tags"][-2:], ["yt", "shorts"])
                self.assertEqual(shipped["hashtags"], package["hashtags"])
                self.assertEqual(shipped["description"], package["description"])
                self.assertEqual(shipped["variants"], package["variants"])

    def test_without_a_review_each_is_only_unverified_never_refused(self):
        for name in PACKAGES:
            with self.subTest(package=name):
                script, brief = source_of(name)
                package = package_of(name)
                gate = evaluate_package_quality(package, script=script, creator_brief=brief, final=True)
                self.assertEqual(gate["issues"], [])
                self.assertEqual(gate["rejected_candidates"], [])
                self.assertEqual(gate["verdict"], "YELLOW")
                self.assertEqual(gate["sections"]["accuracy"]["not_verified_reason"], "no_review")
                limiting = {note["code"] for note in gate["warnings"] if note.get("severity") == "warning"}
                self.assertEqual(limiting, {"claims_not_verified"})
                # The stage before the review reads format and rules only, and finds nothing.
                early = evaluate_package_quality(package, script=script, creator_brief=brief)
                self.assertEqual((early["verdict"], early["stage"], early["issues"]), ("GREEN", "intermediate", []))

    def test_a_quote_package_whose_title_and_description_are_the_quote_needs_no_review(self):
        # The exact quote as the title and as the whole description: the creator's own words.
        for name in ("im-good", "two-cups", "hide-and-seek"):
            with self.subTest(package=name):
                script, brief = source_of(name)
                quote = brief["exact_quote"]
                package = {"title": quote, "variants": [quote], "description": f"{quote}\n\n#quotes #shorts",
                           "tags": PACKAGES[name]["tags"], "hashtags": ["#quotes", "#shorts"]}
                gate = evaluate_package_quality(package, script=script, creator_brief=brief, final=True)
                self.assertEqual(gate["sections"]["accuracy"]["status"], "verified")
                self.assertNotIn("claims_not_verified", {note["code"] for note in gate["warnings"]})


class SantaLiveRunTests(unittest.TestCase):
    """ROUND1_FINDINGS L1: a teleporting Santa is nobody's idea of a news report."""

    def test_the_refused_santa_copy_passes_the_rules(self):
        script, brief = source_of("santa-32-years")
        for title in SANTA_TITLES:
            with self.subTest(title=title):
                self.assertEqual(fidelity_findings(title, script=script, brief=brief, kind="title"), [])
        self.assertEqual(fidelity_findings(SANTA_DESCRIPTION, script=script, brief=brief, kind="description"), [])
        package = {"title": SANTA_TITLES[0], "variants": list(SANTA_TITLES), "description": SANTA_DESCRIPTION,
                   "tags": PACKAGES["santa-32-years"]["tags"], "hashtags": ["#santa", "#shorts"]}
        gate = evaluate_package_quality(package, script=script, creator_brief=brief,
                                        fidelity_review=full_review(package), final=True)
        self.assertEqual((gate["verdict"], gate["issues"], gate["rejected_candidates"]), ("GREEN", [], []))

    def test_wrong_santa_copy_is_still_refused(self):
        script, brief = source_of("santa-32-years")
        for title, code in (("Santa needs 320 years to visit every door", "number_not_in_source"),
                            ("Santa needs 32 hours for a billion doors", "number_not_in_source"),
                            ("Santa is not real: the maths proves it", "restricted_claim")):
            with self.subTest(title=title):
                found = [item["code"] for item in fidelity_findings(title, script=script, brief=brief, kind="title")]
                self.assertIn(code, found)

    def test_a_realistic_imagined_event_still_needs_its_what_if(self):
        script, brief = source_of("chennai-snow")
        found = [item["code"] for item in fidelity_findings(
            "Snow in Chennai transforming Marina Beach for Christmas", script=script, brief=brief, kind="title")]
        self.assertEqual(found, ["hypothetical_stated_as_fact"])
