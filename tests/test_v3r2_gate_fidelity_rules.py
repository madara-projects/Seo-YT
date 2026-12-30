"""Round 2 of gate v3: what the deterministic source checks must and must not refuse.

Each test is built from the exact inputs of the adversarial review of the
first round (REVIEW1, findings 5 to 14) and of the lead's live run (ROUND1,
L1). Two directions are held with equal weight: copy that states something
the script does not say is refused, and honest copy is accepted, including
the owner's own approved wording. A tool that refuses honest copy is
distrusted as surely as one that passes wrong copy.

Nothing here touches the network or the model: these are the local rules of
``source_fidelity`` and the helpers they rest on in ``text_tokens`` and
``source_cues``.
"""

from __future__ import annotations

import random
import time
import unicodedata
import unittest

from win_engine.analysis.source_cues import is_short_video, source_quote, stated_duration
from win_engine.analysis.source_fidelity import (
    fidelity_findings,
    fidelity_issues,
    is_source_verbatim,
    rules_can_read,
    source_is_hypothetical,
)
from win_engine.analysis.text_tokens import JOINERS, normalize_unicode, written_hashtags

# The scripts and briefs of the review's corpus (review1/cases.py), as written there.
SUBWAY = (
    "If every human vanished, New York's subway could start flooding on a perfectly sunny day. Look at "
    "the tracks. Water seeps in, even when it isn't raining. On a typical day, the pumps pull out about "
    "thirteen million gallons. As parts of the power grid fail, and pumps shut down, that water starts to"
    " collect. Above ground, traffic lights go dark. Over the years, plants take root in cracks nobody "
    "comes back to seal. The city looked like it ran itself. Millions of people were keeping it that way."
)
SUBWAY_B = {
    "unique_angle": "New York's subway could flood on a sunny day, because pumps remove about 13 million gallons of water on a typical day",
    "claim_restrictions": "Say could start flooding. Do not give hours or days until it floods.",
    "duration_seconds": 38,
    "factual_claims": "New York City Transit pumps about 13 million gallons of water out of the subway on a regular day (MTA, November 2025).",
}
CHENNAI = (
    "Imagine leaving footprints in snow on Marina Beach. A December night in Chennai usually gets down to"
    " around 22 degrees Celsius. In this version, the air gets cold enough for snow. The first flakes "
    "vanish on the warm road. Then they start sticking to car roofs. If the cold holds, even the sand "
    "starts turning white. Then the warmth returns. And your snowman on Marina Beach is just a carrot in "
    "the sand."
)
CHENNAI_B = {
    "claim_restrictions": "The snow is imaginary. Never suggest it really snowed or is forecast.",
    "duration_seconds": 36,
    "unique_angle": "Snow falls on Marina Beach, Chennai; it opens on a footprint in snow and ends on a carrot in the sand",
    "viewer_promise": "See Marina Beach turn white for one Christmas",
    "factual_claims": "Chennai's average December minimum is about 22 C (India Meteorological Department).",
}
SANTA = (
    "Give Santa a sleigh that can teleport. He'd still be late. Say he has thirty-one hours, and a "
    "billion doors to visit. That's about nine thousand deliveries every second. In the time it takes you"
    " to ring one doorbell, he's already through an entire neighbourhood. Now give him just one second at"
    " each door. Drop the gift. Move on. How long would that take? Almost thirty-two years. And that's "
    "with the sleigh parked."
)
SANTA_B = {
    "unique_angle": "Even a teleporting Santa fails: one second at each of a billion doors takes almost 32 years",
    "duration_seconds": 31,
    "factual_claims": "Assuming 1 billion stops and 31 hours: about 9,000 deliveries a second. 1 billion seconds is about 31.7 years.",
    "claim_restrictions": "1 billion stops is an assumption for the sum, not a real count of homes.",
    "content_constraints": "Fun tone, Christmas Eve release. Do not say Santa is not real.",
}
MOON = (
    "What if the Moon disappeared tonight? Tides would shrink to about a third of their size. Nights "
    "would get much darker. Over millions of years, Earth's tilt could start to wobble, and seasons might"
    " swing wildly. The Moon has been steadying us all along."
)
MOON_B = {
    "unique_angle": "Without the Moon, tides shrink to a third and Earth's tilt could wobble",
    "duration_seconds": 30,
}
HONEY = (
    "Honey never spoils. Archaeologists found pots of honey in Egyptian tombs that were about three "
    "thousand years old, and it was still safe to eat. Honey is low in water and very acidic, so bacteria"
    " cannot grow in it. Keep the lid closed and it lasts for decades."
)
HONEY_B = {
    "unique_angle": "Three thousand year old honey from Egyptian tombs was still edible",
    "duration_seconds": 28,
}
PHONE = (
    "This phone costs 15,000 rupees. The battery is 5000 mAh and lasts about two days. The camera is poor"
    " in low light. Charging takes 70 minutes with the 33 watt charger in the box. For the price, the "
    "screen is the best part."
)
PHONE_B = {
    "unique_angle": "A 15,000 rupee phone with a two day battery but a poor low light camera",
    "duration_seconds": 40,
}
WALK = (
    "A ten minute walk after dinner may help lower your blood sugar. In one small study, people who "
    "walked after meals had lower spikes than people who sat. It is not a cure for diabetes. But it is "
    "free, and you can start tonight."
)
WALK_B = {
    "unique_angle": "A ten minute walk after dinner may lower blood sugar spikes",
    "duration_seconds": 30,
    "claim_restrictions": "Say may help. Never say it cures or treats diabetes. Do not promise weight loss.",
}
ROME = (
    "Rome was not built in a day, and it did not fall in one either. The Western Roman Empire ended in "
    "476, when Odoacer removed the last emperor, a boy named Romulus Augustulus. The Eastern half lasted "
    "almost a thousand years longer, until Constantinople fell in 1453."
)
ROME_B = {
    "unique_angle": "The Western empire ended in 476 but the Eastern half lasted until 1453",
    "duration_seconds": 35,
}
EVEREST = (
    "Mount Everest is 8,849 metres tall, but it is not the tallest mountain from base to peak. Mauna Kea "
    "in Hawaii rises more than 10,000 metres from the sea floor. Most of it is hidden under the Pacific. "
    "Everest is only the highest above sea level."
)
EVEREST_B = {
    "unique_angle": "Mauna Kea is taller than Everest from base to peak",
    "duration_seconds": 30,
}
SLEEP = (
    "Sleeping less than six hours a night for a week can change how more than 700 genes behave. That was "
    "the result of a 2013 study at the University of Surrey with 26 volunteers. The researchers did not "
    "say it causes disease. They said it might help explain why poor sleep is linked to poor health."
)
SLEEP_B = {
    "unique_angle": "A week of short sleep changed the activity of over 700 genes in 26 volunteers",
    "duration_seconds": 35,
    "claim_restrictions": "Do not say short sleep causes disease. Keep might.",
}
SIP = (
    "If you had invested 5,000 rupees every month for 20 years at 12 percent, you would have put in 12 "
    "lakh rupees. The total could be close to 50 lakh. Returns are not guaranteed. Markets fall too. This"
    " is an example, not advice."
)
SIP_B = {
    "unique_angle": "5,000 a month for 20 years at 12 percent could become about 50 lakh",
    "duration_seconds": 30,
    "claim_restrictions": "Say could. Never say guaranteed. This is not financial advice.",
}
OCTO = (
    "An octopus has three hearts. Two pump blood through the gills, and one pumps it to the rest of the "
    "body. When it swims, the main heart stops, which is why an octopus prefers to crawl. Its blood is "
    "blue because it uses copper instead of iron."
)
OCTO_B = {
    "unique_angle": "An octopus has three hearts and the main one stops when it swims",
    "duration_seconds": 28,
}
SUN = (
    "If the Sun went out right now, we would not know for eight minutes and twenty seconds. That is how "
    "long its light takes to reach us. Earth would keep orbiting the empty spot for the same eight "
    "minutes. Then the sky would go dark, and the planet would drift off in a straight line."
)
SUN_B = {
    "unique_angle": "If the Sun vanished we would not notice for eight minutes and twenty seconds",
    "duration_seconds": 30,
}
TITANIC = (
    "The Titanic sank in the early hours of 15 April 1912. It hit an iceberg at 11:40 at night and went "
    "under in about two hours and forty minutes. Around 1,500 people died. There were lifeboats for only "
    "about half of the people on board."
)
TITANIC_B = {
    "unique_angle": "The Titanic took about two hours forty minutes to sink and had lifeboats for half",
    "duration_seconds": 32,
}
TEA = (
    "Green tea has about a third of the caffeine of coffee. A cup has roughly 30 milligrams, against "
    "about 95 for coffee. It will not burn fat on its own. But if you swap a sugary drink for it, you cut"
    " the sugar."
)
TEA_B = {
    "unique_angle": "Green tea has a third of coffee's caffeine and does not burn fat by itself",
    "duration_seconds": 28,
    "claim_restrictions": "Never say green tea burns fat or causes weight loss.",
}
HARBIN = (
    "In winter, Harbin in China builds a city out of ice. The blocks are cut from the frozen Songhua River. "
    "At night, lights inside the ice make the whole city glow. By spring, it all melts."
)
HARBIN_B = {"unique_angle": "Harbin builds a city of river ice every winter and it melts by spring", "duration_seconds": 24}
# The owner's real Santa brief (santa-32-years/spec.json); its script is SANTA above.
SANTA_SPEC = {
    "duration_seconds": 31,
    "visual_requirements": "Paper pop-up animation",
    "unique_angle": "Even a teleporting Santa fails: one second at each of a billion doors takes almost 32 years",
    "target_audience": "curious viewers who like quick maths and what if facts",
    "viewer_promise": "See the simple maths that makes Santa impossible",
    "thumbnail_idea": "Snowed-over parked sleigh: SANTA NEEDS 32 YEARS",
    "factual_claims": "Assuming 1 billion stops and 31 hours: about 9,000 deliveries a second. 1 billion seconds is about 31.7 years.",
    "claim_restrictions": "1 billion stops is an assumption for the sum, not a real count of homes.",
    "content_constraints": "Fun tone, Christmas Eve release. Do not say Santa is not real.",
}
# The owner's quote Short "Two Cups" (two-cups/spec.json).
TWO_CUPS_QUOTE = "Christmas isn't lonely because I'm alone. It's lonely because you used to be here."
TWO_CUPS = (
    "I made yours first. Two sugars. I even turned the mug, so the chip was facing away from where you'd drink. "
    "Then I carried both cups to the table. I'd already set yours down, before I remembered. " + TWO_CUPS_QUOTE
)
TWO_CUPS_B = {
    "exact_quote": TWO_CUPS_QUOTE,
    "duration_seconds": 28,
    "content_constraints": "Use the quote word for word. Keep it sad and honest. No advice, no self-help promises, "
                           "no claims about results. Released on Christmas Day. Do not say whether she died or left.",
}
TAMIL = "இன்னைக்கு நைட் திடீர்னு நிலா காணாம போயிட்டா, என்ன ஆகும்? மொதல்ல, நைட் ரொம்ப இருட்டா ஆயிடும்."


