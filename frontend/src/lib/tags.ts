import type { KeywordResearch, SelectedKeyword } from "@/api/types";
import { FIXED_TAGS, type TagCounts } from "./gate";
import { asArray, asObject } from "./utils";

/**
 * What the tag lists show beside each tag. Tags are information only: YouTube
 * says they play a minimal role in discovery, so nothing here scores them.
 */

/** YouTube's limit on the whole tag field. */
export const TAG_LENGTH_LIMIT = 500;

/**
 * The length YouTube counts against its 500-character limit: every tag's
 * characters, one for each separator between tags, and two more for a tag
 * that contains a space (YouTube treats it as quoted).
 */
export function youtubeTagLength(tags: readonly string[]): number {
  // Characters are code points, as the backend counts them; anything that is not a tag is skipped.
  const list = Array.isArray(tags) ? tags.filter((tag): tag is string => typeof tag === "string" && tag.length > 0) : [];
  const characters = list.reduce((total, tag) => total + Array.from(tag).length + (tag.includes(" ") ? 2 : 0), 0);
  return characters + Math.max(0, list.length - 1);
}

/** "37 / 500". */
export function tagLengthLabel(tags: readonly string[]): string {
  return `${youtubeTagLength(tags)} / ${TAG_LENGTH_LIMIT}`;
}

export function isFixedTag(tag: string): boolean {
  const key = tag.trim().toLowerCase();
  return FIXED_TAGS.some((fixed) => fixed === key);
}

/** Whether YouTube's search suggestions show viewers typing a tag. */
export type TagDemand = "searched" | "not_found" | "not_asked";

export const TAG_DEMAND_LABEL: Record<TagDemand, string> = {
  searched: "searched",
  not_found: "not found",
  not_asked: "not checked",
};

export const TAG_DEMAND_HINT: Record<TagDemand, string> = {
  searched: "YouTube's search suggestions show viewers typing this.",
  not_found: "YouTube's search suggestions were asked and showed nothing close to this.",
  not_asked: "YouTube's search suggestions could not be asked about this tag.",
};

export function tagDemand(value: unknown): TagDemand | null {
  const state = String(value ?? "").trim().toLowerCase();
  return state === "searched" || state === "not_found" || state === "not_asked" ? state : null;
}

export const TAG_COUNTS_NOT_RECORDED = "Search evidence was not counted on this run";

/**
 * The verdict's tag row: "3 searched on YouTube · 1 not found · 2 not checked".
 *
 * The gate sends "asked, nothing close" (`not_found`) and "could not be
 * asked" (`not_asked`) apart, and those are used as sent. A gate from before
 * that counted both under `not_searched`: they are different facts, so they
 * are then told apart from the package's own tag rows when those add up to
 * the gate's count, and named together when they do not, rather than all
 * called "not found". A tag with no search record at all (`unknown`) is "not
 * checked" too.
 */
export function tagCountsLabel(
  counts: Pick<TagCounts, "searched" | "notSearched" | "notFound" | "notAsked" | "unknown">,
  tags?: readonly string[],
  research?: KeywordResearch,
): string {
  if (counts.searched === null && counts.notSearched === null && counts.unknown === null) return TAG_COUNTS_NOT_RECORDED;
  const searched = counts.searched ?? 0;
  const unknown = counts.unknown ?? 0;
  let notFound = counts.notFound;
  let notAsked = counts.notAsked;
  if (notFound === null || notAsked === null) {
    const states = tagDemandStates(research);
    const subject = (tags ?? []).filter((tag) => !isFixedTag(tag)).map((tag) => states.get(tag.trim().toLowerCase()));
    const found = subject.filter((state) => state === "not_found").length;
    const asked = subject.filter((state) => state === "not_asked").length;
    if (found + asked === (counts.notSearched ?? 0)) {
      notFound = found;
      notAsked = asked;
    }
  }
  if (notFound !== null && notAsked !== null) {
    return `${searched} searched on YouTube · ${notFound} not found · ${notAsked + unknown} not checked`;
  }
  return `${searched} searched on YouTube · ${counts.notSearched ?? 0} not found or not looked up${unknown ? ` · ${unknown} not checked` : ""}`;
}

/**
 * The tags marked `probation` in the package's tag rows, lower-cased: they
 * share few words with the script and ship only because the model review
 * read them and did not call them off-topic.
 */
export function probationTags(research: KeywordResearch | undefined): Set<string> {
  const tags = new Set<string>();
  for (const item of asArray<SelectedKeyword>(asObject(research).selected_keywords)) {
    const keyword = String(item?.keyword ?? "").trim().toLowerCase();
    if (keyword && item?.probation === true && !isFixedTag(keyword)) tags.add(keyword);
  }
  return tags;
}

export const PROBATION_TAG_HINT = "Shares few words with your script. Kept after the model review read it.";

/** Each researched tag's state, by lower-cased tag. Empty when the run recorded none. */
export function tagDemandStates(research: KeywordResearch | undefined): Map<string, TagDemand> {
  const states = new Map<string, TagDemand>();
  for (const item of asArray<SelectedKeyword>(asObject(research).selected_keywords)) {
    const keyword = String(item?.keyword ?? "").trim().toLowerCase();
    const state = tagDemand(item?.demand_state);
    if (keyword && state) states.set(keyword, state);
  }
  return states;
}
