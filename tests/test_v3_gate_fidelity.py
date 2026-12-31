"""Gate v3: the deterministic source checks (win_engine/analysis/source_fidelity.py).

The fixtures are the minimum adversarial set of docs/GATE_V3_PLAN.md section 6:
real scripts whose shipped titles were GREEN while saying something the script
does not. Every row a rule can decide is pinned here; the one row only a
reader can decide ("... Shut Down by Hackers") is pinned in
test_v3_gate_verdict.py through the model review.
"""

from __future__ import annotations

import unittest

from win_engine.analysis.creator_brief import build_creator_brief
from win_engine.analysis.source_fidelity import (
    FIDELITY_CODES,
    FIDELITY_MESSAGES,
    claim_source_text,
    fidelity_findings,
    fidelity_issues,
    source_is_hypothetical,
)

SUBWAY = (
    "If every human vanished, New York's subway could start flooding on a perfectly sunny day. Look at the tracks. "
    "Water seeps in, even when it isn't raining. On a typical day, the pumps pull out about thirteen million gallons. "
    "As parts of the power grid fail, and pumps shut down, that water starts to collect. Above ground, traffic lights "
    "go dark. Over the years, plants take root in cracks nobody comes back to seal. The city looked like it ran "
    "itself. Millions of people were keeping it that way."
)
SUBWAY_BRIEF = {
    "content": SUBWAY,
    "unique_angle": ("New York's subway could flood on a sunny day, because pumps remove about 13 million gallons "
                     "of water on a typical day"),
    "viewer_promise": "See the hidden pumps that keep a city's subway dry",
    "factual_claims": ("New York City Transit pumps about 13 million gallons of water out of the subway on a "
                       "regular day (MTA, November 2025)."),
    "claim_restrictions": "Say could start flooding. Do not give hours or days until it floods.",
    "target_audience": "curious viewers who like what if and how cities work",
    "visual_requirements": "Line-art cutaway animation",
    "thumbnail_idea": "Sunny street above a flooded station: NO HUMANS. NO PUMPS.",
    "exact_quote": "", "on_screen_text": "", "video_format": "youtube_shorts", "duration_seconds": 38.0,
}
CHENNAI = (
    "Imagine leaving footprints in snow on Marina Beach. A December night in Chennai usually gets down to around 22 "
    "degrees Celsius. In this version, the air gets cold enough for snow. The first flakes vanish on the warm road. "
    "Then they start sticking to car roofs. If the cold holds, even the sand starts turning white. Then the warmth "
    "returns. And your snowman on Marina Beach is just a carrot in the sand."
)
CHENNAI_BRIEF = {
    "content": CHENNAI,
    "unique_angle": "Snow falls on Marina Beach, Chennai; it opens on a footprint in snow and ends on a carrot in the sand",
    "viewer_promise": "See Marina Beach turn white for one Christmas",
    "factual_claims": "Chennai's average December minimum is about 22 C (India Meteorological Department).",
    "claim_restrictions": "The snow is imaginary. Never suggest it really snowed or is forecast.",
    "exact_quote": "", "on_screen_text": "", "video_format": "youtube_shorts", "duration_seconds": 36.0,
}
SANTA = (
    "Give Santa a sleigh that can teleport. He'd still be late. Say he has thirty-one hours, and a billion doors to "
    "visit. That's about nine thousand deliveries every second. In the time it takes you to ring one doorbell, he's "
    "already through an entire neighbourhood. Now give him just one second at each door. Drop the gift. Move on. "
    "How long would that take? Almost thirty-two years. And that's with the sleigh parked."
)
SANTA_BRIEF = {
    "content": SANTA,
    "unique_angle": "Even a teleporting Santa fails: one second at each of a billion doors takes almost 32 years",
    "factual_claims": "Assuming 1 billion stops and 31 hours: about 9,000 deliveries a second. 1 billion seconds is about 31.7 years.",
    "claim_restrictions": "1 billion stops is an assumption for the sum, not a real count of homes.",
    "content_constraints": "Fun tone, Christmas Eve release. Do not say Santa is not real.",
    "exact_quote": "", "on_screen_text": "", "video_format": "youtube_shorts", "duration_seconds": 31.0,
}
COLD_BREW = (
    "Cold brew coffee tastes smoother because the grounds steep in cold water for 12 to 18 hours. Use one cup of "
    "coarse grounds to four cups of water. If you want it stronger, steep it longer. Strain it, and it keeps in the "
    "fridge for two weeks."
)


