import { expect, test, type Page } from "@playwright/test";
import { VIEWPORTS, blockWrites, collectErrors, expectNoHorizontalOverflow } from "./helpers";

/**
 * The Creator's two screens against the running backend. `/analyze` is
 * answered here, so no test spends YouTube quota or calls Gemini, and the
 * selection save is answered too, so nothing is written to History.
 * Requires `docker compose up -d`.
 */

const RESULT = {
  title: "Why silence hurts more than words",
  description: "A short reflection on the things we never say.",
  tags: ["silence hurts", "unsaid words", "shorts"],
  hashtags: ["#shorts", "#silence"],
  generation_source: "gemini",
  history_run_id: 9001,
  research_warnings: ["Only 2 public results matched the topic; research was limited."],
  keyword_research: { diagnostics: { youtube_results_unique: 150 } },
  title_variants: ["The words I never said"],
  title_thumbnail_packages: [
    { package_id: "package-a", title: "Why silence hurts more than words", quality_status: "approved", misleading_risk: "low" },
    { package_id: "package-b", title: "Silence says everything", quality_status: "approved", misleading_risk: "low" },
  ],
};

// The longest title is over the channel's 50 characters, so it was moved down; it is still in `titles`.
const LONG_TITLE = "Deep quotes about life that nobody ever told you about";

/** `channel_package` as the backend joins it for a channel it holds a profile for. */
const CHANNEL_PACKAGE = {
  profile: { key: "kind_of_lost", name: "Kind of Lost", timezone: "Asia/Kolkata" },
  title: "You were never too much",
  titles: ["You were never too much", "The night you stopped asking", LONG_TITLE],
  origins: ["your idea", "the tool", "the tool"],
  moved_down: [{ title: LONG_TITLE, reason: "longer than 50 characters" }],
  title_notes: ["1 title is longer than this channel's 50 characters and was moved down."],
  tags: ["sad quotes", "letting go", "moving on quotes", "yt", "shorts"],
  tags_added: [{ tag: "moving on quotes", seed: "letting go" }],
  tag_notes: ["Your own 2 tags come first.", "Added 1 tag from YouTube's search suggestions about this video."],
  description: "Some people leave quietly.\n\nFor anyone who stayed too long.\n\n#shorts #healing #quotes\n\nMusic: Pixabay",
  hashtags: ["#shorts", "#healing", "#quotes"],
  description_notes: [
    "No exact quote was given, so the description starts with its opening line.",
    "Your own hashtags come right after #shorts.",
    "Left out a made-up hashtag: #sadquotesforyou.",
  ],
  description_left_out: ["His mother had been calling all night."],
  timing_ideas: {
    timezone: "Asia/Kolkata",
    uploads_per_day: 2,
    slots: [
      { label: "Night", time_local: "22:00", window: "22:00-23:59", why: "The hour of this channel's best first hours so far.", tested_videos: 31, median_views: 1098, status: "tried" },
      { label: "Morning", time_local: "09:00", window: "08:00-09:59", why: "", tested_videos: 0, median_views: null, status: "never tried" },
    ],
    tested: [{ window: "22:00-23:59", videos: 31, median_views: 1098, best_title: "Silence says everything" }],
    plan: ["Post at 22:00 and 09:00 for 14 days."],
    how_to_judge: ["Compare the views of each film 48 hours after it went out."],
    verdict: "No posting time is proven better yet.",
    evidence_videos: 31,
  },
  notes: ["House rules from this channel's YouTube Studio numbers of 29 December 2026."],
};

