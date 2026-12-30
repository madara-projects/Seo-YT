import { describe, expect, it } from "vitest";
import { ApiError } from "@/api/client";
import {
  ANALYTICS_READING_ORDER,
  VIDEO_CHECK_ERRORS,
  ageLabel,
  captionsLabel,
  cleanStrings,
  findingSource,
  groupFindings,
  hashtagLabel,
  isQuotaExhausted,
  quotaResetText,
  retryAfterSeconds,
  languageLabel,
  studioAnalyticsUrl,
  textOrUnavailable,
  videoCheckCanRetry,
  videoCheckErrorMessage,
  yesNoLabel,
  youtubeTagLength,
} from "./videoCheckFormat";

describe("ageLabel", () => {
  it("says under an hour for anything below one hour, including zero", () => {
    expect(ageLabel(0)).toBe("under an hour old");
    expect(ageLabel(0.99)).toBe("under an hour old");
  });

  it("counts whole hours below 48, rounded down", () => {
    expect(ageLabel(1)).toBe("1 hour old");
    expect(ageLabel(3.9)).toBe("3 hours old");
    expect(ageLabel(47.99)).toBe("47 hours old");
  });

  it("counts whole days from 48 hours, rounded down", () => {
    expect(ageLabel(48)).toBe("2 days old");
    expect(ageLabel(71.9)).toBe("2 days old");
    expect(ageLabel(72)).toBe("3 days old");
    expect(ageLabel(24 * 400)).toBe("400 days old");
  });

  it("never invents an age", () => {
    for (const missing of [undefined, null, "", "soon", Number.NaN, Number.POSITIVE_INFINITY, -2, true, {}]) {
      expect(ageLabel(missing)).toBe("Age unavailable");
    }
  });
});

describe("youtubeTagLength", () => {
  it("is zero for no tags", () => {
    expect(youtubeTagLength([])).toBe(0);
  });

  it("adds one for each separator between tags", () => {
    expect(youtubeTagLength(["yt"])).toBe(2);
    expect(youtubeTagLength(["yt", "shorts"])).toBe(9);
  });

  it("adds two for each tag that contains a space", () => {
    expect(youtubeTagLength(["new york", "yt"])).toBe(13);
    expect(youtubeTagLength(["new york", "los angeles"])).toBe(8 + 2 + 1 + 11 + 2);
  });

  it("counts characters, not UTF-16 units, and ignores anything that is not a string", () => {
    expect(youtubeTagLength(["காதல்"])).toBe(5);
    expect(youtubeTagLength(["😀"])).toBe(1);
    expect(youtubeTagLength(["yt", null, 7, "shorts"] as unknown as string[])).toBe(9);
    expect(youtubeTagLength(null as unknown as string[])).toBe(0);
  });
});

