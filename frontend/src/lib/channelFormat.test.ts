import { describe, expect, it } from "vitest";
import {
  analyticsNotYetReported,
  hasMetrics,
  learningExamples,
  learningVideoMeasure,
  needsReconnect,
  periodComparison,
  recentUploadsSeries,
  signInRefusedAt,
  sortVideos,
  youtubeChannelUrl,
  youtubeWatchUrl,
} from "./channelFormat";
import type { ChannelVideo } from "@/api/systemTypes";

const videos: ChannelVideo[] = [
  { video_id: "aaaaaaaaaaa", title: "Oldest", published_at: "2026-09-01T00:00:00Z", views: 500, likes: 10, comments: 0 },
  { video_id: "bbbbbbbbbbb", title: "Newest", published_at: "2026-09-20T00:00:00Z", views: 100, likes: 30, comments: 20 },
  { video_id: "ccccccccccc", title: "Middle", published_at: "2026-09-10T00:00:00Z", views: 900, likes: 9, comments: 0 },
];

describe("periodComparison", () => {
  it("compares every metric the two windows share", () => {
    const rows = periodComparison(
      { views: 1200, averageViewDuration: 17 },
      { views: 1000, averageViewDuration: 20 },
    );
    const views = rows.find((row) => row.key === "views");
    const duration = rows.find((row) => row.key === "averageViewDuration");

    expect(views?.change).toBeCloseTo(20);
    expect(duration?.change).toBeCloseTo(-15);
  });

  it("keeps a missing metric null rather than zero", () => {
    const likes = periodComparison({ views: 10 }, { views: 5 }).find((row) => row.key === "likes");
    expect(likes).toMatchObject({ current: null, previous: null, change: null });
  });

  it("does not compare against an empty earlier window", () => {
    const views = periodComparison({ views: 10 }, {}).find((row) => row.key === "views");
    expect(views?.current).toBe(10);
    expect(views?.change).toBeNull();
  });
});

describe("hasMetrics", () => {
  it("recognises an Analytics query that returned nothing", () => {
    expect(hasMetrics({})).toBe(false);
    expect(hasMetrics(undefined)).toBe(false);
    expect(hasMetrics({ views: 0 })).toBe(true);
  });
});

describe("sortVideos", () => {
  it("orders by publish date, views, or engagement", () => {
    expect(sortVideos(videos, "newest").map((video) => video.title)).toEqual(["Newest", "Middle", "Oldest"]);
    expect(sortVideos(videos, "views").map((video) => video.title)).toEqual(["Middle", "Oldest", "Newest"]);
    expect(sortVideos(videos, "engagement")[0]?.title).toBe("Newest");
  });

  it("puts uploads with unknown engagement after a measured zero", () => {
    const rows: ChannelVideo[] = [
      { video_id: "hidden00001", title: "Hidden counts", views: 500, likes: null, comments: null },
      { video_id: "zero0000001", title: "No reactions", views: 500, likes: 0, comments: 0 },
      { video_id: "liked000001", title: "Liked", views: 500, likes: 50, comments: 5 },
    ];
    expect(sortVideos(rows, "engagement").map((video) => video.title)).toEqual(["Liked", "No reactions", "Hidden counts"]);
  });

  it("does not reorder the caller's array", () => {
    const copy = [...videos];
    sortVideos(videos, "views");
    expect(videos).toEqual(copy);
  });
});

describe("recentUploadsSeries", () => {
  it("returns the latest uploads oldest first", () => {
    expect(recentUploadsSeries(videos, 2).map((video) => video.title)).toEqual(["Middle", "Newest"]);
  });
});

describe("YouTube links", () => {
  it("builds links only from plausible ids", () => {
    expect(youtubeWatchUrl("dQw4w9WgXcQ")).toBe("https://www.youtube.com/watch?v=dQw4w9WgXcQ");
    expect(youtubeWatchUrl("bad id!")).toBeNull();
    expect(youtubeChannelUrl("UCfixturechannel0000001")).toBe(
      "https://www.youtube.com/channel/UCfixturechannel0000001",
    );
    expect(youtubeChannelUrl("javascript:alert(1)")).toBeNull();
  });
});

