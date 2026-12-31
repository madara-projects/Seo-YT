import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter, useLocation } from "react-router-dom";
import CreatorPage from "./Creator";
import { mutationKeys } from "@/hooks/queryKeys";
import { resetSaveQueues } from "@/lib/saveQueue";
import { creatorFormDefaults, creatorFormSchema, type CreatorFormValues } from "@/schemas/creator";
import type { AnalyzeResponse } from "@/api/types";
import { GATE_GREEN, UPLOAD_CHECKLIST } from "@/test/fixtures/gate";

// Two saved packages plus a title-only variant, as `/analyze` returns them.
const RESULT: AnalyzeResponse = {
  title: "Why silence hurts more than words",
  description: "A short reflection on the things we never say.",
  tags: ["silence hurts", "unsaid words", "shorts"],
  hashtags: ["#shorts", "#silence"],
  generation_source: "gemini",
  history_run_id: 42,
  research_warnings: ["Only 2 public results matched the topic; research was limited."],
  title_variants: ["The words I never said"],
  title_thumbnail_packages: [
    { package_id: "package-a", title: "Why silence hurts more than words", quality_status: "approved", misleading_risk: "low" },
    { package_id: "package-b", title: "Silence says everything", quality_status: "approved", misleading_risk: "low" },
  ],
  keyword_research: {
    status: "youtube_evidence",
    confidence: "observed_youtube_relevance",
    selected_keywords: [
      { keyword: "silence hurts", classification: "topic", evidence_count: 2 },
      { keyword: "unsaid words", classification: "emotion", evidence_count: 0 },
      { keyword: "shorts", classification: "platform_format", evidence_count: 5 },
    ],
  },
  pacing_analysis: {
    analysis_type: "quote_short",
    pace_label: "reflective",
    avg_sentence_length: 9,
    hook_density: "single emotional hook",
    recommendation: "Show the quote within the first second.",
  },
};

const SUBMITTED: CreatorFormValues = { ...creatorFormDefaults, script: "Silence says everything.", format_choice: "short" };

let fetchMock: ReturnType<typeof vi.fn>;
/** What `/youtube/channel/status` answers; no channel unless a test connects one. */
let channelStatus: Record<string, unknown>;
const CONNECTED = { configured: true, connected: true, channel: { id: "UCfixturechannel0000001", title: "Kind of Lost" } };
/** Answers to selection saves, released one at a time by the test. */
let pendingSaves: Array<() => void>;

function json(body: unknown, status = 200) {
  return { ok: status < 400, status, text: async () => JSON.stringify(body) };
}

function saves() {
  return fetchMock.mock.calls
    .filter(([url, init]) => String(url) === "/api/history/runs/42/selection" && init?.method === "PUT")
    .map(([, init]) => JSON.parse(String(init?.body)) as { package_id: string });
}

function analyzeBodies() {
  return fetchMock.mock.calls
    .filter(([url, init]) => String(url) === "/analyze" && init?.method === "POST")
    .map(([, init]) => JSON.parse(String(init?.body)) as Record<string, unknown>);
}

function LocationProbe() {
  const location = useLocation();
  return <output data-testid="location">{`${location.pathname}${location.search}`}</output>;
}

function newClient() {
  return new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } });
}

/** A client holding a finished analysis, as if the creator had just run one. */
async function clientWithResult(result: AnalyzeResponse, variables: CreatorFormValues = SUBMITTED) {
  const client = newClient();
  await client
    .getMutationCache()
    .build(client, { mutationKey: mutationKeys.analyze, mutationFn: async () => result })
    .execute(variables);
  return client;
}

