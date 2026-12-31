import { Check, Layers, ShieldAlert } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Badge } from "@/components/common/Badge";
import { CopyButton } from "@/components/common/CopyButton";
import { EvidenceChip } from "@/components/common/EvidenceChip";
import { EmptyState } from "@/components/common/States";
import { cn, displayValue } from "@/lib/utils";
import { titleScoreText } from "@/lib/dashboardFormat";
import { titleCheckChip } from "@/lib/gate";
import { copyValue, misleadingRiskView, thumbnailLineView, type RiskLevel } from "@/lib/packages";
import { ThumbnailMock } from "./ThumbnailMock";
import { ThumbnailNotes } from "./ThumbnailNotes";
import type { PackageOption, SelectionStatus } from "@/api/types";

function Fact({ label, value, note }: { label: string; value: string; note: string }) {
  return (
    <div className="min-w-0 space-y-0.5">
      <p className="text-[0.6875rem] text-muted-foreground">{label}</p>
      <p className="break-words text-[0.8125rem] font-semibold text-foreground">{value}</p>
      <p className="text-[0.65625rem] text-muted-foreground">{note}</p>
    </div>
  );
}

/** A high risk is a warning; a low one is information with its basis; anything else is neutral, never a pass. */
const RISK_STYLES: Record<RiskLevel, { box: string; icon: string }> = {
  high: { box: "border-tone-bad-border bg-tone-bad-bg", icon: "text-tone-bad" },
  low: { box: "border-border bg-elevated", icon: "text-tone-info" },
  unchecked: { box: "border-border bg-muted/40", icon: "text-muted-foreground" },
};

/** The title's style and where that style is mostly seen: one fact when the two say the same thing. */
function surfaceFacts(option: PackageOption): { label: string; value: string; note: string }[] {
  const style = option.packageIntent.trim();
  const seen = option.bestFor.trim();
  const facts: { label: string; value: string; note: string }[] = [];
  if (style && style.toLowerCase() !== seen.toLowerCase()) {
    facts.push({ label: "Title style", value: style, note: "From the title's wording" });
  }
  if (seen) facts.push({ label: "Mostly seen in", value: seen, note: "Where this style is seen, not a forecast" });
  return facts;
}