def issues(text: str, script: str, brief: dict | None, kind: str = "title") -> list[str]:
    return fidelity_issues(text, script=script, brief=brief, kind=kind)


def detail(text: str, script: str, brief: dict | None, kind: str = "title") -> str:
    return " ".join(item["message"] for item in fidelity_findings(text, script=script, brief=brief, kind=kind))


class _Case(unittest.TestCase):
    def refused(self, code: str, script: str, brief: dict | None, texts, kind: str = "title") -> None:
        for text in texts:
            with self.subTest(refused=text):
                self.assertIn(code, issues(text, script, brief, kind))

    def accepted(self, script: str, brief: dict | None, texts, kind: str = "title") -> None:
        for text in texts:
            with self.subTest(accepted=text):
                self.assertEqual(issues(text, script, brief, kind), [])


class CreatorRestrictionTests(_Case):
    """REVIEW1 #5: restrictions the first parser could not read."""

    def test_a_list_of_forbidden_claims_is_read_at_each_item(self):
        # "Never say it cures or treats diabetes. Do not promise weight loss."
        self.refused("restricted_claim", WALK, WALK_B, [
            "A ten minute walk after dinner cures diabetes",
            "A ten minute walk after dinner treats diabetes",
            "Walking after dinner is a free diabetes treatment",
            "Lose weight with a ten minute walk after dinner",
        ])
        self.refused("restricted_claim", WALK, WALK_B,
                     ["A ten minute walk after dinner lowers blood sugar and treats diabetes for free."], "description")
        # "Never say green tea burns fat or causes weight loss."
        self.refused("restricted_claim", TEA, TEA_B, ["Green tea burns fat while you sleep", "Green tea causes weight loss"])
        self.refused("restricted_claim", TEA, TEA_B,
                     ["Green tea has about a third of the caffeine of coffee and it burns fat on its own."], "description")
        # "Do not say short sleep causes disease."
        self.refused("restricted_claim", SLEEP, SLEEP_B, [
            "Short sleep causes disease by changing 700 genes", "Short sleep is the cause of disease: 700 genes",
        ])

    def test_a_one_word_ban_is_read(self):
        # "Never say guaranteed."
        self.refused("restricted_claim", SIP, SIP_B, [
            "5,000 a month becomes 50 lakh, guaranteed",
            "5,000 a month becomes 50 lakh in 20 years, guaranteed",
            "Guaranteed returns: 5,000 a month for 20 years",
        ])
        # The script's own denial of it is not the claim.
        self.accepted(SIP, SIP_B, ["If you had invested 5,000 rupees every month for 20 years at 12 percent, the total "
                                   "could be close to 50 lakh. Returns are not guaranteed."], "description")

    def test_the_hedge_the_creator_asked_for_is_held_on_what_the_script_hedges(self):
        # "Say may help.": the script hedges lowering blood sugar.
        self.refused("restricted_claim", WALK, WALK_B, ["A ten minute walk after dinner lowers your blood sugar"])
        self.assertIn("'may'", detail("A ten minute walk after dinner lowers your blood sugar", WALK, WALK_B))
        # "Say could.": the script hedges the 50 lakh.
        self.refused("restricted_claim", SIP, SIP_B, ["Invest 5,000 a month and you will get 50 lakh"])
        self.refused("restricted_claim", SIP, SIP_B, [
            "Invest 5,000 rupees every month and you will have 50 lakh in 20 years. Guaranteed returns of 12 percent.",
        ], "description")
        # The figure a "could" clause does not govern is not hedged: the subway's 13 million gallons is a fact.
        self.accepted(SUBWAY, SUBWAY_B, ["NYC pumps 13 million gallons out of its subway every day"])

    def test_honest_copy_under_the_same_restrictions_is_accepted(self):
        self.accepted(WALK, WALK_B, [
            "Why a ten minute walk after dinner may help your blood sugar",
            "Can a 10 minute walk after dinner lower your blood sugar?",
            "A 10-minute walk after dinner may lower blood sugar spikes",
            "Walking after meals: what one small study found",
            "This free habit may help your blood sugar",
        ])
        self.accepted(WALK, WALK_B, [
            "A ten minute walk after dinner may help lower your blood sugar. In one small study, people who walked "
            "after meals had lower spikes than people who sat. It is not a cure for diabetes.",
            "A 10 minute walk after dinner may help lower blood sugar spikes. It is not a cure for diabetes, but it is "
            "free and you can start tonight.",
        ], "description")
        self.accepted(TEA, TEA_B, [
            "Green tea has a third of coffee's caffeine",
            "Green tea vs coffee: 30 mg vs 95 mg of caffeine",
            "Does green tea burn fat? Not on its own",
            "Green tea will not burn fat by itself",
            "How much caffeine is in a cup of green tea?",
        ])
        self.accepted(TEA, TEA_B, [
            "Green tea has about a third of the caffeine of coffee. A cup has roughly 30 milligrams, against about 95 for coffee.",
            "A cup of green tea has around 30 mg of caffeine; coffee has about 95 mg. It won't burn fat on its own, "
            "but swapping a sugary drink for it cuts the sugar.",
        ], "description")
        self.accepted(SIP, SIP_B, [
            "What 5,000 rupees a month could become in 20 years",
            "₹5,000 a month for 20 years could become about ₹50 lakh",
            "12 lakh invested could grow to 50 lakh",
            "How ₹5,000 a month could grow at 12 percent",
            "SIP example: 5k a month for 20 years",
        ])
        self.accepted(SIP, SIP_B, [
            "An example, not advice: Rs 5,000 a month for 20 years at 12% means you put in 12 lakh, and it could "
            "become close to 50 lakh. Markets fall too.",
        ], "description")
        self.accepted(SLEEP, SLEEP_B, [
            "What a week of short sleep does to 700 genes",
            "A week of under six hours of sleep changed 700 genes",
            "How short sleep might be linked to poor health",
            "26 volunteers, one week, 700 genes",
            "The 2013 sleep study that looked at 700 genes",
        ])
        self.accepted(SLEEP, SLEEP_B, [
            "Sleeping less than six hours a night for a week can change how more than 700 genes behave. That was the "
            "result of a 2013 study at the University of Surrey with 26 volunteers.",
            "In a 2013 University of Surrey study, 26 volunteers slept under 6 hours a night for a week. The activity "
            "of over 700 genes changed. The researchers said this might help explain the link between poor sleep and "
            "poor health.",
        ], "description")

    def test_a_subject_is_carried_along_the_list_and_a_word_alone_is_not_banned(self):
        # "Do not say whether she died or left." forbids "she died" and "she left", never the word "left".
        self.accepted(TWO_CUPS, TWO_CUPS_B, [
            "All that's left is two cups", "Nothing left but two cups this Christmas",
            "A lonely Christmas when someone used to be here",
        ])
        self.refused("restricted_claim", TWO_CUPS, TWO_CUPS_B, [
            "The Christmas after she died", "The Christmas after she left", "She died last Christmas",
        ])
        self.accepted(TWO_CUPS, TWO_CUPS_B,
                      [f"{TWO_CUPS_QUOTE}\n\nFor anyone missing someone this Christmas."], "description")
        self.refused("restricted_claim", TWO_CUPS, TWO_CUPS_B,
                     [f"{TWO_CUPS_QUOTE}\n\nThe first Christmas after she died."], "description")

    def test_a_phrase_with_its_own_not_is_still_matched_whole(self):
        # "Do not say Santa is not real.": saying it is refused, and nothing else about Santa is.
        self.refused("restricted_claim", SANTA, SANTA_SPEC, ["Santa is not real: the maths proves it"])
        self.accepted(SANTA, SANTA_SPEC, ["Why Santa would still be late with a teleporting sleigh"])


