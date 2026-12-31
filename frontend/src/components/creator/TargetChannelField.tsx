import type { UseFormReturn } from "react-hook-form";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { cn } from "@/lib/utils";
import { useChannelStatus } from "@/hooks/useSystem";
import { TARGET_CHANNEL_MAX, type TargetChannelChoice, type TargetChannelMode } from "@/lib/targetChannel";
import type { CreatorFormValues } from "@/schemas/creator";

/** Keyboard focus on the hidden radio shows on the card that holds it. */
const FOCUS_RING = "has-[:focus-visible]:outline-2 has-[:focus-visible]:outline-offset-2 has-[:focus-visible]:outline-ring";

/**
 * "This video is for": the connected channel, or another one by name. The
 * tool holds history for the connected channel only, so a video for another
 * channel is written without that history, and the control says so before
 * the creator generates anything.
 *
 * Used on every page that writes a package (Creator, Ideas, Demand and AI
 * Shorts). `idPrefix` keeps the radio group and the name field apart when two
 * of them are on screen at once.
 */
export function TargetChannelPicker({
  choice,
  onChange,
  idPrefix = "target-channel",
  error,
  compact = false,
  disabled = false,
  className,
}: {
  choice: TargetChannelChoice;
  onChange: (next: TargetChannelChoice) => void;
  idPrefix?: string;
  /** Shown under the name field in place of its note. */
  error?: string;
  /** A smaller legend and tighter cards, for a control that sits inside another panel. */
  compact?: boolean;
  disabled?: boolean;
  className?: string;
}) {
  const status = useChannelStatus();
  const connected = Boolean(status.data?.connected);
  const title = String(status.data?.channel?.title ?? status.data?.latest_sync?.data?.channel?.title ?? "").trim();
  const other = choice.target_channel_mode === "other";
  const inputId = `${idPrefix}-name`;
  const noteId = `${idPrefix}-note`;

  const connectedLabel = connected ? title || "Your connected channel" : "My connected channel";
  const connectedDetail = status.isPending
    ? "Checking which channel is connected…"
    : connected
      ? "Connected channel: its past videos and titles are used for this package."
      : "No channel is connected yet, so there is no channel history to use.";

  const option = (value: TargetChannelMode, label: string, detail: string) => {
    const checked = choice.target_channel_mode === value;
    return (
      <label
        className={cn(
          "flex min-w-0 flex-col gap-0.5 rounded-2xl border bg-card text-left transition-[border-color,background-color,box-shadow] duration-150",
          compact ? "px-3 py-2.5" : "px-3.5 py-3",
          disabled ? "cursor-not-allowed opacity-60" : "cursor-pointer",
          FOCUS_RING,
          checked ? "border-brand-border bg-brand-soft/60 shadow-card" : "border-border hover:border-foreground/25 hover:bg-accent/40",
        )}
      >
        <input
          type="radio"
          name={`${idPrefix}-mode`}
          value={value}
          checked={checked}
          disabled={disabled}
          onChange={() => onChange({ ...choice, target_channel_mode: value })}
          className="sr-only"
        />
        <span className={cn("break-words font-semibold text-foreground", compact ? "text-[0.8125rem]" : "text-[0.875rem]")}>{label}</span>
        <span className="text-xs leading-snug text-muted-foreground">{detail}</span>
      </label>
    );
  };

  return (
    <fieldset className={cn("min-w-0", compact ? "space-y-2" : "space-y-3", className)} data-testid="target-channel">
      <legend
        className={cn(
          compact
            ? "mb-2 text-[0.8125rem] font-medium leading-none text-foreground"
            : "mb-3 font-display text-base font-semibold tracking-tight text-foreground",
        )}
      >
        This video is for
      </legend>
      <div className={cn("grid", compact ? "gap-2" : "gap-3 sm:grid-cols-2")}>
        {option("connected", connectedLabel, connectedDetail)}
        {option("other", "Another channel", "Written without the connected channel's history or timing.")}
      </div>
      {other ? (
        <div className="space-y-2">
          <Label htmlFor={inputId}>Channel name</Label>
          <Input
            id={inputId}
            value={choice.target_channel}
            onChange={(event) => onChange({ ...choice, target_channel: event.target.value })}
            placeholder="The channel this video will be uploaded to"
            maxLength={TARGET_CHANNEL_MAX}
            autoComplete="off"
            disabled={disabled}
            aria-invalid={Boolean(error)}
            aria-required="true"
            aria-describedby={noteId}
          />
          <p id={noteId} className={cn("text-xs", error ? "font-medium text-tone-bad" : "text-muted-foreground")}>
            {error ??
              (connected && title
                ? `This tool only has history for ${title}, so none of it is applied to this video.`
                : "No channel history is applied to this video.")}
          </p>
        </div>
      ) : null}
    </fieldset>
  );
}

/** The picker bound to the Creator form, where the choice is two of the form's own fields. */
export function TargetChannelField({ form }: { form: UseFormReturn<CreatorFormValues> }) {
  const mode = form.watch("target_channel_mode");
  const name = form.watch("target_channel");
  const error = form.formState.errors.target_channel?.message as string | undefined;
  return (
    <TargetChannelPicker
      idPrefix="target_channel"
      choice={{ target_channel_mode: mode === "other" ? "other" : "connected", target_channel: String(name ?? "") }}
      error={error}
      onChange={(next) => {
        const options = { shouldDirty: true, shouldTouch: true, shouldValidate: true } as const;
        if (next.target_channel_mode !== mode) form.setValue("target_channel_mode", next.target_channel_mode, options);
        if (next.target_channel !== name) form.setValue("target_channel", next.target_channel, options);
      }}
    />
  );
}
