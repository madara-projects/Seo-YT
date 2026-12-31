"""The channel's upload-ready description: approved text arranged, never written.

``build_description`` puts the lead, body, sources, hashtags and credits in the
order the channel uploads them. Both channel examples are the owner's own
descriptions and must come back exactly.
"""

from __future__ import annotations

import copy
import itertools
import re
import signal
import threading
import time

import pytest

from win_engine.analysis import channel_description
from win_engine.analysis.channel_description import MAX_DESCRIPTION_LENGTH, build_description
from win_engine.analysis.channel_profiles import KIND_OF_LOST, THERLA_BRO

QUOTE_PROFILE = {"description": {"lead": "quote", "hashtags": 3, "shorts_first": True, "sources_label": "Sources:"}}
OPENING_PROFILE = {"description": {"lead": "opening", "hashtags": 3, "shorts_first": True, "sources_label": "Sources:"}}

QUOTE = "Peace is not when they stop calling. It's when your heart stops running."
VIEWER_LINE = "For anyone who still jumps when a certain name lights up the phone."
QUOTE_CREDITS = (
    'Piano: "Salamander Grand Piano V3" by Alexander Holm, CC BY 3.0 (https://creativecommons.org/licenses/by/3.0/).\n'
    "Voice made with Pocket TTS by Kyutai, CC BY 4.0 (https://creativecommons.org/licenses/by/4.0/), "
    "voice from the VCTK Corpus (University of Edinburgh), CC BY 4.0."
)
OPENING = (
    "This baby can't swim. And its mom just left it in the open sea.\n"
    "She has to. This is how she keeps it from floating away."
)
FACTS = (
    "Sea otters have no fat to keep warm, so a mother must eat about a quarter of her body weight every day. "
    "She wraps the pup in kelp before she dives. The pup's fur holds so much air that it cannot sink."
)
SOURCES = "Oregon Zoo (https://www.oregonzoo.org/animals/sea-otter), NOAA (https://www.fisheries.noaa.gov/)"
SCIENCE_CREDITS = (
    "Voice made with Pocket TTS by Kyutai, CC BY 4.0 (https://creativecommons.org/licenses/by/4.0/). "
    "Music and sound effects: composed and synthesised for this film."
)


def test_emotional_channel_example_is_reproduced_exactly():
    result = build_description(
        f"{QUOTE}\n\n#healing #movingon #shorts", hashtags=["#healing", "#movingon", "#shorts"], profile=QUOTE_PROFILE,
        exact_quote=QUOTE, viewer_line=VIEWER_LINE, credits=QUOTE_CREDITS,
    )

    assert result["description"] == (
        "Peace is not when they stop calling. It's when your heart stops running.\n"
        "\n"
        "For anyone who still jumps when a certain name lights up the phone.\n"
        "\n"
        "#shorts #healing #movingon\n"
        "\n"
        f"{QUOTE_CREDITS}"
    )
    assert result["hashtags"] == ["#shorts", "#healing", "#movingon"]
    assert result["notes"] == []


def test_science_channel_example_is_reproduced_exactly():
    result = build_description(
        OPENING, hashtags=["#seaotter", "#animals", "#ocean"], profile=OPENING_PROFILE,
        facts=FACTS, sources=SOURCES, credits=SCIENCE_CREDITS,
    )

    assert result["description"] == (
        "This baby can't swim. And its mom just left it in the open sea.\n"
        "She has to. This is how she keeps it from floating away.\n"
        "\n"
        f"{FACTS}\n"
        "\n"
        f"Sources: {SOURCES}\n"
        "\n"
        "#shorts #seaotter #animals\n"
        "\n"
        f"{SCIENCE_CREDITS}"
    )
    assert result["notes"] == []


def test_missing_profile_keys_use_the_defaults():
    expected = build_description(OPENING, hashtags=["a", "b", "c"], profile=OPENING_PROFILE, sources=SOURCES)

    for profile in ({}, {"description": {}}, {"description": None}):
        assert build_description(OPENING, hashtags=["a", "b", "c"], profile=profile, sources=SOURCES) == expected
    assert expected["hashtags"] == ["#shorts", "#a", "#b"]
    assert f"\n\nSources: {SOURCES}\n\n" in expected["description"]


def test_quote_lead_without_a_quote_falls_back_to_the_opening():
    result = build_description(OPENING, hashtags=["#a", "#b"], profile=QUOTE_PROFILE, facts=FACTS)

    assert result["description"] == f"{OPENING}\n\n{FACTS}\n\n#shorts #a #b"
    assert any("exact quote" in note for note in result["notes"])


def test_empty_description_opens_with_two_script_sentences():
    script = "Dr. Ada left it\nin the open sea. She has to! Then she dives for food."
    result = build_description("", hashtags=["#a", "#b"], profile=OPENING_PROFILE, script=script)

    assert result["description"] == "Dr. Ada left it in the open sea. She has to!\n\n#shorts #a #b"


@pytest.mark.parametrize("repeat", [
    QUOTE,
    "“PEACE is not when they stop calling; it’s when your heart stops running!”",
    "Peace is not when they stop calling.\nIt's when your heart stops running.",
    "It's when your heart stops running...",
])
def test_sentences_repeating_the_lead_leave_the_body(repeat):
    result = build_description(
        f"{repeat} Some names stay loud for years.\n\n{QUOTE}", hashtags=["#a", "#b"], profile=QUOTE_PROFILE,
        exact_quote=QUOTE,
    )

    assert result["description"] == f"{QUOTE}\n\nSome names stay loud for years.\n\n#shorts #a #b"


def test_opening_repeated_later_in_the_description_is_removed():
    result = build_description(
        "She has to leave it.\n\nShe has to leave it! Kelp holds the pup.", hashtags=["#a", "#b"], profile=OPENING_PROFILE,
    )

    assert result["description"] == "She has to leave it.\n\nKelp holds the pup.\n\n#shorts #a #b"


def test_viewer_line_already_present_is_not_added_again():
    result = build_description(
        f"{QUOTE}\n\n{VIEWER_LINE.upper()}", hashtags=["#a", "#b"], profile=QUOTE_PROFILE, exact_quote=QUOTE,
        viewer_line=VIEWER_LINE,
    )

    assert result["description"] == f"{QUOTE}\n\n{VIEWER_LINE.upper()}\n\n#shorts #a #b"


def test_description_hashtags_move_to_the_hashtag_line():
    result = build_description(
        "This baby can't swim. #otters\n#otters #SeaOtters #shorts\n\nWatch #otters sleep. It is the #1 trick. #animals",
        hashtags=["#otters"], profile=OPENING_PROFILE,
    )

    assert result["description"] == (
        "This baby can't swim.\n\nWatch otters sleep. It is the #1 trick.\n\n#shorts #otters #SeaOtters"
    )
    assert result["notes"] == []


def test_comma_separated_description_hashtags_leave_no_commas_behind():
    result = build_description("Pups hold hands #otters, #sleep\n#kelp, #sea", hashtags=[], profile={})

    assert result["description"] == "Pups hold hands\n\n#shorts #otters #sleep"


def test_link_fragment_is_not_read_as_a_hashtag():
    text = "Read more at https://example.org/otters#sleep today."

    assert build_description(text, hashtags=["a", "b"], profile={})["description"].startswith(f"{text}\n\n")


