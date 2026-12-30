"""Persist real channel-video snapshots and derive conservative learning signals."""

from __future__ import annotations

from datetime import date, datetime, time as day_time, timedelta, timezone
from typing import Any

from win_engine.analysis.strategy_layer import (
    TIMING_ALPHA, TIMING_CONFIRM_LAG, TIMING_MIN_SLOT_VIDEOS, TIMING_PERIOD_UPLOADS, TIMING_TEST_METHOD,
    group_separation_test,
)
from win_engine.analysis.text_tokens import unicode_words
from win_engine.feedback.migrations import connect_managed
from win_engine.feedback.evidence_policy import (
    LEADING_GROUP_SIZE, evidence_level, pattern_signal, sample_is_eligible,
    verified_for_another_channel,
)
from win_engine.feedback.history_store import (
    ANALYTICS_ZONE, MEASURE_LABELS, MEASURE_REASONS, MIN_WEEK_WINDOW_HOURS, NO_CONNECTED_CHANNEL_REASON, HistoryStore,
    comparable_format, comparison_measure, format_filter_values, known_filter, snapshot_covered_hours,
    views_per_covered_day, window_outcome,
)

# The bar a stated attribute's videos must clear to be called a pattern
# (attribute_pattern_test): upload timing's own bar and its own test. This is
# the bar at the first looks; strategy_layer.timing_alpha halves it each time
# the history doubles.
PATTERN_CHANCE_ALPHA = TIMING_ALPHA
# What recent_videos are, in words a creator can read. They are chosen by
# date, never by result.
RECENT_EXAMPLES_LABEL = "recent videos, no reliable pattern"
RECENT_WITH_PATTERN_LABEL = "recent videos, examples only: the pattern found is about a shared attribute, not these videos"
# What top_videos are. The top of a sorted list is ahead of the rest whatever
# the videos are, so nothing is claimed about why.
TOP_VIDEOS_LABEL = "top videos by views (no claim that anything they share caused it)"
# The stated attributes a pattern may be about, each known before the video's
# results and never derived from them.
PATTERN_ATTRIBUTES = ("title_form", "generated_title", "duration_bucket", "topic_category")
_ATTRIBUTE_NAMES = {
    "title_form": "title form (a question or not)",
    "generated_title": "whether the generated title was uploaded unchanged",
    "duration_bucket": "duration",
    "topic_category": "topic category",
}


def save_video_snapshots(database_path: str, videos: list[dict[str, Any]], *, channel_id: str) -> None:
    """Store one sync of a channel's uploads; only the connected channel's are shown."""
    now = datetime.now(timezone.utc).isoformat()
    rows = [
        # A count YouTube did not report is stored as unknown, never as zero.
        (v.get("video_id"), channel_id, now, v.get("published_at"), v.get("title"), _optional_num(v.get("views")), _optional_num(v.get("estimatedMinutesWatched")), _optional_num(v.get("averageViewDuration")), _optional_num(v.get("averageViewPercentage")), _optional_num(v.get("likes")), _optional_num(v.get("comments")), _optional_num(v.get("shares")), _optional_num(v.get("subscribersGained")))
        for v in videos if v.get("video_id")
    ]
    if not rows:
        return
    with connect_managed(database_path) as connection:
        connection.executemany("INSERT INTO owned_video_snapshots (video_id,channel_id,captured_at,published_at,title,views,watch_minutes,average_view_duration,average_view_percentage,likes,comments,shares,subscribers_gained) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)", rows)


