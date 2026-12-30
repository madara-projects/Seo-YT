"""Round 2: the package stage driven for real, with only the Gemini HTTP request faked.

The autouse ``default_fidelity_review`` fixture (conftest) answers "all
supported" for every test that does not ask for the real judge, and the
pipeline tests of round 1 built review items in a stub, so no test sent a real
rejection, a made-up quote or an incomplete answer through the real judge and
the real gate to a verdict. This module is the shared harness for the tests
that do (``test_v3r2_realjudge_*.py`` and ``test_v3r2_golden_*.py``):

- the REAL writer path (``llm.seo_writer``), the REAL refinement, the REAL
  ``fidelity_judge.review_package_fidelity``, the REAL final gate and the REAL
  request budget (``gemini_client.request_budget``);
- one fake: ``httpx.post`` as ``gemini_client`` calls it. ``FakeGemini``
  answers as the writer model or as the reviewer model, told apart by the
  system instruction each request really carries, and records every request.

Nothing here reads ``.env`` or reaches the network (conftest refuses sockets).
The tests at the end pin the harness itself, so a change in the client that
made the fake stop seeing requests fails here first, with a clear message.
"""

from __future__ import annotations

import json
import os
import tempfile
import unittest
from contextlib import ExitStack, contextmanager
from pathlib import Path
from typing import Any, Callable, Iterator
from unittest.mock import patch

import pytest

from win_engine.analysis.creator_brief import build_creator_brief, channel_fields
from win_engine.api import routes
from win_engine.feedback.history_store import HistoryStore
from win_engine.generation.seo_generator import generate_seo_suggestions
from win_engine.llm import fidelity_judge, gemini_client, seo_writer

FIXED_TAGS = ["yt", "shorts"]
GEMINI_ENV = {"WIN_ENGINE_GEMINI_API_KEY": "test-key", "WIN_ENGINE_GEMINI_MODEL": "test"}

# Plan section 6, run 98.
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
VANISHED = "What if humans vanished? NYC's subway could flood on a sunny day"
SUNNY = "Why NYC Subways Could Flood on a Sunny Day"
HACKERS = "New York Subway Pumps Were Shut Down by Hackers"
# Honest titles Gemini really wrote for this script on 24 Dec (live run), so a
# package has five titles and the writer's "too few titles" repair is not needed.
SEEPS = "How water seeps into New York subway tracks even when it isn't raining"
NOBODY = "What if nobody came back to seal the cracks in New York City?"
EVERY_HUMAN = "What if every human vanished and New York's subway flooded on a sunny day?"
HONEST_TITLES = [VANISHED, SUNNY, SEEPS, NOBODY, EVERY_HUMAN]
SUBWAY_DESCRIPTION = (
    "If every human vanished, New York's subway could start flooding on a perfectly sunny day. Water seeps into the "
    "tunnels even when it isn't raining, and on a typical day the pumps pull out about thirteen million gallons."
)
SUBWAY_TAGS = ["new york subway", "subway flooding", "nyc subway"]
# Six consecutive words of the script with content words in them: real evidence.
SUBWAY_SPAN = "New York's subway could start flooding"


def subway_writer(titles: list[str], description: str = SUBWAY_DESCRIPTION, tags: list[str] | None = None,
                  hashtags: list[str] | None = None, lead: str | None = None) -> dict[str, Any]:
    """What the writer model answers: the JSON object ``seo_writer`` asks for.

    ``lead`` is a title of its own beside the variants (the writer keeps the
    title and five variants), so a package can lose it and still have five.
    """
    return {"title": lead or titles[0], "variants": list(titles), "description": description,
            "tags": list(tags or SUBWAY_TAGS), "hashtags": list(hashtags or ["#NewYork", "#Subway"])}


class Reply:
    """What ``httpx.post`` returns, as far as ``gemini_client`` reads it."""

    def __init__(self, text: str = "", status: int = 200) -> None:
        self.status_code = status
        self._text = text
        self.headers: dict[str, str] = {}

    @property
    def text(self) -> str:
        return self._text

    def json(self) -> dict[str, Any]:
        if self.status_code >= 400:
            return {"error": {"code": self.status_code, "message": "backend error", "status": "INTERNAL"}}
        return {"candidates": [{"content": {"parts": [{"text": self._text}]}, "finishReason": "STOP"}],
                "modelVersion": "test"}

    def raise_for_status(self) -> None:
        if self.status_code >= 400:
            import httpx

            raise httpx.HTTPStatusError("error", request=None, response=self)  # type: ignore[arg-type]


def review_items(prompt: str) -> list[dict[str, Any]]:
    """The numbered items a review request really listed: ``{"n", "kind", "text"}`` each."""
    return [json.loads(line) for line in prompt.splitlines() if line.startswith('{"n":')]


