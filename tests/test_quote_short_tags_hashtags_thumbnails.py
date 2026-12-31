"""Quote Short packages from 13 Dec 2026: thin tags, cut-off thumbnail text, coined hashtags.

Eight quote Shorts run through /analyze shipped one to five subject tags,
thumbnail lines such as "KNOWING YOU DON'T TRULY" and "FEEL LIKE", and
hashtags coined from a tag ("#GradualDeparture") or none beyond "#shorts
#quotes" (December). The examples below are those quotes and outputs.
"""

from __future__ import annotations

import re
import unittest
from unittest.mock import patch

from win_engine.analysis.creator_brief import build_creator_brief
from win_engine.analysis.generation_quality import focused_short_hashtags, topic_hashtag
from win_engine.analysis.keyword_research import (
    SHORT_SUBJECT_TAG_LIMIT,
    _term_root,
    build_keyword_research,
    demand_seed_phrases,
    quote_search_themes,
    select_final_tags,
)
from win_engine.analysis.package_builder import _thumbnail_text, build_title_thumbnail_packages

ANYWHERE = "Loneliness is knowing you don't truly belong anywhere."
DECEMBER = "December doesn't ask what you achieved. It asks what you survived."
LEAVE = ("Some people don't leave all at once. They leave a little more every day, "
         "until you're the only one still there.")
STAYED = "I miss who you were before you knew I'd stay."
CARRY = "I'm not scared of the new year. I'm scared of carrying this one into it."
HEAL = "You can't heal in the same place that broke you."
QUIET = "The loneliest feeling is being surrounded by people who wouldn't notice if you went quiet."
QUIETER = "Life doesn't get easier. You just get quieter about what's hard."

DECEMBER_SCRIPT = (
    "It's December, and you're counting everything you didn't do. The goals you missed. The plans that fell "
    "apart. But look back. The nights you couldn't sleep. The goodbye you never wanted. The mornings you got up "
    "anyway. You're still here. December doesn't ask what you achieved. It asks what you survived. And you did."
)
DECEMBER_VISUAL = (
    "Original comic-style cel-shaded 3D animation framed like comic panels: a character with a goals list in "
    "December, a wall calendar flipping back through March, July and October, then the list turns over to WHAT I "
    "SURVIVED with ticks. Narrated, with comic caption boxes."
)
LEAVE_VISUAL = (
    "Original torn-paper scrapbook animation: photos of two friends through a year, the friend torn out a little "
    "more each page (January, April, July, October), until December shows only her; then a new page."
)
LEAVE_SCRIPT = (
    "Have you ever lost someone who never said goodbye? In January, they couldn't wait to see you. By spring, "
    "their answers got shorter. By summer, every plan was a maybe. By autumn, they stopped answering. " + LEAVE
    + " It's okay to stop waiting. Turn the page."
)

# Words a thumbnail line may never end on: the next word is still missing.
DANGLING = {
    "like", "truly", "really", "else", "as", "because", "feels", "feel", "into", "knowing", "i'd", "don't",
    "doesn't", "didn't", "won't", "can't", "not", "never", "the", "a", "of", "to", "you", "it", "when", "who",
}


def short_brief(script: str, quote: str, **fields) -> dict:
    return build_creator_brief(script=script, exact_quote=quote, on_screen_text=quote, video_format="youtube_shorts",
                               voice_over="present", **fields)


def validated_row(keyword: str, score: int = 80, rank: int = 0) -> dict:
    return {"keyword": keyword, "sources": ["search_demand"], "source": "search_demand",
            "source_classification": "script_derived", "classification": "long_tail",
            "content_relevance_score": 28, "source_support_score": 100, "keyword_relevance_score": score,
            "evidence_count": 0, "demand_validated": True, "demand_rank": rank, "cluster": keyword,
            "intent": "emotional_relatable"}


