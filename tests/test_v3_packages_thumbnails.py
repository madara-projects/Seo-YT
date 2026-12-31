"""Gate v3, work package 4: the text a package proposes for the thumbnail.

The subway Short (run 98) got "NEW YORK CITY": a tag that happened to be in
the title. The creator's own direction said "Sunny street above a flooded
station: NO HUMANS. NO PUMPS." and was ignored. Other lines that shipped were
cut mid-idea: "KNOWING YOU DON'T TRULY", "FEEL LIKE", "DIDN'T LOSE", "WHY
SANTA". These tests pin the replacement: the creator's overlay text when the
direction clearly gives one, otherwise a complete idea from the title, never
a bare place or tag while one exists, and for a "what if" video never a line
that states the event as fact.

Round 2 (plan 8.3, 24 Dec): a line is the creator's text, the writer's line
or a complete clause of the title, and otherwise nothing. The cases that
used to end in a window of the title, a tag or "WATCH THIS" now end in an
empty line with source "none"; tests/test_v3r2_packages_fragments.py holds
the tests written for that contract.
"""

import unittest
from unittest.mock import patch

from win_engine.analysis import package_builder as pb
from win_engine.analysis.package_builder import (
    LAST_RESORT_THUMBNAIL_TEXT, SHORTS_THUMBNAIL_NOTE, build_title_thumbnail_packages, creator_overlay_text,
    fallback_thumbnail_text, package_thumbnail_texts, thumbnail_text_candidates,
)

SUBWAY = (
    "If every human vanished, New York's subway could start flooding on a perfectly sunny day. Look at the tracks. "
    "Water seeps in, even when it isn't raining. On a typical day, the pumps pull out about thirteen million gallons. "
    "As parts of the power grid fail, and pumps shut down, that water starts to collect. Above ground, traffic lights "
    "go dark. Over the years, plants take root in cracks nobody comes back to seal. The city looked like it ran "
    "itself. Millions of people were keeping it that way."
)
SUBWAY_IDEA = "Sunny street above a flooded station: NO HUMANS. NO PUMPS."
SUBWAY_BRIEF = {
    "content": SUBWAY, "video_format": "youtube_shorts",
    "unique_angle": ("New York's subway could flood on a sunny day, because pumps remove about 13 million gallons "
                     "of water on a typical day"),
    "claim_restrictions": "Say could start flooding. Do not give hours or days until it floods.",
}
SUBWAY_TAGS = ["new york city", "nyc subway", "subway flooding", "new york subway"]
VANISHED = "What if humans vanished? NYC's subway could flood on a sunny day"
SUNNY = "Why NYC Subways Could Flood on a Sunny Day"
AFTER_DARK = "Why New York City Subways Could Flood After Dark"

CHENNAI = (
    "Imagine leaving footprints in snow on Marina Beach. A December night in Chennai usually gets down to around 22 "
    "degrees Celsius. In this version, the air gets cold enough for snow. The first flakes vanish on the warm road. "
    "Then they start sticking to car roofs. If the cold holds, even the sand starts turning white. Then the warmth "
    "returns. And your snowman on Marina Beach is just a carrot in the sand."
)
CHENNAI_BRIEF = {"content": CHENNAI, "video_format": "youtube_shorts",
                 "claim_restrictions": "The snow is imaginary. Never suggest it really snowed or is forecast."}
CHENNAI_TITLES = ["What if it actually snowed on Marina Beach?", "What if it snowed in Chennai? Marina Beach turns white",
                  "Imagine snow on Marina Beach this Christmas"]
CHENNAI_TAGS = ["marina beach", "snow in chennai", "chennai snow"]

# Words no line may end on, and none may start on except a negation ("CAN'T HEAL").
HANGING_END = {"like", "the", "a", "an", "you", "truly", "really", "why", "didn't", "don't", "of", "to", "and", "when",
               "could", "would", "on", "in", "if", "it", "they", "actually"}
HANGING_START = {"like", "the", "a", "an", "truly", "really", "of", "to", "and", "on", "in", "it", "they"}


def packages(titles, brief, tags=None, **kwargs):
    return build_title_thumbnail_packages([{"title": title} for title in titles], brief, validated=True,
                                          focus_phrases=tags or [], **kwargs)


def without_source_rules():
    """The package builder as it runs when WP1's module is absent."""
    return patch.multiple(pb, _fidelity_issues=None, _source_is_hypothetical=None)


