"""Round 2 (plan 8.3): a thumbnail line is a complete thought or it is not shipped.

The first live run on 24 Dec 2026 shipped lines cut out of titles: "MAKING TWO
CUPS OUT", "NOBODY EVER GETS CHANCE", "IMAGINE A SNOWMAN LEFT", "NEW YORK
SUBWAY". These tests pin the rule that replaced the windows: one
``is_fragment_line`` for a line the writer wrote and for a clause taken from
a title; the order of choice (creator's text, writer's line, a complete
clause of the title, nothing); numbers that keep their separators; and one
short sentence of ``why_click``. The titles and briefs are the real ones of
that run (tests/fixtures/live_24dec_packages.json).
"""

import json
import unittest
from pathlib import Path
from unittest.mock import patch

from win_engine.analysis import package_builder as pb
from win_engine.analysis.package_builder import (
    LAST_RESORT_THUMBNAIL_TEXT, NO_THUMBNAIL_LINE_NOTE, SHORTS_THUMBNAIL_NOTE, build_title_thumbnail_packages,
    clean_thumbnail_line, fallback_thumbnail_text, fragment_reason, is_fragment_line, package_thumbnail_texts,
    refused_thumbnail_rows, shipped_thumbnail_texts, thumbnail_text_candidates, title_clause_lines,
    writer_thumbnail_line,
)

LIVE = json.loads((Path(__file__).parent / "fixtures" / "live_24dec_packages.json").read_text(encoding="utf-8"))["runs"]


def run(name):
    return LIVE[name]["titles"], LIVE[name]["creator_brief"]


def title_of(name, start):
    return next(title for title in LIVE[name]["titles"] if title.startswith(start))


# (line, run, the opening words of the title it shipped beside)
LIVE_FRAGMENTS = [
    ("MAKING TWO CUPS OUT", "two-cups", "Making two cups"),
    ("DOWN TWO CUPS OUT", "two-cups", "Do you still find"),
    ("NOBODY EVER GETS CHANCE", "im-good", "I answer so fast"),
    ("NEVER GET TO ASK", "im-good", "When you say"),
    ("IMAGINE A SNOWMAN LEFT", "chennai-snow", "Imagine a snowman"),
    ("WHAT IF A DECEMBER NIGHT", "chennai-snow", "What if a December night"),
    ("IMAGINE A DECEMBER NIGHT", "chennai-snow", "Imagine a December night"),
    ("YOU'RE GOOD", "im-good", "Do you answer"),
    ("NEW YORK SUBWAY", "humans-disappeared", "What happens to"),
    ("NEW YORK SUBWAY TRACKS", "humans-disappeared", "How water seeps"),
    ("SUNNY DAY", "humans-disappeared", "What if every human"),
]
COMPLETE_LINES = [
    ("NO HUMANS. NO PUMPS.", "humans-disappeared", "Why New York subway pumps"),
    ("SNOW IN CHENNAI?", "chennai-snow", "What if you could"),
    ("STILL MADE TWO CUPS", "two-cups", "Christmas isn't lonely"),
    ("I'M GOOD. NO, I'M NOT.", "im-good", "I'm not okay"),
    ("NOBODY CAME LOOKING", "hide-and-seek", "You didn't lose me"),
    ("WHAT IF IT SNOWED", "chennai-snow", "What if it snowed"),
    ("SANTA WOULD STILL BE LATE", "santa-32-years", "Why a teleporting Santa"),
]