describe("needsReconnect", () => {
  it("is true only for a saved channel whose sign-in Google refused", () => {
    expect(needsReconnect({ connected: true, reconnect_required: true })).toBe(true);
    // A stored token alone is not a working connection, nor a broken one.
    expect(needsReconnect({ connected: true, reconnect_required: false })).toBe(false);
    expect(needsReconnect({ connected: true })).toBe(false);
    expect(needsReconnect({ connected: false, reconnect_required: true })).toBe(false);
    expect(needsReconnect(undefined)).toBe(false);
    expect(needsReconnect(null)).toBe(false);
  });

  it("gives the refusal time only while a reconnect is needed and the time is readable", () => {
    const refused = { connected: true, reconnect_required: true, auth_failed_at: "2026-12-14T07:00:00+00:00" };
    expect(signInRefusedAt(refused)).toBe("2026-12-14T07:00:00+00:00");
    expect(signInRefusedAt({ ...refused, auth_failed_at: "not a date" })).toBeNull();
    expect(signInRefusedAt({ ...refused, auth_failed_at: null })).toBeNull();
    expect(signInRefusedAt({ ...refused, reconnect_required: false })).toBeNull();
  });
});

describe("analyticsNotYetReported", () => {
  const period = { start: "2026-11-24", end: "2026-12-21" };

  it("is true when every upload is newer than the days Analytics has reported", () => {
    expect(
      analyticsNotYetReported(period, [{ published_at: "2026-12-23T04:00:00Z" }, { published_at: "2026-12-24T09:30:00Z" }]),
    ).toBe(true);
  });

  it("is false as soon as one upload could be inside the reported days", () => {
    expect(
      analyticsNotYetReported(period, [{ published_at: "2026-12-23T04:00:00Z" }, { published_at: "2026-12-20T09:30:00Z" }]),
    ).toBe(false);
    // The day after the period's end can still be the period's last day in YouTube's time zone.
    expect(analyticsNotYetReported(period, [{ published_at: "2026-12-22T03:00:00Z" }])).toBe(false);
  });

  it("is false whenever the data cannot tell", () => {
    expect(analyticsNotYetReported(period, [])).toBe(false);
    expect(analyticsNotYetReported(undefined, [{ published_at: "2026-12-24T09:30:00Z" }])).toBe(false);
    expect(analyticsNotYetReported({ end: "soon" }, [{ published_at: "2026-12-24T09:30:00Z" }])).toBe(false);
    expect(analyticsNotYetReported(period, [{ published_at: "2026-12-24T09:30:00Z" }, {}])).toBe(false);
  });
});

