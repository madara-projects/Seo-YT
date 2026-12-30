"""Does the Opportunity Score track the creator's own published results?

A saved package's Opportunity Score is compared with what its published video
did, but only against comparable packages: the same format and language, each
video ownership-verified, each measured at the same completed snapshot window
(evidence_policy's rules). A window is whole Pacific days, so its hours differ
from video to video ("24h" covers 24 to 48). The outcome compared is the one
history_store.window_outcome gives the group's format: a Short's total views
in the window, once the window is known to cover at least 24 hours (dividing a
Short's views by its covered hours ranked it higher only because its window
was shorter), and a long video's views per covered day. A video whose coverage
is unknown is left out on either measure. Within a group the packages above
the group's median score are compared with those below it, and a Spearman rank
correlation is reported once a group is large enough. A group holds one
format, so a Short is never compared with a long video.

Whatever it finds is an association between a local heuristic and past views,
not a cause, and not a prediction of views.
"""

from __future__ import annotations

import math
from statistics import median
from typing import Any

from win_engine.feedback.evidence_policy import (
    EARLY_SIGNAL_MIN_SAMPLES,
    MATURE_SNAPSHOT_WINDOWS,
    evidence_level,
    sample_is_eligible,
    verified_for_another_channel,
    verified_ownership,
)
from win_engine.feedback.history_store import (
    MEASURE_LABELS, MEASURE_MIXED, MEASURE_PER_COVERED_DAY, MEASURE_REASONS, MEASURE_WINDOW_TOTAL,
    MIN_COMPARABLE_WINDOW_HOURS, HistoryStore, comparable_format, comparison_measure, known_filter,
    snapshot_covered_hours, views_per_covered_day, window_outcome,
)

# A correlation weaker than this is never called a relationship, however many
# videos there are.
MIN_ASSOCIATION = 0.3
_EXCLUSION_REASONS = (
    "not_ownership_verified", "missing_format_or_language", "score_not_measured", "no_completed_snapshot",
    "coverage_unknown", "window_under_24_hours",
)
_VERDICT_LABELS = {
    "insufficient_evidence": "Not enough comparable videos yet",
    "no_clear_relationship": "No clear relationship",
    "higher_scores_did_better": "Higher scores did better",
    "lower_scores_did_better": "Lower scores did better",
}
# Each says what past videos showed. None is a forecast: "keep" does not promise
# views for a high score, and "retire" does not say a package will do badly.
_RECOMMENDATIONS = {
    "keep": (
        "Keep the score as a rough guide, and keep checking it as more videos mature. "
        "It went with more views in your past videos; it is not a forecast for the next one."
    ),
    "recalibrate": (
        "Recalibrate the score: its weights did not separate your better and worse results. "
        "Treat it as a checklist of inputs rather than a ranking until it is reweighted."
    ),
    "retire": "Retire the score as a ranking: in your own results it did not point to the videos that did better.",
}
CAVEATS = (
    "This is an association in your own past videos, not causation: topics, timing and packaging also differ between videos.",
    "The Opportunity Score is a local heuristic, not a prediction of views.",
    "Only packages in the same format and language, measured at the same completed window, are compared.",
)
# With nothing compared there is no measure to name, so the method is stated.
_METHOD_CAVEAT = (
    f"Shorts are compared on {MEASURE_LABELS[MEASURE_WINDOW_TOTAL]}, once it is known to cover at least "
    f"{MIN_COMPARABLE_WINDOW_HOURS:g} hours, and long-form videos on {MEASURE_LABELS[MEASURE_PER_COVERED_DAY]}; "
    "the two are never compared with each other."
)
# The "outcome" key's value for each measure. The per-covered-day one is the
# value this key always had, and is still what long-form videos are compared on.
_OUTCOME_KEYS = {
    MEASURE_WINDOW_TOTAL: "total_views_at_completed_window",
    MEASURE_PER_COVERED_DAY: "views_per_covered_day_at_completed_window",
    MEASURE_MIXED: "each_formats_own_measure_at_completed_window",
}


