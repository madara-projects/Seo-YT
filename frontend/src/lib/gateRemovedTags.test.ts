import { describe, expect, it } from "vitest";
import {
  CREATOR_THUMBNAIL_CONCERN_CODE,
  PROBATION_NOT_REVIEWED_CODE,
  RESTRICTED_TAG_CODE,
  codeText,
  gateNotes,
  gateView,
  probationKeptText,
  removedTags,
} from "./gate";
import type { GenerationQuality } from "@/api/types";

describe("gateNotes: a note is never printed as a raw code or as JSON", () => {
  it("words a note that carries only a code, or a code under `reason`", () => {
    const notes = gateNotes(
      [
        { code: PROBATION_NOT_REVIEWED_CODE },
        { code: "claims_not_verified", reason: "rate_limited" },
        { reason: "tags_over_500_characters" },
        { code: "some_new_code" },
        { code: "x", reason: "The model's own sentence about it." },
        { code: "y", message: "The gate's sentence.", reason: "ignored_code" },
      ],
      "warning",
    ).map((note) => note.text);
    expect(notes).toEqual([
      "Removed: the review could not check this tag.",
      "The wording could not be checked against your script.",
      "The tags are over YouTube's 500-character limit.",
      "Some new code.",
      "The model's own sentence about it.",
      "The gate's sentence.",
    ]);
    for (const text of notes) expect(text).not.toMatch(/[{}_]/);
  });

  it("drops a note with nothing to say instead of printing its JSON", () => {
    expect(gateNotes([{}, { field: "tags", severity: "warning" }, { code: "", reason: "" }, { message: "  " }], "warning")).toEqual([]);
    const view = gateView({ verdict: "YELLOW", rules_version: "v3-test", warnings: [{ field: "tags", tag: "x" }] });
    expect(view.warnings).toEqual([]);
  });
});

describe("the new note codes are worded in plain words", () => {
  it("says a probation tag nobody reviewed and a restricted tag were removed", () => {
    expect(codeText(PROBATION_NOT_REVIEWED_CODE)).toBe("Removed: the review could not check this tag.");
    expect(codeText(RESTRICTED_TAG_CODE)).toBe("Removed: it says something your own restrictions forbid.");
    expect(codeText(CREATOR_THUMBNAIL_CONCERN_CODE)).toMatch(/^You wrote the thumbnail line yourself\. .*it is your call\.$/);
  });
});

const QUALITY: GenerationQuality = {
  verdict: "YELLOW",
  rules_version: "v3-test",
  issues: [],
  warnings: [
    {
      code: PROBATION_NOT_REVIEWED_CODE,
      field: "tags",
      severity: "warning",
      tag: "flooded tunnels",
      reason: "review_unavailable",
      message:
        "This tag shares few words with the script and was kept only for the model review to judge; the review did not read it, so it is not shipped: flooded tunnels",
    },
    { code: RESTRICTED_TAG_CODE, field: "tags", severity: "warning", tag: "miracle cure", message: "Tag removed: miracle cure" },
    // Said twice, and a fixed tag: listed once, and never the fixed tag.
    { code: RESTRICTED_TAG_CODE, field: "tags", severity: "warning", tag: "Miracle Cure" },
    { code: RESTRICTED_TAG_CODE, field: "tags", severity: "warning", tag: "shorts" },
    { code: "tag_too_long", field: "tags", severity: "warning", message: "A tag is over 100 characters." },
  ],
  sections: {
    accuracy: { status: "verified", checked_by: ["rules", "model"] },
    tags: { status: "warn", searched: 2, not_found: 0, not_asked: 0, unknown: 0, fixed: ["yt", "shorts"], subject: 3, probation_kept: 2, notes: [] },
  },
};

describe("removedTags and probation_kept", () => {
  it("lists each removed tag once with the reason in plain words, never a fixed tag", () => {
    expect(removedTags(QUALITY)).toEqual([
      { text: "flooded tunnels", code: PROBATION_NOT_REVIEWED_CODE, why: "Removed: the review could not check this tag" },
      { text: "miracle cure", code: RESTRICTED_TAG_CODE, why: "Removed: it says something your own restrictions forbid" },
    ]);
    expect(removedTags(undefined)).toEqual([]);
    expect(removedTags({ verdict: "GREEN", warnings: [{ code: "irrelevant_tag", tag: "x" }] })).toEqual([]);
  });

  it("shows them in the Tags row and does not repeat their notes in the list under it", () => {
    const view = gateView(QUALITY);
    expect(view.removedTags.map((item) => item.text)).toEqual(["flooded tunnels", "miracle cure"]);
    expect(view.warnings.map((note) => note.text)).toEqual(["A tag is over 100 characters."]);
    expect(view.tags.probationKept).toBe(2);
  });

  it("counts the tags kept after the review read them", () => {
    expect(probationKeptText(2)).toBe("2 kept after the model review read them");
    expect(probationKeptText(1)).toBe("1 kept after the model review read it");
    expect(probationKeptText(0)).toBe("");
    expect(probationKeptText(null)).toBe("");
    expect(gateView({ verdict: "GREEN", rules_version: "v3-test" }).tags.probationKept).toBeNull();
  });
});
