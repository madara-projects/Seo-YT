"""YouTube search-suggestion demand signal.

The YouTube Data API returns sampled search *results*; it says nothing about
what viewers actually type. YouTube's search suggestions — the list under the
search box — are the closest freely available demand signal: a phrase that
appears there is something real viewers type, and its position reflects its
relative popularity for that prefix. vidIQ and TubeBuddy build on the same
signal.

It is not search volume and must never be presented as volume.

The endpoint is unofficial (it is what the YouTube search box itself calls), so
every use is bounded, concurrent, cached, and fails soft: when suggestions are
unavailable, the package is generated exactly as it was before, and the
research record says demand could not be checked. Disable it entirely with
``WIN_ENGINE_SEARCH_SUGGEST_ENABLED=false``.
"""

from __future__ import annotations

import json
import logging
import unicodedata
from concurrent.futures import ThreadPoolExecutor
from functools import lru_cache
from hashlib import sha256
from typing import Any, Iterable

import httpx

from win_engine.analysis.text_tokens import is_word_character, normalize_unicode, strip_stray_joiners
from win_engine.ingestion.cache import CacheBackend
from win_engine.ingestion.youtube_client import youtube_region_code

logger = logging.getLogger(__name__)

ENDPOINT = "https://suggestqueries.google.com/complete/search"
SCOPE = "youtube_search_suggestions_not_volume"

# hl is the language viewers type in. Tanglish viewers type Tamil in Latin letters.
_LANGUAGE_CODES = {"english": "en", "tamil": "ta", "tanglish": "en", "hindi": "hi"}


def normalize_phrase(value: Any) -> str:
    """Lower-case, single-spaced phrase for matching suggestions to tags.

    Vowel signs are combining marks, not word characters. Treating them as
    separators split Hindi words apart ("हिन्दी गाना" became "ह न द ग न").
    """

    text = normalize_unicode(value).casefold().replace("’", "'")
    # An emoji's variation selector is a mark too, but belongs to no word.
    kept = "".join(char if char in "' " or is_word_character(char) else " " for char in text)
    # Quotation marks around a word ("‘sad’") are not apostrophes.
    return " ".join(word for word in (part.strip("'") for part in strip_stray_joiners(kept).split()) if word)