class CreatorOverlayTextTests(unittest.TestCase):
    def test_text_the_direction_clearly_gives_is_extracted(self):
        cases = {
            SUBWAY_IDEA: "NO HUMANS. NO PUMPS.",
            'big text "NEVER FIT IN?" over a torn photo': "NEVER FIT IN?",
            "big text “NEVER FIT IN?” over a torn photo": "NEVER FIT IN?",
            "Bold text: flood on a sunny day": "FLOOD ON A SUNNY DAY",
            "A dark platform. The caption says no humans, no pumps over the flooded track": "NO HUMANS, NO PUMPS",
            "Empty station, the sign reads: closed for good": "CLOSED FOR GOOD",
            "My face, shocked, and the words 'IT FLOODS ANYWAY' in yellow": "IT FLOODS ANYWAY",
            "NO HUMANS. NO PUMPS.": "NO HUMANS. NO PUMPS.",
            "A torn photo with \"Where did everyone go?\" across it": "WHERE DID EVERYONE GO?",
        }
        for idea, expected in cases.items():
            with self.subTest(idea=idea):
                self.assertEqual(creator_overlay_text(idea)[:1], [expected])

    def test_a_direction_for_the_picture_is_not_text(self):
        for idea in (
            "Show me holding the phone with the battery graph behind me",   # tests/test_source_integrity.py
            "Sunny street above a flooded station",
            "A close-up of the USB port on my laptop",
            "Me holding the \"Galaxy S25\" box next to the old phone",        # a product name, not overlay text
            "Split image: LEFT a sunny street, RIGHT a flooded platform",   # single capitals are layout
            "A flooded platform, NO TEXT",
            "Wide shot of the station without text or people",
            "SHOW ME HOLDING THE PHONE WITH THE BATTERY GRAPH BEHIND ME AND SMILING",  # all capitals says nothing
            "A man says goodbye to his dog at the door",
            "", None,
        ):
            with self.subTest(idea=idea):
                self.assertEqual(creator_overlay_text(idea), [])

    def test_each_sentence_of_the_overlay_is_also_a_line(self):
        self.assertEqual(creator_overlay_text(SUBWAY_IDEA), ["NO HUMANS. NO PUMPS.", "NO HUMANS", "NO PUMPS"])

    def test_a_long_run_of_capitals_is_not_one_thumbnail_line(self):
        idea = "Poster: THE CITY THAT RAN ITSELF FOR ONE HUNDRED YEARS IS NOW UNDER WATER"
        for line in creator_overlay_text(idea):
            self.assertLessEqual(len(line.split()), 8)


class CreatorDirectionPackageTests(unittest.TestCase):
    BRIEF = {**SUBWAY_BRIEF, "thumbnail_idea": SUBWAY_IDEA}

    def test_package_a_carries_the_creators_text_and_says_where_it_came_from(self):
        built = packages([VANISHED, SUNNY, AFTER_DARK], self.BRIEF, SUBWAY_TAGS)
        self.assertEqual(built[0]["thumbnail_text"], "NO HUMANS. NO PUMPS.")
        # Round 2: "After Dark" contradicts the script, so no clause of it is offered: that package has no line.
        self.assertEqual([item["thumbnail_source"] for item in built], ["creator_direction", "title", "none"])
        self.assertEqual(built[2]["thumbnail_text"], "")
        # The whole direction is still the visual of every package.
        self.assertTrue(all(item["thumbnail_visual"] == SUBWAY_IDEA for item in built))
        # The other packages keep their own title's line, not a piece of the creator's.
        for item in built[1:]:
            self.assertNotIn(item["thumbnail_text"], {"NO HUMANS", "NO PUMPS", "NO HUMANS. NO PUMPS."})

    def test_a_plain_direction_is_never_text(self):
        brief = {"thumbnail_idea": "Show me holding the phone with the battery graph behind me"}
        package = build_title_thumbnail_packages(
            [{"title": "Samsung Galaxy S25 Ultra battery test after a week"}], brief, validated=True,
            focus_phrases=["galaxy s25 ultra battery"],
        )[0]
        # Round 2: the title is a label with no clause and a tag is no line, so nothing is suggested.
        self.assertEqual((package["thumbnail_text"], package["thumbnail_source"]), ("", "none"))
        self.assertEqual(package["thumbnail_visual"], brief["thumbnail_idea"])
        written = build_title_thumbnail_packages(
            [{"title": "Samsung Galaxy S25 Ultra battery test after a week"}], brief, validated=True,
            focus_phrases=["galaxy s25 ultra battery"],
            writer_lines={"Samsung Galaxy S25 Ultra battery test after a week": "7 DAYS. ONE CHARGE?"},
        )[0]
        self.assertEqual((written["thumbnail_text"], written["thumbnail_source"]), ("7 DAYS. ONE CHARGE?", "writer"))

    def test_a_quote_short_uses_the_creators_quoted_text(self):
        quote = "You never fit in because you were never meant to."
        brief = {"exact_quote": quote, "on_screen_text": quote, "video_format": "youtube_shorts",
                 "thumbnail_idea": 'big text "NEVER FIT IN?" over a torn photo'}
        built = packages(["You never fit in because you were never meant to", "Have you ever felt you never fit in?"],
                         brief, ["feeling out of place"])
        self.assertEqual((built[0]["thumbnail_text"], built[0]["thumbnail_source"]), ("NEVER FIT IN?", "creator_direction"))
        self.assertNotEqual(built[1]["thumbnail_text"], "NEVER FIT IN?")
        self.assertIn(built[1]["thumbnail_source"], {"title", "none"})


