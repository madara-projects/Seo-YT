"""Round 2 tag fixes, each pinned to the input REVIEW2 reproduced it with.

One-word tags need the exact suggestion; the suggest client fails soft for
every kind of exception; malformed saved ``search_demand`` cannot crash the
selector; a tag dropped after the final check leaves the check's own lists;
and the AI Shorts path gets a pure helper for the floor of three. Through all
of it the owner's fixed tags ``yt`` and ``shorts`` stay last and uncounted.
"""
from __future__ import annotations

import json
import unittest
from unittest.mock import patch

from win_engine.analysis import keyword_research as kr
from win_engine.analysis.creator_brief import build_creator_brief
from win_engine.analysis.keyword_research import (
    DEMAND_NOT_FOUND,
    DEMAND_SEARCHED,
    FIXED_SHORT_TAGS,
    NOT_FOUND_KEPT_NOTE,
    ai_short_tag_floor,
    confirm_final_tag_demand,
    mark_tag_not_found,
    select_final_tags,
    synchronize_tag_evidence,
)
from win_engine.ingestion import search_suggest as ss
from win_engine.ingestion.search_suggest import (
    MATCH_EXACT,
    MATCH_ONE_MORE_WORD,
    SEARCHED_RULE,
    SearchSuggestClient,
    closest_suggestion,
    demand_rank,
    suggestion_index,
    suggestion_match,
)

SUBWAY = (
    "If every human vanished, New York's subway could start flooding on a perfectly sunny day. Look at the tracks. "
    "Water seeps in, even when it isn't raining. On a typical day, the pumps pull out about thirteen million gallons. "
    "As parts of the power grid fail, and pumps shut down, that water starts to collect."
)
QUOTE = "Christmas isn't lonely because I'm alone. It's lonely because you used to be here."
FIXED = list(FIXED_SHORT_TAGS)


def row(keyword: str, *, support: int = 100, score: int = 90, validated: bool = False, **extra) -> dict:
    """A research row as build_keyword_research writes one."""
    return {
        "keyword": keyword, "sources": ["semantic"], "source": "semantic", "source_classification": "combined",
        "classification": "long_tail", "content_relevance_score": 42, "visual_relevance_score": 0,
        "source_support_score": support, "source_support": "direct creator-source support",
        "research_evidence_score": 16, "query_alignment_score": 0, "intent_score": 18, "specificity_score": 12,
        "diversity_score": None, "keyword_relevance_score": score, "evidence_count": 2,
        "cluster": keyword, "intent": "topic", "reason": "r", "selection_reason": "r",
        **({"demand_validated": True, "demand_rank": 0, "search_demand": "youtube_search_suggestion"} if validated else {}),
        **extra,
    }


def answering(found: dict[str, list[str]] | None = None):
    """A suggest callable: the listed queries get their suggestions, every other query an empty answer."""
    found = found or {}
    asked: list[str] = []

    def fetch(queries, **_):
        asked.extend(queries)
        return {"status": "ok", "suggestions": {query: list(found.get(query, [])) for query in queries}}

    fetch.asked = asked
    return fetch


def confirm(tags, evidence=None, *, suggest=None, short=True):
    return confirm_final_tag_demand(
        tags, evidence or {}, language="english", region="global", short_form=short, suggest=suggest or answering(),
    )


