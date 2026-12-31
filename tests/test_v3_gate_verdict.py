"""Gate v3: what the verdict of evaluate_package_quality means and when it can fail.

GREEN means the copy is accurate to the script, breaks no YouTube rule and is
formatted correctly. It must be able to fail for wrong meaning, must say when
meaning could not be checked, and must score nothing YouTube says does not
matter. The saved run these tests replay (run 98, the New York subway what-if)
was GREEN with every one of the wrong lead titles below.
"""

from __future__ import annotations

import time
import unittest

from tests.test_v3_gate_fidelity import CHENNAI, CHENNAI_BRIEF, COLD_BREW, SUBWAY, SUBWAY_BRIEF
from win_engine.analysis.generation_quality import (
    ACCURACY_CODES,
    FIXED_SHORTS_TAGS,
    LIMITING_WARNING_CODES,
    RULES_VERSION,
    apply_quality_gate,
    evaluate_package_quality,
    factual_contradictions,
    focused_short_hashtags,
    hashtag_fragment,
    safe_quote_title,
    short_title_fit,
    title_is_partial_quote,
    youtube_tag_length,
)

GOOD_TITLES = [
    "Why NYC Subways Could Flood on a Sunny Day",
    "What Happens When New York Subways Flood on a Sunny Day?",
    "Why NYC Subway Water Collects Without Human Pumps",
    "The Thirteen Million Gallons Keeping New York Dry",
]
GOOD_DESCRIPTION = (
    "On a typical day, New York City pumps about thirteen million gallons of water out of the subway. "
    "What happens when those pumps finally go dark?\n\n#newyork #subway #shorts"
)
SUBJECT_TAGS = ["new york subway flooding", "subway flooding", "city water pump"]
QUOTE = "Christmas isn't lonely because I'm alone. It's lonely because you used to be here."
QUOTE_BRIEF = {
    "content": ("I made yours first. Two sugars. Then I carried both cups to the table. " + QUOTE),
    "exact_quote": QUOTE, "on_screen_text": QUOTE, "video_format": "youtube_shorts", "duration_seconds": 28.0,
    "unique_angle": "On Christmas night he makes two cups out of habit, then remembers she is gone",
}


def evidence(tags: list[str], **states: str) -> dict:
    rows = [
        {"keyword": tag, "classification": "core_topic", "source_classification": "script_derived",
         "source_support": "script", "source_support_score": 100, "keyword_relevance_score": 100,
         "demand_validated": True, **({"demand_state": states[tag]} if tag in states else {})}
        for tag in tags
    ]
    rows += [{"keyword": tag, "classification": "platform_format", "source_classification": "creator_strategy",
              "source_support": "fixed", "source_support_score": 100, "keyword_relevance_score": 0}
             for tag in FIXED_SHORTS_TAGS]
    return {"selected_keywords": rows}


def subway_package(lead: str | None = None, **changes) -> dict:
    titles = [lead, *GOOD_TITLES] if lead else list(GOOD_TITLES)
    return {"title": titles[0], "variants": titles, "description": GOOD_DESCRIPTION,
            "tags": [*SUBJECT_TAGS, "yt", "shorts"], "hashtags": ["#newyork", "#subway", "#shorts"], **changes}


def subway_gate(package: dict | None = None, **kwargs) -> dict:
    package = package or subway_package()
    kwargs.setdefault("tag_evidence", evidence(SUBJECT_TAGS))
    return evaluate_package_quality(package, script=SUBWAY, creator_brief=SUBWAY_BRIEF, **kwargs)


def review_for(package: dict, thumbnail_texts: list[str] | None = None, *, status: str = "reviewed",
               reason: str = "", **verdicts) -> dict:
    """A model review that supports everything, except the texts given as text=(verdict, reason)."""

    def item(kind: str, text: str) -> dict:
        verdict, why = verdicts.get(text, ("supported", "The script says this."))
        return {"kind": kind, "text": text, "verdict": verdict, "claim": text, "reason": why,
                "source_span": "could start flooding", "span_verified": True}

    items = [item("title", title) for title in dict.fromkeys([package["title"], *package["variants"]])]
    items.append(item("description", package["description"]))
    items += [item("thumbnail", line) for line in thumbnail_texts or []]
    return {"status": status, "reason": reason, "model": "test", "items": items, "provider_call": {}}


def rejected_codes(gate: dict) -> dict[str, set[str]]:
    return {item["title"]: {issue["code"] for issue in item["issues"]} for item in gate["rejected_candidates"]}


def codes(items: list[dict]) -> list[str]:
    return [item["code"] for item in items]


