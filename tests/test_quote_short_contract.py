"""The quote Short package contract, as the creator pastes it to YouTube.

The channel posts English quote Shorts (a quote over calm footage). YouTube's
guidance: titles accurate and compelling; tags "play a minimal role"; #shorts
in a title is not required, since Shorts are detected by format; the first
three description hashtags show above the title. So a title may be the quote
or its punchline but never cuts it, stops before its turn or reverses it;
tags and hashtags are advisory and never fail a package; and the verdict is
honest: unsafe is RED, weak or sparse is YELLOW, clean and complete is GREEN.
"""

from __future__ import annotations

import unittest
from unittest.mock import patch

from win_engine.analysis.creator_brief import build_creator_brief
from win_engine.analysis.generation_quality import (
    _hashtag_length,
    evaluate_package_quality,
    feeling_hashtag,
    focused_short_hashtags,
    quote_title_issues,
    safe_quote_title,
    title_reverses_quote,
)
from win_engine.analysis.keyword_research import (
    build_keyword_research,
    natural_tag_phrase,
    select_final_tags,
    tag_length,
)
from win_engine.analysis.source_cues import quote_punchline
from win_engine.generation.strategy_engine import _content_specific_fallback, _feeling_emoji
from win_engine.llm import seo_writer


def _codes(title: str, quote: str) -> set[str]:
    return {issue["code"] for issue in quote_title_issues(title, quote)}


class QuoteTitleChecksTests(unittest.TestCase):
    def test_the_whole_quote_and_its_punchline_pass(self):
        quote = "Some people keep you close enough to need you, but never close enough to choose you"
        self.assertEqual(_codes(quote, quote), set())
        self.assertEqual(_codes("Never close enough to choose you 💔", quote), set())

    def test_a_title_that_stops_before_the_turn_or_cuts_the_quote_fails(self):
        quote = "Some people keep you close enough to need you, but never close enough to choose you"
        self.assertIn("missing_quote_payoff", _codes("Some people keep you close enough to need you", quote))
        self.assertIn("quote_title_cut", _codes("Some people keep you close enough to...", quote))
        # A comparison and a relative clause are what the words before them are about.
        self.assertIn("quote_title_cut", _codes(
            "There is nothing more painful in this world",
            "There is nothing more painful in this world than to be in love with something that never can be",
        ))
        self.assertIn("quote_title_cut", _codes(
            "Pay attention to the ones",
            "in a world where people always want something from you, pay attention to the ones who just want you",
        ))
        # A scene-setting opening is the setup; the main clause is the point.
        self.assertIn("missing_quote_payoff", _codes(
            "In a world where people always want something from you",
            "in a world where people always want something from you, pay attention to the ones who just want you",
        ))
        # The punchline needs no new words to be the point.
        quote = ("There was before you and there was during you. For some reason, I never thought there would "
                 "be an after you. But there was, and I was in it.")
        self.assertIn("missing_quote_payoff", _codes("For some reason, I never thought there would be an after you", quote))

    def test_a_title_that_negates_or_reverses_the_quote_fails(self):
        self.assertTrue(title_reverses_quote("Why I finally stopped loving you", "I never stopped loving you"))
        self.assertIn("reversed_quote_meaning", _codes("Why I finally stopped loving you", "I never stopped loving you"))
        # The negation may move to another word.
        self.assertFalse(title_reverses_quote(
            "Giving up on someone never happens overnight", "You don't give up overnight on someone",
        ))
        # A word the quote both denies and affirms is reversed by neither use.
        self.assertFalse(title_reverses_quote(
            "It's more about who makes you feel seen",
            "It's not about who knows you the longest, but it's more about who makes you feel seen",
        ))

    def test_a_denial_stops_at_a_comparison_and_a_cut_before_it_fails(self):
        # A live AI Short led with the first half, which alone says the opposite,
        # and refused titles carrying the point as "reversed".
        quote = "not even the coldest winters can make me shiver the way I did when I found out it was all a lie."
        self.assertIn("quote_title_cut", _codes("Not even the coldest winters can make me shiver", quote))
        for title in ("It was all a lie", "The day I found out it was all a lie",
                      "Nothing chills like finding out it was all a lie",
                      "Colder than any winter: finding out it was all a lie"):
            with self.subTest(title=title):
                self.assertEqual(_codes(title, quote), set())
        # Dropping the "not even" still reverses it.
        self.assertIn("reversed_quote_meaning", _codes("The coldest winters make me shiver", quote))
        # A short cut before a comparison is judged too.
        self.assertIn("quote_title_cut", _codes("Nothing hurts", "Nothing hurts the way your silence did"))
        self.assertIn("quote_title_cut", _codes("Love me", "Love me the way I am"))
        self.assertEqual(_codes("Your silence hurt more than anything", "Nothing hurts the way your silence did"), set())

    def test_a_keyword_quotes_construction_fails(self):
        quote = "Stop explaining yourself to people who already decided to misunderstand you"
        self.assertIn("keyword_quotes_title", _codes("Alone quotes for when people misunderstand you", quote))

    def test_shorts_hashtag_and_emoji_are_optional(self):
        quote = "Some people are meant to be remembered, not kept"
        package = {
            "title": "Some people are meant to be remembered, not kept",
            "variants": ["Some people are meant to be remembered, not kept",
                         "Remembered, never kept: some people stay that way #shorts"],
            "description": f"“{quote}”", "tags": ["being remembered"], "hashtags": ["#shorts", "#quotes"],
        }
        gate = evaluate_package_quality(package, script=quote, creator_brief={"exact_quote": quote, "video_format": "youtube_shorts"})
        self.assertEqual(len(gate["accepted_candidates"]), 2)
        self.assertNotIn("missing_shorts_title_hashtag", {issue["code"] for row in gate["rejected_candidates"] for issue in row["issues"]})


