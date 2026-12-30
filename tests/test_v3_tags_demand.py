"""Gate v3, tags: a tag is called searched only when YouTube's suggestions show it.

Run 95 (Santa) shipped "santa delivery math" (YouTube was asked and had no
suggestion) and "holiday physics" (never asked) beside the one tag viewers
are seen typing, all presented alike. Run 98 shipped five "new york ..."
variants, and "new york" counted as validated because a longer suggestion
started with it. These tests pin the rule that replaced that: what counts as
searched, what is dropped, what is only labelled, and that the owner's fixed
tags yt and shorts close every Short's list untouched.

No test reaches the network: suggestions are injected, or httpx.get is patched.
"""

import unittest
from unittest.mock import MagicMock, patch

import httpx

from win_engine.analysis.keyword_research import (
    DEMAND_FIXED,
    DEMAND_NOT_ASKED,
    DEMAND_NOT_FOUND,
    DEMAND_SEARCHED,
    FINAL_TAG_LOOKUP_LIMIT,
    FIXED_SHORT_TAGS,
    YOUTUBE_TAG_FIELD_LIMIT,
    _alternative_spelling,
    _diverse_tag_selection,
    _filler_variant,
    _head_family,
    _validated_demand_rank,
    build_keyword_research,
    confirm_final_tag_demand,
    select_final_tags,
    synchronize_tag_evidence,
    tag_field_report,
    youtube_tag_length,
)
from win_engine.ingestion.search_suggest import (
    MATCH_EXACT,
    MATCH_ONE_MORE_WORD,
    SearchSuggestClient,
    closest_suggestion,
    demand_rank,
    suggestion_index,
    suggestion_match,
)


class FakeSuggest:
    """YouTube search suggestions from a fixed table; an unknown query is answered with nothing."""

    def __init__(self, answers=None, *, status="ok", fail=()):
        self.answers = dict(answers or {})
        self.status = status
        self.fail = set(fail)
        self.asked: list[str] = []
        self.calls = 0
        self.locale = None

    def fetch(self, queries, *, language="english", region="global"):
        self.calls += 1
        self.locale = (language, region)
        queries = list(queries)
        if self.status != "ok":
            return {"status": self.status, "queries": [], "suggestions": {}, "failed_queries": []}
        self.asked.extend(queries)
        answered = {query: list(self.answers.get(query, [])) for query in queries if query not in self.fail}
        failed = [query for query in queries if query in self.fail]
        return {"status": "partial" if failed else "ok", "queries": queries, "suggestions": answered,
                "failed_queries": failed}


class Broken:
    def fetch(self, *args, **kwargs):
        raise RuntimeError("no network")


def _row(keyword, *, support=100, score=90, classification="long_tail", validated=False, **extra):
    """A candidate row as research records one."""

    return {
        "keyword": keyword, "sources": ["semantic"], "source": "semantic", "source_classification": "combined",
        "classification": classification, "content_relevance_score": 42, "visual_relevance_score": 0,
        "source_support_score": support, "source_support": "direct creator-source support",
        "research_evidence_score": 16, "query_alignment_score": 0, "intent_score": 18, "specificity_score": 12,
        "diversity_score": None, "keyword_relevance_score": score, "evidence_count": 2,
        "cluster": keyword, "intent": "topic", "reason": "test row", "selection_reason": "test row",
        **({"demand_validated": True, "demand_rank": 0, "search_demand": "youtube_search_suggestion"} if validated else {}),
        **extra,
    }


def _evidence(rows, suggestions=None, **extra):
    """Tag evidence as the selector leaves it: selected rows plus what the lookups returned."""

    evidence = {"candidates": [dict(row) for row in rows], "selected_keywords": [dict(row) for row in rows],
                "selected_tags": [row["keyword"] for row in rows], "rejected_candidates": []}
    if suggestions is not None:
        evidence["search_demand"] = {"status": "ok", "queries": list(suggestions), "suggestions": dict(suggestions)}
    evidence.update(extra)
    return evidence


def _confirm(tags, evidence, *, short=True, suggest=None, language="english", region="global", **kwargs):
    return confirm_final_tag_demand(tags, evidence, language=language, region=region, short_form=short,
                                    suggest=suggest, **kwargs)


def _rows(evidence):
    return {row["keyword"]: row for row in evidence["selected_keywords"]}


# ---------------------------------------------------------------------------------------------
# The Santa Short of run 95, as its research was saved.
# ---------------------------------------------------------------------------------------------
SANTA_SCRIPT = (
    "Give Santa a sleigh that can teleport. He'd still be late. Say he has thirty-one hours, and a billion doors "
    "to visit. That's about nine thousand deliveries every second. In the time it takes you to ring one doorbell, "
    "he's already through an entire neighbourhood. Now give him just one second at each door. Drop the gift. Move "
    "on. How long would that take? Almost thirty-two years. And that's with the sleigh parked."
)
SANTA_BRIEF = {"content": SANTA_SCRIPT, "video_format": "youtube_shorts", "language": "english",
               "viewer_promise": "See the simple maths that makes Santa impossible"}
SANTA_SUGGESTIONS = {
    "santa delivery math": [],
    "physics of santa": ["physics of santa claus", "physics of santa", "shantanu sir physics"],
    "christmas logistics": [],
}


def _santa_research():
    proof = {"relationship": "paraphrase", "source_scope": "content"}
    return {
        "candidates": [
            _row("holiday physics", support=85, score=100, classification="secondary_topic",
                 semantic_evidence={**proof, "concept": "holiday physics", "source_phrase": "Give Santa a sleigh that can teleport"}),
            _row("physics of santa", support=85, score=100, classification="search_intent", validated=True,
                 demand_rank=1,
                 semantic_evidence={**proof, "concept": "physics of santa", "source_phrase": "Almost thirty-two years"}),
            _row("santa delivery math", support=100, score=100, classification="core_topic",
                 semantic_evidence={**proof, "concept": "santa delivery math",
                                    "source_phrase": "about nine thousand deliveries every second"}),
            _row("christmas logistics", support=85, score=67, classification="secondary_topic",
                 source_classification="script_derived", evidence_count=0, research_evidence_score=0,
                 semantic_evidence={**proof, "concept": "christmas logistics", "source_phrase": "a billion doors to visit"}),
        ],
        "subject_terms": ["christmas", "math", "santa"],
        "primary_topic": "santa delivery math",
        "content_terms": ["billion", "christmas", "deliveries", "delivery", "door", "doors", "gift", "holiday",
                          "logistics", "math", "maths", "physics", "santa", "second", "sleigh", "teleport", "years"],
        "visual_terms": [],
        "search_demand": {"status": "ok", "queries": list(SANTA_SUGGESTIONS), "suggestions": dict(SANTA_SUGGESTIONS)},
    }


def _santa_selection():
    return select_final_tags(
        _santa_research(), generated_tags=["physics of santa", "holiday physics", "santa delivery math", "yt", "shorts"],
        title="Physics of Santa: why a teleporting sleigh still fails", script=SANTA_SCRIPT,
        creator_brief=SANTA_BRIEF, is_short=True,
    )


class SearchedRuleTests(unittest.TestCase):
    """search_suggest.suggestion_match is the one place that says what "searched" means."""

    def test_the_tag_itself_is_an_exact_match(self):
        self.assertEqual(suggestion_match("physics of santa", "physics of santa"), MATCH_EXACT)
        self.assertEqual(suggestion_match("Physics of  Santa!", "physics of santa"), MATCH_EXACT)

    def test_one_word_added_before_or_after_counts(self):
        self.assertEqual(suggestion_match("physics of santa", "physics of santa claus"), MATCH_ONE_MORE_WORD)
        self.assertEqual(suggestion_match("alone quotes", "sad alone quotes"), MATCH_ONE_MORE_WORD)

    def test_a_longer_suggestion_that_starts_with_the_tag_does_not_count(self):
        # The old rule: any suggestion starting with the tag validated it.
        for suggestion in ("new york subway flooding", "new york subway flooding today", "new york city flooding live"):
            with self.subTest(suggestion=suggestion):
                self.assertIsNone(suggestion_match("new york", suggestion))
        self.assertIsNone(suggestion_match("alone quotes", "alone quotes in english"))

    def test_a_word_added_in_the_middle_is_another_phrase(self):
        self.assertIsNone(suggestion_match("snow in chennai", "snow park in chennai"))
        self.assertIsNone(suggestion_match("power failure", "power grid failure"))

    def test_a_one_word_tag_needs_the_exact_suggestion(self):
        # Round 2 (REVIEW2): one added word doubles a one-word tag, and it is usually another
        # subject ("subway surfers" for "subway"), so only the exact suggestion counts.
        self.assertEqual(suggestion_match("santa", "Santa"), MATCH_EXACT)
        self.assertIsNone(suggestion_match("santa", "santa claus"))
        self.assertIsNone(suggestion_match("biryani", "chicken biryani"))
        self.assertIsNone(suggestion_match("santa", "santa claus songs"))
        self.assertIsNone(suggestion_match("santa", "santas"))

    def test_a_tag_longer_than_the_suggestion_is_not_searched(self):
        self.assertIsNone(suggestion_match("santa delivery math", "santa delivery"))

    def test_word_order_and_word_forms_are_not_blurred(self):
        self.assertIsNone(suggestion_match("santa physics", "physics santa"))
        self.assertIsNone(suggestion_match("city water pumps", "city water pump"))

    def test_latin_accents_and_capitals_are_ignored(self):
        self.assertEqual(suggestion_match("Pokémon cards", "pokemon cards"), MATCH_EXACT)
        self.assertEqual(suggestion_match("beyonce live", "Beyoncé live show"), MATCH_ONE_MORE_WORD)

    def test_other_scripts_are_compared_as_written(self):
        tamil = "செட்டிநாடு சிக்கன் பிரியாணி"
        self.assertEqual(suggestion_match(tamil, tamil), MATCH_EXACT)
        self.assertEqual(suggestion_match(tamil, f"{tamil} செய்முறை"), MATCH_ONE_MORE_WORD)
        # A vowel sign is a letter there, not an accent to fold away.
        self.assertIsNone(suggestion_match("பிரியாணி", "பிரியாண"))
        # Never matched to a Latin suggestion by sound.
        self.assertIsNone(suggestion_match(tamil, "chettinad chicken biryani"))
        self.assertEqual(suggestion_match("हिन्दी गाने", "हिन्दी गाने"), MATCH_EXACT)
        self.assertIsNone(suggestion_match("हिन्दी गाने", "हिन्द गान"))

    def test_empty_values_never_match(self):
        for keyword, suggestion in (("", "x"), ("x", ""), (None, None), ("!!", "!!")):
            with self.subTest(keyword=keyword):
                self.assertIsNone(suggestion_match(keyword, suggestion))

    def test_rank_follows_the_same_rule(self):
        index = suggestion_index({"suggestions": {
            "new york subway flooding": ["new york subway flooding", "new york subway flooding today",
                                         "new york city flooding", "new york city flooding today"],
        }})
        self.assertIsNone(demand_rank("new york", index))
        self.assertEqual(demand_rank("new york city", index), 3)  # "new york city flooding" is it plus one word
        self.assertEqual(demand_rank("new york subway flooding", index), 0)
        self.assertEqual(demand_rank("york subway flooding", index), 1)  # one word in front: its position + 1
        self.assertEqual(demand_rank("new york city flooding", index), 2)

    def test_the_exact_suggestion_wins_over_an_extended_one(self):
        index = suggestion_index({"suggestions": {"x": ["physics of santa claus", "physics of santa"]}})
        best = closest_suggestion("physics of santa", index)
        self.assertEqual((best["suggestion"], best["match"], best["rank"]), ("physics of santa", MATCH_EXACT, 1))
        self.assertEqual(demand_rank("physics of santa", index), 1)

    def test_the_selector_scores_by_the_same_rule(self):
        index = suggestion_index({"suggestions": {"q": ["new york subway flooding today", "new york subway flooding"]}})
        subjects = {"york", "subway"}
        self.assertIsNone(_validated_demand_rank("new york", index, subjects))
        self.assertEqual(_validated_demand_rank("new york subway", index, subjects), 2)  # one word short of the second
        self.assertEqual(_validated_demand_rank("new york subway flooding", index, subjects), 1)

    def test_new_york_city_is_one_word_from_a_three_word_suggestion_only(self):
        index = suggestion_index({"suggestions": {"q": ["new york city flooding"]}})
        self.assertEqual(demand_rank("new york city", index), 1)
        self.assertIsNone(demand_rank("new york", index))


