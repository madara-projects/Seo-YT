"""The channel's tag top-up: real search suggestions, only about this video, fixed tags last on a Short.

A long video carries no Shorts tags, and only a quote gets quote searches and quote tags.
The creator's own tags stay, what the app's review removed does not come back, and no tag
names what the creator asked to keep back.
"""

from __future__ import annotations

import pytest

from win_engine.analysis import channel_tags
from win_engine.analysis.channel_profiles import KIND_OF_LOST, THERLA_BRO
from win_engine.analysis.channel_tags import MAX_TOTAL_LENGTH, STANDING_SEED, top_up_tags
from win_engine.ingestion import search_suggest

STANDING = ["emotional short story", "heart touching quotes", "relatable quotes", "deep quotes about life", "sad quotes"]
PROFILE = {"tags": {"min": 9, "max": 11, "fixed_last": ["yt", "shorts"], "seed_extra": ["quotes"]}}
STANDING_PROFILE = {"tags": {**PROFILE["tags"], "standing": STANDING}}
FACTS_PROFILE = {"tags": {**PROFILE["tags"], "seed_extra": ["facts"]}}

QUOTE_TAGS = ["inner peace quotes", "moving on from an ex", "yt", "shorts"]
QUOTE = {
    "script": (
        "One day you stop checking if they saw your story. Nobody claps. You just make tea, and the quiet does "
        "not hurt. That is what moving on looks like. Inner peace is not loud. Healing after a breakup is slow, "
        "and letting go is a small thing you do every day."
    ),
    "titles": ["Moving on is quieter than you think", "The day your ex stopped mattering"],
    "angle": "inner peace after a breakup",
}
# What YouTube really answered for these searches on 29 December 2026.
QUOTE_SUGGESTIONS = {
    "inner peace quotes": ["inner peace quotes"],
    "moving on from an ex": [
        "moving on from an ex", "moving on from an ex tips", "moving on from an avoidant ex",
        "moving on from your ex", "asmr moving on from ex", "move on from ex song",
    ],
    "inner peace": ["inner peace", "inner peace music", "inner peace song", "inner peace tv", "inner peace buddha"],
    "moving on quotes": ["moving on quotes", "moving on quotes letting go", "move on quotes tagalog"],
    "moving on": [
        "moving on", "moving on songs", "moving on after breakup", "moving on kodaline", "moving on from you",
        "moving on bts",
    ],
}

OTTER_TAGS = [
    "baby sea otter floating", "how sea otters sleep", "sea otter pups", "animal parenting behavior", "yt", "shorts",
]
OTTER = {
    "script": (
        "A baby sea otter cannot sink. Its fur holds so much air that it floats like a cork. So when mom dives "
        "for food, she wraps her pup in kelp so it will not drift away. Mothers carry the baby for months."
    ),
    "titles": ["Why Sea Otter Moms Wrap Their Babies in Kelp", "A Baby Sea Otter Can't Sink"],
    "angle": "how a sea otter mother keeps her pup from floating away",
}
OTTER_SUGGESTIONS = {
    "baby sea otter floating": ["baby sea otter floating", "sea otter baby floating"],
    "sea otter pups": [
        "sea otter pups", "sea otter pups read aloud", "sea otter pup and mom", "sea otter pup 681",
        "sea otter pup joey", "sea otter pup behavior",
    ],
    "sea otter facts": ["sea otter facts", "sea otter facts for kids", "sea otter habitat", "sea otter pup facts"],
    "baby sea otter": ["baby sea otter", "baby sea otter pet", "baby sea otter and mom", "baby sea otter cute"],
    "sea otter": ["sea otter", "sea otter mom and baby", "sea otter song", "sea otter 2024"],
}


def fake(table):
    return lambda seed: table.get(seed, [])


def topic_of(result):
    assert result["tags"][-2:] == ["yt", "shorts"]
    return result["tags"][:-2]


def one_seed(suggestions, *, tags=("sea otter",), script="", **extra):
    """The added tags when YouTube answers every search with the same list."""

    options = {"profile": PROFILE, **extra}
    result = top_up_tags(list(tags), script=script, suggest=lambda seed: suggestions, **options)
    return [row["tag"] for row in result["added"]]


@pytest.mark.parametrize(
    "tags, video, table, profile",
    [
        (QUOTE_TAGS, QUOTE, QUOTE_SUGGESTIONS, STANDING_PROFILE),
        (OTTER_TAGS, OTTER, OTTER_SUGGESTIONS, FACTS_PROFILE),
    ],
    ids=["quote", "otter"],
)
def test_the_two_short_lists_reach_the_target(tags, video, table, profile):
    result = top_up_tags(tags, **video, profile=profile, suggest=fake(table))
    topic = topic_of(result)
    assert 9 <= len(topic) <= 11
    assert topic[: len(tags) - 2] == tags[:-2]
    assert topic[len(tags) - 2 :] == [row["tag"] for row in result["added"]]
    assert all(row["tag"] in table.get(row["seed"], STANDING) for row in result["added"])
    assert not any("Only" in note for note in result["notes"])
    assert result == top_up_tags(tags, **video, profile=profile, suggest=fake(table))


def test_only_suggestions_about_this_video_are_added():
    offered = [
        "sea otter song", "penguin huddle up book", "how sea otters sleep", "sea otter 2024", "sea otter tv",
        "@seaotter mom", "sea otter cartoon", "cute animal video", "how to", "sea otter mom and baby",
    ]
    assert one_seed(offered, script=OTTER["script"]) == ["sea otter mom and baby"]


def test_blocked_words_stay_out_even_when_the_script_says_them():
    script = "The hardest part of the game is a song about the full book, a movie and season two."
    offered = ["sea otter part", "sea otter games", "sea otter songs", "sea otter full movie", "sea otter book"]
    assert one_seed(offered, script=script) == []


def test_synonyms_count_as_the_same_word():
    offered = ["sea otter mother", "sea otter mum and dogs", "sea otter babies", "sea otter dad"]
    assert one_seed(offered, script="Mom holds her pup.") == ["sea otter mother", "sea otter babies"]


def test_live_junk_about_the_quote_film_is_rejected():
    junk = ["moving on from your ex", "stop running", "year ago", "the first"]
    video = {
        "script": QUOTE["script"] + " A year ago you could not stop running from the first quiet evening.",
        "titles": ["Stop running", "The first year ago"],
    }
    for angle in (QUOTE["angle"], "a year ago you had to stop running from the first quiet evening"):
        result = top_up_tags(
            QUOTE_TAGS, **video, angle=angle, profile=PROFILE, suggest=lambda seed: [*junk, "moving on quotes"]
        )
        assert [row["tag"] for row in result["added"]] == ["moving on quotes"]


