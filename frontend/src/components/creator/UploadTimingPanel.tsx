import { ArrowUpRight, CalendarClock } from "lucide-react";
import { EvidenceChip } from "@/components/common/EvidenceChip";
import { Inset, Panel } from "@/components/common/Panel";
import { timingView, type TimingView } from "@/lib/uploadTiming";
import type { UploadTiming } from "@/api/types";

/** YouTube's own statement on publish time, with the Help page it comes from. */
function YoutubeStatement({ view }: { view: TimingView }) {
  return (
    <p className="text-xs leading-relaxed text-muted-foreground" data-testid="youtube-statement">
      {view.statement}
      {view.statementSource ? (
        <>
          {" "}
          <a
            href={view.statementSource}
            target="_blank"
            rel="noreferrer"
            className="inline-flex items-center gap-0.5 text-brand underline-offset-4 hover:underline"
          >
            Source
            <ArrowUpRight className="size-3" aria-hidden="true" />
            <span className="sr-only">(opens in a new tab)</span>
          </a>
        </>
      ) : null}
    </p>
  );
}

/** When the channel's viewers are online: a fact about the audience, shown once and never as a slot. */
function AudienceHint({ view }: { view: TimingView }) {
  if (!view.audienceHint) return null;
  return (
    <p className="text-xs leading-relaxed text-muted-foreground" data-testid="audience-hint">
      {view.audienceHint}
    </p>
  );
}

/**
 * Upload timing, shown for what it is. A window is presented only when the
 * backend's test passed on an answer computed with today's method. When the
 * channel's history does not separate posting times (or was not used at all)
 * the panel says why and shows no slot; a saved answer from the older method
 * says so and shows no slot either. YouTube's own statement on publish time
 * closes every state, with its source.
 */
export function UploadTimingPanel({ timing }: { timing: UploadTiming | undefined }) {
  const view = timingView(timing);

  const chip =
    view.kind === "personal" ? (
      // An association in the channel's own history, whatever its confidence.
      <EvidenceChip tone="warn">
        {view.confidence ? `Your history · ${view.confidence} confidence` : "Your history"}
      </EvidenceChip>
    ) : view.kind === "no_pattern" || view.kind === "stale" ? (
      <EvidenceChip tone="neutral">{view.chip}</EvidenceChip>
    ) : (
      <EvidenceChip tone="neutral">Unavailable</EvidenceChip>
    );

  return (
    <Panel
      icon={CalendarClock}
      iconTone={view.kind === "personal" ? "brand" : "neutral"}
      title="Upload timing"
      data-testid="upload-timing-guidance"
      data-timing={view.kind}
      aside={chip}
    >
      {view.kind === "no_pattern" || view.kind === "stale" ? (
        <div className="space-y-2.5">
          <p className="text-[0.8125rem] font-semibold leading-snug text-foreground">{view.heading}</p>
          {view.explanation ? (
            <p className="text-[0.8125rem] leading-relaxed text-muted-foreground" data-testid="timing-explanation">
              {view.explanation}
            </p>
          ) : null}
          <AudienceHint view={view} />
          <YoutubeStatement view={view} />
          <p className="text-xs leading-relaxed text-muted-foreground">Upload when the video is ready.</p>
        </div>
      ) : view.kind === "personal" ? (
        <div className="space-y-2.5">
          <Inset>
            <p className="text-xs text-muted-foreground">Window seen in your channel&apos;s history</p>
            <p className="mt-1 text-[0.8125rem] font-medium text-foreground" data-testid="timing-window">
              {view.window ?? "Unavailable: the window has no timezone"}
            </p>
          </Inset>
          {view.today ? (
            <Inset>
              <p className="text-xs text-muted-foreground">If uploading today</p>
              <p className="mt-1 text-[0.8125rem] font-medium text-foreground">{view.today}</p>
              {view.todayWindow ? <p className="mt-0.5 text-xs text-muted-foreground">Window: {view.todayWindow}</p> : null}
            </Inset>
          ) : null}
          <p className="text-xs leading-relaxed text-muted-foreground">
            <strong className="font-semibold text-foreground">Basis:</strong> {view.basis || "unavailable"}.{" "}
            {view.explanation || "An association in your own uploads, not proof that timing caused the result."}
          </p>
          <AudienceHint view={view} />
          <YoutubeStatement view={view} />
        </div>
      ) : (
        <div className="space-y-2.5">
          <p className="text-[0.8125rem] leading-relaxed text-muted-foreground">
            No timing guidance was returned for this package.
          </p>
          <YoutubeStatement view={view} />
        </div>
      )}
    </Panel>
  );
}
