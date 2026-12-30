import { Link } from "react-router-dom";
import {
  Activity,
  ArrowRight,
  Clock,
  Eye,
  GraduationCap,
  History,
  ListVideo,
  TriangleAlert,
  Trophy,
  Users,
  Youtube,
} from "lucide-react";
import { Button } from "@/components/ui/button";
import { channelConnectUrl } from "@/hooks/useSystem";
import { EvidenceChip } from "@/components/common/EvidenceChip";
import { Meter } from "@/components/common/Meter";
import { Inset, Panel } from "@/components/common/Panel";
import { CardSkeleton, UnavailableNote } from "@/components/common/States";
import { asArray, cn, formatNumber } from "@/lib/utils";
import { labelText } from "@/lib/linkedVideoFormat";
import { initialOf, relativeTime } from "@/lib/format";
import { historyDate } from "@/lib/historyFormat";
import {
  patternSignalText,
  patternStatusLabel,
  riskTone,
  roundOpportunity,
  SCORES_UNRELATED_TO_VIEWS,
  roundTitleScore,
  titleScoreText,
  wordingScore,
} from "@/lib/dashboardFormat";
import type {
  CohortLearning,
  OwnedPerformance,
  RecentRun,
  RetentionPattern,
  WinningTitle,
} from "@/api/historyTypes";

export function ChannelSnapshot({
  owned,
  channelTitle,
  isConnected,
  reconnectRequired = false,
  syncedAt,
  isPending,
  isError = false,
  className,
}: {
  owned: OwnedPerformance;
  channelTitle: string;
  isConnected: boolean;
  /** A channel is saved but Google refused its sign-in, so nothing is syncing. */
  reconnectRequired?: boolean;
  syncedAt: string | null;
  isPending: boolean;
  /** The summary failed: whether a channel is connected is then unknown. */
  isError?: boolean;
  className?: string;
}) {
  const reconnect = isConnected && reconnectRequired;
  return (
    <Panel
      className={className}
      icon={Youtube}
      iconTone={reconnect ? "warn" : isConnected ? "brand" : "neutral"}
      title="Connected channel"
      aside={
        isError ? (
          <EvidenceChip tone="neutral">Unavailable</EvidenceChip>
        ) : reconnect ? (
          <EvidenceChip tone="warn">Reconnect needed</EvidenceChip>
        ) : (
          <EvidenceChip tone={isConnected ? "ok" : "neutral"}>
            {isConnected ? "Connected" : "Not connected"}
          </EvidenceChip>
        )
      }
    >
      {isPending ? (
        <CardSkeleton rows={2} />
      ) : isError ? (
        <UnavailableNote>Channel status is unavailable because the dashboard summary could not be loaded.</UnavailableNote>
      ) : isConnected ? (
        <div className="space-y-4">
          <div className="flex items-center gap-3.5">
            <span
              className="grid size-12 shrink-0 place-items-center rounded-full bg-brand-gradient p-0.5"
              aria-hidden="true"
            >
              <span className="grid size-full place-items-center rounded-full bg-card font-display text-lg font-semibold text-foreground">
                {initialOf(channelTitle)}
              </span>
            </span>
            <div className="min-w-0">
              <p className="truncate font-display text-lg font-semibold text-foreground">
                {channelTitle}
              </p>
              <p className="text-xs text-muted-foreground">
                Read-only access. This tool never uploads or edits.
              </p>
            </div>
          </div>
          {reconnect ? (
            <p className="flex items-start gap-2 rounded-xl border border-tone-warn-border bg-tone-warn-bg px-3 py-2.5 text-xs leading-relaxed text-foreground">
              <TriangleAlert className="mt-0.5 size-3.5 shrink-0 text-tone-warn" aria-hidden="true" />
              Google refused the saved sign-in, so nothing is syncing. The numbers below are from the
              last sync and are not current.
            </p>
          ) : null}
          <dl className="grid grid-cols-2 gap-2.5">
            {[
              ["Subscribers", formatNumber(owned.subscribers)],
              ["Lifetime views", formatNumber(owned.lifetime_views)],
              ["Linked videos", formatNumber(owned.linked_videos_count)],
              ["Last synced", syncedAt ? `${historyDate(syncedAt)} · ${relativeTime(syncedAt)}` : "Not synced yet"],
            ].map(([label, value]) => (
              <Inset key={label} className="p-3">
                <dt className="text-[0.6875rem] text-muted-foreground">{label}</dt>
                <dd
                  className={cn(
                    "mt-0.5 font-semibold text-foreground",
                    label === "Last synced" ? "text-xs" : "numeric text-sm",
                  )}
                >
                  {value}
                </dd>
              </Inset>
            ))}
          </dl>
          {reconnect ? (
            <div className="flex flex-wrap gap-2">
              <Button variant="gradient" size="sm" asChild>
                <a href={channelConnectUrl("/channel")}>
                  <Youtube aria-hidden="true" />
                  Reconnect channel
                </a>
              </Button>
              <Button variant="ghost" size="sm" asChild>
                <Link to="/channel">
                  Open channel stats
                  <ArrowRight aria-hidden="true" />
                </Link>
              </Button>
            </div>
          ) : (
            <Button variant="soft" size="sm" asChild>
              <Link to="/channel">
                Open channel stats
                <ArrowRight aria-hidden="true" />
              </Link>
            </Button>
          )}
        </div>
      ) : (
        <div className="space-y-4">
          <UnavailableNote>
            No YouTube channel is connected, so real performance data is unavailable. The packaging
            tools work without it.
          </UnavailableNote>
          <ul className="grid grid-cols-2 gap-2">
            {[
              { icon: Eye, label: "28-day views" },
              { icon: Clock, label: "Watch time" },
              { icon: Users, label: "Subscribers" },
              { icon: ListVideo, label: "Per-video counts" },
            ].map(({ icon: Icon, label }) => (
              <li
                key={label}
                className="flex items-center gap-2 rounded-xl border border-dashed border-border px-3 py-2.5 text-xs text-muted-foreground"
              >
                <Icon className="size-3.5 shrink-0 text-brand" aria-hidden="true" />
                {label}
              </li>
            ))}
          </ul>
          <div className="flex flex-wrap gap-2">
            <Button variant="outline" size="sm" asChild>
              <Link to="/settings">Connect in Settings</Link>
            </Button>
            <Button variant="ghost" size="sm" asChild>
              <Link to="/channel">
                See what it unlocks
                <ArrowRight aria-hidden="true" />
              </Link>
            </Button>
          </div>
        </div>
      )}
    </Panel>
  );
}

