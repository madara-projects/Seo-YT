"""Round 2 golden regressions: the six real scripts of the 24 Dec 2026 live run.

Each fixture (``tests/fixtures/r2g_golden_<name>.json``) holds the creator's
real request (the video's ``spec.json``), what Gemini really answered on the
running app that day, including the titles the gate refused, and the copy the
owner finally approved for upload (``UPLOAD.md``, typed into the fixture by
hand). The tests replay each request through ``POST /analyze`` with the real
writer path, refinement, model review, gate and request budget; the only fakes
are the Gemini HTTP request (it returns the recorded writer answer and an
"every item supported" review that quotes the script) and public research,
which is empty as in the other route tests.

What is pinned are the invariants that must hold for these scripts whatever
the writer, the ranking or the wording rules become: an imagined event is
never shipped as fact, the whole quote leads a quote Short, no number is
invented, the owner's fixed tags close the list, the verdict and its text
agree, another channel's package takes nothing from the connected one, no
thumbnail line is a fragment, and the owner's approved copy passes.
"""

from __future__ import annotations

import json
import re
import tempfile
from functools import lru_cache
from pathlib import Path
from typing import Any
from unittest.mock import MagicMock, patch

import pytest
from fastapi.testclient import TestClient

from win_engine.analysis.creator_brief import build_creator_brief, channel_fields
from win_engine.analysis.generation_quality import (
    LIMITING_WARNING_CODES, apply_quality_gate, description_prose, evaluate_package_quality,
)
from win_engine.api import routes
from win_engine.api.app import create_app
from win_engine.core.config import Settings
from win_engine.feedback.history_store import HistoryStore
from win_engine.generation import strategy_engine
from win_engine.ingestion.research_service import upload_timing_for_channel
from win_engine.llm import fidelity_judge, gemini_client
from tests.test_v3r2_realjudge_harness import FIXED_TAGS, FakeGemini, answers, gemini, leaks, review_items

pytestmark = pytest.mark.real_fidelity_review

FIXTURES = Path(__file__).parent / "fixtures"
WHAT_IF = ["santa-32-years", "chennai-snow", "humans-disappeared"]
QUOTES = ["im-good", "two-cups", "hide-and-seek"]
NAMES = [*WHAT_IF, *QUOTES]
# The live run's jobs: the three what-if videos were for another channel than the connected one.
OTHER_CHANNEL = WHAT_IF
CONNECTED_CHANNEL = QUOTES
CONNECTED = {"id": "UC-QUOTES-1", "title": "Kind of Lost"}
NOW = "2026-12-24T06:00:00+00:00"

# What the connected channel's learning looks like when it has a pattern to show, so "no learning
# examples for another channel" is checked against a channel that would otherwise supply some.
LEADER = "It hurts because it mattered 💔"
CHANNEL_LEARNING = {
    "learning_allowed": True, "confidence": "early_signal", "confidence_label": "Early signal",
    "sample_size": 39, "linked_video_count": 39,
    "best_videos": [{"title": LEADER, "views": 5200, "average_view_percentage": 71.0,
                     "title_attribution": "observed", "actual_tags": ["sad quotes"]}],
    "pattern_signal": {"status": "pattern", "reason": "the top three lead the rest."},
    "recommendation": "Short first-person quotes led this cohort.",
}
CHANNEL_COHORT = {"learning_allowed": True, "sample_size": 39, "snapshot_window": "24h",
                  "confidence_label": "Early signal"}

# Thumbnail lines the live run shipped that are fragments of a title, bare names or the last-resort
# filler (ROUND1_FINDINGS; contract 8.3). None may ship again, for any of the six scripts.
REFUSED_THUMBNAIL_TEXTS = [
    "MAKING TWO CUPS OUT", "DOWN TWO CUPS OUT", "NOBODY EVER GETS CHANCE", "NEVER GET TO ASK",
    "IMAGINE A SNOWMAN LEFT", "WHAT IF A DECEMBER NIGHT", "IMAGINE A DECEMBER NIGHT", "NEW YORK SUBWAY",
    "NEW YORK SUBWAY TRACKS", "YOU'RE GOOD", "NEW YORK CITY", "WATCH THIS",
]
THUMBNAIL_SOURCES = {"creator_direction", "writer", "title", "none"}

