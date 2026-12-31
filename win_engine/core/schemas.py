from __future__ import annotations

import json
import re
from datetime import date, datetime, timezone
from typing import Any, Dict, List, Literal

from pydantic import BaseModel, ConfigDict, Field, StrictInt, field_validator, model_validator

from win_engine.analysis.text_tokens import unicode_words
from win_engine.core.regions import REGION_ALIASES
from win_engine.feedback.settings_store import DESCRIPTION_FOOTER_MAX_LENGTH

# Record ids are SQLite row ids: a positive 64-bit integer. A larger number
# names no record, and handed to the driver it raised an OverflowError (a 500)
# instead of being refused as invalid input.
MAX_RECORD_ID = 2**63 - 1


def normalize_region(value: str) -> str:
    key = value.strip().casefold()
    return REGION_ALIASES.get(key, key)


def _require_words(value: str) -> str:
    # Emoji or punctuation alone gives research nothing to search for, and the
    # search would spend its quota before generation could say so.
    if not unicode_words(value, min_length=1):
        raise ValueError("Enter at least one word.")
    return value


# The channel a package is for, as the creator names it: empty for the
# connected channel, else a title, @handle, id or channel address. Longer text
# is refused (422) rather than cut: a cut name would match no earlier package.
TARGET_CHANNEL_MAX_LENGTH = 120


def _target_channel_field():
    return Field(
        default="", max_length=TARGET_CHANNEL_MAX_LENGTH,
        description="Channel this video is for. Empty means the connected channel; another channel's name "
                    "keeps the connected channel's history and timing out of the package.",
    )


# What the creator reads when the channel field holds no name at all.
TARGET_CHANNEL_EMPTY_NAME = (
    "Type the channel's name or handle after the @, or leave the field empty for the connected channel."
)


def _clean_target_channel(value: str) -> str:
    # One line of text: a pasted name with a line break or a tab is still the same channel.
    cleaned = re.sub(r"\s+", " ", value).strip()
    # "@" or "@ " names no channel. Read as empty it meant the connected
    # channel, whose history then shaped a package the creator had started to
    # address to another one. Refused, so they finish the name or clear it.
    # (The same reading as creator_brief.channel_key: spaces and leading "@" dropped.)
    if cleaned and not cleaned.replace(" ", "").lstrip("@"):
        raise ValueError(TARGET_CHANNEL_EMPTY_NAME)
    return cleaned


class _Request(BaseModel):
    # Whitespace is stripped before length checks, so "   " cannot pass min_length=1.
    model_config = ConfigDict(str_strip_whitespace=True)


class AnalyzeRequest(_Request):
    script: str = Field(..., min_length=1, max_length=12000, description="Video script or content to analyze")
    video_language: str = Field(default="english", max_length=40, description="Spoken language in the video (english, tamil)")
    language: str = Field(default="english", max_length=40, description="Selected SEO output language (english, tamil, tanglish, etc.)")
    region: str = Field(default="global", max_length=40, description="Target region (global, india, us, etc.)")
    audience_type: str = Field(default="general", max_length=40, description="Target audience type (General, Local, Diaspora)")
    target_audience: str = Field(default="", max_length=200, description="Specific viewer the video is for")
    viewer_promise: str = Field(default="", max_length=300, description="What the viewer will get, learn, feel, or see")
    unique_angle: str = Field(default="", max_length=300, description="What makes this video different")
    proof: str = Field(default="", max_length=300, description="Proof, footage, result, or personal experience")
    video_format: str = Field(default="", max_length=80, description="Vlog, tutorial, Short, review, story, challenge, etc.")
    title_style: str = Field(default="balanced", max_length=80, description="Searchable, curiosity-led, or balanced")
    thumbnail_idea: str = Field(default="", max_length=200, description="Optional thumbnail direction")
    duration_seconds: float | None = Field(default=None, ge=1, le=86400)
    exact_quote: str = Field(default="", max_length=2000)
    on_screen_text: str = Field(default="", max_length=2000)
    voice_over: str = Field(default="", max_length=20, description="present, none, or unknown")
    visual_requirements: str = Field(default="", max_length=500)
    factual_claims: str = Field(default="", max_length=1000)
    claim_restrictions: str = Field(default="", max_length=1000)
    creator_intent: str = Field(default="", max_length=500)
    content_constraints: str = Field(default="", max_length=1000)
    target_channel: str = _target_channel_field()
    # The creator's own text for the channel package's upload-ready description
    # (see analysis/channel_package.py). Placed verbatim, never rewritten.
    description_line: str = Field(default="", max_length=300, description="Who the video is for, one line")
    description_facts: str = Field(default="", max_length=1500, description="The creator's own checked fact sentences")
    sources: str = Field(default="", max_length=2000, description="Sources for the facts, one line")
    credits: str = Field(default="", max_length=2000, description="Licence and credit lines for the end of the description")
    uploads_per_day: int = Field(default=0, ge=0, le=6, description="Planned uploads a day; 0 = the channel profile's own")
    title_ideas: str = Field(default="", max_length=600, description="The creator's own title ideas, one per line")
    tag_ideas: str = Field(default="", max_length=600, description="Tags the creator already checked, separated by commas")
    keep_back: str = Field(
        default="", max_length=300,
        description="People or things the channel package must not name, separated by commas (a story's turn)",
    )

    @field_validator("target_channel")
    @classmethod
    def clean_target_channel(cls, value: str) -> str:
        return _clean_target_channel(value)

    @field_validator("region")
    @classmethod
    def normalize_analyze_region(cls, value: str) -> str:
        return normalize_region(value) or "global"

    @field_validator("voice_over")
    @classmethod
    def normalize_voice_over(cls, value: str) -> str:
        from win_engine.analysis.source_cues import normalize_voice_over
        return normalize_voice_over(value)

    @field_validator("script")
    @classmethod
    def script_has_words(cls, value: str) -> str:
        return _require_words(value)


