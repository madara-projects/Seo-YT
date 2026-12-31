"""Structured semantic understanding for the SEO research pipeline.

This module deliberately keeps semantic interpretation separate from keyword
selection.  A concept mentioned by a creator is useful context, not automatic
search evidence.
"""

from __future__ import annotations

import json
import logging
import re
from typing import Any

from win_engine.analysis.source_cues import is_short_video
from win_engine.analysis.text_tokens import unicode_words
from win_engine.analysis.transliteration import has_tamil, phonetic_keys, phonetic_match
from win_engine.core.config import get_settings
from win_engine.llm import gemini_client


logger = logging.getLogger(__name__)

_FIELDS = ("primary_topic", "secondary_topics", "entities", "audience", "search_intents", "keyword_clusters")
_EVIDENCE_RELATIONSHIPS = {"direct", "paraphrase", "metaphor"}
# Keys holding the text when Gemini answers with labelled objects
# ({"name": ..., "type": ...}) where a list of strings was asked for.
_LABEL_KEYS = ("name", "entity", "concept", "topic", "label", "phrase", "text", "value")
# Words a semantic concept may use only when the creator's source does.
# generation_quality keeps a different list for the final copy.
_SOURCE_ONLY_CONTEXT_TERMS = {
    "breakup", "breakups", "unhealthy", "love", "lover", "romance", "romantic", "unrequited", "right", "wrong",
    "abuse", "abusive", "affair", "anxiety", "betrayal", "boyfriend", "cheating",
    "depression", "diagnosis", "divorce", "ex", "girlfriend", "grief", "husband",
    "comfort", "healing", "narcissist", "recovery", "relationship", "relationships", "suicide", "therapy", "trauma",
    "burnout", "exhausted", "exhaustion", "imbalance", "peace", "respect", "sided", "tired",
    "toxic", "wife",
}
_STOPWORDS = {"video", "short", "shorts", "quote", "screen", "background", "youtube", "content"}
_GROUNDING_STOPWORDS = _STOPWORDS | {
    "a", "an", "and", "as", "at", "by", "for", "from", "in", "into", "is", "of", "on", "or", "the", "to", "with",
    "visual", "footage", "rain", "rainy", "road", "night", "city", "setting", "reflection", "personal", "people", "viewers",
}