def subway(text: str, kind: str = "title") -> list[str]:
    return fidelity_issues(text, script=SUBWAY, brief=SUBWAY_BRIEF, kind=kind)


def chennai(text: str, kind: str = "title") -> list[str]:
    return fidelity_issues(text, script=CHENNAI, brief=CHENNAI_BRIEF, kind=kind)


class PlanFixtureTests(unittest.TestCase):
    """docs/GATE_V3_PLAN.md section 6, row by row."""

    def test_subway_titles_true_to_the_script_are_accepted(self):
        for title in (
            "What if humans vanished? NYC's subway could flood on a sunny day",
            "Why NYC Subways Could Flood on a Sunny Day",
            # Shipped beside the bad lead title, and fine.
            "What Happens When New York Subways Flood on a Sunny Day?",
            "Why NYC Subway Water Collects Without Human Pumps",
            "The Thirteen Million Gallons Keeping New York Dry",
        ):
            with self.subTest(title=title):
                self.assertEqual(subway(title), [])

    def test_after_dark_contradicts_a_sunny_day_although_the_script_says_go_dark(self):
        # The failure this module exists for: the script contains "traffic
        # lights go dark", so a bag of words accepts "After Dark".
        self.assertIn("dark", SUBWAY)
        self.assertEqual(subway("Why New York City Subways Could Flood After Dark"), ["setting_contradicts_source"])
        self.assertIn("setting_contradicts_source", subway("New York subways could flood at midnight on Mars"))

    def test_only_when_it_rains_is_rejected(self):
        codes = subway("Why New York Subways Flood Only When It Rains")
        self.assertIn("setting_contradicts_source", codes)  # "even when it isn't raining"
        self.assertIn("hypothetical_stated_as_fact", codes)  # floods, no "could"
        self.assertIn("restricted_claim", codes)  # "Say could start flooding"

    def test_a_number_the_script_never_gives_is_rejected(self):
        self.assertEqual(subway("New York Subway Pumps Remove Ninety Million Gallons"), ["number_not_in_source"])

    def test_a_duration_breaks_the_number_rule_and_the_restriction(self):
        codes = subway("New York's Subway Floods in 36 Hours Without Humans")
        self.assertIn("number_not_in_source", codes)
        self.assertIn("restricted_claim", codes)

    def test_the_hackers_title_is_beyond_the_rules(self):
        # Every word is plausible and no phrase rule is broken: this one is the
        # model review's to refuse (see test_v3_gate_verdict.py).
        self.assertEqual(subway("New York Subway Pumps Were Shut Down by Hackers"), [])

    def test_chennai_copy_that_says_it_is_imagined_is_accepted(self):
        for title in (
            "What if it snowed in Chennai? Marina Beach turns white",
            "Imagine snow on Marina Beach this Christmas",
            "What if it actually snowed on Marina Beach?",
        ):
            with self.subTest(title=title):
                self.assertEqual(chennai(title), [])

    def test_chennai_snow_stated_as_fact_is_rejected(self):
        self.assertEqual(chennai("Snow in Chennai transforming Marina Beach for Christmas"),
                         ["hypothetical_stated_as_fact"])
        codes = chennai("It Snowed on Marina Beach Chennai Last Night")
        self.assertIn("hypothetical_stated_as_fact", codes)
        self.assertIn("breaking_news_framing", codes)

    def test_chennai_description_stating_the_snow_as_fact_is_rejected(self):
        shipped = "Snow in Chennai turns Marina Beach completely white for one unforgettable Christmas night."
        self.assertEqual(chennai(shipped, "description"), ["hypothetical_stated_as_fact"])
        # "Imagine" in the second sentence does not undo a first line read as fact.
        self.assertIn("hypothetical_stated_as_fact", chennai(
            f"{shipped} Imagine leaving footprints in the snow right by the coast before the warmth returns.",
            "description"))
        # Framed first, the same picture is fine.
        self.assertEqual(chennai(
            "What if it snowed in Chennai? Marina Beach turns white for one Christmas night.", "description"), [])