class ShortTagCountTests(unittest.TestCase):
    """A Short keeps every grounded search up to ten subject tags, then yt and shorts."""

    QUOTE = "Missing someone who changed is the quiet kind of heartbreak."

    def test_more_than_five_real_searches_survive_and_the_creator_tags_stay_last(self):
        keywords = ["missing someone quotes", "heartbreak quotes", "people change quotes", "quiet goodbye",
                    "one sided love", "fading feelings", "growing apart", "unsaid words"]
        words = {word for keyword in keywords for word in keyword.split()} - {"quotes"}
        research = {"candidates": [validated_row(keyword, 90 - index, index) for index, keyword in enumerate(keywords)],
                    "content_terms": sorted(words), "subject_terms": sorted(words)}
        tags, _ = select_final_tags(research, generated_tags=["yt", "shorts"], title="The quiet kind of heartbreak",
                                    script=self.QUOTE,
                                    creator_brief={"exact_quote": self.QUOTE, "video_format": "youtube_shorts"},
                                    is_short=True)
        subject = [tag for tag in tags if tag not in {"yt", "shorts"}]
        self.assertGreater(len(subject), 5, tags)
        self.assertLessEqual(len(subject), SHORT_SUBJECT_TAG_LIMIT)
        # The creator's format tags are kept, and kept last (CHANGELOG 2026-10-06).
        self.assertEqual(tags[-2:], ["yt", "shorts"])

    def test_a_weak_unconfirmed_phrase_fills_only_a_sparse_list(self):
        def row(keyword, score, validated):
            return {**validated_row(keyword, score), "demand_validated": validated,
                    "sources": ["semantic"], "source": "semantic"}

        strong = [row("missing someone quotes", 92, True), row("heartbreak quotes", 90, True),
                  row("people change quotes", 88, True)]
        weak = row("understanding stuckness", 58, False)
        brief = {"exact_quote": self.QUOTE, "video_format": "youtube_shorts"}
        research = {"candidates": [*strong, weak], "content_terms": ["missing", "someone", "heartbreak", "people",
                                                                     "change", "understanding", "stuckness"]}
        tags, _ = select_final_tags(research, generated_tags=[], title="x", script=self.QUOTE, creator_brief=brief,
                                    is_short=True)
        self.assertNotIn("understanding stuckness", tags)
        tags, _ = select_final_tags({**research, "candidates": [strong[0], weak]}, generated_tags=[], title="x",
                                    script=self.QUOTE, creator_brief=brief, is_short=True)
        self.assertIn("understanding stuckness", tags)

    def test_past_five_tags_only_real_searches_or_strong_phrases_are_added(self):
        def row(keyword, score, validated):
            return {**validated_row(keyword, score), "demand_validated": validated,
                    "sources": ["semantic"], "source": "semantic"}

        keywords = ["missing someone quotes", "heartbreak quotes", "people change quotes", "quiet goodbye",
                    "one sided love"]
        rows = [row(keyword, 95 - index, False) for index, keyword in enumerate(keywords)]
        rows += [row("fading feelings", 74, False), row("growing apart", 70, True)]
        words = {word for item in rows for word in item["keyword"].split()} - {"quotes"}
        tags, _ = select_final_tags({"candidates": rows, "content_terms": sorted(words)}, generated_tags=[],
                                    title="x", script=self.QUOTE,
                                    creator_brief={"exact_quote": self.QUOTE, "video_format": "youtube_shorts"},
                                    is_short=True)
        self.assertIn("growing apart", tags)  # a phrase viewers type
        self.assertNotIn("fading feelings", tags)  # an unconfirmed 74 would be padding


class QuoteThemeTests(unittest.TestCase):
    """The theme a quote names becomes a search phrase it can be tagged and checked by."""

    def test_themes_are_read_from_the_quote_in_the_form_viewers_search(self):
        self.assertEqual(quote_search_themes(DECEMBER), ["december"])
        self.assertEqual(quote_search_themes(CARRY), ["new year"])
        # A topic stays one under a negation; a denied feeling does not.
        self.assertEqual(quote_search_themes(HEAL), ["healing"])
        self.assertEqual(quote_search_themes(QUIET), ["loneliness"])
        self.assertEqual(quote_search_themes(STAYED), ["missing you"])
        self.assertEqual(quote_search_themes("You can miss someone and still know you're better without them"),
                         ["missing someone"])
        self.assertEqual(quote_search_themes("I don't miss you anymore."), [])
        # "May" and "March" are a verb and a verb; the narration's months are never read.
        self.assertEqual(quote_search_themes("You may march on alone."), [])
        self.assertEqual(quote_search_themes(LEAVE), [])

    def test_lonely_loneliest_and_loneliness_are_one_word(self):
        self.assertEqual({_term_root(word) for word in ("lonely", "loneliest", "loneliness", "lonelier")}, {"lonely"})

    def test_december_quote_gets_a_december_tag_though_its_footage_also_shows_december(self):
        # The visual notes say "a goals list in December"; the quote says it too.
        brief = short_brief(DECEMBER_SCRIPT, DECEMBER, visual_requirements=DECEMBER_VISUAL)
        research = build_keyword_research(script=DECEMBER_SCRIPT, semantic={"primary_topic": "surviving a difficult year"},
                                          youtube_results=[], research_queries=[], entity_signals=[],
                                          creator_brief=brief)
        self.assertIn("december quotes", [row["keyword"] for row in research["candidates"]])
        self.assertIn("december quotes", demand_seed_phrases(research, {}, brief))
        tags, _ = select_final_tags(research, generated_tags=["yt", "shorts"], title=DECEMBER,
                                    script=DECEMBER_SCRIPT, creator_brief=brief, is_short=True)
        self.assertIn("december quotes", tags)
        self.assertEqual(tags[-2:], ["yt", "shorts"])

    def test_a_theme_tag_is_not_a_copy_of_the_quote(self):
        # "new year quotes" shares the quote's words without copying a run of it.
        script = ("Minutes to midnight, and he's still carrying this year. " + CARRY + " Set it down, and step through.")
        brief = short_brief(script, CARRY, visual_requirements="A toy-like character carries a snow globe on New Year's Eve.")
        research = build_keyword_research(script=script, semantic={"primary_topic": "fear of the new year"},
                                          youtube_results=[], research_queries=[], entity_signals=[],
                                          creator_brief=brief)
        tags, evidence = select_final_tags(research, generated_tags=[], title=CARRY, script=script,
                                           creator_brief=brief, is_short=True)
        self.assertIn("new year quotes", tags)
        self.assertNotIn(("new year quotes", "quote_copy"),
                         {(row["keyword"], row["reason"]) for row in evidence["rejected_candidates"]})

    def test_sentence_openings_do_not_block_every_suggestion_lookup(self):
        # Live: subjects "january" and "turn" (from "In January", "Turn the page")
        # left "Some people don't leave all at once" with no lookup at all.
        brief = short_brief(LEAVE_SCRIPT, LEAVE,
                            target_audience="people slowly drifting apart from a friend or partner")
        semantic = {"primary_topic": "gradual departure", "secondary_topics": ["friendship fading"],
                    "concept_evidence_validated": True, "source": "gemini",
                    "concept_evidence": [{"concept": "gradual departure", "relationship": "paraphrase",
                                          "source_phrase": "They leave a little more every day"}]}
        research = build_keyword_research(
            script=LEAVE_SCRIPT, semantic=semantic, youtube_results=[], research_queries=[], creator_brief=brief,
            entity_signals=[{"entity": "Have"}, {"entity": "In January"}, {"entity": "Turn"}],
        )
        self.assertNotIn("january", research["subject_terms"])
        self.assertIn("gradual departure", demand_seed_phrases(research, semantic, brief))


