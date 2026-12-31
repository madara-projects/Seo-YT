"""The channel package: a finished package shaped for the channel it is for.

The generators and the accuracy checks produce titles, a description, tags and
a posting-time note that are true to the script. This module is the last step
before the answer goes out: it ranks and shapes the titles by the channel's
house rules, fills the tag list up with YouTube's own search suggestions about
this video, arranges the description so it can be pasted as it is (lead,
sources, three hashtags, credits), and turns "no posting time is proven" into
a plan the creator can test.

It is joined at response time and never stored, like the upload-ready
description, and it writes no claim of its own: every part only arranges text
that has already passed the checks or that the creator supplied. A part that
fails is left out with a note; the package itself always goes out.
"""

from __future__ import annotations

import logging
import threading
import time
from datetime import datetime, timezone
from typing import Any

from win_engine.analysis.channel_profiles import channel_id_for, profile_for

logger = logging.getLogger(__name__)

# Public upload lists, by channel id: (read at, videos). Two quota units a read, so kept for half an hour.
_UPLOADS: dict[str, tuple[float, list[dict[str, Any]]]] = {}
_UPLOADS_LOCK = threading.Lock()
_UPLOADS_TTL_SECONDS = 1800
# Where a title is said to come from when the title step failed and the app's titles are shown as
# written: channel_titles.THE_TOOL, which the card shows as "From: the tool".
_APP_TITLE_ORIGIN = "the tool"
# A quote video's script is its quote, give or take a few words ("- Rumi", a line about the footage).
_QUOTE_EXTRA_WORDS = 12


def _now() -> datetime:
    """The time an answer is made. A function of its own, so a test can set the clock."""
    return datetime.now(timezone.utc)


def channel_rules_text(channel: dict[str, Any] | None) -> str:
    """The channel's title and description rules for the writer, or "" when it has none."""
    profile = profile_for(channel) or {}
    return " ".join(rule for rule in (str(profile.get(key) or "").strip() for key in ("title_rules", "description_rules")) if rule)


def is_quote_video(script: str, exact_quote: str, short: bool) -> bool:
    """Whether the video is a quote and nothing more: a Short whose script is the quote itself.

    A story film can end on a quote too, so a typed quote alone does not make a
    quote video. The script has to be the quote (or a few words more), or read
    like a standalone quote.
    """

    if not short:
        return False
    from win_engine.analysis.source_cues import looks_like_standalone_quote
    from win_engine.analysis.text_tokens import unicode_words

    script_words = unicode_words(str(script or ""), min_length=1)
    quote_words = unicode_words(str(exact_quote or ""), min_length=1)
    if quote_words and len(script_words) <= len(quote_words) + _QUOTE_EXTRA_WORDS:
        return True
    return looks_like_standalone_quote(script)


def _has_quote_rules(profile: dict[str, Any]) -> bool:
    """Whether the channel keeps anything for quote videos only."""
    tags, description = profile.get("tags") or {}, profile.get("description") or {}
    return bool(tags.get("seed_extra_quote") or tags.get("standing_quote") or description.get("standing_hashtags_quote"))


def with_channel_rules(content_constraints: str, channel: dict[str, Any] | None, *, limit: int = 1000) -> str:
    """The creator's constraints followed by the channel's rules, within the field's length."""
    rules = channel_rules_text(channel)
    own = str(content_constraints or "").strip()
    if not rules or rules in own:
        return own
    joined = f"{own} {rules}".strip()
    return joined if len(joined) <= limit else own


def _views(value: Any) -> int | None:
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def channel_uploads(channel_id: str, settings: Any, *, max_results: int = 50) -> list[dict[str, Any]]:
    """The channel's recent public uploads as ``{"published_at", "views", "title"}``; [] when they cannot be read."""
    if not channel_id:
        return []
    now = time.monotonic()
    with _UPLOADS_LOCK:
        cached = _UPLOADS.get(channel_id)
        if cached and now - cached[0] < _UPLOADS_TTL_SECONDS:
            return [dict(video) for video in cached[1]]
    try:
        from win_engine.ingestion.youtube_client import YouTubeClient

        client = YouTubeClient(settings.youtube_api_key_pool, settings.request_timeout_seconds)
        rows = client.list_channel_videos(channel_id, max_results=max_results)
    except Exception as exc:  # no key, no network, quota spent: the plan is then made without history
        logger.warning("The channel's public uploads could not be read: %s", type(exc).__name__)
        return []
    videos = [
        {"published_at": row.get("published_at"), "views": _views(row.get("view_count")), "title": str(row.get("title") or "")}
        for row in rows or [] if isinstance(row, dict) and row.get("published_at")
    ]
    if videos:
        with _UPLOADS_LOCK:
            _UPLOADS[channel_id] = (now, videos)
    return [dict(video) for video in videos]  # the kept rows are never handed out