class AnalyzeResponse(BaseModel):
    title: str
    description: str
    tags: List[str]
    hashtags: List[str]
    intent: str
    content_angle: str
    title_variants: List[str]
    title_optimization: Dict[str, Any]
    title_thumbnail_packages: List[Dict[str, Any]] = Field(default_factory=list)
    content_audit: Dict[str, Any]
    cache_policy: str
    research_warnings: List[str]
    generation_source: str = "fallback"
    creator_brief: Dict[str, Any] = Field(default_factory=dict)
    research_queries: List[Dict[str, str]] = Field(default_factory=list)
    research_decision: Dict[str, Any] = Field(default_factory=dict)
    multilang: Dict[str, Any] = Field(default_factory=dict)
    youtube_results: List[Dict[str, Any]]
    top_opportunities: List[Dict[str, Any]]
    keyword_signals: List[Dict[str, Any]]
    keyword_research: Dict[str, Any] = Field(default_factory=dict)
    entity_signals: List[Dict[str, Any]]
    upload_timing: Dict[str, Any]
    thumbnail_intelligence: Dict[str, Any]
    opportunity_gap_analysis: Dict[str, Any]
    competitor_shadow: Dict[str, Any]
    language_strategy: Dict[str, Any]
    pacing_analysis: Dict[str, Any]
    channel_intelligence: Dict[str, Any]
    content_graph_strategy: Dict[str, Any]
    thumbnail_strategy: Dict[str, Any]
    chapters: List[Dict[str, str]]
    session_expansion: Dict[str, Any]
    binge_bridge: str
    automation_workflow: Dict[str, Any]
    performance_sync: Dict[str, Any]
    learning_engine: Dict[str, Any]
    winning_patterns: Dict[str, Any]
    ctr_prediction: Dict[str, Any]
    # The same content as ctr_prediction under the name that says what it is:
    # a wording heuristic for the lead title, never a CTR or views estimate.
    title_wording_score: Dict[str, Any] = Field(default_factory=dict)
    ab_test_pack: Dict[str, str]
    internal_scorecard: Dict[str, Any]
    historical_comparison: Dict[str, Any]
    history_run_id: int | None = None
    generation_quality: Dict[str, Any] = Field(default_factory=dict)
    personalization: Dict[str, Any] = Field(default_factory=dict)
    generation_trace: Dict[str, Any] = Field(default_factory=dict)
    retention_assistant: Dict[str, Any] = Field(default_factory=dict)
    # What matters before upload, as items {"id", "label", "status", "detail",
    # "source"} (analysis.upload_checklist). Empty on packages saved before it existed.
    upload_checklist: List[Dict[str, Any]] = Field(default_factory=list)


