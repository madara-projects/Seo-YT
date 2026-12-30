import { describe, expect, it } from "vitest";
import {
  GREEN_TEXT,
  LEGACY_LABEL,
  NOT_VERIFIED_REASON_CODES,
  NOT_VERIFIED_TEXT,
  RULES_ONLY_TEXT,
  codeText,
  notVerifiedReasonText,
  plainCodeText,
  gateChip,
  gateNotes,
  gateVerdict,
  gateView,
  descriptionFallbackNote,
  modelReviewLine,
  removedOffTopic,
  reviewModelLine,
  titleFallbackNote,
  unquotedNoteText,
  isAccuracyGate,
  notesBySeverity,
  titleCheckChip,
} from "./gate";
import { GATE_GREEN, GATE_GREEN_UNREVIEWED, GATE_LEGACY_GREEN, GATE_NOT_VERIFIED, GATE_RED } from "@/test/fixtures/gate";
import { tagCountsLabel } from "./tags";

describe("gateNotes", () => {
  it("keeps each note's own severity, whichever list it arrived in", () => {
    const notes = gateNotes(
      [
        "A plain string",
        { code: "tag_dropped", severity: "info", message: "Dropped a tag" },
        { code: "long_title", severity: "warning", message: "Close to the limit" },
        { message: "No severity named" },
      ],
      "warning",
    );
    expect(notes.map((note) => [note.text, note.severity])).toEqual([
      ["A plain string", "warning"],
      ["Dropped a tag", "info"],
      ["Close to the limit", "warning"],
      ["No severity named", "warning"],
    ]);
  });

  it("reads the message, then the reason, then the code, and drops repeats and junk", () => {
    expect(
      gateNotes(
        [{ reason: "A generic reason" }, { code: "dup" }, 7, "", null, { reason: "A generic reason" }],
        "error",
      ).map((note) => note.text),
    ).toEqual(["A generic reason", "Dup."]);
    expect(gateNotes(undefined, "error")).toEqual([]);
  });

  it("sorts a verdict's notes by meaning: an info note in the warnings is not a warning", () => {
    const sorted = notesBySeverity(GATE_GREEN);
    expect(sorted.warnings).toEqual([]);
    expect(sorted.issues).toEqual([]);
    expect(sorted.infos.map((note) => note.text)).toEqual([
      "The title does not contain the main search phrase “new york subway”.",
    ]);
  });

  it("puts the score-target note into plain words, naming the scores from quality_target", () => {
    const sorted = notesBySeverity({
      warnings: [
        {
          code: "quality_target_not_met",
          field: "package",
          severity: "warning",
          message: "90/90/90 target not met: description_score, tag_score (not measured). Manual review required.",
        },
      ],
      quality_target: { met: false, shortfalls: ["description_score", "tag_score"], not_measured: ["tag_score"] },
    });
    expect(sorted.warnings.map((note) => note.text)).toEqual([
      "This tool's own wording scores are under its internal target: description wording, tags (not measured). They are heuristics computed from the wording alone and say nothing about views, so read the copy yourself.",
    ]);
    // Without the target's own fields the note still says what the scores are.
    expect(notesBySeverity({ warnings: [{ code: "quality_target_not_met", message: "90/90 target not met" }] }).warnings[0]!.text).toMatch(
      /^This tool's own wording scores are under its internal target\. They are heuristics/,
    );
  });
});

describe("which gate checked a run", () => {
  it("knows the accuracy-checking gate by its sections or its rules version", () => {
    expect(isAccuracyGate(GATE_GREEN)).toBe(true);
    expect(isAccuracyGate({ verdict: "GREEN", rules_version: "v3-2026-12" })).toBe(true);
    expect(isAccuracyGate({ verdict: "GREEN", sections: { format: { status: "pass" } } })).toBe(true);
    expect(isAccuracyGate(GATE_LEGACY_GREEN)).toBe(false);
    expect(isAccuracyGate({ verdict: "GREEN" })).toBe(false);
    expect(isAccuracyGate({ verdict: "GREEN", sections: {} })).toBe(false);
    expect(isAccuracyGate(undefined)).toBe(false);
  });

  it("never reads a missing verdict as a pass, and reads a failed status as RED", () => {
    expect(gateVerdict(undefined)).toBe("");
    expect(gateVerdict({})).toBe("");
    expect(gateVerdict({ verdict: "green" })).toBe("GREEN");
    expect(gateVerdict({ status: "fail" })).toBe("RED");
    expect(gateVerdict({ passed: false })).toBe("RED");
    expect(gateVerdict({ verdict: "PURPLE" })).toBe("");
  });
});