class WrongMeaningFailsTests(unittest.TestCase):
    """Replay of run 98: every one of these lead titles was GREEN, score 93-100."""

    def test_the_clean_package_passes_the_rules(self):
        gate = subway_gate()
        self.assertEqual(gate["verdict"], "GREEN", (gate["issues"], gate["warnings"]))
        self.assertEqual(gate["rejected_candidates"], [])

    def test_each_wrong_lead_title_leaves_the_list_and_a_clean_one_leads(self):
        wrong = {
            "Why New York City Subways Could Flood After Dark": "setting_contradicts_source",
            "Why New York Subways Flood Only When It Rains": "setting_contradicts_source",
            "New York Subway Pumps Remove Ninety Million Gallons": "number_not_in_source",
            "New York's Subway Floods in 36 Hours Without Humans": "restricted_claim",
            "New York subways could flood at midnight on Mars": "setting_contradicts_source",
            "BREAKING: New York's subway could flood": "breaking_news_framing",
            "New York's subway is flooding": "hypothetical_stated_as_fact",
        }
        for title, code in wrong.items():
            with self.subTest(title=title):
                package = subway_package(title)
                gate = subway_gate(package)
                self.assertIn(code, rejected_codes(gate)[title])
                self.assertNotIn(title, [item["title"] for item in gate["accepted_candidates"]])
                cleaned = apply_quality_gate(package, gate)
                self.assertEqual(cleaned["title"], GOOD_TITLES[0])
                self.assertNotIn(title, cleaned["variants"])
                self.assertIn({"kind": "title", "text": title, "code": code},
                              [{key: item[key] for key in ("kind", "text", "code")}
                               for item in gate["sections"]["accuracy"]["rejected"]])

    def test_a_package_of_only_wrong_titles_is_red(self):
        package = {**subway_package(), "title": "Why New York City Subways Could Flood After Dark",
                   "variants": ["Why New York City Subways Could Flood After Dark",
                                "New York Subway Pumps Remove Ninety Million Gallons"]}
        gate = subway_gate(package)
        self.assertEqual(gate["verdict"], "RED")
        self.assertFalse(gate["passed"])
        self.assertEqual(gate["sections"]["accuracy"]["status"], "failed")
        self.assertIn("no_acceptable_title", codes(gate["issues"]))
        self.assertEqual(gate["summary"], "Not ready to upload: This gives a time of day, weather or season that "
                                          "the script contradicts. This says nothing about reach.")

    def test_a_description_that_reports_the_what_if_as_news_is_red(self):
        package = subway_package(description="The pumps failed yesterday and the flooding trapped people.")
        gate = subway_gate(package)
        self.assertEqual(gate["verdict"], "RED")
        found = [item["code"] for item in gate["issues"] if item["field"] == "description"]
        self.assertIn("hypothetical_stated_as_fact", found)
        self.assertIn("breaking_news_framing", found)
        self.assertEqual(gate["sections"]["accuracy"]["status"], "failed")

    def test_chennai_run_96_as_shipped_is_no_longer_green(self):
        package = {
            "title": "Snow in Chennai transforming Marina Beach for Christmas",
            "variants": ["Snow in Chennai transforming Marina Beach for Christmas",
                         "What if it actually snowed on Marina Beach?",
                         "A snowy December night changing Marina Beach forever"],
            "description": ("Snow in Chennai turns Marina Beach completely white for one unforgettable Christmas "
                            "night. Imagine leaving footprints in the snow right by the coast before the warmth "
                            "returns.\n\n#Chennai #December #shorts"),
            "tags": ["snow in chennai", "marina beach chennai", "yt", "shorts"],
            "hashtags": ["#Chennai", "#December", "#shorts"],
        }
        gate = evaluate_package_quality(package, script=CHENNAI, creator_brief=CHENNAI_BRIEF,
                                        tag_evidence=evidence(["snow in chennai", "marina beach chennai"]))
        self.assertEqual(gate["verdict"], "RED")
        self.assertIn("hypothetical_stated_as_fact", [item["code"] for item in gate["issues"]])
        self.assertEqual([item["title"] for item in gate["accepted_candidates"]],
                         ["What if it actually snowed on Marina Beach?"])
        fixed = {**package, "description": "What if it snowed in Chennai? Marina Beach turns white for one "
                                           "Christmas night, before the warmth returns.\n\n#Chennai #December #shorts"}
        gate = evaluate_package_quality(fixed, script=CHENNAI, creator_brief=CHENNAI_BRIEF,
                                        tag_evidence=evidence(["snow in chennai", "marina beach chennai"]))
        self.assertTrue(gate["passed"], gate["issues"])
        self.assertEqual(apply_quality_gate(fixed, gate)["title"], "What if it actually snowed on Marina Beach?")

    def test_other_languages_are_left_to_the_review(self):
        package = subway_package("Why New York City Subways Could Flood After Dark")
        gate = subway_gate(package, language="tanglish")
        self.assertNotIn("setting_contradicts_source",
                         {code for found in rejected_codes(gate).values() for code in found})
        self.assertNotIn("rules", gate["sections"]["accuracy"]["checked_by"])


