/**
 * Domain view models for the `/analyze` payload.
 *
 * The nested structures arrive as bare `dict` in the Pydantic models, so the
 * OpenAPI-generated types (`npm run gen:api`) give them `Record<string, never>`, which would
 * make every real field access a type error. These interfaces describe the
 * shapes the UI actually reads, and every field is optional because the
 * backend's contract is to omit what it cannot evidence rather than to invent
 * a value. The request body is built by `toAnalyzePayload` in
 * `schemas/creator.ts`.
 */

export type ProvenanceSource = "creator_supplied" | "inferred" | "unknown" | "unavailable";

export interface CreatorBrief {
  target_audience?: string;
  viewer_promise?: string;
  unique_angle?: string;
  proof?: string;
  video_format?: string;
  title_style?: string;
  thumbnail_idea?: string;
  exact_quote?: string;
  voice_over?: string;
  visual_requirements?: string;
  factual_claims?: string;
  claim_restrictions?: string;
  /** The channel this video is for, as the creator named it; "" means the connected channel. */
  target_channel?: string;
  /** Whether the connected channel's history was applied: "connected", "other" or "none_connected". */
  channel_scope?: "connected" | "other" | "none_connected" | string;
  /** The channel as it was known when the package was written: the connected one's id and title, or the other's name. */
  channel_id?: string;
  channel_title?: string;
  field_provenance?: Record<string, { source?: ProvenanceSource } | undefined>;
}

export interface ResearchQuery {
  type?: string;
  query?: string;
}

export interface RepeatedTitlePattern {
  pattern?: string;
  count?: number;
}

export interface SmallChannelWinner {
  title?: string;
  channel?: string;
  views?: number;
}

export interface ResearchDecision {
  recommended_angle?: string;
  reason?: string;
  confidence?: string;
  dominant_competitor_pattern?: string;
  repeated_title_patterns?: RepeatedTitlePattern[];
  small_channel_winners?: SmallChannelWinner[];
  avoid?: string[];
}

export interface YoutubeResult {
  video_id?: string;
  title?: string;
  channel_title?: string;
  published_at?: string;
  view_count?: number | string | null;
  /** Null when the result could not be scored; unscored rows come last. */
  outlier_score?: number | null;
  views_per_day?: number | null;
  views_per_subscriber?: number | null;
  engagement_density?: number | null;
  retention_proxy?: number | null;
  /** Null when the channel hides it. */
  subscriber_count?: number | null;
  /** When the statistics were fetched (ISO, UTC). */
  captured_at?: string | null;
}

export interface TopOpportunity {
  title?: string;
  outlier_score?: number | null;
  opportunity_reasons?: string[];
}

export interface KeywordSignal {
  provenance?: string;
  keyword?: string;
  mentions?: number;
  strength?: number | string;
}

export interface EntitySignal {
  entity?: string;
  type?: string;
  mentions?: number;
}

export interface ThumbnailIntelligence {
  quality_counts?: { maxres?: number; high?: number; medium?: number; default?: number };
  low_resolution_count?: number;
  recommendation?: string;
}

export interface TitleOptimization {
  scored_variants?: { title?: string; score?: number | null; title_wording_score?: number | null }[];
}