class AnalyzeUploadResponse(AnalyzeResponse):
    """/analyze's answer: the package plus its upload-ready description.

    Kept off AnalyzeResponse, which the generator also uses for the payload it
    saves to History: the channel footer is joined on at response time from
    the current setting and never stored (see feedback.settings_store), so the
    quality gate and History only ever see the generated description.
    """

    upload_description: str
    description_footer: str
    upload_description_warning: str | None = None
    # The package shaped for the channel it is for: ranked and styled titles,
    # the tag list filled up with search suggestions, the description arranged
    # for pasting, and a posting-time plan (analysis.channel_package). Joined at
    # response time like the fields above; {} for a channel without a profile.
    channel_package: Dict[str, Any] = Field(default_factory=dict)


# Line breaks as the browser or a paste may send them, all made "\n".
_FOOTER_LINE_BREAKS = re.compile(r"\r\n?|[\u2028\u2029]")
# Control characters other than a line break or a tab: invisible in the
# Settings box, and pasted into YouTube they show as boxes or are refused.
_FOOTER_CONTROLS = re.compile(r"[\x00-\x08\x0b-\x1f\x7f]")


def clean_description_footer(value: str) -> str:
    """The footer as it is saved and appended: trimmed, "\n" line breaks, no "<" or ">".

    YouTube refuses a description with "<" or ">" ("<3", "->"), so the footer
    gets the same replacement as the generated description above it.
    """
    from win_engine.generation.seo_generator import _youtube_safe

    text = _FOOTER_CONTROLS.sub("", _FOOTER_LINE_BREAKS.sub("\n", value))
    text = _youtube_safe("\n".join(line.rstrip() for line in text.split("\n")).strip())
    if len(text) > DESCRIPTION_FOOTER_MAX_LENGTH:
        raise ValueError(
            f"Keep the footer to {DESCRIPTION_FOOTER_MAX_LENGTH:,} characters or fewer; this one has {len(text):,}."
        )
    return text


class DescriptionFooterRequest(_Request):
    """The channel-wide description footer; an empty one clears it.

    The footer is required and unknown fields are refused: with a misspelled
    field ({"text": ...}) a default would quietly clear the music credit.
    """

    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")

    footer: str = Field(..., description="Closing lines added to every copied description; empty clears it")

    @field_validator("footer")
    @classmethod
    def clean_footer(cls, value: str) -> str:
        return clean_description_footer(value)


class DeleteHistoryRunsRequest(_Request):
    # Strict: JSON true would otherwise be read as 1 and delete package #1.
    run_ids: List[StrictInt] = Field(..., min_length=1, max_length=100)

    @field_validator("run_ids")
    @classmethod
    def validate_run_ids(cls, values: List[int]) -> List[int]:
        unique = list(dict.fromkeys(values))
        if any(value <= 0 for value in unique):
            raise ValueError("Every history run ID must be a positive integer.")
        if any(value > MAX_RECORD_ID for value in unique):
            raise ValueError("A history run ID is larger than any saved package's.")
        return unique


def _utc_timestamp(value: str | None) -> str | None:
    """An ISO-8601 time with a zone, stored in UTC so times compare correctly."""
    if value is None or not value.strip():
        return None
    try:
        parsed = datetime.fromisoformat(value.strip().replace("Z", "+00:00"))
    except ValueError as exc:
        raise ValueError("Use an ISO-8601 date and time, for example 2026-09-01T18:30:00+05:30.") from exc
    if parsed.tzinfo is None:
        raise ValueError("Include a time zone, for example 2026-09-01T18:30:00+05:30 or ...Z for UTC.")
    try:
        return parsed.astimezone(timezone.utc).isoformat()
    except OverflowError as exc:
        # 9999-12-31T23:59-10:00 is year 10000 in UTC: not a time a video was published.
        raise ValueError("Use a publication time between the years 1 and 9999 in UTC.") from exc


