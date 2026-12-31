import type { UploadTiming } from "@/api/types";
import { asObject } from "./utils";

/**
 * How upload timing is shown. A slot is presented only when the backend's
 * own test passed (`pattern_status === "passed"`) on an answer it marks as
 * computed with today's method (`stale === false`). Nothing else earns a
 * slot: not `basis`, not `personalized`, not a day and a time sitting in the
 * payload. A saved answer from the older method says so and shows no slot.
 *
 * The backend's `explanation` is one paragraph that already holds YouTube's
 * own statement, its source and the audience-activity sentence. Those three
 * are sent again as fields of their own, so they are taken out of the
 * paragraph here and each is shown once.
 */

/** YouTube's own answer on posting time (the performance FAQ); used when a payload carries none. */
export const PUBLISH_TIME_STATEMENT =
  "YouTube says publish time is not known to affect a video's long-term performance; posting when your audience is active can help early views only.";
export const PUBLISH_TIME_SOURCE = "https://support.google.com/youtube/answer/141805";

export const NO_PATTERN_HEADING = "Your channel's history does not separate posting times";

/** Said when the payload names no reason, or one this build does not know: true whatever the reason was. */
export const NO_SLOT_HEADING = "No posting time is recommended";

/** The chip on a saved answer the older method computed. */
export const STALE_CHIP = "Computed with the older method";

/** What is said under a saved answer from the older method, when the backend sent no sentence for it. */
export const STALE_TEXT =
  "This posting-time note was computed with the older method, which could name a slot that chance, a growing channel or a changed upload schedule explains. It is kept as a record only, and no posting time is recommended from it.";

/** Why there is no personal window, by `pattern_status`. */
const NO_PATTERN_HEADINGS: Record<string, string> = {
  no_slot_separates: NO_PATTERN_HEADING,
  not_enough_history: "Not enough measured uploads yet to compare posting times",
  coverage_unknown: "Posting times could not be compared on this channel's data",
  no_history: "No measured uploads yet to compare posting times",
  history_not_applicable: "The connected channel's history was not used for this video",
  slot_confounded_with_period: "Posting times and your upload schedule changed together, so no time can be singled out",
  not_yet_confirmed: "A time slot is ahead so far, but not for long enough to name it",
  first_window_depends_on_upload_hour:
    "Early view counts on this channel depend on the upload hour, so times are not compared yet",
  long_form_needs_week_windows:
    "Long videos are compared on their first week of views, and too few have a full week yet",
  long_form_views_still_arriving:
    "Views on your long videos keep arriving after the first days, so posting times are not compared yet",
};

const NO_PATTERN_CHIPS: Record<string, string> = {
  no_slot_separates: "No reliable pattern",
  not_enough_history: "Not enough history",
  coverage_unknown: "Not compared",
  no_history: "No history yet",
  history_not_applicable: "History not used",
  slot_confounded_with_period: "Schedule changed too",
  not_yet_confirmed: "Not confirmed yet",
  first_window_depends_on_upload_hour: "Not compared yet",
  long_form_needs_week_windows: "Not enough history",
  long_form_views_still_arriving: "Not compared yet",
};

const CONFIDENCE_LEVELS = new Set(["low", "medium", "high"]);

/** The backend's words for "no day" and "no time": never part of a window. */
const ANY_DAY = "any day";
const ANY_TIME = "any time";

/**
 * "personal": the test passed on a current answer, the only kind with a slot.
 * "stale": a saved answer from the older method, or one that names a slot
 * without a passed, current test behind it.
 */
export type TimingKind = "none" | "no_pattern" | "personal" | "stale";

export interface TimingView {
  kind: TimingKind;
  /** "Friday · 6 PM–8 PM Asia/Kolkata"; null unless the kind is "personal" and the slot has a timezone. */
  window: string | null;
  today: string | null;
  todayWindow: string | null;
  /** "low", "medium" or "high"; "" when the backend gave none ("NONE") or a level this build does not know. */
  confidence: string;
  basis: string;
  /** The reason there is no personal window, as a heading. */
  heading: string;
  /** A few words for the chip when there is no personal window. */
  chip: string;
  /** The backend's paragraph without YouTube's statement, its source and the audience sentence. */
  explanation: string;
  /** YouTube's own statement on publish time, and where it is published. */
  statement: string;
  statementSource: string | null;
  /** When the channel's viewers are online, in the backend's sentence; "" without data. */
  audienceHint: string;
}

function text(value: unknown): string {
  return typeof value === "string" ? value.trim() : "";
}