export interface UploadTiming {
  /** "Any day" and "Any time" when no slot is recommended. */
  recommended_day?: string;
  recommended_time?: string;
  timezone?: string;
  today_time?: string;
  today_timezone?: string;
  today_recommendation?: string;
  /**
   * Where the guidance comes from. The backend now sends only
   * "historical_channel_data" (a slot that passed the chance test) or
   * "no_reliable_pattern" (no slot is recommended); the other two are on
   * runs saved before that.
   */
  basis?: "no_reliable_pattern" | "personal_audience_activity" | "historical_channel_data" | "general_recommendation" | string;
  /** One paragraph; it already contains `youtube_statement`, its source and `audience_activity_hint`. */
  explanation?: string;
  /** "MEDIUM" or "LOW" with a window; "NONE" without one. */
  confidence?: string;
  /** True only when the window comes from this channel's own evidence. */
  personalized?: boolean;
  /** The measured videos whose posting times were compared. */
  sample_size?: number;
  /**
   * Why there is or is not a window: "passed", "no_slot_separates",
   * "not_yet_confirmed", "slot_confounded_with_period",
   * "first_window_depends_on_upload_hour", "not_enough_history",
   * "coverage_unknown", "no_history", "history_not_applicable" (the video is
   * for another channel) or "stale_saved_result" (a saved answer from the
   * older method, rewritten by the server to name no slot).
   */
  pattern_status?: string;
  /** The rules the answer was computed with, e.g. "timing-v2-2026-12". */
  rules_version?: string;
  /**
   * False on an answer computed with today's method; true on a saved one from
   * an older method. Absent on answers saved before the flag existed, which
   * are therefore read as stale. A slot is shown only when this is false.
   */
  stale?: boolean;
  /** "computed with the older method", beside `stale: true`. */
  stale_note?: string;
  /** What a stale answer used to say (its slot, confidence and basis), kept as a record and never shown as advice. */
  saved_result?: Record<string, unknown>;
  /** The chance test behind the answer. */
  timing_test?: Record<string, unknown>;
  /** False when the video is for a channel other than the connected one. */
  owned_history_applicable?: boolean;
  /** When the channel's viewers are online, as one sentence; null without data. */
  audience_activity_hint?: string | null;
  audience_activity_window?: {
    label?: string;
    day?: string;
    time?: string;
    timezone?: string;
    sample_size?: number;
    performance_evidence?: boolean;
    note?: string;
  } | null;
  /** YouTube's own statement on publish time, and the Help page it is from. */
  youtube_statement?: string;
  youtube_statement_source?: string;
}

/** The final quality gate's verdict on one title. */
export interface QualityGate {
  status?: "pass" | "fail" | "not_evaluated" | string;
  source?: "final_quality_gate" | "writer_quality_gate" | "package_builder_checks" | "none" | string;
  /** Codes of why the title failed, e.g. "setting_contradicts_source". */
  issues?: unknown[];
  /** How the gate checked accuracy for the whole package: its status, and who read the wording. */
  accuracy?: { status?: string; checked_by?: string[] };
}

export interface TitleThumbnailPackage {
  package_id?: string;
  title?: string;
  thumbnail_text?: string;
  thumbnail_visual?: string;
  viewer_promise?: string;
  /** What this title does, in whole sentences; "" when nothing specific can be said. */
  why_click?: string;
  approach?: string;
  /** The style the title is written in: "Search", "Browse", "Search and browse" or "Shorts feed". */
  package_intent?: string;
  /** Where that style is mostly seen: "Shorts feed", "Search", "Home and suggested" or "Search and browse". */
  best_for?: string;
  /**
   * "high", "low" or "not checked" ("not evaluated" on older runs). "low" is
   * said only when the model review read the title; neither other value is a pass.
   */
  misleading_risk?: string;
  /** What the risk label rests on: "model review", "rules and model review", "rules", "rules only; …" or "no check ran". */
  misleading_risk_basis?: string;
  /** "approved", "rejected" or "not evaluated". */
  quality_status?: string;
  mechanism?: string;
  reason?: string;
  evidence_used?: Record<string, unknown>;
  tradeoffs?: unknown[];
  quality_gate?: QualityGate;
  /**
   * Where the thumbnail text came from: "creator_direction", "writer" (written
   * for this title), "title" (a complete clause of it) or "none" (no line is
   * suggested; `thumbnail_text` is then ""). Older runs: "fallback", a placeholder.
   */
  thumbnail_source?: "creator_direction" | "writer" | "title" | "none" | "fallback" | string;
  /**
   * Why no line is suggested (source "none"), and on a Short where its
   * thumbnail is and is not shown. Absent when neither applies.
   */
  thumbnail_note?: string;
  /**
   * Set when the creator's own thumbnail line was kept although the check
   * raised a concern about it: the line still ships, and the concern is shown.
   */
  thumbnail_concern?: { code?: string; reason?: string; found_by?: string; contradiction?: boolean };
  /** The line the accuracy check refused; `thumbnail_text` is what stood in for it, or "" when nothing did. */
  thumbnail_text_replaced?: string;
}

