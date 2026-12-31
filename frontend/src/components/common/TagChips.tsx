import { Lock } from "lucide-react";
import { cn } from "@/lib/utils";
import {
  TAG_DEMAND_HINT,
  TAG_DEMAND_LABEL,
  TAG_LENGTH_LIMIT,
  PROBATION_TAG_HINT,
  isFixedTag,
  probationTags,
  tagDemandStates,
  youtubeTagLength,
  type TagDemand,
} from "@/lib/tags";
import type { KeywordResearch } from "@/api/types";

const DEMAND_DOT: Record<TagDemand, string> = {
  searched: "bg-tone-ok",
  not_found: "bg-tone-warn",
  not_asked: "bg-muted-foreground/60",
};

/**
 * How much of YouTube's 500-character tag limit the tags use, counted the way
 * YouTube counts it. Information only: filling the limit earns nothing.
 */
export function TagLengthBadge({ tags }: { tags: string[] }) {
  const length = youtubeTagLength(tags);
  const over = length > TAG_LENGTH_LIMIT;
  return (
    <span
      data-testid="tag-length"
      title="YouTube's count: each tag's characters, 1 per separator, and 2 more for a tag with a space. The limit is 500."
      className={cn(
        "numeric inline-flex items-center whitespace-nowrap rounded-md px-1.5 py-0.5 text-[0.6875rem] font-medium leading-4 ring-1 ring-inset",
        over ? "bg-tone-bad-bg text-tone-bad ring-tone-bad-border" : "bg-muted text-muted-foreground ring-border",
      )}
    >
      {length} / {TAG_LENGTH_LIMIT}
      <span className="sr-only"> characters of YouTube&apos;s tag limit{over ? ", over the limit" : ""}</span>
    </span>
  );
}

/**
 * The package's tags as they will be pasted. The owner's fixed tags (yt and
 * shorts) are drawn as fixed: locked, and labelled as theirs. A researched
 * tag says whether YouTube's search suggestions show viewers typing it; a
 * run that recorded no such state shows the tag alone rather than a guess.
 */
export function TagChips({
  tags,
  research,
  emptyLabel,
}: {
  tags: string[];
  research?: KeywordResearch;
  emptyLabel: string;
}) {
  if (!tags.length) return <p className="text-[0.8125rem] text-muted-foreground">{emptyLabel}</p>;
  const states = tagDemandStates(research);
  const onProbation = probationTags(research);
  const fixedTags = tags.filter(isFixedTag);

  return (
    <div className="space-y-2">
      <ul className="flex flex-wrap gap-1.5" aria-label="Video tags">
        {tags.map((tag, index) => {
          const fixed = isFixedTag(tag);
          const state = fixed ? null : (states.get(tag.trim().toLowerCase()) ?? null);
          const probation = !fixed && onProbation.has(tag.trim().toLowerCase());
          const hint = [state ? TAG_DEMAND_HINT[state] : "", probation ? PROBATION_TAG_HINT : ""].filter(Boolean).join(" ");
          return (
            <li
              key={`${tag}-${index}`}
              data-fixed={fixed ? "true" : undefined}
              data-demand={state ?? undefined}
              data-probation={probation ? "true" : undefined}
              title={fixed ? "Your fixed tag: always kept, never scored." : hint || undefined}
              className={cn(
                "inline-flex max-w-full items-center gap-1.5 break-words rounded-lg border px-2.5 py-1 text-xs text-foreground",
                fixed ? "border-dashed border-brand-border bg-brand-soft/50" : "border-border bg-elevated",
              )}
            >
              {fixed ? <Lock className="size-3 shrink-0 text-brand" aria-hidden="true" /> : null}
              <span className="min-w-0 break-words">{tag}</span>
              {fixed ? (
                <span className="text-[0.6875rem] text-muted-foreground">fixed</span>
              ) : state ? (
                <span className="inline-flex items-center gap-1 text-[0.6875rem] text-muted-foreground">
                  <span className={cn("size-1.5 shrink-0 rounded-full", DEMAND_DOT[state])} aria-hidden="true" />
                  {TAG_DEMAND_LABEL[state]}
                </span>
              ) : null}
              {probation ? <span className="text-[0.6875rem] text-muted-foreground">kept after review</span> : null}
            </li>
          );
        })}
      </ul>
      {fixedTags.length || states.size ? (
        <p className="text-[0.6875rem] leading-relaxed text-muted-foreground">
          {fixedTags.length
            ? `${fixedTags.join(" and ")} ${fixedTags.length === 1 ? "is your fixed tag" : "are your fixed tags"}: always kept, never scored. `
            : ""}
          {states.size
            ? "“Searched” means YouTube's search suggestions show viewers typing the tag; it is not search volume."
            : ""}
        </p>
      ) : null}
    </div>
  );
}
