import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { render, screen } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { DecisionStage } from "./DecisionStage";
import type { AnalyzeResponse, PackageOption } from "@/api/types";

const DATA: AnalyzeResponse = { title: "How I fixed my sleep", description: "", tags: [], hashtags: [], history_run_id: 42 };

/** Wording that would present a heuristic as a forecast. "Not a prediction" is allowed. */
const PREDICTION_CLAIM = /(?<!not a )predict(s|ed|ion)? (of )?(views|reach|ctr)|expected views|will get \d|guarantee/i;

const SELECTED: PackageOption = {
  id: "package-a", packageId: "package-a", label: "Package A", primary: true,
  title: "How I fixed my sleep", description: "", tags: [], hashtags: [], language: "english",
  thumbnailText: "FIXED", thumbnailVisual: "", viewerPromise: "", whySuggested: "The primary recommendation.",
  approach: "direct", packageIntent: "", bestFor: "Search", misleadingRisk: "", qualityStatus: "",
  titleQualityScore: 7.4, source: "AI suggestion", mechanism: "", reason: "",
};

function json(body: unknown) {
  return { ok: true, status: 200, text: async () => JSON.stringify(body) };
}

let overview: Record<string, unknown>;

function renderStage(data: AnalyzeResponse | null = DATA, selected: PackageOption | null = null) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={client}>
      <DecisionStage data={data} selected={selected} selectionStatus="unrecorded" onExport={() => undefined} />
    </QueryClientProvider>,
  );
}

beforeEach(() => {
  overview = {
    eligible: true,
    min_variants: 2,
    max_variants: 3,
    candidates: [{ package_id: "package-a", title: "How I fixed my sleep", thumbnail_text: "FIXED" }],
    similar_pairs: [],
    tests: [],
    note: "This app never runs it; its own before/after comparisons are not equivalent to YouTube's test.",
  };
  vi.stubGlobal(
    "fetch",
    vi.fn(async (url: string) => json(String(url) === "/api/history/runs/42/studio-tests" ? overview : {})),
  );
});

afterEach(() => vi.unstubAllGlobals());

describe("DecisionStage: what the backend says about the chosen title", () => {
  it("shows what the title does and where its style is mostly seen", () => {
    renderStage(DATA, { ...SELECTED, whySuggested: "It asks: “What if humans vanished?”", bestFor: "Shorts feed" });
    expect(screen.getByTestId("what-title-does")).toHaveTextContent("It asks: “What if humans vanished?”");
    expect(screen.getByText("Approach: direct · Mostly seen in: Shorts feed")).toBeInTheDocument();
    expect(screen.queryByText(/Intended use/)).not.toBeInTheDocument();
  });

  it("shows nothing in place of an empty why_click", () => {
    renderStage(DATA, { ...SELECTED, whySuggested: "", bestFor: "" });
    expect(screen.queryByTestId("what-title-does")).not.toBeInTheDocument();
    expect(screen.getByText("Approach: direct")).toBeInTheDocument();
    expect(document.body.textContent).not.toMatch(/primary generated recommendation|generated title alternative/);
  });

  it("describes the wording score in the backend's own words when it sends them", () => {
    const meaning =
      "Grades the title's wording against this tool's own checklist. It is not a CTR prediction and not a views prediction.";
    renderStage(
      { ...DATA, ctr_prediction: { kind: "title_wording_heuristic", is_prediction: false, label: "STRONG", label_meaning: meaning } },
      SELECTED,
    );
    expect(screen.getByTestId("wording-meaning")).toHaveTextContent(`Title wording: ${meaning}`);
    // The grade ("STRONG") is not shown: it would read as a result.
    expect(document.body.textContent).not.toMatch(/STRONG/);
  });

  it("adds no such line when the backend sent none", () => {
    renderStage(DATA, SELECTED);
    expect(screen.queryByTestId("wording-meaning")).not.toBeInTheDocument();
  });
});

describe("DecisionStage", () => {
  it("offers the YouTube Studio test before publishing, even before a package is chosen", async () => {
    renderStage();

    expect(screen.getByText("No decision to review yet")).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: "YouTube Studio test (Test & Compare)" })).toBeInTheDocument();
    expect(await screen.findByRole("button", { name: "Copy title" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Copy thumbnail text" })).toBeInTheDocument();
  });

  it("shows one line for a Short", async () => {
    overview = { ...overview, eligible: false, reason: "YouTube's Test & Compare is not available for Shorts." };
    renderStage();

    expect(await screen.findByTestId("studio-shorts-note")).toHaveTextContent("not available for Shorts");
  });

  it("has nothing to prepare before a package is generated", () => {
    renderStage(null);
    expect(screen.queryByTestId("studio-test-panel")).not.toBeInTheDocument();
  });

  it("says the Opportunity Score is the same for every option and forecasts nothing", () => {
    renderStage(
      { ...DATA, opportunity_gap_analysis: { opportunity_score: { score: 48.3, label: "WORKABLE" } } },
      SELECTED,
    );

    expect(screen.getByText("Opportunity: 48 / 100. Title wording: 7.4 / 10.")).toBeInTheDocument();
    // Said where the scores are: they are wording heuristics that have not related to views.
    expect(screen.getByText(/no score related to their views/)).toBeInTheDocument();
    // The score has no title input, so it cannot tell the options apart.
    expect(screen.getByText(/the same for every package option/)).toBeInTheDocument();
    expect(screen.queryByText(/help compare packaging/)).not.toBeInTheDocument();
    expect(document.body.textContent).not.toMatch(PREDICTION_CLAIM);
  });
});

describe("DecisionStage: a failed package beside its copy control", () => {
  it("marks a RED package next to the whole-package copy button, which stays", () => {
    const red = { status: "fail", passed: false, verdict: "RED", rules_version: "v3-test", issues: ["The title contradicts the script."] };
    renderStage({ ...DATA, generation_quality: red }, SELECTED);
    expect(screen.getByTestId("failed-gate-chip")).toHaveTextContent("Failed the accuracy and rules check: not upload-ready");
    expect(screen.getByRole("button", { name: /copy selected upload package/i })).toBeInTheDocument();
  });

  it("shows no mark for a package that did not fail", () => {
    renderStage({ ...DATA, generation_quality: { verdict: "GREEN", rules_version: "v3-test" } }, SELECTED);
    expect(screen.queryByTestId("failed-gate-chip")).not.toBeInTheDocument();
    expect(screen.getByRole("button", { name: /copy selected upload package/i })).toBeInTheDocument();
  });
});
