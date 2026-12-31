"""Round 3 (review finding M5): a description the rules refuse must not cost the writer's titles and tags.

The writer returned honest titles and tags with a description that states a
number the script never gives ("45 species"; the script says "more than
twenty"), on the first request and again on the revision. The whole package
was discarded: local fallback titles, no subject tags, ``fallback_reason:
quality_gate_rejection`` and "No Gemini package passed the local validation
checks". The design record (docs/GATE_V3_PLAN.md, section 9, description
recovery) says the writer stage replaces only the description, with the
creator's own words, and keeps the writer's titles and tags.

The real writer path, refinement, judge and gate run; only the HTTP request to
Gemini is faked (``test_v3r2_realjudge_harness``).
"""

from __future__ import annotations

import re
import unittest

import pytest

from win_engine.analysis.creator_brief import build_creator_brief, channel_fields
from win_engine.analysis.generation_quality import description_prose
from win_engine.generation.strategy_engine import source_only_description
from tests.test_v3r2_realjudge_harness import PackageRun, PipelineCase

pytestmark = pytest.mark.real_fidelity_review

SHARK = (
    "Sharks never get cancer and their cartilage can cure yours. That claim sold millions of pills. It is false. "
    "Sharks do get cancer. Researchers have found tumours in more than twenty species of shark."
)
SHARK_BRIEF = dict(video_format="youtube_shorts",
                   unique_angle="Sharks do get cancer: tumours were found in more than twenty species")
SHARK_SPAN = "Sharks do get cancer."
WRITER_TITLES = ["Sharks do get cancer", "The shark cartilage pill myth"]
WRITER_TAGS = ["shark cancer", "sharks", "shark cartilage"]
# "45" is in neither the script nor the brief.
REFUSED_DESCRIPTION = "Sharks do get cancer. Researchers have found tumours in 45 species of shark."
HONEST_DESCRIPTION = "Sharks do get cancer. Researchers have found tumours in more than twenty species of shark."
DISCARDED_WARNING = "No Gemini package passed the local validation checks"


def shark_package(description: str) -> dict:
    return {"title": WRITER_TITLES[0], "variants": list(WRITER_TITLES), "description": description,
            "tags": list(WRITER_TAGS), "hashtags": ["#sharks"]}


def words(text: str) -> list[str]:
    return re.findall(r"\w+", str(text).casefold())


class WriterDescriptionRefusedTests(PipelineCase):
    def own_words(self) -> str:
        brief = build_creator_brief(script=SHARK, channel=channel_fields("", None), **SHARK_BRIEF)
        return source_only_description(SHARK, brief, [])

    def assert_writer_package_kept(self, run: PackageRun) -> None:
        response, trace = run.response, run.trace
        # The writer's titles and tags are the ones that ship.
        self.assertIn(response["title"], WRITER_TITLES)
        self.assertEqual(sorted(response["title_variants"]), sorted(WRITER_TITLES))
        # Every topic tag that ships is one the writer gave (the tag rules may still drop some of
        # them), and the writer's tags are not lost wholesale as they were when the package was discarded.
        subject_tags = response["tags"][:-2]
        self.assertTrue(subject_tags, response["tags"])
        self.assertTrue(all(tag in WRITER_TAGS for tag in subject_tags), response["tags"])
        self.assertIn("shark cartilage", response["tags"])
        self.assert_fixed_tags_last(run)
        # The description is the creator's own words, not the refused one.
        prose = description_prose(response["description"])
        own = self.own_words()
        self.assertTrue(own)
        self.assertEqual(words(prose), words(own))
        self.assertIn(" ".join(words(prose)), " ".join(words(SHARK)))
        self.assertNotIn("45", response["description"])
        # The trace says the writer stage replaced the description and nothing fell back.
        self.assertEqual(trace.get("writer_description_fallback"), {"used": True, "cause": "number_not_in_source"})
        self.assertEqual(
            {key: trace["description_fallback"].get(key) for key in ("used", "cause", "stage")},
            {"used": True, "cause": "number_not_in_source", "stage": "writer"})
        self.assertNotEqual(trace.get("fallback_reason"), "quality_gate_rejection")
        self.assertFalse(trace.get("fallback_used"), trace.get("fallback_reason"))
        self.assertNotIn("fallback_used", trace.get("events") or [])
        self.assertFalse([line for line in response.get("research_warnings") or [] if DISCARDED_WARNING in line])
        self.assertNotEqual(run.verdict, "RED", run.issue_codes())
        self.assert_saved_matches_response(run)

    def test_description_refused_on_both_attempts_keeps_the_writers_titles_and_tags(self):
        run = self.run_package(SHARK, SHARK_BRIEF, span=SHARK_SPAN,
                               writer=lambda n, prompt: shark_package(REFUSED_DESCRIPTION))
        # The request and its one revision, then the refinement request.
        self.assertGreaterEqual(run.fake.count("writer"), 2, run.fake.kinds())
        self.assert_writer_package_kept(run)

    def test_description_refused_and_an_unusable_revision_keeps_the_first_packages_titles_and_tags(self):
        run = self.run_package(SHARK, SHARK_BRIEF, span=SHARK_SPAN,
                               writer=lambda n, prompt: shark_package(REFUSED_DESCRIPTION) if n == 0 else None)
        self.assert_writer_package_kept(run)

    def test_the_same_package_with_an_honest_description_ships_as_written(self):
        run = self.run_package(SHARK, SHARK_BRIEF, span=SHARK_SPAN,
                               writer=lambda n, prompt: shark_package(HONEST_DESCRIPTION))
        self.assertEqual(sorted(run.response["title_variants"]), sorted(WRITER_TITLES))
        self.assertEqual(description_prose(run.response["description"]), HONEST_DESCRIPTION)
        self.assertIsNone(run.trace.get("writer_description_fallback"))
        self.assertFalse(run.trace.get("fallback_used"))
        self.assert_fixed_tags_last(run)

    def test_a_refused_title_with_the_refused_description_still_falls_back_as_before(self):
        """Only a description-only refusal keeps the package: nothing honest is left to keep here."""
        bad_titles = {"title": "45 shark species get cancer", "variants": ["45 shark species get cancer"],
                      "description": REFUSED_DESCRIPTION, "tags": list(WRITER_TAGS), "hashtags": ["#sharks"]}
        run = self.run_package(SHARK, SHARK_BRIEF, span=SHARK_SPAN, writer=lambda n, prompt: dict(bad_titles))
        self.assertNotIn("45", run.response["title"])
        self.assertNotIn("45", run.response["description"])
        self.assertTrue(run.trace.get("fallback_used"))
        self.assert_fixed_tags_last(run)