describe("gateView", () => {
  it("GREEN: verified by rules and model, with the one sentence that claims no more", () => {
    const view = gateView(GATE_GREEN);
    expect(view.verdict).toBe("GREEN");
    expect(view.legacy).toBe(false);
    expect(view.chip).toEqual({ label: "Accurate and within the rules", tone: "ok" });
    expect(view.headline).toBe(GREEN_TEXT);
    expect(view.headline).toBe("Accurate to your script and within YouTube's rules. This check cannot predict views.");
    expect(view.summary).toBe("Accurate to your script and within YouTube's rules. This says nothing about reach.");
    expect(view.accuracy.status).toBe("verified");
    expect(view.accuracy.label).toBe("Verified by rules and a model review");
    expect(view.accuracy.reasonCode).toBe("");
    expect(view.format).toMatchObject({ status: "pass", label: "Within the rules" });
    // "Not found" and "not asked" are sent apart; `not_searched` repeats `not_found`.
    expect(view.tags).toEqual({
      status: "pass",
      searched: 3,
      notSearched: 0,
      notFound: 0,
      notAsked: 1,
      unknown: 0,
      fixed: ["yt", "shorts"],
      subject: null,
      keptWithoutSuggestion: false,
      probationKept: null,
    });
    // The info note is information; nothing is a warning or an issue.
    expect(view.warnings).toEqual([]);
    expect(view.issues).toEqual([]);
    expect(view.infos).toHaveLength(1);
  });

  it("GREEN still shows the titles the check removed, each once, with its reason", () => {
    const view = gateView(GATE_GREEN);
    // Verified, so nothing is listed as a failure in the accuracy row.
    expect(view.accuracy.rejected).toEqual([]);
    expect(view.removedTitles).toEqual([
      {
        kind: "title",
        text: "Why New York City Subways Could Flood After Dark",
        reason: "This gives a time of day, weather or season that the script contradicts. (the script does not support: night)",
      },
      {
        kind: "title",
        text: "New York Subway Pumps Were Shut Down by Hackers",
        reason: "The model review found a claim here that the script does not make: Nothing in the script mentions hackers.",
      },
    ]);
  });

  it("YELLOW when the model review was unavailable: says the wording was not checked, and why", () => {
    const view = gateView(GATE_NOT_VERIFIED);
    expect(view.verdict).toBe("YELLOW");
    expect(view.chip).toEqual({ label: "Accuracy not verified", tone: "warn" });
    expect(view.headline).toBe(NOT_VERIFIED_TEXT);
    expect(view.accuracy.status).toBe("not_verified");
    expect(view.accuracy.label).toBe("Not verified");
    // The gate's reason code, in plain words, and who did read the wording.
    expect(view.accuracy.reasonCode).toBe("provider_cooling_down");
    expect(view.accuracy.detail).toBe(
      "Gemini is paused after recent errors, so the model review did not run this time. Only the fixed rules read the wording against your script.",
    );
    // The row says it; the same note is not repeated as a warning under it.
    expect(view.warnings).toEqual([]);
    expect(view.tags).toMatchObject({ status: "warn", searched: 1, notFound: 2, notAsked: 0, unknown: 0 });
  });

  it("GREEN with accuracy not verified is never shown as accurate", () => {
    // What the gate returns when no review was passed to it and it is not the request's last gate.
    const view = gateView(GATE_GREEN_UNREVIEWED);
    expect(view.verdict).toBe("GREEN");
    expect(view.accuracy.status).toBe("not_verified");
    expect(view.chip).toEqual({ label: "Rules passed · accuracy not verified", tone: "warn" });
    expect(view.headline).toBe(RULES_ONLY_TEXT);
    expect(view.headline).not.toBe(GREEN_TEXT);
    expect(view.accuracy.detail).toBe(
      "The model review has not read this wording. Only the fixed rules read the wording against your script.",
    );
    expect(gateChip(GATE_GREEN_UNREVIEWED).tone).toBe("warn");
  });

  it("is not verified when only the warning or quality_target says so, or when a v3 verdict names no accuracy status", () => {
    const byWarning = gateView({
      verdict: "YELLOW",
      rules_version: "v3-2026-12",
      // The reason code travels on the note under `reason`.
      warnings: [{ code: "claims_not_verified", severity: "warning", message: "The wording could not be checked…", reason: "timeout" }],
      sections: { accuracy: { status: "verified", checked_by: ["rules"] } },
    });
    expect(byWarning.accuracy.status).toBe("not_verified");
    expect(byWarning.headline).toBe(NOT_VERIFIED_TEXT);
    expect(byWarning.accuracy.reasonCode).toBe("timeout");
    expect(byWarning.accuracy.detail).toBe(
      "Gemini took too long to answer the model review. Only the fixed rules read the wording against your script.",
    );

    const byTarget = gateView({
      verdict: "YELLOW",
      rules_version: "v3-2026-12",
      sections: { accuracy: { status: "verified", checked_by: ["rules", "model"] } },
      quality_target: { limited_by: ["claims_not_verified"] },
    });
    expect(byTarget.accuracy.status).toBe("not_verified");

    // With no reason given, the row still says what is known.
    expect(gateView({ verdict: "YELLOW", sections: { accuracy: { status: "not_verified" } } }).accuracy.detail).toBe(
      "The model review has not read this wording. Only the fixed rules read the wording against your script.",
    );

    const unnamed = gateView({ verdict: "GREEN", rules_version: "v3-2026-12" });
    expect(unnamed.accuracy.status).toBe("not_verified");
    expect(unnamed.chip.tone).toBe("warn");
  });

  it("says so when not even the rules read the wording (they read English only)", () => {
    const tamil = gateView({
      verdict: "YELLOW",
      rules_version: "v3-2026-12",
      sections: { accuracy: { status: "not_verified", checked_by: [], not_verified_reason: "provider_not_configured" } },
    });
    expect(tamil.accuracy.detail).toBe(
      "No Gemini API key is set up, so the model review could not run. The fixed rules do not read this language, so nothing checked the wording against your script.",
    );
    const reviewedOnly = gateView({
      verdict: "GREEN",
      rules_version: "v3-2026-12",
      sections: { accuracy: { status: "verified", checked_by: ["model"] } },
    });
    expect(reviewedOnly.accuracy.label).toBe("Verified by a model review");
    expect(reviewedOnly.accuracy.detail).toMatch(/The fixed rules do not read this language\.$/);
    // A verified row that lists no checker credits none.
    const unnamed = gateView({ verdict: "GREEN", rules_version: "v3-2026-12", sections: { accuracy: { status: "verified" } } });
    expect(unnamed.accuracy.label).toBe("Verified");
    expect(unnamed.accuracy.detail).toBe(
      "The check reports the titles, description and thumbnail text as matching your script; it did not say what read them.",
    );
  });

  it("lists what the model review accepted without quoting the script", () => {
    const view = gateView({
      ...GATE_GREEN,
      sections: {
        ...GATE_GREEN.sections,
        accuracy: {
          ...GATE_GREEN.sections!.accuracy,
          accepted_without_evidence: [
            { kind: "title", text: "What if humans vanished? NYC's subway could flood on a sunny day", note: "accepted, evidence not quoted" },
            { kind: "thumbnail", text: "  " },
          ],
        },
      },
    });
    expect(view.accuracy.acceptedWithoutEvidence).toEqual([
      { kind: "title", text: "What if humans vanished? NYC's subway could flood on a sunny day", reason: "" },
    ]);
    expect(gateView(GATE_GREEN).accuracy.acceptedWithoutEvidence).toEqual([]);
  });

  it("reads a gate from before not_found and not_asked were sent apart", () => {
    // That gate counted both under `not_searched`; neither is known on its own.
    const older = gateView({
      verdict: "GREEN",
      sections: { tags: { status: "warn", searched: 2, not_searched: 4, unknown: 1, fixed: ["yt", "shorts"] } },
    });
    expect(older.tags).toMatchObject({ searched: 2, notFound: null, notAsked: null, notSearched: 4, unknown: 1 });
    // And one that sends only the two new keys.
    const newer = gateView({ verdict: "GREEN", sections: { tags: { status: "warn", searched: 2, not_found: 1, not_asked: 3 } } });
    expect(newer.tags).toMatchObject({ notFound: 1, notAsked: 3, notSearched: 4, unknown: null });
  });

  it("reads sections.tags by the gate's exact keys and never counts a tag twice", () => {
    // evaluate_package_quality: searched, not_found, not_asked, unknown, and not_searched (equal to not_found).
    const sent = { status: "warn", searched: 1, not_searched: 2, not_found: 2, not_asked: 1, unknown: 3, fixed: ["yt", "shorts"], notes: [] };
    const view = gateView({ verdict: "GREEN", sections: { tags: sent } });
    expect(view.tags).toEqual({
      status: "warn",
      searched: 1,
      notSearched: 2,
      notFound: 2,
      notAsked: 1,
      unknown: 3,
      fixed: ["yt", "shorts"],
      subject: null,
      keptWithoutSuggestion: false,
      probationKept: null,
    });
    // "Not checked" is not_asked + unknown. `not_searched` repeats `not_found` and is not added again:
    // the three figures add up to the seven subject tags.
    expect(tagCountsLabel(view.tags)).toBe("1 searched on YouTube · 2 not found · 4 not checked");
    const figures = tagCountsLabel(view.tags).match(/\d+/g)!.map(Number);
    expect(figures.reduce((sum, value) => sum + value, 0)).toBe(sent.searched + sent.not_found + sent.not_asked + sent.unknown);
  });

  it("tags that were only not asked about are not a warning", () => {
    // As sent now: a lookup that could not be made says nothing about the tag, so the status is "pass".
    const now = gateView({
      verdict: "GREEN",
      sections: { tags: { status: "pass", searched: 2, not_searched: 0, not_found: 0, not_asked: 3, unknown: 1, fixed: ["yt", "shorts"], notes: [] } },
    });
    expect(now.tags.status).toBe("pass");
    expect(tagCountsLabel(now.tags)).toBe("2 searched on YouTube · 0 not found · 4 not checked");

    // A stored gate that warned for not_asked alone is read by the same rule.
    const stored = { status: "warn", searched: 2, not_searched: 0, not_found: 0, not_asked: 3, unknown: 0, fixed: ["yt", "shorts"], notes: [] };
    expect(gateView({ verdict: "GREEN", sections: { tags: stored } }).tags.status).toBe("pass");
    // A tag that was asked about and not found still warns, and so does a tag note.
    expect(gateView({ verdict: "GREEN", sections: { tags: { ...stored, not_searched: 1, not_found: 1 } } }).tags.status).toBe("warn");
    expect(gateView({ verdict: "GREEN", sections: { tags: { ...stored, notes: ["tags_repeat_title"] } } }).tags.status).toBe("warn");
    expect(
      gateView({
        verdict: "YELLOW",
        warnings: [{ code: "tags_repeat_title", severity: "warning", field: "tags", message: "A tag repeats the title." }],
        sections: { tags: stored },
      }).tags.status,
    ).toBe("warn");
    // Without the split counts nothing says why it warned, so it stays as sent.
    expect(gateView({ verdict: "GREEN", sections: { tags: { status: "warn", searched: 2, not_searched: 3, notes: [] } } }).tags.status).toBe("warn");
    expect(gateView({ verdict: "GREEN", sections: { tags: { status: "warn", searched: 2, not_found: 0, not_asked: 3 } } }).tags.status).toBe("warn");
  });

  it("an ordinary YELLOW asks for the notes to be read and still promises nothing about views", () => {
    const view = gateView({
      verdict: "YELLOW",
      rules_version: "v3-2026-12",
      warnings: [{ code: "fewer_legitimate_alternatives", severity: "warning", field: "titles", message: "Only 2 titles passed." }],
      sections: { format: { status: "warn", notes: ["fewer_legitimate_alternatives"] }, accuracy: { status: "verified", checked_by: ["rules", "model"] } },
    });
    expect(view.chip.label).toBe("Read the notes before uploading");
    expect(view.headline).toBe("Usable, with notes to read before you upload. This check cannot predict views.");
    // A section note is shown as its sentence, not as its code.
    expect(view.format.notes).toEqual(["Only 2 titles passed."]);
    expect(view.warnings.map((note) => note.text)).toEqual(["Only 2 titles passed."]);
  });

  it("RED: lists every text the accuracy check refused, with its reason", () => {
    const view = gateView(GATE_RED);
    expect(view.verdict).toBe("RED");
    expect(view.chip).toEqual({ label: "Failed the accuracy and rules check", tone: "bad" });
    expect(view.headline).toMatch(/not ready to upload/);
    expect(view.accuracy.status).toBe("failed");
    expect(view.accuracy.rejected).toEqual([
      {
        kind: "description",
        text: "Snow in Chennai turns Marina Beach completely white for one unforgettable Christmas night.",
        reason: "Your script says the snow is imagined; this states it as fact.",
      },
      { kind: "title", text: "It Snowed on Marina Beach Chennai Last Night", reason: "Frames an imagined event as news from last night." },
      // No sentence came with it, so the code is put into words.
      { kind: "thumbnail", text: "IT SNOWED", reason: "States an imagined event as if it really happened." },
    ]);
    // The title already listed above is not repeated; the format-rejected one is the only one left.
    expect(view.removedTitles).toEqual([
      { kind: "title", text: "SNOW IN CHENNAI!!! MUST WATCH", reason: "Capital letters and repeated punctuation." },
    ]);
    expect(view.format).toMatchObject({
      status: "warn",
      notes: ["Only 1 materially distinct title alternative(s) passed; the result was not padded."],
    });
    expect(view.issues.map((note) => note.text)).toEqual(["The description states imagined snow in Chennai as if it happened."]);
  });

  it("a run from the older rules is labelled as format-only, never as an accuracy pass", () => {
    const view = gateView(GATE_LEGACY_GREEN);
    expect(view.legacy).toBe(true);
    expect(view.checked).toBe(true);
    expect(view.chip).toEqual({ label: "Passed the older format check", tone: "warn" });
    expect(view.headline).toMatch(/never read whether the wording matches your script/);
    expect(view.headline).not.toBe(GREEN_TEXT);
    expect(view.accuracy.status).toBe("legacy");
    expect(view.accuracy.label).toBe("Not checked by the older rules");
    expect(view.tags).toEqual({
      status: "pass",
      searched: null,
      notSearched: null,
      notFound: null,
      notAsked: null,
      unknown: null,
      fixed: [],
      subject: null,
      keptWithoutSuggestion: false,
      probationKept: null,
    });
    expect(LEGACY_LABEL).toBe("Checked with the older format-only rules");
  });

  it("an older run's failures and warnings still read correctly", () => {
    const red = gateView({ status: "fail", passed: false, issues: ["Description is empty."] });
    expect(red.verdict).toBe("RED");
    expect(red.legacy).toBe(true);
    expect(red.chip).toEqual({ label: "Failed the older format check", tone: "bad" });
    expect(red.format.status).toBe("fail");

    const yellow = gateView({ verdict: "YELLOW", warnings: ["Only 2 titles passed."], rejected_candidates: ["A bare old title"] });
    expect(yellow.chip.label).toBe("Older format check: read the notes");
    expect(yellow.format.status).toBe("warn");
    expect(yellow.removedTitles).toEqual([{ kind: "title", text: "A bare old title", reason: "" }]);
  });

  it("no verdict is not a pass and shows no rows' worth of claims", () => {
    const view = gateView(undefined);
    expect(view.checked).toBe(false);
    expect(view.legacy).toBe(false);
    expect(view.chip).toEqual({ label: "Not checked", tone: "neutral" });
    expect(view.headline).toMatch(/No accuracy or rules check ran/);
    expect(view.accuracy.status).toBe("unchecked");
    expect(gateChip(undefined)).toEqual({ label: "Not checked", tone: "neutral" });
  });

  it("does not repeat the gate's sentence when it is the headline", () => {
    expect(gateView({ ...GATE_GREEN, summary: GREEN_TEXT }).summary).toBe("");
  });

  it("no wording calls the check a quality score or promises reach", () => {
    for (const quality of [GATE_GREEN, GATE_GREEN_UNREVIEWED, GATE_NOT_VERIFIED, GATE_RED, GATE_LEGACY_GREEN, undefined]) {
      const view = gateView(quality);
      const words = [view.chip.label, view.headline, view.accuracy.label, view.accuracy.detail, view.format.label].join(" ");
      expect(words).not.toMatch(/quality|score|will get|more views|algorithm|rank/i);
    }
  });
});

