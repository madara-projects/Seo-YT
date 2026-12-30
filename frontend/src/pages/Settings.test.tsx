import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter, Route, Routes, useLocation } from "react-router-dom";
import { toast } from "sonner";
import { ThemeProvider } from "@/lib/theme";
import SettingsPage from "./Settings";

const SETTINGS = {
  app: { name: "YouTube Win-Engine", version: "0.13.0", environment: "production" },
  database: {
    healthy: true as boolean,
    error: undefined as string | undefined,
    name: "win_engine.db",
    schema_version: 9,
    size_bytes: 839_680,
    counts: { packages: 3, ideas: 0, published_links: 0, performance_snapshots: 0 },
    last_backup_at: null,
  },
  providers: {
    gemini: {
      configured: true,
      model: "gemini-3.5-flash-lite",
      provider_health: { transient_failure_count: 0, cooldown_active: false, cooldown_remaining_seconds: 0 },
    },
    youtube_data_api: { configured: true, key_count: 1 },
    local_fallback: { available: true },
    redis: { configured: true },
  },
  // As `SnapshotCollector` reports it before its first run: zero counts, no finish time.
  collector: {
    state: "waiting",
    enabled: true,
    dry_run: true,
    last_finished_at: null as string | null,
    next_run_at: null as string | null,
    last_counts: { links: 0, windows: 0, captured: 0, failed: 0 },
  },
  youtube_quota: {
    available: true,
    quota_date: "2026-09-25",
    resets_at: "2026-09-26T07:00:00+00:00",
    limits: { search_calls_per_day: 100, units_per_day: 10000 },
    sources: [
      {
        source: "key1",
        label: "API key 1",
        search: { used: 3, limit: 100, remaining: 97 },
        default: { calls: 12, used: 12, limit: 10000, remaining: 9988 },
        analytics: { calls: 0 },
      },
      {
        source: "oauth",
        label: "Connected channel",
        search: { used: 0, limit: 100, remaining: 100 },
        default: { calls: 4, used: 4, limit: 10000, remaining: 9996 },
        analytics: { calls: 2 },
      },
    ],
    warnings: [] as string[],
  },
};

/** Settings status with its quota block replaced (or removed, as an older server sends it). */
function withQuota(youtube_quota: unknown) {
  return async (url: string) => {
    const path = String(url);
    if (path === "/api/settings/status") return json({ ...SETTINGS, youtube_quota });
    if (path === "/youtube/channel/status") return json(channel);
    return json({});
  };
}

async function quotaBlock() {
  return (await screen.findByText("YouTube quota today")).closest("[data-quota]") as HTMLElement;
}

const CLOUD = {
  state: "offline/pending",
  enabled: true,
  configured: true,
  device_id: "test-device",
  last_finished_at: "2026-09-24T08:12:22Z",
  next_run_at: "2026-09-24T08:13:22Z",
  last_error: "RuntimeError",
  last_counts: { pushed: 0, pulled: 0, failed: 1 },
  local_packages: 3,
  synced_packages: 0,
  pending_uploads: 3,
  conflicts_detected: 0,
  remote_packages: null,
};

let channel: Record<string, unknown>;
let fetchMock: ReturnType<typeof vi.fn>;
/** `GET /api/settings/description-footer`. */
let footer: Record<string, unknown>;
/** What `PUT /api/settings/description-footer` answers for a body. */
let saveFooter: (body: { footer: string }) => { ok: boolean; status: number; text: () => Promise<string> };

function json(body: unknown) {
  return { ok: true, status: 200, text: async () => JSON.stringify(body) };
}

function calls(method: string, path: string) {
  return fetchMock.mock.calls.filter(
    ([url, init]) => String(url) === path && (init?.method ?? "GET") === method,
  ).length;
}

function LocationProbe() {
  const location = useLocation();
  return <output data-testid="location">{`${location.pathname}${location.search}`}</output>;
}

function renderSettings(route = "/settings") {
  const queryClient = new QueryClient({
    defaultOptions: { queries: { retry: false }, mutations: { retry: false } },
  });
  return render(
    <QueryClientProvider client={queryClient}>
      <ThemeProvider>
        <MemoryRouter initialEntries={[route]}>
          <Routes>
            <Route
              path="/settings"
              element={
                <>
                  <SettingsPage />
                  <LocationProbe />
                </>
              }
            />
          </Routes>
        </MemoryRouter>
      </ThemeProvider>
    </QueryClientProvider>,
  );
}

