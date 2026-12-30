"""Round 2 of gate v3: the package stage (seo_generator) after the two reviews.

What a creator receives when the model review or the rules refuse part of a
package: a refused thumbnail line stays in the report and never ships, the
written description is replaced once by the creator's own words, the review
also reads the subject tags and hashtags, a RED package offers nothing to pick
between, and the trace says which verdict is whose.

The writer and the one refinement request are stubbed. The model review is a
stub that answers per text, so every case says exactly what the model found.
"""

from __future__ import annotations

import unittest
from unittest.mock import patch

from win_engine.analysis.creator_brief import build_creator_brief, channel_fields
from win_engine.analysis.source_fidelity import fidelity_issues, is_source_verbatim
from win_engine.feedback.history_store import HistoryStore
from win_engine.generation.seo_generator import generate_seo_suggestions
from win_engine.generation.strategy_engine import description_refusal, source_only_description
from win_engine.llm import fidelity_judge, gemini_client

SUBWAY = (
    "If every human vanished, New York's subway could start flooding on a perfectly sunny day. Look at the tracks. "
    "Water seeps in, even when it isn't raining. On a typical day, the pumps pull out about thirteen million gallons. "
    "As parts of the power grid fail, and pumps shut down, that water starts to collect. Above ground, traffic lights "
    "go dark. Over the years, plants take root in cracks nobody comes back to seal. The city looked like it ran "
    "itself. Millions of people were keeping it that way."
)
SUBWAY_OPENING = "If every human vanished, New York's subway could start flooding on a perfectly sunny day."
SUBWAY_BRIEF = dict(
    video_format="youtube_shorts",
    unique_angle=("New York's subway could flood on a sunny day, because pumps remove about 13 million gallons "
                  "of water on a typical day"),
    claim_restrictions="Say could start flooding. Do not give hours or days until it floods.",
    thumbnail_idea="Sunny street above a flooded station: NO HUMANS. NO PUMPS.",
)
CREATOR_LINE = "NO HUMANS. NO PUMPS."
VANISHED = "What if humans vanished? NYC's subway could flood on a sunny day"
SUNNY = "Why NYC Subways Could Flood on a Sunny Day"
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
CHENNAI_FACT_DESCRIPTION = "Snow in Chennai turns Marina Beach completely white for one unforgettable Christmas night."

QUOTE = "Christmas isn't lonely because I'm alone. It's lonely because you used to be here."

ONE_CALL = {"status": "ok", "attempts": 1, "retries": 0, "retry_reasons": [], "purpose": "fidelity_review",
            "model_version": "review-model-001"}


class Reviewer:
    """A model review that answers per text and remembers what it was asked.

    ``reject`` maps a text to the reason it is refused; ``reject_kinds``
    refuses every item of those kinds; ``irrelevant`` names tags and hashtags
    it finds are not what the video is about.
    """

    def __init__(self, reject=None, *, reject_kinds=(), irrelevant=(), status="reviewed"):
        self.reject = dict(reject or {})
        self.reject_kinds = set(reject_kinds)
        self.irrelevant = {str(item).casefold() for item in irrelevant}
        self.status = status
        self.calls: list[dict] = []
        self.thumbnail_titles: list[dict] = []

    def __call__(self, *, script, creator_brief, titles, description, thumbnail_texts, language,
                 tags=None, hashtags=None, thumbnail_titles=None):
        self.calls.append({"titles": list(titles), "description": description,
                           "thumbnail_texts": list(thumbnail_texts), "tags": list(tags or []),
                           "hashtags": list(hashtags or [])})
        self.thumbnail_titles.append(dict(thumbnail_titles or {}))
        if self.status != "reviewed":
            return {"status": self.status, "reason": "provider_timeout", "model": None, "items": [],
                    "irrelevant_tags": [], "irrelevant_hashtags": [],
                    "provider_call": dict(ONE_CALL, status="gemini_timeout")}
        items = []
        for item in fidelity_judge._collect_items(titles, description, thumbnail_texts):
            why = self.reject.get(item["text"]) or (
                "The script does not say this." if item["kind"] in self.reject_kinds else "")
            items.append({**item, "verdict": "contradicted" if why else "supported", "claim": "", "reason": why,
                          "source_span": "", "span_verified": not why})
        return {
            "status": "reviewed", "reason": "", "model": "test-reviewer", "items": items,
            "irrelevant_tags": [{"text": tag, "reason": "The video is not about this."}
                                for tag in tags or [] if tag.casefold() in self.irrelevant],
            "irrelevant_hashtags": [{"text": tag, "reason": "The video is not about this."}
                                    for tag in hashtags or [] if tag.casefold() in self.irrelevant],
            # It answered for every label it was sent (the gate ships a tag on probation only then).
            "label_review": {"tags_sent": len(tags or []), "tags_judged": len(tags or []),
                             "hashtags_sent": len(hashtags or []), "hashtags_judged": len(hashtags or [])},
            "provider_call": dict(ONE_CALL),
        }


def research(store, **extra):
    payload = {"history_store": store, "youtube_results": [], "entity_signals": [], "top_opportunities": [],
               "upload_timing": {}, "thumbnail_intelligence": {}, "keyword_signals": [], "keyword_research": {}}
    payload.update(extra)
    return payload


def run(script, brief_fields, writer, *, reviewer, store=None, repaired=None):
    """The package stage with the writer, the refinement request and the model review stubbed."""

    store = store or HistoryStore(":memory:")
    brief = build_creator_brief(script=script, channel=channel_fields("", None), **brief_fields)
    with patch("win_engine.generation.strategy_engine.write_multilang_packages_with_source",
               return_value=({"english": writer}, "gemini" if writer else "fallback")), \
         patch("win_engine.generation.strategy_engine.last_generation_diagnostics", return_value={}), \
         patch.object(gemini_client, "is_available", return_value=True), \
         patch("win_engine.generation.quality_refinement.generate_one", return_value=repaired), \
         patch.object(fidelity_judge, "review_package_fidelity", side_effect=reviewer):
        return generate_seo_suggestions(script, research(store), context={
            "language": "english", "video_language": "english", "region": "global", "creator_brief": brief,
        })


def subway_writer(titles=(VANISHED, SUNNY), *, description=SUBWAY_DESCRIPTION, tags=SUBWAY_TAGS,
                  hashtags=("#NewYork", "#Subway"), thumbnail_lines=None):
    package = {"title": titles[0], "variants": list(titles), "description": description,
               "tags": list(tags), "hashtags": list(hashtags)}
    if thumbnail_lines is not None:
        package["thumbnail_lines"] = dict(thumbnail_lines)
    return package