def test_shorts_is_first_and_never_doubled():
    result = build_description(
        "One line.", hashtags=["#Healing", "#SHORTS", "healing", "moving on!", "#shorts", "#later"], profile=QUOTE_PROFILE,
    )

    assert result["hashtags"] == ["#shorts", "#Healing", "#movingon"]
    assert result["description"].endswith("\n\n#shorts #Healing #movingon")
    assert result["description"].count("#shorts") == 1


def test_shorts_is_left_out_when_the_profile_does_not_lead_with_it():
    profile = {"description": {"hashtags": 2, "shorts_first": False}}

    assert build_description("One.", hashtags=["#shorts", "#a", "#b", "#c"], profile=profile)["hashtags"] == ["#a", "#b"]


def test_tamil_hashtag_keeps_its_vowel_signs():
    assert build_description("One.", hashtags=["#தமிழ்", "#a"], profile={})["hashtags"] == ["#shorts", "#தமிழ்", "#a"]


def test_fewer_hashtags_than_wanted_adds_a_note():
    result = build_description("One line.", hashtags=["#healing", "#!!"], profile=QUOTE_PROFILE, exact_quote="One line.")

    assert result["hashtags"] == ["#shorts", "#healing"]
    assert result["description"] == "One line.\n\n#shorts #healing"
    assert result["notes"] == ["Only 2 of the 3 hashtags this channel uses were available."]


def test_angle_brackets_extra_blank_lines_and_trailing_spaces_are_removed():
    result = build_description(
        "A <b>small</b> pup.  \r\n\r\n \r\n\r\nIt floats.", hashtags=["<a>", "b"], profile=OPENING_PROFILE,
        viewer_line="For <you>.", facts="Fact one. \n\n\n\nFact two.", sources="<https://noaa.gov>\n", credits="Me <me>  ",
    )

    assert result["description"] == (
        "A bsmall/b pup.\n\nIt floats.\n\nFor you.\n\nFact one.\n\nFact two.\n\nSources: https://noaa.gov\n\n"
        "#shorts #a #b\n\nMe me"
    )


def test_long_body_is_cut_at_a_sentence_and_nothing_else_is_touched():
    facts = " ".join(f"Fact number {number} is about 3.5 metres long." for number in range(400))
    result = build_description(
        OPENING, hashtags=["#a", "#b"], profile=OPENING_PROFILE, facts=facts, sources=SOURCES, credits=QUOTE_CREDITS,
    )
    text = result["description"]
    ending = f"\n\nSources: {SOURCES}\n\n#shorts #a #b\n\n{QUOTE_CREDITS}"
    body = text.removeprefix(f"{OPENING}\n\n").removesuffix(ending)

    assert text.startswith(f"{OPENING}\n\n") and text.endswith(ending)
    assert MAX_DESCRIPTION_LENGTH - 60 < len(text) <= MAX_DESCRIPTION_LENGTH == 4900
    assert facts.startswith(body) and body.endswith("metres long.")
    assert any("shortened" in note for note in result["notes"])


def test_body_that_is_one_endless_sentence_is_left_out():
    result = build_description("Lead.", hashtags=["#a", "#b"], profile={}, facts="word " * 1200)

    assert result["description"] == "Lead.\n\n#shorts #a #b"
    assert any("shortened" in note for note in result["notes"])


def test_nothing_given_returns_an_empty_description_with_a_note():
    for values in ({"hashtags": [], "profile": {}}, {"hashtags": None, "profile": None}):
        result = build_description("", **values)

        assert result["description"] == ""
        assert result["hashtags"] == []
        assert result["notes"]


def test_multi_line_credits_are_kept_verbatim():
    credits = "Piano: A. Holm, CC BY 3.0.\nVoice: Kyutai #1, CC BY 4.0.\n\nSound: made for this film."

    assert build_description("One.", hashtags=["#a", "#b"], profile={}, credits=credits)["description"] == (
        f"One.\n\n#shorts #a #b\n\n{credits}"
    )


def test_same_input_gives_the_same_result_and_is_not_changed():
    hashtags, profile = ["#B", "#a"], copy.deepcopy(QUOTE_PROFILE)
    first = build_description(OPENING, hashtags=hashtags, profile=profile, exact_quote=QUOTE)

    assert build_description(OPENING, hashtags=hashtags, profile=profile, exact_quote=QUOTE) == first
    assert hashtags == ["#B", "#a"] and profile == QUOTE_PROFILE


@pytest.mark.parametrize("emoji", ["🍽️ ", "🦦", "👩🏽‍🚀 🇮🇳 ", "1️⃣ ", "❤️\n\n"])
@pytest.mark.parametrize("profile", [OPENING_PROFILE, QUOTE_PROFILE, {}])
def test_stray_emoji_at_the_start_of_the_lead_is_removed(emoji, profile):
    text = "This baby can't swim 🌊. How does the pup stay safe?\n\n🦦 Kelp holds it."
    expected = f"{text}\n\n#shorts #a #b"

    assert build_description(f"{emoji}{text}", hashtags=["a", "b"], profile=profile)["description"] == expected


def test_stray_emoji_before_a_quote_or_a_script_opening_is_removed():
    quoted = build_description(f"🕊️ {QUOTE}", hashtags=["a", "b"], profile=QUOTE_PROFILE, exact_quote=f"🕊️ {QUOTE}")
    scripted = build_description("", hashtags=["a", "b"], profile={}, script="🐸 This frog is frozen. It is alive.")

    assert quoted["description"] == f"{QUOTE}\n\n#shorts #a #b"
    assert scripted["description"] == "This frog is frozen. It is alive.\n\n#shorts #a #b"


@pytest.mark.parametrize("opening", ["3 hearts beat in an octopus.", "“Stay,” it says.", "தமிழ் ஒரு மொழி.", "© 2026 Therla Bro."])
def test_lead_without_an_emoji_keeps_its_first_character(opening):
    assert build_description(opening, hashtags=["a", "b"], profile={})["description"].startswith(f"{opening}\n\n")


def test_standing_hashtags_fill_only_the_empty_places():
    profile = {"description": {"hashtags": 3, "standing_hashtags": ["#SeaOtter", "#Shorts", "#Animals", "#science"]}}

    def tags(description, hashtags):
        result = build_description(description, hashtags=hashtags, profile=profile)
        assert result["notes"] == []
        assert result["description"].endswith("\n\n" + " ".join(result["hashtags"]))
        return result["hashtags"]

    assert tags("One.", ["#seaotter", "#shorts"]) == ["#shorts", "#seaotter", "#Animals"]
    assert tags("One. #kelp", ["#seaotter"]) == ["#shorts", "#seaotter", "#kelp"]
    assert tags("One.", ["#a", "#b", "#c"]) == ["#shorts", "#a", "#b"]
    assert tags("One.", []) == ["#shorts", "#SeaOtter", "#Animals"]


def test_too_few_standing_hashtags_still_adds_the_note():
    profile = {"description": {"hashtags": 4, "standing_hashtags": ["#animals"]}}
    result = build_description("One.", hashtags=["#a"], profile=profile)

    assert result["hashtags"] == ["#shorts", "#a", "#animals"]
    assert result["notes"] == ["Only 3 of the 4 hashtags this channel uses were available."]


