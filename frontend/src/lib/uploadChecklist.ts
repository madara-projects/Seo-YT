import type { EvidenceTone } from "@/components/common/EvidenceChip";
import type { UploadChecklistItem } from "@/api/types";
import { asArray, asObject } from "./utils";

/**
 * The pre-upload checklist the backend builds from YouTube's own guidance:
 * what to do and confirm before uploading, things already fine, and what to
 * read in Analytics afterwards. Items that need doing come first.
 */

export type ChecklistStatus = "action" | "check" | "ok" | "info";

export interface ChecklistEntry {
  id: string;
  label: string;
  status: ChecklistStatus;
  detail: string;
  /** A link to the source, when it is one. */
  sourceUrl: string | null;
  /** A source that is not a link, shown as text. */
  sourceText: string;
}

export interface ChecklistGroup {
  status: ChecklistStatus;
  heading: string;
  tone: EvidenceTone;
  items: ChecklistEntry[];
}

const GROUPS: { status: ChecklistStatus; heading: string; tone: EvidenceTone }[] = [
  { status: "action", heading: "Do before you upload", tone: "bad" },
  { status: "check", heading: "Check yourself", tone: "warn" },
  { status: "ok", heading: "Already fine", tone: "ok" },
  { status: "info", heading: "Good to know", tone: "info" },
];

function statusOf(value: unknown): ChecklistStatus {
  const status = String(value ?? "").trim().toLowerCase();
  // An item with an unknown status is information, never a silent pass.
  return status === "action" || status === "check" || status === "ok" ? status : "info";
}

export function checklistEntries(items: unknown): ChecklistEntry[] {
  return asArray<UploadChecklistItem>(items)
    .map((item, index) => {
      const raw = asObject(item);
      const source = String(raw.source ?? "").trim();
      const isLink = /^https?:\/\//i.test(source);
      return {
        id: String(raw.id ?? "").trim() || `item-${index + 1}`,
        label: String(raw.label ?? "").trim(),
        status: statusOf(raw.status),
        detail: String(raw.detail ?? "").trim(),
        sourceUrl: isLink ? source : null,
        sourceText: isLink ? "" : source,
      };
    })
    .filter((item) => item.label || item.detail);
}

/** The backend's first item: the opening seconds, which it puts ahead of everything because they matter most. */
export const LEAD_ITEM_ID = "first_seconds";

const LEAD_TONE: Record<ChecklistStatus, EvidenceTone> = { action: "bad", check: "warn", ok: "ok", info: "info" };

/**
 * The items in reading order. The backend lists the opening seconds first,
 * whatever their status, then what needs doing, then what is only worth
 * knowing. That first item keeps its place under its own heading; the rest
 * are grouped by status, "action" first. A status with no item has no group.
 */
export function checklistGroups(items: unknown): ChecklistGroup[] {
  const entries = checklistEntries(items);
  const lead = entries[0]?.id === LEAD_ITEM_ID ? entries[0] : null;
  const rest = lead ? entries.slice(1) : entries;
  const groups = GROUPS.map((group) => ({ ...group, items: rest.filter((item) => item.status === group.status) })).filter(
    (group) => group.items.length > 0,
  );
  return lead
    ? [{ status: lead.status, heading: "Start here: this matters most", tone: LEAD_TONE[lead.status], items: [lead] }, ...groups]
    : groups;
}

const TEXT_MARK: Record<ChecklistStatus, string> = { action: "[ ] DO", check: "[ ] CHECK", ok: "[x] OK", info: "NOTE" };

/** The checklist as plain text, for upload notes: one item per line, in the same order as on screen. */
export function checklistText(items: unknown): string {
  return checklistGroups(items)
    .flatMap((group) =>
      group.items.map((item) => {
        const body = [item.label, item.detail].filter(Boolean).join(" — ");
        const source = item.sourceUrl ?? item.sourceText;
        return `${TEXT_MARK[item.status]}: ${body}${source ? ` (${source})` : ""}`;
      }),
    )
    .join("\n");
}
