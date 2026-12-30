import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import VideoCheckPage from "./VideoCheck";

const VIDEO_ID = "abcDEF12345";
const LINK = `https://youtube.com/shorts/${VIDEO_ID}?feature=share`;

const HELP_TAGS = "https://support.google.com/youtube/answer/146402";
const HELP_TITLES = "https://support.google.com/youtube/answer/12948449";

/** The response contract, with findings deliberately out of reading order. */
const REPORT = {
  video: {
    id: VIDEO_ID,
    title: "Some people leave quietly",
    description: "A line about letting go.\n#quotes #shorts",
    tags: ["yt", "shorts", "new york"],
    hashtags: ["#quotes", "shorts"],
    published_at: "2026-12-23T13:00:00Z",
    age_hours: 20.4,
    duration_seconds: 27,
    is_short: true,
    category: "People & Blogs",
    audio_language: "en",
    text_language: "ta",
    captions: false,
    views: 12,
    likes: 1,
    comments: 0,
  },
  channel: {
    title: "Quiet Lines",
    subscribers: 3,
    video_count: 41,
    description_present: true,
    country: "IN",
    keywords_present: false,
  },
  findings: [
    { id: "f-ok", severity: "ok", title: "Title is within 100 characters", detail: "The title is 25 characters.", source: HELP_TITLES },
    { id: "f-info", severity: "info", title: "Tags are a minor field", detail: "YouTube says tags play a minimal part in discovery.", source: "" },
    { id: "f-improve", severity: "improve", title: "Title and audio languages differ", detail: "The title language is Tamil and the audio language is English.", source: "YouTube Help: video language" },
    { id: "f-problem", severity: "problem", title: "A tag is repeated", detail: "Repeated tags are dropped.", source: HELP_TAGS },
    { id: "f-odd", severity: "note", title: "An unlisted severity", detail: "Shown as background.", source: null },
  ],
  too_early: true,
  unknowable: ["How often the Short was shown in the feed", "How many viewers stayed to watch"],
  checked_at: "2026-12-24T09:30:00Z",
};

// The server's own order: what breaks a rule, YouTube's guidance, other facts, then what is fine.
const GROUP_HEADINGS = [
  "Problems (break a YouTube rule or limit)",
  "Worth improving (YouTube's own guidance)",
  "Good to know",
  "Fine as it is",
];

const MESSAGE_422 =
  "That is not a YouTube video link or ID. Paste a link such as https://youtube.com/shorts/… or the 11-character video ID.";
const MESSAGE_404 = "YouTube has no public video for that link. It may be private, deleted or mistyped.";
const MESSAGE_QUOTA =
  "Today's YouTube API quota is used up, so the video could not be read. Try again after the quota resets (midnight Pacific Time).";
const MESSAGE_RATE_LIMIT =
  "Too many requests were sent to this app in a short time, so this one was not run. Wait a moment, then try again. This is the app's own request limit, not YouTube's daily quota.";

type FetchResult = { ok: boolean; status: number; text: () => Promise<string> };

let fetchMock: ReturnType<typeof vi.fn>;
let respond: (body: unknown) => FetchResult | Promise<FetchResult>;

function json(body: unknown, status = 200): FetchResult {
  return { ok: status < 400, status, text: async () => JSON.stringify(body) };
}

function checks() {
  return fetchMock.mock.calls.filter(([url]) => String(url) === "/api/video-check");
}

function newClient() {
  return new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } });
}