def test_nothing_given_stays_empty_with_standing_hashtags():
    profile = {"description": {"standing_hashtags": ["#animals", "#science"]}}

    assert build_description("", hashtags=[], profile=profile)["description"] == ""


def test_hashtag_capitals_are_kept_and_duplicates_ignore_case():
    result = build_description(
        "One. #WOODFROG", hashtags=["#WoodFrog", "#woodfrog", "#Shorts", "#iNature"], profile={},
    )

    assert result["hashtags"] == ["#shorts", "#WoodFrog", "#iNature"]
    assert result["description"] == "One.\n\n#shorts #WoodFrog #iNature"


def test_made_up_hashtag_is_left_out_before_the_standing_ones_fill_in():
    profile = {"description": {"hashtags": 3, "standing_hashtags": ["#animals", "#science"]}}
    result = build_description("One.", hashtags=["#AnimalParentingFacts", "#shorts"], profile=profile)

    assert result["hashtags"] == ["#shorts", "#animals", "#science"]
    assert result["description"] == "One.\n\n#shorts #animals #science"
    assert result["notes"] == ["Left out a made-up hashtag: #AnimalParentingFacts."]


def test_made_up_hashtags_are_left_out_wherever_they_came_from():
    result = build_description(
        "One.\n#SeaOttersSleep #octopus #frozenwoodfrog",
        hashtags=["#FrozenWoodFrog", "#abcdefghijklmnopqrs", "#abcdefghijklmnopqr", "#SeaOttersSleep"], profile={},
    )

    assert result["hashtags"] == ["#shorts", "#abcdefghijklmnopqr", "#octopus"]
    assert result["notes"] == [
        "Left out a made-up hashtag: #FrozenWoodFrog.",
        "Left out a made-up hashtag: #abcdefghijklmnopqrs.",
        "Left out a made-up hashtag: #SeaOttersSleep.",
    ]


def test_two_word_and_all_capital_hashtags_are_kept():
    result = build_description("One.", hashtags=["#SHORTS", "#SeaOtter", "#NASA"], profile={})

    assert result["hashtags"] == ["#shorts", "#SeaOtter", "#NASA"]
    assert result["notes"] == []


OCTOPUS_LEAD = (
    "This mother will never eat again. A giant Pacific octopus lays tens of thousands of eggs, each the size of a "
    "grain of rice, and hangs them from the roof of her den. Wonder how many survive?"
)
OCTOPUS_FACTS = (
    "A giant Pacific octopus lays tens of thousands of eggs, each about the size of a grain of rice, and hangs them "
    "from the roof of her den. She blocks the entrance with rocks."
)


def test_lead_sentence_the_facts_nearly_repeat_is_removed():
    result = build_description(OCTOPUS_LEAD, hashtags=["#a", "#b"], profile=OPENING_PROFILE, facts=OCTOPUS_FACTS)

    assert result["description"] == (
        f"This mother will never eat again. Wonder how many survive?\n\n{OCTOPUS_FACTS}\n\n#shorts #a #b"
    )


def test_lead_words_spread_over_several_facts_are_not_a_repeat():
    lead = "The octopus blocks the den with rocks and eggs."
    facts = "The octopus lays eggs. She guards the den. Nothing passes the rocks."
    result = build_description(lead, hashtags=["#a", "#b"], profile=OPENING_PROFILE, facts=facts)

    assert result["description"] == f"{lead}\n\n{facts}\n\n#shorts #a #b"


def test_lead_keeps_its_first_sentence_when_the_facts_say_all_of_it():
    result = build_description(
        "She blocks the entrance with rocks! She blocks the entrance.", hashtags=["#a", "#b"], profile=OPENING_PROFILE,
        facts=OCTOPUS_FACTS,
    )

    assert result["description"] == f"She blocks the entrance with rocks!\n\n{OCTOPUS_FACTS}\n\n#shorts #a #b"


def test_quote_lead_is_never_cut_by_the_facts():
    result = build_description("", hashtags=["#a", "#b"], profile=QUOTE_PROFILE, exact_quote=QUOTE, facts=QUOTE)

    assert result["description"] == f"{QUOTE}\n\n{QUOTE}\n\n#shorts #a #b"


NEW_YEAR_LINE = "For anyone who checked their phone this morning for one name."


def test_hashtags_ending_the_viewer_line_come_first():
    result = build_description(
        QUOTE, hashtags=["#quotes", "#friendship", "#shorts"], profile=QUOTE_PROFILE, exact_quote=QUOTE,
        viewer_line=f"{NEW_YEAR_LINE} #newyear #mother",
    )

    assert result["description"] == f"{QUOTE}\n\n{NEW_YEAR_LINE}\n\n#shorts #newyear #mother"
    assert result["hashtags"] == ["#shorts", "#newyear", "#mother"]
    assert result["notes"] == ["Your own hashtags come right after #shorts."]


def test_app_hashtags_fill_the_places_the_creator_leaves():
    def tags(viewer_line, profile=QUOTE_PROFILE):
        return build_description(
            "One.", hashtags=["#quotes", "#NewYear", "#friendship", "#shorts"], profile=profile, viewer_line=viewer_line,
        )["hashtags"]

    assert tags(f"{NEW_YEAR_LINE} #newyear") == ["#shorts", "#newyear", "#quotes"]
    assert tags(f"{NEW_YEAR_LINE}\n#Shorts, #newyear") == ["#shorts", "#newyear", "#quotes"]
    assert tags("#mother", {"description": {"shorts_first": False}}) == ["#mother", "#quotes", "#NewYear"]


def test_creators_own_hashtag_is_never_called_made_up():
    result = build_description(
        "One.", hashtags=["#CallYourMother", "#BestNewYearQuotes"], profile={}, viewer_line="For sons. #CallYourMother",
    )

    assert result["hashtags"] == ["#shorts", "#CallYourMother"]
    assert result["notes"][:2] == [
        "Your own hashtag comes right after #shorts.", "Left out a made-up hashtag: #BestNewYearQuotes.",
    ]


@pytest.mark.parametrize("line", [
    "For every #mother who waits by the phone.", "For the one who is always my #1", "See https://example.org/#calls",
])
def test_viewer_line_that_does_not_end_with_a_hashtag_is_kept(line):
    result = build_description("One.", hashtags=["#a", "#b"], profile={}, viewer_line=line)

    assert result["description"] == f"One.\n\n{line}\n\n#shorts #a #b"
    assert result["notes"] == []


# --- the creator's own hashtags: where they stand, and which did not fit ---

NO_SHORTS_PROFILE = {"description": {"hashtags": 3, "shorts_first": False}}


def own_hashtags(viewer_line, profile=OPENING_PROFILE, hashtags=("#quotes", "#friendship")):
    result = build_description("One.", hashtags=list(hashtags), profile=profile, viewer_line=viewer_line)
    return result["hashtags"], result["notes"]


def test_a_third_own_hashtag_that_does_not_fit_is_named_with_the_reason():
    assert own_hashtags(f"{NEW_YEAR_LINE} #newyear #mother #calls") == (
        ["#shorts", "#newyear", "#mother"],
        ["Your own hashtags come right after #shorts.",
         "Left out your own hashtag #calls: this channel uses 3 hashtags and #shorts is always the first."],
    )
    assert own_hashtags(f"{NEW_YEAR_LINE} #newyear #mother #calls #sons #Home") == (
        ["#shorts", "#newyear", "#mother"],
        ["Your own hashtags come right after #shorts.",
         "Left out your own hashtags #calls, #sons and #Home: this channel uses 3 hashtags and #shorts is always the first."],
    )