/**
 * How far learning from published results has come (`/api/learning/cohorts`).
 * Shared by the Dashboard and the Channel page, which frame it differently.
 */
export function LearningPanel({
  data,
  isPending,
  isError,
  title,
  description,
  sampleLabel,
  className,
}: {
  data: CohortLearning | undefined;
  isPending: boolean;
  isError: boolean;
  title: string;
  description: string;
  sampleLabel: string;
  className?: string;
}) {
  // Videos of different formats or languages are not one comparable cohort, so
  // a mixed pool is never shown as one: the largest format and language cohort
  // leads, named, and every cohort is listed with its own count.
  const mixed = data?.cohort_scope === "mixed";
  const cohorts = mixed
    ? asArray<CohortLearning>(data?.cohorts)
        .filter((cohort) => typeof cohort?.sample_size === "number")
        .sort((a, b) => (b.sample_size ?? 0) - (a.sample_size ?? 0))
    : [];
  const lead = mixed ? cohorts[0] : data;
  // Two cohorts of the same size: the one shown first is not the largest alone.
  const leadTied = mixed && cohorts.length > 1 && cohorts[1]?.sample_size === lead?.sample_size;
  // A missing count is unavailable, not zero.
  const sample = typeof lead?.sample_size === "number" ? lead.sample_size : null;
  // Null at the largest tier: there is no next threshold to reach.
  const threshold = typeof lead?.next_threshold === "number" ? lead.next_threshold : null;
  const label = lead?.confidence_label;
  const pattern = patternSignalText(lead?.pattern_signal);
  // What the cohort's videos are compared on, in the backend's words (a Short's window total, or views per covered day).
  const measureLabel = String(lead?.comparison_measure_label ?? "").trim();

  return (
    <Panel
      className={className}
      icon={GraduationCap}
      title={title}
      description={description}
      aside={
        mixed ? (
          <EvidenceChip tone="warn">Mixed formats or languages</EvidenceChip>
        ) : (
          // The label is about sample size only: enough videos is information, not a found pattern.
          <EvidenceChip tone={!label ? "neutral" : data?.learning_allowed ? "info" : "warn"}>
            {label ?? "Unavailable"}
          </EvidenceChip>
        )
      }
    >
      {isPending ? (
        <CardSkeleton rows={2} />
      ) : isError ? (
        <UnavailableNote>Learning status could not be loaded.</UnavailableNote>
      ) : (
        <div className="space-y-4">
          <div className="flex items-end justify-between gap-4">
            <div>
              <p
                className={
                  sample === null
                    ? "text-lg font-medium text-muted-foreground"
                    : "font-display text-4xl font-semibold leading-none tracking-tight text-foreground"
                }
              >
                {formatNumber(sample)}
              </p>
              <p className="mt-1.5 text-xs text-muted-foreground">
                {mixed && lead
                  ? `${sampleLabel} · ${cohortName(lead)}, ${leadTied ? "one of the largest cohorts" : "the largest cohort"}`
                  : sampleLabel}
              </p>
              {mixed && label ? <p className="mt-0.5 text-xs text-muted-foreground">{label}</p> : null}
            </div>
            <div className="text-right">
              {threshold !== null ? (
                <>
                  <p className="numeric text-sm font-semibold text-foreground">{formatNumber(threshold)}</p>
                  <p className="mt-0.5 text-xs text-muted-foreground">Needed for the next sample size</p>
                </>
              ) : sample !== null && lead?.learning_allowed ? (
                <p className="text-xs text-muted-foreground">Largest sample size reached</p>
              ) : null}
            </div>
          </div>
          {sample !== null ? (
            <Meter
              value={sample}
              max={threshold ?? Math.max(sample, 1)}
              label="Comparable videos collected toward the next sample size"
            />
          ) : null}
          {pattern ? (
            <p className="text-[0.8125rem] leading-relaxed text-muted-foreground" data-testid="learning-pattern">
              {pattern}
            </p>
          ) : null}
          {measureLabel ? (
            <p
              className="text-xs leading-relaxed text-muted-foreground"
              data-testid="learning-measure"
              title={lead?.comparison_measure_reason || undefined}
            >
              Compared on: {measureLabel}.
            </p>
          ) : null}
          {mixed ? (
            <div className="space-y-2" data-testid="learning-cohorts">
              <p className="text-[0.8125rem] leading-relaxed text-muted-foreground">
                Your linked videos span more than one format or language, so each is counted on its own
                instead of pooled into one comparison.
              </p>
              {cohorts.length ? (
                <ul className="space-y-1">
                  {cohorts.map((cohort, index) => (
                    <li
                      key={`${cohort.format ?? ""}-${cohort.language ?? ""}-${index}`}
                      className="text-xs leading-relaxed text-muted-foreground"
                    >
                      <span className="font-medium text-foreground">{cohortName(cohort)}</span>
                      {`: ${formatNumber(cohort.sample_size)} ${cohort.sample_size === 1 ? "video" : "videos"}`}
                      {cohort.confidence_label ? ` · ${cohort.confidence_label}` : ""}
                      {cohort.pattern_signal?.status ? ` · ${patternStatusLabel(cohort.pattern_signal)}` : ""}
                    </li>
                  ))}
                </ul>
              ) : (
                <UnavailableNote>The per-format and language counts are unavailable.</UnavailableNote>
              )}
            </div>
          ) : null}
          <p className="text-[0.8125rem] leading-relaxed text-muted-foreground" data-testid="learning-recommendation">
            {/* Below the list of every cohort, the advice names the cohort it is for. */}
            {mixed && lead?.recommendation ? (
              <span className="font-medium text-foreground">{`${cohortName(lead)}: `}</span>
            ) : null}
            {lead?.recommendation ?? "Learning status is unavailable for this window."}
          </p>
        </div>
      )}
    </Panel>
  );
}