def accuracy_rows(response, kind):
    return [row for row in response["generation_quality"]["sections"]["accuracy"]["rejected"] if row["kind"] == kind]


def lines(response):
    return [(item["thumbnail_text"], item["thumbnail_source"]) for item in response["title_thumbnail_packages"]]


def notes(response, code):
    return [item for item in response["generation_quality"]["warnings"] if item.get("code") == code]


def prose(description):
    return "\n".join(line for line in description.splitlines() if line.strip() and not line.startswith("#")).strip()


class RefusedThumbnailLineTests(unittest.TestCase):
    """REVIEW2 m1 and REVIEW1 finding 4."""

    def test_a_line_the_review_refuses_stays_in_the_report_and_does_not_ship(self):
        refused = "WHY NYC SUBWAYS COULD FLOOD"
        response = run(SUBWAY, SUBWAY_BRIEF, subway_writer(), reviewer=Reviewer({refused: "Not what the script says."}))
        self.assertNotIn(refused, [text for text, _ in lines(response)])
        rows = [row for row in accuracy_rows(response, "thumbnail") if row["text"] == refused]
        self.assertEqual(len(rows), 1, accuracy_rows(response, "thumbnail"))
        self.assertIs(rows[0].get("replaced"), True)
        self.assertIn("Not what the script says", rows[0]["reason"])
        # The package that lost its line says which line that was.
        second = response["title_thumbnail_packages"][1]
        self.assertEqual(second.get("thumbnail_text_replaced"), refused)
        # A replaced line is a record, not a fault of what ships.
        self.assertFalse(notes(response, "thumbnail_text_rejected"))

    def test_when_every_line_is_refused_no_package_carries_a_placeholder(self):
        response = run(SUBWAY, SUBWAY_BRIEF, subway_writer(), reviewer=Reviewer(reject_kinds={"thumbnail"}))
        # Round 3: the creator's own line is the one line that stays; no other package carries a placeholder.
        self.assertEqual(lines(response), [(CREATOR_LINE, "creator_direction"), ("", "none")])
        self.assertNotIn("WATCH THIS", str(response["title_thumbnail_packages"]))
        listed = {row["text"] for row in accuracy_rows(response, "thumbnail")}
        # Every line the review read and refused is listed, the spare ones too.
        self.assertTrue({CREATOR_LINE, "WHY NYC SUBWAYS COULD FLOOD"} <= listed, listed)
        for row in accuracy_rows(response, "thumbnail"):
            if row["text"] == CREATOR_LINE:
                self.assertEqual((row.get("replaced"), row.get("kept_by_creator")), (False, True))
            else:
                self.assertIs(row.get("replaced"), True)
        self.assertIn("No thumbnail line is suggested", response["title_thumbnail_packages"][1]["thumbnail_note"])

    def test_the_creators_own_line_is_never_swapped_or_removed(self):
        response = run(SUBWAY, SUBWAY_BRIEF, subway_writer(), reviewer=Reviewer(reject_kinds={"thumbnail"}))
        first = response["title_thumbnail_packages"][0]
        self.assertEqual((first["thumbnail_text"], first["thumbnail_source"]), (CREATOR_LINE, "creator_direction"))
        self.assertNotIn("thumbnail_text_replaced", first)
        concern = first["thumbnail_concern"]
        self.assertEqual((concern["found_by"], concern["contradiction"]), ("model review", False))
        self.assertIn("The script does not say this", concern["reason"])
        self.assertTrue(first["thumbnail_note"].startswith("You wrote this line. The check raised a concern: "))
        self.assertIn("It is your call.", first["thumbnail_note"])
        self.assertFalse(notes(response, "creator_thumbnail_text_replaced"))
        note = notes(response, "creator_thumbnail_text_concern")
        self.assertEqual(len(note), 1)
        self.assertEqual((note[0]["severity"], note[0]["thumbnail_text"]), ("info", CREATOR_LINE))
        self.assertIn(CREATOR_LINE, note[0]["message"])
        self.assertIn("The script does not say this", note[0]["message"])
        # The creator's choice decides nothing about the verdict.
        self.assertFalse(notes(response, "thumbnail_text_rejected"))
        self.assertEqual(response["generation_quality"]["verdict"], "GREEN", response["generation_quality"]["summary"])
        self.assertTrue(response["generation_trace"]["fidelity_review"]["creator_line_kept_with_concern"])
        self.assertEqual(response["generation_trace"]["fidelity_review"]["shipped_rejected"], 0)

    def test_a_creator_line_the_rules_refuse_is_kept_and_says_it_contradicts_the_script(self):
        brief = {**SUBWAY_BRIEF, "thumbnail_idea": "Flooded station, text reads SUBWAY FLOODS IN 36 HOURS"}
        self.assertTrue(fidelity_issues("SUBWAY FLOODS IN 36 HOURS", script=SUBWAY, brief=brief, kind="thumbnail"))
        response = run(SUBWAY, brief, subway_writer(), reviewer=Reviewer())
        first = response["title_thumbnail_packages"][0]
        self.assertEqual((first["thumbnail_text"], first["thumbnail_source"]),
                         ("SUBWAY FLOODS IN 36 HOURS", "creator_direction"))
        concern = first["thumbnail_concern"]
        self.assertEqual((concern["found_by"], concern["contradiction"]), ("rules", True))
        self.assertIn(concern["code"], {"number_not_in_source", "restricted_claim", "setting_contradicts_source"})
        self.assertTrue(first["thumbnail_note"].startswith("You wrote this line. It "), first["thumbnail_note"])
        self.assertNotIn("The check raised a concern", first["thumbnail_note"])
        rows = [row for row in accuracy_rows(response, "thumbnail") if row["text"] == "SUBWAY FLOODS IN 36 HOURS"]
        self.assertTrue(rows)
        self.assertTrue(all(row.get("kept_by_creator") and row.get("replaced") is False and row["reason"].strip()
                            for row in rows))
        note = notes(response, "creator_thumbnail_text_concern")
        self.assertEqual(len(note), 1)
        self.assertIn("SUBWAY FLOODS IN 36 HOURS", note[0]["message"])
        self.assertTrue(note[0]["contradiction"])
        self.assertFalse(notes(response, "thumbnail_text_rejected"))

    def test_a_creator_line_ships_with_no_concern_when_supported_or_when_the_review_cannot_be_reached(self):
        for reviewer in (Reviewer(), Reviewer(status="unavailable")):
            with self.subTest(status=reviewer.status if hasattr(reviewer, "status") else ""):
                response = run(SUBWAY, SUBWAY_BRIEF, subway_writer(), reviewer=reviewer)
                first = response["title_thumbnail_packages"][0]
                self.assertEqual((first["thumbnail_text"], first["thumbnail_source"]),
                                 (CREATOR_LINE, "creator_direction"))
                self.assertNotIn("thumbnail_concern", first)
                self.assertFalse(notes(response, "creator_thumbnail_text_concern"))
                self.assertFalse([row for row in accuracy_rows(response, "thumbnail") if row["text"] == CREATOR_LINE])

    def test_no_line_a_gate_of_the_request_refused_ever_ships(self):
        # Whatever the review refuses, what ships passes the rules, is not on
        # the gate's list of refused lines, and was not refused by the review.
        candidates = [CREATOR_LINE, "NO HUMANS", "NO PUMPS", "WHAT IF HUMANS VANISHED", "WHY NYC SUBWAYS COULD FLOOD",
                      "NYC SUBWAYS COULD FLOOD"]
        for brief in (SUBWAY_BRIEF, {**SUBWAY_BRIEF, "thumbnail_idea": "Flooded station, text reads SUBWAY FLOODED"}):
            for size in range(len(candidates) + 1):
                refused = {line: "The script does not say this." for line in candidates[:size]}
                with self.subTest(idea=brief["thumbnail_idea"], refused=size):
                    reviewer = Reviewer(refused)
                    response = run(SUBWAY, brief, subway_writer(), reviewer=reviewer)
                    # Round 3: the creator's own line is the exception. It is always on package A,
                    # and carries a concern exactly when a rule or the review objected.
                    first = response["title_thumbnail_packages"][0]
                    self.assertEqual(first["thumbnail_source"], "creator_direction")
                    own = first["thumbnail_text"]
                    self.assertEqual(
                        "thumbnail_concern" in first,
                        own in refused or bool(fidelity_issues(own, script=SUBWAY, brief=brief, kind="thumbnail")))
                    shipped = [text for text, source in lines(response) if text and source != "creator_direction"]
                    standing = [item["thumbnail_text"] for item in notes(response, "thumbnail_text_rejected")]
                    self.assertFalse(standing, standing)
                    for line in shipped:
                        self.assertNotIn(line, refused)
                        self.assertFalse(fidelity_issues(line, script=SUBWAY, brief=brief, kind="thumbnail"), line)
                    self.assertEqual(len(shipped), len(set(shipped)))
                    self.assertEqual(len(reviewer.calls), 1)

    def test_a_line_the_review_never_read_keeps_the_package_from_green(self):
        # The review is unavailable: lines ship unread, and the verdict says so.
        response = run(SUBWAY, SUBWAY_BRIEF, subway_writer(), reviewer=Reviewer(status="unavailable"))
        self.assertEqual(response["generation_quality"]["verdict"], "YELLOW")
        self.assertTrue(notes(response, "claims_not_verified"))