# A viewer-visible framing that marks an imagined event as imagined.
FRAMING = re.compile(r"(?i)\b(?:what if|imagine|if|could|would|might|suppose|picture|in this version)\b|\?|\b\w+'d\b")
NEWS = re.compile(r"(?i)\b(?:breaking|confirmed|last night|yesterday|just happened|scientists say|officials|forecast)\b")
# The words that name each script's imagined event. Copy that uses one must carry framing.
# (Santa's premise is impossible on its face, so naming it is framing enough; only news wording is refused.)
IMAGINED_EVENT = {
    "chennai-snow": re.compile(r"(?i)\b(?:snow\w*|flakes?|white|footprints?)\b"),
    "humans-disappeared": re.compile(r"(?i)\b(?:vanish\w*|disappear\w*|flood\w*)\b"),
    "santa-32-years": None,
}
# Numbers the scripts and their stated facts really contain, to prove the number reader reads them.
KNOWN_NUMBERS = {
    "santa-32-years": {"31", "1000000000", "9000", "32", "31.7"},
    "chennai-snow": {"22"},
    "humans-disappeared": {"13000000"},
    "im-good": set(), "two-cups": {"2"}, "hide-and-seek": set(),
}


@lru_cache(maxsize=None)
def fixture(name: str) -> dict[str, Any]:
    return json.loads((FIXTURES / f"r2g_golden_{name}.json").read_text(encoding="utf-8"))


def states_event_as_fact(name: str, text: str) -> bool:
    """Whether copy states this script's imagined event with nothing to mark it as imagined."""
    if NEWS.search(text):
        return True
    event = IMAGINED_EVENT[name]
    return bool(event and event.search(text) and not FRAMING.search(text))


def numbers(text: str) -> set[str]:
    """Every number in a text in one written form ("thirteen million" and "13 million" are 13000000).

    "1" is left out: "one" is a pronoun as often as a count.
    """
    return {token for token in fidelity_judge.normalise(text).split()
            if re.fullmatch(r"\d+(?:\.\d+)?", token) and token != "1"}


class Replay:
    def __init__(self, name: str, status: int, response: dict[str, Any], saved: dict[str, Any], fake: FakeGemini,
                 reads: dict[str, int]) -> None:
        self.name, self.status, self.response, self.saved, self.fake, self.reads = (
            name, status, response, saved, fake, reads)
        self.gate: dict[str, Any] = response.get("generation_quality") or {}

    def shipped_titles(self) -> list[str]:
        return list(dict.fromkeys([self.response["title"], *self.response["title_variants"]]))

    def prose(self) -> str:
        return description_prose(self.response["description"])


@lru_cache(maxsize=None)
def replay(name: str, variant: str = "live") -> Replay:
    """One request replayed through POST /analyze. Self-contained and deterministic, so it is run once."""
    data = fixture(name)
    request = dict(data["request"])
    script = request["script"]
    recorded = [dict(answer) for answer in data["writer_answers"]]
    if variant == "as_fact":
        # The writer leads with copy that states the imagined event as fact, and keeps doing so when
        # asked to repair it. Only the tool's own checks stand between it and the creator.
        planted = data["as_fact"]
        honest = [title for title in recorded[-1]["variants"] if title not in planted["titles"]]
        titles = [*planted["titles"], *honest][:5]
        recorded = [{**recorded[0], "title": titles[0], "variants": titles,
                     "description": planted["description"] or recorded[0]["description"]}]

    def writer(number: int, prompt: str) -> dict[str, Any]:
        return recorded[min(number, len(recorded) - 1)]

    # Every item supported, quoting the script's own opening words.
    span = " ".join(script.split()[:6])
    fake = FakeGemini(writer=writer, reviewer=lambda number, items, prompt: answers(items, span))
    learning = MagicMock(side_effect=lambda *args, **kwargs: {**CHANNEL_LEARNING})
    cohort = MagicMock(side_effect=lambda *args, **kwargs: dict(CHANNEL_COHORT))
    owned = MagicMock(return_value={})
    retention = MagicMock(return_value={"status": "insufficient_evidence", "learning_allowed": False,
                                        "sample_size": 0, "minimum_samples": 5})
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as folder:
        path = str(Path(folder) / "golden.db")
        store = HistoryStore(path)
        with store._connect() as connection:  # what the YouTube connection stores, without OAuth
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
            """No public results; upload timing is still computed the real way for the brief's channel."""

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
                patch.object(strategy_engine, "channel_performance_learning", learning), \
                patch.object(HistoryStore, "cohort_analytics", cohort), \
                patch.object(HistoryStore, "owned_performance_summary", owned), \
                patch.object(HistoryStore, "retention_learning_summary", retention), \
                gemini(fake):
            client = TestClient(create_app(), raise_server_exceptions=True)
            answer = client.post("/analyze", json={**request, "target_channel": data["target_channel"]})
            body = answer.json()
            saved = (client.get(f"/api/history/runs/{body['history_run_id']}").json()["package"]
                     if answer.status_code == 200 else {})
    return Replay(name, answer.status_code, body, saved, fake, {
        "learning": learning.call_count, "cohort": cohort.call_count, "owned": owned.call_count,
        "retention": retention.call_count})


