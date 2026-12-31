/**
 * View models for the Settings and Channel pages.
 *
 * Like `historyTypes.ts`, these describe what the backend actually returns
 * from plain dicts. Every field is optional: several are absent until a
 * service has run once, and the UI must say "not run yet" rather than show 0.
 */

export interface HealthStatus {
  status?: "ok" | "degraded" | string;
  app_name?: string;
  version?: string;
  environment?: string;
  uptime_seconds?: number;
  database_ok?: boolean;
  /** null when no Redis is configured, which is a supported setup. */
  cache_ok?: boolean | null;
}

export interface ProviderHealth {
  transient_failure_count?: number;
  cooldown_active?: boolean;
  cooldown_remaining_seconds?: number;
  last_failure_category?: string | null;
}

export interface GeminiDiagnostics {
  configured?: boolean;
  model?: string | null;
  /** The model that reviews the final copy: `WIN_ENGINE_GEMINI_REVIEW_MODEL`, else the writer's model. Null when Gemini is not configured. */
  review_model?: string | null;
  /**
   * The thinking level that review is asked for (`WIN_ENGINE_GEMINI_REVIEW_THINKING_LEVEL`:
   * "minimal", "low", "medium", "high" or "xhigh"); null when unset or when Gemini is not configured.
   */
  review_thinking_level?: string | null;
  provider_health?: ProviderHealth;
  /** The research calls' own health, tracked apart from package writing. */
  research_provider_health?: ProviderHealth;
}

export interface CollectorCounts {
  links?: number;
  windows?: number;
  captured?: number;
  failed?: number;
}

export interface CollectorStatus {
  state?: string;
  enabled?: boolean;
  dry_run?: boolean;
  running?: boolean;
  last_started_at?: string | null;
  last_finished_at?: string | null;
  next_run_at?: string | null;
  last_error?: string | null;
  last_counts?: CollectorCounts;
}

export interface CloudSyncCounts {
  queued?: number;
  pushed?: number;
  pulled?: number;
  failed?: number;
  conflicts?: number;
  /** Remote rows this version could not apply. */
  skipped?: number;
}

export interface CloudSyncStatus {
  state?: string;
  enabled?: boolean;
  configured?: boolean;
  running?: boolean;
  device_id?: string;
  last_started_at?: string | null;
  last_finished_at?: string | null;
  next_run_at?: string | null;
  last_error?: string | null;
  last_counts?: CloudSyncCounts;
  last_activity_at?: string | null;
  remote_packages?: number | null;
  pending_uploads?: number | null;
  pending_deletions?: number | null;
  local_packages?: number | null;
  mapped_packages?: number | null;
  synced_packages?: number | null;
  conflicts_detected?: number | null;
  /** Runs in a row that could not reach the cloud; the retry wait doubles with each. */
  consecutive_failures?: number;
  retry_delay_seconds?: number | null;
}

export interface CloudSyncRunResult {
  state?: string;
  counts?: CloudSyncCounts;
}

/**
 * What a package deletion reports about cloud sync: the status at the moment
 * of the delete. Its `state` is the last finished run's, so it cannot prove
 * the deletion reached the cloud.
 */
export interface DeletionCloudSync extends CloudSyncStatus {
  /** True when the background sync was woken to push the deletion soon. */
  run_requested?: boolean;
}

/** One quota bucket of one source: requests counted today against its configured daily limit. */
export interface QuotaBucket {
  /** Searches for the search bucket; units for the shared bucket. */
  used?: number;
  limit?: number;
  remaining?: number;
  /** Requests sent; in the shared bucket each read costs one unit. */
  calls?: number;
}

/** An API key slot ("key1"…) or the connected channel ("oauth"): never the key itself. */
export interface QuotaSource {
  source?: string;
  label?: string;
  /** search.list, with its own daily allowance of calls. */
  search?: QuotaBucket;
  /** Every other Data API method, drawing units from the shared bucket. */
  default?: QuotaBucket;
  /** YouTube Analytics has a quota of its own, so only its requests are counted. */
  analytics?: { calls?: number };
}

/**
 * Today's YouTube quota use, counted by the app itself: YouTube does not
 * report what is left. `available` is false when the count could not be read,
 * and then no source is listed.
 */
export interface YouTubeQuota {
  available?: boolean;
  /** The Pacific quota day, "2026-09-25". */
  quota_date?: string;
  /** The next Pacific midnight, in UTC. */
  resets_at?: string;
  /** From settings, which should match Google Cloud Console. */
  limits?: { search_calls_per_day?: number; units_per_day?: number };
  sources?: QuotaSource[];
  /** A bucket at 90% or more of its limit. */
  warnings?: string[];
}