class FragmentTableTests(unittest.TestCase):
    def test_every_fragment_of_the_live_run_is_refused(self):
        self.assertEqual(len(LIVE_FRAGMENTS), 11)
        for line, name, start in LIVE_FRAGMENTS:
            with self.subTest(line=line):
                title, brief = title_of(name, start), LIVE[name]["creator_brief"]
                self.assertTrue(is_fragment_line(line, title, brief))
                self.assertTrue(fragment_reason(line, title, brief))
                # And it cannot come back as the writer's line for that title.
                self.assertEqual(clean_thumbnail_line(line, title, brief), "")

    def test_the_lines_that_are_complete_thoughts_pass(self):
        self.assertEqual(len(COMPLETE_LINES), 7)
        for line, name, start in COMPLETE_LINES:
            with self.subTest(line=line):
                title, brief = title_of(name, start), LIVE[name]["creator_brief"]
                self.assertEqual(fragment_reason(line, title, brief), "")
                self.assertFalse(is_fragment_line(line, title, brief))
                self.assertFalse(is_fragment_line(line))   # and on their own, with nothing to compare

    def test_more_fragments_are_refused_whatever_the_title(self):
        for line in (
            "WATCH THIS", "SNOW", "", "THE SUBWAY", "A CARROT IN THE SAND", "A BILLION DOORS?", "OF HABIT", "TO ASK TWICE",
            "AND NOBODY ASKED", "BECAUSE YOU USED TO", "WOULD STILL BE LATE", "GETS THE CHANCE",
            "WHY SANTA", "HOW THE SUBWAY", "WHAT IF THE MOON", "IF EVERY HUMAN", "SUPPOSE THE PUMPS",
            "KNOWING YOU DON'T TRULY", "FEEL LIKE", "DIDN'T LOSE", "EVERYWHERE ELSE FEELS LIKE",
            "CARRYING THIS ONE INTO", "BEFORE YOU KNEW I'D", "YOURSELF WHEN THEY", "LOVE QUOTES WHEN IT",
            "THE DOOR LEFT", "IT'S", "IN THIS VIDEO", "THIRTEEN MILLION GALLONS OF", "THEY NEVER GET",
            "YOU AND THE", "SO VERY", "IT IS",
        ):
            with self.subTest(line=line):
                self.assertTrue(is_fragment_line(line), fragment_reason(line))

    def test_more_complete_lines_pass_whatever_the_title(self):
        for line in (
            "32 YEARS LATE", "NOBODY ASKED TWICE", "HE'D STILL BE LATE", "NEVER SAID GOODBYE", "CAN'T HEAL HERE",
            "DON'T CARRY IT", "STOPPED LOOKING FOR ME", "YOU DIDN'T LOSE ME", "TWO SUGARS", "ALMOST THIRTY-TWO YEARS",
            "1,500 PEOPLE DIED", "4.2 YEARS", "3,000 YEAR OLD HONEY", "WHAT IF IT SNOWED?", "IF YOU GREW APART",
            "WHY SANTA FAILS", "HOW MANY DOORS?", "IS THIS REAL?", "IMAGINE SNOW IN CHENNAI", "NOTHING LEFT",
            "2 DAYS LEFT", "SHE NEVER LEFT", "FIND OUT", "THE CUPBOARD IS EMPTY", "STOP EXPLAINING YOURSELF",
            "BEFORE THE DOORS OPEN", "WITHOUT A SINGLE SOUND", "I FEEL NOTHING", "STILL NOT OKAY", "PUMPS RUN ALL DAY",
            "LIFE DOESN'T GET EASIER", "NO, I'M NOT", "YOU GOOD?",
        ):
            with self.subTest(line=line):
                self.assertEqual(fragment_reason(line), "")

    def test_a_bare_name_or_label_is_refused_once_the_names_are_known(self):
        brief = LIVE["humans-disappeared"]["creator_brief"]
        santa = LIVE["santa-32-years"]["creator_brief"]
        for line, source in (("NEW YORK", brief), ("NEW YORK CITY", brief), ("WHY NEW YORK", brief),
                             ("NEW YORK SUBWAY PUMPS", brief), ("TELEPORTING SANTA", santa), ("SANTA", santa)):
            with self.subTest(line=line):
                self.assertTrue(is_fragment_line(line, "", source))
        # A small word, a number, a question or a verb makes it say something.
        for line, source in (("SNOW IN CHENNAI?", LIVE["chennai-snow"]["creator_brief"]), ("SANTA NEEDS 32 YEARS", santa),
                             ("SANTA, STILL LATE", santa), ("NEW YORK WITHOUT PUMPS", brief),
                             ("NEW YORK'S SUBWAY COULD FLOOD", brief)):
            with self.subTest(line=line):
                self.assertFalse(is_fragment_line(line, "", source), fragment_reason(line, "", source))

    def test_a_run_of_words_cut_from_the_title_must_be_a_clause_of_its_own(self):
        title = "Why New York subway pumps remove thirteen million gallons on a typical day"
        brief = LIVE["humans-disappeared"]["creator_brief"]
        cases = {
            "PUMPS REMOVE THIRTEEN MILLION GALLONS": "starts inside",   # lost "New York subway"
            "REMOVE THIRTEEN MILLION GALLONS": "cut out of a sentence",
            "THIRTEEN MILLION GALLONS": "no verb",
            "TYPICAL DAY": "no verb",
        }
        for line, why in cases.items():
            with self.subTest(line=line):
                self.assertIn(why, fragment_reason(line, title, brief))
        quote = "Christmas isn't lonely because I'm alone. It's lonely because you used to be here."
        self.assertIn("condition", fragment_reason("CHRISTMAS ISN'T LONELY", quote))
        self.assertIn("rest of its phrase", fragment_reason("IT'S LONELY BECAUSE YOU USED", quote))
        self.assertIn("negation", fragment_reason("YOU CAN'T HEAL", "You can't heal in the same place that broke you."))
        self.assertIn("starts inside", fragment_reason("IF IT SNOWED", "What if it snowed on Marina Beach in Chennai?"))
        self.assertIn("starts inside", fragment_reason("SANTA HAVE TO TRAVEL", "How fast would Santa have to travel?",
                                                       LIVE["santa-32-years"]["creator_brief"]))
        self.assertIn("rest of its phrase", fragment_reason("WHY DO PEOPLE DECIDE",
                                                            "Why do people decide to misunderstand you?"))

    def test_a_run_cut_from_the_script_is_judged_the_same_way(self):
        brief = LIVE["humans-disappeared"]["creator_brief"]
        self.assertTrue(is_fragment_line("PERFECTLY SUNNY DAY", "", brief))
        self.assertTrue(is_fragment_line("PARTS OF THE POWER GRID", "", brief))
        # A whole sentence or clause of the script is a line.
        self.assertFalse(is_fragment_line("LOOK AT THE TRACKS", "", brief))
        self.assertFalse(is_fragment_line("IF EVERY HUMAN VANISHED", "", brief))
        self.assertFalse(is_fragment_line("HE'D STILL BE LATE", "", LIVE["santa-32-years"]["creator_brief"]))

    def test_a_line_in_another_script_is_only_counted(self):
        self.assertFalse(is_fragment_line("यह भी गुजर जाएगा"))
        self.assertTrue(is_fragment_line("गुजर"))
        self.assertFalse(is_fragment_line("நீ இல்லாத இரவு"))