class SearchSuggestClient:
    """Bounded, cached, concurrent access to YouTube search suggestions."""

    def __init__(
        self,
        *,
        enabled: bool,
        timeout_seconds: float,
        max_queries: int,
        cache: CacheBackend | None = None,
        ttl_seconds: int = 3 * 24 * 3600,
    ) -> None:
        self._enabled = enabled
        self._timeout = max(0.5, float(timeout_seconds))
        self._max_queries = max(0, int(max_queries))
        self._cache = cache
        self._ttl = ttl_seconds

    @property
    def enabled(self) -> bool:
        return self._enabled and self._max_queries > 0

    def fetch(self, queries: Iterable[str], *, language: str = "english", region: str = "global") -> dict[str, Any]:
        """Suggestions for each query, plus honest diagnostics about the lookup."""

        wanted: list[str] = []
        for query in queries:
            clean = normalize_phrase(query)
            if clean and clean not in wanted:
                wanted.append(clean)
        wanted = wanted[: self._max_queries]
        result: dict[str, Any] = {
            "status": "disabled" if not self.enabled else "ok",
            "scope": SCOPE,
            "queries": wanted if self.enabled else [],
            "suggestions": {},
            "cache_hits": 0,
            "failed_queries": [],
        }
        if not self.enabled or not wanted:
            if self.enabled:
                result["status"] = "no_seed_queries"
            return result

        hl = _LANGUAGE_CODES.get(str(language or "").strip().casefold(), "en")
        gl = youtube_region_code(region) or ""
        pending: list[str] = []
        for query in wanted:
            cached = self._cached(query, hl, gl)
            if isinstance(cached, list):
                result["suggestions"][query] = cached
                result["cache_hits"] += 1
            else:
                pending.append(query)

        if pending:
            try:
                with ThreadPoolExecutor(max_workers=min(6, len(pending))) as pool:
                    fetched = list(pool.map(lambda q: (q, self._request(q, hl, gl)), pending))
            except Exception as exc:  # the pool itself could not run (no threads left): every request failed
                logger.warning("Search suggestions unavailable: %s", type(exc).__name__)
                fetched = [(query, None) for query in pending]
            for query, suggestions in fetched:
                if suggestions is None:
                    result["failed_queries"].append(query)
                    continue
                result["suggestions"][query] = suggestions
                if self._cache:
                    try:
                        self._cache.set(self._cache_key(query, hl, gl), suggestions, ttl_seconds=self._ttl)
                    except Exception:  # a cache outage must not cost the result
                        logger.warning("Search suggestion cache write failed.")
        if not result["suggestions"]:
            result["status"] = "unavailable"
        elif result["failed_queries"]:
            result["status"] = "partial"
        return result

    def _cached(self, query: str, hl: str, gl: str) -> Any:
        if not self._cache:
            return None
        try:
            return self._cache.get(self._cache_key(query, hl, gl))
        except Exception:  # a cache outage is a cache miss, not a failed lookup
            logger.warning("Search suggestion cache read failed.")
            return None

    def _request(self, query: str, hl: str, gl: str) -> list[str] | None:
        """One query's suggestions, or None when it could not be answered. It never raises.

        The endpoint is unofficial, so anything can come back or go wrong: a
        closed socket (OSError), a body nested deep enough to exhaust the JSON
        parser (RecursionError), a response object without the usual fields.
        Each is this one query failing. Raising would lose the answers of
        every other query in the same batch, and one caller (research) has no
        guard of its own.
        """

        params = {"client": "firefox", "ds": "yt", "q": query, "hl": hl, "ie": "utf-8", "oe": "utf-8"}
        if gl:
            params["gl"] = gl
        try:
            response = httpx.get(ENDPOINT, params=params, timeout=self._timeout)
            if response.status_code != 200:
                logger.warning("Search suggestions returned HTTP %s.", response.status_code)
                return None
            payload = json.loads(response.content.decode("utf-8", errors="replace"))
            if not isinstance(payload, list) or len(payload) < 2 or not isinstance(payload[1], list):
                return None
            # Only text is a suggestion: a nested list or a number in the list is not a phrase.
            phrases = [normalize_phrase(item) for item in payload[1] if isinstance(item, str)]
            return [phrase for phrase in phrases if phrase][:10]
        except Exception as exc:
            logger.warning("Search suggestions unavailable: %s", type(exc).__name__)
            return None

    @staticmethod
    def _cache_key(query: str, hl: str, gl: str) -> str:
        digest = sha256(f"{hl}|{gl}|{query}".encode("utf-8")).hexdigest()[:24]
        return f"suggest:{digest}"


def configured_client(*, max_queries: int | None = None) -> SearchSuggestClient:
    """The app's own client: the settings and the cache research already uses.

    ``max_queries`` can only lower the configured cap, never raise it, so
    ``WIN_ENGINE_SEARCH_SUGGEST_MAX_QUERIES=0`` and
    ``WIN_ENGINE_SEARCH_SUGGEST_ENABLED=false`` still turn every lookup off.
    """

    from win_engine.core.config import get_settings
    from win_engine.ingestion.cache import shared_cache

    settings = get_settings()
    cap = int(settings.search_suggest_max_queries)
    if max_queries is not None:
        cap = min(cap, max(0, int(max_queries)))
    return SearchSuggestClient(
        enabled=settings.search_suggest_enabled,
        timeout_seconds=settings.search_suggest_timeout_seconds,
        max_queries=cap,
        cache=shared_cache(
            ttl_seconds=settings.cache_ttl_evergreen_seconds,
            redis_url=settings.redis_url,
            key_prefix=settings.redis_key_prefix,
        ),
    )


def suggestion_index(demand: dict[str, Any] | None) -> dict[str, dict[str, Any]]:
    """Every suggested phrase with its best (lowest) rank and the seed it came from.

    A demand record can be saved, foreign or hand-written. Whatever in it is
    not a query with a list of phrases is left out; it never raises.
    """

    index: dict[str, dict[str, Any]] = {}
    lists = demand.get("suggestions") if isinstance(demand, dict) else None
    if not isinstance(lists, dict):
        return index
    for seed, suggestions in lists.items():
        if not isinstance(seed, str) or not isinstance(suggestions, (list, tuple)):
            continue
        for rank, phrase in enumerate(suggestions):
            if not isinstance(phrase, str):
                continue
            existing = index.get(phrase)
            if existing is None or rank < existing["rank"]:
                index[phrase] = {"rank": rank, "seed": seed}
    return index


