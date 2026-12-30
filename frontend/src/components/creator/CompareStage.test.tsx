import { describe, expect, it } from "vitest";
import { render, screen, within } from "@testing-library/react";
import { CompareStage } from "./CompareStage";
import { buildPackageOptions } from "@/lib/packages";
import type { AnalyzeResponse, PackageOption, TitleThumbnailPackage } from "@/api/types";

const THUMBNAIL_NOTE =
  "A Short's thumbnail is not shown in the Shorts feed, where most Shorts are watched. This text is seen only where thumbnails appear, such as your channel page and search results.";

/** Packages as `build_title_thumbnail_packages` (analysis/package_builder.py) returns them for a Short. */
const PACKAGES: TitleThumbnailPackage[] = [
  {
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
    quality_gate: { status: "pass", source: "final_quality_gate", accuracy: { status: "verified", checked_by: ["rules", "model"] } },
    thumbnail_note: THUMBNAIL_NOTE,
  },
  {
    package_id: "package-b",
    title: "Why New York City Subways Could Flood After Dark",
    thumbnail_text: "SUBWAYS COULD FLOOD",
    thumbnail_source: "title",
    thumbnail_text_replaced: "SUNNY DAY FLOOD",
    // Nothing specific could be said about this title.
    why_click: "",
    approach: "balanced",
    package_intent: "Shorts feed",
    best_for: "Shorts feed",
    misleading_risk: "high",
    misleading_risk_basis: "model review",
    quality_status: "rejected",
    quality_gate: { status: "fail", source: "final_quality_gate", issues: ["setting_contradicts_source"] },
    thumbnail_note: THUMBNAIL_NOTE,
  },
  {
    package_id: "package-c",
    title: "What if humans vanished? NYC's subway could flood on a sunny day",
    thumbnail_text: "WHAT IF HUMANS VANISHED",
    thumbnail_source: "title",
    why_click: "It asks: “What if humans vanished?”",
    approach: "curiosity-led",
    package_intent: "Shorts feed",
    best_for: "Shorts feed",
    misleading_risk: "not checked",
    misleading_risk_basis: "rules only; the meaning was not reviewed against the script",
    quality_status: "approved",
    quality_gate: { status: "pass", source: "final_quality_gate", accuracy: { status: "not_verified", checked_by: ["rules"] } },
    thumbnail_note: THUMBNAIL_NOTE,
  },
];

function options(packages: TitleThumbnailPackage[] = PACKAGES): PackageOption[] {
  const data: AnalyzeResponse = {
    title: String(packages[0]?.title ?? ""),
    description: "",
    tags: [],
    hashtags: [],
    title_thumbnail_packages: packages,
  };
  return buildPackageOptions(data);
}

function cards(list = options()) {
  render(<CompareStage options={list} chosenId={null} selectionStatus="unrecorded" onSelect={() => undefined} />);
  return screen.getAllByTestId("package-option-card");
}

