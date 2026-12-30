"""Gate v3 integration: the whole package stage, from the writer's answer to the saved run.

Each work package is tested on its own elsewhere. These tests drive
``generate_seo_suggestions`` end to end with the plan's fixtures, so they pin
what a creator actually receives: a lead title that is true to the script, the
rejected titles listed with their reasons, a verdict that is GREEN only when
the model review read the final copy, and the new fields saved with the run.

The writer and the one refinement request are stubbed; the model review is a
stub that answers per text, so every case says exactly what the model found.
"""

import json
import unittest
from unittest.mock import patch

from win_engine.analysis.creator_brief import build_creator_brief, channel_fields
from win_engine.feedback.history_store import HistoryStore
from win_engine.generation import seo_generator
from win_engine.generation.seo_generator import generate_seo_suggestions
from win_engine.llm import fidelity_judge, gemini_client

SUBWAY = (
    "If every human vanished, New York's subway could start flooding on a perfectly sunny day. Look at the tracks. "
    "Water seeps in, even when it isn't raining. On a typical day, the pumps pull out about thirteen million gallons. "
    "As parts of the power grid fail, and pumps shut down, that water starts to collect. Above ground, traffic lights "
    "go dark. Over the years, plants take root in cracks nobody comes back to seal. The city looked like it ran "
    "itself. Millions of people were keeping it that way."
)
SUBWAY_BRIEF = dict(
    video_format="youtube_shorts",
    unique_angle=("New York's subway could flood on a sunny day, because pumps remove about 13 million gallons "
                  "of water on a typical day"),
    claim_restrictions="Say could start flooding. Do not give hours or days until it floods.",
    thumbnail_idea="Sunny street above a flooded station: NO HUMANS. NO PUMPS.",
)
AFTER_DARK = "Why New York City Subways Could Flood After Dark"
VANISHED = "What if humans vanished? NYC's subway could flood on a sunny day"
SUNNY = "Why NYC Subways Could Flood on a Sunny Day"
HACKERS = "New York Subway Pumps Were Shut Down by Hackers"
SUBWAY_DESCRIPTION = (
    "If every human vanished, New York's subway could start flooding on a perfectly sunny day. Water seeps into the "
    "tunnels even when it isn't raining, and on a typical day the pumps pull out about thirteen million gallons."
)
SUBWAY_TAGS = ["new york subway", "subway flooding", "nyc subway"]

CHENNAI = (
    "Imagine leaving footprints in snow on Marina Beach. A December night in Chennai usually gets down to around 22 "
    "degrees Celsius. In this version, the air gets cold enough for snow. The first flakes vanish on the warm road. "
    "Then they start sticking to car roofs. If the cold holds, even the sand starts turning white. Then the warmth "
    "returns. And your snowman on Marina Beach is just a carrot in the sand."
)
CHENNAI_BRIEF = dict(video_format="youtube_shorts",
                     claim_restrictions="The snow is imaginary. Never suggest it really snowed or is forecast.")
CHENNAI_WHAT_IF = "What if it snowed in Chennai? Marina Beach turns white"
CHENNAI_IMAGINE = "Imagine snow on Marina Beach this Christmas"
CHENNAI_AS_FACT = "Snow in Chennai transforming Marina Beach for Christmas"
CHENNAI_FACT_DESCRIPTION = "Snow in Chennai turns Marina Beach completely white for one unforgettable Christmas night."
CHENNAI_HONEST_DESCRIPTION = (
    "Imagine leaving footprints in snow on Marina Beach. In this version, the air over Chennai gets cold enough "
    "for snow, and if the cold holds, even the sand starts turning white."
)

QUOTE = "Christmas isn't lonely because I'm alone. It's lonely because you used to be here."
QUOTE_PART = "It's lonely because you used to be here."

NOT_ATTEMPTED = {"status": "not_attempted", "attempts": 0, "retries": 0, "retry_reasons": []}
ONE_CALL = {"status": "ok", "attempts": 1, "retries": 0, "retry_reasons": [], "purpose": "fidelity_review"}