export interface LanguagePackage {
  title?: string;
  description?: string;
  tags?: string[];
  hashtags?: string[];
  variants?: string[];
}

export interface RetentionRisk {
  stage?: string;
  risk_code?: string;
  severity?: "high" | "medium" | "low" | string;
  explanation?: string;
  evidence?: string;
  recommendation?: string;
}

export interface RetentionAssistant {
  risk_level?: string;
  disclaimer?: string;
  rule_version?: string;
  opening?: { score?: number | null; clarity?: string; specificity?: string; generic_setup?: boolean };
  first_frame?: {
    /** "unavailable" when no on-screen text or first visual was supplied. */
    status?: string;
    /** Why it wasn't analysed, when it wasn't. */
    reason?: string;
    score?: number | null;
    readability?: string;
    text_word_count?: number;
    estimated_single_read_seconds?: number | null;
    visual_analysis_basis?: string;
    /** Where the first-frame text came from: the brief's field provenance. */
    provenance?: ProvenanceSource | string;
  };
  pacing?: {
    status?: string;
    format_assessment?: string;
    word_count?: number;
    estimated_spoken_seconds?: number;
    /** Null when the creator gave no duration. */
    duration_seconds?: number | null;
    timing_confidence?: string;
  };
  quote_presentation?: {
    status?: string;
    reason?: string;
    word_count?: number;
    estimated_single_read_seconds?: number;
    /** Null when no on-screen text was supplied to check against. */
    exact_text_preserved_on_screen?: boolean | null;
    attribution?: string;
    provenance?: ProvenanceSource | string;
  };
  retention_learning?: {
    learning_allowed?: boolean;
    status?: string;
    message?: string;
    sample_size?: number;
    minimum_samples?: number;
    patterns?: { feature?: string; value?: string; observation?: string }[];
  };
  package_alignment?: { package_id?: string; status?: string; opening_similarity?: string }[];
  risk_map?: { stage?: string; risks?: RetentionRisk[] }[];
  recommendations?: { recommendation?: string; priority?: string }[];
  alternatives?: { alternative_code?: string; structure?: string; preserves_source?: string }[];
}

/** One note from the gate. "info" is reported but decides nothing; it is never shown as a warning. */
export interface GateNoteObject {
  code?: string;
  field?: string;
  severity?: "error" | "warning" | "info" | string;
  message?: string;
  /** On a `claims_not_verified` note: the reason code, not a sentence. */
  reason?: string;
  /** On a `thumbnail_text_rejected` note: the line refused and the code of why. */
  thumbnail_text?: string;
  reason_code?: string;
  /** On an `irrelevant_tag` note: the tag the model review found off-topic (its sentence is under `reason`). */
  tag?: string;
  /** On an `irrelevant_hashtag` note: the hashtag, with its "#". */
  hashtag?: string;
  /** "rules" or "model", on a title or description issue about accuracy. */
  checked_by?: string;
  [key: string]: unknown;
}

/** A text the accuracy check refused, with why. */
export interface GateRejectedText {
  kind?: "title" | "description" | "thumbnail" | string;
  text?: string;
  code?: string;
  reason?: string;
  /** True on a row an earlier check of the same run refused and the pipeline has since replaced. */
  replaced?: boolean;
  /** True on the creator's own thumbnail line the check raised a concern about; it still ships as written. */
  kept_by_creator?: boolean;
}