/** "YouTube Short · English": the format and language a cohort shares. */
function cohortName(cohort: CohortLearning): string {
  return `${labelText("format", String(cohort.format ?? ""))} · ${labelText("language", String(cohort.language ?? ""))}`;
}

export function RecentPackages({
  runs,
  isPending,
  isError = false,
  className,
}: {
  runs: RecentRun[];
  isPending: boolean;
  isError?: boolean;
  className?: string;
}) {
  return (
    <Panel
      className={className}
      icon={History}
      title="Recent packages"
      aside={
        <Button variant="ghost" size="sm" asChild>
          <Link to="/history">
            View all
            <ArrowRight aria-hidden="true" />
          </Link>
        </Button>
      }
    >
      {isPending ? (
        <CardSkeleton rows={3} />
      ) : isError ? (
        <UnavailableNote>Recent packages are unavailable right now.</UnavailableNote>
      ) : runs.length ? (
        <ul className="-mx-2 space-y-0.5">
          {runs.slice(0, 6).map((run) => (
            <li key={run.id}>
              <Link
                to={`/history?run=${run.id}`}
                className="group flex items-center gap-3 rounded-xl px-2 py-2.5 transition-colors hover:bg-accent focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
              >
                <span
                  className="grid size-9 shrink-0 place-items-center rounded-xl bg-brand-soft font-display text-sm font-semibold text-brand ring-1 ring-inset ring-brand-border"
                  aria-hidden="true"
                >
                  {initialOf(run.title)}
                </span>
                <span className="min-w-0 flex-1">
                  <span className="block truncate text-sm font-medium text-foreground">
                    {run.title || "Untitled package"}
                  </span>
                  <span className="block text-xs text-muted-foreground">
                    {historyDate(run.created_at)}
                  </span>
                </span>
                <span className="hidden shrink-0 gap-5 text-right sm:flex">
                  <span>
                    <span className="numeric block text-sm font-semibold text-foreground">
                      {formatNumber(roundOpportunity(run.opportunity_score))}
                    </span>
                    <span className="block text-[0.6875rem] text-muted-foreground">Opportunity</span>
                  </span>
                  <span>
                    <span className="numeric block text-sm font-semibold text-foreground">
                      {formatNumber(roundTitleScore(wordingScore(run)))}
                    </span>
                    <span className="block text-[0.6875rem] text-muted-foreground">Title</span>
                  </span>
                </span>
                <ArrowRight
                  className="size-4 shrink-0 text-muted-foreground opacity-0 transition-opacity group-hover:opacity-100"
                  aria-hidden="true"
                />
              </Link>
            </li>
          ))}
        </ul>
      ) : (
        <UnavailableNote>
          No saved packages yet. Generate one in Creator and it will appear here.
        </UnavailableNote>
      )}
    </Panel>
  );
}