class OneWordTagTests(unittest.TestCase):
    """REVIEW2 "One-word tags": TAGS/t10_stale.py part 4."""

    def test_a_one_word_tag_is_not_searched_because_of_a_two_word_suggestion(self):
        for tag, suggestions in (("subway", ["subway surfers", "subway sandwich"]),
                                 ("santa", ["santa claus", "bad santa"]),
                                 ("pumps", ["insulin pumps"])):
            with self.subTest(tag=tag):
                for suggestion in suggestions:
                    self.assertIsNone(suggestion_match(tag, suggestion))
                tags, evidence = confirm([tag, "subway flooding", "new york pumps"], suggest=answering({tag: suggestions}))
                self.assertEqual(evidence["tag_demand_states"][tag], DEMAND_NOT_FOUND)
                self.assertEqual(evidence["tag_demand_summary"], {"searched": 0, "not_found": 3, "not_asked": 0})
                self.assertEqual(tags[-2:], FIXED)

    def test_a_one_word_tag_is_searched_when_it_is_itself_a_suggestion(self):
        self.assertEqual(suggestion_match("subway", "Subway"), MATCH_EXACT)
        tags, evidence = confirm(["subway", "subway flooding", "new york pumps"],
                                 suggest=answering({"subway": ["subway surfers", "subway"]}))
        self.assertEqual(evidence["tag_demand_states"]["subway"], DEMAND_SEARCHED)
        self.assertEqual(tags[-2:], FIXED)

    def test_a_tag_of_two_or_more_words_still_counts_with_one_word_added(self):
        self.assertEqual(suggestion_match("subway flooding", "subway flooding nyc"), MATCH_ONE_MORE_WORD)
        self.assertEqual(suggestion_match("subway flooding", "nyc subway flooding"), MATCH_ONE_MORE_WORD)
        self.assertEqual(suggestion_match("physics of santa", "physics of santa claus"), MATCH_ONE_MORE_WORD)
        self.assertIsNone(suggestion_match("subway flooding", "new york subway flooding"))

    def test_rank_and_closest_suggestion_follow_the_same_rule(self):
        index = suggestion_index({"suggestions": {"subway": ["subway surfers", "subway sandwich"]}})
        self.assertIsNone(closest_suggestion("subway", index))
        self.assertIsNone(demand_rank("subway", index))
        self.assertEqual(demand_rank("subway surfers", index), 0)

    def test_the_rule_in_words_says_so(self):
        self.assertIn("A one-word tag must be a suggestion by itself", SEARCHED_RULE)
        self.assertIn("for a tag of two or more words", SEARCHED_RULE)

    def test_only_text_is_matched(self):
        # TAGS/t2_match.py: a list or a number was stringified and "matched".
        for keyword, suggestion in (("quotes", ["quotes"]), ("quotes", [["quotes"]]), ("quotes", ["a", ["quotes"]]),
                                    (5, "5 quotes"), ("quotes", None), (None, "quotes"), ({"a": 1}, "a 1")):
            with self.subTest(keyword=keyword, suggestion=suggestion):
                self.assertIsNone(suggestion_match(keyword, suggestion))