describe("why the wording was not verified", () => {
  // Every reason the model review (llm/fidelity_judge.py) and the gate can give.
  const REASONS: [string, string][] = [
    ["provider_not_configured", "No Gemini API key is set up, so the model review could not run."],
    ["provider_cooling_down", "Gemini is paused after recent errors, so the model review did not run this time."],
    [
      "request_budget_exhausted",
      "This request had already used all the Gemini calls it is allowed, so none was left for the model review.",
    ],
    ["rate_limited", "Gemini refused the model review because it had hit its rate limit or quota."],
    ["timeout", "Gemini took too long to answer the model review."],
    ["network_error", "Gemini could not be reached over the network."],
    ["provider_error", "Gemini returned an error to the model review."],
    ["output_truncated", "Gemini's answer to the model review was cut off before it finished."],
    ["content_blocked", "Gemini declined to review this text."],
    ["malformed_response", "Gemini's answer to the model review could not be read."],
    ["incomplete_review", "The model review answered for only some of the texts, so the rest were not read."],
    ["too_many_items", "There were too many titles and thumbnail lines for one model review."],
    ["item_too_long", "One of the texts is too long for the model review."],
    ["source_too_long", "Your script is too long for the model review."],
    ["review_error", "The model review stopped on an error inside this tool."],
    [
      "copy_changed_after_review",
      "A title, the description or a thumbnail line was changed after the model review ran, and the new wording was not reviewed.",
    ],
    ["review_answer_unusable", "The model review's answer for part of the wording could not be used, so that part was not read."],
    ["no_title_passed_the_rules", "No title passed the fixed rules, so there was nothing for the model review to read."],
    ["no_source", "There was no script to check the wording against."],
    ["nothing_to_review", "There was no title, description or thumbnail text to review."],
    ["review_unavailable", "The model review was unavailable."],
    ["no_review", "No model review ran on this package."],
  ];

  it.each(REASONS)("%s is said in plain words", (code, sentence) => {
    expect(notVerifiedReasonText(code)).toBe(sentence);
    const view = gateView({
      verdict: "YELLOW",
      rules_version: "v3-2026-12",
      sections: { accuracy: { status: "not_verified", checked_by: ["rules"], not_verified_reason: code } },
    });
    expect(view.accuracy.reasonCode).toBe(code);
    expect(view.accuracy.detail).toBe(`${sentence} Only the fixed rules read the wording against your script.`);
    // The code itself never reaches the page.
    expect(view.accuracy.detail).not.toContain(code);
  });

  it("covers every code it knows, and no sentence promises anything", () => {
    // "supported_without_evidence" is the one reason where the review did read the wording; it has its own test below.
    expect([...NOT_VERIFIED_REASON_CODES].sort()).toEqual([...REASONS.map(([code]) => code), "supported_without_evidence"].sort());
    for (const [, sentence] of REASONS) expect(sentence).not.toMatch(/\bviews\b|\breach\b|algorithm|\brank|score/i);
  });

  it("names a code it does not know neutrally, and says nothing for no code", () => {
    expect(notVerifiedReasonText("solar_flare")).toBe("The model review did not read this wording (reason given: solar flare).");
    expect(notVerifiedReasonText(" Timeout ")).toBe("Gemini took too long to answer the model review.");
    expect(notVerifiedReasonText("")).toBe("");
    expect(notVerifiedReasonText(undefined)).toBe("");
  });
});

