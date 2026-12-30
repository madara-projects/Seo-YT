/**
 * View models for the History and Dashboard payloads.
 *
 * Same reasoning as `types.ts`: the generated OpenAPI schema types these
 * endpoints as bare objects because the Pydantic models return plain dicts.
 * Every field is optional or explicitly nullable — the backend omits or nulls
 * what it cannot evidence, and the UI must render that as "Unavailable"
 * rather than as a zero.
 */
import type { AiShortsRunMarker } from "./types";
import type { UploadDescriptionFields } from "./descriptionFooterTypes";

export interface RecentRun {
  id: number;
  title?: string;
  title_score?: number | null;
  /** The same score under the name that says what it is. */
  title_wording_score?: number | null;
  opportunity_score?: number | null;
  created_at?: string;
}

export interface AngleEffectiveness {
  content_angle?: string;
  run_count?: number;
  avg_title_score?: number | null;
  /** The same average under the name that says what it is. */
  avg_title_wording_score?: number | null;
}

/** Historical name: a title ranked by the wording heuristic, not by any result. */
export interface WinningTitle {
  title?: string;
  title_score?: number | null;
  title_wording_score?: number | null;
  opportunity_label?: string;
}

export interface RetentionPattern {
  retention_risk?: string;
  count?: number;
}

export interface LearningSummary {
  /** "wording_heuristic_ranking": what the angle and title lists are ranked by. */
  basis?: string;
  /** False: nothing here reads a published video's results. */
  performance_evidence?: boolean;
  /** What the ranking is and is not, in the backend's words. */
  ranking_note?: string;
  /** "all_saved_packages", with a sentence saying the averages are not one channel's results. */
  runs_scope?: string;
  runs_scope_note?: string;
  angle_effectiveness?: AngleEffectiveness[];
  winning_titles?: WinningTitle[];
  retention_pattern?: RetentionPattern[];
  recent_runs?: RecentRun[];
}

export interface Scorecard {
  total_runs?: number;
  avg_title_score?: number | null;
  /** The same average under its newer name, when the backend sends it. */
  avg_title_wording_score?: number | null;
  avg_opportunity_score?: number | null;
  recent_title_score_avg?: number | null;
  recent_opportunity_score_avg?: number | null;
  title_score_delta_vs_previous_window?: number | null;
  opportunity_delta_vs_previous_window?: number | null;
  dominant_opportunity_label?: string | null;
  dominant_retention_risk?: string | null;
  score_trend?: string;
  /** "all_saved_packages", with a sentence saying the averages are not one channel's results. */
  runs_scope?: string;
  runs_scope_note?: string;
}

export interface OwnedChannel {
  id?: string;
  title?: string;
}

export interface LatestSync {
  synced_at?: string | null;
  channel?: OwnedChannel;
  period?: { start?: string; end?: string };
  current_28_days?: { views?: number | null; estimatedMinutesWatched?: number | null } | null;
  /** Parts YouTube refused or never answered during this sync: "uploads", "analytics". */
  partial_failures?: string[];
}

export interface OwnedPerformance {
  /**
   * Present exactly when a channel is connected, even while its id and title
   * are still empty (a connection whose first lookup failed).
   */
  channel?: OwnedChannel | null;
  /** Null unless the sync belongs to the connected channel. */
  latest_sync?: LatestSync | null;
  /** Null when Analytics has no 28-day figure; never a sum of lifetime views. */
  total_views?: number | null;
  total_likes?: number | null;
  views_28_days?: number | null;
  likes_28_days?: number | null;
  lifetime_views?: number | null;
  subscribers?: number | null;
  video_count?: number | null;
  max_views?: number | null;
  /** The 28-day Analytics total, else the sum over linked videos with watch time, else null. */
  estimated_watch_minutes?: number | null;
  /** Every linked video. */
  linked_videos_count?: number | null;
  /** The linked videos that contribute to `estimated_watch_minutes`. */
  linked_videos_with_watch_time?: number | null;
  videos?: unknown[];
}

export interface SystemStatus {
  database_ok?: boolean;
  /** Null when the database could not be read. */
  snapshot_count?: number | null;
  analysis_count?: number | null;
  /** An exception type name only. */
  error?: string | null;
}

export interface HistorySummary {
  learning?: LearningSummary;
  scorecard?: Scorecard;
  owned_performance?: OwnedPerformance;
  status?: SystemStatus;
}

export interface HistoryRun {
  id: number;
  created_at?: string;
  title?: string;
  opportunity_score?: number | null;
  title_score?: number | null;
  /** The wording heuristic under its newer name, when the backend sends it. */
  title_wording_score?: number | null;
  query?: string;
  has_full_package?: boolean;
  linked_video_link_id?: number | null;
  linked_youtube_video_id?: string | null;
  selected_package_id?: string | null;
  package_selected_at?: string | null;
  /**
   * Which channel the package was written for, when the list returns it
   * (`creator_brief.target_channel` / `channel_scope` / `channel_title`).
   * Absent on servers that do not send it: the row then shows no channel.
   */
  target_channel?: string | null;
  channel_scope?: "connected" | "other" | "none_connected" | string | null;
  channel_title?: string | null;

