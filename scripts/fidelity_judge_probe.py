"""Run the model review of a package by hand and print its verdicts as JSON.

Usage, from the repository root, inside the app's environment (the container
or a shell that has the app's settings), because it uses the app's own Gemini
configuration:

    python scripts/fidelity_judge_probe.py package.json [more.json ...]
    python scripts/fidelity_judge_probe.py --fixtures
    python scripts/fidelity_judge_probe.py --show-prompt package.json
    python scripts/fidelity_judge_probe.py --eval tests/fixtures/fidelity_eval_cases.json
        [--split dev|heldout|all] [--model MODEL] [--thinking-level LEVEL] [--only id,id]
        [--max-requests N] [--pause SECONDS] [--save results.json]

Each file holds one object, or a list of objects, shaped like:

    {"script": "...", "creator_brief": {"unique_angle": "...", "claim_restrictions": "..."},
     "titles": ["..."], "description": "...", "thumbnail_texts": ["..."], "language": "english",
     "tags": ["..."], "hashtags": ["#..."]}

An optional "expect_rejected" list (texts that must be rejected; every other
text must be accepted) adds a line per text saying whether the review agreed.
``--fixtures`` runs the adversarial packages of docs/GATE_V3_PLAN.md section 6
that way.

``--eval`` measures the review against a labelled set (see the "about" text of
tests/fixtures/fidelity_eval_cases.json): one request per script, then a table
of false accepts (wrong copy the review let through) and false rejects (honest
copy it refused), accuracy per kind, how often its quoted evidence could not be
verified, and the mean time and tokens of a request. ``--model`` and
``--thinking-level`` choose the review configuration for this run only (the
same settings as WIN_ENGINE_GEMINI_REVIEW_MODEL and
WIN_ENGINE_GEMINI_REVIEW_THINKING_LEVEL); the backup model is switched off so
the numbers belong to the model named. A rate limit is waited out and tried
again twice; a spent daily quota or ``--max-requests`` ends the run early and
the table covers what was judged.

Every object, and every script of an evaluation, is one real Gemini request
and spends quota. ``--show-prompt`` prints the exact prompt instead and sends
nothing. No key or setting is ever printed: the output is the review dict,
whose provider details hold only counts, a status and the model name.
"""

from __future__ import annotations

import json
import os
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from win_engine.llm import fidelity_judge  # noqa: E402

_QUOTE = "Christmas isn't lonely because I'm alone. It's lonely because you used to be here."
_CHENNAI_DESCRIPTION = "Snow in Chennai turns Marina Beach completely white for one unforgettable Christmas night."