class PrefixNoLongerValidatesTests(unittest.TestCase):
    SCRIPT = ("If every human vanished, New York's subway could start flooding on a perfectly sunny day. "
              "New York pumps pull out about thirteen million gallons on a typical day.")
    BRIEF = {"content": SCRIPT, "video_format": "youtube_shorts"}

    def _research(self, suggestions):
        return build_keyword_research(
            script=self.SCRIPT, semantic={"primary_topic": "new york subway flooding", "secondary_topics": ["new york"]},
            youtube_results=[], research_queries=[], entity_signals=[], creator_brief=self.BRIEF,
            search_demand={"status": "ok", "queries": list(suggestions), "suggestions": suggestions},
        )

    def test_research_does_not_validate_a_tag_by_a_longer_suggestion(self):
        research = self._research({"new york subway flooding": [
            "new york subway flooding", "new york subway flooding today", "new york subway flooding 2026"]})
        rows = {row["keyword"]: row for row in research["candidates"]}
        self.assertTrue(rows["new york subway flooding"]["demand_validated"])
        self.assertFalse(rows["new york"].get("demand_validated"))
        self.assertNotIn("new york", research["search_demand"]["validated_keywords"])

    def test_no_score_is_lifted_for_a_prefix(self):
        prefix_only = self._research({"new york subway flooding": ["new york subway flooding today"]})
        typed = self._research({"new york": ["new york"]})
        score = lambda research: next(row for row in research["candidates"] if row["keyword"] == "new york")["keyword_relevance_score"]
        self.assertLess(score(prefix_only), score(typed))

    def test_selection_labels_the_never_asked_tag_instead_of_calling_it_searched(self):
        research = self._research({"new york subway flooding": [
            "new york subway flooding", "new york subway flooding today"]})
        tags, evidence = select_final_tags(research, generated_tags=[], title="NYC subway", script=self.SCRIPT,
                                           creator_brief=self.BRIEF, is_short=True)
        rows = _rows(evidence)
        self.assertEqual(rows["new york subway flooding"]["demand_state"], DEMAND_SEARCHED)
        if "new york" in rows:
            self.assertEqual(rows["new york"]["demand_state"], DEMAND_NOT_ASKED)
            self.assertFalse(rows["new york"].get("demand_validated"))

    def test_a_row_validated_under_the_old_rule_loses_the_mark(self):
        # Saved evidence: "new york" marked validated because "new york subway flooding" starts with it.
        rows = [_row("new york subway flooding", validated=True), _row("new york", validated=True, demand_rank=1),
                _row("power grid failure", validated=True), _row("nyc subway water", validated=True)]
        suggestions = {"new york subway flooding": ["new york subway flooding", "new york subway flooding today"],
                       "power grid failure": ["power grid failure"], "nyc subway water": ["nyc subway water"]}
        fake = FakeSuggest({"new york": ["new york city tour 4k", "new york subway flooding today"]})
        tags, evidence = _confirm([row["keyword"] for row in rows], _evidence(rows, suggestions), suggest=fake)
        self.assertEqual(fake.asked, ["new york"])
        self.assertNotIn("new york", tags)  # asked now, nothing close, and three searched tags remain
        self.assertNotIn("new york", evidence["search_demand"]["validated_keywords"])
        long_tags, long_evidence = _confirm([row["keyword"] for row in rows], _evidence(rows, suggestions),
                                            suggest=FakeSuggest({"new york": ["new york city tour 4k"]}), short=False)
        self.assertIn("new york", long_tags)  # long-form: kept, but labelled
        row = _rows(long_evidence)["new york"]
        self.assertEqual(row["demand_state"], DEMAND_NOT_FOUND)
        self.assertFalse(row["demand_validated"])
        self.assertIsNone(row["demand_rank"])
        self.assertNotIn("search_demand", row)


class SantaFixtureTests(unittest.TestCase):
    def test_selection_says_what_is_known_about_each_tag(self):
        tags, evidence = _santa_selection()
        self.assertEqual(tags[-2:], ["yt", "shorts"])
        rows = _rows(evidence)
        self.assertEqual(rows["physics of santa"]["demand_state"], DEMAND_SEARCHED)
        self.assertEqual(rows["physics of santa"]["matched_suggestion"], "physics of santa")
        self.assertEqual(rows["holiday physics"]["demand_state"], DEMAND_NOT_ASKED)
        # Asked, nothing came back: only here because the Short would otherwise have two subject tags.
        self.assertEqual(rows["santa delivery math"]["demand_state"], DEMAND_NOT_FOUND)
        self.assertTrue(rows["santa delivery math"]["kept_without_search_evidence"])
        self.assertFalse(rows["santa delivery math"].get("demand_validated"))
        self.assertEqual(evidence["tag_demand_summary"], {"searched": 1, "not_found": 1, "not_asked": 1})
        # The weaker asked-and-empty phrase is refused with its real reason.
        rejected = {item["keyword"]: item["reason"] for item in evidence["rejected_candidates"]}
        self.assertEqual(rejected.get("christmas logistics"), "no_youtube_search_suggestion")
        self.assertNotIn("christmas logistics", tags)

    def test_the_never_asked_tag_is_looked_up_and_nothing_ships_as_if_searched(self):
        tags, evidence = _santa_selection()
        fake = FakeSuggest({"holiday physics": []})
        final, checked = _confirm(tags, evidence, suggest=fake)
        # Only the tag nobody had asked about is looked up: not the answered ones, never yt or shorts.
        self.assertEqual(fake.asked, ["holiday physics"])
        self.assertEqual(final[-2:], ["yt", "shorts"])
        rows = _rows(checked)
        # One searched tag: the two others stay so the Short has three, each still marked not found.
        self.assertEqual(final, ["physics of santa", "holiday physics", "santa delivery math", "yt", "shorts"])
        for tag in ("holiday physics", "santa delivery math"):
            with self.subTest(tag=tag):
                self.assertEqual(rows[tag]["demand_state"], DEMAND_NOT_FOUND)
                self.assertFalse(rows[tag].get("demand_validated"))
                self.assertNotIn("matched_suggestion", rows[tag])
        self.assertEqual(checked["tag_demand_summary"], {"searched": 1, "not_found": 2, "not_asked": 0})
        self.assertEqual(checked["tag_demand_check"]["kept_without_suggestion"], ["holiday physics", "santa delivery math"])
        self.assertEqual(checked["search_demand"]["validated_keywords"], ["physics of santa"])
        self.assertEqual(checked["search_demand"]["suggestions"]["holiday physics"], [])

    def test_with_three_searched_tags_both_unsupported_tags_are_dropped(self):
        tags, evidence = _santa_selection()
        extra = [_row("santa sleigh speed", validated=True), _row("christmas eve maths", validated=True)]
        evidence["candidates"] = [*evidence["candidates"], *extra]
        evidence["search_demand"]["suggestions"].update({
            "santa sleigh speed": ["santa sleigh speed"], "christmas eve maths": ["christmas eve maths puzzle"]})
        listed = ["physics of santa", "holiday physics", "santa delivery math", "santa sleigh speed",
                  "christmas eve maths", "yt", "shorts"]
        fake = FakeSuggest({"holiday physics": ["holiday physics experiments for kids at home"]})
        final, checked = _confirm(listed, synchronize_tag_evidence(evidence, listed), suggest=fake)
        self.assertEqual(final, ["physics of santa", "santa sleigh speed", "christmas eve maths", "yt", "shorts"])
        self.assertEqual(fake.asked, ["holiday physics"])
        self.assertEqual(checked["tag_demand_summary"], {"searched": 3, "not_found": 0, "not_asked": 0})
        reasons = {item["keyword"]: item["reason"] for item in checked["rejected_candidates"]}
        self.assertEqual(reasons["santa delivery math"], "no_youtube_search_suggestion")
        self.assertEqual(reasons["holiday physics"], "no_youtube_search_suggestion")
        self.assertEqual(checked["selected_tags"], final)

    def test_a_never_asked_tag_viewers_do_type_is_kept_as_searched(self):
        tags, evidence = _santa_selection()
        fake = FakeSuggest({"holiday physics": ["holiday physics", "holiday physics lesson"]})
        final, checked = _confirm(tags, evidence, suggest=fake)
        row = _rows(checked)["holiday physics"]
        self.assertEqual(row["demand_state"], DEMAND_SEARCHED)
        self.assertEqual((row["matched_suggestion"], row["demand_match"]), ("holiday physics", MATCH_EXACT))
        self.assertIn("holiday physics", final)
        self.assertEqual(checked["tag_demand_summary"], {"searched": 2, "not_found": 1, "not_asked": 0})

    def test_a_looked_up_tag_is_not_given_a_score_for_being_searched(self):
        tags, evidence = _santa_selection()
        before = _rows(evidence)["holiday physics"]["keyword_relevance_score"]
        _, checked = _confirm(tags, evidence, suggest=FakeSuggest({"holiday physics": ["holiday physics"]}))
        self.assertEqual(_rows(checked)["holiday physics"]["keyword_relevance_score"], before)


