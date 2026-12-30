"""Round 3 (REVIEW3 C1 and M1): what counts as the creator's own statement, and who is an impossible subject.

C1: any "sentence" of the script or of five brief fields used to count as
verbatim, in any order and out of context, so "Sharks never get cancer and
their cartilage can cure yours." shipped unreviewed from a script whose next
lines say it is false. Verbatim is now the exact quote or the script's
opening, and not an opening the script takes back.

M1: one impossible word anywhere in the copy and one anywhere in the script
used to switch the what-if rule off, so "Snow buried Marina Beach in Chennai,
and Santa loved it" passed on a Chennai script that mentions Santa once.
"""

from __future__ import annotations

import json
import unittest
from pathlib import Path

from win_engine.analysis.source_fidelity import fidelity_issues, is_source_verbatim, source_denies_next

FIXTURES = Path(__file__).resolve().parent / "fixtures"


def request(name: str) -> dict:
    return json.loads((FIXTURES / f"r2g_golden_{name}.json").read_text(encoding="utf-8"))["request"]


SUBWAY, SANTA, CHENNAI = request("humans-disappeared"), request("santa-32-years"), request("chennai-snow")

SHARK = ("Sharks never get cancer and their cartilage can cure yours. That claim sold millions of pills. It is false. "
         "Sharks do get cancer. Researchers have found tumours in more than twenty species of shark.")
BRAIN = ("You only use ten percent of your brain. That is what everyone says. It is a myth. Brain scans show activity "
         "in every region of the brain over a single day.")
MOON = ("The Moon vanished at midnight and nobody noticed for an hour. What if that really happened? Tides would "
        "shrink to about a third of their size. Nights would get much darker.")
SNOW = ("Last night Chennai woke up under a thick white blanket of snow. Imagine that. A December night in Chennai "
        "usually gets down to around 22 degrees Celsius. In this version, the air gets cold enough for snow. The "
        "first flakes vanish on the warm road.")
GOLDFISH = ("You have heard this one. Goldfish have a three second memory. It is wrong. Goldfish remember things "
            "for months.")


class DeniedOpeningTests(unittest.TestCase):
    def test_an_opening_the_script_takes_back_is_not_verbatim(self):
        for script, opening in (
            (SHARK, "Sharks never get cancer and their cartilage can cure yours."),
            (SHARK, "Sharks never get cancer and their cartilage can cure yours. That claim sold millions of pills."),
            (BRAIN, "You only use ten percent of your brain."),
            (BRAIN, "You only use ten percent of your brain. That is what everyone says."),
            (MOON, "The Moon vanished at midnight and nobody noticed for an hour."),
            (SNOW, "Last night Chennai woke up under a thick white blanket of snow."),
            (GOLDFISH, "You have heard this one. Goldfish have a three second memory."),
            (GOLDFISH, "Goldfish have a three second memory."),
        ):
            with self.subTest(opening=opening):
                self.assertFalse(is_source_verbatim(opening, script, {}))

    def test_the_opening_with_its_own_denial_or_framing_is(self):
        for script, opening in (
            (SHARK, "Sharks never get cancer and their cartilage can cure yours. That claim sold millions of pills. "
                    "It is false."),
            (BRAIN, "You only use ten percent of your brain. That is what everyone says. It is a myth."),
            (MOON, "The Moon vanished at midnight and nobody noticed for an hour. What if that really happened?"),
            (SNOW, "Last night Chennai woke up under a thick white blanket of snow. Imagine that."),
        ):
            with self.subTest(opening=opening):
                self.assertTrue(is_source_verbatim(opening, script, {}))

    def test_source_denies_next(self):
        self.assertTrue(source_denies_next(SHARK, 1))    # "That claim sold millions of pills."
        self.assertTrue(source_denies_next(SHARK, 2))    # "It is false."
        self.assertFalse(source_denies_next(SHARK, 3))
        self.assertTrue(source_denies_next(BRAIN, 1))
        self.assertTrue(source_denies_next(MOON, 1))
        self.assertTrue(source_denies_next(SNOW, 1))
        self.assertTrue(source_denies_next(GOLDFISH, 2))
        for script in ("Santa is real? Not quite.", "The dam held. That isn't true.", "It floods daily. Or so they say.",
                       "Honey spoils in a year. Wrong.", "He won the race. Except he never ran."):
            with self.subTest(script=script):
                self.assertTrue(source_denies_next(script, 1))
        for source in (SUBWAY, SANTA, CHENNAI):
            for count in (1, 2, 3):
                with self.subTest(script=source["script"][:30], count=count):
                    self.assertFalse(source_denies_next(source["script"], count))
        for odd in (None, "", "One sentence only."):
            self.assertFalse(source_denies_next(odd, 1))
        self.assertFalse(source_denies_next(SHARK, 99))

    def test_the_owners_scripts_keep_their_openings(self):
        for source, openings in (
            (SUBWAY, ("If every human vanished, New York's subway could start flooding on a perfectly sunny day.",
                      "If every human vanished, New York's subway could start flooding on a perfectly sunny day. "
                      "Look at the tracks.")),
            (SANTA, ("Give Santa a sleigh that can teleport.", "Give Santa a sleigh that can teleport. He'd still be late.")),
            (CHENNAI, ("Imagine leaving footprints in snow, on Marina Beach.",)),
        ):
            for opening in openings:
                with self.subTest(opening=opening):
                    self.assertTrue(is_source_verbatim(opening, source["script"], source))
                    self.assertTrue(is_source_verbatim(opening + " #shorts", "", {**source, "content": source["script"]}))