describe("small labels", () => {
  it("puts a reason code into words, and spells out one it does not know", () => {
    expect(codeText("number_not_in_source")).toBe("Gives a number that is not in your script.");
    // The model review's verdicts arrive under these three codes.
    expect(codeText("contradicts_source")).toBe("Contradicts your script.");
    expect(codeText("claim_not_in_source")).toBe("Makes a claim your script does not make.");
    expect(codeText("misleading_framing")).toBe("Could mislead a viewer about what the video shows.");
    expect(codeText("some_new_code")).toBe("Some new code.");
    expect(codeText("")).toBe("");
    // Where only plain words may be shown, an unknown code gives nothing.
    expect(plainCodeText("some_new_code")).toBe("");
    expect(plainCodeText("restricted_claim")).toBe("Makes a claim your brief said to avoid.");
  });

  it("labels one title as kept or removed; not evaluated is never a pass", () => {
    expect(titleCheckChip("approved")).toEqual({ label: "Kept by the check", tone: "warn" });
    expect(titleCheckChip("rejected")).toEqual({ label: "Removed by the check", tone: "bad" });
    expect(titleCheckChip("not evaluated")).toEqual({ label: "Not checked", tone: "neutral" });
    expect(titleCheckChip("")).toEqual({ label: "Not checked", tone: "neutral" });
  });
});