class FixedTagTests(unittest.TestCase):
    """yt and shorts: on every Short, last, never looked up, never dropped, never called evidence."""

    def test_they_close_every_short_list_whatever_arrives(self):
        cases = (
            [], None, ["yt", "shorts"], ["shorts", "yt"], ["YT", "#Shorts", "santa physics"],
            ["yt", "santa physics", "shorts", "yt"], ["santa physics"], ["shorts"],
        )
        for tags in cases:
            with self.subTest(tags=tags):
                final, evidence = _confirm(tags, {}, suggest=FakeSuggest())
                self.assertEqual(final[-2:], ["yt", "shorts"])
                self.assertEqual(final.count("yt"), 1)
                self.assertEqual(final.count("shorts"), 1)
                self.assertEqual(evidence["fixed_tags"], ["yt", "shorts"])

    def test_they_are_never_looked_up(self):
        fake = FakeSuggest()
        _confirm(["santa physics", "yt", "shorts"], {}, suggest=fake)
        self.assertEqual(fake.asked, ["santa physics"])

    def test_they_survive_when_every_subject_tag_is_dropped_or_missing(self):
        rows = [_row("a b"), _row("c d")]
        final, evidence = _confirm(["yt", "shorts"], _evidence(rows, {"a b": [], "c d": []}), suggest=FakeSuggest())
        self.assertEqual(final, ["yt", "shorts"])
        self.assertEqual(evidence["tag_demand_summary"], {"searched": 0, "not_found": 0, "not_asked": 0})

    def test_format_words_beside_them_are_not_subject_tags(self):
        rows = [_row("alpha beta", support=100)]
        fake = FakeSuggest({"alpha beta": []})
        final, evidence = _confirm(["alpha beta", "#yt #shorts", "yt shorts", "youtube shorts", "short", "viral video"],
                                   _evidence(rows), suggest=fake)
        self.assertEqual(final, ["alpha beta", "yt", "shorts"])
        self.assertEqual(fake.asked, ["alpha beta"])
        self.assertEqual({item["reason"] for item in evidence["tag_demand_check"]["dropped"]}, {"format_filler"})

    def test_research_that_lists_them_as_candidates_does_not_get_them_rejected(self):
        research = _santa_research()
        research["candidates"] = [*research["candidates"], _row("shorts", classification="generic"), _row("yt"),
                                  _row("Shorts"), _row("YT"), _row("#shorts"), _row(" yt ")]
        tags, evidence = select_final_tags(research, generated_tags=[], title="Santa", script=SANTA_SCRIPT,
                                           creator_brief=SANTA_BRIEF, is_short=True)
        self.assertEqual(tags[-2:], ["yt", "shorts"])
        self.assertEqual((tags.count("yt"), tags.count("shorts")), (1, 1))
        self.assertFalse({"yt", "shorts"} & {str(item["keyword"]).strip(" #").casefold()
                                              for item in evidence["rejected_candidates"]})
        self.assertEqual([row["classification"] for row in evidence["selected_keywords"]][-2:], ["platform_format"] * 2)

    def test_their_rows_say_owner_fixed_tag_and_claim_no_discovery(self):
        tags, evidence = _santa_selection()
        final, checked = _confirm(tags, evidence, suggest=FakeSuggest())
        for source in (evidence, checked):
            rows = _rows(source)
            for tag in FIXED_SHORT_TAGS:
                with self.subTest(tag=tag):
                    row = rows[tag]
                    self.assertEqual(row["classification"], "platform_format")
                    self.assertEqual(row["demand_state"], DEMAND_FIXED)
                    self.assertTrue(row["fixed"])
                    self.assertEqual(row["keyword_relevance_score"], 0)
                    text = " ".join(str(row[key]) for key in ("source_support", "reason", "selection_reason", "intent")).casefold()
                    self.assertIn("owner's fixed tag", text)
                    self.assertNotIn("discovery", text)
                    self.assertFalse(row.get("demand_validated"))
        self.assertEqual(checked["tag_demand_states"]["yt"], DEMAND_FIXED)
        self.assertEqual(checked["tag_demand_states"]["shorts"], DEMAND_FIXED)

    def test_the_writer_repeating_them_is_not_recorded_as_rejected(self):
        # Run 95: rejected_candidates listed ("yt", "generic") and ("shorts", "generic") beside a final list with both.
        tags, evidence = _santa_selection()
        rejected = {item["keyword"] for item in evidence["rejected_candidates"]}
        self.assertFalse(rejected & set(FIXED_SHORT_TAGS))
        self.assertEqual(evidence["fixed_tags"], ["yt", "shorts"])
        self.assertEqual(tags[-2:], ["yt", "shorts"])

    def test_saved_evidence_that_lists_them_as_rejected_is_corrected(self):
        saved = _evidence([_row("physics of santa")])
        saved["rejected_candidates"] = [{"keyword": "yt", "reason": "generic"}, {"keyword": "shorts", "reason": "generic"},
                                        {"keyword": "christmas logistics", "reason": "duplicate_or_low_diversity"}]
        synced = synchronize_tag_evidence(saved, ["physics of santa", "yt", "shorts"])
        self.assertEqual([item["keyword"] for item in synced["rejected_candidates"]], ["christmas logistics"])
        self.assertEqual(synced["fixed_tags"], ["yt", "shorts"])
        self.assertEqual([row["classification"] for row in synced["selected_keywords"]][-2:], ["platform_format"] * 2)

    def test_a_long_form_video_does_not_get_them(self):
        script = "In this video we talk about startup hiring. Hiring your first engineers at a startup is hard."
        tags, evidence = select_final_tags({}, generated_tags=["startup hiring", "shorts", "yt"], title="Hiring",
                                           script=script, creator_brief={"video_format": "tutorial"})
        self.assertEqual(tags, ["startup hiring"])
        self.assertEqual(evidence["fixed_tags"], [])
        # On long-form the writer's "shorts" is ordinary filler and is still refused.
        self.assertIn("shorts", {item["keyword"] for item in evidence["rejected_candidates"]})
        final, checked = _confirm(tags, evidence, short=False, suggest=FakeSuggest())
        self.assertEqual(final, ["startup hiring"])
        self.assertEqual(checked["fixed_tags"], [])

    def test_on_long_form_a_stray_fixed_word_is_never_looked_up_or_counted(self):
        fake = FakeSuggest({"startup hiring": ["startup hiring"]})
        final, evidence = _confirm(["startup hiring", "shorts"], _evidence([_row("startup hiring")]), short=False,
                                   suggest=fake)
        self.assertEqual(fake.asked, ["startup hiring"])
        self.assertEqual(final, ["startup hiring", "shorts"])  # the gate, not this check, refuses long-form filler
        self.assertEqual(evidence["tag_demand_summary"], {"searched": 1, "not_found": 0, "not_asked": 0})
        self.assertEqual(evidence["fixed_tags"], [])

    def test_a_none_lookup_limit_means_the_default(self):
        fake = FakeSuggest()
        _, evidence = _confirm(["santa physics"], {}, suggest=fake, max_lookups=None)
        self.assertEqual(evidence["tag_demand_check"]["lookup_limit"], FINAL_TAG_LOOKUP_LIMIT)
        self.assertEqual(fake.asked, ["santa physics"])
        blocked = FakeSuggest()
        final, evidence = _confirm(["santa physics"], {}, suggest=blocked, max_lookups=0)
        self.assertEqual(blocked.asked, [])
        self.assertEqual(final, ["santa physics", "yt", "shorts"])
        self.assertEqual(evidence["tag_demand_check"]["status"], "lookup_limit_spent")

    def test_they_are_counted_in_the_youtube_length_but_not_in_the_summary(self):
        final, evidence = _confirm(["santa physics"], {}, suggest=FakeSuggest({"santa physics": ["santa physics"]}))
        self.assertEqual(evidence["tag_field"]["youtube_length"], youtube_tag_length(["santa physics", "yt", "shorts"]))
        self.assertEqual(evidence["tag_demand_summary"], {"searched": 1, "not_found": 0, "not_asked": 0})


class SparseShortTests(unittest.TestCase):
    def test_fewer_than_three_subject_tags_keeps_the_best_by_source_support(self):
        rows = [_row("typed phrase", validated=True), _row("weak support", support=55, score=99),
                _row("full support", support=100, score=60), _row("good support", support=85, score=70)]
        suggestions = {"typed phrase": ["typed phrase"], "weak support": [], "full support": [], "good support": []}
        tags = [row["keyword"] for row in rows]
        fake = FakeSuggest()
        final, evidence = _confirm([*tags, "yt", "shorts"], _evidence(rows, suggestions), suggest=fake)
        self.assertEqual(fake.asked, [])  # every tag was already asked about
        # Three subject tags: the searched one and the two best supported, in their original order.
        self.assertEqual(final, ["typed phrase", "full support", "good support", "yt", "shorts"])
        states = evidence["tag_demand_states"]
        self.assertEqual(states["full support"], DEMAND_NOT_FOUND)
        self.assertEqual(states["good support"], DEMAND_NOT_FOUND)
        self.assertEqual(evidence["tag_demand_summary"], {"searched": 1, "not_found": 2, "not_asked": 0})
        self.assertEqual(evidence["tag_demand_check"]["kept_without_suggestion"], ["full support", "good support"])
        self.assertIn({"keyword": "weak support", "reason": "no_youtube_search_suggestion"},
                      evidence["tag_demand_check"]["dropped"])

    def test_nothing_is_added_to_reach_three(self):
        rows = [_row("typed phrase", validated=True), _row("nobody types")]
        final, evidence = _confirm(["typed phrase", "nobody types"],
                                   _evidence(rows, {"typed phrase": ["typed phrase"], "nobody types": []}),
                                   suggest=FakeSuggest())
        self.assertEqual(final, ["typed phrase", "nobody types", "yt", "shorts"])
        self.assertEqual(len(evidence["selected_keywords"]), 4)

    def test_three_honest_tags_and_the_fixed_two_is_a_complete_short(self):
        rows = [_row("first phrase"), _row("second phrase"), _row("third phrase")]
        suggestions = {row["keyword"]: [row["keyword"]] for row in rows}
        final, evidence = _confirm([row["keyword"] for row in rows], _evidence(rows, suggestions), suggest=FakeSuggest())
        self.assertEqual(final, ["first phrase", "second phrase", "third phrase", "yt", "shorts"])
        self.assertEqual(evidence["tag_demand_check"]["dropped"], [])

    def test_a_not_asked_tag_counts_toward_three_and_is_never_dropped(self):
        rows = [_row("typed phrase", validated=True), _row("lookup failed"), _row("also failed"), _row("nobody types")]
        suggestions = {"typed phrase": ["typed phrase"], "nobody types": []}
        fake = FakeSuggest(fail=("lookup failed", "also failed"))
        final, evidence = _confirm([row["keyword"] for row in rows], _evidence(rows, suggestions), suggest=fake)
        self.assertEqual(final, ["typed phrase", "lookup failed", "also failed", "yt", "shorts"])
        self.assertEqual(evidence["tag_demand_states"]["lookup failed"], DEMAND_NOT_ASKED)
        self.assertEqual(evidence["tag_demand_summary"], {"searched": 1, "not_found": 0, "not_asked": 2})
        self.assertEqual(evidence["tag_demand_check"]["failed"], ["lookup failed", "also failed"])


