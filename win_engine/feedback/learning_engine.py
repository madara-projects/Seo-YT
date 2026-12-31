from __future__ import annotations

from typing import Any

# What every score in this module is. The title score is computed from the
# title's wording alone, before upload and without any view data; in this
# tool's own linked videos it did not track views (GATE_V3_PLAN section 1), so
# nothing here may be worded as a win, a prediction or a record of performance.
WORDING_HEURISTIC_BASIS = "wording_heuristic_ranking"
WORDING_HEURISTIC_LABEL = "Wording-heuristic ranking: computed from title wording only, never from views."
WORDING_HEURISTIC_NOTE = (
    "The title-wording score is this tool's own heuristic. It is not a CTR prediction, not a views prediction "
    "and not a record of what performed on your channel."
)


def build_feedback_package(
    seo_package: dict[str, Any],
    research: dict[str, Any],
    learning_summary: dict[str, Any],
    internal_scorecard: dict[str, Any],
) -> dict[str, Any]:
    """Compare this package's wording scores with earlier runs' scores.

    Nothing here reads a published video's results. ``winning_patterns`` and
    ``learning_engine`` keep their response names for compatibility, and each
    says in its own fields that it ranks the tool's wording heuristic.
    ``ctr_prediction`` likewise keeps its name; ``title_wording_score`` is the
    same content under the name that says what it is.
    """

    scored_variants = seo_package.get("title_optimization", {}).get("scored_variants", [])
    best_variant = scored_variants[0] if scored_variants else {"title": seo_package["title"], "score": 0}
    winning_titles = learning_summary.get("winning_titles", [])
    angle_effectiveness = learning_summary.get("angle_effectiveness", [])

    title_wording_score = _ctr_prediction(best_variant, seo_package)
    winning_patterns = _winning_patterns(angle_effectiveness, winning_titles)
    ab_test_pack = _ab_test_pack(scored_variants, seo_package["title"])
    performance_sync = _performance_sync(research, seo_package, internal_scorecard)
    historical_comparison = _historical_comparison(best_variant, seo_package, internal_scorecard)

    return {
        "performance_sync": performance_sync,
        "learning_engine": {
            "basis": WORDING_HEURISTIC_BASIS,
            "label": WORDING_HEURISTIC_LABEL,
            "performance_evidence": False,
            "note": (
                "angle_effectiveness lists each angle's average title-wording score across earlier runs. "
                + WORDING_HEURISTIC_NOTE
            ),
            "current_angle": seo_package["content_angle"],
            # Average title-wording score per angle; the name is historical.
            "angle_effectiveness": angle_effectiveness,
            "retention_pattern": learning_summary.get("retention_pattern", []),
            "recent_runs": learning_summary.get("recent_runs", []),
        },
        "winning_patterns": winning_patterns,
        # Same content twice: the old name is kept for existing readers.
        "ctr_prediction": title_wording_score,
        "title_wording_score": dict(title_wording_score),
        "ab_test_pack": ab_test_pack,
        "internal_scorecard": internal_scorecard,
        "historical_comparison": historical_comparison,
    }


def _ctr_prediction(
    best_variant: dict[str, Any],
    seo_package: dict[str, Any],
) -> dict[str, Any]:
    """The lead title's wording score, under its historical name.

    It is a wording heuristic and nothing else: no click-through rate and no
    view count is predicted, and every text in the result says so.
    """
    quality_score = round(float(best_variant.get("score") or 0), 1)
    return {
        "kind": "title_wording_heuristic",
        "is_prediction": False,
        # A grade of the wording against this tool's own checklist only.
        "label": "STRONG" if quality_score >= 8 else "WORKABLE" if quality_score >= 6 else "WEAK",
        "label_meaning": (
            "Grades the title's wording against this tool's own checklist. It is not a CTR prediction "
            "and not a views prediction."
        ),
        "title_quality_score": quality_score,
        # The same number under the name that says what it is.
        "title_wording_score": quality_score,
        "actual_ctr_percent": None,
        "confidence": "PRE-PUBLICATION",
        # The YouTube Analytics API reports neither impressions nor CTR.
        "expected_band": (
            "No CTR or views band is predicted. Actual CTR is shown only in YouTube Studio; this app cannot read it."
        ),
        "reason": (
            "Title-wording heuristic only. This is not a CTR prediction and not a views prediction: "
            "the score is computed from the wording before upload, without any view data."
        ),
    }


# A "recurring" pattern needs recurrence: one earlier run is not a pattern.
_MIN_RUNS_FOR_PATTERN = 5
_MIN_RUNS_PER_ANGLE = 3


def _winning_patterns(
    angle_effectiveness: list[dict[str, Any]],
    winning_titles: list[dict[str, Any]],
) -> dict[str, Any]:
    total_runs = sum(int(row.get("run_count") or 0) for row in angle_effectiveness)
    # The list is ordered by average score, so a one-run angle can top it; it
    # is skipped rather than allowed to hide the best angle that has recurred.
    leader = next(
        (row for row in angle_effectiveness if int(row.get("run_count") or 0) >= _MIN_RUNS_PER_ANGLE), None
    )
    labels = {
        "basis": WORDING_HEURISTIC_BASIS,
        "label": WORDING_HEURISTIC_LABEL,
        "performance_evidence": False,
    }
    if total_runs < _MIN_RUNS_FOR_PATTERN or leader is None:
        return {
            **labels,
            "best_angle_so_far": "UNKNOWN",
            "best_title_so_far": "",
            "highest_scored_angle": None,
            "highest_scored_title": None,
            "sample_size": total_runs,
            "observation": (
                f"{WORDING_HEURISTIC_LABEL} Not enough runs yet to rank angles by title-wording score "
                f"({total_runs} analysed run(s); at least {_MIN_RUNS_FOR_PATTERN} are needed, with "
                f"{_MIN_RUNS_PER_ANGLE} for the leading angle). {WORDING_HEURISTIC_NOTE}"
            ),
        }
    best_angle = leader["content_angle"]
    best_title = winning_titles[0]["title"] if winning_titles else ""
    return {
        **labels,
        # Historical names: the angle and title with the highest wording score,
        # which is not the angle or title that got the most views.
        "best_angle_so_far": best_angle,
        "best_title_so_far": best_title,
        "highest_scored_angle": best_angle,
        "highest_scored_title": best_title or None,
        "sample_size": total_runs,
        "observation": (
            f"{WORDING_HEURISTIC_LABEL} Across {total_runs} analysed runs, {best_angle} has the highest average "
            f"title-wording score among angles used at least {_MIN_RUNS_PER_ANGLE} times. {WORDING_HEURISTIC_NOTE}"
        ),
    }


