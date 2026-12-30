import { EvidenceChip } from "@/components/common/EvidenceChip";
import { gateView } from "@/lib/gate";
import type { GenerationQuality } from "@/api/types";

/**
 * The mark beside every control that copies a whole package: shown only for a
 * package that failed its check (RED), with the verdict's own label so the
 * failure is named the same way everywhere. The copy control stays usable;
 * this says the package is not upload-ready next to it. Nothing is drawn for
 * any other verdict.
 */
export function FailedGateChip({ quality, className }: { quality: GenerationQuality | undefined; className?: string }) {
  const view = gateView(quality);
  if (view.verdict !== "RED") return null;
  return (
    <span data-testid="failed-gate-chip" className={className}>
      <EvidenceChip tone="bad" title="Not upload-ready: fix the notes from the check before copying this into YouTube Studio.">
        {view.chip.label}
        <span className="sr-only">: not upload-ready</span>
      </EvidenceChip>
    </span>
  );
}
