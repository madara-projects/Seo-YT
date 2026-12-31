import { describe, expect, it } from "vitest";
import { researchEvidence, researchQueryLabel } from "./researchEvidence";

describe("research evidence accounting", () => {
  it("distinguishes retrieved videos from rejected results", () => {
    const result = researchEvidence({ youtube_results: [], keyword_research: { diagnostics: { youtube_results_unique: 150 } } });
    expect(result.summary).toBe("150 unique videos retrieved; 0 passed relevance checks.");
  });
  it("keeps legacy retrieval counts unknown", () => {
    expect(researchEvidence({ youtube_results: [] }).retrieved).toBeNull();
    expect(researchEvidence({ youtube_results: [] }).summary).toContain("retrieval count was not recorded");
  });
});

describe("researchQueryLabel (analysis/research_planner types)", () => {
  it("puts every type the planner sends into words", () => {
    expect(researchQueryLabel("primary")).toBe("Main topic");
    expect(researchQueryLabel("exact_quote")).toBe("Exact quote");
    expect(researchQueryLabel("quote_search")).toBe("Quote search");
    expect(researchQueryLabel("related_concept")).toBe("Related idea");
    expect(researchQueryLabel("secondary_topic")).toBe("Second topic");
    expect(researchQueryLabel("viewer_problem")).toBe("Viewer problem");
    expect(researchQueryLabel("entity")).toBe("Name");
    expect(researchQueryLabel("local_language")).toBe("Local language");
    expect(researchQueryLabel("format_context")).toBe("Format");
  });

  it("reads the viewer intent out of an intent type", () => {
    expect(researchQueryLabel("intent:curiosity")).toBe("Viewer intent: curiosity");
    expect(researchQueryLabel("intent:story_experience")).toBe("Viewer intent: story experience");
    // The planner's own placeholder when it read no intent.
    expect(researchQueryLabel("intent:viewer")).toBe("Viewer intent");
    expect(researchQueryLabel("intent:")).toBe("Viewer intent");
  });

  it("never shows a code as it is stored, and names a missing type plainly", () => {
    expect(researchQueryLabel("some_new_type")).toBe("Some new type");
    for (const type of ["exact_quote", "intent:story_experience", "some_new_type"]) {
      expect(researchQueryLabel(type)).not.toMatch(/_/);
    }
    for (const missing of ["", "  ", undefined, null, 4]) expect(researchQueryLabel(missing)).toBe("Query");
  });
});
