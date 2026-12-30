"""Candidates on probation: fitting topic tags that share too few words with the script.

The live hide-and-seek run (24 Dec 2026) shipped ``yt`` and ``shorts`` alone:
every subject candidate was refused for low word overlap. Such candidates now
fill a Short's list up to three, marked ``probation``, and the final gate
ships one only when the model review read it and did not call it irrelevant.
"""

from __future__ import annotations

import copy
import json
from pathlib import Path

import pytest

from win_engine.analysis import keyword_research as kr
from win_engine.analysis.generation_quality import apply_quality_gate, evaluate_package_quality
from win_engine.analysis.keyword_research import (
    PROBATION_REASON, confirm_final_tag_demand, probation_tags, select_final_tags, synchronize_tag_evidence,
)

FIXTURE = json.loads((Path(__file__).parent / "fixtures" / "r3_hide_and_seek_tags.json").read_text(encoding="utf-8"))
FIXED = ["yt", "shorts"]
EXPECTED = ["growing apart quotes", "childhood friendship", "lost connections"]


class _NoSuggestions:
    """YouTube answers every question with nothing close; counts what it was asked."""

    def __init__(self) -> None:
        self.asked: list[str] = []

    def fetch(self, queries, language=None, region=None):
        self.asked.extend(queries)
        return {"status": "ok", "suggestions": {query: [] for query in queries}}


def _select(research=None, generated_tags=(), brief=None, is_short=True):
    return select_final_tags(
        copy.deepcopy(research or FIXTURE["keyword_research"]), generated_tags=list(generated_tags),
        title=FIXTURE["title"], script=FIXTURE["script"],
        creator_brief=copy.deepcopy(brief or FIXTURE["creator_brief"]), is_short=is_short,
    )


def _confirmed(**options):
    tags, evidence = _select(**options)
    return confirm_final_tag_demand(tags, evidence, language="english", region="global", short_form=True,
                                    suggest=_NoSuggestions())


def _review(tags_sent, tags_judged=None, irrelevant=(), status="reviewed", reason=""):
    return {
        "status": status, "reason": reason,
        "items": [
            {"kind": "title", "text": FIXTURE["title"], "verdict": "supported", "span_verified": True},
            {"kind": "description", "text": FIXTURE["description"], "verdict": "supported", "span_verified": True},
        ],
        "irrelevant_tags": [{"text": text, "reason": "not what this video is about"} for text in irrelevant],
        "irrelevant_hashtags": [],
        "label_review": {"tags_sent": tags_sent, "tags_judged": tags_sent if tags_judged is None else tags_judged,
                         "hashtags_sent": 2, "hashtags_judged": 2},
    }


def _gate(tags, evidence, **options):
    package = {"title": FIXTURE["title"], "variants": [FIXTURE["title"]], "description": FIXTURE["description"],
               "tags": list(tags), "hashtags": list(FIXTURE["hashtags"])}
    gate = evaluate_package_quality(package, script=FIXTURE["script"], creator_brief=FIXTURE["creator_brief"],
                                    language="english", tag_evidence=evidence, **options)
    return gate, apply_quality_gate(package, gate)["tags"]


def _tag_notes(gate, code):
    return [item for item in gate["warnings"] if item.get("field") == "tags" and item.get("code") == code]


# ---- selection ------------------------------------------------------------

def test_hide_and_seek_takes_three_probation_tags_then_the_fixed_tags():
    tags, evidence = _select()
    assert tags == [*EXPECTED, *FIXED]
    assert probation_tags(evidence) == EXPECTED
    assert evidence["probation_tags"] == EXPECTED
    rows = {row["keyword"]: row for row in evidence["selected_keywords"]}
    for tag in EXPECTED:
        assert rows[tag]["probation"] is True
        assert rows[tag]["probation_reason"] == PROBATION_REASON
        # Honest provenance: the row is the research row, not a rewritten one.
        assert rows[tag]["source_classification"] == "script_derived"
        assert rows[tag]["source_support_score"] < 50
    for tag in FIXED:
        assert "probation" not in rows[tag]
    rejected = {item["keyword"]: item["reason"] for item in evidence["rejected_candidates"]}
    assert not set(EXPECTED) & set(rejected)
    # What was not taken is still rejected, for the reason it had.
    assert rejected["growing apart from childhood friends"] == "too_long_for_a_short_tag"
    assert rejected["emotional distance"] == "weak_source_support"
    assert [row.get("probation") for row in evidence["tag_provenance"]] == [True, True, True, None, None]