describe("groupFindings", () => {
  const finding = (id: string, severity?: string | null) => ({ id, severity, title: `Title ${id}`, detail: "Detail." });

  it("orders groups as the server does (problem, improve, info, ok) whatever order the findings arrive in", () => {
    const groups = groupFindings([finding("a", "info"), finding("b", "ok"), finding("c", "improve"), finding("d", "problem")]);
    expect(groups.map((group) => group.key)).toEqual(["problem", "improve", "info", "ok"]);
    expect(groups.map((group) => group.severity)).toEqual(["problem", "improve", "info", "ok"]);
    expect(groups.map((group) => group.heading)).toEqual([
      "Problems (break a YouTube rule or limit)",
      "Worth improving (YouTube's own guidance)",
      "Good to know",
      "Fine as it is",
    ]);
    expect(groups.map((group) => group.tone)).toEqual(["bad", "warn", "info", "ok"]);
  });

  it("puts the findings that frame the rest first, by the server's own IDs", () => {
    // The IDs of `_timing_findings`, `_comparison_finding` and `_channel_findings` (analysis/public_video_check.py).
    const context = ["too_early", "age_unknown", "views_are_starts", "views_vs_channel", "channel_unavailable", "channel_new_or_small", "channel_profile_incomplete"];
    const groups = groupFindings([
      finding("title_too_long", "problem"),
      ...context.map((id) => finding(id, "info")),
      finding("category", "info"),
      finding("title_ok", "ok"),
    ]);
    expect(groups.map((group) => [group.key, group.heading])).toEqual([
      ["context", "First, the context"],
      ["problem", "Problems (break a YouTube rule or limit)"],
      ["info", "Good to know"],
      ["ok", "Fine as it is"],
    ]);
    expect(groups[0]?.findings.map((item) => item.id)).toEqual(context);
    expect(groups[0]?.tone).toBe("info");
    // Context is information only: the same ID sent as a problem is a problem.
    expect(groupFindings([finding("views_vs_channel", "problem")]).map((group) => group.key)).toEqual(["problem"]);
  });

  it("groups by the server's own `group` when it is sent, whatever the ID", () => {
    // As analyze_public_video sends them: context first, each finding tagged "context" or "check".
    const sent = (id: string, severity: string, group: string | null | undefined) => ({ ...finding(id, severity), group });
    const groups = groupFindings([
      sent("views_are_starts", "info", "context"),
      // A context finding this page has no ID for is still context.
      sent("channel_upload_gap", "info", "context"),
      sent("title_too_long", "problem", "check"),
      sent("tags_few", "improve", "check"),
      // An ID from the old context list, sent as a check, is a check.
      sent("channel_profile_incomplete", "info", "check"),
      sent("title_ok", "ok", "check"),
    ]);
    expect(groups.map((group) => [group.key, group.findings.map((item) => item.id)])).toEqual([
      ["context", ["views_are_starts", "channel_upload_gap"]],
      ["problem", ["title_too_long"]],
      ["improve", ["tags_few"]],
      ["info", ["channel_profile_incomplete"]],
      ["ok", ["title_ok"]],
    ]);
    // Case and spaces are forgiven; the value still decides.
    expect(groupFindings([sent("anything", "info", " Context ")]).map((group) => group.key)).toEqual(["context"]);
    // A rule break is never read as background, even if it were tagged context.
    expect(groupFindings([sent("too_early", "problem", "context"), sent("age_unknown", "improve", "context")]).map((group) => group.key)).toEqual([
      "problem",
      "improve",
    ]);
  });

  it("falls back to the ID list only for a finding without a usable group (an older cached report)", () => {
    const sent = (id: string, group: unknown) => ({ ...finding(id, "info"), group }) as ReturnType<typeof finding>;
    for (const missing of [undefined, null, "", "  ", "other", 7]) {
      expect(groupFindings([sent("views_vs_channel", missing), sent("category", missing)]).map((group) => [group.key, group.findings.map((item) => item.id)])).toEqual([
        ["context", ["views_vs_channel"]],
        ["info", ["category"]],
      ]);
    }
  });

  it("leaves out a severity with no findings and keeps the server's order inside a group", () => {
    const groups = groupFindings([finding("a", "ok"), finding("b", "problem"), finding("c", "ok")]);
    expect(groups.map((group) => group.severity)).toEqual(["problem", "ok"]);
    expect(groups[1]?.findings.map((item) => item.id)).toEqual(["a", "c"]);
  });

  it("puts unknown or missing severities under Good to know, never under Fine as it is", () => {
    const groups = groupFindings([finding("a", "critical"), finding("b", null), finding("c"), finding("d", " Problem ")]);
    expect(groups.map((group) => group.severity)).toEqual(["problem", "info"]);
    expect(groups[1]?.findings.map((item) => item.id)).toEqual(["a", "b", "c"]);
    expect(groups.some((group) => group.key === "ok")).toBe(false);
  });

  it("returns nothing for no findings, a non-list, or findings with no text", () => {
    expect(groupFindings([])).toEqual([]);
    expect(groupFindings(null)).toEqual([]);
    expect(groupFindings(undefined)).toEqual([]);
    expect(groupFindings("problem")).toEqual([]);
    expect(groupFindings([null, "text", 3, {}, { severity: "problem", title: " ", detail: null }])).toEqual([]);
  });
});