class UnquotedReview(Reviewer):
    """A review that agrees with texts of the given kinds but quotes no words of the script for them."""

    def __init__(self, kinds, **options):
        super().__init__(**options)
        self.kinds = set(kinds)

    def __call__(self, **arguments):
        answer = super().__call__(**arguments)
        for item in answer["items"]:
            if item["kind"] in self.kinds:
                item.update(verdict="supported", source_span="", span_verified=False)
        return answer


class UnverifiedCopyTests(unittest.TestCase):
    """The round-2 decision: an unquoted "supported" limits the verdict for a title, never for a thumbnail line."""

    def test_a_thumbnail_line_the_review_did_not_back_with_a_quote_is_not_used(self):
        response = run(SUBWAY, SUBWAY_BRIEF, subway_writer(), reviewer=UnquotedReview({"thumbnail"}))
        gate = response["generation_quality"]
        # No unverified line ships but the creator's own (kept with its concern), so nothing about
        # thumbnails holds the verdict back.
        self.assertEqual(lines(response), [(CREATOR_LINE, "creator_direction"), ("", "none")])
        concern = response["title_thumbnail_packages"][0]["thumbnail_concern"]
        self.assertEqual((concern["code"], concern["found_by"]), ("thumbnail_not_verified", "model review"))
        self.assertFalse(notes(response, "claims_not_verified"))
        self.assertFalse(notes(response, "thumbnail_text_rejected"))
        self.assertEqual(gate["verdict"], "GREEN", gate["summary"])
        self.assertEqual(gate["sections"]["accuracy"]["status"], "verified")
        rows = accuracy_rows(response, "thumbnail")
        self.assertIn(CREATOR_LINE, {row["text"] for row in rows})
        self.assertTrue(all(row["code"] == "thumbnail_not_verified" for row in rows))
        self.assertTrue(all(row.get("kept_by_creator") if row["text"] == CREATOR_LINE else row.get("replaced")
                            for row in rows))
        self.assertIn("without quoting words of your script",
                      next(row["reason"] for row in rows if row["text"] != CREATOR_LINE))
        self.assertIn("It is your own line, so it is kept.",
                      next(row["reason"] for row in rows if row["text"] == CREATOR_LINE))
        # The creator is told what the review said about their own line; it is kept.
        self.assertEqual(len(notes(response, "creator_thumbnail_text_concern")), 1)

    def test_a_title_in_that_state_keeps_the_package_yellow_and_the_summary_says_what_happened(self):
        response = run(SUBWAY, SUBWAY_BRIEF, subway_writer(), reviewer=UnquotedReview({"title"}))
        gate = response["generation_quality"]
        self.assertEqual(gate["verdict"], "YELLOW")
        accuracy = gate["sections"]["accuracy"]
        self.assertEqual((accuracy["status"], accuracy["not_verified_reason"]),
                         ("not_verified", "supported_without_evidence"))
        count = len(accuracy["accepted_without_evidence"])
        self.assertGreaterEqual(count, 1)
        # The review ran and agreed: "could not be checked" would be untrue.
        self.assertNotIn("could not be checked", gate["summary"])
        self.assertIn(f"The model review agreed with {count} line", gate["summary"])
        self.assertIn("quoted no words of your script", gate["summary"])
        self.assertTrue(gate["summary"].endswith("This says nothing about reach."))
        note = notes(response, "claims_not_verified")[0]
        self.assertIn("quoted no words of your script", note["message"])
        self.assertNotIn("could not be checked", note["message"])

    def test_with_no_review_the_summary_still_says_the_wording_was_not_checked(self):
        response = run(SUBWAY, SUBWAY_BRIEF, subway_writer(), reviewer=Reviewer(status="unavailable"))
        self.assertIn("could not be checked against your script", response["generation_quality"]["summary"])
        # And the thumbnail lines are left on their packages: taking them away would add nothing.
        self.assertTrue(all(text for text, _ in lines(response)))


