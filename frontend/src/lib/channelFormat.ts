import type { ChannelMetrics, ChannelVideo, LearningVideo, VideoLearning } from "@/api/systemTypes";
import { engagementRate, percentChange, toFiniteNumber } from "./format";
import { asArray, formatNumber } from "./utils";

/**
 * Derived views of a channel sync payload, kept pure so the rules are tested:
 * a metric YouTube did not return stays null (never 0), and a comparison is
 * only offered when both 28-day windows carry the metric.
 */

export interface PeriodMetric {
  key: keyof ChannelMetrics;
  label: string;
  current: number | null;
  previous: number | null;
  change: number | null;
}

const PERIOD_METRICS: { key: keyof ChannelMetrics; label: string }[] = [
  { key: "views", label: "Views" },
  { key: "estimatedMinutesWatched", label: "Watch time" },
  { key: "averageViewDuration", label: "Avg view duration" },
  { key: "subscribersGained", label: "Subscribers gained" },
  { key: "likes", label: "Likes" },
  { key: "comments", label: "Comments" },
];

export function periodComparison(
  current: ChannelMetrics | undefined,
  previous: ChannelMetrics | undefined,
): PeriodMetric[] {
  return PERIOD_METRICS.map(({ key, label }) => {
    const now = toFiniteNumber(current?.[key]);
    const before = toFiniteNumber(previous?.[key]);
    return { key, label, current: now, previous: before, change: percentChange(now, before) };
  });
}

/** True when the Analytics query returned nothing for the window. */
export function hasMetrics(metrics: ChannelMetrics | undefined): boolean {
  return Boolean(metrics && Object.values(metrics).some((value) => toFiniteNumber(value) !== null));
}

/** A margin past the period's last day, so a time-zone difference never hides a day Analytics did report. */
const REPORTING_MARGIN_MS = 48 * 60 * 60 * 1000;

/**
 * True when every upload in the sync was published after the Analytics period
 * ended. YouTube Analytics reports days behind, so for a channel whose videos
 * are all that new a 28-day total of 0 is not a measurement: there is simply
 * no Analytics for them yet. False whenever that cannot be told from the data.
 */
export function analyticsNotYetReported(
  period: { end?: string } | undefined,
  videos: Pick<ChannelVideo, "published_at">[],
): boolean {
  const end = Date.parse(`${String(period?.end ?? "").slice(0, 10)}T00:00:00Z`);
  if (!Number.isFinite(end) || !videos.length) return false;
  return videos.every((video) => {
    const published = Date.parse(String(video.published_at ?? ""));
    return Number.isFinite(published) && published >= end + REPORTING_MARGIN_MS;
  });
}

export type VideoSort = "newest" | "views" | "engagement";

export function sortVideos(videos: ChannelVideo[], sort: VideoSort): ChannelVideo[] {
  const copy = [...videos];
  if (sort === "views") {
    return copy.sort((a, b) => (toFiniteNumber(b.views) ?? -1) - (toFiniteNumber(a.views) ?? -1));
  }
  if (sort === "engagement") {
    // Unknown engagement sorts last, below a measured zero.
    const rate = (video: ChannelVideo) => engagementRate(video.likes, video.comments, video.views);
    return copy.sort((a, b) => {
      const first = rate(a);
      const second = rate(b);
      if (first === null || second === null) return first === null ? (second === null ? 0 : 1) : -1;
      return second - first;
    });
  }
  return copy.sort((a, b) => String(b.published_at ?? "").localeCompare(String(a.published_at ?? "")));
}

/** The latest uploads, oldest first, for a left-to-right chart. */
export function recentUploadsSeries(videos: ChannelVideo[], count = 12): ChannelVideo[] {
  return sortVideos(videos, "newest").slice(0, count).reverse();
}

/**
 * The sign-in fields of `/youtube/channel/status`. `connected` only means a
 * token is stored: a Google Cloud app in "Testing" mode has Google expire it
 * after 7 days, and the app went on saying "Connected" for a month while every
 * sync was refused. `reconnect_required` is the server's record of that refusal.
 */
export interface ChannelSignIn {
  connected?: boolean;
  reconnect_required?: boolean;
  /** When Google first refused the saved sign-in (ISO, UTC). */
  auth_failed_at?: string | null;
}

/** True when a channel is saved but Google refused its sign-in, so nothing syncs until it is reconnected. */
export function needsReconnect(status: ChannelSignIn | null | undefined): boolean {
  return Boolean(status?.connected && status.reconnect_required === true);
}

/** When Google refused the saved sign-in, or null when it was not refused or the time is unknown. */
export function signInRefusedAt(status: ChannelSignIn | null | undefined): string | null {
  if (!needsReconnect(status)) return null;
  const value = status?.auth_failed_at;
  return typeof value === "string" && value && !Number.isNaN(new Date(value).getTime()) ? value : null;
}

