import { ArrowUpRight, ClipboardList } from "lucide-react";
import { CopyButton } from "@/components/common/CopyButton";
import { EvidenceChip } from "@/components/common/EvidenceChip";
import { Panel } from "@/components/common/Panel";
import { cn } from "@/lib/utils";
import { LEAD_ITEM_ID, checklistGroups, checklistText, type ChecklistStatus } from "@/lib/uploadChecklist";

const MARK: Record<ChecklistStatus, string> = {
  action: "border-tone-bad-border bg-tone-bad-bg",
  check: "border-tone-warn-border bg-tone-warn-bg",
  ok: "border-border bg-elevated",
  info: "border-border bg-elevated",
};

/**
 * What to do and confirm before uploading, built by the backend from
 * YouTube's own guidance for this package: the things that do matter and
 * that no title or tag can fix. Items that need doing come first. Nothing is
 * shown for a run saved before the checklist existed.
 */
export function UploadChecklist({
  items,
  className,
  headingLevel = 2,
}: {
  items: unknown;
  className?: string;
  headingLevel?: 2 | 3;
}) {
  const groups = checklistGroups(items);
  if (!groups.length) return null;
  const todo = groups
    .filter((group) => group.status === "action" || group.status === "check")
    .reduce((total, group) => total + group.items.length, 0);
  const GroupHeading = headingLevel === 2 ? "h3" : "h4";

  return (
    <Panel
      className={className}
      icon={ClipboardList}
      title="Before you upload"
      description="From YouTube's own guidance, for this package. These are settings and steps in YouTube Studio that the title, description and tags cannot cover."
      headingLevel={headingLevel}
      aside={
        <>
          <EvidenceChip tone={todo ? "warn" : "ok"}>{todo ? `${todo} to do or check` : "Nothing left to do"}</EvidenceChip>
          <CopyButton value={checklistText(items)} label="Copy checklist" successMessage="Checklist copied for your upload notes." />
        </>
      }
      data-testid="upload-checklist"
    >
      <div className="space-y-4">
        {groups.map((group) => (
          <section
            key={group.heading}
            aria-label={group.heading}
            data-testid={group.items[0]?.id === LEAD_ITEM_ID ? "checklist-lead" : `checklist-${group.status}`}
            className="space-y-2"
          >
            <div className="flex flex-wrap items-center gap-2">
              <GroupHeading className="text-xs font-semibold uppercase tracking-[0.12em] text-muted-foreground">
                {group.heading}
              </GroupHeading>
              <EvidenceChip tone={group.tone}>{group.items.length}</EvidenceChip>
            </div>
            <ul className="grid gap-2 md:grid-cols-2">
              {group.items.map((item) => (
                <li
                  key={item.id}
                  data-testid="checklist-item"
                  data-status={item.status}
                  className={cn("space-y-1 rounded-xl border p-3.5", MARK[item.status])}
                >
                  <p className="text-[0.8125rem] font-medium leading-snug text-foreground">{item.label || item.detail}</p>
                  {item.label && item.detail ? (
                    <p className="text-xs leading-relaxed text-muted-foreground">{item.detail}</p>
                  ) : null}
                  {item.sourceUrl ? (
                    <a
                      href={item.sourceUrl}
                      target="_blank"
                      rel="noreferrer"
                      className="inline-flex items-center gap-0.5 text-xs text-brand underline-offset-4 hover:underline"
                    >
                      Source
                      <ArrowUpRight className="size-3" aria-hidden="true" />
                      <span className="sr-only">(opens in a new tab)</span>
                    </a>
                  ) : item.sourceText ? (
                    <p className="text-[0.6875rem] text-muted-foreground">Source: {item.sourceText}</p>
                  ) : null}
                </li>
              ))}
            </ul>
          </section>
        ))}
      </div>
    </Panel>
  );
}
