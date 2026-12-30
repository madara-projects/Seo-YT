import { describe, expect, it } from "vitest";
import {
  averageWordingScore,
  heuristicRankingNote,
  lastSyncCaption,
  linkedWatchCaption,
  opportunityText,
  riskTone,
  roundOpportunity,
  roundTitleScore,
  runsScopeNote,
  savedAnalysesCaption,
  titleScoreText,
  watchTimeSource,
} from "./dashboardFormat";
import {
  historyDate,
  matchesQuery,
  resultSummary,
  runTitle,
  savedCountLabel,
  shortDate,
  withReadableDates,
} from "./historyFormat";
import type { HistoryRun } from "@/api/historyTypes";

describe("score rounding", () => {
  it("rounds opportunity to a whole number and title score to one decimal", () => {
    expect(roundOpportunity(38.6)).toBe(39);
    expect(roundTitleScore(7.54)).toBe(7.5);
  });

  it("returns null rather than zero for absent scores", () => {
    expect(roundOpportunity(null)).toBeNull();
    expect(roundTitleScore(undefined)).toBeNull();
    expect(roundOpportunity("7")).toBeNull();
  });

  it("prints the scale only beside a real score", () => {
    expect(opportunityText(48.34)).toBe("48 / 100");
    expect(titleScoreText(7.54)).toBe("7.5 / 10");
    // An UNMEASURED opportunity is null, never "0 / 100" or "Unavailable / 100".
    expect(opportunityText(null)).toBe("Unavailable");
    expect(titleScoreText(undefined)).toBe("Unavailable");
  });
});

describe("riskTone", () => {
  it("maps risk levels to reserved status tones", () => {
    expect(riskTone("HIGH")).toBe("bad");
    expect(riskTone("medium")).toBe("warn");
    expect(riskTone("Low")).toBe("info");
    expect(riskTone("anything else")).toBe("neutral");
  });
});

describe("savedAnalysesCaption", () => {
  it("agrees in number", () => {
    expect(savedAnalysesCaption(1)).toBe("Calculated from your 1 saved analysis.");
    expect(savedAnalysesCaption(3)).toBe("Calculated from your 3 saved analyses.");
  });

  it("does not claim a count it does not have", () => {
    expect(savedAnalysesCaption(undefined)).toBe("No saved analyses yet.");
  });
});

describe("historyDate", () => {
  it("renders an IST-suffixed timestamp", () => {
    const formatted = historyDate("2026-09-22T17:53:19.965599+00:00");
    expect(formatted).toContain("IST");
    expect(formatted).toContain("2026");
  });

  it("says Unavailable for missing or unparseable values", () => {
    expect(historyDate(null)).toBe("Unavailable");
    expect(historyDate("")).toBe("Unavailable");
    expect(historyDate("not a date")).toBe("Unavailable");
    expect(shortDate(undefined)).toBe("Unavailable");
  });
});

describe("history search", () => {
  const run: HistoryRun = {
    id: 1,
    title: "Three Morning Habits",
    query: "waking at the same time daily",
    content_angle: "Story",
  };

  it("matches case-insensitively across title, query and angle", () => {
    expect(matchesQuery(run, "morning")).toBe(true);
    expect(matchesQuery(run, "WAKING")).toBe(true);
    expect(matchesQuery(run, "story")).toBe(true);
  });

  it("returns everything for an empty or whitespace query", () => {
    expect(matchesQuery(run, "")).toBe(true);
    expect(matchesQuery(run, "   ")).toBe(true);
  });

  it("excludes non-matches", () => {
    expect(matchesQuery(run, "zzz")).toBe(false);
  });

  it("tolerates a run with no title or query", () => {
    expect(matchesQuery({ id: 2 }, "anything")).toBe(false);
    expect(runTitle({ id: 2 })).toBe("Untitled package");
  });
});

describe("history labels", () => {
  it("agrees in number for the saved count", () => {
    expect(savedCountLabel(1)).toBe("1 saved package");
    expect(savedCountLabel(4)).toBe("4 saved packages");
  });

  it("summarises filtered vs total results", () => {
    expect(resultSummary(10, 3, "focus")).toBe("3 of 10 packages match “focus”");
    expect(resultSummary(10, 10, "")).toBe("10 packages available");
    expect(resultSummary(1, 1, "")).toBe("1 package available");
  });
});

describe("withReadableDates", () => {
  it("shows timestamps inside backend prose as dates", () => {
    const stamp = "2026-09-19T14:03:11Z";
    expect(withReadableDates(`Most recent observed publication: ${stamp}. Not search volume.`)).toBe(
      `Most recent observed publication: ${shortDate(stamp)}. Not search volume.`,
    );
    expect(withReadableDates("Captured 2026-09-21T10:00:00.123456+00:00 and 2026-09-01T08:00:00+05:30")).toBe(
      `Captured ${shortDate("2026-09-21T10:00:00.123456+00:00")} and ${shortDate("2026-09-01T08:00:00+05:30")}`,
    );
  });

  it("leaves other text alone", () => {
    expect(withReadableDates("Observed 6 results across 4 queries.")).toBe("Observed 6 results across 4 queries.");
  });
});