class NoBarePlaceOrTagTests(unittest.TestCase):
    def test_the_subway_package_no_longer_reads_new_york_city(self):
        built = packages([AFTER_DARK, SUNNY, VANISHED], SUBWAY_BRIEF, SUBWAY_TAGS)
        texts = [item["thumbnail_text"] for item in built]
        tag_lines = {tag.upper() for tag in SUBWAY_TAGS}
        for text in texts:
            self.assertNotIn(text, tag_lines)
            self.assertNotIn(text, {"NEW YORK", "NEW YORK CITY", "NYC"})
        self.assertEqual(texts, ["", "WHY NYC SUBWAYS COULD FLOOD", "WHAT IF HUMANS VANISHED"])
        self.assertEqual([item["thumbnail_source"] for item in built], ["none", "title", "title"])

    def test_the_same_holds_without_the_source_rules(self):
        with without_source_rules():
            texts = [item["thumbnail_text"] for item in packages([AFTER_DARK, SUNNY, VANISHED], SUBWAY_BRIEF, SUBWAY_TAGS)]
        for text in texts:
            self.assertNotIn(text, {tag.upper() for tag in SUBWAY_TAGS} | {"NEW YORK", "NEW YORK CITY"})

    def test_a_bare_name_is_never_a_line(self):
        brief = {"content": ("The subway under New York City floods when its pumps stop. The pumps remove about "
                             "thirteen million gallons a day."), "video_format": "youtube_shorts"}
        lines = thumbnail_text_candidates("Why New York City Subways Flood When Pumps Stop", brief, SUBWAY_TAGS)
        # Round 2: only clauses of the title; the names and the tags it contains are no longer kept "for a
        # title that offers nothing else".
        self.assertEqual(lines, ["NEW YORK CITY SUBWAYS FLOOD", "PUMPS STOP"])
        names = {"new", "york", "city"}
        for line in ("WHY NEW YORK CITY", "NEW YORK CITY"):   # a question word in front changes nothing
            self.assertTrue(pb._is_bare_name(line, names))
            self.assertTrue(pb.is_fragment_line(line, "Why New York City Subways Flood When Pumps Stop", brief))
        self.assertNotIn("SUBWAY FLOODING", lines)             # a tag

    def test_a_line_never_starts_or_stops_inside_a_name(self):
        with without_source_rules():
            lines = thumbnail_text_candidates(AFTER_DARK, SUBWAY_BRIEF, SUBWAY_TAGS)
            lines += thumbnail_text_candidates("Imagine snow on Marina Beach this Christmas", CHENNAI_BRIEF, CHENNAI_TAGS)
        for line in lines:
            self.assertFalse(line.startswith(("YORK ", "CITY ", "BEACH ")), line)
            self.assertFalse(line.endswith((" NEW", " MARINA")), line)

    def test_a_long_videos_tags_are_not_its_thumbnail_text(self):
        brief = {"content": "I test the Samsung Galaxy S25 Ultra battery for a week of normal use in New York City.",
                 "video_format": "review"}
        package = packages(["Samsung Galaxy S25 Ultra battery test after a week in New York City"], brief,
                           ["new york city", "galaxy s25 ultra battery"])[0]
        # Round 2: "GALAXY S25 ULTRA BATTERY" was a tag found in the title. A tag is never a line.
        self.assertEqual((package["thumbnail_text"], package["thumbnail_source"]), ("", "none"))
        self.assertEqual(package["thumbnail_note"], pb.NO_THUMBNAIL_LINE_NOTE)   # no Shorts sentence on a long video

    def test_a_title_that_is_nothing_but_a_name_has_no_line(self):
        brief = {"content": "We spent a day in Munnar. Then we drove up to Top Station.", "video_format": "vlog"}
        package = packages(["Munnar Top Station"], brief, ["munnar top station"])[0]
        self.assertEqual((package["thumbnail_text"], package["thumbnail_source"]), ("", "none"))


