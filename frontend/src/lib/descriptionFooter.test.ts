import { describe, expect, it } from "vitest";
import { descriptionCount, footerLength, uploadDescriptionOf } from "./descriptionFooter";

describe("uploadDescriptionOf", () => {
  it("reads the server's footer keys beside the description", () => {
    const upload = uploadDescriptionOf({
      description: "A quote.",
      upload_description: "A quote.\n\nSubscribe for more.",
      description_footer: "Subscribe for more.",
      upload_description_warning: null,
    });
    expect(upload).toEqual({
      description: "A quote.",
      uploadDescription: "A quote.\n\nSubscribe for more.",
      footer: "Subscribe for more.",
      warning: null,
    });
  });

  it("falls back to the description for a payload without the keys, or an empty upload text", () => {
    expect(uploadDescriptionOf({ description: "A quote." })).toEqual({
      description: "A quote.",
      uploadDescription: "A quote.",
      footer: "",
      warning: null,
    });
    expect(uploadDescriptionOf({ description: "A quote.", upload_description: "  " }).uploadDescription).toBe("A quote.");
    expect(uploadDescriptionOf(null).uploadDescription).toBe("");
  });

  it("keeps a warning and drops a blank one", () => {
    expect(uploadDescriptionOf({ description: "x", upload_description_warning: "Too long." }).warning).toBe("Too long.");
    expect(uploadDescriptionOf({ description: "x", upload_description_warning: " " }).warning).toBeNull();
  });
});

describe("footerLength", () => {
  it("counts characters as the server does, an emoji as one", () => {
    expect(footerLength("💭 quotes")).toBe(8);
    expect("💭 quotes".length).toBe(9);
  });
});

describe("descriptionCount", () => {
  it("adds the copied length only when a footer is set", () => {
    expect(descriptionCount(uploadDescriptionOf({ description: "abc" }))).toBe("3 chars");
    expect(
      descriptionCount(uploadDescriptionOf({ description: "abc", upload_description: "abc\n\nfoot", description_footer: "foot" })),
    ).toBe("3 chars · 9 with footer");
  });
});
