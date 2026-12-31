import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { ChannelPackageCard } from "./ChannelPackageCard";
import { GATE_GREEN } from "@/test/fixtures/gate";
import type { ChannelPackage } from "@/api/types";

const DESCRIPTION = "Some people leave quietly.\n\nSave this for the night you need it.\n#shorts #quotes";

// The longest title is over this channel's 50 characters, so the backend moved it down.
const LONG_TITLE = "Deep quotes about life that nobody ever told you about";
const PROFILE_NOTE = "House rules from this channel's YouTube Studio numbers of 29 December 2026.";
const SPOILER = "gives the closing line away";

/**
 * A package as `build_channel_package` sends it (win_engine/analysis/channel_package.py):
 * `titles` holds every title, the moved-down ones included; a slot's status is
 * "tried" or "never tried"; a window ends at :59.
 */
const PACK: ChannelPackage = {
  profile: { key: "kind_of_lost", name: "Kind of Lost", timezone: "Asia/Kolkata" },
  title: "You were never too much",
  titles: ["You were never too much", "The night you stopped asking", LONG_TITLE],
  title_notes: ["1 title is longer than this channel's 50 characters and was moved down."],
  moved_down: [{ title: LONG_TITLE, reason: "longer than 50 characters" }],
  description: DESCRIPTION,
  hashtags: ["#shorts", "#quotes"],
  description_notes: [
    "No exact quote was given, so the description starts with its opening line.",
    "Left out a made-up hashtag: #sadquotesforyou.",
  ],
  tags: ["sad quotes", "letting go", "yt", "shorts"],
  tags_added: [{ tag: "letting go", seed: "sad quotes" }],
  tag_notes: ["Your own 1 tag comes first.", "Added 1 tag from YouTube's search suggestions about this video."],
  timing_ideas: {
    timezone: "Asia/Kolkata",
    uploads_per_day: 2,
    slots: [
      { label: "Evening", time_local: "18:30", window: "18:00-19:59", why: "Most uploads so far.", tested_videos: 5, median_views: 1240, status: "tried" },
      { label: "Late night", time_local: "22:30", window: "22:00-23:59", why: "", tested_videos: 0, median_views: null, status: "never tried" },
    ],
    tested: [{ window: "18:00-19:59", videos: 5, median_views: 1240, best_title: "Silence says everything" }],
    plan: ["Post at both times for two weeks."],
    how_to_judge: ["Compare views after 48 hours."],
    verdict: "No posting time is proven better yet.",
    evidence_videos: 9,
  },
  notes: [PROFILE_NOTE],
};

let writeText: ReturnType<typeof vi.fn>;

/** user-event's `setup()` installs its own clipboard stub, so the mock is put back after it. */
function setupUser() {
  const user = userEvent.setup();
  Object.defineProperty(navigator, "clipboard", { value: { writeText }, configurable: true });
  return user;
}

beforeEach(() => {
  writeText = vi.fn().mockResolvedValue(undefined);
});

afterEach(() => {
  delete (navigator as { clipboard?: unknown }).clipboard;
});