def test_script_and_titles_are_never_searched():
    asked = []
    top_up_tags(
        ["inner peace quotes"], script="The purple teapot sings.", titles=["Golden lantern festival"],
        angle="healing after heartbreak", profile=PROFILE, suggest=lambda seed: asked.append(seed) or [],
    )
    assert "inner peace" in asked and "healing heartbreak" in asked and "healing heartbreak quotes" in asked
    assert not {"purple", "teapot", "golden", "lantern", "festival"} & set(" ".join(asked).split())


def test_a_suggestion_shares_two_subject_words_and_one_is_not_common():
    offered = ["otter kelp", "kelp forest", "best otter", "best video", "life quotes", "sea kelp", "sea otter kelp"]
    script = "The best kelp forest in life."
    assert one_seed(offered, tags=["sea otter", "best life quotes"], script=script) == ["best otter", "sea otter kelp"]
    assert one_seed(["kelp otter"], script=script, angle="wrapped in kelp") == ["kelp otter"]


def test_the_same_words_in_another_order_are_not_added_twice():
    offered = ["otter sea", "the sea otters", "sea otter mom", "mom of a sea otter", "sea otter mother"]
    assert one_seed(offered, script="mom") == ["sea otter mom", "sea otter mother"]


def test_standing_tags_fill_the_places_left_up_to_the_minimum():
    tags = ["inner peace quotes", "moving on from an ex", "letting go", "sad quote", "healing", "calm mind"]
    result = top_up_tags(tags, script="", profile=STANDING_PROFILE, suggest=lambda seed: [])
    # "sad quotes" repeats "sad quote", and three places are enough.
    assert topic_of(result) == [*tags, *STANDING[:3]]
    assert result["added"] == [{"tag": tag, "seed": STANDING_SEED} for tag in STANDING[:3]]
    assert result["notes"] == ["Filled 3 places with this channel's standing tags."]


def test_standing_tags_skip_repeats_and_say_when_they_run_out():
    profile = {"tags": {**PROFILE["tags"], "standing": ["Sad Quote", "shorts", "quotes about life", "life quotes"]}}
    result = top_up_tags(["sad quotes"], script="", profile=profile, suggest=lambda seed: [])
    assert result["tags"] == ["sad quotes", "quotes about life", "yt", "shorts"]
    assert result["notes"][0] == "Filled 1 place with this channel's standing tags."
    assert result["notes"][1].startswith("Only 2 topic tags found")


@pytest.mark.parametrize("count", [9, 10])
def test_standing_tags_are_not_used_once_the_minimum_is_met(count):
    tags = [f"subject {letter * 3}" for letter in "bcdefghijk"[:count]]
    result = top_up_tags(tags, script="", profile=STANDING_PROFILE, suggest=lambda seed: [])
    assert topic_of(result) == tags
    assert result["added"] == []


def test_standing_tags_also_help_when_youtube_cannot_be_reached():
    def suggest(seed):
        raise OSError("no network")

    result = top_up_tags([], script="", angle="inner peace", profile=STANDING_PROFILE, suggest=suggest)
    assert topic_of(result) == STANDING
    assert "could not be read" in " ".join(result["notes"])


FROG_TAGS = ["frozen wood frog", "wood frog winter survival", "animal adaptation"]
FROG_SCRIPT = "In winter this wood frog freezes in the woods. Its heart stops. This is the story of how it wakes up."
FRIENDS_TAGS = ["old group chat"]
FRIENDS_ANGLE = "four friends and the group chat that went quiet"


def test_live_junk_about_the_frog_film_is_rejected():
    junk = ["frozen woods", "wood frog video", "frog in winter story", "frog winter"]
    assert one_seed([*junk, "wood frog", "wood frog facts"], tags=FROG_TAGS, script=FROG_SCRIPT) == [
        "wood frog", "wood frog facts",
    ]


def test_live_junk_about_the_friends_film_is_rejected():
    junk = ["old group", "four friends video", "four friends story"]
    script = "Four old friends had a group. This is their story."
    assert one_seed([*junk, "group chat", "four friends"], tags=FRIENDS_TAGS, script=script, angle=FRIENDS_ANGLE) == [
        "group chat", "four friends",
    ]


def test_a_plural_is_another_word_when_relevance_is_checked():
    assert one_seed(["wood frogs", "wood frog facts"], tags=["wood frog"]) == ["wood frog facts"]
    assert one_seed(["wood frogs"], tags=["wood frog"], script="wood frogs") == []  # a repeat of the approved tag


@pytest.mark.parametrize("word", ["video", "story", "stories", "images", "drawing", "meaning", "live", "news", "hindi"])
def test_format_words_at_either_end_need_the_tags_or_the_angle(word):
    offered = [f"wood frog {word}", f"{word} wood frog"]
    assert one_seed(offered, tags=["wood frog"], script=f"A {word}.") == []
    assert one_seed(offered[:1], tags=["wood frog"], angle=f"a {word}") == offered[:1]


def test_a_language_word_is_allowed_only_for_that_language():
    offered = ["peace quotes in tamil", "peace quotes in hindi"]
    assert one_seed(offered, tags=["inner peace quotes"], script="Tamil, Hindi.") == []
    assert one_seed(offered, tags=["inner peace quotes"], language="tamil") == offered[:1]


@pytest.mark.parametrize(
    "tag, cut, kept",
    [
        ("old group chat", "group chat", True),
        ("frozen wood frog", "wood frog", True),
        ("inner peace quotes", "peace quotes", True),
        ("old group chat", "old group", False),
        ("old group chat", "chat group", False),
        ("wood frog winter survival", "frog winter", False),
        ("wood frog winter survival", "wood frog survival", False),
    ],
)
def test_a_cut_of_an_approved_tag_must_keep_its_ending(tag, cut, kept):
    assert one_seed([cut], tags=[tag]) == ([cut] if kept else [])


def test_generic_search_words_need_no_support_in_the_script():
    assert one_seed(["sea otter facts", "sea otter explained", "sea otter tricks"]) == [
        "sea otter facts", "sea otter explained",
    ]


def test_duplicates_and_misplaced_fixed_tags():
    tags = ["YT", "Sea Otter", "sea  otter", "shorts", "#Kelp"]
    result = top_up_tags(tags, script="", profile=PROFILE, suggest=lambda seed: ["SEA OTTER", "shorts", "sea otter kelp"])
    assert result["tags"] == ["sea otter", "kelp", "sea otter kelp", "yt", "shorts"]
    assert result["removed"] == [{"tag": "sea otter", "reason": "duplicate"}]


