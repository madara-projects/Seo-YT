import { useState } from "react";
import { Link } from "react-router-dom";
import { ChevronDown, Clapperboard, Eye, Link2, Trash2 } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Checkbox } from "@/components/ui/checkbox";
import { Badge } from "@/components/common/Badge";
import { EvidenceChip } from "@/components/common/EvidenceChip";
import { Meter } from "@/components/common/Meter";
import { cn, UNAVAILABLE } from "@/lib/utils";
import { initialOf, toFiniteNumber } from "@/lib/format";
import { roundOpportunity, roundTitleScore, wordingScore } from "@/lib/dashboardFormat";
import { historyDate, runTitle } from "@/lib/historyFormat";
import { runChannelChip } from "@/lib/targetChannel";
import { RunOpportunityInputs } from "./HistoryOpportunityBreakdown";
import type { HistoryRun } from "@/api/historyTypes";

/** Rounded as the Dashboard rounds it; an unmeasured score says so instead of "0". */
function Score({
  label,
  value,
  suffix,
  max,
}: {
  label: string;
  value: number | null;
  suffix: string;
  max: number;
}) {
  return (
    <div className="w-24 space-y-1.5">
      <div className="flex items-baseline justify-between gap-2">
        <p className="text-[0.6875rem] text-muted-foreground">{label}</p>
      </div>
      <p
        className={cn(
          "text-sm",
          value === null ? "text-muted-foreground" : "numeric font-semibold text-foreground",
        )}
      >
        {value === null ? UNAVAILABLE : `${value}${suffix}`}
      </p>
      <Meter value={value} max={max} label={`${label} score`} size="sm" />
    </div>
  );
}

export function HistoryRow({
  run,
  selected,
  isOpen,
  onToggleSelect,
  onOpen,
  onLink,
  onDelete,
}: {
  run: HistoryRun;
  selected: boolean;
  isOpen: boolean;
  onToggleSelect: (checked: boolean) => void;
  onOpen: () => void;
  onLink: () => void;
  onDelete: () => void;
}) {
  const title = runTitle(run);
  const [showInputs, setShowInputs] = useState(false);
  const inputsId = `opportunity-inputs-${run.id}`;
  const isLinked = Boolean(run.linked_youtube_video_id);
  const angle = run.content_angle || run.intent || "General";
  // Written on the AI Shorts page: "View package" opens its Flow prompts, and
  // the badge leads back to the AI Shorts page.
  const aiShorts = run.source_page === "ai_shorts" || Boolean(run.ai_shorts);
  const planId = toFiniteNumber(run.ai_shorts?.plan_id);
  const channel = runChannelChip(run);

  return (
    <article
      data-history-run={run.id}
      data-testid="history-row"
      className={cn(
        // From lg a grid with fixed score and action columns, so every row's
        // scores and buttons line up under the ones above.
        "group relative flex flex-col gap-4 border-b border-border px-4 py-4 transition-colors last:border-b-0 sm:px-5 lg:grid lg:grid-cols-[minmax(0,1fr)_13.25rem_21rem] lg:items-center lg:gap-6",
        selected ? "bg-brand-soft/40" : "hover:bg-accent/40",
        isOpen && "bg-accent/60",
      )}
    >
      {isOpen ? (
        <span className="absolute inset-y-3 left-0 w-1 rounded-r-full bg-brand-gradient" aria-hidden="true" />
      ) : null}

      <div className="flex min-w-0 flex-1 items-start gap-3.5">
        <Checkbox
          checked={selected}
          onCheckedChange={(value) => onToggleSelect(value === true)}
          aria-label={`Select ${title}`}
          className="mt-3"
        />
        <span
          className="grid size-11 shrink-0 place-items-center rounded-xl bg-brand-soft font-display text-base font-semibold text-brand ring-1 ring-inset ring-brand-border"
          aria-hidden="true"
        >
          {aiShorts ? <Clapperboard className="size-5" /> : initialOf(title)}
        </span>
        <div className="min-w-0 flex-1 space-y-1.5">
          <button
            type="button"
            onClick={onOpen}
            title={title}
            className="block max-w-full truncate rounded-md text-left text-[0.9375rem] font-semibold text-foreground transition-colors hover:text-brand focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
          >
            {title}
          </button>
          <div className="flex flex-wrap items-center gap-1.5 text-xs text-muted-foreground">
            <span>{historyDate(run.created_at)}</span>
            <span aria-hidden="true">·</span>
            <span>{angle}</span>
            {run.selected_package_id ? (
              <EvidenceChip tone="ok">Selected package</EvidenceChip>
            ) : aiShorts ? null : (
              // The AI Shorts page records no package choice, so this would always read unknown.
              <EvidenceChip tone="neutral">Selection unknown</EvidenceChip>
            )}
            {isLinked ? <EvidenceChip tone="ok">YouTube linked</EvidenceChip> : null}
            {/* Which channel the package was written for, when the list says so. */}
            {channel ? (
              <span title={channel.title} data-testid="history-row-channel" data-other={channel.other ? "true" : "false"}>
                <EvidenceChip tone={channel.other ? "info" : "neutral"}>{channel.label}</EvidenceChip>
              </span>
            ) : null}
            {aiShorts ? (
              planId !== null && planId > 0 ? (
                <Link
                  to={`/ai-shorts?plan=${planId}`}
                  aria-label={`Open AI Short for ${title}`}
                  title="Open it on the AI Shorts page"
                  className="rounded-md focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
                >
                  <Badge variant="brand">AI Shorts</Badge>
                </Link>
              ) : (
                <Badge variant="brand" title="Written on the AI Shorts page">
                  AI Shorts
                </Badge>
              )
            ) : null}
          </div>
        </div>
      </div>

      <div
        role="group"
        aria-label="Package scores"
        className="flex gap-5 pl-[4.35rem] lg:pl-0"
      >
        <div className="space-y-1">
          <Score label="Opportunity" value={roundOpportunity(run.opportunity_score)} suffix="/100" max={100} />
          <button
            type="button"
            onClick={() => setShowInputs((open) => !open)}
            aria-expanded={showInputs}
            aria-controls={inputsId}
            aria-label={`Score inputs for ${title}`}
            className="inline-flex items-center gap-0.5 rounded-md text-[0.6875rem] font-medium text-brand hover:underline focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
          >
            Score inputs
            <ChevronDown className={cn("size-3 transition-transform", showInputs && "rotate-180")} aria-hidden="true" />
          </button>
        </div>
        <Score label="Title wording" value={roundTitleScore(wordingScore(run))} suffix="/10" max={10} />
      </div>

      <div className="flex shrink-0 flex-wrap gap-1.5 pl-[4.35rem] lg:justify-end lg:pl-0">
        <Button
          size="sm"
          onClick={onOpen}
          title={aiShorts ? "Open its Flow prompts, on-screen text and upload package" : undefined}
        >
          <Eye aria-hidden="true" />
          View package
        </Button>
        <Button size="sm" variant="outline" onClick={onLink}>
          <Link2 aria-hidden="true" />
          {isLinked ? "Change link" : "Link video"}
        </Button>
        <Button size="sm" variant="danger" onClick={onDelete} aria-label={`Delete ${title}`}>
          <Trash2 aria-hidden="true" />
          Delete
        </Button>
      </div>

      {showInputs ? (
        <div className="pl-[4.35rem] lg:col-span-3 lg:pl-0">
          <RunOpportunityInputs runId={run.id} id={inputsId} />
        </div>
      ) : null}
    </article>
  );
}
