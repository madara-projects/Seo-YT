import { useId } from "react";
import { AlertTriangle, CircleCheck, CircleDashed, Info, ShieldCheck, XCircle, type LucideIcon } from "lucide-react";
import { EvidenceChip, type EvidenceTone } from "@/components/common/EvidenceChip";
import { cn } from "@/lib/utils";
import {
  CHECK_NAME,
  FIXED_TAGS,
  LEGACY_LABEL,
  gateView,
  modelReviewLine,
  probationKeptText,
  rejectedKindLabel,
  reviewModelLine,
  titleFallbackNote,
  type GateNote,
  type RejectedText,
  type RemovedLabel,
  type RowStatus,
} from "@/lib/gate";
import { tagCountsLabel } from "@/lib/tags";
import type { GenerationQuality, KeywordResearch } from "@/api/types";

const VERDICT_BOX: Partial<Record<string, string>> = {
  RED: "border-tone-bad-border bg-tone-bad-bg",
  YELLOW: "border-tone-warn-border bg-tone-warn-bg",
};

const ROW_ICON: Record<EvidenceTone, { icon: LucideIcon; className: string }> = {
  ok: { icon: CircleCheck, className: "text-tone-ok" },
  warn: { icon: AlertTriangle, className: "text-tone-warn" },
  bad: { icon: XCircle, className: "text-tone-bad" },
  info: { icon: Info, className: "text-tone-info" },
  neutral: { icon: CircleDashed, className: "text-muted-foreground" },
};

const STATUS_TONE: Record<RowStatus, EvidenceTone> = { pass: "ok", warn: "warn", fail: "bad", unknown: "neutral" };

function Row({
  name,
  tone,
  label,
  children,
  testId,
}: {
  name: string;
  tone: EvidenceTone;
  label: string;
  children?: React.ReactNode;
  testId: string;
}) {
  const { icon: Icon, className } = ROW_ICON[tone];
  return (
    <li className="flex gap-2.5" data-testid={testId} data-tone={tone}>
      <Icon className={cn("mt-0.5 size-4 shrink-0", className)} aria-hidden="true" />
      <div className="min-w-0 space-y-0.5">
        <p className="text-[0.8125rem] leading-snug text-foreground">
          <span className="font-semibold">{name}:</span> {label}
        </p>
        {children}
      </div>
    </li>
  );
}

function RejectedList({ items, label }: { items: RejectedText[]; label: string }) {
  return (
    <ul className="space-y-1.5" aria-label={label}>
      {items.map((item, index) => (
        <li key={`${item.kind}-${index}`} className="text-xs leading-relaxed text-muted-foreground">
          <span className="font-medium text-foreground">{rejectedKindLabel(item.kind)}:</span>{" "}
          <q className="break-words text-foreground">{item.text}</q>
          {item.reason ? <span className="block">{item.reason}</span> : null}
        </li>
      ))}
    </ul>
  );
}

/** How many removed tags are listed before the rest fold away. */
const REMOVED_SHOWN = 3;

function RemovedLine({ item }: { item: RemovedLabel }) {
  return (
    <li>
      Removed as off-topic: <span className="break-words font-medium text-foreground">{item.text}</span>
      {item.reason ? <> — {item.reason}</> : null}
    </li>
  );
}

/**
 * Tags and hashtags the model review found off the video's subject. They
 * were dropped, so none is in the package; each is listed with the model's
 * own reason. More than three fold away under a count.
 */
function RemovedOffTopic({ items }: { items: RemovedLabel[] }) {
  if (!items.length) return null;
  const list = (
    <ul className="space-y-0.5" aria-label="Tags and hashtags removed as off-topic">
      {items.map((item) => (
        <RemovedLine key={`${item.kind}-${item.text}`} item={item} />
      ))}
    </ul>
  );
  return (
    <div className="text-xs leading-relaxed text-muted-foreground" data-testid="removed-off-topic">
      {items.length > REMOVED_SHOWN ? (
        <details>
          <summary className="cursor-pointer">
            Removed as off-topic by the model review ({items.length})
          </summary>
          <div className="mt-1">{list}</div>
        </details>
      ) : (
        list
      )}
    </div>
  );
}