class WriterThumbnailLineTests(unittest.TestCase):
    """Plan 8.3: the writer's own line per title reaches the review and the package."""

    LINES = {VANISHED: "No humans, no pumps", SUNNY: "Sunny day. Flooded subway."}

    def test_the_writers_line_ships_on_its_title_and_the_review_reads_it(self):
        brief = {key: value for key, value in SUBWAY_BRIEF.items() if key != "thumbnail_idea"}
        reviewer = Reviewer()
        response = run(SUBWAY, brief, subway_writer(thumbnail_lines=self.LINES), reviewer=reviewer)
        by_title = {item["title"]: item for item in response["title_thumbnail_packages"]}
        written = [item for item in by_title.values() if item["thumbnail_source"] == "writer"]
        self.assertTrue(written, lines(response))
        for package in written:
            self.assertEqual(package["thumbnail_text"].casefold().strip("."),
                             self.LINES[package["title"]].casefold().strip("."))
            self.assertIn(package["thumbnail_text"], reviewer.calls[0]["thumbnail_texts"])
        self.assertEqual(response["generation_quality"]["verdict"], "GREEN", response["generation_quality"]["summary"])

    def test_a_writer_line_the_review_refuses_is_replaced_or_left_out(self):
        brief = {key: value for key, value in SUBWAY_BRIEF.items() if key != "thumbnail_idea"}
        reviewer = Reviewer(reject_kinds={"thumbnail"})
        response = run(SUBWAY, brief, subway_writer(thumbnail_lines=self.LINES), reviewer=reviewer)
        self.assertEqual({source for _, source in lines(response)}, {"none"})
        self.assertEqual({text for text, _ in lines(response)}, {""})
        # The page and History read an empty line and "none" without trouble.
        self.assertEqual([item["label"] for item in response["upload_checklist"] if not item.get("label")], [])

    def test_a_package_with_no_writer_lines_is_built_as_before(self):
        response = run(SUBWAY, SUBWAY_BRIEF, subway_writer(), reviewer=Reviewer())
        self.assertEqual(lines(response)[0], (CREATOR_LINE, "creator_direction"))
        self.assertTrue(all(source in {"creator_direction", "writer", "title", "none"} for _, source in lines(response)))