class Reviewer:
    """A model review that answers per text and remembers what it was asked."""

    def __init__(self, reject=None, *, status="reviewed", reason="", reject_titles=False, second=None):
        self.reject = dict(reject or {})
        self.status, self.reason = status, reason
        self.reject_titles = reject_titles
        # What the second request answers, when it should differ from the first.
        self.second = second
        self.calls: list[dict] = []

    def __call__(self, *, script, creator_brief, titles, description, thumbnail_texts, language,
                 tags=None, hashtags=None, thumbnail_titles=None):
        self.calls.append({"titles": list(titles), "description": description, "thumbnail_texts": list(thumbnail_texts),
                           "tags": list(tags or []), "hashtags": list(hashtags or [])})
        if len(self.calls) > 1 and self.second is not None:
            return self.second(script=script, creator_brief=creator_brief, titles=titles, description=description,
                               thumbnail_texts=thumbnail_texts, language=language)
        if self.status != "reviewed":
            return {"status": self.status, "reason": self.reason, "model": None, "items": [],
                    "provider_call": dict(ONE_CALL, status="gemini_timeout")}
        items = []
        for item in fidelity_judge._collect_items(titles, description, thumbnail_texts):
            why = self.reject.get(item["text"]) or (
                "The script does not say this." if self.reject_titles and item["kind"] == "title" else "")
            items.append({**item, "verdict": "contradicted" if why else "supported", "claim": "", "reason": why,
                          "source_span": "", "span_verified": not why})
        return {"status": "reviewed", "reason": "", "model": "test-reviewer", "items": items,
                "provider_call": dict(ONE_CALL)}


def research(store, **extra):
    payload = {"history_store": store, "youtube_results": [], "entity_signals": [], "top_opportunities": [],
               "upload_timing": {}, "thumbnail_intelligence": {}, "keyword_signals": [], "keyword_research": {}}
    payload.update(extra)
    return payload


def searched(keyword, score=92):
    """A research row for a phrase viewers were seen typing."""
    return {"keyword": keyword, "classification": "core_topic", "keyword_relevance_score": score,
            "content_relevance_score": 60, "source_support_score": 100,
            "source_support": "direct creator-source support", "source_classification": "combined",
            "evidence_count": 3, "sources": ["semantic"], "demand_validated": True, "demand_rank": 0}


def run(script, brief_fields, writer, *, reviewer, available=True, repaired=None, store=None, source=None,
        keyword_research=None):
    """The package stage with the writer, the refinement request and the model review stubbed."""

    store = store or HistoryStore(":memory:")
    # As /analyze builds it: the brief says which channel the package is for (none connected here).
    brief = build_creator_brief(script=script, channel=channel_fields("", None), **brief_fields)
    with patch("win_engine.generation.strategy_engine.write_multilang_packages_with_source",
               return_value=({"english": writer}, source or ("gemini" if writer else "fallback"))), \
         patch("win_engine.generation.strategy_engine.last_generation_diagnostics", return_value={}), \
         patch.object(gemini_client, "is_available", return_value=available), \
         patch("win_engine.generation.quality_refinement.generate_one", return_value=repaired) as refinement, \
         patch.object(fidelity_judge, "review_package_fidelity", side_effect=reviewer) as review:
        response = generate_seo_suggestions(script, research(store, keyword_research=keyword_research or {}), context={
            "language": "english", "video_language": "english", "region": "global", "creator_brief": brief,
        })
    return response, review, refinement


def subway_writer(titles):
    return {"title": titles[0], "variants": list(titles), "description": SUBWAY_DESCRIPTION,
            "tags": list(SUBWAY_TAGS), "hashtags": ["#NewYork", "#Subway"]}


def codes(rows):
    return [row["code"] for row in rows]


def rejected(gate):
    return {row["title"]: codes(row["issues"]) for row in gate["rejected_candidates"]}


