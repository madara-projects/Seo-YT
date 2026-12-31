import { describe, expect, it } from "vitest";
import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { PackagingStage } from "./PackagingStage";
import { BREAKDOWN } from "@/test/fixtures/opportunity";
import { GATE_GREEN, GATE_LEGACY_GREEN, GATE_NOT_VERIFIED, GATE_RED, UPLOAD_CHECKLIST } from "@/test/fixtures/gate";
import type { AnalyzeResponse, PackageOption } from "@/api/types";

const PREDICTION_CLAIM = /(?<!not a )predict(s|ed|ion)? (of )?(views|reach|ctr)|expected views|will get \d|guarantee/i;

const OPTION: PackageOption = {
  id: "package-a", packageId: "package-a", label: "Package A", primary: true,
  title: "Cold Brew Coffee at Home With Just a Mason Jar", description: "Make cold brew at home.",
  tags: ["cold brew"], hashtags: ["#ColdBrew"], language: "english", thumbnailText: "COLD BREW",
  thumbnailVisual: "A mason jar", viewerPromise: "Smooth coffee", whySuggested: "", approach: "",
  packageIntent: "", bestFor: "", misleadingRisk: "", qualityStatus: "", titleQualityScore: 7.4,
  source: "Generated", mechanism: "", reason: "",
};

function renderStage(opportunityScore: Record<string, unknown>) {
  const data = { opportunity_gap_analysis: { opportunity_score: opportunityScore } } as AnalyzeResponse;
  return render(
    <PackagingStage data={data} options={[OPTION]} chosen={null} selectionStatus="unrecorded" onSelect={() => undefined} />,
  );
}

function opportunityCard() {
  const card = document.querySelector<HTMLElement>('[data-stat="Opportunity score"]');
  if (!card) throw new Error("No opportunity card");
  return card;
}

describe("PackagingStage opportunity score", () => {
  it("shows the five inputs, missing data and confidence next to the score", async () => {
    renderStage({ score: 48.34, label: "WORKABLE", breakdown: BREAKDOWN });
    const card = within(opportunityCard());

    expect(card.getByText("48 / 100")).toBeInTheDocument();
    expect(card.getByText("Medium input confidence")).toBeInTheDocument();
    // The score has no title input: it is one figure for the run, not one per option.
    expect(
      card.getByText("Local heuristic for this run's research, the same for every option. Not a prediction of views."),
    ).toBeInTheDocument();
    await userEvent.click(card.getByRole("button", { name: /why this score/i }));
    expect(card.getAllByTestId("opportunity-input")).toHaveLength(5);
    expect(card.getByRole("list", { name: "Missing data" })).toBeInTheDocument();
    expect(opportunityCard().textContent).not.toMatch(PREDICTION_CLAIM);
  });

  it("explains an unmeasured score", async () => {
    renderStage({
      score: null, label: "UNMEASURED",
      breakdown: { ...BREAKDOWN, score: null, confidence: "none", warnings: ["No competitor results were available."] },
    });
    const card = within(opportunityCard());

    // The value and its source chip both say so; no "0 / 100".
    expect(card.getAllByText("Unavailable")).toHaveLength(2);
    expect(card.getByText("No input confidence")).toBeInTheDocument();
    await userEvent.click(card.getByRole("button", { name: /why this score/i }));
    expect(card.getByText("No competitor results were available.")).toBeInTheDocument();
  });
});

function renderWithQuality(generation_quality: AnalyzeResponse["generation_quality"]) {
  const data = { generation_quality } as AnalyzeResponse;
  return render(
    <PackagingStage data={data} options={[OPTION]} chosen={null} selectionStatus="unrecorded" onSelect={() => undefined} />,
  );
}

