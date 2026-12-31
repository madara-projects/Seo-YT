"""Round 3 wiring of the package stage to the review: thumbnail lines with their titles, tags on probation.

* Each thumbnail line sent to the model review is sent with the title it
  sits beside (``thumbnail_titles``): the title carries the what-if framing.
* Every subject tag, the tags on probation included, is in the tags the one
  review reads; the final gate keeps a probation tag only when the review
  read it. When it drops one, the tags, their evidence, the tag counts and
  the hashtag line all follow, and yt and shorts stay last.
* The second review request (the script's opening put in for a refused
  description) sends no tags and no hashtags.
"""

from __future__ import annotations

import unittest

from win_engine.analysis.generation_quality import description_prose
from win_engine.generation import seo_generator
from tests.test_v3r2_pipeline_stage import (
    CREATOR_LINE, HIDE_AND_SEEK, HIDE_BRIEF, HIDE_QUOTE, SUBWAY, SUBWAY_BRIEF, SUBWAY_DESCRIPTION, SUBWAY_OPENING,
    SUNNY, VANISHED, Reviewer, run, subway_writer,
)

PROBATION = ["childhood friend quotes", "growing apart from friends"]


def hide_and_seek(reviewer):
    writer = {"title": HIDE_QUOTE, "variants": [HIDE_QUOTE, "You just stopped looking for me."],
              "description": f"“{HIDE_QUOTE}”", "tags": list(PROBATION), "hashtags": ["#quotes", "#friendship"]}
    return run(HIDE_AND_SEEK, HIDE_BRIEF, writer, reviewer=reviewer)


class ThumbnailTitlesTests(unittest.TestCase):
    def test_every_line_sent_to_the_review_is_sent_with_its_title(self):
        reviewer = Reviewer()
        response = run(SUBWAY, SUBWAY_BRIEF, subway_writer(), reviewer=reviewer)
        sent, beside = reviewer.calls[0]["thumbnail_texts"], reviewer.thumbnail_titles[0]
        self.assertTrue(sent)
        self.assertEqual(set(beside), set(sent))
        self.assertTrue(set(beside.values()) <= {VANISHED, SUNNY}, beside)
        # The creator's own line sits on package A; a line cut from a title sits beside that title.
        first = response["title_thumbnail_packages"][0]
        self.assertEqual((first["thumbnail_text"], beside[CREATOR_LINE]), (CREATOR_LINE, first["title"]))
        self.assertEqual(beside["WHY NYC SUBWAYS COULD FLOOD"], SUNNY)
        for package in response["title_thumbnail_packages"]:
            if package["thumbnail_text"]:
                self.assertEqual(beside[package["thumbnail_text"]], package["title"])

    def test_the_second_request_sends_the_description_alone(self):
        reviewer = Reviewer({SUBWAY_DESCRIPTION: "The script does not say this."})
        response = run(SUBWAY, SUBWAY_BRIEF, subway_writer(), reviewer=reviewer)
        self.assertEqual(description_prose(response["description"]), SUBWAY_OPENING)
        self.assertEqual(len(reviewer.calls), 2)
        self.assertTrue(reviewer.calls[0]["tags"])
        self.assertEqual(reviewer.calls[1], {"titles": [], "description": SUBWAY_OPENING, "thumbnail_texts": [],
                                             "tags": [], "hashtags": []})
        self.assertEqual(reviewer.thumbnail_titles[1], {})

    def test_a_review_function_without_the_keyword_is_still_called(self):
        def older(*, script, creator_brief, titles, description, thumbnail_texts, language, tags=None, hashtags=None):
            return {}

        self.assertFalse(seo_generator._takes_keyword(older, "thumbnail_titles"))
        self.assertTrue(seo_generator._takes_keyword(Reviewer(), "thumbnail_titles"))
        self.assertTrue(seo_generator._takes_keyword(lambda **options: {}, "thumbnail_titles"))