class SuggestClientFailSoftTests(unittest.TestCase):
    """REVIEW2 "Suggest client": TAGS/t11_more.py part 1."""

    def client(self, cache=None) -> SearchSuggestClient:
        return SearchSuggestClient(enabled=True, timeout_seconds=1, max_queries=8, cache=cache)

    @staticmethod
    def answer(query: str):
        class Response:
            status_code = 200
            content = json.dumps([query, [query]]).encode()
        return Response()

    def test_a_closed_socket_on_one_query_does_not_lose_the_others(self):
        def flaky(url, params=None, timeout=None):
            if params["q"] == "b tag":
                raise OSError("socket gone")
            return self.answer(params["q"])

        with patch.object(ss.httpx, "get", side_effect=flaky):
            result = self.client().fetch(["a tag", "b tag", "c tag"])
        self.assertEqual(result["status"], "partial")
        self.assertEqual(result["suggestions"], {"a tag": ["a tag"], "c tag": ["c tag"]})
        self.assertEqual(result["failed_queries"], ["b tag"])

    def test_a_deeply_nested_body_is_an_unanswered_query_not_a_crash(self):
        class Deep:
            status_code = 200
            content = b"[" * 100000 + b"]" * 100000

        with patch.object(ss.httpx, "get", return_value=Deep()):
            result = self.client().fetch(["a tag"])
        self.assertEqual(result["status"], "unavailable")
        self.assertEqual(result["failed_queries"], ["a tag"])

    def test_every_kind_of_exception_is_one_failed_query(self):
        for error in (OSError("x"), RuntimeError("x"), KeyError("x"), TypeError("x"), AttributeError("x"),
                      UnicodeError("x"), MemoryError(), RecursionError(), TimeoutError(), ConnectionResetError()):
            with self.subTest(error=type(error).__name__):
                with patch.object(ss.httpx, "get", side_effect=error):
                    result = self.client().fetch(["a tag", "b tag"])
                self.assertEqual(result["status"], "unavailable")
                self.assertEqual(result["suggestions"], {})
                self.assertEqual(sorted(result["failed_queries"]), ["a tag", "b tag"])

    def test_a_response_without_the_usual_fields_is_a_failed_query(self):
        for response in (object(), None, type("R", (), {"status_code": 200, "content": None})(),
                         type("R", (), {"status_code": 200, "content": "not bytes"})()):
            with self.subTest(response=response):
                with patch.object(ss.httpx, "get", return_value=response):
                    result = self.client().fetch(["a tag"])
                self.assertEqual(result["status"], "unavailable")

    def test_phrases_that_are_not_text_are_left_out_of_an_answer(self):
        class Mixed:
            status_code = 200
            content = json.dumps(["a tag", ["a tag", ["nested"], 5, None, {"x": 1}, "a tag song"]]).encode()

        with patch.object(ss.httpx, "get", return_value=Mixed()):
            result = self.client().fetch(["a tag"])
        self.assertEqual(result["suggestions"], {"a tag": ["a tag", "a tag song"]})

    def test_a_cache_that_fails_to_read_or_write_costs_nothing(self):
        class BrokenCache:
            def get(self, key):
                raise ConnectionError("redis down")

            def set(self, key, value, ttl_seconds=None):
                raise ConnectionError("redis down")

        with patch.object(ss.httpx, "get", side_effect=lambda url, params=None, timeout=None: self.answer(params["q"])):
            result = self.client(cache=BrokenCache()).fetch(["a tag"])
        self.assertEqual(result["status"], "ok")
        self.assertEqual(result["suggestions"], {"a tag": ["a tag"]})

    def test_the_final_check_survives_a_client_that_raises_and_keeps_the_fixed_tags(self):
        with patch.object(ss.httpx, "get", side_effect=OSError("socket gone")):
            tags, evidence = confirm(["subway flooding", "new york subway"], suggest=self.client())
        self.assertEqual(tags, ["subway flooding", "new york subway", *FIXED])
        self.assertEqual(evidence["tag_demand_summary"], {"searched": 0, "not_found": 0, "not_asked": 2})


class MalformedSavedDemandTests(unittest.TestCase):
    """REVIEW2 "select_final_tags": TAGS/t11_more.py part 2."""

    MALFORMED = (
        {"suggestions": {"q": [{"a": 1}]}}, {"suggestions": ["x"]}, {"suggestions": {"q": 7}},
        {"suggestions": {"q": [None, 5]}}, "junk", ["junk"], 7, {"suggestions": None}, {"suggestions": {5: ["x"]}},
    )

    def setUp(self):
        self.script = "If every human vanished, New York's subway could start flooding on a perfectly sunny day."
        self.brief = build_creator_brief(script=self.script, video_format="youtube_shorts")

    def test_the_selector_reads_what_it_can_and_never_raises(self):
        for demand in self.MALFORMED:
            with self.subTest(search_demand=demand):
                tags, evidence = select_final_tags(
                    {"search_demand": demand}, generated_tags=["subway flooding"], title="t", script=self.script,
                    creator_brief=self.brief, is_short=True,
                )
                self.assertEqual(tags, ["subway flooding", *FIXED])
                self.assertEqual(evidence["fixed_tags"], FIXED)
                again, checked = confirm(tags, evidence)
                self.assertEqual(again, ["subway flooding", *FIXED])
                self.assertEqual(checked["tag_demand_states"]["yt"], "fixed")

    def test_the_readable_part_of_a_damaged_record_is_still_used(self):
        demand = {"status": "ok", "suggestions": {"subway flooding": ["subway flooding nyc", None, 5], "bad": 7}}
        tags, evidence = select_final_tags(
            {"search_demand": demand, "subject_terms": ["subway"]}, generated_tags=["subway flooding"], title="t",
            script=self.script, creator_brief=self.brief, is_short=True,
        )
        self.assertEqual(tags, ["subway flooding", *FIXED])
        self.assertEqual(evidence["tag_demand_states"]["subway flooding"], DEMAND_SEARCHED)

    def test_suggestion_index_itself_never_raises(self):
        for demand in (*self.MALFORMED, None, {}):
            with self.subTest(search_demand=demand):
                self.assertEqual(suggestion_index(demand), {})
        index = suggestion_index({"suggestions": {"q": [None, 5, {"a": 1}, ["x"], "q ok"], "r": "a string"}})
        self.assertEqual(index, {"q ok": {"rank": 4, "seed": "q"}})