def opportunity_score_calibration(history_store: HistoryStore, snapshot_window: str | None = None) -> dict[str, Any]:
    """The calibration for one window: the one asked for, else the one with the most comparable videos."""
    if snapshot_window is not None and snapshot_window not in MATURE_SNAPSHOT_WINDOWS:
        raise ValueError("Calibration requires a 24h, 7d, or 28d evidence window.")
    channel_id = history_store.connected_channel_id()
    # As in learning_summary and cohort_analytics, a link verified for a channel
    # that is not connected now is that channel's: it is neither considered nor
    # reported as excluded here (it stays verified, and counts again once its
    # channel is reconnected).
    links = [
        link for link in history_store.published_video_links_list()
        if not verified_for_another_channel(link, connected_channel_id=channel_id)
    ]
    labels = _package_labels(history_store)
    collected = {
        window: _collect(history_store, links, labels, window, channel_id) for window in MATURE_SNAPSHOT_WINDOWS
    }
    # Ties go to the longer window: a more mature outcome.
    chosen = snapshot_window or max(
        MATURE_SNAPSHOT_WINDOWS, key=lambda window: (len(collected[window][0]), MATURE_SNAPSHOT_WINDOWS.index(window))
    )
    samples, excluded = collected[chosen]
    result = calibrate_opportunity_score(samples, snapshot_window=chosen)
    result["windows"] = {window: len(collected[window][0]) for window in MATURE_SNAPSHOT_WINDOWS}
    result["excluded"] = excluded
    result["links_considered"] = len(links)
    result["breakdown_stored_count"] = sum(1 for sample in samples if sample.get("breakdown_stored"))
    return result


def calibrate_opportunity_score(samples: list[dict[str, Any]], *, snapshot_window: str) -> dict[str, Any]:
    """Compare scores with outcomes within each comparable group, and say what that allows."""
    groups: dict[tuple[str, str], list[dict[str, Any]]] = {}
    for sample in samples:
        groups.setdefault((str(sample["format"]), str(sample["language"])), []).append(sample)
    group_results = [_group_result(fmt, language, members) for (fmt, language), members in sorted(groups.items())]
    compared = [group for group in group_results if group["spearman_rho"] is not None]
    compared_size = sum(group["sample_size"] for group in compared)
    largest = max((group["sample_size"] for group in group_results), default=0)
    # The measure of the groups listed: one measure when every group is of
    # Shorts or none is, else each format's own. None when nothing was compared.
    measure = comparison_measure([group["format"] for group in group_results]) if group_results else None
    # The verdict rests only on the groups large enough for a correlation, so
    # its sentence names their measure, which small groups do not change.
    verdict_measure = comparison_measure([group["format"] for group in compared]) if compared else None

    rho = threshold = margin = None
    if not compared:
        status = "insufficient_evidence"
    else:
        # Each group's correlation, weighted by its size: groups are never pooled.
        # A rank correlation has no unit, so a group of Shorts ranked on totals
        # and a long-form group ranked per covered day can share this mean
        # without any Short being compared with a long video.
        rho = round(sum(group["spearman_rho"] * group["sample_size"] for group in compared) / compared_size, 3)
        # A group of n videos is within chance below about 1.96 / sqrt(n - 1); the
        # weighted mean of several groups has the combined error, wider than one
        # group of the same total would have.
        margin = 1.96 * math.sqrt(sum(
            (group["sample_size"] / compared_size) ** 2 / (group["sample_size"] - 1) for group in compared
        ))
        threshold = round(max(MIN_ASSOCIATION, margin), 3)
        directions = {group["direction"] for group in compared}
        if rho >= threshold and directions == {"higher"}:
            status = "higher_scores_did_better"
        elif rho <= -threshold and directions == {"lower"}:
            status = "lower_scores_did_better"
        else:
            status = "no_clear_relationship"

    level = evidence_level(compared_size)
    recommendation = _recommendation(status, level.key, rho, margin)
    return {
        "status": status,
        "verdict_label": _VERDICT_LABELS[status],
        "interpretation": "association_not_causation",
        "snapshot_window": snapshot_window,
        # What the groups listed were compared on (see window_outcome); each
        # group repeats its own measure.
        "comparison_measure": measure,
        "comparison_measure_label": MEASURE_LABELS.get(measure or ""),
        "comparison_measure_reason": MEASURE_REASONS.get(measure or ""),
        "outcome": _OUTCOME_KEYS.get(measure or ""),
        "outcome_label": _outcome_label(measure, snapshot_window),
        "sample_size": len(samples),
        "compared_sample_size": compared_size,
        "minimum_group_samples": EARLY_SIGNAL_MIN_SAMPLES,
        "evidence_level": level.key if compared else "display_only",
        "confidence_label": level.label if compared else "Collecting evidence",
        "spearman_rho": rho,
        "association_threshold": threshold,
        "groups": group_results,
        "recommendation": recommendation,
        "recommendation_text": _RECOMMENDATIONS.get(recommendation or ""),
        "summary": _summary(status, rho, compared_size, level.key, snapshot_window, verdict_measure, measure),
        "needed": _needed(status, largest, level.key, snapshot_window),
        "caveats": _caveats(measure),
    }


