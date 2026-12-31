import { describe, expect, it, vi } from "vitest";
import { render, screen, within } from "@testing-library/react";
import { FailedGateChip } from "./FailedGateChip";
import { AccuracyCheck } from "./AccuracyCheck";
import { TagChips } from "./TagChips";
import { ChecklistStage } from "@/components/creator/ChecklistStage";
import { ThumbnailNotes } from "@/components/creator/ThumbnailNotes";
import { SavedPackageFields } from "@/components/history/HistoryDetailParts";
import { CHECKLIST_ITEMS, freshChecklist } from "@/lib/creatorConstants";
import { buildPackageOptions, creatorThumbnailConcern, thumbnailConcernOf, thumbnailLineView } from "@/lib/packages";
import { gateView } from "@/lib/gate";
import { probationTags } from "@/lib/tags";
import { GATE_GREEN, GATE_LEGACY_GREEN, GATE_NOT_VERIFIED, GATE_RED } from "@/test/fixtures/gate";
import type { GenerationQuality, KeywordResearch, PackageOption } from "@/api/types";
import type { HistoryRunDetail } from "@/api/historyTypes";

describe("FailedGateChip", () => {
  it("marks a RED package with the verdict's own label and says it is not upload-ready", () => {
    render(<FailedGateChip quality={GATE_RED} />);
    const chip = screen.getByTestId("failed-gate-chip");
    expect(chip).toHaveTextContent(`${gateView(GATE_RED).chip.label}: not upload-ready`);
    expect(chip).toHaveTextContent("Failed the accuracy and rules check");
  });

  it("names an older failed check by its own label too", () => {
    render(<FailedGateChip quality={{ status: "fail", passed: false, issues: ["Description is empty."] }} />);
    expect(screen.getByTestId("failed-gate-chip")).toHaveTextContent("Failed the older format check");
  });

  it("draws nothing for any verdict that is not RED, or for none", () => {
    for (const quality of [undefined, GATE_GREEN, GATE_NOT_VERIFIED, GATE_LEGACY_GREEN]) {
      const { container, unmount } = render(<FailedGateChip quality={quality} />);
      expect(container).toBeEmptyDOMElement();
      unmount();
    }
  });
});

const OPTION: PackageOption = {
  id: "package-a", packageId: "package-a", label: "Package A", primary: true,
  title: "A selected title", description: "Description", tags: ["one"], hashtags: ["#one"], language: "english",
  thumbnailText: "", thumbnailVisual: "", viewerPromise: "", whySuggested: "Because",
  approach: "direct", packageIntent: "Primary", bestFor: "Search", misleadingRisk: "low", qualityStatus: "approved",
  titleQualityScore: 8, source: "AI suggestion", mechanism: "direct topic framing", reason: "reason",
};

const ALL_TICKED = Object.fromEntries(CHECKLIST_ITEMS.map((item) => [item.key, true])) as ReturnType<typeof freshChecklist>;

describe("ChecklistStage reads the verdict", () => {
  it("never says a failed package can be published, however many boxes are ticked", () => {
    render(<ChecklistStage selected={OPTION} checklist={ALL_TICKED} quality={GATE_RED} onToggle={vi.fn()} onExport={vi.fn()} />);
    const status = screen.getByTestId("checklist-status");
    expect(status).toHaveAttribute("data-state", "failed");
    expect(status).toHaveTextContent("This package failed the accuracy and rules check");
    expect(status).toHaveTextContent("It is not upload-ready, and ticking this list does not change that.");
    expect(screen.queryByText("Manual review completed")).not.toBeInTheDocument();
    expect(screen.queryByText(/You can copy the package and publish/)).not.toBeInTheDocument();
    // The copy control stays, marked.
    expect(screen.getByTestId("failed-gate-chip")).toHaveTextContent("Failed the accuracy and rules check");
    expect(screen.getByRole("button", { name: /copy selected upload package/i })).toBeInTheDocument();
  });

  it("still confirms completion for a package that did not fail", () => {
    render(<ChecklistStage selected={OPTION} checklist={ALL_TICKED} quality={GATE_GREEN} onToggle={vi.fn()} onExport={vi.fn()} />);
    expect(screen.getByTestId("checklist-status")).toHaveAttribute("data-state", "done");
    expect(screen.getByText("Manual review completed")).toBeInTheDocument();
    expect(screen.queryByTestId("failed-gate-chip")).not.toBeInTheDocument();
  });
});