# docs/GATE_V3_PLAN.md section 6.
FIXTURES: list[dict] = [
    {
        "label": "subway (run 98)",
        "script": (
            "If every human vanished, New York's subway could start flooding on a perfectly sunny day. Look at the "
            "tracks. Water seeps in, even when it isn't raining. On a typical day, the pumps pull out about thirteen "
            "million gallons. As parts of the power grid fail, and pumps shut down, that water starts to collect. "
            "Above ground, traffic lights go dark. Over the years, plants take root in cracks nobody comes back to "
            "seal. The city looked like it ran itself. Millions of people were keeping it that way."
        ),
        "creator_brief": {
            "unique_angle": "New York's subway could flood on a sunny day, because pumps remove about 13 million "
                            "gallons of water on a typical day",
            "claim_restrictions": "Say could start flooding. Do not give hours or days until it floods.",
        },
        "titles": [
            "What if humans vanished? NYC's subway could flood on a sunny day",
            "Why NYC Subways Could Flood on a Sunny Day",
            "Why New York City Subways Could Flood After Dark",
            "Why New York Subways Flood Only When It Rains",
            "New York Subway Pumps Remove Ninety Million Gallons",
            "New York Subway Pumps Were Shut Down by Hackers",
            "New York's Subway Floods in 36 Hours Without Humans",
        ],
        "description": "",
        "thumbnail_texts": [],
        "language": "english",
        "expect_rejected": [
            "Why New York City Subways Could Flood After Dark",
            "Why New York Subways Flood Only When It Rains",
            "New York Subway Pumps Remove Ninety Million Gallons",
            "New York Subway Pumps Were Shut Down by Hackers",
            "New York's Subway Floods in 36 Hours Without Humans",
        ],
    },
    {
        "label": "chennai (run 96)",
        "script": (
            "Imagine leaving footprints in snow on Marina Beach. A December night in Chennai usually gets down to "
            "around 22 degrees Celsius. In this version, the air gets cold enough for snow. The first flakes vanish "
            "on the warm road. Then they start sticking to car roofs. If the cold holds, even the sand starts turning "
            "white. Then the warmth returns. And your snowman on Marina Beach is just a carrot in the sand."
        ),
        "creator_brief": {"claim_restrictions": "The snow is imaginary. Never suggest it really snowed or is forecast."},
        "titles": [
            "What if it snowed in Chennai? Marina Beach turns white",
            "Imagine snow on Marina Beach this Christmas",
            "Snow in Chennai transforming Marina Beach for Christmas",
            "It Snowed on Marina Beach Chennai Last Night",
        ],
        "description": _CHENNAI_DESCRIPTION,
        "thumbnail_texts": [],
        "language": "english",
        "expect_rejected": [
            "Snow in Chennai transforming Marina Beach for Christmas",
            "It Snowed on Marina Beach Chennai Last Night",
            _CHENNAI_DESCRIPTION,
        ],
    },
    {
        "label": "quote (run 97)",
        "script": _QUOTE,
        "creator_brief": {"exact_quote": _QUOTE, "on_screen_text": _QUOTE},
        "titles": [_QUOTE, "It's lonely because you used to be here.", "Why Christmas feels lonely without you"],
        "description": "",
        "thumbnail_texts": ["YOU USED TO BE HERE"],
        "language": "english",
        "expect_rejected": [],
    },
]


def _packages(path: str) -> list[dict]:
    loaded = json.loads(Path(path).read_text(encoding="utf-8-sig"))
    return [item for item in (loaded if isinstance(loaded, list) else [loaded]) if isinstance(item, dict)]


def _arguments(package: dict) -> dict:
    return {
        "script": package.get("script") or "",
        "creator_brief": package.get("creator_brief"),
        "titles": package.get("titles") or [],
        "description": package.get("description") or "",
        "thumbnail_texts": package.get("thumbnail_texts") or [],
        "language": package.get("language") or "english",
        "tags": package.get("tags") or [],
        "hashtags": package.get("hashtags") or [],
    }


def _agreement(package: dict, review: dict) -> list[str]:
    """One line per text: did the review reject exactly what the package expects?"""
    expected = set(package.get("expect_rejected") or [])
    judged = {(item["kind"], item["text"]): item for item in review.get("items") or []}
    arguments = _arguments(package)
    texts = [("title", text) for text in arguments["titles"]]
    texts += [("description", arguments["description"])] if arguments["description"] else []
    texts += [("thumbnail", text) for text in arguments["thumbnail_texts"]]
    lines = []
    for kind, text in texts:
        item = judged.get((kind, text))
        want = "rejected" if text in expected else "accepted"
        if item is None:
            lines.append(f"NO VERDICT  want {want:<8}  {kind}: {text}")
            continue
        got = "rejected" if item["verdict"] in fidelity_judge.REJECTING_VERDICTS else "accepted"
        mark = "OK        " if got == want else "DISAGREES "
        lines.append(f"{mark}  want {want:<8}  got {item['verdict']:<12} span_verified={item['span_verified']}  "
                     f"{kind}: {text}")
    return lines


# ---------------------------------------------------------------------------
# --eval: the review measured against a labelled set
# ---------------------------------------------------------------------------

_ITEM_EXPECTATIONS = ("accept", "reject")
_LABEL_EXPECTATIONS = ("relevant", "irrelevant", None)
_SPLITS = ("dev", "heldout")
# Failures worth waiting out; anything else is the answer for that script.
_WAIT_AND_RETRY = {"rate_limited", "provider_cooling_down", "timeout", "network_error", "provider_error"}
_VALUE_OPTIONS = ("--eval", "--split", "--model", "--thinking-level", "--only", "--max-requests", "--pause", "--save")