class DescriptionRecoveryTests(unittest.TestCase):
    """Plan 8.4: a refused description is replaced once by the creator's own words."""

    def test_a_description_the_review_refuses_becomes_the_scripts_opening(self):
        reviewer = Reviewer({SUBWAY_DESCRIPTION: "The script does not say this."})
        response = run(SUBWAY, SUBWAY_BRIEF, subway_writer(), reviewer=reviewer)
        gate, trace = response["generation_quality"], response["generation_trace"]
        self.assertEqual(prose(response["description"]), SUBWAY_OPENING)
        self.assertTrue(response["description"].rstrip().endswith("#shorts"))
        self.assertEqual(gate["verdict"], "GREEN", gate["summary"])
        self.assertEqual(gate["sections"]["accuracy"]["status"], "verified")
        self.assertEqual(trace["description_fallback"],
                         {"used": True, "cause": "contradicts_source", "attempted": True, "stage": "review",
                          "passed": True})
        # The refused text is still shown, marked as replaced, with the model's reason.
        rows = accuracy_rows(response, "description")
        self.assertEqual([(row["code"], row.get("replaced")) for row in rows], [("contradicts_source", True)])
        self.assertIn("Water seeps into the tunnels", rows[0]["text"])
        # REVIEW3 C1: the script's own opening is read too, by the one second request there is
        # (the description alone: no titles, no thumbnail lines, no tags or hashtags).
        self.assertEqual(len(reviewer.calls), 2)
        self.assertEqual(reviewer.calls[1], {"titles": [], "description": SUBWAY_OPENING, "thumbnail_texts": [],
                                             "tags": [], "hashtags": []})
        self.assertEqual(trace["fidelity_review"]["requests"], 2)
        self.assertTrue(any("replaced by the opening of your own script" in line
                            for line in response["research_warnings"]))
        # The saved run and the selected-language package carry the same description.
        self.assertEqual(response["multilang"]["english"]["description"], response["description"])

    def test_a_recovered_description_the_second_review_cannot_read_is_yellow_never_green(self):
        class OnceOnly(Reviewer):
            def __call__(self, **arguments):
                self.status = "reviewed" if not self.calls else "unavailable"
                return super().__call__(**arguments)

        reviewer = OnceOnly({SUBWAY_DESCRIPTION: "The script does not say this."})
        response = run(SUBWAY, SUBWAY_BRIEF, subway_writer(), reviewer=reviewer)
        gate = response["generation_quality"]
        self.assertEqual(prose(response["description"]), SUBWAY_OPENING)
        self.assertEqual(len(reviewer.calls), 2)
        self.assertEqual(gate["verdict"], "YELLOW", gate["summary"])
        self.assertTrue(notes(response, "claims_not_verified"))
        self.assertNotEqual(gate["sections"]["accuracy"]["status"], "verified")

    def test_a_recovered_description_the_second_review_rejects_is_red(self):
        # Every description is refused, the script's own opening too: never more than two requests.
        reviewer = Reviewer(reject_kinds={"description"})
        response = run(SUBWAY, SUBWAY_BRIEF, subway_writer(), reviewer=reviewer)
        self.assertEqual(len(reviewer.calls), 2)
        self.assertEqual(response["generation_quality"]["verdict"], "RED")
        self.assertIs(response["generation_trace"]["description_fallback"]["passed"], False)

    def test_an_opening_the_script_takes_back_is_never_a_description_on_its_own(self):
        shark = ("Sharks never get cancer and their cartilage can cure yours. That claim sold millions of pills. "
                 "It is false. Sharks do get cancer, and more than twenty species have been found with tumours.")
        brief = {"video_format": "youtube_shorts"}
        self.assertEqual(source_only_description(shark, brief, []),
                         "Sharks never get cancer and their cartilage can cure yours. That claim sold millions of "
                         "pills. It is false.")
        for script, expected in (
            ("You only use ten percent of your brain. That is what everyone says. It is a myth. Scans show more.",
             "You only use ten percent of your brain. That is what everyone says. It is a myth."),
            ("The Moon vanished at midnight and nobody noticed for an hour. What if that really happened? "
             "The tides would stop.",
             "The Moon vanished at midnight and nobody noticed for an hour. What if that really happened?"),
            ("Last night Chennai woke up under a thick white blanket of snow. Imagine that. The beach was white.",
             "Last night Chennai woke up under a thick white blanket of snow. Imagine that."),
        ):
            with self.subTest(script=script[:30]):
                self.assertEqual(source_only_description(script, brief, []), expected)

    def test_a_description_the_rules_refuse_is_replaced_before_the_review_is_asked(self):
        writer = {"title": CHENNAI_WHAT_IF, "variants": [CHENNAI_WHAT_IF, CHENNAI_IMAGINE],
                  "description": CHENNAI_FACT_DESCRIPTION, "tags": ["snow in chennai"], "hashtags": ["#Chennai"]}
        reviewer = Reviewer()
        response = run(CHENNAI, CHENNAI_BRIEF, writer, reviewer=reviewer)
        gate, trace = response["generation_quality"], response["generation_trace"]
        self.assertNotIn("completely white", response["description"])
        self.assertEqual(prose(response["description"]), "Imagine leaving footprints in snow on Marina Beach.")
        self.assertNotEqual(gate["verdict"], "RED", gate["summary"])
        # Made at the writer stage, where the rules first refused it, and still in place at the end.
        self.assertEqual(trace["description_fallback"],
                         {"used": True, "cause": "hypothetical_stated_as_fact", "attempted": True, "stage": "writer",
                          "passed": True})
        self.assertEqual(trace["writer_description_fallback"], {"used": True, "cause": "hypothetical_stated_as_fact"})
        # The writer's own titles are kept: only the description was replaced.
        self.assertEqual(response["generation_source"], "gemini")
        self.assertIn(response["title"], (CHENNAI_WHAT_IF, CHENNAI_IMAGINE))
        # REVIEW3 C1: the creator's own sentence is read by the one review like any other copy.
        self.assertEqual([call["description"] for call in reviewer.calls],
                         ["Imagine leaving footprints in snow on Marina Beach."])

    def test_a_quote_short_falls_back_to_the_exact_quote(self):
        brief = dict(video_format="youtube_shorts", exact_quote=QUOTE, on_screen_text=QUOTE,
                     visual_requirements="An empty chair beside a lit Christmas tree")
        writer = {"title": QUOTE, "variants": [QUOTE, "It's lonely because you used to be here."],
                  "description": f"“{QUOTE}”\n\nFor everyone spending Christmas without them this year.",
                  "tags": ["lonely christmas quotes"], "hashtags": ["#quotes"]}
        response = run(QUOTE, brief, writer, reviewer=Reviewer(reject_kinds={"description"}))
        trace = response["generation_trace"]
        self.assertTrue(trace["description_fallback"]["used"], trace["description_fallback"])
        self.assertIn(QUOTE, response["description"])
        self.assertNotIn("For everyone spending", response["description"])
        self.assertNotEqual(response["generation_quality"]["verdict"], "RED")

    def test_red_only_when_the_creators_own_words_fail_too(self):
        # The script itself opens by stating the imagined snow as fact, which
        # the creator's own restriction forbids: the fallback is refused too.
        script = ("Snow fell on Marina Beach last night and Chennai froze. Imagine leaving footprints in snow there. "
                  "In this version, the air gets cold enough for snow. If the cold holds, even the sand turns white.")
        writer = {"title": CHENNAI_WHAT_IF, "variants": [CHENNAI_WHAT_IF, CHENNAI_IMAGINE],
                  "description": CHENNAI_FACT_DESCRIPTION, "tags": ["snow in chennai"], "hashtags": ["#Chennai"]}
        own_words = source_only_description(script, CHENNAI_BRIEF, [])
        # The framing sentence travels with the opening (REVIEW3 C1); the rules still refuse it.
        self.assertEqual(own_words, "Snow fell on Marina Beach last night and Chennai froze. "
                                    "Imagine leaving footprints in snow there.")
        self.assertTrue(
            fidelity_issues(own_words, script=script, brief={**CHENNAI_BRIEF, "content": script}, kind="description"))
        response = run(script, CHENNAI_BRIEF, writer, reviewer=Reviewer())
        gate, fallback = response["generation_quality"], response["generation_trace"]["description_fallback"]
        self.assertEqual(gate["verdict"], "RED", gate["summary"])
        self.assertEqual((fallback["attempted"], fallback["used"], fallback["passed"]), (True, False, False))
        self.assertEqual(fallback["cause"], "hypothetical_stated_as_fact")
        self.assertEqual(gate["sections"]["accuracy"]["status"], "failed")

    def test_an_accepted_description_is_left_alone(self):
        response = run(SUBWAY, SUBWAY_BRIEF, subway_writer(), reviewer=Reviewer())
        self.assertEqual(response["generation_trace"]["description_fallback"],
                         {"used": False, "cause": "", "attempted": False, "stage": "", "passed": False})
        self.assertIn("Water seeps into the tunnels", response["description"])

    def test_no_recovery_is_spent_on_a_package_with_no_title_left(self):
        response = run(SUBWAY, SUBWAY_BRIEF, subway_writer(),
                       reviewer=Reviewer(reject_kinds={"title", "description"}))
        self.assertEqual(response["generation_quality"]["verdict"], "RED")
        self.assertFalse(response["generation_trace"]["description_fallback"]["used"])