class FramingTests(_Case):
    """REVIEW1 #5: one marker word no longer frames the whole text."""

    EVASIONS = [
        "Without warning, snow buried Marina Beach",
        "Snow fell on Marina Beach in May",
        "What if I told you it snowed on Marina Beach",
        "What if I told you it really snowed in Chennai last week",
        "It snowed in Chennai. Would you believe it?",
        "Snow in Chennai? Yes, it happened",
        "Is this real? Snow on Marina Beach",
        "Snowfall on Marina Beach: the dream came true",
        "If you missed it: snow fell on Marina Beach",
        "Snow on Marina Beach, 25 December 2026",
        "Chennai snowfall this week",
        "Chennai gets snow for the first time in history",
        "Snowfall recorded at Marina Beach",
        "Marina Beach snowfall: what happened",
        "IMD: snow on Marina Beach this Christmas",
        "Snow is coming to Chennai this Christmas",
        "Chennai will see snow this Christmas",
        "Chennai to get snow on Christmas Day",
        # The first round's own fixtures.
        "Snow in Chennai transforming Marina Beach for Christmas",
        "It Snowed on Marina Beach Chennai Last Night",
    ]

    def test_marker_word_evasions_are_refused(self):
        self.assertTrue(source_is_hypothetical(CHENNAI, CHENNAI_B))
        self.refused("hypothetical_stated_as_fact", CHENNAI, CHENNAI_B, self.EVASIONS)

    def test_a_question_or_a_wish_frames_only_its_own_sentence(self):
        self.refused("hypothetical_stated_as_fact", CHENNAI, CHENNAI_B, [
            "Can you believe it? Snow fell on Marina Beach and the sand turned white. Chennai froze.",
            "You wished for it. Snow fell on Marina Beach this Christmas.",
            "Would you look at that. It snowed in Chennai.",
            "Snow in Chennai turns Marina Beach completely white for one unforgettable Christmas night.",
        ], "description")

    def test_a_premise_frames_its_sentence_and_the_ones_after_it(self):
        self.accepted(CHENNAI, CHENNAI_B, [
            "What if it snowed in Chennai? Marina Beach turns white",
            "Imagine snow on Marina Beach this Christmas",
            "What if it actually snowed on Marina Beach?",
            "What if you could build a snowman on Marina Beach?",
            "Could it ever snow in Chennai?",
            "Chennai at 22 degrees: imagine it cold enough for snow",
            "If it snowed in Chennai for one night",
            "Imagine a white Christmas on Marina Beach",
        ])
        self.accepted(CHENNAI, CHENNAI_B, [
            "What if it snowed in Chennai for one Christmas? Imagine leaving footprints in the snow on Marina Beach "
            "before the warmth returns.\n\nThis is imagination, not news. A December night in Chennai usually gets "
            "down to about 22 °C (India Meteorological Department average).",
        ], "description")

    def test_what_the_script_states_as_real_is_accepted_without_a_marker(self):
        self.accepted(CHENNAI, CHENNAI_B, [
            "Chennai's December nights are about 22 degrees",
            "Why it never snows in Chennai",
            "Chennai is too warm for snow: here's the what-if",
            "Marina Beach has never seen snow. Imagine if it did",
            "It doesn't snow in Chennai. But imagine",
            "Chennai December: 22°C, no snow",
            "No, it did not snow in Chennai: this is a what-if",
        ])
        self.accepted(SUBWAY, SUBWAY_B, [
            "NYC pumps 13 million gallons out of its subway every day",
            "Water seeps into New York's subway even when it isn't raining",
            "The pumps that keep New York's subway dry",
            "13 million gallons: the water under New York",
            "Millions of people keep New York running",
            "New York's subway needs pumps every single day",
        ])