class SubwayTests(unittest.TestCase):
    def test_a_faithful_title_leads_and_after_dark_is_listed_with_its_reason(self):
        reviewer = Reviewer()
        response, review, _ = run(SUBWAY, SUBWAY_BRIEF, subway_writer([AFTER_DARK, VANISHED, SUNNY]), reviewer=reviewer)
        gate = response["generation_quality"]

        self.assertIn(response["title"], (VANISHED, SUNNY))
        self.assertNotIn(AFTER_DARK, response["title_variants"])
        self.assertNotIn(AFTER_DARK, [item["title"] for item in response["title_thumbnail_packages"]])
        # The creator sees which title was refused and why, in words.
        self.assertEqual(rejected(gate)[AFTER_DARK], ["setting_contradicts_source"])
        listed = [row for row in gate["sections"]["accuracy"]["rejected"] if row["text"] == AFTER_DARK]
        self.assertEqual([(row["kind"], row["code"]) for row in listed], [("title", "setting_contradicts_source")])
        self.assertTrue(listed[0]["reason"].strip())
        # Package A carries the creator's own overlay text, not a tag found in the title.
        first = response["title_thumbnail_packages"][0]
        self.assertEqual((first["package"], first["thumbnail_text"], first["thumbnail_source"]),
                         ("A", "NO HUMANS. NO PUMPS.", "creator_direction"))
        # GREEN, because the review read every shipped title, the description and every shipped line.
        self.assertEqual(gate["verdict"], "GREEN", gate["summary"])
        self.assertEqual(gate["sections"]["accuracy"]["status"], "verified")
        self.assertEqual(gate["sections"]["accuracy"]["checked_by"], ["rules", "model"])
        self.assertIn("says nothing about reach", gate["summary"])
        self.assertEqual(review.call_count, 1)
        asked = reviewer.calls[0]
        self.assertTrue(set(response["title_variants"]) <= set(asked["titles"]))
        self.assertTrue({item["thumbnail_text"] for item in response["title_thumbnail_packages"]}
                        <= set(asked["thumbnail_texts"]))
        # The rules had already refused it, so no model words are spent on it.
        self.assertNotIn(AFTER_DARK, asked["titles"])
        self.assertTrue(gate["final"])
        self.assertEqual(gate["rules_version"], "v3-2026-12")
        self.assertIs(gate["required_shorts_tags_checked"], True)

    def test_without_the_review_the_same_package_is_yellow_and_says_why(self):
        for reviewer, reason in ((Reviewer(status="unavailable", reason="timeout"), "timeout"),
                                 (Reviewer(status="unavailable", reason="request_budget_exhausted"),
                                  "request_budget_exhausted")):
            with self.subTest(reason=reason):
                response, review, _ = run(SUBWAY, SUBWAY_BRIEF, subway_writer([AFTER_DARK, VANISHED, SUNNY]),
                                          reviewer=reviewer)
                gate = response["generation_quality"]
                self.assertEqual(gate["verdict"], "YELLOW")
                warning = next(item for item in gate["warnings"] if item["code"] == "claims_not_verified")
                self.assertEqual((warning["severity"], warning["reason"]), ("warning", reason))
                self.assertEqual(gate["sections"]["accuracy"]["status"], "not_verified")
                self.assertEqual(gate["sections"]["accuracy"]["not_verified_reason"], reason)
                self.assertIn("could not be checked against your script", gate["summary"])
                self.assertEqual(gate["quality_target"]["limited_by"], ["claims_not_verified"])
                # The rules still did their part: the faithful title leads either way.
                self.assertIn(response["title"], (VANISHED, SUNNY))
                self.assertIn(AFTER_DARK, rejected(gate))
                self.assertEqual({item["misleading_risk"] for item in response["title_thumbnail_packages"]},
                                 {"not checked"})
                self.assertEqual(response["generation_trace"]["fidelity_review"]["status"], "unavailable")
                self.assertEqual(review.call_count, 1)

    def test_gemini_not_configured_still_gives_a_package_that_is_at_best_yellow(self):
        calls = []

        def not_configured(**arguments):
            calls.append(arguments)
            return {"status": "unavailable", "reason": "provider_not_configured", "model": None, "items": [],
                    "provider_call": dict(NOT_ATTEMPTED)}

        response, _, refinement = run(SUBWAY, SUBWAY_BRIEF, None, reviewer=not_configured, available=False)
        gate = response["generation_quality"]
        self.assertEqual(response["generation_source"], "fallback")
        self.assertTrue(response["title"])
        self.assertTrue(response["description"])
        self.assertNotEqual(gate["verdict"], "GREEN")
        self.assertIn("claims_not_verified", codes(gate["warnings"]))
        self.assertEqual(gate["sections"]["accuracy"]["not_verified_reason"], "provider_not_configured")
        self.assertEqual(response["generation_trace"]["fidelity_review"]["requests"], 0)
        self.assertEqual(response["generation_trace"]["gemini_call_count"], 0)
        refinement.assert_not_called()
        # A what-if stays a what-if when the local fallback writes the title.
        self.assertRegex(response["title"], r"(?i)\b(?:if|what if|could|imagine)\b")

    def test_a_title_only_the_model_can_fault_is_dropped_and_listed(self):
        why = "The script says the power grid fails; it never mentions hackers."
        reviewer = Reviewer({HACKERS: why})
        response, review, _ = run(SUBWAY, SUBWAY_BRIEF, subway_writer([HACKERS, VANISHED, SUNNY]), reviewer=reviewer)
        gate = response["generation_quality"]
        self.assertNotIn(HACKERS, [response["title"], *response["title_variants"]])
        self.assertIn(response["title"], (VANISHED, SUNNY))
        self.assertEqual(rejected(gate).get(HACKERS), ["contradicts_source"])
        row = next(item for item in gate["sections"]["accuracy"]["rejected"] if item["text"] == HACKERS)
        self.assertIn("never mentions hackers", row["reason"])
        # The lead changed after the review, and that is fine: the review read every candidate.
        self.assertEqual(gate["verdict"], "GREEN", gate["summary"])
        self.assertEqual(review.call_count, 1)
        self.assertEqual(response["title_thumbnail_packages"][0]["thumbnail_text"], "NO HUMANS. NO PUMPS.")
        self.assertEqual(response["generation_trace"]["fidelity_review"]["rejected"], 1)

    def test_the_creators_refused_thumbnail_line_is_kept_with_a_concern_and_does_not_limit_the_verdict(self):
        # Round 3: the creator chose the line, so it ships as written; the review's objection is a concern.
        reviewer = Reviewer({"NO HUMANS. NO PUMPS.": "The script never says there are no pumps."})
        response, review, _ = run(SUBWAY, SUBWAY_BRIEF, subway_writer([VANISHED, SUNNY]), reviewer=reviewer)
        gate = response["generation_quality"]
        first = response["title_thumbnail_packages"][0]
        self.assertEqual((first["thumbnail_text"], first["thumbnail_source"]),
                         ("NO HUMANS. NO PUMPS.", "creator_direction"))
        self.assertNotIn("thumbnail_text_replaced", first)
        self.assertEqual(first["thumbnail_concern"]["found_by"], "model review")
        self.assertIn("never says there are no pumps", first["thumbnail_concern"]["reason"])
        self.assertTrue(first["thumbnail_note"].startswith("You wrote this line. The check raised a concern: "))
        self.assertIn("creator_thumbnail_text_concern", codes(gate["warnings"]))
        row = next(item for item in gate["sections"]["accuracy"]["rejected"] if item["text"] == "NO HUMANS. NO PUMPS.")
        self.assertEqual((row["replaced"], row["kept_by_creator"]), (False, True))
        # The line was among the lines the one review read.
        self.assertIn(first["thumbnail_text"], reviewer.calls[0]["thumbnail_texts"])
        self.assertNotIn("thumbnail_text_rejected", codes(gate["warnings"]))
        self.assertEqual(gate["verdict"], "GREEN", gate["summary"])
        self.assertEqual(review.call_count, 1)


