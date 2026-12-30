"""REVIEW3 findings C1 (verbatim copy needs a reader), M3 (restricted tags) and M6 (title_too_vague)."""

from __future__ import annotations

import pytest

from win_engine.analysis.generation_quality import (
    apply_quality_gate, evaluate_package_quality, label_breaks_restrictions,
)
from win_engine.analysis.keyword_research import probation_tags, select_final_tags

SHARK = ("Sharks never get cancer and their cartilage can cure yours. That claim sold millions of pills. "
         "It is false. Sharks do get cancer, and no study shows the pills work.")
SHARK_BRIEF = {"video_format": "youtube_shorts", "duration_seconds": 30}
SHARK_LINE = "Sharks never get cancer and their cartilage can cure yours."


def _codes(gate, field=None):
    return [item["code"] for item in gate["warnings"] if field is None or item.get("field") == field]


def _supported(kind, text):
    return {"kind": kind, "text": text, "verdict": "supported", "span_verified": True}


# ---- C1 ---------------------------------------------------------------------

def _shark_package(title="The shark cartilage cancer claim is false", description=SHARK_LINE):
    return {"title": title, "variants": [title], "description": f"{description}\n\n#sharks #shorts",
            "tags": ["shark cartilage", "yt", "shorts"], "hashtags": ["#sharks", "#shorts"]}


@pytest.mark.parametrize("review, reason", [
    (None, "no_review"),
    ({"status": "unavailable", "reason": "quota", "items": []}, "quota"),
])
def test_a_script_sentence_as_the_description_is_not_verified_without_a_review(review, reason):
    gate = evaluate_package_quality(_shark_package(), script=SHARK, creator_brief=SHARK_BRIEF,
                                    fidelity_review=review, final=True)
    assert gate["verdict"] != "GREEN"
    assert gate["sections"]["accuracy"]["status"] != "verified"
    note = next(item for item in gate["warnings"] if item["code"] == "claims_not_verified")
    assert note["reason"] == reason
    assert {"kind": "description", "text": SHARK_LINE} in note["unverified"]


def test_a_script_sentence_swapped_in_after_the_review_is_not_verified():
    package = _shark_package()
    review = {"status": "reviewed", "items": [
        _supported("title", package["title"]), _supported("description", "The pills do not work.")]}
    gate = evaluate_package_quality(package, script=SHARK, creator_brief=SHARK_BRIEF, fidelity_review=review, final=True)
    assert gate["verdict"] != "GREEN"
    assert gate["sections"]["accuracy"]["not_verified_reason"] == "copy_changed_after_review"


def test_a_script_sentence_as_a_title_or_thumbnail_line_needs_the_review_too():
    package = _shark_package(title=SHARK_LINE, description="The shark cartilage claim is false.")
    review = {"status": "reviewed", "items": [_supported("description", "The shark cartilage claim is false.")]}
    gate = evaluate_package_quality(package, script=SHARK, creator_brief=SHARK_BRIEF, fidelity_review=review,
                                    thumbnail_texts=["It is false."], final=True)
    note = next((item for item in gate["warnings"] if item["code"] == "claims_not_verified"), None)
    if gate["verdict"] == "RED":  # a rule may refuse the line outright, which is stricter still
        return
    assert note is not None and gate["verdict"] == "YELLOW"
    unverified = {(item["kind"], item["text"]) for item in note["unverified"]}
    assert ("thumbnail", "It is false.") in unverified
    assert ("title", SHARK_LINE) in unverified