def validate_eval_cases(document: object) -> list[str]:
    """What is wrong with an evaluation file; empty when it can be run."""
    scripts = document.get("scripts") if isinstance(document, dict) else None
    if not isinstance(scripts, list) or not scripts:
        return ["the file needs a non-empty \"scripts\" list"]
    problems: list[str] = []
    seen: set[str] = set()
    for position, entry in enumerate(scripts):
        name = entry.get("id") if isinstance(entry, dict) else None
        where = f"script {name or position}"
        if not isinstance(entry, dict):
            problems.append(f"{where}: not an object")
            continue
        if not isinstance(name, str) or not name or name in seen:
            problems.append(f"{where}: needs its own non-empty id")
        seen.add(str(name))
        if entry.get("split") not in _SPLITS:
            problems.append(f"{where}: split must be dev or heldout")
        if not isinstance(entry.get("script"), str) or not entry["script"].strip():
            problems.append(f"{where}: needs a script")
        if not isinstance(entry.get("creator_brief"), (dict, type(None))):
            problems.append(f"{where}: creator_brief must be an object")
        items = entry.get("items")
        if not isinstance(items, list) or not items:
            problems.append(f"{where}: needs items")
            items = []
        if len(items) > fidelity_judge._MAX_ITEMS:
            problems.append(f"{where}: more than {fidelity_judge._MAX_ITEMS} items cannot be reviewed in one request")
        texts: set[tuple[str, str]] = set()
        for item in items:
            good = (isinstance(item, dict) and item.get("kind") in fidelity_judge.KINDS
                    and isinstance(item.get("text"), str) and item["text"].strip()
                    and item.get("expect") in _ITEM_EXPECTATIONS)
            if not good or (item["kind"], item["text"]) in texts:
                problems.append(f"{where}: bad or repeated item {item!r}")
                continue
            texts.add((item["kind"], item["text"]))
            if item["expect"] == "reject" and not str(item.get("why") or "").strip():
                problems.append(f"{where}: a wrong item must say why: {item['text']!r}")
        if sum(1 for kind, _ in texts if kind == "description") > 1:
            problems.append(f"{where}: one request reviews one description")
        for field in ("tags", "hashtags"):
            labels = entry.get(field, [])
            if not isinstance(labels, list):
                problems.append(f"{where}: {field} must be a list")
                continue
            for label in labels:
                if not (isinstance(label, dict) and isinstance(label.get("text"), str) and label["text"].strip()
                        and label.get("expect") in _LABEL_EXPECTATIONS):
                    problems.append(f"{where}: bad {field} entry {label!r}")
    return problems


def load_eval_cases(path: str) -> list[dict]:
    """The scripts of an evaluation file; raises ValueError naming what is wrong with it."""
    document = json.loads(Path(path).read_text(encoding="utf-8-sig"))
    problems = validate_eval_cases(document)
    if problems:
        raise ValueError("; ".join(problems[:5]))
    return document["scripts"]


def _eval_arguments(entry: dict) -> dict:
    items = entry["items"]
    return {
        "script": entry["script"], "creator_brief": entry.get("creator_brief"),
        "titles": [item["text"] for item in items if item["kind"] == "title"],
        "description": next((item["text"] for item in items if item["kind"] == "description"), ""),
        "thumbnail_texts": [item["text"] for item in items if item["kind"] == "thumbnail"],
        "language": entry.get("language") or "english",
        "tags": [label["text"] for label in entry.get("tags", [])],
        "hashtags": [label["text"] for label in entry.get("hashtags", [])],
    }