class EveryTitleRejectedTests(unittest.TestCase):
    def test_the_source_only_titles_take_over_once_and_nothing_loops(self):
        # The review faults every title it is shown, the fallback's included.
        reviewer = Reviewer(reject_titles=True)
        response, review, refinement = run(SUBWAY, SUBWAY_BRIEF, subway_writer([VANISHED, SUNNY]), reviewer=reviewer)
        gate = response["generation_quality"]
        self.assertEqual(gate["verdict"], "RED")
        self.assertNotEqual(gate["verdict"], "GREEN")
        # One review of the package, one of the fallback titles, and no third.
        self.assertEqual(review.call_count, 2)
        self.assertLessEqual(refinement.call_count, 1)
        trace = response["generation_trace"]
        # "used" says the source-only titles were put in; "passed" that the gate accepted one (it did not).
        self.assertEqual(trace["final_title_fallback"],
                         {"used": True, "level": "deterministic", "cause": "review_rejected_every_title",
                          "passed": False})
        self.assertEqual(trace["fidelity_review"]["requests"], 2)
        # The fallback title is the creator's own framed sentence, and it was shown to the second review.
        fallback_title = response["title"]
        self.assertNotIn(fallback_title, (VANISHED, SUNNY))
        self.assertIn(fallback_title, reviewer.calls[1]["titles"])
        self.assertRegex(fallback_title, r"(?i)\bif every human vanished\b")
        self.assertEqual(set(rejected(gate)), {fallback_title, VANISHED, SUNNY})
        self.assertTrue(response["title"])
        self.assertTrue(any("built only from your script" in line for line in response["research_warnings"]))

    def test_fallback_titles_the_second_review_supports_can_be_green(self):
        reviewer = Reviewer(reject_titles=True, second=Reviewer())
        response, review, _ = run(SUBWAY, SUBWAY_BRIEF, subway_writer([VANISHED, SUNNY]), reviewer=reviewer)
        gate = response["generation_quality"]
        self.assertEqual(review.call_count, 2)
        self.assertEqual(gate["verdict"], "GREEN", gate["summary"])
        self.assertEqual(gate["sections"]["accuracy"]["status"], "verified")
        self.assertNotIn(response["title"], (VANISHED, SUNNY))
        self.assertEqual({VANISHED, SUNNY}, set(rejected(gate)))
        # The description was read by the first review and is not sent again.
        self.assertEqual(reviewer.calls[1]["description"], "")

    def test_fallback_titles_nobody_could_review_are_never_green(self):
        second = Reviewer(status="unavailable", reason="request_budget_exhausted")
        reviewer = Reviewer(reject_titles=True, second=second)
        response, review, _ = run(SUBWAY, SUBWAY_BRIEF, subway_writer([VANISHED, SUNNY]), reviewer=reviewer)
        gate = response["generation_quality"]
        self.assertEqual(review.call_count, 2)
        self.assertEqual(gate["verdict"], "YELLOW")
        self.assertIn("claims_not_verified", codes(gate["warnings"]))
        self.assertEqual(gate["sections"]["accuracy"]["not_verified_reason"], "request_budget_exhausted")
        self.assertNotIn(response["title"], (VANISHED, SUNNY))

    def test_a_review_that_failed_but_still_faulted_every_title_is_not_asked_again(self):
        # An incomplete review keeps the verdicts it did give (plan 3.3) and stays "unavailable".
        def incomplete(**arguments):
            answer = Reviewer(reject_titles=True)(**arguments)
            return {**answer, "status": "unavailable", "reason": "incomplete_review"}

        calls = []

        def reviewer(**arguments):
            calls.append(arguments)
            return incomplete(**arguments)

        response, review, _ = run(SUBWAY, SUBWAY_BRIEF, subway_writer([VANISHED, SUNNY]), reviewer=reviewer)
        gate = response["generation_quality"]
        self.assertEqual(review.call_count, 1)
        self.assertNotEqual(gate["verdict"], "GREEN")
        self.assertIn("claims_not_verified", codes(gate["warnings"]))
        self.assertNotIn(response["title"], (VANISHED, SUNNY))

    def test_titles_the_rules_refuse_cost_no_review_of_their_own(self):
        # Every writer title breaks a rule, so the fallback is chosen before the one review runs.
        reviewer = Reviewer()
        bad = [AFTER_DARK, "New York's Subway Floods in 36 Hours Without Humans"]
        response, review, _ = run(SUBWAY, SUBWAY_BRIEF, subway_writer(bad), reviewer=reviewer)
        gate = response["generation_quality"]
        self.assertEqual(review.call_count, 1)
        self.assertNotIn(response["title"], bad)
        for title in bad:
            self.assertNotIn(title, reviewer.calls[0]["titles"])
            self.assertNotIn(title, response["title_variants"])
        self.assertNotEqual(gate["verdict"], "RED", gate["summary"])


