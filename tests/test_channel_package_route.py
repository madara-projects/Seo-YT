"""The channel package on the wire: what a request for a profiled channel gets back from /analyze.

``tests/test_channel_package.py`` tests the builder with a made-up request.
This file sends real requests through the app: each of the seven optional
fields must be seen in ``channel_package``, the checked package beside it must
be as the generator wrote it, nothing of it may be saved, and the paths that
make a package without the card (Ideas, Demand, AI Shorts) must stay without.
"""

from __future__ import annotations

import copy
import json
from datetime import datetime, timezone
from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient

from tests.test_description_footer import _plan
from win_engine.analysis import channel_package
from win_engine.analysis.channel_profiles import KIND_OF_LOST, THERLA_BRO
from win_engine.api import routes
from win_engine.api.app import create_app
from win_engine.core.config import Settings
from win_engine.feedback.history_store import HistoryStore
from win_engine.feedback.intelligence_store import IntelligenceStore
from win_engine.generation import ai_shorts
from win_engine.ingestion.research_service import ResearchService
from win_engine.llm import gemini_client

QUOTE = "Peace is not when they stop calling. It's when your heart stops running."
SCRIPT = (
    "Your phone lights up with an old name. For months your heart ran to the door every time it rang. "
    f"Tonight you let it ring and finish your tea. {QUOTE}"
)
OWN_TITLES = ["Would you let it ring?", "Who still makes your phone heavy?"]
VIEWER_LINE = "For anyone who still jumps when a certain name lights up the phone."
FACTS = "A phone that rings and is not answered stops after about thirty seconds."
SOURCES = "A sleep study, 2024 (https://example.org/sleep)"
CREDITS = "Music: Quiet Strings by A. Composer (CC BY 4.0)"
# All seven fields a request may add for the channel package.
OWN_FIELDS = {
    "title_ideas": "\n".join(OWN_TITLES),
    "tag_ideas": "healing quotes, self worth",
    "description_line": f"{VIEWER_LINE} #lettinggo",
    "description_facts": FACTS,
    "sources": SOURCES,
    "credits": CREDITS,
    "uploads_per_day": 3,
}
REQUEST = {"script": SCRIPT, "exact_quote": QUOTE, "video_format": "youtube_shorts", "target_channel": "Kind of Lost"}
UPLOADS = [
    {"published_at": "2026-12-20T16:30:00Z", "view_count": "1200", "title": "First"},
    {"published_at": "2026-12-21T16:40:00Z", "view_count": "1300", "title": "Second"},
    {"published_at": "2026-12-22T03:40:00Z", "view_count": "90", "title": "A morning one"},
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
RESEARCH = {
    "youtube_results": [], "entity_signals": [], "top_opportunities": [], "upload_timing": {},
    "thumbnail_intelligence": {}, "keyword_signals": [], "research_queries": [], "research_decision": {},
    "research_warnings": [], "cache_policy": "evergreen",
}


class FakeYouTube:
    """Stands in for the YouTube client: only the public upload list is ever asked for."""

    asked: list[str] = []

    def __init__(self, *args, **kwargs):
        pass

    def list_channel_videos(self, channel_id, max_results=50):
        FakeYouTube.asked.append(channel_id)
        return copy.deepcopy(UPLOADS)


class App:
    def __init__(self, client: TestClient, store: HistoryStore) -> None:
        self.client, self.store = client, store
        self.generated: list[dict] = []

    def analyze(self, **fields) -> dict:
        """POST /analyze with the research replaced; keeps a copy of what the generator wrote."""
        real_generate = routes.generate_seo_suggestions

        def spy(*args, **kwargs):
            result = real_generate(*args, **kwargs)
            self.generated.append(copy.deepcopy(result))
            return result

        # The research service is replaced whole: building it builds a YouTube client.
        with patch.object(routes, "ResearchService") as service, \
                patch.object(routes, "generate_seo_suggestions", side_effect=spy):
            service.return_value.gather.return_value = {**copy.deepcopy(RESEARCH), "history_store": self.store}
            response = self.client.post("/analyze", json={**REQUEST, **fields})
        assert response.status_code == 200, response.text
        return response.json()


@pytest.fixture
def app(tmp_path, monkeypatch):
    path = str(tmp_path / "route.db")
    settings = Settings(database_path=path, allowed_hosts="testserver", app_environment="development",
                        analyze_rate_limit_max_requests=50, youtube_api_key=None, gemini_api_key=None)
    monkeypatch.setattr(routes, "get_settings", lambda: settings)
    monkeypatch.setattr("win_engine.core.config.get_settings", lambda: settings)
    # Gemini is off: every package is the local writer's, with no call.
    monkeypatch.setattr(gemini_client, "is_available", lambda *args, **kwargs: False)
    monkeypatch.setattr("win_engine.ingestion.youtube_client.YouTubeClient", FakeYouTube)
    monkeypatch.setattr(FakeYouTube, "asked", [])
    monkeypatch.setattr(channel_package, "_UPLOADS", {})
    monkeypatch.setattr(channel_package, "_now", lambda: NOW)
    # Search suggestions are answered here, with nothing: no lookup leaves the test.
    monkeypatch.setattr("win_engine.analysis.channel_tags._default_suggest", lambda *args, **kwargs: lambda seed: [])
    return App(TestClient(create_app(), raise_server_exceptions=False), HistoryStore(path))


def test_every_own_field_of_the_request_reaches_the_channel_package(app):
    body = app.analyze(**OWN_FIELDS)
    pack = body["channel_package"]
    assert set(pack) == {"description_left_out", "profile", "format", "quote", "title", "titles", "origins", "moved_down", "title_notes", "tags", "tags_added",
                         "tag_notes", "description", "hashtags", "description_notes", "timing_ideas", "notes"}
    assert pack["profile"] == {"key": "kind_of_lost", "name": "Kind of Lost", "timezone": "Asia/Kolkata"}
    # No step failed. The script is a story that ends on a quote, and the request says it is a Short.
    assert (pack["format"], pack["quote"]) == ("short", False)
    # The creator typed "healing quotes", so the card shows a quote tag and the note says whose it is.
    assert pack["notes"] == [*KIND_OF_LOST["notes"], STORY_NOTE_SHOWN]

    # title_ideas: the creator's own titles are there, in their words, ranked first.
    assert pack["origins"][:2] == ["your idea", "your idea"]
    assert [title.startswith(own) for title, own in zip(pack["titles"], OWN_TITLES)] == [True, True]
    assert pack["title"] == pack["titles"][0]
    assert len(pack["origins"]) == len(pack["titles"]) > 2
    assert {row["title"] for row in pack["moved_down"]} <= set(pack["titles"])

    # tag_ideas: the creator's own tags first, the channel's fixed tags last.
    assert pack["tags"][:2] == ["healing quotes", "self worth"]
    assert pack["tags"][-2:] == ["yt", "shorts"]
    assert pack["tag_notes"][0] == "Your own 2 tags come first."

    # description_line, description_facts, sources and credits, in the channel's order.
    description = pack["description"]
    assert description.startswith(QUOTE)
    order = [description.index(part) for part in (VIEWER_LINE, FACTS, f"Sources: {SOURCES}", " ".join(pack["hashtags"]), CREDITS)]
    assert order == sorted(order)
    assert description.endswith(CREDITS)
    # The hashtag that ended the creator's line is theirs: off the line, and first after #shorts.
    assert f"{VIEWER_LINE}\n" in description
    assert pack["hashtags"][:2] == ["#shorts", "#lettinggo"] and len(pack["hashtags"]) == 3
    assert "Your own hashtag comes right after #shorts." in pack["description_notes"]

    # uploads_per_day, the profile's planned time, the public upload list and the clock.
    timing = pack["timing_ideas"]
    assert set(timing) == {"timezone", "uploads_per_day", "slots", "tested", "plan", "how_to_judge", "verdict",
                           "evidence_videos"}
    assert timing["uploads_per_day"] == 3
    assert [slot["time_local"] for slot in timing["slots"]] == [slot["time"] for slot in KIND_OF_LOST["timing"]["slots"]]
    assert timing["evidence_videos"] == len(UPLOADS)
    assert timing["plan"][0].startswith("From tomorrow, publish at 22:00 (Night), India time.")
    assert FakeYouTube.asked == KIND_OF_LOST["channel_ids"]


@pytest.mark.parametrize("fields, note", [
    ({"video_format": "story", "duration_seconds": 240}, LONG_NOTE),
    ({"video_format": "youtube_shorts", "duration_seconds": 240}, LONG_NOTE),   # the stated length decides first
    ({"video_format": "", "duration_seconds": 240}, LONG_NOTE),
    ({"video_format": "tutorial"}, LONG_BY_FORMAT_NOTE),
    ({"video_format": "story"}, LONG_BY_FORMAT_NOTE),
])
def test_a_long_video_gets_no_shorts_labels_from_its_channel(app, fields, note):
    pack = app.analyze(**fields, **OWN_FIELDS)["channel_package"]
    assert (pack["format"], pack["quote"]) == ("long", False)
    assert pack["notes"][:len(KIND_OF_LOST["notes"]) + 1] == [*KIND_OF_LOST["notes"], note]
    assert pack["notes"][-1] in (STORY_NOTE, STORY_NOTE_SHOWN)
    assert pack["tags"][:2] == ["healing quotes", "self worth"]
    assert not {"yt", "shorts", "emotional shorts"} & set(pack["tags"])
    assert "#shorts" not in pack["hashtags"] and "#shorts" not in pack["description"].lower()
    assert pack["hashtags"][0] == "#lettinggo" and "#quotes" not in pack["hashtags"]
    assert "Your own hashtag comes first." in pack["description_notes"]


@pytest.mark.parametrize("fields, note", [
    ({"video_format": "story", "duration_seconds": 25}, None),    # a 25-second "story" is a Short
    ({"video_format": "story", "duration_seconds": 45}, None),
    ({"video_format": "youtube_shorts"}, None),
    ({"video_format": ""}, UNSTATED_NOTE),                         # nothing said: a Short, and the card says so
    ({"video_format": "auto"}, UNSTATED_NOTE),
])
def test_a_short_keeps_its_labels_however_little_the_request_says(app, fields, note):
    pack = app.analyze(**fields)["channel_package"]
    assert pack["format"] == "short"
    assert (note in pack["notes"]) if note else not {UNSTATED_NOTE, LONG_NOTE, LONG_BY_FORMAT_NOTE} & set(pack["notes"])
    assert pack["tags"][-2:] == ["yt", "shorts"] and pack["hashtags"][0] == "#shorts"


def test_what_is_kept_back_reaches_the_card_and_the_writers_constraints(app):
    seen = {}
    real_brief = routes.build_creator_brief

    def spy(**fields):
        seen["constraints"] = fields.get("content_constraints")
        return real_brief(**fields)

    # Without a typed quote the written description is made of the script's sentences.
    with patch.object(routes, "build_creator_brief", side_effect=spy):
        pack = app.analyze(keep_back="the tea, old name", exact_quote="")["channel_package"]
    assert seen["constraints"].startswith("Do not name or describe: tea, old name.")
    assert pack["description_left_out"] == ["Your phone lights up with an old name.",
                                            "Tonight you let it ring and finish your tea."]
    for sentence in pack["description_left_out"]:
        assert sentence not in pack["description"]
    assert "Left out 2 sentences that name what you asked to keep back." in pack["description_notes"]
    assert {"title": "Your phone lights up with an old name 💔", "reason": "names what you asked to keep back"} in pack["moved_down"]
    # Without it nothing is left out of this story (it is too short to have an ending to guard).
    assert app.analyze(exact_quote="")["channel_package"]["description_left_out"] == []


def test_a_quote_short_is_read_as_a_quote(app):
    pack = app.analyze(script=QUOTE)["channel_package"]
    assert (pack["format"], pack["quote"]) == ("short", True)
    assert pack["notes"] == [*KIND_OF_LOST["notes"], QUOTE_NOTE]
    assert pack["tags"][-2:] == ["yt", "shorts"] and pack["hashtags"][0] == "#shorts"


def test_without_the_own_fields_the_package_is_the_apps_alone(app):
    plain = app.analyze()["channel_package"]
    full = app.analyze(**OWN_FIELDS)["channel_package"]
    assert "your idea" not in plain["origins"]
    assert not any("Your own" in note for note in [*plain["tag_notes"], *plain["description_notes"]])
    assert "healing quotes" not in plain["tags"]
    for part in (VIEWER_LINE, FACTS, "Sources:", CREDITS):
        assert part not in plain["description"]
    assert plain["timing_ideas"]["uploads_per_day"] == KIND_OF_LOST["timing"]["uploads_per_day"] == 1
    # Each field changes only its own part.
    for field, part in (("title_ideas", "titles"), ("tag_ideas", "tags"), ("description_line", "description"),
                        ("description_facts", "description"), ("sources", "description"), ("credits", "description"),
                        ("uploads_per_day", "timing_ideas")):
        one = app.analyze(**{field: OWN_FIELDS[field]})["channel_package"]
        assert one[part] != plain[part], field
        for other in {"titles", "description", "timing_ideas"} - {part}:
            assert one[other] == plain[other], (field, other)
    assert full["titles"] != plain["titles"]


def test_the_checked_package_is_as_the_generator_wrote_it(app):
    body = app.analyze(**OWN_FIELDS)
    written = json.loads(json.dumps(app.generated[0]))
    pack = body.pop("channel_package")
    for field in ("title", "description", "tags", "hashtags", "title_variants", "generation_quality", "upload_timing"):
        assert body[field] == written[field], field
    # The channel layer shaped its own copies; it did not write back into the checked fields.
    assert pack["description"] != body["description"]
    assert pack["tags"] != body["tags"]
    assert CREDITS not in json.dumps(body)
    # A request with nothing for the channel package gets the same checked package.
    plain = app.analyze()
    for field in ("title", "description", "tags", "hashtags", "title_variants"):
        assert plain[field] == body[field], field


def test_the_channel_package_is_not_saved_with_the_run(app):
    body = app.analyze(**OWN_FIELDS)
    assert body["channel_package"]["title"]

    saved = app.store.history_run(body["history_run_id"])
    assert "channel_package" not in saved["package"]
    assert "channel_package" not in json.dumps(saved)

    response = app.client.get(f"/api/history/runs/{body['history_run_id']}")
    assert response.status_code == 200, response.text
    run = response.json()
    assert run["package"]["title"] == body["title"]
    assert "channel_package" not in run["package"]
    assert "channel_package" not in response.text
    # The creator's credit lines were only ever in the channel package.
    assert CREDITS not in response.text


def test_a_channel_named_by_its_handle_gets_its_own_profile(app):
    pack = app.analyze(target_channel="@Therlabro13", exact_quote="")["channel_package"]
    assert pack["profile"]["key"] == "therla_bro"
    assert [slot["time_local"] for slot in pack["timing_ideas"]["slots"]] == ["19:00"]
    assert FakeYouTube.asked == THERLA_BRO["channel_ids"]


@pytest.mark.parametrize("target", ["", "Some Other Channel"])
def test_a_channel_without_a_profile_gets_an_empty_channel_package(app, target):
    body = app.analyze(target_channel=target, **OWN_FIELDS)
    assert body["channel_package"] == {}
    assert FakeYouTube.asked == []


# --- the paths that make a package without the card ---

def test_an_ai_short_carries_no_channel_package(app):
    with patch.object(ResearchService, "gather", side_effect=AssertionError("no research on the AI Shorts path")), \
            patch.object(ai_shorts, "_plan_flow_shots", side_effect=lambda quote, **kw: _plan(quote, kw["parts"], kw["language"])):
        response = app.client.post("/api/ai-shorts/generate", json={"quote": QUOTE, "target_channel": "Kind of Lost"})
    assert response.status_code == 200, response.text
    assert response.json()["package"]["title"]
    assert "channel_package" not in response.json()["package"]
    assert "channel_package" not in response.text

    reread = app.client.get(f"/api/ai-shorts/plans/{response.json()['id']}")
    assert reread.status_code == 200, reread.text
    assert "channel_package" not in reread.text
    assert FakeYouTube.asked == []


def test_a_package_made_from_an_idea_carries_no_channel_package(app):
    idea = app.client.post("/api/ideas", json={"topic": "What if the Moon vanished", "format": "youtube_shorts"})
    assert idea.status_code == 201, idea.text
    idea_id = idea.json()["idea"]["id"]
    app.store.save_content_idea_research(idea_id, {"youtube_results": [], "research_queries": [], "upload_timing": {}})

    response = app.client.post(f"/api/ideas/{idea_id}/generate", json={"target_channel": "Kind of Lost"})
    assert response.status_code == 200, response.text
    analysis = response.json()["analysis"]
    assert analysis["title"] and analysis["creator_brief"]["target_channel"] == "Kind of Lost"
    assert "channel_package" not in analysis
    assert "channel_package" not in response.text
    assert FakeYouTube.asked == []


def test_a_package_made_from_a_demand_topic_carries_no_channel_package(app):
    values = {"topic": "what if the moon vanished", "language": "english", "format": "youtube_shorts", "region": "global"}
    research_id = IntelligenceStore(app.store).save_demand(values, "insufficient_evidence", {"public_results": []})["id"]

    response = app.client.post(f"/api/demand/research/{research_id}/generate", json={"target_channel": "Kind of Lost"})
    assert response.status_code == 200, response.text
    analysis = response.json()["analysis"]
    assert analysis["title"] and analysis["creator_brief"]["target_channel"] == "Kind of Lost"
    assert "channel_package" not in analysis
    assert "channel_package" not in response.text
    assert FakeYouTube.asked == []