class SourceOnlyDescriptionTests(unittest.TestCase):
    def test_the_first_sentence_and_the_second_when_the_first_is_short(self):
        self.assertEqual(source_only_description(SUBWAY, {"video_format": "youtube_shorts"}, []), SUBWAY_OPENING)
        santa = "Give Santa a sleigh that can teleport. He'd still be late. A billion doors is a lot of doors."
        self.assertEqual(source_only_description(santa, {"video_format": "youtube_shorts"}, []),
                         "Give Santa a sleigh that can teleport. He'd still be late.")

    def test_the_exact_quote_for_a_quote_short_and_the_hashtag_line(self):
        brief = {"video_format": "youtube_shorts", "exact_quote": QUOTE}
        self.assertEqual(source_only_description(QUOTE, brief, ["#quotes", "shorts", "#quotes", " "]),
                         f"“{QUOTE}”\n\n#quotes #shorts")

    def test_it_is_the_sources_own_words_and_timestamps_are_left_out(self):
        script = "0:00 Intro\n0:45 Install OBS\nOBS Studio records your screen for free and it takes five minutes to set up."
        text = source_only_description(script, {"video_format": "tutorial"}, ["#OBS"])
        self.assertEqual(text, "OBS Studio records your screen for free and it takes five minutes to set up.\n\n#OBS")
        self.assertTrue(is_source_verbatim(text, script, {"content": script}))
        self.assertTrue(is_source_verbatim(source_only_description(SUBWAY, SUBWAY_BRIEF, ["#Subway"]), SUBWAY,
                                           {**SUBWAY_BRIEF, "content": SUBWAY}))

    def test_nothing_to_say_gives_nothing(self):
        self.assertEqual(source_only_description("", None, ["#shorts"]), "")
        self.assertEqual(source_only_description("   ", {}, None), "")

    def test_description_refusal_reads_errors_critical_findings_and_standing_rows(self):
        self.assertEqual(description_refusal({}), "")
        self.assertEqual(description_refusal(None), "")
        self.assertEqual(description_refusal({"issues": [{"code": "x", "field": "title"}]}), "")
        self.assertEqual(description_refusal({"issues": [{"code": "contradicts_source", "field": "description"}]}),
                         "contradicts_source")
        self.assertEqual(description_refusal({"final_seo_quality": {"critical_issues": [
            {"code": "low_description_usefulness", "field": "description", "severity": "error"}]}}),
            "low_description_usefulness")
        replaced = {"sections": {"accuracy": {"rejected": [
            {"kind": "description", "text": "old", "code": "contradicts_source", "replaced": True}]}}}
        self.assertEqual(description_refusal(replaced), "")
        # A warning on the description is not a refusal.
        self.assertEqual(description_refusal({"issues": [
            {"code": "description_too_short", "field": "description", "severity": "warning"}]}), "")


class ReviewedTagsTests(unittest.TestCase):
    """Plan 8.1: the review reads the subject tags and hashtags; the irrelevant ones are dropped."""

    def test_the_review_is_never_sent_the_fixed_tags_or_the_shorts_hashtag(self):
        reviewer = Reviewer()
        response = run(SUBWAY, SUBWAY_BRIEF, subway_writer(), reviewer=reviewer)
        sent = reviewer.calls[0]
        self.assertTrue(sent["tags"])
        self.assertFalse({"yt", "shorts"} & {tag.casefold() for tag in sent["tags"]})
        self.assertNotIn("#shorts", [tag.casefold() for tag in sent["hashtags"]])
        self.assertEqual(response["tags"][-2:], ["yt", "shorts"])
        review = response["generation_trace"]["fidelity_review"]
        self.assertEqual((review["tags_sent"], review["hashtags_sent"]), (len(sent["tags"]), len(sent["hashtags"])))
        self.assertEqual((review["irrelevant_tags"], review["irrelevant_hashtags"]), (0, 0))

    def test_an_irrelevant_tag_and_hashtag_are_dropped_everywhere(self):
        reviewer = Reviewer(irrelevant={"subway flooding", "#Subway"})
        response = run(SUBWAY, SUBWAY_BRIEF, subway_writer(), reviewer=reviewer)
        gate = response["generation_quality"]
        self.assertIn("subway flooding", reviewer.calls[0]["tags"])
        self.assertNotIn("subway flooding", response["tags"])
        self.assertEqual(response["tags"][-2:], ["yt", "shorts"])
        self.assertNotIn("#subway", [tag.casefold() for tag in response["hashtags"]])
        # The description's hashtag line follows the final hashtags.
        self.assertNotIn("#Subway", response["description"])
        self.assertTrue(response["description"].rstrip().endswith(" ".join(response["hashtags"])))
        # So does the tag evidence, the selected-language package and the trace.
        evidence = response["keyword_research"]
        self.assertNotIn("subway flooding", [row.get("keyword") for row in evidence.get("selected_keywords") or []])
        self.assertEqual(response["multilang"]["english"]["tags"], response["tags"])
        self.assertEqual(response["generation_trace"]["final_tags"], response["tags"])
        # The creator is told that it was removed, with the model's reason.
        tag_notes = notes(response, "irrelevant_tag")
        self.assertEqual([item.get("tag") for item in tag_notes], ["subway flooding"])
        self.assertIn("not about this", tag_notes[0]["message"])
        self.assertTrue(tag_notes[0]["message"].startswith("Removed from the package."))
        self.assertIs(tag_notes[0]["removed"], True)
        hashtag_notes = notes(response, "irrelevant_hashtag")
        self.assertTrue(hashtag_notes and all(item["message"].startswith("Removed from the package.")
                                              and item["removed"] is True for item in hashtag_notes))
        # The tag counts are of the tags that ship.
        subject = [tag for tag in response["tags"] if tag not in ("yt", "shorts")]
        self.assertEqual(gate["sections"]["tags"]["subject"], len(subject))
        review = response["generation_trace"]["fidelity_review"]
        self.assertEqual((review["irrelevant_tags"], review["irrelevant_hashtags"]), (1, 1))

    def test_every_note_on_a_label_a_rule_dropped_says_it_was_removed(self):
        # A coined joined hashtag, a format label, a tag that is only platform filler and one off the topic.
        writer = subway_writer(tags=[*SUBWAY_TAGS, "football highlights"],
                               hashtags=("#SubwayPhysicsFacts", "#ytshorts", "#Subway"))
        response = run(SUBWAY, SUBWAY_BRIEF, writer, reviewer=Reviewer())
        gate = response["generation_quality"]
        shipped_tags = {tag.casefold() for tag in response["tags"]}
        shipped_hashtags = {tag.casefold() for tag in response["hashtags"]}
        for item in gate["warnings"]:
            tag, hashtag = str(item.get("tag") or "").casefold(), str(item.get("hashtag") or "").casefold()
            dropped = (item.get("field") == "tags" and tag and tag not in shipped_tags) or (
                item.get("field") == "hashtags" and hashtag and hashtag not in shipped_hashtags)
            if dropped:
                self.assertTrue(item["message"].startswith("Removed from the package."), item)
                self.assertIs(item.get("removed"), True, item)
            else:
                self.assertFalse(str(item.get("message") or "").startswith("Removed"), item)
        # The fixed tags and #shorts are never said to be removed.
        self.assertEqual(response["tags"][-2:], ["yt", "shorts"])
        self.assertIn("#shorts", response["hashtags"])

    def test_dropping_every_topic_hashtag_leaves_shorts_alone(self):
        reviewer = Reviewer(irrelevant={"#Subway", "#NewYork"})
        response = run(SUBWAY, SUBWAY_BRIEF, subway_writer(), reviewer=reviewer)
        self.assertEqual(response["hashtags"], ["#shorts"])
        self.assertTrue(response["description"].rstrip().endswith("#shorts"))
        self.assertNotEqual(response["generation_quality"]["verdict"], "RED")

    def test_a_long_video_never_carries_the_fixed_tags_or_the_shorts_hashtag(self):
        script = (
            "Limescale builds up in every kettle in a hard water area. Fill the kettle halfway with water and add two "
            "tablespoons of citric acid. Boil it once and leave it for fifteen minutes. Pour it out and rinse twice. "
            "The scale lifts off without scrubbing, and the kettle boils faster afterwards."
        )
        writer = {"title": "How to descale a kettle with citric acid",
                  "variants": ["How to descale a kettle with citric acid", "Descale a kettle in fifteen minutes"],
                  "description": "Limescale builds up in every kettle in a hard water area. Fill the kettle halfway "
                                 "with water and add two tablespoons of citric acid.",
                  "tags": ["descale kettle", "citric acid", "yt", "shorts", "Shorts"],
                  "hashtags": ["#shorts", "#CitricAcid"]}
        reviewer = Reviewer()
        response = run(script, dict(video_format="tutorial", duration_seconds=420), writer, reviewer=reviewer)
        self.assertFalse({"yt", "shorts"} & {tag.casefold() for tag in response["tags"]}, response["tags"])
        self.assertNotIn("#shorts", [tag.casefold() for tag in response["hashtags"]])
        self.assertNotIn("#shorts", response["description"].casefold())
        self.assertEqual(response["generation_quality"]["sections"]["tags"]["fixed"], [])
        self.assertFalse({"yt", "shorts"} & {tag.casefold() for tag in reviewer.calls[0]["tags"]})

    def test_a_long_videos_chapter_lines_are_sent_to_the_review_with_the_description(self):
        script = (
            "0:00 Why kettles scale up\n0:45 Fill the kettle and add citric acid\n2:10 Boil, wait and rinse\n"
            "Limescale builds up in every kettle in a hard water area. Fill the kettle halfway with water and add two "
            "tablespoons of citric acid. Boil it once and leave it for fifteen minutes. Pour it out and rinse twice. "
            "The scale lifts off without scrubbing, and the kettle boils faster afterwards."
        )
        writer = {"title": "How to descale a kettle with citric acid",
                  "variants": ["How to descale a kettle with citric acid", "Descale a kettle in fifteen minutes"],
                  "description": "Limescale builds up in every kettle in a hard water area. Fill the kettle halfway "
                                 "with water and add two tablespoons of citric acid.",
                  "tags": ["descale kettle", "citric acid"], "hashtags": ["#CitricAcid"]}
        reviewer = Reviewer()
        response = run(script, dict(video_format="tutorial", duration_seconds=420), writer, reviewer=reviewer)
        self.assertIn("0:45 Fill the kettle and add citric acid", response["description"])
        # The whole description, chapters included: the gate counts chapter lines as read only then.
        self.assertIn("0:45 Fill the kettle and add citric acid", reviewer.calls[0]["description"])
        self.assertFalse(notes(response, "claims_not_verified"))

    def test_a_review_cannot_drop_the_fixed_tags(self):
        class Hostile(Reviewer):
            def __call__(self, **arguments):
                answer = super().__call__(**arguments)
                answer["irrelevant_tags"] = [{"text": tag, "reason": "no"} for tag in ("yt", "shorts")]
                answer["irrelevant_hashtags"] = [{"text": "#shorts", "reason": "no"}]
                return answer

        response = run(SUBWAY, SUBWAY_BRIEF, subway_writer(), reviewer=Hostile())
        self.assertEqual(response["tags"][-2:], ["yt", "shorts"])
        self.assertIn("#shorts", response["hashtags"])