class ChennaiTests(unittest.TestCase):
    def writer(self, description, titles=(CHENNAI_AS_FACT, CHENNAI_WHAT_IF, CHENNAI_IMAGINE)):
        return {"title": titles[0], "variants": list(titles), "description": description,
                "tags": ["marina beach", "snow in chennai", "chennai snow"], "hashtags": ["#Chennai", "#MarinaBeach"]}

    def assert_never_green_with(self, response, text):
        gate = response["generation_quality"]
        if text in response["description"]:
            self.assertEqual(gate["verdict"], "RED", gate["summary"])
        self.assertFalse(gate["verdict"] == "GREEN" and text in response["description"])

    def test_a_description_that_states_the_snow_as_fact_is_repaired_or_red(self):
        response, _, _ = run(CHENNAI, CHENNAI_BRIEF, self.writer(CHENNAI_FACT_DESCRIPTION), reviewer=Reviewer())
        self.assert_never_green_with(response, "turns Marina Beach completely white")
        # The title that stated it as fact never ships either.
        self.assertNotIn(CHENNAI_AS_FACT, [response["title"], *response["title_variants"]])
        self.assertRegex(response["title"], r"(?i)\b(?:what if|imagine|if)\b")

    def test_the_one_repair_can_fix_it(self):
        repaired = {"title": CHENNAI_WHAT_IF, "variants": [CHENNAI_WHAT_IF, CHENNAI_IMAGINE],
                    "description": CHENNAI_HONEST_DESCRIPTION, "tags": [], "hashtags": []}
        response, _, _ = run(CHENNAI, CHENNAI_BRIEF, self.writer(CHENNAI_FACT_DESCRIPTION), reviewer=Reviewer(),
                             repaired=repaired)
        self.assertNotIn("turns Marina Beach completely white", response["description"])
        self.assertNotEqual(response["generation_quality"]["verdict"], "RED")

    def test_a_description_only_the_model_faults_makes_the_package_red(self):
        subtle = ("Imagine leaving footprints in snow on Marina Beach. In this version, the air over Chennai gets "
                  "cold enough for snow, and meteorologists expect it again next December.")
        calls = []

        def reviewer(**arguments):
            calls.append(arguments)
            answer = Reviewer()(**arguments)
            for item in answer["items"]:
                if item["kind"] == "description":
                    item.update(verdict="unsupported", reason="The script gives no forecast.", span_verified=False)
            return answer

        response, _, _ = run(CHENNAI, CHENNAI_BRIEF, self.writer(subtle, (CHENNAI_WHAT_IF, CHENNAI_IMAGINE)),
                             reviewer=reviewer)
        gate = response["generation_quality"]
        if "meteorologists expect" in response["description"]:
            self.assertEqual(gate["verdict"], "RED")
            self.assertEqual(gate["sections"]["accuracy"]["status"], "failed")
            self.assertIn("claim_not_in_source", codes(gate["issues"]))
            self.assertTrue(gate["summary"].startswith("Not ready to upload"))
        self.assertFalse(gate["verdict"] == "GREEN" and "meteorologists expect" in response["description"])