def learning_summary(
    database_path: str,
    *,
    format_filter: str | None = None,
    language_filter: str | None = None,
    snapshot_window: str = "24h",
) -> dict[str, Any]:
    """The connected channel's linked videos at one completed window, and whether any stand apart.

    Videos are compared on one stated measure (history_store.window_outcome):
    a Short's total views in a window known to cover at least 24 hours, a long
    video's views per covered day.

    The leading three are never a pattern. Sorting any list puts three on top,
    and how far they sit above the rest depends on the shape of the channel's
    spread of views, not on anything the videos share: the earlier chance test
    assumed a log-normal spread and called a pattern in 19% to 99% of
    no-pattern cohorts whose spread was heavier-tailed, more often the more
    videos there were (REVIEW2, M1). They are listed as ``top_videos`` under
    the label "top videos by views (no claim that anything they share caused
    it)", and ``best_videos``, which the writer's prompt presents as a
    pattern, is always empty.

    ``pattern_found`` is true only when a stated attribute of the videos
    (PATTERN_ATTRIBUTES: the title's form, whether the generated title was
    uploaded unchanged, the duration bucket, the topic category) separates its
    videos from the rest in attribute_pattern_test, which is upload timing's
    test. ``recent_videos`` lists the newest compared videos, chosen by date.
    """
    with connect_managed(database_path) as connection:
        # The connected channel's uploads, not those of a channel connected before.
        rows = connection.execute("""SELECT s.video_id,s.title,s.views,s.average_view_duration,s.average_view_percentage,s.likes,s.comments,s.published_at FROM owned_video_snapshots s INNER JOIN (SELECT video_id,MAX(captured_at) captured_at FROM owned_video_snapshots GROUP BY video_id) latest ON latest.video_id=s.video_id AND latest.captured_at=s.captured_at WHERE s.channel_id=(SELECT channel_id FROM youtube_channel_connection WHERE id=1) ORDER BY s.views DESC""").fetchall()
    videos = [{"video_id": r[0], "title": r[1], "views": r[2], "average_view_duration": r[3], "average_view_percentage": r[4], "likes": r[5], "comments": r[6], "published_at": r[7]} for r in rows]
    store = HistoryStore(database_path)
    # Only the connected channel's linked videos are this creator's evidence
    # (evidence_policy.verified_ownership); one verified for another channel is
    # not even counted as linked here, and with no channel connected no verified
    # link is. An unverified link still counts as linked.
    channel_id = store.connected_channel_id()
    links = [
        link for link in store.published_video_links_list()
        if not verified_for_another_channel(link, connected_channel_id=channel_id)
    ]
    formats = format_filter_values(format_filter)
    language_filter = known_filter(language_filter)
    comparable_links: list[dict[str, Any]] = []
    linked: list[dict[str, Any]] = []
    for link in links:
        comparable = link.get("comparable_metadata") or {}
        effective_format = comparable_format(comparable.get("format") or link.get("format")) or "unknown"
        effective_language = comparable.get("language") or link.get("language")
        if formats is not None and effective_format not in formats:
            continue
        if language_filter and effective_language != language_filter:
            continue
        comparable_links.append(link)
        snapshot = store.completed_evidence_snapshot(str(link.get("youtube_video_id") or ""), snapshot_window)
        policy_link = dict(link)
        policy_link["format"] = effective_format
        policy_link["language"] = effective_language
        if not snapshot or not sample_is_eligible(
            policy_link, snapshot, expected_window=snapshot_window, connected_channel_id=channel_id
        ):
            continue
        views = int(snapshot["views"])
        age_hours = float(snapshot.get("age_hours") or 0)
        covered_hours = snapshot_covered_hours(snapshot, link.get("published_at"))
        per_day = views_per_covered_day(views, covered_hours)
        title, tags, attribution = _metadata_at_window_end(link, snapshot, covered_hours)
        linked.append({
            "video_id": link.get("youtube_video_id"),
            "format": effective_format,
            "language": effective_language,
            "published_at": link.get("published_at"),
            # The same video's 7-day result on its format's measure, when
            # that window has completed: what the attribute test prefers.
            "week_comparison_value": (
                _week_value(store, policy_link, channel_id) if snapshot_window == "24h" else None
            ),
            # The uploaded title and tags live when the window ended, never a
            # later edit; None when that is not known (title_attribution says why).
            "title": title,
            "title_attribution": attribution,
            "generated_title": str(link.get("package_topic") or ""),
            "title_used": None if title is None else _normalized(title) == _normalized(str(link.get("package_topic") or "")),
            "views": views,
            "covered_hours": covered_hours,
            "views_per_covered_day": per_day,
            # Older name for views_per_covered_day, kept for existing readers.
            "views_per_day": per_day,
            "average_view_percentage": _optional_num(snapshot.get("avg_view_percentage")),
            # The window's own counts: lifetime metadata covers a different time
            # range, and a count the window did not report stays unknown.
            "likes": None if snapshot.get("likes") is None else int(snapshot["likes"]),
            "comments": None if snapshot.get("comments") is None else int(snapshot["comments"]),
            "age_hours": round(age_hours, 1),
            "snapshot_window": snapshot.get("snapshot_window"),
            "captured_at": snapshot.get("captured_at"),
            "actual_tags": tags,
            "generated_tags": [str(tag) for tag in (link.get("selected_tags") or [])],
            "comparable_metadata": comparable,
        })
    # Each video on its own format's measure: a Short on its window's total
    # views, a long video per covered day (window_outcome says why). A video
    # whose coverage is unknown, or a Short whose window is under 24 hours,
    # stays in the counts but is not ranked or compared, so no window leads by
    # its length. A cohort holding both measures is a mixed cohort, which
    # pattern_signal does not compare at all.
    for item in linked:
        item["comparison_measure"] = comparison_measure([item["format"]])
        item["comparison_value"] = window_outcome(item["views"], item["covered_hours"], item["comparison_measure"])
    measure = comparison_measure([item["format"] for item in linked] or formats)
    measure_label, measure_reason = MEASURE_LABELS[measure], MEASURE_REASONS[measure]
    linked.sort(key=lambda item: (item["comparison_value"] or 0, item.get("average_view_percentage") or 0), reverse=True)
    eligible = [item for item in linked if item["comparison_value"] is not None]
    sample = len(linked)
    level = evidence_level(len(eligible))
    # Videos are compared only inside a cohort of one format and language.
    # Long-form formats are one cohort, as the format filter groups them.
    long_form = format_filter_values("long_form") or frozenset()
    comparable = len({
        ("long_form" if item["format"] in long_form else item["format"], item["language"]) for item in eligible
    }) <= 1
    outcomes = [float(item["comparison_value"]) for item in eligible]
    signal = _with_chance_test(pattern_signal(outcomes, comparable=comparable, measure=measure_label), outcomes)
    # The only thing that can be a pattern: a stated attribute whose videos
    # rank higher than the rest, by upload timing's test.
    attribute_test = attribute_pattern_test(eligible, comparable=comparable, snapshot_window=snapshot_window)
    signal["attribute_test"] = attribute_test
    pattern_found = level.learning_allowed and attribute_test["status"] == "passed"
    if pattern_found:
        signal["status"], signal["reason"] = "pattern", attribute_test["finding"]
    elif signal["status"] == "no_pattern":
        signal["reason"] = f"{signal['reason']} {attribute_test['finding']}"
    # The newest compared videos, for a reader who wants examples anyway. They
    # are chosen by date, never by result, so they are not a ranking.
    recent = sorted(eligible, key=lambda item: str(item.get("published_at") or ""), reverse=True)[:LEADING_GROUP_SIZE]
    if channel_id is None:
        recommendation = NO_CONNECTED_CHANNEL_REASON
        confidence = "collecting"
    elif not level.learning_allowed:
        recommendation = (
            f"Collect verified completed {snapshot_window} snapshots until at least {level.minimum_samples} comparable linked videos are mature "
            f"(currently {len(eligible)}); do not change generation strategy from the early sample."
            + (
                f" {sample - len(eligible)} more {'has' if sample - len(eligible) == 1 else 'have'} no known window coverage and "
                f"{'is' if sample - len(eligible) == 1 else 'are'} not compared."
                if sample > len(eligible) else ""
            )
        )
        confidence = "collecting"
    elif pattern_found:
        recommendation = (
            f"{level.label}: {attribute_test['finding']} "
            "This describes past videos; it does not say why they did better and is not a forecast for the next one."
        )
        confidence = level.key
    else:
        recommendation = f"No linked-video pattern was applied: {signal['reason']}"
        confidence = level.key
    return {
        "sample_size": sample,
        # The videos ranked and compared: those whose window coverage is known.
        "compared_sample_size": len(eligible),
        "connected_video_count": len(videos),
        "linked_video_count": len(comparable_links),
        "confidence": confidence,
        "evidence_level": level.key,
        "confidence_label": level.label,
        # Whether the sample is large enough to look for a pattern at all;
        # pattern_found says whether a stated attribute passed the test.
        "learning_allowed": level.learning_allowed,
        "snapshot_window": snapshot_window,
        # The measure the videos were ranked and compared on, and why.
        "comparison_measure": measure,
        "comparison_measure_label": measure_label,
        "comparison_measure_reason": measure_reason,
        "pattern_signal": signal,
        "pattern_found": pattern_found,
        # Always empty. These two keys are what the writer's prompt and the
        # interface present as "the pattern"; the top and bottom of a sorted
        # list are not one. Kept so existing readers find the keys.
        "best_videos": [],
        "weakest_videos": [],
        # The same videos as plain facts, under a label that claims nothing.
        "top_videos": eligible[:LEADING_GROUP_SIZE] if comparable else [],
        "top_videos_label": TOP_VIDEOS_LABEL,
        # Shown as examples only, by date: never as what worked.
        "recent_videos": recent,
        "examples_label": RECENT_WITH_PATTERN_LABEL if pattern_found else RECENT_EXAMPLES_LABEL,
        "linked_evidence": linked,
        "recommendation": recommendation,
    }