const RISK_BAR: Record<string, string> = {
  bad: "bg-tone-bad",
  warn: "bg-tone-warn",
  info: "bg-tone-info",
  neutral: "bg-muted-foreground/40",
};

export function RetentionSpread({
  rows,
  isPending,
  isError = false,
  className,
}: {
  rows: RetentionPattern[];
  isPending: boolean;
  isError?: boolean;
  className?: string;
}) {
  const total = rows.reduce((sum, row) => sum + (Number(row.count) || 0), 0);

  return (
    <Panel
      className={className}
      icon={Activity}
      title="Retention risk spread"
      aside={<EvidenceChip tone="warn">Pre-publish</EvidenceChip>}
    >
      {isPending ? (
        <CardSkeleton rows={2} />
      ) : isError ? (
        <UnavailableNote>Retention assessments are unavailable right now.</UnavailableNote>
      ) : rows.length && total > 0 ? (
        <div className="space-y-4">
          <div className="flex h-3 w-full gap-0.5 overflow-hidden rounded-full" aria-hidden="true">
            {rows.map((row) => {
              const risk = String(row.retention_risk ?? "Unknown");
              const share = ((Number(row.count) || 0) / total) * 100;
              return (
                <span
                  key={risk}
                  className={cn("h-full first:rounded-l-full last:rounded-r-full", RISK_BAR[riskTone(risk)])}
                  style={{ width: `${share}%` }}
                />
              );
            })}
          </div>
          <ul className="space-y-2">
            {rows.map((row) => {
              const risk = String(row.retention_risk ?? "Unknown");
              const count = Number(row.count) || 0;
              return (
                <li key={risk} className="flex items-center justify-between gap-2">
                  <EvidenceChip tone={riskTone(risk)}>{risk}</EvidenceChip>
                  <span className="text-xs text-muted-foreground">
                    <span className="numeric font-semibold text-foreground">
                      {formatNumber(count)}
                    </span>{" "}
                    · {Math.round((count / total) * 100)}%
                  </span>
                </li>
              );
            })}
          </ul>
          <p className="text-xs leading-relaxed text-muted-foreground">
            Counts of saved packages by their pre-publish risk assessment. This is not measured
            audience retention.
          </p>
        </div>
      ) : (
        <UnavailableNote>No retention assessments recorded yet.</UnavailableNote>
      )}
    </Panel>
  );
}