def _outcome_label(measure: str | None, window: str) -> str | None:
    """The heading for the groups' figures: the measure they were compared on, at which window."""
    if measure == MEASURE_WINDOW_TOTAL:
        return f"Total views in the completed {window} window"
    if measure == MEASURE_PER_COVERED_DAY:
        return f"Views per covered day at the completed {window} window"
    if measure == MEASURE_MIXED:
        return (
            f"Shorts on total views and long-form videos on views per covered day, at the completed {window} window"
        )
    return None


def _measure_phrase(measure: str) -> str:
    """The measure as the summary sentence names it."""
    if measure == MEASURE_MIXED:
        return (
            f"{MEASURE_LABELS[MEASURE_MIXED]} ({MEASURE_LABELS[MEASURE_WINDOW_TOTAL]} for Shorts, "
            f"{MEASURE_LABELS[MEASURE_PER_COVERED_DAY]} for long-form videos)"
        )
    return MEASURE_LABELS[measure]


def _caveats(measure: str | None) -> list[str]:
    # The last caveat says how views were compared and why, in history_store's
    # words for the measure that was used.
    return [*CAVEATS, MEASURE_REASONS.get(measure or "", _METHOD_CAVEAT)]


def spearman_rho(xs: list[float], ys: list[float]) -> float | None:
    """Spearman's rank correlation with average ranks for ties, or None when it is undefined."""
    if len(xs) != len(ys) or len(xs) < 3:
        return None
    x_ranks, y_ranks = _ranks(xs), _ranks(ys)
    x_mean, y_mean = sum(x_ranks) / len(x_ranks), sum(y_ranks) / len(y_ranks)
    covariance = sum((x - x_mean) * (y - y_mean) for x, y in zip(x_ranks, y_ranks))
    x_spread = sum((x - x_mean) ** 2 for x in x_ranks)
    y_spread = sum((y - y_mean) ** 2 for y in y_ranks)
    if not x_spread or not y_spread:
        return None
    return round(covariance / math.sqrt(x_spread * y_spread), 4)


def _ranks(values: list[float]) -> list[float]:
    order = sorted(range(len(values)), key=lambda index: values[index])
    ranks = [0.0] * len(values)
    start = 0
    while start < len(order):
        end = start
        while end + 1 < len(order) and values[order[end + 1]] == values[order[start]]:
            end += 1
        for position in range(start, end + 1):
            ranks[order[position]] = (start + end) / 2 + 1
        start = end + 1
    return ranks


def _outcome(sample: dict[str, Any], measure: str) -> float:
    """A sample's value on its group's measure."""
    # _collect sets comparison_value with window_outcome, and has already left
    # out a video that has none.
    value = sample.get("comparison_value")
    if value is not None:
        return float(value)
    # Samples given directly: a Short's total is its outcome. A long video's is
    # its views per covered day, and one that leaves that out is taken as
    # already on one footing with the others.
    per_day = None if measure == MEASURE_WINDOW_TOTAL else sample.get("views_per_covered_day")
    return float(sample["views"] if per_day is None else per_day)


def _half(members: list[dict[str, Any]], measure: str) -> dict[str, Any]:
    """One half of a group: the median it is compared on, beside its raw and per-covered-day medians."""
    per_day = [float(m["views_per_covered_day"]) for m in members if m.get("views_per_covered_day") is not None]
    return {
        "sample_size": len(members),
        # The raw window total. It is the compared value for Shorts; for long
        # videos it is for display only, because their windows differ in length.
        "median_views": median([float(m["views"]) for m in members]) if members else None,
        # The compared value for long videos; for Shorts a figure only, which
        # favours a shorter window. None when a member's coverage was not given
        # (samples passed in directly).
        "median_views_per_covered_day": round(median(per_day), 2) if per_day and len(per_day) == len(members) else None,
        # The median the two halves are compared on, on the group's measure.
        "comparison_median": round(median([_outcome(m, measure) for m in members]), 2) if members else None,
    }


