import { describe, expect, it } from "vitest";
import {
  buildPackageOptions,
  cleanHashtags,
  cleanTags,
  copyValue,
  hashtagsText,
  misleadingRiskView,
  researchHasEvidence,
  tagsText,
  thumbnailLineView,
  thumbnailSourceLabel,
  whatTitleDoes,
  titleScore,
  uploadBundleText,
  wordingScoreMeaning,
} from "./packages";
import type { AnalyzeResponse, LanguagePackage, PackageOption, TitleThumbnailPackage } from "@/api/types";
import type { UploadDescriptionFields } from "@/api/descriptionFooterTypes";

function baseResponse(overrides: Partial<AnalyzeResponse> = {}): AnalyzeResponse {
  return {
    title: "Primary title",
    description: "A description.",
    tags: ["alpha", "beta"],
    hashtags: ["#one", "#two"],
    generation_source: "gemini",
    ...overrides,
  };
}

describe("buildPackageOptions", () => {
  it("puts the primary title first and labels it", () => {
    const options = buildPackageOptions(baseResponse());
    expect(options).toHaveLength(1);
    expect(options[0]).toMatchObject({ label: "Package A", title: "Primary title", primary: true });
  });

  it("de-duplicates titles case-insensitively", () => {
    const options = buildPackageOptions(
      baseResponse({ title_variants: ["PRIMARY TITLE", "Second title"] }),
    );
    expect(options.map((option) => option.title)).toEqual(["Primary title", "Second title"]);
  });

  it("caps the option list at five", () => {
    const options = buildPackageOptions(
      baseResponse({ title_variants: ["a", "b", "c", "d", "e", "f", "g"] }),
    );
    expect(options).toHaveLength(5);
  });

  it("skips blank titles instead of creating an empty option", () => {
    const options = buildPackageOptions(baseResponse({ title_variants: ["", "   ", "Real"] }));
    expect(options.map((option) => option.title)).toEqual(["Primary title", "Real"]);
  });

  it("prefers the requested language package over top-level fields", () => {
    const options = buildPackageOptions(
      baseResponse({
        multilang: {
          tamil: { title: "Tamil title", description: "Tamil description", tags: ["t1"] },
        },
      }),
      { language: "tamil" },
    );
    expect(options[0]?.title).toBe("Tamil title");
    expect(options[0]?.description).toBe("Tamil description");
  });

  it("resolves language 'auto' to the spoken video language", () => {
    const options = buildPackageOptions(
      baseResponse({ multilang: { tamil: { title: "Tamil title" } } }),
      { language: "auto", video_language: "tamil" },
    );
    expect(options[0]?.title).toBe("Tamil title");
  });

  it("shares one metadata bundle across options, as the API returns it", () => {
    const options = buildPackageOptions(baseResponse({ title_variants: ["Second"] }));
    expect(options[1]?.description).toBe(options[0]?.description);
    expect(options[1]?.tags).toEqual(options[0]?.tags);
  });

  it("labels the source by generator", () => {
    expect(buildPackageOptions(baseResponse())[0]?.source).toBe("AI suggestion");
    expect(
      buildPackageOptions(baseResponse({ generation_source: "fallback" }))[0]?.source,
    ).toBe("Generated suggestion");
  });

  it("carries rich package metadata through when present", () => {
    const options = buildPackageOptions(
      baseResponse({
        title_thumbnail_packages: [
          {
            package_id: "pkg-real",
            title: "Primary title",
            thumbnail_text: "BIG TEXT",
            best_for: "Search",
            misleading_risk: "low",
          },
        ],
      }),
    );
    expect(options[0]).toMatchObject({
      id: "pkg-real",
      packageId: "pkg-real",
      thumbnailText: "BIG TEXT",
      bestFor: "Search",
      misleadingRisk: "low",
    });
  });

  it("never gives a title-only option a server package ID", () => {
    // "Match the video language": the primary is the Tamil title, which is not
    // one of the saved packages, while package-a is the English one.
    const options = buildPackageOptions(
      baseResponse({
        multilang: { tamil: { title: "Tamil title" } },
        title_thumbnail_packages: [{ package_id: "package-a", title: "English title" }],
        title_variants: ["A plain variant"],
      }),
      { language: "auto", video_language: "tamil" },
    );
    expect(options.map((option) => [option.title, option.packageId])).toEqual([
      ["Tamil title", null],
      ["English title", "package-a"],
      ["A plain variant", null],
    ]);
    expect(new Set(options.map((option) => option.id)).size).toBe(options.length);
    expect(options.filter((option) => option.id === "package-a")).toHaveLength(1);
  });

  it("mirrors the server's positional IDs for packages saved without one", () => {
    const options = buildPackageOptions(
      baseResponse({
        title_thumbnail_packages: [{ title: "Primary title" }, { title: "Second package" }],
      }),
    );
    expect(options.map((option) => option.packageId)).toEqual(["package-a", "package-b"]);
    expect(options[0]?.primary).toBe(true);
  });

  it("does not claim a quality check that never ran", () => {
    const [option] = buildPackageOptions(baseResponse());
    expect(option).toMatchObject({ misleadingRisk: "not checked", misleadingRiskBasis: "", qualityStatus: "not evaluated" });
    expect(misleadingRiskView(option!).level).toBe("unchecked");
  });
});