describe("learning examples (feedback/channel_learning.learning_summary)", () => {
  const short = {
    video_id: "a1",
    title: "A Short",
    views: 1200,
    views_per_day: 1107.7,
    views_per_covered_day: 1107.7,
    comparison_measure: "window_total_views",
    comparison_value: 1200,
    snapshot_window: "24h",
  };
  const cohort = {
    comparison_measure: "window_total_views",
    comparison_measure_label: "total views in the completed window",
    pattern_found: false,
    best_videos: [],
    recent_videos: [short],
    examples_label: "recent videos, no reliable pattern",
  };

  it("prints a Short's figure on the measure it was ranked on, not views per day", () => {
    expect(learningVideoMeasure(short, cohort)).toBe("1,200 total views in the completed window");
    // Without the cohort's label, the video's own measure is put into words.
    expect(learningVideoMeasure(short)).toBe("1,200 views in the completed window");
    expect(learningVideoMeasure(short, cohort)).not.toMatch(/per day|\/day/);
  });

  it("prints a long video per covered day, also inside a mixed cohort", () => {
    const long = { ...short, comparison_measure: "views_per_covered_day", comparison_value: 812.4 };
    const mixed = { ...cohort, comparison_measure: "mixed_formats", comparison_measure_label: "each format's own measure" };
    expect(learningVideoMeasure(long, mixed)).toBe("812 views per covered day");
    expect(learningVideoMeasure(short, mixed)).toBe("1,200 views in the completed window");
    // A measure this build does not know is not given another measure's name.
    expect(learningVideoMeasure({ ...short, comparison_measure: "something_new", comparison_value: 5 }, mixed)).toBe(
      "5 on its own comparison measure",
    );
    expect(learningVideoMeasure({ ...short, comparison_measure: undefined, comparison_value: 300 }, cohort)).toBe(
      "300 total views in the completed window",
    );
  });

  it("says a video was not compared instead of showing a figure it was not ranked on", () => {
    expect(learningVideoMeasure({ ...short, comparison_value: null }, cohort)).toBe(
      "1,200 views · not compared (window coverage unknown)",
    );
    expect(learningVideoMeasure({ comparison_measure: "window_total_views", comparison_value: null, views: null }, cohort)).toBe(
      "Views unavailable · not compared (window coverage unknown)",
    );
  });

  it("falls back to views per covered day on a payload from before the comparison fields", () => {
    expect(learningVideoMeasure({ views: 900, views_per_day: 450.4 })).toBe("450 views per covered day");
    expect(learningVideoMeasure({ views: 900 })).toBe("900 views");
    expect(learningVideoMeasure({})).toBe("Views unavailable");
  });

  it("shows recent videos under the backend's own label", () => {
    expect(learningExamples(cohort)).toEqual([
      {
        kind: "recent",
        heading: "Recent linked videos",
        label: "recent videos, no reliable pattern",
        note: "Listed newest first, not by result: this is not a ranking.",
        videos: [short],
      },
    ]);
    // The label is still said when a backend leaves it out.
    expect(learningExamples({ ...cohort, examples_label: undefined })[0]?.label).toBe("recent videos, no reliable pattern");
    // A pattern about a shared attribute changes the label, never what the videos are.
    const withPattern = {
      ...cohort,
      pattern_found: true,
      examples_label: "recent videos, examples only: the pattern found is about a shared attribute, not these videos",
    };
    expect(learningExamples(withPattern)).toMatchObject([{ kind: "recent", label: withPattern.examples_label }]);
  });

  it("shows the top of the compared list as plain facts, under the backend's label", () => {
    const label = "top videos by views (no claim that anything they share caused it)";
    const groups = learningExamples({ ...cohort, top_videos: [short], top_videos_label: label });
    expect(groups.map((group) => group.kind)).toEqual(["recent", "top"]);
    expect(groups[1]).toMatchObject({ heading: "Top of the compared videos", label, videos: [short] });
  });

  it("an older sync's best_videos are listed neutrally: the retired test's claim is not repeated", () => {
    const old = {
      ...cohort,
      recent_videos: [],
      pattern_found: true,
      best_videos: [short],
      examples_label: "leading videos: their lead passed the chance test",
    };
    const [group] = learningExamples(old);
    expect(group).toMatchObject({ kind: "top", heading: "Top of the compared videos", videos: [short] });
    expect(JSON.stringify(learningExamples(old))).not.toMatch(/leading|passed the chance test|winning|best perform|formula/i);
    // Sent beside "no pattern", they were never meant to be shown.
    expect(learningExamples({ ...old, pattern_found: false })).toEqual([]);
    // No pattern_found at all (older still): listed, with the neutral label.
    expect(learningExamples({ best_videos: [short] })[0]?.label).toMatch(/no claim that anything they share caused it/);
  });

  it("no wording of this page's own calls any list a winner", () => {
    const groups = learningExamples({ ...cohort, top_videos: [short] });
    const own = groups.map((group) => `${group.heading} ${group.note} ${group.label}`).join(" ");
    expect(own).not.toMatch(/winning|winner|best.perform|formula|what worked|leading/i);
  });

  it("shows nothing when there are no examples", () => {
    expect(learningExamples({ best_videos: [], recent_videos: [], top_videos: [] })).toEqual([]);
    expect(learningExamples(undefined)).toEqual([]);
  });
});
