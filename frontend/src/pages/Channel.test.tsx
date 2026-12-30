import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter } from "react-router-dom";
import ChannelPage from "./Channel";

const minutesAgo = (minutes: number) => new Date(Date.now() - minutes * 60_000).toISOString();

const SYNC = {
  channel: {
    id: "UCfixturechannel0000001",
    title: "Studio Fixture Channel",
    subscribers: 18_432,
    video_count: 212,
    real_total_views: 4_829_331,
  },
  period: { start: "2026-08-27", end: "2026-09-23" },
  current_28_days: {
    views: 184_233,
    estimatedMinutesWatched: 51_230,
    averageViewDuration: 17,
    subscribersGained: 912,
    likes: 9_120,
    comments: 812,
  },
  previous_28_days: {
    views: 151_020,
    estimatedMinutesWatched: 48_110,
    averageViewDuration: 19,
    subscribersGained: 1_034,
    likes: 8_800,
    comments: 640,
  },
  recent_videos: {
    rows: [
      { video_id: "aaaaaaaaaa1", title: "Quiet upload", published_at: "2026-09-20T10:00:00Z", views: 1_200, likes: 40, comments: 4 },
      { video_id: "aaaaaaaaaa2", title: "Breakout upload", published_at: "2026-09-10T10:00:00Z", views: 48_210, likes: 2_100, comments: 188 },
      { video_id: "aaaaaaaaaa3", title: "Steady upload", published_at: "2026-09-01T10:00:00Z", views: 9_000, likes: 300, comments: 20 },
    ],
  },
};

let status: Record<string, unknown>;
let fetchMock: ReturnType<typeof vi.fn>;

function json(body: unknown) {
  return { ok: true, status: 200, text: async () => JSON.stringify(body) };
}

function refreshCalls() {
  return fetchMock.mock.calls.filter(
    ([url, init]) => String(url) === "/youtube/channel/refresh" && init?.method === "POST",
  ).length;
}

function connected(syncedAt: string, data: Record<string, unknown> = SYNC) {
  return {
    configured: true,
    connected: true,
    channel: { id: SYNC.channel.id, title: SYNC.channel.title, connected_at: "2026-09-01T00:00:00Z" },
    latest_sync: { synced_at: syncedAt, data },
    setup_message: null,
  };
}

function newClient() {
  return new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } });
}