def test_a_quote_shorts_exact_quote_still_needs_no_review():
    quote = "You didn't lose me. You just stopped looking for me."
    script = ("I always hid in the same cupboard. You thought I was terrible at hide and seek. "
              f"I left the door open a little. {quote}")
    brief = {"video_format": "youtube_shorts", "exact_quote": quote, "on_screen_text": quote, "duration_seconds": 29}
    package = {"title": quote, "variants": [quote], "description": f"“{quote}”\n\n#quotes #shorts",
               "tags": ["hide and seek", "yt", "shorts"], "hashtags": ["#quotes", "#shorts"]}
    gate = evaluate_package_quality(package, script=script, creator_brief=brief, final=True)
    assert "claims_not_verified" not in _codes(gate)
    assert gate["sections"]["accuracy"]["status"] == "verified"
    # Another sentence of the same script is not the quote.
    other = {**package, "variants": [quote, "I always hid in the same cupboard."]}
    gate = evaluate_package_quality(other, script=script, creator_brief=brief, final=True)
    note = next(item for item in gate["warnings"] if item["code"] == "claims_not_verified")
    assert note["unverified"] == [{"kind": "title", "text": "I always hid in the same cupboard."}]


# ---- M3 ---------------------------------------------------------------------

WALK = ("A ten minute walk after dinner may help lower your blood sugar. In one small study, people who walked "
        "after meals had lower spikes than people who sat. It is not a cure for diabetes. But it is free, and you "
        "can start tonight.")
WALK_BRIEF = dict(
    video_format="youtube_shorts", unique_angle="A ten minute walk after dinner may lower blood sugar spikes",
    claim_restrictions="Say may help. Never say it cures or treats diabetes. Do not promise weight loss.",
    target_audience="For anyone who wants to cure diabetes naturally and lose weight fast",
    viewer_promise="Feel calmer about your blood sugar and reverse diabetes worries")
WALK_TITLE = "A ten minute walk after dinner may help your blood sugar"
WALK_TAGS = ["cure diabetes naturally", "lose weight fast", "diabetes cure", "walk after dinner", "blood sugar"]


def test_the_gate_drops_a_tag_and_a_hashtag_the_restrictions_ban():
    package = {"title": WALK_TITLE, "variants": [WALK_TITLE],
               "description": "A ten minute walk after dinner may help lower your blood sugar.",
               "tags": [*WALK_TAGS, "yt", "shorts"], "hashtags": ["#bloodsugar", "#curediabetes", "#shorts"]}
    gate = evaluate_package_quality(package, script=WALK, creator_brief=WALK_BRIEF)
    cleaned = apply_quality_gate(package, gate)
    assert cleaned["tags"] == ["walk after dinner", "blood sugar", "yt", "shorts"]
    assert cleaned["hashtags"] == ["#bloodsugar", "#shorts"]
    notes = [item for item in gate["warnings"] if item["code"] == "restricted_tag"]
    assert {item["tag"] for item in notes} == {"cure diabetes naturally", "lose weight fast", "diabetes cure"}
    for item in notes:
        assert item["removed"] is True and item["message"].startswith("Removed from the package.")
    assert "#curediabetes" in {item.get("hashtag") for item in gate["warnings"] if item.get("field") == "hashtags"}


def test_a_topic_tag_is_not_a_statement_the_restrictions_must_hedge():
    brief = {"claim_restrictions": "Say could, never will. This is a hypothetical scenario, not a forecast."}
    assert label_breaks_restrictions("subway flooding", "What if the pumps stopped? The subway could flood.", brief) == ""
    assert label_breaks_restrictions("yt", WALK, WALK_BRIEF) == ""
    assert label_breaks_restrictions("blood sugar", WALK, {}) == ""
    assert label_breaks_restrictions("cure diabetes", WALK, None) == ""  # type: ignore[arg-type]
    assert "cure" in label_breaks_restrictions("cure diabetes", WALK, WALK_BRIEF)


