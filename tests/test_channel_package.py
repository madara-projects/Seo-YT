import copy
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest
from pydantic import ValidationError

from tests.test_channel_description import HEAVY, LONGEST_SCRIPT, timed
from win_engine.analysis import channel_package as module
from win_engine.analysis.channel_package import (
    build_channel_package,
    channel_rules_text,
    channel_uploads,
    with_channel_package,
    with_channel_rules,
)
from win_engine.analysis.channel_profiles import KIND_OF_LOST, THERLA_BRO
from win_engine.analysis.channel_titles import THE_TOOL
from win_engine.analysis.timing_ideas import build_timing_ideas
from win_engine.core.schemas import AnalyzeRequest, AnalyzeUploadResponse

LOST = {"channel_id": "UCzU9GK79bxzBfBYrc_D9jjg", "channel_title": "Kind of Lost"}
THERLA = {"target_channel": "Therla Bro"}
OTHER = {"channel_id": "UCother", "channel_title": "Some Other Channel"}
QUOTE = "Peace is not when they stop calling. It's when your heart stops running."
SCRIPT = (
    "Your phone lights up with an old name. For months your heart ran to the door every time it rang. "
    f"Tonight you let it ring and finish your tea. {QUOTE}"
)
CREDITS = "Music: Quiet Strings by A. Composer (CC BY 4.0)"
PACKAGE = {
    "title": QUOTE,
    "title_variants": ["Does an old name still make your heart race?", "The night an old name stopped hurting"],
    "description": "An old name lights up the phone, and this time the tea stays warm.\n\nA short story about letting go.",
    "tags": ["peace quotes", "letting go", "moving on quotes", "yt", "shorts"],
    "hashtags": ["#peace", "#lettinggo", "#quotes"],
    "upload_timing": {"timezone": "Asia/Kolkata", "has_reliable_pattern": False},
    "description_footer": "",
}
VIDEOS = [
    {"published_at": "2026-12-20T16:30:00Z", "views": 1200, "title": "First"},
    {"published_at": "2026-12-21T16:40:00Z", "views": 1300, "title": "Second"},
]
NOW = datetime(2026, 12, 30, 9, 0, tzinfo=timezone.utc)


STORY_NOTE = "Read as a story, not a quote, so this channel's own quote tags and #quotes were not added."
# Said only when the card does show a quote tag or #quotes: they came from somewhere else.
STORY_NOTE_SHOWN = f"{STORY_NOTE} The ones shown came with the checked package or are your own."
QUOTE_NOTE = "Read as a quote Short, so this channel's quote tags and #quotes were added where there was room."
LONG_NOTE = "This is a long video by the length you gave, so no Shorts tags and no #shorts were added."
LONG_BY_FORMAT_NOTE = ("Read as a long video because of the format you chose (no length was given), "
                       "so no Shorts tags and no #shorts were added.")
UNSTATED_NOTE = "No length and no format were given, so this is read as a Short."


def silent(seed):
    return []


@pytest.fixture(autouse=True)
def no_lookups(monkeypatch):
    """No test here may ask YouTube for suggestions, see another test's upload list, or read the real clock."""
    monkeypatch.setattr("win_engine.analysis.channel_tags._default_suggest", lambda *args, **kwargs: silent)
    monkeypatch.setattr(module, "_UPLOADS", {})
    monkeypatch.setattr(module, "_now", lambda: NOW)


def build(package=PACKAGE, channel=LOST, **fields):
    fields = {"script": SCRIPT, "exact_quote": QUOTE, "videos": VIDEOS, "suggest": silent, **fields}
    return build_channel_package(package, channel=channel, **fields)


def fail(*args, **kwargs):
    raise RuntimeError("broken step")


# --- the channel's rules for the writer ---

@pytest.mark.parametrize("channel", [None, {}, OTHER])
def test_a_channel_without_a_profile_keeps_the_creators_constraints(channel):
    assert channel_rules_text(channel) == ""
    assert with_channel_rules("No music names.", channel) == "No music names."
    assert with_channel_rules("", channel) == ""


@pytest.mark.parametrize("channel, profile", [(LOST, KIND_OF_LOST), (THERLA, THERLA_BRO)])
def test_the_channels_title_rules_follow_the_creators_constraints(channel, profile):
    rules = channel_rules_text(channel)
    assert rules.startswith(profile["title_rules"])
    # The title rule, then the description rule when the channel has one.
    assert rules == " ".join(filter(None, [profile["title_rules"], profile.get("description_rules", "")]))
    joined = with_channel_rules("No music names.", channel)
    assert joined == f"No music names. {rules}"
    assert with_channel_rules("", channel) == rules
    assert with_channel_rules(joined, channel) == joined


def test_the_joined_constraints_never_pass_the_limit():
    rules = channel_rules_text(LOST)
    room = 1000 - len(rules) - 1
    assert len(with_channel_rules("a" * room, LOST)) == 1000
    # One character more: the description rule is left off, the title rule stays.
    title_rule = KIND_OF_LOST["title_rules"]
    assert with_channel_rules("a" * (room + 1), LOST) == f"{'a' * (room + 1)} {title_rule}"
    title_room = 1000 - len(title_rule) - 1
    assert len(with_channel_rules("a" * title_room, LOST)) == 1000
    assert with_channel_rules("a" * (title_room + 1), LOST) == "a" * (title_room + 1)
    assert with_channel_rules("a" * 1000, LOST) == "a" * 1000
    assert with_channel_rules("Short.", LOST, limit=20) == "Short."


