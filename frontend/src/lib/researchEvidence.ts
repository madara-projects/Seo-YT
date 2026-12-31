import { asArray, asObject } from "./utils";

/** Legacy responses may lack retrieval counts; never turn unknown into zero. */
export function researchEvidence(data: unknown) {
  const value = asObject(data);
  const diagnostics = asObject(asObject(value.keyword_research).diagnostics);
  const raw = diagnostics.youtube_results_unique;
  const retrieved = typeof raw === "number" && Number.isFinite(raw) && raw >= 0 ? raw : null;
  const retained = asArray(value.youtube_results).length;
  const summary = retrieved !== null
    ? `${retrieved} unique videos retrieved; ${retained} passed relevance checks.`
    : retained ? `${retained} comparable public results available; retrieval count was not recorded.`
    : "No comparable public results are available; retrieval count was not recorded.";
  return { retrieved, retained, summary };
}

/** What each research query was for, by the planner's `type` (analysis/research_planner). */
const QUERY_TYPE_LABEL: Record<string, string> = {
  primary: "Main topic",
  exact_quote: "Exact quote",
  quote_search: "Quote search",
  related_concept: "Related idea",
  secondary_topic: "Second topic",
  viewer_problem: "Viewer problem",
  entity: "Name",
  local_language: "Local language",
  format_context: "Format",
};

/**
 * A research query's type in words. The planner also sends "intent:" followed
 * by the viewer intent it read ("intent:curiosity"), which is shown as "Viewer
 * intent: curiosity". A type this build does not know is spelled out, and a
 * query with no type is just a query; no code is shown as it is stored.
 */
export function researchQueryLabel(type: unknown): string {
  const raw = typeof type === "string" ? type.trim() : "";
  if (!raw) return "Query";
  const key = raw.toLowerCase();
  if (key.startsWith("intent:")) {
    const intent = key.slice("intent:".length).replaceAll("_", " ").trim();
    return intent && intent !== "viewer" ? `Viewer intent: ${intent}` : "Viewer intent";
  }
  const known = QUERY_TYPE_LABEL[key];
  if (known) return known;
  const words = key.replace(/[_:]+/g, " ").trim();
  return words ? words.charAt(0).toUpperCase() + words.slice(1) : "Query";
}
