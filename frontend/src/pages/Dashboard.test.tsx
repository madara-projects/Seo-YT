import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { render, screen, within } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter } from "react-router-dom";
import DashboardPage from "./Dashboard";

let fetchMock: ReturnType<typeof vi.fn>;

function json(body: unknown, status = 200) {
  return { ok: status < 400, status, text: async () => JSON.stringify(body) };
}

function renderDashboard() {
  const queryClient = new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } });
  return render(
    <QueryClientProvider client={queryClient}>
      <MemoryRouter initialEntries={["/"]}>
        <DashboardPage />
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

beforeEach(() => {
  fetchMock = vi.fn(async (url: string) => {
    if (String(url) === "/api/history") {
      return json({ error: { code: "database_unavailable", message: "The database is unavailable.", request_id: "req-5" } }, 503);
    }
    if (String(url) === "/api/learning/cohorts") {
      return json({ sample_size: 0, next_threshold: 5, confidence_label: "Collecting evidence", learning_allowed: false });
    }
    return json({});
  });
  vi.stubGlobal("fetch", fetchMock);
});

afterEach(() => vi.unstubAllGlobals());

describe("DashboardPage", () => {
  it("doesn't turn a failed summary into facts about the channel or the library", async () => {
    renderDashboard();

    expect(await screen.findByText("The database is unavailable.")).toBeInTheDocument();
    // Nothing is known about the connection or the saved packages.
    expect(screen.queryByText("Not connected")).not.toBeInTheDocument();
    expect(screen.queryByText(/No saved packages yet/)).not.toBeInTheDocument();
    expect(screen.queryByText(/No scored titles yet/)).not.toBeInTheDocument();
    expect(screen.queryByText(/No retention assessments/)).not.toBeInTheDocument();
    expect(screen.queryByRole("region", { name: "Key numbers" })).not.toBeInTheDocument();
    expect(screen.getByText(/Channel status is unavailable/)).toBeInTheDocument();
    expect(screen.getByText("Recent packages are unavailable right now.")).toBeInTheDocument();
    expect(screen.getByText("Scored titles are unavailable right now.")).toBeInTheDocument();
  });

  it("captions the wording-score rankings with the backend's own sentence on what they are", async () => {
    // `HistoryStore.learning_summary`: the angle and title lists are ranked by the wording heuristic.
    const note =
      "Angles and titles are ranked by this tool's title-wording score, which is computed from wording only, never from views. It is not a record of what performed on your channel.";
    fetchMock.mockImplementation(async (url: string) => {
      if (String(url) === "/api/history") {
        return json({
          scorecard: { total_runs: 6, avg_title_wording_score: 7.2 },
          learning: {
            basis: "wording_heuristic_ranking",
            performance_evidence: false,
            ranking_note: note,
            angle_effectiveness: [
              { content_angle: "Story", run_count: 4, avg_title_score: 7.9, avg_title_wording_score: 7.9 },
              { content_angle: "Review", run_count: 2, avg_title_score: 6.1, avg_title_wording_score: 6.1 },
            ],
            winning_titles: [{ title: "Three Morning Habits", title_score: 8.4, title_wording_score: 8.4, opportunity_label: "WORKABLE" }],
          },
        });
      }
      return json({});
    });
    renderDashboard();

    expect(await screen.findByTestId("title-ranking-note")).toHaveTextContent(note);
    expect(screen.getByTestId("angle-ranking-note")).toHaveTextContent(note);
    expect(screen.getByText("8.4 / 10")).toBeInTheDocument();
    // Nothing on the page calls these titles or angles winners.
    expect(document.body.textContent).not.toMatch(/winning|best performing|top performing/i);
  });

  it("says which saved packages the averages cover when the backend sends runs_scope_note, and nothing when it does not", async () => {
    const scope =
      "Averages cover every package saved in this tool, whichever channel it was for. They compare wording scores only; no published video's result is read.";
    const summary = (extra: Record<string, unknown>) => ({
      scorecard: { total_runs: 6, avg_title_wording_score: 7.2, avg_opportunity_score: 41, ...extra },
      learning: { basis: "wording_heuristic_ranking", performance_evidence: false, angle_effectiveness: [], winning_titles: [] },
    });
    fetchMock.mockImplementation(async (url: string) =>
      String(url) === "/api/history" ? json(summary({ runs_scope: "all_saved_packages", runs_scope_note: scope })) : json({}),
    );
    const first = renderDashboard();
    expect(await screen.findByTestId("runs-scope-note")).toHaveTextContent(scope);
    first.unmount();

    fetchMock.mockImplementation(async (url: string) => (String(url) === "/api/history" ? json(summary({})) : json({})));
    renderDashboard();
    await screen.findByRole("region", { name: "Key numbers" });
    expect(screen.queryByTestId("runs-scope-note")).not.toBeInTheDocument();
  });

  it("says a reconnect is needed instead of presenting the last sync as a healthy connection", async () => {
    const syncedAt = "2026-11-07T04:30:00Z";
    fetchMock.mockImplementation(async (url: string) => {
      const path = String(url);
      if (path === "/api/history") {
        return json({
          scorecard: { total_runs: 3 },
          learning: {},
          owned_performance: {
            channel: { id: "UC-owner", title: "Kind of Lost" },
            subscribers: 1_200,
            lifetime_views: 90_000,
            latest_sync: {
              synced_at: syncedAt,
              current_28_days: { views: 4_321, estimatedMinutesWatched: 600 },
              partial_failures: [],
            },
          },
        });
      }
      if (path === "/youtube/channel/status") {
        return json({
          configured: true,
          connected: true,
          reconnect_required: true,
          auth_failed_at: "2026-11-08T05:00:00+00:00",
          channel: { id: "UC-owner", title: "Kind of Lost" },
          latest_sync: null,
        });
      }
      return json({});
    });
    renderDashboard();

    expect(await screen.findByText("Reconnect needed")).toBeInTheDocument();
    expect(screen.queryByText("Connected")).not.toBeInTheDocument();
    expect(screen.getByRole("link", { name: /Reconnect channel/ })).toHaveAttribute(
      "href",
      "/youtube/channel/connect?return_to=%2Fchannel",
    );
    expect(screen.getByText(/Google refused the saved sign-in, so nothing is syncing/)).toBeInTheDocument();

    // The last sync's figures are dated and marked, never "synced … ago".
    const views = within(document.querySelector('[data-stat="Views (28 days)"]') as HTMLElement);
    expect(views.getByText((4_321).toLocaleString())).toBeInTheDocument();
    expect(views.getByText("Last sync")).toBeInTheDocument();
    expect(views.getByText(/from the last sync on 7 Nov 2026\. Not current/)).toBeInTheDocument();
    const watch = within(document.querySelector('[data-stat="Estimated watch time"]') as HTMLElement);
    expect(watch.getByText(/Not current: reconnect the channel/)).toBeInTheDocument();
    expect(document.body.textContent).not.toMatch(/synced \d+ mo ago/i);
  });
});
