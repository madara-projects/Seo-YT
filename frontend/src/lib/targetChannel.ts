import type { CreatorBrief } from "@/api/types";

/**
 * Which channel a video is for. The tool only holds history (learning
 * examples, upload timing, past titles) for the one connected channel, so a
 * video made for another channel must not be written from it. The choice is
 * remembered, because a creator with several channels usually makes a run of
 * videos for the same one.
 */

export type TargetChannelMode = "connected" | "other";

export interface TargetChannelChoice {
  target_channel_mode: TargetChannelMode;
  /** The other channel's name; kept while "connected" is chosen so switching back restores it. */
  target_channel: string;
}

export const TARGET_CHANNEL_MAX = 120;

const KEY = "win-engine-target-channel";

export const DEFAULT_TARGET_CHANNEL: TargetChannelChoice = { target_channel_mode: "connected", target_channel: "" };

export function readRememberedTargetChannel(): TargetChannelChoice {
  try {
    const stored = JSON.parse(localStorage.getItem(KEY) ?? "null") as Partial<TargetChannelChoice> | null;
    if (stored && (stored.target_channel_mode === "connected" || stored.target_channel_mode === "other")) {
      return {
        target_channel_mode: stored.target_channel_mode,
        target_channel: String(stored.target_channel ?? "").slice(0, TARGET_CHANNEL_MAX),
      };
    }
  } catch {
    /* Private mode, blocked storage or a damaged value: start from the connected channel. */
  }
  return { ...DEFAULT_TARGET_CHANNEL };
}

export function rememberTargetChannel(choice: TargetChannelChoice): void {
  try {
    localStorage.setItem(
      KEY,
      JSON.stringify({ target_channel_mode: choice.target_channel_mode, target_channel: choice.target_channel.trim() }),
    );
  } catch {
    /* Remembering the choice is a convenience; the form works without it. */
  }
}

/** What the request carries: "" for the connected channel, else the other channel's name. */
export function targetChannelValue(choice: Partial<TargetChannelChoice>): string {
  return choice.target_channel_mode === "other" ? String(choice.target_channel ?? "").trim() : "";
}

/** Why a generate action cannot run while "Another channel" has no name, or null when it can. */
export function targetChannelBlocker(choice: Partial<TargetChannelChoice>): string | null {
  // Without a name the run would quietly use the connected channel's history.
  return choice.target_channel_mode === "other" && !String(choice.target_channel ?? "").trim()
    ? "Name the channel this video is for, or choose your connected channel."
    : null;
}

/**
 * The choice a saved package was written with, read from its brief, so
 * "write it again" asks for the same channel. A run that recorded no other
 * channel is for the connected one.
 */
export function targetChannelOfBrief(
  brief: Pick<CreatorBrief, "channel_scope" | "target_channel"> | null | undefined,
): TargetChannelChoice {
  const target = String(brief?.target_channel ?? "").trim().slice(0, TARGET_CHANNEL_MAX);
  return String(brief?.channel_scope ?? "").trim().toLowerCase() === "other" && target
    ? { target_channel_mode: "other", target_channel: target }
    : { ...DEFAULT_TARGET_CHANNEL };
}

/** `generation_trace.channel_history`: whose history a package was written against, as the run recorded it. */
export interface ChannelHistoryTrace {
  scope?: "connected" | "other" | "none_connected" | string;
  /** True only when the connected channel's history was the one consulted. */
  applied?: boolean;
  target_channel?: string;
  channel_title?: string;
  channel_id?: string;
  /** One line for the page, e.g. "Channel history: not applied (other channel: Name)". */
  label?: string;
  reason?: string;
  /** The personalization block's status, e.g. "other_channel_not_applied". */
  evidence_status?: string | null;
}

export interface ChannelScopeNote {
  applied: boolean;
  text: string;
  /** Why, in the run's own words; "" when it gave none. */
  detail: string;
}

const SCOPES = new Set(["connected", "other", "none_connected"]);

/**
 * Whether the connected channel's history went into a result, in one line.
 * The run's own line (`generation_trace.channel_history.label` and `reason`)
 * is used when it saved one: it names the channel as it was when the package
 * was written. Otherwise the line is built from `creator_brief.channel_scope`.
 * Null for a run saved before the tool asked which channel a video was for,
 * and for a scope this build does not know.
 */
export function channelScopeNote(
  brief: Pick<CreatorBrief, "channel_scope" | "target_channel" | "channel_title"> | null | undefined,
  connectedTitle?: string | null,
  trace?: ChannelHistoryTrace | null,
): ChannelScopeNote | null {
  const scope = String(trace?.scope ?? brief?.channel_scope ?? "").trim().toLowerCase();
  if (!SCOPES.has(scope)) return null;
  const label = String(trace?.label ?? "").trim().replace(/[.\s]+$/, "");
  const reason = String(trace?.reason ?? "").trim();
  // Only "connected" is ever applied; a label cannot turn another scope into one.
  const applied = scope === "connected" && trace?.applied !== false;
  if (label) return { applied, text: label, detail: reason };

  const target = String(brief?.target_channel ?? "").trim();
  const saved = String(brief?.channel_title ?? "").trim();
  const connected = String(connectedTitle ?? "").trim();
  if (scope === "connected") {
    return { applied, text: `Channel history: applied (${saved || connected || target || "your connected channel"})`, detail: reason };
  }
  if (scope === "other") {
    return {
      applied: false,
      text: `Channel history: not applied: this video is for ${target || saved || "another channel"}, and this tool only has history for ${connected || "your connected channel"}`,
      detail: reason,
    };
  }
  return {
    applied: false,
    text: "Channel history: not applied: no channel is connected, so this tool has no history to use",
    detail: reason,
  };
}

export interface RunChannelChip {
  label: string;
  /** What the chip means, for its tooltip. */
  title: string;
  other: boolean;
}

/**
 * The small channel chip on a History row, when the row says which channel
 * the package was written for.
 *
 * Read from exactly the three keys `history_runs` sends on each row, each
 * null when the saved brief did not say: `target_channel` (the creator's own
 * wording, null for the connected channel), `channel_scope` ("connected",
 * "other" or "none_connected") and `channel_title` (the connected channel's
 * title, or the creator's wording for another channel). Null when the row
 * names no channel (a package saved before the brief said, or one written
 * with no channel connected), so no chip is guessed.
 */
export function runChannelChip(
  run: { target_channel?: unknown; channel_scope?: unknown; channel_title?: unknown } | null | undefined,
): RunChannelChip | null {
  const scope = String(run?.channel_scope ?? "").trim().toLowerCase();
  const target = typeof run?.target_channel === "string" ? run.target_channel.trim() : "";
  const title = typeof run?.channel_title === "string" ? run.channel_title.trim() : "";
  // A row with a named target and no scope is another channel: "" is how the connected one is sent.
  if (scope === "other" || (!scope && target)) {
    return {
      label: `For ${target || title || "another channel"}`,
      title: "Written for another channel: the connected channel's history was not applied.",
      other: true,
    };
  }
  if (scope === "connected" && (title || target)) {
    return { label: `For ${title || target}`, title: "Written for the connected channel.", other: false };
  }
  return null;
}