describe("videoCheckErrorMessage", () => {
  it("explains a rejected link (422) and offers no retry", () => {
    const error = new ApiError("Unprocessable", "req-1", 422, "validation_error");
    expect(videoCheckErrorMessage(error)).toBe(
      "That is not a YouTube video link or ID. Paste a link such as https://youtube.com/shorts/… or the 11-character video ID.",
    );
    expect(videoCheckCanRetry(error)).toBe(false);
  });

  it("explains a video YouTube does not have (404)", () => {
    const error = new ApiError("Video not found.", "req-2", 404, "not_found");
    expect(videoCheckErrorMessage(error)).toBe(
      "YouTube has no public video for that link. It may be private, deleted or mistyped.",
    );
    expect(videoCheckCanRetry(error)).toBe(true);
  });

  const quota =
    "Today's YouTube API quota is used up, so the video could not be read. Try again after the quota resets (midnight Pacific Time).";
  const rateLimit =
    "Too many requests were sent to this app in a short time, so this one was not run. Wait a moment, then try again. This is the app's own request limit, not YouTube's daily quota.";

  it("429 quota_exhausted: the day's YouTube quota is spent, and trying again cannot help", () => {
    // The route's own answer (video_check_routes.YouTubeQuotaExhausted): 429, code "quota_exhausted".
    const error = new ApiError("The day's YouTube Data API quota is used up.", "req-3", 429, "quota_exhausted");
    expect(videoCheckErrorMessage(error)).toBe(quota);
    expect(VIDEO_CHECK_ERRORS.quota).toBe(quota);
    expect(isQuotaExhausted(error)).toBe(true);
    expect(videoCheckCanRetry(error)).toBe(false);
  });

  it("only the exact code quota_exhausted is a spent quota", () => {
    // A code that merely mentions a quota is not one: its own message is shown, with a retry.
    for (const code of ["youtube_QUOTA_exceeded", "quota", "QUOTA_EXHAUSTED", "quota_exhausted ", "gemini_quota_exhausted"]) {
      const other = new ApiError("Upstream failed", "req-4", 503, code);
      expect(isQuotaExhausted(other)).toBe(false);
      expect(videoCheckErrorMessage(other)).toBe("Upstream failed");
      expect(videoCheckCanRetry(other)).toBe(true);
    }
    // On a 429 such a code reads as the app's request limit, never as the day's quota.
    expect(videoCheckErrorMessage(new ApiError("Slow down", "req-4", 429, "youtube_quota_exceeded"))).toBe(rateLimit);
    // The code decides, not the status.
    expect(isQuotaExhausted(new ApiError("Quota used up.", "", 503, "quota_exhausted"))).toBe(true);
    expect(isQuotaExhausted(new Error("quota_exhausted"))).toBe(false);
  });

  it("429 quota_exhausted with details.resets_at: says when, in the reader's own time zone", () => {
    const error = new ApiError("Quota used up.", "req-3", 429, "quota_exhausted", { resets_at: "2026-12-25T08:00:00+00:00" });
    const local = new Intl.DateTimeFormat(undefined, { weekday: "short", hour: "numeric", minute: "2-digit", timeZoneName: "short" }).format(
      new Date("2026-12-25T08:00:00+00:00"),
    );
    expect(quotaResetText(error)).toBe(local);
    expect(videoCheckErrorMessage(error)).toBe(
      `Today's YouTube API quota is used up, so the video could not be read. It resets at midnight Pacific Time (${local} for you).`,
    );
    // A reset time that cannot be read is left out rather than guessed.
    for (const details of [{ resets_at: "soon" }, { resets_at: 5 }, {}, null, "text"]) {
      expect(videoCheckErrorMessage(new ApiError("Quota used up.", "", 429, "quota_exhausted", details))).toBe(quota);
    }
  });

  it("a plain 429 is this app's own request limit, not the quota", () => {
    // app.py's limiter: 429, code "rate_limit_exceeded", "Too many requests. Please retry shortly."
    const limited = new ApiError("Too many requests. Please retry shortly.", "req-5", 429, "rate_limit_exceeded");
    expect(videoCheckErrorMessage(limited)).toBe(rateLimit);
    expect(VIDEO_CHECK_ERRORS.rateLimit).toBe(rateLimit);
    expect(isQuotaExhausted(limited)).toBe(false);
    expect(videoCheckCanRetry(limited)).toBe(true);
    // No code at all is still not the quota.
    expect(videoCheckErrorMessage(new ApiError("Too many requests", "req-6", 429, ""))).toBe(rateLimit);
    expect(rateLimit).not.toMatch(/used up|midnight/i);
  });

  it("a rate limit with details.retry_after_seconds says how long to wait", () => {
    // app.py's limiter: details {"retry_after_seconds": <int>} beside the Retry-After header.
    const limited = (details: unknown) => new ApiError("Too many requests. Please retry shortly.", "req-5", 429, "rate_limit_exceeded", details);
    expect(retryAfterSeconds(limited({ retry_after_seconds: 42 }))).toBe(42);
    expect(videoCheckErrorMessage(limited({ retry_after_seconds: 42 }))).toBe(
      "Too many requests were sent to this app in a short time, so this one was not run. Try again in 42 seconds. This is the app's own request limit, not YouTube's daily quota.",
    );
    expect(videoCheckErrorMessage(limited({ retry_after_seconds: 1 }))).toContain("Try again in 1 second.");
    // A part of a second is rounded up, so the wait is never understated.
    expect(videoCheckErrorMessage(limited({ retry_after_seconds: 2.2 }))).toContain("Try again in 3 seconds.");
    expect(videoCheckCanRetry(limited({ retry_after_seconds: 42 }))).toBe(true);
    // A wait that was not sent, or cannot be read, is not invented.
    for (const details of [undefined, null, {}, "42", { retry_after_seconds: "42" }, { retry_after_seconds: 0 }, { retry_after_seconds: -5 }, { retry_after_seconds: Number.NaN }, { retry_after_seconds: 1e9 }]) {
      expect(retryAfterSeconds(limited(details))).toBeNull();
      expect(videoCheckErrorMessage(limited(details))).toBe(rateLimit);
    }
    // A spent quota never borrows the request limit's wait.
    expect(videoCheckErrorMessage(new ApiError("Quota used up.", "", 429, "quota_exhausted", { retry_after_seconds: 30 }))).toBe(quota);
  });

  it("does not guess a spent quota from a message that merely mentions one", () => {
    // 502/503 youtube_unavailable carries the client's own sentence, which is shown as it is.
    expect(videoCheckErrorMessage(new ApiError("API key 1 hit rateLimitExceeded; the quota was not the cause.", "req-7", 502, "youtube_unavailable"))).toBe(
      "API key 1 hit rateLimitExceeded; the quota was not the cause.",
    );
    expect(
      videoCheckErrorMessage(new ApiError("No YouTube Data API key is configured, so a public video cannot be looked up.", "req-8", 503, "youtube_unavailable")),
    ).toBe("No YouTube Data API key is configured, so a public video cannot be looked up.");
    expect(videoCheckCanRetry(new ApiError("YouTube could not be reached. Try again shortly.", "", 502, "youtube_unavailable"))).toBe(true);
  });

  it("lets 422 and 404 win over a message that happens to mention quota", () => {
    expect(videoCheckErrorMessage(new ApiError("quota", "", 422, "quota"))).toBe(VIDEO_CHECK_ERRORS.notAVideo);
    expect(videoCheckErrorMessage(new ApiError("quota", "", 404, "quota"))).toBe(VIDEO_CHECK_ERRORS.notFound);
  });

  it("otherwise passes on the server's message, with a fallback when there is none", () => {
    expect(videoCheckErrorMessage(new ApiError("YouTube did not answer in time.", "req-6", 504, "timeout"))).toBe(
      "YouTube did not answer in time.",
    );
    expect(videoCheckErrorMessage(new Error("Boom"))).toBe("Boom");
    expect(videoCheckErrorMessage("nope")).toBe("The video could not be checked.");
    expect(videoCheckErrorMessage(undefined)).toBe("The video could not be checked.");
    expect(videoCheckCanRetry(new Error("Boom"))).toBe(true);
  });
});