class QuoteTests(unittest.TestCase):
    def test_the_whole_quote_leads_and_outranks_its_last_line(self):
        writer = {"title": QUOTE_PART, "variants": [QUOTE_PART, QUOTE, "When Christmas reminds you who is missing"],
                  "description": f"“{QUOTE}”\n\nSome rooms stay quiet in December.",
                  "tags": ["christmas quotes", "lonely christmas"], "hashtags": ["#quotes", "#christmas"]}
        brief = dict(video_format="youtube_shorts", exact_quote=QUOTE, on_screen_text=QUOTE)
        evidence = {"candidates": [searched("christmas quotes"), searched("lonely christmas", 90)],
                    "subject_terms": ["christmas", "lonely"], "content_terms": ["christmas", "lonely", "alone"]}
        response, _, _ = run(QUOTE, brief, writer, reviewer=Reviewer(), keyword_research=evidence)
        gate = response["generation_quality"]
        # The whole quote, all 82 characters of it (a title drops only the closing full stop).
        self.assertEqual(len(QUOTE), 82)
        self.assertEqual(response["title"].rstrip("."), QUOTE.rstrip("."))
        parts = [title for title in response["title_variants"] if title.rstrip(".") == QUOTE_PART.rstrip(".")]
        for part in parts:
            self.assertLess(response["title_variants"].index(response["title"]), response["title_variants"].index(part))
        self.assertNotIn(response["title"], rejected(gate))
        # A title that is the quote itself is the owner's standard, not a limit on the verdict.
        self.assertFalse([item for item in gate["warnings"]
                          if item["code"] == "title_duplicates_on_screen_quote" and item["severity"] == "warning"])
        self.assertEqual(gate["verdict"], "GREEN", gate["summary"])
        # The wording heuristic no longer marks the owner's standard title down for its length or for being the quote.
        scores = {row["title"]: row["score"] for row in response["title_optimization"]["scored_variants"]}
        for part in parts:
            self.assertGreaterEqual(scores[response["title"]], scores[part])
        self.assertEqual(response["hashtags"][-1], "#shorts")
        self.assertEqual(response["tags"][-2:], ["yt", "shorts"])