class StaleCheckListTests(unittest.TestCase):
    """REVIEW2 "synchronize_tag_evidence": TAGS/t10_stale.py part 2."""

    def checked(self) -> tuple[list[str], dict]:
        research = {
            "candidates": [row("new york subway", validated=True), row("subway flooding", validated=True),
                           row("subway pumps")],
            "content_terms": sorted(set(kr._tokens(SUBWAY))), "subject_terms": ["subway", "new york"],
            "search_demand": {"status": "ok", "queries": ["new york subway", "subway flooding"],
                              "suggestions": {"new york subway": ["new york subway"],
                                              "subway flooding": ["subway flooding nyc"]}},
        }
        brief = build_creator_brief(script=SUBWAY, video_format="youtube_shorts")
        tags, evidence = select_final_tags(research, generated_tags=[], title="t", script=SUBWAY,
                                           creator_brief=brief, is_short=True)
        return confirm(tags, evidence)

    def test_a_tag_dropped_after_the_check_is_no_longer_listed_as_kept(self):
        tags, evidence = self.checked()
        self.assertEqual(tags, ["new york subway", "subway flooding", "subway pumps", *FIXED])
        self.assertEqual(evidence["tag_demand_check"]["kept_without_suggestion"], ["subway pumps"])
        synced = synchronize_tag_evidence(evidence, [tag for tag in tags if tag != "subway pumps"])
        self.assertEqual(synced["tag_demand_check"]["kept_without_suggestion"], [])
        self.assertEqual(synced["selected_tags"], ["new york subway", "subway flooding", *FIXED])
        self.assertEqual(synced["tag_demand_summary"], {"searched": 2, "not_found": 0, "not_asked": 0})
        # What was asked stays on record: the lookup happened.
        self.assertIn("subway pumps", synced["tag_demand_check"]["asked"])
        self.assertEqual(synced["tag_demand_check"]["lookups_used"], evidence["tag_demand_check"]["lookups_used"])
        self.assertEqual(synced["fixed_tags"], FIXED)
        # The evidence passed in is not changed.
        self.assertEqual(evidence["tag_demand_check"]["kept_without_suggestion"], ["subway pumps"])

    def test_a_tag_that_ships_stays_listed(self):
        tags, evidence = self.checked()
        synced = synchronize_tag_evidence(evidence, tags)
        self.assertEqual(synced["tag_demand_check"]["kept_without_suggestion"], ["subway pumps"])

    def test_without_research_row_follows_the_final_list_too(self):
        tags, evidence = confirm(["brand new tag", "another new tag"])
        self.assertEqual(evidence["tag_demand_check"]["without_research_row"], ["brand new tag", "another new tag"])
        synced = synchronize_tag_evidence(evidence, ["another new tag", *FIXED])
        self.assertEqual(synced["tag_demand_check"]["without_research_row"], ["another new tag"])
        self.assertEqual(synced["tag_demand_check"]["kept_without_suggestion"], ["another new tag"])

    def test_a_malformed_check_record_is_left_alone(self):
        for check in ("junk", None, ["x"], {"kept_without_suggestion": "junk", "without_research_row": 7}):
            with self.subTest(check=check):
                synced = synchronize_tag_evidence({"tag_demand_check": check}, ["subway flooding", *FIXED])
                self.assertEqual(synced["tag_demand_check"], check)
                self.assertEqual(synced["fixed_tags"], FIXED)