def test_what_is_kept_back_is_told_to_the_writer_before_the_channels_rules():
    told = with_channel_rules("No music names.", LOST, keep_back="his mother, Kabir, the call")
    assert told == f"No music names. Do not name or describe: mother, Kabir, call. {channel_rules_text(LOST)}"
    assert with_channel_rules(told, LOST, keep_back="his mother, Kabir, the call") == told
    assert with_channel_rules("", LOST, keep_back=" , ") == channel_rules_text(LOST)
    # A channel without a profile has no channel package, so nothing is added.
    assert with_channel_rules("No music names.", OTHER, keep_back="Kabir") == "No music names."


# --- the whole package ---

@pytest.mark.parametrize("package, channel", [
    (PACKAGE, None), (PACKAGE, {}), (PACKAGE, OTHER), (None, LOST), ("text", LOST), ([], LOST),
])
def test_there_is_no_channel_package_without_a_profile_or_a_package(package, channel):
    assert build(package, channel) == {}


def test_the_story_channels_package_has_every_part():
    before = copy.deepcopy(PACKAGE)
    result = build(credits=CREDITS, sources="A sleep study, 2024")
    assert PACKAGE == before
    assert result["profile"] == {"key": "kind_of_lost", "name": "Kind of Lost", "timezone": "Asia/Kolkata"}
    assert result["title"] == result["titles"][0]
    assert len(result["origins"]) == len(result["titles"]) >= 3
    assert len(result["title"]) <= 50
    # SCRIPT is a story that ends on a quote, so it is not read as a quote Short.
    assert (result["format"], result["quote"]) == ("short", False)
    # The checked package brought "peace quotes" and #quotes, and the note says where they came from.
    assert result["notes"] == [*KIND_OF_LOST["notes"], STORY_NOTE_SHOWN]
    assert result["description_left_out"] == []
    description = result["description"]
    assert description.startswith(QUOTE)
    assert description.endswith(CREDITS)
    assert "Sources: A sleep study, 2024" in description
    assert len(result["hashtags"]) == 3 and all(tag in description for tag in result["hashtags"])
    timing = result["timing_ideas"]
    assert [slot["time_local"] for slot in timing["slots"]] == ["22:00"]  # the one planned time; no hour is ranked
    assert timing["plan"] and timing["verdict"]
    assert timing["uploads_per_day"] == 1 and timing["evidence_videos"] == 2


def test_the_whole_quote_is_moved_down_on_the_story_channel():
    result = build()
    moved = [row["title"] for row in result["moved_down"]]
    assert any(title.startswith(QUOTE.rstrip(".")) for title in moved)
    assert result["title"] not in moved
    assert result["titles"][-1] in moved


def test_the_tags_end_on_yt_and_shorts_without_repeats():
    package = {**PACKAGE, "tags": ["yt", "Peace Quotes", "peace quotes", "shorts", "letting go"]}
    tags = build(package)["tags"]
    assert tags[-2:] == ["yt", "shorts"]
    assert tags[:2] == ["peace quotes", "letting go"]
    assert len({tag.lower() for tag in tags}) == len(tags)


def test_search_suggestions_come_from_the_function_that_was_passed():
    asked = []

    def suggest(seed):
        asked.append(seed)
        return ["letting go quotes in english", "letting go and moving on"] if "letting go" in seed else []

    result = build(suggest=suggest)
    assert asked
    assert result["tags_added"][0]["tag"] == "letting go and moving on"
    assert "letting go and moving on" in result["tags"]
    # The story is not a quote, and the creator typed no quote tag: a quote suggestion is not added,
    # although the checked package's own tags say "quotes".
    assert "letting go quotes in english" not in result["tags"]
    typed = build(suggest=suggest, tag_ideas="peace quotes")
    assert "letting go quotes in english" in typed["tags"]


def test_the_creators_title_ideas_come_first():
    result = build(title_ideas="- Who still makes your phone heavy?\n\n  Would you let it ring?  \nwould you let it ring?")
    assert result["origins"][:2] == ["your idea", "your idea"]
    assert "your idea" not in result["origins"][2:]
    assert result["titles"][0].startswith("Who still makes your phone heavy?")
    assert result["titles"][1].startswith("Would you let it ring?")
    assert len(result["origins"]) == len(result["titles"])


def test_the_creators_tags_come_first_and_a_note_says_so():
    result = build(tag_ideas="healing quotes, self worth\nyt, Shorts, healing quotes")
    assert result["tags"][:3] == ["healing quotes", "self worth", "peace quotes"]
    assert result["tags"][-2:] == ["yt", "shorts"]
    assert result["tags"].count("yt") == result["tags"].count("shorts") == 1
    assert result["tag_notes"][0] == "Your own 2 tags come first."
    assert build(tag_ideas="healing quotes")["tag_notes"][0] == "Your own 1 tag comes first."
    assert not any("Your own" in note for note in build()["tag_notes"])


@pytest.mark.parametrize("ideas", [
    "#yt, #shorts, healing quotes", " # Healing Quotes , #", "#healing quotes, healing quotes", "healing quotes, " + "a" * 101,
])
def test_the_note_counts_only_the_creators_tags_that_are_kept(ideas):
    result = build(tag_ideas=ideas)
    assert result["tags"][:2] == ["healing quotes", "peace quotes"]
    assert result["tags"][-2:] == ["yt", "shorts"]
    assert result["tag_notes"][0] == "Your own 1 tag comes first."