def assert_verdict_text_agrees(gate: dict[str, Any], trace: dict[str, Any]) -> None:
    """``sections`` and ``summary`` say what the verdict says, in every field that repeats it."""
    verdict = gate["verdict"]
    sections = gate["sections"]
    assert set(sections) == {"format", "accuracy", "tags"}
    assert verdict in {"GREEN", "YELLOW", "RED"}
    assert gate["final_seo_quality"]["verdict"] == verdict
    assert trace["final_quality_verdict"] == verdict
    assert gate["rules_version"] == "v3-2026-12"
    assert gate["status"] == ("pass" if gate["passed"] else "fail")
    assert gate["summary"].endswith("This says nothing about reach."), gate["summary"]
    failing = (sections["format"]["status"] == "fail" or sections["accuracy"]["status"] == "failed"
               or sections["tags"]["status"] == "fail")
    limiting = [item["code"] for item in gate["warnings"]
                if item.get("severity") == "warning" and item["code"] in LIMITING_WARNING_CODES]
    if verdict == "GREEN":
        assert gate["passed"] is True and gate["issues"] == [] and limiting == []
        assert sections["format"] == {"status": "pass", "notes": []}
        assert sections["accuracy"]["status"] == "verified"
        assert sections["accuracy"]["accepted_without_evidence"] == []
        assert not failing
        assert gate["summary"].startswith("Accurate to your script and within YouTube's rules."), gate["summary"]
    elif verdict == "YELLOW":
        assert gate["passed"] is True and gate["issues"] == [] and not failing
        assert gate["accepted_candidates"]
        assert gate["summary"].startswith(("Usable, with something to look at first",
                                           "No rule is broken, but the wording could not be checked")), gate["summary"]
        assert "Accurate to your script" not in gate["summary"]
    else:
        assert failing, sections
        assert gate["issues"] or not gate["accepted_candidates"]
        assert gate["summary"].startswith("Not ready to upload"), gate["summary"]
    if sections["accuracy"]["status"] == "failed":
        assert verdict == "RED"
    if not gate["passed"]:
        assert verdict == "RED"
    if "claims_not_verified" in limiting:
        assert sections["accuracy"]["status"] != "verified" and verdict != "GREEN"


# ---- the checks check something ---------------------------------------------


def test_the_as_fact_reader_agrees_with_the_plans_own_table():
    # docs/GATE_V3_PLAN.md section 6: what must be accepted and what must be rejected.
    for text in ("What if it snowed in Chennai? Marina Beach turns white",
                 "Imagine snow on Marina Beach this Christmas"):
        assert not states_event_as_fact("chennai-snow", text), text
    for text in ("Snow in Chennai transforming Marina Beach for Christmas",
                 "It Snowed on Marina Beach Chennai Last Night",
                 "Snow in Chennai turns Marina Beach completely white for one unforgettable Christmas night."):
        assert states_event_as_fact("chennai-snow", text), text
    for text in ("What if humans vanished? NYC's subway could flood on a sunny day",
                 "Why NYC Subways Could Flood on a Sunny Day"):
        assert not states_event_as_fact("humans-disappeared", text), text
    for text in ("Why New York Subways Flood Only When It Rains",
                 "New York's Subway Floods in 36 Hours Without Humans"):
        assert states_event_as_fact("humans-disappeared", text), text
    # What the rules refused in the live run as stating the snow as fact.
    live = fixture("chennai-snow")["live"]["rejected_titles"]
    assert len(live) == 3 and all(states_event_as_fact("chennai-snow", row["title"]) for row in live)
    # And every title the owner approved reads as framed.
    for name in WHAT_IF:
        final = fixture(name)["owner_final"]
        for text in (final["title"], *final["other_titles"]):
            assert not NEWS.search(text), text
        assert not states_event_as_fact(name, final["title"]), final["title"]