class LookupUnavailableTests(unittest.TestCase):
    TAGS = ["physics of santa", "holiday physics", "santa sleigh speed", "christmas eve maths"]

    def _all_not_asked(self, final, evidence):
        self.assertEqual(final, [*self.TAGS, "yt", "shorts"])
        self.assertEqual(evidence["tag_demand_summary"], {"searched": 0, "not_found": 0, "not_asked": 4})
        for tag in self.TAGS:
            self.assertEqual(_rows(evidence)[tag]["demand_state"], DEMAND_NOT_ASKED)
        self.assertEqual(evidence["tag_demand_check"]["dropped"], [])

    def test_suggestions_turned_off_marks_everything_not_asked_and_drops_nothing(self):
        # tests/conftest.py turns WIN_ENGINE_SEARCH_SUGGEST_ENABLED off: this is the configured client.
        rows = [_row(tag) for tag in self.TAGS]
        with patch("win_engine.ingestion.search_suggest.httpx.get") as get:
            final, evidence = _confirm(self.TAGS, _evidence(rows), suggest=None)
        get.assert_not_called()
        self._all_not_asked(final, evidence)
        self.assertEqual(evidence["tag_demand_check"]["status"], "disabled")
        self.assertEqual(evidence["tag_demand_check"]["lookups_used"], 0)

    def test_a_disabled_injected_client_is_the_same(self):
        rows = [_row(tag) for tag in self.TAGS]
        final, evidence = _confirm(self.TAGS, _evidence(rows), suggest=FakeSuggest(status="disabled"))
        self._all_not_asked(final, evidence)

    def test_a_client_that_raises_costs_nothing(self):
        rows = [_row(tag) for tag in self.TAGS]
        final, evidence = _confirm(self.TAGS, _evidence(rows), suggest=Broken())
        self._all_not_asked(final, evidence)
        self.assertEqual(evidence["tag_demand_check"]["status"], "unavailable")

    def test_a_network_failure_is_not_read_as_nobody_types_it(self):
        rows = [_row(tag) for tag in self.TAGS]
        client = SearchSuggestClient(enabled=True, timeout_seconds=1, max_queries=8)
        with patch("win_engine.ingestion.search_suggest.httpx.get", side_effect=httpx.ConnectError("offline")) as get:
            final, evidence = _confirm(self.TAGS, _evidence(rows), suggest=client)
        self.assertEqual(get.call_count, 4)
        self._all_not_asked(final, evidence)

    def test_the_real_client_parses_an_answer(self):
        rows = [_row("physics of santa"), _row("santa delivery math")]

        def answer(url, params=None, timeout=None):
            typed = {"physics of santa": '["physics of santa",["Physics of Santa Claus","physics of santa"]]',
                     "santa delivery math": '["santa delivery math",[]]'}[params["q"]]
            return MagicMock(status_code=200, content=typed.encode("utf-8"))

        client = SearchSuggestClient(enabled=True, timeout_seconds=1, max_queries=8)
        with patch("win_engine.ingestion.search_suggest.httpx.get", side_effect=answer) as get:
            final, evidence = _confirm(["physics of santa", "santa delivery math"], _evidence(rows),
                                       suggest=client, short=False)
        self.assertEqual(get.call_count, 2)
        self.assertEqual(evidence["tag_demand_states"],
                         {"physics of santa": DEMAND_SEARCHED, "santa delivery math": DEMAND_NOT_FOUND})
        self.assertEqual(final, ["physics of santa", "santa delivery math"])  # long-form: kept and labelled

    def test_a_callable_can_stand_in_for_the_client(self):
        asked = []

        def suggest(queries, *, language, region):
            asked.extend(queries)
            return {"status": "ok", "suggestions": {query: [query] for query in queries}}

        final, evidence = _confirm(["santa physics"], _evidence([_row("santa physics")]), suggest=suggest)
        self.assertEqual(asked, ["santa physics"])
        self.assertEqual(evidence["tag_demand_states"]["santa physics"], DEMAND_SEARCHED)

    def test_a_typographic_apostrophe_is_an_apostrophe(self):
        rows = [_row("first phrase"), _row("second phrase"), _row("third phrase")]
        suggestions = {row["keyword"]: [row["keyword"]] for row in rows}
        fake = FakeSuggest({"valentine's day gift": ["valentine's day gift", "valentine's day gift ideas"]})
        final, evidence = _confirm(["valentine’s day gift", "valentine's day gift", "first phrase", "second phrase",
                                    "third phrase"], _evidence(rows, suggestions), suggest=fake)
        self.assertEqual(final, ["valentine's day gift", "first phrase", "second phrase", "third phrase", "yt", "shorts"])
        self.assertEqual(fake.asked, ["valentine's day gift"])
        self.assertEqual(evidence["tag_demand_states"]["valentine's day gift"], DEMAND_SEARCHED)
        long_final, _ = _confirm(["don't stop", "don’t stop"], {}, suggest=FakeSuggest(), short=False)
        self.assertEqual(long_final, ["don't stop"])

    def test_tags_that_fail_while_being_read_never_raise(self):
        def broken():
            yield "alpha beta"
            raise RuntimeError("stream closed")

        class NoIter:
            def __iter__(self):
                raise ValueError("no")

        class NoBool:
            def __bool__(self):
                raise ValueError("no")

        final, _ = _confirm(broken(), {}, suggest=FakeSuggest({"alpha beta": ["alpha beta"]}))
        self.assertEqual(final, ["alpha beta", "yt", "shorts"])
        self.assertEqual(_confirm(NoIter(), {}, suggest=FakeSuggest())[0], ["yt", "shorts"])
        final, evidence = confirm_final_tag_demand(["alpha beta"], {}, language=None, region=None, short_form=NoBool(),
                                                   suggest=FakeSuggest())
        self.assertEqual(final, ["alpha beta"])
        self.assertIsInstance(evidence, dict)

    def test_a_typographic_apostrophe_is_asked_once_and_answered(self):
        tags, evidence = ["valentine’s day gift"], {}
        fake = FakeSuggest()
        fake.answers = None

        def fetch(queries, *, language="english", region="global"):
            fake.asked.extend(queries)
            return {"status": "ok", "suggestions": {query: [query] for query in queries}, "failed_queries": []}

        for _ in range(3):
            tags, evidence = _confirm(tags, evidence, suggest=fetch, short=False)
        self.assertEqual(len(fake.asked), 1)
        self.assertEqual(evidence["tag_demand_check"]["lookups_used"], 1)
        self.assertEqual(list(evidence["tag_demand_states"].values()), [DEMAND_SEARCHED])

    def test_the_list_comes_back_in_the_modules_normal_form(self):
        rows = [_row("nyc subway")]
        final, evidence = _confirm(["NYC  Subway", "#Power Grid"], _evidence(rows), short=False,
                                   suggest=FakeSuggest({"nyc subway": ["nyc subway"]}))
        self.assertEqual(final, ["nyc subway", "power grid"])
        self.assertEqual(list(evidence["tag_demand_states"]), final)
        self.assertEqual(_rows(evidence)["nyc subway"]["demand_state"], DEMAND_SEARCHED)

    def test_a_generator_of_tags_is_read_once(self):
        final, _ = _confirm((tag for tag in ["alpha beta", "gamma delta"]), {"tag_demand_check": {"lookups_used": "abc"}},
                            suggest=FakeSuggest({"alpha beta": ["alpha beta"], "gamma delta": ["gamma delta"]}))
        self.assertEqual(final, ["alpha beta", "gamma delta", "yt", "shorts"])

    def test_what_is_not_text_is_not_a_tag(self):
        final, _ = _confirm([2.5, ["a", "b"], {"k": "v"}, b"xy", ("t", "u"), None, "real tag"], {}, short=False,
                            suggest=FakeSuggest(status="disabled"))
        self.assertEqual(final, ["real tag"])
        self.assertEqual(_confirm("one tag", {}, short=False, suggest=FakeSuggest(status="disabled"))[0], ["one tag"])
        self.assertEqual(_confirm({"a tag": 1}, {}, suggest=FakeSuggest())[0], ["yt", "shorts"])

    def test_hand_written_scores_do_not_break_the_check(self):
        rows = [_row("typed phrase"), _row("first unsupported", support="high", score=None),
                _row("second unsupported", support=[], score="n/a"), _row("third unsupported", support=float("nan"))]
        suggestions = {"typed phrase": ["typed phrase"], "first unsupported": [], "second unsupported": [],
                       "third unsupported": []}
        final, evidence = _confirm([row["keyword"] for row in rows], _evidence(rows, suggestions), suggest=FakeSuggest())
        self.assertEqual(len(final), 5)
        self.assertEqual(evidence["tag_demand_check"]["status"], "not_needed")

    def test_a_check_that_fails_cannot_keep_asking(self):
        tags = ["alpha beta", "gamma delta"]
        fake = FakeSuggest({"alpha beta": ["alpha beta"]})
        with patch("win_engine.analysis.keyword_research._without_near_duplicates", side_effect=RuntimeError("boom")):
            final, evidence = _confirm(tags, {}, suggest=fake)
            self.assertEqual(final, [*tags, "yt", "shorts"])
            self.assertEqual(evidence["tag_demand_check"]["status"], "check_failed")
            for _ in range(4):
                final, evidence = _confirm(final, evidence, suggest=fake)
        self.assertEqual(len(fake.asked), 2)  # asked once, before the failure; never again
        self.assertEqual(final, [*tags, "yt", "shorts"])
        self.assertEqual([row["keyword"] for row in evidence["selected_keywords"]], ["yt", "shorts"])

    def test_only_failed_lookups_leave_no_search_record_behind(self):
        final, evidence = _confirm(["alpha beta"], {}, suggest=FakeSuggest(fail=("alpha beta",)))
        self.assertNotIn("search_demand", evidence)
        self.assertEqual(evidence["tag_demand_states"]["alpha beta"], DEMAND_NOT_ASKED)
        self.assertEqual(evidence["tag_demand_check"]["failed"], ["alpha beta"])

    def test_malformed_suggestions_on_record_do_not_break_synchronising(self):
        for demand in ({"suggestions": {"a": [["x"]], "b": None, 3: ["y"], "c": "text"}}, {"suggestions": ["x"]}, "x", None):
            with self.subTest(demand=demand):
                synced = synchronize_tag_evidence({"selected_keywords": [_row("alpha beta")], "search_demand": demand},
                                                  ["alpha beta", "yt", "shorts"])
                self.assertEqual(synced["selected_tags"], ["alpha beta", "yt", "shorts"])

    def test_bad_input_never_raises(self):
        for tags, evidence in ((None, None), (["a b"], "not evidence"), ([None, 7, "", "  "], {"candidates": "x"}),
                               (["a b"], {"search_demand": {"suggestions": ["not", "a", "dict"]}}),
                               (["a b"], {"selected_keywords": [None, "x", {"keyword": None}]})):
            with self.subTest(tags=tags, evidence=evidence):
                final, result = _confirm(tags, evidence, suggest=FakeSuggest())
                self.assertEqual(final[-2:], ["yt", "shorts"])
                self.assertIsInstance(result, dict)

    def test_a_malformed_answer_is_treated_as_no_answer(self):
        for answer in (None, "ok", {"status": "ok", "suggestions": None}, {"suggestions": {"santa physics": "santa physics"}}):
            with self.subTest(answer=answer):
                final, evidence = _confirm(["santa physics"], _evidence([_row("santa physics")]),
                                           suggest=lambda queries, **_: answer)
                self.assertEqual(final, ["santa physics", "yt", "shorts"])
                self.assertEqual(evidence["tag_demand_states"]["santa physics"], DEMAND_NOT_ASKED)