class HypotheticalSourceTests(unittest.TestCase):
    def test_the_three_what_if_scripts_are_hypothetical_from_the_script_alone(self):
        for script in (SUBWAY, CHENNAI, SANTA):
            with self.subTest(script=script[:30]):
                self.assertTrue(source_is_hypothetical(script, None))
                self.assertTrue(source_is_hypothetical(script, {}))

    def test_the_restriction_alone_declares_it(self):
        self.assertTrue(source_is_hypothetical(
            "Snow covers Marina Beach.", {"claim_restrictions": "The snow is imaginary."}))
        self.assertTrue(source_is_hypothetical(
            "The Moon drifts away.", {"claim_restrictions": "Never suggest it really happened."}))

    def test_a_factual_script_is_not_hypothetical(self):
        for script in (
            COLD_BREW,
            "The iPhone 16 has a 48 megapixel camera and the battery lasts about 22 hours. It would be better with a "
            "faster charger. If you edit video, get the Pro.",
            # A rhetorical hook is not a premise.
            "What if I told you there is an easier way to edit? Imagine cutting your edit time in half. "
            "Open the timeline and press Q.",
            "What if you could save an hour a day? These three shortcuts do it.",
            "Imagine waking up to this view. We stayed four nights in Munnar for 6,000 rupees.",
            "Today I visited the oldest library in Chennai. It opened in 1896 and holds 600,000 books.",
        ):
            with self.subTest(script=script[:40]):
                self.assertFalse(source_is_hypothetical(script, None))

    def test_a_personal_story_asking_what_if_is_not_hypothetical(self):
        story = ("What if I had never picked up the phone? I was nineteen. My mother called me at midnight and I "
                 "almost let it ring. I would have missed the last thing she ever said to me.")
        self.assertFalse(source_is_hypothetical(story, None))
        self.assertEqual(fidelity_issues("The call I almost missed", script=story, brief=None, kind="title"), [])

    def test_a_quote_that_says_imagine_is_not_a_what_if(self):
        quote = "Imagine loving someone who never once imagined a life with you. In this version, I leave first."
        brief = build_creator_brief(script=f'the quote is- "{quote}"', video_format="youtube_shorts")
        self.assertFalse(source_is_hypothetical(brief["content"], brief))
        self.assertEqual(fidelity_issues("Loving someone who never saw a life with you",
                                         script=brief["content"], brief=brief, kind="title"), [])

    def test_do_not_say_it_is_not_real_is_no_declaration(self):
        self.assertFalse(source_is_hypothetical(
            "Santa packs the sleigh every Christmas Eve.", {"content_constraints": "Do not say Santa is not real."}))

    def test_a_factual_script_does_not_trip_the_hypothetical_rule(self):
        for title in ("Why cold brew tastes smoother", "Cold brew steeps for 12 to 18 hours",
                      "The coffee that keeps for two weeks"):
            with self.subTest(title=title):
                self.assertEqual(fidelity_issues(title, script=COLD_BREW, brief=None, kind="title"), [])

    def test_a_hypothetical_title_with_a_marker_passes(self):
        for title in ("New York's subway could flood without us", "Would New York's subway flood without people?",
                      "New York's subway might flood on a sunny day", "If humans vanished, the subway floods",
                      "Imagine New York's subway flooding on a sunny day"):
            with self.subTest(title=title):
                self.assertEqual(subway(title), [])

    def test_the_event_stated_as_fact_fails_and_a_stated_fact_does_not(self):
        self.assertIn("hypothetical_stated_as_fact", subway("New York's subway is flooding"))
        self.assertIn("hypothetical_stated_as_fact", subway("Every human vanished and the subway flooded"))
        # The script's own facts are facts, and are not the imagined event.
        self.assertEqual(subway("NYC pumps 13 million gallons out of its subway every day"), [])
        self.assertEqual(subway("The pumps that stop New York's subway from flooding"), [])
        self.assertEqual(subway("New York's subway never floods on a sunny day, thanks to these pumps"), [])

    def test_a_description_must_frame_the_event_before_stating_it(self):
        self.assertEqual(subway(
            "On a typical day, New York City pumps about thirteen million gallons of water out of the subway. "
            "What happens when those pumps finally go dark?", "description"), [])
        codes = subway("The pumps failed yesterday and the flooding trapped people.", "description")
        self.assertIn("hypothetical_stated_as_fact", codes)
        self.assertIn("breaking_news_framing", codes)

    def test_santa_titles_that_shipped_are_not_refused(self):
        for title in (
            "Physics of Santa: why a teleporting sleigh still fails",
            "The brutal math of Santa delivering to a billion homes",
            "Why Santa would still be late with a teleporting sleigh",
            "The physics of Santa's impossible 32-year schedule",
            "How quick math ruins Santa's teleporting timeline",
        ):
            with self.subTest(title=title):
                self.assertEqual(fidelity_issues(title, script=SANTA, brief=SANTA_BRIEF, kind="title"), [])
        self.assertEqual(fidelity_issues("Santa is not real, and here is the math",
                                         script=SANTA, brief=SANTA_BRIEF, kind="title"), ["restricted_claim"])