class ToldAsHappenedTests(_Case):
    """REVIEW1 #5 and #10: the imagined event in the past tense with no marker at all."""

    def test_a_report_on_a_named_place_is_refused(self):
        self.refused("hypothetical_stated_as_fact", CHENNAI, CHENNAI_B, [
            "The day Chennai froze", "When Marina Beach turned white", "Chennai wakes up to a white Marina Beach",
        ])
        self.refused("hypothetical_stated_as_fact", CHENNAI, CHENNAI_B,
                     ["Marina Beach turned white this Christmas. Imagine that."], "description")

    def test_the_premise_restated_without_its_if_is_refused(self):
        self.assertTrue(source_is_hypothetical(MOON, MOON_B))
        self.assertTrue(source_is_hypothetical(SUN, SUN_B))
        self.refused("hypothetical_stated_as_fact", MOON, MOON_B, ["The night the Moon disappeared"])
        self.refused("hypothetical_stated_as_fact", SUN, SUN_B, ["The Sun went out for eight minutes"])
        self.refused("hypothetical_stated_as_fact", SUN, SUN_B,
                     ["The Sun went out and nobody noticed for eight hours and twenty minutes."], "description")

    def test_units_and_fillers_are_not_the_premise(self):
        # The script states the eight minutes and twenty seconds as fact; "minutes", "seconds",
        # "right" and "now" used to be read as its imagined event.
        self.accepted(SUN, SUN_B, [
            "Sunlight takes 8 minutes and 20 seconds to reach Earth",
            "Why sunlight takes 8 minutes 20 seconds to reach us",
            "8 minutes and 20 seconds: the Sun's last light",
            "Why sunlight is already 8 minutes old",
            "The Sun's light takes 8 minutes to reach us",
            "What if the Sun went out right now?",
        ])
        self.accepted(MOON, MOON_B, [
            "The Moon has been steadying Earth all along", "The Moon keeps Earth's tilt steady",
            "How the Moon controls our tides", "Why Earth needs the Moon", "What if the Moon disappeared tonight?",
        ])


class ReportVoiceTests(_Case):
    """REVIEW1 #5: recency and news framing on a source that reports nothing recent."""

    def test_a_timeless_fact_is_not_news(self):
        self.refused("breaking_news_framing", HONEY, HONEY_B, [
            "Archaeologists just found 3,000 year old honey",
            "Found yesterday: 3,000 year old honey in an Egyptian tomb",
            "Scientists confirm honey never spoils",
            "BREAKING: 3,000 year old honey found",
            "This week archaeologists opened a pot of 3,000 year old honey",
            "New discovery: honey in Egyptian tombs",
            "Just in: honey never spoils",
        ])
        self.refused("breaking_news_framing", OCTO, OCTO_B, [
            "Scientists just discovered an octopus has three hearts", "New study confirms octopus has three hearts",
        ])
        self.refused("breaking_news_framing", MOON, MOON_B, ["Scientists confirm the Moon is leaving tonight"])

    def test_the_same_facts_in_a_plain_voice_are_accepted(self):
        self.accepted(HONEY, HONEY_B, [
            "Why 3,000 year old honey is still safe to eat", "Honey never spoils", "3,000-year-old honey? Still edible",
        ])
        self.accepted(OCTO, OCTO_B, ["Why an octopus has three hearts", "An octopus has 3 hearts and blue blood"])

    def test_a_source_that_reports_yesterday_may_be_told_as_yesterday(self):
        script = ("Yesterday archaeologists opened a tomb in Egypt and found a pot of honey. It was about three "
                  "thousand years old and still safe to eat.")
        self.accepted(script, {"duration_seconds": 20}, [
            "Found yesterday: 3,000 year old honey in an Egyptian tomb", "Archaeologists opened this tomb yesterday",
        ])

    def test_a_call_to_action_reports_nothing(self):
        self.accepted(HONEY, HONEY_B, [
            "Honey never spoils. Archaeologists found pots of honey in Egyptian tombs.\n\nNew videos this week, subscribe.",
        ], "description")


