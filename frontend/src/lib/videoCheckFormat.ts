import { ApiError, apiErrorMessage } from "@/api/client";
import type { EvidenceTone } from "@/components/common/EvidenceChip";
import type { VideoCheckFinding, VideoCheckSeverity } from "@/api/videoCheckTypes";
import { toFiniteNumber } from "./format";
import { UNAVAILABLE } from "./utils";

/**
 * Wording for the Video check page.
 *
 * The page explains a published video from public data. Nothing here turns
 * that data into a forecast: an absent value is "Unavailable", never a zero,
 * and no helper produces a grade or a number of its own.
 */

export const AGE_UNAVAILABLE = "Age unavailable";

// The tag-length rule is shared with the package pages: one definition, in lib/tags.
export { TAG_LENGTH_LIMIT, youtubeTagLength } from "./tags";

/**
 * How old the video is: "under an hour old", "3 hours old", "2 days old".
 * Whole units, rounded down, so a video is never called older than it is.
 */
export function ageLabel(hours: unknown): string {
  const value = toFiniteNumber(hours);
  if (value === null || value < 0) return AGE_UNAVAILABLE;
  if (value < 1) return "under an hour old";
  if (value < 48) {
    const whole = Math.floor(value);
    return `${whole} ${whole === 1 ? "hour" : "hours"} old`;
  }
  return `${Math.floor(value / 24).toLocaleString("en")} days old`;
}

/** Non-empty strings only, trimmed; anything else the server sent is dropped. */
export function cleanStrings(value: unknown): string[] {
  if (!Array.isArray(value)) return [];
  return value
    .filter((item): item is string => typeof item === "string")
    .map((item) => item.trim())
    .filter(Boolean);
}

/** "love" → "#love"; a hashtag already written with its # is left alone. */
export function hashtagLabel(hashtag: string): string {
  const trimmed = hashtag.trim();
  return trimmed.startsWith("#") ? trimmed : `#${trimmed}`;
}

/** A trimmed string, or "Unavailable" when nothing usable was sent. */
export function textOrUnavailable(value: unknown, fallback: string = UNAVAILABLE): string {
  if (typeof value === "string") return value.trim() || fallback;
  if (typeof value === "number" && Number.isFinite(value)) return String(value);
  return fallback;
}

/** true → "Yes", false → "No", anything else → "Unavailable". */
export function yesNoLabel(value: unknown): string {
  if (value === true) return "Yes";
  if (value === false) return "No";
  return UNAVAILABLE;
}

/** Captions arrive as a boolean or as the server's own wording, which is shown as sent. */
export function captionsLabel(value: unknown): string {
  if (typeof value === "boolean") return yesNoLabel(value);
  return textOrUnavailable(value);
}

const LANGUAGE_CODE = /^[A-Za-z]{2,3}(-[A-Za-z0-9]{2,8})*$/;

/** "ta" → "Tamil (ta)". Text that is not a language code is shown as sent. */
export function languageLabel(value: unknown): string {
  const code = typeof value === "string" ? value.trim() : "";
  if (!code) return UNAVAILABLE;
  if (!LANGUAGE_CODE.test(code)) return code;
  try {
    const name = new Intl.DisplayNames(["en"], { type: "language" }).of(code);
    return name && name.toLowerCase() !== code.toLowerCase() ? `${name} (${code})` : code;
  } catch {
    return code;
  }
}

/** The video's Analytics page in YouTube Studio, or null for an ID that is not a video ID. */
export function studioAnalyticsUrl(videoId: unknown): string | null {
  return typeof videoId === "string" && /^[A-Za-z0-9_-]{6,20}$/.test(videoId)
    ? `https://studio.youtube.com/video/${videoId}/analytics`
    : null;
}

export type FindingSource = { kind: "link"; href: string } | { kind: "text"; text: string };

/**
 * Where a finding comes from. Only an http(s) address becomes a link; other
 * text (a rule's name, say) is shown as plain text, and nothing when empty.
 */
export function findingSource(source: unknown): FindingSource | null {
  const text = typeof source === "string" ? source.trim() : "";
  if (!text) return null;
  return /^https?:\/\//i.test(text) ? { kind: "link", href: text } : { kind: "text", text };
}

export type FindingGroupKey = "context" | VideoCheckSeverity;

