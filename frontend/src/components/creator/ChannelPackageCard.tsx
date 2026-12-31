import { CalendarClock, FileText, Rocket, Tag, Type } from "lucide-react";
import { Badge } from "@/components/common/Badge";
import { CopyButton } from "@/components/common/CopyButton";
import { FailedGateChip } from "@/components/common/FailedGateChip";
import { Panel } from "@/components/common/Panel";
import { SectionTitle } from "@/components/common/SectionTitle";
import { TagLengthBadge } from "@/components/common/TagChips";
import { toFiniteNumber } from "@/lib/format";
import { cleanTags, tagsText } from "@/lib/packages";
import { asArray, asObject, cn, formatNumber } from "@/lib/utils";
import type {
  AnalyzeResponse,
  ChannelPackage,
  ChannelTimingIdeas,
  ChannelTimingSlot,
  ChannelTimingWindow,
} from "@/api/types";

const NOT_MEASURED = "Not measured";
const CELL = "px-3 py-2 align-top";
const HEAD = "px-3 py-2 font-medium";

function text(value: unknown): string {
  return typeof value === "string" ? value.trim() : "";
}

/** Characters as the backend counts them: an emoji is one, where `length` says two. */
function characterCount(value: string): number {
  return Array.from(value).length;
}

/** The non-empty lines of a list, each once. */
function lines(value: unknown): string[] {
  return [...new Set(asArray<unknown>(value).map(text).filter(Boolean))];
}

/** True when the plan holds a time to post at, past uploads to compare, or advice; `{}` holds none. */
function hasTimingPlan(timing: unknown): timing is Partial<ChannelTimingIdeas> {
  const value = asObject(timing);
  return Boolean(
    text(value.verdict) ||
      asArray<unknown>(value.slots).length ||
      asArray<unknown>(value.tested).length ||
      lines(value.plan).length ||
      lines(value.how_to_judge).length,
  );
}

/**
 * True when the package holds something to use: a title, a description, tags
 * or a posting-time plan. Notes alone are not enough, and older saved
 * packages have none of these, or are an empty object.
 */
export function hasChannelPackage(pack: ChannelPackage | null | undefined): pack is ChannelPackage {
  const value = asObject(pack);
  return Boolean(
    text(value.title) ||
      lines(value.titles).length ||
      text(value.description) ||
      cleanTags(value.tags).length ||
      hasTimingPlan(value.timing_ideas),
  );
}

/** Short remarks under a field, in the muted style of the app's other notes. */
function Notes({ items, testId }: { items: string[]; testId: string }) {
  if (!items.length) return null;
  return (
    <ul className="space-y-1 text-xs leading-relaxed text-muted-foreground" data-testid={testId}>
      {items.map((item) => (
        <li key={item}>{item}</li>
      ))}
    </ul>
  );
}

function BulletList({ title, items }: { title: string; items: string[] }) {
  if (!items.length) return null;
  return (
    <div className="space-y-1.5">
      <h4 className="text-[0.8125rem] font-medium text-foreground">{title}</h4>
      <ul className="max-w-prose list-disc space-y-1 pl-5 text-[0.8125rem] leading-relaxed text-muted-foreground">
        {items.map((item) => (
          <li key={item}>{item}</li>
        ))}
      </ul>
    </div>
  );
}