/** A package as `build_title_thumbnail_packages` (analysis/package_builder.py) returns it for a Short. */
const REAL_PACKAGE: TitleThumbnailPackage = {
  package_id: "package-a",
  title: "Why NYC Subways Could Flood on a Sunny Day",
  thumbnail_text: "WHY NYC SUBWAYS COULD FLOOD",
  thumbnail_source: "title",
  why_click: "It keeps your angle's own words: “Subways”, “Flood”, “Sunny Day”.",
  approach: "balanced",
  package_intent: "Shorts feed",
  best_for: "Shorts feed",
  misleading_risk: "low",
  misleading_risk_basis: "rules and model review",
  quality_status: "approved",
  mechanism: "explanation",
  reason: "A distinct packaging option.",
  quality_gate: { status: "pass", source: "final_quality_gate", accuracy: { status: "verified", checked_by: ["rules", "model"] } },
  thumbnail_note:
    "A Short's thumbnail is not shown in the Shorts feed, where most Shorts are watched. This text is seen only where thumbnails appear, such as your channel page and search results.",
};

describe("what the backend says about one package", () => {
  const option = (pkg: TitleThumbnailPackage) =>
    buildPackageOptions(baseResponse({ title: String(pkg.title), title_thumbnail_packages: [pkg] }))[0]!;

  it("reads every key the package builder sends", () => {
    expect(option({ ...REAL_PACKAGE, thumbnail_text_replaced: "SUNNY DAY FLOOD" })).toMatchObject({
      whySuggested: "It keeps your angle's own words: “Subways”, “Flood”, “Sunny Day”.",
      packageIntent: "Shorts feed",
      bestFor: "Shorts feed",
      misleadingRisk: "low",
      misleadingRiskBasis: "rules and model review",
      thumbnailSource: "title",
      thumbnailNote: REAL_PACKAGE.thumbnail_note,
      thumbnailTextReplaced: "SUNNY DAY FLOOD",
      gateIssues: [],
    });
  });

  it("an empty why_click is shown as nothing: no stock sentence stands in for it", () => {
    // The backend sends "" when it has nothing specific to say about the title.
    expect(option({ ...REAL_PACKAGE, why_click: "" }).whySuggested).toBe("");
    expect(option({ ...REAL_PACKAGE, why_click: "   " }).whySuggested).toBe("");
    const bare = buildPackageOptions(baseResponse({ title_variants: ["Another title"] }));
    expect(bare.map((item) => item.whySuggested)).toEqual(["", ""]);
    // Nor does the reason invent a claim about the source.
    expect(bare.map((item) => item.reason)).toEqual(["", ""]);
    expect(bare.map((item) => [item.packageIntent, item.bestFor])).toEqual([
      ["", ""],
      ["", ""],
    ]);
  });

  it("misleading risk low is said only with what it rests on", () => {
    expect(misleadingRiskView(option(REAL_PACKAGE))).toEqual({
      level: "low",
      tone: "info",
      text: "Misleading risk: low. Checked by the fixed rules and the model review, which found no mismatch with your script. It is still worth reading against your script yourself.",
    });
    expect(misleadingRiskView(option({ ...REAL_PACKAGE, misleading_risk_basis: "model review" })).text).toContain(
      "Checked by the model review, which found no mismatch",
    );
    // An older run's "low" named no basis: it meant only that the format rules passed.
    expect(misleadingRiskView(option({ ...REAL_PACKAGE, misleading_risk_basis: undefined }))).toEqual({
      level: "unchecked",
      tone: "neutral",
      text: "Misleading risk: not checked. This older run only checked the format, not the meaning. Read it against your script before using it.",
    });
  });

  it("misleading risk not checked is neutral, with the reason the backend gave", () => {
    expect(
      misleadingRiskView(
        option({
          ...REAL_PACKAGE,
          misleading_risk: "not checked",
          misleading_risk_basis: "rules only; the meaning was not reviewed against the script",
        }),
      ),
    ).toEqual({
      level: "unchecked",
      tone: "neutral",
      text: "Misleading risk: not checked. Only the fixed rules ran; the meaning was not reviewed against your script. Read it against your script before using it.",
    });
    expect(
      misleadingRiskView(option({ ...REAL_PACKAGE, misleading_risk: "not checked", misleading_risk_basis: "no check ran" })).text,
    ).toBe("Misleading risk: not checked. No check ran on this title. Read it against your script before using it.");
    // The older value, and any value this build does not know, are neutral too: never a pass.
    for (const value of ["not evaluated", "medium", "", "LOW-ISH"]) {
      const view = misleadingRiskView(option({ ...REAL_PACKAGE, misleading_risk: value, misleading_risk_basis: "" }));
      expect(view.level).toBe("unchecked");
      expect(view.tone).toBe("neutral");
    }
  });

  it("misleading risk high is a warning with the reason, in plain words", () => {
    const high = misleadingRiskView(
      option({
        ...REAL_PACKAGE,
        misleading_risk: "high",
        misleading_risk_basis: "model review",
        quality_status: "rejected",
        quality_gate: { status: "fail", source: "final_quality_gate", issues: ["setting_contradicts_source", "semantic_duplicate"] },
      }),
    );
    expect(high).toEqual({
      level: "high",
      tone: "bad",
      // A code this page has no plain words for is left out rather than printed.
      text: "Misleading risk: high. States a time, weather, season or place that your script does not. Rewrite or avoid this title.",
    });
    // Rejected by the model review alone: the gate lists no code for it.
    expect(
      misleadingRiskView(option({ ...REAL_PACKAGE, misleading_risk: "HIGH", misleading_risk_basis: "model review" })).text,
    ).toBe("Misleading risk: high. The accuracy check found this title says something your script does not. Rewrite or avoid this title.");
  });

  it("no risk wording promises anything about views", () => {
    for (const risk of ["high", "low", "not checked"]) {
      const text = misleadingRiskView(option({ ...REAL_PACKAGE, misleading_risk: risk })).text;
      expect(text).not.toMatch(/views|reach|algorithm|rank|click/i);
    }
  });
});