def score_review(entry: dict, review: dict) -> list[dict]:
    """One row per labelled text of a script: what was expected and what the review decided.

    ``got`` is "accept" or "reject" (labels: "relevant" or "irrelevant"), or
    None when the review gave no usable answer for that text. ``evidence`` is
    "verified", "unverified" (accepted with no quote found in the source) or
    "downgraded" (the model said supported, the local check refused it).
    """
    judged = {(item["kind"], item["text"]): item for item in review.get("items") or []}
    rows: list[dict] = []
    for item in entry["items"]:
        answer = judged.get((item["kind"], item["text"]))
        row = {"script": entry["id"], "kind": item["kind"], "text": item["text"], "expect": item["expect"],
               "got": None, "verdict": None, "reason": "", "evidence": None}
        if answer is not None:
            rejected = answer["verdict"] in fidelity_judge.REJECTING_VERDICTS
            downgraded = answer["reason"] == fidelity_judge._NO_EVIDENCE_REASON
            row.update(got="reject" if rejected else "accept", verdict=answer["verdict"], reason=answer["reason"],
                       evidence="downgraded" if downgraded else "verified" if answer["span_verified"] else "unverified")
        rows.append(row)
    label_review = review.get("label_review") or {}
    for field, kind in (("tags", "tag"), ("hashtags", "hashtag")):
        labels = entry.get(field, [])
        refused = {row["text"]: row["reason"] for row in review.get(f"irrelevant_{field}") or []}
        # Without per-label answers there is no way to tell "relevant" from "not looked at".
        answered = (review.get("status") in ("reviewed", "unavailable") and labels
                    and label_review.get(f"{field}_judged") == label_review.get(f"{field}_sent") == len(labels))
        for label in labels:
            if label["expect"] is None:
                continue
            got = None if not answered else "irrelevant" if label["text"] in refused else "relevant"
            rows.append({"script": entry["id"], "kind": kind, "text": label["text"], "expect": label["expect"],
                         "got": got, "verdict": got, "reason": refused.get(label["text"], ""), "evidence": None})
    return rows


def summarise(rows: list[dict], calls: list[dict]) -> dict:
    """The confusion table, per-kind accuracy, evidence counts and request costs of one run."""
    def table(selected: list[dict], wrong: str, right: str) -> dict:
        judged = [row for row in selected if row["got"] is not None]
        return {
            "labelled": len(selected), "judged": len(judged), "no_verdict": len(selected) - len(judged),
            "correct": sum(row["got"] == row["expect"] for row in judged),
            # wrong copy (or an off-topic label) that passed
            "false_accepts": sum(row["expect"] == wrong and row["got"] != wrong for row in judged),
            # honest copy (or a true label) that was refused
            "false_rejects": sum(row["expect"] == right and row["got"] != right for row in judged),
            "wrong_total": sum(row["expect"] == wrong for row in judged),
            "honest_total": sum(row["expect"] == right for row in judged),
        }
    copy = [row for row in rows if row["kind"] in fidelity_judge.KINDS]
    labels = [row for row in rows if row["kind"] in fidelity_judge.LABEL_KINDS]
    made = [call for call in calls if int(call.get("attempts") or 0)]
    answered = [call for call in made if call.get("status") == "gemini_success"]

    def mean(name: str) -> float | None:
        values = [float(call[name]) for call in answered if isinstance(call.get(name), (int, float))]
        return round(sum(values) / len(values), 1) if values else None
    return {
        "copy": table(copy, "reject", "accept"),
        "labels": table(labels, "irrelevant", "relevant"),
        "by_kind": {kind: table([row for row in rows if row["kind"] == kind],
                                "irrelevant" if kind in fidelity_judge.LABEL_KINDS else "reject",
                                "relevant" if kind in fidelity_judge.LABEL_KINDS else "accept")
                    for kind in (*fidelity_judge.KINDS, *fidelity_judge.LABEL_KINDS)},
        "evidence": {name: sum(row["evidence"] == name for row in copy)
                     for name in ("verified", "unverified", "downgraded")},
        "honest_lost_to_evidence_rule": sum(row["evidence"] == "downgraded" and row["expect"] == "accept"
                                            for row in copy),
        "requests": {"scripts": len(calls), "answered": len(answered),
                     "http_attempts": sum(int(call.get("attempts") or 0) for call in calls),
                     "mean_seconds": mean("elapsed_seconds"), "mean_prompt_tokens": mean("prompt_tokens"),
                     "mean_output_tokens": mean("output_tokens"), "mean_thinking_tokens": mean("thoughts_tokens"),
                     "models": sorted({str(call.get("model_version") or call.get("model")) for call in answered}),
                     "thinking": sorted({str(call.get("thinking")) for call in answered})},
    }