@pytest.mark.parametrize("ideas", ["#yt, #Shorts", "yt\nshorts", "#, ,", "a" * 101])
def test_there_is_no_note_when_none_of_the_creators_tags_is_left(ideas):
    result = build(tag_ideas=ideas)
    assert result["tags"] == build()["tags"]
    assert not any("Your own" in note for note in result["tag_notes"])


def test_repeated_own_tags_do_not_take_places():
    own = [f"own tag {number}" for number in range(11)]
    result = build(tag_ideas=", ".join(f"#{tag}, {tag}" for tag in own))
    assert result["tags"] == [*own, "yt", "shorts"]
    assert result["tag_notes"][0] == "Your own 11 tags come first."


@pytest.mark.parametrize("own_count", [3, 11, 14])
def test_own_and_app_tags_together_stay_within_the_profiles_most(own_count):
    own = [f"own tag {number}" for number in range(own_count)]
    package = {**PACKAGE, "tags": [f"app tag {number}" for number in range(10)] + ["yt", "shorts"]}
    result = build(package, tag_ideas=", ".join(own))
    most = KIND_OF_LOST["tags"]["max"]
    kept = min(own_count, most)
    assert result["tags"][-2:] == ["yt", "shorts"]
    assert len(result["tags"][:-2]) == most
    assert result["tags"][:kept] == own[:kept]
    assert result["tag_notes"][0] == f"Your own {kept} tags come first."


def test_a_planned_number_of_uploads_replaces_the_profiles_own():
    assert build(uploads_per_day=3)["timing_ideas"]["uploads_per_day"] == 3


def test_a_nearly_empty_package_still_gets_an_answer():
    result = build({}, script="", exact_quote="", videos=None)
    assert result["title"] == "" and result["titles"] == result["origins"] == []
    assert result["tags"][-2:] == ["yt", "shorts"]
    assert result["timing_ideas"]["evidence_videos"] == 0


def test_the_science_channel_puts_a_question_first():
    package = {**PACKAGE, "title": "Penguin dads keep their eggs warm",
               "title_variants": ["How does a penguin dad keep his egg alive?"]}
    script = "How does a penguin dad keep his egg alive? He holds it on his feet, off the ice."
    result = build(package, THERLA, script=script, exact_quote="")
    assert result["profile"]["key"] == "therla_bro"
    assert result["title"].startswith("How Does a Penguin Dad Keep His Egg Alive?")
    assert result["tags"][-2:] == ["yt", "shorts"]


# --- one broken step ---

@pytest.mark.parametrize("step, note, kept", [
    ("channel_titles.style_titles", "titles could not be shaped", {"title": QUOTE}),
    ("channel_tags.top_up_tags", "tag list could not be filled", {"tags": PACKAGE["tags"], "tags_added": []}),
    ("channel_description.build_description", "description could not be arranged",
     {"description": PACKAGE["description"], "hashtags": PACKAGE["hashtags"]}),
    ("timing_ideas.build_timing_ideas", "posting-time plan could not be made", {}),
])
def test_a_broken_step_leaves_the_other_parts_and_a_note(monkeypatch, step, note, kept):
    whole = build()
    monkeypatch.setattr(f"win_engine.analysis.{step}", fail)
    result = build()
    assert sum(note in line for line in result["notes"]) == 1
    assert len(result["notes"]) == len(whole["notes"]) + 1
    for key, value in kept.items():
        assert result[key] == value
    own_keys = {
        "channel_titles.style_titles": {"title", "titles", "origins", "moved_down", "title_notes",
                                        "tags", "tags_added", "tag_notes"},  # the tag step reads the titles
        "channel_tags.top_up_tags": {"tags", "tags_added", "tag_notes"},
        "channel_description.build_description": {"description", "hashtags", "description_notes"},
        "timing_ideas.build_timing_ideas": {"timing_ideas"},
    }[step] | {"notes"}
    for key in set(whole) - own_keys:
        assert result[key] == whole[key]
    # Every key is there whichever step failed: the screen reads them without asking first.
    assert set(result) == set(whole) == PACKAGE_KEYS


PACKAGE_KEYS = {"description_left_out", "profile", "format", "quote", "title", "titles", "origins", "moved_down", "title_notes", "tags", "tags_added", "tag_notes",
                "description", "hashtags", "description_notes", "timing_ideas", "notes"}


def test_a_broken_title_step_names_the_app_as_the_origin_of_every_title(monkeypatch):
    monkeypatch.setattr("win_engine.analysis.channel_titles.style_titles", fail)
    result = build()
    assert result["titles"] == [PACKAGE["title"], *PACKAGE["title_variants"]]
    # One origin for each title, and the one the screen shows for the app's own titles.
    assert result["origins"] == [THE_TOOL] * 3 == ["the tool"] * 3
    assert module._APP_TITLE_ORIGIN == THE_TOOL
    assert result["moved_down"] == [] and result["title_notes"] == []
    assert set(result["origins"]) <= set(build()["origins"])
    nothing = build({})
    assert nothing["titles"] == nothing["origins"] == []


def test_a_broken_timing_step_leaves_an_empty_plan_not_a_missing_one(monkeypatch):
    monkeypatch.setattr("win_engine.analysis.timing_ideas.build_timing_ideas", fail)
    result = build()
    assert result["timing_ideas"] == {}
    assert result["notes"][-1] == "The posting-time plan could not be made."


def test_every_step_broken_still_gives_every_key(monkeypatch):
    for step in ("channel_titles.style_titles", "channel_tags.top_up_tags", "channel_description.build_description",
                 "timing_ideas.build_timing_ideas"):
        monkeypatch.setattr(f"win_engine.analysis.{step}", fail)
    result = build()
    assert set(result) == PACKAGE_KEYS
    assert len(result["origins"]) == len(result["titles"]) == 3
    assert result["timing_ideas"] == {}
    assert len(result["notes"]) == len(KIND_OF_LOST["notes"]) + 1 + 4  # the story note, then one for each step


