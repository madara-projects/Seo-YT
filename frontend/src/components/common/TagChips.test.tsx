import { describe, expect, it } from "vitest";
import { render, screen, within } from "@testing-library/react";
import { TagChips, TagLengthBadge } from "./TagChips";
import type { KeywordResearch } from "@/api/types";

const RESEARCH: KeywordResearch = {
  selected_keywords: [
    { keyword: "new york subway", classification: "topic", demand_state: "searched" },
    { keyword: "santa delivery math", classification: "topic", demand_state: "not_found" },
    { keyword: "holiday physics", classification: "topic", demand_state: "not_asked" },
    { keyword: "yt", classification: "platform_format" },
    { keyword: "shorts", classification: "platform_format" },
  ],
};

describe("TagChips", () => {
  it("draws yt and shorts as the creator's fixed tags and says how each other tag fared", () => {
    render(
      <TagChips
        tags={["new york subway", "santa delivery math", "holiday physics", "plain tag", "yt", "shorts"]}
        research={RESEARCH}
        emptyLabel="No tags returned."
      />,
    );
    const items = within(screen.getByRole("list", { name: "Video tags" })).getAllByRole("listitem");
    expect(items).toHaveLength(6);

    expect(items[0]).toHaveAttribute("data-demand", "searched");
    expect(items[0]).toHaveTextContent("new york subwaysearched");
    expect(items[1]).toHaveAttribute("data-demand", "not_found");
    expect(items[1]).toHaveTextContent("not found");
    expect(items[2]).toHaveAttribute("data-demand", "not_asked");
    expect(items[2]).toHaveTextContent("not checked");
    // A tag the run recorded nothing about shows alone: no guessed state.
    expect(items[3]).not.toHaveAttribute("data-demand");
    expect(items[3]).toHaveTextContent(/^plain tag$/);

    for (const fixed of [items[4]!, items[5]!]) {
      expect(fixed).toHaveAttribute("data-fixed", "true");
      expect(fixed).toHaveTextContent("fixed");
      expect(fixed).toHaveAttribute("title", "Your fixed tag: always kept, never scored.");
      expect(fixed).not.toHaveAttribute("data-demand");
    }
    expect(screen.getByText(/yt and shorts are your fixed tags: always kept, never scored/)).toBeInTheDocument();
    expect(screen.getByText(/it is not search volume/)).toBeInTheDocument();
  });

  it("names only the fixed tag that is there, and explains nothing it does not show", () => {
    render(<TagChips tags={["silence hurts", "shorts"]} emptyLabel="No tags returned." />);
    expect(screen.getByText(/shorts is your fixed tag: always kept, never scored/)).toBeInTheDocument();
    expect(screen.queryByText(/search volume/)).not.toBeInTheDocument();
  });

  it("says so when there are no tags", () => {
    render(<TagChips tags={[]} emptyLabel="No tags returned." />);
    expect(screen.getByText("No tags returned.")).toBeInTheDocument();
    expect(screen.queryByRole("list")).not.toBeInTheDocument();
  });
});

describe("TagLengthBadge", () => {
  it("shows YouTube's count out of 500: 1 per separator, 2 more for a tag with a space", () => {
    render(<TagLengthBadge tags={["new york subway", "yt", "shorts"]} />);
    // 15 + 2, a separator, 2, a separator, 6.
    expect(screen.getByTestId("tag-length")).toHaveTextContent("27 / 500");
    expect(screen.getByTestId("tag-length")).not.toHaveClass("text-tone-bad");
  });

  it("marks a list over the limit", () => {
    const tags = Array.from({ length: 50 }, (_, index) => `long tag number ${index}`);
    render(<TagLengthBadge tags={tags} />);
    const badge = screen.getByTestId("tag-length");
    expect(badge).toHaveClass("text-tone-bad");
    expect(badge).toHaveTextContent("over the limit");
  });
});