def _ab_test_pack(scored_variants: list[dict[str, Any]], fallback_title: str) -> dict[str, str]:
    if len(scored_variants) >= 2:
        return {
            "variation_a": scored_variants[0]["title"],
            "variation_b": scored_variants[1]["title"],
        }
    return {
        "variation_a": fallback_title,
        "variation_b": fallback_title,
    }


def _performance_sync(
    research: dict[str, Any],
    seo_package: dict[str, Any],
    internal_scorecard: dict[str, Any],
) -> dict[str, Any]:
    youtube_results = research.get("youtube_results", [])
    top_views = max((int(item.get("view_count") or 0) for item in youtube_results), default=0)
    # A result without an outlier score is unmeasured; counting it as 0 would drag the average down.
    outlier_scores = [
        float(item["outlier_score"]) for item in youtube_results[:5] if item.get("outlier_score") is not None
    ]
    current_score = 0.0
    scored_variants = seo_package.get("title_optimization", {}).get("scored_variants", [])
    if scored_variants:
        current_score = float(scored_variants[0].get("score") or 0)
    baseline = _history_average(internal_scorecard, "avg_title_score")
    return {
        "top_competitor_views": top_views,
        "average_outlier_score": round(sum(outlier_scores) / len(outlier_scores), 2) if outlier_scores else None,
        "snapshot_count": len(youtube_results),
        "current_title_score": round(current_score, 2),
        "historical_title_score_avg": baseline,
        "title_score_vs_history": round(current_score - baseline, 2) if baseline is not None else None,
    }


def _historical_comparison(
    best_variant: dict[str, Any],
    seo_package: dict[str, Any],
    internal_scorecard: dict[str, Any],
) -> dict[str, Any]:
    current_title_score = round(float(best_variant.get("score") or 0), 2)
    raw_opportunity = seo_package.get("opportunity_gap_analysis", {}).get("opportunity_score", {}).get("score")
    # An unmeasured opportunity (no competitor data) is not a score of 0.
    current_opportunity_score = round(float(raw_opportunity), 2) if raw_opportunity is not None else None
    avg_title_score = _history_average(internal_scorecard, "avg_title_score")
    avg_opportunity_score = _history_average(internal_scorecard, "avg_opportunity_score")

    return {
        "title_score_vs_average": (
            round(current_title_score - avg_title_score, 2) if avg_title_score is not None else None
        ),
        "opportunity_score_vs_average": (
            round(current_opportunity_score - avg_opportunity_score, 2)
            if current_opportunity_score is not None and avg_opportunity_score is not None
            else None
        ),
        "summary": _comparison_summary(
            current_title_score=current_title_score,
            avg_title_score=avg_title_score,
            current_opportunity_score=current_opportunity_score,
            avg_opportunity_score=avg_opportunity_score,
            total_runs=int(internal_scorecard.get("total_runs") or 0),
        ),
    }


def _history_average(internal_scorecard: dict[str, Any], key: str) -> float | None:
    """An average over earlier runs, or None when there are none: no history is not a score of 0."""
    value = internal_scorecard.get(key)
    if value is None or not int(internal_scorecard.get("total_runs") or 0):
        return None
    return round(float(value), 2)


_SCORES_ARE_NOT_RESULTS = "Both are this tool's own pre-upload heuristics, not predictions of views."


def _comparison_summary(
    current_title_score: float,
    avg_title_score: float | None,
    current_opportunity_score: float | None,
    avg_opportunity_score: float | None,
    total_runs: int,
) -> str:
    if total_runs < 3 or avg_title_score is None:
        return (
            "The engine is still collecting history, so its wording and opportunity scores are not compared "
            "with earlier runs yet."
        )
    if current_opportunity_score is None or avg_opportunity_score is None:
        side = "above" if current_title_score >= avg_title_score else "below"
        missing = "was not measured for this run" if current_opportunity_score is None else "has no earlier measurements"
        return (
            f"The title-wording score is {side} your recent average; opportunity {missing}. "
            f"{_SCORES_ARE_NOT_RESULTS}"
        )
    if current_title_score >= avg_title_score and current_opportunity_score >= avg_opportunity_score:
        return (
            "This analysis is scoring above your recent average on both the title-wording score and the "
            f"opportunity score. {_SCORES_ARE_NOT_RESULTS}"
        )
    if current_title_score < avg_title_score and current_opportunity_score < avg_opportunity_score:
        return (
            "This analysis is scoring below your recent average on both the title-wording score and the "
            f"opportunity score. {_SCORES_ARE_NOT_RESULTS}"
        )
    return (
        "This analysis is mixed versus your recent average: one of the two scores is above it, the other below. "
        f"{_SCORES_ARE_NOT_RESULTS}"
    )