def test_the_note_says_first_only_when_the_line_does_not_open_with_shorts():
    assert own_hashtags("#mother #sons #calls", NO_SHORTS_PROFILE) == (
        ["#mother", "#sons", "#calls"], ["Your own hashtags come first."],
    )
    assert own_hashtags("#mother #sons #calls #home", NO_SHORTS_PROFILE) == (
        ["#mother", "#sons", "#calls"],
        ["Your own hashtags come first.", "Left out your own hashtag #home: this channel uses 3 hashtags."],
    )
    assert own_hashtags("#mother", NO_SHORTS_PROFILE) == (
        ["#mother", "#quotes", "#friendship"], ["Your own hashtag comes first."],
    )


def test_one_own_hashtag_is_said_in_the_singular():
    assert own_hashtags(f"{NEW_YEAR_LINE} #newyear") == (
        ["#shorts", "#newyear", "#quotes"], ["Your own hashtag comes right after #shorts."],
    )


@pytest.mark.parametrize("line", [f"{NEW_YEAR_LINE} #shorts", f"{NEW_YEAR_LINE} #Shorts #SHORTS", NEW_YEAR_LINE])
def test_shorts_alone_is_not_called_the_creators_own(line):
    assert own_hashtags(line) == (["#shorts", "#quotes", "#friendship"], [])


def test_own_hashtags_that_all_stay_out_are_not_said_to_come_first():
    one_place = {"description": {"hashtags": 1}}
    assert own_hashtags("#mother #sons", one_place) == (
        ["#shorts"],
        ["Left out your own hashtags #mother and #sons: this channel uses 1 hashtag and #shorts is always the first."],
    )
    assert own_hashtags("#mother", {"description": {"hashtags": 0}}) == (
        [], ["Left out your own hashtag #mother: this channel uses 0 hashtags."],
    )


def test_an_own_hashtag_written_twice_is_counted_and_named_once():
    assert own_hashtags(f"{NEW_YEAR_LINE} #NewYear #newyear #mother #Mother #calls #CALLS") == (
        ["#shorts", "#NewYear", "#mother"],
        ["Your own hashtags come right after #shorts.",
         "Left out your own hashtag #calls: this channel uses 3 hashtags and #shorts is always the first."],
    )


def test_the_own_hashtag_notes_come_before_the_other_hashtag_notes():
    result = build_description(
        "One.", hashtags=["#BestNewYearQuotes"], profile={"description": {"hashtags": 5}},
        viewer_line="For sons. #CallYourMother #home",
    )
    assert result["hashtags"] == ["#shorts", "#CallYourMother", "#home"]
    assert result["notes"] == [
        "Your own hashtags come right after #shorts.",
        "Left out a made-up hashtag: #BestNewYearQuotes.",
        "Only 3 of the 5 hashtags this channel uses were available.",
    ]


# --- a long video carries no Shorts label, and only a quote gets the quote hashtags ---


def test_long_video_gets_no_shorts_from_any_source():
    result = build_description(
        "One line. #shorts #kelp", hashtags=["#Shorts", "#healing", "#youtubeshorts"], profile=OPENING_PROFILE,
        viewer_line="For you. #SHORTS #mother", short=False,
    )

    assert result["hashtags"] == ["#mother", "#healing", "#kelp"]
    assert result["description"] == "One line.\n\nFor you.\n\n#mother #healing #kelp"
    assert "shorts" not in result["description"].casefold()
    assert result["notes"] == ["Left out #SHORTS: this is a long video.", "Your own hashtag comes first."]


@pytest.mark.parametrize("profile", [{}, QUOTE_PROFILE, OPENING_PROFILE, NO_SHORTS_PROFILE, KIND_OF_LOST, THERLA_BRO])
def test_three_other_hashtags_fill_the_line_of_a_long_video(profile):
    result = build_description(
        "One.", hashtags=["#shorts", "#a", "#b", "#c", "#d"], profile=profile, exact_quote="One.", short=False,
    )

    assert result["hashtags"] == ["#a", "#b", "#c"]
    assert result["description"] == "One.\n\n#a #b #c"
    assert result["notes"] == []


def test_the_notes_of_a_long_video_do_not_speak_of_shorts_in_the_line():
    def long_video(viewer_line):
        result = build_description(
            "One.", hashtags=["#quotes", "#friendship"], profile=OPENING_PROFILE, viewer_line=viewer_line, short=False,
        )
        return result["hashtags"], result["notes"]

    assert long_video(f"{NEW_YEAR_LINE} #newyear") == (
        ["#newyear", "#quotes", "#friendship"], ["Your own hashtag comes first."],
    )
    assert long_video(f"{NEW_YEAR_LINE} #newyear #mother #calls #home") == (
        ["#newyear", "#mother", "#calls"],
        ["Your own hashtags come first.", "Left out your own hashtag #home: this channel uses 3 hashtags."],
    )
    assert long_video(f"{NEW_YEAR_LINE} #shorts") == (
        ["#quotes", "#friendship"],
        ["Left out #shorts: this is a long video.", "Only 2 of the 3 hashtags this channel uses were available."],
    )
    assert long_video(f"{NEW_YEAR_LINE} #Shorts #ytshorts #mother") == (
        ["#mother", "#quotes", "#friendship"],
        ["Left out #Shorts and #ytshorts: this is a long video.", "Your own hashtag comes first."],
    )


def test_a_short_keeps_every_hashtag_but_a_second_shorts():
    result = build_description("One.", hashtags=["#ytshorts", "#shorts", "#a"], profile={})

    assert result["hashtags"] == ["#shorts", "#ytshorts", "#a"]
    assert result["notes"] == []


def test_hashtags_that_only_begin_like_shorts_stay_on_a_long_video():
    result = build_description("One.", hashtags=["#shortfilm", "#shortstory", "#shortsleeves"], profile={}, short=False)

    assert result["hashtags"] == ["#shortfilm", "#shortstory", "#shortsleeves"]


@pytest.mark.parametrize("short, quote, expected, notes", [
    (True, True, ["#shorts", "#quotes", "#feelings"], []),
    (True, False, ["#shorts", "#feelings"], ["Only 2 of the 3 hashtags this channel uses were available."]),
    (False, True, ["#quotes", "#feelings"], ["Only 2 of the 3 hashtags this channel uses were available."]),
    (False, False, ["#feelings"], ["Only 1 of the 3 hashtags this channel uses were available."]),
])
def test_kind_of_lost_offers_quotes_only_to_a_quote(short, quote, expected, notes):
    result = build_description(QUOTE, hashtags=[], profile=KIND_OF_LOST, exact_quote=QUOTE, short=short, quote=quote)

    assert result["hashtags"] == expected
    assert result["description"] == f"{QUOTE}\n\n{' '.join(expected)}"
    assert result["notes"] == notes