class QuoteTitleChoiceTests(unittest.TestCase):
    CASES = {
        # Whole when it fits: a few characters over 70 beat a cut.
        "Some people keep you close enough to need you, but never close enough to choose you":
            "Some people keep you close enough to need you, but never close enough to choose you",
        # A relative clause keeps the noun it describes.
        "the older I get, the more i realise how rare it is to have someone who has seen every version of you and still stayed":
            "Someone who has seen every version of you and still stayed",
        # 99 characters: the whole quote fits YouTube's 100, so it is the title
        # (gate v3; its main clause alone used to be chosen above 85 characters).
        "in a world where people always want something from you, pay attention to the ones who just want you":
            "In a world where people always want something from you, pay attention to the ones who just want you",
        # What a comparison names stands alone; "than ..." never does.
        "There is nothing more painful in this world than to be in love with something that never can be yours":
            "To be in love with something that never can be yours",
        # What the quote says you notice.
        "As you get older, you notice how people really do make time for the things they love & excuses for the things they don't":
            "People really do make time for the things they love & excuses for the things they don't",
    }

    def test_a_quote_becomes_a_complete_title_that_keeps_its_point(self):
        for quote, expected in self.CASES.items():
            with self.subTest(quote=quote):
                title = safe_quote_title(quote)
                self.assertEqual(title, expected)
                self.assertNotIn("…", title)
                self.assertNotIn("...", title)
                self.assertNotIn("#shorts", title.casefold())
                self.assertEqual(_codes(title, quote), set())

    def test_a_quote_with_the_creators_keywords_pasted_after_it(self):
        script = ("maybe when your ego finally goes quiet you'll, when your ego finally goes quiet, understanding what "
                  "you lost, quotes about ego and pride, quiet emotional quotes, regret and stubbornness, aesthetic "
                  "night shorts, deep realization quotes, shorts, yt, youtube shorts, viral shorts")
        brief = build_creator_brief(script=script)
        self.assertEqual(brief["exact_quote"], "maybe when your ego finally goes quiet you'll, when your ego finally goes "
                                               "quiet, understanding what you lost")

    def test_the_quote_is_read_from_unpunctuated_and_glued_labels(self):
        brief = build_creator_brief(script="Background is sunset in beach and the quote on the screen is And why is it "
                                           "always that if someone offers me a flower, I offer them my entire garden??")
        self.assertEqual(brief["exact_quote"], "And why is it always that if someone offers me a flower, I offer them my entire garden??")
        brief = build_creator_brief(script="the quote is- There is nothing more painful in this world than to be in "
                                           "love with something that never can be yours.and video is a girl looking at the moon")
        self.assertTrue(brief["exact_quote"].endswith("never can be yours"))


class QuoteFallbackTests(unittest.TestCase):
    def test_the_fallback_is_the_quote_its_feeling_and_followed_hashtags(self):
        quote = "You can miss someone and still know you're better without them"
        brief = build_creator_brief(
            script=f"the quote on the screen is {quote}. and video is a man walking through green hills",
            video_format="youtube_shorts",
            viewer_promise="Deep emotional resonance, relatable truth, and life perspective",
        )
        package = _content_specific_fallback(brief["topic"], [], brief)
        self.assertEqual(package["title"], f"{quote} 🥀")
        # Only the quote: the brief's prose is not a line about this quote.
        self.assertEqual(package["description"], f"“{quote}”")
        # Gate v3: the hashtags that name the video lead; #shorts is last.
        self.assertEqual(package["hashtags"], ["#quotes", "#missingyou", "#shorts"])
        self.assertTrue(all(len(tag) <= 30 and natural_tag_phrase(tag) for tag in package["tags"]))
        self.assertFalse(any("resonance" in tag for tag in package["tags"]))

    def test_a_creator_line_about_the_quote_is_kept_as_its_second_line(self):
        quote = "You can miss someone and still know you're better without them"
        promise = "A relatable reminder that missing someone does not mean they belong in your life"
        brief = build_creator_brief(script=f"On-screen quote: '{quote}'", video_format="youtube_shorts", viewer_promise=promise)
        package = _content_specific_fallback(brief["topic"], [], brief)
        self.assertEqual(package["description"], f"“{quote}”\n\n{promise}.")


class HonestVerdictTests(unittest.TestCase):
    QUOTE = "Some people are meant to be remembered, not kept"

    def gate(self, script: str | None = None, **package):
        quote = self.QUOTE if script is None else script
        base = {
            "title": self.QUOTE,
            "variants": [self.QUOTE, "Remembered, never kept: some people stay that way",
                         "The people we remember are not always the ones we keep"],
            "description": f"“{self.QUOTE}”\n\nSome goodbyes are a kind of keeping.",
            # Every Short carries both fixed tags (gate v3: missing_fixed_shorts_tags).
            "tags": ["being remembered", "yt", "shorts"], "hashtags": ["#shorts", "#quotes"],
        }
        base.update(package)
        return evaluate_package_quality(base, script=quote, creator_brief={"exact_quote": quote, "video_format": "youtube_shorts"})

    def test_a_clean_complete_package_is_green(self):
        self.assertEqual(self.gate()["verdict"], "GREEN")

    def test_a_quote_only_fallback_passes_and_notes_that_every_title_is_the_quote(self):
        # The whole quote is the owner's standard title and leads by design (gate v3), so a package
        # whose only title is the quote is noted, not limited. This is the gate without a model review.
        gate = self.gate(variants=[self.QUOTE], description=f"“{self.QUOTE}”")
        self.assertTrue(gate["passed"])
        # Exactly GREEN (it was YELLOW before gate v3, and for a while only "not RED" was asserted here).
        # Nothing limits this package any more: the quote as the only title is the owner's standard and
        # its note is "info" (plan section 6); "fewer_legitimate_alternatives" is a warning that is not in
        # LIMITING_WARNING_CODES; and a missing model review limits only the final gate of a request
        # (plan 3.2), which this call is not. Even there this copy stays GREEN, because a title and a
        # description that are the creator's exact quote need no review (REVIEW3 C1 narrowed plan 8.2 to
        # the exact quote; pinned in test_v3r2_gate_approved_packages.py and test_v3r3_gate_review3.py).
        self.assertEqual(gate["verdict"], "GREEN")
        self.assertEqual(gate["stage"], "intermediate")
        notes = {item["code"]: item["severity"] for item in gate["final_seo_quality"]["warnings"]}
        self.assertEqual(notes["title_duplicates_on_screen_quote"], "info")

    def test_a_one_word_quote_is_yellow_not_red(self):
        gate = self.gate(script="Breathe.", title="Breathe", variants=["Breathe"], description="“Breathe.”", tags=["yt", "shorts"])
        self.assertTrue(gate["passed"], gate["issues"])
        self.assertEqual(gate["verdict"], "YELLOW")

    def test_a_package_left_without_a_subject_tag_is_yellow_not_red(self):
        gate = self.gate(tags=["yt", "shorts", "viral shorts", "crypto trading"])
        self.assertTrue(gate["passed"])
        self.assertEqual(gate["verdict"], "YELLOW")
        self.assertIn("non_contextual_tags", {item["code"] for item in gate["warnings"]})

    def test_a_misquote_or_an_invented_claim_is_red(self):
        self.assertEqual(self.gate(description="Some people are meant to be remembered.")["verdict"], "RED")
        self.assertEqual(self.gate(title="They left because I asked for more", variants=[])["verdict"], "RED")

    def test_a_silence_quote_cannot_be_sold_as_comfort_but_a_love_quote_may_say_love(self):
        silence = "At the end, it's only me and the silence that knows everything."
        gate = self.gate(script=silence, title=silence, variants=[], description=f"“{silence}”\n\nA moment of comfort and peace.")
        self.assertIn("unsupported_context", {item["code"] for item in gate["issues"]})
        love = "Loving you was the easiest thing I ever did"
        gate = self.gate(script=love, title=love, variants=[], description=f"“{love}”\n\nSome love asks for nothing.")
        self.assertNotIn("unsupported_context", {item["code"] for item in gate["issues"]})
        gate = self.gate(script=love, title=love, variants=[], description=f"“{love}”\n\nSome love only shows at night.")
        self.assertIn("unsupported_context", {item["code"] for item in gate["issues"]})