class NumberSeparatorTests(unittest.TestCase):
    """REVIEW1 findings 4 and 11: "Why 1,500 people died" gave "500 PEOPLE DIED"."""

    def test_a_number_is_one_word_with_its_separators(self):
        self.assertEqual(pb._line_words("1,500 PEOPLE DIED"), ["1,500", "people", "died"])
        self.assertEqual(pb._line_words("3,000 YEAR OLD HONEY"), ["3,000", "year", "old", "honey"])
        self.assertEqual(pb._line_words("4.2 YEARS"), ["4.2", "years"])
        self.assertEqual(pb._line_words("1,50,000 rupees"), ["1,50,000", "rupees"])
        self.assertEqual(pb._line_words("9.58 seconds. 5 things"), ["9.58", "seconds", "5", "things"])
        self.assertEqual(pb._line_words("1, 2, 3 go"), ["1", "2", "3", "go"])

    def test_no_title_line_holds_a_piece_of_a_number(self):
        cases = {
            "Why 1,500 people died on the Titanic": ["WHY 1,500 PEOPLE DIED", "1,500 PEOPLE DIED"],
            "4.2 years at light speed": ["4.2 YEARS AT LIGHT SPEED"],
            "What if 1,500 people vanished at once?": ["WHAT IF 1,500 PEOPLE VANISHED", "1,500 PEOPLE VANISHED AT ONCE",
                                                       "1,500 PEOPLE VANISHED"],
            "A phone for 15,000 rupees beat my 1,50,000 rupee laptop": [],
        }
        for title, expected in cases.items():
            with self.subTest(title=title):
                lines = thumbnail_text_candidates(title, {}, [])
                self.assertEqual(lines, expected)
                for line in lines:
                    for word in line.split():
                        self.assertNotRegex(word, r"^(?:0{3}|500|2)$", line)
        for title in ("Why 3,000 year old honey is still safe to eat", "Voyager is 15,000,000,000 miles away"):
            for line in thumbnail_text_candidates(title, {}, []):
                self.assertNotRegex(line, r"(?<![\d,.])0{3}\b", line)
        self.assertEqual(fallback_thumbnail_text("Why 1,500 people died on the Titanic", {}), "WHY 1,500 PEOPLE DIED")

    def test_a_written_line_keeps_its_number_whole(self):
        brief = {"content": "The honey in the tomb was about 3,000 years old. It was still safe to eat.",
                 "video_format": "youtube_shorts"}
        seen = []

        def rules(text, **kwargs):
            seen.append(text)
            return []

        with patch.object(pb, "_fidelity_issues", side_effect=rules):
            self.assertEqual(clean_thumbnail_line("3,000 years. still safe.", "Why old honey never spoils", brief),
                             "3,000 YEARS. STILL SAFE.")
        # The source rules are asked about the line with its comma, the form they read as one number.
        self.assertEqual(seen, ["3,000 YEARS. STILL SAFE."])


