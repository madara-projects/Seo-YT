import { readFileSync } from "node:fs";
import path from "node:path";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, render, screen, within } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter } from "react-router-dom";
import CreatorPage from "./Creator";
import { mutationKeys } from "@/hooks/queryKeys";
import { resetSaveQueues } from "@/lib/saveQueue";
import { creatorFormDefaults, type CreatorFormValues } from "@/schemas/creator";
import { asObject } from "@/lib/utils";
import type { AnalyzeResponse } from "@/api/types";

/**
 * The Creator results, rendered against six real `/analyze` responses: the
 * lead's live run of 24 Dec (runs 100 to 105, app 0.14.0, real Gemini). The
 * fixtures in `src/test/fixtures/live1/` are those responses with only their
 * long lists cut (the public search results and the keyword research's
 * working lists), so every field the page reads is as the server sent it.
 *
 * Each response is rendered on all four result tabs, and nothing on any of
 * them may show a missing value as text, an empty label, a raw code or a
 * stock sentence.
 */

const RUNS = ["chennai-snow", "hide-and-seek", "humans-disappeared", "im-good", "santa-32-years", "two-cups"] as const;
const TABS = ["package", "compare", "research", "publish"] as const;

function load(name: string): AnalyzeResponse {
  const file = path.join(process.cwd(), "src", "test", "fixtures", "live1", `${name}.json`);
  return JSON.parse(readFileSync(file, "utf-8")) as AnalyzeResponse;
}

/** The form values behind a response, read back from the brief the server echoed. */
function submittedFor(data: AnalyzeResponse): CreatorFormValues {
  const brief = asObject(data.creator_brief);
  const other = String(brief.channel_scope ?? "") === "other";
  return {
    ...creatorFormDefaults,
    script: String(brief.content ?? ""),
    format_choice: "short",
    duration_seconds: brief.duration_seconds == null ? "" : String(brief.duration_seconds),
    target_channel_mode: other ? "other" : "connected",
    target_channel: other ? String(brief.target_channel ?? "") : "",
  };
}