/** The gate's three parts (rules v3). Absent on runs saved before them. */
export interface GateSections {
  format?: { status?: "pass" | "fail" | "warn" | string; notes?: string[] };
  accuracy?: {
    status?: "verified" | "not_verified" | "failed" | string;
    /**
     * Who read the wording against the script: "rules" (English only) and
     * "model" (only when the review ran). May be empty.
     */
    checked_by?: string[];
    rejected?: GateRejectedText[];
    /** Texts the model review accepted without quoting words of the script: `{kind, text, note}`. */
    accepted_without_evidence?: { kind?: string; text?: string; note?: string }[];
    /** "reviewed", "unavailable", "skipped" or "not_run". */
    review_status?: string;
    /**
     * Why the wording was not verified, as a code: one of the review's own
     * ("provider_cooling_down", "timeout"…), or "copy_changed_after_review",
     * "no_review", "review_unavailable", "review_answer_unusable",
     * "supported_without_evidence" (the review agreed and quoted nothing).
     * "" when it was verified.
     */
    not_verified_reason?: string;
  };
  tags?: {
    status?: "pass" | "warn" | string;
    /** Subject tags that match what viewers type into YouTube search. */
    searched?: number;
    /** Asked, and YouTube's suggestions showed nothing close. */
    not_found?: number;
    /** The lookup could not be made, so nothing is known either way. */
    not_asked?: number;
    /**
     * The older name of `not_found`. A gate from before `not_found` and
     * `not_asked` were sent apart counted both under this one key.
     */
    not_searched?: number;
    /** Subject tags with no search record at all. */
    unknown?: number;
    /** The owner's fixed tags: yt and shorts. */
    fixed?: string[];
    /** Subject tags that ship (the fixed tags are counted under `fixed`). */
    subject?: number;
    /** Codes of the tag notes: "irrelevant_tag", "kept_without_search_suggestion"… */
    notes?: string[];
    /** Shipped tags that share few words with the script and were kept because the model review read them. */
    probation_kept?: number;
  };
}

/** What the refinement step records about its own score target (`quality_refinement.enforce_quality_target`). */
export interface QualityTarget {
  minimum?: number;
  met?: boolean;
  /** Score fields under the target: "title_score", "description_score", "tag_score". */
  shortfalls?: string[];
  not_measured?: string[];
  basis?: string;
  /** Scores reported but not held to the target, each with the reason. */
  not_counted?: Record<string, string>;
  /** Codes of the warnings that keep the verdict from GREEN whatever the scores say. */
  limited_by?: string[];
}

export interface GenerationQuality {
  status?: string;
  passed?: boolean;
  repairable?: boolean;
  /**
   * The whole package's verdict: accurate to the script, within YouTube's
   * rules and correctly formatted. RED is not upload-ready, YELLOW is usable
   * with notes. It never says anything about views.
   */
  verdict?: "GREEN" | "YELLOW" | "RED" | string;
  /** Strings or `{code, field, severity, message}` notes; an issue fails the package, a warning does not. */
  issues?: unknown[];
  warnings?: unknown[];
  accepted_candidates?: { title?: string; mechanism?: string; source?: string }[];
  /** Titles the gate removed: `{title, issues: [note]}`. */
  rejected_candidates?: unknown[];
  sections?: GateSections;
  /** One plain sentence from the gate. */
  summary?: string;
  /** "v3-…" from the accuracy-checking gate; older runs carry "phase2g-v1" or nothing. */
  rules_version?: string;
  required_shorts_tags_checked?: boolean;
  quality_target?: QualityTarget;
  /** True on the last gate of a request, whose verdict is the package's. */
  final?: boolean;
  /** "final", or "intermediate" for a reading of format and rules on the way to the package. */
  stage?: "final" | "intermediate" | string;
}

/** `ctr_prediction` / `title_wording_score`: the lead title's wording heuristic. */
export interface TitleWordingScore {
  /** "title_wording_heuristic". */
  kind?: string;
  /** Always false: nothing is predicted. */
  is_prediction?: boolean;
  /** "STRONG", "WORKABLE" or "WEAK": a grade of the wording against the tool's own checklist. */
  label?: string;
  label_meaning?: string;
  title_quality_score?: number | null;
  title_wording_score?: number | null;
  reason?: string;
}

/** What a ranking by the wording heuristic says about itself. */
export interface HeuristicRanking {
  /** "wording_heuristic_ranking". */
  basis?: string;
  label?: string;
  /** False: the ranking reads no published video's results. */
  performance_evidence?: boolean;
}

