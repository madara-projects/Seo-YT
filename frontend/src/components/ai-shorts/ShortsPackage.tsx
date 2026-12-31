import { useId } from "react";
import { FileText, Hash, Package, Tag, Type } from "lucide-react";
import { Badge } from "@/components/common/Badge";
import { CopyButton } from "@/components/common/CopyButton";
import { DescriptionFallbackNote } from "@/components/common/DescriptionFallbackNote";
import { AccuracyCheck } from "@/components/common/AccuracyCheck";
import { FailedGateChip } from "@/components/common/FailedGateChip";
import { gateVerdict } from "@/lib/gate";
import { Panel } from "@/components/common/Panel";
import { TagChips, TagLengthBadge } from "@/components/common/TagChips";
import { UnavailableNote } from "@/components/common/States";
import { titleOptions } from "@/lib/aiShortsFormat";
import { cleanHashtags, cleanTags, hashtagsText, tagsText, uploadBundleText } from "@/lib/packages";
import { descriptionCount, uploadDescriptionOf } from "@/lib/descriptionFooter";
import { ChannelFooter } from "@/components/creator/ChannelFooter";
import { UploadChecklist } from "@/components/creator/UploadChecklist";
import { ChannelScopeLine } from "@/components/history/ChannelScopeLine";
import { asObject, cn } from "@/lib/utils";
import type { AiShortsPlan } from "@/api/aiShortsTypes";

function TagList({ items, emptyLabel }: { items: string[]; emptyLabel: string }) {
  if (!items.length) return <p className="text-[0.8125rem] text-muted-foreground">{emptyLabel}</p>;
  return (
    <ul className="flex flex-wrap gap-1.5">
      {items.map((item, index) => (
        <li
          key={`${item}-${index}`}
          className="max-w-full break-words rounded-lg border border-border bg-elevated px-2.5 py-1 text-xs text-foreground"
        >
          {item}
        </li>
      ))}
    </ul>
  );
}

function FieldHeader({
  icon: Icon,
  label,
  labelId,
  count,
  extra,
  action,
}: {
  icon: React.ElementType;
  label: string;
  labelId?: string;
  count?: string;
  /** A second figure beside the count, such as the tags' YouTube length. */
  extra?: React.ReactNode;
  action?: React.ReactNode;
}) {
  return (
    <div className="flex flex-wrap items-center justify-between gap-2">
      <div className="flex flex-wrap items-center gap-2">
        <Icon className="size-3.5 text-muted-foreground" aria-hidden="true" />
        <span id={labelId} className="text-[0.8125rem] font-medium text-foreground">{label}</span>
        {count ? <Badge variant="neutral" className="numeric">{count}</Badge> : null}
        {extra}
      </div>
      {action}
    </div>
  );
}

/**
 * The Short's title, description, hashtags and tags, ready to copy. The
 * chosen title goes into the bundle, which is the same text the Creator and
 * History copy, so YouTube Studio gets one format wherever it came from. The
 * description is copied with the channel footer from Settings.
 */