class LinkVideoRequest(_Request):
    youtube_video_id: str = Field(..., min_length=11, max_length=200)
    published_at: str | None = Field(default=None, max_length=40)
    selected_title: str | None = Field(default=None, max_length=100)
    selected_thumbnail_package: str | None = Field(default=None, max_length=100)
    selected_description: str | None = Field(default=None, max_length=5000)
    selected_tags: List[str] = Field(default_factory=list, max_length=12)
    selected_hashtags: List[str] = Field(default_factory=list, max_length=3)
    format: str | None = Field(default=None, max_length=80)
    language: str | None = Field(default=None, max_length=40)
    region: str | None = Field(default=None, max_length=40)
    notes: str | None = Field(default=None, max_length=2000)
    # Relinking deletes the evidence collected for the package's current video.
    replace_existing_evidence: bool = False

    @field_validator("published_at")
    @classmethod
    def parse_published_at(cls, value: str | None) -> str | None:
        return _utc_timestamp(value)

    @field_validator("selected_tags", "selected_hashtags")
    @classmethod
    def bound_tags(cls, values: List[str]) -> List[str]:
        if any(len(value) > 100 for value in values):
            raise ValueError("Each tag must be at most 100 characters.")
        return values

    @field_validator("region")
    @classmethod
    def normalize_link_region(cls, value: str | None) -> str | None:
        return normalize_region(value) if value else value


class RefreshPublishedVideoRequest(_Request):
    """The optional body of a linked video's refresh; without one it refreshes as before."""

    # Try once more each 24h, 7d and 28d window whose attempts are used up.
    # A completed window is never touched by the retry.
    retry_failed_windows: bool = False


class UpdatePublishedVideoRequest(_Request):
    selected_title: str | None = Field(default=None, max_length=100)
    selected_thumbnail_package: str | None = Field(default=None, max_length=100)
    selected_description: str | None = Field(default=None, max_length=5000)
    notes: str | None = Field(default=None, max_length=2000)

    @model_validator(mode="after")
    def require_a_change(self):
        if not any(getattr(self, field) is not None for field in self.model_fields_set):
            raise ValueError("Provide at least one field to update.")
        return self


class ComparableMetadataRequest(_Request):
    language: str | None = Field(default=None, max_length=40)
    format: str | None = Field(default=None, max_length=40)
    duration_bucket: str | None = Field(default=None, max_length=30)
    topic_category: str | None = Field(default=None, max_length=80)


class SelectPackageRequest(_Request):
    package_id: str = Field(..., min_length=1, max_length=64, pattern=r"^[A-Za-z0-9_-]+$")


IdeaStatus = Literal["idea", "scripted", "package_generated", "published", "archived"]


class CreateIdeaRequest(_Request):
    topic: str = Field(..., min_length=1, max_length=300)
    notes: str = Field(default="", max_length=5000)
    format: str = Field(default="unknown", max_length=40)
    language: str = Field(default="english", max_length=40)
    region: str = Field(default="global", max_length=40)
    visual_or_background: str = Field(default="", max_length=1000)
    on_screen_text: str = Field(default="", max_length=2000)
    target_duration_seconds: float | None = Field(default=None, ge=1, le=86400)
    emotion_or_intent: str = Field(default="", max_length=300)
    search_angle: str = Field(default="", max_length=500)
    browse_angle: str = Field(default="", max_length=500)
    audience_angle: str = Field(default="", max_length=500)
    status: IdeaStatus = "idea"

    @field_validator("region")
    @classmethod
    def normalize_idea_region(cls, value: str) -> str:
        return normalize_region(value) or "global"

    @field_validator("topic")
    @classmethod
    def topic_has_words(cls, value: str) -> str:
        return _require_words(value)


class UpdateIdeaRequest(_Request):
    topic: str | None = Field(default=None, min_length=1, max_length=300)
    notes: str | None = Field(default=None, max_length=5000)
    format: str | None = Field(default=None, max_length=40)
    language: str | None = Field(default=None, max_length=40)
    region: str | None = Field(default=None, max_length=40)
    visual_or_background: str | None = Field(default=None, max_length=1000)
    on_screen_text: str | None = Field(default=None, max_length=2000)
    target_duration_seconds: float | None = Field(default=None, ge=1, le=86400)
    emotion_or_intent: str | None = Field(default=None, max_length=300)
    search_angle: str | None = Field(default=None, max_length=500)
    browse_angle: str | None = Field(default=None, max_length=500)
    audience_angle: str | None = Field(default=None, max_length=500)
    status: IdeaStatus | None = None

    @field_validator("region")
    @classmethod
    def normalize_idea_region(cls, value: str | None) -> str | None:
        return (normalize_region(value) or "global") if isinstance(value, str) else value

    @field_validator("topic")
    @classmethod
    def topic_has_words(cls, value: str | None) -> str | None:
        return _require_words(value) if isinstance(value, str) else value

    @model_validator(mode="after")
    def require_an_update(self):
        if not self.model_fields_set:
            raise ValueError("Provide at least one idea field to update.")
        if any(getattr(self, field) is None for field in self.model_fields_set):
            raise ValueError("Idea fields cannot be set to null.")
        return self