def test_tags_are_clean_and_never_too_long():
    long_tag = "sea otter " * 7
    offered = ['#Sea Otter "Mom"', "sea, otter   baby", long_tag]
    result = top_up_tags([long_tag, "sea otter"], script="mom baby", profile=PROFILE, suggest=lambda seed: offered)
    assert result["tags"] == ["sea otter", "sea otter mom", "sea otter baby", "yt", "shorts"]
    assert result["removed"][0]["reason"] == "longer than 60 characters"


def test_length_budget_drops_the_newest_additions_first():
    words = [f"{letter * 24} {letter * 23}z" for letter in "abcdefghijk"]
    result = top_up_tags(
        words[:4], script="", angle=" ".join(words), profile=PROFILE, suggest=lambda seed: words[4:]
    )
    assert len(",".join(result["tags"])) <= MAX_TOTAL_LENGTH
    assert topic_of(result) == words[:9]
    assert [row["tag"] for row in result["removed"]] == [words[10], words[9]]
    assert [row["tag"] for row in result["added"]] == words[4:9]


def test_length_budget_never_drops_the_fixed_tags():
    tags = [f"{letter * 29} {letter * 29}" for letter in "abcdefghij"]
    result = top_up_tags(tags, script="", profile=PROFILE, suggest=lambda seed: [])
    assert len(",".join(result["tags"])) <= MAX_TOTAL_LENGTH
    assert topic_of(result) == tags[:7]


def test_it_stops_asking_once_the_target_is_reached():
    asked = []

    def suggest(seed):
        asked.append(seed)
        return [f"sea otter {word}" for word in OTTER["script"].lower().replace(".", "").split()]

    result = top_up_tags(OTTER_TAGS, **OTTER, profile=PROFILE, suggest=suggest)
    assert len(topic_of(result)) == 11
    assert len(asked) == 1


def test_at_most_eight_searches_the_most_specific_first():
    asked = []
    top_up_tags(OTTER_TAGS, **OTTER, profile=PROFILE, suggest=lambda seed: asked.append(seed) or [])
    lengths = [len(seed.split()) for seed in asked]
    assert len(asked) == len(set(asked)) == 8
    assert lengths[0] >= 3 and lengths[-1] == 2
    assert "sea otter" in asked


def test_a_failing_lookup_never_raises_and_is_reported():
    def suggest(seed):
        raise OSError("no network")

    result = top_up_tags(QUOTE_TAGS, **QUOTE, profile=PROFILE, suggest=suggest)
    assert result["tags"] == QUOTE_TAGS
    assert any("could not be read" in note for note in result["notes"])
    assert not any("nothing else" in note for note in result["notes"])


def test_too_few_tags_are_explained():
    result = top_up_tags(QUOTE_TAGS, **QUOTE, profile=PROFILE, suggest=lambda seed: [])
    assert result["notes"] == [
        "Only 2 topic tags found; this channel aims for at least 9. "
        "YouTube suggested nothing else about this video."
    ]


def test_an_empty_profile_means_no_fixed_tags():
    result = top_up_tags(["sea otter", "shorts"], script="mom", profile={}, suggest=lambda seed: ["sea otter mom"])
    assert result["tags"] == ["sea otter", "shorts", "sea otter mom"]
    assert "at least 8" in result["notes"][-1]


def test_empty_incoming_tags_are_filled_from_the_angle():
    result = top_up_tags([], **OTTER, profile=FACTS_PROFILE, suggest=fake(OTTER_SUGGESTIONS))
    assert "sea otter facts" in topic_of(result)
    nothing = top_up_tags([], script="", profile=PROFILE, suggest=lambda seed: ["sea otter"])
    assert nothing["tags"] == ["yt", "shorts"]


class FakeClient:
    def __init__(self, calls, answer):
        self.calls, self.answer = calls, answer

    def fetch(self, queries, *, language, region):
        self.calls.append((queries, language, region))
        if isinstance(self.answer, Exception):
            raise self.answer
        return {"status": self.answer, "suggestions": {queries[0]: ["sea otter mom"]} if self.answer == "ok" else {}}


def test_the_default_lookup_uses_the_apps_client(monkeypatch):
    calls, limits = [], []
    monkeypatch.setattr(
        search_suggest, "configured_client", lambda *, max_queries: limits.append(max_queries) or FakeClient(calls, "ok")
    )
    result = top_up_tags(["sea otter"], script="mom", profile=PROFILE, region="india", language="tanglish")
    assert result["added"] == [{"tag": "sea otter mom", "seed": calls[0][0][0]}]
    assert set(limits) == {1}
    assert all(len(queries) == 1 and rest == ["tanglish", "india"] for queries, *rest in calls)


@pytest.mark.parametrize("answer", ["unavailable", RuntimeError("client broke")])
def test_the_default_lookup_gives_up_quietly(monkeypatch, answer):
    calls = []
    monkeypatch.setattr(search_suggest, "configured_client", lambda *, max_queries: FakeClient(calls, answer))
    result = top_up_tags(OTTER_TAGS, **OTTER, profile=PROFILE)
    assert result["tags"] == OTTER_TAGS
    assert len(calls) == channel_tags._GIVE_UP_AFTER
    assert result["notes"] == [
        "YouTube's search suggestions could not be read for 8 of 8 searches.",
        "Only 4 topic tags found; this channel aims for at least 9. Run it again when YouTube's suggestions are available.",
    ]


# --- the note says what happened: not asked, turned off, failed, or asked and nothing came back ---

TOO_FEW = "Only {} found; this channel aims for at least 9"


def test_lookups_turned_off_in_the_settings_are_not_called_a_failure(monkeypatch):
    calls = []
    monkeypatch.setattr(search_suggest, "configured_client", lambda *, max_queries: FakeClient(calls, "disabled"))
    result = top_up_tags(OTTER_TAGS, **OTTER, profile=PROFILE)
    assert result["tags"] == OTTER_TAGS
    assert len(calls) == 1  # the next search would get the same answer
    assert result["notes"] == [
        "YouTube was not asked for more tags: search suggestions are turned off in this app's settings.",
        TOO_FEW.format("4 topic tags") + ".",
    ]
    assert not any("could not be read" in note or "Run it again" in note for note in result["notes"])

    filled = top_up_tags(OTTER_TAGS, **OTTER, profile=STANDING_PROFILE)
    assert filled["notes"] == [
        "Filled 5 places with this channel's standing tags.",
        "YouTube was not asked for more tags: search suggestions are turned off in this app's settings.",
    ]