describe("watchTimeSource", () => {
  it("prefers the 28-day channel total, even when it is a measured zero", () => {
    expect(
      watchTimeSource({ latest_sync: { current_28_days: { estimatedMinutesWatched: 0 } } }),
    ).toBe("channel");
  });

  it("labels the linked-video fallback as its own measure", () => {
    expect(watchTimeSource({ estimated_watch_minutes: 132, linked_videos_count: 19 })).toBe("linked");
  });

  it("does not present the fallback's zero as a measurement", () => {
    expect(watchTimeSource({ estimated_watch_minutes: 0, linked_videos_count: 19 })).toBe("none");
    expect(watchTimeSource({ estimated_watch_minutes: 40, linked_videos_count: 0 })).toBe("none");
    expect(watchTimeSource({ estimated_watch_minutes: null, linked_videos_count: 19 })).toBe("none");
    expect(watchTimeSource({})).toBe("none");
  });

  it("counts the videos that contribute, not every link", () => {
    expect(
      watchTimeSource({ estimated_watch_minutes: 132, linked_videos_count: 19, linked_videos_with_watch_time: 4 }),
    ).toBe("linked");
    expect(
      linkedWatchCaption({ estimated_watch_minutes: 132, linked_videos_count: 19, linked_videos_with_watch_time: 4 }),
    ).toBe("Across 4 of your 19 linked videos, at each video's highest snapshot — not a 28-day channel total.");
  });
});

describe("lastSyncCaption", () => {
  it("dates a figure from a sync that can no longer be refreshed and says it is not current", () => {
    const caption = lastSyncCaption("28-day channel views", "2026-11-07T04:30:00Z");
    expect(caption).toBe(
      `28-day channel views from the last sync on ${shortDate("2026-11-07T04:30:00Z")}. Not current: reconnect the channel to update it.`,
    );
    expect(caption).not.toMatch(/ago/);
    expect(lastSyncCaption("Total estimated watch time", null)).toBe(
      "Total estimated watch time from the last sync. Not current: reconnect the channel to update it.",
    );
  });
});

describe("what a ranking by the wording heuristic says about itself", () => {
  // As `HistoryStore.learning_summary` and `learning_engine._winning_patterns` send it.
  const note =
    "Angles and titles are ranked by this tool's title-wording score, which is computed from wording only, never from views. It is not a record of what performed on your channel.";

  it("uses the backend's own sentence: ranking_note, else label, else note", () => {
    expect(heuristicRankingNote({ basis: "wording_heuristic_ranking", performance_evidence: false, ranking_note: note })).toBe(note);
    expect(
      heuristicRankingNote({
        basis: "wording_heuristic_ranking",
        performance_evidence: false,
        label: "Wording-heuristic ranking: computed from title wording only, never from views.",
      }),
    ).toBe("Wording-heuristic ranking: computed from title wording only, never from views.");
    expect(heuristicRankingNote({ note: " The title-wording score is this tool's own heuristic. " })).toBe(
      "The title-wording score is this tool's own heuristic.",
    );
  });

  it("says nothing when there is none, and never repeats text from a record that claims performance evidence", () => {
    expect(heuristicRankingNote({})).toBe("");
    expect(heuristicRankingNote(undefined)).toBe("");
    expect(heuristicRankingNote({ ranking_note: "   ", label: 7 })).toBe("");
    expect(heuristicRankingNote({ performance_evidence: true, ranking_note: "These angles got the most views." })).toBe("");
  });

  it("runsScopeNote: the first block's own sentence on which saved packages the averages cover", () => {
    // seo_generator._RUNS_SCOPE_NOTE
    const scope =
      "Averages cover every package saved in this tool, whichever channel it was for. They compare wording scores only; no published video's result is read.";
    expect(runsScopeNote({ runs_scope: "all_saved_packages", runs_scope_note: scope } as { runs_scope_note?: unknown })).toBe(scope);
    expect(runsScopeNote({}, { runs_scope_note: ` ${scope} ` })).toBe(scope);
    expect(runsScopeNote({ runs_scope_note: "  " }, null, undefined, { runs_scope_note: 7 })).toBe("");
    expect(runsScopeNote()).toBe("");
  });

  it("reads an angle's average under its newer name, else the older one", () => {
    expect(averageWordingScore({ avg_title_wording_score: 7.4, avg_title_score: 1 })).toBe(7.4);
    expect(averageWordingScore({ avg_title_score: 6.2 })).toBe(6.2);
    expect(averageWordingScore({ avg_title_wording_score: null, avg_title_score: null })).toBeNull();
    expect(averageWordingScore(undefined)).toBeUndefined();
  });
});