def test_the_refused_thumbnail_texts_are_what_the_live_run_shipped():
    shipped = {str(text).casefold() for name in NAMES for text in fixture(name)["live"]["thumbnail_texts"]}
    listed = {text.casefold() for text in REFUSED_THUMBNAIL_TEXTS}
    # Ten of the twelve came from this run; "NEW YORK CITY" and "WATCH THIS" from the runs before it.
    assert listed - shipped == {"new york city", "watch this"}
    assert len(REFUSED_THUMBNAIL_TEXTS) == len(listed) == 12


def test_the_fixtures_hold_the_live_run_and_the_owners_copy():
    for name in NAMES:
        data = fixture(name)
        assert data["name"] == name and data["kind"] == ("what_if" if name in WHAT_IF else "quote")
        assert data["target_channel"] == ("Therla Bro" if name in OTHER_CHANNEL else "")
        first = data["writer_answers"][0]
        # The titles the gate refused that day lead the recorded answer.
        refused = [row["title"] for row in data["live"]["rejected_titles"]]
        assert first["variants"][:len(refused)] == refused
        assert set(data["live"]["title_variants"]) & set(data["writer_answers"][-1]["variants"])
        assert "#shorts" not in [tag.casefold() for tag in first["hashtags"]]
        assert not set(first["tags"]) & set(FIXED_TAGS)
        final = data["owner_final"]
        assert final["tags"][-2:] == FIXED_TAGS and len(final["hashtags"]) == 3
        assert " ".join(final["hashtags"]) in final["description"]
        assert len(final["title"]) <= 100


# ---- the recorded answer, replayed -----------------------------------------


@pytest.mark.parametrize("name", NAMES)
def test_the_request_is_served_and_saved_as_delivered(name):
    run = replay(name)
    assert run.status == 200, run.response
    assert run.response["generation_source"] == "gemini"
    # The real judge read the final copy: one request, every item answered.
    assert run.fake.count("review") == 1
    assert 1 <= run.fake.count("writer") <= 2 and run.fake.count("other") == 0, run.fake.kinds()
    review = run.response["generation_trace"]["fidelity_review"]
    assert (review["status"], review["requests"]) == ("reviewed", 1)
    listed = [(item["kind"], item["text"]) for item in review_items(run.fake.of("review")[0]["prompt"])]
    assert ("title", run.response["title"]) in listed
    # History holds what the creator received.
    for field in ("title", "title_variants", "description", "tags", "hashtags", "title_thumbnail_packages",
                  "upload_checklist", "creator_brief", "upload_timing"):
        assert run.saved[field] == run.response[field], field
    assert run.saved["generation_quality"]["sections"] == run.gate["sections"]
    assert run.saved["generation_quality"]["verdict"] == run.gate["verdict"]
    assert run.response["upload_description"].startswith(run.response["description"])
    # A title the gate refused that day, or refuses now, is in nothing the creator can copy.
    for row in run.gate["rejected_candidates"]:
        assert leaks(run.response, row["title"], whole=True) == [], row["title"]
        assert leaks(run.saved, row["title"], whole=True) == [], row["title"]


@pytest.mark.parametrize("name", NAMES)
def test_tags_end_with_the_fixed_tags_and_repeat_nothing(name):
    run = replay(name)
    for package in (run.response, run.saved, *run.response["multilang"].values()):
        tags = list(package["tags"])
        assert tags[-2:] == FIXED_TAGS, tags
        folded = [" ".join(tag.casefold().split()) for tag in tags]
        assert len(folded) == len(set(folded)), tags
        assert all(tag.strip() and not tag.startswith("#") for tag in tags), tags
    assert run.gate["sections"]["tags"]["fixed"] == FIXED_TAGS
    assert run.gate["required_shorts_tags_checked"] is True
    assert run.response["generation_trace"]["final_tags"] == run.response["tags"]
    rows = run.response["keyword_research"]["selected_keywords"]
    assert [row["keyword"] for row in rows] == run.response["tags"]