@pytest.mark.parametrize("tags, fields", [
    ([], {"script": ""}), ([], {"script": OTTER["script"], "titles": OTTER["titles"]}),
    (["yt", "shorts"], {"script": OTTER["script"]}), ([], {"script": "", "angle": "   "}),
    ([""], {"script": "", "angle": "the of and"}),
])
def test_with_nothing_to_search_with_youtube_is_not_said_to_have_answered(tags, fields):
    asked = []
    result = top_up_tags(tags, profile=PROFILE, suggest=lambda seed: asked.append(seed) or ["sea otter"], **fields)
    assert asked == []
    assert result["tags"] == ["yt", "shorts"]
    assert result["notes"] == [
        TOO_FEW.format("0 topic tags") + ". YouTube was not asked: there is no topic tag and no angle to search with.",
    ]


def test_standing_tags_fill_the_list_without_a_word_about_youtube_when_nothing_was_searched():
    profile = {"tags": {**STANDING_PROFILE["tags"], "min": 5}}
    result = top_up_tags([], script="", profile=profile, suggest=lambda seed: ["sea otter"])
    assert topic_of(result) == STANDING
    assert result["notes"] == ["Filled 5 places with this channel's standing tags."]

    short = top_up_tags([], script="", profile=STANDING_PROFILE, suggest=lambda seed: ["sea otter"])
    assert short["notes"] == [
        "Filled 5 places with this channel's standing tags.",
        TOO_FEW.format("5 topic tags") + ". YouTube was not asked: there is no topic tag and no angle to search with.",
    ]


def test_every_lookup_failing_asks_for_another_run():
    asked = []

    def suggest(seed):
        asked.append(seed)
        raise OSError("no network")

    result = top_up_tags(QUOTE_TAGS, **QUOTE, profile=PROFILE, suggest=suggest)
    assert len(asked) >= 2
    assert result["notes"] == [
        f"YouTube's search suggestions could not be read for {len(asked)} of {len(asked)} searches.",
        TOO_FEW.format("2 topic tags") + ". Run it again when YouTube's suggestions are available.",
    ]


def test_some_lookups_failing_is_not_told_as_youtube_having_nothing():
    asked = []

    def suggest(seed):
        asked.append(seed)
        if len(asked) % 2:
            raise OSError("no network")
        return []

    result = top_up_tags(QUOTE_TAGS, **QUOTE, profile=PROFILE, suggest=suggest)
    failed = (len(asked) + 1) // 2
    assert 0 < failed < len(asked)
    assert result["notes"] == [
        f"YouTube's search suggestions could not be read for {failed} of {len(asked)} searches.",
        TOO_FEW.format("2 topic tags") + ". The searches that worked suggested nothing else about this video; "
        "run it again when YouTube's suggestions are available.",
    ]


def test_asked_and_answered_with_nothing_usable_says_so():
    # Every search worked; what came back was about something else, so nothing was added.
    result = top_up_tags(QUOTE_TAGS, **QUOTE, profile=PROFILE, suggest=lambda seed: ["inner peace song", "kodaline"])
    assert result["added"] == []
    assert result["notes"] == [TOO_FEW.format("2 topic tags") + ". YouTube suggested nothing else about this video."]


def test_a_failed_lookup_with_enough_tags_keeps_only_the_failure_note():
    def suggest(seed):
        raise OSError("no network")

    result = top_up_tags(QUOTE_TAGS, **QUOTE, profile=STANDING_PROFILE, suggest=suggest)
    assert len(topic_of(result)) == 7
    assert result["notes"][0] == "Filled 5 places with this channel's standing tags."
    assert result["notes"][1].startswith("YouTube's search suggestions could not be read for ")
    assert result["notes"][2] == TOO_FEW.format("7 topic tags") + ". Run it again when YouTube's suggestions are available."


# --- a long video is not a Short, and a story is not a quote ---

LEFT_OUT = "Left out the Shorts tags: this is a long video."
QUOTE_STANDING = ["heart touching quotes", "relatable quotes", "deep quotes about life", "quotes about life", "sad quotes"]
# The long film of 30 December 2026: a story, 4 minutes, wide.
STORY_TAGS = ["one sided friendship", "texting first"]
STORY = {
    "script": (
        "I stopped texting first. For a year my best friend never noticed the one sided friendship. "
        "At midnight the phone stayed quiet."
    ),
    "titles": ["I Stopped Texting First"],
    "angle": "a one sided friendship and the friend who never texts first",
}
STORY_OFFERED = [
    "one sided friendship quotes", "one sided friendship shorts", "one sided friendship",
    "best friend one sided friendship",
]


def asking(answer):
    """A fake search that keeps what it was asked. ``answer`` is a table of seeds or one list for every seed."""

    asked: list[str] = []

    def suggest(seed):
        asked.append(seed)
        return answer.get(seed, []) if isinstance(answer, dict) else list(answer)

    return asked, suggest


def words_of(phrases):
    return set(" ".join(phrases).split())


def test_the_real_profiles_have_the_keys_these_tests_rely_on():
    rules = KIND_OF_LOST["tags"]
    assert rules["fixed_last"] == ["yt", "shorts"] == THERLA_BRO["tags"]["fixed_last"]
    assert rules["seed_extra_quote"] == ["quotes"] and not rules["seed_extra"]
    assert rules["standing_quote"] == QUOTE_STANDING
    assert rules["standing"] == ["emotional short story"] and rules["standing_short"] == ["emotional shorts"]


def test_a_long_story_film_gets_no_shorts_tags_and_no_quote_tags():
    asked, suggest = asking(STORY_OFFERED)
    result = top_up_tags(
        [*STORY_TAGS, "YT", "shorts"], **STORY, profile=KIND_OF_LOST, suggest=suggest, short=False, quote=False
    )
    assert result["tags"] == [*STORY_TAGS, "best friend one sided friendship", "emotional short story"]
    assert asked and "quotes" not in words_of(asked)
    assert not {"yt", "shorts", "quotes"} & words_of(result["tags"])
    assert not set(result["tags"]) & {*QUOTE_STANDING, "emotional shorts"}
    assert result["removed"] == [
        {"tag": tag, "reason": "a Shorts tag, and this is a long video"} for tag in ("yt", "shorts")
    ]
    assert result["notes"] == [
        LEFT_OUT,
        "Added 1 tag from YouTube's search suggestions about this video.",
        "Filled 1 place with this channel's standing tags.",
        TOO_FEW.format("4 topic tags") + ". YouTube suggested nothing else about this video.",
    ]


def test_a_long_video_says_nothing_about_shorts_tags_when_none_arrived():
    result = top_up_tags(STORY_TAGS, **STORY, profile=KIND_OF_LOST, suggest=lambda seed: [], short=False)
    assert result["tags"] == [*STORY_TAGS, "emotional short story"]
    assert result["removed"] == []
    assert not any("Shorts" in note for note in result["notes"])