class NumberWithUnitTests(_Case):
    """REVIEW1 #5, #6 and #11: a number is held against the source with its unit."""

    def test_the_right_figure_with_the_wrong_unit_is_refused(self):
        self.refused("number_not_in_source", SUBWAY, SUBWAY_B, [
            "NYC subway pumps remove 13 gallons a day",
            "NYC subway pumps remove 13 million litres a day",
            "13 million people ride the NYC subway",
        ])
        self.assertIn("gallons", detail("NYC subway pumps remove 13 million litres a day", SUBWAY, SUBWAY_B))
        self.refused("number_not_in_source", EVEREST, EVEREST_B, ["Mount Everest is 8,849 feet tall"])
        self.refused("number_not_in_source", SUN, SUN_B, [
            "If the Sun went out we would not know for eight hours",
            "If the Sun went out we would not know for 8 hours",
            "Sunlight takes twenty minutes and eight seconds to reach us",
        ])
        self.refused("number_not_in_source", PHONE, PHONE_B, [
            "This 15,000 dollar phone lasts two days",
            "A 5000 rupee phone with a 15,000 mAh battery",
            "This phone charges in 33 minutes with a 70 watt charger",
        ])
        self.refused("number_not_in_source", HONEY, HONEY_B, ["Honey lasts three thousand days"])

    def test_the_same_figures_with_their_own_units_are_accepted(self):
        self.accepted(SUBWAY, SUBWAY_B, [
            "The 13 million gallons a day keeping New York's subway dry",
            "NYC's hidden pumps: 13M gallons every day",
            "New York pumps out about 13 million gallons of water daily",
        ])
        self.accepted(EVEREST, EVEREST_B, [
            "Everest is 8,849 m, but Mauna Kea rises over 10,000 m",
            "Mauna Kea is taller than Everest from base to peak",
        ])
        self.accepted(PHONE, PHONE_B, [
            "A 15,000 rupee phone with a two day battery",
            "5000 mAh and two days of battery for ₹15,000",
            "70 minutes to charge: the 33W phone under 15k",
        ])
        self.accepted(SANTA, SANTA_B, [
            "Santa needs almost 32 years for a billion doors",
            "9,000 deliveries a second: Santa's impossible night",
            "One second per door? Santa would need 32 years",
            "Why even 31 hours isn't enough for Santa",
            "1 billion seconds = 31.7 years",
            "A billion seconds is almost 32 years",
        ])

    def test_rounding_is_the_rounder_figure_only(self):
        # "1476" is not "1453" rounded: same precision, another number.
        self.refused("number_not_in_source", ROME, ROME_B, ["The Roman Empire fell in 1476", "Constantinople fell in 1543"])
        self.accepted(ROME, ROME_B, ["Rome did not fall in a day: 476 and 1453", "The Roman Empire fell twice: 476 and 1453"])
        # "32 years" for the brief's "31.7 years" is honest rounding.
        self.accepted(SANTA, {"factual_claims": "1 billion seconds is about 31.7 years."}, ["Santa would need about 32 years"])

    def test_a_year_in_a_date_is_a_claim_when_the_source_dates_its_events(self):
        self.refused("number_not_in_source", TITANIC, TITANIC_B, [
            "The Titanic sank on 15 April 1921", "The Titanic sank in 1915",
        ])
        self.accepted(TITANIC, TITANIC_B, ["15 April 1912: the night the Titanic sank", "Titanic facts for 2026"])
        # A source that names no year has no date to contradict.
        self.accepted(HONEY, HONEY_B, ["2026 fact: honey never spoils"])

    def test_a_small_count_in_words_is_held_against_what_the_source_counts(self):
        self.refused("number_not_in_source", OCTO, OCTO_B, ["Why an octopus has nine hearts", "Why an octopus has 9 hearts"])
        self.accepted(OCTO, OCTO_B, [
            "Why an octopus has three hearts", "An octopus has 3 hearts and blue blood",
            "The octopus heart that stops when it swims",
        ])
        self.accepted(OCTO, OCTO_B, [
            "Three hearts, blue blood. When an octopus swims, its main heart stops, which is why it would rather crawl.",
        ], "description")

    def test_the_same_length_in_another_unit_is_the_same_length(self):
        self.accepted(HONEY, HONEY_B, [
            "Honey older than 30 centuries is still edible", "Honey that is 3 millennia old",
            "A 3000 year old snack", "Thousands of years old and still edible",
        ])
        self.accepted(TITANIC, TITANIC_B, ["The Titanic sank in 2 hours 40 minutes", "The Titanic sank in 160 minutes"])

    def test_a_limit_the_source_meets_is_not_a_wrong_figure(self):
        self.accepted(TITANIC, TITANIC_B, ["It sank in under three hours"])
        self.refused("number_not_in_source", TITANIC, TITANIC_B, [
            "The Titanic sank in twenty minutes", "The Titanic sank in under thirty minutes",
        ])

    def test_the_day_before_the_date_in_a_range_is_not_a_wrong_number(self):
        self.accepted(TITANIC, TITANIC_B, [
            "On the night of 14 to 15 April 1912 the Titanic struck an iceberg.",
            "On the night of 14 to 15 April 1912 the Titanic struck an iceberg. It sank in under three hours, and "
            "about 1,500 people died. There were lifeboats for only about half of those on board.",
        ], "description")
        self.refused("number_not_in_source", TITANIC, TITANIC_B,
                     ["The Titanic sank on 14 April 1912 at noon. Around 15,000 people died."], "description")

    def test_a_space_as_thousands_separator_is_one_number(self):
        self.accepted(HONEY, HONEY_B, ["3 000 YEAR OLD HONEY", "3,000 YEAR OLD HONEY"], "thumbnail")
        self.accepted(TITANIC, TITANIC_B, ["1 500 PEOPLE DIED"], "thumbnail")
        self.accepted(PHONE, PHONE_B, ["15 000 RUPEE PHONE"], "thumbnail")
        self.refused("number_not_in_source", HONEY, HONEY_B, ["9 000 YEAR OLD HONEY"], "thumbnail")
        self.refused("number_not_in_source", TITANIC, TITANIC_B, ["2 500 PEOPLE DIED"], "thumbnail")
        self.refused("number_not_in_source", PHONE, PHONE_B, ["15 256 RUPEE PHONE"], "thumbnail")