  /**
   * Shown on each row and matched by search. Older records may have neither,
   * and the list then falls back to "General".
   */
  content_angle?: string | null;
  intent?: string | null;

  /**
   * Where the package was written. The saved payload carries
   * `source_page: "ai_shorts"` and an `ai_shorts` block naming the plan; a
   * list row shows the chip once the server copies them out of the payload.
   */
  source_page?: string | null;
  ai_shorts?: AiShortsRunMarker | null;
}

export interface HistoryRunsResponse {
  runs?: HistoryRun[];
  /** Every saved package, not just this page. */
  total?: number;
  limit?: number;
  offset?: number;
}

/** The creator's recorded choice (`analysis_package_selections`). */
export interface PackageSelection {
  generated_package_id?: string | null;
  /** With the footer keys beside `description`, added by the server when it is read. */
  package?: ({
    package_id?: string;
    title?: string;
    description?: string;
    tags?: string[];
    hashtags?: string[];
  } & UploadDescriptionFields) | null;
  selected_at?: string | null;
}

/** Measured numbers for a linked video; each is null when unknown, never 0. */
export interface LinkedPerformance {
  views?: number | null;
  likes?: number | null;
  comments?: number | null;
  shares?: number | null;
  like_rate_percent?: number | null;
  comment_rate_percent?: number | null;
  average_view_percentage?: number | null;
  average_view_duration_seconds?: number | null;
  snapshot_window?: string | null;
  captured_at?: string | null;
}

/** `linked_package_report`: the package joined to what was published and measured. */
export interface LinkedVideoReport {
  linked?: boolean;
  link_id?: number;
  /** The linked video's id. There is no `youtube_video_id` key here. */
  video_id?: string;
  ownership_verified?: boolean;
  /** "verified" when the ownership check passed; learning needs it with the flag. */
  ownership_state?: string;
  verified_channel_id?: string | null;
  published_at?: string | null;
  /** Public or owned metadata; any field may be null when only partial data exists. */
  youtube?: { title?: string | null; description?: string | null; tags?: string[] | null } | null;
  package_usage?: {
    attribution_status?: "creator_selected" | "unknown" | string;
    attribution_note?: string;
    generated_title?: string;
    /** The title the lookup read from YouTube; null when none was read (never the selected title standing in). */
    uploaded_title?: string | null;
    /** Null when the uploaded title is unknown: there is nothing to compare. */
    title_match?: boolean | null;
    /** Null when the lookup could not read the description. */
    description_match_percent?: number | null;
    generated_tags?: string[];
    /** The three tag lists are null when the lookup could not read the video's tags, never [] for unknown. */
    uploaded_tags?: string[] | null;
    matching_tags?: string[] | null;
    missing_generated_tags?: string[] | null;
    /** Which uploaded fields the stored metadata holds; older servers omit it. */
    uploaded_metadata_known?: { title?: boolean; tags?: boolean; description?: boolean } | null;
  };
  performance?: LinkedPerformance;
  /** The labels learning groups videos by; `{}` for a link that predates them. */
  comparable_metadata?: ComparableMetadata | null;
  /** Every collection attempt and window for the video, oldest first. */
  snapshots?: LinkedSnapshot[];
  diagnosis?: {
    /** Compares completed windows only. */
    verdict?: string;
    what_worked?: string[];
    needs_improvement?: string[];
    confidence?: string;
    learning_eligible?: boolean;
    attribution_note?: string;
    /** The rule generation uses: verified, labelled, and a completed 24-hour window. Older servers omit it. */
    counts_toward_generation?: boolean;
    /**
     * The first rule the video fails when it does not count: "no_channel",
     * "other_channel", "unverified", "labels" or "window"; null when it counts.
     * Older servers omit it.
     */
    not_counted_reason?: string | null;
    /** Whether enough comparable videos existed for the verdict to compare with their median. */
    peer_baseline_available?: boolean;
    /** The window the verdict used ("24h", "7d", "28d"), or "none"/null before any completed. */
    window?: string | null;
    /**
     * How many comparable videos the server counted for the peer baseline, sent
     * even when too few to compare with. It is 0 or null as well when the server
     * did not look (no completed window, or a label unknown), so 0 never means
     * that none exist.
     */
    baseline_sample_size?: number | null;
  };
}

/** The four labels comparable videos must share; "unknown" is the stored placeholder. */
export interface ComparableLabels {
  language?: string | null;
  format?: string | null;
  duration_bucket?: string | null;
  topic_category?: string | null;
}

/** `published_video_comparable_metadata`, with where each label came from. */
export interface ComparableMetadata extends ComparableLabels {
  link_id?: number;
  /** "package", "creator" or "unknown" per label. */
  sources?: Partial<Record<keyof ComparableLabels, string>>;
  updated_at?: string | null;
}