class CompleteLineTests(unittest.TestCase):
    def assert_complete(self, text):
        words = text.casefold().replace("’", "'").replace("?", "").replace(".", "").split()
        self.assertGreaterEqual(len(words), 2, text)
        self.assertNotIn(words[-1], HANGING_END, text)
        self.assertNotIn(words[0], HANGING_START, text)

    def test_the_live_fragments_are_gone(self):
        quote_brief = {"exact_quote": "x", "video_format": "youtube_shorts"}
        santa = {"content": ("To reach every home in one night, Santa would have to visit about a thousand homes "
                             "every second. At that speed, the sleigh would face enormous air resistance."),
                 "video_format": "youtube_shorts"}
        cases = [
            ("Loneliness is knowing you don't truly belong anywhere.", quote_brief, [], "KNOWING YOU DON'T TRULY"),
            ("If you feel like you do not fit in anywhere", quote_brief, ["feeling out of place"], "FEEL LIKE"),
            ("You didn't lose them, you outgrew them", quote_brief, [], "DIDN'T LOSE"),
            ("You didn't lose them. You outgrew who needed them", quote_brief, [], "DIDN'T LOSE"),
            ("Why Santa Would Need a Thousand Homes a Second", santa, ["why santa", "santa claus"], "WHY SANTA"),
            ("How Fast Would Santa Have to Travel?", santa, ["why santa", "santa claus"], "FAST WOULD SANTA"),
            ("Why Santa can't be real, according to physics", santa, ["why santa", "santa claus"], "WHY SANTA"),
        ]
        for title, brief, tags, live in cases:
            with self.subTest(title=title):
                text = packages([title], brief, tags)[0]["thumbnail_text"]
                self.assertNotEqual(text, live)
                self.assertNotEqual(text, "SANTA CLAUS")
                # Round 2: a title with no complete clause gives no line at all.
                if text:
                    self.assert_complete(text)
                    self.assertFalse(pb.is_fragment_line(text, title, brief))

    def test_an_object_pronoun_completes_the_verb_it_follows(self):
        text = packages(["You didn't lose them, you outgrew them"], {"exact_quote": "x"}, [])[0]["thumbnail_text"]
        self.assertEqual(text, "YOU DIDN'T LOSE THEM")   # the whole clause, with its subject
        self.assertTrue(pb.is_fragment_line("DIDN'T LOSE"))
        self.assertFalse(pb.is_fragment_line("DIDN'T LOSE THEM"))

    def test_a_shorts_line_is_a_clause_not_the_tail_of_one(self):
        with without_source_rules():
            brief = {key: value for key, value in SUBWAY_BRIEF.items() if key != "claim_restrictions"}
            brief["content"] = SUBWAY.replace("If every human vanished, ", "").replace("could start flooding", "floods")
            lines = thumbnail_text_candidates("Why NYC Subways Flood on a Sunny Day", brief, SUBWAY_TAGS)
        # Round 2: "FLOOD ON A SUNNY DAY" left its subject behind; the clause with it is the line.
        self.assertEqual(lines[0], "WHY NYC SUBWAYS FLOOD")
        self.assertNotIn("FLOOD ON A SUNNY DAY", lines)
        self.assertNotIn("FLOOD ON A SUNNY", lines)

    def test_a_colon_separates_two_ideas(self):
        octopus = {"content": "An octopus has three hearts. One stops when it swims.", "video_format": "youtube_shorts"}
        lines = thumbnail_text_candidates("Octopus Facts: Three Hearts, One Stops", octopus, ["octopus facts"])
        self.assertIn("THREE HEARTS", lines)
        self.assertFalse([line for line in lines if "FACTS THREE" in line or "HEARTS ONE" in line])

    def test_a_line_of_small_words_alone_is_not_text(self):
        package = packages(["In this video"], {})[0]
        # Round 2: nothing is shipped in its place ("WATCH THIS" used to be).
        self.assertEqual((package["thumbnail_text"], package["thumbnail_source"]), ("", "none"))

    def test_candidates_never_offer_the_last_resort(self):
        for title, brief, tags in ((VANISHED, SUBWAY_BRIEF, SUBWAY_TAGS), ("In this video", {}, []),
                                   (CHENNAI_TITLES[0], CHENNAI_BRIEF, CHENNAI_TAGS)):
            self.assertNotIn(LAST_RESORT_THUMBNAIL_TEXT, thumbnail_text_candidates(title, brief, tags))
        self.assertEqual(thumbnail_text_candidates("In this video", {}, []), [])