describe("small labels", () => {
  it("renders captions as yes, no, the server's wording, or unavailable", () => {
    expect(captionsLabel(true)).toBe("Yes");
    expect(captionsLabel(false)).toBe("No");
    expect(captionsLabel("Auto-generated only")).toBe("Auto-generated only");
    expect(captionsLabel("  ")).toBe("Unavailable");
    expect(captionsLabel(null)).toBe("Unavailable");
    expect(captionsLabel(undefined)).toBe("Unavailable");
  });

  it("never turns a missing boolean into No", () => {
    expect(yesNoLabel(true)).toBe("Yes");
    expect(yesNoLabel(false)).toBe("No");
    expect(yesNoLabel(null)).toBe("Unavailable");
    expect(yesNoLabel(undefined)).toBe("Unavailable");
    expect(yesNoLabel("true")).toBe("Unavailable");
  });

  it("shows text as sent, or unavailable", () => {
    expect(textOrUnavailable(" People & Blogs ")).toBe("People & Blogs");
    expect(textOrUnavailable(22)).toBe("22");
    expect(textOrUnavailable("")).toBe("Unavailable");
    expect(textOrUnavailable(null)).toBe("Unavailable");
    expect(textOrUnavailable({}, "")).toBe("");
    expect(textOrUnavailable(Number.NaN)).toBe("Unavailable");
  });

  it("names a language code and keeps other text as sent", () => {
    expect(languageLabel("en")).toBe("English (en)");
    expect(languageLabel("ta")).toBe("Tamil (ta)");
    expect(languageLabel("Not set")).toBe("Not set");
    expect(languageLabel("")).toBe("Unavailable");
    expect(languageLabel(null)).toBe("Unavailable");
    expect(languageLabel(undefined)).toBe("Unavailable");
  });

  it("writes hashtags with one #", () => {
    expect(hashtagLabel("quotes")).toBe("#quotes");
    expect(hashtagLabel("#quotes")).toBe("#quotes");
  });

  it("keeps only real strings from a list", () => {
    expect(cleanStrings(["a", " b ", "", null, 3, undefined])).toEqual(["a", "b"]);
    expect(cleanStrings(null)).toEqual([]);
    expect(cleanStrings("a")).toEqual([]);
  });
});

