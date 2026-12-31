import { describe, expect, it } from "vitest";
import { checklistEntries, checklistGroups, checklistText } from "./uploadChecklist";
import { UPLOAD_CHECKLIST } from "@/test/fixtures/gate";

describe("upload checklist", () => {
  it("keeps the opening seconds first, then groups by status with what needs doing ahead", () => {
    const groups = checklistGroups(UPLOAD_CHECKLIST);
    // The backend puts `first_seconds` first whatever its status; it stays there, under its own heading.
    expect(groups.map((group) => group.heading)).toEqual([
      "Start here: this matters most",
      "Do before you upload",
      "Check yourself",
      "Already fine",
      "Good to know",
    ]);
    expect(groups.map((group) => group.status)).toEqual(["check", "action", "check", "ok", "info"]);
    expect(groups[0]!.items.map((item) => item.id)).toEqual(["first_seconds"]);
    expect(groups[0]!.tone).toBe("warn");
    // Inside a group the backend's order is kept.
    expect(groups[1]!.items.map((item) => item.id)).toEqual(["language", "ai_disclosure"]);
    expect(groups[4]!.items.map((item) => item.id)).toEqual(["fixed_tags", "after_upload"]);
  });

  it("gives the opening no heading of its own when it is not the first item, or when it needs doing", () => {
    const moved = [UPLOAD_CHECKLIST[1]!, UPLOAD_CHECKLIST[0]!];
    expect(checklistGroups(moved).map((group) => group.heading)).toEqual(["Do before you upload", "Check yourself"]);
    // An opening that needs doing leads, marked as an action.
    const action = checklistGroups([{ ...UPLOAD_CHECKLIST[0]!, status: "action" }, UPLOAD_CHECKLIST[1]!]);
    expect(action.map((group) => [group.heading, group.tone])).toEqual([
      ["Start here: this matters most", "bad"],
      ["Do before you upload", "bad"],
    ]);
  });

  it("drops an empty group and never treats an unknown status as done", () => {
    const groups = checklistGroups([
      { id: "a", label: "Captions", status: "ok" },
      { id: "b", label: "Something new", status: "pending" },
    ]);
    expect(groups.map((group) => group.status)).toEqual(["ok", "info"]);
    expect(groups[1]!.items[0]!.label).toBe("Something new");
  });

  it("links a source only when it is a link", () => {
    const entries = checklistEntries(UPLOAD_CHECKLIST);
    expect(entries.find((item) => item.id === "ai_disclosure")).toMatchObject({
      sourceUrl: "https://support.google.com/youtube/answer/14328491",
      sourceText: "",
    });
    expect(entries.find((item) => item.id === "language")).toMatchObject({ sourceUrl: null, sourceText: "house rule" });
    expect(entries.find((item) => item.id === "fixed_tags")).toMatchObject({ sourceUrl: null, sourceText: "" });
    expect(checklistEntries([{ source: "javascript:alert(1)", label: "x" }])[0]).toMatchObject({ sourceUrl: null });
  });

  it("survives junk and an absent list", () => {
    expect(checklistGroups(undefined)).toEqual([]);
    expect(checklistGroups([null, 7, {}, { label: "" }])).toEqual([]);
    expect(checklistText(undefined)).toBe("");
  });

  it("writes the checklist as notes, in the order it is shown", () => {
    expect(checklistText(UPLOAD_CHECKLIST).split("\n")).toEqual([
      "[ ] CHECK: The opening, and a title that matches it (this matters most) — Your video opens with: “If every human vanished…”. The title should promise what that opening delivers. (https://support.google.com/youtube/answer/141805)",
      "[ ] DO: Language: narration in Tamil, title in English — The voice-over is Tamil and the title is English. Set the video language to Tamil. (house rule)",
      "[ ] DO: Altered or synthetic content: answer Yes — The visuals are realistic and show a place doing something that did not happen. (https://support.google.com/youtube/answer/14328491)",
      "[ ] CHECK: Made for kids answer — YouTube requires an answer on every upload. (https://support.google.com/youtube/answer/9527654)",
      "[x] OK: Description: within YouTube's limits — No link, and inside the 5,000-character limit.",
      "NOTE: Tags: your fixed tags and YouTube's limit — yt and shorts are both in the tag list.",
      "NOTE: After upload: what to read, and when — Start with Shown in feed, then Stayed to watch. (https://support.google.com/youtube/answer/12942217)",
    ]);
  });
});