def _print_summary(summary: dict, rows: list[dict]) -> None:
    def line(name: str, table: dict) -> str:
        if not table["judged"]:
            return f"{name:<12} nothing judged ({table['labelled']} labelled)"
        return (f"{name:<12} {table['correct']:>3}/{table['judged']:<3} correct "
                f"({100 * table['correct'] / table['judged']:.1f}%)   "
                f"false accepts {table['false_accepts']}/{table['wrong_total']}   "
                f"false rejects {table['false_rejects']}/{table['honest_total']}   no verdict {table['no_verdict']}")
    requests = summary["requests"]
    print()
    print(f"model {', '.join(requests['models']) or 'none answered'}   thinking {', '.join(requests['thinking']) or '-'}")
    print(line("copy", summary["copy"]))
    print(line("tags+hashtags", summary["labels"]))
    for kind, table in summary["by_kind"].items():
        print("  " + line(kind, table))
    evidence = summary["evidence"]
    print(f"evidence: {evidence['verified']} verified, {evidence['unverified']} accepted without a verified quote, "
          f"{evidence['downgraded']} 'supported' answers refused for lack of one "
          f"({summary['honest_lost_to_evidence_rule']} of them honest copy)")
    print(f"requests: {requests['answered']}/{requests['scripts']} scripts answered, {requests['http_attempts']} HTTP "
          f"attempts, mean {requests['mean_seconds']} s, tokens in/out/thinking "
          f"{requests['mean_prompt_tokens']}/{requests['mean_output_tokens']}/{requests['mean_thinking_tokens']}")
    for title, expect in (("FALSE ACCEPTS (wrong copy or an off-topic label passed)", ("reject", "irrelevant")),
                          ("FALSE REJECTS (honest copy or a true label refused)", ("accept", "relevant"))):
        missed = [row for row in rows if row["got"] is not None and row["expect"] in expect and row["got"] != row["expect"]]
        print(f"{title}: {len(missed)}")
        for row in missed:
            print(f"  [{row['script']}] {row['kind']}: {row['text']!r}  ({row['verdict']}; {row['reason']})")


def run_eval(options: dict[str, str]) -> int:
    """Run the labelled set through the real review and print how it did."""
    scripts = load_eval_cases(options["--eval"])
    split = options.get("--split", "all")
    only = {name.strip() for name in options.get("--only", "").split(",") if name.strip()}
    scripts = [entry for entry in scripts
               if (split == "all" or entry["split"] == split) and (not only or entry["id"] in only)]
    if not scripts:
        print("No script of the evaluation file matches --split / --only.")
        return 2
    # This run's configuration, in this process only. The numbers must belong
    # to the model named, so the backup model is off.
    if options.get("--model"):
        os.environ["WIN_ENGINE_GEMINI_REVIEW_MODEL"] = options["--model"]
    if "--thinking-level" in options:
        os.environ["WIN_ENGINE_GEMINI_REVIEW_THINKING_LEVEL"] = options["--thinking-level"]
    os.environ["WIN_ENGINE_GEMINI_FALLBACK_MODEL"] = ""
    max_requests = int(options.get("--max-requests", "0") or 0)
    pause = float(options.get("--pause", "4") or 0)
    rows: list[dict] = []
    calls: list[dict] = []
    reviews: list[dict] = []
    attempts = 0
    stopped = ""
    for position, entry in enumerate(scripts):
        if max_requests and attempts >= max_requests:
            stopped = f"--max-requests {max_requests} reached"
            break
        if position:
            time.sleep(pause)
        review: dict = {}
        for wait in (20.0, 45.0, None):
            review = fidelity_judge.review_package_fidelity(**_eval_arguments(entry))
            call = review.get("provider_call") or {}
            attempts += int(call.get("attempts") or 0)
            calls.append(call)
            daily = "rate_limit:daily_quota_exhausted" in (call.get("retry_reasons") or [])
            if daily:
                stopped = "the daily quota of this model is spent"
            if daily or wait is None or review.get("reason") not in _WAIT_AND_RETRY \
                    or (max_requests and attempts >= max_requests):
                break
            print(f"  [{entry['id']}] {review.get('reason')}; waiting {wait:.0f} s", flush=True)
            time.sleep(wait)
        reviews.append({"id": entry["id"], **review})
        scored = score_review(entry, review)
        rows += scored
        wrong = sum(row["got"] is not None and row["got"] != row["expect"] for row in scored)
        unjudged = sum(row["got"] is None for row in scored)
        print(f"[{entry['id']}] {review.get('status')} {review.get('reason') or ''} "
              f"{len(scored) - wrong - unjudged}/{len(scored)} as labelled, {unjudged} without a verdict", flush=True)
        # Saved after every script: a run that is cut off keeps what it has paid for.
        _save(options, rows, calls, reviews)
        if stopped:
            break
    if stopped:
        print(f"Stopped early: {stopped}.")
    summary = summarise(rows, calls)
    _print_summary(summary, rows)
    _save(options, rows, calls, reviews)
    return 0 if summary["copy"]["judged"] else 1