describe("findingSource", () => {
  it("links only http and https addresses", () => {
    expect(findingSource("https://support.google.com/youtube/answer/146402")).toEqual({
      kind: "link",
      href: "https://support.google.com/youtube/answer/146402",
    });
    expect(findingSource(" http://example.com/a ")).toEqual({ kind: "link", href: "http://example.com/a" });
  });

  it("shows other text as text and never links it", () => {
    expect(findingSource("YouTube Help: tags")).toEqual({ kind: "text", text: "YouTube Help: tags" });
    expect(findingSource("javascript:alert(1)")).toEqual({ kind: "text", text: "javascript:alert(1)" });
    expect(findingSource("//support.google.com/x")).toEqual({ kind: "text", text: "//support.google.com/x" });
  });

  it("is nothing when empty or missing", () => {
    expect(findingSource("")).toBeNull();
    expect(findingSource("   ")).toBeNull();
    expect(findingSource(null)).toBeNull();
    expect(findingSource(undefined)).toBeNull();
    expect(findingSource(42)).toBeNull();
  });
});

describe("studioAnalyticsUrl", () => {
  it("builds the Studio address for a video ID only", () => {
    expect(studioAnalyticsUrl("abcDEF_-123")).toBe("https://studio.youtube.com/video/abcDEF_-123/analytics");
    expect(studioAnalyticsUrl("abc")).toBeNull();
    expect(studioAnalyticsUrl("abcDEF12345/../x")).toBeNull();
    expect(studioAnalyticsUrl("")).toBeNull();
    expect(studioAnalyticsUrl(null)).toBeNull();
    expect(studioAnalyticsUrl(12345678901)).toBeNull();
  });
});

describe("ANALYTICS_READING_ORDER", () => {
  it("starts with distribution and ends with traffic sources", () => {
    expect(ANALYTICS_READING_ORDER.map((step) => step.metric)).toEqual([
      "Shown in feed",
      "Stayed to watch (how many chose to view)",
      "Average percentage viewed",
      "Likes and subscribers per engaged view",
      "Traffic sources",
    ]);
  });
});
