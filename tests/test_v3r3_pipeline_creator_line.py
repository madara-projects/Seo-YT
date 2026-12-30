"""Round 3: the creator's own thumbnail overlay text always ships, as written.

The live run of 24 Dec 2026 threw the creator's line away twice: the subway
script's "NO HUMANS. NO PUMPS." was swapped for a line cut from the title, and
Santa's "SANTA NEEDS 32 YEARS" was removed with nothing in its place. The
creator chose that line. These tests replay the two real requests
(``tests/fixtures/r2g_golden_*.json``) through ``POST /analyze`` with the real
writer path, review code, gate and History; only the Gemini HTTP request is
faked. Whatever the review or the rules say about the line, package A carries
it with a ``thumbnail_concern``, the verdict is not limited by it, and History
holds what the creator received.
"""

from __future__ import annotations

import tempfile
from functools import lru_cache
from pathlib import Path
from typing import Any
from unittest.mock import MagicMock, patch

import pytest
from fastapi.testclient import TestClient

from win_engine.api import routes
from win_engine.api.app import create_app
from win_engine.core.config import Settings
from win_engine.feedback.history_store import HistoryStore
from win_engine.generation import strategy_engine
from win_engine.ingestion.research_service import upload_timing_for_channel
from tests.test_v3r2_golden_live_scripts import (
    CHANNEL_COHORT, CHANNEL_LEARNING, CONNECTED, NOW, assert_verdict_text_agrees, fixture,
)
from tests.test_v3r2_realjudge_harness import FakeGemini, Reply, answers, gemini

pytestmark = pytest.mark.real_fidelity_review

CREATOR_LINES = {"humans-disappeared": "NO HUMANS. NO PUMPS.", "santa-32-years": "SANTA NEEDS 32 YEARS"}
REASON = "The script never says this outright."
NUMBER_IDEA = "Flooded station, text reads SUBWAY FLOODS IN 36 HOURS"
NUMBER_LINE = "SUBWAY FLOODS IN 36 HOURS"


class Run:
    def __init__(self, status: int, response: dict[str, Any], saved: dict[str, Any], fake: FakeGemini) -> None:
        self.status, self.response, self.saved, self.fake = status, response, saved, fake
        self.gate: dict[str, Any] = response.get("generation_quality") or {}
        self.first: dict[str, Any] = (response.get("title_thumbnail_packages") or [{}])[0]

    def notes(self, code: str) -> list[dict[str, Any]]:
        return [item for item in self.gate["warnings"] if item.get("code") == code]

    def rows(self, text: str) -> list[dict[str, Any]]:
        return [row for row in self.gate["sections"]["accuracy"]["rejected"]
                if row["kind"] == "thumbnail" and row["text"] == text]