def test_one_shorts_tag_arriving_on_a_long_video_is_told_as_one():
    tags = ["shorts", "sea otter", "Shorts"]
    result = top_up_tags(tags, script="", profile=PROFILE, suggest=lambda seed: [], short=False)
    assert result["tags"] == ["sea otter"]
    assert result["removed"] == [{"tag": "shorts", "reason": "a Shorts tag, and this is a long video"}]
    assert result["notes"][0] == "Left out the Shorts tag: this is a long video."


def test_a_long_video_has_no_fixed_tag_from_any_source():
    profile = {"tags": {**PROFILE["tags"], "standing": ["shorts", "yt", "sea life"], "standing_short": ["otter shorts"]}}
    offered = ["sea otter shorts", "shorts", "yt", "sea otter mom"]
    long = top_up_tags(["sea otter"], script="mom", profile=profile, suggest=lambda seed: offered, short=False)
    assert long["tags"] == ["sea otter", "sea otter mom", "sea life"]
    assert long["notes"][0].startswith("Added 1 tag")  # none arrived, so none is said to be left out
    short = top_up_tags(["sea otter"], script="mom", profile=profile, suggest=lambda seed: offered)
    assert short["tags"] == ["sea otter", "sea otter shorts", "sea otter mom", "sea life", "otter shorts", "yt", "shorts"]


def test_the_fixed_tags_of_a_long_video_take_no_room_in_the_length_budget():
    tags = [f"{letter * 29} {letter * 29}" for letter in "abcdefghij"]
    long = top_up_tags(tags, script="", profile=PROFILE, suggest=lambda seed: [], short=False)
    assert long["tags"] == tags[:7]
    assert len(",".join(long["tags"])) <= MAX_TOTAL_LENGTH
    # 9 characters ("yt,shorts" and a comma) fewer are free on a Short.
    fits = [f"{letter * 22} {letter * 22}" for letter in "abcdefghij"] + ["k" * 5]
    assert len(",".join(fits)) == MAX_TOTAL_LENGTH - 5
    assert top_up_tags(fits, script="", profile=PROFILE, suggest=lambda seed: [], short=False)["tags"] == fits
    assert topic_of(top_up_tags(fits, script="", profile=PROFILE, suggest=lambda seed: [])) == fits[:-1]


def test_a_story_short_gets_no_quote_searches_and_no_quote_standing_tags():
    asked, suggest = asking(STORY_OFFERED)
    result = top_up_tags([*STORY_TAGS, "yt", "shorts"], **STORY, profile=KIND_OF_LOST, suggest=suggest)
    assert asked and "quotes" not in words_of(asked)
    assert topic_of(result) == [
        *STORY_TAGS, "one sided friendship shorts", "best friend one sided friendship",
        "emotional short story", "emotional shorts",
    ]
    assert result["removed"] == []
    assert not any("Shorts" in note for note in result["notes"])


def test_a_story_keeps_a_quote_suggestion_only_when_its_own_tags_or_angle_say_the_word():
    offered = ["one sided friendship quotes"]
    story = {"script": STORY["script"], "profile": KIND_OF_LOST, "suggest": lambda seed: offered}
    assert top_up_tags(STORY_TAGS, **story, angle=STORY["angle"])["added"][0]["seed"] == STANDING_SEED
    for own in ({"angle": "quotes about a one sided friendship"}, {"angle": STORY["angle"], "quote": True}):
        assert top_up_tags(STORY_TAGS, **story, **own)["added"][0]["tag"] == offered[0]
    # A quote tag of the app's package does not count; the same tag typed by the creator does.
    approved = top_up_tags([*STORY_TAGS, "friendship quotes"], **story, angle=STORY["angle"])
    assert approved["added"][0]["seed"] == STANDING_SEED
    typed = top_up_tags(["friendship quotes", *STORY_TAGS], **story, angle=STORY["angle"], own=["Friendship Quotes"])
    assert typed["added"][0]["tag"] == offered[0]


def test_a_quote_short_of_kind_of_lost_keeps_its_quote_searches_tags_and_fixed_tags():
    asked, suggest = asking(QUOTE_SUGGESTIONS)
    result = top_up_tags(QUOTE_TAGS, **QUOTE, profile=KIND_OF_LOST, suggest=suggest, short=True, quote=True)
    assert {"inner peace quotes", "moving on quotes", "peace quotes"} <= set(asked)
    assert result["tags"] == [
        "inner peace quotes", "moving on from an ex",
        "moving on quotes", "moving on quotes letting go", "moving on after breakup",
        *QUOTE_STANDING[:4],
        "yt", "shorts",
    ]
    assert [row["seed"] for row in result["added"]] == ["moving on quotes"] * 2 + ["moving on"] + [STANDING_SEED] * 4
    assert result["notes"] == [
        "Added 3 tags from YouTube's search suggestions about this video.",
        "Filled 4 places with this channel's standing tags.",
    ]


def test_standing_tags_come_in_the_order_quote_then_every_video_then_short():
    def filled(**kind):
        result = top_up_tags([], script="", profile=KIND_OF_LOST, suggest=lambda seed: [], **kind)
        return [row["tag"] for row in result["added"]], result["tags"]

    every, short_only = ["emotional short story"], ["emotional shorts"]
    assert filled(short=True, quote=True) == ([*QUOTE_STANDING, *every, *short_only],
                                              [*QUOTE_STANDING, *every, *short_only, "yt", "shorts"])
    assert filled(short=False, quote=True) == ([*QUOTE_STANDING, *every], [*QUOTE_STANDING, *every])
    assert filled(short=True, quote=False) == ([*every, *short_only], [*every, *short_only, "yt", "shorts"])
    assert filled(short=False, quote=False) == (every, every)


def test_search_words_come_in_the_order_every_video_then_quote():
    profile = {"tags": {"fixed_last": ["yt", "shorts"], "seed_extra": ["facts"], "seed_extra_quote": ["quotes"]}}

    def searched(**kind):
        asked, suggest = asking([])
        top_up_tags(["sea otter"], script="", profile=profile, suggest=suggest, **kind)
        return asked

    # The longest searches are asked first.
    assert searched(quote=True) == ["sea otter facts", "sea otter quotes", "sea otter"]
    assert searched() == searched(quote=False) == ["sea otter facts", "sea otter"]