describe("PackagingStage accuracy and rules check", () => {
  it("shows a RED verdict with its reasons above the copy controls, which stay but are marked", () => {
    renderWithQuality({
      status: "fail",
      passed: false,
      verdict: "RED",
      issues: [
        { code: "no_acceptable_title", field: "titles", severity: "error", message: "No title candidate passed the local quality gate." },
      ],
      warnings: [],
    });
    const banner = within(screen.getByRole("region", { name: "Accuracy and rules check" }));
    // No sections on this verdict: it is the older check, and says so.
    expect(banner.getByText("Failed the older format check")).toBeInTheDocument();
    expect(banner.getByText(/not ready to upload/)).toBeInTheDocument();
    expect(banner.getByText("No title candidate passed the local quality gate.")).toBeInTheDocument();

    const card = within(screen.getByTestId("package-card"));
    // The verdict's one label, beside the copy control, with "not upload-ready" said too.
    expect(card.getByTestId("failed-gate-chip")).toHaveTextContent("Failed the older format check: not upload-ready");
    expect(card.getByText(/fix the notes above before copying/)).toBeInTheDocument();
    expect(card.getByRole("button", { name: /copy all/i })).toBeInTheDocument();
  });

  it("shows a YELLOW verdict's warnings, which the per-title status does not carry", () => {
    renderWithQuality({
      status: "pass",
      passed: true,
      verdict: "YELLOW",
      issues: [],
      warnings: ["Only 2 materially distinct title alternative(s) passed; the result was not padded."],
    });
    const banner = within(screen.getByRole("region", { name: "Accuracy and rules check" }));
    expect(banner.getByText("Older format check: read the notes")).toBeInTheDocument();
    expect(banner.getByText(/Only 2 materially distinct title alternative/)).toBeInTheDocument();
    expect(screen.queryByText("Not upload-ready")).not.toBeInTheDocument();
  });

  it("never reads a missing verdict as a pass, and treats a failed status without one as RED", () => {
    const { unmount } = renderWithQuality(undefined);
    expect(screen.getByRole("region", { name: "Accuracy and rules check" })).toHaveTextContent("Not checked");
    unmount();

    renderWithQuality({ status: "fail", passed: false, issues: ["Description is empty."] });
    expect(screen.getByRole("region", { name: "Accuracy and rules check" })).toHaveTextContent("Failed the older format check");
  });

  it("GREEN from the accuracy gate: verified, with the removed titles one click away", () => {
    renderWithQuality(GATE_GREEN);
    const banner = within(screen.getByRole("region", { name: "Accuracy and rules check" }));
    expect(banner.getByText("Accurate and within the rules")).toBeInTheDocument();
    expect(
      banner.getByText("Accurate to your script and within YouTube's rules. This check cannot predict views."),
    ).toBeInTheDocument();
    expect(banner.getByTestId("check-accuracy")).toHaveTextContent("Verified by rules and a model review");
    expect(banner.getByText("Titles removed and why (2)")).toBeInTheDocument();
    expect(screen.queryByText("Not upload-ready")).not.toBeInTheDocument();
    // The panel copy that used to call a pass a "quality check" is gone.
    expect(document.body.textContent).not.toMatch(/quality check|quality score/i);
  });

  it("YELLOW when the wording could not be verified: usable, and says to read the titles", () => {
    renderWithQuality(GATE_NOT_VERIFIED);
    const banner = within(screen.getByRole("region", { name: "Accuracy and rules check" }));
    expect(banner.getByText("Accuracy not verified")).toBeInTheDocument();
    expect(banner.getByText(/Read the titles, description and thumbnail text against your script yourself/)).toBeInTheDocument();
    expect(screen.queryByText("Not upload-ready")).not.toBeInTheDocument();
  });

  it("RED from the accuracy gate lists what the script does not support", () => {
    renderWithQuality(GATE_RED);
    const banner = within(screen.getByRole("region", { name: "Accuracy and rules check" }));
    expect(banner.getByText("Failed the accuracy and rules check")).toBeInTheDocument();
    expect(banner.getByRole("list", { name: "Texts that failed the accuracy check" })).toHaveTextContent(
      "Your script says the snow is imagined; this states it as fact.",
    );
    expect(within(screen.getByTestId("package-card")).getByTestId("failed-gate-chip")).toHaveTextContent(
      "Failed the accuracy and rules check: not upload-ready",
    );
  });

  it("an older saved run says which rules checked it", () => {
    renderWithQuality(GATE_LEGACY_GREEN);
    expect(screen.getByTestId("legacy-rules")).toHaveTextContent("Checked with the older format-only rules");
    expect(screen.getByRole("region", { name: "Accuracy and rules check" })).not.toHaveTextContent(/Accurate to your script and within/);
  });
});