describe("the title wording score's own description", () => {
  const meaning = "Grades the title's wording against this tool's own checklist. It is not a CTR prediction and not a views prediction.";

  it("reads the score from title_wording_score, which is the ctr_prediction object under its newer name", () => {
    const data = baseResponse({
      ctr_prediction: { kind: "title_wording_heuristic", is_prediction: false, label: "STRONG", label_meaning: meaning, title_quality_score: 8.4, title_wording_score: 8.4 },
      title_wording_score: { kind: "title_wording_heuristic", is_prediction: false, label_meaning: meaning, title_wording_score: 8.4 },
    });
    expect(titleScore(data, "Primary title")).toBe(8.4);
    expect(wordingScoreMeaning(data)).toBe(meaning);
    // An older build sent the bare number there.
    expect(titleScore(baseResponse({ title_wording_score: 7.2 }), "Primary title")).toBe(7.2);
    expect(titleScore(baseResponse({ title_wording_score: { title_wording_score: 6.1 } }), "Primary title")).toBe(6.1);
  });

  it("says nothing when the backend sent no meaning, and never repeats a record that calls itself a prediction", () => {
    expect(wordingScoreMeaning(baseResponse())).toBe("");
    expect(wordingScoreMeaning(baseResponse({ ctr_prediction: { label_meaning: "  " } }))).toBe("");
    expect(wordingScoreMeaning(baseResponse({ ctr_prediction: { is_prediction: true, label_meaning: "Predicted CTR band." } }))).toBe("");
    expect(wordingScoreMeaning(null)).toBe("");
  });
});