class AdvisoryTagTests(unittest.TestCase):
    def test_writer_tags_are_cleaned_upload_ready(self):
        reply = {"title": "Title", "variants": ["Title"], "description": "Description.",
                 "tags": ["deep quotes,", "sad quotes, love quotes", "\"heartbreak\""], "hashtags": []}
        self.assertEqual(seo_writer._validate(reply)["tags"], ["deep quotes", "sad quotes", "love quotes", "heartbreak"])
        reply.update(tags=["Deep Quotes", "deep quotes.", "a tag that is much longer than thirty characters", "screen why"],
                     hashtags=["##quotes", "#Quotes", "shorts"])
        cleaned = seo_writer._validate(reply, short=True)
        self.assertEqual(cleaned["tags"], ["deep quotes"])
        self.assertEqual(cleaned["hashtags"], ["#quotes", "#shorts"])

    def test_brief_fragments_are_not_tag_phrases(self):
        self.assertFalse(natural_tag_phrase("screen why"))
        self.assertFalse(natural_tag_phrase("is- older get more realise how rare have"))
        self.assertFalse(natural_tag_phrase("video- there's japanese legend"))
        self.assertFalse(natural_tag_phrase("how rare have"))
        self.assertFalse(natural_tag_phrase("older get"))
        self.assertTrue(natural_tag_phrase("being valued for who you are"))
        self.assertTrue(natural_tag_phrase("no matter what"))

    def test_the_briefs_prose_never_becomes_a_final_tag(self):
        quote = "I wish memories faded as quietly as people do"
        promise = "Deep emotional resonance, relatable truth, and life perspective"
        brief = build_creator_brief(script=f"On-screen quote: '{quote}'", video_format="youtube_shorts", viewer_promise=promise)
        research = build_keyword_research(
            script=quote, creator_brief=brief, research_queries=[], entity_signals=[], youtube_results=[],
            semantic={"primary_topic": "deep emotional resonance relatable truth and life", "secondary_topics": ["fading memories"],
                      "search_intents": [], "keyword_clusters": []},
        )
        tags, evidence = select_final_tags(research, generated_tags=[], title=quote, script=quote, creator_brief=brief, is_short=True)
        self.assertNotIn("deep emotional resonance relatable truth and life", tags)
        self.assertTrue(all(len(tag) <= 30 for tag in tags))

    @patch.object(seo_writer.gemini_client, "is_available", return_value=True)
    def test_an_unrelated_tag_never_triggers_a_repair(self, _available):
        quote = "Some people are meant to be remembered, not kept"
        written = {"title": "Remembered, never kept: some people stay that way",
                   "variants": ["Remembered, never kept: some people stay that way", quote],
                   "description": f"“{quote}”\n\nSome goodbyes are a kind of keeping.",
                   "tags": ["being remembered", "crypto trading"], "hashtags": ["#shorts", "#quotes"]}
        with patch.object(seo_writer, "generate_one", side_effect=[dict(written), dict(written)]) as generate:
            packages, source = seo_writer.write_multilang_packages_with_source(
                quote, languages=["english"], creator_brief={"exact_quote": quote, "video_format": "youtube_shorts"},
            )
        self.assertEqual(generate.call_count, 1)
        self.assertEqual(source, "gemini")
        self.assertEqual(packages["english"]["tags"], ["being remembered"])


class LongFormTitleTests(unittest.TestCase):
    def test_a_specific_title_without_the_main_keyword_is_not_buried(self):
        script = ("Download and install OBS Studio, then copy my exact OBS settings for streaming smoothly on "
                  "YouTube: bitrate, encoder and output resolution.")
        evidence = {"selected_keywords": [{
            "keyword": "obs studio download", "classification": "core_topic", "demand_validated": True,
            "keyword_relevance_score": 90, "source_support_score": 100, "source_support": "script",
            "source_classification": "combined",
        }], "subject_terms": ["obs", "studio"]}
        scores = {}
        for title in ("My exact OBS settings for streaming smoothly on YouTube",
                      "Download and install OBS Studio for YouTube streaming"):
            package = {"title": title, "variants": [title], "description": script, "tags": ["obs studio download"], "hashtags": []}
            gate = evaluate_package_quality(package, script=script, creator_brief={"video_format": "tutorial"}, tag_evidence=evidence)
            scores[title] = gate["final_seo_quality"]["title_score"]
        specific, keyword_led = scores.values()
        self.assertGreaterEqual(specific, 90)
        self.assertLessEqual(keyword_led - specific, 6)


