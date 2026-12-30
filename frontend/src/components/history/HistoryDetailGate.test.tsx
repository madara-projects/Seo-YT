import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { render, screen, waitFor, within } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter } from "react-router-dom";
import { HistoryDetail } from "./HistoryDetail";
import { GATE_GREEN, GATE_LEGACY_GREEN, UPLOAD_CHECKLIST } from "@/test/fixtures/gate";
import type { HistoryRunDetail } from "@/api/historyTypes";

/** A Creator Short saved after the accuracy gate: its verdict, checklist and channel scope travel with it. */
const RUN = {
  id: 98,
  created_at: "2026-12-24T05:10:00Z",
  query: "If every human vanished, New York's subway could start flooding on a perfectly sunny day.",
  content_angle: "Explainer",
  title: "Why NYC Subways Could Flood on a Sunny Day",
  title_score: 9.3,
  retention_risk: "LOW",
  opportunity_label: "WORKABLE",
  opportunity_score: 51,
  package: {
    title: "Why NYC Subways Could Flood on a Sunny Day",
    description: "What would happen to the subway if nobody was left to run the pumps?",
    tags: ["new york subway", "subway flooding", "yt", "shorts"],
    hashtags: ["#NewYork"],
    creator_brief: { content: "If every human vanished…", channel_scope: "other", target_channel: "Therla Bro Facts" },
    generation_quality: GATE_GREEN,
    upload_checklist: UPLOAD_CHECKLIST,
    keyword_research: {
      selected_keywords: [
        { keyword: "new york subway", classification: "topic", demand_state: "searched" },
        { keyword: "subway flooding", classification: "topic", demand_state: "not_found" },
      ],
    },
  },
  selected_package: null,
  linked_video_report: { linked: false },
} as HistoryRunDetail;

/** The same kind of run saved before it: the old rules version, no sections, no checklist. */
const OLD_RUN = {
  ...RUN,
  id: 96,
  title: "Snow in Chennai transforming Marina Beach for Christmas",
  package: {
    title: "Snow in Chennai transforming Marina Beach for Christmas",
    description: "Snow in Chennai turns Marina Beach completely white.",
    tags: ["snow in chennai", "yt", "shorts"],
    hashtags: ["#Chennai"],
    creator_brief: { content: "Imagine leaving footprints in snow on Marina Beach." },
    generation_quality: GATE_LEGACY_GREEN,
  },
} as HistoryRunDetail;

function json(body: unknown) {
  return { ok: true, status: 200, text: async () => JSON.stringify(body) };
}

let fetchMock: ReturnType<typeof vi.fn>;

function renderDetail(run: HistoryRunDetail) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={client}>
      <MemoryRouter>
        <HistoryDetail open run={run} isLoading={false} error={null} onClose={() => undefined} onLink={() => undefined} />
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

beforeEach(() => {
  fetchMock = vi.fn(async (url: string) => {
    if (String(url) === "/youtube/channel/status") {
      return json({ configured: true, connected: true, channel: { id: "UCfixturechannel0000001", title: "Kind of Lost" } });
    }
    if (String(url).endsWith("/studio-tests")) {
      return json({ eligible: false, reason: "YouTube's Test & Compare is not available for Shorts.", candidates: [], tests: [] });
    }
    return json({});
  });
  vi.stubGlobal("fetch", fetchMock);
});

afterEach(() => vi.unstubAllGlobals());

