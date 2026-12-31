import { describe, expect, it } from "vitest";
import {
  NO_PATTERN_HEADING,
  NO_SLOT_HEADING,
  PUBLISH_TIME_SOURCE,
  PUBLISH_TIME_STATEMENT,
  STALE_CHIP,
  STALE_TEXT,
  timingView,
} from "./uploadTiming";

const STATEMENT =
  "YouTube's own guidance says publish time is not known to affect a video's long-term performance; posting when your audience is active can help early views only.";
const SOURCE = "https://support.google.com/youtube/answer/141805";
const HINT =
  "When your viewers are online: YouTube Analytics shows them most active on Friday, 6 PM–9 PM Asia/Kolkata (28 observations). That can help early views only; it says nothing about how the video will perform.";
const NO_SLOT =
  "This channel's history does not separate posting times: across 45 measured Shorts, no time slot's first-window views differ from the rest by more than chance (3 slots tested with a rank-sum test at the 5% bar, allowing for the number of slots). No posting time is recommended.";

/** `build_upload_timing` (analysis/strategy_layer.py) with no slot that passes the chance test. */
const NO_PATTERN = {
  recommended_day: "Any day",
  recommended_time: "Any time",
  timezone: "Asia/Kolkata",
  confidence: "NONE",
  basis: "no_reliable_pattern",
  today_recommendation:
    "No posting time is shown to perform better on this channel. Publish when the video is ready; if you want viewers online at release, yours are most active on Friday, 6 PM–9 PM Asia/Kolkata.",
  today_time: "Any time",
  today_timezone: "Asia/Kolkata",
  // One paragraph: the test, then YouTube's statement and its source, then the audience sentence.
  explanation: `${NO_SLOT} ${STATEMENT} (Source: ${SOURCE}) ${HINT}`,
  sample_size: 45,
  personalized: false,
  pattern_status: "no_slot_separates",
  rules_version: "timing-v2-2026-12",
  stale: false,
  timing_test: { status: "no_slot_separates", compared_videos: 45, slots_tested: 3 },
  owned_history_applicable: true,
  audience_activity_hint: HINT,
  audience_activity_window: { day: "Friday", time: "6 PM–9 PM", timezone: "Asia/Kolkata", sample_size: 28, performance_evidence: false, note: HINT },
  youtube_statement: STATEMENT,
  youtube_statement_source: SOURCE,
};

/** `build_upload_timing` when one slot passed the test: the only answer that carries a slot. */
const PASSED = {
  basis: "historical_channel_data",
  personalized: true,
  recommended_day: "Friday",
  recommended_time: "6 PM–8 PM",
  timezone: "Asia/Kolkata",
  today_time: "6 PM–8 PM",
  today_recommendation: "Today matches the day.",
  confidence: "MEDIUM",
  pattern_status: "passed",
  rules_version: "timing-v2-2026-12",
  stale: false,
  youtube_statement: STATEMENT,
  youtube_statement_source: SOURCE,
};