describe("titleScore", () => {
  it("returns the scored variant when the title matches", () => {
    const data = baseResponse({
      title_optimization: { scored_variants: [{ title: "Primary title", score: 8.5 }] },
    });
    expect(titleScore(data, "Primary title")).toBe(8.5);
  });

  it("falls back to the CTR quality score for the primary title", () => {
    const data = baseResponse({ ctr_prediction: { title_quality_score: 7 } });
    expect(titleScore(data, "Primary title")).toBe(7);
  });

  it("returns null rather than zero when unscored", () => {
    expect(titleScore(baseResponse(), "Unknown title")).toBeNull();
  });

  it("returns null, not 0, when the backend sent a null score", () => {
    const nullVariant = baseResponse({
      title_optimization: { scored_variants: [{ title: "Primary title", score: null }] },
    });
    expect(titleScore(nullVariant, "Primary title")).toBeNull();

    const nullCtr = baseResponse({ ctr_prediction: { title_quality_score: null } });
    expect(titleScore(nullCtr, "Primary title")).toBeNull();
    expect(buildPackageOptions(nullCtr)[0]?.titleQualityScore).toBeNull();
  });

  it("keeps a real zero and a numeric string", () => {
    const zero = baseResponse({ ctr_prediction: { title_quality_score: 0 } });
    expect(titleScore(zero, "Primary title")).toBe(0);

    const text = baseResponse({
      title_optimization: { scored_variants: [{ title: "Primary title", score: "6.5" as unknown as number }] },
    });
    expect(titleScore(text, "Primary title")).toBe(6.5);
  });
});

describe("copyValue", () => {
  const option = buildPackageOptions(baseResponse())[0]!;

  it("joins tags with commas and hashtags with spaces", () => {
    expect(copyValue(option, "tags")).toBe("alpha, beta");
    expect(copyValue(option, "hashtags")).toBe("#one #two");
  });

  it("builds a labelled upload bundle", () => {
    const text = copyValue(option, "upload-package");
    expect(text).toContain("TITLE\nPrimary title");
    expect(text).toContain("DESCRIPTION\nA description.");
    expect(text).toContain("HASHTAGS\n#one #two");
  });

  it("copies tags as one line with no comma inside any tag, whatever the generator sent", () => {
    // Two published videos ended up with "deep quotes," as a tag: the comma
    // travelled inside the tag text, and YouTube splits a paste on commas only.
    const dirty = buildPackageOptions(
      baseResponse({
        tags: ["deep quotes,", " life quotes, ", "Deep Quotes", "quotes\nabout life,", "", "“wisdom”"],
        hashtags: ["#one,", "two", "#one", "#three #four", "#five\n"],
      }),
    )[0]!;

    expect(copyValue(dirty, "tags")).toBe("deep quotes, life quotes, quotes, about life, wisdom");
    expect(copyValue(dirty, "tags")).not.toMatch(/,\s*$|\n|,,/);
    expect(copyValue(dirty, "hashtags")).toBe("#one #two #three #four #five");
    // What is shown is what is copied, so the count on screen is the count pasted.
    expect(dirty.tags).toEqual(["deep quotes", "life quotes", "quotes", "about life", "wisdom"]);
    expect(dirty.hashtags).toEqual(["#one", "#two", "#three", "#four", "#five"]);
  });

  it("returns an empty string for a missing option", () => {
    expect(copyValue(null, "title")).toBe("");
  });
});

const CREDIT =
  'Piano: "Salamander Grand Piano V3" by Alexander Holm, licensed under CC BY 3.0 (https://creativecommons.org/licenses/by/3.0/)';

/** A response as the server sends it with a channel footer set in Settings. */
function withFooter(overrides: Partial<AnalyzeResponse> & UploadDescriptionFields = {}): AnalyzeResponse {
  return {
    ...baseResponse(),
    upload_description: `A description.\n\n${CREDIT}`,
    description_footer: CREDIT,
    upload_description_warning: null,
    ...overrides,
  } as AnalyzeResponse;
}