export interface FindingGroup {
  key: FindingGroupKey;
  severity: VideoCheckSeverity;
  heading: string;
  tone: EvidenceTone;
  findings: VideoCheckFinding[];
}

/** The finding the server adds for a video under 48 hours old; the page shows it as its banner. */
export const TOO_EARLY_FINDING_ID = "too_early";

/**
 * Findings that frame everything else: the video's age, what its view count
 * counts, how it compares with the channel's other Shorts, and the channel
 * itself. The server lists them first, so the page does too.
 *
 * The server now says which findings these are (`group: "context"`). This
 * list is read only for a report without `group`: one kept from before the
 * server sent it.
 */
const CONTEXT_FINDING_IDS = new Set([
  TOO_EARLY_FINDING_ID,
  "age_unknown",
  "views_are_starts",
  "views_vs_channel",
  "channel_unavailable",
  "channel_new_or_small",
  "channel_profile_incomplete",
]);

/**
 * The order findings are read in, which is the server's own: the context,
 * what breaks a rule, YouTube's guidance, other facts, then what is fine.
 */
const GROUPS: ReadonlyArray<Omit<FindingGroup, "findings">> = [
  { key: "context", severity: "info", heading: "First, the context", tone: "info" },
  { key: "problem", severity: "problem", heading: "Problems (break a YouTube rule or limit)", tone: "bad" },
  { key: "improve", severity: "improve", heading: "Worth improving (YouTube's own guidance)", tone: "warn" },
  { key: "info", severity: "info", heading: "Good to know", tone: "info" },
  { key: "ok", severity: "ok", heading: "Fine as it is", tone: "ok" },
];

function isFinding(value: unknown): value is VideoCheckFinding {
  if (!value || typeof value !== "object" || Array.isArray(value)) return false;
  const finding = value as VideoCheckFinding;
  return Boolean(textOrUnavailable(finding.title, "") || textOrUnavailable(finding.detail, ""));
}

/**
 * Findings in reading order, each group under its heading. A group with no
 * findings is left out, a severity this page does not know goes under "Good
 * to know" (never under "Fine as it is"), and a finding with neither a title
 * nor a detail is dropped. Findings keep the server's order inside a group.
 *
 * Which findings are context is the server's call (`group`): "context" goes
 * under "First, the context" and "check" under its severity, whatever its ID.
 * Only a finding without a usable `group` is placed by the ID list. Context
 * is information: a finding that breaks a rule or asks for a change keeps its
 * own heading either way, so it is never read as background.
 */
export function groupFindings(findings: unknown): FindingGroup[] {
  const list = Array.isArray(findings) ? findings.filter(isFinding) : [];
  const severities = new Set<string>(["problem", "improve", "ok", "info"]);
  const keyOf = (finding: VideoCheckFinding): FindingGroupKey => {
    const sent = typeof finding.severity === "string" ? finding.severity.trim().toLowerCase() : "";
    const severity = (severities.has(sent) ? sent : "info") as VideoCheckSeverity;
    // A rule break or a suggested change keeps its own heading, whatever it is grouped as.
    if (severity === "problem" || severity === "improve") return severity;
    const group = typeof finding.group === "string" ? finding.group.trim().toLowerCase() : "";
    if (group === "context") return "context";
    if (group === "check") return severity;
    // No `group`: a report from before the server sent it, placed by the old ID list.
    const id = typeof finding.id === "string" ? finding.id.trim() : "";
    return severity === "info" && CONTEXT_FINDING_IDS.has(id) ? "context" : severity;
  };
  return GROUPS.map((group) => ({
    ...group,
    findings: list.filter((finding) => keyOf(finding) === group.key),
  })).filter((group) => group.findings.length > 0);
}

export const VIDEO_CHECK_ERRORS = {
  notAVideo:
    "That is not a YouTube video link or ID. Paste a link such as https://youtube.com/shorts/… or the 11-character video ID.",
  notFound: "YouTube has no public video for that link. It may be private, deleted or mistyped.",
  quota:
    "Today's YouTube API quota is used up, so the video could not be read. Try again after the quota resets (midnight Pacific Time).",
  rateLimit:
    "Too many requests were sent to this app in a short time, so this one was not run. Wait a moment, then try again. This is the app's own request limit, not YouTube's daily quota.",
  fallback: "The video could not be checked.",
} as const;