class TitleClauseTests(unittest.TestCase):
    def test_the_live_titles_give_a_clause_or_nothing(self):
        expected = {
            "What if it snowed on Marina Beach in Chennai?": ["WHAT IF IT SNOWED"],
            "Imagine a December night in Chennai cold enough for snow": [],
            "Imagine a snowman left on Marina Beach after a cold December night": [],
            "What if a December night in Chennai got cold enough for snow to stick?": [],
            "Why a teleporting Santa would still be late 🎅": ["SANTA WOULD STILL BE LATE"],
            "What if Santa had a teleporting sleigh?": [],
            "Why New York subway pumps remove thirteen million gallons on a typical day": [],
            "What happens to the New York subway when the power grid fails and pumps shut down?": [],
            "How water seeps into New York subway tracks even when it isn't raining": [],
            "What if nobody came back to seal the cracks in New York City?": ["WHAT IF NOBODY CAME BACK"],
            "Making two cups out of habit because you used to be here for Christmas.": ["YOU USED TO BE HERE"],
            "Do you still find yourself setting down two cups out of habit?": [],
            "The heavy habit of pretending to be fine when you are not.": [],
            "Do you answer that you're good before anyone can ask twice?": [],
            "I answer so fast now that nobody ever gets the chance to ask twice.": [],
            "When a childhood friend stops searching for you.": ["CHILDHOOD FRIEND STOPS SEARCHING"],
            "The quiet distance of a childhood friendship fading away.": [],
        }
        briefs = {title: item["creator_brief"] for item in LIVE.values() for title in item["titles"]}
        for title, lines in expected.items():
            with self.subTest(title=title):
                self.assertEqual(title_clause_lines(title, briefs[title]), lines)

    def test_no_title_of_the_live_run_gives_back_a_line_that_shipped_as_a_fragment(self):
        shipped = {line for line, _, _ in LIVE_FRAGMENTS}
        for name, item in LIVE.items():
            for title in item["titles"]:
                for line in title_clause_lines(title, item["creator_brief"]):
                    with self.subTest(title=title, line=line):
                        self.assertNotIn(line, shipped)
                        self.assertFalse(is_fragment_line(line, title, item["creator_brief"]))
                        self.assertTrue(2 <= len(pb._line_words(line)) <= 6, line)

    def test_other_titles(self):
        cases = {
            "Why NYC Subways Could Flood on a Sunny Day": ["WHY NYC SUBWAYS COULD FLOOD", "NYC SUBWAYS COULD FLOOD"],
            "Stop explaining yourself to people who refuse to listen #shorts": ["STOP EXPLAINING YOURSELF"],
            "Why do people decide to misunderstand you? #shorts": [],
            "Why Santa can't be real, according to physics": ["WHY SANTA CAN'T BE REAL"],
            "Octopus Facts: Three Hearts, One Stops": ["THREE HEARTS", "ONE STOPS"],   # the topic label is no line
            "The heavy weight of impossible love": [],                                 # a label, not a clause
            "Cold brew coffee recipe at home without special equipment": [],
            "Samsung Galaxy S25 Ultra battery test after a week": [],
            "In this video": [], "New York City": [], "": [],
            "Life doesn't get easier. You just get quieter about what's hard.": ["LIFE DOESN'T GET EASIER",
                                                                              "YOU JUST GET QUIETER"],
            "Have you ever gone quiet, and nobody asked why?": ["NOBODY ASKED WHY"],
            "यह भी गुजर जाएगा | राजा और फकीर की कहानी": ["यह भी गुजर जाएगा", "राजा और फकीर की कहानी"],
        }
        for title, lines in cases.items():
            with self.subTest(title=title):
                self.assertEqual(title_clause_lines(title, {}), lines)

    def test_a_what_if_script_only_lends_clauses_that_still_say_so(self):
        titles, brief = run("humans-disappeared")
        for title in titles:
            for line in title_clause_lines(title, brief):
                with self.subTest(line=line):
                    self.assertRegex(line, r"\b(?:IF|COULD|WOULD|MIGHT|IMAGINE)\b")
        # "POWER GRID FAILS" is a clause of its title and would report what the script imagines.
        self.assertEqual(title_clause_lines(title_of("humans-disappeared", "What happens to"), brief), [])
        factual = {**brief, "content": brief["content"].replace("If every human vanished, ", "").replace("could start", "can start"),
                   "unique_angle": "", "claim_restrictions": ""}
        with patch.multiple(pb, _fidelity_issues=None, _source_is_hypothetical=None):
            self.assertIn("POWER GRID FAILS", title_clause_lines(title_of("humans-disappeared", "What happens to"), factual))

    def test_the_fallback_names_no_line_with_the_last_resort_value(self):
        self.assertEqual(fallback_thumbnail_text("What if it snowed on Marina Beach in Chennai?", {}), "WHAT IF IT SNOWED")
        for title in ("The heavy weight of impossible love", "New York City", "In this video", "", None):
            self.assertEqual(fallback_thumbnail_text(title, {}), LAST_RESORT_THUMBNAIL_TEXT)


def packages(titles, brief, tags=None, **kwargs):
    return build_title_thumbnail_packages([{"title": title} for title in titles], brief, validated=True,
                                          focus_phrases=tags or [], **kwargs)


def shown(built):
    return [(item["thumbnail_text"], item["thumbnail_source"]) for item in built]