def review_labels(prompt: str, block: str) -> list[str]:
    """The tags ("TAGS") or hashtags ("HASHTAGS") a review request listed for a topic check."""
    lines = prompt.splitlines()
    begin = next((index for index, line in enumerate(lines) if line.startswith(f"=====BEGIN {block} ")), None)
    if begin is None:
        return []
    end = next(index for index in range(begin, len(lines)) if lines[index] == f"=====END {block}=====")
    return [json.loads(line) for line in lines[begin + 1:end] if line.strip()]


def answers(items: list[dict[str, Any]], span: str, *, reject: dict[str, tuple[str, str, str]] | None = None,
            omit: tuple[str, ...] = (), spans: dict[str, str] | None = None) -> list[dict[str, Any]]:
    """One answer per item: "supported" quoting ``span``, unless the text is in ``reject`` or ``omit``.

    ``reject`` maps a text to (verdict, reason, quoted span); ``spans`` gives
    another quote for one supported text.
    """
    reject, spans = reject or {}, spans or {}
    out = []
    for item in items:
        if item["text"] in omit:
            continue
        verdict, reason, quoted = reject.get(item["text"]) or (
            "supported", "The script says this.", spans.get(item["text"], span))
        out.append({"n": item["n"], "claim": "what the item says", "source_span": quoted, "reason": reason,
                    "verdict": verdict})
    return out


class FakeGemini:
    """``httpx.post`` for the Gemini endpoint.

    ``writer(n, prompt)`` and ``reviewer(n, items, prompt)`` get the number of
    earlier requests of their kind. A writer returns the JSON object (or raw
    text); a reviewer returns the list of item answers, a whole answer object,
    raw text, or a ``Reply`` (an HTTP error). With no reviewer every item is
    supported with ``span``. Every tag and hashtag listed for a topic check is
    answered "subject" unless the reviewer returned a whole object.
    """

    def __init__(self, writer: Callable[[int, str], Any] | None = None,
                 reviewer: Callable[[int, list[dict[str, Any]], str], Any] | None = None, span: str = "") -> None:
        self.writer, self.reviewer, self.span = writer, reviewer, span
        self.calls: list[dict[str, Any]] = []

    def kinds(self) -> list[str]:
        return [call["kind"] for call in self.calls]

    def count(self, kind: str) -> int:
        return self.kinds().count(kind)

    def of(self, kind: str) -> list[dict[str, Any]]:
        return [call for call in self.calls if call["kind"] == kind]

    def __call__(self, url: str, headers: dict | None = None, json: dict | None = None,  # noqa: A002
                 timeout: float | None = None) -> Reply:
        import json as json_module

        payload = json or {}
        system = (((payload.get("systemInstruction") or {}).get("parts") or [{}])[0]).get("text", "")
        prompt = payload["contents"][0]["parts"][0]["text"]
        kind = ("review" if system == fidelity_judge.SYSTEM_INSTRUCTION
                else "writer" if system == seo_writer._SYSTEM_PROMPT else "other")
        number = self.count(kind)
        self.calls.append({"kind": kind, "url": url, "system": system, "prompt": prompt, "payload": payload,
                           "key_header": (headers or {}).get("x-goog-api-key")})
        if kind == "review":
            items = review_items(prompt)
            out = self.reviewer(number, items, prompt) if self.reviewer else answers(items, self.span)
            if isinstance(out, Reply):
                return out
            if isinstance(out, list):
                out = {
                    "source_frame": "real", "items": out, "video_about": "What the script says.",
                    "tags": [{"text": label, "reason": "The video is about this.", "how": "subject"}
                             for label in review_labels(prompt, "TAGS")],
                    "hashtags": [{"text": label, "reason": "The video is about this.", "how": "subject"}
                                 for label in review_labels(prompt, "HASHTAGS")],
                }
            return Reply(out if isinstance(out, str) else json_module.dumps(out))
        if kind == "writer":
            out = self.writer(number, prompt) if self.writer else None
            if isinstance(out, Reply):
                return out
            if out is None:
                return Reply("not json")
            return Reply(out if isinstance(out, str) else json_module.dumps(out))
        return Reply("{}")


@contextmanager
def gemini(fake: FakeGemini, *, configured: bool = True) -> Iterator[FakeGemini]:
    """The fake in place of the HTTP request; a key in the environment unless ``configured`` is false."""
    with ExitStack() as stack:
        if configured:
            stack.enter_context(patch.dict(os.environ, GEMINI_ENV))
        stack.enter_context(patch.object(gemini_client.httpx, "post", side_effect=fake))
        # Backoff between retries of a failing provider must not slow the suite.
        stack.enter_context(patch("win_engine.llm.gemini_client.time.sleep"))
        gemini_client.reset_provider_health()
        try:
            yield fake
        finally:
            gemini_client.reset_provider_health()


