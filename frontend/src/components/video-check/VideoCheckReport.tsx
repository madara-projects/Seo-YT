import { useId } from "react";
import { CircleCheck, Compass, EyeOff, Hourglass, Info, ListChecks, OctagonAlert, TriangleAlert, type LucideIcon } from "lucide-react";
import { EvidenceChip } from "@/components/common/EvidenceChip";
import { Inset, Panel } from "@/components/common/Panel";
import { SectionTitle } from "@/components/common/SectionTitle";
import { UnavailableNote } from "@/components/common/States";
import { historyDate } from "@/lib/historyFormat";
import { UNAVAILABLE, asArray, asObject } from "@/lib/utils";
import {
  AGE_UNAVAILABLE,
  ANALYTICS_READING_ORDER,
  TOO_EARLY_FINDING_ID,
  ageLabel,
  cleanStrings,
  findingSource,
  groupFindings,
  studioAnalyticsUrl,
  textOrUnavailable,
  type FindingGroup,
  type FindingGroupKey,
} from "@/lib/videoCheckFormat";
import type {
  VideoCheckChannel,
  VideoCheckFinding,
  VideoCheckResponse,
  VideoCheckVideo,
} from "@/api/videoCheckTypes";
import { ExternalLink } from "./ExternalLink";
import { VideoSummary } from "./VideoSummary";

const GROUP_ICONS: Record<FindingGroupKey, LucideIcon> = {
  context: Compass,
  problem: OctagonAlert,
  improve: TriangleAlert,
  ok: CircleCheck,
  info: Info,
};

/**
 * The too-early notice. The server sends the same notice as a finding
 * (`too_early`), with the age and its source; that text is shown here when it
 * is present, so the notice appears once and in the server's words.
 */
function TooEarlyBanner({ ageHours, finding }: { ageHours: unknown; finding?: VideoCheckFinding }) {
  const age = ageLabel(ageHours);
  const title = textOrUnavailable(finding?.title, "");
  const detail = textOrUnavailable(finding?.detail, "");
  const source = findingSource(finding?.source);
  return (
    <div role="status" className="flex items-start gap-3 rounded-2xl border border-tone-warn-border bg-tone-warn-bg p-4">
      <span className="grid size-8 shrink-0 place-items-center rounded-lg bg-card/70 text-tone-warn">
        <Hourglass className="size-4" aria-hidden="true" />
      </span>
      <div className="space-y-1 pt-0.5">
        <h2 className="font-display text-base font-semibold leading-snug text-foreground">{title || "Too early to judge"}</h2>
        <p className="whitespace-pre-line text-[0.8125rem] leading-relaxed text-foreground">
          {detail ||
            `${age === AGE_UNAVAILABLE ? "" : `This video is ${age.startsWith("under") ? "" : "only "}${age}. `}YouTube gives no time window after which a Short's result is final, and public counts lag. Check again later and read Analytics in YouTube Studio before drawing conclusions.`}
        </p>
        {source?.kind === "link" ? (
          <p className="text-xs">
            <ExternalLink href={source.href}>Source</ExternalLink>
          </p>
        ) : null}
      </div>
    </div>
  );
}

function Finding({ finding }: { finding: VideoCheckFinding }) {
  const titleId = useId();
  const title = textOrUnavailable(finding.title, "");
  const detail = textOrUnavailable(finding.detail, "");
  const source = findingSource(finding.source);

  return (
    <Inset className="space-y-1.5">
      {title ? (
        <h3 id={titleId} className="text-sm font-semibold leading-snug text-foreground">
          {title}
        </h3>
      ) : null}
      {detail ? (
        <p className="whitespace-pre-line break-words text-[0.8125rem] leading-relaxed text-muted-foreground">
          {detail}
        </p>
      ) : null}
      {source?.kind === "link" ? (
        <p className="text-xs">
          <ExternalLink href={source.href} aria-describedby={title ? titleId : undefined}>
            Source
          </ExternalLink>
        </p>
      ) : source?.kind === "text" ? (
        <p className="break-words text-xs text-muted-foreground">Source: {source.text}</p>
      ) : null}
    </Inset>
  );
}

