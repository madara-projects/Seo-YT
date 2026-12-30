import { useChannelStatus } from "@/hooks/useSystem";
import { channelScopeNote, type ChannelHistoryTrace } from "@/lib/targetChannel";
import type { CreatorBrief } from "@/api/types";

/**
 * Whether the connected channel's history went into a saved package, as the
 * run recorded it. Render it only for a run that recorded a scope: the
 * connected channel's name is looked up to complete the sentence.
 */
export function ChannelScopeLine({
  brief,
  trace,
}: {
  brief: Pick<CreatorBrief, "channel_scope" | "target_channel" | "channel_title">;
  /** `generation_trace.channel_history`, when the run saved it. */
  trace?: ChannelHistoryTrace | null;
}) {
  const status = useChannelStatus();
  const title = status.data?.connected
    ? String(status.data.channel?.title ?? status.data.latest_sync?.data?.channel?.title ?? "")
    : "";
  const note = channelScopeNote(brief, title, trace);
  if (!note) return null;
  return (
    <p
      className="text-xs leading-relaxed text-muted-foreground"
      data-testid="channel-scope"
      data-applied={note.applied ? "true" : "false"}
    >
      {note.text}.{!note.applied && note.detail ? ` ${note.detail}` : ""}
    </p>
  );
}