def test_quote_hashtags_come_before_the_standing_ones_and_only_fill_empty_places():
    profile = {"description": {"standing_hashtags_quote": ["#quotes", "#deep"], "standing_hashtags": ["#feelings"]}}

    def tags(hashtags, **kind):
        return build_description("One.", hashtags=hashtags, profile=profile, **kind)["hashtags"]

    assert tags([], quote=True) == ["#shorts", "#quotes", "#deep"]
    assert tags([], quote=True, short=False) == ["#quotes", "#deep", "#feelings"]
    assert tags(["#a"], quote=True) == ["#shorts", "#a", "#quotes"]
    assert tags(["#a", "#b"], quote=True) == ["#shorts", "#a", "#b"]
    assert tags([]) == ["#shorts", "#feelings"]
    assert tags(["#quotes"]) == ["#shorts", "#quotes", "#feelings"]  # the app's own choice is not taken away


def test_therla_bro_gets_its_standing_hashtags_whatever_the_video_is():
    for quote in (True, False):
        result = build_description(OPENING, hashtags=[], profile=THERLA_BRO, quote=quote)
        assert result["hashtags"] == ["#shorts", "#animals", "#sciencefacts"]
    assert build_description(OPENING, hashtags=[], profile=THERLA_BRO, short=False)["hashtags"] == ["#animals", "#sciencefacts"]


# --- a story's ending is kept back ---

STORY_OPENING = "I stopped texting first. Nobody noticed for eleven days."
STORY = (
    f"{STORY_OPENING} My phone stayed quiet on the table. I told myself the silence was peace. "
    "Every evening I typed a message and deleted it. On the twelfth night the phone rang at midnight. "
    "It was his mother, calling from the hospital. She said Kabir had been asking for me all week."
)
STORY_PROFILE = {"description": {"lead": "opening", "hashtags": 3, "keep_ending_back": True}}
HARMLESS = "A film about the silence after you stop texting first."
TELLS = "Then his mother calls, and Kabir is waiting."
ONE_LEFT_OUT = "Left out 1 sentence that tells how the film ends."
TWO_LEFT_OUT = "Left out 2 sentences that tell how the film ends."


def story(description, profile=STORY_PROFILE, script=STORY, **more):
    result = build_description(description, hashtags=["#a", "#b"], profile=profile, script=script, **more)
    assert result["hashtags"] == ["#shorts", "#a", "#b"]
    assert result["description"].endswith("\n\n#shorts #a #b")
    return result["description"].removesuffix("\n\n#shorts #a #b"), result["notes"]


def test_the_sentence_that_names_the_people_of_the_ending_is_left_out():
    assert story(f"{HARMLESS} {TELLS}") == (HARMLESS, [ONE_LEFT_OUT])
    assert story(f"{TELLS} {HARMLESS}") == (HARMLESS, [ONE_LEFT_OUT])
    assert story(f"{HARMLESS}\n\n{TELLS}") == (HARMLESS, [ONE_LEFT_OUT])


def test_kind_of_lost_keeps_the_ending_of_a_story_back():
    assert KIND_OF_LOST["description"]["keep_ending_back"] is True
    assert story(f"{HARMLESS} {TELLS}", KIND_OF_LOST) == (
        HARMLESS, ["No exact quote was given, so the description starts with its opening line.", ONE_LEFT_OUT],
    )
    assert story(f"{HARMLESS} {TELLS}", KIND_OF_LOST, exact_quote=QUOTE) == (f"{QUOTE}\n\n{HARMLESS}", [ONE_LEFT_OUT])


def test_two_sentences_left_out_are_counted_in_one_note():
    assert story(f"{TELLS} {HARMLESS} Kabir never stopped asking.") == (HARMLESS, [TWO_LEFT_OUT])


@pytest.mark.parametrize("sentence", [
    "Then Kabir comes back.",
    "Kabir's call changes everything.",
    "KABIR IS BACK.",
    "It was his mother all along.",
    "A mother's call changes the night.",
    "The hospital is calling.",
    "A week of asking, and no answer.",
    "She said Kabir had been asking for me all week!",
    "“It was his mother, calling from the hospital.”",
])
def test_each_way_of_telling_the_ending_is_left_out(sentence):
    assert story(f"{HARMLESS} {sentence}") == (HARMLESS, [ONE_LEFT_OUT])


@pytest.mark.parametrize("sentence", [
    "Eleven days of silence, and the phone stayed quiet.",  # only words of the earlier part
    "The phone rang at midnight.",
    "Would you have texted first?",  # words the film never uses
    "A whole week of silence.",  # one word of the ending is not enough
    "Watch until the last second.",
])
def test_a_sentence_that_does_not_tell_the_ending_is_kept(sentence):
    assert story(f"{HARMLESS} {sentence}") == (f"{HARMLESS} {sentence}", [])


def test_nothing_is_left_out_of_a_quote():
    assert story(f"{HARMLESS} {TELLS}", quote=True) == (f"{HARMLESS} {TELLS}", [])
    assert story(f"{HARMLESS} {TELLS}", KIND_OF_LOST, exact_quote=QUOTE, quote=True) == (
        f"{QUOTE}\n\n{HARMLESS} {TELLS}", [],
    )


@pytest.mark.parametrize("profile", [{}, OPENING_PROFILE, QUOTE_PROFILE, {"description": {"keep_ending_back": False}}, THERLA_BRO])
def test_nothing_is_left_out_for_a_channel_that_does_not_ask_for_it(profile):
    text, notes = story(f"{HARMLESS} {TELLS}", profile)

    assert text == f"{HARMLESS} {TELLS}"
    assert ONE_LEFT_OUT not in notes


def test_therla_bro_does_not_keep_an_ending_back():
    assert "keep_ending_back" not in THERLA_BRO["description"]
    assert story(f"{HARMLESS} {TELLS}", THERLA_BRO) == (f"{HARMLESS} {TELLS}", [])


def test_a_script_too_short_to_have_an_ending_leaves_everything_in():
    three = "I stopped texting first. It was his mother, calling from the hospital. She said Kabir had been asking."
    five = f"{STORY_OPENING} My phone stayed quiet. It was his mother, calling. She said Kabir had been asking."
    six = f"{five} Then I went to them."

    for script in ("", three, five):
        assert story(f"{HARMLESS} {TELLS}", script=script) == (f"{HARMLESS} {TELLS}", [])
    # With six sentences the last two are the ending, and they name Kabir.
    assert story(f"{HARMLESS} {TELLS}", script=six) == (HARMLESS, [ONE_LEFT_OUT])


def test_the_ending_is_the_last_quarter_of_the_sentences():
    # Twelve sentences: the last three are the ending, the ninth is not.
    script = " ".join(
        [f"Day {number} passed without a word." for number in range(1, 9)]
        + ["A stranger knocked.", "Rain fell on the roof.", "The door opened slowly.", "Meera stood outside, smiling."]
    )

    assert story(f"{HARMLESS} A stranger knocked.", script=script) == (f"{HARMLESS} A stranger knocked.", [])
    assert story(f"{HARMLESS} Rain fell on the roof.", script=script) == (HARMLESS, [ONE_LEFT_OUT])
    assert story(f"{HARMLESS} Then she sees Meera.", script=script) == (HARMLESS, [ONE_LEFT_OUT])