beforeEach(() => {
  channel = { configured: true, connected: false, channel: null, latest_sync: null, setup_message: null };
  footer = { footer: "", updated_at: null, max_length: 1500 };
  saveFooter = ({ footer: text }) => json({ footer: text.trim(), updated_at: text.trim() ? "2026-12-14T07:00:00+00:00" : null, max_length: 1500 });
  fetchMock = vi.fn(async (url: string, init?: RequestInit) => {
    const path = String(url);
    const method = init?.method ?? "GET";
    if (path === "/api/settings/description-footer" && method === "GET") return json(footer);
    if (path === "/api/settings/description-footer" && method === "PUT") {
      return saveFooter(JSON.parse(String(init?.body)) as { footer: string });
    }
    if (path === "/youtube/channel/status") return json(channel);
    if (path === "/api/settings/status") return json(SETTINGS);
    if (path === "/api/cloud-sync/status") return json(CLOUD);
    if (path === "/health") return json({ status: "ok", version: "0.13.0", uptime_seconds: 3720, cache_ok: true });
    if (path === "/api/cloud-sync/run" && method === "POST") return json({ state: "healthy/idle" });
    if (path === "/youtube/channel/disconnect" && method === "POST") return json({ disconnected: true });
    if (path === "/diagnostics" && method === "POST") {
      return json({ youtube: { status: "ok", available_key_count: 1, active_key_index: 1, quota_date: "2026-09-24" } });
    }
    return json({});
  });
  vi.stubGlobal("fetch", fetchMock);
});

afterEach(() => {
  vi.unstubAllGlobals();
  document.documentElement.classList.remove("dark");
  localStorage.clear();
});