function httpUrl(value: string): string | null {
  return /^https?:\/\//i.test(value) ? value : null;
}

/** Does the payload name a slot, a confidence or a personal basis? Then something claimed a posting time. */
function claimsSlot(data: Record<string, unknown>): boolean {
  const basis = text(data.basis);
  const confidence = text(data.confidence).toLowerCase();
  const day = text(data.recommended_day).toLowerCase();
  const time = text(data.recommended_time).toLowerCase();
  return (
    data.personalized === true ||
    (basis !== "" && basis !== "no_reliable_pattern") ||
    (confidence !== "" && confidence !== "none") ||
    (day !== "" && day !== ANY_DAY) ||
    (time !== "" && time !== ANY_TIME)
  );
}

export function timingView(timing: UploadTiming | undefined): TimingView {
  const data = asObject(timing);
  const basis = text(data.basis);
  const zone = text(data.timezone) || text(data.today_timezone);
  const day = text(data.recommended_day);
  const time = text(data.recommended_time);
  const empty = Object.keys(data).length === 0;
  const status = text(data.pattern_status).toLowerCase();
  const markedStale = data.stale === true || status === "stale_saved_result";

  // The one way to a slot: the test passed, on an answer marked as current.
  // A "passed" with no `stale: false` beside it was saved by a build whose
  // test a growing channel or a changed schedule could pass, so it is stale.
  // An answer marked current that names a slot its status does not back
  // (a status this build does not know, say) shows no slot and no paragraph.
  const claimed = claimsSlot(data);
  let kind: TimingKind;
  if (empty) kind = "none";
  else if (markedStale) kind = "stale";
  else if (status === "passed" && data.stale === false) kind = "personal";
  else if (data.stale !== false && (status === "passed" || claimed)) kind = "stale";
  else kind = "no_pattern";
  const unbacked = kind === "no_pattern" && claimed;

  const personal = kind === "personal";
  const namedDay = day && day.toLowerCase() !== ANY_DAY ? day : "";
  const namedTime = time && time.toLowerCase() !== ANY_TIME ? time : "";
  // A window needs its timezone: without one it would be read in the wrong zone.
  let slot: string | null = null;
  if (personal) {
    if (namedTime) slot = zone ? [namedDay, `${namedTime} ${zone}`].filter(Boolean).join(" · ") : null;
    else if (namedDay) slot = `${namedDay} · any time of day`;
  }
  const todayZone = text(data.today_timezone) || zone;
  const todayTime = text(data.today_time);
  const namedTodayTime = todayTime && todayTime.toLowerCase() !== ANY_TIME ? todayTime : "";

  const sentStatement = text(data.youtube_statement);
  const sentSource = text(data.youtube_statement_source);
  const audienceHint =
    text(data.audience_activity_hint) || text(asObject(data.audience_activity_window).note) || text(data.audience_hint);
  let explanation = text(data.explanation);
  for (const repeated of [sentStatement, sentSource ? `(Source: ${sentSource})` : "", audienceHint]) {
    if (repeated) explanation = explanation.split(repeated).join(" ");
  }
  explanation = explanation.replace(/\s+/g, " ").trim();
  // An older answer's own paragraph may name its slot. Only the backend's
  // rewritten paragraph (`stale_saved_result`) is shown for a stale answer.
  if (kind === "stale") explanation = status === "stale_saved_result" && explanation ? explanation : STALE_TEXT;
  if (unbacked) explanation = "";

  const confidence = text(data.confidence).toLowerCase();

  return {
    kind,
    window: slot,
    today: personal ? text(data.today_recommendation) || null : null,
    todayWindow: personal && namedTodayTime && todayZone ? `${namedTodayTime} ${todayZone}` : null,
    confidence: personal && CONFIDENCE_LEVELS.has(confidence) ? confidence : "",
    basis: basis.replaceAll("_", " "),
    heading: kind === "stale" || unbacked ? NO_SLOT_HEADING : (NO_PATTERN_HEADINGS[status] ?? NO_SLOT_HEADING),
    chip:
      kind === "stale" ? STALE_CHIP : unbacked ? "No posting time recommended" : (NO_PATTERN_CHIPS[status] ?? "No posting time recommended"),
    explanation,
    statement: sentStatement || PUBLISH_TIME_STATEMENT,
    // A source that is not a link is not offered as one.
    statementSource: sentStatement ? httpUrl(sentSource) : PUBLISH_TIME_SOURCE,
    // The viewers' online hours on a stale answer are as old as the answer.
    audienceHint: kind === "stale" ? "" : audienceHint,
  };
}
