import { describe, expect, it } from "vitest";
import { videoCheckReport } from "./useVideoCheck";

describe("videoCheckReport: a 200 without a findings list is an error, not a clean report", () => {
  it("throws for an empty, non-JSON or findings-less body", () => {
    // apiRequest gives {} for an empty body and null/strings for a body that is not a JSON object.
    for (const body of [undefined, null, "", "<html>ok</html>", {}, [], { video: { id: "abc" } }, { findings: null }, { findings: "none" }, { findings: {} }]) {
      expect(() => videoCheckReport(body)).toThrow("The video check returned no report, so nothing was checked.");
    }
  });

  it("passes a real report through unchanged, including one with no findings", () => {
    const empty = { video: { id: "abc" }, findings: [] };
    expect(videoCheckReport(empty)).toBe(empty);
    const report = { findings: [{ code: "title_too_long", severity: "issue" }] };
    expect(videoCheckReport(report)).toBe(report);
  });
});