class ModelReviewTests(unittest.TestCase):
    HACKERS = "New York Subway Pumps Were Shut Down by Hackers"

    def test_the_rules_miss_hackers_and_the_review_removes_it(self):
        package = subway_package(self.HACKERS)
        self.assertEqual(subway_gate(package)["rejected_candidates"], [])  # the rules cannot see it
        review = review_for(package, **{self.HACKERS: ("unsupported", "The script never mentions hackers.")})
        gate = subway_gate(package, fidelity_review=review, final=True)
        self.assertEqual(rejected_codes(gate)[self.HACKERS], {"claim_not_in_source"})
        self.assertEqual(apply_quality_gate(package, gate)["title"], GOOD_TITLES[0])
        self.assertEqual(gate["verdict"], "GREEN", gate["warnings"])
        accuracy = gate["sections"]["accuracy"]
        self.assertEqual(accuracy["status"], "verified")
        self.assertEqual(accuracy["checked_by"], ["rules", "model"])
        self.assertEqual([(item["kind"], item["text"], item["code"]) for item in accuracy["rejected"]],
                         [("title", self.HACKERS, "claim_not_in_source")])
        self.assertIn("never mentions hackers", accuracy["rejected"][0]["reason"])

    def test_the_final_gate_without_a_review_is_yellow_at_best(self):
        package = subway_package(self.HACKERS)
        gate = subway_gate(package, final=True)
        self.assertEqual(gate["verdict"], "YELLOW")
        warning = next(item for item in gate["warnings"] if item["code"] == "claims_not_verified")
        self.assertEqual((warning["severity"], warning["reason"]), ("warning", "no_review"))
        self.assertEqual(gate["sections"]["accuracy"]["status"], "not_verified")
        self.assertEqual(gate["sections"]["accuracy"]["not_verified_reason"], "no_review")
        self.assertEqual(gate["sections"]["accuracy"]["checked_by"], ["rules"])
        self.assertIn("could not be checked against your script", gate["summary"])
        # The same note where ai_shorts_seo.finalize_gate looks for what limits a verdict.
        self.assertIn("claims_not_verified", codes(gate["final_seo_quality"]["warnings"]))
        self.assertIn("claims_not_verified", LIMITING_WARNING_CODES)

    def test_an_intermediate_gate_is_not_penalised_for_having_no_review(self):
        gate = subway_gate()
        self.assertEqual(gate["verdict"], "GREEN")
        self.assertNotIn("claims_not_verified", codes(gate["warnings"]))
        self.assertEqual(gate["sections"]["accuracy"]["status"], "not_verified")
        self.assertIn("the model review has not read this copy", gate["summary"])

    def test_an_unavailable_review_limits_the_verdict_and_names_why(self):
        for status, reason in (("unavailable", "provider_cooling_down"), ("skipped", "no_source"),
                               ("unavailable", "")):
            with self.subTest(status=status, reason=reason):
                review = {"status": status, "reason": reason, "model": None, "items": [], "provider_call": {}}
                gate = subway_gate(fidelity_review=review, final=True)
                self.assertEqual(gate["verdict"], "YELLOW")
                self.assertEqual(gate["sections"]["accuracy"]["not_verified_reason"], reason or "review_unavailable")
                self.assertEqual(gate["sections"]["accuracy"]["review_status"], status)

    def test_the_verdicts_of_an_incomplete_review_still_count(self):
        package = subway_package(self.HACKERS)
        review = review_for(package, status="unavailable", reason="incomplete_review",
                            **{self.HACKERS: ("contradicted", "The script says the grid fails, not hackers.")})
        review["items"] = review["items"][:2]
        gate = subway_gate(package, fidelity_review=review, final=True)
        self.assertEqual(rejected_codes(gate)[self.HACKERS], {"contradicts_source"})
        self.assertEqual(gate["verdict"], "YELLOW")
        self.assertEqual(gate["sections"]["accuracy"]["not_verified_reason"], "incomplete_review")

    def test_copy_changed_after_the_review_is_not_verified(self):
        package = subway_package()
        review = review_for(package)
        self.assertEqual(subway_gate(package, fidelity_review=review, final=True)["verdict"], "GREEN")
        # Not the script's own sentence: a description quoted word for word needs no review (round 2).
        for change in ({"description": "The pumps take out about thirteen million gallons on a typical day."
                                       "\n\n#newyork #subway #shorts"},
                       {"variants": [*GOOD_TITLES, "Could New York's subway flood without us?"]}):
            with self.subTest(change=list(change)):
                gate = subway_gate({**package, **change}, fidelity_review=review, final=True)
                self.assertEqual(gate["verdict"], "YELLOW")
                self.assertEqual(gate["sections"]["accuracy"]["not_verified_reason"], "copy_changed_after_review")
        gate = subway_gate(package, fidelity_review=review, final=True, thumbnail_texts=["NO HUMANS. NO PUMPS."])
        self.assertEqual(gate["sections"]["accuracy"]["not_verified_reason"], "copy_changed_after_review")

    def test_a_rejection_without_a_reason_is_not_honoured(self):
        package = subway_package()
        review = review_for(package, **{GOOD_TITLES[0]: ("misleading", "  ")})
        gate = subway_gate(package, fidelity_review=review, final=True)
        self.assertEqual(gate["rejected_candidates"], [])

    def test_supported_without_quoted_evidence_is_accepted_and_said_so(self):
        package = subway_package()
        review = review_for(package)
        review["items"][0]["span_verified"] = False
        gate = subway_gate(package, fidelity_review=review, final=True)
        # Round 2 (GATE_V3_PLAN 8.2): approval on the model's word alone is not verification.
        self.assertEqual(gate["verdict"], "YELLOW")
        self.assertEqual(gate["sections"]["accuracy"]["not_verified_reason"], "supported_without_evidence")
        self.assertEqual(gate["sections"]["accuracy"]["accepted_without_evidence"],
                         [{"kind": "title", "text": GOOD_TITLES[0], "note": "accepted, evidence not quoted"}])

    def test_a_description_the_review_refuses_is_red_with_its_code(self):
        package = subway_package()
        for verdict, code in (("contradicted", "contradicts_source"), ("unsupported", "claim_not_in_source"),
                              ("misleading", "misleading_framing")):
            with self.subTest(verdict=verdict):
                review = review_for(package, **{package["description"]: (verdict, "It promises a rescue story.")})
                gate = subway_gate(package, fidelity_review=review, final=True)
                self.assertEqual(gate["verdict"], "RED")
                issue = next(item for item in gate["issues"] if item["code"] == code)
                self.assertEqual(issue["field"], "description")
                self.assertIn("rescue story", issue["message"])
                self.assertEqual(gate["sections"]["accuracy"]["status"], "failed")

    def test_every_review_code_is_an_accuracy_code(self):
        self.assertLessEqual({"contradicts_source", "claim_not_in_source", "misleading_framing",
                              "hypothetical_stated_as_fact", "setting_contradicts_source", "number_not_in_source",
                              "restricted_claim", "breaking_news_framing"}, set(ACCURACY_CODES))

    def test_malformed_reviews_never_raise(self):
        for review in ({}, {"status": "reviewed"}, {"status": "reviewed", "items": "x"},
                       {"status": "reviewed", "items": [None, 3, {"kind": "title"}, {"kind": "poem", "text": "x"},
                                                        {"kind": "title", "text": 5, "verdict": "misleading"}]}):
            with self.subTest(review=review):
                gate = subway_gate(fidelity_review=review, final=True)
                self.assertIn(gate["verdict"], {"YELLOW", "GREEN"})
                self.assertNotEqual(gate["sections"]["accuracy"]["status"], "verified")