def leading_group_chance(outcomes: list[float]) -> dict[str, Any]:
    """Why the leading three are not tested as a pattern. Never a pass.

    Sorting any ten numbers puts three on top. Whether they are "further ahead
    than chance" can only be judged against an assumed shape for the channel's
    spread of views, and no shape is safe: under the log-normal one this
    function used to simulate, cohorts with no special video at all passed
    19% to 99% of the time once their spread was heavier-tailed (log-Laplace,
    Pareto, or the connected channel's own views resampled), and more often
    the more videos there were. A test of labelled groups needs no such
    assumption, so that is the only test left (attribute_pattern_test). The
    function and its keys stay for existing readers.
    """
    return {
        "method": "not_tested_the_top_of_a_sorted_list_is_not_a_pattern",
        "alpha": PATTERN_CHANCE_ALPHA,
        "sample_size": len(outcomes),
        "p_value": None,
        "passes": False,
    }


def _with_chance_test(signal: dict[str, Any], outcomes: list[float]) -> dict[str, Any]:
    """evidence_policy's margin verdict with the leading-three "pattern" taken out of it.

    A margin over the rest is what the top of any sorted list has, so a
    "pattern" verdict from the margin alone becomes "no_pattern" and says why.
    """
    signal = {**signal, "chance_test": leading_group_chance(outcomes)}
    if signal.get("status") != "pattern":
        return signal
    signal["status"] = "no_pattern"
    signal["reason"] = (
        f"the leading three videos' median {signal.get('measure')} ({signal['leading_median']:,.0f}) is ahead of the "
        f"rest's ({signal['rest_median']:,.0f}), as the top of any sorted list is, so that lead is not treated as a "
        "pattern."
    )
    return signal