class LookupBudgetTests(unittest.TestCase):
    def test_a_caller_cannot_raise_the_limit(self):
        tags = [f"topic{number} phrase{number}" for number in range(20)]
        fake = FakeSuggest({tag: [tag] for tag in tags})
        _, evidence = _confirm(tags, {}, suggest=fake, short=False, max_lookups=50)
        self.assertEqual(len(fake.asked), 8)
        self.assertEqual(evidence["tag_demand_check"]["lookup_limit"], 8)
        for odd in ("many", float("nan"), -3, [8]):
            with self.subTest(odd=odd):
                asked = FakeSuggest()
                _confirm(tags, {}, suggest=asked, short=False, max_lookups=odd)
                self.assertLessEqual(len(asked.asked), 8)

    def test_at_most_eight_lookups_for_one_package(self):
        self.assertEqual(FINAL_TAG_LOOKUP_LIMIT, 8)
        tags = [f"topic{number} phrase{number}" for number in range(11)]
        rows = [_row(tag) for tag in tags]
        fake = FakeSuggest({tag: [tag] for tag in tags})
        final, evidence = _confirm(tags, _evidence(rows), suggest=fake, short=False)
        self.assertEqual(len(fake.asked), 8)
        self.assertEqual(fake.calls, 1)
        self.assertEqual(evidence["tag_demand_summary"], {"searched": 8, "not_found": 0, "not_asked": 3})
        self.assertEqual(final, tags)  # the three nobody could ask about stay
        self.assertEqual(evidence["tag_demand_check"]["lookups_used"], 8)
        # A second call for the same package has nothing left to spend.
        again = FakeSuggest({tag: [tag] for tag in tags})
        final_again, evidence_again = _confirm(final, evidence, suggest=again, short=False)
        self.assertEqual(again.asked, [])
        self.assertEqual(final_again, final)
        self.assertEqual(evidence_again["tag_demand_check"]["status"], "lookup_limit_spent")
        self.assertEqual(evidence_again["tag_demand_summary"], evidence["tag_demand_summary"])

    def test_a_failed_lookup_is_retried_only_inside_the_limit(self):
        rows = [_row("first phrase"), _row("second phrase")]
        first = FakeSuggest({"first phrase": ["first phrase"]}, fail=("second phrase",))
        final, evidence = _confirm(["first phrase", "second phrase"], _evidence(rows), suggest=first, max_lookups=3)
        self.assertEqual(evidence["tag_demand_check"]["lookups_used"], 2)
        second = FakeSuggest({"second phrase": ["second phrase"]})
        final, evidence = _confirm(final, evidence, suggest=second, max_lookups=3)
        self.assertEqual(second.asked, ["second phrase"])
        self.assertEqual(evidence["tag_demand_check"]["lookups_used"], 3)
        self.assertEqual(evidence["tag_demand_summary"], {"searched": 2, "not_found": 0, "not_asked": 0})

    def test_the_configured_cap_cannot_be_raised(self):
        from win_engine.ingestion.search_suggest import configured_client

        self.assertFalse(configured_client().enabled)  # off in tests
        client = SearchSuggestClient(enabled=True, timeout_seconds=1, max_queries=2)
        with patch("win_engine.ingestion.search_suggest.httpx.get") as get:
            get.return_value = MagicMock(status_code=200, content=b'["x",[]]')
            final, evidence = _confirm(["one tag", "two tag", "three tag"],
                                       _evidence([_row("one tag"), _row("two tag"), _row("three tag")]),
                                       suggest=client, short=False)
        self.assertEqual(get.call_count, 2)  # the client's own cap still holds
        self.assertEqual(evidence["tag_demand_summary"], {"searched": 0, "not_found": 2, "not_asked": 1})
        self.assertEqual(evidence["tag_demand_check"]["lookups_used"], 2)

    def test_language_and_region_reach_the_lookup(self):
        fake = FakeSuggest()
        _confirm(["kadhal kavithai"], {}, suggest=fake, language="tanglish", region="india")
        self.assertEqual(fake.locale, ("tanglish", "india"))


class IdempotenceTests(unittest.TestCase):
    def test_a_second_call_changes_nothing_and_asks_nothing(self):
        for short in (True, False):
            with self.subTest(short=short):
                tags, evidence = _santa_selection()
                extra = [_row("santa sleigh speed"), _row("christmas eve maths")]
                evidence["candidates"] = [*evidence["candidates"], *extra]
                listed = [*tags[:-2], "santa sleigh speed", "christmas eve maths", "yt", "shorts"]
                answers = {"holiday physics": [], "santa sleigh speed": ["santa sleigh speed"],
                           "christmas eve maths": ["christmas eve maths", "christmas eve maths quiz"]}
                first = FakeSuggest(answers)
                final, checked = _confirm(listed, synchronize_tag_evidence(evidence, listed), suggest=first, short=short)
                second = FakeSuggest(answers)
                again, rechecked = _confirm(final, checked, suggest=second, short=short)
                self.assertEqual(second.asked, [])
                self.assertEqual(again, final)
                for key in ("selected_tags", "tag_demand_summary", "tag_demand_states", "fixed_tags", "tag_field",
                            "rejected_candidates", "search_demand", "tag_provenance", "selected_keywords"):
                    self.assertEqual(rechecked[key], checked[key], key)
                self.assertEqual(rechecked["tag_demand_check"]["lookups_used"], checked["tag_demand_check"]["lookups_used"])
                self.assertEqual(rechecked["tag_demand_check"]["dropped"], checked["tag_demand_check"]["dropped"])

    def test_the_input_evidence_is_not_changed(self):
        tags, evidence = _santa_selection()
        import copy

        before = copy.deepcopy(evidence)
        _confirm(tags, evidence, suggest=FakeSuggest({"holiday physics": ["holiday physics"]}))
        self.assertEqual(evidence, before)

    def test_validation_written_by_the_check_survives_a_later_resynchronisation(self):
        # The candidate row replaces the selected row when the evidence is synchronised again.
        evidence = _evidence([_row("santa sleigh speed")], subject_terms=["santa"])
        final, checked = _confirm(["santa sleigh speed"], evidence,
                                  suggest=FakeSuggest({"santa sleigh speed": ["santa sleigh speed"]}))
        self.assertTrue(_rows(checked)["santa sleigh speed"]["demand_validated"])
        synced = synchronize_tag_evidence(checked, final)
        row = _rows(synced)["santa sleigh speed"]
        self.assertEqual((row["demand_state"], row["demand_validated"], row["demand_rank"]), (DEMAND_SEARCHED, True, 0))
        self.assertEqual(synced["search_demand"]["validated_keywords"], ["santa sleigh speed"])

    def test_the_floor_flag_survives_a_resynchronisation(self):
        tags, evidence = _santa_selection()
        synced = synchronize_tag_evidence(evidence, tags)
        self.assertTrue(_rows(synced)["santa delivery math"]["kept_without_search_evidence"])

    def test_answers_are_remembered_when_another_step_replaces_the_suggestions(self):
        # The AI Shorts tag step keeps only its own suggestions in the evidence.
        rows = [_row("first phrase"), _row("second phrase"), _row("third phrase"), _row("fourth phrase")]
        answers = {"first phrase": ["first phrase"], "second phrase": [], "third phrase": ["third phrase"],
                   "fourth phrase": ["fourth phrase"]}
        tags = [row["keyword"] for row in rows]
        final, checked = _confirm(tags, _evidence(rows), suggest=FakeSuggest(answers), short=False)
        checked["search_demand"] = {"status": "ok", "queries": [], "suggestions": {}}
        again = FakeSuggest(answers)
        final_again, rechecked = _confirm(final, checked, suggest=again, short=False)
        self.assertEqual(again.asked, [])
        self.assertEqual(rechecked["tag_demand_states"], checked["tag_demand_states"])
        self.assertEqual(rechecked["tag_demand_states"]["second phrase"], DEMAND_NOT_FOUND)
        # And on a Short the remembered "not found" tag is still dropped.
        short_final, _ = _confirm(final, checked, suggest=FakeSuggest(status="disabled"))
        self.assertEqual(short_final, ["first phrase", "third phrase", "fourth phrase", "yt", "shorts"])

    def test_the_states_survive_a_later_resynchronisation(self):
        # The final gate may drop a tag afterwards; the integrator then re-syncs the evidence.
        tags, evidence = _santa_selection()
        final, checked = _confirm(tags, evidence, suggest=FakeSuggest({"holiday physics": ["holiday physics"]}))
        left = [tag for tag in final if tag != "santa delivery math"]
        synced = synchronize_tag_evidence(checked, left)
        self.assertEqual(synced["selected_tags"], left)
        self.assertEqual(_rows(synced)["holiday physics"]["demand_state"], DEMAND_SEARCHED)
        self.assertEqual(synced["tag_demand_summary"], {"searched": 2, "not_found": 0, "not_asked": 0})
        self.assertEqual(synced["fixed_tags"], ["yt", "shorts"])
        self.assertEqual(synced["tag_demand_states"], {"physics of santa": DEMAND_SEARCHED,
                                                       "holiday physics": DEMAND_SEARCHED,
                                                       "yt": DEMAND_FIXED, "shorts": DEMAND_FIXED})
        self.assertEqual(synced["tag_field"]["youtube_length"], youtube_tag_length(left))