/** What the creator types into "For your channel package (optional)", by label, and the request field it becomes. */
const CHANNEL_FIELDS = [
  { label: "Your own title ideas", field: "title_ideas", typed: "The night you left\nNobody asked", sent: "The night you left\nNobody asked" },
  { label: "Your own tags", field: "tag_ideas", typed: "sad quotes, letting go", sent: "sad quotes, letting go" },
  { label: "Who is this video for?", field: "description_line", typed: "For anyone who stayed too long #healing", sent: "For anyone who stayed too long #healing" },
  { label: "Keep back (do not name)", field: "keep_back", typed: "his mother, Kabir, the call", sent: "his mother, Kabir, the call" },
  { label: "Uploads per day", field: "uploads_per_day", typed: "2", sent: 2 },
  { label: "Facts for the description", field: "description_facts", typed: "Most people never say goodbye out loud.", sent: "Most people never say goodbye out loud." },
  { label: "Sources", field: "sources", typed: "A study of 2,000 adults, 2024", sent: "A study of 2,000 adults, 2024" },
  { label: "Credits for this video", field: "credits", typed: "Music: Pixabay", sent: "Music: Pixabay" },
] as const;

async function mockAnalyze(page: Page, bodies: unknown[], result: unknown = RESULT) {
  await page.route("**/analyze", (route) => {
    bodies.push(route.request().postDataJSON());
    return route.fulfill({ json: result });
  });
  await page.route("**/api/history/runs/9001", (route) => route.fulfill({ json: { id: 9001, selected_package: null } }));
  await page.route("**/api/history/runs/9001/selection", (route) => route.fulfill({ json: { status: "selected" } }));
}

/** Nothing a test does may change saved data: writes are answered by its own routes or aborted. */
test.beforeEach(async ({ page }) => {
  await blockWrites(page);
});