# --- when the plan starts ---

def plan(result):
    return result["timing_ideas"]["plan"]


def test_the_plan_says_from_tomorrow_only_when_the_time_is_given():
    plain, dated = build(), build(now=NOW)
    assert plan(plain)[0] == "Publish at 22:00 (Night), India time."
    assert plan(dated)[0] == "From tomorrow, publish at 22:00 (Night), India time."
    assert plan(dated)[1:] == plan(plain)[1:]
    for key in PACKAGE_KEYS - {"timing_ideas"}:
        assert dated[key] == plain[key]
    # Only that the time is known matters, not what it is.
    assert build(now=NOW + timedelta(days=400, hours=13)) == dated


def test_building_a_package_never_reads_the_clock(monkeypatch):
    monkeypatch.setattr(module, "_now", fail)
    assert "tomorrow" not in " ".join(plan(build()))


def test_the_answer_dates_its_plan_with_the_clock(uploads, monkeypatch):
    seen = []

    def spy(*args, **fields):
        seen.append(fields["now"])
        return build_timing_ideas(*args, **fields)

    monkeypatch.setattr("win_engine.analysis.timing_ideas.build_timing_ideas", spy)
    first = with_channel_package(PACKAGE, payload=payload(), channel=LOST, settings=None)
    assert seen == [NOW]
    assert plan(first["channel_package"])[0] == "From tomorrow, publish at 22:00 (Night), India time."
    # The same answer whatever the clock says.
    monkeypatch.setattr(module, "_now", lambda: NOW + timedelta(days=400, hours=13))
    assert with_channel_package(PACKAGE, payload=payload(), channel=LOST, settings=None) == first


def test_the_clock_is_the_real_one_in_utc(monkeypatch):
    monkeypatch.undo()  # the real clock, only here
    before = datetime.now(timezone.utc)
    now = module._now()
    assert now.tzinfo is timezone.utc
    assert before <= now <= datetime.now(timezone.utc)


# --- time: a script may be 12,000 characters of anything ---

BARE = {"title": "", "description": "", "tags": [], "hashtags": []}
# The cases named in the review, and the two that were slowest before: joined hashtags and marks without a space.
SLOW_SCRIPTS = {name: HEAVY[name] for name in (
    "marks without a space", "one long word", "full stops", "line breaks", "only the sign", "emoji",
    "one letter sentences", "joined", "joined, with commas and spaces", "dandas", "marks and closing quotes",
    "spaces inside", "emoji and a word",
)}


def test_the_slow_script_of_the_review_is_as_long_as_a_script_may_be():
    assert SLOW_SCRIPTS["marks without a space"] == "!?" * 6000
    assert all(len(script) <= LONGEST_SCRIPT + 14 for script in SLOW_SCRIPTS.values())
    assert AnalyzeRequest(script="a" * LONGEST_SCRIPT).script
    with pytest.raises(ValidationError):
        AnalyzeRequest(script="a" * (LONGEST_SCRIPT + 1))


@pytest.mark.parametrize("script", SLOW_SCRIPTS.values(), ids=SLOW_SCRIPTS.keys())
@pytest.mark.parametrize("channel", [LOST, THERLA], ids=["story", "science"])
def test_a_long_script_of_anything_gets_its_package_in_time(script, channel):
    build(channel=channel)  # the steps are loaded on first use; that is not what is timed
    # With an empty package the script itself feeds the lead and the titles: this took six seconds for "!?" * 6000.
    bare = timed(build, BARE, channel, script=script, exact_quote="")
    ordinary = timed(build, PACKAGE, channel, script=script)
    everywhere = timed(
        build, {**PACKAGE, "title": script[:200], "title_variants": [script[-200:]], "description": script[:5000],
                "tags": [script[:60]], "hashtags": [script[:60]]},
        channel, script=script, exact_quote=script[:2000], on_screen_text=script[:2000], unique_angle=script[:300],
        description_line=script[:300], description_facts=script[:1500], sources=script[:2000], credits=script[:2000],
        title_ideas=script[:600], tag_ideas=script[:600],
    )
    for result in (bare, ordinary, everywhere):
        assert set(result) == PACKAGE_KEYS
        # No step gave up: a step that fails leaves its own note after the profile's.
        assert len(result["notes"]) == len(build(channel=channel)["notes"])


# --- joining it to the answer ---

def payload(**fields):
    return SimpleNamespace(**{"script": SCRIPT, "exact_quote": QUOTE, "region": "india", "language": "english", **fields})


@pytest.fixture
def uploads(monkeypatch):
    calls = []

    def fake(channel_id, settings, **kwargs):
        calls.append((channel_id, settings))
        return VIDEOS

    monkeypatch.setattr(module, "channel_uploads", fake)
    return calls


@pytest.mark.parametrize("package", [None, "text", ["a"]])
def test_an_answer_that_is_not_a_package_is_returned_as_it_is(uploads, package):
    assert with_channel_package(package, payload=payload(), channel=LOST, settings=None) is package
    assert uploads == []


@pytest.mark.parametrize("channel", [None, {}, OTHER])
def test_a_channel_without_a_profile_gets_an_empty_channel_package(uploads, channel):
    result = with_channel_package(PACKAGE, payload=payload(), channel=channel, settings=None)
    assert result == {**PACKAGE, "channel_package": {}}
    assert "channel_package" not in PACKAGE
    assert uploads == []


