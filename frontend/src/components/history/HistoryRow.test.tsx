import { describe, expect, it } from "vitest";
import { render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { HistoryRow } from "./HistoryRow";
import type { HistoryRun } from "@/api/historyTypes";

/** One row exactly as `HistoryStore.history_runs` builds it (win_engine/feedback/history_store.py). */
function row(channel: Pick<HistoryRun, "target_channel" | "channel_scope" | "channel_title">): HistoryRun {
  return {
    id: 4201,
    created_at: "2026-12-23T09:12:44+00:00",
    title: "Why New York's Subway Floods Without Its Pumps",
    opportunity_score: 41.3,
    title_score: 7.4,
    query: "what if humans vanished",
    title_wording_score: 7.4,
    has_full_package: true,
    linked_video_link_id: null,
    linked_youtube_video_id: null,
    selected_package_id: null,
    package_selected_at: null,
    content_angle: "Explainer",
    intent: "informational",
    source_page: null,
    ai_shorts: null,
    ...channel,
  } as HistoryRun;
}

function renderRow(run: HistoryRun) {
  const noop = () => {};
  return render(
    <MemoryRouter>
      <HistoryRow run={run} selected={false} isOpen={false} onToggleSelect={noop} onOpen={noop} onLink={noop} onDelete={noop} />
    </MemoryRouter>,
  );
}

describe("HistoryRow channel chip", () => {
  it("another channel: named by the creator's own wording, and marked as not the connected one", () => {
    // creator_brief.channel_fields: for "other", channel_title repeats the creator's wording.
    renderRow(row({ target_channel: "Therla Bro Facts", channel_scope: "other", channel_title: "Therla Bro Facts" }));
    const chip = screen.getByTestId("history-row-channel");
    expect(chip).toHaveTextContent(/^For Therla Bro Facts$/);
    expect(chip).toHaveAttribute("data-other", "true");
    expect(chip).toHaveAttribute("title", "Written for another channel: the connected channel's history was not applied.");
  });

  it("the connected channel: named by its title, with target_channel null", () => {
    renderRow(row({ target_channel: null, channel_scope: "connected", channel_title: "Kind of Lost" }));
    const chip = screen.getByTestId("history-row-channel");
    expect(chip).toHaveTextContent(/^For Kind of Lost$/);
    expect(chip).toHaveAttribute("data-other", "false");
    expect(chip).toHaveAttribute("title", "Written for the connected channel.");
  });

  it("the connected channel typed by its handle: the saved title is shown, not the handle", () => {
    renderRow(row({ target_channel: "@kindoflost", channel_scope: "connected", channel_title: "Kind of Lost" }));
    expect(screen.getByTestId("history-row-channel")).toHaveTextContent(/^For Kind of Lost$/);
  });

  it("no chip when the row names no channel: all three null, none connected, or a connected channel with no title", () => {
    for (const channel of [
      // A package saved before the brief recorded the channel.
      { target_channel: null, channel_scope: null, channel_title: null },
      { target_channel: null, channel_scope: "none_connected", channel_title: null },
      { target_channel: null, channel_scope: "connected", channel_title: null },
    ]) {
      const view = renderRow(row(channel));
      expect(screen.queryByTestId("history-row-channel")).not.toBeInTheDocument();
      // Nothing null reaches the page as text.
      expect(view.container.textContent).not.toMatch(/null|undefined/);
      view.unmount();
    }
  });
});