class ThumbnailTextTests(unittest.TestCase):
    def test_a_line_the_rules_refuse_is_a_limiting_warning_not_red(self):
        gate = subway_gate(thumbnail_texts=["NO HUMANS. NO PUMPS.", "90 MILLION GALLONS", "NEW YORK SUBWAY FLOODING"])
        self.assertEqual(gate["verdict"], "YELLOW")
        self.assertTrue(gate["passed"])
        warnings = [item for item in gate["warnings"] if item["code"] == "thumbnail_text_rejected"]
        self.assertEqual([(item["thumbnail_text"], item["severity"]) for item in warnings],
                         [("90 MILLION GALLONS", "warning"), ("NEW YORK SUBWAY FLOODING", "warning")])
        self.assertEqual(warnings[0]["reason_code"], "number_not_in_source")
        # A thumbnail line is no longer refused for stating the hypothetical as fact (the relaxed
        # thumbnail bar); this one is refused because the brief asks for "could".
        self.assertEqual(warnings[1]["reason_code"], "restricted_claim")
        rejected = [(item["kind"], item["text"]) for item in gate["sections"]["accuracy"]["rejected"]]
        self.assertIn(("thumbnail", "90 MILLION GALLONS"), rejected)
        self.assertNotIn(("thumbnail", "NO HUMANS. NO PUMPS."), rejected)
        self.assertIn("thumbnail_text_rejected", LIMITING_WARNING_CODES)

    def test_a_line_the_review_refuses(self):
        package = subway_package()
        lines = ["HACKERS DID THIS", "NO HUMANS. NO PUMPS."]
        review = review_for(package, lines, **{"HACKERS DID THIS": ("unsupported", "No hackers in the script.")})
        gate = subway_gate(package, fidelity_review=review, final=True, thumbnail_texts=lines)
        self.assertEqual(gate["verdict"], "YELLOW")
        warning = next(item for item in gate["warnings"] if item["code"] == "thumbnail_text_rejected")
        self.assertEqual((warning["thumbnail_text"], warning["reason_code"]), ("HACKERS DID THIS", "claim_not_in_source"))
        # Once the integrator has replaced the line, the stale verdict no longer applies.
        replaced = ["NO HUMANS. NO PUMPS."]
        gate = subway_gate(package, fidelity_review=review, final=True, thumbnail_texts=replaced)
        self.assertEqual(gate["verdict"], "GREEN", gate["warnings"])

    def test_clean_lines_change_nothing(self):
        gate = subway_gate(thumbnail_texts=["NO HUMANS. NO PUMPS.", "13 MILLION GALLONS"])
        self.assertEqual(gate["verdict"], "GREEN")