def test_the_answer_carries_the_channel_package_made_from_the_request(uploads):
    before = copy.deepcopy(PACKAGE)
    settings = object()
    request = payload(credits=CREDITS, sources="A sleep study, 2024", description_line="For anyone still waiting.",
                      uploads_per_day=3, title_ideas="Would you let it ring?", tag_ideas="healing quotes")
    result = with_channel_package(PACKAGE, payload=request, channel=LOST, settings=settings)
    assert PACKAGE == before
    assert {key: result[key] for key in PACKAGE} == PACKAGE
    assert uploads == [(LOST["channel_id"], settings)]
    made = result["channel_package"]
    assert made["origins"][0] == "your idea" and made["titles"][0].startswith("Would you let it ring?")
    assert made["tags"][0] == "healing quotes" and made["tags"][-2:] == ["yt", "shorts"]
    for text in (CREDITS, "Sources: A sleep study, 2024", "For anyone still waiting."):
        assert text in made["description"]
    assert made["timing_ideas"]["uploads_per_day"] == 3
    assert made["timing_ideas"]["evidence_videos"] == len(VIDEOS)


@pytest.mark.parametrize("language, video_language, expected", [
    ("auto", "tamil", "tamil"), (" Auto ", "tamil", "tamil"), ("english", "tamil", "english"), ("auto", "", "english"),
    ("", "tamil", "english"),
])
def test_the_auto_language_is_the_videos_own(uploads, monkeypatch, language, video_language, expected):
    seen = {}
    monkeypatch.setattr(module, "build_channel_package", lambda package, **fields: seen.update(fields) or {})
    with_channel_package(PACKAGE, payload=payload(language=language, video_language=video_language),
                         channel=LOST, settings=None)
    assert seen["language"] == expected


def test_a_channel_known_by_name_reads_the_profiles_uploads(uploads):
    with_channel_package(PACKAGE, payload=payload(), channel=THERLA, settings=None)
    assert [channel_id for channel_id, _ in uploads] == THERLA_BRO["channel_ids"]


def test_the_saved_footer_is_used_only_without_credits(uploads):
    package = {**PACKAGE, "description_footer": "Follow for more small stories."}

    def description(**fields):
        return with_channel_package(package, payload=payload(**fields), channel=LOST,
                                    settings=None)["channel_package"]["description"]

    assert description(credits="").endswith("Follow for more small stories.")
    assert description().endswith("Follow for more small stories.")
    assert description(credits=CREDITS).endswith(CREDITS)
    assert "Follow for more" not in description(credits=CREDITS)


@pytest.mark.parametrize("broken", ["build_channel_package", "channel_uploads"])
def test_the_package_goes_out_when_the_channel_package_fails(uploads, monkeypatch, broken):
    monkeypatch.setattr(module, broken, fail)
    before = copy.deepcopy(PACKAGE)
    result = with_channel_package(PACKAGE, payload=payload(), channel=LOST, settings=None)
    assert result == {**before, "channel_package": {}}
    assert PACKAGE == before


# --- the public upload list ---

class FakeClient:
    rows: list = []
    error: Exception | None = None
    calls: list = []

    def __init__(self, *args, **kwargs):
        pass

    def list_channel_videos(self, channel_id, max_results=50):
        FakeClient.calls.append(channel_id)
        if FakeClient.error:
            raise FakeClient.error
        return FakeClient.rows


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setattr("win_engine.ingestion.youtube_client.YouTubeClient", FakeClient)
    FakeClient.rows, FakeClient.error, FakeClient.calls = [], None, []
    return FakeClient


SETTINGS = SimpleNamespace(youtube_api_key_pool=["test"], request_timeout_seconds=1)


def test_public_uploads_are_read_once_and_kept(client):
    client.rows = [
        {"published_at": "2026-12-20T16:30:00Z", "view_count": "1200", "title": "First"},
        {"published_at": "2026-12-21T16:30:00Z", "view_count": None, "title": None},
        {"published_at": "", "view_count": 5, "title": "No time"}, "not a row",
    ]
    expected = [
        {"published_at": "2026-12-20T16:30:00Z", "views": 1200, "title": "First"},
        {"published_at": "2026-12-21T16:30:00Z", "views": None, "title": ""},
    ]
    assert channel_uploads("UCone", SETTINGS) == expected
    channel_uploads("UCone", SETTINGS).clear()
    assert channel_uploads("UCone", SETTINGS) == expected
    assert client.calls == ["UCone"]


def test_changing_an_answer_does_not_change_the_kept_list(client):
    client.rows = [{"published_at": "2026-12-20T16:30:00Z", "view_count": 1, "title": "First"}]
    for _ in range(3):  # the first answer comes from YouTube, the others from the kept list
        videos = channel_uploads("UCone", SETTINGS)
        assert videos == [{"published_at": "2026-12-20T16:30:00Z", "views": 1, "title": "First"}]
        videos[0]["views"] = 0
        videos.clear()
    assert client.calls == ["UCone"]


def test_uploads_that_cannot_be_read_are_an_empty_list_and_are_tried_again(client):
    assert channel_uploads("", SETTINGS) == [] and client.calls == []
    client.error = RuntimeError("quota")
    assert channel_uploads("UCone", SETTINGS) == []
    client.error, client.rows = None, [{"published_at": "2026-12-20T16:30:00Z", "view_count": 1, "title": "First"}]
    assert len(channel_uploads("UCone", SETTINGS)) == 1