class HypotheticalLineTests(unittest.TestCase):
    """A "what if" video's line keeps the "what if": a cut from its middle states the event as fact."""

    STATED_AS_FACT = {"SNOWED ON MARINA BEACH", "MARINA BEACH TURNS WHITE", "SNOW ON MARINA BEACH", "HUMANS VANISHED",
                      "IT SNOWED", "TURNS WHITE", "SNOWED IN CHENNAI", "ACTUALLY SNOWED"}

    def check(self):
        built = packages(CHENNAI_TITLES, CHENNAI_BRIEF, CHENNAI_TAGS)
        texts = [item["thumbnail_text"] for item in built]
        # Round 2: "Imagine snow on Marina Beach this Christmas" has no clause that stops cleanly, so it has no line.
        self.assertEqual(texts, ["WHAT IF IT ACTUALLY SNOWED", "WHAT IF IT SNOWED IN CHENNAI", ""])
        for text in texts:
            self.assertNotIn(text, self.STATED_AS_FACT)
            self.assertNotIn(text, {tag.upper() for tag in CHENNAI_TAGS})
        for title in CHENNAI_TITLES:
            for line in thumbnail_text_candidates(title, CHENNAI_BRIEF, CHENNAI_TAGS):
                self.assertNotIn(line, self.STATED_AS_FACT)
                self.assertNotEqual(line, "MARINA BEACH")
                self.assertTrue(line.startswith(("WHAT IF ", "IMAGINE ")), line)

    def test_every_chennai_line_says_what_if_or_imagine(self):
        self.check()

    def test_and_does_so_without_the_source_rules(self):
        with without_source_rules():
            self.check()

    def test_the_subway_lines_keep_what_if_or_could(self):
        for title in (VANISHED, SUNNY):
            for line in thumbnail_text_candidates(title, SUBWAY_BRIEF, SUBWAY_TAGS):
                with self.subTest(line=line):
                    self.assertTrue(line.startswith("WHAT IF ") or " COULD " in f" {line} ", line)
        self.assertEqual(thumbnail_text_candidates(VANISHED, SUBWAY_BRIEF, SUBWAY_TAGS)[0], "WHAT IF HUMANS VANISHED")

    def test_two_packages_never_share_a_line_and_never_state_the_event(self):
        titles = ["What if it snowed in Chennai tonight?", "What if it snowed in Chennai this Christmas?"]
        built = packages(titles, CHENNAI_BRIEF, CHENNAI_TAGS)
        # Round 2: the second package has no line of its own left, and says so, rather than repeat the first.
        self.assertEqual([(item["thumbnail_text"], item["thumbnail_source"]) for item in built],
                         [("WHAT IF IT SNOWED", "title"), ("", "none")])

    def test_a_what_if_title_keeps_its_opening_even_with_no_brief(self):
        text = packages(["What if the Moon disappeared tonight? #shorts"], {}, ["moon"])[0]["thumbnail_text"]
        self.assertEqual(text, "WHAT IF THE MOON DISAPPEARED TONIGHT")   # the whole question fits

    def test_a_quote_that_opens_with_if_is_not_a_hypothetical_video(self):
        quote = "If you feel like you do not fit in anywhere, you outgrew the room."
        brief = {"content": quote, "exact_quote": quote, "video_format": "youtube_shorts"}
        self.assertFalse(pb._source_reads_hypothetical(brief))
        # So its second clause, which has no "if" or "would", may be the line.
        self.assertEqual(packages([quote], brief, [])[0]["thumbnail_text"], "YOU OUTGREW THE ROOM")