/** One line of the pre-upload checklist. "action" must be done; "check" is for the creator to confirm. */
export interface UploadChecklistItem {
  id?: string;
  label?: string;
  status?: "action" | "check" | "ok" | "info" | string;
  detail?: string;
  /** Usually a link to the YouTube Help page the item comes from. */
  source?: string;
}

/** One tag the keyword research selected, with how far public results back it. */
export interface SelectedKeyword {
  keyword?: string;
  /** "platform_format" marks the yt/shorts discovery tags, which are not subject tags. */
  classification?: string;
  /** Sampled public results whose metadata carries the phrase; never search volume. */
  evidence_count?: number | null;
  demand_validated?: boolean;
  /**
   * Whether YouTube's search suggestions show viewers typing this tag:
   * "searched", "not_found" (asked, nothing close) or "not_asked" (lookup unavailable).
   */
  demand_state?: "searched" | "not_found" | "not_asked" | string;
  /** True for a tag that shares few words with the script and ships only because the model review read it. */
  probation?: boolean;
  probation_reason?: string;
}

/** `keyword_research`: how the final tags were chosen. */
export interface KeywordResearch {
  /** "youtube_evidence" when sampled public results were available, else "semantic_only". */
  status?: string;
  confidence?: string;
  evidence_scope?: string;
  search_volume_available?: boolean;
  selected_keywords?: SelectedKeyword[];
  limitations?: string[];
}

/** `pacing_analysis`: a spoken script's pace, or a quote Short's readability. */
export interface PacingAnalysis {
  analysis_type?: "spoken_script" | "quote_short" | string;
  pace_label?: string | null;
  avg_sentence_length?: number | null;
  hook_density?: string | null;
  pattern_interrupts?: number | null;
  recommended_read_time_seconds?: number | null;
  recommendation?: string | null;
}

/**
 * Added to a run's saved payload by the AI Shorts page (`AiShortsStore.save_plan`),
 * beside `source_page: "ai_shorts"`, so History can tell the package apart and
 * find its Flow prompts again.
 */
export interface AiShortsRunMarker {
  /** The plan kept on this device; null for a package synced from another device, whose plan stayed there. */
  plan_id?: number | null;
  parts?: number;
  total_seconds?: number | null;
  language?: string;
  generation_source?: string;
}

/**
 * `generation_trace.fidelity_review`: what the model review of the final copy
 * did (seo_generator). `items` is how many texts it read (titles, the
 * description, thumbnail lines) and `rejected` how many of those it refused.
 */
export interface FidelityReviewTrace {
  /** "reviewed" when it ran; "skipped", "unavailable" or another status when it did not. */
  status?: string | null;
  /** Why it did not run, as a code; null when it did. */
  reason?: string | null;
  model?: string | null;
  /** The model as the provider named it in its answer; null when no answer came. */
  model_version?: string | null;
  /** Review requests made for this package (a second one reads titles taken from the script). */
  requests?: number | null;
  /** Every text the review answered for in this request, over both requests, and how many it refused. */
  items?: number | null;
  rejected?: number | null;
  /** The same two counts for the copy that ships. A refused text ships only under a RED verdict. */
  shipped_items?: number | null;
  shipped_rejected?: number | null;
  /** Subject tags and hashtags the review read, and how many it found off the video's subject (dropped). */
  tags_sent?: number | null;
  hashtags_sent?: number | null;
  irrelevant_tags?: number | null;
  irrelevant_hashtags?: number | null;
}

/**
 * `generation_trace.final_title_fallback`: present only when every written
 * title was refused and titles built from the script's own words took their place.
 */
export interface FinalTitleFallbackTrace {
  used?: boolean | null;
  /** "deterministic" or "minimal_source_only". */
  level?: string | null;
  /** "rules_rejected_every_title" or "review_rejected_every_title". */
  cause?: string | null;
  /** Whether the final gate accepted at least one of the titles taken from the script. Absent on older runs. */
  passed?: boolean | null;
}