@pytest.mark.parametrize(
    "tags, video, table, profile",
    [
        (QUOTE_TAGS, QUOTE, QUOTE_SUGGESTIONS, STANDING_PROFILE),
        (OTTER_TAGS, OTTER, OTTER_SUGGESTIONS, FACTS_PROFILE),
        ([], {"script": ""}, {}, {}),
    ],
    ids=["quote", "otter", "no rules"],
)
def test_a_profile_with_only_the_old_keys_behaves_as_before(tags, video, table, profile):
    def run(**kind):
        asked, suggest = asking(table)
        return top_up_tags(tags, **video, profile=profile, suggest=suggest, **kind), asked

    before = run()
    # "seed_extra" and "standing" are for every video, so saying it is a quote or a Short changes nothing.
    assert before == run(short=True) == run(quote=True) == run(short=True, quote=False)
    assert before[0]["tags"][len(before[0]["tags"]) - len(tags[-2:]) :] == tags[-2:]
    # The old keys still apply to a long video; only the fixed tags go.
    long, asked = run(short=False)
    assert asked == before[1]
    assert long["tags"] == before[0]["tags"][: len(before[0]["tags"]) - len(tags[-2:])]
    assert long["added"] == before[0]["added"]


def test_therla_bro_long_video_has_no_fixed_tags_and_the_same_standing_tags():
    standing = THERLA_BRO["tags"]["standing"]
    assert standing == [
        "science facts", "amazing facts", "did you know facts", "facts in english", "science explained",
        "interesting facts",
    ]
    for quote in (False, True):
        long = top_up_tags([], script="", profile=THERLA_BRO, suggest=lambda seed: [], short=False, quote=quote)
        short = top_up_tags([], script="", profile=THERLA_BRO, suggest=lambda seed: [], quote=quote)
        assert long["tags"] == standing
        assert short["tags"] == [*standing, "yt", "shorts"]
        assert long["added"] == short["added"] == [{"tag": tag, "seed": STANDING_SEED} for tag in standing]
        assert long["notes"] == short["notes"]


def test_therla_bro_long_video_is_still_searched_with_facts():
    asked, suggest = asking(OTTER_SUGGESTIONS)
    result = top_up_tags(OTTER_TAGS, **OTTER, profile=THERLA_BRO, suggest=suggest, short=False)
    assert "sea otter facts" in asked and "quotes" not in words_of(asked)
    assert result["tags"][:4] == OTTER_TAGS[:-2]
    assert "sea otter facts" in result["tags"] and 9 <= len(result["tags"]) <= 11
    assert not {"yt", "shorts"} & set(result["tags"])
    assert result["notes"] == [LEFT_OUT, "Added 6 tags from YouTube's search suggestions about this video."]


# --- the creator's own tags, what the review removed, and what is kept back ---

SHORTS_REASON = "a Shorts tag, and this is a long video"
QUOTE_REASON = "a quote tag, and this video is not a quote"
KEEP_BACK_REASON = "names what you asked to keep back"
# The tags the app's package held for the long film on 30 December 2026: six of the eleven are quote tags.
FILM_QUOTE_TAGS = [
    "friends quotes", "friends quotes in english", "relationship quotes", "relationship quotes in english",
    "relationship quotes short", "relationship quotes videos",
]
FILM_OTHER_TAGS = [
    "one-sided relationships", "stop chasing people", "stop chasing someone", "stop texting first",
    "stop texting her first",
]
FILM_TAGS = [*FILM_QUOTE_TAGS, *FILM_OTHER_TAGS]
FILM = {
    "script": (
        "I stopped texting first. For a year I was the one who wrote. It was a one sided relationship, "
        "and I had to stop chasing people who never write back. She never noticed."
    ),
    "titles": ["I Stopped Texting First"],
    "angle": "a one sided relationship and the friend who never texts first",
}
FILM_OFFERED = ["one sided relationship quotes", "one sided relationship shorts", "one sided relationship status"]


def reasons(result):
    return {row["tag"]: row["reason"] for row in result["removed"]}


def test_the_long_film_of_30_december_loses_its_six_quote_tags():
    asked, suggest = asking(FILM_OFFERED)
    result = top_up_tags(FILM_TAGS, **FILM, profile=KIND_OF_LOST, suggest=suggest, short=False, quote=False)
    assert result["tags"] == [*FILM_OTHER_TAGS, "one sided relationship status", "emotional short story"]
    assert not any("quote" in tag for tag in result["tags"])
    assert not {"yt", "shorts"} & words_of(result["tags"])
    assert result["removed"] == [{"tag": tag, "reason": QUOTE_REASON} for tag in FILM_QUOTE_TAGS]
    assert asked and "quotes" not in words_of(asked)
    assert result["notes"] == [
        "Left out 6 quote tags: this video is a story, not a quote.",
        "Added 1 tag from YouTube's search suggestions about this video.",
        "Filled 1 place with this channel's standing tags.",
        TOO_FEW.format("7 topic tags") + ". YouTube suggested nothing else about this video.",
    ]


def test_one_quote_tag_left_out_is_told_as_one():
    tags = ["Relationship Quote", "stop texting first", "relationship quote"]
    result = top_up_tags(tags, script="", profile=KIND_OF_LOST, suggest=lambda seed: [], short=False)
    assert result["tags"] == ["stop texting first", "emotional short story"]
    assert result["removed"] == [{"tag": "relationship quote", "reason": QUOTE_REASON}]
    assert result["notes"][0] == "Left out 1 quote tag: this video is a story, not a quote."


def test_the_same_list_on_a_story_short_keeps_the_arriving_quote_tags():
    asked, suggest = asking(FILM_OFFERED)
    result = top_up_tags(FILM_TAGS, **FILM, profile=KIND_OF_LOST, suggest=suggest, short=True, quote=False)
    assert result["tags"] == [*FILM_TAGS, "yt", "shorts"]
    assert result["removed"] == [] and result["notes"] == []

    # With room left YouTube is asked, and the quote tags of the app's package do not let a quote suggestion in.
    fewer = [*FILM_QUOTE_TAGS[:3], *FILM_OTHER_TAGS[:2]]
    result = top_up_tags(fewer, **FILM, profile=KIND_OF_LOST, suggest=suggest, short=True, quote=False)
    assert asked and "quotes" in words_of(result["tags"])
    assert topic_of(result) == [
        *fewer, "one sided relationship shorts", "one sided relationship status",
        "emotional short story", "emotional shorts",
    ]
    assert "one sided relationship quotes" not in result["tags"]
    assert result["removed"] == []


def test_the_creators_own_quote_tag_stays_on_a_long_story_and_lets_a_quote_suggestion_in():
    own = "friendship quotes"
    result = top_up_tags(
        [own, *FILM_TAGS], **FILM, profile=KIND_OF_LOST, suggest=lambda seed: FILM_OFFERED, short=False, quote=False,
        own=["#Friendship  Quotes"],
    )
    assert result["tags"][0] == own
    assert result["tags"] == [
        own, *FILM_OTHER_TAGS, "one sided relationship quotes", "one sided relationship status", "emotional short story",
    ]
    # The app's six are still left out: the creator typed one quote tag, not seven.
    assert reasons(result) == dict.fromkeys(FILM_QUOTE_TAGS, QUOTE_REASON)
    assert result["notes"][0] == "Left out 6 quote tags: this video is a story, not a quote."