@lru_cache(maxsize=None)
def replay(name: str, review: str = "supports", thumbnail_idea: str = "") -> Run:
    """One golden request through POST /analyze. ``review``: "supports", "rejects" (the creator's line) or "down"."""
    data = fixture(name)
    request = dict(data["request"])
    if thumbnail_idea:
        request["thumbnail_idea"] = thumbnail_idea
    script = request["script"]
    recorded = [dict(answer) for answer in data["writer_answers"]]
    span = " ".join(script.split()[:6])
    line = CREATOR_LINES[name]

    def reviewer(number: int, items: list[dict[str, Any]], prompt: str) -> Any:
        if review == "down":
            return Reply("unavailable", status=503)
        reject = {line: ("misleading", REASON, "")} if review == "rejects" else {}
        return answers(items, span, reject=reject)

    fake = FakeGemini(writer=lambda number, prompt: recorded[min(number, len(recorded) - 1)], reviewer=reviewer)
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as folder:
        path = str(Path(folder) / "creator-line.db")
        store = HistoryStore(path)
        with store._connect() as connection:
            connection.execute(
                """INSERT INTO youtube_channel_connection
                   (id, encrypted_refresh_token, channel_id, channel_title, connected_at, updated_at)
                   VALUES (1, 'token', ?, ?, ?, ?)""",
                (CONNECTED["id"], CONNECTED["title"], NOW, NOW),
            )
        settings = Settings(database_path=path, allowed_hosts="testserver", app_environment="development",
                            youtube_api_key=None, gemini_api_key="test-key", gemini_model="test",
                            analyze_rate_limit_max_requests=600, search_suggest_enabled=False)

        class Research:
            def __init__(self, _settings):
                pass

            def gather(self, script, region="global", primary_language="english", creator_brief=None, **_):
                return {"youtube_results": [], "entity_signals": [], "top_opportunities": [],
                        "thumbnail_intelligence": {}, "keyword_signals": [], "research_queries": [],
                        "research_decision": {}, "research_warnings": [], "cache_policy": "evergreen",
                        "history_store": store, "upload_timing": upload_timing_for_channel(
                            [], region=region, creator_brief=creator_brief, short_form=True,
                            timezone_name=settings.creator_timezone, history=store)}

        with patch.object(routes, "get_settings", return_value=settings), \
                patch("win_engine.core.config.get_settings", return_value=settings), \
                patch.object(routes, "ResearchService", Research), \
                patch.object(strategy_engine, "channel_performance_learning",
                             MagicMock(side_effect=lambda *args, **kwargs: {**CHANNEL_LEARNING})), \
                patch.object(HistoryStore, "cohort_analytics",
                             MagicMock(side_effect=lambda *args, **kwargs: dict(CHANNEL_COHORT))), \
                patch.object(HistoryStore, "owned_performance_summary", MagicMock(return_value={})), \
                patch.object(HistoryStore, "retention_learning_summary", MagicMock(return_value={
                    "status": "insufficient_evidence", "learning_allowed": False, "sample_size": 0,
                    "minimum_samples": 5})), \
                gemini(fake):
            client = TestClient(create_app(), raise_server_exceptions=True)
            answer = client.post("/analyze", json={**request, "target_channel": data["target_channel"]})
            body = answer.json()
            saved = (client.get(f"/api/history/runs/{body['history_run_id']}").json()["package"]
                     if answer.status_code == 200 else {})
    return Run(answer.status_code, body, saved, fake)


def assert_history_holds_what_was_received(run: Run) -> None:
    for field in ("title", "title_variants", "description", "tags", "hashtags", "title_thumbnail_packages"):
        assert run.saved[field] == run.response[field], field
    assert run.saved["generation_quality"]["sections"] == run.gate["sections"]
    assert run.saved["generation_quality"]["verdict"] == run.gate["verdict"]


@pytest.mark.parametrize("name", sorted(CREATOR_LINES))
def test_the_creators_line_ships_with_no_concern_when_the_review_supports_it(name):
    run = replay(name)
    assert run.status == 200
    assert (run.first["thumbnail_text"], run.first["thumbnail_source"]) == (CREATOR_LINES[name], "creator_direction")
    assert "thumbnail_concern" not in run.first and "thumbnail_text_replaced" not in run.first
    assert run.notes("creator_thumbnail_text_concern") == [] and run.rows(CREATOR_LINES[name]) == []
    assert_history_holds_what_was_received(run)