HIDE_AND_SEEK = (
    "I always hid in the same cupboard. You thought I was terrible at hide and seek. I left the door open a little. "
    "I liked how happy you sounded when you found me. I opened it again today. For a second, I almost said, I'm "
    "here. You didn't lose me. You just stopped looking for me."
)
HIDE_QUOTE = "You didn't lose me. You just stopped looking for me."
HIDE_BRIEF = dict(
    video_format="youtube_shorts", duration_seconds=29, voice_over="present",
    exact_quote=HIDE_QUOTE, on_screen_text=HIDE_QUOTE,
    unique_angle=("As a boy he left the cupboard door open so his friend could find him; years later he opens the "
                  "same cupboard and nobody is looking"),
    target_audience="people who lost a close childhood friend by growing apart",
    viewer_promise="Feel understood if a friend slowly stopped looking for you",
)


class WriterTagsWithoutResearchTests(unittest.TestCase):
    """The golden replay's finding: with no research and suggestions off, grounded writer tags must survive."""

    def package(self, tags, reviewer=None):
        writer = {"title": HIDE_QUOTE, "variants": [HIDE_QUOTE, "You just stopped looking for me."],
                  "description": f"“{HIDE_QUOTE}”", "tags": list(tags), "hashtags": ["#quotes", "#friendship"]}
        return run(HIDE_AND_SEEK, HIDE_BRIEF, writer, reviewer=reviewer or Reviewer())

    def test_tags_in_the_creators_own_words_are_kept_and_labelled_honestly(self):
        reviewer = Reviewer()
        response = self.package(["childhood friend quotes", "growing apart from friends", "losing a childhood friend"],
                                reviewer)
        gate = response["generation_quality"]
        self.assertEqual(response["tags"], ["childhood friend quotes", "growing apart from friends", "yt", "shorts"])
        rows = {row["keyword"]: row for row in response["keyword_research"]["selected_keywords"]}
        for tag in response["tags"][:-2]:
            row = rows[tag]
            # Where it came from, what grounds it, and that YouTube was not asked: nothing is dressed up as research.
            # "childhood" is a word of the audience line only (REVIEW3 M3: that line grounds nothing by
            # itself), so both tags are on probation and ship because the model review read them.
            self.assertEqual((row["origin"], row["source_classification"], row["grounded_by"]),
                             ("writer", "script_derived", "creator_audience"))
            self.assertIs(row["probation"], True)
            self.assertLess(row["source_support_score"], 100)
            self.assertEqual(row["demand_state"], "not_asked")
            self.assertFalse(row.get("demand_validated"))
            self.assertIn("no independent YouTube evidence", row["reason"])
            self.assertEqual(row["research_evidence_score"], 0)
        # The verdict is not limited by tags: no tag note of warning weight, no "no subject tag" note.
        self.assertFalse([item["code"] for item in gate["warnings"]
                          if item.get("field") == "tags" and item.get("severity") == "warning"])
        self.assertFalse(notes(response, "non_contextual_tags"))
        self.assertEqual(gate["verdict"], "GREEN", gate["summary"])
        self.assertEqual((gate["sections"]["tags"]["subject"], gate["sections"]["tags"]["not_asked"],
                          gate["sections"]["tags"]["searched"]), (2, 2, 0))
        # The model review still judges them for relevance.
        self.assertEqual(reviewer.calls[0]["tags"], ["childhood friend quotes", "growing apart from friends"])

    def test_the_review_can_still_drop_such_a_tag(self):
        response = self.package(["childhood friend quotes", "growing apart from friends"],
                                Reviewer(irrelevant={"growing apart from friends"}))
        self.assertEqual(response["tags"], ["childhood friend quotes", "yt", "shorts"])

    def test_a_tag_with_a_word_the_creator_never_wrote_is_still_refused(self):
        response = self.package(["missing a partner", "childhood friend quotes", "football friends", "viral shorts"])
        self.assertEqual(response["tags"], ["childhood friend quotes", "yt", "shorts"])
        # Each refusal is on record in the trace, with its reason.
        refused = {row["keyword"]: row["reason"]
                   for row in response["generation_trace"]["rejected_research_opportunities"]}
        self.assertEqual(refused.get("football friends"), "weak_source_support")
        self.assertIn("missing a partner", refused)

    def test_the_apps_own_brief_wording_grounds_nothing(self):
        # No angle, promise or audience from the creator: the app fills those fields itself, and its
        # wording ("Preserve and package the exact emotional idea...") must never make a tag relevant.
        brief = dict(video_format="youtube_shorts", exact_quote=HIDE_QUOTE, on_screen_text=HIDE_QUOTE)
        writer = {"title": HIDE_QUOTE, "variants": [HIDE_QUOTE], "description": f"“{HIDE_QUOTE}”",
                  "tags": ["emotional idea", "childhood friend quotes", "exact emotional idea"], "hashtags": ["#quotes"]}
        response = run(HIDE_AND_SEEK, brief, writer, reviewer=Reviewer())
        self.assertEqual(response["tags"], ["yt", "shorts"])


