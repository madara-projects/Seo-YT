import { describe, expect, it } from "vitest";
import { render, screen, within } from "@testing-library/react";
import { AccuracyCheck } from "./AccuracyCheck";
import { GATE_GREEN, GATE_GREEN_UNREVIEWED, GATE_LEGACY_GREEN, GATE_NOT_VERIFIED, GATE_RED, GATE_ROUND2_UNQUOTED } from "@/test/fixtures/gate";
import type { GenerationQuality } from "@/api/types";

describe("AccuracyCheck", () => {
  it("GREEN: three rows, the fixed tags named as the creator's, and no promise about views", () => {
    render(<AccuracyCheck quality={GATE_GREEN} />);
    const check = screen.getByRole("region", { name: "Accuracy and rules check" });
    expect(check).toHaveAttribute("data-verdict", "GREEN");
    expect(check).toHaveAttribute("data-rules", "v3");

    expect(within(check).getByText("Accurate and within the rules")).toHaveClass("text-tone-ok");
    expect(
      within(check).getByText("Accurate to your script and within YouTube's rules. This check cannot predict views."),
    ).toBeInTheDocument();
    expect(
      within(check).getByText("Accurate to your script and within YouTube's rules. This says nothing about reach."),
    ).toBeInTheDocument();

    const rows = within(check).getByRole("list", { name: "What was checked" });
    expect(within(rows).getByTestId("check-accuracy")).toHaveTextContent("Accuracy to your script: Verified by rules and a model review");
    expect(within(rows).getByTestId("check-format")).toHaveTextContent("YouTube rules and format: Within the rules");
    const tags = within(rows).getByTestId("check-tags");
    // The gate's own counts: one tag could not be looked up, which is "not checked", not "not found".
    expect(tags).toHaveTextContent("Tags: 3 searched on YouTube · 0 not found · 1 not checked");
    expect(tags).toHaveTextContent("Your fixed tags: yt, shorts");
    expect(tags).toHaveTextContent('"Not found" means the suggestions showed nothing close, and "not checked" means they could not be asked.');
    // Tags are information: the row never takes the "passed" tone.
    expect(tags).toHaveAttribute("data-tone", "neutral");

    expect(within(check).queryByTestId("legacy-rules")).not.toBeInTheDocument();
    // Named for what it checks: never a "quality score".
    expect(check.textContent).not.toMatch(/quality/i);
  });

  it("respects severity: an info note is a note, never a warning or an issue", () => {
    render(<AccuracyCheck quality={GATE_GREEN} />);
    const notes = screen.getByRole("list", { name: "Notes from the check" });
    expect(within(notes).getByText("Note:")).toBeInTheDocument();
    expect(notes).toHaveTextContent("Note: The title does not contain the main search phrase “new york subway”.");
    expect(within(notes).queryByText("Warning:")).not.toBeInTheDocument();
    expect(within(notes).queryByText("Issue:")).not.toBeInTheDocument();
  });

  it("shows the titles the check removed, folded away, so the creator sees it working", () => {
    render(<AccuracyCheck quality={GATE_GREEN} />);
    const removed = screen.getByTestId("removed-titles");
    expect(removed.tagName).toBe("DETAILS");
    expect(removed).not.toHaveAttribute("open");
    expect(within(removed).getByText("Titles removed and why (2)")).toBeInTheDocument();
    const list = within(removed).getByRole("list", { name: "Titles removed and why" });
    expect(within(list).getAllByRole("listitem")).toHaveLength(2);
    expect(list).toHaveTextContent("Why New York City Subways Could Flood After Dark");
    expect(list).toHaveTextContent("This gives a time of day, weather or season that the script contradicts.");
    expect(list).toHaveTextContent("Nothing in the script mentions hackers.");
  });

  it("tags row from an earlier gate: not found and not checked are told apart by the package's own tag rows", () => {
    const quality: GenerationQuality = {
      ...GATE_GREEN,
      sections: {
        ...GATE_GREEN.sections,
        // Before `not_found` and `not_asked` were sent apart, both were counted under `not_searched`.
        tags: { status: "warn", searched: 1, not_searched: 2, unknown: 1, fixed: ["yt", "shorts"], notes: [] },
      },
    };
    render(
      <AccuracyCheck
        quality={quality}
        tags={["new york subway", "subway flooding", "what if humans vanished", "pumps", "yt", "shorts"]}
        research={{
          selected_keywords: [
            { keyword: "new york subway", demand_state: "searched" },
            { keyword: "subway flooding", demand_state: "not_found" },
            { keyword: "what if humans vanished", demand_state: "not_asked" },
            { keyword: "pumps" },
            { keyword: "yt", classification: "platform_format" },
            { keyword: "shorts", classification: "platform_format" },
          ],
        }}
      />,
    );
    const tags = screen.getByTestId("check-tags");
    // "Not checked" is the tag that could not be asked about, and the one with no search record.
    expect(tags).toHaveTextContent("Tags: 1 searched on YouTube · 1 not found · 2 not checked");
    expect(tags).toHaveTextContent("Your fixed tags: yt, shorts. They are always kept and never scored.");
    expect(tags).toHaveAttribute("data-tone", "warn");
  });

  it("tags row: searched, not found and not checked, with the fixed tags named", () => {
    const quality: GenerationQuality = {
      ...GATE_GREEN,
      sections: {
        ...GATE_GREEN.sections,
        // As the gate sends it now: `not_asked` and `unknown` are both "not checked".
        tags: { status: "warn", searched: 4, not_searched: 2, not_found: 2, not_asked: 1, unknown: 3, fixed: ["yt", "shorts"], notes: [] },
      },
    };
    render(<AccuracyCheck quality={quality} />);
    const tags = screen.getByTestId("check-tags");
    expect(tags).toHaveTextContent("Tags: 4 searched on YouTube · 2 not found · 4 not checked");
    expect(tags).toHaveTextContent("Your fixed tags: yt, shorts. They are always kept and never scored.");
    expect(tags).toHaveAttribute("data-tone", "warn");
  });

  it("tags row: tags that could only not be asked about are counted as not checked and do not warn", () => {
    const quality: GenerationQuality = {
      ...GATE_GREEN,
      sections: {
        ...GATE_GREEN.sections,
        tags: { status: "pass", searched: 2, not_searched: 0, not_found: 0, not_asked: 3, unknown: 1, fixed: ["yt", "shorts"], notes: [] },
      },
    };
    render(<AccuracyCheck quality={quality} />);
    const tags = screen.getByTestId("check-tags");
    expect(tags).toHaveTextContent("Tags: 2 searched on YouTube · 0 not found · 4 not checked");
    expect(tags).toHaveAttribute("data-tone", "neutral");
  });

  it("says how many lines the model review read and refused, when the run recorded it", () => {
    // generation_trace.fidelity_review, as seo_generator writes it.
    const trace = { fidelity_review: { status: "reviewed", reason: null, model: "gemini-2.5-flash", requests: 1, items: 7, rejected: 2 } };
    const first = render(<AccuracyCheck quality={GATE_GREEN} trace={trace} />);
    const line = screen.getByTestId("model-review-count");
    expect(line).toHaveTextContent(/^Model review: read 7 lines, refused 2$/);
    // It sits in the accuracy row, under what that row says.
    expect(within(screen.getByTestId("check-accuracy")).getByTestId("model-review-count")).toBe(line);
    first.unmount();

    // A review that did not run read nothing, and no count is shown for it.
    for (const review of [
      { status: "skipped", reason: "no_title_passed_the_rules", model: null, requests: 0, items: 0, rejected: 0 },
      { status: "unavailable", reason: "timeout", model: "gemini-2.5-flash", requests: 1, items: 0, rejected: 0 },
      null,
    ]) {
      const view = render(<AccuracyCheck quality={GATE_NOT_VERIFIED} trace={{ fidelity_review: review }} />);
      expect(screen.queryByTestId("model-review-count")).not.toBeInTheDocument();
      view.unmount();
    }
    // No trace at all (an older run): nothing is shown, and nothing breaks.
    render(<AccuracyCheck quality={GATE_GREEN} />);
    expect(screen.queryByTestId("model-review-count")).not.toBeInTheDocument();
    expect(screen.queryByTestId("title-fallback-note")).not.toBeInTheDocument();
  });

  it("says when the titles shown are taken from the script because the written ones were refused", () => {
    const trace = {
      fidelity_review: { status: "reviewed", reason: null, model: "gemini-2.5-flash", requests: 2, items: 9, rejected: 3 },
      final_title_fallback: { used: true, level: "deterministic", cause: "review_rejected_every_title" },
    };
    const first = render(<AccuracyCheck quality={GATE_GREEN} trace={trace} />);
    expect(screen.getByTestId("title-fallback-note")).toHaveTextContent(
      /^The titles shown are taken straight from your script, because the model review refused every title written for this package\.$/,
    );
    expect(screen.getByTestId("model-review-count")).toHaveTextContent("Model review: read 9 lines, refused 3");
    first.unmount();

    // Not used: no note.
    const unused = render(<AccuracyCheck quality={GATE_GREEN} trace={{ final_title_fallback: { used: false, level: "", cause: "" } }} />);
    expect(screen.queryByTestId("title-fallback-note")).not.toBeInTheDocument();
    unused.unmount();

    // No title passed at all: the note does not vouch for the titles from the script.
    render(
      <AccuracyCheck
        quality={{ ...GATE_RED, accepted_candidates: [] }}
        trace={{ final_title_fallback: { used: true, level: "minimal_source_only", cause: "rules_rejected_every_title" } }}
      />,
    );
    expect(screen.getByTestId("title-fallback-note")).toHaveTextContent(
      "The rules refused every title written for this package, and the titles taken straight from your script did not pass the check either.",
    );
  });

  it("lists what the model review accepted without quoting the script, quietly", () => {
    const quality: GenerationQuality = {
      ...GATE_GREEN,
      sections: {
        ...GATE_GREEN.sections,
        accuracy: {
          ...GATE_GREEN.sections!.accuracy,
          accepted_without_evidence: [
            { kind: "title", text: "What if humans vanished? NYC's subway could flood on a sunny day", note: "accepted, evidence not quoted" },
          ],
        },
      },
    };
    render(<AccuracyCheck quality={quality} />);
    const quiet = screen.getByTestId("accepted-without-evidence");
    // Folded away: it is a note, not a failure, and the verdict stays as it was.
    expect(quiet.tagName).toBe("DETAILS");
    expect(quiet).not.toHaveAttribute("open");
    expect(within(quiet).getByText("Accepted without a quote from your script (1)")).toBeInTheDocument();
    const list = within(quiet).getByRole("list", { name: "Texts accepted without a quote from your script" });
    expect(list).toHaveTextContent("Title: What if humans vanished? NYC's subway could flood on a sunny day");
    expect(screen.getByTestId("check-accuracy")).toHaveAttribute("data-tone", "ok");
  });

  it("accepted without a quote under a not-verified verdict: the row says so in plain words", () => {
    const quality: GenerationQuality = {
      ...GATE_GREEN,
      verdict: "YELLOW",
      warnings: [
        {
          code: "claims_not_verified",
          field: "package",
          severity: "warning",
          message: "The wording could not be checked against the script by the model review (supported without evidence), so read the titles and description against your script yourself.",
          reason: "supported_without_evidence",
        },
      ],
      sections: {
        ...GATE_GREEN.sections,
        accuracy: {
          status: "not_verified",
          checked_by: ["rules", "model"],
          rejected: [],
          accepted_without_evidence: [
            { kind: "title", text: "What if humans vanished?", note: "accepted, evidence not quoted" },
            { kind: "description", text: "A city with no one left to run its pumps.", note: "accepted, evidence not quoted" },
          ],
          review_status: "reviewed",
          not_verified_reason: "supported_without_evidence",
        },
      },
    };
    render(<AccuracyCheck quality={quality} />);
    const row = screen.getByTestId("check-accuracy");
    expect(row).toHaveAttribute("data-tone", "warn");
    expect(row).toHaveTextContent("Accuracy to your script: Not verified");
    expect(within(row).getByTestId("accuracy-detail")).toHaveTextContent(
      /^The review agreed but did not quote your script for 2 lines, so they count as not verified\. Read those lines against your script yourself\.$/,
    );
    const quiet = within(row).getByTestId("accepted-without-evidence");
    expect(quiet).toHaveTextContent("so they count as not verified");
    expect(quiet).not.toHaveTextContent("Worth a second look");
    // Nothing on the panel says the review did not read the wording, and no code is printed.
    const panel = screen.getByTestId("package-verdict");
    expect(panel).not.toHaveTextContent(/did not check this wording|supported without evidence|supported_without_evidence/);
    expect(within(panel).getByText("Accuracy not verified")).toBeInTheDocument();
  });

  // The gate's notes for a tag and a hashtag the model review found off-topic (generation_quality.py).
  const offTopic = (tag: string, reason: string) => ({
    code: "irrelevant_tag",
    field: "tags",
    severity: "warning",
    message: `The model review found this tag does not fit the video: ${tag} (${reason})`,
    tag,
    reason,
    checked_by: "model",
  });
  const OFF_TOPIC_HASHTAG = {
    code: "irrelevant_hashtag",
    field: "hashtags",
    severity: "warning",
    message: "The model review found this hashtag does not fit the video: #hope (The quote is about hiding pain, not hope.)",
    hashtag: "#hope",
    reason: "The quote is about hiding pain, not hope.",
    checked_by: "model",
  };

  it("tags row: lists what the model review removed as off-topic, with its reason", () => {
    const quality: GenerationQuality = {
      ...GATE_GREEN,
      warnings: [offTopic("feeling understood", "The quote says the opposite: nobody notices."), OFF_TOPIC_HASHTAG],
    };
    render(<AccuracyCheck quality={quality} />);
    const removed = within(screen.getByTestId("check-tags")).getByTestId("removed-off-topic");
    const items = within(removed).getAllByRole("listitem");
    expect(items.map((item) => item.textContent)).toEqual([
      "Removed as off-topic: feeling understood — The quote says the opposite: nobody notices.",
      "Removed as off-topic: #hope — The quote is about hiding pain, not hope.",
    ]);
    // Three or fewer are shown as they are, not folded.
    expect(removed.querySelector("details")).toBeNull();
    // Said once, in the row: the same notes are not repeated as warnings, and no code is printed.
    expect(screen.queryByRole("list", { name: "Notes from the check" })).not.toBeInTheDocument();
    expect(screen.getByTestId("package-verdict")).not.toHaveTextContent(/irrelevant_tag|irrelevant_hashtag|does not fit the video/);
  });

  it("the real round-2 gate: unquoted title, a tag and a hashtag removed, each said once and in words", () => {
    render(<AccuracyCheck quality={GATE_ROUND2_UNQUOTED} tags={["hiding emotional pain", "sounding okay", "yt", "shorts"]} />);
    const panel = screen.getByTestId("package-verdict");
    expect(within(panel).getByText("Accuracy not verified")).toBeInTheDocument();
    expect(screen.getByTestId("accuracy-detail")).toHaveTextContent(
      "The review agreed but did not quote your script for 1 line, so it counts as not verified. Read that line against your script yourself.",
    );
    const removed = within(screen.getByTestId("check-tags")).getAllByRole("listitem");
    expect(removed.map((item) => item.textContent)).toEqual([
      "Removed as off-topic: feeling understood — The quote says the opposite: nobody hears the difference.",
      "Removed as off-topic: #hope — The quote is about hiding pain, not hope.",
    ]);
    // The rule's note on the same tag is not printed beside the model's; the other notes stay.
    const notes = within(screen.getByRole("list", { name: "Notes from the check" })).getAllByRole("listitem");
    expect(notes.map((note) => note.textContent)).toEqual([
      "Warning: A hashtag must name something in the title, description or script: #hidingpain",
      "Warning: Only 2 materially distinct title alternative(s) passed; the result was not padded.",
    ]);
    expect(panel.textContent!.split("feeling understood")).toHaveLength(2);
    expect(panel).not.toHaveTextContent(/[a-z]+_[a-z]+/);
  });

  it("tags row: tags kept without a search suggestion are said plainly and do not warn", () => {
    const quality: GenerationQuality = {
      ...GATE_GREEN,
      sections: {
        ...GATE_GREEN.sections,
        tags: { status: "warn", subject: 3, searched: 1, not_searched: 2, not_found: 2, not_asked: 0, unknown: 0, fixed: ["yt", "shorts"], notes: ["kept_without_search_suggestion"] },
      },
    };
    render(<AccuracyCheck quality={quality} />);
    const row = screen.getByTestId("check-tags");
    expect(row).toHaveAttribute("data-tone", "neutral");
    expect(row).toHaveTextContent("Tags: 1 searched on YouTube · 2 not found · 0 not checked");
    expect(within(row).getByTestId("tags-kept-note")).toHaveTextContent(
      "2 tags were kept although YouTube suggested nothing for them, so the Short still has topic tags. YouTube says tags play a minimal role, so this decides nothing.",
    );
    expect(row).not.toHaveTextContent("kept_without_search_suggestion");
  });

  it("tags row: a Short without its fixed tags is drawn as a failure", () => {
    const quality: GenerationQuality = {
      ...GATE_RED,
      sections: {
        ...GATE_RED.sections,
        tags: { status: "fail", subject: 2, searched: 2, not_searched: 0, not_found: 0, not_asked: 0, unknown: 0, fixed: [], notes: ["missing_fixed_shorts_tags"] },
      },
    };
    render(<AccuracyCheck quality={quality} tags={["cold brew", "mason jar"]} />);
    expect(screen.getByTestId("check-tags")).toHaveAttribute("data-tone", "bad");
    expect(screen.queryByTestId("tags-kept-note")).not.toBeInTheDocument();
  });

  it("tags row: more than three removed tags fold away under a count", () => {
    const quality: GenerationQuality = {
      ...GATE_GREEN,
      warnings: [
        offTopic("weather in chennai", "The snow is imagined."),
        offTopic("city water pump", "No pump is named in the script."),
        offTopic("missing a partner", "No partner is mentioned."),
        OFF_TOPIC_HASHTAG,
      ],
    };
    render(<AccuracyCheck quality={quality} />);
    const removed = screen.getByTestId("removed-off-topic");
    const folded = removed.querySelector("details");
    expect(folded).not.toBeNull();
    expect(folded).not.toHaveAttribute("open");
    expect(within(removed).getByText("Removed as off-topic by the model review (4)")).toBeInTheDocument();
    expect(within(removed).getAllByRole("listitem", { hidden: true })).toHaveLength(4);
  });

  it("tags row: nothing about removals when the review dropped nothing", () => {
    render(<AccuracyCheck quality={GATE_GREEN} />);
    expect(screen.queryByTestId("removed-off-topic")).not.toBeInTheDocument();
  });

  it("names the model that reviewed, in small print, and the shipped counts", () => {
    const trace = {
      fidelity_review: {
        status: "reviewed", reason: "", model: "gemini-3.5-flash-lite", model_version: "gemini-3.5-flash-lite-001", requests: 2,
        items: 14, rejected: 8, shipped_items: 6, shipped_rejected: 0, tags_sent: 3, hashtags_sent: 2, irrelevant_tags: 1, irrelevant_hashtags: 0,
      },
    };
    const first = render(<AccuracyCheck quality={GATE_GREEN} trace={trace} />);
    const row = screen.getByTestId("check-accuracy");
    expect(within(row).getByTestId("model-review-count")).toHaveTextContent(
      /^Model review: read 6 lines that ship, refused 8 of the written ones$/,
    );
    expect(within(row).getByTestId("review-model")).toHaveTextContent(
      /^Reviewed by gemini-3\.5-flash-lite \(answered as gemini-3\.5-flash-lite-001\)\. It also read 3 tags and 2 hashtags\.$/,
    );
    first.unmount();
    // No review, or one that named no model: no small print.
    for (const fidelity_review of [{ status: "unavailable", reason: "timeout", model: "gemini-3.5-flash-lite" }, { status: "reviewed", model: null, items: 3, rejected: 0 }, null]) {
      const view = render(<AccuracyCheck quality={GATE_GREEN} trace={{ fidelity_review }} />);
      expect(screen.queryByTestId("review-model")).not.toBeInTheDocument();
      view.unmount();
    }
  });

  it("title fallback: the trace's own `passed` flag decides what the note says", () => {
    const fallback = (passed: boolean) => ({ final_title_fallback: { used: true, level: "deterministic", cause: "review_rejected_every_title", passed } });
    const first = render(<AccuracyCheck quality={{ ...GATE_RED, accepted_candidates: [] }} trace={fallback(true)} />);
    expect(screen.getByTestId("title-fallback-note")).toHaveTextContent(/^The titles shown are taken straight from your script/);
    first.unmount();
    render(<AccuracyCheck quality={GATE_GREEN} trace={fallback(false)} />);
    expect(screen.getByTestId("title-fallback-note")).toHaveTextContent(/did not pass the check either\.$/);
  });

  it("lists texts an earlier check refused and the tool replaced, folded, as not in the package", () => {
    const quality: GenerationQuality = {
      ...GATE_GREEN,
      sections: {
        ...GATE_GREEN.sections,
        accuracy: {
          ...GATE_GREEN.sections!.accuracy,
          rejected: [{ kind: "thumbnail", text: "TWO CUPS OUT", code: "claim_not_in_source", reason: "The line is cut from a sentence.", replaced: true }],
        },
      },
    };
    render(<AccuracyCheck quality={quality} />);
    const replaced = screen.getByTestId("replaced-texts");
    expect(replaced.tagName).toBe("DETAILS");
    expect(replaced).not.toHaveAttribute("open");
    expect(replaced).toHaveTextContent("Refused earlier and replaced (1)");
    expect(replaced).toHaveTextContent("It is not in your package.");
    expect(replaced).toHaveTextContent("Thumbnail text: TWO CUPS OUT");
    // It fails nothing: the row stays verified.
    expect(screen.getByTestId("check-accuracy")).toHaveAttribute("data-tone", "ok");
  });

  it("shows the creator's own thumbnail line the check questioned as a quiet group, not as rejected or replaced", () => {
    const quality: GenerationQuality = {
      ...GATE_GREEN,
      sections: {
        ...GATE_GREEN.sections,
        accuracy: {
          ...GATE_GREEN.sections!.accuracy,
          rejected: [{ kind: "thumbnail", text: "MY OWN LINE", code: "claim_not_in_source", reason: "The script does not say this.", replaced: false, kept_by_creator: true }],
        },
      },
    };
    render(<AccuracyCheck quality={quality} />);
    const kept = screen.getByTestId("kept-by-creator");
    expect(kept).toHaveTextContent("Your own thumbnail line, kept");
    expect(kept).toHaveTextContent(
      "MY OWN LINE — the check raised a concern: The script does not say this. It ships as you wrote it; it is your call.",
    );
    expect(screen.queryByTestId("replaced-texts")).not.toBeInTheDocument();
    expect(screen.queryByLabelText("Texts that failed the accuracy check")).not.toBeInTheDocument();
    expect(screen.getByTestId("check-accuracy")).toHaveAttribute("data-tone", "ok");
  });

  it("shows no such list when the review quoted everything", () => {
    render(<AccuracyCheck quality={GATE_GREEN} />);
    expect(screen.queryByTestId("accepted-without-evidence")).not.toBeInTheDocument();
  });

  it("GREEN with accuracy not verified is drawn as a caution, never as accurate", () => {
    render(<AccuracyCheck quality={GATE_GREEN_UNREVIEWED} />);
    const check = screen.getByRole("region", { name: "Accuracy and rules check" });
    expect(check).toHaveAttribute("data-verdict", "GREEN");
    expect(within(check).getByText("Rules passed · accuracy not verified")).toHaveClass("text-tone-warn");
    expect(check).toHaveClass("border-tone-warn-border");
    expect(check.textContent).not.toMatch(/Accurate to your script and within/);
    expect(within(check).getByTestId("check-accuracy")).toHaveAttribute("data-tone", "warn");
    expect(within(check).getByTestId("accuracy-detail")).toHaveTextContent(
      "The model review has not read this wording. Only the fixed rules read the wording against your script.",
    );
  });

  it("YELLOW, not verified: says the wording was not checked, why, and what to do", () => {
    render(<AccuracyCheck quality={GATE_NOT_VERIFIED} />);
    const check = screen.getByRole("region", { name: "Accuracy and rules check" });
    expect(check).toHaveAttribute("data-verdict", "YELLOW");
    expect(within(check).getByText("Accuracy not verified")).toHaveClass("text-tone-warn");
    expect(
      within(check).getByText(
        "The model review did not check this wording against your script. Read the titles, description and thumbnail text against your script yourself.",
      ),
    ).toBeInTheDocument();
    const accuracy = within(check).getByTestId("check-accuracy");
    expect(accuracy).toHaveAttribute("data-tone", "warn");
    expect(accuracy).toHaveTextContent("Accuracy to your script: Not verified");
    // The gate's reason code (`not_verified_reason`), in plain words; the code itself is not printed.
    const detail = within(accuracy).getByTestId("accuracy-detail");
    expect(detail).toHaveAttribute("data-reason", "provider_cooling_down");
    expect(detail).toHaveTextContent(
      "Gemini is paused after recent errors, so the model review did not run this time. Only the fixed rules read the wording against your script.",
    );
    expect(check.textContent).not.toContain("provider_cooling_down");
    expect(check.textContent).not.toContain("provider cooling down");
    // Said once, in its row: not again as a warning below.
    expect(within(check).queryByRole("list", { name: "Notes from the check" })).not.toBeInTheDocument();
    expect(within(check).getByTestId("check-tags")).toHaveAttribute("data-tone", "warn");
    expect(check.textContent).not.toMatch(/Accurate to your script and within/);
  });

  it("RED: an alert that lists each refused text with its reason", () => {
    render(<AccuracyCheck quality={GATE_RED} />);
    const check = screen.getByRole("region", { name: "Accuracy and rules check" });
    expect(check).toHaveAttribute("data-verdict", "RED");
    expect(within(check).getByText("Failed the accuracy and rules check")).toHaveClass("text-tone-bad");
    expect(within(check).getByText(/not ready to upload/)).toBeInTheDocument();

    const accuracy = within(check).getByTestId("check-accuracy");
    expect(accuracy).toHaveAttribute("data-tone", "bad");
    expect(accuracy).toHaveTextContent("Accuracy to your script: Failed");
    const refused = within(accuracy).getByRole("list", { name: "Texts that failed the accuracy check" });
    const items = within(refused).getAllByRole("listitem");
    expect(items).toHaveLength(3);
    expect(items[0]).toHaveTextContent("Description:");
    expect(items[0]).toHaveTextContent("Snow in Chennai turns Marina Beach completely white for one unforgettable Christmas night.");
    expect(items[0]).toHaveTextContent("Your script says the snow is imagined; this states it as fact.");
    expect(items[1]).toHaveTextContent("Title:");
    expect(items[1]).toHaveTextContent("It Snowed on Marina Beach Chennai Last Night");
    expect(items[2]).toHaveTextContent("Thumbnail text:");
    expect(items[2]).toHaveTextContent("States an imagined event as if it really happened.");

    // Issues and warnings keep their own labels.
    const notes = within(check).getByRole("list", { name: "Notes from the check" });
    expect(notes).toHaveTextContent("Issue: The description states imagined snow in Chennai as if it happened.");
    expect(notes).toHaveTextContent("Warning: Only 1 materially distinct title alternative(s) passed; the result was not padded.");

    // Only the title not already listed above is in the folded list.
    expect(within(check).getByText("Titles removed and why (1)")).toBeInTheDocument();
    expect(within(check).getByTestId("removed-titles")).toHaveTextContent("SNOW IN CHENNAI!!! MUST WATCH");
  });

  it("an older run is labelled as checked by the format-only rules, with no accuracy claim", () => {
    render(<AccuracyCheck quality={GATE_LEGACY_GREEN} tags={["snow in chennai", "yt", "shorts"]} />);
    const check = screen.getByRole("region", { name: "Accuracy and rules check" });
    expect(check).toHaveAttribute("data-rules", "legacy");
    expect(within(check).getByTestId("legacy-rules")).toHaveTextContent("Checked with the older format-only rules");
    expect(within(check).getByText("Passed the older format check")).toHaveClass("text-tone-warn");
    expect(check.textContent).not.toMatch(/Accurate to your script and within/);

    const accuracy = within(check).getByTestId("check-accuracy");
    expect(accuracy).toHaveAttribute("data-tone", "neutral");
    expect(accuracy).toHaveTextContent("Not checked by the older rules");
    const tags = within(check).getByTestId("check-tags");
    expect(tags).toHaveTextContent("Search evidence was not counted on this run");
    // The fixed tags it carries are still named as the creator's.
    expect(tags).toHaveTextContent("Your fixed tags: yt, shorts");
    expect(within(check).queryByTestId("removed-titles")).not.toBeInTheDocument();
  });

  it("an older long video without the fixed tags is not said to have them", () => {
    render(<AccuracyCheck quality={GATE_LEGACY_GREEN} tags={["sleep"]} />);
    expect(screen.getByTestId("check-tags")).not.toHaveTextContent("Your fixed tags");
  });

  it("no verdict is not a pass: no rows, and it says nothing was confirmed", () => {
    render(<AccuracyCheck quality={undefined} />);
    const check = screen.getByRole("region", { name: "Accuracy and rules check" });
    expect(check).toHaveAttribute("data-verdict", "none");
    expect(within(check).getByText("Not checked")).toBeInTheDocument();
    expect(within(check).getByText(/No accuracy or rules check ran on this package/)).toBeInTheDocument();
    expect(within(check).queryByRole("list", { name: "What was checked" })).not.toBeInTheDocument();
  });
});
