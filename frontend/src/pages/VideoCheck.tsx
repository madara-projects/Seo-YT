import { useState, type FormEvent } from "react";
import { Link2, Loader2, SearchCheck } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { EvidenceChip } from "@/components/common/EvidenceChip";
import { PageHeader } from "@/components/common/PageHeader";
import { Panel } from "@/components/common/Panel";
import { CardSkeleton, EmptyState, ErrorState } from "@/components/common/States";
import { VideoCheckReport } from "@/components/video-check/VideoCheckReport";
import { ApiError, apiRequestId } from "@/api/client";
import { useLatestVideoCheck, useVideoCheck } from "@/hooks/useVideoCheck";
import { videoCheckCanRetry, videoCheckErrorMessage } from "@/lib/videoCheckFormat";

const INPUT_ID = "video-check-url";
const HINT_ID = "video-check-url-hint";
const NOTE_ID = "video-check-url-note";

/**
 * Video check: reads one published video's public data and sets its title,
 * description, tags and settings beside YouTube's own rules and guidance.
 *
 * A check spends a few YouTube Data API quota units, so it only ever runs
 * from the button: never on load, never on a timer, never as a retry. The
 * page states what public data shows and names what it cannot; it gives no
 * grade and no forecast.
 */
export default function VideoCheckPage() {
  const check = useVideoCheck();
  // Read from the mutation cache, so a check started before the page was left
  // is found again on return instead of being run (and paid for) a second time.
  const latest = useLatestVideoCheck();
  const [value, setValue] = useState(() => latest?.variables ?? "");

  const trimmed = value.trim();
  const inFlight = latest?.status === "pending";
  const failed = latest?.status === "error";
  const rejected = failed && latest.error instanceof ApiError && latest.error.status === 422;
  const lastSubmitted = latest?.variables ?? "";
  // One line that is always mounted, so a screen reader hears the check start
  // and its report arrive. A failure is announced by the error itself (an alert).
  const findingCount = latest?.status === "success" && Array.isArray(latest.data?.findings) ? latest.data.findings.length : null;
  const liveStatus = inFlight
    ? "Checking the video."
    : findingCount !== null
      ? `The report is ready: ${findingCount === 0 ? "no findings" : findingCount === 1 ? "1 finding" : `${findingCount} findings`}.`
      : "";

  const run = (url: string) => {
    if (!url || inFlight) return;
    check.mutate(url);
  };

  const submit = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    run(trimmed);
  };

  return (
    <div className="mx-auto w-full max-w-page animate-fade-up">
      <PageHeader
        eyebrow="Research lab"
        icon={SearchCheck}
        title="Video check"
        description="Read a published video's public data against YouTube's own rules and guidance for its title, description, tags and settings. Public data cannot show why a video did or did not get views."
      />

      <p role="status" aria-live="polite" className="sr-only" data-testid="video-check-live">
        {liveStatus}
      </p>

      <div className="space-y-5">
        <Panel
          icon={Link2}
          title="Video to check"
          aside={<EvidenceChip tone="info">Public data only</EvidenceChip>}
        >
          <form onSubmit={submit} noValidate className="space-y-3">
            <Label htmlFor={INPUT_ID}>YouTube link or video ID</Label>
            <div className="flex flex-col gap-3 sm:flex-row">
              <Input
                id={INPUT_ID}
                name="url"
                type="text"
                inputMode="url"
                value={value}
                onChange={(event) => setValue(event.target.value)}
                placeholder="https://youtube.com/shorts/…"
                maxLength={500}
                autoComplete="off"
                autoCapitalize="none"
                spellCheck={false}
                aria-describedby={`${HINT_ID} ${NOTE_ID}`}
                aria-invalid={rejected && trimmed === lastSubmitted ? true : undefined}
                className="text-[0.9375rem] sm:flex-1"
              />
              <Button type="submit" variant="gradient" disabled={inFlight || !trimmed} className="shrink-0">
                {inFlight ? <Loader2 className="animate-spin" aria-hidden="true" /> : <SearchCheck aria-hidden="true" />}
                Check video
              </Button>
            </div>
            <p id={HINT_ID} className="text-xs leading-relaxed text-muted-foreground">
              For example https://youtube.com/shorts/… or the 11-character video ID.
            </p>
            <p id={NOTE_ID} className="text-xs leading-relaxed text-muted-foreground">
              Uses public YouTube data only (a few quota units). Read-only: nothing on YouTube is changed.
            </p>
          </form>
        </Panel>

        {inFlight ? (
          <Panel title="Checking the video">
            <div className="space-y-4">
              <p className="text-[0.8125rem] leading-relaxed text-muted-foreground">
                Reading the video's public data…
              </p>
              <CardSkeleton rows={4} />
            </div>
          </Panel>
        ) : failed ? (
          <ErrorState
            message={videoCheckErrorMessage(latest.error)}
            requestId={apiRequestId(latest.error)}
            onRetry={videoCheckCanRetry(latest.error) && lastSubmitted ? () => run(lastSubmitted) : undefined}
          />
        ) : latest?.status === "success" && latest.data ? (
          <VideoCheckReport report={latest.data} />
        ) : (
          <EmptyState
            icon={SearchCheck}
            title="Paste a published video's link"
            description="Works for any public YouTube video or Short, yours or not. It reads public data only."
          />
        )}
      </div>
    </div>
  );
}