describe("timingView", () => {
  it("no reliable pattern: no slot is carried, and nothing is said twice", () => {
    const view = timingView(NO_PATTERN);
    expect(view.kind).toBe("no_pattern");
    // "Any day" / "Any time" are not a window.
    expect(view.window).toBeNull();
    expect(view.today).toBeNull();
    expect(view.todayWindow).toBeNull();
    expect(view.heading).toBe(NO_PATTERN_HEADING);
    expect(view.chip).toBe("No reliable pattern");
    // The paragraph keeps only what the three fields do not already say.
    expect(view.explanation).toBe(NO_SLOT);
    expect(view.statement).toBe(STATEMENT);
    expect(view.statementSource).toBe(SOURCE);
    expect(view.audienceHint).toBe(HINT);
    const shown = [view.explanation, view.statement, view.audienceHint].join(" ");
    expect(shown.split("YouTube Analytics shows them most active")).toHaveLength(2);
    expect(shown.split("publish time is not known to affect")).toHaveLength(2);
  });

  it("confidence NONE is not a confidence, nor is a level this build does not know", () => {
    expect(timingView(NO_PATTERN).confidence).toBe("");
    expect(timingView({ ...NO_PATTERN, confidence: "none" }).confidence).toBe("");
    expect(timingView({ ...PASSED, confidence: "CERTAIN" }).confidence).toBe("");
    expect(timingView({ ...PASSED, confidence: "LOW" }).confidence).toBe("low");
    // A confidence is only ever shown beside a slot.
    expect(timingView({ ...PASSED, stale: true, confidence: "MEDIUM" }).confidence).toBe("");
  });

  it("says why there is no window, by pattern_status", () => {
    const heading = (pattern_status: string) => timingView({ ...NO_PATTERN, pattern_status }).heading;
    expect(heading("no_slot_separates")).toBe("Your channel's history does not separate posting times");
    expect(heading("not_enough_history")).toBe("Not enough measured uploads yet to compare posting times");
    expect(heading("coverage_unknown")).toBe("Posting times could not be compared on this channel's data");
    expect(heading("no_history")).toBe("No measured uploads yet to compare posting times");
    expect(heading("history_not_applicable")).toBe("The connected channel's history was not used for this video");
    expect(heading("slot_confounded_with_period")).toBe(
      "Posting times and your upload schedule changed together, so no time can be singled out",
    );
    expect(heading("not_yet_confirmed")).toBe("A time slot is ahead so far, but not for long enough to name it");
    expect(heading("first_window_depends_on_upload_hour")).toBe(
      "Early view counts on this channel depend on the upload hour, so times are not compared yet",
    );
    expect(timingView({ ...NO_PATTERN, pattern_status: "first_window_depends_on_upload_hour" }).chip).toBe("Not compared yet");
    expect(timingView({ ...NO_PATTERN, pattern_status: "slot_confounded_with_period" }).chip).toBe("Schedule changed too");
    expect(heading("long_form_needs_week_windows")).toBe(
      "Long videos are compared on their first week of views, and too few have a full week yet",
    );
    expect(heading("long_form_views_still_arriving")).toBe(
      "Views on your long videos keep arriving after the first days, so posting times are not compared yet",
    );
    // A reason this build does not know, or none, gets the one sentence that is true either way.
    expect(heading("solar_flare")).toBe(NO_SLOT_HEADING);
    expect(timingView({ basis: "no_reliable_pattern" }).heading).toBe("No posting time is recommended");
    expect(timingView({ ...NO_PATTERN, pattern_status: "history_not_applicable" }).chip).toBe("History not used");
    expect(timingView({ ...NO_PATTERN, pattern_status: "solar_flare" }).chip).toBe("No posting time recommended");
  });

  it("another channel: the connected channel's history and audience are not used", () => {
    const explanation =
      "This video is for a channel other than the connected one, so the connected channel's history and audience activity were not used. No posting time is recommended.";
    const view = timingView({
      ...NO_PATTERN,
      pattern_status: "history_not_applicable",
      owned_history_applicable: false,
      audience_activity_hint: null,
      audience_activity_window: null,
      explanation: `${explanation} ${STATEMENT} (Source: ${SOURCE})`,
    });
    expect(view.kind).toBe("no_pattern");
    expect(view.explanation).toBe(explanation);
    expect(view.audienceHint).toBe("");
    expect(view.heading).toBe("The connected channel's history was not used for this video");
  });

  it("a window from the channel's own evidence is personal, with YouTube's statement beside it", () => {
    const view = timingView({
      ...PASSED,
      explanation: `On this channel, the 9 Shorts published on Fridays had a median of 2,100 first-window views against 1,000 for the other 30. ${STATEMENT} (Source: ${SOURCE})`,
    });
    expect(view).toMatchObject({
      kind: "personal",
      window: "Friday · 6 PM–8 PM Asia/Kolkata",
      today: "Today matches the day.",
      todayWindow: "6 PM–8 PM Asia/Kolkata",
      confidence: "medium",
      basis: "historical channel data",
      explanation:
        "On this channel, the 9 Shorts published on Fridays had a median of 2,100 first-window views against 1,000 for the other 30.",
      statement: STATEMENT,
      statementSource: SOURCE,
    });
  });

  it("a slot needs a passed test on a current answer: basis and personalized earn nothing", () => {
    // The test did not pass, whatever else the payload says.
    for (const pattern_status of ["no_slot_separates", "not_yet_confirmed", "slot_confounded_with_period", "first_window_depends_on_upload_hour", "solar_flare", ""]) {
      const view = timingView({ ...PASSED, pattern_status });
      expect(view.kind).toBe("no_pattern");
      expect(view.window).toBeNull();
      expect(view.today).toBeNull();
      expect(view.todayWindow).toBeNull();
      // The paragraph of an answer that names a slot its status does not back is not printed.
      expect(view.explanation).toBe("");
      expect(view.heading).toBe(NO_SLOT_HEADING);
    }
    // Passed, but nothing says the answer is current: read as the older method.
    const { stale: _stale, ...unmarked } = PASSED;
    expect(timingView(unmarked).kind).toBe("stale");
    expect(timingView(unmarked).window).toBeNull();
    // No pattern_status at all, as on runs saved before it existed.
    const { pattern_status: _status, ...legacy } = unmarked;
    expect(timingView(legacy)).toMatchObject({ kind: "stale", window: null, today: null, todayWindow: null, chip: STALE_CHIP });
  });

  it("a stale saved answer shows the older-method note and no slot, whatever basis and personalized say", () => {
    // As `stale_timing_view` leaves an old answer that claimed nothing: only the flag is added.
    const flagged = timingView({ ...PASSED, stale: true, stale_note: "computed with the older method" });
    expect(flagged).toMatchObject({
      kind: "stale",
      window: null,
      today: null,
      todayWindow: null,
      confidence: "",
      chip: "Computed with the older method",
      heading: NO_SLOT_HEADING,
      // Its own paragraph named the slot, so this page's sentence stands in for it.
      explanation: STALE_TEXT,
      audienceHint: "",
    });
    // As the server rewrites an old answer that named a slot.
    const rewritten = timingView({
      recommended_day: "Any day",
      recommended_time: "Any time",
      timezone: "Asia/Kolkata",
      confidence: "NONE",
      basis: "no_reliable_pattern",
      personalized: false,
      today_recommendation: "",
      pattern_status: "stale_saved_result",
      stale: true,
      stale_note: "computed with the older method",
      saved_result: { basis: "historical_channel_data", personalized: true, confidence: "MEDIUM", recommended_day: "Wednesday", recommended_time: "10:00 PM - 12:00 AM" },
      explanation: `This saved posting-time note was computed with the older method. It is kept as a record only. No posting time is recommended from it. ${STATEMENT} (Source: ${SOURCE})`,
      youtube_statement: STATEMENT,
      youtube_statement_source: SOURCE,
    });
    expect(rewritten.kind).toBe("stale");
    expect(rewritten.window).toBeNull();
    expect(rewritten.chip).toBe(STALE_CHIP);
    expect(rewritten.explanation).toBe(
      "This saved posting-time note was computed with the older method. It is kept as a record only. No posting time is recommended from it.",
    );
    expect(JSON.stringify(rewritten)).not.toContain("Wednesday");
  });

  it("a winner that is only a day, or only an hour block, is shown as exactly that", () => {
    expect(timingView({ ...PASSED, recommended_time: "Any time", today_time: "Any time" })).toMatchObject({
      kind: "personal",
      window: "Friday · any time of day",
      todayWindow: null,
    });
    expect(timingView({ ...PASSED, recommended_day: "Any day" }).window).toBe("6 PM–8 PM Asia/Kolkata");
  });

  it("falls back to its own copy of YouTube's statement on a payload that carries none", () => {
    const view = timingView({ basis: "no_reliable_pattern", explanation: "Your 46 linked Shorts do not separate posting slots beyond chance." });
    expect(view.statement).toBe(PUBLISH_TIME_STATEMENT);
    expect(view.statementSource).toBe(PUBLISH_TIME_SOURCE);
    expect(view.explanation).toBe("Your 46 linked Shorts do not separate posting slots beyond chance.");
    // A statement whose source is not a link is shown without one.
    expect(timingView({ ...NO_PATTERN, youtube_statement_source: "the guidance sheet" }).statementSource).toBeNull();
    expect(timingView({ ...NO_PATTERN, youtube_statement_source: "javascript:alert(1)" }).statementSource).toBeNull();
  });

  it("an empty today_recommendation is nothing to show, even with a window for today", () => {
    for (const empty of ["", "   ", null, undefined]) {
      const view = timingView({ ...PASSED, today_recommendation: empty as string | undefined });
      expect(view.kind).toBe("personal");
      expect(view.today).toBeNull();
    }
  });

  it("a general starting window from an older run is never shown: it had no source", () => {
    const view = timingView({
      basis: "general_recommendation",
      personalized: false,
      recommended_day: "Saturday",
      recommended_time: "6 PM–8 PM",
      timezone: "UTC",
      today_recommendation: "Suggested starting window: 6 PM–8 PM UTC.",
      explanation: "Shorts usually do well on Saturday evenings.",
    });
    expect(view.kind).toBe("stale");
    expect(view.window).toBeNull();
    expect(view.today).toBeNull();
    expect(view.explanation).toBe(STALE_TEXT);
    expect(JSON.stringify(view)).not.toContain("Saturday");
  });

  it("a window without a timezone is not a window, and nothing at all is nothing", () => {
    const { timezone: _zone, ...noZone } = PASSED;
    expect(timingView(noZone)).toMatchObject({ kind: "personal", window: null });
    expect(timingView(undefined).kind).toBe("none");
    expect(timingView({}).kind).toBe("none");
  });

  it("an unknown basis is never treated as the channel's own evidence", () => {
    const view = timingView({ basis: "competitor_publication_times", recommended_time: "9 AM", timezone: "UTC" });
    expect(view.kind).toBe("stale");
    expect(view.window).toBeNull();
  });
});