def test_a_quote_keeps_every_arriving_quote_tag_short_or_long():
    for short in (True, False):
        result = top_up_tags(FILM_TAGS, **FILM, profile=KIND_OF_LOST, suggest=lambda seed: [], short=short, quote=True)
        assert result["tags"][: len(FILM_TAGS)] == FILM_TAGS
        assert result["removed"] == []


def test_a_channel_without_quote_words_leaves_arriving_quote_tags_alone():
    result = top_up_tags(FILM_TAGS, **FILM, profile=THERLA_BRO, suggest=lambda seed: [], short=False, quote=False)
    assert result["tags"] == FILM_TAGS
    assert result["removed"] == [] and result["notes"] == []


def test_a_long_video_keeps_the_yt_the_creator_typed_as_its_last_tag():
    tags = ["YT", "#shorts", "wood frog", "frozen frog"]
    result = top_up_tags(
        tags, script="", profile=THERLA_BRO, suggest=lambda seed: [], short=False, own=["yt", "shorts", "wood frog"]
    )
    assert result["tags"] == ["wood frog", "frozen frog", *THERLA_BRO["tags"]["standing"], "yt"]
    assert result["removed"] == [{"tag": "shorts", "reason": SHORTS_REASON}]
    assert result["notes"][0] == "Left out the Shorts tag: this is a long video."
    assert result["added"] == [{"tag": tag, "seed": STANDING_SEED} for tag in THERLA_BRO["tags"]["standing"]]


def test_a_typed_yt_takes_room_in_the_length_budget_and_is_never_dropped():
    tags = [f"{letter * 29} {letter * 29}" for letter in "abcdefghij"]
    result = top_up_tags(["yt", *tags], script="", profile=PROFILE, suggest=lambda seed: [], short=False, own=["yt"])
    assert result["tags"][-1] == "yt"
    assert len(",".join(result["tags"])) <= MAX_TOTAL_LENGTH
    assert result["tags"][:-1] == tags[:7]


def test_the_fixed_last_tags_of_a_long_video_come_from_the_profile():
    profile = {"tags": {**PROFILE["tags"], "fixed_last_long": ["YT", "sea life"], "standing": ["sea life", "yt", "kelp forest"]}}
    for tags in (["sea otter"], ["yt", "sea otter", "sea life", "shorts"]):
        long = top_up_tags(tags, script="mom", profile=profile, suggest=lambda seed: ["sea otter mom", "yt"], short=False)
        assert long["tags"] == ["sea otter", "sea otter mom", "kelp forest", "yt", "sea life"]
        assert [row["tag"] for row in long["removed"]] == [tag for tag in tags if tag == "shorts"]
    # A Short does not read that key.
    short = top_up_tags(["sea otter"], script="mom", profile=profile, suggest=lambda seed: ["sea otter mom"])
    assert short["tags"] == ["sea otter", "sea otter mom", "sea life", "kelp forest", "yt", "shorts"]


@pytest.mark.parametrize("profile", [KIND_OF_LOST, THERLA_BRO], ids=["kind of lost", "therla bro"])
def test_the_real_profiles_put_no_yt_on_a_long_video_when_nobody_typed_it(profile):
    assert not profile["tags"].get("fixed_last_long")
    for tags in (["wood frog"], ["wood frog", "yt", "shorts"]):
        result = top_up_tags(tags, script="", profile=profile, suggest=lambda seed: ["yt", "wood frog yt"], short=False)
        assert result["tags"][0] == "wood frog"
        assert not {"yt", "shorts"} & words_of(result["tags"])
        assert [row["tag"] for row in result["removed"]] == tags[1:]


def test_a_long_video_loses_arriving_shorts_tags_but_not_short_film_or_the_creators_own():
    gone = ["emotional shorts", "YouTube Shorts", "relationship quotes shorts", "shorts"]
    stay = ["emotional short story", "short film", "wood frog"]
    result = top_up_tags([*gone, *stay], script="", profile=PROFILE, suggest=lambda seed: [], short=False)
    assert result["tags"] == stay
    assert reasons(result) == {tag.lower(): SHORTS_REASON for tag in gone}
    assert result["notes"][0] == LEFT_OUT  # one note for the label and the three others

    one = top_up_tags(["emotional shorts", "wood frog"], script="", profile=PROFILE, suggest=lambda seed: [], short=False)
    assert one["tags"] == ["wood frog"]
    assert one["notes"][0] == "Left out the Shorts tag: this is a long video."

    typed = top_up_tags(
        ["emotional shorts", "youtube shorts", "wood frog"], script="", profile=PROFILE, suggest=lambda seed: [],
        short=False, own=["Emotional Shorts"],
    )
    assert typed["tags"] == ["emotional shorts", "wood frog"]
    assert typed["removed"] == [{"tag": "youtube shorts", "reason": SHORTS_REASON}]

    short = top_up_tags([*gone, *stay], script="", profile=PROFILE, suggest=lambda seed: [])
    assert topic_of(short) == ["emotional shorts", "youtube shorts", "relationship quotes shorts", *stay]
    assert short["removed"] == []


def test_a_standing_tag_that_says_shorts_is_not_put_on_a_long_video():
    profile = {"tags": {**PROFILE["tags"], "standing": ["otter shorts", "short film", "sea life"]}}
    long = top_up_tags(["sea otter"], script="", profile=profile, suggest=lambda seed: [], short=False)
    assert long["tags"] == ["sea otter", "short film", "sea life"]
    short = top_up_tags(["sea otter"], script="", profile=profile, suggest=lambda seed: [])
    assert topic_of(short) == ["sea otter", "otter shorts", "short film", "sea life"]


TEXTING = {
    "script": "I stopped texting first. She never noticed, and nobody asked why.",
    "angle": "what happens when you stop texting first",
    "profile": {"tags": {"min": 0, "max": 11}},
}


def texting(offered, **extra):
    result = top_up_tags(["stop texting first"], **TEXTING, suggest=lambda seed: offered, **extra)
    assert result["removed"] == [] and all("Left out" not in note for note in result["notes"])
    return [row["tag"] for row in result["added"]]


def test_a_tag_the_review_removed_is_not_brought_back_by_youtube():
    offered = ["she stopped texting first", "First She Stopped Texting", "why she stopped texting first"]
    assert texting(offered) == ["she stopped texting first"]
    for rejected in (["she stopped texting first"], ["She Stopped  Texting First", ""], "first she stopped texting"):
        assert texting(offered, rejected=rejected) == []
    assert texting(offered, rejected=["stopped caring"]) == ["she stopped texting first"]