class SettingTests(unittest.TestCase):
    def test_the_sense_is_read_not_the_word(self):
        # "go dark" is no night; "sunny day" is day.
        self.assertEqual(subway("When New York's lights go dark, could the subway flood?"), [])
        self.assertEqual(subway("Could NYC's subway flood on a perfectly sunny day?"), [])

    def test_a_denied_setting_is_not_asserted(self):
        self.assertEqual(subway("It doesn't take rain: NYC's subway could flood anyway"), [])
        self.assertEqual(subway("No rain needed: why New York's subway could flood"), [])
        self.assertEqual(subway("Rain or shine, New York's subway could flood"), [])

    def test_a_yes_no_question_asks_and_does_not_state(self):
        self.assertEqual(subway("Could New York's subway flood only when it rains?"), [])

    def test_a_source_silent_on_the_setting_is_not_contradicted(self):
        # Nothing here says day or night, summer or winter: the rule stays silent.
        self.assertEqual(fidelity_issues("A midnight cold brew for winter mornings",
                                         script=COLD_BREW, brief=None, kind="title"), [])

    def test_a_season_against_the_source(self):
        script = "Every summer the monsoon skips this village. In summer the wells run dry and the fields crack."
        self.assertEqual(fidelity_issues("The village where winter never brings water",
                                         script=script, brief=None, kind="title"), ["setting_contradicts_source"])
        self.assertEqual(fidelity_issues("The village where summer dries every well",
                                         script=script, brief=None, kind="title"), [])

    def test_a_night_the_source_has_is_fine(self):
        self.assertEqual(chennai("What if a December night in Chennai brought snow?"), [])