describe("a saved package's check, checklist and channel", () => {
  it("shows what the accuracy and rules check said, and the titles it removed", () => {
    renderDetail(RUN);
    const detail = within(screen.getByTestId("history-detail"));

    const check = detail.getByRole("region", { name: "Accuracy and rules check" });
    expect(within(check).getByText("Accurate and within the rules")).toBeInTheDocument();
    expect(within(check).getByTestId("check-accuracy")).toHaveTextContent("Verified by rules and a model review");
    expect(within(check).getByText("Titles removed and why (2)")).toBeInTheDocument();
    expect(within(check).queryByTestId("legacy-rules")).not.toBeInTheDocument();
  });

  it("says whose channel history went into it", async () => {
    renderDetail(RUN);
    await waitFor(() =>
      expect(screen.getByTestId("channel-scope")).toHaveTextContent(
        "Channel history: not applied: this video is for Therla Bro Facts, and this tool only has history for Kind of Lost.",
      ),
    );
  });

  it("keeps the pre-upload checklist, what needs doing first", () => {
    renderDetail(RUN);
    const checklist = screen.getByTestId("upload-checklist");
    const statuses = within(checklist).getAllByTestId("checklist-item").map((item) => item.getAttribute("data-status"));
    // The opening seconds lead, as the backend lists them; then what needs doing.
    expect(statuses).toEqual(["check", "action", "action", "check", "ok", "info", "info"]);
    expect(within(within(checklist).getByTestId("checklist-action")).getByRole("link", { name: /Source/ })).toHaveAttribute(
      "href",
      "https://support.google.com/youtube/answer/14328491",
    );
  });

  it("shows the tags with their length, their search state and the fixed ones as fixed", () => {
    renderDetail(RUN);
    const detail = within(screen.getByTestId("history-detail"));
    // 15 + 2, 15 + 2, 2 and 6, with three separators.
    expect(detail.getByTestId("tag-length")).toHaveTextContent("45 / 500");
    const tags = within(detail.getByRole("list", { name: "Video tags" })).getAllByRole("listitem");
    expect(tags.map((tag) => tag.getAttribute("data-demand"))).toEqual(["searched", "not_found", null, null]);
    expect(tags.map((tag) => tag.getAttribute("data-fixed"))).toEqual([null, null, "true", "true"]);
  });

  it("calls the scores wording heuristics and says they have not related to views", () => {
    renderDetail(RUN);
    const detail = within(screen.getByTestId("history-detail"));
    expect(detail.getByText("Title wording score")).toBeInTheDocument();
    expect(detail.getByText("Wording heuristic")).toBeInTheDocument();
    expect(detail.getByTestId("scores-note")).toHaveTextContent(/no score related to their views/);
    expect(detail.queryByText("Title quality")).not.toBeInTheDocument();
  });

  it("an older run is labelled as checked by the format-only rules, with nothing it never had", () => {
    renderDetail(OLD_RUN);
    const detail = within(screen.getByTestId("history-detail"));

    const check = detail.getByRole("region", { name: "Accuracy and rules check" });
    expect(within(check).getByTestId("legacy-rules")).toHaveTextContent("Checked with the older format-only rules");
    expect(within(check).getByText("Passed the older format check")).toBeInTheDocument();
    expect(within(check).getByTestId("check-accuracy")).toHaveTextContent("Not checked by the older rules");
    expect(check).not.toHaveTextContent(/Accurate to your script and within/);

    expect(detail.queryByTestId("upload-checklist")).not.toBeInTheDocument();
    expect(detail.queryByTestId("channel-scope")).not.toBeInTheDocument();
    // No channel lookup is made for a run that recorded no scope.
    expect(fetchMock.mock.calls.some(([url]) => String(url) === "/youtube/channel/status")).toBe(false);
  });
});

describe("a saved package that failed its check", () => {
  it("is marked beside the whole-package copy button and above the fields", () => {
    const red = { status: "fail", passed: false, verdict: "RED", rules_version: "v3-test", issues: ["The title contradicts the script."] };
    renderDetail({ ...RUN, package: { ...RUN.package, generation_quality: red } } as HistoryRunDetail);
    const actions = within(screen.getByRole("group", { name: "Package actions" }));
    expect(actions.getByTestId("failed-gate-chip")).toHaveTextContent("Failed the accuracy and rules check: not upload-ready");
    expect(actions.getByRole("button", { name: /copy upload package/i })).toBeInTheDocument();
    expect(screen.getByTestId("saved-package-failed")).toHaveTextContent(/^Failed the accuracy and rules check: not upload-readyNot upload-ready: fix the notes/);
  });

  it("carries no such mark when the package passed", () => {
    renderDetail(RUN);
    expect(screen.queryByTestId("failed-gate-chip")).not.toBeInTheDocument();
    expect(screen.queryByTestId("saved-package-failed")).not.toBeInTheDocument();
  });
});