def _group_result(fmt: str, language: str, members: list[dict[str, Any]]) -> dict[str, Any]:
    # A group is one format, so its measure is never the mixed one.
    measure = comparison_measure([fmt])
    scores = [float(member["opportunity_score"]) for member in members]
    median_score = median(scores)
    higher = [m for m in members if float(m["opportunity_score"]) > median_score]
    lower = [m for m in members if float(m["opportunity_score"]) < median_score]
    enough = len(members) >= EARLY_SIGNAL_MIN_SAMPLES
    rho = spearman_rho(scores, [_outcome(m, measure) for m in members]) if enough else None
    higher_median = median([_outcome(m, measure) for m in higher]) if higher else None
    lower_median = median([_outcome(m, measure) for m in lower]) if lower else None
    direction = None
    if higher_median is not None and lower_median is not None:
        direction = "higher" if higher_median > lower_median else "lower" if higher_median < lower_median else "tie"
    return {
        "format": fmt,
        "language": language,
        "sample_size": len(members),
        "enough_samples": enough,
        "comparison_measure": measure,
        "comparison_measure_label": MEASURE_LABELS[measure],
        "median_score": round(median_score, 2),
        "higher_scoring": _half(higher, measure),
        "lower_scoring": _half(lower, measure),
        "spearman_rho": rho,
        # Groups with too few videos show their medians but take no part in the verdict.
        "direction": direction if rho is not None else None,
    }


def _recommendation(status: str, level: str, rho: float | None, margin: float | None) -> str | None:
    # A recommendation needs at least moderate evidence; an early signal only reports.
    if status == "insufficient_evidence" or level in {"display_only", "early_signal"} or rho is None or margin is None:
        return None
    if status == "higher_scores_did_better":
        return "keep"
    if status == "lower_scores_did_better":
        return "retire"
    # Missing the threshold is not proof the score is useless: it is retired only
    # when even the correlation plus its margin stays below a useful association.
    return "retire" if rho + margin < MIN_ASSOCIATION else "recalibrate"


# What "did better" means on each measure, for the sentence that says nothing could be compared yet.
_MORE_OF = {
    MEASURE_WINDOW_TOTAL: f"more {MEASURE_LABELS[MEASURE_WINDOW_TOTAL]}",
    MEASURE_PER_COVERED_DAY: f"more {MEASURE_LABELS[MEASURE_PER_COVERED_DAY]}",
    MEASURE_MIXED: (
        f"more views on {MEASURE_LABELS[MEASURE_MIXED]} ({MEASURE_LABELS[MEASURE_WINDOW_TOTAL]} for Shorts, "
        f"{MEASURE_LABELS[MEASURE_PER_COVERED_DAY]} for long-form videos)"
    ),
}


def _summary(
    status: str, rho: float | None, compared: int, level: str, window: str, measure: str | None,
    listed_measure: str | None = None,
) -> str:
    # `measure` is that of the groups behind the verdict: None when there are none.
    # `listed_measure` is that of every group listed, which names what the
    # videos would be compared on when no group is large enough yet: a
    # long-form group is waiting on views per covered day, not on "views".
    if status == "insufficient_evidence" or measure is None:
        return (
            "There are not yet enough comparable published videos to tell whether higher Opportunity Scores "
            f"went with {_MORE_OF.get(listed_measure or '', 'more views')}, so no association is claimed."
        )
    described = {
        "higher_scores_did_better": "higher-scoring packages went with more views",
        "lower_scores_did_better": "lower-scoring packages went with more views",
        "no_clear_relationship": "the score did not consistently separate videos with more and fewer views",
    }[status]
    early = " This is an early signal only." if level == "early_signal" else ""
    return (
        f"In {compared} comparable video(s) measured at the completed {window} window, {described}, compared on "
        f"{_measure_phrase(measure)} (rank correlation {rho:+.2f}). This is an association, not causation.{early}"
    )