/** The code the server sends when the day's YouTube Data API quota is spent (HTTP 429). */
export const QUOTA_EXHAUSTED_CODE = "quota_exhausted";

/**
 * True only for a spent daily quota, which the server names by this exact
 * code. A 429 with any other code (or none) is this app's request limit, and
 * a code that merely mentions a quota is not read as one.
 */
export function isQuotaExhausted(error: unknown): boolean {
  return error instanceof ApiError && error.code === QUOTA_EXHAUSTED_CODE;
}

/** The longest wait this page will quote; the limiter's window is a minute, so more is not believed. */
const RETRY_AFTER_MAX_SECONDS = 3600;

/**
 * How long the app's request limit asks to wait, in whole seconds, from the
 * error's `details.retry_after_seconds` (app.py's limiter). Null when it was
 * not sent or is not a usable number.
 */
export function retryAfterSeconds(error: unknown): number | null {
  if (!(error instanceof ApiError) || !error.details || typeof error.details !== "object") return null;
  const raw = (error.details as { retry_after_seconds?: unknown }).retry_after_seconds;
  if (typeof raw !== "number" || !Number.isFinite(raw) || raw <= 0 || raw > RETRY_AFTER_MAX_SECONDS) return null;
  return Math.ceil(raw);
}

/** The request-limit message, with the wait the server asked for when it sent one. */
function rateLimitMessage(error: unknown): string {
  const seconds = retryAfterSeconds(error);
  if (seconds === null) return VIDEO_CHECK_ERRORS.rateLimit;
  return `Too many requests were sent to this app in a short time, so this one was not run. Try again in ${seconds} ${
    seconds === 1 ? "second" : "seconds"
  }. This is the app's own request limit, not YouTube's daily quota.`;
}

/** When the quota resets, in the reader's own time zone, from the error's `details.resets_at`; "" when not sent. */
export function quotaResetText(error: unknown): string {
  if (!(error instanceof ApiError) || !error.details || typeof error.details !== "object") return "";
  const raw = (error.details as { resets_at?: unknown }).resets_at;
  const moment = typeof raw === "string" ? new Date(raw) : null;
  if (!moment || Number.isNaN(moment.getTime())) return "";
  return new Intl.DateTimeFormat(undefined, {
    weekday: "short",
    hour: "numeric",
    minute: "2-digit",
    timeZoneName: "short",
  }).format(moment);
}

/** What went wrong, in words that say what to do next. */
export function videoCheckErrorMessage(error: unknown): string {
  if (error instanceof ApiError && error.status === 422) return VIDEO_CHECK_ERRORS.notAVideo;
  if (error instanceof ApiError && error.status === 404) return VIDEO_CHECK_ERRORS.notFound;
  if (isQuotaExhausted(error)) {
    const reset = quotaResetText(error);
    return reset
      ? `Today's YouTube API quota is used up, so the video could not be read. It resets at midnight Pacific Time (${reset} for you).`
      : VIDEO_CHECK_ERRORS.quota;
  }
  // A 429 without the quota code is the app's own short-window limit, which clears within a minute.
  if (error instanceof ApiError && error.status === 429) return rateLimitMessage(error);
  return apiErrorMessage(error, VIDEO_CHECK_ERRORS.fallback);
}

/**
 * A rejected link (422) fails the same way again, and a spent quota fails
 * until it resets, so neither gets a "Try again".
 */
export function videoCheckCanRetry(error: unknown): boolean {
  return !(error instanceof ApiError && error.status === 422) && !isQuotaExhausted(error);
}

/**
 * The order to read one Short's Analytics in. YouTube publishes the metric
 * definitions; what each one tells you about is this tool's reading of them.
 */
export const ANALYTICS_READING_ORDER: ReadonlyArray<{ metric: string; meaning: string }> = [
  {
    metric: "Shown in feed",
    meaning: "near zero means it was hardly distributed, so nothing can be concluded about the content.",
  },
  { metric: "Stayed to watch (how many chose to view)", meaning: "the opening." },
  { metric: "Average percentage viewed", meaning: "the body." },
  { metric: "Likes and subscribers per engaged view", meaning: "satisfaction." },
  { metric: "Traffic sources", meaning: "Shorts feed versus search." },
];