function TitleChoices({ pack }: { pack: ChannelPackage }) {
  const every = lines([pack.title, ...asArray<string>(pack.titles)]);
  const moved = asArray<{ title?: string; reason?: string }>(pack.moved_down).filter((item) => text(item?.title));
  // `titles` holds the moved-down ones too. Each title is shown once: here, or under "Moved down the list".
  const movedTitles = new Set(moved.map((item) => text(item.title)));
  const kept = every.filter((title) => !movedTitles.has(title));
  // Every title was moved down: the first one still leads, with its reason beside it.
  const titles = kept.length ? kept : every.slice(0, 1);
  const reasonOf = (title: string) => text(moved.find((item) => text(item.title) === title)?.reason);
  const movedDown = moved.filter((item) => !titles.includes(text(item.title)));
  const notes = lines(pack.title_notes);
  // `origins` runs parallel to `titles`, so it is matched by title: the list shown may be shorter or reordered.
  const origins = asArray<unknown>(pack.origins);
  const originOf = (title: string) => text(origins[asArray<unknown>(pack.titles).findIndex((item) => text(item) === title)]);
  if (!titles.length && !movedDown.length && !notes.length) return null;

  return (
    <section className="space-y-2.5" aria-label="Title choices">
      <SectionTitle icon={Type}>Title choices</SectionTitle>
      {titles.length ? (
        <ol className="space-y-2" data-testid="channel-titles">
          {titles.map((title, index) => (
            <li
              key={title}
              data-pick={index === 0 ? "true" : undefined}
              className={cn(
                "flex flex-wrap items-center justify-between gap-x-4 gap-y-2 rounded-xl border px-3.5 py-2.5",
                index === 0 ? "border-brand-border bg-brand-soft" : "border-border bg-elevated",
              )}
            >
              <div className="flex min-w-0 flex-1 basis-60 flex-wrap items-center gap-2">
                <span
                  className={cn(
                    "min-w-0 break-words text-foreground",
                    index === 0 ? "text-[0.9375rem] font-semibold leading-snug" : "text-[0.8125rem]",
                  )}
                >
                  {title}
                </span>
                {index === 0 ? <Badge variant="brand">First pick</Badge> : null}
                <Badge variant="neutral" className="numeric">
                  {characterCount(title)} characters
                </Badge>
                {originOf(title) ? (
                  <span className="text-xs text-muted-foreground" data-testid="title-origin">
                    From: {originOf(title)}
                  </span>
                ) : null}
                {reasonOf(title) ? (
                  <span className="basis-full text-xs font-medium text-tone-warn" data-testid="title-reason">
                    Check before you use it: {reasonOf(title)}.
                  </span>
                ) : null}
              </div>
              <CopyButton value={title} label="Copy title" aria-label={`Copy title: ${title}`} />
            </li>
          ))}
        </ol>
      ) : null}
      {movedDown.length ? (
        <div className="space-y-1.5 text-xs leading-relaxed text-muted-foreground" data-testid="channel-moved-down">
          <h4 className="font-medium">Moved down the list</h4>
          <ul className="space-y-1.5">
            {movedDown.map((item, index) => (
              <li key={`${item.title}-${index}`} className="flex flex-wrap items-center justify-between gap-x-4 gap-y-1">
                <span className="min-w-0 flex-1 basis-60 break-words">
                  {text(item.title)}
                  {text(item.reason) ? `: ${text(item.reason)}` : ""}
                </span>
                {/* Still a title the creator may want, so it can be copied from here. */}
                <CopyButton
                  value={text(item.title)}
                  variant="ghost"
                  label="Copy title"
                  aria-label={`Copy title: ${text(item.title)}`}
                />
              </li>
            ))}
          </ul>
        </div>
      ) : null}
      <Notes items={notes} testId="channel-title-notes" />
    </section>
  );
}

function UploadDescription({ pack }: { pack: ChannelPackage }) {
  const description = typeof pack.description === "string" ? pack.description : "";
  const hasText = Boolean(description.trim());
  // What was changed while arranging it: a shortened body, a hashtag left out.
  const notes = lines(pack.description_notes);
  // The sentences taken out of the written text, so the creator can put one back by hand.
  const leftOut = lines(pack.description_left_out);
  if (!hasText && !notes.length && !leftOut.length) return null;
  return (
    <section className="space-y-2.5" aria-label="Description">
      <SectionTitle
        icon={FileText}
        aside={hasText ? <CopyButton value={description} label="Copy description" /> : undefined}
      >
        {hasText ? "Description, ready to paste" : "Description"}
      </SectionTitle>
      {hasText ? (
        /* Focusable, so a long description can be scrolled from the keyboard. */
        <div
          role="group"
          aria-label="Description text"
          tabIndex={0}
          data-testid="channel-description"
          className="max-h-72 overflow-y-auto whitespace-pre-wrap break-words rounded-xl border border-border bg-elevated p-4 text-[0.8125rem] leading-relaxed text-muted-foreground scrollbar-thin"
        >
          {description}
        </div>
      ) : null}
      <Notes items={notes} testId="channel-description-notes" />
      {leftOut.length ? (
        <details className="text-xs leading-relaxed text-muted-foreground" data-testid="channel-description-left-out">
          <summary className="cursor-pointer">Left out of the description ({leftOut.length})</summary>
          <ul className="mt-1 list-disc space-y-1 pl-5" aria-label="Sentences left out of the description">
            {leftOut.map((sentence) => (
              <li key={sentence} className="break-words">
                {sentence}
              </li>
            ))}
          </ul>
        </details>
      ) : null}
    </section>
  );
}