# --- the request and the answer ---

LIMITS = {"description_line": 300, "description_facts": 1500, "sources": 2000, "credits": 2000,
          "title_ideas": 600, "tag_ideas": 600}


def test_the_new_request_fields_are_optional():
    request = AnalyzeRequest(script="A short script.")
    assert all(getattr(request, field) == "" for field in LIMITS)
    assert request.uploads_per_day == 0


@pytest.mark.parametrize("field, limit", LIMITS.items())
def test_a_request_field_is_accepted_up_to_its_limit(field, limit):
    assert getattr(AnalyzeRequest(script="A short script.", **{field: "a" * limit}), field) == "a" * limit
    with pytest.raises(ValidationError):
        AnalyzeRequest(script="A short script.", **{field: "a" * (limit + 1)})


def test_uploads_a_day_run_from_none_to_six():
    assert [AnalyzeRequest(script="A short script.", uploads_per_day=count).uploads_per_day for count in (0, 6)] == [0, 6]
    for count in (-1, 7):
        with pytest.raises(ValidationError):
            AnalyzeRequest(script="A short script.", uploads_per_day=count)


def test_the_answer_has_a_place_for_the_channel_package():
    assert AnalyzeUploadResponse.model_fields["channel_package"].get_default(call_default_factory=True) == {}


# --- a long video, a story and a quote (31 December 2026) ---

# A story with the SHAPE of the film of 30 December, written for these tests (the film itself is the
# owner's and is not in this repository): a long narrated story, words on screen, no typed quote, and
# two people who are first named in the MIDDLE, not at the end. The first fix was tested on a
# ten-sentence story that named them in its last sentence, and passed while the real film failed.
_BEFORE = [
    "For three years I wrote to her first.", "Every morning I sent the first message.", "She answered when she had time.",
    "I told my friends she was busy.", "They stopped asking about her.", "So I ran a test.",
    "Thirty days without writing to anyone first.", "The first day my phone stayed dark.", "The second day too.",
    "I checked it at lunch.", "I checked it before I slept.", "By the weekend I had stopped charging it at night.",
    "I counted the names I used to write to.", "Eleven of them.", "Not one asked where I was.",
    "I muted the chat and unmuted it again.", "I read our old messages like a book I had already finished.",
    "On day twelve I walked to work without my phone.", "On day fifteen I cooked for one and ate at the window.",
    "The quiet was not peace yet.", "It was only quiet.",
]
_MIDDLE = [
    "Then I looked at who had written to me.", "My mother had sent a message every morning before work.",
    "Have you eaten, she asked, every single day.", "And Kabir, from school, had sent a photo of our old classroom.",
    "I had left both of them on read for a year.",
]
_AFTER = [
    "Day twenty came and went.", "She did not notice.", "I started answering the messages I had ignored.",
    "It felt strange to be the one who replied.", "On day twenty-two she wrote one word.", "Hey.",
    "I looked at it for a long time.", "I did not feel what I had expected to feel.", "I put the phone down.",
    "I went for a walk.", "The street was loud and ordinary.", "I bought tea at a stall I did not know.",
    "I sat on the kerb and drank it.", "Nobody was waiting for me to arrive first.", "That night I slept early.",
    "I did not check the screen.", "I had been in a waiting room and called it love.",
    "This time I was the one who went first, to the right people.", "Who writes to you first?",
]
FILM = " ".join([*_BEFORE, *_MIDDLE, *_AFTER])
ON_SCREEN = "WHO WRITES TO YOU FIRST?"
REVEAL = "In the end it was his mother, with her message every morning, and his school friend Kabir who had been there all along."
# The tags of the film's own package of 30 December: six quote tags, written by the keyword search.
QUOTE_TAGS = ["friends quotes", "friends quotes in english", "relationship quotes", "relationship quotes in english",
              "relationship quotes short", "relationship quotes videos"]
STORY_TAGS = ["one-sided relationships", "stop chasing people", "stop chasing someone", "stop texting first",
              "stop texting her first"]
FILM_PACKAGE = {
    "title": "I stopped writing first",
    "title_variants": ["Who notices when you stop writing first?", "The month my phone stayed dark"],
    "description": ("If you stopped writing first, who would still write to you?\n\n"
                    "A young man runs a test for thirty days: he writes to nobody first. " + REVEAL),
    "tags": [*QUOTE_TAGS, *STORY_TAGS],
    "hashtags": ["#relationships", "#quotes", "#mother", "#friendship"],
    "upload_timing": {"timezone": "Asia/Kolkata", "has_reliable_pattern": False},
    # What the app's own review removed before the package reached the channel step.
    "generation_quality": {"warnings": [
        {"code": "irrelevant_tag", "field": "tags", "tag": "she stopped texting first", "removed": True},
        {"code": "duplicate_tag", "field": "tags", "tag": "stop chasing people"},
    ]},
}


def suggestions(seed):
    return [f"{seed} quotes", "one sided relationship quotes", "friends quotes", "she stopped texting first",
            "stop texting first status", "relationship shorts"]


def film(**fields):
    fields = {"script": FILM, "exact_quote": "", "on_screen_text": ON_SCREEN, "suggest": suggestions, **fields}
    return build(FILM_PACKAGE, **fields)