describe("SettingsPage", () => {
  it("shows every section and never runs the live YouTube check on its own", async () => {
    const user = userEvent.setup();
    renderSettings();

    expect(await screen.findByRole("heading", { name: "Settings", level: 1 })).toBeInTheDocument();
    for (const name of [
      "YouTube channel",
      "Cloud sync",
      "AI & data providers",
      "Local database",
      "Snapshot collector",
      "Appearance",
      "About",
    ]) {
      expect(screen.getByRole("heading", { name, level: 2 })).toBeInTheDocument();
    }
    expect(await screen.findByText("gemini-3.5-flash-lite")).toBeInTheDocument();
    // The live check spends real quota (1 unit), so it must wait for a click.
    expect(calls("POST", "/diagnostics")).toBe(0);

    await user.click(screen.getByRole("button", { name: "Run live check" }));

    expect(await screen.findByText("YouTube reachable")).toBeInTheDocument();
    // POST, so the server applies its cross-site guard and costly-request budget.
    expect(calls("POST", "/diagnostics")).toBe(1);
    expect(calls("GET", "/diagnostics")).toBe(0);
  });

  it("shows the review model and its thinking level only when the status endpoint names them", async () => {
    const withGemini = (gemini: Record<string, unknown>) => async (url: string) => {
      const path = String(url);
      if (path === "/api/settings/status") return json({ ...SETTINGS, providers: { ...SETTINGS.providers, gemini } });
      if (path === "/youtube/channel/status") return json(channel);
      return json({});
    };
    // As `gemini_client.diagnostics()` sends it when no separate review model is set.
    fetchMock.mockImplementation(withGemini({ ...SETTINGS.providers.gemini, review_model: "gemini-3.5-flash-lite" }));
    const same = renderSettings();
    const line = await screen.findByTestId("gemini-review-model");
    expect(line).toHaveTextContent(/^Review of the final copy: gemini-3\.5-flash-lite \(the same model\)$/);
    expect(line).not.toHaveTextContent(/thinking/i);
    same.unmount();

    // As `_gemini_status` (api/routes.py) sends it with a separate review model and a level.
    fetchMock.mockImplementation(
      withGemini({ ...SETTINGS.providers.gemini, review_model: "gemini-helium", review_thinking_level: "minimal" }),
    );
    const other = renderSettings();
    expect(await screen.findByTestId("gemini-review-model")).toHaveTextContent(
      /^Review of the final copy: gemini-helium · thinking level minimal$/,
    );
    other.unmount();

    // A level that is null (unset) is not shown as a level.
    fetchMock.mockImplementation(
      withGemini({ ...SETTINGS.providers.gemini, review_model: "gemini-helium", review_thinking_level: null }),
    );
    const unset = renderSettings();
    expect(await screen.findByTestId("gemini-review-model")).toHaveTextContent(/^Review of the final copy: gemini-helium$/);
    expect(screen.queryByTestId("gemini-review-thinking")).not.toBeInTheDocument();
    unset.unmount();

    // An older server, or Gemini not configured: the line is not invented.
    fetchMock.mockImplementation(withGemini({ ...SETTINGS.providers.gemini, review_model: null, review_thinking_level: null }));
    renderSettings();
    expect(await screen.findByText("gemini-3.5-flash-lite")).toBeInTheDocument();
    expect(screen.queryByTestId("gemini-review-model")).not.toBeInTheDocument();
  });

  it("shows today's YouTube quota per key and channel against the configured limits", async () => {
    renderSettings();

    const block = await quotaBlock();
    expect(within(block).getByText("API key 1")).toBeInTheDocument();
    expect(within(block).getByText("3 of 100 searches")).toBeInTheDocument();
    expect(within(block).getByText("97 left")).toBeInTheDocument();
    expect(within(block).getByText("12 of 10,000 units")).toBeInTheDocument();
    expect(within(block).getByText("9,988 left")).toBeInTheDocument();
    expect(within(block).getByRole("meter", { name: "API key 1 searches used" })).toHaveAttribute("aria-valuenow", "3");
    // The channel never searches, but its Analytics requests are counted.
    const channelCard = within(block).getByText("Connected channel").closest("li") as HTMLElement;
    expect(within(channelCard).getByText("Analytics calls")).toBeInTheDocument();
    expect(within(channelCard).getByText("2")).toBeInTheDocument();
    expect(within(channelCard).queryByText(/searches/)).not.toBeInTheDocument();
    expect(within(block).getByText(/Resets at midnight Pacific time/)).toBeInTheDocument();
    expect(within(block).getByText(/should match your quotas in Google Cloud Console/)).toBeInTheDocument();
    // Reading the counts costs nothing: no live check runs.
    expect(calls("POST", "/diagnostics")).toBe(0);
  });

  it("warns when a bucket nears its limit", async () => {
    const warning = "YouTube quota: API key 1 has used 92 of 100 searches today, 90% or more of its configured daily limit.";
    fetchMock.mockImplementation(
      withQuota({
        ...SETTINGS.youtube_quota,
        sources: [{ ...SETTINGS.youtube_quota.sources[0], search: { used: 92, limit: 100, remaining: 8 } }],
        warnings: [warning],
      }),
    );
    renderSettings();

    const block = await quotaBlock();
    expect(within(block).getByText(warning)).toBeInTheDocument();
    expect(within(block).getByText("92 of 100 searches")).toBeInTheDocument();
  });

  it("says the quota is unavailable, never 0, when it couldn't be read", async () => {
    fetchMock.mockImplementation(
      withQuota({ ...SETTINGS.youtube_quota, available: false, sources: [], warnings: [] }),
    );
    const { unmount } = renderSettings();

    let block = await quotaBlock();
    expect(within(block).getByText(/Unavailable/)).toBeInTheDocument();
    expect(within(block).queryByText(/of 100 searches/)).not.toBeInTheDocument();
    expect(within(block).queryByText("0")).not.toBeInTheDocument();
    unmount();

    // An older server sends no quota block at all.
    fetchMock.mockImplementation(withQuota(undefined));
    renderSettings();

    block = await quotaBlock();
    expect(within(block).getByText(/Unavailable/)).toBeInTheDocument();
    expect(within(block).queryByText(/Resets at midnight Pacific time ·/)).not.toBeInTheDocument();
  });

  it("shows the collector's counts only once a check has finished", async () => {
    const { unmount } = renderSettings();

    const panel = (await screen.findByRole("heading", { name: "Snapshot collector", level: 2 })).closest(
      "#settings-collector",
    ) as HTMLElement;
    // The backend's zero counts before the first run are not results.
    expect(await within(panel).findByText("Linked videos due")).toBeInTheDocument();
    expect(within(panel).getAllByText("Not run yet").length).toBeGreaterThanOrEqual(3);
    expect(within(panel).queryByText("0")).not.toBeInTheDocument();
    unmount();

    fetchMock.mockImplementation(async (url: string) =>
      String(url) === "/api/settings/status"
        ? json({
            ...SETTINGS,
            collector: {
              ...SETTINGS.collector,
              state: "healthy/idle",
              last_finished_at: "2026-09-24T08:00:00Z",
              last_counts: { links: 2, windows: 3, captured: 0, failed: 0 },
            },
          })
        : json({}),
    );
    renderSettings();

    const after = (await screen.findByRole("heading", { name: "Snapshot collector", level: 2 })).closest(
      "#settings-collector",
    ) as HTMLElement;
    expect(await within(after).findByText("2")).toBeInTheDocument();
    // A finished run's zero is a real zero.
    expect(within(after).getByText("0 · 0")).toBeInTheDocument();
  });

  it("offers to connect a channel and return to Settings afterwards", async () => {
    renderSettings();

    const connect = await screen.findByRole("link", { name: /Connect YouTube channel/ });
    expect(connect).toHaveAttribute(
      "href",
      "/youtube/channel/connect?return_to=%2Fsettings",
    );
    expect(screen.getByText("youtube.readonly")).toBeInTheDocument();
    expect(screen.getByText("yt-analytics.readonly")).toBeInTheDocument();
  });

  it("names the setup variables when OAuth is not configured", async () => {
    channel = {
      configured: false,
      connected: false,
      channel: null,
      latest_sync: null,
      setup_message: "Add YouTube OAuth client credentials and an encryption key to .env to connect your channel.",
    };
    renderSettings();

    expect(await screen.findByText("YouTube OAuth is not set up")).toBeInTheDocument();
    expect(screen.getByText("WIN_ENGINE_YOUTUBE_OAUTH_CLIENT_ID")).toBeInTheDocument();
    expect(screen.getByText("WIN_ENGINE_OAUTH_TOKEN_ENCRYPTION_KEY")).toBeInTheDocument();
    expect(screen.queryByRole("link", { name: /Connect YouTube channel/ })).not.toBeInTheDocument();
  });

  it("asks for confirmation before disconnecting, and only then calls the API", async () => {
    channel = {
      configured: true,
      connected: true,
      channel: { id: "UCfixture00000000000001", title: "Studio Fixture Channel", connected_at: "2026-09-01T00:00:00Z" },
      latest_sync: { synced_at: "2026-09-24T08:00:00Z", data: {} },
      setup_message: null,
    };
    const user = userEvent.setup();
    renderSettings();

    await user.click(await screen.findByRole("button", { name: "Disconnect" }));
    const dialog = await screen.findByRole("dialog");
    expect(within(dialog).getByText(/Saved packages, video links and past syncs are kept/)).toBeInTheDocument();
    expect(calls("POST", "/youtube/channel/disconnect")).toBe(0);

    await user.click(within(dialog).getByRole("button", { name: "Disconnect" }));

    await waitFor(() => expect(calls("POST", "/youtube/channel/disconnect")).toBe(1));
  });

  it("reports a failed cloud attempt honestly and syncs on request", async () => {
    const user = userEvent.setup();
    renderSettings();

    // A driver error arrives as a bare class name; its message stays on the server.
    expect(await screen.findByText(/The last attempt failed/)).toBeInTheDocument();
    expect(screen.getByText("RuntimeError")).toBeInTheDocument();
    expect(screen.getByText("Offline · changes queued")).toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: "Sync now" }));

    await waitFor(() => expect(calls("POST", "/api/cloud-sync/run")).toBe(1));
  });

  it("shows a configuration fault in plain words and explains the backoff", async () => {
    Object.assign(CLOUD, {
      last_error:
        "CA certificate not found at /runtime/secrets/aiven-ca.pem inside the container; check WIN_ENGINE_CLOUD_SYNC_SSL_CA_PATH against the volume mount.",
      consecutive_failures: 4,
    });
    try {
      renderSettings();

      expect(await screen.findByText(/CA certificate not found at \/runtime\/secrets/)).toBeInTheDocument();
      expect(screen.getByText(/4 attempts in a row have failed/)).toBeInTheDocument();
    } finally {
      Object.assign(CLOUD, { last_error: "RuntimeError", consecutive_failures: undefined });
    }
  });

  it("announces an OAuth return once and removes it from the URL", async () => {
    renderSettings("/settings?youtube=error&reason=access_denied");

    expect(
      await screen.findByText(
        "Access was declined on the Google consent screen, so nothing was connected.",
      ),
    ).toBeInTheDocument();
    await waitFor(() => expect(screen.getByTestId("location")).toHaveTextContent(/^\/settings$/));
  });

  it("explains why the server could not finish a connection", async () => {
    renderSettings("/settings?youtube=error&reason=missing_scopes");

    expect(await screen.findByText(/Both permissions are needed/)).toBeInTheDocument();
  });

  it("reports a sync that couldn't reach the cloud as a warning, not a success", async () => {
    const warning = vi.spyOn(toast, "warning");
    const success = vi.spyOn(toast, "success");
    fetchMock.mockImplementation(async (url: string, init?: RequestInit) => {
      const path = String(url);
      if (path === "/api/cloud-sync/run" && init?.method === "POST") return json({ state: "offline/pending" });
      if (path === "/api/cloud-sync/status") return json(CLOUD);
      if (path === "/api/settings/status") return json(SETTINGS);
      if (path === "/youtube/channel/status") return json(channel);
      return json({});
    });
    const user = userEvent.setup();
    renderSettings();

    await user.click(await screen.findByRole("button", { name: "Sync now" }));

    await waitFor(() => expect(warning).toHaveBeenCalledWith(expect.stringMatching(/couldn't finish/)));
    expect(success).not.toHaveBeenCalled();
    warning.mockRestore();
    success.mockRestore();
  });

  it("shows the database's real state and never a count it couldn't read", async () => {
    Object.assign(SETTINGS.database, { healthy: false, error: "OperationalError", schema_version: null, counts: null });
    try {
      renderSettings();

      expect(await screen.findByText("Error")).toBeInTheDocument();
      expect(screen.getByText("OperationalError")).toBeInTheDocument();
      expect(screen.getByText(/Schema unavailable/)).toBeInTheDocument();
      expect(screen.queryByText(/^v0/)).not.toBeInTheDocument();
    } finally {
      Object.assign(SETTINGS.database, {
        healthy: true,
        error: undefined,
        schema_version: 9,
        counts: { packages: 3, ideas: 0, published_links: 0, performance_snapshots: 0 },
      });
    }
  });

  it("confirms a claimed connection with the server before announcing it", async () => {
    channel = {
      configured: true,
      connected: true,
      channel: { id: "UCfixture00000000000001", title: "Studio Fixture Channel" },
      latest_sync: null,
      setup_message: null,
    };
    renderSettings("/settings?youtube=connected");

    expect(await screen.findByText("YouTube channel connected with read-only access.")).toBeInTheDocument();
    await waitFor(() => expect(screen.getByTestId("location")).toHaveTextContent(/^\/settings$/));
  });

  it("does not believe a link that claims a connection the server doesn't have", async () => {
    renderSettings("/settings?youtube=connected");

    expect(await screen.findByText(/no connected channel/)).toBeInTheDocument();
    expect(screen.queryByText("YouTube channel connected with read-only access.")).not.toBeInTheDocument();
  });

  it("never repeats text from the link as the reason", async () => {
    renderSettings("/settings?youtube=error&reason=Your%20account%20was%20suspended");

    expect(
      await screen.findByText("YouTube connection failed. Nothing was changed; try connecting again."),
    ).toBeInTheDocument();
    expect(screen.queryByText(/suspended/)).not.toBeInTheDocument();
  });

  it("moves through the themes with the arrow keys, as one tab stop", async () => {
    const user = userEvent.setup();
    renderSettings();

    const system = await screen.findByRole("radio", { name: "System" });
    expect(system).toHaveAttribute("tabindex", "0");
    expect(screen.getByRole("radio", { name: "Light" })).toHaveAttribute("tabindex", "-1");

    system.focus();
    await user.keyboard("{ArrowRight}");
    const light = screen.getByRole("radio", { name: "Light" });
    expect(light).toHaveAttribute("aria-checked", "true");
    expect(light).toHaveFocus();
  });

  it("switches the theme from the appearance picker", async () => {
    const user = userEvent.setup();
    renderSettings();

    const dark = await screen.findByRole("radio", { name: "Dark" });
    await user.click(dark);

    expect(dark).toHaveAttribute("aria-checked", "true");
    expect(document.documentElement.classList.contains("dark")).toBe(true);

    await user.click(screen.getByRole("radio", { name: "Light" }));
    expect(document.documentElement.classList.contains("dark")).toBe(false);
  });

  it("shows a refused sign-in as Reconnect needed, with the way to connect again", async () => {
    channel = {
      configured: true,
      connected: true,
      reconnect_required: true,
      auth_failed_at: "2026-11-07T04:30:00+00:00",
      channel: { id: "UCfixture00000000000001", title: "Kind of Lost", connected_at: "2026-10-31T00:00:00Z" },
      latest_sync: { synced_at: "2026-11-07T00:00:00Z", data: {} },
      setup_message: null,
    };
    renderSettings();

    const panel = (await screen.findByRole("heading", { name: "YouTube channel", level: 2 })).closest(
      "#settings-channel",
    ) as HTMLElement;
    // The chip in the panel's header, then the notice with the way to connect again.
    expect(await within(panel).findByText("Reconnect needed", { selector: "span" })).toBeInTheDocument();
    // A stored token Google refused is not a connection, so the chip never says Connected.
    expect(within(panel).queryByText("Connected", { selector: "span" })).not.toBeInTheDocument();
    expect(within(panel).getByRole("link", { name: /Reconnect YouTube channel/ })).toHaveAttribute(
      "href",
      "/youtube/channel/connect?return_to=%2Fsettings",
    );
    expect(within(panel).getByText(/If this happens every week/)).toHaveTextContent(/Testing/);
    expect(within(panel).getByText(/If this happens every week/)).toHaveTextContent(/In production/);
    // A refresh would only be refused again.
    expect(within(panel).queryByRole("button", { name: "Refresh analytics" })).not.toBeInTheDocument();
  });

  it("takes the reconnect state from the settings status when the channel status hasn't caught up", async () => {
    channel = {
      configured: true,
      connected: true,
      channel: { id: "UCfixture00000000000001", title: "Kind of Lost", connected_at: "2026-10-31T00:00:00Z" },
      latest_sync: null,
      setup_message: null,
    };
    fetchMock.mockImplementation(async (url: string) => {
      const path = String(url);
      if (path === "/youtube/channel/status") return json(channel);
      if (path === "/api/settings/status") {
        return json({
          ...SETTINGS,
          youtube_oauth: { configured: true, connected: true, reconnect_required: true, auth_failed_at: null },
          collector: { ...SETTINGS.collector, state: "reconnect_required", dry_run: false },
        });
      }
      return json({});
    });
    renderSettings();

    const channelPanel = (await screen.findByRole("heading", { name: "YouTube channel", level: 2 })).closest(
      "#settings-channel",
    ) as HTMLElement;
    expect(await within(channelPanel).findByText("Reconnect needed", { selector: "span" })).toBeInTheDocument();
    expect(within(channelPanel).getByRole("link", { name: /Reconnect YouTube channel/ })).toBeInTheDocument();
    const collector = screen.getByRole("heading", { name: "Snapshot collector", level: 2 }).closest(
      "#settings-collector",
    ) as HTMLElement;
    expect(await within(collector).findByText("Waiting for reconnect")).toBeInTheDocument();
    expect(within(collector).getByText(/no snapshots are collected until the channel is connected again/)).toBeInTheDocument();
  });
});

const CREDIT =
  'Piano: "Salamander Grand Piano V3" by Alexander Holm, licensed under CC BY 3.0 (https://creativecommons.org/licenses/by/3.0/)';

async function footerField() {
  return (await screen.findByRole("textbox", { name: "Description footer" })) as HTMLTextAreaElement;
}

describe("Description footer", () => {
  it("loads the saved footer, counts it and saves an edit", async () => {
    footer = { footer: CREDIT, updated_at: "2026-12-14T06:00:00+00:00", max_length: 1500 };
    const user = userEvent.setup();
    renderSettings();

    const field = await footerField();
    await waitFor(() => expect(field.value).toBe(CREDIT));
    expect(screen.getByText("Added to the end of every description you copy. It isn't part of the accuracy and rules check.")).toBeInTheDocument();
    expect(screen.getByTestId("footer-count")).toHaveTextContent(`${CREDIT.length} / 1,500 characters`);
    // Nothing to save until the text changes.
    const save = screen.getByRole("button", { name: "Save footer" });
    expect(save).toBeDisabled();

    await user.type(field, "{Enter}Subscribe for more.");
    expect(screen.getByText("Unsaved changes")).toBeInTheDocument();
    await user.click(save);

    await waitFor(() => expect(calls("PUT", "/api/settings/description-footer")).toBe(1));
    const put = fetchMock.mock.calls.find(([url, init]) => String(url) === "/api/settings/description-footer" && init?.method === "PUT");
    expect(JSON.parse(String(put?.[1]?.body))).toEqual({ footer: `${CREDIT}\nSubscribe for more.` });
    expect(await screen.findByText("Saved")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Save footer" })).toBeDisabled();
  });

  it("shows the saved, normalised text after a save", async () => {
    saveFooter = () => json({ footer: "Music: ‹3 by me", updated_at: "2026-12-14T07:00:00+00:00", max_length: 1500 });
    const user = userEvent.setup();
    renderSettings();

    const field = await footerField();
    await user.type(field, "  Music: <3 by me  ");
    await user.click(screen.getByRole("button", { name: "Save footer" }));

    // YouTube refuses "<" and ">"; the field shows what the server kept.
    await waitFor(() => expect(field.value).toBe("Music: ‹3 by me"));
    expect(screen.getByText("In use")).toBeInTheDocument();
  });

  it("refuses to save a footer over the limit, counting as the server counts", async () => {
    footer = { footer: "", updated_at: null, max_length: 10 };
    const user = userEvent.setup();
    renderSettings();

    const field = await footerField();
    expect(screen.getByText("Not set")).toBeInTheDocument();
    await user.type(field, "Subscribe!");
    expect(screen.getByTestId("footer-count")).toHaveTextContent("10 / 10 characters");
    expect(screen.getByRole("button", { name: "Save footer" })).toBeEnabled();

    await user.type(field, "!");
    expect(screen.getByTestId("footer-count")).toHaveTextContent("11 / 10 characters · 1 over the limit");
    expect(field).toHaveAttribute("aria-invalid", "true");
    expect(screen.getByRole("button", { name: "Save footer" })).toBeDisabled();
    expect(calls("PUT", "/api/settings/description-footer")).toBe(0);
  });

  it("reports a refused save and keeps the text to fix", async () => {
    saveFooter = () => ({
      ok: false,
      status: 422,
      text: async () =>
        JSON.stringify({
          error: {
            code: "validation_error",
            message: "footer: Keep the footer to 1,500 characters or fewer; this one has 1,501.",
            request_id: "req-footer",
          },
        }),
    });
    const user = userEvent.setup();
    renderSettings();

    const field = await footerField();
    await user.type(field, "Subscribe for more.");
    await user.click(screen.getByRole("button", { name: "Save footer" }));

    expect(await screen.findByRole("alert")).toHaveTextContent(
      "footer: Keep the footer to 1,500 characters or fewer; this one has 1,501. Request ID: req-footer",
    );
    expect(field.value).toBe("Subscribe for more.");
    expect(screen.getByRole("button", { name: "Save footer" })).toBeEnabled();

    // The message is about the text before the next edit.
    await user.type(field, "!");
    expect(screen.queryByRole("alert")).not.toBeInTheDocument();
  });

  it("clears the footer when saved empty", async () => {
    footer = { footer: CREDIT, updated_at: "2026-12-14T06:00:00+00:00", max_length: 1500 };
    const user = userEvent.setup();
    renderSettings();

    const field = await footerField();
    await waitFor(() => expect(field.value).toBe(CREDIT));
    await user.clear(field);
    await user.click(screen.getByRole("button", { name: "Save footer" }));

    await waitFor(() => expect(calls("PUT", "/api/settings/description-footer")).toBe(1));
    expect(await screen.findByText("Not set")).toBeInTheDocument();
  });
});