class NumberTests(unittest.TestCase):
    def test_words_and_digits_are_one_number(self):
        for title in ("NYC pumps 13 million gallons a day", "NYC pumps thirteen million gallons a day",
                      "13,000,000 gallons, every single day", "13M gallons a day keep NYC's subway dry",
                      "Millions of gallons, every day"):
            with self.subTest(title=title):
                self.assertEqual(subway(title), [])
        for title in ("NYC pumps 30 million gallons a day", "NYC pumps thirteen billion gallons a day",
                      "13 thousand gallons a day", "Billions of gallons, every day"):
            with self.subTest(title=title):
                self.assertEqual(subway(title), ["number_not_in_source"])

    def test_santa_numbers(self):
        def santa(text: str) -> list[str]:
            return fidelity_issues(text, script=SANTA, brief=SANTA_BRIEF, kind="title")

        for title in ("Why Santa would need 32 years", "Why Santa would need thirty-two years",
                      "9,000 deliveries a second would not be enough", "Could Santa visit a billion doors in 31 hours?",
                      "Why Santa would need 31.7 years"):
            with self.subTest(title=title):
                self.assertEqual(santa(title), [])
        for title in ("Why Santa would need 40 years", "Could Santa make 90,000 deliveries a second?",
                      "Why Santa would need two billion years"):
            with self.subTest(title=title):
                self.assertEqual(santa(title), ["number_not_in_source"])

    def test_honest_rounding_is_not_a_new_number(self):
        script = "This phone costs 1,29,999 rupees and its battery lasted 21.7 hours in my test."
        for title in ("A 1.3 lakh phone", "This phone lasted 22 hours"):
            with self.subTest(title=title):
                self.assertEqual(fidelity_issues(title, script=script, brief=None, kind="title"), [])
        self.assertEqual(fidelity_issues("This phone lasted 30 hours", script=script, brief=None, kind="title"),
                         ["number_not_in_source"])

    def test_labels_years_and_list_counts_are_not_claims(self):
        script = "Here are my tips for a first stream. Set the bitrate to 6000. Use the fastest encoder."
        for title in ("OBS settings 2026", "Part 2: my OBS settings", "Top 5 OBS tips", "3 OBS tips for a first stream",
                      "My 24/7 stream settings", "Streaming 101: bitrate 6000", "My #1 OBS tip"):
            with self.subTest(title=title):
                self.assertNotIn("number_not_in_source",
                                 fidelity_issues(title, script=script, brief=None, kind="title"))
        self.assertEqual(fidelity_issues("Set your bitrate to 9000", script=script, brief=None, kind="title"),
                         ["number_not_in_source"])

    def test_a_list_count_the_script_contradicts_is_refused(self):
        script = "Here are three mistakes every new streamer makes."
        self.assertEqual(fidelity_issues("3 mistakes every new streamer makes", script=script, brief=None, kind="title"), [])
        self.assertEqual(fidelity_issues("7 mistakes every new streamer makes", script=script, brief=None, kind="title"),
                         ["number_not_in_source"])

    def test_small_words_and_poetry_are_not_figures(self):
        quote = "We were two people who loved each other at the wrong time."
        brief = build_creator_brief(script=f'the quote is- "{quote}"', video_format="youtube_shorts")
        for title in ("Two hearts, one wrong time", "I would choose you a thousand times",
                      "A million reasons, and still the wrong time"):
            with self.subTest(title=title):
                self.assertEqual(fidelity_issues(title, script=brief["content"], brief=brief, kind="title"), [])
        self.assertEqual(fidelity_issues("One thing nobody tells you about cold brew",
                                         script=COLD_BREW, brief=None, kind="title"), [])

    def test_a_description_call_to_action_is_not_a_claim(self):
        description = ("Cold brew steeps for 12 to 18 hours and keeps for two weeks.\n"
                       "Subscribe for 3 new videos every week. #coldbrew #5")
        self.assertEqual(fidelity_issues(description, script=COLD_BREW, brief=None, kind="description"), [])
        self.assertEqual(fidelity_issues("Cold brew steeps for 48 hours.", script=COLD_BREW, brief=None,
                                         kind="description"), ["number_not_in_source"])


class RestrictionTests(unittest.TestCase):
    def test_a_banned_duration(self):
        self.assertIn("restricted_claim", subway("Could New York's subway flood within days?"))
        self.assertIn("restricted_claim", subway("Could NYC's subway flood in just a few hours?"))
        # "Day" as a word is not a duration.
        self.assertEqual(subway("Could NYC's subway flood on a typical day?"), [])

    def test_say_could_means_the_event_is_never_stated_flat(self):
        self.assertIn("restricted_claim", subway("New York's subway floods when the pumps stop"))
        self.assertEqual(subway("New York's subway could flood when the pumps stop"), [])

    def test_imaginary_means_no_reality_or_forecast_claim(self):
        self.assertIn("restricted_claim", chennai("It really snowed in Chennai"))
        self.assertIn("restricted_claim", chennai("Is snow forecast for Chennai this Christmas?"))
        self.assertIn("restricted_claim", chennai("Snow on Marina Beach: real footage"))
        self.assertEqual(chennai("What would snow on Marina Beach really look like?"), [])

    def test_the_default_restriction_restricts_nothing_readable(self):
        brief = build_creator_brief(script=COLD_BREW, video_format="tutorial")
        self.assertIn("Do not add facts", brief["claim_restrictions"])
        self.assertEqual(fidelity_issues("Cold brew in 12 to 18 hours", script=COLD_BREW, brief=brief, kind="title"), [])


class NewsFramingTests(unittest.TestCase):
    def test_news_words_on_a_what_if(self):
        for title in ("BREAKING: New York's subway could flood", "Confirmed: NYC's subway could flood",
                      "Just happened: could New York's subway flood?", "Could the subway flood? It did yesterday"):
            with self.subTest(title=title):
                self.assertIn("breaking_news_framing", subway(title))

    def test_ordinary_words_are_not_news(self):
        self.assertEqual(subway("Breaking down why New York's subway could flood"), [])
        self.assertEqual(fidelity_issues("The truth about being kept around just in case",
                                         script="Some people keep you close just in case.", brief=None, kind="title"), [])

    def test_a_source_that_reports_it_may_say_it(self):
        script = "Breaking news from last night: the city confirmed the bridge will close for repairs."
        self.assertEqual(fidelity_issues("Breaking news: the bridge closes", script=script, brief=None, kind="title"), [])