export function ShortsPackage({
  plan,
  chosenTitle,
  onChooseTitle,
}: {
  plan: AiShortsPlan;
  /** Index into the title options; the primary title when out of range. */
  chosenTitle: number;
  onChooseTitle: (index: number) => void;
}) {
  const titlesId = useId();
  const pkg = plan.package;
  const titles = titleOptions(plan);
  const chosen = chosenTitle >= 0 && chosenTitle < titles.length ? chosenTitle : 0;
  const title = titles[chosen] ?? "";
  const upload = uploadDescriptionOf(pkg);
  const description = upload.description;
  // Cleaned once, so the tags on screen are exactly the tags that get pasted.
  const tags = cleanTags(pkg?.tags);
  const hashtags = cleanHashtags(pkg?.hashtags);
  const bundle = uploadBundleText({
    title,
    description: upload.uploadDescription,
    tags,
    hashtags,
    checklist: pkg?.upload_checklist,
  });

  const failedGate = gateVerdict(pkg?.generation_quality) === "RED";

  return (
    <Panel
      icon={Package}
      title="Upload package"
      description={
        failedGate
          ? "Failed the accuracy and rules check: fix the notes below before copying any of this into YouTube Studio."
          : "Pick a title, then copy the package into YouTube Studio: all at once, or field by field."
      }
      aside={
        pkg ? (
          <>
            <FailedGateChip quality={pkg.generation_quality} />
            <CopyButton value={bundle} label="Copy upload package" variant={failedGate ? "default" : "gradient"} disabled={!title} />
          </>
        ) : null
      }
      className="@container"
      data-testid="shorts-package"
    >
      {!pkg ? (
        <UnavailableNote>No package was returned for this plan.</UnavailableNote>
      ) : (
        <div className="space-y-6">
          <AccuracyCheck
            quality={pkg.generation_quality}
            trace={pkg.generation_trace}
            tags={tags}
            research={pkg.keyword_research}
            tinted={false}
            className="rounded-xl bg-elevated"
          >
            This package makes no YouTube Data API research (no competitor videos or view counts), so the Opportunity
            Score is unmeasured. Subject tags come from the quote&apos;s meaning and are checked against YouTube&apos;s free
            search suggestions, which show what viewers type, not search volume.
          </AccuracyCheck>
          {pkg.creator_brief?.channel_scope ? (
            <ChannelScopeLine
              brief={pkg.creator_brief}
              trace={asObject(asObject(pkg.generation_trace).channel_history)}
            />
          ) : null}

          <div className="space-y-2.5">
            <FieldHeader
              icon={Type}
              label="Title options"
              labelId={titlesId}
              count={titles.length ? String(titles.length) : undefined}
            />
            {titles.length ? (
              <div role="radiogroup" aria-labelledby={titlesId}>
                <ul className="space-y-2">
                  {titles.map((option, index) => {
                    const checked = index === chosen;
                    return (
                      <li
                        key={option}
                        className={cn(
                          "flex items-start gap-3 rounded-xl border px-3.5 py-2.5 transition-colors",
                          checked
                            ? "border-brand-border bg-brand-soft/50"
                            : "border-border bg-elevated hover:border-foreground/20",
                        )}
                        data-testid="title-option"
                      >
                        <label className="flex min-w-0 flex-1 cursor-pointer items-start gap-3">
                          <input
                            type="radio"
                            name={`ai-shorts-title-${plan.id}`}
                            checked={checked}
                            onChange={() => onChooseTitle(index)}
                            aria-label={index === 0 ? `${option} (primary)` : option}
                            className="mt-1 size-4 shrink-0 cursor-pointer accent-primary focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring"
                          />
                          <span className="min-w-0 space-y-1">
                            <span className="flex flex-wrap items-center gap-1.5">
                              <Badge variant={index === 0 ? "brand" : "neutral"}>
                                {index === 0 ? "Primary" : `Option ${index + 1}`}
                              </Badge>
                              {checked ? <span className="text-[0.6875rem] font-medium text-brand">In the package</span> : null}
                            </span>
                            <span
                              className={cn(
                                "block break-words leading-snug text-foreground",
                                checked ? "font-display text-base font-semibold" : "text-[0.875rem] font-medium",
                              )}
                            >
                              {option}
                            </span>
                            <span className="numeric block text-[0.6875rem] text-muted-foreground">{option.length} chars</span>
                          </span>
                        </label>
                        <CopyButton
                          value={option}
                          label="Copy"
                          size="xs"
                          className="shrink-0"
                          aria-label={`Copy title: ${option}`}
                        />
                      </li>
                    );
                  })}
                </ul>
              </div>
            ) : (
              <UnavailableNote>No title was returned.</UnavailableNote>
            )}
          </div>

          <div className="space-y-2.5">
            <FieldHeader
              icon={FileText}
              label="Description"
              count={description ? descriptionCount(upload) : undefined}
              action={
                description ? <CopyButton value={upload.uploadDescription} label="Copy description" size="xs" /> : null
              }
            />
            {description ? (
              <>
                <p className="select-text whitespace-pre-wrap break-words rounded-xl border border-border bg-elevated p-3.5 text-[0.8125rem] leading-relaxed text-foreground sm:p-4">
                  <span className="block max-w-[80ch]">{description}</span>
                </p>
                <DescriptionFallbackNote trace={pkg.generation_trace} />
                <ChannelFooter upload={upload} />
              </>
            ) : (
              <UnavailableNote>No description was returned.</UnavailableNote>
            )}
          </div>

          <div className="grid gap-5 @xl:grid-cols-2">
            <div className="min-w-0 space-y-2.5">
              <FieldHeader
                icon={Hash}
                label="Hashtags"
                count={String(hashtags.length)}
                action={hashtags.length ? <CopyButton value={hashtagsText(hashtags)} label="Copy hashtags" size="xs" /> : null}
              />
              <TagList items={hashtags} emptyLabel="No hashtags returned." />
            </div>
            <div className="min-w-0 space-y-2.5">
              <FieldHeader
                icon={Tag}
                label="Video tags"
                count={String(tags.length)}
                extra={tags.length ? <TagLengthBadge tags={tags} /> : null}
                action={tags.length ? <CopyButton value={tagsText(tags)} label="Copy tags" size="xs" /> : null}
              />
              <TagChips tags={tags} research={pkg.keyword_research} emptyLabel="No tags returned." />
            </div>
          </div>

          <UploadChecklist items={pkg.upload_checklist} headingLevel={3} className="shadow-none" />
        </div>
      )}
    </Panel>
  );
}
