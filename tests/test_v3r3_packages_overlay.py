"""Round 3: the creator's overlay text keeps its number, and the fragment rule's wrong decisions."""

from __future__ import annotations

import unittest

from win_engine.analysis.package_builder import creator_overlay_text, fragment_reason, is_fragment_line


class OverlayNumberTests(unittest.TestCase):
    """The first text returned ships on package A exactly as the creator wrote it."""

    def test_a_number_opens_the_text_after_a_cue(self) -> None:
        self.assertEqual(creator_overlay_text("Santa checking a watch, text reads 32 YEARS LATE"), ["32 YEARS LATE"])
        self.assertEqual(creator_overlay_text("Pot of honey, text reads 3,000 YEARS OLD"), ["3,000 YEARS OLD"])
        self.assertEqual(creator_overlay_text("text: 32 YEARS LATE"), ["32 YEARS LATE"])

    def test_a_number_opens_the_text_after_a_colon_or_a_full_stop(self) -> None:
        self.assertEqual(creator_overlay_text("Santa checking a watch: 32 YEARS LATE"), ["32 YEARS LATE"])
        self.assertEqual(creator_overlay_text("Clock face. 8 MINUTES LEFT."), ["8 MINUTES LEFT."])

    def test_a_number_opens_the_text_inside_a_direction(self) -> None:
        self.assertEqual(
            creator_overlay_text("Flooded platform with 13 MILLION GALLONS in yellow"), ["13 MILLION GALLONS"])
        self.assertEqual(creator_overlay_text("32 YEARS LATE over a snowy roof"), ["32 YEARS LATE"])

    def test_a_number_with_a_comma_stays_whole_and_the_full_text_leads(self) -> None:
        lines = creator_overlay_text("A phone on a desk, caption says 15,000 RUPEES. WORTH IT?")
        self.assertEqual(lines[0], "15,000 RUPEES. WORTH IT?")
        self.assertEqual(lines, ["15,000 RUPEES. WORTH IT?", "15,000 RUPEES", "WORTH IT?"])

    def test_a_number_and_one_caps_word_standing_apart_is_text(self) -> None:
        self.assertEqual(creator_overlay_text("1,500 DIED over the ship"), ["1,500 DIED"])
        self.assertEqual(creator_overlay_text("Ship sinking, 1,500 DIED"), ["1,500 DIED"])

    def test_a_number_of_the_direction_is_not_text(self) -> None:
        self.assertEqual(creator_overlay_text("3 people standing near a BIG wave"), [])
        self.assertEqual(creator_overlay_text("3 people standing near a BIG WAVE"), ["BIG WAVE"])
        self.assertEqual(creator_overlay_text("A laptop with 2 USB ports"), [])
        self.assertEqual(creator_overlay_text("5 NASA engineers at a desk"), [])
        self.assertEqual(creator_overlay_text("A calendar showing 25 with NO SNOW"), ["NO SNOW"])
        self.assertEqual(creator_overlay_text("Clock at 3 - BIG WAVE behind"), ["BIG WAVE"])

    def test_a_date_before_the_text_does_not_join_it(self) -> None:
        self.assertEqual(creator_overlay_text("Santa on December 25 SANTA IS LATE"), ["SANTA IS LATE"])

    def test_the_text_after_a_cue_leads_a_run_of_capitals_that_is_only_its_end(self) -> None:
        self.assertEqual(
            creator_overlay_text("text reads Santa is 32 YEARS LATE"), ["SANTA IS 32 YEARS LATE", "32 YEARS LATE"])

    def test_capitals_lead_a_cue_text_that_runs_on_into_the_picture(self) -> None:
        self.assertEqual(creator_overlay_text("sign reads STOP NOW while he runs away")[0], "STOP NOW")

    def test_what_held_before_still_holds(self) -> None:
        self.assertEqual(
            creator_overlay_text("Sunny street above a flooded station: NO HUMANS. NO PUMPS."),
            ["NO HUMANS. NO PUMPS.", "NO HUMANS", "NO PUMPS"])
        self.assertEqual(creator_overlay_text('big text "NEVER FIT IN?" over a torn photo'), ["NEVER FIT IN?"])
        self.assertEqual(creator_overlay_text("Show me holding the phone with the battery graph behind me"), [])
        self.assertEqual(creator_overlay_text("Santa checking a watch, text reads 32 years late"), ["32 YEARS LATE"])
        self.assertEqual(creator_overlay_text('Santa checking a watch, big text "32 YEARS LATE"'), ["32 YEARS LATE"])


