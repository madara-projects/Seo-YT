import re
from zoneinfo import ZoneInfo

import pytest

from win_engine.analysis.channel_profiles import (
    KIND_OF_LOST,
    PROFILES,
    THERLA_BRO,
    channel_id_for,
    profile_for,
)
from win_engine.analysis.channel_package import with_channel_rules
from win_engine.analysis.creator_brief import build_creator_brief, channel_fields
from win_engine.llm import seo_writer
from win_engine.llm.seo_writer import _house_title_limit

LOST_ID = "UCzU9GK79bxzBfBYrc_D9jjg"
THERLA_ID = "UC74uO-CX9OjT3eQC2E4LEFg"


# --- finding a channel's profile ---

@pytest.mark.parametrize("channel_id, expected", [(LOST_ID, KIND_OF_LOST), (THERLA_ID, THERLA_BRO)])
def test_a_channel_is_found_by_its_id(channel_id, expected):
    assert profile_for({"channel_id": channel_id}) is expected
    assert profile_for({"channel_id": f" {channel_id} "}) is expected


@pytest.mark.parametrize("field", ["channel_title", "target_channel"])
@pytest.mark.parametrize("name, expected", [
    ("Kind of Lost", KIND_OF_LOST), ("kind of lost", KIND_OF_LOST), ("KindofLost", KIND_OF_LOST),
    ("@itskindoflost", KIND_OF_LOST),
    ("Therla Bro", THERLA_BRO), ("therlabro", THERLA_BRO), ("@Therlabro13", THERLA_BRO), (" @Therla Bro ", THERLA_BRO),
])
def test_a_channel_is_found_by_its_name_however_it_is_spelled(field, name, expected):
    assert profile_for({field: name}) is expected


def test_the_id_wins_over_the_name():
    assert profile_for({"channel_id": THERLA_ID, "channel_title": "Kind of Lost"}) is THERLA_BRO


@pytest.mark.parametrize("channel", [
    None, {}, "Kind of Lost", [], {"channel_id": "", "channel_title": "", "target_channel": ""},
    {"channel_id": None, "channel_title": None}, {"channel_title": "Lost"}, {"target_channel": "Therla Brothers"},
    {"target_channel": "https://www.youtube.com/@someoneelse"}, {"target_channel": "UCunknown"},
    {"channel_id": "UCunknown", "channel_title": "Some Other Channel"}, {"channel_title": "@!?"},
])
def test_an_unknown_or_empty_channel_has_no_profile(channel):
    assert profile_for(channel) is None


def test_the_briefs_own_channel_id_is_used_first():
    assert channel_id_for(KIND_OF_LOST, {"channel_id": " UCown "}) == "UCown"
    assert channel_id_for(None, {"channel_id": "UCown"}) == "UCown"


@pytest.mark.parametrize("channel", [None, {}, {"channel_id": ""}, {"channel_title": "Kind of Lost"}])
def test_the_profiles_first_id_is_used_when_the_brief_has_none(channel):
    assert channel_id_for(KIND_OF_LOST, channel) == LOST_ID
    assert channel_id_for(THERLA_BRO, channel) == THERLA_ID


def test_no_channel_id_anywhere_is_an_empty_string():
    assert channel_id_for(None, None) == ""
    assert channel_id_for({}, {}) == ""
    assert channel_id_for({"channel_ids": []}, {"channel_title": "New"}) == ""


# --- what every profile must hold ---

@pytest.mark.parametrize("profile", PROFILES, ids=lambda profile: profile["key"])
def test_yt_and_shorts_are_always_the_fixed_last_tags(profile):
    assert profile["tags"]["fixed_last"] == ["yt", "shorts"]


@pytest.mark.parametrize("profile", PROFILES, ids=lambda profile: profile["key"])
def test_a_profile_has_what_the_steps_read(profile):
    title, tags, description, timing = (profile[key] for key in ("title", "tags", "description", "timing"))
    assert profile["key"] and profile["name"] and profile["title_rules"] and profile["notes"]
    assert isinstance(title["max_chars"], int) and 20 <= title["max_chars"] <= 100
    assert title["style"] in ("tease", "question")
    assert f"under {title['max_chars']} characters" in profile["title_rules"]
    assert 0 < tags["min"] <= tags["max"]
    assert tags["standing"] and len(set(tags["standing"])) == len(tags["standing"])
    assert not {"yt", "shorts"} & set(tags["standing"])
    assert description["lead"] in ("quote", "opening")
    assert description["hashtags"] == 3
    assert description["standing_hashtags"] and all(tag.startswith("#") for tag in description["standing_hashtags"])
    assert ZoneInfo(timing["timezone"]) and timing["timezone"] == profile["timezone"]
    assert timing["uploads_per_day"] == len(timing["slots"]) >= 1
    for slot in timing["slots"]:
        assert slot["label"] and slot["why"] and re.fullmatch(r"[0-2]\d:[0-5]\d", slot["time"])