@pytest.mark.parametrize("name", sorted(CREATOR_LINES))
def test_a_line_the_review_rejects_is_kept_with_a_concern_and_does_not_limit_the_verdict(name):
    line, run, supported = CREATOR_LINES[name], replay(name, "rejects"), replay(name)
    assert run.status == 200
    # Package A still carries the creator's line, exactly as written: not swapped, not blanked.
    assert (run.first["thumbnail_text"], run.first["thumbnail_source"]) == (line, "creator_direction")
    assert "thumbnail_text_replaced" not in run.first
    concern = run.first["thumbnail_concern"]
    assert set(concern) == {"code", "reason", "found_by", "contradiction"}
    assert (concern["code"], concern["found_by"], concern["contradiction"]) == (
        "misleading_framing", "model review", False)
    assert REASON.rstrip(".") in concern["reason"]
    assert run.first["thumbnail_note"].startswith("You wrote this line. The check raised a concern: ")
    assert "It is your call." in run.first["thumbnail_note"]
    # Said once, as information; the old "was not used" note is gone.
    notes = run.notes("creator_thumbnail_text_concern")
    assert len(notes) == 1 and notes[0]["severity"] == "info" and notes[0]["thumbnail_text"] == line
    assert line in notes[0]["message"] and notes[0]["found_by"] == "model review"
    assert run.notes("creator_thumbnail_text_replaced") == []
    # The verdict is what it is with the line supported: the creator's choice limits nothing.
    assert run.notes("thumbnail_text_rejected") == []
    assert run.gate["verdict"] == supported.gate["verdict"], run.gate["summary"]
    assert run.gate["sections"]["accuracy"]["status"] == supported.gate["sections"]["accuracy"]["status"]
    assert_verdict_text_agrees(run.gate, run.response["generation_trace"])
    # The gate's record shows the line and the reason, as kept, not as replaced.
    rows = run.rows(line)
    assert rows and all(row["replaced"] is False and row["kept_by_creator"] is True and row["reason"] for row in rows)
    review = run.response["generation_trace"]["fidelity_review"]
    assert review["creator_line_kept_with_concern"] is True and review["shipped_rejected"] == 0
    # The other packages are as they were, and History holds exactly what the creator received.
    assert ([item["title"] for item in run.response["title_thumbnail_packages"]]
            == [item["title"] for item in supported.response["title_thumbnail_packages"]])
    assert run.response["title"] == supported.response["title"]
    assert_history_holds_what_was_received(run)
    assert run.saved["title_thumbnail_packages"][0]["thumbnail_concern"] == concern
    assert run.fake.count("review") == supported.fake.count("review")


@pytest.mark.parametrize("name", sorted(CREATOR_LINES))
def test_a_review_that_cannot_be_reached_raises_no_concern(name):
    run = replay(name, "down")
    assert run.status == 200
    assert (run.first["thumbnail_text"], run.first["thumbnail_source"]) == (CREATOR_LINES[name], "creator_direction")
    assert "thumbnail_concern" not in run.first
    assert run.notes("creator_thumbnail_text_concern") == [] and run.rows(CREATOR_LINES[name]) == []
    assert run.gate["verdict"] != "GREEN"       # nothing was read by the review, and the verdict says so
    assert_history_holds_what_was_received(run)


def test_a_line_with_a_number_the_script_does_not_give_is_kept_as_a_plain_contradiction():
    run, plain = replay("humans-disappeared", "supports", NUMBER_IDEA), replay("humans-disappeared")
    assert run.status == 200
    assert (run.first["thumbnail_text"], run.first["thumbnail_source"]) == (NUMBER_LINE, "creator_direction")
    concern = run.first["thumbnail_concern"]
    assert (concern["found_by"], concern["contradiction"]) == ("rules", True)
    assert concern["code"] in {"number_not_in_source", "restricted_claim", "setting_contradicts_source"}
    note = run.first["thumbnail_note"]
    assert note.startswith(("You wrote this line. It contradicts your script: ",
                            "You wrote this line. It goes against a restriction you set: ")), note
    assert "The check raised a concern" not in note
    notes = run.notes("creator_thumbnail_text_concern")
    assert len(notes) == 1 and notes[0]["contradiction"] is True and NUMBER_LINE in notes[0]["message"]
    rows = run.rows(NUMBER_LINE)
    assert rows and all(row["replaced"] is False and row["kept_by_creator"] is True for row in rows)
    assert run.notes("thumbnail_text_rejected") == []
    assert run.gate["verdict"] == plain.gate["verdict"], run.gate["summary"]
    assert_verdict_text_agrees(run.gate, run.response["generation_trace"])
    assert_history_holds_what_was_received(run)