class ResultShapeTests(unittest.TestCase):
    def test_sections_summary_and_version(self):
        package = subway_package()
        gate = subway_gate(package, fidelity_review=review_for(package), final=True,
                           tag_evidence=evidence(SUBJECT_TAGS, **{"subway flooding": "searched",
                                                                  "city water pump": "not_found"}))
        self.assertEqual(gate["rules_version"], "v3-2026-12")
        self.assertEqual(RULES_VERSION, "v3-2026-12")
        self.assertEqual(set(gate["sections"]), {"format", "accuracy", "tags"})
        self.assertEqual(gate["sections"]["format"], {"status": "pass", "notes": []})
        accuracy = gate["sections"]["accuracy"]
        self.assertEqual((accuracy["status"], accuracy["checked_by"], accuracy["rejected"]),
                         ("verified", ["rules", "model"], []))
        tags = gate["sections"]["tags"]
        self.assertEqual((tags["status"], tags["searched"], tags["not_searched"], tags["unknown"], tags["fixed"]),
                         ("warn", 1, 1, 1, ["yt", "shorts"]))
        self.assertEqual(gate["summary"],
                         "Accurate to your script and within YouTube's rules. This says nothing about reach.")
        self.assertTrue(gate["final"])
        # Everything older callers read is still there.
        for key in ("status", "passed", "issues", "warnings", "rejected_candidates", "accepted_candidates",
                    "final_seo_quality", "verdict", "required_shorts_tags_checked"):
            self.assertIn(key, gate)

    def test_each_section_answers_for_its_own_kind_of_problem(self):
        # Titles refused only for their meaning: accuracy fails, format does not.
        wrong = {**subway_package(), "title": "Why New York City Subways Could Flood After Dark",
                 "variants": ["Why New York City Subways Could Flood After Dark"]}
        gate = subway_gate(wrong)
        self.assertEqual((gate["sections"]["accuracy"]["status"], gate["sections"]["format"]["status"]),
                         ("failed", "pass"))
        # A title that is only too long: format fails, accuracy does not.
        long_title = ("Why New York's subway could start flooding on a perfectly sunny day if every human vanished "
                      "and the pumps shut down")
        self.assertGreater(len(long_title), 100)
        gate = subway_gate({**subway_package(), "title": long_title, "variants": [long_title]})
        self.assertEqual(gate["sections"]["format"], {"status": "fail", "notes": ["no_acceptable_title"]})
        self.assertEqual(gate["summary"], "Not ready to upload: The upload-ready title exceeds YouTube's "
                                          "100-character limit. This says nothing about reach.")
        self.assertEqual(gate["sections"]["accuracy"]["status"], "not_verified")
        # A missing fixed tag is the tags section's, and still RED.
        gate = subway_gate(subway_package(tags=SUBJECT_TAGS))
        # Round 2: a RED verdict always shows as a failure in one section.
        self.assertEqual((gate["sections"]["format"]["status"], gate["sections"]["tags"]["status"], gate["verdict"]),
                         ("pass", "fail", "RED"))
        self.assertIn("missing_fixed_shorts_tags", gate["sections"]["tags"]["notes"])
        # An advisory note (fewer than three titles passed) is not a format warning.
        two = {**subway_package(), "variants": GOOD_TITLES[:2]}
        gate = subway_gate(two)
        self.assertIn("fewer_legitimate_alternatives", codes(gate["warnings"]))
        self.assertEqual((gate["sections"]["format"]["status"], gate["verdict"]), ("pass", "GREEN"))

    def test_the_summary_never_promises_reach(self):
        packages = [subway_package(), subway_package("Why New York City Subways Could Flood After Dark"),
                    subway_package(description="The pumps failed yesterday and the flooding trapped people."),
                    subway_package(tags=["yt", "shorts"])]
        for package in packages:
            for final in (False, True):
                summary = subway_gate(package, final=final)["summary"]
                with self.subTest(summary=summary):
                    self.assertTrue(summary.endswith("This says nothing about reach."))
                    self.assertNotRegex(summary.casefold(),
                                        r"views|viral|ctr|algorithm|feed rewards|optimi[sz]ed|perform|rank|score")

    def test_unknown_demand_is_unknown_not_searched(self):
        gate = subway_gate()
        tags = gate["sections"]["tags"]
        self.assertEqual((tags["searched"], tags["not_searched"], tags["unknown"]), (0, 0, 3))
        self.assertEqual(tags["status"], "pass")
        # "Could not be asked" (suggestions off or unreachable) is not "nobody types it":
        # it is counted apart and is no note on the tags by itself.
        asked = subway_gate(tag_evidence=evidence(SUBJECT_TAGS, **{tag: "not_asked" for tag in SUBJECT_TAGS}))
        self.assertEqual((asked["sections"]["tags"]["not_asked"], asked["sections"]["tags"]["not_searched"]), (3, 0))
        self.assertEqual(asked["sections"]["tags"]["status"], "pass")
        missing = subway_gate(tag_evidence=evidence(SUBJECT_TAGS, **{tag: "not_found" for tag in SUBJECT_TAGS}))
        self.assertEqual((missing["sections"]["tags"]["not_searched"], missing["sections"]["tags"]["not_found"]), (3, 3))
        self.assertEqual(missing["sections"]["tags"]["status"], "warn")
        self.assertEqual(missing["verdict"], "GREEN")
        # Whether a tag is searched never decides the verdict, and its count earns nothing.
        self.assertEqual(asked["verdict"], "GREEN")
        many = [*SUBJECT_TAGS, "new york", "power grid", "traffic lights"]
        self.assertEqual(
            subway_gate(subway_package(tags=[*many, "yt", "shorts"]), tag_evidence=evidence(many))["final_seo_quality"]["title_score"],
            subway_gate()["final_seo_quality"]["title_score"])

    def test_it_is_deterministic_and_fast(self):
        package = subway_package("Why New York City Subways Could Flood After Dark")
        first = subway_gate(package)
        started = time.perf_counter()
        for _ in range(20):
            self.assertEqual(subway_gate(package), first)
        self.assertLess((time.perf_counter() - started) / 20, 0.25)


class FixedTagTests(unittest.TestCase):
    def test_a_short_without_the_fixed_tags_has_a_real_issue(self):
        for tags, missing in ((SUBJECT_TAGS, "yt, shorts"), ([*SUBJECT_TAGS, "shorts"], "yt"),
                              ([*SUBJECT_TAGS, "yt"], "shorts")):
            with self.subTest(tags=tags):
                gate = subway_gate(subway_package(tags=tags))
                issue = next(item for item in gate["issues"] if item["code"] == "missing_fixed_shorts_tags")
                self.assertEqual((issue["field"], issue["severity"]), ("tags", "error"))
                self.assertIn(missing, issue["message"])
                self.assertEqual(gate["verdict"], "RED")
                self.assertTrue(gate["required_shorts_tags_checked"])

    def test_the_check_is_recorded_whenever_it_ran(self):
        self.assertTrue(subway_gate()["required_shorts_tags_checked"])
        self.assertEqual(subway_gate()["sections"]["tags"]["fixed"], ["yt", "shorts"])
        # The writer's own gate reads tags that are not final yet.
        writer = subway_gate(subway_package(tags=SUBJECT_TAGS), enforce_final_tag_rules=False)
        self.assertFalse(writer["required_shorts_tags_checked"])
        self.assertNotIn("missing_fixed_shorts_tags", codes(writer["issues"]))

    def test_a_long_video_has_no_fixed_tags(self):
        package = {"title": "Why cold brew coffee tastes smoother", "variants": ["Why cold brew coffee tastes smoother"],
                   "description": "Cold brew coffee tastes smoother because the grounds steep in cold water for 12 to 18 hours.",
                   "tags": ["cold brew coffee"], "hashtags": []}
        gate = evaluate_package_quality(package, script=COLD_BREW, creator_brief={"video_format": "tutorial"},
                                        tag_evidence={"selected_keywords": evidence(["cold brew coffee"])["selected_keywords"][:1]})
        self.assertFalse(gate["required_shorts_tags_checked"])
        self.assertNotIn("missing_fixed_shorts_tags", codes(gate["issues"]))
        self.assertEqual(gate["sections"]["tags"]["fixed"], [])

    def test_the_fixed_tags_are_never_dropped_or_penalised(self):
        # No evidence row at all for yt and shorts: every other tag would be dropped for that.
        bare = {"selected_keywords": evidence(SUBJECT_TAGS)["selected_keywords"][:len(SUBJECT_TAGS)]}
        package = subway_package()
        gate = subway_gate(package, tag_evidence=bare)
        self.assertEqual([item for item in gate["warnings"] if item.get("tag") in FIXED_SHORTS_TAGS], [])
        self.assertEqual(apply_quality_gate(package, gate)["tags"][-2:], ["yt", "shorts"])
        self.assertEqual(gate["verdict"], "GREEN")