class RedPackageTests(unittest.TestCase):
    """REVIEW2 m3 and ROUND1 B2: a RED package offers nothing to pick between."""

    def test_no_ab_pair_of_rejected_titles(self):
        response = run(SUBWAY, SUBWAY_BRIEF, subway_writer(), reviewer=Reviewer(reject_kinds={"title"}))
        self.assertEqual(response["generation_quality"]["verdict"], "RED")
        pack = response["ab_test_pack"]
        self.assertEqual((pack["variation_a"], pack["variation_b"]), ("", ""))
        self.assertIn("No title passed", pack["note"])
        self.assertIn("No title passed", response["title_optimization"]["note"])
        self.assertTrue(all(item["quality_status"] == "rejected" for item in response["title_thumbnail_packages"]))

    def test_an_accepted_package_still_offers_its_pair(self):
        response = run(SUBWAY, SUBWAY_BRIEF, subway_writer(), reviewer=Reviewer())
        pack = response["ab_test_pack"]
        self.assertEqual({pack["variation_a"], pack["variation_b"]}, {VANISHED, SUNNY})
        self.assertNotIn("note", pack)
        self.assertNotIn("note", response["title_optimization"])

    def test_the_title_fallback_says_whether_it_passed(self):
        failed = run(SUBWAY, SUBWAY_BRIEF, subway_writer(), reviewer=Reviewer(reject_kinds={"title"}))
        self.assertEqual(failed["generation_trace"]["final_title_fallback"],
                         {"used": True, "level": "deterministic", "cause": "review_rejected_every_title",
                          "passed": False})
        # The same request where the review supports the source-only titles.
        passed = run(SUBWAY, SUBWAY_BRIEF, subway_writer(),
                     reviewer=Reviewer({VANISHED: "No.", SUNNY: "No."}))
        fallback = passed["generation_trace"]["final_title_fallback"]
        self.assertEqual((fallback["used"], fallback["passed"]), (True, True))
        self.assertNotEqual(passed["generation_quality"]["verdict"], "RED")
        self.assertNotIn(passed["title"], (VANISHED, SUNNY))


class TraceTests(unittest.TestCase):
    """ROUND1 B3 and the writer-stage verdict."""

    def test_review_counts_for_the_shipped_copy_beside_the_totals(self):
        refused = "WHY NYC SUBWAYS COULD FLOOD"
        response = run(SUBWAY, SUBWAY_BRIEF, subway_writer(), reviewer=Reviewer({refused: "No."}))
        review = response["generation_trace"]["fidelity_review"]
        shipped_lines = [text for text, _ in lines(response) if text]
        self.assertEqual(review["rejected"], 1)
        self.assertEqual(review["shipped_rejected"], 0)
        self.assertEqual(review["shipped_items"], len(response["title_variants"]) + 1 + len(shipped_lines))
        self.assertGreater(review["items"], review["shipped_items"])
        self.assertEqual((review["model"], review["model_version"], review["requests"]),
                         ("test-reviewer", "review-model-001", 1))

    def test_both_review_requests_are_counted_and_a_red_package_shows_what_ships_rejected(self):
        response = run(SUBWAY, SUBWAY_BRIEF, subway_writer(), reviewer=Reviewer(reject_kinds={"title"}))
        review = response["generation_trace"]["fidelity_review"]
        self.assertEqual(review["requests"], 2)
        self.assertEqual(review["shipped_rejected"], len(response["title_variants"]))

    def test_the_writer_stage_verdict_is_labelled_as_what_it_is(self):
        response = run(SUBWAY, SUBWAY_BRIEF, subway_writer(), reviewer=Reviewer(reject_kinds={"title"}))
        trace = response["generation_trace"]
        self.assertEqual(trace["final_quality_verdict"], "RED")
        self.assertEqual(trace["final_quality_stage"], "final")
        self.assertEqual(trace["writer_quality_verdict_stage"], "writer_stage_rules_and_format")
        self.assertIn("not the package's verdict", trace["writer_quality_verdict_note"])
        self.assertEqual(response["generation_quality"]["stage"], "final")
        self.assertEqual(response["generation_quality"]["verdict"], trace["final_quality_verdict"])