def test_the_test_film_names_its_two_people_in_the_middle():
    sentences = [*_BEFORE, *_MIDDLE, *_AFTER]
    first = min(at for at, sentence in enumerate(sentences) if "mother" in sentence or "Kabir" in sentence)
    assert len(sentences) >= 40 and 0.4 < first / len(sentences) < 0.6
    assert not any("mother" in sentence or "Kabir" in sentence for sentence in _AFTER[-len(sentences) // 4:])


def test_a_long_story_film_gets_no_shorts_labels_no_quote_tags_no_fireworks_and_no_reveal():
    result = film(short=False)
    assert (result["format"], result["quote"]) == ("long", False)
    assert result["notes"] == [*KIND_OF_LOST["notes"], LONG_NOTE, STORY_NOTE]
    # 1. The six quote tags the checked package brought are gone, and none was added.
    assert result["tags"][:5] == STORY_TAGS
    assert not any("quote" in tag for tag in result["tags"])
    assert "Left out 6 quote tags: this video is a story, not a quote." in result["tag_notes"]
    assert not any("quote" in row["tag"] or "quotes" in row["seed"].split() for row in result["tags_added"])
    # A tag the app's own review had removed is not brought back by a suggestion.
    assert "she stopped texting first" not in result["tags"]
    # 2. No Shorts label, typed or suggested.
    assert not {"yt", "shorts", "emotional shorts", "relationship shorts"} & set(result["tags"])
    assert "#shorts" not in result["hashtags"] and "#shorts" not in result["description"].lower()
    assert "#quotes" not in result["hashtags"]
    assert "Left out #quotes: this video is a story, not a quote." in result["description_notes"]
    # 3. The script's "tea" chooses no emoji.
    assert result["titles"] and all(title.endswith("💔") for title in result["titles"])
    # 4. The description does not say who had been writing, the card shows what went, and #mother is gone.
    assert "Kabir" not in result["description"] and "mother" not in result["description"].lower()
    assert result["description_left_out"] == [REVEAL]
    assert "Left out 1 sentence that tells how the film ends." in result["description_notes"]
    assert "A young man runs a test for thirty days: he writes to nobody first." in result["description"]
    assert "#mother" not in result["hashtags"] and "#relationships" in result["hashtags"]


def test_the_same_story_as_a_short_keeps_what_the_checked_package_brought_and_says_so():
    result = film()
    assert (result["format"], result["quote"]) == ("short", False)
    # The channel added no quote tag; the ones the checked package brought stay, and the note says so.
    assert result["notes"] == [*KIND_OF_LOST["notes"], STORY_NOTE_SHOWN]
    assert set(QUOTE_TAGS) & set(result["tags"])
    assert not any("quote" in row["tag"] for row in result["tags_added"])
    assert result["tags"][-2:] == ["yt", "shorts"]
    assert result["hashtags"][0] == "#shorts"
    assert "Kabir" not in result["description"]


def test_a_story_short_without_any_quote_tag_gets_the_plain_note():
    package = {**FILM_PACKAGE, "tags": STORY_TAGS, "hashtags": ["#relationships"]}
    result = build(package, script=FILM, exact_quote="", suggest=silent)
    assert result["notes"] == [*KIND_OF_LOST["notes"], STORY_NOTE]
    assert not any("quote" in tag for tag in result["tags"]) and "#quotes" not in result["hashtags"]


def test_what_the_creator_keeps_back_is_named_nowhere_on_the_card():
    package = {**FILM_PACKAGE,
               "title_variants": ["Meera took twenty-two days to notice", "The month my phone stayed dark"],
               "description": "A man stops writing first.\n\nMeera takes twenty-two days to notice. He walks a lot.",
               "tags": [*STORY_TAGS, "meera story"], "hashtags": ["#meera", "#relationships"]}
    result = build(package, script=FILM, exact_quote="", short=False, suggest=lambda seed: ["waiting for meera"],
                   keep_back="Meera, the walk", description_facts="Meera is not her real name.")
    assert result["titles"][-1].startswith("Meera took")
    assert result["moved_down"][-1]["reason"] == "names what you asked to keep back"
    assert not any("meera" in tag for tag in result["tags"])
    assert "#meera" not in result["hashtags"]
    assert result["description_left_out"] == ["Meera takes twenty-two days to notice.", "He walks a lot."]
    assert "A man stops writing first." in result["description"]
    # The creator's own line stays as typed.
    assert "Meera is not her real name." in result["description"]


def test_a_typed_yt_stays_on_a_long_video_and_a_typed_shorts_does_not():
    result = film(short=False, tag_ideas="old friends, yt, shorts")
    assert result["tags"][0] == "old friends" and result["tags"][-1] == "yt"
    assert "shorts" not in result["tags"]
    assert "Left out the Shorts tag: this is a long video." in result["tag_notes"]
    assert result["tag_notes"][0] == "Your own 1 tag comes first."
    # Nothing typed: a long video gets neither.
    assert not {"yt", "shorts"} & set(film(short=False)["tags"])
    # On a Short both are last, typed or not, and neither is counted as a tag of the creator's.
    typed = film(tag_ideas="old friends, yt, shorts")
    assert typed["tags"][-2:] == ["yt", "shorts"] and typed["tag_notes"][0] == "Your own 1 tag comes first."


def test_a_quote_short_keeps_the_channels_quote_tags_and_hashtag():
    asked = []

    def suggest(seed):
        asked.append(seed)
        return []

    package = {**PACKAGE, "tags": ["peace", "letting go"], "hashtags": []}
    result = build(package, script=QUOTE, suggest=suggest)
    assert (result["format"], result["quote"]) == ("short", True)
    assert result["notes"] == [*KIND_OF_LOST["notes"], QUOTE_NOTE]
    assert any(seed.endswith("quotes") for seed in asked)
    assert set(KIND_OF_LOST["tags"]["standing_quote"]) <= set(result["tags"])
    assert result["tags"][-2:] == ["yt", "shorts"]
    assert result["hashtags"] == ["#shorts", "#quotes", "#feelings"]


@pytest.mark.parametrize("script, quote, short, expected", [
    (QUOTE, QUOTE, True, True),                                   # the script is the quote
    (f"{QUOTE} - a note to myself, on a road at dusk", QUOTE, True, True),  # and a few words more
    (QUOTE + " one two three four five six seven eight nine ten eleven twelve", QUOTE, True, True),
    (QUOTE + " one two three four five six seven eight nine ten eleven twelve thirteen. And more. And more. And more.",
     QUOTE, True, False),                                         # thirteen words more, and not one line
    ("", QUOTE, True, True),                                      # only the quote was typed
    (QUOTE, "", True, True),                                      # a standalone quote, typed as the script
    (SCRIPT, QUOTE, True, False),                                 # a story that ends on the quote
    (FILM, "", True, False),
    (QUOTE, QUOTE, False, False),                                 # a long video is never a quote Short
    ("", "", True, False),
])
def test_a_video_is_a_quote_only_when_its_script_is_the_quote(script, quote, short, expected):
    assert module.is_quote_video(script, quote, short) is expected


def test_the_science_channel_has_no_quote_note_and_a_long_video_of_it_no_shorts_labels():
    package = {**PACKAGE, "title": "How does a penguin dad keep his egg alive?", "title_variants": [],
               "tags": ["penguin", "emperor penguin"], "hashtags": ["#penguins"]}
    script = "How does a penguin dad keep his egg alive? He holds it on his feet, off the ice."
    short = build(package, THERLA, script=script, exact_quote="")
    long = build(package, THERLA, script=script, exact_quote="", short=False)
    assert short["notes"] == THERLA_BRO["notes"] and short["tags"][-2:] == ["yt", "shorts"]
    assert long["notes"] == [*THERLA_BRO["notes"], LONG_NOTE]
    assert not {"yt", "shorts"} & set(long["tags"]) and "#shorts" not in long["hashtags"]
    assert long["hashtags"][0] == "#penguins"
    assert long["title"].endswith("🐧")


# --- Short or long ---

def brief_for(**fields):
    from win_engine.analysis.creator_brief import build_creator_brief

    return build_creator_brief(script=fields.pop("script", SCRIPT), **fields)


@pytest.mark.parametrize("fields, expected", [
    ({"video_format": "youtube_shorts", "duration_seconds": 25}, (True, "length")),
    ({"video_format": "story", "duration_seconds": 25}, (True, "length")),    # a 25-second "story" is a Short
    ({"video_format": "story", "duration_seconds": 180}, (True, "length")),
    ({"video_format": "story", "duration_seconds": 181}, (False, "length")),
    ({"video_format": "youtube_shorts", "duration_seconds": 254}, (False, "length")),
    ({"duration_seconds": 254}, (False, "length")),
    ({"video_format": "youtube_shorts"}, (True, "format")),
    ({"video_format": "story"}, (False, "format")),
    ({"video_format": "long_form"}, (False, "format")),
    ({}, (True, "")),                                                           # nothing said: a Short, with a note
    ({"video_format": "auto"}, (True, "")),
    ({"script": QUOTE}, (True, "script")),
    ({"script": SCRIPT + " #shorts"}, (True, "script")),
])
def test_the_stated_length_decides_before_the_format_and_nothing_said_is_a_short(fields, expected):
    script = fields.get("script", SCRIPT)
    assert module.channel_video_format(script, brief_for(**fields)) == expected


def test_a_guessed_format_is_not_a_statement():
    # With no format the brief holds a guessed one ("talking_head"), which is a long-form format.
    brief = brief_for()
    assert brief["video_format"] and brief["field_provenance"]["video_format"]["source"] != "creator_supplied"
    assert module.channel_video_format(SCRIPT, brief) == (True, "")
    assert module.channel_video_format(SCRIPT, None) == (True, "")


@pytest.mark.parametrize("short, decided_by, note", [
    (True, "length", None), (True, "format", None), (True, "script", None), (True, "", UNSTATED_NOTE),
    (False, "length", LONG_NOTE), (False, "format", LONG_BY_FORMAT_NOTE),
])
def test_the_card_says_how_the_format_was_read_when_it_was_not_plainly_given(short, decided_by, note):
    result = build({**PACKAGE, "tags": ["letting go"], "hashtags": []}, short=short, format_decided_by=decided_by)
    assert result["notes"] == [*KIND_OF_LOST["notes"], *([note] if note else []), STORY_NOTE]


def test_the_route_says_whether_the_video_is_a_short(uploads):
    for short, last in ((True, ["yt", "shorts"]), (False, None)):
        made = with_channel_package(PACKAGE, payload=payload(), channel=LOST, settings=None, short=short)["channel_package"]
        assert made["format"] == ("short" if short else "long")
        assert (made["tags"][-2:] == last) if last else not {"yt", "shorts"} & set(made["tags"])
    # Not told: a Short, as before.
    assert with_channel_package(PACKAGE, payload=payload(), channel=LOST, settings=None)["channel_package"]["format"] == "short"
    # What the creator keeps back and how the format was decided reach the builder.
    made = with_channel_package(PACKAGE, payload=payload(keep_back="tea"), channel=LOST, settings=None,
                                format_decided_by="")["channel_package"]
    assert UNSTATED_NOTE in made["notes"]
    assert made["description_left_out"] == ["An old name lights up the phone, and this time the tea stays warm."]