export function youtubeWatchUrl(videoId?: string): string | null {
  return videoId && /^[A-Za-z0-9_-]{6,20}$/.test(videoId)
    ? `https://www.youtube.com/watch?v=${videoId}`
    : null;
}

export function youtubeChannelUrl(channelId?: string): string | null {
  return channelId && /^[A-Za-z0-9_-]{10,40}$/.test(channelId)
    ? `https://www.youtube.com/channel/${channelId}`
    : null;
}

/** The two measures a learning video is compared on, in words short enough to sit beside its figure. */
const MEASURE_WORDS: Record<string, string> = {
  window_total_views: "views in the completed window",
  views_per_covered_day: "views per covered day",
};

/**
 * A learning video's figure on the measure it was compared on.
 *
 * A Short is ranked on its window's total views and a long video on views per
 * covered day (`comparison_measure` / `comparison_value`), so that is what is
 * printed: labelling a Short with views per day showed a number it was never
 * ranked on. The cohort's own label is used when the video is on the cohort's
 * measure. A payload from before those fields falls back to views per day; a
 * video whose window could not be compared says so beside its views.
 */
export function learningVideoMeasure(video: LearningVideo, learning?: VideoLearning | null): string {
  const measure = String(video.comparison_measure ?? "").trim();
  const value = toFiniteNumber(video.comparison_value);
  if (measure || video.comparison_value !== undefined) {
    const cohortLabel = String(learning?.comparison_measure_label ?? "").trim();
    // A mixed cohort's label ("each format's own measure") names no measure, so it is not put beside a figure.
    const words =
      (measure && learning?.comparison_measure === measure && cohortLabel) ||
      MEASURE_WORDS[measure] ||
      (!measure && learning?.comparison_measure !== "mixed_formats" && cohortLabel) ||
      "on its own comparison measure";
    if (value !== null) return `${formatNumber(Math.round(value))} ${words}`;
    const views = toFiniteNumber(video.views);
    return `${views === null ? "Views unavailable" : `${formatNumber(views)} views`} · not compared (window coverage unknown)`;
  }
  const perDay = toFiniteNumber(video.views_per_day);
  if (perDay !== null) return `${formatNumber(Math.round(perDay))} views per covered day`;
  const views = toFiniteNumber(video.views);
  return views === null ? "Views unavailable" : `${formatNumber(views)} views`;
}

/** One list of example videos under channel learning, with what the list is. */
export interface LearningExampleGroup {
  /** "recent": the newest compared videos, by date. "top": the top of the compared list, by its figure. */
  kind: "recent" | "top";
  heading: string;
  /** What the videos are, in the backend's words (`examples_label`, `top_videos_label`). */
  label: string;
  /** What the list is not, in this page's words. */
  note: string;
  videos: LearningVideo[];
}

/** Said for recent videos when a backend leaves the label out. */
const RECENT_LABEL = "recent videos, no reliable pattern";
/** Said for the top of the list when a backend leaves the label out: it claims nothing about why. */
const TOP_LABEL = "top videos by the figure they were compared on (no claim that anything they share caused it)";

/**
 * The example videos to show under channel learning, each list under the
 * backend's own label. Recent videos are the newest compared ones, chosen by
 * date. The top of the compared list is shown as plain facts: sorting any
 * list puts three on top, so it is never called a pattern, and nothing here
 * says why those videos did what they did. A pattern, when one is found, is
 * about a stated attribute and is told in the backend's `recommendation`.
 *
 * A sync saved by an older build sent the top three as `best_videos` beside
 * a label that said their lead had passed a chance test. That test is
 * retired, so they are listed under the neutral label and its claim is not
 * repeated; with `pattern_found: false` beside them they are not listed.
 */
export function learningExamples(learning: VideoLearning | null | undefined): LearningExampleGroup[] {
  const groups: LearningExampleGroup[] = [];
  const recent = asArray<LearningVideo>(learning?.recent_videos);
  if (recent.length) {
    groups.push({
      kind: "recent",
      heading: "Recent linked videos",
      label: String(learning?.examples_label ?? "").trim() || RECENT_LABEL,
      note: "Listed newest first, not by result: this is not a ranking.",
      videos: recent,
    });
  }
  const sentTop = asArray<LearningVideo>(learning?.top_videos);
  const legacyTop = learning?.pattern_found !== false ? asArray<LearningVideo>(learning?.best_videos) : [];
  const top = sentTop.length ? sentTop : legacyTop;
  if (top.length) {
    groups.push({
      kind: "top",
      heading: "Top of the compared videos",
      label: (sentTop.length ? String(learning?.top_videos_label ?? "").trim() : "") || TOP_LABEL,
      note: "Every sorted list has a top: this describes past videos, says nothing about why, and is not a forecast.",
      videos: top,
    });
  }
  return groups;
}
