import type { EvidenceTone } from "@/components/common/EvidenceChip";
import type { OpportunityBreakdown, OpportunityInput } from "@/api/opportunityTypes";
import { savedAnalysesCaption } from "./dashboardFormat";
import { asArray, asObject, formatNumber } from "./utils";

/**
 * Opportunity Score wording and parsing.
 *
 * The score is a local heuristic built from five research inputs. Nothing
 * here may present it as a prediction of views, reach or CTR.
 */

export const OPPORTUNITY_STATEMENT =
  "A local heuristic that weighs five signals from this idea's YouTube research. It is not a prediction of views, reach or click-through rate.";

export const NO_STORED_BREAKDOWN =
  "This package was saved before score breakdowns were stored, so its inputs are not shown.";

/** The heuristic's inputs and weights, as gap_engine.OPPORTUNITY_INPUTS defines them. */
export const OPPORTUNITY_INPUT_WEIGHTS = [
  { name: "Demand (view velocity)", weight: 0.35, detail: "Views per day of the top research videos" },
  { name: "Competition room", weight: 0.25, detail: "100 minus a competition heuristic" },
  { name: "Keyword gaps", weight: 0.2, detail: "Script keywords competitors underuse" },
  { name: "Small-channel breakouts", weight: 0.1, detail: "Top videos from small channels with 100K+ views" },
  { name: "Research relevance", weight: 0.1, detail: "How many research queries found each top video" },
] as const;

const SOURCES: Record<string, { label: string; tone: EvidenceTone }> = {
  youtube_measured: { label: "Measured from YouTube results", tone: "info" },
  local_heuristic: { label: "Local heuristic", tone: "warn" },
  missing_default: { label: "Default: data missing", tone: "neutral" },
};

export function sourceLabel(source: string): { label: string; tone: EvidenceTone } {
  return SOURCES[source] ?? { label: "Unknown source", tone: "neutral" };
}

const NO_CONFIDENCE = { label: "No input confidence", tone: "neutral" } as const;
const CONFIDENCE: Record<string, { label: string; tone: EvidenceTone }> = {
  high: { label: "High input confidence", tone: "info" },
  medium: { label: "Medium input confidence", tone: "warn" },
  low: { label: "Low input confidence", tone: "warn" },
  none: NO_CONFIDENCE,
};

/** How complete the inputs were, not how likely the video is to get views. */
export function confidenceLabel(confidence: string): { label: string; tone: EvidenceTone } {
  return CONFIDENCE[confidence.toLowerCase()] ?? NO_CONFIDENCE;
}

/** 0.35 → "35%". */
export function weightText(weight: number): string {
  return `${Math.round(weight * 100)}%`;
}

/** "75 / 100 × 35% = 26.3 points": the whole calculation for one input. */
export function contributionText(input: OpportunityInput): string {
  return `${Math.round(input.value)} / 100 × ${weightText(input.weight)} = ${input.contribution.toFixed(1)} points`;
}

function finite(value: unknown): number | null {
  return typeof value === "number" && Number.isFinite(value) ? value : null;
}

/**
 * The stored breakdown, or null when there is none. Older packages have none,
 * and the UI says so rather than rebuilding one from guesses.
 */
export function parseOpportunityBreakdown(value: unknown): OpportunityBreakdown | null {
  const raw = asObject(value);
  const inputs = asArray<unknown>(raw.inputs)
    .map((item) => asObject(item))
    .filter(
      (item) =>
        typeof item.name === "string" &&
        finite(item.value) !== null &&
        finite(item.weight) !== null &&
        finite(item.contribution) !== null,
    )
    .map(
      (item): OpportunityInput => ({
        key: String(item.key ?? item.name),
        name: String(item.name),
        value: item.value as number,
        weight: item.weight as number,
        contribution: item.contribution as number,
        source: String(item.source ?? ""),
        basis: String(item.basis ?? ""),
      }),
    );
  if (!inputs.length) return null;
  return {
    version: typeof raw.version === "string" ? raw.version : undefined,
    statement: typeof raw.statement === "string" && raw.statement.trim() ? raw.statement : OPPORTUNITY_STATEMENT,
    score: finite(raw.score),
    inputs,
    warnings: asArray<unknown>(raw.warnings).filter((item): item is string => typeof item === "string" && Boolean(item)),
    confidence: typeof raw.confidence === "string" ? raw.confidence : "none",
    confidence_reason: typeof raw.confidence_reason === "string" ? raw.confidence_reason : undefined,
    inputs_with_data: finite(raw.inputs_with_data) ?? undefined,
    top_videos_used: finite(raw.top_videos_used) ?? undefined,
    research_results: finite(raw.research_results),
  };
}