class UnresearchedTagTests(unittest.TestCase):
    """The AI Shorts path makes no research: the writer's tags stand on the quote alone."""

    QUOTE = "Stop explaining yourself to people who already decided to misunderstand you."

    def test_tags_built_on_the_quotes_own_words_survive_without_research(self):
        brief = build_creator_brief(script=self.QUOTE, video_format="youtube_shorts", exact_quote=self.QUOTE,
                                    visual_requirements="rain on a window at night")
        generated = ["misunderstood quotes", "being misunderstood", "stop explaining yourself", "self worth quotes",
                     "rainy window aesthetic", "shorts"]
        tags, evidence = select_final_tags({}, generated_tags=generated, title="Stop explaining yourself to them",
                                           script=self.QUOTE, creator_brief=brief, is_short=True)
        # Another form of the quote's word ("misunderstood") and the quote's own
        # words ("stop explaining yourself") are grounded; the footage and an
        # unsupported theme are not.
        for tag in ("misunderstood quotes", "being misunderstood"):
            self.assertIn(tag, tags)
        self.assertNotIn("rainy window aesthetic", tags)
        self.assertNotIn("self worth quotes", tags)
        # A run of the quote itself is still not a tag; the title carries it.
        self.assertNotIn("stop explaining yourself", tags)
        self.assertEqual(tags[-1], "shorts")


class FinalHashtagTests(unittest.TestCase):
    """The hashtags the creator pastes: #shorts, #quotes, then the quote's own feeling."""

    QUOTE = "You can miss someone and still know you're better without them"

    def generate(self, writer_output):
        from win_engine.feedback.history_store import HistoryStore
        from win_engine.generation.seo_generator import generate_seo_suggestions
        from win_engine.llm import gemini_client

        script = f"the quote is- {self.QUOTE}. the video is- rain on a window at night"
        brief = build_creator_brief(script=script, video_format="youtube_shorts")
        research = {"history_store": HistoryStore(":memory:"), "youtube_results": [], "entity_signals": [],
                    "top_opportunities": [], "upload_timing": {}, "thumbnail_intelligence": {}, "keyword_signals": []}
        with patch("win_engine.generation.strategy_engine.write_multilang_packages_with_source",
                   return_value=({"english": writer_output}, "gemini" if writer_output else "fallback")), \
             patch("win_engine.generation.strategy_engine.last_generation_diagnostics", return_value={}), \
             patch.object(gemini_client, "is_available", return_value=False):
            return generate_seo_suggestions(script, research, context={
                "language": "english", "region": "global", "creator_brief": brief,
            })

    def test_a_quote_short_package_carries_quotes_and_its_feeling_hashtag(self):
        writer_output = {
            "title": "Missing them is not a reason to go back 🥀",
            "variants": ["Missing them is not a reason to go back 🥀", "You can miss someone and still choose peace"],
            "description": f"“{self.QUOTE}.”\n\nSome goodbyes are a kind of healing.",
            "tags": ["missing someone quotes", "moving on"], "hashtags": ["#movingon"],
        }
        for output in (writer_output, None):  # Gemini's package and the local fallback
            with self.subTest(source="gemini" if output else "fallback"):
                response = self.generate(output)
                hashtags = response["hashtags"]
                # Gate v3: #quotes and the feeling lead, #shorts is last.
                self.assertEqual((hashtags[0], hashtags[-1]), ("#quotes", "#shorts"))
                self.assertEqual(len(hashtags), 3)
                self.assertTrue(response["description"].rstrip().endswith(" ".join(hashtags)))
                for lang_package in response["multilang"].values():
                    self.assertIn("#quotes", lang_package["hashtags"])


