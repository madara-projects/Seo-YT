import type { PatternSignal } from "@/api/historyTypes";
import { shortDate } from "./historyFormat";
import { UNAVAILABLE } from "./utils";

/**
 * Dashboard value formatting.
 *
 * Kept as pure functions so the null/zero distinctions this product cares
 * about are directly testable: an absent value must render as "Unavailable"
 * and never as a zero. Watch time itself is formatted by `formatMinutes`.
 */

/**
 * What the tool's own records say about every score it prints, dated so it
 * stays true: the check behind it was run once, on that data.
 */
export const SCORES_UNRELATED_TO_VIEWS =
  "These scores are local heuristics, not measurements. In a December 2026 check of 46 published Shorts made with this tool, no score related to their views.";

/** The caption under a title's wording score, wherever one is shown. */
export const TITLE_WORDING_CAPTION =
  "A wording heuristic on a 0–10 scale. It measures nothing about clicks, search demand or views.";

/** `title_wording_score` when the backend sends it, else the older `title_score`. */
export function wordingScore(record: { title_wording_score?: unknown; title_score?: unknown } | null | undefined): unknown {
  const newer = record?.title_wording_score;
  return typeof newer === "number" && Number.isFinite(newer) ? newer : record?.title_score;
}

/**
 * What a ranking by the wording heuristic is, in the backend's own words
 * (`ranking_note`, `label` or `note`), or "" when it sent none. Text from a
 * record that claims to be performance evidence is not used: this caption
 * only ever sits under a heuristic.
 */
export function heuristicRankingNote(
  record:
    | { basis?: unknown; ranking_note?: unknown; label?: unknown; note?: unknown; performance_evidence?: unknown }
    | null
    | undefined,
): string {
  if (!record || record.performance_evidence === true) return "";
  for (const value of [record.ranking_note, record.label, record.note]) {
    if (typeof value === "string" && value.trim()) return value.trim();
  }
  return "";
}

/**
 * What the saved-package averages cover, in the backend's own words
 * (`runs_scope_note`): every package saved in this tool, whichever channel it
 * was for. The first block that carries one is used; "" when none does.
 */
export function runsScopeNote(...records: ReadonlyArray<{ runs_scope_note?: unknown } | null | undefined>): string {
  for (const record of records) {
    const note = record?.runs_scope_note;
    if (typeof note === "string" && note.trim()) return note.trim();
  }
  return "";
}

/** `avg_title_wording_score` when the backend sends it, else the older `avg_title_score`. */
export function averageWordingScore(
  record: { avg_title_wording_score?: unknown; avg_title_score?: unknown } | null | undefined,
): unknown {
  const newer = record?.avg_title_wording_score;
  return typeof newer === "number" && Number.isFinite(newer) ? newer : record?.avg_title_score;
}

/** Opportunity is shown as a whole number; the title wording score to one decimal. */
export function roundOpportunity(value: unknown): number | null {
  return typeof value === "number" && Number.isFinite(value) ? Math.round(value) : null;
}

export function roundTitleScore(value: unknown): number | null {
  return typeof value === "number" && Number.isFinite(value)
    ? Math.round(value * 10) / 10
    : null;
}

/** "39 / 100". The scale is printed only beside a real score, never as "Unavailable / 100". */
export function opportunityText(value: unknown): string {
  const score = roundOpportunity(value);
  return score === null ? UNAVAILABLE : `${score} / 100`;
}

/** "7.5 / 10", or Unavailable. */
export function titleScoreText(value: unknown): string {
  const score = roundTitleScore(value);
  return score === null ? UNAVAILABLE : `${score} / 10`;
}

export type RiskTone = "bad" | "warn" | "info" | "neutral";

export function riskTone(risk: string): RiskTone {
  switch (risk.toUpperCase()) {
    case "HIGH":
      return "bad";
    case "MEDIUM":
      return "warn";
    case "LOW":
      return "info";
    default:
      return "neutral";
  }
}