def _unique(values: list[Any]) -> list[str]:
    seen: set[str] = set()
    result: list[str] = []
    for value in values:
        text = str(value or "").strip()
        if text and text.lower() not in seen:
            seen.add(text.lower())
            result.append(text)
    return result


def build_channel_package(
    package: dict[str, Any],
    *,
    channel: dict[str, Any] | None,
    script: str = "",
    exact_quote: str = "",
    on_screen_text: str = "",
    unique_angle: str = "",
    region: str = "",
    language: str = "english",
    description_line: str = "",
    description_facts: str = "",
    sources: str = "",
    credits: str = "",
    uploads_per_day: int = 0,
    title_ideas: str = "",
    tag_ideas: str = "",
    videos: list[dict[str, Any]] | None = None,
    suggest: Any = None,
    now: datetime | None = None,
    short: bool = True,
) -> dict[str, Any]:
    """The channel package for one finished package, or {} when the channel has no profile.

    ``title_ideas`` holds the creator's own title ideas, one per line: they are
    checked against the channel's rules and ranked with the app's candidates.
    ``tag_ideas`` holds tags the creator already checked, separated by commas
    or lines: they come first, and the app's tags and search suggestions fill
    the places that are left. ``now`` is the time the answer is made: with it
    the posting-time plan starts "From tomorrow". This function never reads the
    clock itself, so the same input always gives the same package.

    ``short`` says whether the video is a Short. A long video gets no Shorts
    tags and no ``#shorts``. A video is a quote only when it is a Short whose
    script is the quote itself (``is_quote_video``): only then are the
    channel's quote tags, quote searches and quote hashtag used. ``format`` in
    the answer is "short" or "long", and ``quote`` says which was decided.

    Every key is there even when its step failed: a failed step leaves the
    package's own text, or an empty value, and a note.
    """

    profile = profile_for(channel)
    if not profile or not isinstance(package, dict):
        return {}
    notes: list[str] = list(profile.get("notes") or [])
    short = bool(short)
    quote = is_quote_video(script, exact_quote, short)
    result: dict[str, Any] = {
        "profile": {"key": profile["key"], "name": profile["name"], "timezone": profile.get("timezone", "UTC")},
        "format": "short" if short else "long",
        "quote": quote,
    }
    if not short:
        notes.append("This is a long video, so it has no Shorts tags and no #shorts.")
    if _has_quote_rules(profile):
        notes.append(
            "Read as a quote Short, so this channel's quote tags and #quotes are used."
            if quote else
            "Read as a story, not a quote, so this channel's quote tags and #quotes are not used."
        )

    titles = _unique([package.get("title"), *(package.get("title_variants") or [])])
    try:
        from win_engine.analysis.channel_titles import style_titles

        own_ideas = _unique([line.strip(" -\t") for line in str(title_ideas or "").splitlines()])[:8]
        shaped = style_titles(titles, profile=profile, exact_quote=exact_quote, on_screen_text=on_screen_text, script=script,
                              own_ideas=own_ideas, context=unique_angle)
        result.update(title=shaped.get("title") or "", titles=shaped.get("titles") or [],
                      origins=shaped.get("origins") or [],
                      moved_down=shaped.get("moved_down") or [], title_notes=shaped.get("notes") or [])
    except Exception as exc:
        logger.warning("The channel title step failed: %s", type(exc).__name__)
        # One origin for each title, as in a shaped list: the screen reads the two side by side.
        result.update(title=titles[0] if titles else "", titles=titles, origins=[_APP_TITLE_ORIGIN] * len(titles),
                      moved_down=[], title_notes=[])
        notes.append("The titles could not be shaped for this channel; they are shown as written.")

    try:
        from win_engine.analysis.channel_tags import _clean_tag, top_up_tags

        tag_rules = profile.get("tags") or {}
        # The fixed tags are Shorts labels: never a subject tag, and a long video does not carry them.
        fixed = {str(tag).strip().lower() for tag in tag_rules.get("fixed_last") or []}
        # Written as the tag step will write them ("#Peace " is "peace"), so they can be found in its answer.
        own_tags = [tag for tag in _unique([_clean_tag(idea) for idea in str(tag_ideas or "").replace("\n", ",").split(",")])
                    if tag not in fixed]
        app_tags = [tag for tag in _unique(list(package.get("tags") or [])) if tag.lower() not in fixed]
        most = int(tag_rules.get("max") or 0) or len(own_tags) + len(app_tags)
        incoming = _unique([*own_tags, *app_tags])[:most]
        topped = top_up_tags(
            incoming, script=script, angle=unique_angle, titles=list(result.get("titles") or [])[:3],
            profile=profile, suggest=suggest, region=region, language=language, short=short, quote=quote,
        )
        tag_notes = list(topped.get("notes") or [])
        final_tags = set(topped.get("tags") or [])
        kept = sum(1 for tag in own_tags if tag in final_tags)
        if kept:
            tag_notes.insert(0, f"Your own {kept} tag{'s' if kept != 1 else ''} come{'s' if kept == 1 else ''} first.")
        result.update(tags=topped.get("tags") or [], tags_added=topped.get("added") or [], tag_notes=tag_notes)
    except Exception as exc:
        logger.warning("The channel tag step failed: %s", type(exc).__name__)
        result.update(tags=list(package.get("tags") or []), tags_added=[], tag_notes=[])
        notes.append("The tag list could not be filled up with search suggestions; it is shown as written.")

    try:
        from win_engine.analysis.channel_description import build_description

        arranged = build_description(
            str(package.get("description") or ""), hashtags=list(package.get("hashtags") or []), profile=profile,
            exact_quote=exact_quote, script=script, viewer_line=description_line, facts=description_facts,
            sources=sources, credits=credits, short=short, quote=quote,
        )
        result.update(description=arranged.get("description") or "", hashtags=arranged.get("hashtags") or [],
                      description_notes=arranged.get("notes") or [])
    except Exception as exc:
        logger.warning("The channel description step failed: %s", type(exc).__name__)
        result.update(description=str(package.get("upload_description") or package.get("description") or ""),
                      hashtags=list(package.get("hashtags") or []), description_notes=[])
        notes.append("The description could not be arranged for this channel; it is shown as written.")

    try:
        from win_engine.analysis.timing_ideas import build_timing_ideas

        result["timing_ideas"] = build_timing_ideas(
            package.get("upload_timing") if isinstance(package.get("upload_timing"), dict) else None,
            profile=profile, videos=videos or [], uploads_per_day=int(uploads_per_day or 0), now=now,
        )
    except Exception as exc:
        logger.warning("The posting-time plan step failed: %s", type(exc).__name__)
        result["timing_ideas"] = {}  # the key stays; the screen shows no plan for an empty one
        notes.append("The posting-time plan could not be made.")

    result["notes"] = notes
    return result