def test_probation_only_tops_the_list_up_to_three():
    # One writer tag stands by itself, so two candidates go on probation, not three.
    tags, evidence = _select(generated_tags=["childhood friend quotes"])
    subject = [tag for tag in tags if tag not in FIXED]
    assert len(subject) == 3 and tags[-2:] == FIXED
    assert len(probation_tags(evidence)) == 3 - len([tag for tag in subject if tag not in probation_tags(evidence)])


def test_a_short_with_three_subject_tags_takes_no_probation_tag():
    pool = [dict(row) for row in FIXTURE["keyword_research"]["candidates"]]
    chosen = [{"keyword": name, "classification": "core_topic"} for name in ("first tag", "second thing", "third topic")]
    assert kr._take_probation_tags(chosen, pool, {}, set(), reserved=FIXED) == []


def test_never_more_than_the_probation_limit(monkeypatch):
    monkeypatch.setattr(kr, "_SHORT_SPARSE_TAG_COUNT", 9)
    pool = [{"keyword": f"{word} topic", "classification": "secondary_topic", "keyword_relevance_score": 60}
            for word in ("alpha", "bravo", "charlie", "delta", "echo", "foxtrot", "golf", "hotel")]
    assert len(kr._take_probation_tags([], pool, {}, set(), reserved=FIXED)) == kr.PROBATION_TAG_LIMIT == 5


def test_searched_candidates_come_first():
    pool = [
        {"keyword": "lost connections", "classification": "secondary_topic", "keyword_relevance_score": 90},
        {"keyword": "growing apart quotes", "classification": "search_intent", "keyword_relevance_score": 55},
    ]
    suggestions = {"suggestions": {"growing apart": ["growing apart quotes"]}}
    taken = kr._take_probation_tags(
        [{"keyword": "one"}, {"keyword": "two"}], pool, kr._demand_index(suggestions),
        kr._answered_queries(suggestions), reserved=FIXED)
    assert [row["keyword"] for row in taken] == ["growing apart quotes"]
    assert taken[0]["demand_state"] == "searched"


def test_foreign_subject_entity_and_long_candidates_never_go_on_probation():
    research = copy.deepcopy(FIXTURE["keyword_research"])
    template = next(row for row in research["candidates"] if row["keyword"] == "childhood friendship")
    foreign = {**template, "keyword": "missing a partner", "keyword_relevance_score": 99}
    entity = {**template, "keyword": "cupboard kid", "source": "entity", "sources": ["entity"],
              "keyword_relevance_score": 99}
    advice = {**template, "keyword": "how to fix a friendship", "keyword_relevance_score": 99}
    research["candidates"] = [foreign, entity, advice, *research["candidates"]]
    tags, evidence = _select(research=research)
    assert tags[-2:] == FIXED
    for keyword in ("missing a partner", "cupboard kid", "how to fix a friendship",
                    "growing apart from childhood friends"):
        assert keyword not in tags
        assert keyword not in probation_tags(evidence)
        assert any(item["keyword"] == keyword for item in evidence["rejected_candidates"])
    assert len(probation_tags(evidence)) == 3


def test_a_near_copy_of_a_kept_tag_is_not_taken():
    pool = [{"keyword": "friendship childhood", "classification": "secondary_topic", "keyword_relevance_score": 80},
            {"keyword": "lost connections", "classification": "secondary_topic", "keyword_relevance_score": 60}]
    taken = kr._take_probation_tags([{"keyword": "childhood friendship"}], pool, {}, set(), reserved=FIXED)
    assert [row["keyword"] for row in taken] == ["lost connections"]