class LiveDecemberRunTests(unittest.TestCase):
    """History run 83 (live Gemini, 14 Dec 2026): YouTube confirmed "december quotes", yet it was no tag.

    Its suggestions were all December quotes with a date or a greeting
    ("hello december quotes", "december 2026 quotes"). Read as other subjects,
    they made the phrase "ambiguous", and it was dropped before scoring.
    """

    SEMANTIC = {
        "primary_topic": "surviving a difficult year",
        "secondary_topics": ["reflecting on a hard year", "unmet yearly goals"],
        "entities": ["December"], "audience": ["young adults", "people reflecting on a hard year"],
        "search_intents": ["surviving a hard year quotes", "year-end reflection quotes"],
        "keyword_clusters": [
            {"cluster": "year-end survival", "candidates": ["surviving a difficult year", "surviving a hard year quotes"]},
            {"cluster": "annual reflection", "candidates": ["reflecting on a hard year", "year-end reflection quotes"]}],
        "concept_evidence": [
            {"concept": "surviving a difficult year", "source_phrase": "what you survived", "relationship": "paraphrase"},
            {"concept": "reflecting on a hard year", "source_phrase": "reflecting on a hard year", "relationship": "direct"},
            {"concept": "unmet yearly goals", "source_phrase": "what you achieved", "relationship": "paraphrase"},
            {"concept": "December", "source_phrase": "December", "relationship": "direct"},
            {"concept": "surviving a hard year quotes", "source_phrase": "what you survived", "relationship": "paraphrase"},
            {"concept": "year-end reflection quotes", "source_phrase": "December", "relationship": "paraphrase"}],
        "viewer_intent": "emotional_relatable", "concept_evidence_validated": True, "source": "gemini",
    }
    SUGGESTIONS = {
        "december quotes": ["december quotes", "december month quotes", "hello december quotes", "welcome december quotes",
                            "december 1st quotes", "december 2026 quotes", "first december quotes",
                            "december 1 2026 quotes"],
        "surviving a difficult year": [], "surviving a hard year quotes": [], "reflecting on a hard year": [],
        "unmet yearly goals": [], "year end reflection quotes": [],
    }
    QUERIES = [{"type": "primary", "query": "surviving a difficult year"},
               {"type": "exact_quote", "query": f'"{DECEMBER}"'},
               {"type": "quote_search", "query": "quotes about surviving a difficult year"}]
    RESULTS = [{"video_id": "x1", "title": "Nobody knows...... #thisyear #difficult #versionofme #2026 #yearrecap "
                "#survival  HOW WAS UR YEAR????", "description": "", "research_query": "surviving a difficult year",
                "matched_queries": ["surviving a difficult year"], "duration": "PT1M2S"}]

    def brief(self) -> dict:
        return short_brief(
            DECEMBER_SCRIPT, DECEMBER, visual_requirements=DECEMBER_VISUAL,
            target_audience="people reflecting on a hard year in December, young adults",
            viewer_promise="feel proud of what they survived this year instead of guilty about unmet goals",
            unique_angle="an original animated story that flips a goals list over to a list of what you survived",
            creator_intent="grow subscribers for a quotes and feelings Shorts channel; post in December before New Year",
            thumbnail_idea="READ THIS BEFORE 2027 over the ticked WHAT I SURVIVED list",
        )

    def test_a_confirmed_theme_search_becomes_the_first_tag(self):
        brief = self.brief()
        research = build_keyword_research(
            script=DECEMBER_SCRIPT, semantic=self.SEMANTIC, youtube_results=self.RESULTS, research_queries=self.QUERIES,
            entity_signals=[{"entity": "December"}, {"entity": "You"}, {"entity": "2026"}], creator_brief=brief,
            search_demand={"status": "ok", "queries": list(self.SUGGESTIONS), "suggestions": self.SUGGESTIONS},
        )
        rows = {row["keyword"]: row for row in research["candidates"]}
        self.assertIn("december quotes", rows)
        self.assertTrue(rows["december quotes"].get("demand_validated"))
        self.assertIn("december quotes", research["search_demand"]["validated_keywords"])
        tags, _ = select_final_tags(research, generated_tags=["surviving a hard year quotes", "december reflection",
                                                             "year end reflection", "yt", "shorts"],
                                    title=DECEMBER, script=DECEMBER_SCRIPT, creator_brief=brief, is_short=True)
        self.assertEqual(tags[0], "december quotes")
        self.assertEqual(tags[-2:], ["yt", "shorts"])
        self.assertIn("surviving a hard year quotes", tags)
        # The greeting and date predictions are not tags of their own.
        self.assertFalse({"hello december quotes", "welcome december quotes", "december 2026 quotes"} & set(tags))

    def test_dates_and_greetings_do_not_make_a_search_ambiguous(self):
        from win_engine.analysis.keyword_research import _ambiguous_predictions, _source_terms

        source = _source_terms(DECEMBER_SCRIPT, self.brief())
        self.assertFalse(_ambiguous_predictions("december quotes", {"suggestions": self.SUGGESTIONS}, source))
        # Another subject that shares the word is still ambiguous (test_creator_audit_regressions).
        scar = {"suggestions": {"scar quotes": ["scar quotes", "scar quotes lion king", "scarface quotes",
                                                "scar secret life quotes"]}}
        self.assertTrue(_ambiguous_predictions("scar quotes", scar, _source_terms("Some scars never fade.", {})))