/**
 * `generation_trace.description_fallback`: whether the written description
 * was refused and the creator's own words (the exact quote, or the script's
 * opening) took its place.
 */
export interface DescriptionFallbackTrace {
  /** True when the description shown is the source-only one. */
  used?: boolean | null;
  /** The gate's code for why the written one was refused ("misleading_framing", "description_refused"…); "" when it was not. */
  cause?: string | null;
  /** True once the replacement was tried, whether or not it was kept. */
  attempted?: boolean | null;
  /** Where it happened: "writer", "rules" or "review"; "" when it did not. */
  stage?: string | null;
  /** True when the replacement is in place and the final gate does not refuse it. */
  passed?: boolean | null;
}

/** What the run recorded about how the package was written. Every key is optional. */
export interface GenerationTrace {
  fidelity_review?: FidelityReviewTrace | null;
  final_title_fallback?: FinalTitleFallbackTrace | null;
  description_fallback?: DescriptionFallbackTrace | null;
  /** Whose history the package was written against (lib/targetChannel `ChannelHistoryTrace`). */
  channel_history?: Record<string, unknown> | null;
  [key: string]: unknown;
}

/** One planned posting time, with what this channel's own uploads show for it. */
export interface ChannelTimingSlot {
  label: string;
  time_local: string;
  window: string;
  why: string;
  tested_videos: number;
  /** Null when no video was posted in this window. */
  median_views: number | null;
  /** "tried" when the channel has uploads in this window, else "never tried". */
  status: string;
}

/** The channel's past uploads in one posting window. */
export interface ChannelTimingWindow {
  window: string;
  videos: number;
  median_views: number | null;
  best_title: string;
}

/** Posting times to try on this channel, and how to tell whether they helped. */
export interface ChannelTimingIdeas {
  timezone: string;
  uploads_per_day: number;
  slots: ChannelTimingSlot[];
  tested: ChannelTimingWindow[];
  plan: string[];
  how_to_judge: string[];
  verdict: string;
  evidence_videos: number;
}

/** The package shaped for one channel. Missing or `{}` on packages saved before it existed. */
export interface ChannelPackage {
  profile?: { key: string; name: string; timezone: string };
  /** "short" or "long": a long video gets no Shorts tags and no #shorts. */
  format?: "short" | "long";
  /** Whether the video was read as a quote Short; only then are a channel's quote tags used. */
  quote?: boolean;
  /** The first choice. */
  title?: string;
  /** Every choice, best first. */
  titles?: string[];
  /** Where each of `titles` came from, in the same order: "your idea", "the film's first line", "the words on screen", "the tool". */
  origins?: string[];
  title_notes?: string[];
  /** The titles placed below the others, each with why. Every one is also in `titles`. */
  moved_down?: { title: string; reason: string }[];
  /** Upload-ready text, with line breaks. */
  description?: string;
  hashtags?: string[];
  /** What was changed while arranging the description: a shortened body, a hashtag left out. */
  description_notes?: string[];
  /**
   * The sentences of the written description that were left out, because they
   * tell the ending or name something the creator asked to keep back.
   */
  description_left_out?: string[];
  /** Topic tags, then the channel's fixed tags last (a Short: "yt" and "shorts"). */
  tags?: string[];
  /** The tags the tool added to fill the list, each with the search or standing list it came from. */
  tags_added?: { tag: string; seed: string }[];
  tag_notes?: string[];
  /** `{}` or missing when the plan could not be made. */
  timing_ideas?: Partial<ChannelTimingIdeas>;
  /** About the whole package: the profile's own notes, and any part that could not be made. */
  notes?: string[];
}

/** The full `/analyze` response as the Creator workflow consumes it. */
export interface AnalyzeResponse {
  title: string;
  description: string;
  tags: string[];
  hashtags: string[];
  intent?: string;
  content_angle?: string;
  title_variants?: string[];
  cache_policy?: string;
  generation_source?: "gemini" | "fallback" | string;
  research_warnings?: string[];
  history_run_id?: number;
  /** "ai_shorts" on a payload saved from the AI Shorts page; absent on a Creator run. */
  source_page?: string;
  ai_shorts?: AiShortsRunMarker | null;