class ChoiceOrderTests(unittest.TestCase):
    """Creator's text (package A) -> the writer's line -> a complete clause of the title -> nothing."""

    def setUp(self):
        self.titles, self.brief = run("chennai-snow")
        self.lines = {
            self.titles[0]: "ONE NIGHT OF SNOW?",
            self.titles[1]: "SNOW AT 22 DEGREES?",
            self.titles[2]: "SNOWED ON MARINA BEACH",       # cut out of its own title: refused
            self.titles[3]: "A CARROT IN THE SAND",         # names a thing, says nothing: refused
        }
        # The fragment rule and the order of choice alone; the source rules have their own tests.
        rules = patch.multiple(pb, _fidelity_issues=None, _source_is_hypothetical=None)
        rules.start()
        self.addCleanup(rules.stop)

    def test_the_order_of_choice(self):
        built = packages(self.titles, self.brief, writer_lines=self.lines)
        self.assertEqual(shown(built), [
            ("SNOW IN CHENNAI?", "creator_direction"),       # the creator's own overlay text wins for A
            ("SNOW AT 22 DEGREES?", "writer"),
            ("WHAT IF IT SNOWED", "title"),                  # its written line was a fragment
            ("", "none"),                                    # a fragment and no clause: nothing
            ("", "none"),                                    # no written line and no clause
        ])
        self.assertEqual(package_thumbnail_texts(self.titles, self.brief, [], self.lines),
                         [item["thumbnail_text"] for item in built])

    def test_without_a_creator_line_package_a_takes_the_writers(self):
        brief = {**self.brief, "thumbnail_idea": "Snowman beside the Marina lighthouse"}
        self.assertEqual(shown(packages(self.titles, brief, writer_lines=self.lines))[0], ("ONE NIGHT OF SNOW?", "writer"))

    def test_without_writer_lines_everything_still_works(self):
        for lines in (None, {}, {"another title": "SOMETHING ELSE ENTIRELY"}, "not a dict", {self.titles[1]: None}):
            with self.subTest(lines=lines):
                built = packages(self.titles, self.brief, writer_lines=lines)
                self.assertEqual(shown(built), [("SNOW IN CHENNAI?", "creator_direction"), ("", "none"),
                                                ("WHAT IF IT SNOWED", "title"), ("", "none"), ("", "none")])

    def test_none_is_said_plainly_and_nothing_else_is_shipped_in_its_place(self):
        built = packages(self.titles, self.brief)
        empty = [item for item in built if item["thumbnail_source"] == "none"]
        self.assertEqual(len(empty), 3)
        for item in empty:
            self.assertEqual(item["thumbnail_text"], "")
            self.assertTrue(item["thumbnail_note"].startswith(NO_THUMBNAIL_LINE_NOTE))
            self.assertIn("No thumbnail line is suggested", item["thumbnail_note"])
            self.assertTrue(item["thumbnail_note"].endswith(SHORTS_THUMBNAIL_NOTE))   # it is still a Short
        for item in built:
            self.assertIn(item["thumbnail_source"], {"creator_direction", "writer", "title", "none"})
            self.assertEqual(item["thumbnail_source"] == "none", item["thumbnail_text"] == "")
            self.assertNotEqual(item["thumbnail_text"], LAST_RESORT_THUMBNAIL_TEXT)
        long_video = packages(["Samsung Galaxy S25 Ultra battery test after a week"], {"video_format": "review"},
                              ["galaxy s25 ultra battery"])[0]
        self.assertEqual((long_video["thumbnail_text"], long_video["thumbnail_source"], long_video["thumbnail_note"]),
                         ("", "none", NO_THUMBNAIL_LINE_NOTE))

    def test_a_tag_is_never_a_line_not_even_when_the_writer_returns_it(self):
        titles = ["Sad love quotes for the nights you overthink", "Sad love quotes that say what you never could"]
        brief = {"exact_quote": "x", "video_format": "youtube_shorts"}
        lines = {titles[0]: "SAD LOVE QUOTES", titles[1]: "WORDS YOU NEVER SAID"}
        built = packages(titles, brief, ["sad love quotes", "love quotes"], writer_lines=lines)
        self.assertEqual(shown(built), [("", "none"), ("WORDS YOU NEVER SAID", "writer")])

    def test_a_written_line_is_two_to_five_words(self):
        title, brief = self.titles[1], self.brief
        self.assertEqual(clean_thumbnail_line("snow?", title, brief), "")
        self.assertEqual(clean_thumbnail_line("what if a december night in chennai got that cold?", title, brief), "")
        self.assertEqual(clean_thumbnail_line('  "snow at 22 degrees?" ❄️ #shorts ', title, brief), "SNOW AT 22 DEGREES?")
        for junk in (None, 7, ["COLD ENOUGH"], "", "   "):
            self.assertEqual(clean_thumbnail_line(junk, title, brief), "")

    def test_a_written_line_the_source_rules_refuse_is_not_used(self):
        title = self.titles[1]
        with patch.object(pb, "_fidelity_issues", return_value=["hypothetical_stated_as_fact"]) as rules:
            self.assertEqual(clean_thumbnail_line("IT SNOWED LAST NIGHT", title, self.brief), "")
            built = packages(self.titles, self.brief, writer_lines=self.lines)
        self.assertEqual(rules.call_args.kwargs["kind"], "thumbnail")
        # With every line refused by the rules, every package honestly carries none; the creator's
        # own line (package A) is the exception, it is never taken away (round 3).
        self.assertEqual(built[0]["thumbnail_source"], "creator_direction")
        self.assertEqual({item["thumbnail_source"] for item in built[1:]}, {"none"})
        with patch.object(pb, "_fidelity_issues", return_value=[]):
            self.assertEqual(clean_thumbnail_line("SNOW AT 22 DEGREES?", title, self.brief), "SNOW AT 22 DEGREES?")

    def test_a_line_finds_its_title_after_the_title_was_restyled(self):
        lines = {"Why a teleporting Santa would still be late": "32 YEARS LATE"}
        for title in ("Why a teleporting Santa would still be late", "Why a teleporting Santa would still be late 🎅",
                      "Why a Teleporting Santa Would Still Be Late 🎅 #shorts"):
            self.assertEqual(writer_thumbnail_line(title, lines), "32 YEARS LATE")
        self.assertEqual(writer_thumbnail_line("What if Santa had a teleporting sleigh?", lines), "")
        self.assertEqual(writer_thumbnail_line("x", None), "")

    def test_two_packages_never_share_a_line(self):
        titles = ["What if it snowed in Chennai tonight?", "What if it snowed in Chennai this Christmas?"]
        lines = {titles[0]: "WHAT IF IT SNOWED", titles[1]: "WHAT IF IT SNOWED"}
        built = packages(titles, {**self.brief, "thumbnail_idea": ""}, writer_lines=lines)
        self.assertEqual(shown(built), [("WHAT IF IT SNOWED", "writer"), ("", "none")])

    def test_candidates_are_the_same_lines_in_the_same_order(self):
        self.assertEqual(thumbnail_text_candidates(self.titles[2], self.brief, [], self.lines),
                         ["SNOW IN CHENNAI?", "WHAT IF IT SNOWED"])
        self.assertEqual(thumbnail_text_candidates(self.titles[1], {**self.brief, "thumbnail_idea": ""}, [], self.lines),
                         ["SNOW AT 22 DEGREES?"])
        self.assertEqual(thumbnail_text_candidates(self.titles[3], {**self.brief, "thumbnail_idea": ""}, [], self.lines), [])