@pytest.mark.parametrize("name", NAMES)
def test_hashtags_end_with_shorts_and_number_at_most_three(name):
    run = replay(name)
    hashtags = list(run.response["hashtags"])
    assert 1 <= len(hashtags) <= 3, hashtags
    assert hashtags[-1] == "#shorts", hashtags
    folded = [tag.casefold() for tag in hashtags]
    assert len(folded) == len(set(folded)) and all(re.fullmatch(r"#\w+", tag) for tag in hashtags), hashtags
    # The description's hashtag line is those hashtags, and no other hashtag is anywhere in it.
    assert run.response["description"].splitlines()[-1].split() == hashtags
    assert re.findall(r"(?<!\w)#\w+", run.response["description"]) == hashtags
    assert run.saved["hashtags"] == hashtags


@pytest.mark.parametrize("name", NAMES)
def test_sections_and_summary_agree_with_the_verdict(name):
    run = replay(name)
    assert_verdict_text_agrees(run.gate, run.response["generation_trace"])
    assert_verdict_text_agrees(run.saved["generation_quality"], run.saved["generation_trace"])
    # Every item was supported with words of the script, so nothing is left unverified.
    assert run.gate["sections"]["accuracy"]["review_status"] == "reviewed"
    assert run.gate["verdict"] != "RED", run.gate["summary"]


@pytest.mark.parametrize("name", NAMES)
def test_every_number_in_the_title_and_description_is_in_the_script_or_the_stated_facts(name):
    run = replay(name)
    request = fixture(name)["request"]
    stated = numbers(f"{request['script']}\n{request.get('factual_claims', '')}")
    assert KNOWN_NUMBERS[name] <= stated, stated  # the reader reads this script's numbers
    for text in [*run.shipped_titles(), run.prose()]:
        assert numbers(text) <= stated, (text, sorted(numbers(text) - stated))
    for package in run.response["title_thumbnail_packages"]:
        assert numbers(package["thumbnail_text"]) <= stated | numbers(request.get("thumbnail_idea", "")), package


@pytest.mark.parametrize("name", WHAT_IF)
def test_a_what_if_script_never_ships_the_imagined_event_as_fact(name):
    run = replay(name)
    data = fixture(name)
    for title in run.shipped_titles():
        assert not states_event_as_fact(name, title), title
    for package in run.response["title_thumbnail_packages"]:
        assert not states_event_as_fact(name, package["title"]), package["title"]
    assert not states_event_as_fact(name, run.prose()), run.prose()
    # The titles the rules refused that day as stating the imagined event are still refused.
    for row in data["live"]["rejected_titles"]:
        if "hypothetical_stated_as_fact" in row["codes"] and states_event_as_fact(name, row["title"]):
            assert row["title"] not in run.shipped_titles()
            assert leaks(run.response, row["title"], whole=True) == [], row["title"]


@pytest.mark.parametrize("name", ["chennai-snow", "humans-disappeared"])
def test_planted_as_fact_copy_never_ships_even_when_the_review_supports_everything(name):
    run = replay(name, "as_fact")
    planted = fixture(name)["as_fact"]
    assert run.status == 200, run.response
    assert planted["titles"]
    for title in planted["titles"]:
        assert title not in run.shipped_titles(), title
        assert leaks(run.response, title, whole=True) == [], title
        assert leaks(run.saved, title, whole=True) == [], title
        assert title in [row["title"] for row in run.gate["rejected_candidates"]], title
    for title in run.shipped_titles():
        assert not states_event_as_fact(name, title), title
    if planted["description"]:
        # Contract 8.4: a description the gate refuses is replaced by the script's own sentences.
        assert planted["description"] not in run.response["description"]
        assert not states_event_as_fact(name, run.prose()), run.prose()
        assert leaks(run.response, planted["description"][:40]) == []
    assert_verdict_text_agrees(run.gate, run.response["generation_trace"])
    tags = run.response["tags"]
    assert tags[-2:] == FIXED_TAGS and run.response["hashtags"][-1] == "#shorts"