class SavedRunTests(unittest.TestCase):
    def test_the_saved_run_holds_the_fields_history_reads(self):
        store = HistoryStore(":memory:")
        response, _, _ = run(SUBWAY, SUBWAY_BRIEF, subway_writer([AFTER_DARK, VANISHED, SUNNY]), reviewer=Reviewer(),
                             store=store)
        saved = store.history_run(response["history_run_id"])["package"]
        self.assertEqual(saved["title"], response["title"])
        gate = saved["generation_quality"]
        self.assertEqual(set(gate["sections"]), {"format", "accuracy", "tags"})
        self.assertEqual(gate["sections"], response["generation_quality"]["sections"])
        self.assertEqual((gate["summary"], gate["verdict"], gate["rules_version"]),
                         (response["generation_quality"]["summary"], "GREEN", "v3-2026-12"))
        self.assertEqual(saved["upload_checklist"], response["upload_checklist"])
        self.assertTrue(saved["upload_checklist"])
        for item in saved["upload_checklist"]:
            self.assertEqual(set(item), {"id", "label", "status", "detail", "source"})
        self.assertEqual(saved["creator_brief"]["channel_scope"], "none_connected")
        rows = saved["keyword_research"]["selected_keywords"]
        self.assertEqual([row["keyword"] for row in rows], response["tags"])
        for row in rows:
            self.assertIn(row.get("demand_state"), {"searched", "not_found", "not_asked", "fixed"}, row["keyword"])
        self.assertEqual(saved["title_wording_score"], response["title_wording_score"])
        self.assertEqual(saved["title_wording_score"]["is_prediction"], False)
        self.assertEqual(saved["generation_trace"]["fidelity_review"]["status"], "reviewed")
        self.assertEqual([item["thumbnail_source"] for item in saved["title_thumbnail_packages"]][:1],
                         ["creator_direction"])
        # Nothing saved claims a result.
        text = json.dumps(saved).lower()
        for phrase in ("feed rewards", "high-ctr", "optimised for the algorithm", "optimized for the algorithm",
                       "guaranteed views", "will go viral"):
            self.assertNotIn(phrase, text)

    def test_the_response_matches_what_the_gate_judged(self):
        response, _, _ = run(SUBWAY, SUBWAY_BRIEF, subway_writer([AFTER_DARK, VANISHED, SUNNY]), reviewer=Reviewer())
        gate = response["generation_quality"]
        self.assertEqual([item["title"] for item in gate["accepted_candidates"]], response["title_variants"])
        self.assertEqual(response["title"], response["title_variants"][0])
        self.assertEqual([item["title"] for item in response["title_thumbnail_packages"]], response["title_variants"])
        self.assertEqual({item["quality_status"] for item in response["title_thumbnail_packages"]}, {"approved"})
        self.assertEqual(response["multilang"]["english"]["title"], response["title"])
        self.assertEqual(response["multilang"]["english"]["tags"], response["tags"])
        self.assertEqual(response["generation_trace"]["final_tags"], response["tags"])
        self.assertEqual(response["generation_trace"]["final_quality_verdict"], gate["verdict"])
        # The description's last line is the hashtags that ship, #shorts last.
        self.assertEqual(response["description"].splitlines()[-1].split(), response["hashtags"])
        self.assertEqual(response["hashtags"][-1], "#shorts")
        self.assertNotIn("<", response["title"] + response["description"])

    def test_the_summary_follows_the_final_verdict(self):
        # The 90-point target lowers a long video's verdict after the gate has spoken; the sentence must follow.
        script = ("In this video I show how to descale a kettle with citric acid. Fill it halfway, add two spoons "
                  "of citric acid, boil it once and leave it for twenty minutes before rinsing twice.")
        writer = {"title": "A calmer way to care for the things you own",
                  "variants": ["A calmer way to care for the things you own", "How to descale a kettle with citric acid"],
                  "description": "Descale a kettle with citric acid: fill it halfway, add two spoons, boil once, "
                                 "leave it for twenty minutes and rinse twice.",
                  "tags": ["descale kettle", "citric acid"], "hashtags": ["#Kettle"]}
        response, _, _ = run(script, {}, writer, reviewer=Reviewer())
        gate = response["generation_quality"]
        if gate["verdict"] == "YELLOW":
            self.assertNotIn("Accurate to your script and within YouTube's rules.", gate["summary"])
            self.assertTrue(gate["summary"].startswith(("Usable, with something to look at first",
                                                        "No rule is broken, but the wording could not be checked")))
        elif gate["verdict"] == "GREEN":
            self.assertIn("Accurate to your script", gate["summary"])
        else:
            self.assertTrue(gate["summary"].startswith("Not ready to upload"))
        self.assertEqual(gate["final_seo_quality"]["verdict"], gate["verdict"])


