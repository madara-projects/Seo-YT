import { describe, expect, it } from "vitest";
import { render, screen, within } from "@testing-library/react";
import { UploadChecklist } from "./UploadChecklist";
import { UPLOAD_CHECKLIST } from "@/test/fixtures/gate";

describe("UploadChecklist", () => {
  it("shows what needs doing first, each item with its detail and source", () => {
    render(<UploadChecklist items={UPLOAD_CHECKLIST} />);
    const panel = screen.getByTestId("upload-checklist");
    expect(within(panel).getByRole("heading", { name: "Before you upload", level: 2 })).toBeInTheDocument();
    // The opening (check), two actions and one more check.
    expect(within(panel).getByText("4 to do or check")).toBeInTheDocument();

    // The backend's order: the opening seconds first, then by status with "action" ahead.
    const groups = within(panel).getAllByRole("region");
    expect(groups.map((group) => group.getAttribute("aria-label"))).toEqual([
      "Start here: this matters most",
      "Do before you upload",
      "Check yourself",
      "Already fine",
      "Good to know",
    ]);
    const statuses = within(panel).getAllByTestId("checklist-item").map((item) => item.getAttribute("data-status"));
    expect(statuses).toEqual(["check", "action", "action", "check", "ok", "info", "info"]);
    const lead = within(screen.getByTestId("checklist-lead"));
    expect(lead.getByText("The opening, and a title that matches it (this matters most)")).toBeInTheDocument();
    expect(lead.getAllByTestId("checklist-item")).toHaveLength(1);

    const action = within(screen.getByTestId("checklist-action"));
    expect(action.getByText("Altered or synthetic content: answer Yes")).toBeInTheDocument();
    expect(action.getByText(/realistic and show a place doing something that did not happen/)).toBeInTheDocument();
    const sources = action.getAllByRole("link", { name: /Source/ });
    expect(sources).toHaveLength(1);
    expect(sources[0]).toHaveAttribute("href", "https://support.google.com/youtube/answer/14328491");
    expect(sources[0]).toHaveAttribute("target", "_blank");
    expect(sources[0]).toHaveAttribute("rel", "noreferrer");

    // A source that is not a link is text; an item without one shows none.
    expect(action.getByText("Source: house rule")).toBeInTheDocument();
    expect(within(screen.getByTestId("checklist-ok")).queryByText(/Source/)).not.toBeInTheDocument();

    expect(within(panel).getByRole("button", { name: "Copy checklist" })).toBeInTheDocument();
  });

  it("says when nothing is left to do", () => {
    render(<UploadChecklist items={[{ id: "a", label: "Fixed tags present", status: "ok", detail: "", source: "" }]} />);
    expect(screen.getByText("Nothing left to do")).toBeInTheDocument();
    expect(screen.queryByTestId("checklist-action")).not.toBeInTheDocument();
  });

  it("renders nothing for a run saved before the checklist existed", () => {
    const { container } = render(<UploadChecklist items={undefined} />);
    expect(container).toBeEmptyDOMElement();
  });
});