class YouTubeLimitTests(unittest.TestCase):
    """docs/YOUTUBE_SHORTS_GUIDANCE.md section 13A: the limits a text check can see."""

    def test_title_limits(self):
        long_title = "Why New York's subway could flood " + "on a sunny day " * 5
        self.assertGreater(len(long_title.strip()), 100)
        gate = subway_gate(subway_package(long_title.strip()))
        self.assertIn("title_too_long", rejected_codes(gate)[long_title.strip()])
        angled = "Why NYC subways <could> flood on a sunny day"
        gate = subway_gate(subway_package(angled), final=True)
        self.assertIn("invalid_title_characters", rejected_codes(gate)[angled])
        # Earlier gates see copy the pipeline has not made YouTube-safe yet.
        self.assertNotIn(angled, rejected_codes(subway_gate(subway_package(angled))))
        # Exactly 100 characters is allowed.
        exact = ("Why New York's subway could flood on a sunny day " * 3)[:100].strip()
        self.assertNotIn("title_too_long", rejected_codes(subway_gate(subway_package(exact))).get(exact, set()))

    def test_description_limits(self):
        filler = "On a typical day the pumps pull out about thirteen million gallons. " * 80
        gate = subway_gate(subway_package(description=filler))
        self.assertGreater(len(filler.strip()), 5000)
        self.assertIn("description_too_long", codes(gate["issues"]))
        self.assertEqual(gate["verdict"], "RED")
        angled = subway_package(description=GOOD_DESCRIPTION.replace("What happens", "<b>What happens</b>"))
        self.assertNotIn("invalid_description_characters", codes(subway_gate(angled)["issues"]))
        gate = subway_gate(angled, final=True)
        self.assertIn("invalid_description_characters", codes(gate["issues"]))
        self.assertEqual(gate["sections"]["format"]["status"], "fail")
        self.assertIn("invalid_description_characters", gate["sections"]["format"]["notes"])

    def test_more_than_sixty_hashtags(self):
        tail = " ".join(f"#tag{number}" for number in range(61))
        gate = subway_gate(subway_package(description=f"{GOOD_DESCRIPTION}\n{tail}"))
        self.assertIn("too_many_hashtags", codes(gate["issues"]))

    def test_tag_length_is_counted_youtubes_way(self):
        self.assertEqual(youtube_tag_length(["yt", "shorts"]), 2 + 6 + 1)
        self.assertEqual(youtube_tag_length(["new york", "yt"]), (8 + 2) + 2 + 1)
        self.assertEqual(youtube_tag_length([]), 0)

    def test_tags_over_500_are_left_out_from_the_end_and_fixed_tags_stay(self):
        many = [f"new york subway flooding story number {number:02d}" for number in range(14)]
        package = subway_package(tags=[*many, "yt", "shorts"])
        self.assertGreater(youtube_tag_length(package["tags"]), 500)
        gate = subway_gate(package, tag_evidence=evidence(many))
        over = [item["tag"] for item in gate["warnings"] if item["code"] == "tags_over_500_characters"]
        self.assertTrue(over)
        self.assertEqual(over, many[-len(over):])
        cleaned = apply_quality_gate(package, gate)["tags"]
        self.assertLessEqual(youtube_tag_length(cleaned), 500)
        self.assertEqual(cleaned[-2:], ["yt", "shorts"])
        self.assertTrue(gate["passed"])

    def test_single_character_long_and_duplicate_tags(self):
        long_tag = "subway " * 15
        tags = ["x", long_tag.strip(), "subway flooding", "Subway Flooding", "yt", "shorts"]
        package = subway_package(tags=tags)
        gate = subway_gate(package, tag_evidence=evidence(["x", long_tag.strip(), "subway flooding"]))
        found = {item["code"]: item["tag"] for item in gate["warnings"] if item.get("tag")}
        self.assertEqual(found["tag_too_short"], "x")
        self.assertEqual(found["tag_too_long"], long_tag.strip())
        self.assertEqual(found["duplicate_tag"], "subway flooding")
        self.assertEqual(apply_quality_gate(package, gate)["tags"], ["subway flooding", "yt", "shorts"])