function renderPage(queryClient = newClient()) {
  return render(
    <QueryClientProvider client={queryClient}>
      <MemoryRouter initialEntries={["/video-check"]}>
        <Routes>
          <Route path="/video-check" element={<VideoCheckPage />} />
        </Routes>
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

async function check(text = LINK) {
  const user = userEvent.setup();
  await user.type(screen.getByLabelText("YouTube link or video ID"), text);
  await user.click(screen.getByRole("button", { name: "Check video" }));
  return user;
}

/** Holds the check open until the returned function is called. */
function holdCheck(body: unknown = REPORT) {
  let release: () => void = () => {};
  respond = () =>
    new Promise<FetchResult>((resolve) => {
      release = () => resolve(json(body));
    });
  return () => release();
}

beforeEach(() => {
  respond = () => json(REPORT);
  fetchMock = vi.fn(async (url: string, init?: RequestInit) => {
    if (String(url) === "/api/video-check" && init?.method === "POST") {
      return respond(JSON.parse(String(init.body)));
    }
    return json({});
  });
  vi.stubGlobal("fetch", fetchMock);
});

afterEach(() => vi.unstubAllGlobals());

describe("VideoCheckPage", () => {
  it("starts empty, spends nothing, and keeps the button off until something is typed", async () => {
    renderPage();

    expect(screen.getByRole("heading", { level: 1, name: "Video check" })).toBeInTheDocument();
    expect(screen.getAllByRole("heading", { level: 1 })).toHaveLength(1);
    expect(screen.getByText("Paste a published video's link")).toBeInTheDocument();
    expect(
      screen.getByText("Works for any public YouTube video or Short, yours or not. It reads public data only."),
    ).toBeInTheDocument();
    expect(
      screen.getByText("Uses public YouTube data only (a few quota units). Read-only: nothing on YouTube is changed."),
    ).toBeInTheDocument();

    const input = screen.getByLabelText("YouTube link or video ID");
    const button = screen.getByRole("button", { name: "Check video" });
    expect(button).toBeDisabled();
    expect(input).toHaveAccessibleDescription(/11-character video ID.*Read-only: nothing on YouTube is changed\./);

    const user = userEvent.setup();
    await user.type(input, "   ");
    expect(button).toBeDisabled();
    await user.keyboard("{Enter}");

    await user.type(input, "abc");
    expect(button).toBeEnabled();
    expect(fetchMock).not.toHaveBeenCalled();
  });

  it("posts the trimmed link once and shows the video's public facts", async () => {
    renderPage();
    await check(`  ${LINK}  `);

    const title = await screen.findByRole("link", { name: "Some people leave quietly (opens in a new tab)" });
    expect(title).toHaveAttribute("href", `https://www.youtube.com/watch?v=${VIDEO_ID}`);
    expect(title).toHaveAttribute("target", "_blank");
    expect(title).toHaveAttribute("rel", "noreferrer");

    expect(checks()).toHaveLength(1);
    const [, init] = checks()[0] as [string, RequestInit];
    expect(init.method).toBe("POST");
    expect(JSON.parse(String(init.body))).toEqual({ url: LINK });

    expect(screen.getByText("Quiet Lines · 20 hours old")).toBeInTheDocument();
    expect(screen.getByText("Short")).toBeInTheDocument();
    expect(screen.getByText("Public counts")).toBeInTheDocument();
    expect(
      screen.getByText(
        "A public view on a Short counts each time it starts to play, so it means 'shown and started', not 'watched'.",
      ),
    ).toBeInTheDocument();

    const fact = (label: string) => screen.getByText(label).parentElement as HTMLElement;
    expect(fact("Views")).toHaveTextContent("Views12");
    expect(fact("Likes")).toHaveTextContent("Likes1");
    // A measured zero is a zero; only a missing count is "Unavailable".
    expect(fact("Comments")).toHaveTextContent("Comments0");
    expect(fact("Duration")).toHaveTextContent("0:27");
    expect(fact("Category")).toHaveTextContent("People & Blogs");
    expect(fact("Audio language")).toHaveTextContent("English (en)");
    expect(fact("Title language")).toHaveTextContent("Tamil (ta)");
    expect(fact("Captions")).toHaveTextContent("CaptionsNo");
    expect(fact("Subscribers")).toHaveTextContent("Subscribers3");
    expect(fact("Videos on the channel")).toHaveTextContent("41");
    expect(fact("Channel description present")).toHaveTextContent("Yes");
    expect(fact("Channel keywords present")).toHaveTextContent("No");
    expect(fact("Country")).toHaveTextContent("IN");

    const tags = within(screen.getByRole("list", { name: "Tags on this video" })).getAllByRole("listitem");
    expect(tags.map((tag) => tag.textContent)).toEqual(["yt", "shorts", "new york"]);
    // 2 + 6 + 8 characters, 2 separators, and 2 more for the tag with a space.
    expect(screen.getByText("20 of 500")).toBeInTheDocument();
    const hashtags = within(screen.getByRole("list", { name: "Hashtags on this video" })).getAllByRole("listitem");
    expect(hashtags.map((tag) => tag.textContent)).toEqual(["#quotes", "#shorts"]);

    expect(screen.getByText(/^Checked 24 Dec 2026, 03:00 pm IST$/i)).toBeInTheDocument();
    expect(screen.queryByText("Paste a published video's link")).not.toBeInTheDocument();
  });

  it("groups findings by severity in reading order, each with its source", async () => {
    renderPage();
    await check();
    await screen.findByRole("region", { name: GROUP_HEADINGS[0] });

    const headings = screen.getAllByRole("heading", { level: 2 }).map((heading) => heading.textContent);
    expect(headings.filter((heading) => GROUP_HEADINGS.includes(String(heading)))).toEqual(GROUP_HEADINGS);

    const problems = within(screen.getByRole("region", { name: GROUP_HEADINGS[0] }));
    expect(problems.getByRole("heading", { level: 3, name: "A tag is repeated" })).toBeInTheDocument();
    expect(problems.getByText("Repeated tags are dropped.")).toBeInTheDocument();
    expect(problems.getByText("1 finding")).toBeInTheDocument();
    const problemSource = problems.getByRole("link", { name: "Source (opens in a new tab)" });
    expect(problemSource).toHaveAttribute("href", HELP_TAGS);
    expect(problemSource).toHaveAttribute("target", "_blank");
    expect(problemSource).toHaveAttribute("rel", "noreferrer");
    expect(problemSource).toHaveAccessibleDescription("A tag is repeated");

    // A source that is not a web address is shown as text, never as a link.
    const improve = within(screen.getByRole("region", { name: GROUP_HEADINGS[1] }));
    expect(improve.getByRole("heading", { level: 3, name: "Title and audio languages differ" })).toBeInTheDocument();
    expect(improve.getByText("Source: YouTube Help: video language")).toBeInTheDocument();
    expect(improve.queryByRole("link")).not.toBeInTheDocument();

    const fine = within(screen.getByRole("region", { name: "Fine as it is" }));
    expect(fine.getByRole("link", { name: "Source (opens in a new tab)" })).toHaveAttribute("href", HELP_TITLES);

    // No source, no "Source"; an unknown severity lands under "Good to know".
    const background = within(screen.getByRole("region", { name: "Good to know" }));
    expect(background.getByRole("heading", { level: 3, name: "Tags are a minor field" })).toBeInTheDocument();
    expect(background.getByRole("heading", { level: 3, name: "An unlisted severity" })).toBeInTheDocument();
    expect(background.getByText("2 findings")).toBeInTheDocument();
    expect(background.queryByText(/Source/)).not.toBeInTheDocument();
  });

  it("leaves out a severity that has no findings", async () => {
    respond = () => json({ ...REPORT, findings: [REPORT.findings[0]] });
    renderPage();
    await check();

    expect(await screen.findByRole("region", { name: "Fine as it is" })).toBeInTheDocument();
    for (const heading of [GROUP_HEADINGS[0], GROUP_HEADINGS[1], "Good to know", "First, the context"]) {
      expect(screen.queryByRole("region", { name: heading })).not.toBeInTheDocument();
    }
  });

  it("shows the too-early banner only when the check says so", async () => {
    const first = renderPage();
    await check();

    const banner = (await screen.findByRole("heading", { level: 2, name: "Too early to judge" })).closest(
      '[role="status"]',
    ) as HTMLElement;
    expect(banner).toHaveTextContent(
      "This video is only 20 hours old. YouTube gives no time window after which a Short's result is final, and public counts lag. Check again later and read Analytics in YouTube Studio before drawing conclusions.",
    );
    first.unmount();

    respond = () => json({ ...REPORT, too_early: false });
    renderPage();
    await check();
    await screen.findByRole("region", { name: "What public data cannot show" });
    expect(screen.queryByText("Too early to judge")).not.toBeInTheDocument();
  });

  // What `check_public_video` sends ahead of everything else (analysis/public_video_check.py).
  const EARLY = {
    id: "too_early",
    severity: "info",
    title: "Too early to judge: published 20 hours ago",
    detail: "This video is 20 hours old. That is too early to judge it. YouTube names no period after which a Short's result is final.",
    source: "https://support.google.com/youtube/answer/12942217",
  };
  const CONTEXT = [
    EARLY,
    { id: "views_are_starts", severity: "info", title: "12 public views: what that number counts", detail: "Since 31 March 2025 a Shorts view is counted every time the Short starts to play.", source: "" },
    { id: "views_vs_channel", severity: "info", title: "Views against the channel's other recent Shorts", detail: "Near the middle of 12 other recent Shorts.", source: "" },
    { id: "channel_new_or_small", severity: "info", title: "New or very small channel: 3 subscribers", detail: "That is not a penalty.", source: "" },
  ];

  it("shows the server's too-early finding as the banner, once, with its source", async () => {
    respond = () => json({ ...REPORT, findings: [...CONTEXT, ...REPORT.findings] });
    renderPage();
    await check();

    const banner = (await screen.findByRole("heading", { level: 2, name: EARLY.title })).closest('[role="status"]') as HTMLElement;
    expect(banner).toHaveTextContent(EARLY.detail);
    expect(within(banner).getByRole("link", { name: "Source (opens in a new tab)" })).toHaveAttribute("href", EARLY.source);
    // Said in the banner, so it is not listed again among the findings.
    expect(screen.getAllByText(EARLY.title)).toHaveLength(1);
    expect(screen.getAllByText(EARLY.detail)).toHaveLength(1);
  });

  it("groups by the server's own group field, not by the finding's ID", async () => {
    // The shape analyze_public_video sends now: context first, every finding tagged.
    const findings = [
      { ...CONTEXT[1], group: "context" },
      { id: "channel_upload_gap", severity: "info", title: "A context finding with a new ID", detail: "Framed by the server.", source: "", group: "context" },
      ...REPORT.findings.map((finding) => ({ ...finding, group: "check" })),
      // An ID from the old context list, sent as a check, is listed as a check.
      { id: "channel_profile_incomplete", severity: "info", title: "Channel profile is incomplete", detail: "No keywords are set.", source: "", group: "check" },
    ];
    respond = () => json({ ...REPORT, too_early: false, findings });
    renderPage();
    await check();

    const context = within(await screen.findByRole("region", { name: "First, the context" }));
    expect(context.getAllByRole("heading", { level: 3 }).map((heading) => heading.textContent)).toEqual([
      CONTEXT[1]!.title,
      "A context finding with a new ID",
    ]);
    const info = within(screen.getByRole("region", { name: "Good to know" }));
    expect(info.getByText("Channel profile is incomplete")).toBeInTheDocument();
    expect(info.queryByText("A context finding with a new ID")).not.toBeInTheDocument();
  });

  it("puts the findings that frame the rest first, as the server orders them", async () => {
    respond = () => json({ ...REPORT, too_early: false, findings: [...CONTEXT, ...REPORT.findings] });
    renderPage();
    await check();

    const context = within(await screen.findByRole("region", { name: "First, the context" }));
    // Not too early by the server's flag, so the finding stays in the list.
    expect(context.getAllByRole("heading", { level: 3 }).map((heading) => heading.textContent)).toEqual(
      CONTEXT.map((finding) => finding.title),
    );
    expect(context.getByText("4 findings")).toBeInTheDocument();
    const headings = screen.getAllByRole("heading", { level: 2 }).map((heading) => String(heading.textContent));
    const order = ["First, the context", ...GROUP_HEADINGS];
    expect(headings.filter((heading) => order.includes(heading))).toEqual(order);
    // Context findings are not mixed into "Good to know".
    expect(within(screen.getByRole("region", { name: "Good to know" })).getByText("2 findings")).toBeInTheDocument();
  });

  it("says when the report came from the app's own 15-minute copy", async () => {
    respond = () => json({ ...REPORT, cached: true });
    const first = renderPage();
    await check();
    expect(await screen.findByTestId("checked-at")).toHaveTextContent(
      /^Checked .+\. This is the report this app kept from that check \(it keeps one for up to 15 minutes\), so no quota was spent this time\.$/,
    );
    first.unmount();

    respond = () => json({ ...REPORT, cached: false });
    renderPage();
    await check();
    expect(await screen.findByTestId("checked-at")).not.toHaveTextContent(/kept from that check/);
  });

  it("lists what public data cannot show, with the Studio link and the reading order", async () => {
    renderPage();
    await check();

    const section = within(await screen.findByRole("region", { name: "What public data cannot show" }));
    expect(
      section.getByText(
        "None of these can be read from outside your channel. They are the signals YouTube names for the Shorts feed, and only YouTube Studio shows them.",
      ),
    ).toBeInTheDocument();
    for (const item of REPORT.unknowable) expect(section.getByText(item)).toBeInTheDocument();

    const studio = section.getByRole("link", {
      name: "Open this video's Analytics in YouTube Studio (opens in a new tab)",
    });
    expect(studio).toHaveAttribute("href", `https://studio.youtube.com/video/${VIDEO_ID}/analytics`);
    expect(studio).toHaveAttribute("target", "_blank");

    expect(section.getByRole("heading", { level: 3, name: "Read them in this order" })).toBeInTheDocument();
    const steps = section.getAllByRole("listitem").map((item) => item.textContent);
    expect(steps.slice(-5)).toEqual([
      "Shown in feed: near zero means it was hardly distributed, so nothing can be concluded about the content.",
      "Stayed to watch (how many chose to view): the opening.",
      "Average percentage viewed: the body.",
      "Likes and subscribers per engaged view: satisfaction.",
      "Traffic sources: Shorts feed versus search.",
    ]);
    expect(
      section.getByText(
        "YouTube publishes no benchmark for any of these; compare with your own earlier Shorts of the same kind.",
      ),
    ).toBeInTheDocument();
  });

  it("renders missing and null fields as Unavailable, never as undefined, null, NaN or zero", async () => {
    respond = () =>
      json({
        video: {
          id: null,
          title: null,
          description: null,
          tags: null,
          published_at: null,
          age_hours: null,
          duration_seconds: null,
          is_short: null,
          category: null,
          audio_language: null,
          captions: null,
          views: null,
          likes: null,
        },
        channel: { title: null, subscribers: null, video_count: null, description_present: null },
        findings: [],
        too_early: null,
        unknowable: null,
        checked_at: null,
      });
    renderPage();
    await check();

    expect(await screen.findByText("The check returned no findings for this video.")).toBeInTheDocument();
    expect(screen.getByText("Title unavailable")).toBeInTheDocument();
    expect(screen.getByText("Channel unavailable · Age unavailable")).toBeInTheDocument();

    const fact = (label: string) => screen.getByText(label).parentElement as HTMLElement;
    for (const label of [
      "Views",
      "Likes",
      "Comments",
      "Published",
      "Duration",
      "Category",
      "Audio language",
      "Title language",
      "Captions",
      "Videos on the channel",
      "Channel description present",
      "Channel keywords present",
      "Country",
    ]) {
      expect(fact(label)).toHaveTextContent(`${label}Unavailable`);
    }
    expect(fact("Subscribers")).toHaveTextContent("SubscribersHidden or unavailable");
    expect(screen.getByText("Tags unavailable")).toBeInTheDocument();
    expect(screen.getByText("Hashtags unavailable")).toBeInTheDocument();

    // Nothing to link to, no badge, no banner, no footer; the reading order stays.
    expect(screen.queryByRole("link")).not.toBeInTheDocument();
    expect(screen.queryByText("Short")).not.toBeInTheDocument();
    expect(screen.queryByText("Long video")).not.toBeInTheDocument();
    expect(screen.queryByText("Too early to judge")).not.toBeInTheDocument();
    expect(screen.queryByText(/^Checked/)).not.toBeInTheDocument();
    expect(screen.getByRole("heading", { level: 3, name: "Read them in this order" })).toBeInTheDocument();

    const text = document.body.textContent ?? "";
    expect(text).not.toMatch(/undefined|NaN|\bnull\b/);
  });

  it("survives an empty response and tells empty tags from missing tags", async () => {
    // A 200 with no findings list is not a report: it must never read as "no findings".
    respond = () => json({});
    const first = renderPage();
    await check();
    expect(await screen.findByRole("alert")).toHaveTextContent("The video check returned no report, so nothing was checked.");
    expect(screen.queryByText("The check returned no findings for this video.")).not.toBeInTheDocument();
    expect(document.body.textContent ?? "").not.toMatch(/undefined|NaN|\bnull\b/);
    first.unmount();

    respond = () =>
      json({ video: { id: VIDEO_ID, is_short: false, tags: [], hashtags: [], captions: "Auto-generated only" }, findings: [] });
    renderPage();
    await check();
    expect(await screen.findByText("No tags on this video")).toBeInTheDocument();
    expect(screen.getByText("No hashtags found on this video")).toBeInTheDocument();
    expect(screen.getByText("Long video")).toBeInTheDocument();
    expect(screen.getByText("Auto-generated only")).toBeInTheDocument();
    expect(screen.queryByText(/of 500/)).not.toBeInTheDocument();
  });

  it("explains a rejected link (422) and offers no retry", async () => {
    respond = () => json({ error: { code: "validation_error", message: "Invalid input.", request_id: "req-422" } }, 422);
    renderPage();
    const user = await check("not a video");

    const alert = await screen.findByRole("alert");
    expect(alert).toHaveTextContent(MESSAGE_422);
    expect(alert).toHaveTextContent("Request ID: req-422");
    expect(screen.queryByRole("button", { name: "Try again" })).not.toBeInTheDocument();

    // The field is marked invalid until what was rejected is changed.
    const input = screen.getByLabelText("YouTube link or video ID");
    expect(input).toHaveAttribute("aria-invalid", "true");
    await user.type(input, "x");
    expect(input).not.toHaveAttribute("aria-invalid");
    expect(checks()).toHaveLength(1);
  });

  it("explains a missing video (404) and retries the same link on request only", async () => {
    respond = () => json({ error: { code: "not_found", message: "Video not found.", request_id: "req-404" } }, 404);
    renderPage();
    const user = await check();

    const alert = await screen.findByRole("alert");
    expect(alert).toHaveTextContent(MESSAGE_404);
    expect(alert).toHaveTextContent("Request ID: req-404");
    // A failure is never retried behind the user's back.
    expect(checks()).toHaveLength(1);

    respond = () => json(REPORT);
    await user.click(screen.getByRole("button", { name: "Try again" }));

    expect(await screen.findByRole("region", { name: "What public data cannot show" })).toBeInTheDocument();
    expect(screen.queryByRole("alert")).not.toBeInTheDocument();
    expect(checks()).toHaveLength(2);
    expect(JSON.parse(String((checks()[1] as [string, RequestInit])[1].body))).toEqual({ url: LINK });
  });

  it("429 quota_exhausted: says today's YouTube quota is used up, and offers no retry", async () => {
    // The route's answer for a spent day (video_check_routes.YouTubeQuotaExhausted).
    respond = () =>
      json({ error: { code: "quota_exhausted", message: "The day's YouTube Data API quota is used up.", request_id: "req-q" } }, 429);
    renderPage();
    await check();
    const alert = await screen.findByRole("alert");
    expect(alert).toHaveTextContent(MESSAGE_QUOTA);
    expect(alert).not.toHaveTextContent(MESSAGE_RATE_LIMIT);
    expect(screen.getByText("Request ID: req-q")).toBeInTheDocument();
    // A retry cannot help until the quota resets, and nothing is retried behind the user's back.
    expect(screen.queryByRole("button", { name: /Try again/i })).not.toBeInTheDocument();
    expect(checks()).toHaveLength(1);
  });

  it("429 quota_exhausted with a reset time: says when it resets", async () => {
    const resetsAt = "2026-12-25T08:00:00+00:00";
    respond = () =>
      json({ error: { code: "quota_exhausted", message: "Quota used up.", request_id: "req-q", details: { resets_at: resetsAt } } }, 429);
    renderPage();
    await check();
    const local = new Intl.DateTimeFormat(undefined, { weekday: "short", hour: "numeric", minute: "2-digit", timeZoneName: "short" }).format(
      new Date(resetsAt),
    );
    expect(await screen.findByRole("alert")).toHaveTextContent(
      `Today's YouTube API quota is used up, so the video could not be read. It resets at midnight Pacific Time (${local} for you).`,
    );
  });

  it("a plain 429 is the app's own request limit: a different, true message, with a retry", async () => {
    // app.py's limiter: "rate_limit_exceeded".
    respond = () =>
      json({ error: { code: "rate_limit_exceeded", message: "Too many requests. Please retry shortly.", request_id: "req-r" } }, 429);
    const first = renderPage();
    await check();
    const alert = await screen.findByRole("alert");
    expect(alert).toHaveTextContent(MESSAGE_RATE_LIMIT);
    expect(alert).not.toHaveTextContent(/quota is used up/);
    expect(screen.getByRole("button", { name: /Try again/i })).toBeInTheDocument();
    first.unmount();

    // A 429 with no envelope at all is not called a spent quota either.
    respond = () => json({ detail: "Too many requests." }, 429);
    renderPage();
    await check();
    expect(await screen.findByRole("alert")).toHaveTextContent(MESSAGE_RATE_LIMIT);
  });

  it("a rate limit that says how long to wait: Try again in N seconds", async () => {
    // app.py's limiter sends the wait in the body too: details.retry_after_seconds.
    respond = () =>
      json(
        { error: { code: "rate_limit_exceeded", message: "Too many requests. Please retry shortly.", request_id: "req-r", details: { retry_after_seconds: 37 } } },
        429,
      );
    renderPage();
    await check();
    const alert = await screen.findByRole("alert");
    expect(alert).toHaveTextContent(
      "Too many requests were sent to this app in a short time, so this one was not run. Try again in 37 seconds. This is the app's own request limit, not YouTube's daily quota.",
    );
    expect(alert).not.toHaveTextContent(/quota is used up/);
    expect(screen.getByRole("button", { name: /Try again/i })).toBeInTheDocument();
  });

  it("a code that only mentions a quota is not the spent daily quota", async () => {
    respond = () => json({ error: { code: "youtube_quota_warning", message: "YouTube answered slowly.", request_id: "req-w" } }, 503);
    renderPage();
    await check();
    const alert = await screen.findByRole("alert");
    expect(alert).toHaveTextContent("YouTube answered slowly.");
    expect(alert).not.toHaveTextContent(/quota is used up/);
    expect(screen.getByRole("button", { name: /Try again/i })).toBeInTheDocument();
  });

  it("passes on the server's message for any other failure", async () => {
    respond = () => json({ error: { code: "upstream", message: "YouTube did not answer in time.", request_id: "req-5" } }, 504);
    renderPage();
    await check();

    const alert = await screen.findByRole("alert");
    expect(alert).toHaveTextContent("YouTube did not answer in time.");
    expect(screen.getByRole("button", { name: "Try again" })).toBeInTheDocument();
  });

  it("shows a loading state while the request is pending and will not start a second one", async () => {
    const release = holdCheck();
    renderPage();
    const user = userEvent.setup();
    // Enter in the field submits the form.
    await user.type(screen.getByLabelText("YouTube link or video ID"), `${LINK}{Enter}`);

    expect(await screen.findByText("Reading the video's public data…")).toBeInTheDocument();
    // One always-mounted polite line announces the start, and later the report.
    const live = screen.getByTestId("video-check-live");
    expect(live).toHaveAttribute("aria-live", "polite");
    expect(live).toHaveTextContent("Checking the video.");
    expect(screen.getByRole("button", { name: "Check video" })).toBeDisabled();
    expect(screen.queryByText("Paste a published video's link")).not.toBeInTheDocument();
    await user.type(screen.getByLabelText("YouTube link or video ID"), "{Enter}");
    expect(checks()).toHaveLength(1);

    release();
    expect(await screen.findByRole("region", { name: "What public data cannot show" })).toBeInTheDocument();
    expect(screen.queryByText("Reading the video's public data…")).not.toBeInTheDocument();
    // The same line, still mounted, now says the report arrived.
    expect(screen.getByTestId("video-check-live")).toBe(live);
    expect(live).toHaveTextContent(/^The report is ready: (no findings|\d+ findings?)\.$/);
    expect(screen.getByRole("button", { name: "Check video" })).toBeEnabled();
    expect(checks()).toHaveLength(1);
  });

  it("finds a check still running after the page was left, instead of spending quota twice", async () => {
    const release = holdCheck();
    const queryClient = newClient();
    const first = renderPage(queryClient);
    await check();
    await screen.findByText("Reading the video's public data…");
    first.unmount();

    renderPage(queryClient);
    expect(screen.getByText("Reading the video's public data…")).toBeInTheDocument();
    expect(screen.getByLabelText("YouTube link or video ID")).toHaveValue(LINK);
    expect(screen.getByRole("button", { name: "Check video" })).toBeDisabled();

    release();
    expect(await screen.findByRole("region", { name: "What public data cannot show" })).toBeInTheDocument();
    await waitFor(() => expect(screen.getByRole("button", { name: "Check video" })).toBeEnabled());
    expect(checks()).toHaveLength(1);
  });

  it("makes no promise about reach anywhere on the page", async () => {
    renderPage();
    const before = document.body.textContent ?? "";
    await check();
    await screen.findByRole("region", { name: "What public data cannot show" });

    const banned = /\b(rewards?|rewarded|viral|boosts?|boosted|rank(s|ed|ing)?|best time|CTR|score[sd]?|algorithm)\b/i;
    expect(before).not.toMatch(banned);
    expect(document.body.textContent ?? "").not.toMatch(banned);
  });
});