export function CompareStage({
  options,
  chosenId,
  selectionStatus,
  onSelect,
}: {
  options: PackageOption[];
  /** The explicitly selected option only; none is marked before a choice. */
  chosenId: string | null;
  selectionStatus: SelectionStatus;
  onSelect: (optionId: string) => void;
}) {
  if (!options.length) {
    return (
      <EmptyState
        icon={Layers}
        title="Nothing to compare yet"
        description="Generate a package to create options to compare."
      />
    );
  }

  return (
    <section className="space-y-5" aria-labelledby="compare-heading">
      <div className="flex flex-col gap-3 rounded-2xl border border-border bg-card p-4 shadow-card sm:flex-row sm:items-center sm:justify-between">
        <div className="max-w-2xl space-y-1">
          <h2 id="compare-heading" className="font-display text-base font-semibold text-foreground">
            Package options
          </h2>
          <p className="text-[0.8125rem] leading-relaxed text-muted-foreground">
            The options differ in title and thumbnail text. The wording score and the style labels are
            local heuristics read from the title&apos;s wording: none of them measures or forecasts clicks or views.
          </p>
        </div>
        <EvidenceChip
          tone={selectionStatus === "error" ? "bad" : selectionStatus === "saved" ? "ok" : "neutral"}
        >
          {selectionStatus === "saved"
            ? "Selection saved"
            : selectionStatus === "error"
              ? "Selection not saved"
              : selectionStatus === "saving"
                ? "Saving selection"
                : "Choose to save"}
        </EvidenceChip>
      </div>

      <div className="grid gap-5 md:grid-cols-2 xl:grid-cols-3">
        {options.map((option) => {
          const selected = option.id === chosenId;
          const recordable = option.packageId !== null;
          const quality = titleCheckChip(option.qualityStatus);
          const thumbnailLine = thumbnailLineView(option);
          const risk = misleadingRiskView(option);
          const riskStyle = RISK_STYLES[risk.level];
          return (
            <article
              key={option.id}
              data-testid="package-option-card"
              data-package-id={option.packageId ?? undefined}
              className={cn(
                "group relative flex flex-col overflow-hidden rounded-2xl bg-card shadow-card transition-shadow",
                selected
                  ? "border-gradient shadow-elevated"
                  : "border border-border hover:shadow-elevated",
              )}
            >
              <div className="relative p-3 pb-0">
                <ThumbnailMock text={thumbnailLine.text} />
                <div className="absolute left-5 top-5 flex flex-wrap gap-1.5">
                  <Badge variant="solid" className="bg-black/70 text-white backdrop-blur">
                    {option.label}
                  </Badge>
                  {option.primary ? (
                    <Badge variant="solid" className="bg-white/90 text-black">
                      Primary
                    </Badge>
                  ) : null}
                </div>
                {selected ? (
                  <span
                    className="absolute right-5 top-5 grid size-7 place-items-center rounded-full bg-white text-black shadow-card"
                    aria-hidden="true"
                  >
                    <Check className="size-4" strokeWidth={3} />
                  </span>
                ) : null}
              </div>

              <div className="flex flex-1 flex-col gap-4 p-4">
                <div className="space-y-2">
                  <div className="flex flex-wrap gap-1.5">
                    {/* Gemini's or the fallback's writing: generated, never observed. */}
                    <EvidenceChip tone="warn">{option.source}</EvidenceChip>
                    <EvidenceChip tone={quality.tone}>{quality.label}</EvidenceChip>
                    {recordable ? null : <EvidenceChip tone="neutral">Title only</EvidenceChip>}
                  </div>
                  <h3 className="font-display text-base font-semibold leading-snug text-foreground">
                    {option.title}
                  </h3>
                </div>

                <div className="grid grid-cols-2 gap-3 rounded-xl border border-border/80 bg-elevated p-3">
                  <Fact
                    label="Title wording"
                    value={titleScoreText(option.titleQualityScore)}
                    note="Wording heuristic"
                  />
                  <Fact label="Approach" value={displayValue(option.approach)} note="Generated" />
                  {surfaceFacts(option).map((fact) => (
                    <Fact key={fact.label} label={fact.label} value={fact.value} note={fact.note} />
                  ))}
                </div>

                {/* The backend says what the title does, or sends nothing: then nothing is shown. */}
                {option.whySuggested ? (
                  <div className="space-y-1" data-testid="what-title-does">
                    <p className="text-xs font-medium text-foreground">What this title does</p>
                    <p className="text-[0.8125rem] leading-relaxed text-muted-foreground">
                      {option.whySuggested}
                    </p>
                  </div>
                ) : null}

                <div className="space-y-1">
                  <p className="text-xs font-medium text-foreground">Thumbnail direction</p>
                  <p className="text-[0.8125rem] leading-relaxed text-muted-foreground">
                    {displayValue(option.thumbnailVisual)}
                    {thumbnailLine.suggested ? ` · Text: ${thumbnailLine.text}` : ""}
                    {thumbnailLine.sourceLabel ? ` (${thumbnailLine.sourceLabel})` : ""}
                  </p>
                  {thumbnailLine.suggested ? null : (
                    <p className="text-xs leading-relaxed text-muted-foreground" data-testid="thumbnail-line-none">
                      {thumbnailLine.emptyLabel}
                    </p>
                  )}
                  <ThumbnailNotes option={option} />
                </div>

                <p
                  data-testid="misleading-risk"
                  data-risk={risk.level}
                  className={cn(
                    "mt-auto flex gap-2 rounded-xl border px-3 py-2.5 text-[0.6875rem] leading-relaxed text-foreground",
                    riskStyle.box,
                  )}
                >
                  <ShieldAlert className={cn("mt-px size-3.5 shrink-0", riskStyle.icon)} aria-hidden="true" />
                  <span>{risk.text}</span>
                </p>
              </div>

              <div className="flex gap-2 border-t border-border p-4">
                <CopyButton
                  value={copyValue(option, "title")}
                  label="Copy title"
                  className="flex-1"
                />
                <Button
                  size="sm"
                  variant={selected ? "default" : "outline"}
                  className="flex-1"
                  onClick={() => onSelect(option.id)}
                  data-testid={`select-${option.id}`}
                  aria-pressed={selected}
                  disabled={!recordable}
                  title={recordable ? undefined : "A title-only alternative has no saved package to record."}
                >
                  {selected ? "Selected" : "Select"}
                </Button>
              </div>
            </article>
          );
        })}
      </div>
    </section>
  );
}