test.describe("Creator", () => {
  test("explains filtered research without a toast covering package controls", async ({ page }) => {
    await page.setViewportSize(VIEWPORTS.mobile);
    await mockAnalyze(page, []);
    await page.goto("/creator");
    await page.getByLabel("Script").fill("A quote about memories.");
    await page.getByRole("button", { name: "Generate package" }).click();
    await expect(page.getByTestId("package-card")).toBeVisible();
    await expect(page.locator("[data-sonner-toast]")).toHaveCount(0);
    await page.getByRole("tab", { name: "Research and insights" }).click();
    await expect(page.getByTestId("research-accounting")).toContainText("150 unique videos retrieved; 0 passed relevance checks.");
  });
  test("generates a long tutorial and opens the results on the Package tab", async ({ page }) => {
    const errors = collectErrors(page);
    const bodies: unknown[] = [];
    await mockAnalyze(page, bodies);
    await page.goto("/creator");

    // The radios are visually hidden inside their cards; the card (label) takes the click.
    await page.getByRole("radio", { name: /Long video/ }).check({ force: true });
    await page.getByRole("radio", { name: "Tutorial" }).check({ force: true });
    await page.getByLabel("Script").fill("How I edit a vlog in one hour.");
    await expect(page.getByTestId("setup-summary")).toHaveText("Long video · Tutorial · English · Global");
    await page.getByRole("button", { name: "Generate package" }).click();

    await expect(page.getByRole("tab", { name: "Package" })).toHaveAttribute("aria-selected", "true");
    expect(bodies).toEqual([expect.objectContaining({ video_format: "tutorial" })]);
    await expect(page.getByTestId("package-card")).toContainText("Why silence hurts more than words");
    await page.screenshot({ path: "screenshots/creator-results.png" });

    await page.getByRole("tab", { name: "Compare options" }).click();
    await expect(page).toHaveURL(/[?&]tab=compare(&|$)/);

    await page.getByRole("button", { name: /Edit and regenerate/ }).click();
    await expect(page.getByLabel("Script")).toHaveValue("How I edit a vlog in one hour.");
    await page.getByRole("button", { name: /Back to results/ }).click();
    await expect(page.getByRole("tab", { name: "Compare options" })).toHaveAttribute("aria-selected", "true");

    expect(errors).toEqual([]);
  });

  test("keeps the package panel and Generate beside the form on wide screens", async ({ page }) => {
    await page.setViewportSize(VIEWPORTS.desktop);
    await page.goto("/creator");

    const panel = page.getByRole("complementary", { name: "Your package" });
    await expect(panel.getByRole("button", { name: "Generate package" })).toBeVisible();
    await expect(panel.getByRole("combobox", { name: "Output language" })).toBeVisible();
    await expect(page.getByTestId("setup-bar")).toHaveCount(0);
    // Side by side, never overlapping, and the setup fits one screen with the details closed.
    const form = await page.getByRole("group", { name: "What are you making?" }).boundingBox();
    const side = await panel.boundingBox();
    expect(form && side && side.x >= form.x + form.width).toBe(true);
    const details = await page.getByRole("button", { name: /More details \(optional\)/ }).boundingBox();
    expect(details && details.y + details.height <= 900).toBe(true);
  });

  test("keeps Generate in a bottom bar on phones", async ({ page }) => {
    await page.setViewportSize(VIEWPORTS.mobile);
    await page.goto("/creator");

    await expect(page.getByTestId("setup-bar").getByRole("button", { name: "Generate package" })).toBeVisible();
    await expect(page.getByRole("complementary", { name: "Your package" })).toHaveCount(0);
  });

  test("opens an old ?stage= link on the matching tab", async ({ page }) => {
    await mockAnalyze(page, []);
    await page.goto("/creator");
    await page.getByLabel("Script").fill("Silence says everything.");
    await page.getByRole("button", { name: "Generate package" }).click();
    await expect(page.getByRole("tab", { name: "Package" })).toBeVisible();

    // An in-app link to an old stage, as History or a bookmark might hold.
    await page.evaluate(() => {
      window.history.pushState({}, "", "/creator?stage=checklist");
      window.dispatchEvent(new PopStateEvent("popstate"));
    });
    await expect(page.getByRole("tab", { name: "Before you publish" })).toHaveAttribute("aria-selected", "true");
  });

  test("sends the channel package fields and shows the package shaped for the channel", async ({ page }) => {
    const errors = collectErrors(page);
    const bodies: unknown[] = [];
    await mockAnalyze(page, bodies, { ...RESULT, channel_package: CHANNEL_PACKAGE });
    await page.goto("/creator");
    await page.getByLabel("Script").fill("Some people leave quietly.");

    // The group is closed at first, and says on its face which channels it is used for.
    const group = page.getByRole("button", { name: /For your channel package \(optional\)/ });
    await expect(group).toHaveAttribute("aria-expanded", "false");
    await expect(group).toContainText("for any other channel, what you write here is not used.");
    await group.click();
    for (const { label, typed } of CHANNEL_FIELDS) {
      await page.getByLabel(label, { exact: true }).fill(typed);
    }
    await expect(group).toContainText("8 filled");
    await expect(page.getByText("Hashtags written at the end of it are used as your own hashtags in the description.")).toBeVisible();
    await page.getByRole("button", { name: "Generate package" }).click();

    const card = page.getByTestId("channel-package");
    await expect(card.getByRole("heading", { name: "Ready for Kind of Lost" })).toBeVisible();
    expect(bodies).toEqual([
      expect.objectContaining(Object.fromEntries(CHANNEL_FIELDS.map(({ field, sent }) => [field, sent]))),
    ]);

    // The titles: the first pick, and the moved-down one only under its reason.
    const choices = card.getByTestId("channel-titles").getByRole("listitem");
    await expect(choices).toHaveCount(2);
    await expect(choices.first()).toContainText("You were never too much");
    await expect(choices.first()).toContainText("First pick");
    await expect(choices.first()).toContainText("From: your idea");
    await expect(card.getByTestId("channel-moved-down")).toContainText(`${LONG_TITLE}: longer than 50 characters`);
    await expect(card.getByRole("button", { name: `Copy title: ${LONG_TITLE}` })).toHaveCount(1);

    // The description with what was changed in it, the tags, and the plan.
    await expect(card.getByTestId("channel-description")).toContainText("For anyone who stayed too long.");
    const descriptionNotes = card.getByTestId("channel-description-notes");
    for (const note of CHANNEL_PACKAGE.description_notes) await expect(descriptionNotes).toContainText(note);
    // The sentence that was left out is listed in a closed disclosure, and is not in the text that is pasted.
    const leftOut = card.getByTestId("channel-description-left-out");
    await expect(leftOut.locator("summary")).toHaveText("Left out of the description (1)");
    await expect(leftOut).toHaveJSProperty("open", false);
    await leftOut.locator("summary").click();
    await expect(leftOut.getByRole("listitem")).toHaveText(CHANNEL_PACKAGE.description_left_out);
    for (const sentence of CHANNEL_PACKAGE.description_left_out) {
      await expect(card.getByTestId("channel-description")).not.toContainText(sentence);
    }
    await expect(card.getByTestId("channel-tags")).toHaveText("sad quotes, letting go, moving on quotes, yt, shorts");
    await expect(card.getByTestId("channel-tag-notes")).toContainText("Your own 2 tags come first.");
    const plan = card.getByRole("region", { name: "Posting-time plan" });
    await expect(plan.getByTestId("channel-verdict")).toHaveText("No posting time is proven better yet.");
    const slots = plan.getByRole("table", { name: "Planned posting times" }).getByRole("row");
    await expect(slots.nth(1)).toContainText("22:00");
    await expect(slots.nth(1)).toContainText("Tried");
    await expect(slots.nth(2)).toContainText("Never tried");
    await expect(plan).toContainText("Post at 22:00 and 09:00 for 14 days.");
    await expect(plan.getByRole("table", { name: "Your past uploads by posting time" })).toContainText("22:00-23:59");
    await expect(card.getByTestId("channel-notes")).toContainText("House rules from this channel's YouTube Studio numbers");

    // It sits above the general package, which is still there.
    const above = await card.boundingBox();
    const general = await page.getByTestId("package-card").boundingBox();
    expect(above && general && above.y + above.height <= general.y).toBe(true);
    await page.screenshot({ path: "screenshots/creator-channel-package.png", fullPage: true });

    expect(errors).toEqual([]);
  });

  test("shows no channel package card for a channel without one", async ({ page }) => {
    const bodies: unknown[] = [];
    await mockAnalyze(page, bodies, { ...RESULT, channel_package: {} });
    await page.goto("/creator");
    await page.getByLabel("Script").fill("Silence says everything.");
    await page.getByRole("button", { name: "Generate package" }).click();

    await expect(page.getByTestId("package-card")).toContainText("Why silence hurts more than words");
    await expect(page.getByTestId("channel-package")).toHaveCount(0);
    // Nothing was typed into the group, so none of its fields went out.
    expect(bodies).toHaveLength(1);
    for (const { field } of CHANNEL_FIELDS) expect(bodies[0]).not.toHaveProperty(field);
  });

  test("lays out the channel package without horizontal overflow on phones", async ({ page }) => {
    await page.setViewportSize(VIEWPORTS.mobile);
    await mockAnalyze(page, [], { ...RESULT, channel_package: CHANNEL_PACKAGE });
    await page.goto("/creator");
    await page.getByLabel("Script").fill("Some people leave quietly.");
    await page.getByRole("button", { name: "Generate package" }).click();
    await expect(page.getByTestId("channel-package")).toBeVisible();

    await expectNoHorizontalOverflow(page);
    await page.screenshot({ path: "screenshots/creator-channel-package-mobile.png", fullPage: true });
  });

  for (const [name, viewport] of Object.entries(VIEWPORTS)) {
    test(`lays out the results without horizontal overflow at ${name}`, async ({ page }) => {
      await page.setViewportSize(viewport);
      await mockAnalyze(page, []);
      await page.goto("/creator");
      await page.getByLabel("Script").fill("Silence says everything.");
      await page.getByRole("button", { name: "Generate package" }).click();
      await expect(page.getByRole("tab", { name: "Package" })).toBeVisible();

      await expectNoHorizontalOverflow(page);
      await page.screenshot({ path: `screenshots/creator-results-${name}.png`, fullPage: true });
    });
  }
});
