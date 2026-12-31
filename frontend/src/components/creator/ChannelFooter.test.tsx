import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter } from "react-router-dom";
import { PackagingStage } from "./PackagingStage";
import { ShortsPackage } from "@/components/ai-shorts/ShortsPackage";
import { HistoryDetail } from "@/components/history/HistoryDetail";
import { buildPackageOptions } from "@/lib/packages";
import { AI_SHORTS_PLAN } from "@/test/fixtures/aiShorts";
import type { AnalyzeResponse } from "@/api/types";
import type { AiShortsPlan } from "@/api/aiShortsTypes";
import type { HistoryRunDetail } from "@/api/historyTypes";

/*
 * The channel footer from Settings in every package view: shown after the
 * description in its own muted block, and pasted with it by every copy.
 */

const CREDIT =
  'Piano: "Salamander Grand Piano V3" by Alexander Holm, licensed under CC BY 3.0 (https://creativecommons.org/licenses/by/3.0/)';
const HINT = "Add a channel footer (music credit, links) in Settings to include it every time you copy.";

/** The no-footer hints in a view; the hint's text is split by its link. */
function hints(container: HTMLElement) {
  return within(container).queryAllByTestId("channel-footer-hint");
}

let writeText: ReturnType<typeof vi.fn>;

/** user-event's `setup()` installs its own clipboard stub, so the mock is put back after it. */
function setupUser() {
  const user = userEvent.setup();
  Object.defineProperty(navigator, "clipboard", { value: { writeText }, configurable: true });
  return user;
}

async function copied(): Promise<string> {
  await waitFor(() => expect(writeText).toHaveBeenCalled());
  return writeText.mock.calls.at(-1)![0] as string;
}

beforeEach(() => {
  writeText = vi.fn().mockResolvedValue(undefined);
});

afterEach(() => {
  delete (navigator as { clipboard?: unknown }).clipboard;
});

function analysis(footer: boolean, warning: string | null = null): AnalyzeResponse {
  return {
    title: "Feeling out of place everywhere #shorts",
    description: "You never quite fit in anywhere.\n\n#shorts #quotes",
    tags: ["loneliness quotes"],
    hashtags: ["#shorts", "#quotes"],
    generation_source: "gemini",
    ...(footer
      ? {
          upload_description: `You never quite fit in anywhere.\n\n#shorts #quotes\n\n${CREDIT}`,
          description_footer: CREDIT,
          upload_description_warning: warning,
        }
      : {}),
  } as AnalyzeResponse;
}

function renderStage(data: AnalyzeResponse) {
  const options = buildPackageOptions(data);
  return render(
    <MemoryRouter>
      <PackagingStage data={data} options={options} chosen={null} selectionStatus="unrecorded" onSelect={() => undefined} />
    </MemoryRouter>,
  );
}

describe("Creator package view", () => {
  it("shows the footer apart from the description and copies both", async () => {
    const user = setupUser();
    renderStage(analysis(true));
    const card = screen.getByTestId("package-card");

    // The generated description stays as the quality check saw it.
    expect(within(card).getByText(/You never quite fit in anywhere\./)).toBeInTheDocument();
    const footer = within(card).getByTestId("channel-footer");
    expect(within(footer).getByText("Channel footer · from Settings")).toBeInTheDocument();
    expect(within(footer).getByText(CREDIT)).toBeInTheDocument();
    expect(within(footer).getByRole("link", { name: "Edit in Settings" })).toHaveAttribute("href", "/settings");
    expect(hints(card)).toHaveLength(0);

    await user.click(within(card).getByRole("button", { name: "Copy description" }));
    expect(await copied()).toBe(`You never quite fit in anywhere.\n\n#shorts #quotes\n\n${CREDIT}`);
    await user.click(within(card).getByRole("button", { name: "Copy all" }));
    expect(await copied()).toContain(`DESCRIPTION\nYou never quite fit in anywhere.\n\n#shorts #quotes\n\n${CREDIT}\n\nTAGS`);
  });

  it("without a footer copies the description alone and points to Settings once", async () => {
    const user = setupUser();
    renderStage(analysis(false));
    const card = screen.getByTestId("package-card");

    expect(within(card).queryByTestId("channel-footer")).not.toBeInTheDocument();
    expect(hints(card)).toHaveLength(1);
    expect(hints(card)[0]).toHaveTextContent(HINT);
    expect(within(card).getByRole("link", { name: "Settings" })).toHaveAttribute("href", "/settings");

    await user.click(within(card).getByRole("button", { name: "Copy description" }));
    expect(await copied()).toBe("You never quite fit in anywhere.\n\n#shorts #quotes");
  });

  it("shows the over-length warning", () => {
    const warning = "With the channel footer this description is 5,120 characters; YouTube allows 5,000.";
    renderStage(analysis(true, warning));
    expect(screen.getByTestId("upload-description-warning")).toHaveTextContent(warning);
  });

  it("renders outside a router too, with a plain link to Settings", () => {
    const data = analysis(true);
    render(
      <PackagingStage
        data={data}
        options={buildPackageOptions(data)}
        chosen={null}
        selectionStatus="unrecorded"
        onSelect={() => undefined}
      />,
    );
    expect(screen.getByRole("link", { name: "Edit in Settings" })).toHaveAttribute("href", "/settings");
  });
});

