import { describe, expect, it } from "vitest";
import {
  OPPORTUNITY_INPUT_WEIGHTS,
  EXCLUSION_LABEL,
  averageHeuristicCaption,
  calibrationHalfText,
  calibrationOutcomeHeading,
  calibrationStatus,
  exclusionLabel,
  parseOpportunityBreakdown,
  sourceLabel,
  weightText,
} from "./opportunityFormat";
import { BREAKDOWN } from "@/test/fixtures/opportunity";

describe("parseOpportunityBreakdown", () => {
  it("reads a stored breakdown", () => {
    const parsed = parseOpportunityBreakdown(BREAKDOWN);
    expect(parsed?.inputs).toHaveLength(5);
    expect(parsed?.score).toBe(48.34);
    expect(parsed?.warnings).toHaveLength(2);
    expect(parsed?.confidence).toBe("medium");
  });

  it("returns null when there is no breakdown, so older packages say so instead of guessing", () => {
    expect(parseOpportunityBreakdown(undefined)).toBeNull();
    expect(parseOpportunityBreakdown({})).toBeNull();
    expect(parseOpportunityBreakdown({ inputs: [] })).toBeNull();
    expect(parseOpportunityBreakdown("breakdown")).toBeNull();
  });

  it("drops malformed inputs and keeps an unmeasured score as null", () => {
    const parsed = parseOpportunityBreakdown({ ...BREAKDOWN, score: null, inputs: [...BREAKDOWN.inputs, { key: "x" }] });
    expect(parsed?.inputs).toHaveLength(5);
    expect(parsed?.score).toBeNull();
  });

  it("always carries the heuristic statement", () => {
    expect(parseOpportunityBreakdown({ ...BREAKDOWN, statement: "" })?.statement).toMatch(/not a prediction of views/);
  });
});

describe("wording", () => {
  it("labels where each input came from", () => {
    expect(sourceLabel("youtube_measured").label).toBe("Measured from YouTube results");
    expect(sourceLabel("local_heuristic").label).toBe("Local heuristic");
    expect(sourceLabel("missing_default").label).toBe("Default: data missing");
  });

  it("prints weights as percentages that add to 100", () => {
    expect(weightText(0.35)).toBe("35%");
    expect(OPPORTUNITY_INPUT_WEIGHTS.reduce((sum, item) => sum + item.weight, 0)).toBeCloseTo(1);
  });

  it("says the Dashboard averages a heuristic, not a prediction", () => {
    expect(averageHeuristicCaption(3)).toBe(
      "Averages a local heuristic, not a prediction of views. Calculated from your 3 saved analyses.",
    );
  });

  it("names every calibration verdict as an association", () => {
    expect(calibrationStatus("insufficient_evidence").label).toBe("Not enough evidence yet");
    expect(calibrationStatus("higher_scores_did_better").label).toBe("Higher scores did better");
    expect(calibrationStatus("lower_scores_did_better").tone).toBe("bad");
    expect(calibrationStatus("something_else").label).toBe("Unavailable");
  });

  it("has plain words for every exclusion reason the server counts", () => {
    // score_calibration._EXCLUSION_REASONS
    const reasons = [
      "not_ownership_verified", "missing_format_or_language", "score_not_measured", "no_completed_snapshot",
      "coverage_unknown", "window_under_24_hours",
    ];
    for (const reason of reasons) {
      expect(EXCLUSION_LABEL[reason]).toBeTruthy();
      expect(exclusionLabel(reason)).not.toMatch(/_/);
    }
    expect(exclusionLabel("coverage_unknown")).toBe("with a snapshot that does not say how many hours it covers");
    expect(exclusionLabel("window_under_24_hours")).toBe("Shorts whose snapshot covers less than 24 hours");
    // A reason added later is shown in words, never as a key; nothing at all is still a phrase.
    expect(exclusionLabel("some_new_reason")).toBe("some new reason");
    expect(exclusionLabel(null)).toBe("left out for another reason");
  });

  it("heads the calibration groups with the outcome label, or with no measure when it is null", () => {
    expect(calibrationOutcomeHeading("Total views in the completed 24h window")).toBe(
      "Total views in the completed 24h window, by format and language",
    );
    for (const missing of [null, undefined, "", "  ", 7]) {
      expect(calibrationOutcomeHeading(missing)).toBe("By format and language");
    }
  });

  it("shows the compared median with the unit of the group's measure", () => {
    const shorts = { comparison_measure: "window_total_views", comparison_measure_label: "total views in the completed window" };
    const long = { comparison_measure: "views_per_covered_day", comparison_measure_label: "views per covered day" };
    expect(calibrationHalfText({ sample_size: 5, median_views: 610, comparison_median: 610 }, shorts)).toBe("median 610 views (5)");
    // The compared figure, not the raw total beside it.
    expect(calibrationHalfText({ sample_size: 3, median_views: 4200, comparison_median: 612.44 }, long)).toBe(
      "median 612 views per covered day (3)",
    );
    expect(calibrationHalfText({ sample_size: 3, median_views: 300, comparison_median: 41.26 }, long)).toBe(
      "median 41.3 views per covered day (3)",
    );
    expect(calibrationHalfText({ sample_size: 4, comparison_median: 12345.6 }, shorts)).toBe("median 12,346 views (4)");
    // An empty half has no median: n/a, never 0, and never the raw total in its place.
    expect(calibrationHalfText({ sample_size: 0, median_views: null, comparison_median: null }, shorts)).toBe("median n/a views (0)");
    expect(calibrationHalfText({ sample_size: 2, median_views: 900 }, long)).toBe("median n/a views per covered day (2)");
    // A measure this page does not know is named by the server's own label.
    expect(calibrationHalfText({ sample_size: 2, comparison_median: 7 }, { comparison_measure: "watch_hours", comparison_measure_label: "watch hours" })).toBe(
      "median 7 watch hours (2)",
    );
    // A payload from before comparison_median: the raw median, as it was shown then.
    expect(calibrationHalfText({ sample_size: 5, median_views: 610 }, {})).toBe("median 610 views (5)");
    expect(calibrationHalfText(undefined, undefined)).toBe("median n/a views (n/a)");
  });
});