describe("ChannelPackageCard", () => {
  it.each([
    ["missing", undefined],
    ["null", null],
    ["empty", {}],
    ["blank in every part", { title: " ", titles: [], description: "", tags: [], timing_ideas: {} }],
    ["only notes", { profile: PACK.profile, notes: [PROFILE_NOTE], tag_notes: ["A note."], description_notes: ["A note."] }],
    ["only sentences left out", { profile: PACK.profile, description_left_out: ["His mother had been calling all night."] }],
  ] as [string, ChannelPackage | null | undefined][])("renders nothing when the package is %s", (_name, pack) => {
    const { container } = render(<ChannelPackageCard pack={pack} />);
    expect(container).toBeEmptyDOMElement();
  });

  it("marks the first title as the pick, with each title's character count", () => {
    render(<ChannelPackageCard pack={PACK} />);
    expect(screen.getByRole("heading", { name: "Ready for Kind of Lost", level: 2 })).toBeInTheDocument();

    // The first choice is also in `titles`; it is listed once. The moved-down title is not a choice here.
    const titles = within(screen.getByTestId("channel-titles")).getAllByRole("listitem");
    expect(titles).toHaveLength(2);
    expect(titles[0]).toHaveTextContent("You were never too much");
    expect(titles[0]).toHaveTextContent("First pick");
    expect(titles[0]).toHaveTextContent("23 characters");
    expect(titles[1]).toHaveTextContent("28 characters");
    expect(titles[1]).not.toHaveTextContent("First pick");
  });

  it("counts an emoji in a title as one character, as the backend does", () => {
    render(<ChannelPackageCard pack={{ title: "We didn't fight. We just stopped talking one day 🤍" }} />);
    expect(screen.getByTestId("channel-titles")).toHaveTextContent("50 characters");
  });

  it("says where each title came from, matched to its own title", () => {
    // The first choice is not first in `titles`, so the labels must follow the titles, not the rows.
    render(
      <ChannelPackageCard
        pack={{ ...PACK, titles: ["The night you stopped asking", "You were never too much", "No origin"], origins: ["your idea", "the tool"] }}
      />,
    );
    const rows = within(screen.getByTestId("channel-titles")).getAllByRole("listitem");
    expect(within(rows[0]!).getByTestId("title-origin")).toHaveTextContent("From: the tool");
    expect(within(rows[1]!).getByTestId("title-origin")).toHaveTextContent("From: your idea");
    expect(within(rows[2]!).queryByTestId("title-origin")).not.toBeInTheDocument();
  });

  it("shows no origin labels for a package without them", () => {
    render(<ChannelPackageCard pack={PACK} />);
    expect(screen.queryByTestId("title-origin")).not.toBeInTheDocument();
  });

  it("lists the titles moved down with the reason, and the notes", () => {
    render(<ChannelPackageCard pack={PACK} />);
    expect(screen.getByTestId("channel-moved-down")).toHaveTextContent(`${LONG_TITLE}: longer than 50 characters`);
    expect(screen.getByTestId("channel-title-notes")).toHaveTextContent(
      "1 title is longer than this channel's 50 characters and was moved down.",
    );
    const tagNotes = within(screen.getByTestId("channel-tag-notes")).getAllByRole("listitem");
    expect(tagNotes.map((note) => note.textContent)).toEqual([
      "Your own 1 tag comes first.",
      "Added 1 tag from YouTube's search suggestions about this video.",
    ]);
  });

  it("shows a moved-down title once, under its reason, and not among the choices", () => {
    render(<ChannelPackageCard pack={PACK} />);
    expect(within(screen.getByTestId("channel-titles")).queryByText(LONG_TITLE)).not.toBeInTheDocument();
    expect(within(screen.getByTestId("channel-moved-down")).getAllByRole("listitem")).toHaveLength(1);
    // One row, so one copy control, for each of the three titles.
    for (const title of PACK.titles!) {
      expect(screen.getAllByRole("button", { name: `Copy title: ${title}` })).toHaveLength(1);
    }
    expect(screen.queryByTestId("title-reason")).not.toBeInTheDocument();
  });

  it("keeps the first title as a choice, with its reason, when every title was moved down", () => {
    const titles = ["And then she never called again", "She never called again 🤍"];
    render(
      <ChannelPackageCard
        pack={{
          ...PACK,
          title: titles[0],
          titles,
          moved_down: titles.map((title) => ({ title, reason: SPOILER })),
          title_notes: ["Every title gives the closing line away. Write one that keeps the ending back."],
        }}
      />,
    );
    const choices = within(screen.getByTestId("channel-titles")).getAllByRole("listitem");
    expect(choices).toHaveLength(1);
    expect(choices[0]).toHaveTextContent(titles[0]!);
    expect(choices[0]).toHaveTextContent("First pick");
    expect(within(choices[0]!).getByTestId("title-reason")).toHaveTextContent(
      "Check before you use it: gives the closing line away.",
    );
    // The other one is only under "Moved down the list"; the first is not repeated there.
    const moved = within(screen.getByTestId("channel-moved-down")).getAllByRole("listitem");
    expect(moved).toHaveLength(1);
    expect(moved[0]).toHaveTextContent(`${titles[1]}: ${SPOILER}`);
    for (const title of titles) {
      expect(screen.getAllByRole("button", { name: `Copy title: ${title}` })).toHaveLength(1);
    }
  });

  it("shows what was changed in the description, under it", () => {
    render(<ChannelPackageCard pack={PACK} />);
    const section = screen.getByRole("region", { name: "Description" });
    const notes = within(within(section).getByTestId("channel-description-notes")).getAllByRole("listitem");
    expect(notes.map((note) => note.textContent)).toEqual([
      "No exact quote was given, so the description starts with its opening line.",
      "Left out a made-up hashtag: #sadquotesforyou.",
    ]);
    const text = within(section).getByTestId("channel-description");
    expect(text.compareDocumentPosition(notes[0]!) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
  });

  it.each([
    "The body was shortened to keep the description within 4,900 characters.",
    "Your own hashtags come right after #shorts.",
    "Only 2 of the 3 hashtags this channel uses were available.",
  ])("shows the description note: %s", (note) => {
    render(<ChannelPackageCard pack={{ ...PACK, description_notes: [note] }} />);
    expect(screen.getByTestId("channel-description-notes")).toHaveTextContent(note);
  });

  it("says why a description is empty, with nothing to copy", () => {
    render(
      <ChannelPackageCard
        pack={{ ...PACK, description: "", description_notes: ["There was no text to arrange, so the description is empty."] }}
      />,
    );
    const section = screen.getByRole("region", { name: "Description" });
    expect(section).toHaveTextContent("There was no text to arrange, so the description is empty.");
    expect(within(section).queryByTestId("channel-description")).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Copy description" })).not.toBeInTheDocument();
    expect(screen.queryByText("Description, ready to paste")).not.toBeInTheDocument();
  });

  it("shows no description notes for a package without them", () => {
    render(<ChannelPackageCard pack={{ ...PACK, description_notes: undefined }} />);
    expect(screen.getByTestId("channel-description")).toBeInTheDocument();
    expect(screen.queryByTestId("channel-description-notes")).not.toBeInTheDocument();
  });

  it.each([
    [1, ["His mother had been calling all night."]],
    [2, ["His mother had been calling all night.", "Kabir never picked up."]],
  ] as [number, string[]][])("lists the %i left out of the description, closed, under its notes", (count, sentences) => {
    render(<ChannelPackageCard pack={{ ...PACK, description_left_out: sentences }} />);
    const section = screen.getByRole("region", { name: "Description" });
    const leftOut = within(section).getByTestId("channel-description-left-out");
    // Closed until the creator opens it, with the count on its face.
    expect(leftOut.tagName).toBe("DETAILS");
    expect(leftOut).not.toHaveAttribute("open");
    expect(leftOut.querySelector("summary")).toHaveTextContent(`Left out of the description (${count})`);
    const listed = within(within(leftOut).getByRole("list", { name: "Sentences left out of the description" })).getAllByRole("listitem");
    expect(listed.map((item) => item.textContent)).toEqual(sentences);
    // The sentences are not in the text that is copied, and the list comes after the notes.
    expect(within(section).getByTestId("channel-description")).not.toHaveTextContent(sentences[0]!);
    const notes = within(section).getByTestId("channel-description-notes");
    expect(notes.compareDocumentPosition(leftOut) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
  });

  it.each([
    ["missing", undefined],
    ["empty", []],
    ["blank", [" ", ""]],
  ] as [string, string[] | undefined][])("shows no left-out list when it is %s", (_name, description_left_out) => {
    render(<ChannelPackageCard pack={{ ...PACK, description_left_out }} />);
    expect(screen.getByTestId("channel-description")).toBeInTheDocument();
    expect(screen.queryByTestId("channel-description-left-out")).not.toBeInTheDocument();
    expect(screen.queryByText(/Left out of the description/)).not.toBeInTheDocument();
  });

  it("shows the sentences left out of a description that has no notes and no text left", () => {
    render(
      <ChannelPackageCard
        pack={{ ...PACK, description: "", description_notes: [], description_left_out: ["His mother had been calling all night."] }}
      />,
    );
    const section = screen.getByRole("region", { name: "Description" });
    expect(within(section).getByTestId("channel-description-left-out")).toHaveTextContent("Left out of the description (1)");
    expect(within(section).queryByTestId("channel-description")).not.toBeInTheDocument();
  });

  it("says when YouTube's suggestions could not be read for the tags", () => {
    const notes = [
      "YouTube's search suggestions could not be read for 3 of 3 searches.",
      "Only 2 topic tags found; this channel aims for at least 9. Run it again when YouTube's suggestions are available.",
    ];
    render(<ChannelPackageCard pack={{ ...PACK, tags_added: [], tag_notes: notes }} />);
    const shown = within(screen.getByTestId("channel-tag-notes")).getAllByRole("listitem");
    expect(shown.map((note) => note.textContent)).toEqual(notes);
    // The tags that were found are still there to copy.
    expect(screen.getByTestId("channel-tags")).toHaveTextContent("sad quotes, letting go, yt, shorts");
  });

  it("shows the notes about the whole package last: the profile's, and a part that could not be made", () => {
    const { timing_ideas: _timing, ...rest } = PACK;
    const failed = "The posting-time plan could not be made.";
    render(<ChannelPackageCard pack={{ ...rest, notes: [PROFILE_NOTE, failed] }} />);
    const notes = within(screen.getByTestId("channel-notes")).getAllByRole("listitem");
    expect(notes.map((note) => note.textContent)).toEqual([PROFILE_NOTE, failed]);
    expect(screen.queryByRole("region", { name: "Posting-time plan" })).not.toBeInTheDocument();
    // After every part of the package.
    const tags = screen.getByRole("region", { name: "Tags" });
    expect(tags.compareDocumentPosition(notes[0]!) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
  });

  it.each([
    "The titles could not be shaped for this channel; they are shown as written.",
    "The tag list could not be filled up with search suggestions; it is shown as written.",
    "The description could not be arranged for this channel; it is shown as written.",
  ])("shows the note for a step that failed: %s", (note) => {
    render(<ChannelPackageCard pack={{ ...PACK, notes: [PROFILE_NOTE, note] }} />);
    expect(screen.getByTestId("channel-notes")).toHaveTextContent(note);
  });

  it("leaves the plan out for an empty one, and keeps the rest", () => {
    render(<ChannelPackageCard pack={{ ...PACK, timing_ideas: {} }} />);
    expect(screen.queryByRole("region", { name: "Posting-time plan" })).not.toBeInTheDocument();
    expect(screen.queryByRole("table")).not.toBeInTheDocument();
    expect(screen.getByTestId("channel-titles")).toBeInTheDocument();
    expect(screen.getByTestId("channel-description")).toBeInTheDocument();
    expect(screen.getByTestId("channel-tags")).toBeInTheDocument();
  });

  it("shows the tags and the plan of a package that has no title and no description", () => {
    const { title: _title, titles: _titles, moved_down: _moved, title_notes: _notes, ...rest } = PACK;
    render(<ChannelPackageCard pack={{ ...rest, description: "", description_notes: [] }} />);
    expect(screen.getByRole("heading", { name: "Ready for Kind of Lost", level: 2 })).toBeInTheDocument();
    expect(screen.getByTestId("channel-tags")).toHaveTextContent("sad quotes, letting go, yt, shorts");
    expect(screen.getByRole("region", { name: "Posting-time plan" })).toBeInTheDocument();
    // The parts with nothing in them are not drawn.
    expect(screen.queryByRole("region", { name: "Title choices" })).not.toBeInTheDocument();
    expect(screen.queryByRole("region", { name: "Description" })).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /Copy title/ })).not.toBeInTheDocument();
  });

  it.each([
    ["tags", { tags: ["yt", "shorts"] }, "Tags"],
    ["a posting-time plan", { timing_ideas: PACK.timing_ideas }, "Posting-time plan"],
    ["a description", { description: DESCRIPTION }, "Description"],
    ["titles but no first choice", { titles: ["The night you stopped asking"] }, "Title choices"],
  ] as [string, ChannelPackage, string][])("shows the card for a package with only %s", (_name, pack, region) => {
    render(<ChannelPackageCard pack={pack} />);
    expect(screen.getByTestId("channel-package")).toBeInTheDocument();
    expect(screen.getAllByRole("region").map((item) => item.getAttribute("aria-label"))).toEqual([region]);
  });

  it("keeps the description's line breaks and shows the tags on one line with their length", () => {
    render(<ChannelPackageCard pack={PACK} />);
    const description = screen.getByTestId("channel-description");
    expect(description.textContent).toBe(DESCRIPTION);
    expect(description).toHaveClass("whitespace-pre-wrap");

    expect(screen.getByTestId("channel-tags").textContent).toBe("sad quotes, letting go, yt, shorts");
    // YouTube's count: 28 characters, 3 separators, 2 more for each of the two tags with a space.
    expect(screen.getByTestId("tag-length")).toHaveTextContent("35 / 500");
  });

  it("copies the title, the description and the tags", async () => {
    const user = setupUser();
    render(<ChannelPackageCard pack={PACK} />);

    await user.click(screen.getByRole("button", { name: "Copy title: The night you stopped asking" }));
    await waitFor(() => expect(writeText).toHaveBeenLastCalledWith("The night you stopped asking"));
    await user.click(screen.getByRole("button", { name: "Copy description" }));
    await waitFor(() => expect(writeText).toHaveBeenLastCalledWith(DESCRIPTION));
    await user.click(screen.getByRole("button", { name: "Copy tags" }));
    await waitFor(() => expect(writeText).toHaveBeenLastCalledWith("sad quotes, letting go, yt, shorts"));
  });

  it("copies a moved-down title from its own list", async () => {
    const user = setupUser();
    render(<ChannelPackageCard pack={PACK} />);
    const moved = screen.getByTestId("channel-moved-down");
    await user.click(within(moved).getByRole("button", { name: `Copy title: ${LONG_TITLE}` }));
    await waitFor(() => expect(writeText).toHaveBeenLastCalledWith(LONG_TITLE));
  });

  it("shows the verdict first, then the planned slots, the plan and the history", () => {
    render(<ChannelPackageCard pack={PACK} />);
    const timing = screen.getByRole("region", { name: "Posting-time plan" });
    const verdict = within(timing).getByTestId("channel-verdict");
    expect(verdict).toHaveTextContent("No posting time is proven better yet.");

    const slots = within(timing).getByRole("table", { name: "Planned posting times" });
    expect(verdict.compareDocumentPosition(slots) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
    expect(within(slots).getAllByRole("columnheader").map((cell) => cell.textContent)).toEqual([
      "Slot",
      "Time",
      "Tried before?",
      "Videos",
      "Median views",
    ]);
    const cells = within(slots)
      .getAllByRole("row")
      .slice(1)
      .map((row) => within(row).getAllByRole("cell").map((cell) => cell.textContent));
    expect(cells).toEqual([
      ["EveningMost uploads so far.", "18:30", "Tried", "5", (1240).toLocaleString()],
      ["Late night", "22:30", "Never tried", "0", "Not measured"],
    ]);

    expect(within(timing).getByText("Post at both times for two weeks.")).toBeInTheDocument();
    expect(within(timing).getByText("Compare views after 48 hours.")).toBeInTheDocument();
    expect(within(timing).getByText("Times are in Asia/Kolkata. 2 uploads a day. Based on 9 of your past videos.")).toBeInTheDocument();
    const history = within(timing).getByRole("table", { name: "Your past uploads by posting time" });
    expect(history).toHaveTextContent("Silence says everything");
    expect(history).toHaveTextContent("18:00-19:59");
  });

  it("reads 'tried' and 'never tried' from the slot, and from its video count when the slot does not say", () => {
    const slot = PACK.timing_ideas!.slots![0]!;
    const slots = [
      { ...slot, label: "Says tried", status: "tried" },
      { ...slot, label: "Says never", tested_videos: 0, median_views: null, status: "never tried" },
      { ...slot, label: "Old, with videos", status: "" },
      { ...slot, label: "Old, without", tested_videos: 0, median_views: null, status: "" },
    ];
    render(<ChannelPackageCard pack={{ ...PACK, timing_ideas: { ...PACK.timing_ideas, slots } }} />);
    const rows = within(screen.getByRole("table", { name: "Planned posting times" })).getAllByRole("row").slice(1);
    expect(rows.map((row) => within(row).getAllByRole("cell")[2]!.textContent)).toEqual([
      "Tried",
      "Never tried",
      "Tried",
      "Never tried",
    ]);
  });

  it("leaves the posting-time plan out when there is none", () => {
    render(<ChannelPackageCard pack={{ title: "Only a title" }} />);
    expect(screen.getByRole("heading", { name: "Ready for your channel" })).toBeInTheDocument();
    expect(screen.queryByText("Posting-time plan")).not.toBeInTheDocument();
    expect(screen.queryByRole("table")).not.toBeInTheDocument();
    expect(screen.queryByTestId("channel-description")).not.toBeInTheDocument();
    expect(screen.queryByTestId("channel-tags")).not.toBeInTheDocument();
  });

  it("marks a package that failed the accuracy check", () => {
    const { rerender } = render(<ChannelPackageCard pack={PACK} quality={GATE_GREEN} />);
    expect(screen.queryByTestId("failed-gate-chip")).not.toBeInTheDocument();
    rerender(<ChannelPackageCard pack={PACK} quality={{ ...GATE_GREEN, verdict: "RED" } as typeof GATE_GREEN} />);
    expect(screen.getByTestId("failed-gate-chip")).toBeInTheDocument();
  });
});