/** `PATCH /api/published-videos/{id}/comparable-metadata`: only the labels sent change; null stores "unknown". */
export type ComparableMetadataUpdate = Partial<Record<keyof ComparableLabels, string | null>>;

export interface ComparableMetadataResult {
  status?: string;
  link_id?: number;
  comparable_metadata?: ComparableMetadata | null;
}

/** One row of `video_performance_snapshots`, the parts History reads. */
export interface LinkedSnapshot {
  snapshot_window?: string | null;
  snapshot_status?: string | null;
  attempt_count?: number | null;
  /** The window is still collected on the next refresh. */
  retry_allowed?: boolean;
  /** A named window that never completed and has used every attempt; older servers omit it. */
  retry_exhausted?: boolean;
  /** A completed window whose traffic breakdown failed every attempt; older servers omit it. */
  traffic_retry_exhausted?: boolean;
}

/** `POST /api/published-videos/{id}/refresh`: what was collected, and the report rebuilt from it. */
export interface LinkedVideoRefreshResult {
  /** What the refresh did, in the server's words. */
  message?: string;
  /** Set when only public counts could be read (no connected channel, or Analytics failed). */
  oauth_fallback?: boolean;
  report?: LinkedVideoReport;
}

export interface HistoryRunDetail {
  id: number;
  created_at?: string;
  query?: string;
  intent?: string;
  content_angle?: string;
  title?: string;
  title_score?: number | null;
  /** The wording heuristic under its newer name, when the backend sends it. */
  title_wording_score?: number | null;
  retention_risk?: string | null;
  opportunity_label?: string | null;
  /** Null when unmeasured ("UNMEASURED"), never 0. */
  opportunity_score?: number | null;
  /** The saved payload; for an AI Shorts run it carries `source_page` and `ai_shorts`. */
  package?: Record<string, unknown> | null;
  selected_package?: PackageSelection | null;
  linked_video_report?: LinkedVideoReport | null;
  source_page?: string | null;
  ai_shorts?: AiShortsRunMarker | null;
}

/** `POST /api/history/runs/{id}/link-video`. */
export interface LinkVideoResult {
  status?: string;
  link_id?: number;
  analysis_run_id?: number;
  youtube_video_id?: string;
  /** The package this video was linked to before; the link and its evidence moved here. */
  moved_from_run_id?: number | null;
  ownership_verified?: boolean;
  ownership_state?: string;
  ownership_message?: string;
  /** Set when the link was saved but its first analytics refresh failed. */
  refresh_warning?: string | null;
}

/** `error.details` of the 409 a relink returns when it would delete collected evidence. */
export interface RelinkConflict {
  youtube_video_id?: string;
  evidence?: Record<string, number>;
}

/** One row of `GET /api/published-videos`. */
export interface PublishedVideoLink {
  id?: number;
  analysis_run_id?: number | null;
  youtube_video_id?: string;
  published_at?: string | null;
  /** The title recorded when linking, and the saved package's own title. */
  selected_title?: string | null;
  package_topic?: string | null;
  ownership_verified?: boolean;
  youtube_metadata?: { title?: string | null } | null;
  latest_performance?: {
    views?: number | null;
    avg_view_percentage?: number | null;
    snapshot_window?: string | null;
    captured_at?: string | null;
  } | null;
}

export interface PublishedVideosResponse {
  links?: PublishedVideoLink[];
  total?: number;
}

export interface CohortLearning {
  format?: string;
  language?: string;
  duration_bucket?: string;
  topic_category?: string;
  snapshot_window?: string;
  sample_size?: number;
  confidence_label?: string;
  confidence_level?: string;
  learning_allowed?: boolean;
  next_threshold?: number | null;
  median_views?: number | null;
  median_retention_percentage?: number | null;
  median_likes?: number | null;
  total_linked?: number;
  total_links_considered?: number;
  excluded_count?: number;
  metadata_sources?: Record<string, unknown>;
  recommendation?: string;
  /**
   * "mixed" when the pooled videos span more than one format or language, so
   * the pool is not one comparable cohort; "single" otherwise. Older servers omit it.
   */
  cohort_scope?: "mixed" | "single" | string;
  /** One summary per format and language, sent with the unfiltered response. */
  cohorts?: CohortLearning[] | null;
  /** Whether a pattern exists; the confidence label describes sample size only. */
  pattern_signal?: PatternSignal | null;
  /** The measure the cohort's videos are compared on, in words, and why. */
  comparison_measure?: string;
  comparison_measure_label?: string;
  comparison_measure_reason?: string;
  comparison_sample_size?: number;
  comparison_median?: number | null;
}

/** `evidence_policy.pattern_signal`: whether a cohort's leading videos stand apart from the rest. */
export interface PatternSignal {
  status?: "pattern" | "no_pattern" | "insufficient_sample" | "mixed_cohort" | string;
  /** A lowercase clause that completes a sentence, e.g. "a leading group needs 10 comparable videos ...". */
  reason?: string;
  sample_size?: number;
  measure?: string;
  margin?: number | null;
}