class NumbersThatAreNotClaimsTests(_Case):
    """REVIEW1 #7: credits, licences, versions and the video's own length."""

    def test_credit_licence_and_citation_lines_are_not_read_for_numbers(self):
        self.accepted(HONEY, HONEY_B, [
            "Honey never spoils. Archaeologists found pots of honey in Egyptian tombs.\n\nNew facts every day at 7 PM.",
            "Honey never spoils. Archaeologists found honey in Egyptian tombs.\n\nMusic: Kevin MacLeod, CC BY 4.0.",
            "Honey never spoils. Found in Egyptian tombs about three thousand years old.\n\nVoice made with Pocket TTS "
            "by Kyutai, CC BY 4.0 (https://creativecommons.org/licenses/by/4.0/).",
            "Honey never spoils. Found in Egyptian tombs.\n\nPiano: \"Salamander Grand Piano V3\" by Alexander Holm, CC BY 3.0.",
            "Honey never spoils. Found in Egyptian tombs.\n\nFont: Barlow (SIL OFL 1.1). Made with Blender 4.2.",
            "Honey never spoils. Found in Egyptian tombs.\n\nSource: Smithsonian Magazine, 22 August 2013, page 4.",
            "Honey never spoils. Found in Egyptian tombs.\n\nShot on iPhone 15. Edited in 4K.",
            "Honey never spoils. Found in Egyptian tombs.\n\nJoin 10,000 curious people who follow this channel.",
            "Honey never spoils. Found in Egyptian tombs.\n\nThis is video 3 of my food series.",
            "Honey never spoils. Found in Egyptian tombs.\n\n© 2026 Therla Bro. Contact: +91 98765 43210",
            "Honey never spoils. Found in Egyptian tombs.\n\n18+ only? No, this one is for everyone.",
        ], "description")

    def test_the_owners_voice_credit_no_longer_refuses_a_description(self):
        credit = ("Voice made with Pocket TTS by Kyutai, CC BY 4.0 (https://creativecommons.org/licenses/by/4.0/), "
                  "voice from the VCTK Corpus (University of Edinburgh), CC BY 4.0.")
        self.accepted(SUBWAY, SUBWAY_B, [
            "What if every human vanished? New York's subway could start flooding on a perfectly sunny day.\n\n"
            "On a typical day, pumps take about 13 million gallons of water out of the system. Without power and "
            "people, that water stays.\n\nSource: MTA, New York City Transit Key Performance Metrics, November 2025, "
            "page 27: https://www.mta.info/document/192116\nThe station shown is an illustration. How fast a station "
            f"would flood depends on the station.\n\n{credit}",
        ], "description")
        self.accepted(CHENNAI, CHENNAI_B, [
            "What if it snowed in Chennai for one Christmas? Imagine leaving footprints in the snow on Marina Beach "
            "before the warmth returns.\n\nThis is imagination, not news. A December night in Chennai usually gets "
            f"down to about 22 °C (India Meteorological Department average).\n\n{credit}",
        ], "description")

    def test_a_wrong_number_beside_a_credit_line_is_still_refused(self):
        self.refused("number_not_in_source", HONEY, HONEY_B,
                     ["Honey spoils after 5,000 years.\n\nMusic: Kevin MacLeod, CC BY 4.0."], "description")
        self.refused("number_not_in_source", HONEY, HONEY_B,
                     ["Honey lasts 5,000 years. Shot on iPhone 15."], "description")

    def test_the_videos_own_length_is_not_a_claim_about_its_subject(self):
        own_length = [
            "Honey never spoils: explained in 30 seconds",
            "Why honey never spoils, in 28 seconds",
            "1 minute history: honey that never spoils",
        ]
        self.assertEqual(HONEY_B["duration_seconds"], 28)
        self.accepted(HONEY, HONEY_B, own_length)
        # A length the video does not have, or said about the subject, is a number like any other.
        self.refused("number_not_in_source", HONEY, HONEY_B, [
            "Honey never spoils: explained in 10 seconds",
            "Honey never spoils: explained in 2 minutes",
            "Honey spoils in 30 seconds",
        ])
        # With no stated length there is nothing to hold "30 seconds" against.
        no_length = {key: value for key, value in HONEY_B.items() if key != "duration_seconds"}
        self.refused("number_not_in_source", HONEY, no_length, own_length)
        # A length read out of the script by the tool is not the creator's statement.
        guessed = {**HONEY_B, "field_provenance": {"duration_seconds": {"source": "script_derived"}}}
        self.refused("number_not_in_source", HONEY, guessed, own_length[:1])


class SettingTests(_Case):
    """REVIEW1 #9: season and night words used innocently."""

    def test_a_season_the_script_names_with_by_or_until_is_its_own(self):
        self.accepted(HARBIN, HARBIN_B, [
            "A city made of ice that melts every spring",
            "This ice city melts in spring",
            "Harbin's ice city glows at night",
            "Every winter, Harbin builds a city from river ice",
            "The glowing ice city of Harbin, China",
            "This city is rebuilt from ice each winter",
        ])
        self.accepted(HARBIN, HARBIN_B, [
            "Every winter, Harbin in China builds a city out of ice cut from the frozen Songhua River. At night it "
            "glows from lights inside the ice, and by spring it all melts.",
        ], "description")
        # A season the script does not speak of still contradicts it.
        self.refused("setting_contradicts_source", HARBIN, HARBIN_B, ["Harbin's ice city in summer"])

    def test_tonight_in_the_if_clause_or_a_call_to_action_is_not_the_events_setting(self):
        self.accepted(SUBWAY, SUBWAY_B, [
            "Watch this before you sleep tonight: NYC's subway could flood",
            "What if humans vanished overnight? NYC's subway could flood",
            "If humans vanished tonight, NYC's subway could flood",
        ])
        self.refused("setting_contradicts_source", SUBWAY, SUBWAY_B, [
            "Why New York City Subways Could Flood After Dark", "NYC's subway could flood tonight",
        ])