function renderWith(client: QueryClient, route: string) {
  return render(
    <QueryClientProvider client={client}>
      <MemoryRouter initialEntries={[route]}>
        <CreatorPage />
        <LocationProbe />
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

async function renderResults(route = "/creator", result: AnalyzeResponse = RESULT) {
  return renderWith(await clientWithResult(result), route);
}

beforeEach(() => {
  localStorage.clear();
  // The save queue outlives the page, as it does in the app; each test starts it afresh.
  resetSaveQueues();
  pendingSaves = [];
  channelStatus = {};
  fetchMock = vi.fn(async (url: string, init?: RequestInit) => {
    const path = String(url);
    if (path === "/youtube/channel/status") return json(channelStatus);
    if (path === "/analyze" && init?.method === "POST") return json(RESULT);
    if (path === "/api/history/runs/42" && (init?.method ?? "GET") === "GET") {
      return json({ id: 42, selected_package: null });
    }
    if (path === "/api/history/runs/42/selection" && init?.method === "PUT") {
      return new Promise((resolve) => {
        pendingSaves.push(() => resolve(json({ status: "selected" })));
      });
    }
    return json({});
  });
  vi.stubGlobal("fetch", fetchMock);
});

afterEach(() => {
  vi.unstubAllGlobals();
  localStorage.clear();
});

describe("Creator setup", () => {
  it("asks what is being made first, with Short chosen by default", async () => {
    renderWith(newClient(), "/creator");

    const group = await screen.findByRole("group", { name: "What are you making?" });
    expect(within(group).getByRole("radio", { name: /Short/ })).toBeChecked();
    expect(within(group).getByRole("radio", { name: /Long video/ })).not.toBeChecked();
    expect(within(group).getByRole("radio", { name: /Not sure/ })).not.toBeChecked();
    expect(screen.getByText(/a focused tag set that always keeps your fixed tags yt and shorts, and no chapters/)).toBeInTheDocument();
    expect(screen.getByTestId("setup-summary")).toHaveTextContent("Short · English · Global");
  });

  it("says why Generate is disabled until there is a script", async () => {
    const user = userEvent.setup();
    renderWith(newClient(), "/creator");

    const generate = await screen.findByRole("button", { name: "Generate package" });
    expect(generate).toBeDisabled();
    expect(generate).toHaveAccessibleDescription("Add your script or idea to generate a package.");

    await user.type(screen.getByLabelText("Script"), "Silence says everything.");

    expect(generate).toBeEnabled();
    expect(generate).toHaveAccessibleDescription(/Uses YouTube quota/);
  });

  it("sends a Short as youtube_shorts", async () => {
    const user = userEvent.setup();
    renderWith(newClient(), "/creator");

    await user.type(await screen.findByLabelText("Script"), "Silence says everything.");
    await user.click(screen.getByRole("button", { name: "Generate package" }));

    await waitFor(() => expect(analyzeBodies()).toHaveLength(1));
    expect(analyzeBodies()[0]).toMatchObject({ script: "Silence says everything.", video_format: "youtube_shorts" });
  });

  it.each([
    ["Tutorial", "tutorial"],
    ["Talking head", "talking_head"],
    ["Other", "long_form"],
  ])("sends a long %s as %s", async (kind, expected) => {
    const user = userEvent.setup();
    renderWith(newClient(), "/creator");

    await user.click(await screen.findByRole("radio", { name: /Long video/ }));
    await user.click(screen.getByRole("radio", { name: kind }));
    await user.type(screen.getByLabelText("Script"), "How I edit a vlog in one hour.");
    await user.click(screen.getByRole("button", { name: "Generate package" }));

    await waitFor(() => expect(analyzeBodies()).toHaveLength(1));
    expect(analyzeBodies()[0]).toMatchObject({ video_format: expected });
  });

  it("sends long_form for a long video with no kind", async () => {
    const user = userEvent.setup();
    renderWith(newClient(), "/creator");

    await user.click(await screen.findByRole("radio", { name: /Long video/ }));
    expect(screen.getByText(/No #shorts; chapters only from your own timestamps/)).toBeInTheDocument();
    await user.type(screen.getByLabelText("Script"), "How I edit a vlog in one hour.");
    await user.click(screen.getByRole("button", { name: "Generate package" }));
    await waitFor(() => expect(analyzeBodies()).toHaveLength(1));
    expect(analyzeBodies()[0]).toMatchObject({ video_format: "long_form" });
  });

  it("sends no format when the creator isn't sure", async () => {
    const user = userEvent.setup();
    renderWith(newClient(), "/creator");

    await user.click(await screen.findByRole("radio", { name: /Not sure/ }));
    await user.type(screen.getByLabelText("Script"), "Silence says everything.");
    await user.click(screen.getByRole("button", { name: "Generate package" }));

    await waitFor(() => expect(analyzeBodies()).toHaveLength(1));
    expect(analyzeBodies()[0]).not.toHaveProperty("video_format");
  });

  it("is for the connected channel unless told otherwise, and sends an empty target channel", async () => {
    channelStatus = CONNECTED;
    const user = userEvent.setup();
    renderWith(newClient(), "/creator");

    const group = await screen.findByRole("group", { name: "This video is for" });
    // The connected channel is named once its status has loaded.
    expect(await within(group).findByRole("radio", { name: /Kind of Lost/ })).toBeChecked();
    expect(within(group).getByRole("radio", { name: /Another channel/ })).not.toBeChecked();
    expect(screen.queryByLabelText("Channel name")).not.toBeInTheDocument();

    await user.type(screen.getByLabelText("Script"), "Silence says everything.");
    await user.click(screen.getByRole("button", { name: "Generate package" }));

    await waitFor(() => expect(analyzeBodies()).toHaveLength(1));
    expect(analyzeBodies()[0]).toHaveProperty("target_channel", "");
    expect(analyzeBodies()[0]).not.toHaveProperty("target_channel_mode");
  });

  it("asks for the other channel's name, sends it, and remembers the choice", async () => {
    channelStatus = CONNECTED;
    const user = userEvent.setup();
    const first = renderWith(newClient(), "/creator");

    await user.type(await screen.findByLabelText("Script"), "If every human vanished…");
    const generate = screen.getByRole("button", { name: "Generate package" });
    expect(generate).toBeEnabled();

    await user.click(screen.getByRole("radio", { name: /Another channel/ }));
    // Without a name the run would quietly use the connected channel's history.
    expect(generate).toBeDisabled();
    expect(generate).toHaveAccessibleDescription("Name the channel this video is for, or choose your connected channel.");
    expect(screen.getByText("This tool only has history for Kind of Lost, so none of it is applied to this video.")).toBeInTheDocument();

    await user.type(screen.getByLabelText("Channel name"), "  Therla Bro Facts ");
    expect(generate).toBeEnabled();
    await user.click(generate);

    await waitFor(() => expect(analyzeBodies()).toHaveLength(1));
    expect(analyzeBodies()[0]).toMatchObject({ script: "If every human vanished…", target_channel: "Therla Bro Facts" });

    // The next visit starts from the same channel.
    await waitFor(() =>
      expect(JSON.parse(localStorage.getItem("win-engine-target-channel") ?? "{}")).toMatchObject({
        target_channel_mode: "other",
        target_channel: "Therla Bro Facts",
      }),
    );
    first.unmount();
    renderWith(newClient(), "/creator");
    expect(await screen.findByRole("radio", { name: /Another channel/ })).toBeChecked();
    expect(screen.getByLabelText("Channel name")).toHaveValue("Therla Bro Facts");
  });

  it("goes back to the connected channel with an empty target, keeping the name for next time", async () => {
    localStorage.setItem(
      "win-engine-target-channel",
      JSON.stringify({ target_channel_mode: "other", target_channel: "Therla Bro Facts" }),
    );
    const user = userEvent.setup();
    renderWith(newClient(), "/creator");

    expect(await screen.findByRole("radio", { name: /Another channel/ })).toBeChecked();
    // No channel is connected in this test: the option says so instead of naming one.
    await user.click(screen.getByRole("radio", { name: /My connected channel/ }));
    await user.type(screen.getByLabelText("Script"), "Silence says everything.");
    await user.click(screen.getByRole("button", { name: "Generate package" }));

    await waitFor(() => expect(analyzeBodies()).toHaveLength(1));
    expect(analyzeBodies()[0]).toHaveProperty("target_channel", "");
    expect(JSON.parse(localStorage.getItem("win-engine-target-channel") ?? "{}")).toEqual({
      target_channel_mode: "connected",
      target_channel: "Therla Bro Facts",
    });
  });

  it("moves between the format cards with the arrow keys", async () => {
    const user = userEvent.setup();
    renderWith(newClient(), "/creator");

    const short = await screen.findByRole("radio", { name: /Short/ });
    short.focus();
    await user.keyboard("{ArrowRight}");

    expect(screen.getByRole("radio", { name: /Long video/ })).toBeChecked();
    expect(screen.getByRole("radio", { name: /Long video/ })).toHaveFocus();
  });

  it("remembers the last format for the next package", async () => {
    const user = userEvent.setup();
    const first = renderWith(newClient(), "/creator");
    await user.click(await screen.findByRole("radio", { name: /Long video/ }));
    await user.click(screen.getByRole("radio", { name: "Review" }));
    first.unmount();

    renderWith(newClient(), "/creator");

    expect(await screen.findByRole("radio", { name: /Long video/ })).toBeChecked();
    expect(screen.getByRole("radio", { name: "Review" })).toBeChecked();
    expect(screen.getByTestId("setup-summary")).toHaveTextContent("Long video · Review · English · Global");
  });

  it("shows the Short details first and counts the ones filled", async () => {
    const user = userEvent.setup();
    renderWith(newClient(), "/creator");

    const trigger = await screen.findByRole("button", { name: /More details \(optional\)/ });
    expect(trigger).toHaveAttribute("aria-expanded", "false");
    expect(within(trigger).getByText("None filled")).toBeInTheDocument();
    await user.click(trigger);

    const groups = screen.getAllByRole("group").filter((group) => group.getAttribute("data-testid")?.startsWith("details-"));
    expect(groups[0]).toHaveAttribute("data-testid", "details-visuals");
    await user.type(screen.getByLabelText("On-screen quote or text"), "Silence says everything.");
    await user.type(screen.getByLabelText("Who is it for?"), "Tamil quote lovers");

    expect(within(trigger).getByText("2 filled")).toBeInTheDocument();
  });

  it("sends the channel package fields that are filled, and only those", async () => {
    const user = userEvent.setup();
    renderWith(newClient(), "/creator");

    const trigger = await screen.findByRole("button", { name: /For your channel package \(optional\)/ });
    expect(trigger).toHaveAttribute("aria-expanded", "false");
    await user.click(trigger);
    expect(screen.getByLabelText("Sources")).toHaveAccessibleDescription(
      "Where the facts come from. Shown after 'Sources:' in the description.",
    );
    await user.type(screen.getByLabelText("Your own title ideas"), "The night you left{Enter}Nobody asked");
    await user.type(screen.getByLabelText("Your own tags"), "sad quotes, letting go");
    await user.type(screen.getByLabelText("Uploads per day"), "2");
    expect(within(trigger).getByText("3 filled")).toBeInTheDocument();
    // The other optional card keeps its own count.
    expect(within(screen.getByRole("button", { name: /More details \(optional\)/ })).getByText("None filled")).toBeInTheDocument();

    await user.type(screen.getByLabelText("Script"), "Silence says everything.");
    await user.click(screen.getByRole("button", { name: "Generate package" }));

    await waitFor(() => expect(analyzeBodies()).toHaveLength(1));
    const body = analyzeBodies()[0]!;
    expect(body).toMatchObject({ title_ideas: "The night you left\nNobody asked", tag_ideas: "sad quotes, letting go", uploads_per_day: 2 });
    for (const field of ["description_line", "keep_back", "description_facts", "sources", "credits"]) expect(body).not.toHaveProperty(field);
  });

  it("offers a keep-back field after the who-is-this-for line, and sends what is typed in it", async () => {
    const user = userEvent.setup();
    renderWith(newClient(), "/creator");

    const trigger = await screen.findByRole("button", { name: /For your channel package \(optional\)/ });
    await user.click(trigger);
    const keepBack = screen.getByLabelText("Keep back (do not name)");
    expect(keepBack.tagName).toBe("INPUT");
    expect(keepBack).toHaveAttribute("placeholder", "his mother, Kabir, the call");
    expect(keepBack).toHaveAccessibleDescription(
      "People or things the title, description, tags and hashtags must not name, separated by commas. Sentences of the written description that name them are left out; your own lines are not changed.",
    );
    // Right after the line for the description, before the posting plan's number.
    const line = screen.getByLabelText("Who is this video for?");
    const perDay = screen.getByLabelText("Uploads per day");
    expect(line.compareDocumentPosition(keepBack) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
    expect(keepBack.compareDocumentPosition(perDay) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();

    await user.type(keepBack, "his mother, Kabir, the call");
    expect(within(trigger).getByText("1 filled")).toBeInTheDocument();
    await user.type(screen.getByLabelText("Script"), "Silence says everything.");
    await user.click(screen.getByRole("button", { name: "Generate package" }));

    await waitFor(() => expect(analyzeBodies()).toHaveLength(1));
    expect(analyzeBodies()[0]).toMatchObject({ keep_back: "his mother, Kabir, the call" });
  });

  it("limits the keep-back field to the backend's 300 characters", async () => {
    const user = userEvent.setup();
    renderWith(newClient(), "/creator");

    await user.click(await screen.findByRole("button", { name: /For your channel package \(optional\)/ }));
    // The input stops at 300, as the who-is-this-for line does, and the schema refuses more.
    expect(screen.getByLabelText("Keep back (do not name)")).toHaveAttribute("maxlength", "300");
    const values = { ...creatorFormDefaults, script: "Silence says everything." };
    expect(creatorFormSchema.safeParse({ ...values, keep_back: "x".repeat(300) }).success).toBe(true);
    const tooLong = creatorFormSchema.safeParse({ ...values, keep_back: "x".repeat(301) });
    expect(tooLong.success).toBe(false);
    expect(tooLong.error?.issues).toMatchObject([{ path: ["keep_back"], message: "Limited to 300 characters." }]);
  });

  it("says which channels the channel package fields are used for, and what hashtags in the line do", async () => {
    const user = userEvent.setup();
    renderWith(newClient(), "/creator");

    // Said on the closed card, so it is read before anything is typed.
    const trigger = await screen.findByRole("button", { name: /For your channel package \(optional\)/ });
    expect(trigger).toHaveTextContent(
      "The app makes that package only for a channel it has saved rules for; for any other channel, what you write here is not used.",
    );
    await user.click(trigger);
    expect(screen.getByLabelText("Who is this video for?")).toHaveAccessibleDescription(
      "One line for the description, in your words. Hashtags written at the end of it are used as your own hashtags in the description.",
    );
  });

  it("sends the who-is-this-for line with its hashtags as they were typed", async () => {
    const user = userEvent.setup();
    renderWith(newClient(), "/creator");

    await user.click(await screen.findByRole("button", { name: /For your channel package \(optional\)/ }));
    await user.type(screen.getByLabelText("Who is this video for?"), "For anyone who stayed too long #healing #lettinggo");
    await user.type(screen.getByLabelText("Script"), "Silence says everything.");
    await user.click(screen.getByRole("button", { name: "Generate package" }));

    await waitFor(() => expect(analyzeBodies()).toHaveLength(1));
    expect(analyzeBodies()[0]).toMatchObject({ description_line: "For anyone who stayed too long #healing #lettinggo" });
  });

  it("refuses an uploads-per-day number the backend would reject", async () => {
    const user = userEvent.setup();
    renderWith(newClient(), "/creator");

    await user.type(await screen.findByLabelText("Script"), "Silence says everything.");
    await user.click(screen.getByRole("button", { name: /For your channel package \(optional\)/ }));
    await user.type(screen.getByLabelText("Uploads per day"), "9");
    await user.click(screen.getByRole("button", { name: "Generate package" }));

    expect(await screen.findByText("Enter a whole number from 0 to 6.")).toBeInTheDocument();
    expect(analyzeBodies()).toHaveLength(0);
  });

  it("shows the channel package fields of the last run again when editing", async () => {
    const user = userEvent.setup();
    renderWith(await clientWithResult(RESULT, { ...SUBMITTED, credits: "Music: Pixabay", keep_back: "his mother, Kabir" }), "/creator?edit=1");

    await user.click(await screen.findByRole("button", { name: /For your channel package \(optional\)/ }));
    expect(screen.getByLabelText("Your own tags")).toHaveValue("");
    expect(screen.getByLabelText("Keep back (do not name)")).toHaveValue("his mother, Kabir");
    expect(screen.getByLabelText("Credits for this video")).toHaveValue("Music: Pixabay");
  });

  it("puts language, the summary and Generate in a side panel on wide screens", async () => {
    const original = window.matchMedia;
    window.matchMedia = vi.fn().mockImplementation((query: string) => ({
      matches: query === "(min-width: 80rem)",
      media: query,
      onchange: null,
      addEventListener: vi.fn(),
      removeEventListener: vi.fn(),
      addListener: vi.fn(),
      removeListener: vi.fn(),
      dispatchEvent: vi.fn(),
    })) as unknown as typeof window.matchMedia;
    try {
      const user = userEvent.setup();
      renderWith(newClient(), "/creator");

      const panel = await screen.findByRole("complementary", { name: "Your package" });
      expect(within(panel).getByTestId("setup-summary")).toHaveTextContent("Short · English · Global");
      expect(within(panel).getByRole("combobox", { name: "Output language" })).toBeInTheDocument();
      expect(within(panel).getByText(/always keeps your fixed tags yt and shorts/)).toBeInTheDocument();
      expect(within(panel).getByRole("button", { name: "Generate package" })).toBeDisabled();
      // One Generate button and one set of language fields: no bottom bar on wide screens.
      expect(screen.queryByTestId("setup-bar")).not.toBeInTheDocument();
      expect(screen.getAllByRole("button", { name: "Generate package" })).toHaveLength(1);

      await user.type(screen.getByLabelText("Script"), "Silence says everything.");
      expect(within(panel).getByRole("button", { name: "Generate package" })).toBeEnabled();
    } finally {
      window.matchMedia = original;
    }
  });

  it("puts audience details first for a long video", async () => {
    const user = userEvent.setup();
    renderWith(newClient(), "/creator");

    await user.click(await screen.findByRole("radio", { name: /Long video/ }));
    await user.click(screen.getByRole("button", { name: /More details \(optional\)/ }));

    const groups = screen.getAllByRole("group").filter((group) => group.getAttribute("data-testid")?.startsWith("details-"));
    expect(groups[0]).toHaveAttribute("data-testid", "details-audience");
  });
});

describe("Creator results", () => {
  it("opens on the Package tab with the result's idea, format and status", async () => {
    await renderResults();

    const header = await screen.findByRole("region", { name: "This package" });
    expect(within(header).getByText("Silence says everything.")).toBeInTheDocument();
    expect(within(header).getByText("Short")).toBeInTheDocument();
    expect(within(header).getByText("English · Global")).toBeInTheDocument();
    expect(within(header).getByText("Written with Gemini")).toBeInTheDocument();
    expect(screen.getByRole("tab", { name: "Package" })).toHaveAttribute("aria-selected", "true");
    expect(screen.getByTestId("package-card")).toHaveTextContent("Why silence hurts more than words");
  });

  it("keeps the tab in the URL", async () => {
    const user = userEvent.setup();
    await renderResults();

    await user.click(await screen.findByRole("tab", { name: "Compare options" }));

    expect(screen.getByTestId("location")).toHaveTextContent("/creator?tab=compare");
    expect(await screen.findAllByTestId("package-option-card")).toHaveLength(3);
  });

  it.each([
    ["packaging", "Package"],
    ["compare", "Compare options"],
    ["research", "Research and insights"],
    ["angle", "Research and insights"],
    ["brief", "Research and insights"],
    ["decision", "Before you publish"],
    ["checklist", "Before you publish"],
  ])("opens an old ?stage=%s link on the %s tab", async (stage, tabName) => {
    await renderResults(`/creator?stage=${stage}`);

    expect(await screen.findByRole("tab", { name: tabName })).toHaveAttribute("aria-selected", "true");
  });

  it("opens an old ?stage=idea link on the setup screen", async () => {
    await renderResults("/creator?stage=idea");

    expect(await screen.findByRole("button", { name: /Back to results/ })).toBeInTheDocument();
    expect(screen.getByLabelText("Script")).toHaveValue("Silence says everything.");
  });

  it("goes back to the setup with the values kept, and returns to the results", async () => {
    const user = userEvent.setup();
    await renderResults("/creator?tab=compare");

    await user.click(await screen.findByRole("button", { name: /Edit and regenerate/ }));

    expect(screen.getByLabelText("Script")).toHaveValue("Silence says everything.");
    expect(screen.getByRole("radio", { name: /Short/ })).toBeChecked();
    await user.click(screen.getByRole("button", { name: /Back to results/ }));
    expect(await screen.findByRole("tab", { name: "Compare options" })).toHaveAttribute("aria-selected", "true");
  });

  it("starts a new package from an empty script", async () => {
    const user = userEvent.setup();
    await renderResults();

    await user.click(await screen.findByRole("button", { name: /New package/ }));

    expect(screen.getByLabelText("Script")).toHaveValue("");
    expect(screen.getByRole("button", { name: "Generate package" })).toBeDisabled();
  });

  it("lists the research warnings from the header", async () => {
    const user = userEvent.setup();
    await renderResults();

    await user.click(await screen.findByRole("button", { name: "1 research warning" }));

    const dialog = await screen.findByRole("dialog", { name: "Research warnings" });
    expect(within(dialog).getByText(RESULT.research_warnings![0]!)).toBeInTheDocument();
    await user.click(within(dialog).getByRole("button", { name: "Open research and insights" }));
    expect(screen.getByRole("tab", { name: "Research and insights" })).toHaveAttribute("aria-selected", "true");
  });

  it("shows no package as chosen until the creator uses one", async () => {
    await renderResults("/creator?tab=compare");

    const cards = await screen.findAllByTestId("package-option-card");
    expect(cards).toHaveLength(3);
    expect(screen.queryByRole("button", { name: "Selected" })).not.toBeInTheDocument();
    expect(screen.getByText("Choose to save")).toBeInTheDocument();
    // The variant is a title only: there is no saved package to record.
    expect(within(cards[2]!).getByText("Title only")).toBeInTheDocument();
    expect(within(cards[2]!).getByRole("button", { name: "Select" })).toBeDisabled();
    expect(saves()).toHaveLength(0);
  });

  it("previews another option and uses it from the Package tab", async () => {
    const user = userEvent.setup();
    await renderResults();

    const switcher = await screen.findByTestId("package-switcher");
    await user.click(within(switcher).getByRole("radio", { name: /^Package B: Silence says everything/ }));
    expect(screen.getByTestId("package-card")).toHaveTextContent("Silence says everything");
    expect(saves()).toHaveLength(0);

    await user.click(screen.getByRole("button", { name: "Use package B" }));
    await waitFor(() => expect(saves()).toEqual([{ package_id: "package-b" }]));
    pendingSaves.shift()!();

    expect(await screen.findByText("Saved to History")).toBeInTheDocument();
    expect(screen.getByTestId("use-package")).toHaveTextContent("In use");
  });

  it("won't record a title-only option", async () => {
    const user = userEvent.setup();
    await renderResults();

    const switcher = await screen.findByTestId("package-switcher");
    await user.click(within(switcher).getByRole("radio", { name: /\(title only\)/ }));

    expect(screen.getByTestId("use-package")).toBeDisabled();
    expect(screen.getByText(/A title-only option has no saved package behind it/)).toBeInTheDocument();
  });

  it("saves choices one after another, so the last click is the last write", async () => {
    const user = userEvent.setup();
    await renderResults("/creator?tab=compare");

    await user.click(await screen.findByTestId("select-package-a"));
    await user.click(screen.getByTestId("select-package-b"));

    // The second save waits for the first to answer.
    await waitFor(() => expect(saves()).toHaveLength(1));
    expect(screen.getByText("Saving selection")).toBeInTheDocument();
    pendingSaves.shift()!();

    await waitFor(() => expect(saves()).toHaveLength(2));
    expect(saves().map((body) => body.package_id)).toEqual(["package-a", "package-b"]);
    pendingSaves.shift()!();

    expect(await screen.findByText("Selection saved")).toBeInTheDocument();
    expect(screen.getByTestId("select-package-b")).toHaveTextContent(/^Selected$/);
    expect(screen.getByTestId("select-package-a")).toHaveTextContent(/^Select$/);
  });

  it("keeps the save order when the creator leaves mid-save and chooses again on return", async () => {
    const user = userEvent.setup();
    const client = await clientWithResult(RESULT);
    const first = renderWith(client, "/creator?tab=compare");

    await user.click(await screen.findByTestId("select-package-a"));
    await waitFor(() => expect(saves()).toHaveLength(1));
    // Leaves the page with the save still in flight, then comes back.
    first.unmount();
    renderWith(client, "/creator?tab=compare");

    await user.click(await screen.findByTestId("select-package-b"));
    // The newer choice waits for the older request rather than racing it.
    await new Promise((resolve) => setTimeout(resolve, 20));
    expect(saves()).toHaveLength(1);
    pendingSaves.shift()!();

    await waitFor(() => expect(saves()).toHaveLength(2));
    expect(saves().map((body) => body.package_id)).toEqual(["package-a", "package-b"]);
    pendingSaves.shift()!();

    expect(await screen.findByText("Selection saved")).toBeInTheDocument();
    expect(screen.getByTestId("select-package-b")).toHaveTextContent(/^Selected$/);
  });

  it("shows how the tags were chosen under Research and insights", async () => {
    await renderResults("/creator?tab=research");

    const panel = await screen.findByTestId("keyword-research");
    expect(within(panel).getByText("YouTube evidence")).toBeInTheDocument();
    expect(
      within(panel).getByText(/1 subject tag matches sampled public result metadata; 1 is source-only\./),
    ).toBeInTheDocument();
    expect(within(panel).getByText("Search volume: unavailable.")).toBeInTheDocument();
  });

  it("folds the brief's provenance away under Research and insights", async () => {
    const user = userEvent.setup();
    await renderResults("/creator?tab=research", {
      ...RESULT,
      creator_brief: {
        target_audience: "Tamil quote lovers",
        field_provenance: { target_audience: { source: "inferred" } },
      },
    } as AnalyzeResponse);

    const trigger = await screen.findByRole("button", { name: /What you supplied vs inferred/ });
    expect(trigger).toHaveAttribute("aria-expanded", "false");
    await user.click(trigger);
    expect(await screen.findByText("Creator brief provenance")).toBeInTheDocument();
  });

  it("says why a first frame wasn't analysed instead of printing units on nothing", async () => {
    await renderResults("/creator?tab=research", {
      ...RESULT,
      retention_assistant: {
        risk_level: "low",
        opening: { status: "available", score: 72, clarity: "clear", specificity: "specific" },
        first_frame: {
          status: "unavailable",
          reason: "No on-screen text or first-visual description was supplied.",
          score: null,
        },
        pacing: {
          status: "available",
          format_assessment: "long_form_or_unspecified",
          word_count: 42,
          timing_confidence: "relative_stage_only",
        },
        quote_presentation: { status: "unavailable" },
      },
    } as AnalyzeResponse);

    expect(await screen.findByText("No on-screen text or first-visual description was supplied.")).toBeInTheDocument();
    expect(screen.getByText("42 words · timing relative stage only")).toBeInTheDocument();
    expect(screen.queryByText(/Unavailable words|Unavailables/)).not.toBeInTheDocument();
  });

  it("shows a quote Short's pacing under Research and insights", async () => {
    await renderResults("/creator?tab=research");

    const panel = await screen.findByTestId("pacing-analysis");
    expect(within(panel).getByRole("heading", { name: "Quote Short pacing" })).toBeInTheDocument();
    expect(within(panel).getByText("Quote length")).toBeInTheDocument();
    expect(within(panel).getByText("9 words")).toBeInTheDocument();
  });

  it("shows the decision and the checklist before publishing", async () => {
    await renderResults("/creator?tab=publish");

    expect(await screen.findByText("No decision to review yet")).toBeInTheDocument();
    expect(screen.getByText("No package chosen yet")).toBeInTheDocument();
  });
});

describe("Creator results: channel scope and the pre-upload checklist", () => {
  it("says the connected channel's history was applied, naming the channel", async () => {
    channelStatus = CONNECTED;
    await renderResults("/creator", { ...RESULT, creator_brief: { channel_scope: "connected", target_channel: "" } });

    const header = screen.getByRole("region", { name: "This package" });
    await waitFor(() =>
      expect(within(header).getByTestId("channel-scope")).toHaveTextContent("Channel history: applied (Kind of Lost)."),
    );
    expect(within(header).getByTestId("channel-scope")).toHaveAttribute("data-applied", "true");
  });

  it("says the history was not applied for a video made for another channel", async () => {
    channelStatus = CONNECTED;
    await renderResults("/creator", {
      ...RESULT,
      creator_brief: { channel_scope: "other", target_channel: "Therla Bro Facts" },
    });

    const scope = screen.getByTestId("channel-scope");
    await waitFor(() =>
      expect(scope).toHaveTextContent(
        "Channel history: not applied: this video is for Therla Bro Facts, and this tool only has history for Kind of Lost.",
      ),
    );
    expect(scope).toHaveAttribute("data-applied", "false");
  });

  it("says nothing about channel history for a run that never recorded it", async () => {
    await renderResults();
    expect(screen.queryByTestId("channel-scope")).not.toBeInTheDocument();
  });

  it("opens Before you publish with the checklist, what needs doing first", async () => {
    await renderResults("/creator?tab=publish", { ...RESULT, generation_quality: GATE_GREEN, upload_checklist: UPLOAD_CHECKLIST });

    const checklist = await screen.findByTestId("upload-checklist");
    const statuses = within(checklist).getAllByTestId("checklist-item").map((item) => item.getAttribute("data-status"));
    // The opening seconds lead, as the backend lists them; then what needs doing.
    expect(statuses).toEqual(["check", "action", "action", "check", "ok", "info", "info"]);
    expect(within(checklist).getByText("Made for kids answer")).toBeInTheDocument();
    // It comes before the decision and the manual acknowledgements.
    const publish = screen.getByRole("tabpanel", { name: "Before you publish" });
    expect(publish.firstElementChild?.firstElementChild).toBe(checklist);
  });

  it("shows no checklist block for a run that has none", async () => {
    await renderResults("/creator?tab=publish");
    expect(screen.queryByTestId("upload-checklist")).not.toBeInTheDocument();
  });
});

describe("Creator results: the package shaped for the channel", () => {
  it("shows it directly above the general package", async () => {
    await renderResults("/creator", {
      ...RESULT,
      channel_package: { profile: { key: "kol", name: "Kind of Lost", timezone: "Asia/Kolkata" }, title: "You were never too much" },
    });

    const card = await screen.findByTestId("channel-package");
    expect(within(card).getByRole("heading", { name: "Ready for Kind of Lost" })).toBeInTheDocument();
    const general = screen.getByTestId("package-card");
    expect(card.compareDocumentPosition(general) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
  });

  it("shows a package that has tags and a posting-time plan but no title", async () => {
    await renderResults("/creator", {
      ...RESULT,
      channel_package: {
        profile: { key: "kol", name: "Kind of Lost", timezone: "Asia/Kolkata" },
        title: "",
        titles: [],
        description: "",
        tags: ["sad quotes", "yt", "shorts"],
        timing_ideas: {
          timezone: "Asia/Kolkata",
          uploads_per_day: 1,
          slots: [
            { label: "Night", time_local: "22:00", window: "22:00-23:59", why: "", tested_videos: 0, median_views: null, status: "never tried" },
          ],
          tested: [],
          plan: ["Post at 22:00 for 14 days."],
          how_to_judge: [],
          verdict: "No posting time is proven better yet.",
          evidence_videos: 0,
        },
        notes: ["The titles could not be shaped for this channel; they are shown as written."],
      },
    });

    const card = await screen.findByTestId("channel-package");
    expect(within(card).getByTestId("channel-tags")).toHaveTextContent("sad quotes, yt, shorts");
    expect(within(card).getByRole("region", { name: "Posting-time plan" })).toHaveTextContent("Never tried");
    expect(within(card).getByTestId("channel-notes")).toHaveTextContent(
      "The titles could not be shaped for this channel; they are shown as written.",
    );
    expect(within(card).queryByRole("region", { name: "Title choices" })).not.toBeInTheDocument();
  });

  it("shows what was changed in the description, and each title once", async () => {
    const long = "Deep quotes about life that nobody ever told you about";
    await renderResults("/creator", {
      ...RESULT,
      channel_package: {
        profile: { key: "kol", name: "Kind of Lost", timezone: "Asia/Kolkata" },
        title: "You were never too much",
        titles: ["You were never too much", long],
        origins: ["the tool", "your idea"],
        moved_down: [{ title: long, reason: "longer than 50 characters" }],
        description: "Some people leave quietly.\n\n#shorts #quotes",
        description_notes: ["The body was shortened to keep the description within 4,900 characters."],
        description_left_out: ["His mother had been calling all night."],
      },
    });

    const card = await screen.findByTestId("channel-package");
    expect(within(card).getByTestId("channel-description-notes")).toHaveTextContent(
      "The body was shortened to keep the description within 4,900 characters.",
    );
    const leftOut = within(card).getByTestId("channel-description-left-out");
    expect(leftOut).toHaveTextContent("Left out of the description (1)");
    expect(leftOut).toHaveTextContent("His mother had been calling all night.");
    expect(within(within(card).getByTestId("channel-titles")).getAllByRole("listitem")).toHaveLength(1);
    expect(within(card).getAllByRole("button", { name: `Copy title: ${long}` })).toHaveLength(1);
  });

  it.each([["missing", undefined], ["empty", {}]])("shows nothing new when it is %s", async (_name, channel_package) => {
    await renderResults("/creator", { ...RESULT, channel_package });
    const general = await screen.findByTestId("package-card");
    expect(screen.queryByTestId("channel-package")).not.toBeInTheDocument();
    // The general package is still all the tab holds.
    const tab = screen.getByRole("tabpanel", { name: "Package" });
    expect(tab.children).toHaveLength(1);
    expect(tab).toContainElement(general);
  });
});