class AiShortTagFloorTests(unittest.TestCase):
    """REVIEW2 M5: the pure helper the AI Shorts path needs (TAGS/t4e_ai_zero.py)."""

    THEMES = ["christmas quotes", "alone quotes", "loneliness quotes", "sad quotes"]

    def test_every_theme_empty_takes_back_the_first_three_in_the_callers_order(self):
        self.assertEqual(ai_short_tag_floor([], self.THEMES), ["christmas quotes", "alone quotes", "loneliness quotes"])

    def test_one_searched_theme_takes_back_two(self):
        kept = ["loneliness quotes"]
        empty = [theme for theme in self.THEMES if theme not in kept]
        self.assertEqual(ai_short_tag_floor(kept, empty), ["christmas quotes", "alone quotes"])

    def test_three_kept_tags_take_back_nothing(self):
        self.assertEqual(ai_short_tag_floor(self.THEMES[:3], ["sad quotes"]), [])
        self.assertEqual(ai_short_tag_floor(self.THEMES, ["grief quotes"]), [])

    def test_it_is_a_floor_of_three_and_never_more(self):
        self.assertEqual(len(ai_short_tag_floor([], self.THEMES, floor=10)), 3)
        self.assertEqual(ai_short_tag_floor([], self.THEMES, floor=1), ["christmas quotes"])
        self.assertEqual(ai_short_tag_floor([], self.THEMES, floor=0), [])
        self.assertEqual(len(ai_short_tag_floor([], self.THEMES, floor="junk")), 3)
        self.assertEqual(ai_short_tag_floor([], ["christmas quotes"]), ["christmas quotes"])

    def test_the_fixed_tags_are_never_counted_and_never_returned(self):
        self.assertEqual(ai_short_tag_floor(["yt", "shorts"], ["yt", "shorts", "YT", "#shorts", *self.THEMES]),
                         ["christmas quotes", "alone quotes", "loneliness quotes"])
        self.assertEqual(ai_short_tag_floor(["loneliness quotes", "yt", "shorts"], ["yt shorts", "christmas quotes"]),
                         ["christmas quotes"])

    def test_repeats_near_copies_and_unusable_phrases_are_skipped(self):
        taken = ai_short_tag_floor(
            ["betrayal quotes"],
            ["Betrayal Quotes", "sad betrayal quotes", "x", "", None, 7, "y" * 101, "trust quotes", "healing quotes"],
        )
        self.assertEqual(taken, ["trust quotes", "healing quotes"])

    def test_junk_arguments_never_raise(self):
        for kept, empty in ((None, None), ("one tag", "another tag"), (7, {"a": 1}), ([None], [[]])):
            with self.subTest(kept=kept, empty=empty):
                self.assertIsInstance(ai_short_tag_floor(kept, empty), list)

    def test_a_marked_row_says_what_the_lookup_said(self):
        before = {
            "keyword": "christmas quotes", "source_support": "names what the quote is about", "source_support_score": 80,
            "demand_validated": True, "demand_rank": 2, "search_demand": "youtube_search_suggestion",
            "matched_suggestion": "christmas quotes", "demand_match": "exact",
            "reason": "names what the quote is about; not checked against YouTube search suggestions.",
        }
        marked = mark_tag_not_found(before)
        self.assertEqual(marked["demand_state"], DEMAND_NOT_FOUND)
        self.assertFalse(marked["demand_validated"])
        self.assertIsNone(marked["demand_rank"])
        self.assertTrue(marked["kept_without_search_evidence"])
        for field in ("matched_suggestion", "demand_match", "search_demand"):
            self.assertNotIn(field, marked)
        self.assertEqual(marked["reason"], f"names what the quote is about; {NOT_FOUND_KEPT_NOTE}.")
        self.assertEqual(marked["selection_reason"], marked["reason"])
        self.assertNotIn("not checked", marked["reason"])
        self.assertEqual(marked["source_support_score"], 80)
        self.assertEqual(before["demand_rank"], 2)  # the row passed in is not changed
        self.assertEqual(mark_tag_not_found("junk")["demand_state"], DEMAND_NOT_FOUND)

    def run_floor(self, found: list[str]) -> tuple[list[str], dict, object]:
        """What the AI Shorts tag step does with the helper, then the final check every path ends with."""
        kept = [theme for theme in self.THEMES if theme in found]
        empty = [theme for theme in self.THEMES if theme not in found]
        back = ai_short_tag_floor(kept, empty)
        rows = [row(theme, support=80, validated=True, matched_suggestion=theme, demand_match="exact") for theme in kept]
        rows += [mark_tag_not_found(row(theme, support=80)) for theme in back]
        evidence = {
            "candidates": rows,
            "rejected_candidates": [{"keyword": theme, "reason": "no_youtube_search_suggestion", "source": "ai_shorts_theme"}
                                    for theme in empty if theme not in back],
            # The lookup's own record: every theme was asked, the empty answers included.
            "search_demand": {"status": "ok", "queries": list(self.THEMES),
                              "suggestions": {theme: ([theme] if theme in found else []) for theme in self.THEMES}},
        }
        suggest = answering()
        tags, checked = confirm([*kept, *back, *FIXED], evidence, suggest=suggest)
        return tags, checked, suggest

    def test_a_quote_whose_themes_all_came_back_empty_ships_three_labelled_tags_not_none(self):
        tags, evidence, suggest = self.run_floor([])
        self.assertEqual(tags, ["christmas quotes", "alone quotes", "loneliness quotes", *FIXED])
        self.assertEqual(evidence["tag_demand_summary"], {"searched": 0, "not_found": 3, "not_asked": 0})
        self.assertEqual(evidence["tag_demand_check"]["kept_without_suggestion"],
                         ["christmas quotes", "alone quotes", "loneliness quotes"])
        for tag in tags[:3]:
            self.assertEqual(evidence["tag_demand_states"][tag], DEMAND_NOT_FOUND)
        selected = {item["keyword"]: item for item in evidence["selected_keywords"]}
        self.assertTrue(selected["christmas quotes"]["kept_without_search_evidence"])
        self.assertFalse(selected["christmas quotes"]["demand_validated"])
        # The theme left out is on record, and nothing is asked a second time.
        self.assertIn(("sad quotes", "no_youtube_search_suggestion"),
                      [(item["keyword"], item["reason"]) for item in evidence["rejected_candidates"]])
        self.assertEqual(suggest.asked, [])
        self.assertEqual(evidence["fixed_tags"], FIXED)
        self.assertEqual([evidence["tag_demand_states"][tag] for tag in FIXED], ["fixed", "fixed"])

    def test_one_searched_theme_keeps_two_labelled_ones_beside_it(self):
        tags, evidence, _ = self.run_floor(["loneliness quotes"])
        self.assertEqual(tags, ["loneliness quotes", "christmas quotes", "alone quotes", *FIXED])
        self.assertEqual(evidence["tag_demand_summary"], {"searched": 1, "not_found": 2, "not_asked": 0})
        self.assertEqual(evidence["tag_demand_states"]["loneliness quotes"], DEMAND_SEARCHED)
        self.assertEqual(evidence["tag_demand_check"]["kept_without_suggestion"], ["christmas quotes", "alone quotes"])

    def test_three_searched_themes_ship_without_any_not_found_tag(self):
        tags, evidence, _ = self.run_floor(["christmas quotes", "alone quotes", "loneliness quotes"])
        self.assertEqual(tags, ["christmas quotes", "alone quotes", "loneliness quotes", *FIXED])
        self.assertEqual(evidence["tag_demand_summary"], {"searched": 3, "not_found": 0, "not_asked": 0})
        self.assertEqual(evidence["tag_demand_check"]["kept_without_suggestion"], [])