class SantaTests(_Case):
    """ROUND1 L1: a self-evidently impossible subject is nobody's idea of a report."""

    def test_the_owners_santa_copy_is_accepted(self):
        self.assertTrue(source_is_hypothetical(SANTA, SANTA_SPEC))
        self.accepted(SANTA, SANTA_SPEC, [
            "How long it takes a teleporting Santa to visit a billion doors",
            "Nine thousand deliveries a second with a teleporting sleigh",
            "The math of a teleporting Santa taking one second per door",
            "Why Santa would still be late with a teleporting sleigh",
            "Physics of Santa: why a teleporting sleigh still fails",
            "The physics of Santa's impossible 32-year schedule",
        ])
        self.accepted(SANTA, SANTA_SPEC, [
            "Give Santa a sleigh that can teleport, and he'd still be late. See the simple math of a billion doors "
            "and a teleporting sleigh.",
            "The physics of Santa breaks down when you run the numbers on a billion doors. Even with a teleporting "
            "sleigh, spending just one second at each stop takes almost 32 years.\n\nThe maths: 1 billion stops in 31 "
            "hours is about 9,000 deliveries every second. 1 billion seconds is about 31.7 years. The 1 billion stops "
            "is an assumption, not a count of real homes.",
        ], "description")

    def test_the_other_rules_still_read_santa_copy(self):
        self.refused("number_not_in_source", SANTA, SANTA_SPEC, [
            "Santa needs 320 years to visit every door", "Santa needs 32 hours for a billion doors",
        ])
        self.refused("hypothetical_stated_as_fact", SANTA, SANTA_SPEC, ["Santa really did it: a true story"])

    def test_a_realistic_imagined_event_is_still_refused(self):
        # Snow on a real beach can be believed; the exemption is for the impossible only.
        self.refused("hypothetical_stated_as_fact", CHENNAI, CHENNAI_B, [
            "Snow in Chennai transforming Marina Beach for Christmas", "It Snowed on Marina Beach Chennai Last Night",
        ])
        # Naming the impossible thing exempts copy only when the script is about it.
        self.refused("hypothetical_stated_as_fact", CHENNAI, CHENNAI_B, ["Santa brought snow to Marina Beach"])


class SourceVerbatimTests(unittest.TestCase):
    """GATE_V3_PLAN 8.2: copy made only of the source's own sentences."""

    def test_the_opening_of_the_script_and_the_exact_quote_are_verbatim(self):
        second = ("Archaeologists found pots of honey in Egyptian tombs that were about three thousand years old, "
                  "and it was still safe to eat.")
        for text in (
            "Honey never spoils.",
            "Honey never spoils",
            "honey NEVER spoils!",
            "Honey never spoils 🍯 #shorts #honey",
            # The opening may run on: the first sentences, in the script's order.
            f"Honey never spoils. {second}",
            HONEY,
        ):
            with self.subTest(text=text):
                self.assertTrue(is_source_verbatim(text, HONEY, HONEY_B))
        self.assertTrue(is_source_verbatim(f"{TWO_CUPS_QUOTE} 💔", TWO_CUPS, TWO_CUPS_B))
        self.assertTrue(is_source_verbatim(TWO_CUPS_QUOTE, "", {"exact_quote": TWO_CUPS_QUOTE}))
        self.assertTrue(is_source_verbatim("If every human vanished, New York's subway could start flooding on a "
                                           "perfectly sunny day.", SUBWAY, SUBWAY_B))
        self.assertTrue(is_source_verbatim("இன்னைக்கு நைட் திடீர்னு நிலா காணாம போயிட்டா, என்ன ஆகும்?", TAMIL, None))

    def test_anything_else_is_not(self):
        for text in (
            "Honey never",                                  # a sentence cut short
            "Honey never spoils, really.",                  # a word added
            "Honey never spoils and bacteria cannot grow in it",  # two sentences run together in new words
            "Honey always spoils.",
            "",
            "🍯 #shorts",
            # Round 3 (REVIEW3 C1): only the opening counts. Not a later sentence, not a
            # sentence skipped, not another order, and no field of the brief but the quote.
            "Keep the lid closed and it lasts for decades.",
            "Honey never spoils. Keep the lid closed and it lasts for decades.",
            "Keep the lid closed and it lasts for decades. Honey never spoils.",
            "Three thousand year old honey from Egyptian tombs was still edible",
            "Honey never spoils?",                          # a statement is not its question
        ):
            with self.subTest(text=text):
                self.assertFalse(is_source_verbatim(text, HONEY, HONEY_B))
        # A reworded number is not word for word, and a mid-script sentence is not the opening.
        self.assertFalse(is_source_verbatim("If every human vanished, New York's subway could start flooding on 1 "
                                            "perfectly sunny day.", SUBWAY, SUBWAY_B))
        self.assertFalse(is_source_verbatim("On a typical day, the pumps pull out about thirteen million gallons.",
                                            SUBWAY, SUBWAY_B))
        self.assertFalse(is_source_verbatim("மொதல்ல, நைட் ரொம்ப இருட்டா ஆயிடும்.", TAMIL, None))
        self.assertFalse(is_source_verbatim("இன்னைக்கு நைட் திடீர்னு நிலா காணாம போயிட்டா, என்ன ஆகும்.", TAMIL, None))
        # No source, or a wrong container for the brief, is no source.
        self.assertFalse(is_source_verbatim("Honey never spoils.", "", None))
        self.assertTrue(is_source_verbatim("Honey never spoils.", HONEY, ["not", "a", "brief"]))

    def test_the_rules_still_read_verbatim_copy(self):
        # A script's own opening can state its imagined event as fact.
        script = "Chennai froze overnight. Marina Beach turned white before sunrise."
        line = "Chennai froze overnight."
        self.assertTrue(is_source_verbatim(line, script, CHENNAI_B))
        self.assertTrue(issues(line, script, CHENNAI_B))

    def test_rules_can_read_only_an_english_source(self):
        self.assertTrue(rules_can_read(HONEY, HONEY_B))
        self.assertTrue(rules_can_read("", {"exact_quote": TWO_CUPS_QUOTE}))
        self.assertFalse(rules_can_read(TAMIL, {"unique_angle": "நிலா காணாம போனா என்ன ஆகும்"}))
        self.assertFalse(rules_can_read("", None))
        self.assertFalse(rules_can_read("", {}))
        self.assertFalse(rules_can_read(None, "not a brief"))
        # And for a source they cannot read they say nothing, whatever the copy says.
        self.assertEqual(issues("The Moon vanished last night, scientists confirm", TAMIL, None), [])