def analyze_script_semantics(script: str, creator_brief: dict[str, Any] | None = None) -> dict[str, Any]:
    """Return validated semantic JSON, with a clearly marked local fallback."""

    source = _source_text(script, creator_brief)
    if gemini_client.is_available():
        if writer_reserve_reached():
            logger.info("Semantic research made no Gemini call: the request's remaining calls are the writer's.")
            return {**_fallback(source, creator_brief), "fallback_reason": "gemini_writer_reserve"}
        prompt_source = _prompt_source(script, creator_brief)
        raw = gemini_client.generate(
            prompt=(
                "Analyze this video source for YouTube research. Return JSON only with "
                "primary_topic (string), secondary_topics (array), entities (array), audience (array), "
                "search_intents (array), viewer_intent (one of informational, emotional_relatable, problem_solving, "
                "how_to, explanation, comparison, curiosity, story_experience, current_event, entertainment), and "
                "keyword_clusters (array of {cluster, candidates}), and concept_evidence (array of "
                "{concept, source_phrase, relationship}). relationship must be direct, paraphrase, or metaphor. "
                "Separate content entities from likely viewer search concepts. Do not treat an exact quote, "
                "title wording, or every script word as a keyword. Every field/list item must be one atomic, "
                "natural concept; never concatenate several labels into one phrase. Translate figurative quote wording into "
                "source-supported search concepts. For every concept used anywhere in the response, add one concept_evidence "
                "entry whose concept exactly matches it and whose source_phrase is a short verbatim phrase from Creator source. "
                "Use metaphor only when the source phrase figuratively supports the concept. Never invent a breakup, partner, "
                "relationship event, abuse, diagnosis, mental-health condition, or outcome. "
                "Visual requirements describe presentation context, not the video's central subject. Do not turn a lone person, "
                "street, weather, scenery, lighting, or background into the primary topic unless the creator explicitly says the "
                "video is about that visual subject. "
                "Do not claim search volume or performance.\n\n"
                "For a quote, prefer the concrete meaning as the primary topic (for example letting go of the wrong person) "
                "over broad advice categories. Use at most 3 secondary topics and 8 search phrases. Each search phrase is "
                "2-4 words and at most 30 characters, names the central meaning (for a quote, what the quote is about, "
                "not a closing line of the narration such as stop waiting), and is written as a viewer would type it, "
                "for example december quotes or drifting apart quotes. "
                "Keep reflective quotes emotional_relatable; do not label them tutorials or tips. "
                "For quote-only content, supply natural subject-plus-format search phrases, such as "
                "broken heart quotes when a broken heart is explicit, or mind vs heart quotes when that contrast is explicit. "
                "Avoid why/how problem-solving questions and awkward strings such as mind vs heart moving on. "
                "Do not invent a subject just to add the word quotes.\n"
                "Prefer qualified themes over ambiguous one-word topics (emotional scars quotes rather than "
                "scar quotes for an emotional-scar metaphor). Avoid near-duplicate deep/sad/emotional variants "
                "of the same subject; supply distinct source-supported concepts.\n"
                "Preserve who feels what about whom and the direction of any regret, loss, or affection. "
                "For a quote, prefer a concrete phrase with an original content-word anchor over a one-word mood "
                "such as guilt, sadness, or heartbreak. Do not broaden a specific interpersonal situation into "
                "bereavement, general emotional pain, or advice. Every search phrase needs a content-word anchor "
                "from the quote; omit phrases that cannot retain one.\n"
                f"Creator source:\n{prompt_source[:8000]}"
            ),
            system="You are a careful semantic research analyst. Return compact valid JSON only.",
            max_tokens=2200,
            temperature=0.2,
            purpose="research",
        )
        parsed = _parse(raw)
        if parsed:
            parsed = _ground_semantics(parsed, source, script=script, brief=creator_brief)
        needs_repair = not parsed or not usable_research_topic(parsed.get("primary_topic"))
        # A repair the writer's reserve withholds is the fallback's cause, not the answer.
        repair_withheld = needs_repair and writer_reserve_reached()
        if needs_repair and not repair_withheld:
            repaired = _parse(gemini_client.generate(
                prompt=(
                    "Repair the semantic analysis of this creator source. Return compact JSON with primary_topic, "
                    "secondary_topics, entities, audience, search_intents, keyword_clusters, viewer_intent, "
                    "and concept_evidence. Each concept_evidence entry has concept, source_phrase (verbatim "
                    "from the source), relationship (direct, paraphrase, or metaphor). Use a natural topic "
                    "of 1-6 words and 3-5 distinct natural search phrases. Interpret the meaning; do not "
                    "remove grammar from the opening sentence or copy a sentence fragment as the topic. "
                    "A reflective quote has emotional_relatable intent. Preserve negation and contrasts. "
                    "Do not invent diagnoses, life events, outcomes, or visual subjects. Do not claim search volume.\n"
                    f"Creator source:\n{prompt_source[:8000]}"
                ),
                system="Return valid JSON only. Every proposed concept needs a source anchor.",
                max_tokens=2200, temperature=0.1, purpose="research",
            ))
            if repaired:
                parsed = _ground_semantics(repaired, source, script=script, brief=creator_brief)
        if parsed and usable_research_topic(parsed.get("primary_topic")):
            parsed["source"] = "gemini"
            parsed["confidence"] = "semantic_inference"
            return parsed
        if repair_withheld:
            logger.info("Semantic research made no repair call: the request's remaining calls are the writer's.")
            return {**_fallback(source, creator_brief), "fallback_reason": "gemini_writer_reserve"}
        logger.warning("Semantic Gemini response was unavailable or invalid; using local semantic fallback.")

    return _fallback(source, creator_brief)