describe("generation_trace notes", () => {
  const review = (fields: Record<string, unknown>) => ({ fidelity_review: { status: "reviewed", reason: null, model: "gemini-2.5-flash", requests: 1, ...fields } });

  it("modelReviewLine: how many lines the review read and refused", () => {
    expect(modelReviewLine(review({ items: 7, rejected: 2 }))).toBe("Model review: read 7 lines, refused 2");
    expect(modelReviewLine(review({ items: 1, rejected: 0 }))).toBe("Model review: read 1 line, refused 0");
    // A refused count that is missing or impossible is left out, not guessed.
    expect(modelReviewLine(review({ items: 4 }))).toBe("Model review: read 4 lines");
    expect(modelReviewLine(review({ items: 4, rejected: 9 }))).toBe("Model review: read 4 lines");
    expect(modelReviewLine(review({ items: 4, rejected: "1" }))).toBe("Model review: read 4 lines");
  });

  it("modelReviewLine: nothing for a review that did not run or read nothing", () => {
    expect(modelReviewLine(review({ status: "skipped", reason: "no_title_passed_the_rules", items: 0, rejected: 0 }))).toBe("");
    expect(modelReviewLine(review({ status: "unavailable", reason: "timeout", items: 5, rejected: 1 }))).toBe("");
    expect(modelReviewLine(review({ items: 0, rejected: 0 }))).toBe("");
    expect(modelReviewLine(review({ items: null, rejected: null }))).toBe("");
    for (const missing of [undefined, null, {}, { fidelity_review: null }, { fidelity_review: "reviewed" }, "text", 4]) {
      expect(modelReviewLine(missing)).toBe("");
    }
  });

  it("modelReviewLine: counts the copy that ships apart from everything written", () => {
    // Santa, run 100 re-read: 14 lines answered for, 8 refused, 6 of the answers are for copy that ships.
    expect(modelReviewLine(review({ items: 14, rejected: 8, shipped_items: 6, shipped_rejected: 0 }))).toBe(
      "Model review: read 6 lines that ship, refused 8 of the written ones",
    );
    expect(modelReviewLine(review({ items: 5, rejected: 0, shipped_items: 5, shipped_rejected: 0 }))).toBe(
      "Model review: read 5 lines that ship, refused 0 of the written ones",
    );
    expect(modelReviewLine(review({ items: 3, rejected: 1, shipped_items: 1, shipped_rejected: 0 }))).toBe(
      "Model review: read 1 line that ships, refused 1 of the written ones",
    );
    // A refused line that still ships (a RED package) is said.
    expect(modelReviewLine(review({ items: 7, rejected: 3, shipped_items: 5, shipped_rejected: 1 }))).toBe(
      "Model review: read 5 lines that ship, refused 3 of the written ones; 1 refused line is still in this package",
    );
    expect(modelReviewLine(review({ items: 7, rejected: 3, shipped_items: 5, shipped_rejected: 2 }))).toMatch(
      /; 2 refused lines are still in this package$/,
    );
    // Without the total, the shipped refusals are the only count there is.
    expect(modelReviewLine(review({ shipped_items: 4, shipped_rejected: 0 }))).toBe(
      "Model review: read 4 lines that ship, refused 0 of the written ones",
    );
    // Everything it read was replaced: it still read something.
    expect(modelReviewLine(review({ items: 6, rejected: 6, shipped_items: 0, shipped_rejected: 0 }))).toBe(
      "Model review: read 0 lines that ship, refused 6 of the written ones",
    );
    expect(modelReviewLine(review({ items: 0, rejected: 0, shipped_items: 0, shipped_rejected: 0 }))).toBe("");
    expect(modelReviewLine(review({ status: "unavailable", shipped_items: 4, shipped_rejected: 0 }))).toBe("");
  });

  it("reviewModelLine: names the model that reviewed, only for a review that ran", () => {
    expect(reviewModelLine(review({ model: "gemini-3.5-flash-lite" }))).toBe("Reviewed by gemini-3.5-flash-lite.");
    expect(reviewModelLine(review({ model: "gemini-3.5-flash-lite", model_version: "gemini-3.5-flash-lite" }))).toBe(
      "Reviewed by gemini-3.5-flash-lite.",
    );
    expect(reviewModelLine(review({ model: "gemini-3.5-flash-lite", model_version: "gemini-3.5-flash-lite-001" }))).toBe(
      "Reviewed by gemini-3.5-flash-lite (answered as gemini-3.5-flash-lite-001).",
    );
    expect(reviewModelLine(review({ model: null, model_version: "gemini-helium-001" }))).toBe("Reviewed by gemini-helium-001.");
    expect(reviewModelLine(review({ model: "gemini-helium", tags_sent: 3, hashtags_sent: 1 }))).toBe(
      "Reviewed by gemini-helium. It also read 3 tags and 1 hashtag.",
    );
    expect(reviewModelLine(review({ model: "gemini-helium", tags_sent: 0, hashtags_sent: 2 }))).toBe(
      "Reviewed by gemini-helium. It also read 2 hashtags.",
    );
    for (const none of [review({ model: null }), review({ model: "" }), review({ status: "unavailable", model: "gemini-helium" }), review({ status: "skipped", model: null }), {}, null, undefined, "x"]) {
      expect(reviewModelLine(none)).toBe("");
    }
  });

  it("titleFallbackNote: `passed` says whether the titles from the script were accepted, over any inference", () => {
    const fallback = (passed: unknown) => ({ final_title_fallback: { used: true, level: "deterministic", cause: "review_rejected_every_title", passed } });
    const refused = "The model review refused every title written for this package, and the titles taken straight from your script did not pass the check either.";
    const shown = "The titles shown are taken straight from your script, because the model review refused every title written for this package.";
    expect(titleFallbackNote(fallback(true))).toBe(shown);
    expect(titleFallbackNote(fallback(false))).toBe(refused);
    // The flag wins over what the accepted list would suggest, either way.
    expect(titleFallbackNote(fallback(true), { accepted_candidates: [] })).toBe(shown);
    expect(titleFallbackNote(fallback(false), { accepted_candidates: [{ title: "A written title that passed" }] })).toBe(refused);
    // Not a boolean (a run saved before the flag): the accepted list decides, as before.
    expect(titleFallbackNote(fallback(undefined), { accepted_candidates: [] })).toBe(refused);
    expect(titleFallbackNote(fallback(null), { accepted_candidates: [{ title: "One" }] })).toBe(shown);
    expect(titleFallbackNote(fallback("false"))).toBe(shown);
  });

  it("descriptionFallbackNote: only when the replacement was made, with the cause in plain words", () => {
    const used = (cause: unknown, extra: Record<string, unknown> = {}) => ({ description_fallback: { used: true, cause, attempted: true, stage: "review", passed: true, ...extra } });
    expect(descriptionFallbackNote(used("misleading_framing"))).toBe(
      "This description is taken straight from your script, because the written one was refused (it could mislead a viewer about what the video shows).",
    );
    expect(descriptionFallbackNote(used("claim_not_in_source"))).toMatch(/refused \(it made a claim your script does not make\)\.$/);
    expect(descriptionFallbackNote(used("hypothetical_stated_as_fact"))).toMatch(/refused \(it stated an imagined event as if it really happened\)\.$/);
    // No reason named: no brackets, and never the code.
    for (const cause of ["description_refused", "", null, undefined]) {
      expect(descriptionFallbackNote(used(cause))).toBe(
        "This description is taken straight from your script, because the written one was refused.",
      );
    }
    // A cause this page does not know is spelled out, never shown as a code.
    expect(descriptionFallbackNote(used("some_new_cause"))).toBe(
      "This description is taken straight from your script, because the written one was refused (reason given: some new cause).",
    );
    expect(descriptionFallbackNote(used("some_new_cause"))).not.toMatch(/_/);
    // In place but refused by the final check too.
    expect(descriptionFallbackNote(used("misleading_framing", { passed: false }))).toMatch(/It did not pass the check either\.$/);
    for (const unused of [undefined, null, {}, { description_fallback: null }, { description_fallback: { used: false, cause: "misleading_framing", attempted: true } }, { description_fallback: { used: "true" } }]) {
      expect(descriptionFallbackNote(unused)).toBe("");
    }
  });

  it("titleFallbackNote: only when the fallback was used, with the cause in plain words", () => {
    const used = (cause: unknown) => ({ final_title_fallback: { used: true, level: "deterministic", cause } });
    expect(titleFallbackNote(used("rules_rejected_every_title"))).toBe(
      "The titles shown are taken straight from your script, because the rules refused every title written for this package.",
    );
    expect(titleFallbackNote(used("review_rejected_every_title"), { accepted_candidates: [{ title: "A title from the script" }] })).toBe(
      "The titles shown are taken straight from your script, because the model review refused every title written for this package.",
    );
    // A cause this page does not know is not shown as a code.
    expect(titleFallbackNote(used("something_new"))).toBe(
      "The titles shown are taken straight from your script, because every title written for this package was refused.",
    );
    expect(titleFallbackNote(used(null))).not.toMatch(/null|undefined|_/);
    // The gate accepted no title: the ones from the script were refused too.
    expect(titleFallbackNote(used("review_rejected_every_title"), { accepted_candidates: [] })).toBe(
      "The model review refused every title written for this package, and the titles taken straight from your script did not pass the check either.",
    );
    for (const unused of [undefined, null, {}, { final_title_fallback: null }, { final_title_fallback: { used: false } }, { final_title_fallback: { used: "true" } }, { final_title_fallback: {} }]) {
      expect(titleFallbackNote(unused)).toBe("");
    }
  });
});