function NoteList({ notes, prefix, prefixClass }: { notes: GateNote[]; prefix: string; prefixClass: string }) {
  return (
    <>
      {notes.map((note, index) => (
        <li key={`${prefix}-${index}`}>
          <strong className={cn("font-semibold", prefixClass)}>{prefix}:</strong> {note.text}
        </li>
      ))}
    </>
  );
}

/**
 * The gate's verdict on the whole package: whether the copy is accurate to
 * the script, within YouTube's rules and correctly formatted, in three rows.
 * It is the one place that says whether what follows is safe to upload, and
 * it never implies reach. No verdict never reads as a pass, and a run checked
 * by the older rules says those rules never read the meaning.
 */
export function AccuracyCheck({
  quality,
  trace,
  tags,
  research,
  tinted = true,
  className,
  children,
}: {
  quality: GenerationQuality | undefined;
  /**
   * The run's `generation_trace`, when it has one: how many lines the model
   * review read and refused, and whether the titles were replaced by ones
   * taken from the script.
   */
  trace?: unknown;
  /** The package's tags, so an older run can still show the fixed ones it carries. */
  tags?: string[];
  /** The package's tag rows (`keyword_research`), which tell "not found" from "not checked". */
  research?: KeywordResearch;
  /** A warning or failure tints the whole box; off where the box sits inside a card. */
  tinted?: boolean;
  className?: string;
  /** A closing note on what the check does not cover on this page. */
  children?: React.ReactNode;
}) {
  const view = gateView(quality);
  const failed = view.verdict === "RED";
  const accuracyTone: EvidenceTone =
    view.accuracy.status === "verified"
      ? "ok"
      : view.accuracy.status === "failed"
        ? "bad"
        : view.accuracy.status === "not_verified"
          ? "warn"
          : "neutral";
  const lowerTags = new Set((tags ?? []).map((tag) => tag.trim().toLowerCase()));
  const fixed = view.tags.fixed.length ? view.tags.fixed : FIXED_TAGS.filter((tag) => lowerTags.has(tag));
  const hasNotes = view.issues.length + view.warnings.length + view.infos.length > 0;
  // A GREEN verdict whose accuracy was not verified is not drawn as a clean pass.
  const boxVerdict = view.verdict === "GREEN" && view.accuracy.status === "not_verified" ? "YELLOW" : view.verdict;
  const unquoted = view.accuracy.acceptedWithoutEvidence;
  const reviewLine = modelReviewLine(trace);
  const reviewerLine = reviewModelLine(trace);
  const notVerified = view.accuracy.status === "not_verified";
  const fallbackNote = titleFallbackNote(trace, quality);
  const probationKept = probationKeptText(view.tags.probationKept);
  const titleId = useId();

  return (
    // A named region. Only the headline is a live message (below): with the role
    // on the whole panel a screen reader read every row on each mount.
    <section
      aria-labelledby={titleId}
      data-testid="package-verdict"
      data-verdict={view.verdict || "none"}
      data-rules={view.legacy ? "legacy" : view.checked ? "v3" : "none"}
      className={cn(
        "space-y-3 rounded-2xl border p-3.5 sm:p-4",
        (tinted ? VERDICT_BOX[boxVerdict] : undefined) ?? "border-border bg-card",
        className,
      )}
    >
      <div className="space-y-1.5">
        <div className="flex flex-wrap items-center gap-x-2.5 gap-y-1.5">
          <ShieldCheck className="size-4 shrink-0 text-muted-foreground" aria-hidden="true" />
          <h3 id={titleId} className="text-[0.8125rem] font-semibold text-foreground">
            {CHECK_NAME}
          </h3>
          <EvidenceChip tone={view.chip.tone}>{view.chip.label}</EvidenceChip>
          {view.legacy ? (
            <span className="text-xs text-muted-foreground" data-testid="legacy-rules">
              {LEGACY_LABEL}
            </span>
          ) : null}
        </div>
        <p
          role={failed ? "alert" : "status"}
          data-testid="verdict-headline"
          className="text-[0.8125rem] font-medium leading-relaxed text-foreground"
        >
          {view.headline}
        </p>
        {view.summary ? <p className="text-xs leading-relaxed text-muted-foreground">{view.summary}</p> : null}
      </div>

      {view.checked ? (
        <ul className="space-y-2.5" aria-label="What was checked">
          <Row name="Accuracy to your script" tone={accuracyTone} label={view.accuracy.label} testId="check-accuracy">
            <p
              className="text-xs leading-relaxed text-muted-foreground"
              data-testid="accuracy-detail"
              data-reason={view.accuracy.reasonCode || undefined}
            >
              {view.accuracy.detail}
            </p>
            {reviewLine ? (
              <p className="numeric text-xs leading-relaxed text-muted-foreground" data-testid="model-review-count">
                {reviewLine}
              </p>
            ) : null}
            {reviewerLine ? (
              <p className="text-[0.6875rem] leading-relaxed text-muted-foreground" data-testid="review-model">
                {reviewerLine}
              </p>
            ) : null}
            {view.accuracy.rejected.length ? (
              <RejectedList items={view.accuracy.rejected} label="Texts that failed the accuracy check" />
            ) : null}
            {unquoted.length ? (
              <details className="text-xs leading-relaxed text-muted-foreground" data-testid="accepted-without-evidence">
                <summary className="cursor-pointer">
                  Accepted without a quote from your script ({unquoted.length})
                </summary>
                <p className="mt-1">
                  The model review accepted {unquoted.length === 1 ? "this text" : "these texts"} but quoted no words
                  of your script to back {unquoted.length === 1 ? "it" : "them"}
                  {notVerified
                    ? `, so ${unquoted.length === 1 ? "it counts" : "they count"} as not verified. Read ${unquoted.length === 1 ? "it" : "them"} against your script yourself.`
                    : ". Worth a second look."}
                </p>
                <ul className="mt-1 space-y-0.5" aria-label="Texts accepted without a quote from your script">
                  {unquoted.map((item, index) => (
                    <li key={`${item.kind}-${index}`}>
                      <span className="font-medium text-foreground">{rejectedKindLabel(item.kind)}:</span>{" "}
                      <q className="break-words">{item.text}</q>
                    </li>
                  ))}
                </ul>
              </details>
            ) : null}
            {view.accuracy.keptByCreator.length ? (
              <div className="text-xs leading-relaxed text-muted-foreground" data-testid="kept-by-creator">
                <p className="font-medium text-foreground">Your own thumbnail line, kept</p>
                <ul className="mt-1 space-y-1" aria-label="Your own thumbnail line, kept">
                  {view.accuracy.keptByCreator.map((item, index) => (
                    <li key={`${item.kind}-${index}`}>
                      <q className="break-words">{item.text}</q> — the check raised a concern:{" "}
                      {item.reason.replace(/[.\s]+$/, "")}. It ships as you wrote it; it is your call.
                    </li>
                  ))}
                </ul>
              </div>
            ) : null}
            {view.accuracy.replaced.length ? (
              <details className="text-xs leading-relaxed text-muted-foreground" data-testid="replaced-texts">
                <summary className="cursor-pointer">Refused earlier and replaced ({view.accuracy.replaced.length})</summary>
                <p className="mt-1">
                  The check refused {view.accuracy.replaced.length === 1 ? "this text" : "these texts"} on the way to
                  this package, and the tool replaced {view.accuracy.replaced.length === 1 ? "it" : "them"}.{" "}
                  {view.accuracy.replaced.length === 1 ? "It is not" : "None of them is"} in your package.
                </p>
                <div className="mt-1">
                  <RejectedList items={view.accuracy.replaced} label="Texts refused earlier and replaced" />
                </div>
              </details>
            ) : null}
          </Row>
          <Row
            name="YouTube rules and format"
            tone={STATUS_TONE[view.format.status]}
            label={view.format.label}
            testId="check-format"
          >
            {view.format.notes.length ? (
              <ul className="list-disc space-y-0.5 pl-4 text-xs leading-relaxed text-muted-foreground">
                {view.format.notes.map((note) => (
                  <li key={note}>{note}</li>
                ))}
              </ul>
            ) : (
              <p className="text-xs leading-relaxed text-muted-foreground">
                YouTube&apos;s published limits for the title, description, hashtags and tags, and this tool&apos;s own
                formatting rules.
              </p>
            )}
          </Row>
          <Row
            name="Tags"
            // Tags are information, never a score: the row never celebrates. It fails
            // only for the one tag fault that fails a package (a Short without its fixed tags).
            tone={view.tags.status === "fail" ? "bad" : view.tags.status === "warn" ? "warn" : "neutral"}
            label={tagCountsLabel(view.tags, tags, research)}
            testId="check-tags"
          >
            <p className="text-xs leading-relaxed text-muted-foreground">
              {fixed.length ? (
                <>
                  Your fixed tags: <span className="font-medium text-foreground">{fixed.join(", ")}</span>. They are
                  always kept and never scored.{" "}
                </>
              ) : null}
              &quot;Searched&quot; means YouTube&apos;s search suggestions show viewers typing the tag; it is not search
              volume. &quot;Not found&quot; means the suggestions showed nothing close, and &quot;not checked&quot; means they
              could not be asked.
            </p>
            {view.tags.keptWithoutSuggestion && view.tags.notFound ? (
              <p className="text-xs leading-relaxed text-muted-foreground" data-testid="tags-kept-note">
                {view.tags.notFound === 1 ? "1 tag was" : `${view.tags.notFound} tags were`} kept although YouTube
                suggested nothing for {view.tags.notFound === 1 ? "it" : "them"}, so the Short still has topic tags.
                YouTube says tags play a minimal role, so this decides nothing.
              </p>
            ) : null}
            {probationKept ? (
              <p className="numeric text-xs leading-relaxed text-muted-foreground" data-testid="tags-probation-kept">
                {probationKept}: {view.tags.probationKept === 1 ? "it shares" : "they share"} few words with your
                script, so the review was {view.tags.probationKept === 1 ? "its" : "their"} judge.
              </p>
            ) : null}
            <RemovedOffTopic items={view.removedOffTopic} />
            {view.removedTags.length ? (
              <ul
                className="space-y-0.5 text-xs leading-relaxed text-muted-foreground"
                aria-label="Tags removed by the check"
                data-testid="removed-tags"
              >
                {view.removedTags.map((item) => (
                  <li key={`${item.code}-${item.text}`} data-code={item.code}>
                    <span className="break-words font-medium text-foreground">{item.text}</span> — {item.why}.
                  </li>
                ))}
              </ul>
            ) : null}
          </Row>
        </ul>
      ) : null}

      {fallbackNote ? (
        <p className="text-xs leading-relaxed text-muted-foreground" data-testid="title-fallback-note">
          {fallbackNote}
        </p>
      ) : null}

      {hasNotes ? (
        <ul className="space-y-1 text-[0.8125rem] leading-relaxed text-muted-foreground" aria-label="Notes from the check">
          <NoteList notes={view.issues} prefix="Issue" prefixClass="text-tone-bad" />
          <NoteList notes={view.warnings} prefix="Warning" prefixClass="text-foreground" />
          <NoteList notes={view.infos} prefix="Note" prefixClass="font-medium text-muted-foreground" />
        </ul>
      ) : null}

      {view.removedTitles.length ? (
        <details className="group rounded-xl border border-border/80 bg-card/60 px-3 py-2" data-testid="removed-titles">
          <summary className="cursor-pointer text-xs font-medium text-foreground">
            Titles removed and why ({view.removedTitles.length})
          </summary>
          <div className="mt-2 space-y-1.5">
            <p className="text-xs leading-relaxed text-muted-foreground">
              The check dropped these before choosing the titles above. None of them is in your package.
            </p>
            <RejectedList items={view.removedTitles} label="Titles removed and why" />
          </div>
        </details>
      ) : null}

      {children ? <div className="text-xs leading-relaxed text-muted-foreground">{children}</div> : null}
    </section>
  );
}