class RealSearchTagTests(unittest.TestCase):
    """Fragment rules catch phrases cut out of a creator's notes, never what viewers type."""

    REAL_SEARCHES = (
        "is iphone 16 worth it", "which iphone to buy", "text overlay capcut", "typewriter effect capcut",
        "stream overlay", "b roll footage", "on screen keyboard", "trash can", "things to do", "vitamin a",
        "premiere pro text overlay", "text overlay tutorial", "ai voiceover", "how to shoot b roll",
        "obs stream overlay", "typewriter effect", "what to do", "iphone 16 must have",
    )

    def select(self, script: str, generated: list[str], **brief_fields) -> tuple[list[str], dict]:
        brief = build_creator_brief(script=script, **brief_fields)
        research = build_keyword_research(
            script=script, creator_brief=brief, research_queries=[], entity_signals=[], youtube_results=[],
            semantic={"primary_topic": brief.get("topic"), "secondary_topics": [], "search_intents": [], "keyword_clusters": []},
        )
        return select_final_tags(research, generated_tags=generated, title=str(brief.get("topic") or ""),
                                 script=script, creator_brief=brief)

    def test_question_searches_production_words_and_short_endings_are_tag_phrases(self):
        for tag in self.REAL_SEARCHES:
            with self.subTest(tag=tag):
                self.assertTrue(natural_tag_phrase(tag))
        self.assertEqual(seo_writer.clean_tags(list(self.REAL_SEARCHES)), list(self.REAL_SEARCHES))

    def test_production_words_are_tags_only_when_the_video_is_about_them(self):
        tags, _ = self.select(
            "In this CapCut tutorial I show how to add a text overlay with a typewriter effect to your videos.",
            ["text overlay capcut", "typewriter effect capcut"], video_format="tutorial",
        )
        self.assertIn("text overlay capcut", tags)
        self.assertIn("typewriter effect capcut", tags)
        tags, _ = self.select(
            "In this OBS tutorial I set up a stream overlay and an on screen chat for YouTube live streaming.",
            ["stream overlay", "obs stream overlay"], video_format="tutorial",
        )
        self.assertIn("stream overlay", tags)
        tags, _ = self.select(
            "I review the iPhone 16 after a month. Is the iPhone 16 worth it? Which iPhone to buy if you are upgrading.",
            ["is iphone 16 worth it", "which iphone to buy"], video_format="review",
        )
        self.assertEqual({"is iphone 16 worth it", "which iphone to buy"} - set(tags), set())
        # A quote Short's notes on how it is made are not its subject.
        tags, evidence = self.select(
            "the quote is- You can miss someone and still know you're better without them. the video is- rain on "
            "a window, a typewriter reveal with a text overlay, no voiceover",
            ["text overlay", "typewriter reveal", "quote on the screen", "no voiceover"], video_format="youtube_shorts",
        )
        # The quote's own theme may be a tag ("missing someone quotes"); the notes never are.
        self.assertEqual(tags[-2:], ["yt", "shorts"])
        self.assertFalse({"text overlay", "typewriter reveal", "quote on the screen", "no voiceover"} & set(tags))
        self.assertLessEqual(set(tags), {"missing someone quotes", "yt", "shorts"})
        reasons = {row["keyword"]: row["reason"] for row in evidence["rejected_candidates"]}
        self.assertEqual(reasons.get("text overlay"), "production_note")
        self.assertEqual(reasons.get("typewriter reveal"), "production_note")

    def test_the_tag_length_cap_fits_the_format_and_the_script(self):
        long_form = ["samsung galaxy s25 ultra review", "how to install python on windows"]
        self.assertEqual(seo_writer.clean_tags(long_form), long_form)
        self.assertEqual(seo_writer.clean_tags(long_form, short=True), [])
        # Tamil writes a vowel as a sign on its consonant: 36 code points, 20 letters.
        tamil = "செட்டிநாடு சிக்கன் பிரியாணி செய்முறை"
        self.assertEqual(tag_length(tamil), 20)
        self.assertEqual(seo_writer.clean_tags([tamil], short=True), [tamil])
        # YouTube allows 500 characters of tags in all, counting the quotes it adds around a phrase.
        many = [f"python {word} tutorial for complete beginners" for word in (
            "lists", "loops", "classes", "strings", "files", "functions", "modules", "errors", "tuples",
            "sets", "dicts", "decorators",
        )]
        kept = seo_writer.clean_tags(many)
        self.assertLess(len(kept), len(many))
        self.assertLessEqual(sum(len(tag) + 2 for tag in kept) + len(kept) - 1, 500)


class QuoteTitleReviewTests(unittest.TestCase):
    SPLICE = "You don’t lose people because you stopped caring, you lose them because they stopped trying."

    def test_a_straight_apostrophe_does_not_hide_a_cut_or_a_missing_turn(self):
        quote = ("The older you get, the more you realize it’s not about who knows you the longest ... "
                 "But it’s more about who makes you seen, felt, heard and loved.")
        for title in ("But it's more about who makes you seen felt heard", "But it’s more about who makes you seen felt heard"):
            with self.subTest(title=title):
                self.assertIn("quote_title_cut", _codes(title, quote))
        self.assertIn("missing_quote_payoff", _codes("You don't lose people because you stopped caring", self.SPLICE))

    def test_a_comma_splice_after_a_negated_clause_is_the_quotes_turn(self):
        self.assertEqual(quote_punchline(self.SPLICE).rstrip("."), "you lose them because they stopped trying")
        self.assertIn("missing_quote_payoff", _codes("You don’t lose people because you stopped caring", self.SPLICE))
        reversed_title = "Because you stopped caring, you lose them because they stopped trying"
        self.assertIn("reversed_quote_meaning", _codes(reversed_title, self.SPLICE))
        # At 91 characters the whole quote fits a title, so it is kept whole (gate v3).
        title = safe_quote_title(self.SPLICE)
        self.assertEqual(title, self.SPLICE.rstrip("."))
        self.assertEqual(_codes(title, self.SPLICE), set())

    def test_hope_as_a_noun_and_a_question_mark_do_not_excuse_a_reversal(self):
        self.assertTrue(title_reverses_quote("Give up hope when the night is long", "Never give up hope, even when the night is long"))
        self.assertTrue(title_reverses_quote("Why I finally stopped loving you?", "I never stopped loving you"))
        # A wish states what is not so, and a question may rephrase a question.
        self.assertFalse(title_reverses_quote("Memories never fade as quietly as people do", "I wish memories faded as quietly as people do"))
        self.assertFalse(title_reverses_quote(
            "Did I deserve the bare minimum?", "A part of me will always wonder... didn’t I at least deserve the bare minimum from them?",
        ))

    def test_a_keyword_quotes_phrase_anywhere_in_the_title_fails(self):
        self.assertIn("keyword_quotes_title", _codes(
            "Heart touching sad pain quotes for missing someone", "I miss you more than words can say",
        ))

    def test_a_turn_word_that_ends_the_quote_is_not_its_turn(self):
        quote = "I asked for your time, you gave me excuses instead."
        self.assertEqual(quote_punchline(quote), "")
        self.assertEqual(_codes(quote, quote), set())

    def test_a_relative_clause_keeps_its_determiner_and_a_fragment_never_beats_a_complete_span(self):
        # 98 characters fit a title whole (gate v3); one word more and the relative clause is the title.
        whole = "One day you will realise you were the only thing that could have saved you from yourself all along"
        self.assertEqual(safe_quote_title(whole), whole)
        title = safe_quote_title(whole.replace("One day", "One quiet day"))
        self.assertEqual(title, "The only thing that could have saved you from yourself all along")
        title = safe_quote_title("Never be ashamed of your big dreams when the people around you have small ones and cannot understand it")
        self.assertEqual(title, "Never be ashamed of your big dreams")
        quote = ("Do not ever let anyone tell you that your dreams are too big, especially when the people around you "
                 "have small ones and cannot understand it")
        self.assertEqual(safe_quote_title(quote), "Do not ever let anyone tell you that your dreams are too big")
        cut = "Do not ever let anyone tell you that your dreams are too big, especially"
        gate = evaluate_package_quality(
            {"title": cut, "variants": [cut], "description": f"“{quote}”", "tags": [], "hashtags": []},
            script=quote, creator_brief={"exact_quote": quote, "video_format": "youtube_shorts"},
        )
        self.assertEqual([row["title"] for row in gate["rejected_candidates"]], [cut])

    def test_tamil_quote_words_are_read_whole(self):
        quote = "உன்னை நினைக்காத நாளே இல்லை என் வாழ்க்கையில் ஒவ்வொரு நாளும் நீ தான்"
        self.assertEqual(_codes(quote, quote), set())
        self.assertIn("quote_title_cut", _codes("உன்னை நினைக்காத நாளே இல்லை என்", quote))