class LiveSecondRunTests(unittest.TestCase):
    """Second live runs (14 Dec 2026, semantic prompt v6): a tag added a word the creator never wrote.

    leave-slowly shipped "stop waiting for motivation", a suggestion completion
    of "stop waiting" whose "motivation" hid among the relevance stopwords and
    so read as fully supported. December shipped "hard this year", a run of a
    competitor's title ("Mahadev Knows How Hard This Year Has Been") whose own
    lookup "confirmed" it. Both were possible before today's changes too.
    """

    LEAVE_SEMANTIC = {
        "primary_topic": "people slowly drifting apart", "secondary_topics": ["stop-motion scrapbook", "turning the page"],
        "entities": ["scrapbook"], "audience": ["teens", "young adults"], "search_intents": ["relatable feelings", "moving on"],
        "keyword_clusters": [{"cluster": "drifting apart", "candidates": ["leaving slowly", "stop waiting"]}],
        "concept_evidence": [
            {"concept": "people slowly drifting apart", "source_phrase": "people slowly drifting apart", "relationship": "direct"},
            {"concept": "turning the page", "source_phrase": "turn the page", "relationship": "paraphrase"},
            {"concept": "moving on", "source_phrase": "turn the page", "relationship": "metaphor"},
            {"concept": "leaving slowly", "source_phrase": "leave a little more every day", "relationship": "paraphrase"},
            {"concept": "stop waiting", "source_phrase": "stop waiting", "relationship": "direct"}],
        "viewer_intent": "emotional_relatable", "concept_evidence_validated": True, "source": "gemini",
    }
    LEAVE_SUGGESTIONS = {
        "stop waiting": ["stop waiting", "stop waiting cigarettes after sex", "stop waiting for motivation",
                         "stop waiting instrumental", "stop waiting slowed", "stop waiting to be chosen",
                         "stop waiting for the perfect time", "stop waiting lyrics", "stop waiting ruri ohama",
                         "stop waiting guitar"],
        "turning the page": ["turning the page", "turning the pages of memories", "turning the page song",
                             "turning the page sound effect", "turning the page sleeping at last instrumental",
                             "turning the page dj seinfeld", "turning the pages of a book", "turning the page aveloria faith",
                             "turning the pages of memories lee sun hee", "turning the page sound"],
    }
    DECEMBER_SEMANTIC = {
        "primary_topic": "surviving a hard year",
        "secondary_topics": ["year end reflection", "unmet goals guilt", "december quotes"],
        "entities": ["December", "goals list"], "audience": ["young adults", "people reflecting on a hard year"],
        "search_intents": ["emotional validation", "year end reflection"],
        "keyword_clusters": [{"cluster": "december quotes", "candidates": ["december quotes", "surviving a hard year", "unmet goals"]}],
        "concept_evidence": [
            {"concept": "surviving a hard year", "source_phrase": "what you survived", "relationship": "direct"},
            {"concept": "year end reflection", "source_phrase": "reflecting on a hard year in December", "relationship": "paraphrase"},
            {"concept": "unmet goals guilt", "source_phrase": "guilty about unmet goals", "relationship": "direct"},
            {"concept": "december quotes", "source_phrase": "December doesn't ask", "relationship": "paraphrase"},
            {"concept": "unmet goals", "source_phrase": "unmet goals", "relationship": "direct"}],
        "viewer_intent": "emotional_relatable", "concept_evidence_validated": True, "source": "gemini",
    }
    DECEMBER_SUGGESTIONS = {
        "december quotes": LiveDecemberRunTests.SUGGESTIONS["december quotes"], "surviving a hard year": [],
        "hard this year": ["hard this year", "hard year brandon lake", "hard year jeffrey martin", "hard year aaron kellim",
                           "hard yearning", "hard year 5 maths"],
        "unmet goals guilt": [], "year end reflection": ["year end reflection", "year end reflection video"],
    }

    def leave_brief(self) -> dict:
        return short_brief(
            LEAVE_SCRIPT, LEAVE, visual_requirements=LEAVE_VISUAL,
            target_audience="people slowly drifting apart from a friend or partner, teens and young adults",
            viewer_promise="recognise the quiet way people leave, and feel okay to stop waiting and turn the page",
            unique_angle="an original stop-motion scrapbook story where the friend is literally torn out of the photos month by month",
            creator_intent="grow subscribers for a quotes and feelings Shorts channel",
            thumbnail_idea="THEY DIDN'T LEAVE AT ONCE over a torn photo",
        )

    def test_a_completion_that_adds_an_unwritten_subject_is_no_tag(self):
        brief = self.leave_brief()
        research = build_keyword_research(
            script=LEAVE_SCRIPT, semantic=self.LEAVE_SEMANTIC, research_queries=[], creator_brief=brief,
            youtube_results=[{"video_id": "a", "title": "Some People Don’t Leave, They Slowly Drift Away #quotes #love #motivation",
                              "description": "", "research_query": "people slowly drifting apart"}],
            entity_signals=[{"entity": "Some People Don"}, {"entity": "They Slowly Drift"}, {"entity": "In January"}],
            search_demand={"status": "ok", "queries": list(self.LEAVE_SUGGESTIONS), "suggestions": self.LEAVE_SUGGESTIONS},
        )
        self.assertNotIn("stop waiting for motivation", research["search_demand"]["grounded_suggestions"])
        self.assertNotIn("stop waiting for motivation", [row["keyword"] for row in research["candidates"]])
        # The writer's own proposal of it is refused as well.
        tags, evidence = select_final_tags(research, generated_tags=["stop waiting for motivation", "yt", "shorts"],
                                           title="When you realize you are the only one still waiting",
                                           script=LEAVE_SCRIPT, creator_brief=brief, is_short=True)
        self.assertNotIn("stop waiting for motivation", tags)
        self.assertIn(("stop waiting for motivation", "subject_not_in_source"),
                      {(row["keyword"], row["reason"]) for row in evidence["rejected_candidates"]})
        self.assertIn("stop waiting", tags)
        self.assertIn("turning the page", tags)
        self.assertEqual(tags[-2:], ["yt", "shorts"])

    def test_a_competitor_title_run_is_never_a_quote_short_tag_or_lookup(self):
        brief = LiveDecemberRunTests().brief()
        research = build_keyword_research(
            script=DECEMBER_SCRIPT, semantic=self.DECEMBER_SEMANTIC, creator_brief=brief,
            youtube_results=[{"video_id": "m", "title": "Mahadev Knows How Hard This Year Has Been #mahadev #faith #shorts",
                              "description": "", "research_query": "surviving a hard year"}],
            research_queries=[{"type": "primary", "query": "surviving a hard year"}],
            entity_signals=[{"entity": "December"}, {"entity": "Mahadev Knows How"}, {"entity": "Hard This Year"},
                            {"entity": "Has Been"}, {"entity": "Like Giving Up"}],
            search_demand={"status": "ok", "queries": list(self.DECEMBER_SUGGESTIONS),
                           "suggestions": self.DECEMBER_SUGGESTIONS},
        )
        self.assertNotIn("hard this year", demand_seed_phrases(research, self.DECEMBER_SEMANTIC, brief, limit=8))
        tags, evidence = select_final_tags(research, generated_tags=["yt", "shorts"], title=DECEMBER,
                                           script=DECEMBER_SCRIPT, creator_brief=brief, is_short=True)
        self.assertNotIn("hard this year", tags)
        if "hard this year" in [row["keyword"] for row in research["candidates"]]:
            self.assertIn(("hard this year", "entity_not_in_source"),
                          {(row["keyword"], row["reason"]) for row in evidence["rejected_candidates"]})
        self.assertEqual(tags[0], "december quotes")
        # A real search grounded in the creator's audience note ("reflecting") stays.
        self.assertIn("year end reflection", tags)