class FragmentDecisionTests(unittest.TestCase):
    """Review 3, M7: complete lines the rule refused and fragments it let through."""

    def test_what_a_clause_says_of_its_subject_is_a_line(self) -> None:
        cases = [
            ("32 YEARS LATE", "Even a teleporting Santa would be 32 years late", {}),
            ("EMPTY SINCE MARCH", "", {"content": "And I remembered. One chair has been empty since March."}),
            ("STILL SAFE TO EAT", "Why 3,000 year old honey is still safe to eat", {}),
            ("STILL SAFE TO EAT", "Honey never spoils", {"content": "The honey was 3,000 years old. It was still safe to eat."}),
        ]
        for line, title, brief in cases:
            with self.subTest(line=line, title=title):
                self.assertEqual(fragment_reason(line, title, brief), "")
        # The same words cut from the middle of a clause, or after a verb that is not "be", stay refused.
        self.assertTrue(is_fragment_line("SUNNY DAY", "Why NYC subways could flood on a sunny day"))
        self.assertTrue(is_fragment_line("THIRTEEN MILLION GALLONS", "Pumps remove thirteen million gallons on a typical day"))
        self.assertTrue(is_fragment_line("1,50,000 RUPEE LAPTOP", "A phone for 15,000 rupees beat my 1,50,000 rupee laptop"))

    def test_a_question_about_words_of_the_script_is_a_line(self) -> None:
        brief = {"content": "Imagine leaving footprints in snow on Marina Beach."}
        self.assertEqual(fragment_reason("SNOW ON MARINA BEACH?", "Imagine snow in Chennai this Christmas", brief), "")
        self.assertTrue(is_fragment_line("SNOW ON MARINA BEACH", "Imagine snow in Chennai this Christmas", brief))

    def test_a_plural_subject_an_adverb_and_its_verb_make_a_sentence(self) -> None:
        for line in ("THE PUMPS NEVER STOP", "THE DOORS NEVER OPEN", "THE LIGHTS NEVER COME BACK"):
            with self.subTest(line=line):
                self.assertEqual(fragment_reason(line), "")
        self.assertTrue(is_fragment_line("THE SUBWAY"))
        self.assertTrue(is_fragment_line("THE BOSS NEVER"))

    def test_a_question_may_stop_on_the_preposition_its_question_word_answers(self) -> None:
        for line in ("WHO IS THE SECOND CUP FOR?", "WHAT IS THIS FOR?", "WHERE DID THE WATER COME FROM?"):
            with self.subTest(line=line):
                self.assertEqual(fragment_reason(line), "")
        for line in ("WHO IS THE SECOND CUP FOR", "THE SECOND CUP IS FOR", "WHO FOR?", "WHO IS THE CUP OF THE FOR?"):
            with self.subTest(line=line):
                self.assertTrue(is_fragment_line(line), line)

    def test_fragments_that_passed_are_refused(self) -> None:
        for line in ("YOU WON'T BELIEVE", "NEVER GET TO ASK", "IMAGINE A DECEMBER NIGHT"):
            with self.subTest(line=line):
                self.assertTrue(is_fragment_line(line), line)
                self.assertTrue(is_fragment_line(line, "He said he would call back in five minutes",
                                                 {"content": "Nobody ever gets the chance to ask him why."}))

    def test_the_lines_beside_them_still_pass(self) -> None:
        for line in ("TWO CUPS. ONE CHAIR.", "HE NEVER CALLED BACK", "WHO TURNED THE PUMPS OFF?", "NO HUMANS. NO PUMPS.",
                     "FIVE MINUTES. ELEVEN YEARS.", "NEVER GIVE UP", "NEVER SAID GOODBYE", "NOBODY WOULD BELIEVE ME",
                     "IMAGINE SNOW HERE", "IMAGINE SNOW IN CHENNAI", "IMAGINE A NIGHT WITHOUT STARS", "32 YEARS LATE"):
            with self.subTest(line=line):
                self.assertEqual(fragment_reason(line), "")