def test_long_videos_take_no_probation_tag():
    brief = {**FIXTURE["creator_brief"], "video_format": "long_form", "duration_seconds": 600.0}
    tags, evidence = _select(brief=brief, is_short=False)
    assert "yt" not in tags and "shorts" not in tags
    assert probation_tags(evidence) == [] and evidence["probation_tags"] == []
    assert not any(row.get("probation") for row in evidence["selected_keywords"])
    rejected = {item["keyword"]: item["reason"] for item in evidence["rejected_candidates"]}
    for tag in ("childhood friendship", "lost connections", "growing apart quotes"):
        assert tag not in tags and rejected[tag] == "weak_source_support"


# ---- evidence carries the mark --------------------------------------------

def test_confirm_final_tag_demand_keeps_the_mark_and_is_idempotent():
    tags, evidence = _select()
    client = _NoSuggestions()
    first, checked = confirm_final_tag_demand(tags, evidence, language="english", region="global",
                                              short_form=True, suggest=client)
    assert first == [*EXPECTED, *FIXED]
    assert probation_tags(checked) == EXPECTED
    again = _NoSuggestions()
    second, rechecked = confirm_final_tag_demand(first, checked, language="english", region="global",
                                                 short_form=True, suggest=again)
    assert second == first and again.asked == []
    assert probation_tags(rechecked) == EXPECTED
    assert rechecked["selected_keywords"] == checked["selected_keywords"]
    assert probation_tags(evidence) == EXPECTED  # the evidence passed in is not changed


def test_synchronize_carries_the_mark_and_records_a_dropped_probation_tag():
    tags, evidence = _select()
    kept = [EXPECTED[0], EXPECTED[2], *FIXED]
    result = synchronize_tag_evidence(evidence, kept)
    assert probation_tags(result) == [EXPECTED[0], EXPECTED[2]]
    assert {"keyword": EXPECTED[1], "reason": "probation_not_kept", "source": "semantic"} in result["rejected_candidates"]
    again = synchronize_tag_evidence(result, kept)
    assert again["rejected_candidates"] == result["rejected_candidates"]


def test_the_fixed_tags_are_never_on_probation():
    tags, evidence = _confirmed()
    for row in evidence["selected_keywords"]:
        if row["keyword"] in FIXED:
            row["probation"] = True
    assert probation_tags(evidence) == EXPECTED
    gate, shipped = _gate(tags, evidence, final=True)
    assert shipped == FIXED
    assert not [item for item in _tag_notes(gate, "probation_tag_not_reviewed") if item["tag"] in FIXED]
    assert synchronize_tag_evidence(evidence, tags)["probation_tags"] == EXPECTED


def test_probation_tags_reads_anything():
    assert probation_tags(None) == [] and probation_tags({"selected_keywords": "x"}) == []
    assert probation_tags({"selected_keywords": [None, {"keyword": "a b", "probation": "yes"}]}) == []


# ---- the gate -------------------------------------------------------------

def test_reviewed_tags_ship_and_do_not_limit_the_verdict():
    tags, evidence = _confirmed()
    gate, shipped = _gate(tags, evidence, final=True, fidelity_review=_review(3))
    assert shipped == [*EXPECTED, *FIXED]
    assert gate["verdict"] == "GREEN"
    assert not [item for item in gate["warnings"] if item.get("field") == "tags" and item.get("removed")]
    assert not _tag_notes(gate, "non_contextual_tags")
    section = gate["sections"]["tags"]
    assert section["subject"] == 3 and section["probation_kept"] == 3 and section["fixed"] == FIXED


def test_a_tag_the_review_calls_irrelevant_is_dropped_and_the_others_stay():
    tags, evidence = _confirmed()
    gate, shipped = _gate(tags, evidence, final=True, fidelity_review=_review(3, irrelevant=["lost connections"]))
    assert shipped == ["growing apart quotes", "childhood friendship", *FIXED]
    notes = _tag_notes(gate, "irrelevant_tag")
    assert [item["tag"] for item in notes] == ["lost connections"] and notes[0]["removed"] is True
    assert not _tag_notes(gate, "probation_tag_not_reviewed")
    assert not _tag_notes(gate, "non_contextual_tags")
    assert gate["sections"]["tags"]["probation_kept"] == 2