def video_attributes(item: dict[str, Any]) -> dict[str, str | None]:
    """A linked video's stated attributes, each known without looking at its results; None when unknown."""
    title = item.get("title")
    labels = item.get("comparable_metadata") if isinstance(item.get("comparable_metadata"), dict) else {}
    used = item.get("title_used")
    return {
        # The title live during the measured window; unknown when that is.
        "title_form": None if not title else ("question" if "?" in str(title) or "\uff1f" in str(title) else "statement"),
        "generated_title": None if used is None else ("uploaded_unchanged" if used else "edited_before_upload"),
        "duration_bucket": known_filter(labels.get("duration_bucket")),
        "topic_category": known_filter(labels.get("topic_category")),
    }


def _attribute_words(family: str, value: Any) -> str:
    """The group, as the clause after "the N videos ..."."""
    if family == "title_form":
        return "whose title is a question" if value == "question" else "whose title is not a question"
    if family == "generated_title":
        return ("uploaded with the generated title unchanged" if value == "uploaded_unchanged"
                else "whose generated title was edited before upload")
    if family == "duration_bucket":
        return f"in the duration bucket '{value}'"
    return f"in the topic category '{value}'"


def attribute_pattern_test(
    videos: list[dict[str, Any]], *, comparable: bool, snapshot_window: str = "24h",
) -> dict[str, Any]:
    """Whether the videos that share a stated attribute did better than the rest by more than chance.

    The attributes are PATTERN_ATTRIBUTES (video_attributes). The test is
    strategy_layer.group_separation_test, the one upload timing uses: videos
    are ranked only against the others of their own stretch of about ten
    consecutive uploads, every p-value is multiplied by the number of groups
    tested, a group that sits in one part of the history is refused, the bar
    tightens as the history grows, and a group passes only at two looks
    TIMING_CONFIRM_LAG uploads apart. It is rank-based, so it assumes nothing
    about the spread of views.

    The outcome is each video's ``week_comparison_value`` (its 7-day window)
    when at least half the compared videos have one, else its
    ``comparison_value`` at the summary's own window; ``outcome_window`` says
    which. A mixed cohort is not tested. ``finding`` is the sentence a creator
    reads, pass or not.
    """
    result: dict[str, Any] = {
        "status": "mixed_cohort" if not comparable else "not_enough_history",
        "method": TIMING_TEST_METHOD,
        "alpha": PATTERN_CHANCE_ALPHA,
        "minimum_videos_per_side": TIMING_MIN_SLOT_VIDEOS,
        "stretch_uploads": TIMING_PERIOD_UPLOADS,
        "confirm_lag_uploads": TIMING_CONFIRM_LAG,
        "attributes": list(PATTERN_ATTRIBUTES),
        "outcome_window": snapshot_window,
        "compared_videos": 0,
        "groups_tested": 0,
        "candidates": [],
        "winner": None,
        "finding": "",
    }
    names = ", ".join(_ATTRIBUTE_NAMES[family] for family in PATTERN_ATTRIBUTES)
    if not comparable:
        result["finding"] = "No stated attribute was tested, because the videos are not one comparable cohort."
        return result
    rows = [item for item in videos if item.get("comparison_value") is not None]
    with_week = [item for item in rows if item.get("week_comparison_value") is not None]
    use_week = bool(with_week) and len(with_week) * 2 >= len(rows)
    if use_week:
        rows, result["outcome_window"] = with_week, "7d"
    # Oldest first, as the test wants; a video without a date cannot be placed.
    rows = sorted((item for item in rows if item.get("published_at")), key=lambda item: str(item["published_at"]))
    result["compared_videos"] = len(rows)
    key = "week_comparison_value" if use_week else "comparison_value"
    found = group_separation_test([float(item[key]) for item in rows], [video_attributes(item) for item in rows])
    candidates = [{**item, "group": _attribute_words(item["family"], item["value"])} for item in found["candidates"]]
    result.update({"status": found["status"], "groups_tested": found["groups_tested"], "candidates": candidates,
                   "alpha": found["alpha"], "earlier_look": found["earlier_look"]})
    window_words = (
        "their first 7 days" if result["outcome_window"] == "7d" else f"their completed {result['outcome_window']} window"
    )
    bar = f"{found['alpha'] * 100:.4f}".rstrip("0").rstrip(".") + "%"
    method = (
        f"videos compared only with the others of their own stretch of about {TIMING_PERIOD_UPLOADS} consecutive "
        f"uploads, a rank-sum test at the {bar} bar allowing for the number of groups, passed now and "
        f"{TIMING_CONFIRM_LAG} uploads ago"
    )
    if found["status"] == "passed":
        winner = min((item for item in candidates if item["passes"]),
                     key=lambda item: (item["adjusted_p_value"], -item["z_score"]))
        result["winner"] = winner
        share = "under 0.1%" if winner["adjusted_p_value"] < 0.001 else f"{winner['adjusted_p_value']:.1%}"
        result["finding"] = (
            f"in this channel's {len(rows)} compared videos, the {winner['videos']} {winner['group']} had a median of "
            f"{winner['median']:,.0f} views in {window_words} against {winner['other_median']:,.0f} for the other "
            f"{winner['other_videos']} ({method}; chance of a gap this large with no real difference: {share} after "
            f"allowing for the {found['groups_tested']} group{'s' if found['groups_tested'] != 1 else ''} compared). "
            "This is an association in past uploads: it does not show that the attribute caused the views."
        )
    elif found["status"] == "not_enough_history":
        result["finding"] = (
            f"No stated attribute of the videos ({names}) could be tested: a group is compared only with at least "
            f"{TIMING_MIN_SLOT_VIDEOS} videos inside it and {TIMING_MIN_SLOT_VIDEOS} outside it ({len(rows)} compared)."
        )
    elif found["status"] == "not_yet_confirmed":
        result["finding"] = (
            f"No stated attribute of the videos ({names}) separates its videos from the rest reliably: a group is "
            f"ahead at this look but was not {TIMING_CONFIRM_LAG} uploads ago, which is what chance looks like."
        )
    elif found["status"] == "confounded_with_period":
        result["finding"] = (
            f"No stated attribute of the videos ({names}) can be told apart from the period its videos were uploaded "
            "in, so a gap may be the channel changing over time."
        )
    else:
        result["finding"] = (
            f"No stated attribute of the videos ({names}) separates its videos from the rest by more than chance "
            f"({found['groups_tested']} group{'s' if found['groups_tested'] != 1 else ''} tested: {method})."
        )
    return result