function renderChannel(queryClient: QueryClient = newClient()) {
  return render(
    <QueryClientProvider client={queryClient}>
      <MemoryRouter initialEntries={["/channel"]}>
        <ChannelPage />
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

beforeEach(() => {
  status = { configured: true, connected: false, channel: null, latest_sync: null, setup_message: null };
  fetchMock = vi.fn(async (url: string, init?: RequestInit) => {
    const path = String(url);
    if (path === "/youtube/channel/status") return json(status);
    if (path === "/youtube/channel/refresh" && init?.method === "POST") return json(SYNC);
    if (path === "/api/learning/cohorts") {
      return json({ sample_size: 0, next_threshold: 5, confidence_label: "Collecting evidence", learning_allowed: false });
    }
    if (path === "/api/published-videos") return json({ links: [], total: 0 });
    return json({});
  });
  vi.stubGlobal("fetch", fetchMock);
});

afterEach(() => vi.unstubAllGlobals());

describe("ChannelPage", () => {
  it("invites a connection that returns to this page, without spending quota", async () => {
    renderChannel();

    const connect = await screen.findByRole("link", { name: /Connect YouTube channel/ });
    expect(connect).toHaveAttribute("href", "/youtube/channel/connect?return_to=%2Fchannel");
    expect(screen.getByText("Appears after you connect")).toBeInTheDocument();
    expect(refreshCalls()).toBe(0);
  });

  it("explains missing OAuth setup instead of offering a broken connect button", async () => {
    status = { configured: false, connected: false, channel: null, latest_sync: null, setup_message: null };
    renderChannel();

    expect(await screen.findByText("YouTube OAuth is not set up")).toBeInTheDocument();
    expect(screen.queryByRole("link", { name: /Connect YouTube channel/ })).not.toBeInTheDocument();
  });

  it("shows 28-day numbers with their change against the previous period", async () => {
    status = connected(minutesAgo(1));
    renderChannel();

    expect(await screen.findByRole("heading", { name: "Studio Fixture Channel" })).toBeInTheDocument();

    const views = document.querySelector('[data-stat="Views (28 days)"]') as HTMLElement;
    // Grouping follows the viewer's locale, as it does everywhere else in the app.
    expect(within(views).getByText((184_233).toLocaleString())).toBeInTheDocument();
    expect(within(views).getByText("+22.0%")).toBeInTheDocument();

    const watch = document.querySelector('[data-stat="Watch time (28 days)"]') as HTMLElement;
    expect(within(watch).getByText("853.8 hrs")).toBeInTheDocument();

    const duration = document.querySelector('[data-stat="Avg view duration (28 days)"]') as HTMLElement;
    expect(within(duration).getByText("0:17")).toBeInTheDocument();
    expect(within(duration).getByText("−10.5%")).toBeInTheDocument();

    // A fresh sync is not refreshed again.
    expect(refreshCalls()).toBe(0);
  });

  it("sorts uploads by views on request", async () => {
    status = connected(minutesAgo(1));
    const user = userEvent.setup();
    renderChannel();

    const table = await screen.findByRole("table");
    const firstTitle = () => within(within(table).getAllByRole("row")[1]!).getByText(/upload$/);
    expect(firstTitle()).toHaveTextContent("Quiet upload");

    await user.click(screen.getByRole("tab", { name: "Most viewed" }));

    expect(firstTitle()).toHaveTextContent("Breakout upload");
  });

  it("reads a 28-day zero as 'no analytics yet' when every upload is newer than the reported days", async () => {
    // A new channel: Analytics has reported up to 23 Sep, and both uploads came after.
    status = connected(minutesAgo(1), {
      ...SYNC,
      current_28_days: { views: 0, estimatedMinutesWatched: 0, averageViewDuration: 0, subscribersGained: 0 },
      previous_28_days: {},
      recent_videos: {
        rows: [
          { video_id: "aaaaaaaaaa1", title: "First upload", published_at: "2026-09-26T10:00:00Z", views: 310, likes: 4, comments: 0 },
          { video_id: "aaaaaaaaaa2", title: "Second upload", published_at: "2026-09-27T10:00:00Z", views: 122, likes: 1, comments: 0 },
        ],
      },
    });
    renderChannel();

    await screen.findByRole("heading", { name: "Studio Fixture Channel" });
    const views = document.querySelector('[data-stat="Views (28 days)"]') as HTMLElement;
    expect(within(views).getByText("No analytics yet")).toBeInTheDocument();
    expect(views).toHaveTextContent(/every upload in the last sync is newer/);
    expect(within(views).queryByText("0")).not.toBeInTheDocument();
  });

  it("keeps a real 28-day zero as zero when an upload is old enough to have been reported", async () => {
    status = connected(minutesAgo(1), {
      ...SYNC,
      current_28_days: { views: 0, estimatedMinutesWatched: 0, averageViewDuration: 0, subscribersGained: 0 },
      previous_28_days: {},
    });
    renderChannel();

    await screen.findByRole("heading", { name: "Studio Fixture Channel" });
    const views = document.querySelector('[data-stat="Views (28 days)"]') as HTMLElement;
    expect(within(views).getByText("0")).toBeInTheDocument();
    expect(within(views).queryByText("No analytics yet")).not.toBeInTheDocument();
  });

  it("treats an empty Analytics window as unavailable rather than zero", async () => {
    status = connected(minutesAgo(1), { ...SYNC, current_28_days: {}, previous_28_days: {} });
    renderChannel();

    expect(await screen.findByText(/YouTube Analytics returned no totals/)).toBeInTheDocument();
    expect(document.querySelector('[data-stat="Views (28 days)"]')).toBeNull();
    // Data API counts are still current and still shown.
    expect(screen.getByText("18.4K")).toBeInTheDocument();
  });

  it("says which parts of a sync failed instead of showing them as empty", async () => {
    status = connected(minutesAgo(1), {
      ...SYNC,
      channel: { ...SYNC.channel, subscribers: null },
      current_28_days: {},
      previous_28_days: {},
      recent_videos: { rows: [] },
      partial_failures: ["uploads", "analytics"],
    });
    renderChannel();

    expect(await screen.findByText(/YouTube Analytics could not be read during the last sync/)).toBeInTheDocument();
    expect(screen.getAllByText(/Uploads could not be read from YouTube/)).toHaveLength(2);
    expect(screen.queryByText(/No uploads were returned/)).not.toBeInTheDocument();
    // A hidden subscriber count is unavailable, not zero.
    const banner = screen.getByRole("heading", { name: "Studio Fixture Channel" }).closest("section") as HTMLElement;
    expect(within(banner).getByText("Unavailable")).toBeInTheDocument();
  });

  it("never starts a second refresh while one is already running", async () => {
    status = connected(minutesAgo(120));
    const session = newClient();
    // A refresh started from Settings that hasn't answered yet: both pages share its key.
    void session
      .getMutationCache()
      .build(session, { mutationKey: ["channel-refresh"], mutationFn: () => new Promise(() => {}) })
      .execute(undefined);
    renderChannel(session);

    await screen.findByRole("heading", { name: "Studio Fixture Channel" });
    expect(refreshCalls()).toBe(0);
    expect(screen.getAllByRole("button", { name: "Refreshing…" })[0]).toBeDisabled();
  });

  it("says when the sample has reached its largest size instead of an unavailable next step", async () => {
    status = connected(minutesAgo(1));
    fetchMock.mockImplementation(async (url: string, init?: RequestInit) => {
      const path = String(url);
      if (path === "/youtube/channel/status") return json(status);
      if (path === "/youtube/channel/refresh" && init?.method === "POST") return json(SYNC);
      if (path === "/api/learning/cohorts") {
        return json({ sample_size: 40, next_threshold: null, confidence_label: "Large sample (20+ videos)", learning_allowed: true });
      }
      if (path === "/api/published-videos") return json({ links: [], total: 0 });
      return json({});
    });
    renderChannel();

    // The tier describes sample size only; it never claims the evidence is strong.
    expect(await screen.findByText("Largest sample size reached")).toBeInTheDocument();
    expect(screen.getByText("Large sample (20+ videos)")).toBeInTheDocument();
    expect(screen.queryByText(/Unavailable\s*needed/)).not.toBeInTheDocument();
  });

  // `learning_summary` (feedback/channel_learning.py) for a cohort of Shorts with no pattern.
  const SHORT_A = {
    video_id: "aaaaaaaaaa1",
    title: "Quiet upload",
    views: 1_200,
    views_per_day: 1_107.7,
    views_per_covered_day: 1_107.7,
    comparison_measure: "window_total_views",
    comparison_value: 1_200,
    snapshot_window: "24h",
  };
  const NO_PATTERN_LEARNING = {
    sample_size: 45,
    compared_sample_size: 45,
    learning_allowed: true,
    comparison_measure: "window_total_views",
    comparison_measure_label: "total views in the completed window",
    pattern_found: false,
    best_videos: [],
    weakest_videos: [],
    recent_videos: [SHORT_A],
    examples_label: "recent videos, no reliable pattern",
    recommendation: "No linked-video pattern was applied: the leading three videos' lead is one chance alone produces.",
  };

  it("lists recent videos under the backend's own label, on the measure they were compared on", async () => {
    status = connected(minutesAgo(1), { ...SYNC, video_learning: NO_PATTERN_LEARNING });
    renderChannel();

    const examples = await screen.findByTestId("learning-examples");
    expect(examples).toHaveAttribute("data-examples", "recent");
    expect(screen.getByRole("heading", { name: "Recent linked videos" })).toBeInTheDocument();
    expect(screen.queryByRole("heading", { name: /leading/i })).not.toBeInTheDocument();
    expect(within(examples).getByTestId("examples-label")).toHaveTextContent(
      "Recent videos, no reliable pattern. Listed newest first, not by result: this is not a ranking.",
    );
    // A Short is compared on its window's total views, so that is the figure shown, not views per day.
    expect(examples).toHaveTextContent("1,200 total views in the completed window · 24h");
    expect(examples).not.toHaveTextContent(/views\/day|per day/);
  });

  it("lists the top of the compared videos under the backend's label, and calls nothing a winner", async () => {
    status = connected(minutesAgo(1), {
      ...SYNC,
      video_learning: {
        ...NO_PATTERN_LEARNING,
        top_videos: [{ ...SHORT_A, video_id: "top1", title: "Loud upload" }],
        top_videos_label: "top videos by views (no claim that anything they share caused it)",
      },
    });
    renderChannel();

    const lists = await screen.findAllByTestId("learning-examples");
    expect(lists.map((list) => list.getAttribute("data-examples"))).toEqual(["recent", "top"]);
    const top = lists[1]!;
    expect(screen.getByRole("heading", { name: "Top of the compared videos" })).toBeInTheDocument();
    expect(within(top).getByTestId("examples-label")).toHaveTextContent(
      "Top videos by views (no claim that anything they share caused it). Every sorted list has a top: this describes past videos, says nothing about why, and is not a forecast.",
    );
    expect(top).toHaveTextContent("Loud upload");
    for (const list of lists) expect(list).not.toHaveTextContent(/winning|winner|best.perform|formula|leading/i);
  });

  it("an older sync's best_videos are listed without the retired test's claim", async () => {
    status = connected(minutesAgo(1), {
      ...SYNC,
      video_learning: {
        ...NO_PATTERN_LEARNING,
        recent_videos: [],
        pattern_found: true,
        best_videos: [SHORT_A],
        examples_label: "leading videos: their lead passed the chance test",
      },
    });
    renderChannel();

    const examples = await screen.findByTestId("learning-examples");
    expect(examples).toHaveAttribute("data-examples", "top");
    expect(examples).not.toHaveTextContent(/leading|passed the chance test/i);
    expect(examples).toHaveTextContent("no claim that anything they share caused it");
  });

  it("shows no example videos when the sync carries none", async () => {
    status = connected(minutesAgo(1));
    renderChannel();
    await screen.findByText("Breakout upload");
    expect(screen.queryByTestId("learning-examples")).not.toBeInTheDocument();
  });

  it("asks for a reconnect when Google refused the saved sign-in, and dates the last sync", async () => {
    // Synced 7 Nov, refused since: the live case of an OAuth app in Testing mode.
    status = {
      ...connected("2026-11-07T04:30:00Z"),
      reconnect_required: true,
      auth_failed_at: "2026-11-08T05:00:00+00:00",
    };
    renderChannel();

    const notice = (await screen.findByRole("heading", { name: "Reconnect needed" })).closest("section") as HTMLElement;
    expect(within(notice).getByRole("link", { name: /Reconnect YouTube channel/ })).toHaveAttribute(
      "href",
      "/youtube/channel/connect?return_to=%2Fchannel",
    );
    expect(within(notice).getByText(/Google refused the saved YouTube sign-in on 8 Nov 2026/)).toBeInTheDocument();
    expect(within(notice).getByText(/from the last sync on 7 Nov 2026 and are not current/)).toBeInTheDocument();
    expect(within(notice).getByText(/probably in Testing mode/)).toHaveTextContent(/In production/);

    // The last sync's numbers stay, labelled as the last sync, never "Synced … ago".
    expect(screen.getByRole("heading", { name: "Studio Fixture Channel" })).toBeInTheDocument();
    expect(screen.getByText(/Last synced .* · not current/)).toBeInTheDocument();
    expect(screen.queryByText(/^Synced /)).not.toBeInTheDocument();
    // A refresh can only be refused again: none is offered or started.
    expect(screen.queryByRole("button", { name: "Refresh analytics" })).not.toBeInTheDocument();
    await new Promise((resolve) => setTimeout(resolve, 0));
    expect(refreshCalls()).toBe(0);
  });

  it("shows the reconnect notice instead of waiting for a first sync that cannot happen", async () => {
    status = { ...connected(minutesAgo(1)), latest_sync: null, reconnect_required: true, auth_failed_at: null };
    renderChannel();

    expect(await screen.findByRole("heading", { name: "Reconnect needed" })).toBeInTheDocument();
    expect(screen.getByText(/Google refused the saved YouTube sign-in, so/)).toBeInTheDocument();
    expect(screen.queryByText(/waiting for the first sync/)).not.toBeInTheDocument();
    expect(refreshCalls()).toBe(0);
  });

  it("refreshes a stale sync once per session", async () => {
    status = connected(minutesAgo(120));
    const session = newClient();
    const first = renderChannel(session);

    await waitFor(() => expect(refreshCalls()).toBe(1));

    first.unmount();
    renderChannel(session);
    await screen.findByRole("heading", { name: "Studio Fixture Channel" });
    expect(refreshCalls()).toBe(1);
  });
});