function renderData(data: Partial<AnalyzeResponse>, option: PackageOption = OPTION) {
  return render(
    <PackagingStage
      data={data as AnalyzeResponse}
      options={[option]}
      chosen={null}
      selectionStatus="unrecorded"
      onSelect={() => undefined}
    />,
  );
}

describe("PackagingStage viewer promise", () => {
  it("shows nothing when the package has no viewer promise", () => {
    // package_builder sends "" unless the creator wrote a promise.
    renderData({}, { ...OPTION, viewerPromise: "" });
    expect(screen.queryByRole("heading", { name: "Viewer promise" })).not.toBeInTheDocument();
    expect(screen.queryByTestId("viewer-promise")).not.toBeInTheDocument();
    // The other creative note is still there.
    expect(screen.getByRole("heading", { name: "Thumbnail direction" })).toBeInTheDocument();
  });

  it("shows the creator's own promise as theirs, not as generated", () => {
    renderData({ creator_brief: { viewer_promise: " Smooth coffee " } } as Partial<AnalyzeResponse>);
    const panel = screen.getByTestId("viewer-promise");
    expect(panel).toHaveTextContent("Smooth coffee");
    expect(within(panel).getByText("From your brief")).toBeInTheDocument();
    expect(within(panel).queryByText("Generated")).not.toBeInTheDocument();
  });

  it("keeps the Generated label for a promise that is not the brief's own text (an older result)", () => {
    renderData({ creator_brief: { viewer_promise: "" } } as Partial<AnalyzeResponse>);
    const panel = screen.getByTestId("viewer-promise");
    expect(panel).toHaveTextContent("Smooth coffee");
    expect(within(panel).getByText("Generated")).toBeInTheDocument();
  });
});