class FallbackLineTests(unittest.TestCase):
    def test_the_fallback_is_a_complete_clause_of_the_title(self):
        cases = {
            "What if it actually snowed on Marina Beach?": "WHAT IF IT ACTUALLY SNOWED",
            SUNNY: "WHY NYC SUBWAYS COULD FLOOD",
            "What if the Moon disappeared tonight?": "WHAT IF THE MOON DISAPPEARED TONIGHT",
            "Stop explaining yourself when they already misunderstand you": "STOP EXPLAINING YOURSELF",
            "Why an Octopus Has Three Hearts": "WHY AN OCTOPUS HAS THREE HEARTS",
            # Round 2: "I'M NOT SCARED" without "of the new year" says something else, and a title that
            # only names its subject has no clause.
            "I'm not scared of the new year. I'm scared of carrying this one into it.": LAST_RESORT_THUMBNAIL_TEXT,
            "The heavy weight of impossible love": LAST_RESORT_THUMBNAIL_TEXT,
        }
        for title, expected in cases.items():
            with self.subTest(title=title):
                self.assertEqual(fallback_thumbnail_text(title, {}), expected)

    def test_it_is_never_a_tag_a_name_or_a_cut_question(self):
        self.assertEqual(fallback_thumbnail_text("New York City", {"content": "We walked through New York City."}),
                         LAST_RESORT_THUMBNAIL_TEXT)
        self.assertEqual(fallback_thumbnail_text("Why Santa Would Need a Thousand Homes a Second", {}),
                         LAST_RESORT_THUMBNAIL_TEXT)  # "WHY SANTA" asks nothing yet
        self.assertEqual(fallback_thumbnail_text("In this video", {}), LAST_RESORT_THUMBNAIL_TEXT)
        self.assertEqual(fallback_thumbnail_text("", None), LAST_RESORT_THUMBNAIL_TEXT)

    def test_a_title_the_source_rules_reject_has_no_fallback_line(self):
        if pb._fidelity_issues is None:
            self.skipTest("source_fidelity is not importable")
        self.assertEqual(fallback_thumbnail_text("It Snowed on Marina Beach Chennai Last Night", CHENNAI_BRIEF),
                         LAST_RESORT_THUMBNAIL_TEXT)