class FeelingAndHashtagReviewTests(unittest.TestCase):
    def test_a_feeling_comes_from_a_feeling_word_the_quote_does_not_negate(self):
        for quote in ("A grateful heart is a happy heart", "Follow your heart",
                      "Don't cry because it's over, smile because it happened"):
            with self.subTest(quote=quote):
                self.assertEqual(feeling_hashtag(quote), "")
                self.assertEqual(_feeling_emoji(quote), "")
        self.assertEqual(feeling_hashtag("The heart has a strange habit of missing people the mind already learned to forget."),
                         "#missingyou")
        self.assertEqual(feeling_hashtag("Even when my heart is broken I keep going"), "#heartbreak")
        self.assertEqual(_feeling_emoji("Even when my heart is broken I keep going"), "💔")

    def test_a_lowercase_coined_hashtag_counts_as_a_compound(self):
        self.assertEqual(focused_short_hashtags([], proposed=["#lettinggoofthewrongperson"]), ["#shorts"])
        for hashtag in ("#heartbreak", "#selfworth", "#missingyou", "#sadquotes", "#deepquotes", "#forgiveness", "#loneliness"):
            with self.subTest(hashtag=hashtag):
                self.assertEqual(_hashtag_length(hashtag), 1)
        # A long established label is one compound, not a phrase.
        self.assertEqual(focused_short_hashtags([], proposed=["#relationshipquotes"]), ["#relationshipquotes", "#shorts"])
        self.assertEqual(focused_short_hashtags([], proposed=["#inspirationalquotes", "#unconditionallove"]),
                         ["#inspirationalquotes", "#shorts"])
        quote = "Some people are meant to be remembered, not kept"
        gate = evaluate_package_quality(
            {"title": quote, "variants": [quote], "description": f"“{quote}”", "tags": ["shorts"],
             "hashtags": ["#shorts", "#quotes", "#lettinggoofthewrongperson"]},
            script=quote, creator_brief={"exact_quote": quote, "video_format": "youtube_shorts"},
        )
        self.assertIn("#lettinggoofthewrongperson", {item.get("hashtag") for item in gate["warnings"]})


class GatedPackageTests(unittest.TestCase):
    def test_a_tag_or_hashtag_the_final_gate_drops_does_not_ship(self):
        from win_engine.feedback.history_store import HistoryStore
        from win_engine.generation.seo_generator import generate_seo_suggestions
        from win_engine.llm import gemini_client

        script = ("In this tutorial I show how to install Python on Windows, add it to the PATH and run your "
                  "first script from the command prompt.")
        brief = build_creator_brief(script=script, video_format="tutorial")
        coined = "#InstallPythonOnWindowsToday"
        writer_output = {
            "title": "How to install Python on Windows and run your first script",
            "variants": ["How to install Python on Windows and run your first script",
                         "Install Python on Windows, add it to PATH and run a script"],
            "description": "Install Python on Windows, add it to the PATH and run your first script from the command prompt.",
            "tags": ["install python on windows"], "hashtags": ["#Python"],
        }
        research = {"history_store": HistoryStore(":memory:"), "youtube_results": [], "entity_signals": [],
                    "top_opportunities": [], "upload_timing": {}, "thumbnail_intelligence": {}, "keyword_signals": []}

        def refine(package, **_kwargs):
            # A repair may bring a tag or hashtag only the final gate judges.
            return {**package, "tags": [*package["tags"], "crypto trading"],
                    "hashtags": [*package["hashtags"], coined]}, {"attempted": False}

        with patch("win_engine.generation.strategy_engine.write_multilang_packages_with_source",
                   return_value=({"english": writer_output}, "gemini")), \
             patch("win_engine.generation.strategy_engine.last_generation_diagnostics", return_value={}), \
             patch("win_engine.generation.seo_generator.refine_package", side_effect=refine), \
             patch.object(gemini_client, "is_available", return_value=False):
            response = generate_seo_suggestions(script, research, context={
                "language": "english", "region": "global", "creator_brief": brief,
            })
        notes = response["generation_quality"]["warnings"]
        self.assertIn(coined, {item.get("hashtag") for item in notes})
        self.assertIn("crypto trading", {item.get("tag") for item in notes})
        self.assertNotIn(coined, response["hashtags"])
        self.assertNotIn(coined, response["description"])
        self.assertNotIn("crypto trading", response["tags"])
        self.assertNotIn("crypto trading", response["keyword_research"]["selected_tags"])
        self.assertTrue(response["description"].rstrip().endswith(" ".join(response["hashtags"])))