describe("PackagingStage upload timing", () => {
  // `build_upload_timing` (analysis/strategy_layer.py) when no slot passes the chance test.
  const STATEMENT =
    "YouTube's own guidance says publish time is not known to affect a video's long-term performance; posting when your audience is active can help early views only.";
  const SOURCE = "https://support.google.com/youtube/answer/141805";
  const HINT =
    "When your viewers are online: YouTube Analytics shows them most active on Friday, 6 PM–9 PM Asia/Kolkata (28 observations). That can help early views only; it says nothing about how the video will perform.";
  const NO_SLOT =
    "This channel's history does not separate posting times: across 45 measured Shorts, no time slot's first-window views differ from the rest by more than chance (3 slots tested with a rank-sum test at the 5% bar, allowing for the number of slots). No posting time is recommended.";
  const NO_PATTERN = {
    recommended_day: "Any day",
    recommended_time: "Any time",
    timezone: "Asia/Kolkata",
    confidence: "NONE",
    basis: "no_reliable_pattern",
    today_recommendation:
      "No posting time is shown to perform better on this channel. Publish when the video is ready; if you want viewers online at release, yours are most active on Friday, 6 PM–9 PM Asia/Kolkata.",
    today_time: "Any time",
    today_timezone: "Asia/Kolkata",
    explanation: `${NO_SLOT} ${STATEMENT} (Source: ${SOURCE}) ${HINT}`,
    sample_size: 45,
    personalized: false,
    pattern_status: "no_slot_separates",
    owned_history_applicable: true,
    audience_activity_hint: HINT,
    youtube_statement: STATEMENT,
    youtube_statement_source: SOURCE,
  };

  it("shows no slot when the channel's history does not separate posting times", () => {
    renderData({ upload_timing: NO_PATTERN });
    const panel = screen.getByTestId("upload-timing-guidance");
    expect(panel).toHaveAttribute("data-timing", "no_pattern");
    expect(within(panel).getByText("Your channel's history does not separate posting times")).toBeInTheDocument();
    expect(within(panel).getByText(NO_SLOT)).toBeInTheDocument();
    expect(within(panel).getByText("No reliable pattern")).toBeInTheDocument();
    // "Any day" / "Any time" are not a slot, and confidence NONE is not a confidence.
    expect(panel).not.toHaveTextContent("Any day");
    expect(panel).not.toHaveTextContent("Any time");
    expect(panel).not.toHaveTextContent(/confidence/i);
    expect(panel).not.toHaveTextContent("NONE");
    expect(panel).toHaveTextContent("Upload when the video is ready.");
  });

  it("shows YouTube's own statement with its source link, and the audience hint once", () => {
    renderData({ upload_timing: NO_PATTERN });
    const panel = screen.getByTestId("upload-timing-guidance");
    const statement = within(panel).getByTestId("youtube-statement");
    expect(statement).toHaveTextContent(STATEMENT);
    const link = within(statement).getByRole("link", { name: /Source/ });
    expect(link).toHaveAttribute("href", SOURCE);
    expect(link).toHaveAttribute("target", "_blank");
    expect(link).toHaveAttribute("rel", "noreferrer");
    // The backend's paragraph already holds the statement, its source and the hint: each is printed once.
    expect(within(panel).getByTestId("audience-hint")).toHaveTextContent(HINT);
    expect(panel.textContent!.split("YouTube Analytics shows them most active")).toHaveLength(2);
    expect(panel.textContent!.split("publish time is not known to affect")).toHaveLength(2);
    expect(panel).not.toHaveTextContent("(Source: https://");
    expect(within(panel).getAllByRole("link")).toHaveLength(1);
  });

  it("says the connected channel's history was not used when the video is for another channel", () => {
    renderData({
      upload_timing: {
        ...NO_PATTERN,
        pattern_status: "history_not_applicable",
        owned_history_applicable: false,
        audience_activity_hint: null,
        explanation: `This video is for a channel other than the connected one, so the connected channel's history and audience activity were not used. No posting time is recommended. ${STATEMENT} (Source: ${SOURCE})`,
      },
    });
    const panel = screen.getByTestId("upload-timing-guidance");
    expect(within(panel).getByText("The connected channel's history was not used for this video")).toBeInTheDocument();
    expect(within(panel).getByText("History not used")).toBeInTheDocument();
    expect(panel).not.toHaveTextContent("Your channel's history does not separate posting times");
    expect(within(panel).queryByTestId("audience-hint")).not.toBeInTheDocument();
  });

  it("an older payload with no reason still shows no slot, under the one heading that is always true", () => {
    renderData({
      upload_timing: {
        basis: "no_reliable_pattern",
        personalized: false,
        // Left in the payload by an older field; it must not be shown.
        recommended_day: "Friday",
        recommended_time: "10 PM–12 AM",
        timezone: "Asia/Kolkata",
        today_recommendation: "Use tonight's window.",
        confidence: "LOW",
        explanation: "Your 46 linked Shorts do not separate posting slots beyond chance.",
      },
    });
    const panel = screen.getByTestId("upload-timing-guidance");
    expect(within(panel).getByText("No posting time is recommended")).toBeInTheDocument();
    expect(panel).not.toHaveTextContent("10 PM");
    expect(panel).not.toHaveTextContent("Friday");
    expect(panel).not.toHaveTextContent("tonight");
    expect(panel).not.toHaveTextContent(/confidence/i);
  });

  // `build_upload_timing` when one slot passed the test: the only answer that carries a slot.
  const PASSED = {
    basis: "historical_channel_data",
    personalized: true,
    recommended_day: "Friday",
    recommended_time: "6 PM–8 PM",
    timezone: "Asia/Kolkata",
    today_time: "6 PM–8 PM",
    today_recommendation: "Today matches the day in your history.",
    confidence: "MEDIUM",
    pattern_status: "passed",
    rules_version: "timing-v2-2026-12",
    stale: false,
    explanation: "Based on publication times for 46 owned channel videos.",
  };

  it("shows a window from the channel's own history as that, with YouTube's own statement beside it", () => {
    renderData({ upload_timing: PASSED });
    const panel = within(screen.getByTestId("upload-timing-guidance"));
    expect(screen.getByTestId("upload-timing-guidance")).toHaveAttribute("data-timing", "personal");
    expect(panel.getByText("Friday · 6 PM–8 PM Asia/Kolkata")).toBeInTheDocument();
    expect(panel.getByText("Your history · medium confidence")).toBeInTheDocument();
    expect(panel.getByText(/publish time is not known to affect a video's long-term performance/)).toBeInTheDocument();
    expect(panel.getByRole("link", { name: /Source/ })).toHaveAttribute("href", "https://support.google.com/youtube/answer/141805");
  });

  it("shows nothing for today when today_recommendation is empty", () => {
    // The backend sends "" when it has nothing to say about today.
    renderData({ upload_timing: { ...PASSED, today_recommendation: "" } });
    const panel = screen.getByTestId("upload-timing-guidance");
    expect(within(panel).getByText("Friday · 6 PM–8 PM Asia/Kolkata")).toBeInTheDocument();
    // No empty "If uploading today" box, and no window left hanging under it.
    expect(panel).not.toHaveTextContent("If uploading today");
    expect(panel).not.toHaveTextContent("Window: 6 PM–8 PM");
  });

  it.each([
    ["no_slot_separates", "Your channel's history does not separate posting times"],
    ["slot_confounded_with_period", "Posting times and your upload schedule changed together, so no time can be singled out"],
    ["not_yet_confirmed", "A time slot is ahead so far, but not for long enough to name it"],
    ["first_window_depends_on_upload_hour", "Early view counts on this channel depend on the upload hour, so times are not compared yet"],
    ["some_status_from_a_newer_server", "No posting time is recommended"],
  ])("pattern_status %s: its heading and no slot", (pattern_status, heading) => {
    renderData({ upload_timing: { ...NO_PATTERN, pattern_status, stale: false, rules_version: "timing-v2-2026-12" } });
    const panel = screen.getByTestId("upload-timing-guidance");
    expect(panel).toHaveAttribute("data-timing", "no_pattern");
    expect(within(panel).getByText(heading)).toBeInTheDocument();
    expect(within(panel).queryByTestId("timing-window")).not.toBeInTheDocument();
    // The status itself is never printed.
    expect(panel).not.toHaveTextContent(pattern_status);
  });

  it.each([
    ["basis and personalized claim a slot, the test did not pass", { ...PASSED, pattern_status: "no_slot_separates" }],
    ["passed, but marked stale", { ...PASSED, stale: true, stale_note: "computed with the older method" }],
    ["passed, with nothing saying the answer is current", { ...PASSED, stale: undefined, rules_version: undefined }],
    ["no pattern_status at all (a run saved before it)", { ...PASSED, pattern_status: undefined, stale: undefined, rules_version: undefined }],
    ["a status this build does not know, beside a slot", { ...PASSED, pattern_status: "passed_with_flying_colours" }],
  ])("renders no slot when %s", (_name, upload_timing) => {
    renderData({ upload_timing });
    const panel = screen.getByTestId("upload-timing-guidance");
    expect(panel).not.toHaveAttribute("data-timing", "personal");
    expect(within(panel).queryByTestId("timing-window")).not.toBeInTheDocument();
    expect(panel).not.toHaveTextContent("Friday");
    expect(panel).not.toHaveTextContent("6 PM");
    expect(panel).not.toHaveTextContent(/confidence|Your history ·|If uploading today/i);
    expect(within(panel).getByText("No posting time is recommended")).toBeInTheDocument();
    expect(panel).toHaveTextContent("Upload when the video is ready.");
  });

  it("a stale saved answer says it was computed with the older method, as the server rewrote it", () => {
    // What `stale_timing_view` returns for a History run that held "Wednesday 10 PM, MEDIUM".
    const rewritten =
      "This saved posting-time note was computed with the older method, which could name a slot that chance, a growing channel or a changed upload schedule explains. It is kept as a record only. No posting time is recommended from it.";
    renderData({
      upload_timing: {
        ...NO_PATTERN,
        pattern_status: "stale_saved_result",
        stale: true,
        stale_note: "computed with the older method",
        today_recommendation: "",
        audience_activity_hint: HINT,
        saved_result: { basis: "historical_channel_data", personalized: true, confidence: "MEDIUM", recommended_day: "Wednesday", recommended_time: "10:00 PM - 12:00 AM" },
        explanation: `${rewritten} ${STATEMENT} (Source: ${SOURCE})`,
      },
    });
    const panel = screen.getByTestId("upload-timing-guidance");
    expect(panel).toHaveAttribute("data-timing", "stale");
    expect(within(panel).getByText("Computed with the older method")).toBeInTheDocument();
    expect(within(panel).getByTestId("timing-explanation")).toHaveTextContent(rewritten);
    expect(panel).not.toHaveTextContent("Wednesday");
    expect(panel).not.toHaveTextContent("10:00 PM");
    expect(panel).not.toHaveTextContent(/MEDIUM|medium confidence/);
    // The saved answer's audience hours are as old as the answer.
    expect(within(panel).queryByTestId("audience-hint")).not.toBeInTheDocument();
    expect(within(panel).getByTestId("youtube-statement")).toHaveTextContent(STATEMENT);
  });

  it("an older general starting window is not shown: it had no source", () => {
    renderData({
      upload_timing: {
        basis: "general_recommendation",
        personalized: false,
        recommended_day: "Saturday",
        recommended_time: "6 PM–8 PM",
        timezone: "UTC",
        today_recommendation: "Suggested starting window: 6 PM–8 PM UTC.",
        confidence: "LOW",
        explanation: "Shorts tend to do well on Saturday evenings.",
      },
    });
    const panel = screen.getByTestId("upload-timing-guidance");
    expect(panel).toHaveAttribute("data-timing", "stale");
    expect(within(panel).getByText("Computed with the older method")).toBeInTheDocument();
    expect(panel).not.toHaveTextContent("Saturday");
    expect(panel).not.toHaveTextContent("6 PM");
    expect(panel).not.toHaveTextContent("If uploading today");
    expect(panel).not.toHaveTextContent(/confidence/i);
  });

  it("says so when no timing was returned", () => {
    renderData({});
    expect(screen.getByTestId("upload-timing-guidance")).toHaveTextContent("No timing guidance was returned for this package.");
  });
});

describe("PackagingStage tags, thumbnail text and scores", () => {
  const SHORT: PackageOption = {
    ...OPTION,
    tags: ["new york subway", "santa delivery math", "yt", "shorts"],
    thumbnailText: "SUNNY DAY FLOOD",
    thumbnailSource: "creator_direction",
  };

  it("counts the tags the way YouTube does and draws the fixed tags as fixed", () => {
    renderData(
      {
        keyword_research: {
          selected_keywords: [
            { keyword: "new york subway", classification: "topic", demand_state: "searched" },
            { keyword: "santa delivery math", classification: "topic", demand_state: "not_found" },
          ],
        },
      },
      SHORT,
    );
    const card = within(screen.getByTestId("package-card"));
    // 15 + 2, then 19 + 2, then yt and shorts, with three separators.
    expect(card.getByTestId("tag-length")).toHaveTextContent("49 / 500");
    const tags = within(card.getByRole("list", { name: "Video tags" })).getAllByRole("listitem");
    expect(tags.map((tag) => tag.getAttribute("data-demand"))).toEqual(["searched", "not_found", null, null]);
    expect(tags.map((tag) => tag.getAttribute("data-fixed"))).toEqual([null, null, "true", "true"]);
    expect(card.getByText(/yt and shorts are your fixed tags/)).toBeInTheDocument();
  });

  const THUMBNAIL_NOTE =
    "A Short's thumbnail is not shown in the Shorts feed, where most Shorts are watched. This text is seen only where thumbnails appear, such as your channel page and search results.";

  it("says where the thumbnail text came from, with the backend's own note on a Short's thumbnail", () => {
    renderData({}, { ...SHORT, thumbnailNote: THUMBNAIL_NOTE });
    expect(screen.getByTestId("thumbnail-source")).toHaveTextContent("(from your thumbnail direction)");
    expect(screen.getByTestId("thumbnail-note")).toHaveTextContent(THUMBNAIL_NOTE);
    expect(screen.getByText(/The Shorts feed shows no thumbnail\./)).toBeInTheDocument();
  });

  it("says nothing about the Shorts feed on a package that carries no thumbnail note (a long video)", () => {
    renderData({}, SHORT);
    expect(screen.queryByTestId("thumbnail-note")).not.toBeInTheDocument();
    expect(screen.queryByTestId("thumbnail-replaced")).not.toBeInTheDocument();
    expect(screen.getByTestId("package-heuristics")).not.toHaveTextContent(/On a Short the thumbnail/);
  });

  it("shows the thumbnail line the accuracy check refused beside the one that replaced it", () => {
    renderData({}, { ...SHORT, thumbnailText: "SUBWAYS COULD FLOOD", thumbnailTextReplaced: "SUNNY DAY FLOOD" });
    const replaced = screen.getByTestId("thumbnail-replaced");
    expect(replaced).toHaveTextContent("Replaces SUNNY DAY FLOOD, which the accuracy check refused because it did not match your script.");
  });

  it("captions the lead title's wording score with the backend's own description of it", () => {
    const meaning =
      "Grades the title's wording against this tool's own checklist. It is not a CTR prediction and not a views prediction.";
    renderData({ ctr_prediction: { kind: "title_wording_heuristic", is_prediction: false, label: "STRONG", label_meaning: meaning } }, SHORT);
    const wording = document.querySelector<HTMLElement>('[data-stat="Package A title wording score"]');
    expect(wording).toHaveTextContent(meaning);
    // The grade itself ("STRONG") is not printed: it would read as a result.
    expect(wording).not.toHaveTextContent("STRONG");
  });

  it.each([
    ["title", "(from the title)"],
    ["writer", "(written for this title)"],
    ["creator_direction", "(from your thumbnail direction)"],
  ])("labels a %s thumbnail text", (source, label) => {
    renderData({}, { ...SHORT, thumbnailSource: source });
    expect(screen.getByTestId("thumbnail-source")).toHaveTextContent(label);
    expect(screen.getByTestId("thumbnail-line")).toHaveTextContent(`Suggested text: SUNNY DAY FLOOD ${label}`);
    expect(screen.getByTestId("thumbnail-mock")).toHaveAttribute("data-line", "suggested");
  });

  const NO_LINE_NOTE =
    "No thumbnail line is suggested for this title: nothing short and complete could be said without cutting a sentence. Write your own line, or leave the image without text.";

  it("says no thumbnail line was suggested, with the backend's note, and never draws an empty box", () => {
    renderData({}, { ...SHORT, thumbnailText: "", thumbnailSource: "none", thumbnailNote: `${NO_LINE_NOTE} ${THUMBNAIL_NOTE}` });
    const line = screen.getByTestId("thumbnail-line");
    expect(line).toHaveAttribute("data-line", "none");
    expect(line).toHaveTextContent(/^No thumbnail line suggested: write your own$/);
    expect(line).not.toHaveTextContent(/Suggested text|Unavailable/);
    expect(screen.queryByTestId("thumbnail-source")).not.toBeInTheDocument();
    expect(screen.getByTestId("thumbnail-note")).toHaveTextContent(`${NO_LINE_NOTE} ${THUMBNAIL_NOTE}`);
    // The mock says so in small plain type, not in the thumbnail's own lettering.
    const mock = screen.getByTestId("thumbnail-mock");
    expect(mock).toHaveAttribute("data-line", "none");
    expect(within(mock).getByText("No thumbnail line suggested")).not.toHaveClass("uppercase");
    expect(within(mock).getByText("No thumbnail line suggested")).not.toHaveClass("font-display");
  });

  it.each([
    ["WATCH THIS", "fallback"],
    ["WATCH THIS", "title"],
    ["NEW YORK SUBWAY", "fallback"],
  ])("an older run's placeholder %s (%s) is not styled as a suggestion", (text, source) => {
    renderData({}, { ...SHORT, thumbnailText: text, thumbnailSource: source });
    expect(screen.getByTestId("thumbnail-line")).toHaveTextContent(/^No thumbnail line suggested: write your own$/);
    expect(screen.getByTestId("thumbnail-mock")).toHaveAttribute("data-line", "none");
    expect(screen.getByTestId("thumbnail-mock")).not.toHaveTextContent(text);
    expect(screen.getByTestId("package-heuristics")).not.toHaveTextContent(text);
  });

  it("a refused line with nothing in its place is said as that, not as a replacement", () => {
    renderData({}, { ...SHORT, thumbnailText: "", thumbnailSource: "none", thumbnailTextReplaced: "TWO CUPS OUT", thumbnailNote: NO_LINE_NOTE });
    expect(screen.getByTestId("thumbnail-replaced")).toHaveTextContent(
      "The accuracy check refused TWO CUPS OUT because it did not match your script, and no other line stood in for it.",
    );
    expect(screen.getByTestId("thumbnail-replaced")).not.toHaveTextContent(/^Replaces/);
  });

  it("says when the description is the creator's own words because the written one was refused", () => {
    const trace = { description_fallback: { used: true, cause: "misleading_framing", attempted: true, stage: "review", passed: true } };
    const first = renderData({ generation_trace: trace }, SHORT);
    expect(screen.getByTestId("description-fallback-note")).toHaveTextContent(
      /^This description is taken straight from your script, because the written one was refused \(it could mislead a viewer about what the video shows\)\.$/,
    );
    first.unmount();
    // Tried and not kept, never tried, or no trace: the description is the written one, and nothing is said.
    for (const description_fallback of [{ used: false, cause: "misleading_framing", attempted: true, stage: "review", passed: false }, { used: false, cause: "", attempted: false, stage: "" }, undefined]) {
      const view = renderData({ generation_trace: { description_fallback } }, SHORT);
      expect(screen.queryByTestId("description-fallback-note")).not.toBeInTheDocument();
      view.unmount();
    }
  });

  it("claims no source for a run that recorded none", () => {
    renderData({}, { ...SHORT, thumbnailSource: "" });
    expect(screen.queryByTestId("thumbnail-source")).not.toBeInTheDocument();
  });

  it("keeps the scores folded away and says what they are", () => {
    renderData({}, SHORT);
    const heuristics = screen.getByTestId("package-heuristics");
    expect(heuristics.tagName).toBe("DETAILS");
    expect(heuristics).not.toHaveAttribute("open");
    expect(within(heuristics).getByText("Heuristic scores and creative notes (optional)")).toBeInTheDocument();
    expect(within(heuristics).getByTestId("scores-note")).toHaveTextContent(/no score related to their views/);
    const wording = document.querySelector<HTMLElement>('[data-stat="Package A title wording score"]');
    expect(wording).toHaveTextContent("7.4 / 10");
    expect(wording).toHaveTextContent("It measures nothing about clicks, search demand or views.");
    expect(heuristics.textContent).not.toMatch(/\bCTR\b|title quality|title-writing/i);
  });

  it("copies the pre-upload checklist with the whole package, and only there", async () => {
    const copied: string[] = [];
    Object.defineProperty(navigator, "clipboard", {
      configurable: true,
      value: { writeText: async (text: string) => void copied.push(text) },
    });
    renderData({ upload_checklist: UPLOAD_CHECKLIST }, SHORT);
    const card = within(screen.getByTestId("package-card"));

    await userEvent.click(card.getByRole("button", { name: "Copy all" }));
    await userEvent.click(card.getByRole("button", { name: "Copy tags" }));

    expect(copied[0]).toContain("BEFORE YOU UPLOAD (notes, not for pasting into YouTube)");
    expect(copied[0]).toContain("[ ] DO: Altered or synthetic content: answer Yes");
    expect(copied[1]).toBe("new york subway, santa delivery math, yt, shorts");
  });
});
