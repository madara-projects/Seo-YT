import type { QueryClient } from "@tanstack/react-query";

/**
 * Every query and mutation key in one module. A change on one page often
 * shows on several others (deleting a package also removes its audits and
 * experiment assignments), so hooks invalidate each other's keys; keeping the
 * keys here stops the hook modules importing each other in a circle.
 */

export const historyKeys = {
  all: ["history"] as const,
  summary: () => [...historyKeys.all, "summary"] as const,
  runs: () => [...historyKeys.all, "runs"] as const,
  run: (runId: number) => [...historyKeys.all, "run", runId] as const,
  /** Every open package detail, whatever its id. */
  runDetails: () => [...historyKeys.all, "run"] as const,
  published: () => [...historyKeys.all, "published"] as const,
  cohorts: () => [...historyKeys.all, "cohorts"] as const,
};

export const systemKeys = {
  health: ["health"] as const,
  settings: ["system", "settings"] as const,
  cloudSync: ["system", "cloud-sync"] as const,
  channel: ["system", "channel"] as const,
  descriptionFooter: ["system", "description-footer"] as const,
};

export const ideaKeys = {
  all: ["ideas"] as const,
  lists: () => [...ideaKeys.all, "list"] as const,
  list: (status: string, offset: number) => [...ideaKeys.lists(), status, offset] as const,
  detail: (id: number) => [...ideaKeys.all, "detail", id] as const,
};

export const demandKeys = {
  all: ["demand"] as const,
  lists: () => [...demandKeys.all, "list"] as const,
  list: (offset: number) => [...demandKeys.lists(), offset] as const,
  snapshot: (id: number) => [...demandKeys.all, "snapshot", id] as const,
};

export const auditKeys = {
  all: ["audits"] as const,
  lists: () => [...auditKeys.all, "list"] as const,
  list: (auditState: string, evidenceState: string) => [...auditKeys.lists(), auditState, evidenceState] as const,
  detail: (linkId: number) => [...auditKeys.all, "detail", linkId] as const,
};

export const experimentKeys = {
  all: ["experiments"] as const,
  lists: () => [...experimentKeys.all, "list"] as const,
  list: (status: string, mode: string) => [...experimentKeys.lists(), status, mode] as const,
  detail: (id: number) => [...experimentKeys.all, "detail", id] as const,
};

export const aiShortsKeys = {
  all: ["ai-shorts"] as const,
  plans: () => [...aiShortsKeys.all, "plans"] as const,
  plan: (id: number) => [...aiShortsKeys.all, "plan", id] as const,
  /** Every open plan, whatever its id. */
  planDetails: () => [...aiShortsKeys.all, "plan"] as const,
};

export const watchKeys = {
  all: ["watchlist"] as const,
  lists: () => [...watchKeys.all, "list"] as const,
  channels: (state: string) => [...watchKeys.lists(), "channels", state] as const,
  videos: (state: string, query: string) => [...watchKeys.lists(), "videos", state, query] as const,
  channel: (id: number) => [...watchKeys.all, "channel", id] as const,
  video: (id: number) => [...watchKeys.all, "video", id] as const,
};

/** Mutations other components look for while they run. */
export const mutationKeys = {
  /** `/analyze`: the Creator finds a run started before it was (re)mounted. */
  analyze: ["analyze"] as const,
  /** Settings and Channel refresh through the same key, so one never starts while the other runs. */
  channelRefresh: ["channel-refresh"] as const,
  /** Demand research spends quota: the form finds a run still in flight after the page is left and reopened. */
  demandResearch: ["demand-research"] as const,
  /** `/api/ai-shorts/generate`: the AI Shorts page finds a run started before it was (re)mounted. */
  aiShorts: ["ai-shorts-generate"] as const,
  /**
   * Everything done to one record (`kind` is "idea", "audit", "watch-video"…).
   * The state outlives the panel that started it, so switching records and
   * back still shows a request in flight, and its error.
   */
  record: (kind: string, id: number) => ["record-action", kind, id] as const,
  recordAction: (kind: string, id: number, action: string) => ["record-action", kind, id, action] as const,
};

/**
 * A linked video's evidence changed: a refresh wrote snapshots and metadata, or
 * its learning labels were edited. History's report, summary, published list,
 * cohorts and score calibration read them, Audits filter peers by the labels
 * and experiments read completed windows. The package list itself (paged, and
 * rate limited) holds none of it, so it is not reloaded.
 *
 * Resolves once the open views have reloaded (a failed reload does not reject),
 * so a mutation that returns it stays pending until its buttons see the new
 * snapshots rather than re-enabling over the old ones.
 */
export function invalidateLinkedVideoViews(queryClient: QueryClient): Promise<unknown> {
  return Promise.all([
    queryClient.invalidateQueries({ queryKey: historyKeys.all, predicate: (query) => query.queryKey[1] !== "runs" }),
    queryClient.invalidateQueries({ queryKey: auditKeys.all }),
    queryClient.invalidateQueries({ queryKey: experimentKeys.all }),
  ]);
}

/**
 * A package was saved, deleted or linked. Deleting cascades to its published
 * link, audits, experiment assignments and AI Shorts plan and returns its idea
 * to "scripted"; linking publishes the idea and creates an audit candidate;
 * Settings counts all of them. Every view of that data is refreshed, not just
 * History.
 */
export function invalidatePackageViews(queryClient: QueryClient, { keepRunList = false } = {}) {
  void queryClient.invalidateQueries({
    queryKey: historyKeys.all,
    // The package list reloads page by page; a caller that has already
    // patched it in the cache spares those requests.
    predicate: keepRunList ? (query) => query.queryKey[1] !== "runs" : undefined,
  });
  for (const queryKey of [ideaKeys.all, auditKeys.all, experimentKeys.all, aiShortsKeys.all, systemKeys.settings]) {
    void queryClient.invalidateQueries({ queryKey });
  }
}