class ThumbnailReviewTests(unittest.TestCase):
    BRIEF = {**SUBWAY_BRIEF, "thumbnail_idea": SUBWAY_IDEA}
    TITLES = [VANISHED, SUNNY]

    def review(self, *rejected, supported=()):
        return {"status": "reviewed", "items": [
            *({"kind": "thumbnail", "text": text, "verdict": "misleading", "reason": "not what the script says"}
              for text in rejected),
            *({"kind": "thumbnail", "text": text, "verdict": "supported", "reason": ""} for text in supported),
        ]}

    def test_the_lines_sent_to_the_review_are_the_lines_the_packages_carry(self):
        texts = package_thumbnail_texts(self.TITLES, self.BRIEF, SUBWAY_TAGS)
        built = packages(self.TITLES, self.BRIEF, SUBWAY_TAGS)
        self.assertEqual(texts, [item["thumbnail_text"] for item in built])
        self.assertEqual(texts, ["NO HUMANS. NO PUMPS.", "WHY NYC SUBWAYS COULD FLOOD"])
        self.assertEqual(package_thumbnail_texts([VANISHED, VANISHED.upper(), "", SUNNY], self.BRIEF, SUBWAY_TAGS), texts)

    def test_a_rejected_line_is_replaced_by_a_line_the_review_supported(self):
        review = self.review("WHY NYC SUBWAYS COULD FLOOD", supported=["NYC SUBWAYS COULD FLOOD"])
        built = packages(self.TITLES, self.BRIEF, SUBWAY_TAGS, thumbnail_review=review)
        second = built[1]
        self.assertEqual((second["thumbnail_text"], second["thumbnail_source"]), ("NYC SUBWAYS COULD FLOOD", "title"))
        self.assertEqual(second["thumbnail_text_replaced"], "WHY NYC SUBWAYS COULD FLOOD")
        # The package the review left alone is unchanged.
        self.assertEqual(built[0]["thumbnail_text"], "NO HUMANS. NO PUMPS.")
        self.assertNotIn("thumbnail_text_replaced", built[0])
        self.assertNotIn("thumbnail_concern", built[0])

    def test_the_creators_own_line_is_kept_when_the_review_rejects_it(self):
        # Round 3: the creator chose it. It ships as written with the concern; nothing takes its place.
        review = self.review("NO HUMANS. NO PUMPS.", supported=["WHAT IF HUMANS VANISHED"])
        first = packages(self.TITLES, self.BRIEF, SUBWAY_TAGS, thumbnail_review=review)[0]
        self.assertEqual((first["thumbnail_text"], first["thumbnail_source"]),
                         ("NO HUMANS. NO PUMPS.", "creator_direction"))
        self.assertNotIn("thumbnail_text_replaced", first)
        self.assertEqual(first["thumbnail_concern"], {
            "code": "misleading_framing", "reason": "not what the script says", "found_by": "model review",
            "contradiction": False})
        self.assertTrue(first["thumbnail_note"].startswith(
            "You wrote this line. The check raised a concern: not what the script says. It is your call."))

    def test_the_creators_line_with_a_number_the_script_does_not_give_is_kept_as_a_contradiction(self):
        brief = {**SUBWAY_BRIEF, "thumbnail_idea": "Flooded station, text reads SUBWAY FLOODS IN 36 HOURS"}
        first = packages(self.TITLES, brief, SUBWAY_TAGS)[0]
        self.assertEqual((first["thumbnail_text"], first["thumbnail_source"]),
                         ("SUBWAY FLOODS IN 36 HOURS", "creator_direction"))
        concern = first["thumbnail_concern"]
        self.assertEqual((concern["found_by"], concern["contradiction"]), ("rules", True))
        self.assertIn(concern["code"], pb.CREATOR_LINE_CONTRADICTION_CODES)
        self.assertTrue(first["thumbnail_note"].startswith("You wrote this line. It "))
        self.assertIn("It is your call.", first["thumbnail_note"])
        # A gate row says the same when the rules were asked elsewhere.
        row = {"kind": "thumbnail", "text": "NO HUMANS. NO PUMPS.", "code": "restricted_claim", "reason": "You said so."}
        first = packages(self.TITLES, self.BRIEF, SUBWAY_TAGS, thumbnail_review={"rejected": [row]})[0]
        self.assertEqual(first["thumbnail_text"], "NO HUMANS. NO PUMPS.")
        self.assertEqual(first["thumbnail_concern"]["code"], "restricted_claim")
        self.assertIn("It goes against a restriction you set: You said so.", first["thumbnail_note"])

    def test_the_review_matches_a_line_whatever_its_case_or_punctuation(self):
        review = self.review("no humans, no pumps", supported=["what if humans vanished?"])
        built = packages(self.TITLES, self.BRIEF, SUBWAY_TAGS, thumbnail_review=review)
        self.assertEqual(built[0]["thumbnail_text"], "NO HUMANS. NO PUMPS.")
        self.assertEqual(built[0]["thumbnail_concern"]["found_by"], "model review")

    def test_the_gates_own_rejections_count_too(self):
        row = {"kind": "thumbnail", "text": "WHY NYC SUBWAYS COULD FLOOD", "code": "restricted_claim", "reason": "x"}
        for review in ({"rejected": [row]}, {"sections": {"accuracy": {"rejected": [row]}}}):
            with self.subTest(review=list(review)):
                built = packages(self.TITLES, self.BRIEF, SUBWAY_TAGS, thumbnail_review=review)
                self.assertEqual(built[1]["thumbnail_text_replaced"], "WHY NYC SUBWAYS COULD FLOOD")
                self.assertNotEqual(built[1]["thumbnail_text"], "WHY NYC SUBWAYS COULD FLOOD")

    def test_when_the_replacement_is_rejected_too_the_package_carries_no_line(self):
        review = self.review("WHY NYC SUBWAYS COULD FLOOD", "NYC SUBWAYS COULD FLOOD")
        second = packages(self.TITLES, self.BRIEF, SUBWAY_TAGS, thumbnail_review=review)[1]
        # Round 2: "WATCH THIS" labelled "fallback" used to ship here.
        self.assertEqual((second["thumbnail_text"], second["thumbnail_source"]), ("", "none"))
        self.assertEqual(second["thumbnail_text_replaced"], "WHY NYC SUBWAYS COULD FLOOD")
        self.assertIn("No thumbnail line is suggested", second["thumbnail_note"])

    def test_an_unread_line_never_stands_in_for_a_rejected_one(self):
        # The second-best title line was never shown to the review, so it is
        # not used; a line the review read and supported may be.
        review = self.review("WHY NYC SUBWAYS COULD FLOOD", supported=["NYC SUBWAYS COULD FLOOD"])
        built = packages([SUNNY], SUBWAY_BRIEF, SUBWAY_TAGS, thumbnail_review=review)
        self.assertEqual(built[0]["thumbnail_text"], "NYC SUBWAYS COULD FLOOD")
        review = self.review("WHY NYC SUBWAYS COULD FLOOD")
        built = packages([SUNNY], SUBWAY_BRIEF, SUBWAY_TAGS, thumbnail_review=review)
        self.assertEqual((built[0]["thumbnail_text"], built[0]["thumbnail_source"]), ("", "none"))

    def test_a_verdict_without_a_reason_or_for_another_kind_rejects_nothing(self):
        before = [item["thumbnail_text"] for item in packages(self.TITLES, self.BRIEF, SUBWAY_TAGS)]
        for review in (
            {"items": [{"kind": "thumbnail", "text": before[0], "verdict": "misleading", "reason": ""}]},
            {"items": [{"kind": "title", "text": before[0], "verdict": "misleading", "reason": "x"}]},
            {"items": [{"kind": "thumbnail", "text": before[0], "verdict": "supported", "reason": "fine"}]},
            {"status": "unavailable", "reason": "quota", "items": []},
            {"items": "not a list", "rejected": "nor this"}, {}, None,
        ):
            with self.subTest(review=review):
                built = packages(self.TITLES, self.BRIEF, SUBWAY_TAGS, thumbnail_review=review)
                self.assertEqual([item["thumbnail_text"] for item in built], before)
                self.assertFalse([item for item in built if "thumbnail_text_replaced" in item])