const PLAN_WITH_FOOTER: AiShortsPlan = {
  ...AI_SHORTS_PLAN,
  package: {
    ...AI_SHORTS_PLAN.package,
    upload_description: `${AI_SHORTS_PLAN.package!.description}\n\n${CREDIT}`,
    description_footer: CREDIT,
    upload_description_warning: null,
  },
};

describe("AI Shorts upload package", () => {
  it("shows the footer and pastes it with the description and in the bundle", async () => {
    const user = setupUser();
    render(
      <MemoryRouter>
        <ShortsPackage plan={PLAN_WITH_FOOTER} chosenTitle={0} onChooseTitle={() => undefined} />
      </MemoryRouter>,
    );
    const pkg = screen.getByTestId("shorts-package");

    expect(within(within(pkg).getByTestId("channel-footer")).getByText(CREDIT)).toBeInTheDocument();
    await user.click(within(pkg).getByRole("button", { name: "Copy description" }));
    expect(await copied()).toBe(`${AI_SHORTS_PLAN.package!.description}\n\n${CREDIT}`);
    await user.click(within(pkg).getByRole("button", { name: "Copy upload package" }));
    expect(await copied()).toContain(`${CREDIT}\n\nTAGS`);
  });

  it("points to Settings once when no footer is set", () => {
    render(
      <MemoryRouter>
        <ShortsPackage plan={AI_SHORTS_PLAN} chosenTitle={0} onChooseTitle={() => undefined} />
      </MemoryRouter>,
    );
    expect(hints(screen.getByTestId("shorts-package"))).toHaveLength(1);
  });
});

const RUN: HistoryRunDetail = {
  id: 7,
  created_at: "2026-12-14T06:00:00+00:00",
  query: "You never quite fit in anywhere.",
  title: "Feeling out of place everywhere #shorts",
  package: analysis(true) as unknown as Record<string, unknown>,
  selected_package: null,
  linked_video_report: { linked: false },
};

function renderDrawer(run: HistoryRunDetail) {
  const queryClient = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={queryClient}>
      <MemoryRouter>
        <HistoryDetail open run={run} isLoading={false} error={null} onClose={() => undefined} onLink={() => undefined} />
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

describe("History package drawer", () => {
  it("shows the footer after the saved description and copies it with the description and the bundle", async () => {
    // The drawer's Studio test panel reads its list; nothing else is fetched.
    vi.stubGlobal("fetch", vi.fn(async () => ({ ok: true, status: 200, text: async () => JSON.stringify({ tests: [] }) })));
    try {
      const user = setupUser();
      renderDrawer(RUN);
      const detail = await screen.findByTestId("history-detail");

      const section = within(detail).getByRole("heading", { name: "Description" }).closest("section")!;
      expect(within(within(section).getByTestId("channel-footer")).getByText(CREDIT)).toBeInTheDocument();
      await user.click(within(section).getByRole("button", { name: "Copy" }));
      expect(await copied()).toBe(`You never quite fit in anywhere.\n\n#shorts #quotes\n\n${CREDIT}`);

      const actions = within(detail).getByRole("group", { name: "Package actions" });
      await user.click(within(actions).getByRole("button", { name: "Copy upload package" }));
      expect(await copied()).toContain(`#shorts #quotes\n\n${CREDIT}\n\nTAGS`);
    } finally {
      vi.unstubAllGlobals();
    }
  });

  it("copies the recorded choice's description with its footer", async () => {
    vi.stubGlobal("fetch", vi.fn(async () => ({ ok: true, status: 200, text: async () => JSON.stringify({ tests: [] }) })));
    try {
      const user = setupUser();
      renderDrawer({
        ...RUN,
        selected_package: {
          generated_package_id: "package-a",
          package: {
            package_id: "package-a",
            title: "Chosen title",
            description: "Chosen description.",
            upload_description: `Chosen description.\n\n${CREDIT}`,
            description_footer: CREDIT,
            tags: ["a"],
            hashtags: ["#b"],
          },
        },
      });
      const detail = await screen.findByTestId("history-detail");
      const actions = within(detail).getByRole("group", { name: "Package actions" });
      await user.click(within(actions).getByRole("button", { name: "Copy selected upload package" }));
      expect(await copied()).toContain(`DESCRIPTION\nChosen description.\n\n${CREDIT}\n\nTAGS`);
    } finally {
      vi.unstubAllGlobals();
    }
  });

  it("copies an older saved package's description alone and shows the hint once", async () => {
    vi.stubGlobal("fetch", vi.fn(async () => ({ ok: true, status: 200, text: async () => JSON.stringify({ tests: [] }) })));
    try {
      const user = setupUser();
      renderDrawer({ ...RUN, package: analysis(false) as unknown as Record<string, unknown> });
      const detail = await screen.findByTestId("history-detail");
      expect(hints(detail)).toHaveLength(1);
      const section = within(detail).getByRole("heading", { name: "Description" }).closest("section")!;
      await user.click(within(section).getByRole("button", { name: "Copy" }));
      expect(await copied()).toBe("You never quite fit in anywhere.\n\n#shorts #quotes");
    } finally {
      vi.unstubAllGlobals();
    }
  });
});