def _week_value(store: HistoryStore, policy_link: dict[str, Any], channel_id: str | None) -> float | None:
    """A linked video's 7-day window on its format's measure; None when it has not completed or its coverage is unknown."""
    snapshot = store.completed_evidence_snapshot(str(policy_link.get("youtube_video_id") or ""), "7d")
    if not snapshot or not sample_is_eligible(policy_link, snapshot, expected_window="7d", connected_channel_id=channel_id):
        return None
    covered_hours = snapshot_covered_hours(snapshot, policy_link.get("published_at"))
    if covered_hours is None or covered_hours < MIN_WEEK_WINDOW_HOURS:
        return None
    return window_outcome(snapshot.get("views"), covered_hours, comparison_measure([policy_link.get("format")]))


def _metadata_at_window_end(
    link: dict[str, Any], snapshot: dict[str, Any], covered_hours: float | None,
) -> tuple[str | None, list[str] | None, str]:
    """The uploaded title and tags live when the window ended, and how that is known.

    "observed": the latest record seen at or before the window's end, the
    snapshot's own uploaded metadata or a stored observation. Each refresh
    stores the video's newest metadata, so the current title is often an edit
    made after the window, which must not be credited with its views. The
    snapshot's metadata is written once the window completes, usually after its
    end, so in practice the observations decide; whichever qualifying record is
    latest is the closest to the window's end. A record's observed_at is when a
    change was seen, not made, so an edit made shortly before the window ended
    but first seen after it is credited to the title recorded before it.
    "assumed_unchanged": nothing was recorded by then (links from before
    observations were kept), but the uploaded title is still the one the creator
    confirmed at link time and nothing recorded since differs from it. Only the
    title is assumed: tags have no confirmed value to check them against, so a
    tag edit made after the window cannot be detected and the current tags may
    be that edit. Their tags are None (unknown); only observed tags are credited.
    "unknown": neither holds; the title and tags are None and the video's
    numbers still count.
    """
    current = link.get("youtube_metadata") if isinstance(link.get("youtube_metadata"), dict) else {}
    recorded = snapshot.get("uploaded_metadata") if isinstance(snapshot.get("uploaded_metadata"), dict) else None
    observations = [item for item in (current.get("observations") or []) if isinstance(item, dict)]
    records = [item for item in (recorded, *observations) if item]
    window_end = _window_end(link.get("published_at"), snapshot.get("source_end_date"), covered_hours)
    if window_end is not None:
        seen = [(when, item) for item in records if (when := _parse_time(item.get("observed_at"))) and when <= window_end]
        if seen:
            latest = max(seen, key=lambda pair: pair[0])[1]
            title = _known_title(latest.get("title"))
            if title is None:
                # A record that did not report the title leaves it unknown, not
                # the current one, and its tags are then not credited either.
                return None, None, "unknown"
            return title, _known_tags(latest.get("tags")), "observed"
    title, tags = _known_title(current.get("title")), _known_tags(current.get("tags"))
    # Every record left is from after the window, or of unknown time: one that
    # differs from the current title or tags proves an edit since, so the
    # current values may not be what the window's viewers saw.
    edited = any(
        ((recorded_title := _known_title(item.get("title"))) is not None and not _same_title(recorded_title, title))
        or ((recorded_tags := _known_tags(item.get("tags"))) is not None and recorded_tags != tags)
        for item in records
    )
    confirmed = _known_title(link.get("selected_title"))
    if title is not None and confirmed is not None and _same_title(title, confirmed) and not edited:
        # No record shows which tags were live by the window's end, so the
        # current ones (possibly a later edit) are not credited with its views.
        return title, None, "assumed_unchanged"
    return None, None, "unknown"