class ReviewReplacementTests(unittest.TestCase):
    def setUp(self):
        self.titles, self.brief = run("chennai-snow")
        self.lines = {self.titles[0]: "ONE NIGHT OF SNOW?", self.titles[2]: "MARINA BEACH, WHITE?"}

    @staticmethod
    def review(*rejected, supported=()):
        return {"status": "reviewed", "items": [
            *({"kind": "thumbnail", "text": text, "verdict": "misleading", "reason": "not what the script says"}
              for text in rejected),
            *({"kind": "thumbnail", "text": text, "verdict": "supported", "reason": ""} for text in supported),
        ]}

    def test_a_refused_line_is_replaced_by_the_next_line_the_review_supported(self):
        review = self.review("SNOW IN CHENNAI?", "MARINA BEACH, WHITE?", supported=["ONE NIGHT OF SNOW?", "WHAT IF IT SNOWED"])
        built = packages(self.titles, self.brief, writer_lines=self.lines, thumbnail_review=review)
        # Round 3: the creator's own line stays on package A with the review's concern.
        self.assertEqual(shown(built)[0], ("SNOW IN CHENNAI?", "creator_direction"))
        self.assertNotIn("thumbnail_text_replaced", built[0])
        self.assertEqual(built[0]["thumbnail_concern"]["found_by"], "model review")
        self.assertEqual(shown(built)[2], ("WHAT IF IT SNOWED", "title"))
        self.assertEqual(built[2]["thumbnail_text_replaced"], "MARINA BEACH, WHITE?")

    def test_an_unread_line_never_stands_in_and_the_package_carries_none(self):
        review = self.review("SNOW IN CHENNAI?", "MARINA BEACH, WHITE?")
        built = packages(self.titles, self.brief, writer_lines=self.lines, thumbnail_review=review)
        self.assertEqual(shown(built)[0], ("SNOW IN CHENNAI?", "creator_direction"))   # the creator's own: kept
        self.assertTrue(built[0]["thumbnail_note"].startswith("You wrote this line. The check raised a concern: "))
        for index, refused in ((2, "MARINA BEACH, WHITE?"),):
            self.assertEqual(shown(built)[index], ("", "none"))
            self.assertEqual(built[index]["thumbnail_text_replaced"], refused)
            self.assertIn("No thumbnail line is suggested", built[index]["thumbnail_note"])

    def test_a_refused_replacement_is_not_used_either(self):
        review = self.review("SNOW IN CHENNAI?", "ONE NIGHT OF SNOW?")
        review["items"].append({"kind": "thumbnail", "text": "ONE NIGHT OF SNOW?", "verdict": "supported", "reason": ""})
        built = packages(self.titles, {**self.brief, "thumbnail_idea": ""}, writer_lines=self.lines,
                         thumbnail_review=review)
        self.assertEqual(shown(built)[0], ("", "none"))   # a rejection wins over a "supported" for the same line

    def test_the_gates_rows_of_every_round_keep_a_line_refused(self):
        first_gate = {"sections": {"accuracy": {"rejected": [
            {"kind": "thumbnail", "text": "SNOW IN CHENNAI?", "code": "restricted_claim", "reason": "x"},
            {"kind": "title", "text": "A title", "code": "misleading_framing", "reason": "x"}]}}}
        second_gate = {"sections": {"accuracy": {"rejected": [
            {"kind": "thumbnail", "text": "one night of snow", "code": "claim_not_in_source", "reason": "y"}]}}}
        rows = refused_thumbnail_rows(first_gate)
        self.assertEqual([row["text"] for row in rows], ["SNOW IN CHENNAI?"])
        rows = refused_thumbnail_rows(second_gate, rows)
        self.assertEqual([row["text"] for row in rows], ["SNOW IN CHENNAI?", "one night of snow"])
        self.assertEqual(refused_thumbnail_rows(second_gate, rows, rows), rows)      # each line once
        self.assertEqual(refused_thumbnail_rows(None), [])
        self.assertEqual(refused_thumbnail_rows({"sections": "broken"}, "nor this"), [])
        # Rebuilt with the rows of both rounds, neither refused line comes back.
        review = {**self.review(supported=["ONE NIGHT OF SNOW?"]), "rejected": rows}
        built = packages(self.titles, {**self.brief, "thumbnail_idea": ""}, writer_lines=self.lines,
                         thumbnail_review=review)
        self.assertEqual(shown(built)[0], ("", "none"))
        # The creator's own line is kept on package A, with the gate's row as its concern.
        built = packages(self.titles, self.brief, writer_lines=self.lines, thumbnail_review=review)
        self.assertEqual(shown(built)[0], ("SNOW IN CHENNAI?", "creator_direction"))
        self.assertEqual((built[0]["thumbnail_concern"]["code"], built[0]["thumbnail_concern"]["found_by"]),
                         ("restricted_claim", "rules"))
        self.assertNotIn("ONE NIGHT OF SNOW?", [item["thumbnail_text"] for item in built])

    def test_only_real_lines_are_sent_to_be_judged(self):
        built = packages(self.titles, self.brief, writer_lines=self.lines)
        self.assertEqual(shipped_thumbnail_texts(built), ["SNOW IN CHENNAI?", "MARINA BEACH, WHITE?"])
        self.assertEqual(shipped_thumbnail_texts(["A LINE", "", "  ", LAST_RESORT_THUMBNAIL_TEXT, "A LINE", None]), ["A LINE"])
        self.assertEqual(shipped_thumbnail_texts(None), [])