@pytest.mark.parametrize("review, reason", [
    (None, "no_review"),
    (_review(3, status="unavailable", reason="provider_error"), "provider_error"),
    (_review(0), "tags_not_sent"),
    (_review(3, tags_judged=0), "tags_not_judged"),
    (_review(3, tags_judged=2), "tags_not_judged"),
    ({"status": "reviewed", "items": []}, "tags_not_sent"),
])
def test_unread_probation_tags_are_dropped_at_the_final_gate(review, reason):
    tags, evidence = _confirmed()
    gate, shipped = _gate(tags, evidence, final=True, fidelity_review=review)
    assert shipped == FIXED
    notes = _tag_notes(gate, "probation_tag_not_reviewed")
    assert [item["tag"] for item in notes] == EXPECTED
    for item in notes:
        assert item["removed"] is True and item["message"].startswith("Removed from the package.")
        assert item["reason"] == reason
    assert _tag_notes(gate, "non_contextual_tags")
    assert gate["verdict"] == "YELLOW"
    section = gate["sections"]["tags"]
    assert section["subject"] == 0 and section["probation_kept"] == 0 and section["fixed"] == FIXED


def test_the_review_names_the_tags_it_left_unanswered():
    tags, evidence = _confirmed()
    review = _review(3, tags_judged=2)
    review["label_review"]["tags_unjudged"] = ["Lost Connections"]
    gate, shipped = _gate(tags, evidence, final=True, fidelity_review=review)
    assert shipped == ["growing apart quotes", "childhood friendship", *FIXED]
    assert [item["tag"] for item in _tag_notes(gate, "probation_tag_not_reviewed")] == ["lost connections"]


@pytest.mark.parametrize("options", [{}, {"enforce_final_tag_rules": False},
                                      {"fidelity_review": _review(0, status="unavailable", reason="x")}])
def test_an_intermediate_gate_never_drops_a_probation_tag(options):
    tags, evidence = _confirmed()
    gate, shipped = _gate(tags, evidence, **options)
    assert shipped == [*EXPECTED, *FIXED]
    dropped = {"probation_tag_not_reviewed", "unrelated_tag", "weak_research_tag_support",
               "weak_combined_tag_support", "missing_tag_support"}
    assert not [item for item in gate["warnings"] if item.get("code") in dropped]


@pytest.mark.parametrize("provenance, score", [("research_discovered", 10), ("combined", 10)])
def test_support_score_codes_leave_a_probation_row_alone(provenance, score):
    tags, evidence = _confirmed()
    for row in evidence["selected_keywords"]:
        if row.get("probation"):
            row.update(source_classification=provenance, source_support_score=score, source_support="")
    gate, shipped = _gate(tags, evidence)
    assert shipped == [*EXPECTED, *FIXED]
    gate, shipped = _gate(tags, evidence, final=True, fidelity_review=_review(3))
    assert shipped == [*EXPECTED, *FIXED]
    # The same rows without the mark are judged by the score rules as before.
    for row in evidence["selected_keywords"]:
        row.pop("probation", None)
    gate, shipped = _gate(tags, evidence)
    assert shipped == FIXED


def test_hard_tag_rules_still_apply_to_a_probation_tag():
    tags, evidence = _confirmed()
    long_tag = "x" * 101
    evidence["selected_keywords"].insert(0, {**evidence["selected_keywords"][0], "keyword": long_tag})
    gate, shipped = _gate([long_tag, *tags], evidence, final=True, fidelity_review=_review(4))
    assert long_tag not in shipped and shipped == [*EXPECTED, *FIXED]
    assert _tag_notes(gate, "tag_too_long") and not _tag_notes(gate, "probation_tag_not_reviewed")