class SentenceBoundaryTests(unittest.TestCase):
    def test_what_the_old_splitter_cut_loose_is_not_verbatim(self):
        for label, text, script in (
            ("question read as statement", "Santa is real.", "Wait. Santa is real? Not quite."),
            ("answer moved to another question", "Does green tea burn fat? Yes.",
             "Does green tea burn fat? No. Does it have caffeine? Yes."),
            ("abbreviation U.S.", "Army lost the war in a single day.",
             "It is not true that the U.S. Army lost the war in a single day."),
            ("abbreviation Mr.", "Beast is broke.", "Nobody believes Mr. Beast is broke."),
            ("abbreviation vs.", "Honey wins.", "Sugar vs. Honey wins. Not really."),
            ("three dots", "And nothing happened.", "They said the dam would hold... And nothing happened. Then it broke."),
            ("ellipsis", "Nothing happened.", "They said the dam would hold… Nothing happened. Then it broke."),
            ("semicolon", "The Sun orbits the Earth.", "People once believed this; the Sun orbits the Earth."),
            ("line break", "The Earth is flat", "Nobody believes\nthe Earth is flat\nanymore."),
            ("line break, first line", "Nobody believes", "Nobody believes\nthe Earth is flat\nanymore."),
            ("quoted speech", "This tea melts fat.", 'The ad said:\n"This tea melts fat."\nIt lied.'),
            ("reordered", "Millions of people were keeping it that way. The city looked like it ran itself.",
             SUBWAY["script"]),
            ("repeated", "Look at the tracks. Look at the tracks.", SUBWAY["script"]),
            ("mid-script", "Look at the tracks.", SUBWAY["script"]),
            ("cut short", "If every human vanished", SUBWAY["script"]),
        ):
            with self.subTest(label=label):
                self.assertFalse(is_source_verbatim(text, script, {}))

    def test_a_script_written_one_phrase_a_line_is_read_whole(self):
        script = "Nobody believes\nthe Earth is flat\nanymore. And yet\nthe maps stayed flat."
        self.assertTrue(is_source_verbatim("Nobody believes the Earth is flat anymore.", script, {}))
        self.assertFalse(is_source_verbatim("the Earth is flat anymore.", script, {}))

    def test_a_question_stays_a_question(self):
        script = "Is honey safe after three thousand years? It was for the archaeologists who tasted it."
        self.assertTrue(is_source_verbatim("Is honey safe after three thousand years?", script, {}))
        self.assertFalse(is_source_verbatim("Is honey safe after three thousand years.", script, {}))
        self.assertFalse(is_source_verbatim("Is honey safe after three thousand years", script, {}))

    def test_timestamp_lines_are_not_sentences(self):
        script = "0:00 Intro\n0:45 Install OBS\nOBS Studio records your screen for free and it takes five minutes to set up."
        self.assertTrue(is_source_verbatim("OBS Studio records your screen for free and it takes five minutes to set up.",
                                           script, {}))

    def test_no_brief_field_but_the_exact_quote_is_a_statement(self):
        script = "Honey never spoils. Keep the lid closed."
        for field, value, text in (
            ("on_screen_text", ["MYTH", "Honey goes bad after a year", "FACT", "Honey never spoils"],
             "Honey goes bad after a year"),
            ("viewer_promise", "You will never worry about diabetes again.", "You will never worry about diabetes again."),
            ("unique_angle", "The only honest video about honey.", "The only honest video about honey."),
            ("proof", "Harvard proved it.", "Harvard proved it."),
            ("factual_claims", "Honey lasts forever.", "Honey lasts forever."),
            ("claim_restrictions", "The snow is imaginary.", "The snow is imaginary."),
            ("thumbnail_idea", "SUBWAY FLOODED", "SUBWAY FLOODED"),
        ):
            with self.subTest(field=field):
                self.assertFalse(is_source_verbatim(text, script, {field: value}))
        quote = "Some people don't leave. They just stop arriving."
        self.assertTrue(is_source_verbatim(f"“{quote}”\n\n#quotes #shorts", "", {"exact_quote": quote}))
        self.assertFalse(is_source_verbatim("They just stop arriving.", "", {"exact_quote": quote}))
        self.assertFalse(is_source_verbatim("They just stop arriving. Some people don't leave.", "", {"exact_quote": quote}))