class ProbationTagTests(unittest.TestCase):
    def test_probation_tags_are_sent_to_the_review_and_kept_when_it_read_them(self):
        reviewer = Reviewer()
        response = hide_and_seek(reviewer)
        rows = {row["keyword"]: row for row in response["keyword_research"]["selected_keywords"]}
        self.assertTrue(all(rows[tag].get("probation") is True for tag in PROBATION), rows)
        self.assertEqual(reviewer.calls[0]["tags"], PROBATION)
        self.assertEqual(response["tags"], [*PROBATION, "yt", "shorts"])
        self.assertEqual(response["generation_quality"]["sections"]["tags"]["subject"], 2)

    def test_probation_tags_the_review_never_read_are_dropped_everywhere(self):
        response = hide_and_seek(Reviewer(status="unavailable"))
        gate = response["generation_quality"]
        # Nobody read them: they go, and the owner's fixed tags stay, last.
        self.assertEqual(response["tags"], ["yt", "shorts"])
        dropped = [item["tag"] for item in gate["warnings"] if item.get("code") == "probation_tag_not_reviewed"]
        self.assertEqual(sorted(dropped), sorted(PROBATION))
        # The evidence, the counts and the trace are of the tags that ship.
        self.assertEqual([row["keyword"] for row in response["keyword_research"]["selected_keywords"]
                          if row["keyword"] not in ("yt", "shorts")], [])
        self.assertEqual(gate["sections"]["tags"]["subject"], 0)
        # The hashtag line is the description's last line and carries the hashtags that ship.
        self.assertEqual(response["description"].splitlines()[-1], " ".join(response["hashtags"]))
        self.assertTrue(response["description"].rstrip().endswith("#shorts"))
        self.assertNotEqual(gate["verdict"], "GREEN")

    def test_a_hashtag_made_from_a_dropped_tag_goes_with_it(self):
        self.assertEqual(seo_generator._label_key("#GrowingApartFromFriends"),
                         seo_generator._label_key("growing apart from friends"))
        response = hide_and_seek(Reviewer(irrelevant={"growing apart from friends"}))
        self.assertEqual(response["tags"], ["childhood friend quotes", "yt", "shorts"])
        keys = {seo_generator._label_key(tag) for tag in response["hashtags"]}
        self.assertNotIn(seo_generator._label_key("growing apart from friends"), keys)
        self.assertEqual(response["description"].splitlines()[-1], " ".join(response["hashtags"]))
        self.assertEqual(response["generation_quality"]["sections"]["tags"]["subject"], 1)

    def test_a_second_review_keeps_what_the_first_said_about_the_labels(self):
        first = {"status": "reviewed", "reason": "", "model": "m", "items": [{"kind": "title", "text": "a"}],
                 "irrelevant_tags": [{"text": "x", "reason": "y"}], "irrelevant_hashtags": [],
                 "label_review": {"tags_sent": 2, "tags_judged": 2, "hashtags_sent": 1, "hashtags_judged": 1}}
        second = {"status": "reviewed", "reason": "", "model": "m", "items": [{"kind": "description", "text": "b"}],
                  "irrelevant_tags": [], "irrelevant_hashtags": [],
                  "label_review": {"tags_sent": 0, "tags_judged": 0, "hashtags_sent": 0, "hashtags_judged": 0}}
        merged = seo_generator._merged_review(first, second)
        self.assertEqual(merged["status"], "reviewed")
        self.assertEqual(merged["label_review"], first["label_review"])
        self.assertEqual(merged["irrelevant_tags"], first["irrelevant_tags"])
        self.assertEqual(len(merged["items"]), 2)

    def test_probation_tags_survive_a_second_review_request(self):
        # The quote Short's writer description is refused; the exact quote takes its place and
        # needs no reader, so the tags the one review read are kept.
        writer = {"title": HIDE_QUOTE, "variants": [HIDE_QUOTE, "You just stopped looking for me."],
                  "description": f"\u201c{HIDE_QUOTE}\u201d\n\nFor everyone who lost a friend this way.",
                  "tags": list(PROBATION), "hashtags": ["#quotes", "#friendship"]}
        reviewer = Reviewer(reject_kinds={"description"})
        response = run(HIDE_AND_SEEK, HIDE_BRIEF, writer, reviewer=reviewer)
        self.assertEqual(response["tags"], [*PROBATION, "yt", "shorts"])
        self.assertTrue(all(not call["tags"] for call in reviewer.calls[1:]))