/** "Calculated from your 3 saved analyses." — singular/plural matters here. */
export function savedAnalysesCaption(totalRuns: unknown): string {
  if (typeof totalRuns !== "number") return "No saved analyses yet.";
  return `Calculated from your ${totalRuns.toLocaleString()} saved ${
    totalRuns === 1 ? "analysis" : "analyses"
  }.`;
}

export type WatchTimeSource = "channel" | "linked" | "none";

interface WatchTimeFields {
  latest_sync?: { current_28_days?: { estimatedMinutesWatched?: number | null } | null } | null;
  estimated_watch_minutes?: number | null;
  linked_videos_count?: number | null;
  linked_videos_with_watch_time?: number | null;
}

/** How many linked videos the fallback total adds up; older servers only sent the link count. */
function contributingVideos(owned: WatchTimeFields): number | null {
  const count = owned.linked_videos_with_watch_time ?? owned.linked_videos_count;
  return typeof count === "number" ? count : null;
}

/**
 * Where the Dashboard's watch-time figure comes from. With a channel sync the
 * backend reports the 28-day channel total; without one it falls back to the
 * total of the linked videos that have watch time. Those are different
 * measures, so each gets its own label, and a fallback of zero is not shown
 * as a measurement.
 */
export function watchTimeSource(owned: WatchTimeFields): WatchTimeSource {
  if (typeof owned.latest_sync?.current_28_days?.estimatedMinutesWatched === "number") {
    return "channel";
  }
  const minutes = owned.estimated_watch_minutes;
  const videos = contributingVideos(owned);
  if (typeof minutes === "number" && minutes > 0 && videos !== null && videos > 0) {
    return "linked";
  }
  return "none";
}

/** "Across 4 of your 19 linked videos …": says how many videos the total covers. */
export function linkedWatchCaption(owned: WatchTimeFields): string {
  const withTime = owned.linked_videos_with_watch_time;
  const linked = owned.linked_videos_count;
  const noun = (count: number) => (count === 1 ? "video" : "videos");
  const scope =
    typeof withTime === "number" && typeof linked === "number" && withTime !== linked
      ? `${withTime.toLocaleString()} of your ${linked.toLocaleString()} linked ${noun(linked)}`
      : typeof withTime === "number"
        ? `your ${withTime.toLocaleString()} linked ${noun(withTime)} with watch time`
        : `your ${(linked ?? 0).toLocaleString()} linked ${noun(linked ?? 0)}`;
  return `Across ${scope}, at each video's highest snapshot — not a 28-day channel total.`;
}

/**
 * The caption of a channel figure while Google refuses the saved sign-in. The
 * figure is the last sync's, so it carries that sync's date and says it is not
 * current, never "synced 1 mo ago" beside a healthy-looking number.
 */
export function lastSyncCaption(figure: string, syncedAt: string | null | undefined): string {
  const when = syncedAt ? `the last sync on ${shortDate(syncedAt)}` : "the last sync";
  return `${figure} from ${when}. Not current: reconnect the channel to update it.`;
}

/**
 * Whether a pattern exists, said apart from the sample-size label: a large
 * sample can still have no leading group. The reason is the server's clause.
 */
export function patternSignalText(signal: PatternSignal | null | undefined): string | null {
  if (!signal?.status) return null;
  const reason = typeof signal.reason === "string" ? signal.reason.trim() : "";
  // The mixed reason starts "a mixed cohort: ...", so it follows "from", not a colon.
  const joiner = signal.status === "mixed_cohort" ? " from " : ": ";
  const prefix = patternStatusLabel(signal);
  return reason ? `${prefix}${joiner}${reason}` : `${prefix}.`;
}

const PATTERN_STATUS_LABELS: Record<string, string> = {
  pattern: "Pattern found",
  no_pattern: "No pattern",
  insufficient_sample: "No pattern yet",
  mixed_cohort: "No pattern is read",
};

/** The status alone; a status this build does not know is named neutrally, never as a found pattern. */
export function patternStatusLabel(signal: PatternSignal): string {
  return PATTERN_STATUS_LABELS[String(signal.status)] ?? "Pattern signal";
}