function FindingGroupSection({ group }: { group: FindingGroup }) {
  const headingId = useId();
  const count = group.findings.length;

  return (
    <section aria-labelledby={headingId}>
      <Panel
        icon={GROUP_ICONS[group.key]}
        iconTone={group.tone}
        title={<span id={headingId}>{group.heading}</span>}
        aside={
          <EvidenceChip tone={group.tone}>
            {count} {count === 1 ? "finding" : "findings"}
          </EvidenceChip>
        }
      >
        <ul className="space-y-3">
          {group.findings.map((finding, index) => (
            <li key={`${finding.id ?? "finding"}-${index}`}>
              <Finding finding={finding} />
            </li>
          ))}
        </ul>
      </Panel>
    </section>
  );
}

function NoFindings() {
  const headingId = useId();
  return (
    <section aria-labelledby={headingId}>
      <Panel icon={ListChecks} iconTone="neutral" title={<span id={headingId}>Findings</span>}>
        <UnavailableNote>The check returned no findings for this video.</UnavailableNote>
      </Panel>
    </section>
  );
}

function Unknowable({ items, videoId }: { items: string[]; videoId: unknown }) {
  const headingId = useId();
  const studioUrl = studioAnalyticsUrl(videoId);

  return (
    <section aria-labelledby={headingId}>
      <Panel
        icon={EyeOff}
        iconTone="neutral"
        title={<span id={headingId}>What public data cannot show</span>}
        description="None of these can be read from outside your channel. They are the signals YouTube names for the Shorts feed, and only YouTube Studio shows them."
        aside={<EvidenceChip tone="neutral">Unavailable from public data</EvidenceChip>}
        contentClassName="space-y-5"
      >
        {items.length ? (
          <ul className="list-disc space-y-1.5 pl-5 text-[0.8125rem] leading-relaxed text-foreground marker:text-muted-foreground">
            {items.map((item, index) => (
              <li key={`${item}-${index}`} className="break-words">
                {item}
              </li>
            ))}
          </ul>
        ) : null}

        {studioUrl ? (
          <p className="text-[0.8125rem] leading-relaxed text-muted-foreground">
            <ExternalLink href={studioUrl}>Open this video's Analytics in YouTube Studio</ExternalLink>
            <span className="block">
              It opens only when you are signed in with access to the channel that owns this video.
            </span>
          </p>
        ) : null}

        <div className="space-y-3 border-t border-border pt-5">
          <SectionTitle>Read them in this order</SectionTitle>
          <ol className="list-decimal space-y-1.5 pl-5 text-[0.8125rem] leading-relaxed text-muted-foreground marker:font-medium marker:text-foreground">
            {ANALYTICS_READING_ORDER.map((step) => (
              <li key={step.metric}>
                <span className="font-medium text-foreground">{step.metric}:</span> {step.meaning}
              </li>
            ))}
          </ol>
          <p className="text-[0.8125rem] leading-relaxed text-muted-foreground">
            YouTube publishes no benchmark for any of these; compare with your own earlier Shorts of the same kind.
          </p>
        </div>
      </Panel>
    </section>
  );
}

/**
 * One check's report: the too-early notice, the video's public facts, the
 * findings by severity, and what only YouTube Studio can show. It describes
 * the video against YouTube's published rules and guidance; it does not say
 * why the video did or did not get views, because public data cannot.
 */
export function VideoCheckReport({ report }: { report: VideoCheckResponse }) {
  const video = asObject(report.video) as VideoCheckVideo;
  const channel = asObject(report.channel) as VideoCheckChannel;
  const tooEarly = report.too_early === true;
  const findings = asArray<VideoCheckFinding>(report.findings);
  // The too-early finding is the banner's own text, so it is not listed a second time below it.
  const earlyFinding = tooEarly
    ? findings.find((finding) => asObject(finding).id === TOO_EARLY_FINDING_ID)
    : undefined;
  const groups = groupFindings(earlyFinding ? findings.filter((finding) => finding !== earlyFinding) : findings);
  const checkedAt = historyDate(report.checked_at);

  return (
    <div className="space-y-5">
      {tooEarly ? <TooEarlyBanner ageHours={video.age_hours} finding={earlyFinding} /> : null}
      <VideoSummary video={video} channel={channel} />
      {groups.length ? groups.map((group) => <FindingGroupSection key={group.key} group={group} />) : <NoFindings />}
      <Unknowable items={cleanStrings(report.unknowable)} videoId={video.id} />
      {checkedAt !== UNAVAILABLE ? (
        <p className="text-xs text-muted-foreground" data-testid="checked-at">
          Checked {checkedAt}
          {report.cached === true
            ? ". This is the report this app kept from that check (it keeps one for up to 15 minutes), so no quota was spent this time."
            : ""}
        </p>
      ) : null}
    </div>
  );
}