async function renderRun(data: AnalyzeResponse, tab: string) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } });
  await client
    .getMutationCache()
    .build(client, { mutationKey: mutationKeys.analyze, mutationFn: async () => data })
    .execute(submittedFor(data));
  return render(
    <QueryClientProvider client={client}>
      <MemoryRouter initialEntries={[tab === "package" ? "/creator" : `/creator?tab=${tab}`]}>
        <CreatorPage />
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

/** Text the creator or a public video wrote: it may hold anything, so it is not read as the page's own wording. */
function withoutCreatorText(text: string, data: AnalyzeResponse): string {
  const brief = asObject(data.creator_brief);
  const own = [
    ...Object.values(brief).filter((value): value is string => typeof value === "string" && value.length > 3),
    ...(Array.isArray(data.youtube_results) ? data.youtube_results : []).flatMap((item) => {
      const row = asObject(item);
      return [row.title, row.channel_title, row.description].filter((value): value is string => typeof value === "string");
    }),
  ].sort((first, second) => second.length - first.length);
  let cleaned = text;
  for (const value of own) cleaned = cleaned.split(value).join(" ");
  return cleaned;
}

/** A value that was missing, printed as if it were text. */
const MISSING_VALUE = /\bundefined\b|\bnull\b|\bNaN\b|\[object Object\]/;
/** A backend code shown as it is stored: lower-case words joined by underscores. */
const RAW_CODE = /\b[a-z][a-z0-9]*(?:_[a-z0-9]+)+\b/g;
/** Sentences that say nothing about this video: the same words would fit any package. */
const STOCK_SENTENCES = [
  /WATCH THIS/i,
  /A distinct packaging option/i,
  /sets the mood/i,
  /Generated suggestion; publishing outcome is not guaranteed/i,
  /A clear, source-faithful look at/i,
  /primary generated recommendation/i,
  /generated title alternative/i,
];
/** A label with nothing after it, or brackets and separators left around a value that was not there. */
const EMPTY_LABEL = /\(\s*\)|:\s*(?:\.|,|;|·)|·\s*·|,\s*,|\(\s*,|:\s*:/;

const TEXT_ELEMENTS = "p, li, dd, dt, h1, h2, h3, h4, h5, h6, button, a, label, summary, q, code, th, td, legend, figcaption";

function faults(root: HTMLElement, data: AnalyzeResponse): string[] {
  const found: string[] = [];
  const text = root.textContent ?? "";
  const own = withoutCreatorText(text, data);
  const context = (source: string, index: number) => source.slice(Math.max(0, index - 60), index + 80).replace(/\s+/g, " ");

  const missing = MISSING_VALUE.exec(own);
  if (missing) found.push(`missing value shown as text: …${context(own, missing.index)}…`);

  for (const match of own.matchAll(RAW_CODE)) {
    found.push(`raw code "${match[0]}": …${context(own, match.index ?? 0)}…`);
  }
  for (const stock of STOCK_SENTENCES) {
    const match = stock.exec(text);
    if (match) found.push(`stock sentence ${stock}: …${context(text, match.index)}…`);
  }
  for (const element of root.querySelectorAll<HTMLElement>(TEXT_ELEMENTS)) {
    if (element.closest("[aria-hidden='true']")) continue;
    const content = (element.textContent ?? "").replace(/\s+/g, " ").trim();
    // An element that only holds an icon or a control names itself another way.
    const named = element.getAttribute("aria-label") || element.querySelector("svg, input, img, [aria-label]");
    if (!content && !named) {
      found.push(`empty <${element.tagName.toLowerCase()}> in: …${(element.parentElement?.textContent ?? "").slice(0, 100)}…`);
      continue;
    }
    if (element.children.length === 0) {
      const empty = EMPTY_LABEL.exec(content);
      if (empty) found.push(`empty label or bracket: "${content.slice(0, 140)}"`);
      // A line that is only a label: "Basis:" with nothing after it.
      if (/^[^:]{1,40}:$/.test(content) && !element.matches("dt, label, legend, summary, th, h1, h2, h3, h4, h5, h6")) {
        const rest = (element.parentElement?.textContent ?? "").replace(/\s+/g, " ").trim();
        if (rest === content) found.push(`label with no value: "${content}"`);
      }
    }
  }
  return [...new Set(found)];
}

beforeEach(() => {
  localStorage.clear();
  resetSaveQueues();
  vi.stubGlobal(
    "fetch",
    vi.fn(async (url: string) => {
      const body = String(url) === "/youtube/channel/status"
        ? { configured: true, connected: true, channel: { id: "UCfixturechannel0000001", title: "Kind of Lost" } }
        : {};
      return { ok: true, status: 200, text: async () => JSON.stringify(body) };
    }),
  );
});

afterEach(() => {
  vi.unstubAllGlobals();
  localStorage.clear();
});

describe.each(RUNS)("Creator results against the live run %s", (name) => {
  const data = load(name);

  it.each(TABS)("the %s tab shows no missing value, empty label, raw code or stock sentence", async (tab) => {
    const view = await renderRun(data, tab);
    // The results are on screen, on the tab asked for.
    expect(await screen.findByRole("tab", { selected: true })).toBeInTheDocument();
    const panel = view.container.querySelector<HTMLElement>("[role='tabpanel'][data-state='active']");
    expect(panel).not.toBeNull();
    expect((panel!.textContent ?? "").length).toBeGreaterThan(200);
    expect(faults(view.container, data)).toEqual([]);
    cleanup();
  });

  it("the package tab says what this run's own fields say", async () => {
    await renderRun(data, "package");
    const verdict = await screen.findByTestId("package-verdict");
    const quality = asObject(data.generation_quality);
    expect(verdict).toHaveAttribute("data-verdict", String(quality.verdict));
    expect(verdict).toHaveAttribute("data-rules", "v3");
    // The lead title and the description are the ones the run returned.
    const card = within(screen.getByTestId("package-card"));
    expect(card.getByText(String(data.title))).toBeInTheDocument();
    // The fixed tags close the tag list on every one of these Shorts.
    const tags = within(card.getByRole("list", { name: "Video tags" })).getAllByRole("listitem");
    expect(tags.slice(-2).map((tag) => tag.getAttribute("data-fixed"))).toEqual(["true", "true"]);
    // Timing: none of these runs passed a slot test, so none shows a slot.
    const timing = screen.getByTestId("upload-timing-guidance");
    expect(timing).not.toHaveAttribute("data-timing", "personal");
    expect(within(timing).queryByTestId("timing-window")).not.toBeInTheDocument();
    // The thumbnail line is a suggestion with its source, or plainly none.
    const line = screen.getByTestId("thumbnail-line");
    expect(line.textContent).toMatch(/^(Suggested text: .+ \((from your thumbnail direction|written for this title|from the title)\)|No thumbnail line suggested: write your own)$/);
  });
});