class PackageShapeTests(unittest.TestCase):
    def test_every_package_names_its_thumbnail_source(self):
        for brief, titles, tags in (
            ({**SUBWAY_BRIEF, "thumbnail_idea": SUBWAY_IDEA}, [VANISHED, SUNNY, AFTER_DARK], SUBWAY_TAGS),
            (CHENNAI_BRIEF, CHENNAI_TITLES, CHENNAI_TAGS), ({}, ["In this video", "Cold brew coffee at home"], []),
        ):
            for item in packages(titles, brief, tags):
                # Round 2: "writer" and "none" are new; "fallback" (the shipped "WATCH THIS") is gone.
                self.assertIn(item["thumbnail_source"], {"creator_direction", "writer", "title", "none"})
                self.assertEqual(item["thumbnail_source"] == "none", item["thumbnail_text"] == "")
                self.assertNotEqual(item["thumbnail_text"], LAST_RESORT_THUMBNAIL_TEXT)
                self.assertEqual(item["thumbnail_text"], item["thumbnail_text"].upper())

    def test_a_short_says_where_its_thumbnail_is_seen(self):
        for item in packages([VANISHED, SUNNY], SUBWAY_BRIEF, SUBWAY_TAGS):
            self.assertEqual(item["thumbnail_note"], SHORTS_THUMBNAIL_NOTE)
        note = SHORTS_THUMBNAIL_NOTE.casefold()
        self.assertIn("not shown in the shorts feed", note)
        self.assertIn("channel page", note)
        self.assertIn("search", note)
        long_video = packages(["Why CSV Rows Break in Python Automation"], {"video_format": "tutorial"})[0]
        self.assertEqual(long_video["thumbnail_text"], "WHY CSV ROWS BREAK")
        self.assertNotIn("thumbnail_note", long_video)

    def test_the_text_is_the_same_every_time(self):
        runs = [[item["thumbnail_text"] for item in packages([AFTER_DARK, SUNNY, VANISHED], SUBWAY_BRIEF, SUBWAY_TAGS)]
                for _ in range(3)]
        self.assertEqual(runs[0], runs[1])
        self.assertEqual(runs[1], runs[2])