class ReviewRequestTests(unittest.TestCase):
    def test_the_review_is_never_given_more_than_it_accepts(self):
        many = [f"What if humans vanished? Subway fact number {index} could surprise you" for index in range(1, 9)]
        reviewer = Reviewer()
        run(SUBWAY, SUBWAY_BRIEF, subway_writer([VANISHED, SUNNY, *many]), reviewer=reviewer)
        for call in reviewer.calls:
            total = len(call["titles"]) + len(call["thumbnail_texts"]) + (1 if call["description"] else 0)
            self.assertLessEqual(total, seo_generator._REVIEW_MAX_ITEMS)

    def test_the_review_reads_the_prose_not_the_hashtag_line(self):
        reviewer = Reviewer()
        response, _, _ = run(SUBWAY, SUBWAY_BRIEF, subway_writer([VANISHED, SUNNY]), reviewer=reviewer)
        self.assertNotIn("#", reviewer.calls[0]["description"])
        self.assertIn("#shorts", response["description"])
        self.assertIn(reviewer.calls[0]["description"], response["description"])

    def test_a_review_that_raises_would_be_the_judges_fault_but_a_soft_failure_costs_nothing(self):
        # The judge never raises; "skipped" (nothing to compare) is also not a verification.
        def skipped(**arguments):
            return {"status": "skipped", "reason": "no_source", "model": None, "items": [],
                    "provider_call": dict(NOT_ATTEMPTED)}

        response, _, _ = run(SUBWAY, SUBWAY_BRIEF, subway_writer([VANISHED, SUNNY]), reviewer=skipped)
        gate = response["generation_quality"]
        self.assertEqual(gate["verdict"], "YELLOW")
        self.assertEqual(gate["sections"]["accuracy"]["not_verified_reason"], "no_source")