def _parse(raw: str) -> dict[str, Any] | None:
    value = gemini_client.parse_json_object(raw)
    if value is None or not isinstance(value.get("primary_topic"), str):
        return None
    result: dict[str, Any] = {"primary_topic": _clean(value["primary_topic"])[:180]}
    if not result["primary_topic"]:
        return None
    for field in _FIELDS[1:5]:
        result[field] = _strings(value.get(field), limit=12)
    clusters: list[dict[str, Any]] = []
    for item in _items(value.get("keyword_clusters")):
        if not isinstance(item, dict):
            continue
        cluster = _clean(item.get("cluster"))[:100]
        candidates = _strings(item.get("candidates"), limit=10)
        if cluster and candidates:
            clusters.append({"cluster": cluster, "candidates": candidates})
    result["keyword_clusters"] = clusters[:8]
    evidence: list[dict[str, str]] = []
    seen_evidence: set[tuple[str, str]] = set()
    for item in _items(value.get("concept_evidence")):
        if not isinstance(item, dict):
            continue
        concept = _clean(item.get("concept"))[:160]
        source_phrase = _clean(item.get("source_phrase"))[:240]
        relationship = _clean(item.get("relationship")).casefold().replace(" ", "_")
        key = (concept.casefold(), source_phrase.casefold())
        if concept and source_phrase and relationship in _EVIDENCE_RELATIONSHIPS and key not in seen_evidence:
            evidence.append({"concept": concept, "source_phrase": source_phrase, "relationship": relationship})
            seen_evidence.add(key)
        if len(evidence) >= 40:
            break
    result["concept_evidence"] = evidence
    viewer_intent = _clean(value.get("viewer_intent") or value.get("intent")).casefold().replace(" ", "_").replace("-", "_")
    if viewer_intent:
        result["viewer_intent"] = viewer_intent[:40]
    return result


def _fallback(source: str, brief: dict[str, Any] | None) -> dict[str, Any]:
    # Preserve a supplied topic as a phrase. Never manufacture a topic by
    # concatenating unrelated words from the opening of a script.
    supplied = _clean((brief or {}).get("topic"))
    primary = supplied if usable_research_topic(supplied) else ""
    instructional = re.match(r"(?i)^(?:a\s+)?(?:tutorial|guide|demonstration)\s+(?:on|about|to)\s+([^.!?\n]+)", source)
    if not primary and instructional and usable_research_topic(instructional.group(1)):
        primary = instructional.group(1).strip()
    audience = _strings([(brief or {}).get("target_audience"), (brief or {}).get("creator_intent")], limit=2)
    result = {
        "primary_topic": primary,
        "secondary_topics": _strings((brief or {}).get("viewer_promise"), limit=2),
        "entities": [],
        "audience": audience,
        "search_intents": _strings((brief or {}).get("viewer_promise"), limit=2),
        "keyword_clusters": [],
        "concept_evidence": [],
        "viewer_intent": fallback_viewer_intent(source),
        "source": "local_fallback",
        "confidence": "limited_without_gemini",
    }
    return result


def usable_research_topic(value: Any) -> bool:
    """Reject empty topics and narrative fragments before spending search quota."""
    text = _clean(value)
    words = text.split()
    if not words or len(words) > 8:
        return False
    if text.casefold() in {"emotional_relatable", "informational", "problem_solving", "how_to",
        "explanation", "comparison", "curiosity", "story_experience", "current_event", "entertainment"}:
        return False
    if re.match(r"(?i)^(?:sometimes\b|one day\b|going to\b|i\b|we\b|you[’'](?:re|ll)\b|you\s+(?:are|will|never|can|could|should)|this\s+is\b)", text):
        return False
    if re.search(r"(?i)\b(?:if|but|because|and|of|to|with|the|a|an)$", text):
        return False
    return text.casefold() not in {"video topic", "youtube video", "unknown", "unspecified"}


def refine_research_semantics(script: str, brief: dict[str, Any], previous_queries: list[dict[str, str]]) -> dict[str, Any]:
    """One bounded proposal of shorter concepts when initial searches have weak support."""
    if not gemini_client.is_available() or writer_reserve_reached():
        return {}
    source = _source_text(script, brief)
    raw = gemini_client.generate(
        prompt=("The initial YouTube searches had weak matching evidence. Propose 2-3 shorter natural search "
            "concepts grounded in the creator's meaning. Each proposed phrase MUST contain 1-3 words "
            "(excluding grammar words). Use topic labels a viewer might search, not another paraphrase "
            "of the entire sentence. Avoid copied clauses, vague emotions, invented context, "
            "and instruction for reflective quotes. Do not merely reorder the previous queries. "
            "Use compact JSON: primary_topic, secondary_topics, search_intents, keyword_clusters "
            "(array of {cluster,candidates}), concept_evidence (array of {concept,source_phrase,relationship}). "
            "Every concept needs a verbatim source_phrase and direct/paraphrase/metaphor relationship. "
            "These are proposals, not claims of search volume.\n"
            f"Previous searches: {json.dumps(previous_queries)}\nCreator source:\n{_prompt_source(script, brief)[:8000]}"),
        system="Return valid semantic JSON only.", max_tokens=1600, temperature=0.1, purpose="research")
    parsed = _parse(raw)
    return _ground_semantics(parsed, source, script=script, brief=brief) if parsed else {}