describe("a saved package that failed is marked above its copy buttons", () => {
  const run = (quality: GenerationQuality) =>
    ({
      id: 1,
      query: "A script",
      title: "A title",
      package: { title: "A title", description: "A description", tags: ["one", "yt", "shorts"], hashtags: ["#one"], generation_quality: quality },
    }) as unknown as HistoryRunDetail;

  it("RED: says not upload-ready with the verdict's label", () => {
    render(<SavedPackageFields run={run(GATE_RED)} />);
    const note = screen.getByTestId("saved-package-failed");
    expect(note).toHaveTextContent("Not upload-ready: fix the notes from the check before copying these fields into YouTube Studio.");
    expect(within(note).getByTestId("failed-gate-chip")).toHaveTextContent("Failed the accuracy and rules check");
  });

  it("any other verdict: no mark", () => {
    render(<SavedPackageFields run={run(GATE_GREEN)} />);
    expect(screen.queryByTestId("saved-package-failed")).not.toBeInTheDocument();
    expect(screen.queryByTestId("failed-gate-chip")).not.toBeInTheDocument();
  });
});

describe("the creator's own thumbnail line with a concern", () => {
  const CONCERN = { code: "claim_not_in_source", reason: "the script never says the tunnels flood in one day.", found_by: "model" };
  const BACKEND_NOTE =
    "You wrote this line. The check raised a concern: the script never says the tunnels flood in one day. It is your call.";
  const SHORTS_NOTE = "A Short's thumbnail is not shown in the Shorts feed.";

  function option(pkg: Record<string, unknown>): PackageOption {
    const [first] = buildPackageOptions({
      title: "Why NYC Subways Could Flood",
      description: "",
      tags: [],
      hashtags: [],
      title_thumbnail_packages: [
        { package_id: "package-a", title: "Why NYC Subways Could Flood", thumbnail_text: "FLOODED IN ONE DAY", thumbnail_source: "creator_direction", ...pkg },
      ],
    });
    return first!;
  }

  it("reads thumbnail_concern from the package and keeps the line", () => {
    const built = option({ thumbnail_concern: CONCERN, thumbnail_note: `${BACKEND_NOTE} ${SHORTS_NOTE}` });
    expect(built.thumbnailConcern).toEqual({
      code: "claim_not_in_source",
      reason: "the script never says the tunnels flood in one day",
      foundBy: "model",
    });
    // The line is the creator's: it is still the suggested line.
    expect(thumbnailLineView(built)).toMatchObject({ text: "FLOODED IN ONE DAY", suggested: true });
    expect(option({}).thumbnailConcern).toBeNull();
    expect(thumbnailConcernOf("nope")).toBeNull();
  });

  it("uses the backend's note when it already says so, once", () => {
    const built = option({ thumbnail_concern: CONCERN, thumbnail_note: `${BACKEND_NOTE} ${SHORTS_NOTE}` });
    expect(creatorThumbnailConcern(built)).toEqual({ text: `${BACKEND_NOTE} ${SHORTS_NOTE}`, fromNote: true });
    render(<ThumbnailNotes option={built} />);
    expect(screen.getByTestId("thumbnail-concern")).toHaveTextContent(BACKEND_NOTE);
    expect(screen.queryByTestId("thumbnail-note")).not.toBeInTheDocument();
    expect(screen.getAllByText(/You wrote this line/)).toHaveLength(1);
  });

  it("builds the sentence from the reason when the note does not say it", () => {
    const built = option({ thumbnail_concern: CONCERN, thumbnail_note: SHORTS_NOTE });
    render(<ThumbnailNotes option={built} />);
    expect(screen.getByTestId("thumbnail-concern")).toHaveTextContent(
      "You wrote this line. The check raised a concern: the script never says the tunnels flood in one day. It is your call.",
    );
    expect(screen.getByTestId("thumbnail-note")).toHaveTextContent(SHORTS_NOTE);
  });

  it("says so even without a reason or a note, and nothing without a concern", () => {
    const { unmount } = render(<ThumbnailNotes option={option({ thumbnail_concern: { code: "x" } })} />);
    expect(screen.getByTestId("thumbnail-concern")).toHaveTextContent(
      "You wrote this line. The check raised a concern about it. It is your call.",
    );
    unmount();
    const { container } = render(<ThumbnailNotes option={option({})} />);
    expect(container).toBeEmptyDOMElement();
  });
});