# ---- writer tags with no research row (REVIEW4 A3) --------------------------

SUBWAY = (
    "If every human vanished, New York's subway could start flooding on a perfectly sunny day. Look at the tracks. "
    "Water seeps in, even when it isn't raining. On a typical day, the pumps pull out about thirteen million gallons. "
    "As parts of the power grid fail, and pumps shut down, that water starts to collect."
)
SUBWAY_TITLE = "New York's subway could flood on a sunny day"
OWN = ["new york subway", "subway flooding"]


def _subway(tags, **brief):
    brief = {"video_format": "youtube_shorts", **brief}
    selected, evidence = select_final_tags({}, generated_tags=list(tags), title=SUBWAY_TITLE, script=SUBWAY,
                                           creator_brief=brief, is_short=True)
    return selected, evidence, brief


def _subway_gate(tags, evidence, brief, **options):
    package = {"title": SUBWAY_TITLE, "variants": [SUBWAY_TITLE], "description": "Look at the tracks.",
               "tags": list(tags), "hashtags": ["#shorts"]}
    gate = evaluate_package_quality(package, script=SUBWAY, creator_brief=brief, language="english",
                                    tag_evidence=evidence, **options)
    return gate, apply_quality_gate(package, gate)["tags"]


@pytest.mark.parametrize("foreign, brief", [
    (["mrbeast subway", "fortnite subway tracks"], {}),
    (["hackers shut down pumps"], {"unique_angle": "hackers are a myth"}),
    (["subway terror attack"], {"unique_angle": "This is not about terrorism or a terror attack"}),
    (["mrbeast subway"], {"target_audience": "fans of MrBeast and Taylor Swift"}),
])
def test_a_writer_tag_that_does_not_stand_by_itself_never_ships_unread(foreign, brief):
    tags, evidence, brief = _subway([*foreign, *OWN], **brief)
    assert tags[-2:] == FIXED
    for tag in OWN:
        assert tag in tags and tag not in probation_tags(evidence)
    for tag in foreign:
        # On the list only as a probation tag, or refused outright.
        assert tag in probation_tags(evidence) or tag not in tags
    for review in (None, {"status": "unavailable", "reason": "http_500", "items": []}):
        gate, shipped = _subway_gate(tags, evidence, brief, final=True, fidelity_review=review)
        assert sorted(shipped[:-2]) == sorted(OWN) and shipped[-2:] == FIXED
        assert {item["tag"] for item in _tag_notes(gate, "probation_tag_not_reviewed")} == set(probation_tags(evidence))
    # The review read the tags: it is the judge, and what it calls irrelevant goes.
    sent = len(tags) - 2
    review = {"status": "reviewed", "items": [],
              "irrelevant_tags": [{"text": tag, "reason": "The script never mentions it."} for tag in foreign],
              "label_review": {"tags_sent": sent, "tags_judged": sent}}
    gate, shipped = _subway_gate(tags, evidence, brief, final=True, fidelity_review=review)
    assert sorted(shipped[:-2]) == sorted(OWN) and shipped[-2:] == FIXED


def test_a_writer_tag_in_the_creators_own_words_ships_without_the_review():
    tags, evidence, brief = _subway(["new york subway", "subway flooding", "subway pumps"])
    assert sorted(tags[:-2]) == ["new york subway", "subway flooding", "subway pumps"] and tags[-2:] == FIXED
    assert probation_tags(evidence) == []
    gate, shipped = _subway_gate(tags, evidence, brief, final=True)
    assert shipped == tags


def test_negated_and_denied_subjects_are_read_from_the_source():
    assert kr._negated_roots("This is not about terrorism or a terror attack.") == {"terrorism"}
    assert kr._negated_roots("Hackers are a myth. It isn't raining.") == {"raining", "hackers"}
    assert kr._names_negated("subway terror attack", {"terrorism"})
    assert kr._names_negated("subway hackers", {"hackers"})
    assert not kr._names_negated("subway flooding", {"terrorism", "hackers"})
    assert not kr._names_negated("subway flooding", set())