class GenerateIdeaRequest(_Request):
    script: str = Field(default="", max_length=12000)
    target_channel: str = _target_channel_field()

    @field_validator("target_channel")
    @classmethod
    def clean_target_channel(cls, value: str) -> str:
        return _clean_target_channel(value)


class GenerateFromDemandRequest(_Request):
    """Optional body of a demand snapshot's "generate": only which channel the package is for."""

    target_channel: str = _target_channel_field()

    @field_validator("target_channel")
    @classmethod
    def clean_target_channel(cls, value: str) -> str:
        return _clean_target_channel(value)


class AiShortsGenerateRequest(_Request):
    """A quote and nothing else: the AI Shorts planner and its lean package work from it.

    Unknown fields are refused rather than ignored, so a misspelled field in the
    page is reported instead of silently falling back to a default.
    """

    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")

    quote: str = Field(..., min_length=6, max_length=400, description="The quote the Short shows; the only required input")
    language: str = Field(default="english", max_length=40, description="Language of the on-screen text and the SEO package")
    # Strict: JSON true would otherwise be read as 1 part, and "2" as 2.
    parts: StrictInt = Field(default=2, ge=1, le=3, description="Eight-second Google Flow parts (1 to 3)")
    mood_hint: str = Field(default="", max_length=200, description="Optional feeling or scene direction for the planner")
    region: str = Field(default="global", max_length=40, description="Target region (global, india, us, etc.)")
    target_channel: str = _target_channel_field()

    @field_validator("target_channel")
    @classmethod
    def clean_target_channel(cls, value: str) -> str:
        return _clean_target_channel(value)

    @field_validator("region")
    @classmethod
    def normalize_ai_shorts_region(cls, value: str) -> str:
        return normalize_region(value) or "global"

    @field_validator("language")
    @classmethod
    def normalize_ai_shorts_language(cls, value: str) -> str:
        return value.strip().lower() or "english"

    @field_validator("quote")
    @classmethod
    def quote_has_words(cls, value: str) -> str:
        return _require_words(value)


class CreateWatchChannelRequest(_Request):
    channel_id: str = Field(..., min_length=3, max_length=100)
    notes: str = Field(default="", max_length=2000)


class CreateWatchVideoRequest(_Request):
    video_id: str = Field(..., min_length=11, max_length=200)
    notes: str = Field(default="", max_length=2000)


class UpdateWatchRequest(_Request):
    notes: str | None = Field(default=None, max_length=2000)
    state: Literal["active", "archived"] | None = None

    @model_validator(mode="after")
    def valid_watch_update(self):
        if not self.model_fields_set:
            raise ValueError("Provide a watchlist update.")
        if any(getattr(self, field) is None for field in self.model_fields_set):
            raise ValueError("Watchlist fields cannot be null.")
        return self


class DemandResearchRequest(_Request):
    topic: str = Field(..., min_length=1, max_length=300)
    language: str = Field(default="", max_length=40)
    format: str = Field(default="", max_length=40)
    region: str = Field(default="", max_length=40)
    audience_context: str = Field(default="", max_length=500)

    @field_validator("region")
    @classmethod
    def normalize_demand_region(cls, value: str) -> str:
        return normalize_region(value)

    @field_validator("topic")
    @classmethod
    def topic_has_words(cls, value: str) -> str:
        return _require_words(value)


class RecordExperimentRequest(_Request):
    youtube_video_id: str = Field(..., min_length=11, max_length=11)
    old_title: str | None = Field(default=None, max_length=100)
    new_title: str | None = Field(default=None, max_length=100)
    old_thumbnail: str | None = Field(default=None, max_length=1000)
    new_thumbnail: str | None = Field(default=None, max_length=1000)
    reason: str | None = Field(default=None, max_length=1000)
    performance_before: Dict[str, Any] = Field(default_factory=dict, max_length=40)

    @field_validator("performance_before")
    @classmethod
    def plain_json_baseline(cls, value: Dict[str, Any]) -> Dict[str, Any]:
        # Saved as given and returned by every read of the video's experiments:
        # a NaN, an Infinity or a lone surrogate in it made each read a 500.
        try:
            json.dumps(value, allow_nan=False, ensure_ascii=False).encode("utf-8")
        except ValueError as exc:  # UnicodeEncodeError is a ValueError too
            raise ValueError("Use finite numbers and plain text only.") from exc
        return value