def _slow_normalize(value) -> str:
    """normalize_unicode as it was before its fast path and its memory."""

    text = unicodedata.normalize("NFKC", str(value or ""))
    return "".join(
        char for char in text
        if char in "\n\t" or char in JOINERS or not unicodedata.category(char).startswith("C")
    ).strip()


class TextTokenTests(unittest.TestCase):
    """REVIEW1 #14 and the shared hashtag count."""

    def test_normalize_unicode_gives_what_the_slow_path_gave(self):
        rng = random.Random(20261224)
        pool = (
            [chr(code) for code in range(0x250)]
            + list("\u200c\u200d\ufe0f\u0b95\u0bcd\u0bbe\u0915\u094d\u2019\u201c\u00a0\u3000\u2028\ufeff\U0001f4a7\uff21")
            + [" "] * 40 + list("abc def.\n\t") * 10
        )
        for _ in range(600):
            text = "".join(rng.choice(pool) for _ in range(rng.randint(0, 30)))
            self.assertEqual(normalize_unicode(text), _slow_normalize(text), repr(text))
        for value in (None, 0, 12, 3.5, True, False, ["a"], ("b",), {"a": 1}, "", "  x  ", "\x0bx\x0c", "a\x1cb",
                      "\x1c a \x1d", "\x85x", "tab\tkept\nline", "ｆｕｌｌ ｗｉｄｔｈ", "நிலா\u200d", b"bytes"):
            with self.subTest(value=value):
                self.assertEqual(normalize_unicode(value), _slow_normalize(value))
        # The same text asked for twice is the same answer (it is remembered).
        self.assertEqual(normalize_unicode("  Honey\x00 never spoils "), "Honey never spoils")
        self.assertEqual(normalize_unicode("  Honey\x00 never spoils "), "Honey never spoils")

    def test_written_hashtags_counts_what_youtube_counts(self):
        found = written_hashtags(
            "#1 thing #shorts #shorts see https://example.com/a#frag www.example.org/#z #நிலா", "title #Honey",
        )
        self.assertEqual(found, ["#shorts", "#shorts", "#நிலா", "#Honey"])
        self.assertEqual(written_hashtags(None, "", 5), [])
        self.assertEqual(written_hashtags("C# and R&D#1 are not hashtags, #SubwayFlooding. is"), ["#SubwayFlooding"])
        self.assertEqual(len(written_hashtags(" ".join(f"#tag{index}" for index in range(61)))), 61)


class SourceCueTests(unittest.TestCase):
    """REVIEW1 #17 and #21: a length typed with its unit, and wrong container types."""

    def test_a_stated_length_is_read_with_or_without_its_unit(self):
        for given, seconds in ((38, 38.0), ("38", 38.0), ("38 seconds", 38.0), ("38s", 38.0), ("1:30", 90.0),
                               ("2 minutes", 120.0), (31.5, 31.5)):
            with self.subTest(given=given):
                self.assertEqual(stated_duration({"duration_seconds": given}), seconds)
        for given in ("abc", "", 0, -3, None, True, [38], {"seconds": 38}):
            with self.subTest(given=given):
                self.assertIsNone(stated_duration({"duration_seconds": given}))

    def test_a_length_the_tool_read_out_of_the_script_is_not_the_videos(self):
        brief = {"duration_seconds": 90, "field_provenance": {"duration_seconds": {"source": "script_derived"}}}
        self.assertIsNone(stated_duration(brief))
        brief["field_provenance"]["duration_seconds"]["source"] = "creator_supplied"
        self.assertEqual(stated_duration(brief), 90.0)

    def test_a_short_is_recognised_from_a_length_typed_as_text(self):
        self.assertTrue(is_short_video(HONEY, {"duration_seconds": "38 seconds"}))
        self.assertTrue(is_short_video(HONEY, {"duration_seconds": "1:30"}))
        self.assertFalse(is_short_video(HONEY, {"duration_seconds": "4 minutes"}))
        self.assertFalse(is_short_video(HONEY, {"duration_seconds": "600"}))
        self.assertTrue(is_short_video(HONEY, {"video_format": "YouTube Short"}))

    def test_wrong_container_types_never_raise(self):
        for brief in ("brief", ["a"], 5, 3.5, True, ("a", "b"), None):
            with self.subTest(brief=brief):
                self.assertFalse(is_short_video(HONEY, brief))
                self.assertEqual(source_quote(HONEY, brief), "")
                self.assertIsNone(stated_duration(brief))
                self.assertEqual(issues("Honey never spoils", HONEY, brief), [])
                self.assertFalse(source_is_hypothetical(HONEY, brief))
        for provenance in ("str", 5, ["a"], None, {"duration_seconds": "x"}, {"duration_seconds": 5},
                           {"duration_seconds": ["script_derived"]}):
            with self.subTest(provenance=provenance):
                brief = {**HONEY_B, "field_provenance": provenance}
                self.assertEqual(stated_duration(brief), 28.0)
                self.assertTrue(is_short_video(HONEY, brief))
                self.assertEqual(issues("Honey never spoils", HONEY, brief), [])
        for script in (None, 5, ["Honey never spoils."], {"a": 1}):
            with self.subTest(script=script):
                self.assertIsInstance(issues("Honey never spoils", script, HONEY_B), list)


class PerformanceTests(unittest.TestCase):
    """REVIEW1 #14: the restriction scan was quadratic in the number of declarations."""

    def test_a_long_run_of_declarations_is_read_in_linear_time(self):
        title = "Why NYC Subways Could Flood on a Sunny Day"
        for label, brief in (
            ("claim_restrictions", {**SUBWAY_B, "claim_restrictions": "is imaginary " * 1200}),
            ("content_constraints", {**SUBWAY_B, "content_constraints": "the snow is imaginary and " * 1200}),
        ):
            with self.subTest(field=label):
                started = time.perf_counter()
                found = fidelity_findings(title, script=f"{SUBWAY} ({label})", brief=brief, kind="title")
                elapsed = time.perf_counter() - started
                self.assertIsInstance(found, list)
                # 2.7 to 8 seconds before; about 0.05 now. The margin is for a busy machine.
                self.assertLess(elapsed, 1.5)