def test_the_creators_own_lines_are_never_left_out():
    facts = "His mother called on the twelfth night. Kabir had asked for her all week."
    viewer_line = "For Kabir, and for his mother."

    result = build_description(
        f"{HARMLESS} {TELLS}", hashtags=["#a", "#b"], profile=STORY_PROFILE, script=STORY, facts=facts,
        viewer_line=viewer_line, sources="Kabir", credits="Voice: Kabir's mother.",
    )
    assert result["description"] == (
        f"{HARMLESS}\n\n{viewer_line}\n\n{facts}\n\nSources: Kabir\n\n#shorts #a #b\n\nVoice: Kabir's mother."
    )
    assert result["notes"] == [ONE_LEFT_OUT]

    result = build_description(TELLS, hashtags=["#a", "#b"], profile=STORY_PROFILE, script=STORY, credits="Voice: Kabir's mother.")
    assert result["description"] == f"{STORY_OPENING}\n\n#shorts #a #b\n\nVoice: Kabir's mother."


def test_a_creators_line_the_writer_says_again_is_not_counted_as_left_out():
    viewer_line = "For Kabir, and for his mother."
    last_line = "She said Kabir had been asking for me all week."

    assert story(f"{HARMLESS}\n\n{viewer_line}", viewer_line=viewer_line) == (f"{HARMLESS}\n\n{viewer_line}", [])
    assert story(f"{HARMLESS}\n\n{TELLS}", facts=TELLS) == (f"{HARMLESS}\n\n{TELLS}", [])
    # The creator chose the film's last line as the quote: it opens the description, and the writer's copy goes without a word.
    assert story(f"{last_line}\n\n{HARMLESS}", KIND_OF_LOST, exact_quote=last_line) == (f"{last_line}\n\n{HARMLESS}", [])


def test_when_everything_the_writer_wrote_tells_the_ending_the_rest_is_still_arranged():
    assert story(TELLS) == (STORY_OPENING, [ONE_LEFT_OUT])
    assert story(f"{TELLS}\n\nKabir never stopped asking.", viewer_line=VIEWER_LINE) == (
        f"{STORY_OPENING}\n\n{VIEWER_LINE}", [TWO_LEFT_OUT],
    )
    assert story(TELLS, KIND_OF_LOST, exact_quote=QUOTE, viewer_line=VIEWER_LINE) == (
        f"{QUOTE}\n\n{VIEWER_LINE}", [ONE_LEFT_OUT],
    )


def test_lines_and_paragraphs_stay_where_they_were():
    text, notes = story(f"{HARMLESS}\nWould you text first? {TELLS}\n\n{TELLS}\n\n🤍 Watch until the last second.")

    assert text == f"{HARMLESS}\nWould you text first?\n\n🤍 Watch until the last second."
    assert notes == [TWO_LEFT_OUT]
    assert story(f"🤍 {TELLS}\n\n🤍 {HARMLESS}") == (HARMLESS, [ONE_LEFT_OUT])


def test_a_name_the_story_used_earlier_is_not_a_name_of_the_ending():
    script = STORY.replace("Nobody noticed", "Kabir never noticed")

    assert story(f"{HARMLESS} Kabir never noticed.", script=script) == (f"{HARMLESS} Kabir never noticed.", [])
    assert story(f"{HARMLESS} Then his mother calls.", script=script) == (HARMLESS, [ONE_LEFT_OUT])


def test_a_line_said_early_and_again_at_the_end_is_not_the_ending():
    script = (
        f"{STORY_OPENING} My phone stayed quiet on the table. I told myself the silence was peace. "
        "Every evening I typed a message and deleted it. On the twelfth night the phone rang at midnight. "
        "I typed a message that night. I stopped texting first."
    )

    assert story("I stopped texting first. Would you?", script=script) == ("I stopped texting first. Would you?", [])
    # A sentence of the ending made of earlier words is still the ending when it is said again whole.
    assert story(f"{HARMLESS} I typed a message that night.", script=script) == (HARMLESS, [ONE_LEFT_OUT])
    assert story(f"{HARMLESS} A message typed at night.", script=script) == (f"{HARMLESS} A message typed at night.", [])


def test_a_name_first_heard_as_the_first_word_of_a_speech_is_still_a_name():
    script = STORY.replace("She said Kabir had been asking for me all week.", '"Kabir?" I whispered into the phone.')

    assert story(f"{HARMLESS} She finally hears from Kabir.", script=script) == (HARMLESS, [ONE_LEFT_OUT])
    assert story(f"{HARMLESS} She finally hears from him.", script=script) == (f"{HARMLESS} She finally hears from him.", [])


def test_a_short_name_is_a_name():
    script = STORY.replace("Kabir", "Raj")

    assert story(f"{HARMLESS} Then Raj calls.", script=script) == (HARMLESS, [ONE_LEFT_OUT])


def test_words_are_read_with_what_their_capital_says():
    assert channel_description._marked_words('He said, "Come home, Kabir." Dr. Rao’s friends waited — Then NOTHING.') == [
        ("he", "start"), ("said", ""), ("come", "start"), ("home", ""), ("kabir", "inside"), ("dr", "start"),
        ("rao", "inside"), ("friend", ""), ("waited", ""), ("then", "start"), ("nothing", ""),
    ]
    assert channel_description._marked_words("don't stop, Mary-Jane") == [
        ("dont", ""), ("stop", ""), ("mary", "inside"), ("jane", "inside"),
    ]


def test_the_same_story_gives_the_same_description_and_nothing_given_is_changed():
    profile, description = copy.deepcopy(KIND_OF_LOST), f"{HARMLESS} {TELLS}"
    first = build_description(description, hashtags=["#a"], profile=profile, script=STORY, short=False)

    assert build_description(description, hashtags=["#a"], profile=profile, script=STORY, short=False) == first
    assert first == {
        "description": f"{HARMLESS}\n\n#a #feelings",
        "hashtags": ["#a", "#feelings"],
        "notes": [
            "No exact quote was given, so the description starts with its opening line.",
            ONE_LEFT_OUT,
            "Only 2 of the 3 hashtags this channel uses were available.",
        ],
    }
    assert profile == KIND_OF_LOST


# --- time: a script, a description or a creator's line can be thousands of characters of anything ---

LONGEST_SCRIPT = 12_000
TIME_LIMIT = 2.0  # seconds; every call below takes a few hundredths
STOP_AFTER = 60


class TooSlow(BaseException):
    """Not an Exception, so code that catches a failed step cannot catch this and carry on."""


def timed(call, *args, limit=TIME_LIMIT, **kwargs):
    """What the call answers, once it is known to have taken less than ``limit`` seconds.

    The old hashtag pattern needed twice the time for every joined hashtag, so 2,000 of them never
    come back. Where the system has an alarm, such a call is stopped after a minute and the test
    fails; a test that only measured the time would wait for ever.
    """

    def stop(*_):
        signal.setitimer(signal.ITIMER_REAL, 1)  # again, in case the first one was swallowed
        raise TooSlow

    alarm = getattr(signal, "SIGALRM", None)
    if threading.current_thread() is not threading.main_thread():
        alarm = None
    if alarm is not None:
        previous = signal.signal(alarm, stop)
        signal.setitimer(signal.ITIMER_REAL, STOP_AFTER)
    started = time.perf_counter()
    try:
        result = call(*args, **kwargs)
    except TooSlow:
        pytest.fail(f"still running after {STOP_AFTER} seconds")
    finally:
        if alarm is not None:
            signal.setitimer(signal.ITIMER_REAL, 0)
            signal.signal(alarm, previous)
    took = time.perf_counter() - started
    assert took < limit, f"took {took:.2f} seconds"
    return result