def research_payload(store: HistoryStore, **extra: Any) -> dict[str, Any]:
    """Research with no public results: the package is written from the script and the brief alone."""
    payload = {"history_store": store, "youtube_results": [], "entity_signals": [], "top_opportunities": [],
               "upload_timing": {}, "thumbnail_intelligence": {}, "keyword_signals": [], "keyword_research": {}}
    payload.update(extra)
    return payload


def paths_with(value: Any, needle: str, prefix: str = "", *, whole: bool = False) -> list[str]:
    """Every place in a JSON-like value where a string contains ``needle`` (case ignored).

    ``whole`` finds only strings that ARE the needle: a refused title can be a
    run of words that an honest description also contains.
    """
    found: list[str] = []
    if isinstance(value, dict):
        for key, item in value.items():
            found += paths_with(item, needle, f"{prefix}.{key}", whole=whole)
    elif isinstance(value, list):
        for index, item in enumerate(value):
            found += paths_with(item, needle, f"{prefix}[{index}]", whole=whole)
    elif isinstance(value, str) and (
            " ".join(value.casefold().split()) == " ".join(needle.casefold().split()) if whole
            else needle.casefold() in value.casefold()):
        found.append(prefix)
    return found


# Where a refused title may still be named: the gate's own lists of what it refused, and the trace.
REFUSED_TITLE_PLACES = (
    ".generation_quality.rejected_candidates",
    ".generation_quality.sections.accuracy.rejected",
    ".generation_trace",
)


def leaks(package: dict[str, Any], needle: str, *, whole: bool = False) -> list[str]:
    """Places outside the gate's refusal lists and the trace where ``needle`` still appears."""
    return [path for path in paths_with(package, needle, whole=whole) if not path.startswith(REFUSED_TITLE_PLACES)]


class PackageRun:
    """One package made by the real stage: the response, the saved History payload and the requests."""

    def __init__(self, response: dict[str, Any], saved: dict[str, Any], upload_ready: dict[str, Any],
                 fake: FakeGemini) -> None:
        self.response, self.saved, self.upload_ready, self.fake = response, saved, upload_ready, fake
        self.gate: dict[str, Any] = response["generation_quality"]
        self.trace: dict[str, Any] = response["generation_trace"]

    @property
    def verdict(self) -> str:
        return str(self.gate["verdict"])

    def limiting(self) -> list[str]:
        return [item["code"] for item in self.gate["warnings"] if item.get("severity") == "warning"]

    def issue_codes(self) -> list[str]:
        return [item["code"] for item in self.gate["issues"]]

    def rejected_titles(self) -> dict[str, list[str]]:
        return {item["title"]: [issue["code"] for issue in item["issues"]]
                for item in self.gate["rejected_candidates"]}

    def shipped_lines(self) -> list[str]:
        return [str(item.get("thumbnail_text") or "") for item in self.response["title_thumbnail_packages"]]


class PipelineCase(unittest.TestCase):
    """A test case with its own database file and the package stage driven end to end."""

    def setUp(self) -> None:
        self.dir = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(self.dir.cleanup)
        self.database_path = str(Path(self.dir.name) / "r2g.db")
        self.store = HistoryStore(self.database_path)

    def run_package(self, script: str, brief_fields: dict[str, Any], *, writer: Callable[[int, str], Any] | None,
                    reviewer: Callable[[int, list[dict[str, Any]], str], Any] | None = None, span: str = "",
                    budget: int | None = None, configured: bool = True, target_channel: str = "",
                    connected: dict[str, str] | None = None, language: str = "english",
                    research: dict[str, Any] | None = None) -> PackageRun:
        fake = FakeGemini(writer=writer, reviewer=reviewer, span=span)
        brief = build_creator_brief(script=script, channel=channel_fields(target_channel, connected), **brief_fields)
        context = {"language": language, "video_language": "english", "region": "global", "creator_brief": brief}
        # The allowance one API request gets (routes._gemini_budget), or a smaller one.
        with gemini(fake, configured=configured), gemini_client.request_budget(max_calls=budget):
            response = generate_seo_suggestions(
                script, research_payload(self.store, **(research or {})), context=context)
        saved = self.store.history_run(response["history_run_id"])["package"]
        # What POST /analyze adds on the way out: the description joined with the channel footer.
        upload_ready = routes._upload_ready(response, self.database_path)
        return PackageRun(response, saved, upload_ready, fake)

    # ---- what every package must satisfy ---------------------------------

    def assert_fixed_tags_last(self, run: PackageRun) -> None:
        for name, package in (("response", run.response), ("saved", run.saved)):
            tags = list(package["tags"])
            self.assertEqual(tags[-2:], FIXED_TAGS, f"{name}: {tags}")
            self.assertEqual((tags.count("yt"), tags.count("shorts")), (1, 1), f"{name}: {tags}")
            for language_package in (package.get("multilang") or {}).values():
                self.assertEqual(list(language_package["tags"])[-2:], FIXED_TAGS, name)

    def assert_saved_matches_response(self, run: PackageRun) -> None:
        """History shows the package the creator received, not an earlier stage's."""
        for field in ("title", "title_variants", "description", "tags", "hashtags", "title_thumbnail_packages",
                      "title_optimization", "ab_test_pack", "multilang", "upload_checklist"):
            self.assertEqual(run.saved[field], run.response[field], field)
        for field in ("verdict", "summary", "sections", "issues", "warnings", "rejected_candidates",
                      "accepted_candidates", "rules_version"):
            self.assertEqual(run.saved["generation_quality"][field], run.gate[field], field)
        self.assertEqual(run.saved["generation_trace"].get("fidelity_review"), run.trace.get("fidelity_review"))

    def assert_requests(self, run: PackageRun, *, writer: int, review: int, other: int = 0) -> None:
        """The HTTP requests really made, by kind, and what the trace says about the review."""
        self.assertEqual(
            {"writer": run.fake.count("writer"), "review": run.fake.count("review"), "other": run.fake.count("other")},
            {"writer": writer, "review": review, "other": other}, run.fake.kinds())
        for call in run.fake.calls:
            self.assertEqual(call["key_header"], "test-key")
            self.assertIn("generativelanguage.googleapis.com", call["url"])