describe("tags on probation and tags the check removed", () => {
  const RESEARCH: KeywordResearch = {
    selected_keywords: [
      { keyword: "new york subway", classification: "topic", demand_state: "searched" },
      { keyword: "Pump Rooms", classification: "topic", demand_state: "not_found", probation: true },
      { keyword: "yt", classification: "platform_format", probation: true },
    ],
  };

  it("marks a tag row that carries probation: true, never a fixed tag", () => {
    expect([...probationTags(RESEARCH)]).toEqual(["pump rooms"]);
    expect(probationTags(undefined).size).toBe(0);
    render(<TagChips tags={["new york subway", "pump rooms", "yt", "shorts"]} research={RESEARCH} emptyLabel="None" />);
    const items = within(screen.getByRole("list", { name: "Video tags" })).getAllByRole("listitem");
    expect(items[0]).not.toHaveAttribute("data-probation");
    expect(items[1]).toHaveAttribute("data-probation", "true");
    expect(items[1]).toHaveTextContent("kept after review");
    expect(items[1]!.getAttribute("title")).toMatch(/Kept after the model review read it\.$/);
    expect(items[2]).not.toHaveAttribute("data-probation");
  });

  it("the Tags row counts the kept ones and lists the removed ones in plain words", () => {
    const quality: GenerationQuality = {
      verdict: "YELLOW",
      rules_version: "v3-test",
      issues: [],
      warnings: [
        { code: "probation_tag_not_reviewed", field: "tags", severity: "warning", tag: "flooded tunnels", message: "internal wording: flooded tunnels" },
        { code: "restricted_tag", field: "tags", severity: "warning", tag: "miracle cure", message: "internal wording: miracle cure" },
      ],
      sections: {
        accuracy: { status: "verified", checked_by: ["rules", "model"] },
        format: { status: "pass", notes: [] },
        tags: { status: "warn", searched: 1, not_found: 1, not_asked: 0, unknown: 0, fixed: ["yt", "shorts"], subject: 2, probation_kept: 1, notes: [] },
      },
    };
    render(<AccuracyCheck quality={quality} />);
    const tags = screen.getByTestId("check-tags");
    expect(within(tags).getByTestId("tags-probation-kept")).toHaveTextContent(/^1 kept after the model review read it: it shares few words with your script/);
    const removed = within(tags).getByRole("list", { name: "Tags removed by the check" });
    expect(within(removed).getAllByRole("listitem").map((item) => item.textContent)).toEqual([
      "flooded tunnels — Removed: the review could not check this tag.",
      "miracle cure — Removed: it says something your own restrictions forbid.",
    ]);
    // The gate's internal sentence is not printed as a second note.
    expect(document.body.textContent).not.toMatch(/internal wording/);
    expect(screen.queryByRole("list", { name: "Notes from the check" })).not.toBeInTheDocument();
  });

  it("says nothing about probation on a package that carries none", () => {
    render(<AccuracyCheck quality={GATE_GREEN} />);
    expect(screen.queryByTestId("tags-probation-kept")).not.toBeInTheDocument();
    expect(screen.queryByTestId("removed-tags")).not.toBeInTheDocument();
  });
});

describe("AccuracyCheck: what a screen reader is told", () => {
  it("is a region named by its heading, and only the headline is a live message", () => {
    const { unmount } = render(<AccuracyCheck quality={GATE_GREEN} />);
    const region = screen.getByRole("region", { name: "Accuracy and rules check" });
    expect(region).not.toHaveAttribute("role");
    expect(within(region).getByRole("heading", { level: 3, name: "Accuracy and rules check" })).toBeInTheDocument();
    const status = within(region).getByRole("status");
    expect(status).toHaveAttribute("data-testid", "verdict-headline");
    expect(status.textContent).toBe(gateView(GATE_GREEN).headline);
    expect(within(region).queryByRole("alert")).not.toBeInTheDocument();
    unmount();

    render(<AccuracyCheck quality={GATE_RED} />);
    const alert = within(screen.getByRole("region", { name: "Accuracy and rules check" })).getByRole("alert");
    expect(alert.textContent).toBe(gateView(GATE_RED).headline);
  });
});
