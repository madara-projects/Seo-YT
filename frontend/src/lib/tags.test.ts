import { describe, expect, it } from "vitest";
import {
  TAG_COUNTS_NOT_RECORDED,
  TAG_LENGTH_LIMIT,
  isFixedTag,
  tagCountsLabel,
  tagDemand,
  tagDemandStates,
  tagLengthLabel,
  youtubeTagLength,
} from "./tags";
import { gateView } from "./gate";
import { GATE_GREEN, GATE_LEGACY_GREEN, GATE_NOT_VERIFIED } from "@/test/fixtures/gate";

describe("youtubeTagLength", () => {
  it("counts the tags' characters and one per separator between them", () => {
    expect(youtubeTagLength([])).toBe(0);
    expect(youtubeTagLength(["yt"])).toBe(2);
    expect(youtubeTagLength(["yt", "shorts"])).toBe(2 + 1 + 6);
  });

  it("adds two for each tag that contains a space, as YouTube quotes it", () => {
    expect(youtubeTagLength(["new york"])).toBe(8 + 2);
    expect(youtubeTagLength(["new york", "yt"])).toBe(8 + 2 + 1 + 2);
    expect(youtubeTagLength(["new york subway", "subway flooding", "yt", "shorts"])).toBe(15 + 2 + 1 + 15 + 2 + 1 + 2 + 1 + 6);
  });

  it("counts characters, not bytes, and skips what is not a tag", () => {
    expect(youtubeTagLength(["காதல்"])).toBe(5);
    expect(youtubeTagLength(["yt", "", "shorts"])).toBe(9);
    expect(youtubeTagLength(null as unknown as string[])).toBe(0);
  });

  it("is shown out of YouTube's 500", () => {
    expect(TAG_LENGTH_LIMIT).toBe(500);
    expect(tagLengthLabel(["new york", "yt"])).toBe("13 / 500");
  });
});

describe("fixed tags and demand states", () => {
  it("knows the owner's fixed tags, whatever their case", () => {
    expect(isFixedTag("yt")).toBe(true);
    expect(isFixedTag(" Shorts ")).toBe(true);
    expect(isFixedTag("youtube shorts")).toBe(false);
    expect(isFixedTag("#shorts")).toBe(false);
  });

  it("reads each researched tag's state and ignores a state it does not know", () => {
    expect(tagDemand("searched")).toBe("searched");
    expect(tagDemand("NOT_FOUND")).toBe("not_found");
    expect(tagDemand("validated")).toBeNull();
    const states = tagDemandStates({
      selected_keywords: [
        { keyword: "New York Subway", demand_state: "searched" },
        { keyword: "santa delivery math", demand_state: "not_found" },
        { keyword: "holiday physics", demand_state: "not_asked" },
        { keyword: "older row" },
        { keyword: "yt", classification: "platform_format" },
      ],
    });
    expect([...states.entries()]).toEqual([
      ["new york subway", "searched"],
      ["santa delivery math", "not_found"],
      ["holiday physics", "not_asked"],
    ]);
    expect(tagDemandStates(undefined).size).toBe(0);
  });
});

describe("tagCountsLabel: searched, not found, not checked", () => {
  const counts = (searched: number | null, notSearched: number | null, unknown: number | null = 0) => ({
    searched,
    notSearched,
    notFound: null,
    notAsked: null,
    unknown,
  });
  const research = {
    selected_keywords: [
      { keyword: "new york subway", demand_state: "searched" },
      { keyword: "subway flooding", demand_state: "not_found" },
      { keyword: "what if humans vanished", demand_state: "not_asked" },
      { keyword: "yt", classification: "platform_format" },
      { keyword: "shorts", classification: "platform_format" },
    ],
  };
  const tags = ["new york subway", "Subway Flooding", "what if humans vanished", "yt", "shorts"];

  it("an earlier gate: tells not found from not checked with the package's own tag rows", () => {
    // That gate sent the two as one count (`not_searched`); the rows say which is which.
    expect(tagCountsLabel(counts(1, 2), tags, research)).toBe("1 searched on YouTube · 1 not found · 1 not checked");
  });

  it("counts a tag with no search record as not checked", () => {
    expect(tagCountsLabel(counts(1, 2, 3), tags, research)).toBe("1 searched on YouTube · 1 not found · 4 not checked");
    expect(tagCountsLabel(counts(4, 0, 2), ["a", "b"], undefined)).toBe("4 searched on YouTube · 0 not found · 2 not checked");
  });

  it("names the two together when the rows cannot split the gate's count, rather than calling all of it not found", () => {
    expect(tagCountsLabel(counts(3, 1), ["a", "b"], undefined)).toBe("3 searched on YouTube · 1 not found or not looked up");
    expect(tagCountsLabel(counts(3, 1, 2), ["a"], { selected_keywords: [{ keyword: "a" }] })).toBe(
      "3 searched on YouTube · 1 not found or not looked up · 2 not checked",
    );
    // Rows that do not add up to the gate's count are not trusted.
    expect(tagCountsLabel(counts(1, 5), tags, research)).toBe("1 searched on YouTube · 5 not found or not looked up");
  });

  it("uses the two counts as sent when a backend sends them apart", () => {
    expect(tagCountsLabel({ searched: 2, notSearched: 4, notFound: 1, notAsked: 3, unknown: 1 })).toBe(
      "2 searched on YouTube · 1 not found · 4 not checked",
    );
  });

  it("says nothing was counted on a run that recorded none, and works from the gate's own view", () => {
    expect(tagCountsLabel(counts(null, null, null))).toBe(TAG_COUNTS_NOT_RECORDED);
    expect(tagCountsLabel(gateView(GATE_LEGACY_GREEN).tags, ["yt"])).toBe("Search evidence was not counted on this run");
    // The gate's own counts, sent apart: nothing is guessed from the tag rows.
    expect(tagCountsLabel(gateView(GATE_GREEN).tags)).toBe("3 searched on YouTube · 0 not found · 1 not checked");
    expect(tagCountsLabel(gateView(GATE_NOT_VERIFIED).tags)).toBe("1 searched on YouTube · 2 not found · 0 not checked");
  });

  it("never counts a fixed tag", () => {
    const withFixedRows = {
      selected_keywords: [
        { keyword: "yt", demand_state: "not_asked" },
        { keyword: "shorts", demand_state: "not_found" },
      ],
    };
    expect(tagCountsLabel(counts(0, 0), ["yt", "shorts"], withFixedRows)).toBe("0 searched on YouTube · 0 not found · 0 not checked");
  });
});