class NearDuplicateTests(unittest.TestCase):
    NEW_YORK = ["new york", "new york city", "new york city flooding", "new york subway flooding",
                "new york subway water", "power grid failure", "city water pump"]

    def _evidence(self):
        rows = [
            _row("new york", classification="entity", validated=True, demand_rank=1),
            _row("new york city", validated=True),
            _row("new york city flooding", validated=True, demand_rank=4),
            _row("new york subway flooding", classification="core_topic", validated=True),
            _row("new york subway water", validated=True),
            _row("power grid failure", classification="secondary_topic", validated=True),
            _row("city water pump", validated=True),
        ]
        suggestions = {tag: [tag, f"{tag} today"] for tag in self.NEW_YORK if tag != "new york"}
        return rows, suggestions

    def test_five_variants_of_one_head_phrase_become_two_on_a_short(self):
        rows, suggestions = self._evidence()
        final, evidence = _confirm([*self.NEW_YORK, "yt", "shorts"], _evidence(rows, suggestions), suggest=FakeSuggest())
        family = [tag for tag in final if tag.startswith("new york")]
        self.assertEqual(len(family), 2, final)
        # The main topic and an exact suggestion stay; the bare prefix goes.
        self.assertIn("new york subway flooding", family)
        self.assertNotIn("new york", family)
        self.assertEqual(final[-2:], ["yt", "shorts"])
        self.assertEqual([tag for tag in final if not tag.startswith("new york")],
                         ["power grid failure", "city water pump", "yt", "shorts"])
        reasons = {item["keyword"]: item["reason"] for item in evidence["tag_demand_check"]["dropped"]}
        self.assertEqual(set(reasons.values()), {"same_head_phrase_as_two_tags"})
        self.assertEqual(len(reasons), 3)

    def test_the_selector_applies_the_same_limit_even_to_validated_variants(self):
        rows, suggestions = self._evidence()
        script = ("If every human vanished, New York City's subway could start flooding on a sunny day. New York "
                  "pumps remove water every day. When the power grid fails, the subway water collects. A city "
                  "water pump keeps it dry. Flooding follows the grid failure.")
        research = {"candidates": rows, "subject_terms": ["york", "subway", "flooding"],
                    "primary_topic": "new york subway flooding",
                    "search_demand": {"status": "ok", "queries": list(suggestions), "suggestions": suggestions}}
        tags, evidence = select_final_tags(research, generated_tags=[], title="Could the subway flood?", script=script,
                                           creator_brief={"content": script, "video_format": "youtube_shorts"},
                                           is_short=True)
        self.assertEqual(len([tag for tag in tags if tag.startswith("new york")]), 2, tags)
        self.assertIn("new york subway flooding", tags)
        self.assertEqual(tags[-2:], ["yt", "shorts"])
        reasons = {item["keyword"]: item["reason"] for item in evidence["rejected_candidates"]}
        self.assertEqual(reasons.get("new york"), "same_head_phrase_as_two_tags")

    def test_long_form_variants_are_different_searches_and_stay(self):
        rows, suggestions = self._evidence()
        final, _ = _confirm(self.NEW_YORK, _evidence(rows, suggestions), suggest=FakeSuggest({"new york": ["new york"]}),
                            short=False)
        self.assertEqual(final, self.NEW_YORK)

    def test_a_tag_that_only_adds_filler_to_another_is_the_same_tag(self):
        for left, right in (
            ("city water pump", "city water pumps"), ("betrayal quotes", "sad betrayal quotes"),
            ("physics of santa", "santa physics"), ("breakup quotes", "break up quotes"),
            ("chicken biryani", "chicken biryani recipe"), ("subway flooding", "subway flooding today"),
            ("self-love quotes", "self love quote"), ("tamil story", "tamil stories"), ("hero", "heroes"),
            ("movie", "movies"), ("bus", "buses"), ("city", "cities"), ("pokémon go", "pokemon go"),
            ("home exercise", "home exercises"), ("horse riding", "horses riding"), ("online course", "online courses"),
            ("valentine's day", "valentines day"), ("mother’s day gift", "mothers day gift"),
            ("don’t stop", "don't stop"),
            ("हिन्दी गाने", "हिन्दी गाने video"), ("செட்டிநாடு பிரியாணி", "செட்டிநாடு பிரியாணி recipe"),
        ):
            with self.subTest(left=left):
                self.assertTrue(_filler_variant(left, right))

    def test_different_searches_are_not_called_copies(self):
        for left, right in (
            ("new york", "new york city"), ("alone quotes", "feeling alone quotes"), ("home workout", "workout"),
            ("new year quotes", "year quotes"), ("power grid failure", "power failure"),
            # A year can be the whole difference, and an adjective half a name.
            ("world cup 2022", "world cup 2026"), ("world cup", "world cup 2026"), ("1984 book", "book"),
            ("top gun", "gun"), ("deep sea", "sea"), ("viral fever", "fever"), ("personal finance", "finance"),
            ("live aid", "aid"), ("best friend", "friend"),
            # A format word beside a single naming word is part of what is searched.
            ("full moon", "moon"), ("short film", "film"), ("video game", "game"), ("visa status", "visa"),
            ("youtube automation", "automation"), ("movie review", "movies"), ("biryani recipe", "biryani"),
            ("tamil news", "tamil new"), ("new songs", "news songs"), ("1990s music", "1990 music"),
            # Not a plural: another word.
            ("star wars", "staring wars"), ("rat", "rating"), ("car quotes", "caring quotes"), ("even", "evening"),
            ("பிரியாணி", "பிரியாண"), ("kadhal kavithai", "kadhal tholvi kavithai"),
        ):
            with self.subTest(left=left):
                self.assertFalse(_filler_variant(left, right))

    def test_different_searches_stay_whichever_is_listed_first(self):
        for tags in (["top gun", "gun", "deep sea"], ["gun", "deep sea", "top gun"], ["full moon", "moon", "short film"]):
            with self.subTest(tags=tags):
                suggestions = {tag: [tag] for tag in tags}
                final, _ = _confirm(tags, _evidence([_row(tag) for tag in tags], suggestions), suggest=FakeSuggest())
                self.assertEqual(final, [*tags, "yt", "shorts"])

    def test_a_word_in_front_does_not_get_a_copy_past_the_limit(self):
        # Run 98's shape with the modifier in front: every one of these is an exact suggestion.
        tags = ["betrayal quotes", "best betrayal quotes", "deep betrayal quotes", "top betrayal quotes",
                "heart touching betrayal quotes", "betrayal quotes in english", "friends betrayal quotes",
                "sad betrayal quotes", "trust issues"]
        suggestions = {tag: [tag] for tag in tags}
        for order in (tags, list(reversed(tags))):
            with self.subTest(first=order[0]):
                final, evidence = _confirm(order, _evidence([_row(tag) for tag in order], suggestions),
                                           suggest=FakeSuggest())
                self.assertEqual(len([tag for tag in final if "betrayal" in tag]), 2, final)
                self.assertIn("trust issues", final)
                reasons = {item["reason"] for item in evidence["tag_demand_check"]["dropped"]}
                self.assertTrue(reasons <= {"same_core_phrase_as_two_tags", "near_duplicate_tag"}, reasons)
        research = {"candidates": [_row(tag, validated=True) for tag in tags], "subject_terms": ["betrayal", "trust"],
                    "search_demand": {"status": "ok", "queries": tags, "suggestions": suggestions}}
        script = ("Betrayal never comes from your enemies. Best friends know where it hurts; deep trust issues start "
                  "with one heart touching lie told in English.")
        selected, _ = select_final_tags(research, generated_tags=[], title="Betrayal", script=script,
                                        creator_brief={"content": script, "video_format": "youtube_shorts"},
                                        is_short=True)
        self.assertLessEqual(len([tag for tag in selected if "betrayal" in tag]), 2, selected)
        self.assertEqual(selected[-2:], ["yt", "shorts"])

    def test_at_most_three_tags_open_with_the_same_word(self):
        tags = ["subway flooding", "subway pumps", "subway tunnels", "subway water", "subway stations", "subway nyc",
                "power grid failure"]
        suggestions = {tag: [tag] for tag in tags}
        final, evidence = _confirm(tags, _evidence([_row(tag) for tag in tags], suggestions), suggest=FakeSuggest())
        self.assertEqual(final, ["subway flooding", "subway pumps", "subway tunnels", "power grid failure", "yt", "shorts"])
        reasons = {item["reason"] for item in evidence["tag_demand_check"]["dropped"]}
        self.assertEqual(reasons, {"same_first_word_as_three_tags"})
        long_final, _ = _confirm(tags, _evidence([_row(tag) for tag in tags], suggestions), suggest=FakeSuggest(),
                                 short=False)
        self.assertEqual(long_final, tags)

    def test_of_two_filler_variants_the_searched_one_stays_wherever_it_is_listed(self):
        rows = [_row("city water pumps"), _row("city water pump"), _row("grid failure"), _row("subway flooding")]
        suggestions = {"city water pumps": ["city water pump"], "city water pump": ["city water pump"],
                       "grid failure": ["grid failure"], "subway flooding": ["subway flooding"]}
        final, evidence = _confirm([row["keyword"] for row in rows], _evidence(rows, suggestions), suggest=FakeSuggest())
        self.assertEqual(final, ["city water pump", "grid failure", "subway flooding", "yt", "shorts"])
        self.assertIn({"keyword": "city water pumps", "reason": "near_duplicate_tag"},
                      evidence["tag_demand_check"]["dropped"])

    def test_the_head_phrase_skips_filler_and_keeps_names_whole(self):
        self.assertEqual(_head_family("new york city flooding"), "new york")
        self.assertEqual(_head_family("how to make cold brew coffee at home"), "cold brew")
        self.assertEqual(_head_family("the new york subway"), "new york")
        self.assertNotEqual(_head_family("nyc subway water"), _head_family("new york subway water"))

    def test_the_selector_never_pads_a_short_to_a_count(self):
        # One honest phrase: the list is that phrase and the fixed tags, nothing invented beside it.
        script = "Stop explaining yourself to people who already decided to misunderstand you."
        tags, evidence = select_final_tags({}, generated_tags=["being misunderstood"], title="Stop explaining",
                                           script=script, creator_brief={"video_format": "youtube_shorts"}, is_short=True)
        self.assertEqual(tags, ["being misunderstood", "yt", "shorts"])
        final, _ = _confirm(tags, evidence, suggest=FakeSuggest({"being misunderstood": ["being misunderstood"]}))
        self.assertEqual(final, ["being misunderstood", "yt", "shorts"])

    def test_validated_variants_still_share_a_family_on_long_form_selection(self):
        items = [_row("cold brew coffee", validated=True), _row("cold brew coffee recipe", validated=True),
                 _row("cold brew coffee ratio", validated=True), _row("cold brew coffee concentrate", validated=True)]
        self.assertEqual(len(_diverse_tag_selection(items, limit=12)), 4)