class ThumbnailLineTests(unittest.TestCase):
    """A thumbnail line taken from a title is a complete clause of it, or there is none.

    Round 2 (plan 8.3, 24 Dec): a window of the title that is not a clause of
    its own, and a tag, are no longer lines. Where these tests used to expect
    a shorter window ("CARRYING THIS ONE", "CAN'T HEAL") they now expect ""
    (the package then shows the writer's line, or says none is suggested).
    """

    def text(self, title: str, focus: list[str] | None = None) -> str:
        return _thumbnail_text(title, focus or [], hook=True)

    def assert_complete(self, text: str) -> None:
        if not text:
            return   # no line is the honest result for a title with no clause
        words = text.casefold().replace("’", "'").split()
        self.assertTrue(2 <= len(words) <= 6, text)
        self.assertNotIn(words[-1], DANGLING, text)

    def test_the_live_cut_off_lines_are_gone(self):
        cases = {
            ANYWHERE: "KNOWING YOU DON'T TRULY",
            "If you feel like you do not fit in anywhere": "FEEL LIKE",
            "When everywhere else feels like it is made for everyone else": "EVERYWHERE ELSE FEELS LIKE",
            "I'm scared of carrying this one into it.": "CARRYING THIS ONE INTO",
            "Are you afraid of carrying this year into the next?": "CARRYING THIS YEAR INTO",
            "I miss who you were, before you knew I'd stay.": "BEFORE YOU KNEW I'D",
        }
        for title, live in cases.items():
            with self.subTest(title=title):
                text = self.text(title, ["feeling out of place"])
                self.assertNotEqual(text, live)
                self.assert_complete(text)
        # Neither title has a clause that fits: "DON'T TRULY BELONG ANYWHERE" lost its subject and
        # "CARRYING THIS ONE" its verb.
        self.assertEqual(self.text(ANYWHERE), "")
        self.assertEqual(self.text("I'm scared of carrying this one into it."), "")
        self.assertEqual(self.text("I miss who you were, before you knew I'd stay."), "BEFORE YOU KNEW I'D STAY")

    def test_a_keyword_the_title_does_not_say_waits_behind_the_titles_own_words(self):
        self.assertEqual(self.text("I miss who you were, before you knew I'd stay.",
                                   ["partner changed after staying", "fading love"]), "BEFORE YOU KNEW I'D STAY")
        self.assertNotEqual(self.text("When you're terrified of bringing old weight into a new year",
                                      ["difficult year reflection"]), "DIFFICULT YEAR REFLECTION")
        self.assertNotEqual(self.text("The weight of being unseen by your own friends",
                                      ["feeling ignored by friends"]), "FEELING IGNORED BY FRIENDS")
        # A tag never serves, not even when the title has no complete line of its own.
        self.assertEqual(self.text("When everywhere else feels like it is made for everyone else",
                                   ["feeling out of place"]), "")
        # Nor on a long-form title: its own clause is the line, not the search phrase.
        self.assertEqual(_thumbnail_text("Every hidden detail you missed in the new GTA 6 footage",
                                         ["gta 6 hidden details"]), "EVERY HIDDEN DETAIL YOU MISSED")

    def test_a_line_never_drops_the_negation_before_it(self):
        # "SAID GOODBYE" said the opposite of "who never said goodbye".
        self.assertEqual(self.text("Have you ever lost someone who never said goodbye?"), "NEVER SAID GOODBYE")
        # "You can't heal" without "in the same place that broke you" says something the quote does not.
        self.assertEqual(self.text(HEAL), "")
        self.assertEqual(self.text("Have you ever gone quiet, and nobody asked why?"), "NOBODY ASKED WHY")
        for title in ("The heavy feeling of not belonging anywhere", "If you feel like you do not fit in anywhere"):
            with self.subTest(title=title):
                text = self.text(title)
                self.assertNotIn(text, {"BELONGING ANYWHERE", "FIT IN ANYWHERE"})
                self.assertEqual(text, "")

    def test_a_line_stays_inside_one_sentence(self):
        text = self.text(CARRY)
        self.assertNotEqual(text, "NEW YEAR I'M SCARED")
        # "I'M NOT SCARED" without "of the new year" says something the quote does not.
        self.assertEqual(text, "")
        self.assertEqual(self.text(QUIETER), "LIFE DOESN'T GET EASIER")

    def test_every_option_of_a_live_package_gets_its_own_complete_line(self):
        titles = [ANYWHERE, "The heavy feeling of not belonging anywhere", "If you feel like you do not fit in anywhere",
                  "When everywhere else feels like it is made for everyone else"]
        packages = build_title_thumbnail_packages(
            [{"title": title} for title in titles], short_brief(ANYWHERE, ANYWHERE), validated=True,
            focus_phrases=["loneliness quotes", "feeling like you don't belong", "feeling out of place"],
        )
        texts = [package["thumbnail_text"] for package in packages]
        # None of these four titles has a clause that fits a thumbnail, so none gets a window or a tag.
        self.assertEqual(texts, ["", "", "", ""])
        self.assertEqual({package["thumbnail_source"] for package in packages}, {"none"})
        lines = dict(zip(titles, ["NOWHERE FEELS LIKE HOME", "LONELINESS QUOTES", "KNOWING YOU DON'T TRULY", "EVERY ROOM, NO SEAT"]))
        written = build_title_thumbnail_packages(
            [{"title": title} for title in titles], short_brief(ANYWHERE, ANYWHERE), validated=True,
            focus_phrases=["loneliness quotes", "feeling like you don't belong", "feeling out of place"],
            writer_lines=lines,
        )
        texts = [package["thumbnail_text"] for package in written]
        # The writer's complete lines ship; its tag and its fragment do not.
        self.assertEqual(texts, ["NOWHERE FEELS LIKE HOME", "", "", "EVERY ROOM, NO SEAT"])
        for text in texts:
            self.assert_complete(text)
            self.assertNotIn("QUOTES", text)