describe("CompareStage: what the backend says about each option", () => {
  it("shows what the title does only when the backend said something", () => {
    const [first, second, third] = cards();
    expect(within(first!).getByTestId("what-title-does")).toHaveTextContent(
      "What this title doesIt keeps your angle's own words: “Subways”, “Flood”, “Sunny Day”.",
    );
    // An empty why_click: no label, and no stock sentence in its place.
    expect(within(second!).queryByTestId("what-title-does")).not.toBeInTheDocument();
    expect(second!).not.toHaveTextContent(/What this title does|Why suggested|generated title alternative|primary generated recommendation/);
    expect(within(third!).getByTestId("what-title-does")).toHaveTextContent("It asks: “What if humans vanished?”");
  });

  it("misleading risk low is information with its basis, never a pass badge", () => {
    const risk = within(cards()[0]!).getByTestId("misleading-risk");
    expect(risk).toHaveAttribute("data-risk", "low");
    expect(risk).toHaveTextContent(
      "Misleading risk: low. Checked by the fixed rules and the model review, which found no mismatch with your script. It is still worth reading against your script yourself.",
    );
    expect(risk.className).not.toMatch(/tone-ok/);
  });

  it("misleading risk high is a warning with the reason", () => {
    const risk = within(cards()[1]!).getByTestId("misleading-risk");
    expect(risk).toHaveAttribute("data-risk", "high");
    expect(risk).toHaveClass("border-tone-bad-border");
    expect(risk).toHaveTextContent(
      "Misleading risk: high. States a time, weather, season or place that your script does not. Rewrite or avoid this title.",
    );
  });

  it("misleading risk not checked is neutral and says only the rules ran", () => {
    const risk = within(cards()[2]!).getByTestId("misleading-risk");
    expect(risk).toHaveAttribute("data-risk", "unchecked");
    expect(risk).toHaveTextContent(
      "Misleading risk: not checked. Only the fixed rules ran; the meaning was not reviewed against your script. Read it against your script before using it.",
    );
    expect(risk.className).not.toMatch(/tone-ok|tone-bad|tone-warn/);
  });

  it("a value it does not know, or a low with no basis, is not checked", () => {
    const list = options([
      { ...PACKAGES[0]!, misleading_risk: "low", misleading_risk_basis: undefined },
      { ...PACKAGES[2]!, misleading_risk: "moderate", misleading_risk_basis: "" },
    ]);
    const [first, second] = cards(list);
    expect(within(first!).getByTestId("misleading-risk")).toHaveAttribute("data-risk", "unchecked");
    expect(within(second!).getByTestId("misleading-risk")).toHaveAttribute("data-risk", "unchecked");
  });

  it("a package with no thumbnail line says so with the backend's note, and shows no empty text", () => {
    const noLine =
      "No thumbnail line is suggested for this title: nothing short and complete could be said without cutting a sentence. Write your own line, or leave the image without text.";
    const list = options([
      { ...PACKAGES[0]!, thumbnail_text: "", thumbnail_source: "none", thumbnail_note: `${noLine} ${THUMBNAIL_NOTE}` },
      // Refused, and nothing stood in for it.
      { ...PACKAGES[1]!, thumbnail_text: "", thumbnail_source: "none", thumbnail_text_replaced: "SUNNY DAY FLOOD", thumbnail_note: noLine },
      // An older run's placeholder.
      { ...PACKAGES[2]!, thumbnail_text: "WATCH THIS", thumbnail_source: "fallback", thumbnail_note: undefined },
      { ...PACKAGES[0]!, package_id: "package-d", title: "A fourth title", thumbnail_text: "STILL LATE BY MIDNIGHT", thumbnail_source: "writer" },
    ]);
    const [first, second, third, fourth] = cards(list);
    for (const card of [first!, second!, third!]) {
      expect(within(card).getByTestId("thumbnail-line-none")).toHaveTextContent(/^No thumbnail line suggested: write your own$/);
      expect(within(card).getByTestId("thumbnail-mock")).toHaveAttribute("data-line", "none");
      expect(card).not.toHaveTextContent(/· Text:|WATCH THIS|\(\)/);
    }
    expect(within(first!).getByTestId("thumbnail-note")).toHaveTextContent(`${noLine} ${THUMBNAIL_NOTE}`);
    expect(within(second!).getByTestId("thumbnail-replaced")).toHaveTextContent(
      "The accuracy check refused SUNNY DAY FLOOD because it did not match your script, and no other line stood in for it.",
    );
    expect(fourth!).toHaveTextContent("Text: STILL LATE BY MIDNIGHT (written for this title)");
    expect(within(fourth!).queryByTestId("thumbnail-line-none")).not.toBeInTheDocument();
  });

  it("shows the thumbnail note and the replaced line where the thumbnail text is shown", () => {
    const [first, second] = cards();
    expect(within(first!).getByTestId("thumbnail-note")).toHaveTextContent(THUMBNAIL_NOTE);
    expect(within(first!).queryByTestId("thumbnail-replaced")).not.toBeInTheDocument();
    expect(first!).toHaveTextContent("Text: WHY NYC SUBWAYS COULD FLOOD (from the title)");
    expect(within(second!).getByTestId("thumbnail-replaced")).toHaveTextContent(
      "Replaces SUNNY DAY FLOOD, which the accuracy check refused because it did not match your script.",
    );
  });

  it("names where the title's style is mostly seen once, as that and not as a forecast", () => {
    const [first] = cards();
    // On a Short the style and the surface are the same words: one fact, not two.
    expect(within(first!).getAllByText("Shorts feed")).toHaveLength(1);
    expect(first!).toHaveTextContent("Mostly seen inShorts feedWhere this style is seen, not a forecast");
    expect(first!).not.toHaveTextContent(/Best for|Package intent/);
  });

  it("shows the style and the surface apart when they differ, and neither when the backend sent none", () => {
    const list = options([
      { ...PACKAGES[0]!, package_intent: "Search", best_for: "Search" },
      { ...PACKAGES[2]!, package_intent: "Browse", best_for: "Home and suggested" },
      { package_id: "package-d", title: "A bare title", misleading_risk: "not checked", misleading_risk_basis: "no check ran" },
    ]);
    const [, second, third] = cards(list);
    expect(second!).toHaveTextContent("Title styleBrowse");
    expect(second!).toHaveTextContent("Mostly seen inHome and suggested");
    expect(third!).not.toHaveTextContent(/Mostly seen in|Title style/);
    expect(within(third!).getByTestId("misleading-risk")).toHaveTextContent("No check ran on this title.");
  });

  it("no card promises anything about views", () => {
    for (const card of cards()) {
      expect(card.textContent).not.toMatch(/feed rewards|high-CTR|more views|will get|algorithm/i);
    }
  });
});