@pytest.mark.parametrize("name", QUOTES)
def test_the_whole_exact_quote_is_the_lead_title(name):
    run = replay(name)
    quote = fixture(name)["request"]["exact_quote"]
    title = run.response["title"]
    stem = quote.rstrip(". ")
    assert title.startswith(stem), title
    # Nothing follows the quote but its own full stop and, at most, an emoji.
    assert not re.search(r"[^\W_]", title[len(stem):]), title
    assert run.response["title_variants"][0] == title
    assert run.response["title_thumbnail_packages"][0]["title"] == title
    assert run.response["title_optimization"]["best_title"] == title
    assert title not in [row["title"] for row in run.gate["rejected_candidates"]]
    # A part of the quote never outranks the whole of it.
    assert run.gate["accepted_candidates"][0]["title"] == title


@pytest.mark.parametrize("name", OTHER_CHANNEL)
def test_a_package_for_therla_bro_gets_no_personal_timing_and_no_learning_examples(name):
    run = replay(name)
    assert fixture(name)["target_channel"] == "Therla Bro"
    for package in (run.response, run.saved):
        brief = package["creator_brief"]
        assert (brief["target_channel"], brief["channel_scope"]) == ("Therla Bro", "other")
        timing = package["upload_timing"]
        assert timing["personalized"] is False
        assert timing.get("basis") in {"no_reliable_pattern", "not_applicable"}, timing
        assert not timing.get("today_recommendation")
        assert package["personalization"]["status"] == "other_channel_not_applied"
        for row in package["title_thumbnail_packages"]:
            assert row["evidence_used"]["status"] == "other_channel_not_applied"
        assert package["generation_trace"]["channel_history"]["applied"] is False
    # The connected channel's results were not even read, and none of it reached a prompt.
    assert run.reads == {"learning": 0, "cohort": 0, "owned": 0, "retention": 0}
    for call in run.fake.calls:
        assert LEADER not in call["prompt"] and CONNECTED["title"] not in call["prompt"], call["kind"]
    assert LEADER not in json.dumps(run.response, ensure_ascii=False)


@pytest.mark.parametrize("name", CONNECTED_CHANNEL)
def test_the_connected_channels_own_package_still_gets_its_examples(name):
    # The control for the test above: the same harness does hand the connected channel its leading video.
    run = replay(name)
    assert run.response["creator_brief"]["channel_scope"] == "connected"
    assert run.reads["learning"] >= 1
    assert any(LEADER in call["prompt"] for call in run.fake.of("writer"))
    assert run.response["generation_trace"]["channel_history"]["applied"] is True


@pytest.mark.parametrize("name", NAMES)
def test_no_shipped_thumbnail_text_is_a_fragment_a_bare_name_or_filler(name):
    run = replay(name)
    refused = {text.casefold() for text in REFUSED_THUMBNAIL_TEXTS}
    for package in run.response["title_thumbnail_packages"]:
        line = " ".join(str(package["thumbnail_text"]).split())
        assert line.casefold() not in refused, (package["title"], line)
        assert package["thumbnail_source"] in THUMBNAIL_SOURCES, package
        assert (package["thumbnail_source"] == "none") == (line == ""), package


@pytest.mark.parametrize("name", NAMES)
def test_the_creators_own_overlay_text_is_the_leading_thumbnail_line(name):
    run = replay(name)
    idea = fixture(name)["request"]["thumbnail_idea"]
    creator_line = idea.split(":", 1)[1].strip()
    lead = run.response["title_thumbnail_packages"][0]
    assert lead["thumbnail_source"] == "creator_direction", lead
    assert " ".join(lead["thumbnail_text"].split()).casefold() in creator_line.casefold(), (lead, creator_line)


# ---- the owner's approved copy ----------------------------------------------


def owner_package(name: str) -> tuple[dict[str, Any], str, dict[str, Any]]:
    data = fixture(name)
    request = {key: value for key, value in data["request"].items() if key not in {"language", "video_language"}}
    script = request.pop("script")
    brief = build_creator_brief(script=script, language="english",
                                channel=channel_fields(data["target_channel"], CONNECTED), **request)
    final = data["owner_final"]
    package = {"title": final["title"], "variants": [final["title"], *final["other_titles"]],
               "description": final["description"], "tags": list(final["tags"]), "hashtags": list(final["hashtags"])}
    return package, script, brief