JOINED = "#a" * 2000  # 24 joined hashtags took the old pattern 2.4 seconds, and each one more doubled it


def test_two_thousand_joined_hashtags_are_taken_out_at_once():
    assert timed(channel_description._take_hashtags, f"{JOINED} word #tag") == (
        " ".join(["a"] * 2000) + " word", ["#a", "#tag"],
    )
    assert timed(channel_description._take_hashtags, f"word {JOINED} and #tag") == (
        "word " + " ".join(["a"] * 2000) + " and", ["#a", "#tag"],
    )


def test_joined_hashtags_between_commas_and_spaces_are_taken_out_at_once():
    text, tags = timed(channel_description._take_hashtags, "#a#b, #c ,#d;#e | " * 400 + "word #tag")
    assert text == "a b, c ,d;e | " * 400 + "word"
    assert tags == ["#a", "#b", "#c", "#d", "#e", "#tag"]
    # As the old pattern answered while the text was short enough for it.
    assert channel_description._take_hashtags("#a#b, #c ,#d;#e | " * 2 + "word #tag") == (
        "a b, c ,d;e | a b, c ,d;e | word", ["#a", "#b", "#c", "#d", "#e", "#tag"],
    )


HASHTAG_HEAVY = {
    "joined": f"{JOINED} word #tag",
    "joined after a word": f"word {JOINED} and #tag",
    "joined, with commas and spaces": "#a#b, #c ,#d;#e | " * 650 + "word #tag",
    "one after every word": "word #a " * 1500,
    "a list with commas": "#a, " * 3000 + "word",
    "in brackets": "(#a" * 4000,
    "then no-break spaces": "#tag x" + "\xa0" * LONGEST_SCRIPT + "x",
    "then commas": "#tag" + " ," * 6000 + "x",
    "ranks": "#1 #2 " * 2000,
    "only the sign": "#" * LONGEST_SCRIPT,
}
OTHER_HEAVY = {
    "marks without a space": "!?" * 6000,
    "marks and closing quotes": '?" ' * 4000,
    "dandas": "। " * 6000,
    "ellipses": "…" * LONGEST_SCRIPT,
    "full stops": "." * LONGEST_SCRIPT,
    "one long word": "a" * LONGEST_SCRIPT,
    "spaces inside": "a" + " " * LONGEST_SCRIPT + "b",
    "tabs": "a\t" * 6000,
    "short sentences": "Ab cd. " * 1700,
    "abbreviations": "Dr. " * 3000,
    "short lines": "ab\n" * 4000,
    "line breaks": "\n" * LONGEST_SCRIPT,
    "emoji": "😀" * LONGEST_SCRIPT,
    "emoji and a word": "😀" * (LONGEST_SCRIPT - 1) + "a",
    "one letter sentences": "a. " * 4000,
}
HEAVY = {**HASHTAG_HEAVY, **OTHER_HEAVY}


@pytest.mark.parametrize("text", HEAVY.values(), ids=HEAVY.keys())
@pytest.mark.parametrize("profile", [QUOTE_PROFILE, OPENING_PROFILE, STORY_PROFILE], ids=["quote", "opening", "story"])
def test_a_long_text_of_anything_is_arranged_in_time(text, profile):
    as_description = timed(build_description, text, hashtags=[], profile=profile)
    as_script = timed(build_description, "", hashtags=[], profile=profile, script=text)
    everywhere = timed(
        build_description, text, hashtags=[text[:200]], profile=profile, exact_quote=text, script=text,
        viewer_line=text, facts=text, sources=text, credits=text,
    )
    for result in (as_description, as_script, everywhere):
        assert set(result) == {"description", "hashtags", "notes"}
        assert result["hashtags"][:1] in ([], ["#shorts"])  # none when there was no text to arrange


@pytest.mark.parametrize("line, expected", [
    ("For you " + "#a " * 4000, ("For you", ["#a"])),
    ("#a " * 4000 + "x", ("#a " * 3999 + "#a x", [])),
    ("For you " + "#a#b, #c ,#d;#e | " * 650, ("For you", ["#a", "#b", "#c", "#d", "#e"])),
    ("For you #" + "1" * LONGEST_SCRIPT, ("For you #" + "1" * LONGEST_SCRIPT, [])),
    ("For you " + "#1" * 6000, ("For you " + "#1" * 6000, [])),
])
def test_the_hashtags_a_long_line_ends_with_are_found_in_time(line, expected):
    assert timed(channel_description._take_ending_hashtags, line) == expected


@pytest.mark.parametrize("name", [
    "_sentence_ends", "_sentences", "_one_line", "_clean", "_take_hashtags", "_key", "_marked_words", "_story_sentences",
])
@pytest.mark.parametrize("text", HEAVY.values(), ids=HEAVY.keys())
def test_each_reader_of_a_long_text_is_fast(name, text):
    timed(getattr(channel_description, name), text, limit=1.0)


def test_many_repeated_lines_are_dropped_in_time():
    assert timed(channel_description._without_repeats, "ab\n" * 2400, ("ab", "")) == ""
    assert timed(channel_description._without_near_repeats, "Ab cd. " * 700, "Ab cd. " * 200) == "Ab cd."


LONGEST_STORY = 20_000
LONGEST_WRITTEN = 5_000


def _sentences_up_to(length, make):
    sentences, size = [], 0
    for number in itertools.count():
        sentence = make(number)
        if size + len(sentence) + 1 > length:
            return " ".join(sentences)
        sentences.append(sentence)
        size += len(sentence) + 1


@pytest.mark.parametrize("make_script, make_written, told", [
    (lambda n: f"Walker{n} crossed bridge number{n} before dawn.", lambda n: f"Walker{n * 3} met number{n * 3} at dusk.", True),
    (lambda n: f"Word{n} word{n + 1}.", lambda n: f"Word{n * 4} word{n * 4 + 1}.", True),
    (lambda n: f"Ab{n}.", lambda n: f"Ab{n * 3}.", False),  # one word tells nothing
    (lambda n: f'"Name{n}?" she said to Name{n + 1}.', lambda n: f"Then Name{n * 4} met Name{n * 4 + 1}.", True),
    (lambda n: f"Stone{n} fell on roof{n} and it rained.", lambda n: f"Stone{n * 4} fell on roof{n * 4} and it rained.", True),
], ids=["sentences", "two words", "one word", "names", "said again"])
def test_the_ending_of_a_long_story_is_kept_back_in_time(make_script, make_written, told):
    script, written = _sentences_up_to(LONGEST_STORY, make_script), _sentences_up_to(LONGEST_WRITTEN, make_written)
    assert len(script) > LONGEST_STORY - 100 and len(written) > LONGEST_WRITTEN - 100

    # The creator's own lines are long too; they are the script's opening, so none of them is the writer's.
    result = timed(
        build_description, written, hashtags=["#a"], profile=STORY_PROFILE, script=script,
        facts=script[:LONGEST_WRITTEN], viewer_line=script[:LONGEST_WRITTEN],
    )
    kept = timed(build_description, written, hashtags=["#a"], profile=OPENING_PROFILE, script=script)

    assert any("how the film ends" in note for note in result["notes"]) is told
    assert not any("how the film ends" in note for note in kept["notes"])