class ImpossibleSubjectTests(unittest.TestCase):
    CHENNAI_SANTA = CHENNAI["script"] + " Even Santa would feel at home."
    SUBWAY_ZOMBIE = SUBWAY["script"] + " It would look like a zombie movie."

    def test_a_passing_santa_does_not_excuse_a_report_about_a_real_place(self):
        unrestricted = {key: value for key, value in CHENNAI.items() if key != "claim_restrictions"}
        for plain, title in (
            ("Snow in Chennai transforming Marina Beach for Christmas",
             "Snow in Chennai transforming Marina Beach for Santa this Christmas"),
            ("Snow buried Marina Beach in Chennai", "Snow buried Marina Beach in Chennai, and Santa loved it"),
            ("Chennai froze and Marina Beach turned white", "Chennai froze and Marina Beach turned white for Santa"),
            ("Marina Beach turned white this Christmas", "Santa's Christmas: Marina Beach turned white"),
            ("Snow covers Marina Beach as Chennai freezes", "Snow covers Marina Beach as Chennai freezes: Santa approves"),
            ("Heavy snowfall turns Chennai's Marina Beach white",
             "Heavy snowfall turns Chennai's Marina Beach white, Santa spotted"),
        ):
            with self.subTest(title=title):
                self.assertIn("hypothetical_stated_as_fact",
                              fidelity_issues(title, script=self.CHENNAI_SANTA, brief=CHENNAI, kind="title"))
            # Without the restrictions too, the word "Santa" changes nothing: what is
            # refused without it is refused with it.
            with self.subTest(title=title, restricted=False):
                without = fidelity_issues(plain, script=self.CHENNAI_SANTA, brief=unrestricted, kind="title")
                self.assertLessEqual(
                    set(without), set(fidelity_issues(title, script=self.CHENNAI_SANTA, brief=unrestricted, kind="title")))

    def test_a_zombie_simile_does_not_excuse_the_flood(self):
        for title in (
            "Zombie city: New York's subway flooded after every human vanished",
            "Every human vanished and New York's subway flooded like a zombie movie",
            "New York's subway is flooding as the pumps shut down: zombie movie scenes",
        ):
            with self.subTest(title=title):
                self.assertIn("hypothetical_stated_as_fact",
                              fidelity_issues(title, script=self.SUBWAY_ZOMBIE, brief=SUBWAY, kind="title"))

    def test_the_scripts_own_impossible_premise_still_needs_no_what_if(self):
        for title in (
            "The math of a teleporting Santa taking one second per door",
            "Nine thousand deliveries a second with a teleporting sleigh",
            "A teleporting Santa needs 32 years",
            "Santa needs 32 years",
            "Give Santa a sleigh that can teleport, and he'd still be late. See the simple math of a billion doors "
            "and a teleporting sleigh.",
        ):
            with self.subTest(title=title):
                self.assertEqual(fidelity_issues(title, script=SANTA["script"], brief=SANTA, kind="title"), [])

    def test_the_honest_what_if_titles_are_untouched(self):
        self.assertEqual(fidelity_issues("What if it snowed on Marina Beach?", script=self.CHENNAI_SANTA,
                                         brief=CHENNAI, kind="title"), [])
        self.assertEqual(fidelity_issues("If every human vanished, New York's subway could start flooding",
                                         script=self.SUBWAY_ZOMBIE, brief=SUBWAY, kind="title"), [])