class GateReviewRegressionTests(unittest.TestCase):
    """The quote's own words are never a fault, and a real fault is never hidden."""

    def gate(self, quote: str, titles: list[str], description: str, script: str | None = None, **brief):
        package = {"title": titles[0], "variants": titles, "description": description,
                   "tags": ["missing someone", "yt", "shorts"], "hashtags": ["#shorts", "#quotes"]}
        return evaluate_package_quality(package, script=script or quote, creator_brief={
            "exact_quote": quote, "video_format": "youtube_shorts", **brief,
        })

    @staticmethod
    def codes(gate) -> set[str]:
        return {item["code"] for item in [*gate["issues"], *(i for r in gate["rejected_candidates"] for i in r["issues"])]}

    def test_the_quotes_own_ellipsis_is_not_a_cut(self):
        quote = "I miss you... more than words can say"
        self.assertEqual(_codes(quote, quote), set())
        self.assertEqual(safe_quote_title(quote), quote)
        self.assertIn("quote_title_cut", _codes("I miss you...", quote))
        self.assertIn("quote_title_cut", _codes("Some nights the missing never ends...", quote))

    def test_a_quote_broken_over_lines_keeps_its_turn(self):
        quote = "You don't lose people because you stopped caring, you lose them\nbecause they stopped trying."
        self.assertIn("missing_quote_payoff", _codes("You don't lose people because you stopped caring", quote))

    def test_a_new_clause_after_a_denial_is_not_denied(self):
        quote = "I can't sleep at night and I keep thinking about you"
        self.assertFalse(title_reverses_quote("Why I keep thinking about you", quote))
        self.assertTrue(title_reverses_quote("I can sleep at night", quote))

    def test_a_quote_ending_on_a_preposition_is_a_complete_title(self):
        from win_engine.analysis.generation_quality import title_fluency_issues

        quote = "Find someone who is worth fighting for"
        self.assertEqual(title_fluency_issues(quote, quote=quote), [])
        self.assertEqual(title_fluency_issues(
            "Find someone worth fighting for", quote="Find someone worth fighting for, and never let them go"), [])
        self.assertTrue(title_fluency_issues(quote))
        self.assertTrue(title_fluency_issues(
            "Stop explaining yourself to", quote="Stop explaining yourself to people who never listen"))
        gate = self.gate(quote, [quote, "The people who are worth fighting for"],
                         f"“{quote}”\n\nSome people are worth every fight.")
        self.assertNotIn("broken_title_grammar", self.codes(gate))
        self.assertTrue(gate["passed"], gate["issues"])

    def test_a_quote_ending_on_about_is_not_a_fragment(self):
        quote = "This is the quiet life I always dream about"
        codes = self.codes(self.gate(quote, [quote], f"“{quote}”\n\nFor the quiet dreamers."))
        self.assertNotIn("title_fragment", codes)
        self.assertNotIn("broken_title_grammar", codes)

    def test_a_quotes_own_verbs_do_not_make_it_a_tutorial(self):
        from win_engine.analysis.generation_quality import source_supports_instructional_framing

        quote = "Don't try to change people who use you"
        brief = {"exact_quote": quote, "video_format": "youtube_shorts"}
        self.assertFalse(source_supports_instructional_framing(f'Quote: "{quote}" Background: rain on a window', brief))
        self.assertTrue(source_supports_instructional_framing(
            f'Quote: "{quote}" Check the filter, then adjust the fan to stop the noise', brief))

    def test_to_or_how_twice_around_a_verb_is_grammatical(self):
        from win_engine.analysis.generation_quality import title_fluency_issues

        for title in ("How to Talk to Your Kids About Money", "Learn to listen to your heart",
                      "How to Know How Much to Charge"):
            with self.subTest(title=title):
                self.assertEqual(title_fluency_issues(title), [])
        for title in ("How to you how make cold brew", "Going to to the gym", "How to make to make cold brew"):
            with self.subTest(title=title):
                self.assertTrue(title_fluency_issues(title))

    def test_quote_words_are_not_narration_or_instruction(self):
        quote = "Sometimes you just need someone to listen to you without judging"
        gate = self.gate(quote, [quote], f"“{quote}”\n\nFor the nights you needed to be heard.", voice_over="none")
        self.assertNotIn("voice_over_contradiction", self.codes(gate))
        gate = self.gate(quote, [quote], f"“{quote}”\n\nListen to the voice-over till the end.", voice_over="none")
        self.assertIn("voice_over_contradiction", self.codes(gate))
        quote = "One day you will learn how to let go of what keeps hurting you"
        self.assertNotIn("unsupported_instructional_framing",
                         self.codes(self.gate(quote, [quote], f"“{quote}”\n\nLetting go takes time.")))
        self.assertIn("unsupported_instructional_framing",
                      self.codes(self.gate(quote, [quote], f"“{quote}”\n\nHere are 3 tips for letting go.")))

    def test_a_straight_apostrophe_keeps_the_exact_quote(self):
        quote = "It’s okay to not be okay all the time, you are still enough"
        straight = self.gate(quote, [quote], "“It's okay to not be okay all the time, you are still enough”\n\nFor heavy days.")
        self.assertNotIn("quote_fidelity", self.codes(straight))
        changed = self.gate(quote, [quote], "“It is okay to not be okay all the time, you are still enough”\n\nFor heavy days.")
        self.assertIn("quote_fidelity", self.codes(changed))

    def test_a_short_quote_kept_whole_is_not_vague_beside_a_described_scene(self):
        gate = self.gate("Keep going.", ["Keep going"], "“Keep going.”\n\nOne step at a time.",
                         script='Quote: "Keep going." Background: a long empty road at sunrise with soft clouds')
        self.assertNotIn("title_too_vague", self.codes(gate))
        self.assertTrue(gate["passed"], gate["issues"])

    def test_one_emoji_with_a_skin_tone_or_zwj_counts_once(self):
        mending_heart = chr(0x2764) + chr(0xFE0F) + chr(0x200D) + chr(0x1FA79)
        quote = "Healing is slow, but it is still healing"
        for title in (f"Healing slowly, but still healing {mending_heart}{chr(0x1F940)}",
                      f"Healing slowly, but still healing {chr(0x1F64F)}{chr(0x1F3FD)}{chr(0x1F494)}"):
            with self.subTest(title=title):
                self.assertNotIn("excessive_title_emojis", self.codes(self.gate(quote, [title], f"“{quote}”")))
        three = f"Healing slowly, but still healing {chr(0x1F940)}{chr(0x1F494)}{chr(0x1F319)}"
        self.assertIn("excessive_title_emojis", self.codes(self.gate(quote, [three], f"“{quote}”")))

    def test_a_string_list_field_is_read_as_items_not_characters(self):
        from win_engine.analysis.generation_quality import apply_quality_gate

        quote = "I miss you more than words can say"
        variant = "Missing you more than words can say"
        package = {"title": quote, "variants": variant, "description": f"“{quote}”",
                   "tags": "missing someone", "hashtags": "#quotes #missingyou"}
        gate = evaluate_package_quality(package, script=quote, creator_brief={"exact_quote": quote, "video_format": "youtube_shorts"})
        self.assertIn(variant, {item["title"] for item in [*gate["accepted_candidates"], *gate["rejected_candidates"]]})
        self.assertFalse({"excessive_hashtags", "duplicate_hashtag"} & {item["code"] for item in gate["warnings"]})
        cleaned = apply_quality_gate(package, gate)
        self.assertEqual(cleaned["hashtags"], ["#quotes", "#missingyou"])
        self.assertIsInstance(cleaned["tags"], list)
        hashtags = focused_short_hashtags("cold brew coffee")
        self.assertEqual([item.casefold() for item in hashtags], ["#coldbrewcoffee", "#shorts"])

    def test_a_leading_emoji_does_not_hide_a_generic_template(self):
        quote = "I miss you more than words can say"
        gate = self.gate(quote, [f"{chr(0x1F494)} The honest truth about missing you"], f"“{quote}”")
        self.assertIn("generic_template", self.codes(gate))