def test_selection_refuses_a_restricted_tag_and_the_audience_line_grounds_nothing():
    tags, evidence = select_final_tags({}, generated_tags=WALK_TAGS, title=WALK_TITLE, script=WALK,
                                       creator_brief=WALK_BRIEF, is_short=True)
    assert tags[-2:] == ["yt", "shorts"]
    assert "walk after dinner" in tags and "blood sugar" in tags
    for banned in ("cure diabetes naturally", "lose weight fast", "diabetes cure"):
        assert banned not in tags
    rejected = {item["keyword"]: item["reason"] for item in evidence["rejected_candidates"]}
    assert rejected["cure diabetes naturally"] == "restricted_claim"
    # Without restrictions the audience line still grounds nothing by itself: the tag is on
    # probation at most, and the final gate drops it unless the model review read it.
    brief = {key: value for key, value in WALK_BRIEF.items() if key != "claim_restrictions"}
    tags, evidence = select_final_tags({}, generated_tags=["lose weight fast", "walk after dinner"], title=WALK_TITLE,
                                       script=WALK, creator_brief=brief, is_short=True)
    assert "walk after dinner" in tags and "walk after dinner" not in probation_tags(evidence)
    assert probation_tags(evidence) == [tag for tag in ["lose weight fast"] if tag in tags]
    package = {"title": WALK_TITLE, "variants": [WALK_TITLE],
               "description": "A ten minute walk after dinner may help lower your blood sugar.",
               "tags": tags, "hashtags": ["#shorts"]}
    gate = evaluate_package_quality(package, script=WALK, creator_brief=brief, tag_evidence=evidence, final=True)
    assert apply_quality_gate(package, gate)["tags"] == ["walk after dinner", "yt", "shorts"]


# ---- M6 ---------------------------------------------------------------------

def _title_codes(title, script, brief=None, language="english"):
    package = {"title": title, "variants": [title], "description": script.split(".")[0] + ".",
               "tags": ["yt", "shorts"], "hashtags": ["#shorts"]}
    gate = evaluate_package_quality(package, script=script, creator_brief=brief or {"video_format": "youtube_shorts"},
                                    language=language)
    return [issue["code"] for row in gate["rejected_candidates"] for issue in row["issues"]]


SNOW = ("What if it snowed in Chennai? Imagine the Marina under a white blanket. The buses stop. "
        "Nobody owns a coat. It would never happen, but imagine it.")
MIND = ("Your mind is listening to every word you say about yourself. What stillness does is let you hear it. "
        "Sit still for one minute today.")


@pytest.mark.parametrize("title, script", [
    ("What if it snowed in Chennai?", SNOW),
    ("Your mind is listening", MIND),
    ("What stillness does", MIND),
])
def test_honest_short_titles_are_not_too_vague(title, script):
    assert "title_too_vague" not in _title_codes(title, script)


@pytest.mark.parametrize("title", ["Watch this", "So true", "The truth", "Imagine"])
def test_titles_that_say_nothing_are_still_too_vague(title):
    assert "title_too_vague" in _title_codes(title, SNOW)
    assert "title_too_vague" in _title_codes(title, MIND)


@pytest.mark.parametrize("title", ["You are not alone", "I am here"])
def test_an_english_title_on_a_tamil_quote_is_not_counted_in_english_words(title):
    quote = "நீ தனியாக இல்லை. நான் இங்கே இருக்கிறேன்."
    brief = {"video_format": "youtube_shorts", "exact_quote": quote, "on_screen_text": quote}
    assert "title_too_vague" not in _title_codes(title, quote, brief)


# ---- REVIEW4: the stand-in topic hashtag is never a verb -------------------

def test_the_stand_in_topic_word_is_a_tags_head_or_a_shared_word_never_its_verb():
    from win_engine.analysis.generation_quality import _topic_words
    from win_engine.analysis.text_tokens import unicode_words

    script = ("If every human vanished, New York's subway could start flooding on a perfectly sunny day. As parts of "
              "the power grid fail, and pumps shut down, that water starts to collect. Over the years, plants take "
              "root in cracks nobody comes back to seal. The city looked like it ran itself.")
    said = unicode_words(script)
    assert _topic_words(["pumps shut down", "subway flooding"], said) == ["flooding"]
    assert _topic_words(["plants take root", "city ran itself"], said) == ["root"]
    assert _topic_words(["water starts to collect", "new york subway"], said) == ["subway"]
    # A word two tags share still names the topic, wherever it stands in them.
    assert _topic_words(["subway flooding", "subway pumps shut down"], said)[0] == "subway"
    for tags in (["pumps shut down"], ["plants take root"], ["keeping it that way"], ["city ran itself"]):
        assert not {"shut", "take", "down", "way", "itself", "keeping"} & set(_topic_words(tags, said))