export function TopTitles({
  titles,
  rankingNote,
  scoreTrend,
  isPending,
  isError = false,
  className,
}: {
  titles: WinningTitle[];
  /** What the ranking is, in the backend's own words; a built-in sentence stands in when it sends none. */
  rankingNote?: string;
  scoreTrend?: string;
  isPending: boolean;
  isError?: boolean;
  className?: string;
}) {
  return (
    <Panel
      className={className}
      icon={Trophy}
      iconTone="neutral"
      title="Titles by wording score"
      aside={<EvidenceChip tone="warn">Local heuristic</EvidenceChip>}
    >
      {isPending ? (
        <CardSkeleton rows={3} />
      ) : isError ? (
        <UnavailableNote>Scored titles are unavailable right now.</UnavailableNote>
      ) : titles.length ? (
        <div className="space-y-4">
          <ol className="space-y-2">
            {titles.slice(0, 5).map((item, index) => (
              <li
                key={`${item.title}-${index}`}
                className="flex items-center gap-3 rounded-xl border border-border/80 bg-elevated p-3"
              >
                <span
                  className={cn(
                    "grid size-7 shrink-0 place-items-center rounded-full font-display text-xs font-semibold",
                    // No winner's badge: first here only means the heuristic scored the wording highest.
                    "bg-muted text-muted-foreground",
                  )}
                  aria-hidden="true"
                >
                  {index + 1}
                </span>
                <p className="min-w-0 max-w-none flex-1 text-sm text-foreground">{item.title}</p>
                <div className="flex shrink-0 items-center gap-2">
                  <span className="numeric text-xs font-semibold text-foreground">
                    {titleScoreText(wordingScore(item))}
                  </span>
                  {item.opportunity_label ? (
                    <EvidenceChip tone="neutral" className="hidden sm:inline-flex">
                      {item.opportunity_label}
                    </EvidenceChip>
                  ) : null}
                </div>
              </li>
            ))}
          </ol>
          <p className="text-xs leading-relaxed text-muted-foreground" data-testid="title-ranking-note">
            {rankingNote ||
              "Ordered by the title wording heuristic at generation time, not by views or any published result."}{" "}
            {SCORES_UNRELATED_TO_VIEWS}
          </p>
          {scoreTrend ? (
            <p className="rounded-xl border border-dashed border-border px-3.5 py-2.5 text-xs leading-relaxed text-muted-foreground">
              <strong className="font-semibold text-foreground">Score trend:</strong> {scoreTrend}
            </p>
          ) : null}
        </div>
      ) : (
        <UnavailableNote>No scored titles yet.</UnavailableNote>
      )}
    </Panel>
  );
}