def writer_reserve_reached() -> bool:
    """Whether the request's Gemini allowance is down to the calls kept for the writer.

    Research shares one allowance with the package writer and runs first, so
    every research call (semantic analysis, its repair and refinement, search
    opportunities) stops at the reserve instead of starving the writer into the
    local fallback. Without a request allowance (scripts, tests) nothing is held back.
    The allowance is the client's request-scoped budget; it has no public reader.
    """
    budget_var = getattr(gemini_client, "_REQUEST_BUDGET", None)
    budget = budget_var.get() if budget_var is not None else None
    if budget is None:
        return False
    return int(budget.max_calls) - int(budget.calls) <= get_settings().gemini_writer_reserved_calls


def fallback_viewer_intent(source: str) -> str:
    """Viewer intent read from source wording, for when no model supplied one."""
    text = source.casefold()
    if re.search(r"\b(?:how to|tutorial|guide|steps?)\b", text):
        return "how_to"
    if re.search(r"\b(?:why|what is|explained)\b", text):
        return "explanation"
    if re.search(r"\b(?:today|latest|breaking|news)\b", text):
        return "current_event"
    if re.search(r"\b(?:feel|heart|miss|lonely|love|quote)\b", text):
        return "emotional_relatable"
    return "informational"


def _ground_semantics(
    value: dict[str, Any], source: str, *, script: str = "", brief: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Keep semantic labels tied to the creator source, not adjacent life stories.

    Semantic interpretation may abstract a phrase, but it may not introduce an
    unsupported diagnosis, history, relationship event, or audience problem.
    """

    content_source = _content_source_text(script, brief)
    quote_content = quote_is_the_content(script, brief)
    # The footage behind a quote grounds nothing: "solitary walker" became a
    # quote Short's topic, then its searches and tags. Other content may well
    # be about what is on screen, so its visuals stay anchors.
    anchors = _ground_tokens(content_source if quote_content else source)
    validated_evidence = _validated_concept_evidence(
        value.get("concept_evidence"), source,
        content_source=content_source,
        visual_source=_clean((brief or {}).get("visual_requirements")),
    )
    evidence_by_concept = {
        item["concept"].casefold(): item for item in validated_evidence
        if not (quote_content and item["source_scope"] == "visual")
    }

    def supported(item: Any) -> bool:
        clean = _clean(item)
        return bool(clean) and (
            _grounded(clean, anchors)
            or clean.casefold() in evidence_by_concept
        ) and not _introduces_unsupported_context(clean, source)

    result = dict(value)
    if not supported(result.get("primary_topic")):
        result["primary_topic"] = ""
    for field in ("secondary_topics", "entities", "audience", "search_intents"):
        result[field] = [item for item in result.get(field) or [] if supported(item)]
    clusters: list[dict[str, Any]] = []
    for cluster in result.get("keyword_clusters") or []:
        if not isinstance(cluster, dict):
            continue
        candidates = [item for item in cluster.get("candidates") or [] if supported(item)]
        if candidates:
            clusters.append({"cluster": cluster.get("cluster"), "candidates": candidates})
    result["keyword_clusters"] = clusters
    if not usable_research_topic(result.get("primary_topic")):
        # A rejected broad primary must not discard usable grounded concepts
        # already returned elsewhere in the same response.
        alternatives = [
            *(item for cluster in clusters for item in cluster.get("candidates") or []),
            *(result.get("secondary_topics") or []),
            *(item["concept"] for item in validated_evidence if item.get("source_scope") != "visual"),
        ]
        result["primary_topic"] = next((item for item in alternatives
            if usable_research_topic(item) and supported(item)
            and not re.match(r"(?i)^(?:how to|people|individuals|viewers)\b", item)), "")
    if quote_content:
        result["viewer_intent"] = "emotional_relatable"
    retained = {
        _clean(result.get("primary_topic")).casefold(),
        *(_clean(item).casefold() for field in ("secondary_topics", "entities", "audience", "search_intents") for item in result.get(field) or []),
        *(_clean(item).casefold() for cluster in clusters for item in cluster.get("candidates") or []),
    }
    # Footage-only evidence stays on record as context, so the planner and the
    # tag selector can recognise the concept it names for what it is.
    result["concept_evidence"] = [
        item for item in validated_evidence
        if item["concept"].casefold() in retained or item["source_scope"] == "visual"
    ]
    result["concept_evidence_validated"] = True
    return result


def _validated_concept_evidence(
    value: Any, source: str, *, content_source: str = "", visual_source: str = "",
) -> list[dict[str, str]]:
    """Accept semantic proof only when its quoted anchor really exists in creator input."""

    source_folded = _clean(source).casefold()
    source_tokens = _ground_tokens(source)
    result: list[dict[str, str]] = []
    seen: set[str] = set()
    for item in value or []:
        if not isinstance(item, dict):
            continue
        concept = _clean(item.get("concept"))
        phrase = _clean(item.get("source_phrase"))
        relationship = _clean(item.get("relationship")).casefold().replace(" ", "_")
        phrase_tokens = _ground_tokens(phrase)
        phrase_is_present = bool(phrase and phrase.casefold() in source_folded)
        phrase_overlap = len(phrase_tokens & source_tokens) / max(len(phrase_tokens), 1)
        key = concept.casefold()
        concept_tokens = _ground_tokens(concept) or set(unicode_words(concept, min_length=1))
        if (
            not concept or key in seen or relationship not in _EVIDENCE_RELATIONSHIPS
            or not phrase_tokens or (not phrase_is_present and phrase_overlap < 0.85)
            or _introduces_unsupported_context(concept, source)
            # A citation that exists proves the creator's phrase, not the
            # reading of it: "cryptocurrency investing" cited "Small steps
            # every day build lasting strength" as its metaphor. The concept's
            # own words must share a root with the creator's, unless it is a
            # direct reading or paraphrase of one phrase within the source.
            or not _reading_is_grounded(
                concept_tokens, source_tokens or set(unicode_words(source, min_length=1)), relationship, phrase_tokens
            )
        ):
            continue
        phrase_folded = phrase.casefold()
        visual_only = bool(
            visual_source and phrase_folded in visual_source.casefold()
            and phrase_folded not in content_source.casefold()
        )
        result.append({
            "concept": concept, "source_phrase": phrase, "relationship": relationship,
            "source_scope": "visual" if visual_only else "content",
        })
        seen.add(key)
    return result


def _introduces_unsupported_context(concept: str, source: str) -> bool:
    source_words = set(unicode_words(source, min_length=1))
    concept_words = set(unicode_words(concept, min_length=1))
    return bool((concept_words & _SOURCE_ONLY_CONTEXT_TERMS) - source_words)


def _word_root(word: str) -> str:
    """Small deterministic inflection bridge ("changing" -> "chang", "steps" -> "step"); not synonyms."""

    word = str(word or "").casefold()
    if len(word) > 5 and word.endswith("ing"):
        word = word[:-3]
        if len(word) > 2 and word[-1:] == word[-2:-1]:
            word = word[:-1]
    elif len(word) > 4 and word.endswith("ied"):
        word = word[:-3] + "y"
    elif len(word) > 4 and word.endswith("ed"):
        word = word[:-1] if word[-2:-1] == "e" else word[:-2]
    elif len(word) > 4 and word.endswith("s") and not word.endswith("ss"):
        word = word[:-1]
    return word


def _reading_is_grounded(
    concept_tokens: set[str], source_tokens: set[str], relationship: str, phrase_tokens: set[str]
) -> bool:
    """Whether a concept is the creator's own, not a reading laid over the source.

    A concept that shares a root with the source is grounded. Otherwise only a
    reading of one phrase *within* the source passes ("nostalgia" for "wish I
    could go back", "knowing your worth" for "slipped through the hands"): that
    bridge is what semantic research exists for. A reading that cites the whole
    source as a metaphor for something else ("cryptocurrency investing" for
    "Small steps every day build lasting strength") does not: a citation of
    everything anchors nothing in particular.
    """

    if _shares_source_root(concept_tokens, source_tokens):
        return True
    return relationship in _EVIDENCE_RELATIONSHIPS and bool(phrase_tokens) and phrase_tokens < source_tokens


def _shares_source_root(words: set[str], anchors: set[str]) -> bool:
    """Whether any of the words, or an inflection of one, is a creator word.

    "changing" (chang) meets "change"; "investing" meets nothing in a quote
    about small steps, however well its citation reads. A Tamil source is
    met by sound, as in _grounded.
    """

    if not words or not anchors:
        return False
    anchor_roots = {_word_root(anchor) for anchor in anchors}
    for root in {_word_root(word) for word in words}:
        if root in anchor_roots:
            return True
        if len(root) >= 5 and any(
            len(anchor) >= 5 and (anchor.startswith(root) or root.startswith(anchor)) for anchor in anchor_roots
        ):
            return True
    if any(has_tamil(anchor) for anchor in anchors):
        keys = phonetic_keys(anchors)
        return any(phonetic_match(word, keys) for word in words)
    return False


def _ground_tokens(value: str) -> set[str]:
    # Words of every script are anchors. A Latin-only pattern gave a Tamil
    # source no anchors, and a Latin-and-Tamil one a Hindi source, so every
    # concept Gemini proposed was discarded as ungrounded.
    return {word for word in unicode_words(value, min_length=3) if word not in _GROUNDING_STOPWORDS}


def _grounded(value: Any, anchors: set[str]) -> bool:
    words = _ground_tokens(_clean(value))
    if not words:
        return False
    matched = words & anchors
    if any(has_tamil(anchor) for anchor in anchors):
        # "chettinad chicken biryani" is grounded in செட்டிநாடு சிக்கன் பிரியாணி.
        keys = phonetic_keys(anchors)
        matched |= {word for word in words if phonetic_match(word, keys)}
    return len(matched) / len(words) >= 0.5


def _source_text(script: str, brief: dict[str, Any] | None) -> str:
    data = brief or {}
    parts = [
        script,
        data.get("target_audience"), data.get("viewer_promise"), data.get("unique_angle"),
        data.get("visual_requirements"), data.get("creator_intent"),
    ]
    return "\n".join(_clean(part) for part in parts if _clean(part))


def _prompt_source(script: str, brief: dict[str, Any] | None) -> str:
    """What the model reads: the content, then the footage labelled as context.

    The footage used to sit unlabelled among the creator's lines, and the
    model made "solitary walker" a quote Short's primary topic.
    """

    source = _content_source_text(script, brief)
    visual = _clean((brief or {}).get("visual_requirements"))
    if visual and visual.casefold() not in source.casefold():
        source += f"\nVisual context (presentation only; never the topic unless the creator says the video is about it): {visual}"
    return source


def quote_is_the_content(script: str, brief: dict[str, Any] | None) -> bool:
    """Whether the video's content is its quote, so that the footage beside it grounds nothing.

    A Short's quote is its content, and so is a quote the creator supplied
    for a video without a chosen long-form format. A long-form script that
    opens with a quote is about all of itself: read as the quote alone, a
    talking head's three habits were lost from its research.
    """

    data = brief or {}
    if not (_clean(data.get("exact_quote")) or _clean(data.get("on_screen_text"))):
        return False
    if is_short_video(script, data):
        return True
    provenance = data.get("field_provenance") or {}

    def stated(field: str) -> bool:
        return bool(_clean(data.get(field))) and (provenance.get(field) or {}).get("source") in (None, "creator_supplied")

    return stated("exact_quote") and not stated("video_format")


def _content_source_text(script: str, brief: dict[str, Any] | None) -> str:
    """Return subject/meaning evidence without treating supplied visuals as the topic."""

    data = brief or {}
    exact = _clean(data.get("exact_quote") or data.get("on_screen_text"))
    parts = [
        exact if quote_is_the_content(script, data) else script,
        data.get("target_audience"), data.get("viewer_promise"), data.get("unique_angle"),
        data.get("creator_intent"), data.get("factual_claims"), data.get("content_constraints"),
    ]
    return "\n".join(_clean(part) for part in parts if _clean(part))


def _strings(value: Any, *, limit: int) -> list[str]:
    values = value if isinstance(value, list) else [value]
    result: list[str] = []
    seen: set[str] = set()
    for item in values:
        text = _clean(_label(item))[:160]
        key = text.casefold()
        if text and key not in seen:
            result.append(text)
            seen.add(key)
        if len(result) >= limit:
            break
    return result


def _items(value: Any) -> list[Any]:
    # A number or true where an array belongs raised TypeError out of research;
    # a lone object stands for an array of one.
    return value if isinstance(value, list) else [value] if isinstance(value, dict) else []


def _label(item: Any) -> Any:
    # Stringified, such an object read "{'name': ...}" and grounding then
    # discarded it, losing the entity itself.
    if isinstance(item, dict):
        return next((item[key] for key in _LABEL_KEYS if isinstance(item.get(key), str)), "")
    return item if isinstance(item, (str, int, float)) and not isinstance(item, bool) else ""


def _clean(value: Any) -> str:
    return re.sub(r"\s+", " ", str(value or "")).strip()