def test_no_id_or_name_belongs_to_two_channels():
    for field in ("channel_ids", "names"):
        values = [value for profile in PROFILES for value in profile[field]]
        assert values and len(set(values)) == len(values)


# --- the title length the writer is asked for ---

@pytest.mark.parametrize("brief, limit", [
    ({"channel_id": LOST_ID}, 44),
    ({"target_channel": "Therla Bro"}, 54),
    ({"channel_title": "@Therlabro13"}, 54),
    ({"target_channel": "Some Other Channel"}, 0),
    ({}, 0), (None, 0), ("Kind of Lost", 0),
])
def test_the_writer_gets_the_house_limit_less_room_for_the_emoji(brief, limit):
    assert _house_title_limit(brief) == limit


def test_a_real_brief_carries_the_channel_to_the_writer():
    channel = channel_fields("", {"id": LOST_ID, "title": "Kind of Lost"})
    assert _house_title_limit(build_creator_brief(script="A short script about tea.", channel=channel)) == 44
    assert _house_title_limit(build_creator_brief(script="A short script about tea.")) == 0
    other = channel_fields("Therla Bro", {"id": LOST_ID, "title": "Kind of Lost"})
    assert _house_title_limit(build_creator_brief(script="A short script about ants.", channel=other)) == 54


@pytest.mark.parametrize("named", [
    "https://www.youtube.com/@Therlabro13", "youtube.com/@therlabro13", f"https://www.youtube.com/channel/{THERLA_ID}",
    THERLA_ID, f" {THERLA_ID} ",
])
def test_a_channel_named_by_its_address_or_id_is_found(named):
    assert profile_for(channel_fields(named, {"id": LOST_ID, "title": "Kind of Lost"})) is THERLA_BRO


# --- the title length inside the writer's prompt ---

QUOTE = "Peace is not when they stop calling. It's when your heart stops running."
STORY = (
    "Your phone lights up with an old name. For months your heart ran to the door every time it rang. "
    f"Tonight you let it ring and finish your tea. {QUOTE}"
)
YOUTUBE_LIMIT = "never over 100 characters (YouTube's limit)"
HOUSE_RULE = (
    "This channel's own rule is stricter: apart from a lead title that is the whole quote, every title stays "
    "within {} characters, so use fewer, stronger words"
)
LEAD_IS_THE_QUOTE = (
    "The whole quote fits a title ({} characters; a whole quote leads up to 100), so the lead title "
    '(the "title" key and variant 1) is the whole exact quote, word for word, with no word cut, added or changed'
)
LEAD_IS_THE_PUNCHLINE = (
    "The whole quote ({} characters) is longer than the 100 a whole-quote title allows, so the lead title "
    '(the "title" key and variant 1) is its complete punchline clause, word for word'
)


def writer_prompt(target_channel, *, video_format="youtube_shorts", **fields):
    """The prompt the writer gets for a request that names this channel, built as the route builds it."""
    channel = channel_fields(target_channel, None)
    brief = build_creator_brief(script=STORY, channel=channel, video_format=video_format,
                                content_constraints=with_channel_rules("", channel), **fields)
    return seo_writer._build_user_prompt(STORY, "", "english", "global", "general", None, brief)


def lengths_told(prompt):
    return re.findall(r"every title stays within (\d+) characters", prompt)


@pytest.mark.parametrize("target, profile, told", [
    ("Kind of Lost", KIND_OF_LOST, 44), ("Therla Bro", THERLA_BRO, 54), ("@Therlabro13", THERLA_BRO, 54),
    (f"https://www.youtube.com/channel/{LOST_ID}", KIND_OF_LOST, 44),
])
def test_the_prompt_tells_the_writer_the_profiles_length_less_six(target, profile, told):
    prompt = writer_prompt(target)
    assert told == profile["title"]["max_chars"] - 6
    assert HOUSE_RULE.format(told) in prompt
    assert lengths_told(prompt) == [str(told)]
    # Said inside the length rule, after YouTube's own limit, which still stands.
    length_rule = prompt[prompt.index("Length:"):]
    assert 0 < length_rule.index(YOUTUBE_LIMIT) < length_rule.index(HOUSE_RULE.format(told))
    # The channel's rules reach the writer as a constraint too, with the profile's own figure.
    assert f"Content constraints: {profile['title_rules']}" in prompt


@pytest.mark.parametrize("target", ["", "Some Other Channel", "https://www.youtube.com/@someoneelse", "UCunknown"])
def test_a_channel_without_a_profile_is_told_youtubes_own_limit(target):
    prompt = writer_prompt(target)
    assert YOUTUBE_LIMIT in prompt
    assert lengths_told(prompt) == []
    assert "This channel's own rule" not in prompt and "Titles for this channel" not in prompt