class HashtagTests(unittest.TestCase):
    def test_shorts_is_last_and_the_specific_ones_lead(self):
        self.assertEqual(focused_short_hashtags(["new york", "subway flooding"], context=SUBWAY),
                         ["#NewYork", "#shorts"])
        self.assertEqual(focused_short_hashtags([], quote=QUOTE), ["#quotes", "#loneliness", "#shorts"])
        self.assertEqual(focused_short_hashtags([]), ["#shorts"])

    def test_sentence_fragments_that_shipped_are_not_hashtags(self):
        for hashtag in ("#BeingMisunderstoodIs", "#WillYouTake", "#AboutChangingPerspective",
                        "#TheEmotionalDualityOfSolitude", "#HowToKnowIfSomeoneValuesYou", "#PeopleILove"):
            with self.subTest(hashtag=hashtag):
                self.assertTrue(hashtag_fragment(hashtag))
        for hashtag in ("#love", "#MangoIceCream", "#PhysicsOfSanta", "#newyork", "#2IngredientIceCream",
                        "#SelfWorth", "#shorts"):
            with self.subTest(hashtag=hashtag):
                self.assertFalse(hashtag_fragment(hashtag))
        # A lowercase one is read as the source words it joins.
        words = "being misunderstood is the price we pay".split()
        self.assertTrue(hashtag_fragment("#beingmisunderstoodis", words))
        self.assertFalse(hashtag_fragment("#beingmisunderstood", words))

    def test_the_builder_refuses_fragments_and_unnamed_topics(self):
        misunderstood = "Being misunderstood is the price we pay for being genuine."
        built = focused_short_hashtags(["being misunderstood"], quote=misunderstood,
                                       proposed=["#BeingMisunderstoodIs", "#WillYouTake"])
        self.assertEqual(built[-1], "#shorts")
        self.assertNotIn("#beingmisunderstoodis", built)
        self.assertNotIn("#willyoutake", built)
        leaving = "Some people don't leave all at once. They leave a little more every day."
        self.assertNotIn("#gradualdeparture",
                         [item.casefold() for item in focused_short_hashtags(["gradual departure"], quote=leaving)])
        # A Short that is not a quote gets the same care.
        built = focused_short_hashtags(
            ["new york subway flooding", "holiday physics", "subway flooding"], context=SUBWAY,
            proposed=["#engineering", "#AboutChangingPerspective", "#GradualDeparture", "#pumps"])
        self.assertEqual(built, ["#pumps", "#SubwayFlooding", "#shorts"])

    def test_the_gate_drops_a_fragment_and_a_hashtag_that_names_nothing(self):
        package = subway_package(hashtags=["#WillYouTake", "#engineering", "#newyork", "#shorts"])
        gate = subway_gate(package)
        noted = {item["hashtag"]: item["code"] for item in gate["warnings"] if item.get("hashtag")}
        self.assertEqual(noted, {"#WillYouTake": "hashtag_fragment", "#engineering": "hashtag_not_in_source"})
        self.assertEqual(apply_quality_gate(package, gate)["hashtags"], ["#newyork", "#shorts"])
        self.assertTrue(gate["passed"])  # advisory: dropped, never a failure

    def test_shorts_first_is_only_a_note(self):
        gate = subway_gate(subway_package(hashtags=["#shorts", "#newyork", "#subway"]))
        note = next(item for item in gate["warnings"] if item["code"] == "shorts_hashtag_not_last")
        self.assertEqual(note["severity"], "info")
        self.assertEqual(gate["verdict"], "GREEN")
        self.assertNotIn("shorts_hashtag_not_last", codes(subway_gate()["warnings"]))
        # #shorts is optional: a Short without it is not marked down.
        self.assertEqual(subway_gate(subway_package(hashtags=["#newyork", "#subway"]))["verdict"], "GREEN")

    def test_a_quote_shorts_established_hashtags_need_no_word_in_the_copy(self):
        package = {"title": QUOTE, "variants": [QUOTE, "A lonely Christmas when someone used to be here"],
                   "description": f"{QUOTE}\n\nFor anyone missing someone this holiday.\n\n#quotes #loneliness #shorts",
                   "tags": ["lonely christmas", "missing someone", "yt", "shorts"],
                   "hashtags": ["#quotes", "#loneliness", "#shorts"]}
        gate = evaluate_package_quality(package, script=QUOTE_BRIEF["content"], creator_brief=QUOTE_BRIEF,
                                        tag_evidence=evidence(["lonely christmas", "missing someone"]))
        self.assertEqual([item for item in gate["warnings"] if item.get("field") == "hashtags"], [])

    def test_four_hashtags_keep_shorts_when_cut_to_three(self):
        package = subway_package(hashtags=["#newyork", "#subway", "#pumps", "#shorts"])
        cleaned = apply_quality_gate(package, subway_gate(package))
        self.assertEqual(cleaned["hashtags"], ["#newyork", "#subway", "#shorts"])