/** The Dashboard's average card: an average of a heuristic, said plainly. */
export function averageHeuristicCaption(totalRuns: unknown): string {
  return `Averages a local heuristic, not a prediction of views. ${savedAnalysesCaption(totalRuns)}`;
}

const CALIBRATION: Record<string, { label: string; tone: EvidenceTone }> = {
  insufficient_evidence: { label: "Not enough evidence yet", tone: "neutral" },
  no_clear_relationship: { label: "No clear relationship", tone: "warn" },
  higher_scores_did_better: { label: "Higher scores did better", tone: "info" },
  lower_scores_did_better: { label: "Lower scores did better", tone: "bad" },
};

export function calibrationStatus(status: unknown): { label: string; tone: EvidenceTone } {
  return CALIBRATION[String(status ?? "")] ?? { label: "Unavailable", tone: "neutral" };
}

export const RECOMMENDATION_LABEL: Record<string, string> = {
  keep: "Keep",
  recalibrate: "Recalibrate",
  retire: "Retire",
};

/**
 * Why a linked video took no part in the calibration, as the words after its
 * count ("2 without a completed snapshot"). The keys are
 * score_calibration._EXCLUSION_REASONS.
 */
export const EXCLUSION_LABEL: Record<string, string> = {
  not_ownership_verified: "not ownership-verified",
  missing_format_or_language: "missing format or language",
  score_not_measured: "score not measured",
  no_completed_snapshot: "without a completed snapshot",
  // The snapshot is complete, but nothing says how many hours of views it holds.
  coverage_unknown: "with a snapshot that does not say how many hours it covers",
  // Only Shorts: a Short is compared on its window's total, which needs a full day.
  window_under_24_hours: "Shorts whose snapshot covers less than 24 hours",
};

/** The words for an exclusion reason; one this page does not know is shown in plain words, not as a key. */
export function exclusionLabel(reason: unknown): string {
  const key = String(reason ?? "").trim();
  return EXCLUSION_LABEL[key] ?? (key.replace(/_/g, " ").trim() || "left out for another reason");
}

/**
 * The heading over the groups' figures. The server's `outcome_label` names
 * the measure and the window; when it is null or empty no measure is named,
 * because a guessed one ("views") would be wrong for long-form videos.
 */
export function calibrationOutcomeHeading(outcomeLabel: unknown): string {
  const label = typeof outcomeLabel === "string" ? outcomeLabel.trim() : "";
  return label ? `${label}, by format and language` : "By format and language";
}

/** What a group's medians count, after the figure: "views" or "views per covered day". */
const MEASURE_UNIT: Record<string, string> = {
  window_total_views: "views",
  views_per_covered_day: "views per covered day",
};

/**
 * One half of a calibration group: "median 610 views (5)".
 *
 * The figure is `comparison_median`, the median the halves were compared on,
 * with the unit of the group's own measure. A payload from before
 * `comparison_median` was sent (no measure on the group either) shows the raw
 * `median_views` as it did then. A measure this page does not know is named
 * by the server's own label, and a missing median is "n/a", never 0.
 */
export function calibrationHalfText(
  half: { sample_size?: unknown; median_views?: unknown; comparison_median?: unknown } | null | undefined,
  group: { comparison_measure?: unknown; comparison_measure_label?: unknown } | null | undefined,
): string {
  const measure = typeof group?.comparison_measure === "string" ? group.comparison_measure.trim() : "";
  const sentLabel = typeof group?.comparison_measure_label === "string" ? group.comparison_measure_label.trim() : "";
  const older = !measure && half?.comparison_median === undefined;
  const value = older ? half?.median_views : half?.comparison_median;
  const unit = older ? "views" : MEASURE_UNIT[measure] ?? (sentLabel || "on the compared measure");
  const figure =
    typeof value === "number" && Number.isFinite(value)
      ? // A per-day median under 100 keeps one decimal; larger figures are whole.
        (Math.abs(value) < 100 ? Math.round(value * 10) / 10 : Math.round(value)).toLocaleString("en")
      : "n/a";
  return `median ${figure} ${unit} (${formatNumber(half?.sample_size, "n/a")})`;
}