describe("the channel footer in copies", () => {
  it("copies the description and the upload bundle with the footer, and keeps the description itself", () => {
    const option = buildPackageOptions(withFooter())[0]!;

    expect(option.description).toBe("A description.");
    expect(option.descriptionFooter).toBe(CREDIT);
    expect(copyValue(option, "description")).toBe(`A description.\n\n${CREDIT}`);
    expect(copyValue(option, "upload-package")).toContain(`DESCRIPTION\nA description.\n\n${CREDIT}\n\nTAGS`);
  });

  it("copies the description alone from a payload saved before the footer existed", () => {
    const option = buildPackageOptions(baseResponse())[0]!;
    expect(option.uploadDescription).toBe("A description.");
    expect(option.descriptionFooter).toBe("");
    expect(copyValue(option, "description")).toBe("A description.");

    // An option built by hand (no upload fields at all) copies as it always did.
    const bare = { ...option, uploadDescription: undefined } as unknown as PackageOption;
    expect(copyValue(bare, "description")).toBe("A description.");
    expect(copyValue(bare, "upload-package")).toContain("DESCRIPTION\nA description.\n\nTAGS");
  });

  it("takes the footer text from the language package whose description is used", () => {
    const tamil: LanguagePackage & UploadDescriptionFields = {
      title: "Tamil title",
      description: "Tamil description",
      upload_description: `Tamil description\n\n${CREDIT}`,
      description_footer: CREDIT,
    };
    const options = buildPackageOptions(withFooter({ multilang: { tamil } }), { language: "tamil" });
    expect(copyValue(options[0]!, "description")).toBe(`Tamil description\n\n${CREDIT}`);
  });

  it("never pastes the top-level footer text over a language package's own description", () => {
    // An older language package without the keys copies its own description,
    // not the upload text the server built for the English one.
    const options = buildPackageOptions(
      withFooter({ multilang: { tamil: { title: "Tamil title", description: "Tamil description" } } }),
      { language: "tamil" },
    );
    expect(copyValue(options[0]!, "description")).toBe("Tamil description");
  });

  it("carries the over-length warning to the option", () => {
    const warning = "With the channel footer this description is 5,120 characters; YouTube allows 5,000.";
    const option = buildPackageOptions(withFooter({ upload_description_warning: warning }))[0]!;
    expect(option.uploadDescriptionWarning).toBe(warning);
  });
});

describe("tag text for YouTube Studio", () => {
  it("joins clean tags with a comma and a space, and never ends with a comma", () => {
    expect(tagsText(["alpha", "beta"])).toBe("alpha, beta");
    expect(tagsText(["alpha,", "beta,"])).toBe("alpha, beta");
    expect(tagsText(["alpha"])).toBe("alpha");
  });

  it("splits a list the generator sent as one string, on commas or line breaks", () => {
    expect(cleanTags(["deep quotes, life quotes,quotes"])).toEqual(["deep quotes", "life quotes", "quotes"]);
    expect(cleanTags(["deep quotes\nlife quotes\r\n"])).toEqual(["deep quotes", "life quotes"]);
  });

  it("keeps each tag's own spelling and drops only exact repeats", () => {
    expect(cleanTags(["Deep Quotes", "deep quotes", "deep  quotes"])).toEqual(["Deep Quotes"]);
  });

  it("is empty, not a crash, for anything that is not a list", () => {
    expect(tagsText(undefined)).toBe("");
    expect(tagsText("alpha, beta")).toBe("");
    expect(cleanTags([null, 7, ""])).toEqual(["7"]);
  });

  it("drops a hashtag's # from a tag and splits on semicolons and bars too", () => {
    // YouTube's tag box takes the "#" as part of the tag.
    expect(cleanTags(["#deep quotes", "##life", "＃trust"])).toEqual(["deep quotes", "life", "trust"]);
    expect(cleanTags(["deep quotes; life quotes|quotes", "“#love”"])).toEqual(["deep quotes", "life quotes", "quotes", "love"]);
    expect(cleanTags(["#", " ; | "])).toEqual([]);
  });

  it("writes one hashtag per word with a single leading hash", () => {
    expect(hashtagsText(["#shorts", "quotes", "##life", "#shorts"])).toBe("#shorts #quotes #life");
    expect(cleanHashtags(["#a, #b", "#c\n#d."])).toEqual(["#a", "#b", "#c", "#d"]);
    expect(hashtagsText([])).toBe("");
  });

  it("joins a multi-word hashtag into one, as the backend does, rather than splitting it", () => {
    // A hashtag ends at the first space: "#cold brew" would publish as #cold and a stray "brew".
    expect(cleanHashtags(["#cold brew", "life lessons."])).toEqual(["#ColdBrew", "#LifeLessons"]);
    // Inner capitals and a single word keep their spelling; a repeat in another spelling is dropped.
    expect(cleanHashtags(["#iPhone tips", "#shorts", "#ColdBrew", "cold brew"])).toEqual(["#iPhoneTips", "#shorts", "#ColdBrew"]);
    // Hashtags sent as one string still come apart at each "#".
    expect(cleanHashtags(["#shorts #quotes #life"])).toEqual(["#shorts", "#quotes", "#life"]);
  });

  it("puts the same clean lines in the upload bundle", () => {
    const lines = uploadBundleText({ title: "T", tags: ["a,", "b\nc"], hashtags: ["#x,", "y"] }).split("\n");
    expect(lines[lines.indexOf("TAGS") + 1]).toBe("a, b, c");
    expect(lines[lines.indexOf("HASHTAGS") + 1]).toBe("#x #y");
    expect(lines.filter((line) => /,\s*$/.test(line))).toEqual([]);
  });
});