class QuoteHashtagTests(unittest.TestCase):
    """#shorts, #quotes and one real topic hashtag, lowercase; never one coined from a tag."""

    def test_no_hashtag_is_coined_from_a_tag(self):
        cases = {
            LEAVE: (["gradual departure", "friendship fading", "yt", "shorts"], "#friendship", "#GradualDeparture"),
            CARRY: (["fear of the new year quotes", "difficult year reflection"], "#newyear", "#DifficultYearReflection"),
            QUIETER: (["quiet resilience", "yt", "shorts"], "#lifequotes", "#QuietResilience"),
        }
        for quote, (tags, expected, coined) in cases.items():
            with self.subTest(quote=quote):
                hashtags = focused_short_hashtags(tags, quote=quote, proposed=[coined])
                self.assertEqual(hashtags, ["#quotes", expected, "#shorts"])  # gate v3: #shorts last
                self.assertNotIn(coined.casefold(), [item.casefold() for item in hashtags])

    def test_december_gets_a_topic_hashtag_beside_shorts_and_quotes(self):
        hashtags = focused_short_hashtags(["surviving a hard year quotes", "surviving a difficult year", "yt", "shorts"],
                                          quote=DECEMBER)
        self.assertEqual(hashtags, ["#quotes", "#december", "#shorts"])

    def test_the_quotes_feeling_still_comes_first(self):
        self.assertEqual(focused_short_hashtags(["loneliness quotes"], quote=ANYWHERE),
                         ["#quotes", "#loneliness", "#shorts"])
        self.assertEqual(focused_short_hashtags(["love quotes"], quote=STAYED), ["#quotes", "#missingyou", "#shorts"])
        self.assertEqual(focused_short_hashtags(["feeling stuck"], quote=HEAL, proposed=["#Healing"]),
                         ["#quotes", "#healing", "#shorts"])

    def test_quote_short_hashtags_are_lowercase_and_real(self):
        for quote in (ANYWHERE, DECEMBER, LEAVE, STAYED, CARRY, HEAL, QUIET, QUIETER):
            with self.subTest(quote=quote):
                hashtags = focused_short_hashtags(["some phrase people type"], quote=quote,
                                                  proposed=["#LeaveSlowly", "#SelfWorth"])
                self.assertEqual((hashtags[0], hashtags[-1]), ("#quotes", "#shorts"))
                self.assertEqual(len(hashtags), 3)
                self.assertTrue(all(item == item.casefold() for item in hashtags), hashtags)
                self.assertNotIn("#somephrasepeopletype", hashtags)
        # A run of lowercase letters is not a real word because it reads as one.
        self.assertNotIn("#leaveslowly", focused_short_hashtags([], quote=LEAVE, proposed=["#leaveslowly"]))

    def test_a_joined_hashtag_is_used_when_viewers_are_seen_typing_it(self):
        quote = "Write it down before it fades."
        self.assertEqual(focused_short_hashtags(["morning pages"], quote=quote),
                         ["#quotes", "#lifequotes", "#shorts"])
        self.assertEqual(focused_short_hashtags(["morning pages"], quote=quote, searched=["morningpages journal"]),
                         ["#quotes", "#morningpages", "#shorts"])

    def test_the_narration_supplies_a_topic_but_never_a_month(self):
        self.assertEqual(focused_short_hashtags([], quote=LEAVE, context=LEAVE_SCRIPT), ["#quotes", "#lifequotes", "#shorts"])
        self.assertEqual(focused_short_hashtags([], quote=LEAVE, context="We were friends once."),
                         ["#quotes", "#friendship", "#shorts"])
        self.assertEqual(topic_hashtag("I don't love you anymore."), "")
        self.assertEqual(topic_hashtag(HEAL), "#healing")

    def test_a_non_quote_short_keeps_its_subject_hashtag(self):
        self.assertEqual(focused_short_hashtags(["how to make mango ice cream"]), ["#MangoIceCream", "#shorts"])