def with_channel_package(
    package: Any, *, payload: Any, channel: dict[str, Any] | None, settings: Any, short: bool = True,
) -> Any:
    """A copy of the package with ``channel_package`` ({} for a channel without a profile).

    ``short`` is the route's own answer to "is this video a Short?", the one
    the rest of the package was made with.
    """

    if not isinstance(package, dict):
        return package
    result = dict(package)
    profile = profile_for(channel)
    if not profile:
        result["channel_package"] = {}
        return result
    try:
        # "auto" writes in the video's language, as in the route.
        language = str(getattr(payload, "language", "") or "")
        if language.strip().lower() == "auto":
            language = str(getattr(payload, "video_language", "") or "")
        videos = channel_uploads(channel_id_for(profile, channel), settings)
        result["channel_package"] = build_channel_package(
            result,
            channel=channel,
            script=str(getattr(payload, "script", "") or ""),
            exact_quote=str(getattr(payload, "exact_quote", "") or ""),
            on_screen_text=str(getattr(payload, "on_screen_text", "") or ""),
            unique_angle=str(getattr(payload, "unique_angle", "") or ""),
            region=str(getattr(payload, "region", "") or ""),
            language=language or "english",
            description_line=str(getattr(payload, "description_line", "") or ""),
            description_facts=str(getattr(payload, "description_facts", "") or ""),
            sources=str(getattr(payload, "sources", "") or ""),
            # The creator's credit lines for this video, else the footer saved in Settings: never both.
            credits=str(getattr(payload, "credits", "") or result.get("description_footer") or ""),
            uploads_per_day=int(getattr(payload, "uploads_per_day", 0) or 0),
            title_ideas=str(getattr(payload, "title_ideas", "") or ""),
            tag_ideas=str(getattr(payload, "tag_ideas", "") or ""),
            videos=videos,
            # The answer is made now, so its plan can say when to start.
            now=_now(),
            short=short,
        )
    except Exception as exc:  # the package itself always goes out
        logger.warning("The channel package could not be built: %s", type(exc).__name__)
        result["channel_package"] = {}
    return result