def _needed(status: str, largest: int, level: str, window: str) -> str | None:
    if status == "insufficient_evidence":
        return (
            f"Needs at least {EARLY_SIGNAL_MIN_SAMPLES} published videos with different scores in one format and language "
            f"group, each linked to its saved package, ownership-verified, and with a completed {window} snapshot "
            f"whose covered hours are known (at least {MIN_COMPARABLE_WINDOW_HOURS:g} for a Short). "
            f"The largest group has {largest}."
        )
    if level == "early_signal":
        return "A keep, recalibrate or retire recommendation needs at least 10 comparable videos."
    return None


def _package_labels(history_store: HistoryStore) -> dict[int, tuple[str, bool]]:
    """Each package's opportunity label, and whether it stored a score breakdown."""
    with history_store._connect() as connection:
        rows = connection.execute(
            """SELECT id, opportunity_label,
                      CASE WHEN json_valid(payload_json)
                           THEN json_extract(payload_json, '$.opportunity_gap_analysis.opportunity_score.breakdown.version') END
               FROM analysis_runs"""
        ).fetchall()
    return {int(row[0]): (str(row[1] or ""), bool(row[2])) for row in rows}


def _collect(
    history_store: HistoryStore, links: list[dict[str, Any]], labels: dict[int, tuple[str, bool]], window: str,
    channel_id: str | None,
) -> tuple[list[dict[str, Any]], dict[str, int]]:
    """The eligible samples at one window, and why each other link was left out.

    `links` holds no link verified for another channel, so not_ownership_verified
    counts only links that were never verified. Each sample carries the measure
    its format is compared on and its value on it (history_store.window_outcome).
    """
    samples: list[dict[str, Any]] = []
    excluded = dict.fromkeys(_EXCLUSION_REASONS, 0)
    for link in links:
        comparable = link.get("comparable_metadata") if isinstance(link.get("comparable_metadata"), dict) else {}
        policy_link = dict(link)
        policy_link["format"] = comparable_format(comparable.get("format") or link.get("format")) or "unknown"
        policy_link["language"] = known_filter(comparable.get("language") or link.get("language")) or "unknown"
        label, breakdown_stored = labels.get(int(link.get("analysis_run_id") or 0), ("", False))
        score = link.get("package_opportunity_score")
        if not verified_ownership(policy_link, connected_channel_id=channel_id):
            excluded["not_ownership_verified"] += 1
            continue
        if "unknown" in (policy_link["format"], policy_link["language"]):
            excluded["missing_format_or_language"] += 1
            continue
        # An unmeasured score was once stored as 0; the label says it never was one.
        if score is None or label.upper() == "UNMEASURED":
            excluded["score_not_measured"] += 1
            continue
        snapshot = history_store.completed_evidence_snapshot(str(link.get("youtube_video_id") or ""), window)
        if not sample_is_eligible(policy_link, snapshot, expected_window=window, connected_channel_id=channel_id):
            excluded["no_completed_snapshot"] += 1
            continue
        covered_hours = snapshot_covered_hours(snapshot, link.get("published_at"))
        per_day = views_per_covered_day(snapshot["views"], covered_hours)
        if per_day is None:
            # Taking an unknown span as the window's name is the error this
            # avoids. A Short's total needs the span too: only a window known
            # to cover a full day holds the burst its views arrive in.
            excluded["coverage_unknown"] += 1
            continue
        # A Short on its window's total, a long video per covered day.
        measure = comparison_measure([policy_link["format"]])
        value = window_outcome(snapshot["views"], covered_hours, measure)
        if value is None:
            # Coverage is known here, so this is a Short whose window is known
            # to cover less than a day: its total is not a full first day's.
            excluded["window_under_24_hours"] += 1
            continue
        samples.append({
            "analysis_run_id": link.get("analysis_run_id"),
            "youtube_video_id": link.get("youtube_video_id"),
            "opportunity_score": float(score),
            "views": float(snapshot["views"]),
            "covered_hours": covered_hours,
            "views_per_covered_day": per_day,
            "comparison_measure": measure,
            "comparison_value": value,
            "format": policy_link["format"],
            "language": policy_link["language"],
            "breakdown_stored": breakdown_stored,
        })
    return samples, excluded