function UploadTags({ pack }: { pack: ChannelPackage }) {
  // One list for the line, the count and the copy, so all three always agree.
  const tags = cleanTags(pack.tags);
  const notes = lines(pack.tag_notes);
  if (!tags.length && !notes.length) return null;
  const line = tagsText(tags);
  return (
    <section className="space-y-2.5" aria-label="Tags">
      <SectionTitle
        icon={Tag}
        aside={
          tags.length ? (
            <div className="flex items-center gap-2">
              <TagLengthBadge tags={tags} />
              <CopyButton value={line} label="Copy tags" />
            </div>
          ) : undefined
        }
      >
        Tags
      </SectionTitle>
      {tags.length ? (
        <p
          className="break-words rounded-xl border border-border bg-elevated p-4 text-[0.8125rem] leading-relaxed text-muted-foreground"
          data-testid="channel-tags"
        >
          {line}
        </p>
      ) : null}
      <Notes items={notes} testId="channel-tag-notes" />
    </section>
  );
}

function PlannedSlots({ slots }: { slots: ChannelTimingSlot[] }) {
  if (!slots.length) return null;
  return (
    <div className="overflow-x-auto rounded-xl border border-border">
      <table className="w-full min-w-120 text-left text-[0.8125rem]" data-testid="channel-slots">
        <caption className="sr-only">Planned posting times</caption>
        <thead>
          <tr className="border-b border-border bg-muted/40 text-[0.6875rem] text-muted-foreground">
            <th scope="col" className={HEAD}>Slot</th>
            <th scope="col" className={HEAD}>Time</th>
            <th scope="col" className={HEAD}>Tried before?</th>
            <th scope="col" className={cn(HEAD, "text-right")}>Videos</th>
            <th scope="col" className={cn(HEAD, "text-right")}>Median views</th>
          </tr>
        </thead>
        <tbody className="divide-y divide-border">
          {slots.map((slot, index) => {
            const videos = toFiniteNumber(slot?.tested_videos) ?? 0;
            // The backend says "tried" or "never tried"; a slot without either is read from its video count.
            const status = text(slot?.status).toLowerCase();
            const tried = status === "tried" || (status !== "never tried" && videos > 0);
            return (
              <tr key={`${slot?.label}-${index}`}>
                <td className={cn(CELL, "text-foreground")}>
                  <span className="font-medium">{text(slot?.label) || `Slot ${index + 1}`}</span>
                  {text(slot?.why) ? (
                    <span className="mt-0.5 block max-w-prose text-xs leading-relaxed text-muted-foreground">
                      {text(slot.why)}
                    </span>
                  ) : null}
                </td>
                <td className={cn(CELL, "numeric whitespace-nowrap text-foreground")}>
                  {text(slot?.time_local) || text(slot?.window) || "Not set"}
                </td>
                <td className={cn(CELL, "whitespace-nowrap text-muted-foreground")}>
                  {tried ? "Tried" : "Never tried"}
                </td>
                <td className={cn(CELL, "numeric text-right text-muted-foreground")}>{formatNumber(videos)}</td>
                <td className={cn(CELL, "numeric whitespace-nowrap text-right text-muted-foreground")}>
                  {formatNumber(slot?.median_views, NOT_MEASURED)}
                </td>
              </tr>
            );
          })}
        </tbody>
      </table>
    </div>
  );
}

