import { descriptionFallbackNote } from "@/lib/gate";

/**
 * A quiet line under a description that is the creator's own words: the
 * written one was refused and the script's opening (or the exact quote) took
 * its place (`generation_trace.description_fallback`). Nothing is shown for a
 * run where that did not happen, or that has no trace.
 */
export function DescriptionFallbackNote({ trace }: { trace: unknown }) {
  const note = descriptionFallbackNote(trace);
  if (!note) return null;
  return (
    <p className="text-xs leading-relaxed text-muted-foreground" data-testid="description-fallback-note">
      {note}
    </p>
  );
}
