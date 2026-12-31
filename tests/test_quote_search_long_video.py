"""Quote searches are for quote videos: a long video with words on screen gets none.

On 30 December 2026 a 4-minute story film ("story", 254 seconds, narrated,
"WHO TEXTS YOU FIRST?" on screen, no typed quote) was searched as
"relationship quotes" and "friends quotes", and six quote tags came back in
its package. The request below has that film's shape with a story written for
this test.
"""

import pytest

from win_engine.analysis.creator_brief import build_creator_brief
from win_engine.analysis.keyword_research import _source_terms, demand_seed_phrases, quote_themes, subject_terms
from win_engine.analysis.source_cues import is_known_long_video

ON_SCREEN = "WHO WRITES TO YOU FIRST?"
STORY = (
    "For three years I wrote to her first. Every morning, every relationship I had was me arriving first. "
    "My friends told me to stop. So I ran a test: thirty days without writing to anyone first. "
    "The first week my phone stayed dark. I checked it at lunch and before I slept. "
    "I had been in a waiting room and called it love."
)


def brief(**fields):
    return build_creator_brief(script=STORY, on_screen_text=ON_SCREEN, voice_over="present", **fields)


def seeds(creator_brief):
    themes = quote_themes(creator_brief.get("exact_quote") or creator_brief.get("on_screen_text"), creator_brief.get("content"))
    terms = subject_terms({}, [], _source_terms(STORY, creator_brief), themes=themes)
    return demand_seed_phrases({"subject_terms": sorted(terms), "candidates": []},
                               {"primary_topic": "writing first"}, creator_brief)


def test_the_story_has_quote_themes_at_all():
    # Without this the tests below would pass for the wrong reason.
    assert any(seed.endswith("quotes") for seed in seeds(brief(video_format="youtube_shorts", duration_seconds=40)))


@pytest.mark.parametrize("fields", [
    {"video_format": "story", "duration_seconds": 254},   # the film's own request
    {"video_format": "long_form"},
    {"video_format": "tutorial"},
    {"duration_seconds": 254},
    {"video_format": "youtube_shorts", "duration_seconds": 254},  # the stated length is read first
])
def test_a_long_video_is_not_searched_as_quotes(fields):
    creator_brief = brief(**fields)
    assert is_known_long_video(creator_brief)
    assert not any("quote" in seed for seed in seeds(creator_brief))


@pytest.mark.parametrize("fields", [
    {"video_format": "youtube_shorts", "duration_seconds": 40},
    {"video_format": "story", "duration_seconds": 25},     # a 25-second "story" is not known to be long
    {},                                                    # nothing said: as before
])
def test_a_short_or_an_unstated_video_is_searched_as_before(fields):
    creator_brief = brief(**fields)
    assert not is_known_long_video(creator_brief)
    assert any(seed.endswith("quotes") for seed in seeds(creator_brief))


def test_a_length_read_out_of_the_script_does_not_make_the_video_long():
    creator_brief = build_creator_brief(script="Microwave it for 240 seconds. " + STORY, on_screen_text=ON_SCREEN)
    assert not is_known_long_video(creator_brief)
    assert not is_known_long_video(None) and not is_known_long_video({})