export interface SettingsStatus {
  app?: { name?: string; version?: string; environment?: string };
  database?: {
    /** The real state of the database, not a constant. */
    healthy?: boolean;
    /** An exception type name, or null. */
    error?: string | null;
    name?: string;
    /** Null when the database is unhealthy. */
    schema_version?: number | null;
    size_bytes?: number | null;
    counts?: {
      packages?: number;
      ideas?: number;
      published_links?: number;
      performance_snapshots?: number;
    } | null;
    last_backup_at?: string | null;
  };
  providers?: {
    gemini?: GeminiDiagnostics;
    youtube_data_api?: { configured?: boolean; key_count?: number };
    local_fallback?: { available?: boolean };
    redis?: { configured?: boolean };
  };
  collector?: CollectorStatus;
  youtube_quota?: YouTubeQuota;
  /**
   * The channel connection, every value null while the database can't be
   * read. Settings reads the channel from its own status endpoint and takes
   * only the reconnect state from here as well.
   */
  youtube_oauth?: {
    configured?: boolean | null;
    connected?: boolean | null;
    channel_title?: string | null;
    last_synced_at?: string | null;
    /** Google refused the saved sign-in (expired or revoked): connect again. */
    reconnect_required?: boolean | null;
    /** When Google refused it, in UTC; null when no refusal is known. */
    auth_failed_at?: string | null;
  };
  // `cloud_sync` is also sent, but Settings reads it from its own status endpoint.
}

/** `POST /diagnostics`: one live YouTube request (1 quota unit), so it runs on demand only. */
export interface LiveDiagnostics {
  youtube?: {
    status?: "ok" | "missing_api_key" | "error" | string;
    error?: string | null;
    active_key_index?: number | null;
    available_key_count?: number;
    warning?: string | null;
    quota_date?: string;
  };
  gemini?: GeminiDiagnostics;
}

/* ----------------------------- Channel ------------------------------------ */

/** YouTube Analytics totals for one 28-day window. Absent when the query failed. */
export interface ChannelMetrics {
  views?: number;
  estimatedMinutesWatched?: number;
  /** Seconds. */
  averageViewDuration?: number;
  subscribersGained?: number;
  likes?: number;
  comments?: number;
}

export interface ChannelVideo {
  video_id?: string;
  title?: string;
  published_at?: string;
  /** Null when YouTube did not report the count (hidden likes, a failed lookup). */
  views?: number | null;
  likes?: number | null;
  comments?: number | null;
  averageViewPercentage?: number | null;
}

export interface LearningVideo {
  video_id?: string;
  title?: string;
  published_at?: string;
  views?: number | null;
  /** Views per covered day; an older name for `views_per_covered_day`. Not what a Short is ranked on. */
  views_per_day?: number | null;
  views_per_covered_day?: number | null;
  /**
   * The measure this video was compared on: "window_total_views" for a Short,
   * "views_per_covered_day" for a long video.
   */
  comparison_measure?: string;
  /** The video's figure on that measure; null when its window cannot be compared. */
  comparison_value?: number | null;
  average_view_percentage?: number | null;
  likes?: number | null;
  comments?: number | null;
  age_hours?: number;
  snapshot_window?: string;
}

export interface VideoLearning {
  sample_size?: number;
  /** The videos ranked and compared: those whose window coverage is known. */
  compared_sample_size?: number;
  connected_video_count?: number;
  linked_video_count?: number;
  confidence?: string;
  confidence_label?: string;
  learning_allowed?: boolean;
  snapshot_window?: string;
  /** The measure the cohort was compared on: a code, its words and why. */
  comparison_measure?: "window_total_views" | "views_per_covered_day" | "mixed_formats" | string;
  comparison_measure_label?: string;
  comparison_measure_reason?: string;
  /** True only when a stated attribute of the videos (title form, duration…) passed the chance test. */
  pattern_found?: boolean;
  /** Always empty today; an older sync held the top three here. Never shown as a pattern. */
  best_videos?: LearningVideo[];
  weakest_videos?: LearningVideo[];
  /** The top of the compared list, as plain facts, and the label that says what they are. */
  top_videos?: LearningVideo[];
  top_videos_label?: string;
  /** The newest compared videos, by date: examples, never a ranking. */
  recent_videos?: LearningVideo[];
  /** What `recent_videos` are, in words: "recent videos, no reliable pattern" and the like. */
  examples_label?: string;
  recommendation?: string;
}

export interface ChannelSyncData {
  channel?: {
    id?: string;
    title?: string;
    /** Null when the channel hides it, or YouTube did not report it. */
    subscribers?: number | null;
    video_count?: number | null;
    real_total_views?: number | null;
  };
  period?: { start?: string; end?: string };
  current_28_days?: ChannelMetrics;
  previous_28_days?: ChannelMetrics;
  recent_videos?: { sort?: string; rows?: ChannelVideo[] };
  video_learning?: VideoLearning;
  /** Parts YouTube refused or never answered during this sync: "uploads", "analytics". */
  partial_failures?: string[];
}

export interface ChannelStatus {
  configured?: boolean;
  /** A token is stored; it can still have been refused since (see `reconnect_required`). */
  connected?: boolean;
  /**
   * Google refused the saved sign-in, so nothing can be read until the channel
   * is connected again. In Google's Testing mode this happens every 7 days.
   */
  reconnect_required?: boolean;
  /** When Google refused it, in UTC; null when no refusal is known. */
  auth_failed_at?: string | null;
  channel?: { id?: string; title?: string; connected_at?: string } | null;
  latest_sync?: { synced_at?: string; data?: ChannelSyncData } | null;
  setup_message?: string | null;
}