class PackageEndToEndTests(unittest.TestCase):
    """The leave-slowly package as Gemini wrote it, through the whole package stage."""

    def test_leave_slowly_ships_real_hashtags_tags_and_complete_lines(self):
        from win_engine.feedback.history_store import HistoryStore
        from win_engine.generation.seo_generator import generate_seo_suggestions
        from win_engine.llm import gemini_client

        brief = short_brief(LEAVE_SCRIPT, LEAVE, target_audience="people slowly drifting apart from a friend or partner",
                            visual_requirements=LEAVE_VISUAL)
        titles = ["When you realize you are the only one still waiting", "They fade away a little more each day",
                  "The quiet ache of growing apart", "Have you ever lost someone who never said goodbye?"]
        writer_output = {"title": titles[0], "variants": titles,
                         "description": f"{LEAVE} It's okay to stop waiting and turn the page.",
                         "tags": ["gradual departure", "friendship fading", "yt", "shorts"],
                         "hashtags": ["#shorts", "#quotes", "#GradualDeparture"]}
        semantic = {"primary_topic": "gradual departure", "secondary_topics": ["friendship fading"],
                    "concept_evidence_validated": True, "source": "gemini",
                    "concept_evidence": [
                        {"concept": "gradual departure", "relationship": "paraphrase",
                         "source_phrase": "Some people don't leave all at once. They leave a little more every day"},
                        {"concept": "friendship fading", "relationship": "direct",
                         "source_phrase": "people slowly drifting apart from a friend or partner"}]}
        keyword_research = build_keyword_research(script=LEAVE_SCRIPT, semantic=semantic, youtube_results=[],
                                                  research_queries=[], entity_signals=[], creator_brief=brief)
        research = {"history_store": HistoryStore(":memory:"), "youtube_results": [], "entity_signals": [],
                    "top_opportunities": [], "upload_timing": {}, "thumbnail_intelligence": {}, "keyword_signals": [],
                    "keyword_research": keyword_research}
        with patch("win_engine.generation.strategy_engine.write_multilang_packages_with_source",
                   return_value=({"english": writer_output}, "gemini")), \
             patch("win_engine.generation.strategy_engine.last_generation_diagnostics", return_value={}), \
             patch.object(gemini_client, "is_available", return_value=False):
            response = generate_seo_suggestions(LEAVE_SCRIPT, research, context={
                "language": "english", "region": "global", "creator_brief": brief,
            })
        self.assertEqual(response["hashtags"], ["#quotes", "#friendship", "#shorts"])
        self.assertNotIn("GradualDeparture", response["description"])
        self.assertTrue(response["description"].rstrip().endswith("#quotes #friendship #shorts"))
        self.assertEqual(response["tags"][-2:], ["yt", "shorts"])
        self.assertIn("friendship fading", response["tags"])
        texts = {package["title"]: package["thumbnail_text"] for package in response["title_thumbnail_packages"]}
        self.assertEqual(texts.get("Have you ever lost someone who never said goodbye?"), "NEVER SAID GOODBYE")
        for text in texts.values():
            # Round 2 (plan 8.3): a title with no complete clause carries no line.
            if text:
                self.assertNotIn(text.casefold().split()[-1], DANGLING, text)
        shown = [text for text in texts.values() if text]
        self.assertEqual(len(set(shown)), len(shown))   # no two packages share a line
        self.assertFalse([tag for tag in response["hashtags"] if re.search(r"[A-Z]", tag)])


if __name__ == "__main__":
    unittest.main()