@pytest.mark.parametrize("fields", [
    {"video_format": "youtube_shorts"}, {"video_format": "tutorial", "duration_seconds": 600},
])
def test_a_profiled_channel_is_told_its_length_for_a_short_and_for_a_long_video(fields):
    prompt = writer_prompt("Kind of Lost", **fields)
    assert ("This package is a YouTube Short" in prompt) is (fields["video_format"] == "youtube_shorts")
    assert lengths_told(prompt) == ["44"]


def test_a_quote_shorts_lead_title_stays_the_whole_quote_beside_the_house_length():
    prompt = writer_prompt("Kind of Lost", exact_quote=QUOTE)
    assert len(QUOTE) == 72 > KIND_OF_LOST["title"]["max_chars"]
    # The lead title is the whole quote although it is longer than the channel's length: the house rule
    # names that one title as its exception, and holds every other title to 44.
    assert LEAD_IS_THE_QUOTE.format(72) in prompt
    assert HOUSE_RULE.format(44) in prompt
    assert lengths_told(prompt) == ["44"]


def test_a_quote_too_long_for_a_title_leads_with_its_punchline_and_the_house_length_stands():
    long_quote = f"{QUOTE} And the long night of waiting finally ends for you, slowly."
    prompt = writer_prompt("Kind of Lost", exact_quote=long_quote)
    assert len(long_quote) > 100
    assert LEAD_IS_THE_PUNCHLINE.format(len(long_quote)) in prompt
    assert "is the whole exact quote" not in prompt
    assert HOUSE_RULE.format(44) in prompt


def test_a_quote_short_without_a_profile_keeps_the_lead_rule_and_youtubes_limit():
    prompt = writer_prompt("Some Other Channel", exact_quote=QUOTE)
    assert LEAD_IS_THE_QUOTE.format(72) in prompt
    assert YOUTUBE_LIMIT in prompt and lengths_told(prompt) == []


def test_the_science_channels_quote_short_gets_its_own_length():
    prompt = writer_prompt("Therla Bro", exact_quote=QUOTE)
    assert LEAD_IS_THE_QUOTE.format(72) in prompt
    assert HOUSE_RULE.format(54) in prompt


# --- 31 December 2026: a story film is not a quote Short, and no hour is ranked ---

def _all_tags(tags):
    return [tag for key in ("standing", "standing_quote", "standing_short") for tag in tags.get(key) or []]


def test_kind_of_lost_keeps_its_quote_rules_for_quote_videos_only():
    tags, description = KIND_OF_LOST["tags"], KIND_OF_LOST["description"]
    assert tags["seed_extra_quote"] == ["quotes"] and "quotes" not in tags["seed_extra"]
    assert tags["standing_quote"] and all("quotes" in tag for tag in tags["standing_quote"])
    assert not any("quote" in tag for tag in [*tags["standing"], *tags["standing_short"]])
    assert description["standing_hashtags_quote"] == ["#quotes"]
    assert "#quotes" not in description["standing_hashtags"]
    assert description["keep_ending_back"] is True


@pytest.mark.parametrize("profile", PROFILES, ids=lambda profile: profile["key"])
def test_a_tag_that_says_shorts_is_kept_for_shorts(profile):
    tags = profile["tags"]
    assert not any("shorts" in tag.split() for tag in [*tags["standing"], *(tags.get("standing_quote") or [])])
    assert len(set(_all_tags(tags))) == len(_all_tags(tags))


def test_kind_of_lost_reads_the_emoji_from_the_title_alone():
    emoji = KIND_OF_LOST["title"]["emoji"]
    assert emoji["read"] == "title"
    assert "midnight" not in emoji["by_word"] and emoji["by_word"]["new year"] == "🎆"


@pytest.mark.parametrize("profile", PROFILES, ids=lambda profile: profile["key"])
def test_no_slot_ranks_an_hour_on_a_few_films(profile):
    for slot in profile["timing"]["slots"]:
        why = slot["why"].lower()
        # No word that ranks an hour, and no number: the numbers written here on 30 December were
        # incomplete (three of five films) and were out of date the same evening.
        assert not re.search(r"\b(weak|weaker|best|better than|worse|worst|dead|good|strong|stronger|well|"
                             r"winner|winning|proved|works|peak|prime|top|most views|more views)\b", why)
        assert not re.search(r"\d", why)
        assert "no hour is proven better" in why and "too few to compare" in why


def test_the_description_rule_reaches_the_writer_after_the_title_rule():
    channel = channel_fields("Kind of Lost", None)
    rules = with_channel_rules("No music names.", channel)
    assert rules == f"No music names. {KIND_OF_LOST['title_rules']} {KIND_OF_LOST['description_rules']}"
    assert "never tell how the story turns or ends" in writer_prompt("Kind of Lost")
    assert "description_rules" not in THERLA_BRO
    assert with_channel_rules("", channel_fields("Therla Bro", None)) == THERLA_BRO["title_rules"]