class LivePackagesBeforeAndAfterTests(unittest.TestCase):
    """The six packages of the live run, rebuilt: what shipped then, and what ships now."""

    # Lines a writer could plausibly return for these titles; three of them are fragments on purpose.
    WRITER = {
        "chennai-snow": ["ONE NIGHT OF SNOW?", "SNOW AT 22 DEGREES?", "MARINA BEACH, WHITE?", "IMAGINE A SNOWMAN LEFT",
                         "WOULD THE SNOW STICK?"],
        "hide-and-seek": ["I LEFT THE DOOR OPEN", "NOBODY IS LOOKING NOW", "YOU USED TO FIND ME", "THE CUPBOARD IS EMPTY"],
        "humans-disappeared": ["13 MILLION GALLONS. DAILY.", "A SUNNY DAY FLOOD?", "NEW YORK SUBWAY", "IT ISN'T EVEN RAINING",
                               "WHO SEALS THE CRACKS?"],
        "im-good": ["I ANSWER TOO FAST", "FINE. ALWAYS FINE.", "NEVER GET TO ASK", "ASK ME TWICE", "NOBODY ASKS TWICE"],
        "santa-32-years": ["WOULD HE MAKE IT?", "STILL 32 YEARS LATE"],
        "two-cups": ["I MADE YOURS FIRST", "YOU USED TO BE HERE", "MAKING TWO CUPS OUT", "I SET YOURS DOWN"],
    }

    def build(self, name):
        titles, brief = run(name)
        with patch.multiple(pb, _fidelity_issues=None, _source_is_hypothetical=None):
            # The fragment rule alone: the source rules have their own tests and their own owner.
            return packages(titles, brief, writer_lines=dict(zip(titles, self.WRITER[name])))

    def test_no_package_ships_a_fragment_any_more(self):
        refused = {line for line, _, _ in LIVE_FRAGMENTS}
        for name in LIVE:
            built = self.build(name)
            titles, brief = run(name)
            for item, before in zip(built, LIVE[name]["shipped_thumbnail_texts"]):
                with self.subTest(run=name, title=item["title"], before=before):
                    self.assertNotIn(item["thumbnail_text"], refused)
                    if item["thumbnail_text"]:
                        self.assertFalse(is_fragment_line(item["thumbnail_text"], item["title"], brief))
                    else:
                        self.assertEqual(item["thumbnail_source"], "none")

    def test_the_chosen_lines_and_where_each_came_from(self):
        expected = {
            "chennai-snow": [("SNOW IN CHENNAI?", "creator_direction"), ("SNOW AT 22 DEGREES?", "writer"),
                             ("MARINA BEACH, WHITE?", "writer"), ("", "none"), ("WOULD THE SNOW STICK?", "writer")],
            "hide-and-seek": [("NOBODY CAME LOOKING", "creator_direction"), ("NOBODY IS LOOKING NOW", "writer"),
                              ("YOU USED TO FIND ME", "writer"), ("THE CUPBOARD IS EMPTY", "none")],
            "humans-disappeared": [("NO HUMANS. NO PUMPS.", "creator_direction"), ("A SUNNY DAY FLOOD?", "none"),
                                   ("", "none"), ("IT ISN'T EVEN RAINING", "writer"), ("WHO SEALS THE CRACKS?", "writer")],
            "im-good": [("I'M GOOD. NO, I'M NOT.", "creator_direction"), ("FINE. ALWAYS FINE.", "writer"),
                        ("WHEN YOU SAY YOU'RE GOOD", "title"), ("ASK ME TWICE", "writer"), ("NOBODY ASKS TWICE", "writer")],
            "santa-32-years": [("SANTA NEEDS 32 YEARS", "creator_direction"), ("STILL 32 YEARS LATE", "writer")],
            "two-cups": [("STILL MADE TWO CUPS", "creator_direction"), ("YOU USED TO BE HERE", "writer"),
                         ("", "none"), ("I SET YOURS DOWN", "writer")],
        }
        # "A SUNNY DAY FLOOD?" only names a thing, so that package falls back to its title's clause.
        expected["hide-and-seek"][3] = ("THE CUPBOARD IS EMPTY", "writer")
        expected["humans-disappeared"][1] = ("WHAT IF EVERY HUMAN VANISHED", "title")
        for name, lines in expected.items():
            with self.subTest(run=name):
                self.assertEqual(shown(self.build(name)), lines)