def test_a_removed_tag_about_one_person_does_not_hold_back_the_tag_about_another():
    offered = ["she stopped texting first", "i stopped texting first"]
    assert texting(offered, rejected=["she stopped texting first"]) == ["i stopped texting first"]
    assert texting(offered[::-1], rejected=["she stopped texting first"]) == ["i stopped texting first"]
    assert texting(["stopped texting first"], rejected=["she stopped texting first"]) == ["stopped texting first"]
    # Removed without a person in it: every wording of that search stays out.
    assert texting(offered, rejected=["stopped texting first"]) == []


def test_a_removed_tag_is_not_brought_back_as_a_standing_tag_or_in_another_word_order():
    profile = {"tags": {**PROFILE["tags"], "standing": ["sea life", "kelp forest"]}}
    offered = ["mom of a sea otter", "sea otter mom", "sea otter mother"]
    result = top_up_tags(
        ["sea otter"], script="mom", profile=profile, suggest=lambda seed: offered,
        rejected=["Sea Otter Mom", "life sea"],
    )
    assert topic_of(result) == ["sea otter", "sea otter mother", "kelp forest"]
    assert result["removed"] == []
    assert result["notes"][:2] == [
        "Added 1 tag from YouTube's search suggestions about this video.",
        "Filled 1 place with this channel's standing tags.",
    ]


def test_an_arriving_tag_is_not_left_out_for_being_one_the_review_removed():
    result = top_up_tags(["sea otter mom"], script="", profile=PROFILE, suggest=lambda seed: [], rejected=["sea otter mom"])
    assert topic_of(result) == ["sea otter mom"]


KEPT_BACK = ["his mother", "Kabir"]


def test_a_suggestion_that_names_what_is_kept_back_is_not_added():
    offered = ["sea otter mom", "sea otter mothers", "Kabir's sea otter", "sea otter kelp", "sea otter smother"]
    script = "Kabir and his mom saw kelp. Do not smother it."
    assert one_seed(offered, script=script) == [
        "sea otter mom", "sea otter mothers", "kabir's sea otter", "sea otter kelp", "sea otter smother",
    ]
    assert one_seed(offered, script=script, keep_back=KEPT_BACK) == ["sea otter kelp", "sea otter smother"]


def test_a_standing_tag_that_names_what_is_kept_back_is_not_added():
    profile = {"tags": {**PROFILE["tags"], "standing": ["kabir's story", "mother and son", "sea life"]}}
    result = top_up_tags(["sea otter"], script="", profile=profile, suggest=lambda seed: [], keep_back=KEPT_BACK)
    assert topic_of(result) == ["sea otter", "sea life"]
    assert result["removed"] == []
    assert not any("keep back" in note for note in result["notes"])


def test_an_arriving_tag_that_names_what_is_kept_back_is_left_out_unless_the_creator_typed_it():
    tags = ["sea otter", "Kabir and his mother", "mothers day", "smother love", "KABIR", "kabir and his mother"]
    for short in (True, False):
        result = top_up_tags(
            tags, script="", profile=PROFILE, suggest=lambda seed: [], keep_back=[*KEPT_BACK, "", "a", "x", None],
            short=short,
        )
        assert result["tags"][:2] == ["sea otter", "smother love"]
        assert result["removed"] == [
            {"tag": tag, "reason": KEEP_BACK_REASON} for tag in ("kabir and his mother", "mothers day", "kabir")
        ]
        assert result["notes"][0] == "Left out 3 tags that name what you asked to keep back."

    one = top_up_tags(["sea otter", "kabir"], script="", profile=PROFILE, suggest=lambda seed: [], keep_back="Kabir")
    assert one["notes"][0] == "Left out 1 tag that names what you asked to keep back."

    typed = top_up_tags(
        tags, script="", profile=PROFILE, suggest=lambda seed: [], keep_back=KEPT_BACK, own=["kabir and his mother"]
    )
    assert topic_of(typed) == ["sea otter", "kabir and his mother", "smother love"]
    assert typed["removed"] == [
        {"tag": "mothers day", "reason": KEEP_BACK_REASON}, {"tag": "kabir", "reason": KEEP_BACK_REASON},
        {"tag": "kabir and his mother", "reason": "duplicate"},
    ]
    assert typed["notes"][0] == "Left out 2 tags that name what you asked to keep back."


def test_a_kept_back_term_of_several_words_must_appear_as_that_run():
    tags = ["best friend forever", "my best friends", "best old friend", "a friend's best day", "the best"]
    result = top_up_tags(tags, script="", profile=PROFILE, suggest=lambda seed: [], keep_back=["Her  Best Friend"])
    assert topic_of(result) == ["best old friend", "a friend's best day", "the best"]
    assert [row["tag"] for row in result["removed"]] == ["best friend forever", "my best friends"]


def test_only_the_first_twenty_kept_back_terms_are_read():
    assert channel_tags.MAX_KEEP_BACK == 20
    terms = ["a", "", *[f"name{number}x" for number in range(21)]]
    tags = ["name0x", "name19x", "name20x"]
    result = top_up_tags(tags, script="", profile=PROFILE, suggest=lambda seed: [], keep_back=terms)
    assert topic_of(result) == ["name20x"]


def test_an_empty_or_one_letter_kept_back_term_is_not_read_and_a_small_word_alone_is():
    def kept(terms):
        tags = ["a day at sea", "stop texting her first", "x ray"]
        return topic_of(top_up_tags(tags, script="", profile=PROFILE, suggest=lambda seed: [], keep_back=terms))

    assert kept(["", " ", "a", "x", "!", None, 7]) == ["a day at sea", "stop texting her first", "x ray"]
    assert kept(["the a"]) == ["a day at sea", "stop texting her first", "x ray"]  # "the" in front, "a" too short
    # The creator wrote only "her": that is the term, not a word in front of one.
    assert kept(["Her"]) == ["a day at sea", "x ray"]
    assert kept({"her": 1}) == kept(None) == ["a day at sea", "stop texting her first", "x ray"]


def test_the_new_things_left_empty_change_nothing():
    for tags, video, table, profile in (
        (QUOTE_TAGS, QUOTE, QUOTE_SUGGESTIONS, STANDING_PROFILE), (OTTER_TAGS, OTTER, OTTER_SUGGESTIONS, FACTS_PROFILE),
    ):
        for short in (True, False):
            before = top_up_tags(tags, **video, profile=profile, suggest=fake(table), short=short)
            after = top_up_tags(
                tags, **video, profile=profile, suggest=fake(table), short=short, own=[], rejected=None, keep_back=(),
            )
            assert before == after