class YouTubeSafeQuoteTests(unittest.TestCase):
    """YouTube rejects "<" and ">", so the copy carries "‹" and "›"; the gate still reads the exact quote."""

    QUOTE = "Self-respect > attention. Always."
    WRITTEN = {
        "title": QUOTE,
        "variants": [QUOTE, "Choose self-respect over attention, always", "Your self-respect is worth more than attention"],
        "description": f"“{QUOTE}”\n\nKnow your worth.",
        "tags": ["self respect quotes", "self respect"], "hashtags": ["#selfrespect"],
    }

    def generate(self, writer_output, *, ai_short: bool = False) -> dict:
        from win_engine.feedback.history_store import HistoryStore
        from win_engine.generation import ai_shorts
        from win_engine.generation.seo_generator import generate_seo_suggestions
        from win_engine.llm import gemini_client

        store = HistoryStore(":memory:")
        if ai_short:
            # The AI Shorts page's own brief and research, without its network tag check.
            script = self.QUOTE
            brief = ai_shorts.creator_brief_for_quote(self.QUOTE, {}, language="english", region="global")
            research = ai_shorts.lean_research(store, brief)
        else:
            script = f"the quote is- {self.QUOTE} the video is- rain on a window at night"
            brief = build_creator_brief(script=script, video_format="youtube_shorts", exact_quote=self.QUOTE)
            research = {"history_store": store, "youtube_results": [], "entity_signals": [], "top_opportunities": [],
                        "upload_timing": {}, "thumbnail_intelligence": {}, "keyword_signals": []}
        with patch("win_engine.generation.strategy_engine.write_multilang_packages_with_source",
                   return_value=({"english": writer_output}, "gemini" if writer_output else "fallback")), \
             patch("win_engine.generation.strategy_engine.last_generation_diagnostics", return_value={}), \
             patch.object(gemini_client, "is_available", return_value=False):
            return generate_seo_suggestions(script, research, context={
                "language": "english", "region": "global", "creator_brief": brief,
            })

    def test_a_youtube_safe_description_and_title_keep_the_exact_quote(self):
        from win_engine.generation.seo_generator import format_upload_ready_description

        for quote in ("Peace > drama.", "I <3 you more than words can say", self.QUOTE):
            with self.subTest(quote=quote):
                description = format_upload_ready_description(
                    f"“{quote}”\n\nKnow what you are worth.", ["#shorts", "#quotes"], category="quotes")
                title = quote.replace("<", "‹").replace(">", "›")
                self.assertFalse({"<", ">"} & set(description))
                gate = evaluate_package_quality(
                    {"title": title, "variants": [title], "description": description,
                     "tags": ["self respect", "yt", "shorts"], "hashtags": ["#shorts", "#quotes"]},
                    script=quote, creator_brief={"exact_quote": quote, "video_format": "youtube_shorts"},
                )
                self.assertNotIn("quote_fidelity", {item["code"] for item in gate["issues"]})
                self.assertTrue(gate["passed"], gate["issues"])
                self.assertEqual([row["title"] for row in gate["accepted_candidates"]], [title])
        # "‹" stands for "<" only: a changed quote still fails.
        gate = evaluate_package_quality(
            {"title": "Peace over drama, every time", "variants": [], "description": "“Peace ‹ drama.”",
             "tags": [], "hashtags": []},
            script="Peace > drama.", creator_brief={"exact_quote": "Peace > drama.", "video_format": "youtube_shorts"},
        )
        self.assertIn("quote_fidelity", {item["code"] for item in gate["issues"]})

    def test_creator_and_ai_shorts_packages_ship_safe_copy_that_passes(self):
        for name, output, ai_short in (("creator", self.WRITTEN, False), ("creator fallback", None, False),
                                       ("ai shorts", self.WRITTEN, True)):
            with self.subTest(path=name):
                response = self.generate(output, ai_short=ai_short)
                titles = [response["title"], *response["title_variants"]]
                copy = [*titles, response["description"], *(
                    text for package in response["multilang"].values()
                    for text in (package["title"], *package["variants"], package["description"])
                )]
                self.assertEqual([text for text in copy if "<" in text or ">" in text], [])
                self.assertIn("Self-respect › attention. Always.", response["description"])
                gate = response["generation_quality"]
                self.assertNotIn("quote_fidelity", {item["code"] for item in gate["issues"]})
                self.assertTrue(gate["passed"], gate["issues"])
                self.assertIn(gate["verdict"], {"GREEN", "YELLOW"})
                # Refinement scored the same package as passing, before and after.
                refinement = response["generation_trace"]["quality_refinement"]
                self.assertNotEqual(refinement["before"]["verdict"], "RED")
                self.assertNotEqual(refinement["after"]["verdict"], "RED")
                # The title carrying the quote is delivered safe, and the gate still passes it.
                quoted = next((title for title in titles if "Self-respect › attention" in title), None)
                self.assertIsNotNone(quoted, titles)
                row = next(row for row in response["title_thumbnail_packages"] if row["title"] == quoted)
                self.assertEqual(row["quality_gate"]["status"], "pass")


if __name__ == "__main__":
    unittest.main()