function TestedWindows({ windows }: { windows: ChannelTimingWindow[] }) {
  if (!windows.length) return null;
  return (
    <div className="space-y-1.5">
      <h4 className="text-[0.8125rem] font-medium text-foreground">Your past uploads by posting time</h4>
      <div className="overflow-x-auto rounded-xl border border-border">
        <table className="w-full min-w-120 text-left text-[0.8125rem]" data-testid="channel-tested">
          <caption className="sr-only">Your past uploads by posting time</caption>
          <thead>
            <tr className="border-b border-border bg-muted/40 text-[0.6875rem] text-muted-foreground">
              <th scope="col" className={HEAD}>Posted between</th>
              <th scope="col" className={cn(HEAD, "text-right")}>Videos</th>
              <th scope="col" className={cn(HEAD, "text-right")}>Median views</th>
              <th scope="col" className={HEAD}>Best video</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-border">
            {windows.map((row, index) => (
              <tr key={`${row?.window}-${index}`}>
                <td className={cn(CELL, "numeric whitespace-nowrap text-foreground")}>{text(row?.window) || "Not recorded"}</td>
                <td className={cn(CELL, "numeric text-right text-muted-foreground")}>{formatNumber(row?.videos)}</td>
                <td className={cn(CELL, "numeric whitespace-nowrap text-right text-muted-foreground")}>
                  {formatNumber(row?.median_views, NOT_MEASURED)}
                </td>
                <td className={cn(CELL, "text-muted-foreground")}>{text(row?.best_title) || "None yet"}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  );
}

function PostingPlan({ timing }: { timing: Partial<ChannelTimingIdeas> }) {
  const verdict = text(timing.verdict);
  const perDay = toFiniteNumber(timing.uploads_per_day);
  const evidence = toFiniteNumber(timing.evidence_videos);
  const basis = [
    text(timing.timezone) ? `Times are in ${text(timing.timezone)}.` : "",
    perDay !== null && perDay > 0 ? `${formatNumber(perDay)} ${perDay === 1 ? "upload" : "uploads"} a day.` : "",
    evidence !== null ? `Based on ${formatNumber(evidence)} of your past ${evidence === 1 ? "video" : "videos"}.` : "",
  ]
    .filter(Boolean)
    .join(" ");

  return (
    <section className="space-y-3.5" aria-label="Posting-time plan" data-testid="channel-timing">
      <SectionTitle icon={CalendarClock}>Posting-time plan</SectionTitle>
      {verdict ? (
        <p className="max-w-prose text-[0.8125rem] font-medium leading-relaxed text-foreground" data-testid="channel-verdict">
          {verdict}
        </p>
      ) : null}
      <PlannedSlots slots={asArray<ChannelTimingSlot>(timing.slots)} />
      {basis ? <p className="text-xs leading-relaxed text-muted-foreground">{basis}</p> : null}
      <BulletList title="What to do" items={lines(timing.plan)} />
      <BulletList title="How to tell if it worked" items={lines(timing.how_to_judge)} />
      <TestedWindows windows={asArray<ChannelTimingWindow>(timing.tested)} />
    </section>
  );
}

/**
 * The package shaped for one channel: its titles in order, the description
 * and tags as they are pasted, and when to post. Shown above the general
 * package, and only when the run made one; a package saved before this
 * existed renders nothing.
 */
export function ChannelPackageCard({
  pack,
  quality,
}: {
  pack: ChannelPackage | null | undefined;
  /** The run's accuracy check, so a failed package is marked here as it is below. */
  quality?: AnalyzeResponse["generation_quality"];
}) {
  if (!hasChannelPackage(pack)) return null;

  return (
    <Panel
      icon={Rocket}
      title={`Ready for ${text(pack.profile?.name) || "your channel"}`}
      description="Titles, description and tags shaped for this channel. Copy each one into YouTube Studio."
      aside={<FailedGateChip quality={quality} />}
      data-testid="channel-package"
    >
      <div className="space-y-6">
        <TitleChoices pack={pack} />
        <UploadDescription pack={pack} />
        <UploadTags pack={pack} />
        {hasTimingPlan(pack.timing_ideas) ? <PostingPlan timing={pack.timing_ideas} /> : null}
        <Notes items={lines(pack.notes)} testId="channel-notes" />
      </div>
    </Panel>
  );
}