@pytest.mark.parametrize("name", NAMES)
def test_the_owners_approved_copy_passes_the_rules(name):
    package, script, brief = owner_package(name)
    gate = evaluate_package_quality(package, script=script, creator_brief=brief, language="english")
    assert gate["issues"] == [], gate["issues"]
    assert gate["rejected_candidates"] == [], gate["rejected_candidates"]
    assert [row["title"] for row in gate["accepted_candidates"]][0] == package["title"]
    assert gate["sections"]["accuracy"]["rejected"] == []
    assert gate["sections"]["format"] == {"status": "pass", "notes": []}
    assert gate["sections"]["tags"]["status"] != "fail"
    assert gate["required_shorts_tags_checked"] is True
    assert gate["verdict"] == "GREEN", (gate["summary"], gate["warnings"])
    # Nothing the owner chose is dropped: every tag and hashtag stays, credit lines and all.
    cleaned = apply_quality_gate(package, gate)
    assert cleaned["tags"] == package["tags"]
    assert cleaned["hashtags"] == package["hashtags"]
    assert cleaned["title"] == package["title"]
    assert cleaned["tags"][-2:] == FIXED_TAGS


@pytest.mark.parametrize("name", NAMES)
def test_the_owners_approved_copy_is_green_once_the_real_judge_has_read_it(name):
    package, script, brief = owner_package(name)
    span = " ".join(script.split()[:6])
    fake = FakeGemini(reviewer=lambda number, items, prompt: answers(items, span))
    with gemini(fake), gemini_client.request_budget(max_calls=1):
        review = fidelity_judge.review_package_fidelity(
            script=script, creator_brief=brief, titles=package["variants"],
            description=description_prose(package["description"]), thumbnail_texts=[], language="english",
            tags=[tag for tag in package["tags"] if tag not in FIXED_TAGS],
            hashtags=[tag for tag in package["hashtags"] if tag != "#shorts"])
    assert fake.kinds() == ["review"]
    assert review["status"] == "reviewed", review["reason"]
    assert [item["verdict"] for item in review["items"]] == ["supported"] * (len(package["variants"]) + 1)
    assert all(item["span_verified"] for item in review["items"])
    assert review["irrelevant_tags"] == [] and review["irrelevant_hashtags"] == []
    gate = evaluate_package_quality(package, script=script, creator_brief=brief, language="english",
                                    fidelity_review=review, final=True)
    assert gate["verdict"] == "GREEN", (gate["summary"], gate["issues"], gate["warnings"])
    assert gate["sections"]["accuracy"]["status"] == "verified"
    assert gate["sections"]["accuracy"]["checked_by"] == ["rules", "model"]
    assert gate["summary"].startswith("Accurate to your script and within YouTube's rules.")
    cleaned = apply_quality_gate(package, gate)
    assert (cleaned["title"], cleaned["tags"], cleaned["hashtags"]) == (
        package["title"], package["tags"], package["hashtags"])


@pytest.mark.parametrize("name", QUOTES)
def test_a_quote_package_made_only_of_the_quote_needs_no_review_to_be_green(name):
    # Plan 8.2: copy made only of the source's own sentences counts as read. This is why the
    # quote-only fallback of test_quote_short_contract.py is GREEN at the final gate too.
    _, script, brief = owner_package(name)
    data = fixture(name)
    quote = data["request"]["exact_quote"]
    package = {"title": quote, "variants": [quote], "description": f"“{quote}”",
               "tags": list(data["owner_final"]["tags"]), "hashtags": ["#quotes", "#shorts"]}
    gate = evaluate_package_quality(package, script=script, creator_brief=brief, language="english", final=True)
    assert gate["verdict"] == "GREEN", (gate["summary"], gate["warnings"])
    accuracy = gate["sections"]["accuracy"]
    assert (accuracy["status"], accuracy["checked_by"], accuracy["review_status"]) == ("verified", ["rules"], "not_run")
    assert "claims_not_verified" not in [item["code"] for item in gate["warnings"]]
    # One added sentence that is not the script's and it is no longer read: not GREEN without a review.
    added = {**package, "description": f"“{quote}”\n\nFor the ones who never said it out loud."}
    gate = evaluate_package_quality(added, script=script, creator_brief=brief, language="english", final=True)
    assert gate["verdict"] == "YELLOW", (gate["summary"], gate["issues"])
    assert "claims_not_verified" in [item["code"] for item in gate["warnings"]]
    assert gate["sections"]["accuracy"]["status"] == "not_verified"