@pytest.mark.real_fidelity_review
class HarnessTests(PipelineCase):
    """The harness sees what it claims to see."""

    def test_the_real_judge_is_in_place_and_the_fake_tells_the_requests_apart(self):
        # Not the conftest stand-in: the function the app ships.
        self.assertEqual(fidelity_judge.review_package_fidelity.__module__, "win_engine.llm.fidelity_judge")
        run = self.run_package(SUBWAY, SUBWAY_BRIEF, writer=lambda n, prompt: subway_writer(HONEST_TITLES),
                               span=SUBWAY_SPAN)
        self.assertEqual(run.response["generation_source"], "gemini")
        self.assertGreaterEqual(run.fake.count("writer"), 1)
        self.assertEqual(run.fake.count("review"), 1)
        self.assertEqual(run.fake.count("other"), 0, [call["system"][:80] for call in run.fake.of("other")])
        review = run.fake.of("review")[0]
        # The review request really listed the copy that shipped.
        listed = {(item["kind"], item["text"]) for item in review_items(review["prompt"])}
        self.assertIn(("title", run.response["title"]), listed)
        self.assertTrue(any(kind == "description" for kind, _ in listed))
        self.assertIn(SUBWAY.split(". ")[0], review["prompt"])
        self.assertEqual(run.trace["fidelity_review"]["status"], "reviewed")
        self.assertEqual(run.trace["fidelity_review"]["requests"], 1)

    def test_the_request_budget_is_the_clients_own(self):
        with gemini(FakeGemini()) as fake, gemini_client.request_budget(max_calls=1):
            self.assertEqual(gemini_client.generate("first"), "{}")
            self.assertFalse(gemini_client.generate("second"))
            self.assertEqual(gemini_client.last_generation_diagnostic().get("failure_category"),
                             "request_budget_exhausted")
        self.assertEqual(fake.kinds(), ["other"])

    def test_answers_and_label_parsing(self):
        prompt = fidelity_judge.build_prompt(
            fidelity_judge.collect_source(SUBWAY, {"claim_restrictions": "Say could."}),
            [{"kind": "title", "text": VANISHED}, {"kind": "description", "text": SUBWAY_DESCRIPTION}],
            "english", ["new york subway"], ["#Subway"])
        items = review_items(prompt)
        self.assertEqual([(item["n"], item["kind"]) for item in items], [(1, "title"), (2, "description")])
        self.assertEqual(review_labels(prompt, "TAGS"), ["new york subway"])
        self.assertEqual(review_labels(prompt, "HASHTAGS"), ["#Subway"])
        out = answers(items, SUBWAY_SPAN, reject={VANISHED: ("contradicted", "No.", "")}, omit=(SUBWAY_DESCRIPTION,))
        self.assertEqual([(row["n"], row["verdict"]) for row in out], [(1, "contradicted")])

    def test_leaks_ignores_only_the_refusal_lists_and_the_trace(self):
        package = {"title": "A Hackers title", "generation_trace": {"x": "hackers"},
                   "generation_quality": {"rejected_candidates": [{"title": "hackers"}], "summary": "about hackers",
                                          "sections": {"accuracy": {"rejected": [{"text": "HACKERS"}]}}}}
        self.assertEqual(leaks(package, "hackers"), [".title", ".generation_quality.summary"])
        self.assertEqual(leaks(package, "a hackers  TITLE", whole=True), [".title"])
        self.assertEqual(leaks(package, "hackers", whole=True), [])