  creator_brief?: CreatorBrief;
  research_queries?: ResearchQuery[];
  research_decision?: ResearchDecision;
  youtube_results?: YoutubeResult[];
  top_opportunities?: TopOpportunity[];
  keyword_signals?: KeywordSignal[];
  entity_signals?: EntitySignal[];
  thumbnail_intelligence?: ThumbnailIntelligence;
  title_optimization?: TitleOptimization;
  title_thumbnail_packages?: TitleThumbnailPackage[];
  multilang?: Record<string, LanguagePackage>;
  upload_timing?: UploadTiming;
  channel_package?: ChannelPackage | null;
  retention_assistant?: RetentionAssistant;
  generation_quality?: GenerationQuality;
  generation_trace?: GenerationTrace;
  keyword_research?: KeywordResearch;
  pacing_analysis?: PacingAnalysis;
  /**
   * A wording heuristic for the lead title, under its historical name. It is
   * not a prediction (`is_prediction` is false); `label_meaning` says what the
   * grade is.
   */
  ctr_prediction?: TitleWordingScore;
  /** The same content under the name that says what it is; a bare number from an older build. */
  title_wording_score?: TitleWordingScore | number | null;
  /** Angles and titles ranked by the wording heuristic; `label` and `observation` say so. */
  winning_patterns?: HeuristicRanking & { observation?: string; sample_size?: number };
  /**
   * `runs_scope_note` (also on `internal_scorecard` and `historical_comparison`)
   * says the averages cover every saved package, whichever channel it was for.
   */
  learning_engine?: HeuristicRanking & { note?: string; runs_scope?: string; runs_scope_note?: string };
  /** What to do and confirm before uploading, from YouTube's own guidance. */
  upload_checklist?: UploadChecklistItem[];
  opportunity_gap_analysis?: {
    // The breakdown is read through parseOpportunityBreakdown (api/opportunityTypes.ts).
    opportunity_score?: { score?: number | null; label?: string; breakdown?: unknown };
  };

  [key: string]: unknown;
}

/** A comparable package option derived from the analysis payload. */
export interface PackageOption {
  /** Unique among the options; the server's package ID when there is one. */
  id: string;
  /**
   * The ID the server knows this package by, or null for a title-only
   * alternative, which the server cannot record as a selection.
   */
  packageId: string | null;
  label: string;
  primary: boolean;
  title: string;
  description: string;
  tags: string[];
  hashtags: string[];
  language: string;
  thumbnailText: string;
  /** "creator_direction", "title", "fallback", or "" when the backend did not say. */
  thumbnailSource?: string;
  /** Where a Short's thumbnail is shown, in the backend's words; "" on a long video. */
  thumbnailNote?: string;
  /** What the check said about the creator's own thumbnail line, which was kept; null when it said nothing. */
  thumbnailConcern?: { code: string; reason: string; foundBy: string } | null;
  /** The thumbnail line the accuracy check refused and this text replaced; "" when none was. */
  thumbnailTextReplaced?: string;
  thumbnailVisual: string;
  viewerPromise: string;
  /** What this title does, in the backend's words; "" when it had nothing specific to say. */
  whySuggested: string;
  approach: string;
  packageIntent: string;
  bestFor: string;
  /** "high", "low", "not checked" (or an older run's "not evaluated"). */
  misleadingRisk: string;
  /** What that label rests on, as the backend worded it; "" when it did not say. */
  misleadingRiskBasis?: string;
  /** Codes of why the gate failed this title; empty when it passed or was not judged. */
  gateIssues?: string[];
  qualityStatus: string;
  titleQualityScore: number | null;
  source: string;
  mechanism: string;
  reason: string;
}

export type SelectionStatus = "unrecorded" | "saving" | "saved" | "error";
export type ResearchStatus = "loading" | "available" | "no-research" | "unavailable" | "error";