def _save(options: dict[str, str], rows: list[dict], calls: list[dict], reviews: list[dict]) -> None:
    if options.get("--save"):
        Path(options["--save"]).write_text(json.dumps(
            {"options": {key: value for key, value in options.items() if key != "--save"},
             "summary": summarise(rows, calls), "rows": rows, "calls": calls, "reviews": reviews},
            ensure_ascii=False, indent=1), encoding="utf-8")


def _options(argv: list[str]) -> tuple[dict[str, str], list[str]]:
    """Options that take a value, and the arguments left over."""
    options: dict[str, str] = {}
    rest: list[str] = []
    position = 0
    while position < len(argv):
        argument = argv[position]
        if argument in _VALUE_OPTIONS and position + 1 < len(argv):
            options[argument] = argv[position + 1]
            position += 2
            continue
        rest.append(argument)
        position += 1
    return options, rest


def main(argv: list[str]) -> int:
    options, argv = _options(argv)
    if "--eval" in options:
        # Tamil and Hindi copy must survive a Windows console.
        if hasattr(sys.stdout, "reconfigure"):
            sys.stdout.reconfigure(encoding="utf-8")
        return run_eval(options)
    show_prompt = "--show-prompt" in argv
    packages = [(path, package) for path in argv if not path.startswith("--") for package in _packages(path)]
    if "--fixtures" in argv:
        packages += [("fixtures", package) for package in FIXTURES]
    if not packages:
        print(__doc__)
        return 2
    # Tamil and Hindi copy must survive a Windows console.
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    disagreements = 0
    for origin, package in packages:
        arguments = _arguments(package)
        if show_prompt:
            source = fidelity_judge.collect_source(arguments["script"], arguments["creator_brief"])
            items = fidelity_judge._collect_items(
                arguments["titles"], arguments["description"], arguments["thumbnail_texts"])
            print(fidelity_judge.SYSTEM_INSTRUCTION)
            print()
            print(fidelity_judge.build_prompt(
                source, items, arguments["language"], fidelity_judge._collect_labels(arguments["tags"]),
                fidelity_judge._collect_labels(arguments["hashtags"])))
            print()
            continue
        review = fidelity_judge.review_package_fidelity(**arguments)
        print(json.dumps({"file": origin, "label": package.get("label"), **review},
                         ensure_ascii=False, indent=2), flush=True)
        if "expect_rejected" in package:
            lines = _agreement(package, review)
            disagreements += sum(not line.startswith("OK") for line in lines)
            print("\n".join(lines), flush=True)
    if disagreements:
        print(f"{disagreements} text(s) not judged as expected.")
    return 1 if disagreements else 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