# How a suggestion can show that viewers type a tag (suggestion_match).
MATCH_EXACT = "exact"
MATCH_ONE_MORE_WORD = "one_more_word"
SEARCHED_RULE = (
    "A tag counts as searched when YouTube's search suggestions contain the tag itself, or, for a tag of two "
    "or more words, the tag with exactly one word added before or after it. A one-word tag must be a "
    "suggestion by itself. Words are compared whole, ignoring capitals and Latin accents; a longer "
    "suggestion that merely starts with the tag does not count."
)


def _fold_latin_accents(word: str) -> str:
    """"pokémon" -> "pokemon". Marks of other scripts are letters there (Tamil and Hindi vowel signs) and stay."""

    if word.isascii():
        return word
    kept: list[str] = []
    latin_base = False
    for char in unicodedata.normalize("NFD", word):
        if unicodedata.category(char) == "Mn":
            if latin_base:
                continue
        else:
            latin_base = unicodedata.name(char, "").startswith("LATIN")
        kept.append(char)
    return unicodedata.normalize("NFC", "".join(kept))


@lru_cache(maxsize=8192)
def _match_words(text: str) -> tuple[str, ...]:
    return tuple(_fold_latin_accents(word) for word in normalize_phrase(text).split())


def match_words(value: Any) -> tuple[str, ...]:
    """The words of a phrase as a tag and a suggestion are compared: lower-case, Latin accents folded."""

    return _match_words(str(value or ""))


def suggestion_match(keyword: Any, suggestion: Any) -> str | None:
    """How one suggestion shows that viewers type a keyword: "exact", "one_more_word" or None.

    The whole rule, in one place (SEARCHED_RULE says it in plain words):

    * "exact": the suggestion has the same words in the same order.
    * "one_more_word": the keyword has two or more words and the suggestion
      is the keyword with exactly one word added in front or behind
      ("physics of santa claus" for "physics of santa"; "new york subway
      flooding" for "subway flooding" adds two words: no match).

    A one-word keyword needs the exact suggestion. One added word doubles
    it, and the added word is usually another subject: "subway surfers"
    says nothing about "subway", nor "bad santa" about "santa", nor
    "insulin pumps" about "pumps".

    Only text is compared: a keyword or suggestion that is not a string
    (a list or a number from a malformed record) matches nothing.

    Nothing else counts. The old rule accepted any suggestion that started
    with the keyword, so "new york" was "validated" by "new york subway
    flooding today". A word added in the middle is a different phrase ("snow
    park in chennai" says nothing about "snow in chennai"). Scripts are
    compared as written: a Tamil-script tag is never matched to a Latin
    suggestion by sound.
    """

    if not isinstance(keyword, str) or not isinstance(suggestion, str):
        return None
    tag, typed = match_words(keyword), match_words(suggestion)
    if not tag or not typed:
        return None
    if tag == typed:
        return MATCH_EXACT
    if len(tag) >= 2 and len(typed) == len(tag) + 1 and (typed[:-1] == tag or typed[1:] == tag):
        return MATCH_ONE_MORE_WORD
    return None


def closest_suggestion(keyword: Any, index: dict[str, dict[str, Any]]) -> dict[str, Any] | None:
    """The suggestion that shows viewers type this keyword, or None.

    An exact suggestion wins over one with an extra word; between equals the
    better (lower) position wins. Returns ``suggestion``, ``match``, ``rank``
    (its position in the list it was seen in, from 0) and ``seed`` (the query
    that returned it).
    """

    if not match_words(keyword):
        return None
    best: dict[str, Any] | None = None
    for suggestion, row in (index or {}).items():
        match = suggestion_match(keyword, suggestion)
        if match is None or not isinstance(row, dict):
            continue
        try:
            rank = int(row.get("rank") or 0)
        except (TypeError, ValueError):
            rank = 0
        order = (match != MATCH_EXACT, rank)
        if best is None or order < (best["match"] != MATCH_EXACT, best["rank"]):
            best = {"suggestion": suggestion, "match": match, "rank": rank, "seed": row.get("seed")}
    return best


def demand_rank(keyword: str, index: dict[str, dict[str, Any]]) -> int | None:
    """Rank of a keyword people type, or None when no suggestion supports it.

    A keyword counts as typed when it is itself a suggestion (its position),
    or when it has two or more words and a suggestion is the keyword plus
    one word (that position + 1). See suggestion_match for the exact rule.
    """

    best = closest_suggestion(keyword, index)
    if best is None:
        return None
    return int(best["rank"]) + (0 if best["match"] == MATCH_EXACT else 1)