class WhyClickTests(unittest.TestCase):
    """ROUND1 L6: one short true sentence, or nothing."""

    def why(self, name):
        titles, brief = run(name)
        return [item["why_click"] for item in packages(titles, brief)]

    def test_the_live_packages(self):
        self.assertEqual(self.why("humans-disappeared"), [
            "It gives a figure your script states: thirteen million gallons.",
            "It asks: “What if every human vanished and New York's subway flooded on a sunny day?”",
            "It asks: “What happens to the New York subway when the power grid fails and pumps shut down?”",
            "",
            "It asks: “What if nobody came back to seal the cracks in New York City?”",
        ])
        self.assertEqual(self.why("two-cups")[0], "It is the quote itself, word for word.")
        self.assertEqual(self.why("santa-32-years"), ["It asks: “What if Santa had a teleporting sleigh?”",
                                                      "It keeps the key words of your opening line."])

    def test_it_is_one_sentence_with_no_boilerplate_and_no_word_list(self):
        for name, item in LIVE.items():
            for before, after in zip(item["shipped_why_click"], self.why(name)):
                with self.subTest(run=name, before=before):
                    self.assertNotIn("sets the mood", after)
                    self.assertNotIn("background", after.casefold())
                    self.assertNotIn("own word", after)
                    self.assertLessEqual(after.count("“"), 1)
                    self.assertLessEqual(len(after), 120)
                    for claim in ("feed", "rewards", "algorithm", "ctr", "click"):
                        self.assertNotIn(claim, after.casefold())
                    if after:
                        self.assertRegex(after, r"^It [a-z]+[ :].+[.”]$")
                        self.assertLessEqual(len([part for part in after.replace("“", "").split(". ") if part]), 1)

    def test_what_it_can_say(self):
        quote = "Christmas isn't lonely because I'm alone. It's lonely because you used to be here."
        brief = {"exact_quote": quote, "content": "I made yours first. Two sugars. " + quote, "video_format": "youtube_shorts",
                 "visual_requirements": "80s anime style animated Short", "proof": "A real receipt"}
        why = [item["why_click"] for item in packages(
            [quote, "It's lonely because you used to be here.", "Christmas alone is lonely once you used to be here",
             "Do you miss someone at Christmas?", "Empty chairs at the table"], brief)]
        self.assertEqual(why, ["It is the quote itself, word for word.", "It is a line of the quote, word for word.",
                               "It keeps the quote's key words.", "It asks: “Do you miss someone at Christmas?”", ""])
        santa = LIVE["santa-32-years"]["creator_brief"]
        figures = [item["why_click"] for item in packages(
            ["A billion doors in thirty-one hours", "Santa would need 40 years", "One second at each door"], santa)]
        self.assertEqual(figures, ["It gives a figure your script states: billion doors.", "", ""])
        opening = packages(["Give Santa a sleigh that can teleport"], santa)[0]["why_click"]
        self.assertEqual(opening, "It keeps the key words of your opening line.")