describe("researchHasEvidence", () => {
  it("shows research accounting when all retrieved videos were filtered", () => {
    expect(researchHasEvidence(baseResponse({ keyword_research: { diagnostics: { youtube_results_unique: 150 } } } as Partial<AnalyzeResponse>))).toBe(true);
  });
  it("is false for an empty or missing payload", () => {
    expect(researchHasEvidence(null)).toBe(false);
    expect(researchHasEvidence(baseResponse())).toBe(false);
  });

  it("is true when any evidence array is populated", () => {
    expect(researchHasEvidence(baseResponse({ youtube_results: [{ title: "x" }] }))).toBe(true);
    expect(researchHasEvidence(baseResponse({ keyword_signals: [{ keyword: "x" }] }))).toBe(true);
  });
});

describe("what the newer backend adds to a package", () => {
  it("carries each package's thumbnail source, and none where it was not recorded", () => {
    const options = buildPackageOptions({
      title: "One",
      description: "",
      tags: [],
      hashtags: [],
      title_thumbnail_packages: [
        { package_id: "package-a", title: "One", thumbnail_text: "ONE", thumbnail_source: "creator_direction" },
        { package_id: "package-b", title: "Two", thumbnail_text: "TWO" },
      ],
    });
    expect(options.map((option) => option.thumbnailSource)).toEqual(["creator_direction", ""]);
    expect(thumbnailSourceLabel("creator_direction")).toBe("from your thumbnail direction");
    expect(thumbnailSourceLabel("title")).toBe("from the title");
    expect(thumbnailSourceLabel("writer")).toBe("written for this title");
    // "none" and the older "fallback" are not a source of a line.
    expect(thumbnailSourceLabel("none")).toBe("");
    expect(thumbnailSourceLabel("fallback")).toBe("");
    expect(thumbnailSourceLabel("")).toBe("");
    expect(thumbnailSourceLabel("something_new")).toBe("");
  });

  it("thumbnailLineView: a line is a suggestion only when the backend suggested one", () => {
    const view = (thumbnailText: string, thumbnailSource: string) => thumbnailLineView({ thumbnailText, thumbnailSource });
    expect(view("NO HUMANS. NO PUMPS.", "creator_direction")).toEqual({
      text: "NO HUMANS. NO PUMPS.",
      suggested: true,
      sourceLabel: "from your thumbnail direction",
      emptyLabel: "No thumbnail line suggested: write your own",
    });
    expect(view("STILL LATE BY MIDNIGHT", "writer")).toMatchObject({ suggested: true, sourceLabel: "written for this title" });
    expect(view("WHAT IF SANTA TELEPORTED?", "title")).toMatchObject({ suggested: true, sourceLabel: "from the title" });
    // A run that recorded no source still has its line, with no source claimed.
    expect(view("COLD BREW", "")).toMatchObject({ suggested: true, text: "COLD BREW", sourceLabel: "" });
    // No line: `thumbnail_text` is "" and the source "none".
    expect(view("", "none")).toMatchObject({ suggested: false, text: "", sourceLabel: "" });
    expect(view("", "")).toMatchObject({ suggested: false, text: "" });
    // An older run's placeholder is never shown as a suggestion, whatever source it carries.
    for (const [text, source] of [["WATCH THIS", "fallback"], ["Watch this!", "title"], ["watch this", ""], ["SUBWAY TRACKS", "fallback"], ["SOMETHING", "none"]] as const) {
      expect(view(text, source)).toMatchObject({ suggested: false, text: "", sourceLabel: "" });
    }
  });

  it("whatTitleDoes: drops the stock closing sentence older builds added to every why_click", () => {
    expect(whatTitleDoes("It is the quote itself, word for word. The background (80s anime style animated Short) sets the mood.")).toBe(
      "It is the quote itself, word for word.",
    );
    expect(whatTitleDoes("The background (paper pop-up animation) sets the mood.")).toBe("");
    expect(whatTitleDoes("It asks: “What if humans vanished?”")).toBe("It asks: “What if humans vanished?”");
    for (const empty of ["", "   ", null, undefined]) expect(whatTitleDoes(empty)).toBe("");
    const [option] = buildPackageOptions({
      title: "One",
      description: "",
      tags: [],
      hashtags: [],
      title_thumbnail_packages: [{ package_id: "package-a", title: "One", why_click: "The background (line-art cutaway animation) sets the mood." }],
    });
    expect(option?.whySuggested).toBe("");
  });

  it("carries a package with no thumbnail line as it was sent", () => {
    const [option] = buildPackageOptions({
      title: "One",
      description: "",
      tags: [],
      hashtags: [],
      title_thumbnail_packages: [
        {
          package_id: "package-a",
          title: "One",
          thumbnail_text: "",
          thumbnail_source: "none",
          thumbnail_text_replaced: "TWO CUPS OUT",
          thumbnail_note: "No thumbnail line is suggested for this title: nothing short and complete could be said without cutting a sentence. Write your own line, or leave the image without text.",
        },
      ],
    });
    expect(option).toMatchObject({ thumbnailText: "", thumbnailSource: "none", thumbnailTextReplaced: "TWO CUPS OUT" });
    expect(option?.thumbnailNote).toMatch(/^No thumbnail line is suggested/);
    expect(thumbnailLineView(option!).suggested).toBe(false);
  });

  it("reads title_wording_score when the backend sends it, else the older key", () => {
    const base = { title: "One", description: "", tags: [], hashtags: [] };
    expect(titleScore({ ...base, ctr_prediction: { title_quality_score: 6, title_wording_score: 8.2 } }, "One")).toBe(8.2);
    expect(titleScore({ ...base, ctr_prediction: { title_quality_score: 6 } }, "One")).toBe(6);
    expect(titleScore({ ...base, title_wording_score: 7.1 }, "One")).toBe(7.1);
    expect(
      titleScore({ ...base, title_optimization: { scored_variants: [{ title: "One", score: 5, title_wording_score: 9 }] } }, "One"),
    ).toBe(9);
    // A null under the new name is "not sent", never a zero.
    expect(titleScore({ ...base, ctr_prediction: { title_quality_score: 6, title_wording_score: null } }, "One")).toBe(6);
  });

  it("closes the upload bundle with the pre-upload checklist when the run has one", () => {
    const fields = { title: "One", description: "About one.", tags: ["one"], hashtags: ["#one"] };
    const plain = uploadBundleText(fields);
    expect(plain).not.toContain("BEFORE YOU UPLOAD");
    expect(uploadBundleText({ ...fields, checklist: [] })).toBe(plain);
    expect(uploadBundleText({ ...fields, checklist: undefined })).toBe(plain);

    const withList = uploadBundleText({
      ...fields,
      checklist: [
        { id: "kids", label: "Set made for kids: No", status: "action", detail: "", source: "" },
        { id: "tags", label: "Fixed tags present", status: "ok", detail: "", source: "" },
      ],
    });
    expect(withList.startsWith(plain)).toBe(true);
    expect(withList.slice(plain.length)).toBe(
      "\n\nBEFORE YOU UPLOAD (notes, not for pasting into YouTube)\n[ ] DO: Set made for kids: No\n[x] OK: Fixed tags present",
    );
  });
});
