import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { render, screen } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { ScoreCalibrationCard } from "./ScoreCalibrationCard";
import {
  INSUFFICIENT_CALIBRATION,
  NEGATIVE_CALIBRATION,
  NO_RELATIONSHIP_CALIBRATION,
  POSITIVE_CALIBRATION,
} from "@/test/fixtures/opportunity";

const PREDICTION_CLAIM = /(?<!not a )predict(s|ed|ion)? (of )?(views|reach|ctr)|expected views|will get \d|guarantee/i;

let body: unknown;
let status: number;

function renderCard() {
  const queryClient = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={queryClient}>
      <ScoreCalibrationCard />
    </QueryClientProvider>,
  );
}

beforeEach(() => {
  status = 200;
  vi.stubGlobal(
    "fetch",
    vi.fn(async (url: string) => {
      if (String(url) !== "/api/opportunity-score/calibration") throw new Error(`Unexpected request ${url}`);
      return { ok: status < 400, status, text: async () => JSON.stringify(body) };
    }),
  );
});

afterEach(() => vi.unstubAllGlobals());

describe("ScoreCalibrationCard", () => {
  it("says honestly when there is not enough evidence, and what is needed", async () => {
    body = INSUFFICIENT_CALIBRATION;
    const { container } = renderCard();

    expect(screen.getByRole("heading", { name: "Does the Opportunity Score track your results?" })).toBeInTheDocument();
    expect(await screen.findByText("Not enough evidence yet")).toBeInTheDocument();
    expect(screen.getByText(/no association is claimed/)).toBeInTheDocument();
    expect(screen.getByText(/Needs at least 5 published videos/)).toBeInTheDocument();
    expect(screen.getByText("3 of 5 comparable videos in the largest group")).toBeInTheDocument();
    expect(screen.getByText(/24-hour window: 3 · 7-day window: 0 · 28-day window: 0/)).toBeInTheDocument();
    expect(screen.getByText(/1 not ownership-verified · 2 without a completed snapshot/)).toBeInTheDocument();
    expect(screen.queryByTestId("calibration-recommendation")).not.toBeInTheDocument();
    expect(container.textContent).toMatch(/not causation/);
    expect(container.textContent).not.toMatch(PREDICTION_CLAIM);
  });

  it("reports an association and a keep recommendation when higher scores did better", async () => {
    body = POSITIVE_CALIBRATION;
    const { container } = renderCard();

    expect(await screen.findByText("Higher scores did better")).toBeInTheDocument();
    expect(screen.getByTestId("calibration-recommendation")).toHaveTextContent("Keep");
    expect(screen.getByText(/rank correlation \+0\.82/)).toBeInTheDocument();
    const group = screen.getByTestId("calibration-group");
    expect(group).toHaveTextContent("YouTube Short · English");
    expect(group).toHaveTextContent("Higher-scoring: median 610 views (5)");
    expect(group).toHaveTextContent("Lower-scoring: median 180 views (5)");
    expect(container.textContent).toMatch(/association/);
    expect(container.textContent).not.toMatch(PREDICTION_CLAIM);
  });

  it("recommends recalibrating when there is no clear relationship", async () => {
    body = NO_RELATIONSHIP_CALIBRATION;
    renderCard();

    expect(await screen.findByText("No clear relationship")).toBeInTheDocument();
    expect(screen.getByTestId("calibration-recommendation")).toHaveTextContent("Recalibrate");
  });

  it("recommends retiring the score when lower scores did better", async () => {
    body = NEGATIVE_CALIBRATION;
    renderCard();

    expect(await screen.findByText("Lower scores did better")).toBeInTheDocument();
    expect(screen.getByTestId("calibration-recommendation")).toHaveTextContent("Retire");
  });

  it("heads the groups with the server's outcome label", async () => {
    body = POSITIVE_CALIBRATION;
    renderCard();
    expect(await screen.findByText("Total views in the completed 7d window, by format and language")).toBeInTheDocument();
  });

  it("shows the median each half was compared on, in its group's own measure", async () => {
    // A long-form group is compared per covered day; its raw window totals (median_views) are not what was ranked.
    body = {
      ...POSITIVE_CALIBRATION,
      comparison_measure: "mixed_formats",
      comparison_measure_label: "each format's own measure",
      outcome: "each_formats_own_measure_at_completed_window",
      outcome_label: "Shorts on total views and long-form videos on views per covered day, at the completed 7d window",
      groups: [
        ...POSITIVE_CALIBRATION.groups,
        {
          format: "long_form", language: "english", sample_size: 6, enough_samples: true,
          comparison_measure: "views_per_covered_day", comparison_measure_label: "views per covered day", median_score: 48,
          higher_scoring: { sample_size: 3, median_views: 4200, median_views_per_covered_day: 612.4, comparison_median: 612.4 },
          lower_scoring: { sample_size: 3, median_views: 5100, median_views_per_covered_day: 41.26, comparison_median: 41.26 },
          spearman_rho: 0.6, direction: "higher",
        },
      ],
    };
    renderCard();

    expect(
      await screen.findByText(
        "Shorts on total views and long-form videos on views per covered day, at the completed 7d window, by format and language",
      ),
    ).toBeInTheDocument();
    const [shorts, long] = screen.getAllByTestId("calibration-group");
    expect(shorts).toHaveTextContent("Higher-scoring: median 610 views (5) · Lower-scoring: median 180 views (5)");
    expect(long).toHaveTextContent(
      "Higher-scoring: median 612 views per covered day (3) · Lower-scoring: median 41.3 views per covered day (3)",
    );
    // The raw totals would have read the other way round, so they are not shown as the comparison.
    expect(long).not.toHaveTextContent(/4,200|5,100/);
  });

  it("names no measure when outcome_label is null, and shows an empty half as n/a", async () => {
    body = {
      ...INSUFFICIENT_CALIBRATION,
      outcome_label: null,
      groups: [
        {
          ...INSUFFICIENT_CALIBRATION.groups[0],
          higher_scoring: { sample_size: 0, median_views: null, median_views_per_covered_day: null, comparison_median: null },
        },
      ],
    };
    const { container } = renderCard();

    expect(await screen.findByText("By format and language")).toBeInTheDocument();
    expect(container.textContent).not.toMatch(/null|undefined|Views at the same completed window/);
    expect(screen.getByTestId("calibration-group")).toHaveTextContent("Higher-scoring: median n/a views (0) · Lower-scoring: median 200 views (1)");
  });

  it("says in plain words why videos were left out, including the two coverage reasons", async () => {
    body = {
      ...INSUFFICIENT_CALIBRATION,
      excluded: {
        not_ownership_verified: 0, missing_format_or_language: 0, score_not_measured: 1, no_completed_snapshot: 0,
        coverage_unknown: 2, window_under_24_hours: 3, some_future_reason: 1,
      },
    };
    const { container } = renderCard();

    expect(
      await screen.findByText(
        "Left out: 1 score not measured · 2 with a snapshot that does not say how many hours it covers · 3 Shorts whose snapshot covers less than 24 hours · 1 some future reason",
      ),
    ).toBeInTheDocument();
    // No raw key reaches the page.
    expect(container.textContent).not.toMatch(/coverage_unknown|window_under_24_hours|some_future_reason/);
  });

  it("shows a failed or empty response as unavailable, not as a verdict", async () => {
    body = {};
    renderCard();
    expect(await screen.findByText(/calibration is unavailable right now/i)).toBeInTheDocument();
    expect(screen.queryByText("Not enough evidence yet")).not.toBeInTheDocument();
  });
});