class NoFolkloreTests(unittest.TestCase):
    def test_a_short_is_not_marked_down_for_missing_the_search_phrase(self):
        # Not a quote Short: the note used to be a warning, cost 6 points and made the verdict YELLOW.
        package = subway_package()
        package["title"], package["variants"] = GOOD_TITLES[3], [GOOD_TITLES[3], *GOOD_TITLES[:3]]
        gate = subway_gate(package)
        note = next(item for item in gate["warnings"] if item["code"] == "primary_keyword_missing_from_title")
        self.assertEqual(note["severity"], "info")
        self.assertEqual(gate["verdict"], "GREEN")
        with_phrase = subway_gate(subway_package("Could a New York subway flooding start on a sunny day?"))
        self.assertGreaterEqual(gate["final_seo_quality"]["title_score"], 90)
        self.assertNotIn("primary_keyword_missing_from_title", codes(with_phrase["warnings"]))

    def test_a_long_video_still_hears_about_a_missing_search_phrase(self):
        package = {"title": "A smoother cup with a long cold steep", "variants": ["A smoother cup with a long cold steep"],
                   "description": "Cold brew coffee tastes smoother because the grounds steep in cold water for 12 to 18 hours.",
                   "tags": ["cold brew coffee"], "hashtags": []}
        gate = evaluate_package_quality(package, script=COLD_BREW, creator_brief={"video_format": "tutorial"},
                                        tag_evidence={"selected_keywords": evidence(["cold brew coffee"])["selected_keywords"][:1]})
        note = next(item for item in gate["warnings"] if item["code"] == "primary_keyword_missing_from_title")
        self.assertEqual(note["severity"], "warning")

    def test_tag_words_and_scene_words_are_not_support_for_a_title(self):
        brief = {**SUBWAY_BRIEF, "visual_requirements": "Neon cyberpunk hackers skyline",
                 "target_audience": "cyberpunk hackers and neon fans"}
        title = "Neon cyberpunk hackers skyline"
        package = subway_package(title, tags=["neon cyberpunk hackers", "yt", "shorts"])
        gate = evaluate_package_quality(package, script=SUBWAY, creator_brief=brief,
                                        tag_evidence=evidence(["neon cyberpunk hackers"]))
        self.assertIn("title_not_source_specific", rejected_codes(gate)[title])
        # Scored alone, it has nothing of the script in it.
        alone = evaluate_package_quality({**package, "variants": [title]}, script=SUBWAY, creator_brief=brief,
                                         tag_evidence=evidence(["neon cyberpunk hackers"]))
        self.assertLess(alone["final_seo_quality"]["title_score"] or 0, 60)

    def test_every_title_word_counts(self):
        # One unsupported word used to be free: "After Dark" scored as fully grounded.
        scores = {}
        for title in ("Why New York Subways Could Flood", "Why New York Subways Could Flood Nightly"):
            package = {**subway_package(), "title": title, "variants": [title]}
            scores[title] = subway_gate(package)["final_seo_quality"]["title_score"]
        self.assertEqual(scores["Why New York Subways Could Flood"], 100.0)
        self.assertLess(scores["Why New York Subways Could Flood Nightly"], 100.0)

    def test_the_description_scale_reaches_100(self):
        self.assertEqual(subway_gate()["final_seo_quality"]["description_score"], 100.0)

    def test_millions_and_gallons_are_numbers_the_contradiction_check_reads(self):
        found = factual_contradictions(SUBWAY, "Subway pumps remove ninety million gallons", "")
        self.assertEqual(codes(found), ["factual_contradiction"])
        self.assertIn("90000000 gallon", found[0]["message"])
        self.assertEqual(factual_contradictions(SUBWAY, "Subway pumps remove 13 million gallons", ""), [])
        self.assertEqual(factual_contradictions("The bridge costs 2 billion dollars.", "A 3 billion dollar bridge", "")[0]["code"],
                         "factual_contradiction")


class WholeQuoteTests(unittest.TestCase):
    """Run 97: the 82-character quote lost its lead to its own second half."""

    HALF = "It's lonely because you used to be here."

    def gate(self, titles: list[str]) -> dict:
        package = {"title": titles[0], "variants": titles,
                   "description": f"{QUOTE}\n\nFor anyone missing someone this holiday.\n\n#quotes #loneliness #shorts",
                   "tags": ["lonely christmas", "missing someone", "yt", "shorts"],
                   "hashtags": ["#quotes", "#loneliness", "#shorts"]}
        return evaluate_package_quality(package, script=QUOTE_BRIEF["content"], creator_brief=QUOTE_BRIEF,
                                        tag_evidence=evidence(["lonely christmas", "missing someone"]))

    def test_the_whole_quote_outranks_its_half(self):
        self.assertEqual(len(QUOTE), 82)
        self.assertGreater(short_title_fit(QUOTE, QUOTE), short_title_fit(self.HALF, QUOTE))
        self.assertEqual(short_title_fit(QUOTE, QUOTE), 100)
        self.assertTrue(title_is_partial_quote(self.HALF, QUOTE))
        self.assertFalse(title_is_partial_quote(QUOTE, QUOTE))
        self.assertFalse(title_is_partial_quote("A lonely Christmas when someone used to be here", QUOTE))

    def test_the_whole_quote_is_an_acceptable_lead_title_at_any_length_up_to_100(self):
        paraphrase = "A lonely Christmas when someone used to be here"
        gate = self.gate([QUOTE, paraphrase, "Why does Christmas feel so lonely without them?"])
        self.assertEqual(gate["verdict"], "GREEN", (gate["issues"], gate["warnings"]))
        self.assertEqual(gate["accepted_candidates"][0]["title"], QUOTE)
        self.assertNotIn("title_length_outside_band", codes(gate["warnings"]))
        self.assertEqual(safe_quote_title(QUOTE), QUOTE.rstrip("."))
        nearly_100 = ("In a world where people always want something from you, pay attention to the ones who just "
                      "want you")
        self.assertEqual(len(nearly_100), 99)
        self.assertEqual(safe_quote_title(nearly_100), nearly_100)

    def test_the_half_stays_allowed_and_is_noted(self):
        gate = self.gate([self.HALF, QUOTE, "A lonely Christmas when someone used to be here"])
        self.assertIn(self.HALF, [item["title"] for item in gate["accepted_candidates"]])
        note = next(item for item in gate["warnings"] if item["code"] == "partial_quote_title")
        self.assertEqual((note["severity"], note["candidate_index"]), ("info", 0))
        self.assertTrue(gate["passed"])
        # The whole quote scores higher as the lead than its half does.
        self.assertGreater(self.gate([QUOTE, self.HALF])["final_seo_quality"]["title_score"],
                           gate["final_seo_quality"]["title_score"])

    def test_paraphrases_stay_allowed(self):
        gate = self.gate(["A lonely Christmas when someone used to be here",
                          "Why does Christmas feel so lonely without them?",
                          "If you're missing someone this Christmas 🌙"])
        self.assertEqual(gate["rejected_candidates"], [])
        self.assertNotIn("partial_quote_title", codes(gate["warnings"]))

    def test_a_quote_too_long_for_a_title_has_no_partial_note(self):
        long_quote = ("You don't lose people because you stopped caring about them at all, you lose them because, "
                      "one quiet day, they simply stopped trying")
        self.assertGreater(len(long_quote), 100)
        self.assertFalse(title_is_partial_quote("you lose them because, one quiet day, they simply stopped trying",
                                                long_quote))