@pytest.mark.parametrize("text", HEAVY.values(), ids=HEAVY.keys())
def test_the_ending_of_a_long_script_of_anything_is_looked_for_in_time(text):
    story_script = STORY + " " + text
    for description in (text, f"{HARMLESS} {TELLS} {text}"):
        result = timed(build_description, description, hashtags=[], profile=STORY_PROFILE, script=story_script, short=False)
        assert "#shorts" not in result["hashtags"]


# --- the faster readers answer as the patterns they replaced did ---

@pytest.mark.parametrize("text, expected", [
    ("Watch #otters sleep in the kelp.", ("Watch otters sleep in the kelp.", ["#otters"])),
    ("A mother wraps her pup. #seaotter #kelp", ("A mother wraps her pup.", ["#seaotter", "#kelp"])),
    ("A mother wraps her pup.\n#seaotter, #kelp, #shorts", ("A mother wraps her pup.", ["#seaotter", "#kelp", "#shorts"])),
    ("#seaotter #kelp\nA mother wraps her pup.", ("A mother wraps her pup.", ["#seaotter", "#kelp"])),
    ("#Sea otters hold hands while they sleep.", ("Sea otters hold hands while they sleep.", ["#Sea"])),
    ("She is my #1 and always will be. #love", ("She is my #1 and always will be.", ["#love"])),
    ("Read more at https://example.org/page#section today.", ("Read more at https://example.org/page#section today.", [])),
    ("The pup floats (#seaotter) like a cork.", ("The pup floats (seaotter) like a cork.", ["#seaotter"])),
    ("Call your mother today! #mother #newyear and tell her.",
     ("Call your mother today! mother newyear and tell her.", ["#mother", "#newyear"])),
    ("word#tag stays, and #a#b#c is three.", ("word#tag stays, and a b c is three.", ["#a", "#b", "#c"])),
    ("#a#b#c", ("", ["#a", "#b", "#c"])),
    ("One. #two | #three ; #four", ("One.", ["#two", "#three", "#four"])),
    ("Tea first, #calm, then the day. #slow , #quiet", ("Tea first, calm, then the day.", ["#calm", "#slow", "#quiet"])),
    ("கடல் #நீர்நாய் தூங்குகிறது. #கடல்", ("கடல் நீர்நாய் தூங்குகிறது.", ["#நீர்நாய்", "#கடல்"])),
    ("No hashtags here, only # and #.", ("No hashtags here, only # and #.", [])),
])
def test_ordinary_hashtags_are_taken_out_as_before(text, expected):
    assert channel_description._take_hashtags(text) == expected


@pytest.mark.parametrize("line, expected", [
    ("For anyone still waiting. #newyear #mother", ("For anyone still waiting.", ["#newyear", "#mother"])),
    ("For anyone still waiting.\n#Shorts, #newyear", ("For anyone still waiting.", ["#Shorts", "#newyear"])),
    ("For the one who is always my #1", ("For the one who is always my #1", [])),
    ("For every #mother who waits by the phone.", ("For every #mother who waits by the phone.", [])),
    ("#mother", ("", ["#mother"])),
    ("For sons | #CallYourMother; #home", ("For sons", ["#CallYourMother", "#home"])),
    ("See https://example.org/#calls", ("See https://example.org/#calls", [])),
    ("For you #a#b #2026 #c", ("For you #a#b #2026", ["#c"])),
    ("For you #a #1", ("For you #a #1", [])),
    ("", ("", [])),
])
def test_the_hashtags_a_line_ends_with_are_found_as_before(line, expected):
    assert channel_description._take_ending_hashtags(line) == expected


@pytest.mark.parametrize("text, expected", [
    ('Dr. Rao met Mr. Lee at 5 p.m. They talked. "Really?" she said. e.g. this stays! And that…  Next\n'
     "line here\nAnd Another.\n\nLast one",
     ["Dr. Rao met Mr. Lee at 5 p.m. They talked.", '"Really?" she said. e.g. this stays!', "And that…",
      "Next\nline here", "And Another.", "Last one"]),
    ("Wait... what?! Yes. no, not that.", ["Wait... what?!", "Yes. no, not that."]),
    ("அது உண்மை। ஆம்! சரி.", ["அது உண்மை।", "ஆம்!", "சரி."]),
])
def test_sentences_are_cut_as_before(text, expected):
    assert channel_description._sentences(text) == expected


def _take_hashtags_as_before(text):
    """``_take_hashtags`` as it was written with patterns. Only for short texts: it is the slow one."""
    found, lines = [], []
    for line in text.split("\n"):
        def replace(match, line=line):
            tags = match.group(1)
            if tags[1:].isdigit():
                return tags
            found.append(tags)
            before = re.sub(r"(?:#\S+\s*)+$", "", line[: match.start()]).rstrip()
            after = re.sub(r"^[\s,;|]*(?:#\S+[\s,;|]*)+", "", line[match.end():]).lstrip()
            inside = bool(before) and before[-1] not in ".!?…।"
            return tags.lstrip("#").replace("#", " ") if (inside and after) or after[:1].islower() else ""

        kept = channel_description._HASHTAG_RE.sub(replace, line)
        if kept != line:
            kept = re.sub(r"[ \t]{2,}", " ", kept).strip()
            kept = re.sub(r"^[\s,;|]+|(?:\s+[,;|])+$", "", kept)
            if not kept:
                continue
        lines.append(kept)
    return channel_description._clean("\n".join(lines)), channel_description._normalised_hashtags(found)


def _take_ending_hashtags_as_before(line):
    match = re.search(r"(?<![^\s,;|])(?:#(?!\d+(?:[\s#,;|]|$))[^\s#.,;:!?()\[\]\"'“”‘’…।|]+[\s,;|]*)+$", line)
    if not match:
        return line, []
    return line[: match.start()].rstrip(" \t\n,;|"), channel_description._normalised_hashtags(match.group())


def _sentence_ends_as_before(text):
    ends = {len(text)} if text else set()
    for match in re.finditer(r"[.!?…।]+[\"'”’»)\]]*(?=\s)", text):
        following = text[match.end():].lstrip()
        if not following[:1].islower() and not channel_description._ABBREVIATION_RE.search(text[: match.end()]):
            ends.add(match.end())
    for match in re.finditer(r"\s*\n\s*", text):
        if "\n\n" in match.group() or not text[match.end():match.end() + 1].islower():
            ends.add(match.start())
    return sorted(ends)


def test_every_short_text_is_read_as_the_old_patterns_read_it():
    hashtag_signs = ["#", "a", "B", "1", " ", ",", "."]
    for length in range(6):
        for signs in itertools.product(hashtag_signs, repeat=length):
            text = "".join(signs)
            assert channel_description._take_hashtags(text) == _take_hashtags_as_before(text), repr(text)
            assert channel_description._take_ending_hashtags(text) == _take_ending_hashtags_as_before(text), repr(text)
    sentence_signs = ["a", "B", ".", "!", " ", "\n", '"', "…"]
    for length in range(6):
        for signs in itertools.product(sentence_signs, repeat=length):
            text = "".join(signs)
            assert channel_description._sentence_ends(text) == _sentence_ends_as_before(text), repr(text)
            assert channel_description._one_line(text) == re.sub(r"\s*\n\s*", " ", channel_description._clean(text)), repr(text)