describe("round 2: off-topic tags, unquoted lines and replaced rows", () => {
  // The gate's notes as `evaluate_package_quality` writes them (analysis/generation_quality.py).
  const TAG_NOTE = {
    code: "irrelevant_tag",
    field: "tags",
    severity: "warning",
    message: "The model review found this tag does not fit the video: weather in chennai (The video imagines snow; it is not a weather report.)",
    tag: "weather in chennai",
    reason: "The video imagines snow; it is not a weather report.",
    checked_by: "model",
  };
  const HASHTAG_NOTE = {
    code: "irrelevant_hashtag",
    field: "hashtags",
    severity: "warning",
    message: "The model review found this hashtag does not fit the video: #hope (The quote is about hiding pain, not hope.)",
    hashtag: "#hope",
    reason: "The quote is about hiding pain, not hope.",
    checked_by: "model",
  };

  it("removedOffTopic: each dropped tag and hashtag with the model's own reason", () => {
    expect(removedOffTopic({ ...GATE_GREEN, warnings: [TAG_NOTE, HASHTAG_NOTE] })).toEqual([
      { kind: "tag", text: "weather in chennai", reason: "The video imagines snow; it is not a weather report." },
      { kind: "hashtag", text: "#hope", reason: "The quote is about hiding pain, not hope." },
    ]);
    // Listed once, however many times the gate noted it; a hashtag always gets its "#".
    expect(removedOffTopic({ ...GATE_GREEN, warnings: [TAG_NOTE, { ...TAG_NOTE }, { ...HASHTAG_NOTE, hashtag: "hope" }] })).toEqual([
      { kind: "tag", text: "weather in chennai", reason: "The video imagines snow; it is not a weather report." },
      { kind: "hashtag", text: "#hope", reason: "The quote is about hiding pain, not hope." },
    ]);
    // A reason that is a code, or none, is not printed as a reason.
    expect(removedOffTopic({ ...GATE_GREEN, warnings: [{ ...TAG_NOTE, reason: "not_about_video" }, { ...HASHTAG_NOTE, reason: undefined }] })).toEqual([
      { kind: "tag", text: "weather in chennai", reason: "" },
      { kind: "hashtag", text: "#hope", reason: "" },
    ]);
    // The owner's fixed tags and #shorts are never listed as removed, whatever a note says.
    expect(
      removedOffTopic({
        ...GATE_GREEN,
        warnings: [{ ...TAG_NOTE, tag: "yt" }, { ...TAG_NOTE, tag: "Shorts" }, { ...HASHTAG_NOTE, hashtag: "#Shorts" }, { ...TAG_NOTE, tag: "" }],
      }),
    ).toEqual([]);
    expect(removedOffTopic(GATE_GREEN)).toEqual([]);
    expect(removedOffTopic(undefined)).toEqual([]);
  });

  it("gateView: off-topic notes go to the tags row, not the list of warnings", () => {
    const other = { code: "fewer_legitimate_alternatives", field: "titles", severity: "warning", message: "Only 2 title alternatives passed." };
    const view = gateView({ ...GATE_GREEN, warnings: [TAG_NOTE, HASHTAG_NOTE, other] });
    expect(view.removedOffTopic).toHaveLength(2);
    expect(view.warnings.map((note) => note.code)).toEqual(["fewer_legitimate_alternatives"]);
    expect(gateView(GATE_GREEN).removedOffTopic).toEqual([]);
  });

  it("both codes have plain words", () => {
    expect(codeText("irrelevant_tag")).toBe("A tag was removed because the model review found the video is not about it.");
    expect(codeText("irrelevant_hashtag")).toBe("A hashtag was removed because the model review found the video is not about it.");
    expect(plainCodeText("irrelevant_tag")).not.toBe("");
    expect(codeText("kept_without_search_suggestion")).toBe(
      "A tag was kept although YouTube suggested nothing for it, so the Short still has topic tags.",
    );
  });

  it.each([
    ["unrelated_tag", "A tag was removed because it is not grounded in your topic."],
    ["fixed_tags_not_last", "The fixed tags yt and shorts were moved to the end of the tag list."],
    ["hashtag_not_in_source", "A hashtag was removed because it names nothing in the title, description or script."],
    ["hashtag_not_established", "A hashtag that joins words was removed because viewers do not already follow or type it."],
    ["format_hashtag", "A format hashtag was removed: #shorts is the only format label kept."],
    ["title_paraphrase_unanchored", "A title shares no word with the quote, so only the model review can say whether it carries its meaning."],
  ])("the round-2 code %s has plain words, and none promises anything", (code, sentence) => {
    expect(codeText(code)).toBe(sentence);
    expect(plainCodeText(code)).toBe(sentence);
    expect(sentence).not.toMatch(/_|\bviews\b|\breach\b|algorithm|\brank/i);
  });

  const tagsGate = (tags: Record<string, unknown>, extra: Record<string, unknown> = {}) =>
    gateView({ ...GATE_GREEN, ...extra, sections: { ...GATE_GREEN.sections, tags: { fixed: ["yt", "shorts"], ...tags } } });

  it("tags kept although YouTube suggested nothing are a fact, not a warning", () => {
    const kept = tagsGate({ status: "warn", subject: 3, searched: 1, not_searched: 2, not_found: 2, not_asked: 0, unknown: 0, notes: ["kept_without_search_suggestion"] });
    expect(kept.tags).toMatchObject({ status: "pass", subject: 3, notFound: 2, keptWithoutSuggestion: true });
    // Beside a real tag note the row still warns.
    const mixed = tagsGate({ status: "warn", subject: 3, searched: 1, not_found: 2, not_asked: 0, unknown: 0, notes: ["unrelated_tag", "kept_without_search_suggestion"] });
    expect(mixed.tags).toMatchObject({ status: "warn", keptWithoutSuggestion: true });
    // An older gate warned for "not found" without the note: read as it was sent.
    const older = tagsGate({ status: "warn", searched: 1, not_searched: 2, not_found: 2, not_asked: 0, unknown: 0, notes: [] });
    expect(older.tags).toMatchObject({ status: "warn", keptWithoutSuggestion: false, subject: null });
  });

  it("a Short without its fixed tags fails the tags row", () => {
    const view = tagsGate(
      { status: "fail", subject: 2, searched: 2, not_found: 0, not_asked: 0, unknown: 0, fixed: [], notes: ["missing_fixed_shorts_tags"] },
      { verdict: "RED", issues: [{ code: "missing_fixed_shorts_tags", field: "tags", severity: "error", message: "A Short keeps the fixed tags yt and shorts." }] },
    );
    expect(view.tags.status).toBe("fail");
  });

  const unquotedGate = (rows: { kind: string; text: string }[], reason = "supported_without_evidence") => ({
    ...GATE_GREEN,
    verdict: "YELLOW",
    warnings: [
      {
        code: "claims_not_verified",
        field: "package",
        severity: "warning",
        message: `The wording could not be checked against the script by the model review (${reason.replaceAll("_", " ")}), so read the titles and description against your script yourself.`,
        reason,
      },
    ],
    sections: {
      ...GATE_GREEN.sections,
      accuracy: {
        status: "not_verified",
        checked_by: ["rules", "model"],
        rejected: [],
        accepted_without_evidence: rows.map((row) => ({ ...row, note: "accepted, evidence not quoted" })),
        review_status: "reviewed",
        not_verified_reason: reason,
      },
    },
  });

  it("accepted without a quote: accuracy is not verified, and the panel says exactly why", () => {
    const two = gateView(unquotedGate([{ kind: "title", text: "Why silence hurts" }, { kind: "description", text: "A reflection on silence." }]));
    expect(two.accuracy.status).toBe("not_verified");
    expect(two.accuracy.label).toBe("Not verified");
    expect(two.accuracy.unquotedNote).toBe("The review agreed but did not quote your script for 2 lines, so they count as not verified.");
    expect(two.accuracy.detail).toBe(
      "The review agreed but did not quote your script for 2 lines, so they count as not verified. Read those lines against your script yourself.",
    );
    // The review did read the wording: nothing says it did not, or that only the rules did.
    expect(`${two.headline} ${two.accuracy.detail}`).not.toMatch(/did not check|has not read|Only the fixed rules/);
    expect(two.headline).toMatch(/agreed with this wording but did not quote your script for every line/);
    expect(two.chip).toEqual({ label: "Accuracy not verified", tone: "warn" });
    // The gate's own note is said by the row, not twice.
    expect(two.warnings).toEqual([]);

    const one = gateView(unquotedGate([{ kind: "title", text: "Why silence hurts" }]));
    expect(one.accuracy.detail).toBe(
      "The review agreed but did not quote your script for 1 line, so it counts as not verified. Read that line against your script yourself.",
    );
    expect(unquotedNoteText(0)).not.toMatch(/\b0\b|undefined/);
  });

  it("another reason plus unquoted lines: both are said", () => {
    const view = gateView(unquotedGate([{ kind: "title", text: "Why silence hurts" }], "copy_changed_after_review"));
    expect(view.accuracy.detail).toContain("was changed after the model review ran");
    expect(view.accuracy.detail).toContain("The review agreed but did not quote your script for 1 line, so it counts as not verified.");
    expect(view.headline).toMatch(/did not check this wording/);
  });

  it("an older verified run with unquoted rows stays verified, with no not-verified note", () => {
    const view = gateView({
      ...GATE_GREEN,
      sections: {
        ...GATE_GREEN.sections,
        accuracy: { ...GATE_GREEN.sections!.accuracy, accepted_without_evidence: [{ kind: "title", text: "One", note: "accepted, evidence not quoted" }] },
      },
    });
    expect(view.accuracy.status).toBe("verified");
    expect(view.accuracy.unquotedNote).toBe("");
  });

  it("the new not-verified reasons have plain words", () => {
    expect(notVerifiedReasonText("supported_without_evidence")).toBe(
      "The model review agreed with the wording but quoted no words of your script to back it.",
    );
    expect(notVerifiedReasonText("review_answer_unusable")).toMatch(/could not be used/);
    expect(notVerifiedReasonText("no_title_passed_the_rules")).toMatch(/No title passed the fixed rules/);
  });

  it("rows marked replaced are kept apart: they are not in the package and fail nothing", () => {
    const view = gateView({
      ...GATE_GREEN,
      sections: {
        ...GATE_GREEN.sections,
        accuracy: {
          ...GATE_GREEN.sections!.accuracy,
          rejected: [
            { kind: "thumbnail", text: "TWO CUPS OUT", code: "claim_not_in_source", reason: "The line is cut from a sentence.", replaced: true },
            { kind: "description", text: "A written description that was refused.", code: "misleading_framing", reason: "It states the scenario as fact.", replaced: true },
            { kind: "title", text: "A title replaced earlier", code: "misleading_framing", reason: "It states the scenario as fact.", replaced: true },
          ],
        },
      },
    });
    expect(view.accuracy.status).toBe("verified");
    expect(view.accuracy.rejected).toEqual([]);
    expect(view.accuracy.replaced.map((row) => row.kind)).toEqual(["thumbnail", "description"]);
    // A replaced title is listed with the other removed titles.
    expect(view.removedTitles.map((row) => row.text)).toContain("A title replaced earlier");
  });

  it("the creator's own thumbnail line the check questioned is its own group: not rejected, not replaced, no failure", () => {
    const view = gateView({
      ...GATE_GREEN,
      sections: {
        ...GATE_GREEN.sections,
        accuracy: {
          ...GATE_GREEN.sections!.accuracy,
          rejected: [
            { kind: "thumbnail", text: "MY OWN LINE", code: "claim_not_in_source", reason: "The script does not say this.", replaced: false, kept_by_creator: true },
          ],
        },
      },
    });
    expect(view.accuracy.status).toBe("verified");
    expect(view.accuracy.rejected).toEqual([]);
    expect(view.accuracy.replaced).toEqual([]);
    expect(view.accuracy.keptByCreator).toEqual([
      { kind: "thumbnail", text: "MY OWN LINE", reason: "The script does not say this.", keptByCreator: true },
    ]);
    expect(view.removedTitles.map((row) => row.text)).not.toContain("MY OWN LINE");
    expect(gateView(GATE_GREEN).accuracy.keptByCreator).toEqual([]);
  });
});