ExperimentStatus = Literal["draft", "planned", "active", "paused", "completed", "cancelled", "inconclusive"]
ExperimentMode = Literal["controlled", "observational"]
ExperimentRole = Literal["control", "variant", "observational_reference"]
ExperimentMetric = Literal["views", "average_view_percentage", "likes", "comments", "engagement_rate"]
# Fewer videos per group than this never supports a comparison (see audit_experiment).
MINIMUM_GROUP_SAMPLE = 5


def _iso_date(value: str | None) -> str | None:
    if value is None or not value.strip():
        return None
    try:
        return date.fromisoformat(value.strip()[:10]).isoformat()
    except ValueError as exc:
        raise ValueError("Use an ISO date, for example 2026-09-01.") from exc


class CreateStructuredExperimentRequest(_Request):
    name: str = Field(..., min_length=1, max_length=160)
    description: str = Field(default="", max_length=2000)
    hypothesis: str = Field(..., min_length=1, max_length=1000)
    mode: ExperimentMode = "controlled"
    status: ExperimentStatus = "draft"
    variable: str = Field(..., min_length=1, max_length=100)
    variable_category: str = Field(default="", max_length=100)
    control_definition: str = Field(..., min_length=1, max_length=1000)
    variant_definition: str = Field(..., min_length=1, max_length=1000)
    success_metric: ExperimentMetric = "views"
    secondary_metrics: list[ExperimentMetric] = Field(default_factory=list, max_length=4)
    target_sample_size: int | None = Field(default=None, ge=2 * MINIMUM_GROUP_SAMPLE, le=1000)
    minimum_sample_size: int = Field(default=MINIMUM_GROUP_SAMPLE, ge=MINIMUM_GROUP_SAMPLE, le=100)
    observation_window: Literal["24h", "7d", "28d"] = "24h"
    start_date: str | None = Field(default=None, max_length=40)
    end_date: str | None = Field(default=None, max_length=40)
    notes: str = Field(default="", max_length=3000)

    @field_validator("start_date", "end_date")
    @classmethod
    def parse_dates(cls, value: str | None) -> str | None:
        return _iso_date(value)

    @model_validator(mode="after")
    def validate_experiment(self):
        self.secondary_metrics = list(dict.fromkeys(metric for metric in self.secondary_metrics if metric != self.success_metric))
        if self.target_sample_size is not None and self.target_sample_size < self.minimum_sample_size * 2:
            raise ValueError("Target sample size must cover the minimum control and variant samples.")
        if self.status not in {"draft", "planned"}:
            raise ValueError("New experiments must start as draft or planned.")
        if self.start_date and self.end_date and self.end_date < self.start_date:
            raise ValueError("The end date cannot be before the start date.")
        return self


class UpdateStructuredExperimentRequest(_Request):
    name: str | None = Field(default=None, min_length=1, max_length=160)
    description: str | None = Field(default=None, max_length=2000)
    hypothesis: str | None = Field(default=None, min_length=1, max_length=1000)
    status: ExperimentStatus | None = None
    target_sample_size: int | None = Field(default=None, ge=2 * MINIMUM_GROUP_SAMPLE, le=1000)
    start_date: str | None = Field(default=None, max_length=40)
    end_date: str | None = Field(default=None, max_length=40)
    notes: str | None = Field(default=None, max_length=3000)

    @field_validator("start_date", "end_date")
    @classmethod
    def parse_dates(cls, value: str | None) -> str | None:
        return _iso_date(value)

    @model_validator(mode="after")
    def require_experiment_update(self):
        if not self.model_fields_set:
            raise ValueError("Provide at least one experiment update.")
        # A blank or null date clears it, as a new experiment may have none;
        # every other field keeps a value.
        if any(getattr(self, field) is None for field in self.model_fields_set - {"start_date", "end_date"}):
            raise ValueError("Experiment fields cannot be set to null.")
        if self.start_date and self.end_date and self.end_date < self.start_date:
            raise ValueError("The end date cannot be before the start date.")
        return self


class AssignExperimentVideoRequest(_Request):
    published_video_link_id: StrictInt = Field(..., ge=1, le=MAX_RECORD_ID)
    role: ExperimentRole
    notes: str = Field(default="", max_length=1000)