class BoundaryTests(unittest.TestCase):
    def test_harmless_added_words_pass(self):
        for title in ("What actually happens to NYC's subway if humans vanish?",
                      "What 'could flood' really means for New York's subway",
                      "Here is what happens when the pumps stop: NYC could flood"):
            with self.subTest(title=title):
                self.assertEqual(subway(title), [])
        for title in ("Why cold brew actually tastes smoother", "What a long steep really means for your coffee",
                      "What happens when coffee steeps in cold water"):
            with self.subTest(title=title):
                self.assertEqual(fidelity_issues(title, script=COLD_BREW, brief=None, kind="title"), [])

    def test_other_languages_are_not_guessed(self):
        tamil = "நியூயார்க் சுரங்கப்பாதை இரவில் வெள்ளத்தில் மூழ்கியது 36 மணி நேரத்தில்"
        self.assertEqual(subway(tamil), [])
        self.assertEqual(fidelity_issues("Subway floods at midnight in 36 hours", script=tamil, brief=None, kind="title"), [])
        self.assertFalse(source_is_hypothetical(tamil, None))

    def test_empty_and_odd_input(self):
        self.assertEqual(fidelity_issues("", script=SUBWAY, brief=SUBWAY_BRIEF, kind="title"), [])
        self.assertEqual(fidelity_issues("A title", script="", brief=None, kind="title"), [])
        self.assertEqual(fidelity_issues("A title", script="", brief={"claim_restrictions": None}, kind="thumbnail"), [])
        self.assertFalse(source_is_hypothetical("", None))

    def test_the_claim_source_leaves_out_what_states_no_fact(self):
        text = claim_source_text(SUBWAY, SUBWAY_BRIEF)
        self.assertIn("13 million gallons", text)
        for absent in ("Line-art", "curious viewers", "NO PUMPS"):
            self.assertNotIn(absent, text)
        # So a number that only the thumbnail idea or the visuals carry is not in the source.
        brief = {**SUBWAY_BRIEF, "visual_requirements": "Show 90 million gallons", "thumbnail_idea": "90 MILLION"}
        self.assertEqual(fidelity_issues("90 million gallons a day", script=SUBWAY, brief=brief, kind="title"),
                         ["number_not_in_source"])

    def test_thumbnail_lines(self):
        self.assertEqual(subway("NO HUMANS. NO PUMPS.", "thumbnail"), [])
        self.assertEqual(subway("13 MILLION GALLONS", "thumbnail"), [])
        self.assertEqual(subway("90 MILLION GALLONS", "thumbnail"), ["number_not_in_source"])
        self.assertEqual(chennai("SNOW IN CHENNAI?", "thumbnail"), [])
        # A thumbnail line sits beside its title, which carries the what-if: the same
        # words are still refused as a title.
        self.assertEqual(chennai("SNOW IN CHENNAI", "thumbnail"), [])
        self.assertEqual(chennai("SNOW IN CHENNAI", "title"), ["hypothetical_stated_as_fact"])
        self.assertEqual(chennai("IT SNOWED LAST NIGHT", "thumbnail"), ["breaking_news_framing"])
        # A place name states nothing.
        self.assertEqual(chennai("MARINA BEACH", "thumbnail"), [])

    def test_findings_carry_a_sentence_for_every_code(self):
        self.assertEqual(set(FIDELITY_MESSAGES), set(FIDELITY_CODES))
        findings = fidelity_findings("New York's Subway Floods in 36 Hours Without Humans",
                                     script=SUBWAY, brief=SUBWAY_BRIEF, kind="title")
        self.assertEqual([item["code"] for item in findings], ["number_not_in_source", "restricted_claim"])
        self.assertIn("36", findings[0]["message"])
        for item in findings:
            self.assertNotRegex(item["message"].casefold(), r"reach|views|algorithm|ctr|viral")

    def test_it_is_deterministic(self):
        first = [subway("Why New York Subways Flood Only When It Rains") for _ in range(3)]
        self.assertEqual(first[0], first[1])
        self.assertEqual(first[1], first[2])