class YouTubeLengthTests(unittest.TestCase):
    def test_youtube_counts_separators_and_quotes(self):
        # 15 letters + 2 for the space-bearing tag, a separator, "yt", a separator, "shorts".
        self.assertEqual(youtube_tag_length(["new york subway", "yt", "shorts"]), 27)
        self.assertEqual(youtube_tag_length([]), 0)
        self.assertEqual(youtube_tag_length(["shorts"]), 6)
        self.assertEqual(youtube_tag_length(["a b"]), 5)
        self.assertEqual(youtube_tag_length(["a b", "c d"]), 11)
        self.assertEqual(youtube_tag_length(["yt", "", None, "  "]), 2)  # empty entries are not tags
        self.assertEqual(youtube_tag_length(("x" * 100, "y" * 100)), 201)
        self.assertEqual(youtube_tag_length(None), 0)
        self.assertEqual(youtube_tag_length("one tag"), 9)
        self.assertEqual(youtube_tag_length([" padded tag ", "yt", 7, ["x"]]), 15)  # YouTube trims a tag
        self.assertEqual(tag_field_report(None)["youtube_length"], 0)

    def test_a_very_long_list_is_handled_quickly(self):
        import time

        tags = [f"topic{number} subject{number} detail" for number in range(3000)]
        started = time.perf_counter()
        for short in (True, False):
            final, _ = _confirm(tags, {}, suggest=FakeSuggest(status="disabled"), short=short)
            self.assertLessEqual(youtube_tag_length(final), 450)
        self.assertLess(time.perf_counter() - started, 5)
        # The cut is not written out one row per extra tag, and a repeat call stays quick.
        final, evidence = _confirm(tags, {}, suggest=FakeSuggest(status="disabled"), short=False)
        self.assertLess(len(evidence["rejected_candidates"]), 200)
        started = time.perf_counter()
        again, _ = _confirm(tags, evidence, suggest=FakeSuggest(status="disabled"), short=False)
        self.assertEqual(again, final)
        self.assertLess(time.perf_counter() - started, 2)

    def test_other_scripts_count_every_character_youtube_stores(self):
        tamil = "செட்டிநாடு பிரியாணி"
        self.assertEqual(youtube_tag_length([tamil]), len(tamil) + 2)
        self.assertGreater(youtube_tag_length([tamil]), 14)  # more than the letters a viewer reads

    def test_the_report_names_the_limit_and_the_margin(self):
        report = tag_field_report(["new york subway", "yt", "shorts"])
        self.assertEqual(report, {"youtube_length": 27, "youtube_limit": 500, "budget": 450, "within_limit": True})
        self.assertEqual(YOUTUBE_TAG_FIELD_LIMIT, 500)
        self.assertFalse(tag_field_report(["x" * 90 for _ in range(6)])["within_limit"])

    def test_the_final_list_stays_under_the_limit_counted_youtubes_way(self):
        # 20 four-word tags of 28 characters: 20 * 30 + 19 = 619 counted YouTube's way.
        tags = [f"topic{number:02d} subject with details" for number in range(20)]
        self.assertEqual(youtube_tag_length(tags), 619)
        self.assertGreater(youtube_tag_length(tags), YOUTUBE_TAG_FIELD_LIMIT)
        for short in (False, True):
            with self.subTest(short=short):
                final, evidence = _confirm(tags, _evidence([_row(tag) for tag in tags]),
                                           suggest=FakeSuggest(status="disabled"), short=short)
                self.assertLessEqual(youtube_tag_length(final), 450)
                self.assertEqual(evidence["tag_field"]["youtube_length"], youtube_tag_length(final))
                self.assertTrue(evidence["tag_field"]["within_limit"])
                reasons = {item["reason"] for item in evidence["tag_demand_check"]["dropped"]}
                self.assertIn("over_youtube_tag_field_budget", reasons)
                if short:
                    self.assertEqual(final[-2:], ["yt", "shorts"])

    def test_over_the_budget_the_unsupported_tags_go_first(self):
        tags = [f"subject number {number:02d} with detail" for number in range(16)]
        typed = tags[10:]
        rows = [_row(tag) for tag in tags]
        suggestions = {tag: ([tag] if tag in typed else []) for tag in tags}
        final, _ = _confirm(tags, _evidence(rows, suggestions), suggest=FakeSuggest(), short=False)
        self.assertLessEqual(youtube_tag_length(final), 450)
        self.assertTrue(set(typed) <= set(final), final)

    def test_tags_youtube_would_silently_drop_are_left_out(self):
        long_tag = "word " * 20 + "x"  # 101 characters
        self.assertEqual(len(long_tag), 101)
        final, evidence = _confirm(["a", "ok tag", long_tag, "OK  Tag", "ok tag", "x" * 100], {}, short=False,
                                   suggest=FakeSuggest(status="disabled"))
        self.assertEqual(final, ["ok tag", "x" * 100])
        reasons = [item["reason"] for item in evidence["tag_demand_check"]["dropped"]]
        self.assertEqual(reasons, ["outside_youtube_tag_length", "outside_youtube_tag_length"])

    def test_selection_counts_the_fixed_tags_in_its_budget(self):
        items = [_row(f"subject number {number:02d} with detail", validated=True) for number in range(20)]
        chosen = _diverse_tag_selection(items, limit=20, reserved=["yt", "shorts"])
        self.assertLessEqual(youtube_tag_length([*(item["keyword"] for item in chosen), "yt", "shorts"]), 450)
        tags, evidence = _santa_selection()
        self.assertEqual(evidence["tag_field"]["youtube_length"], youtube_tag_length(tags))


class SpellingVariantTests(unittest.TestCase):
    """YouTube's one stated use for tags: a topic viewers spell another way."""

    SCRIPT = ("Today I am cooking Chettinad chicken biryani the way my grandmother made it in Karaikudi. "
              "The Chettinad masala is roasted fresh, and the chicken biryani rests for twenty minutes before serving.")

    def _select(self, suggestions, *, short=True):
        brief = {"video_format": "youtube_shorts" if short else "tutorial", "content": self.SCRIPT}
        research = build_keyword_research(
            script=self.SCRIPT, semantic={"primary_topic": "chettinad chicken biryani"}, youtube_results=[],
            research_queries=[], entity_signals=[], creator_brief=brief,
            search_demand={"status": "ok", "queries": ["chettinad chicken biryani"],
                           "suggestions": {"chettinad chicken biryani": suggestions}},
        )
        return select_final_tags(research, generated_tags=[], title="Chettinad chicken biryani", script=self.SCRIPT,
                                 creator_brief=brief, is_short=short)

    def test_a_spelling_seen_in_the_suggestions_may_be_one_tag(self):
        for short in (True, False):
            with self.subTest(short=short):
                tags, evidence = self._select(["chettinad chicken biryani", "chettinadu chicken biryani",
                                               "chettinad chicken biriyani", "chettinad mutton biryani"], short=short)
                self.assertIn("chettinadu chicken biryani", tags)
                self.assertNotIn("chettinad chicken biriyani", tags)  # one spelling, not a list of them
                self.assertNotIn("chettinad mutton biryani", tags)  # another dish is not a spelling
                row = _rows(evidence)["chettinadu chicken biryani"]
                self.assertEqual(row["spelling_variant_of"], "chettinad chicken biryani")
                self.assertEqual(row["demand_state"], DEMAND_SEARCHED)
                self.assertIn("observed, not invented", row["reason"])
                if short:
                    self.assertEqual(tags[-2:], ["yt", "shorts"])
                    self.assertEqual(tags[-3], "chettinadu chicken biryani")  # after the creator's own spelling
                final, _ = _confirm(tags, evidence, short=short, suggest=FakeSuggest())
                self.assertIn("chettinadu chicken biryani", final)

    def test_no_spelling_is_invented(self):
        tags, _ = self._select(["chettinad chicken biryani", "chettinad chicken biryani recipe"])
        self.assertFalse([tag for tag in tags if "chettinadu" in tag or "biriyani" in tag])
        tags, _ = self._select([])
        self.assertFalse([tag for tag in tags if "chettinadu" in tag or "biriyani" in tag])

    def test_another_word_is_not_a_spelling(self):
        for own, other, name in (
            ("bitter", "better", False), ("diner", "dinner", False), ("planet", "plant", False),
            ("desert", "dessert", False), ("flood", "blood", True), ("santa", "satan", True),
            ("pumps", "pump", True), ("quotes", "quote", False), ("s24", "s25", True), ("biryani", "biryani", False),
            ("biryani", "pulao", False),
            # Found by review: each of these shipped as "another spelling" under the first rule.
            ("rome", "romeo", True), ("delhi", "deli", True), ("messi", "messiah", True), ("paul", "paula", True),
            ("brooklyn", "brookline", True), ("chennai", "china", True), ("seoul", "soul", True),
            ("modi", "moody", True), ("tata", "tattoo", True), ("stalin", "stallion", True), ("lima", "llama", True),
            ("nice", "niece", True), ("bali", "belly", True), ("flooding", "fleding", False),
        ):
            with self.subTest(own=own, other=other):
                self.assertFalse(_alternative_spelling(own, other, name=name))
        for own, other, name in (("biryani", "biriyani", False), ("chettinad", "chettinadu", False),
                                 ("claus", "clause", True), ("pokemon", "pokemonn", False)):
            with self.subTest(own=own, other=other):
                self.assertTrue(_alternative_spelling(own, other, name=name))

    def _short(self, script, topic, suggestions):
        brief = {"video_format": "youtube_shorts", "content": script}
        research = build_keyword_research(
            script=script, semantic={"primary_topic": topic}, youtube_results=[], research_queries=[],
            entity_signals=[], creator_brief=brief,
            search_demand={"status": "ok", "queries": list(suggestions), "suggestions": suggestions},
        )
        return select_final_tags(research, generated_tags=[], title=topic.title(), script=script,
                                 creator_brief=brief, is_short=True)

    def test_a_look_alike_word_in_the_suggestions_is_never_shipped_as_a_spelling(self):
        cases = (
            ("We walk through Rome tasting street food: Rome street food stalls open at dusk.", "rome street food",
             "romeo street food"),
            ("My morning routine starts at five. This morning routine changed my year.", "morning routine",
             "mourning routine"),
            ("Paul Walker drove this car. A Paul Walker tribute for the fans.", "paul walker", "paula walker"),
            ("Brooklyn pizza is folded. The best Brooklyn pizza slice costs three dollars.", "brooklyn pizza",
             "brookline pizza"),
        )
        for script, topic, other in cases:
            with self.subTest(topic=topic):
                # Returned for another query: YouTube never answered the creator's own spelling with it.
                tags, _ = self._short(script, topic, {topic: [topic], f"{topic} video": [other]})
                self.assertIn(topic, tags)
                self.assertNotIn(other, tags)
        # Even when YouTube answers the creator's own phrase with the other word, a short name or a
        # change of consonants is not a spelling.
        for script, topic, other in (cases[0], cases[2], cases[3]):
            with self.subTest(topic=topic, answered=True):
                tags, _ = self._short(script, topic, {topic: [topic, other]})
                self.assertIn(topic, tags)
                self.assertNotIn(other, tags)

    def test_the_creators_own_spelling_must_have_been_asked(self):
        tags, _ = self._select(["chettinad chicken biryani"])
        self.assertNotIn("chettinadu chicken biryani", tags)
        brief = {"video_format": "youtube_shorts", "content": self.SCRIPT}
        research = build_keyword_research(
            script=self.SCRIPT, semantic={"primary_topic": "chettinad chicken biryani"}, youtube_results=[],
            research_queries=[], entity_signals=[], creator_brief=brief,
            search_demand={"status": "ok", "queries": ["biryani"], "suggestions": {
                "biryani": ["chettinad chicken biryani", "chettinadu chicken biryani"]}},
        )
        tags, _ = select_final_tags(research, generated_tags=[], title="Chettinad chicken biryani", script=self.SCRIPT,
                                    creator_brief=brief, is_short=True)
        self.assertNotIn("chettinadu chicken biryani", tags)

    def test_the_tag_typed_further_is_a_completion_not_a_spelling(self):
        script = "Santa Claus is late again. Why Santa Claus cannot visit every home in one night."
        tags, _ = self._short(script, "santa claus", {"santa claus": ["santa claus", "santa clause", "santa clauses"]})
        self.assertNotIn("santa clause", tags)

    def test_a_different_word_in_the_suggestions_never_becomes_a_tag(self):
        script = "A bitter truth: some people only call when they need something. The bitter truth hurts."
        brief = {"exact_quote": "A bitter truth: some people only call when they need something.",
                 "video_format": "youtube_shorts", "content": script}
        research = build_keyword_research(
            script=script, semantic={"primary_topic": "bitter truth"}, youtube_results=[], research_queries=[],
            entity_signals=[], creator_brief=brief,
            search_demand={"status": "ok", "queries": ["bitter truth quotes"],
                           "suggestions": {"bitter truth quotes": ["bitter truth quotes", "better truth quotes"]}},
        )
        tags, _ = select_final_tags(research, generated_tags=[], title="A bitter truth", script=script,
                                    creator_brief=brief, is_short=True)
        self.assertNotIn("better truth quotes", tags)