def _window_end(published_at: Any, source_end_date: Any, covered_hours: float | None) -> datetime | None:
    """The Pacific midnight that ends the window's last reported day."""
    try:
        last_day = date.fromisoformat(str(source_end_date or "").strip()[:10])
    except ValueError:
        published = _parse_time(published_at)
        return published + timedelta(hours=covered_hours) if published and covered_hours else None
    return datetime.combine(last_day + timedelta(days=1), day_time(), tzinfo=ANALYTICS_ZONE)


def _parse_time(value: Any) -> datetime | None:
    try:
        parsed = datetime.fromisoformat(str(value or "").strip().replace("Z", "+00:00"))
    except ValueError:
        return None
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)


def _known_title(value: Any) -> str | None:
    # A null title is unknown, never an empty one.
    return (str(value).strip() or None) if value is not None else None


def _same_title(first: str | None, second: str | None) -> bool:
    # Every word counts here, single letters and digits too: "Top 5" edited to
    # "Top 7" is a different title, though _normalized drops one-letter words.
    return unicode_words(first or "", min_length=1) == unicode_words(second or "", min_length=1)


def _known_tags(value: Any) -> list[str] | None:
    return [str(tag) for tag in value] if isinstance(value, list) else None


def _optional_num(value: Any) -> float | None:
    if value is None:
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _normalized(value: str) -> str:
    return " ".join(unicode_words(value))