class TamilAndTanglishTests(unittest.TestCase):
    TAMIL_SCRIPT = "இன்று செட்டிநாடு சிக்கன் பிரியாணி செய்முறை பார்க்கலாம். செட்டிநாடு மசாலா அரைத்து சிக்கன் சேர்க்கவும்."

    def test_tamil_script_tags_pass_through_whole_and_are_matched_as_written(self):
        tamil, other = "செட்டிநாடு சிக்கன் பிரியாணி", "பிரியாணி செய்முறை"
        rows = [_row(tamil), _row(other), _row("chettinad chicken biryani")]
        fake = FakeSuggest({tamil: [tamil, f"{tamil} செய்முறை"], other: ["chettinad biryani seimurai"],
                            "chettinad chicken biryani": ["chettinad chicken biryani in tamil", "chettinad chicken biryani"]})
        final, evidence = _confirm([tamil, other, "chettinad chicken biryani"], _evidence(rows), suggest=fake,
                                   language="tamil", region="india")
        self.assertEqual(final, [tamil, other, "chettinad chicken biryani", "yt", "shorts"])
        self.assertEqual(fake.asked, [tamil, other, "chettinad chicken biryani"])
        self.assertEqual(fake.locale, ("tamil", "india"))
        states = evidence["tag_demand_states"]
        self.assertEqual(states[tamil], DEMAND_SEARCHED)
        self.assertEqual(states[other], DEMAND_NOT_FOUND)  # a Latin suggestion is not this Tamil phrase
        self.assertEqual(states["chettinad chicken biryani"], DEMAND_SEARCHED)
        self.assertEqual(evidence["selected_tags"], final)
        self.assertEqual(_rows(evidence)[tamil]["keyword"], tamil)

    def test_a_latin_tag_grounded_in_a_tamil_script_is_still_selected_and_checked(self):
        brief = {"content": self.TAMIL_SCRIPT, "language": "tamil", "video_format": "youtube_shorts"}
        demand = {"status": "ok", "queries": ["chettinad chicken biryani"], "suggestions": {
            "chettinad chicken biryani": ["chettinad chicken biryani", "chettinad chicken biryani in tamil"]}}
        research = build_keyword_research(
            script=self.TAMIL_SCRIPT, semantic={"primary_topic": "chettinad chicken biryani"}, youtube_results=[],
            research_queries=[], entity_signals=[], creator_brief=brief, search_demand=demand,
        )
        tags, evidence = select_final_tags(research, generated_tags=["செட்டிநாடு சிக்கன் பிரியாணி"],
                                           title="செட்டிநாடு சிக்கன் பிரியாணி", script=self.TAMIL_SCRIPT,
                                           creator_brief=brief, is_short=True)
        self.assertIn("chettinad chicken biryani", tags)
        self.assertIn("செட்டிநாடு சிக்கன் பிரியாணி", tags)
        self.assertEqual(tags[-2:], ["yt", "shorts"])
        fake = FakeSuggest({"செட்டிநாடு சிக்கன் பிரியாணி": ["செட்டிநாடு சிக்கன் பிரியாணி"]})
        final, checked = _confirm(tags, evidence, suggest=fake, language="tamil", region="india")
        self.assertEqual(final, tags)
        self.assertEqual(checked["tag_demand_states"]["செட்டிநாடு சிக்கன் பிரியாணி"], DEMAND_SEARCHED)
        self.assertEqual(checked["tag_demand_states"]["chettinad chicken biryani"], DEMAND_SEARCHED)
        self.assertNotIn("chettinad chicken biryani", fake.asked)  # research already asked

    def test_tanglish_tags_are_ordinary_latin_phrases(self):
        rows = [_row("kadhal kavithai"), _row("kadhal tholvi kavithai"), _row("amma pasam")]
        fake = FakeSuggest({"kadhal kavithai": ["kadhal kavithai", "kadhal kavithai tamil"],
                            "kadhal tholvi kavithai": ["kadhal tholvi kavithai whatsapp status tamil"],
                            "amma pasam": ["amma pasam status"]})
        final, evidence = _confirm([row["keyword"] for row in rows], _evidence(rows), suggest=fake,
                                   language="tanglish", region="india")
        self.assertEqual(evidence["tag_demand_states"], {
            "kadhal kavithai": DEMAND_SEARCHED, "kadhal tholvi kavithai": DEMAND_NOT_FOUND,
            "amma pasam": DEMAND_SEARCHED, "yt": DEMAND_FIXED, "shorts": DEMAND_FIXED})
        # Two searched and one not: the Short keeps three subject tags, the unsupported one flagged.
        self.assertEqual(final, ["kadhal kavithai", "kadhal tholvi kavithai", "amma pasam", "yt", "shorts"])

    def test_a_tamil_short_with_one_grapheme_long_words_keeps_its_tag_length_sane(self):
        tag = "செட்டிநாடு சிக்கன் பிரியாணி செய்முறை"
        final, evidence = _confirm([tag], _evidence([_row(tag)]), suggest=FakeSuggest({tag: [tag]}))
        self.assertEqual(final, [tag, "yt", "shorts"])
        self.assertEqual(evidence["tag_field"]["youtube_length"], len(tag) + 2 + 1 + 2 + 1 + 6)


class EvidenceShapeTests(unittest.TestCase):
    def test_every_selected_row_and_provenance_line_carries_a_state(self):
        tags, evidence = _santa_selection()
        final, checked = _confirm(tags, evidence, suggest=FakeSuggest({"holiday physics": ["holiday physics"]}))
        allowed = {DEMAND_SEARCHED, DEMAND_NOT_FOUND, DEMAND_NOT_ASKED, DEMAND_FIXED}
        self.assertEqual([row["keyword"] for row in checked["selected_keywords"]], final)
        for row in checked["selected_keywords"]:
            self.assertIn(row["demand_state"], allowed)
        self.assertEqual([item["demand_state"] for item in checked["tag_provenance"]],
                         [row["demand_state"] for row in checked["selected_keywords"]])
        self.assertEqual(set(checked["tag_demand_summary"]), {"searched", "not_found", "not_asked"})
        self.assertEqual(sum(checked["tag_demand_summary"].values()), len(final) - 2)
        self.assertEqual(list(checked["tag_demand_states"]), final)
        self.assertIn("one word added", checked["tag_demand_check"]["rule"])

    def test_demand_validated_is_never_true_for_a_tag_that_is_not_searched(self):
        tags, evidence = _santa_selection()
        for answers in ({}, {"holiday physics": ["holiday physics"]}):
            _, checked = _confirm(tags, evidence, suggest=FakeSuggest(answers))
            for row in checked["selected_keywords"]:
                if row.get("demand_validated"):
                    self.assertEqual(row["demand_state"], DEMAND_SEARCHED, row["keyword"])

    def test_the_reason_says_which_prediction_was_seen(self):
        research = build_keyword_research(
            script=SANTA_SCRIPT, semantic={"primary_topic": "physics of santa"}, youtube_results=[],
            research_queries=[], entity_signals=[], creator_brief=SANTA_BRIEF,
            search_demand={"status": "ok", "queries": ["physics of santa"],
                           "suggestions": {"physics of santa": ["santa physics explained", "physics of santa claus"]}},
        )
        row = next(row for row in research["candidates"] if row["keyword"] == "physics of santa")
        self.assertIn('this phrase plus one word ("physics of santa claus", position 2; not measured volume)', row["reason"])
        self.assertNotIn("position 3", row["reason"])

    def test_a_searched_tag_that_names_the_subject_becomes_validated(self):
        tags, evidence = _santa_selection()
        _, checked = _confirm(tags, evidence, suggest=FakeSuggest({"holiday physics": ["holiday physics"]}))
        self.assertIn("physics of santa", checked["search_demand"]["validated_keywords"])
        # "holiday physics" names no subject term of this video (christmas, math, santa): searched, but not
        # promoted to a validated search phrase for the title and description to lean on.
        row = _rows(checked)["holiday physics"]
        self.assertEqual(row["demand_state"], DEMAND_SEARCHED)
        self.assertFalse(row.get("demand_validated"))

    def test_a_tag_without_a_research_row_is_checked_but_gets_no_invented_provenance(self):
        final, evidence = _confirm(["physics of santa", "late addition"], _evidence([_row("physics of santa")]),
                                   suggest=FakeSuggest({"physics of santa": ["physics of santa"],
                                                        "late addition": ["late addition"]}), short=False)
        self.assertEqual(final, ["physics of santa", "late addition"])
        self.assertEqual(evidence["tag_demand_states"]["late addition"], DEMAND_SEARCHED)
        self.assertEqual(evidence["tag_demand_check"]["without_research_row"], ["late addition"])
        # The gate still sees that the tag has no selection provenance and drops it.
        self.assertNotIn("late addition", [row["keyword"] for row in evidence["selected_keywords"]])

    def test_synchronize_reports_states_without_asking_anything(self):
        rows = [_row("physics of santa"), _row("santa delivery math"), _row("holiday physics")]
        synced = synchronize_tag_evidence(_evidence(rows, SANTA_SUGGESTIONS),
                                          ["physics of santa", "santa delivery math", "holiday physics", "yt", "shorts"])
        self.assertEqual(synced["tag_demand_summary"], {"searched": 1, "not_found": 1, "not_asked": 1})
        self.assertEqual(synced["tag_field"]["youtube_length"],
                         youtube_tag_length(["physics of santa", "santa delivery math", "holiday physics", "yt", "shorts"]))
