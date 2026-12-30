import type { EvidenceTone } from "@/components/common/EvidenceChip";
import type { GateRejectedText, GenerationQuality } from "@/api/types";
import { humanize } from "./labels";
import { asArray, asObject } from "./utils";

/**
 * The gate's verdict, read for display: the "Accuracy and rules check".
 *
 * The verdict means one thing: the copy is accurate to the script, breaks no
 * YouTube rule and is formatted correctly. It never says anything about
 * views, so nothing here may word it as a quality score or a prediction.
 *
 * A run saved before the accuracy check existed (no `sections`, a
 * `rules_version` that does not start with "v3") only ever had its format
 * checked. It is shown as such rather than dressed up as an accuracy pass.
 */

export const CHECK_NAME = "Accuracy and rules check";

export const LEGACY_LABEL = "Checked with the older format-only rules";

/** The warning the gate adds when the model review could not run. */
export const NOT_VERIFIED_CODE = "claims_not_verified";

/** The notes the gate adds for a tag or a hashtag the model review found off the video's subject (both are dropped). */
export const IRRELEVANT_TAG_CODE = "irrelevant_tag";
export const IRRELEVANT_HASHTAG_CODE = "irrelevant_hashtag";

/**
 * The tag note the gate adds when a tag ships although YouTube's suggestions
 * showed nothing for it (the floor of three topic tags). Not a problem state.
 */
export const KEPT_WITHOUT_SUGGESTION_CODE = "kept_without_search_suggestion";

/**
 * Tag notes for a tag the gate took off the list: one the model review could
 * not read (it was kept only for the review to judge), and one that says
 * something the creator's own restrictions forbid.
 */
export const PROBATION_NOT_REVIEWED_CODE = "probation_tag_not_reviewed";
export const RESTRICTED_TAG_CODE = "restricted_tag";

/** The information note for a thumbnail line the creator wrote, kept although the check raised a concern. */
export const CREATOR_THUMBNAIL_CONCERN_CODE = "creator_thumbnail_text_concern";

/** The gate's reason when the review agreed with the wording and quoted no words of the script for it. */
export const UNQUOTED_REASON_CODE = "supported_without_evidence";

export const GREEN_TEXT = "Accurate to your script and within YouTube's rules. This check cannot predict views.";

export const NOT_VERIFIED_TEXT =
  "The model review did not check this wording against your script. Read the titles, description and thumbnail text against your script yourself.";

/** A GREEN verdict whose accuracy was not verified: the rules passed, and that is all that can be said. */
export const RULES_ONLY_TEXT =
  "No rule is broken, but the model review did not check this wording against your script. Read the titles, description and thumbnail text against it yourself. This check cannot predict views.";

/** The owner's fixed tags: on every Short, never scored, never dropped. */
export const FIXED_TAGS = ["yt", "shorts"] as const;

export type GateSeverity = "error" | "warning" | "info";

export interface GateNote {
  text: string;
  severity: GateSeverity;
  code: string;
  field: string;
}

function noteSeverity(value: unknown, fallback: GateSeverity): GateSeverity {
  const severity = String(value ?? "").trim().toLowerCase();
  if (severity === "error" || severity === "critical" || severity === "issue") return "error";
  if (severity === "warning" || severity === "warn") return "warning";
  if (severity === "info" || severity === "advisory" || severity === "note") return "info";
  return fallback;
}

/**
 * The gate's notes with their own severity. A string, or a note that names no
 * severity, takes the severity of the list it arrived in; a note marked
 * "info" stays information wherever it was listed, so it is never printed as
 * a warning.
 */
export function gateNotes(items: unknown, fallback: GateSeverity): GateNote[] {
  const seen = new Set<string>();
  const notes: GateNote[] = [];
  for (const item of asArray<unknown>(items)) {
    let note: GateNote | null = null;
    if (typeof item === "string") {
      note = { text: item.trim(), severity: fallback, code: "", field: "" };
    } else if (item && typeof item === "object" && !Array.isArray(item)) {
      const raw = item as Record<string, unknown>;
      const code = String(raw.code ?? "").trim();
      const reason = typeof raw.reason === "string" ? raw.reason.trim() : "";
      // The gate's own sentence; else a reason that is a sentence; else the code in
      // plain words. A raw code or the note's JSON is never printed, and a note
      // with nothing to say is dropped below.
      const text =
        String(raw.message ?? "").trim() || sentenceReason(reason) || codeText(code) || codeText(reason);
      note = {
        text,
        severity: noteSeverity(raw.severity, fallback),
        code,
        field: String(raw.field ?? "").trim(),
      };
    }
    if (!note || !note.text) continue;
    const key = `${note.severity}:${note.text}`;
    if (seen.has(key)) continue;
    seen.add(key);
    notes.push(note);
  }
  return notes;
}

export interface GateNotes {
  issues: GateNote[];
  warnings: GateNote[];
  infos: GateNote[];
}

/** The note the refinement step adds when its own score target is missed. */
export const TARGET_NOT_MET_CODE = "quality_target_not_met";

const SCORE_NAMES: Record<string, string> = {
  title_score: "title wording",
  description_score: "description wording",
  tag_score: "tags",
};

/**
 * The score-target note in plain words. The gate's own sentence reads
 * "90/90/90 target not met: tag_score. Manual review required.", which names
 * internal fields; the scores are this tool's wording heuristics, so the
 * note says so and names them from `quality_target.shortfalls`.
 */
function targetNoteText(quality: Pick<GenerationQuality, "quality_target"> | undefined): string {
  const target = asObject(quality?.quality_target);
  const unmeasured = new Set(asArray<unknown>(target.not_measured).map((item) => String(item)));
  const names = asArray<unknown>(target.shortfalls)
    .map((item) => String(item ?? "").trim())
    .filter(Boolean)
    .map((field) => `${SCORE_NAMES[field] ?? humanize(field).toLowerCase()}${unmeasured.has(field) ? " (not measured)" : ""}`);
  const which = names.length ? `: ${names.join(", ")}` : "";
  return `This tool's own wording scores are under its internal target${which}. They are heuristics computed from the wording alone and say nothing about views, so read the copy yourself.`;
}

/** Every note of a verdict, sorted by what it means rather than by the list it came in. */
export function notesBySeverity(
  quality: Pick<GenerationQuality, "issues" | "warnings" | "quality_target"> | undefined,
): GateNotes {
  const all = [...gateNotes(quality?.issues, "error"), ...gateNotes(quality?.warnings, "warning")].map((note) =>
    note.code === TARGET_NOT_MET_CODE ? { ...note, text: targetNoteText(quality) } : note,
  );
  return {
    issues: all.filter((note) => note.severity === "error"),
    warnings: all.filter((note) => note.severity === "warning"),
    infos: all.filter((note) => note.severity === "info"),
  };
}

export type GateVerdict = "GREEN" | "YELLOW" | "RED" | "";

/** The whole package's verdict; an older payload with no verdict but a failed status is RED. */
function wholeCount(value: unknown): number | null {
  return typeof value === "number" && Number.isFinite(value) && value >= 0 ? Math.round(value) : null;
}

function plural(count: number, one: string, many: string): string {
  return `${count} ${count === 1 ? one : many}`;
}

/**
 * The model review's counts, from `generation_trace.fidelity_review`.
 *
 * Today's trace counts the copy that ships apart from everything written:
 * "Model review: read 9 lines that ship, refused 5 of the written ones"
 * (`shipped_items`, and `rejected` over every line the writer produced). A
 * refused line that still ships, which happens only under a failed verdict,
 * is said too (`shipped_rejected`). A trace without the shipped counts gives
 * the older "read 7 lines, refused 2" from `items` / `rejected`.
 *
 * Only for a review that ran and read something: one that was skipped or
 * unavailable read nothing, which the accuracy row already says in words, so
 * no "read 0 lines" is shown for it. "" when there is nothing to say.
 */
export function modelReviewLine(trace: unknown): string {
  const review = asObject(asObject(trace).fidelity_review);
  if (String(review.status ?? "").trim().toLowerCase() !== "reviewed") return "";
  const items = wholeCount(review.items);
  const rejected = wholeCount(review.rejected);
  const shipped = wholeCount(review.shipped_items);
  if (shipped !== null) {
    if (!shipped && !items) return "";
    const read = `Model review: read ${plural(shipped, "line that ships", "lines that ship")}`;
    const stillShips = wholeCount(review.shipped_rejected) ?? 0;
    // Refusals are counted over everything written; a trace without that total has only the shipped count.
    const refused = rejected ?? stillShips;
    const kept = stillShips > 0 && stillShips <= shipped
      ? `; ${stillShips === 1 ? "1 refused line is" : `${stillShips} refused lines are`} still in this package`
      : "";
    return `${read}, refused ${refused} of the written ones${kept}`;
  }
  if (!items) return "";
  const read = `Model review: read ${plural(items, "line", "lines")}`;
  // It cannot have refused more than it read; a count that says so is left out.
  return rejected === null || rejected > items ? read : `${read}, refused ${rejected}`;
}

/**
 * "Reviewed by gemini-x", from `generation_trace.fidelity_review.model`, with
 * the name the provider answered under (`model_version`) when it differs, and
 * how many tags and hashtags the same review read. "" unless a review ran and
 * named its model.
 */
export function reviewModelLine(trace: unknown): string {
  const review = asObject(asObject(trace).fidelity_review);
  if (String(review.status ?? "").trim().toLowerCase() !== "reviewed") return "";
  const model = typeof review.model === "string" ? review.model.trim() : "";
  const version = typeof review.model_version === "string" ? review.model_version.trim() : "";
  const name = model || version;
  if (!name) return "";
  const answered = model && version && version.toLowerCase() !== model.toLowerCase() ? ` (answered as ${version})` : "";
  const tags = wholeCount(review.tags_sent) ?? 0;
  const hashtags = wholeCount(review.hashtags_sent) ?? 0;
  const labels = [tags ? plural(tags, "tag", "tags") : "", hashtags ? plural(hashtags, "hashtag", "hashtags") : ""].filter(Boolean);
  return `Reviewed by ${name}${answered}${labels.length ? `. It also read ${labels.join(" and ")}` : ""}.`;
}

const TITLE_FALLBACK_CAUSE: Record<string, string> = {
  rules_rejected_every_title: "the rules refused every title written for this package",
  review_rejected_every_title: "the model review refused every title written for this package",
};

/**
 * The note for `generation_trace.final_title_fallback`: the titles on the page
 * are not the written ones. "" unless the trace says the fallback was used.
 *
 * `passed` says whether the gate accepted any of the titles taken from the
 * script. When it did not, the note says so instead of vouching for them. A
 * trace saved before `passed` existed is read from the gate: no accepted
 * title at all means those titles were refused too.
 */
export function titleFallbackNote(trace: unknown, quality?: GenerationQuality | undefined): string {
  const fallback = asObject(asObject(trace).final_title_fallback);
  if (fallback.used !== true) return "";
  const cause =
    TITLE_FALLBACK_CAUSE[String(fallback.cause ?? "").trim().toLowerCase()] ?? "every title written for this package was refused";
  const accepted = quality?.accepted_candidates;
  const refusedToo =
    typeof fallback.passed === "boolean" ? !fallback.passed : Array.isArray(accepted) && accepted.length === 0;
  if (refusedToo) {
    return `${cause.charAt(0).toUpperCase()}${cause.slice(1)}, and the titles taken straight from your script did not pass the check either.`;
  }
  return `The titles shown are taken straight from your script, because ${cause}.`;
}

/**
 * Why a written description was refused, as the end of "…was refused (…)".
 * The cause is the gate's own code for the refusal (a rule's, or the model
 * review's verdict). "description_refused" names no reason.
 */
const DESCRIPTION_REFUSAL_CAUSE: Record<string, string> = {
  hypothetical_stated_as_fact: "it stated an imagined event as if it really happened",
  setting_contradicts_source: "it stated a time, weather, season or place that your script does not",
  number_not_in_source: "it gave a number that is not in your script",
  restricted_claim: "it made a claim your brief said to avoid",
  breaking_news_framing: "it framed the video as breaking news, which your script is not",
  contradicts_source: "it contradicted your script",
  contradicted: "it contradicted your script",
  claim_not_in_source: "it made a claim your script does not make",
  unsupported: "it made a claim your script does not make",
  misleading_framing: "it could mislead a viewer about what the video shows",
  misleading: "it could mislead a viewer about what the video shows",
  rules_rejected_description: "the rules refused it",
  review_rejected_description: "the model review refused it",
  invalid_description_characters: "it contained < or >, which YouTube does not allow",
  description_too_long: "it was over YouTube's 5,000-character limit",
  description_refused: "",
};

/**
 * The note for `generation_trace.description_fallback`: the description on
 * the page is the creator's own words, not the written one. "" unless the
 * trace says the replacement was made (`used`).
 */
export function descriptionFallbackNote(trace: unknown): string {
  const fallback = asObject(asObject(trace).description_fallback);
  if (fallback.used !== true) return "";
  const code = String(fallback.cause ?? "").trim().toLowerCase();
  const known = DESCRIPTION_REFUSAL_CAUSE[code];
  // A cause this build does not know is spelled out neutrally rather than guessed at.
  const cause = known ?? (code ? `reason given: ${humanize(code).toLowerCase()}` : "");
  const note = `This description is taken straight from your script, because the written one was refused${cause ? ` (${cause})` : ""}.`;
  return fallback.passed === false ? `${note} It did not pass the check either.` : note;
}

export function gateVerdict(quality: GenerationQuality | undefined): GateVerdict {
  const verdict = String(quality?.verdict ?? "").trim().toUpperCase();
  if (verdict === "GREEN" || verdict === "YELLOW" || verdict === "RED") return verdict;
  return quality?.status === "fail" || quality?.passed === false ? "RED" : "";
}

/** True for a verdict from the accuracy-checking gate (rules v3). */
export function isAccuracyGate(quality: GenerationQuality | undefined): boolean {
  if (!quality) return false;
  if (Object.keys(asObject(quality.sections)).length > 0) return true;
  return String(quality.rules_version ?? "").trim().toLowerCase().startsWith("v3");
}

export interface RejectedText {
  kind: "title" | "description" | "thumbnail" | string;
  text: string;
  reason: string;
  /** True for a text an earlier check of the same run refused and the tool has since replaced: it is not in the package. */
  replaced?: boolean;
  /** True for the creator's own thumbnail line the check raised a concern about: it ships as written and fails nothing. */
  keptByCreator?: boolean;
}

/** A tag or hashtag the model review found off the video's subject, which the gate dropped. */
export interface RemovedLabel {
  kind: "tag" | "hashtag";
  text: string;
  /** The model's reason, as it gave it; "" when the note carried none. */
  reason: string;
}

const KIND_LABEL: Record<string, string> = {
  title: "Title",
  description: "Description",
  thumbnail: "Thumbnail text",
};

export function rejectedKindLabel(kind: string): string {
  return KIND_LABEL[kind] ?? humanize(kind || "text");
}

/**
 * Plain words for the gate's reason codes, used when a rejection carries no
 * sentence of its own. The model review's three verdicts arrive as
 * `contradicts_source`, `claim_not_in_source` and `misleading_framing`; the
 * verdict words themselves are kept for payloads that carry them.
 */
const CODE_TEXT: Record<string, string> = {
  hypothetical_stated_as_fact: "States an imagined event as if it really happened.",
  setting_contradicts_source: "States a time, weather, season or place that your script does not.",
  number_not_in_source: "Gives a number that is not in your script.",
  restricted_claim: "Makes a claim your brief said to avoid.",
  breaking_news_framing: "Frames it as breaking news, which your script is not.",
  contradicts_source: "Contradicts your script.",
  claim_not_in_source: "Makes a claim your script does not make.",
  misleading_framing: "Could mislead a viewer about what the video shows.",
  contradicted: "Contradicts your script.",
  unsupported: "Makes a claim your script does not make.",
  misleading: "Could mislead a viewer about what the video shows.",
  thumbnail_text_rejected: "A thumbnail line does not match your script.",
  no_acceptable_title: "No title passed the check.",
  missing_fixed_shorts_tags: "The fixed tags yt and shorts are missing from the tag list.",
  shorts_hashtag_not_last: "#shorts is not the last hashtag.",
  invalid_title_characters: "The title contains < or >, which YouTube does not allow.",
  invalid_description_characters: "The description contains < or >, which YouTube does not allow.",
  description_too_long: "The description is over YouTube's 5,000-character limit.",
  too_many_hashtags: "There are more than 60 hashtags, so YouTube ignores all of them.",
  tags_over_500_characters: "The tags are over YouTube's 500-character limit.",
  [IRRELEVANT_TAG_CODE]: "A tag was removed because the model review found the video is not about it.",
  [IRRELEVANT_HASHTAG_CODE]: "A hashtag was removed because the model review found the video is not about it.",
  [KEPT_WITHOUT_SUGGESTION_CODE]: "A tag was kept although YouTube suggested nothing for it, so the Short still has topic tags.",
  [PROBATION_NOT_REVIEWED_CODE]: "Removed: the review could not check this tag.",
  [RESTRICTED_TAG_CODE]: "Removed: it says something your own restrictions forbid.",
  [CREATOR_THUMBNAIL_CONCERN_CODE]:
    "You wrote the thumbnail line yourself. The check raised a concern about it, and the line was kept: it is your call.",
  unrelated_tag: "A tag was removed because it is not grounded in your topic.",
  fixed_tags_not_last: "The fixed tags yt and shorts were moved to the end of the tag list.",
  hashtag_not_in_source: "A hashtag was removed because it names nothing in the title, description or script.",
  hashtag_not_established: "A hashtag that joins words was removed because viewers do not already follow or type it.",
  format_hashtag: "A format hashtag was removed: #shorts is the only format label kept.",
  title_paraphrase_unanchored: "A title shares no word with the quote, so only the model review can say whether it carries its meaning.",
  [NOT_VERIFIED_CODE]: "The wording could not be checked against your script.",
};

/**
 * Why the model review did not read the wording, by the gate's reason code
 * (`sections.accuracy.not_verified_reason`): the codes the review itself
 * returns (llm/fidelity_judge), and the gate's own three.
 */
const NOT_VERIFIED_REASON_TEXT: Record<string, string> = {
  provider_not_configured: "No Gemini API key is set up, so the model review could not run.",
  provider_cooling_down: "Gemini is paused after recent errors, so the model review did not run this time.",
  request_budget_exhausted: "This request had already used all the Gemini calls it is allowed, so none was left for the model review.",
  rate_limited: "Gemini refused the model review because it had hit its rate limit or quota.",
  timeout: "Gemini took too long to answer the model review.",
  network_error: "Gemini could not be reached over the network.",
  provider_error: "Gemini returned an error to the model review.",
  output_truncated: "Gemini's answer to the model review was cut off before it finished.",
  content_blocked: "Gemini declined to review this text.",
  malformed_response: "Gemini's answer to the model review could not be read.",
  incomplete_review: "The model review answered for only some of the texts, so the rest were not read.",
  too_many_items: "There were too many titles and thumbnail lines for one model review.",
  item_too_long: "One of the texts is too long for the model review.",
  source_too_long: "Your script is too long for the model review.",
  review_error: "The model review stopped on an error inside this tool.",
  copy_changed_after_review:
    "A title, the description or a thumbnail line was changed after the model review ran, and the new wording was not reviewed.",
  [UNQUOTED_REASON_CODE]: "The model review agreed with the wording but quoted no words of your script to back it.",
  review_answer_unusable: "The model review's answer for part of the wording could not be used, so that part was not read.",
  no_title_passed_the_rules: "No title passed the fixed rules, so there was nothing for the model review to read.",
  no_source: "There was no script to check the wording against.",
  nothing_to_review: "There was no title, description or thumbnail text to review.",
  review_unavailable: "The model review was unavailable.",
  no_review: "No model review ran on this package.",
};

/** The reason codes this page words itself, for tests and for the report of what is covered. */
export const NOT_VERIFIED_REASON_CODES = Object.keys(NOT_VERIFIED_REASON_TEXT);

/**
 * Why the wording was not verified, in plain words. A code this build does
 * not know is spelled out neutrally rather than guessed at; no code gives "".
 */
export function notVerifiedReasonText(code: unknown): string {
  const key = String(code ?? "").trim().toLowerCase();
  if (!key) return "";
  return NOT_VERIFIED_REASON_TEXT[key] ?? `The model review did not read this wording (reason given: ${humanize(key).toLowerCase()}).`;
}

/** A sentence for a reason code this page words itself; "" for any other, so no code is shown as prose. */
export function plainCodeText(code: string): string {
  return CODE_TEXT[code.trim()] ?? "";
}

/** A sentence for a reason code: the known ones in plain words, any other spelled out. */
export function codeText(code: string): string {
  const key = code.trim();
  if (!key) return "";
  return CODE_TEXT[key] ?? `${humanize(key)}.`;
}

function rejectedFromSections(quality: GenerationQuality | undefined): RejectedText[] {
  return asArray<GateRejectedText>(asObject(asObject(quality?.sections).accuracy).rejected)
    .map((item) => {
      const raw = asObject(item);
      return {
        kind: String(raw.kind ?? "title").trim().toLowerCase() || "title",
        text: String(raw.text ?? "").trim(),
        reason: String(raw.reason ?? "").trim() || codeText(String(raw.code ?? "")),
        ...(raw.replaced === true ? { replaced: true } : {}),
        ...(raw.kept_by_creator === true && raw.replaced !== true ? { keptByCreator: true } : {}),
      };
    })
    .filter((item) => item.text);
}

/** A reason that is a sentence of the model's, not a code: codes are one word of letters and underscores. */
function sentenceReason(value: unknown): string {
  const reason = typeof value === "string" ? value.replace(/\s+/g, " ").trim() : "";
  return reason && !/^[a-z][a-z0-9_]*$/i.test(reason) ? reason : "";
}

/**
 * The tags and hashtags the model review found off the video's subject, from
 * the gate's `irrelevant_tag` / `irrelevant_hashtag` notes (each carries the
 * label under `tag` or `hashtag` and the model's sentence under `reason`).
 * The fixed tags and #shorts are never listed: the gate never drops them.
 */
export function removedOffTopic(quality: GenerationQuality | undefined): RemovedLabel[] {
  const removed: RemovedLabel[] = [];
  const seen = new Set<string>();
  const tagNotes = asArray<unknown>(asObject(asObject(quality?.sections).tags).notes);
  for (const item of [...asArray<unknown>(quality?.warnings), ...asArray<unknown>(quality?.issues), ...tagNotes]) {
    const raw = asObject(item);
    const code = String(raw.code ?? "").trim();
    if (code !== IRRELEVANT_TAG_CODE && code !== IRRELEVANT_HASHTAG_CODE) continue;
    const kind = code === IRRELEVANT_TAG_CODE ? "tag" : "hashtag";
    const label = String((kind === "tag" ? raw.tag : raw.hashtag) ?? raw.text ?? "").trim();
    const bare = label.replace(/^[#＃]+/, "").toLowerCase();
    if (!bare || (kind === "tag" ? FIXED_TAGS.some((fixed) => fixed === bare) : bare === "shorts")) continue;
    const key = `${kind}:${bare}`;
    if (seen.has(key)) continue;
    seen.add(key);
    removed.push({ kind, text: kind === "hashtag" ? `#${label.replace(/^[#＃]+/, "")}` : label, reason: sentenceReason(raw.reason) });
  }
  return removed;
}

/** A tag the gate removed for a reason other than being off-topic, with the reason in plain words. */
export interface RemovedTag {
  text: string;
  code: string;
  /** "Removed: the review could not check this tag" and the like, without a full stop. */
  why: string;
}

const REMOVED_TAG_WHY: Record<string, string> = {
  [PROBATION_NOT_REVIEWED_CODE]: "Removed: the review could not check this tag",
  [RESTRICTED_TAG_CODE]: "Removed: it says something your own restrictions forbid",
};

/**
 * The tags the gate removed because the model review could not read them
 * (`probation_tag_not_reviewed`) or because they say something the creator's
 * restrictions forbid (`restricted_tag`). Each note names its tag under
 * `tag`. The fixed tags are never listed: the gate never drops them.
 */
export function removedTags(quality: GenerationQuality | undefined): RemovedTag[] {
  const removed: RemovedTag[] = [];
  const seen = new Set<string>();
  const tagNotes = asArray<unknown>(asObject(asObject(quality?.sections).tags).notes);
  for (const item of [...asArray<unknown>(quality?.warnings), ...asArray<unknown>(quality?.issues), ...tagNotes]) {
    const raw = asObject(item);
    const code = String(raw.code ?? "").trim();
    const why = REMOVED_TAG_WHY[code];
    if (!why) continue;
    const text = String(raw.tag ?? raw.text ?? "").trim();
    const bare = text.toLowerCase();
    if (!bare || FIXED_TAGS.some((fixed) => fixed === bare) || seen.has(bare)) continue;
    seen.add(bare);
    removed.push({ text, code, why });
  }
  return removed;
}

/** "2 kept after the model review read them", for `sections.tags.probation_kept`; "" for none. */
export function probationKeptText(kept: number | null): string {
  if (!kept || kept < 0) return "";
  return kept === 1 ? "1 kept after the model review read it" : `${kept} kept after the model review read them`;
}

/** `rejected_candidates`: `{title, issues: [note]}`, or a bare title on the oldest runs. */
function rejectedCandidates(quality: GenerationQuality | undefined): RejectedText[] {
  return asArray<unknown>(quality?.rejected_candidates)
    .map((item) => {
      if (typeof item === "string") return { kind: "title", text: item.trim(), reason: "" };
      const raw = asObject(item);
      const reasons = gateNotes(raw.issues ?? raw.reasons, "error").map((note) => note.text);
      const own = String(raw.reason ?? raw.message ?? "").trim();
      return {
        kind: "title",
        text: String(raw.title ?? raw.text ?? "").trim(),
        reason: [...new Set([...(own ? [own] : []), ...reasons])].join(" "),
      };
    })
    .filter((item) => item.text);
}

/** `sections.accuracy.accepted_without_evidence`: `{kind, text, note}` rows. */
function acceptedWithoutEvidence(quality: GenerationQuality | undefined): RejectedText[] {
  return asArray<unknown>(asObject(asObject(quality?.sections).accuracy).accepted_without_evidence)
    .map((item) => {
      const raw = asObject(item);
      return {
        kind: String(raw.kind ?? "title").trim().toLowerCase() || "title",
        text: String(raw.text ?? "").trim(),
        reason: "",
      };
    })
    .filter((item) => item.text);
}

/** The reason code on the gate's `claims_not_verified` note, which it sends under `reason`. */
function noteReasonCode(quality: GenerationQuality | undefined): string {
  for (const item of [...asArray<unknown>(quality?.warnings), ...asArray<unknown>(quality?.issues)]) {
    const raw = asObject(item);
    if (String(raw.code ?? "") !== NOT_VERIFIED_CODE) continue;
    const reason = String(raw.reason ?? "").trim();
    // A code is one word of letters and underscores; a sentence here is an older payload's message.
    if (/^[a-z][a-z0-9_]*$/i.test(reason)) return reason;
  }
  return "";
}

function sumCounts(first: number | null, second: number | null): number | null {
  return first === null && second === null ? null : (first ?? 0) + (second ?? 0);
}

function sameText(first: string, second: string): boolean {
  return first.trim().toLocaleLowerCase() === second.trim().toLocaleLowerCase();
}

export type AccuracyStatus = "verified" | "not_verified" | "failed" | "legacy" | "unchecked";
export type RowStatus = "pass" | "warn" | "fail" | "unknown";

export interface GateView {
  verdict: GateVerdict;
  /** A verdict exists at all. No verdict never reads as a pass. */
  checked: boolean;
  /** Checked, but by the rules that never read the meaning. */
  legacy: boolean;
  chip: { label: string; tone: EvidenceTone };
  headline: string;
  /** The gate's own sentence, when it adds to the headline. */
  summary: string;
  accuracy: {
    status: AccuracyStatus;
    label: string;
    detail: string;
    /** The gate's code for why the wording was not verified; "" when it was, or when it gave none. */
    reasonCode: string;
    /** Who read the wording against the script: "rules", "model", both or neither. */
    checkedBy: string[];
    /** Texts the accuracy check refused, listed when it failed. */
    rejected: RejectedText[];
    /** Thumbnail lines and descriptions an earlier check of this run refused and the tool replaced; none is in the package. */
    replaced: RejectedText[];
    /** The creator's own thumbnail line the check raised a concern about; it ships as written and is not a failure. */
    keptByCreator: RejectedText[];
    /** Texts the model review accepted without quoting words from the script. */
    acceptedWithoutEvidence: RejectedText[];
    /**
     * "The review agreed but did not quote your script for N lines, so they
     * count as not verified."; "" unless that is why accuracy is not verified.
     */
    unquotedNote: string;
  };
  format: { status: RowStatus; label: string; notes: string[] };
  tags: TagCounts;
  /** Tags and hashtags the model review found off-topic, which the gate dropped; shown in the Tags row. */
  removedOffTopic: RemovedLabel[];
  /** Tags the gate removed because the review could not read them or a restriction forbids them; shown in the Tags row. */
  removedTags: RemovedTag[];
  issues: GateNote[];
  warnings: GateNote[];
  infos: GateNote[];
  /** Titles the gate removed and why, without those already listed under accuracy. */
  removedTitles: RejectedText[];
}

/** `sections.tags`, as counted by the gate. Every count is null on a run that never recorded it. */
export interface TagCounts {
  status: RowStatus;
  /** Subject tags YouTube's search suggestions show viewers typing. */
  searched: number | null;
  /** `not_found`: asked, and YouTube's suggestions showed nothing close. Null on a gate that did not send it. */
  notFound: number | null;
  /** `not_asked`: the lookup could not be made. Null on a gate that did not send it. */
  notAsked: number | null;
  /**
   * `not_searched`. Today it repeats `not_found`; a gate from before the two
   * were sent apart counted "not found" and "not asked" together under it,
   * which is the only case this page reads it for.
   */
  notSearched: number | null;
  /** Tags with no search record at all. */
  unknown: number | null;
  /** The fixed tags the gate found on this package; empty when it named none. */
  fixed: string[];
  /** `subject`: the topic tags that ship; null on a gate that did not count them. */
  subject: number | null;
  /**
   * True when the gate says tags were kept although YouTube suggested nothing
   * for them (`kept_without_search_suggestion`): said as a fact, never as a warning.
   */
  keptWithoutSuggestion: boolean;
  /**
   * `probation_kept`: shipped tags that share few words with the script and
   * were kept because the model review read them. Null on a gate that did not count them.
   */
  probationKept: number | null;
}

function count(value: unknown): number | null {
  return typeof value === "number" && Number.isFinite(value) && value >= 0 ? Math.round(value) : null;
}

function chipFor(verdict: GateVerdict, legacy: boolean, notVerified: boolean): GateView["chip"] {
  if (legacy) {
    if (verdict === "RED") return { label: "Failed the older format check", tone: "bad" };
    if (verdict === "YELLOW") return { label: "Older format check: read the notes", tone: "warn" };
    return { label: "Passed the older format check", tone: "warn" };
  }
  switch (verdict) {
    case "GREEN":
      // GREEN is only ever shown as accurate when the accuracy row says verified.
      return notVerified
        ? { label: "Rules passed · accuracy not verified", tone: "warn" }
        : { label: "Accurate and within the rules", tone: "ok" };
    case "YELLOW":
      return notVerified
        ? { label: "Accuracy not verified", tone: "warn" }
        : { label: "Read the notes before uploading", tone: "warn" };
    case "RED":
      return { label: "Failed the accuracy and rules check", tone: "bad" };
    default:
      return { label: "Not checked", tone: "neutral" };
  }
}

/** A verdict held back only because the review quoted no words of the script for some lines. */
export const UNQUOTED_TEXT =
  "The model review agreed with this wording but did not quote your script for every line, so those lines count as not verified. Read them against your script yourself. This check cannot predict views.";

/** "The review agreed but did not quote your script for 2 lines, so they count as not verified." */
export function unquotedNoteText(count: number): string {
  if (count <= 0) return "The review agreed with the wording but did not quote your script for it, so it counts as not verified.";
  return count === 1
    ? "The review agreed but did not quote your script for 1 line, so it counts as not verified."
    : `The review agreed but did not quote your script for ${count} lines, so they count as not verified.`;
}

function headlineFor(verdict: GateVerdict, legacy: boolean, notVerified: boolean, unquotedOnly = false): string {
  if (verdict === "RED") {
    return "This package is not ready to upload: fix the notes below before copying anything into YouTube Studio.";
  }
  if (legacy) {
    return verdict === "YELLOW"
      ? "The older rules passed the format with notes. They never read whether the wording matches your script, so read the title and description against it yourself."
      : "The older rules passed the format only. They never read whether the wording matches your script, so read the title and description against it yourself.";
  }
  // The review did read the wording here, so the headline does not say it did not.
  if (notVerified && unquotedOnly && (verdict === "GREEN" || verdict === "YELLOW")) return UNQUOTED_TEXT;
  if (verdict === "GREEN") return notVerified ? RULES_ONLY_TEXT : GREEN_TEXT;
  if (verdict === "YELLOW") {
    return notVerified ? NOT_VERIFIED_TEXT : "Usable, with notes to read before you upload. This check cannot predict views.";
  }
  return "No accuracy or rules check ran on this package, so nothing below is confirmed.";
}

/**
 * Everything the verdict panel shows, for a verdict from any version of the
 * gate. The three rows come from `sections` when the gate sent them; an older
 * run gets what its issues and warnings can honestly support.
 */
export function gateView(quality: GenerationQuality | undefined): GateView {
  const verdict = gateVerdict(quality);
  const checked = verdict !== "";
  const v3 = isAccuracyGate(quality);
  const legacy = checked && !v3;
  const sections = asObject(quality?.sections);
  const accuracySection = asObject(sections.accuracy);
  const formatSection = asObject(sections.format);
  const tagsSection = asObject(sections.tags);
  const notes = notesBySeverity(quality);
  const everyNote = [...notes.issues, ...notes.warnings, ...notes.infos];
  const notVerifiedNote = everyNote.find((note) => note.code === NOT_VERIFIED_CODE);

  let accuracyStatus: AccuracyStatus = "unchecked";
  if (legacy) accuracyStatus = "legacy";
  else if (checked) {
    const sent = String(accuracySection.status ?? "").trim().toLowerCase();
    if (sent === "verified" || sent === "not_verified" || sent === "failed") accuracyStatus = sent;
    // A v3 verdict that names no accuracy status is not a verified one.
    else accuracyStatus = "not_verified";
    const limitedBy = asArray<unknown>(asObject(quality?.quality_target).limited_by).map((item) => String(item).trim());
    // A verdict held back because the wording was not verified is not a verified one, whatever the row says.
    if ((notVerifiedNote || limitedBy.includes(NOT_VERIFIED_CODE)) && accuracyStatus === "verified") accuracyStatus = "not_verified";
  }
  const notVerified = accuracyStatus === "not_verified";

  const checkedBy = asArray<unknown>(accuracySection.checked_by).map((item) => String(item).trim().toLowerCase());
  const byModel = checkedBy.includes("model");
  const byRules = checkedBy.includes("rules");
  const everyRejected = rejectedFromSections(quality);
  // A row marked `replaced` was refused by an earlier check of this run and is no longer in the package.
  // A row marked `kept_by_creator` is the creator's own thumbnail line: it ships as written and is neither.
  const keptRows = everyRejected.filter((item) => item.keptByCreator);
  const sectionRejected = everyRejected.filter((item) => !item.replaced && !item.keptByCreator);
  const replacedRows = everyRejected.filter((item) => item.replaced && !item.keptByCreator);
  const unquoted = acceptedWithoutEvidence(quality);
  const failedAccuracy = accuracyStatus === "failed";
  // The gate's own code for why; the note it adds carries the same code under `reason`.
  const reasonCode = notVerified
    ? String(accuracySection.not_verified_reason ?? "").trim() || noteReasonCode(quality)
    : "";

  // Not verified because the review quoted nothing for some lines: the gate's
  // own reason code, or (a gate that names no reason) the unquoted rows alone.
  const unquotedOnly =
    notVerified && (reasonCode === UNQUOTED_REASON_CODE || (!reasonCode && unquoted.length > 0 && byModel));
  const unquotedNote = notVerified && (unquotedOnly || unquoted.length > 0) ? unquotedNoteText(unquoted.length) : "";

  let accuracyLabel = "Not checked";
  let accuracyDetail = "No check ran on this package.";
  if (accuracyStatus === "verified") {
    // The gate only says "verified" when the model review read the copy; the rules read English only.
    // Who checked is named from `checked_by` alone, so nothing is credited that the gate did not list.
    if (byModel && byRules) {
      accuracyLabel = "Verified by rules and a model review";
      accuracyDetail =
        "The titles, description and thumbnail text were read against your script twice: by fixed rules, and by one model review whose quoted evidence was looked up in your script.";
    } else if (byModel) {
      accuracyLabel = "Verified by a model review";
      accuracyDetail =
        "The titles, description and thumbnail text were read against your script by one model review whose quoted evidence was looked up in your script. The fixed rules do not read this language.";
    } else if (byRules) {
      accuracyLabel = "Verified by rules";
      accuracyDetail = "The titles, description and thumbnail text were read against your script by fixed rules.";
    } else {
      accuracyLabel = "Verified";
      accuracyDetail = "The check reports the titles, description and thumbnail text as matching your script; it did not say what read them.";
    }
  } else if (accuracyStatus === "not_verified") {
    accuracyLabel = "Not verified";
    if (unquotedOnly) {
      // The review read the wording and agreed; what is missing is its quote from the script.
      accuracyDetail = `${unquotedNote} Read ${unquoted.length === 1 ? "that line" : "those lines"} against your script yourself.`;
    } else {
      const why = notVerifiedReasonText(reasonCode) || "The model review has not read this wording.";
      // Who did read it: the rules read English only, so in other languages nothing did.
      const readBy = byRules || (!checkedBy.length && !Array.isArray(accuracySection.checked_by))
        ? "Only the fixed rules read the wording against your script."
        : "The fixed rules do not read this language, so nothing checked the wording against your script.";
      accuracyDetail = `${why} ${readBy}${unquotedNote ? ` ${unquotedNote}` : ""}`;
    }
  } else if (accuracyStatus === "failed") {
    accuracyLabel = "Failed";
    accuracyDetail = sectionRejected.length
      ? "These texts say something your script does not:"
      : "A text in this package says something your script does not. See the issues below.";
  } else if (accuracyStatus === "legacy") {
    accuracyLabel = "Not checked by the older rules";
    accuracyDetail =
      "This package was saved before the tool read meaning. A title that contradicted the script could pass, so compare the wording with your script yourself.";
  }

  // Format: the gate's own status, else what the notes outside tags support.
  const codeMessages = new Map(everyNote.filter((note) => note.code).map((note) => [note.code, note.text]));
  const formatNotes = asArray<unknown>(formatSection.notes)
    .map((item) => String(item ?? "").trim())
    .filter(Boolean)
    .map((code) => codeMessages.get(code) ?? codeText(code));
  let formatStatus: RowStatus = "unknown";
  const sentFormat = String(formatSection.status ?? "").trim().toLowerCase();
  if (sentFormat === "pass" || sentFormat === "warn" || sentFormat === "fail") formatStatus = sentFormat;
  else if (checked) {
    const offTags = (note: GateNote) => note.field !== "tags" && note.code !== NOT_VERIFIED_CODE;
    formatStatus = verdict === "RED" || notes.issues.some(offTags) ? "fail" : notes.warnings.some(offTags) ? "warn" : "pass";
  }
  const formatLabel =
    formatStatus === "pass" ? "Within the rules" : formatStatus === "warn" ? "Passed with notes" : formatStatus === "fail" ? "Failed" : "Not checked";

  const sentTags = String(tagsSection.status ?? "").trim().toLowerCase();
  let tagsStatus: RowStatus = "unknown";
  if (sentTags === "pass" || sentTags === "warn" || sentTags === "fail") tagsStatus = sentTags;
  else if (checked) tagsStatus = [...notes.issues, ...notes.warnings].some((note) => note.field === "tags") ? "warn" : "pass";
  // The gate warns for a tag note or a tag that was asked about and not found.
  // A lookup that could not be made (`not_asked`) says nothing about the tag,
  // so a stored gate that warned for that alone (it lists no note and found
  // every tag it asked about) is read by today's rule.
  if (
    tagsStatus === "warn" &&
    Array.isArray(tagsSection.notes) &&
    tagsSection.notes.length === 0 &&
    count(tagsSection.not_found) === 0 &&
    count(tagsSection.not_asked) !== null &&
    ![...notes.issues, ...notes.warnings].some((note) => note.field === "tags")
  ) {
    tagsStatus = "pass";
  }
  // A tag kept at the floor although YouTube suggested nothing for it is not
  // a problem: when that is the gate's only tag note, the row does not warn.
  const tagNoteCodes = asArray<unknown>(tagsSection.notes).map((item) => String(item ?? "").trim()).filter(Boolean);
  const keptWithoutSuggestion = tagNoteCodes.includes(KEPT_WITHOUT_SUGGESTION_CODE);
  if (
    tagsStatus === "warn" &&
    keptWithoutSuggestion &&
    tagNoteCodes.every((code) => code === KEPT_WITHOUT_SUGGESTION_CODE) &&
    ![...notes.issues, ...notes.warnings].some((note) => note.field === "tags")
  ) {
    tagsStatus = "pass";
  }
  const fixed = asArray<unknown>(tagsSection.fixed).map((item) => String(item ?? "").trim()).filter(Boolean);

  const offTopic = removedOffTopic(quality);
  // A rule may have noted the same tag as well ("not grounded in the topic").
  // The tag is gone either way, and the row says so once with the model's reason.
  const removedKeys = new Set(offTopic.map((item) => `${item.kind}:${item.text.replace(/^#/, "").toLowerCase()}`));
  const saidByRow = new Set<string>();
  for (const item of [...asArray<unknown>(quality?.warnings), ...asArray<unknown>(quality?.issues)]) {
    const raw = asObject(item);
    const label = typeof raw.tag === "string" ? `tag:${raw.tag}` : typeof raw.hashtag === "string" ? `hashtag:${raw.hashtag}` : "";
    const [kind, ...rest] = label.split(":");
    const key = label ? `${kind}:${rest.join(":").trim().replace(/^[#＃]+/, "").toLowerCase()}` : "";
    if (key && removedKeys.has(key)) saidByRow.add(String(raw.message ?? raw.reason ?? raw.code ?? "").trim());
  }
  const removedByGate = removedTags(quality);
  // Notes the rows already say are not repeated in the lists under them.
  const shownInRows = (note: GateNote) =>
    (note.code === NOT_VERIFIED_CODE && notVerified) ||
    (note.code in REMOVED_TAG_WHY && removedByGate.some((item) => item.code === note.code)) ||
    ((note.code === IRRELEVANT_TAG_CODE || note.code === IRRELEVANT_HASHTAG_CODE) && offTopic.length > 0) ||
    saidByRow.has(note.text);

  const inlineRejected = failedAccuracy ? sectionRejected : [];
  const removedTitles: RejectedText[] = [];
  for (const item of [...everyRejected.filter((entry) => entry.kind === "title"), ...rejectedCandidates(quality)]) {
    if (inlineRejected.some((entry) => entry.kind === "title" && sameText(entry.text, item.text))) continue;
    const prior = removedTitles.find((entry) => sameText(entry.text, item.text));
    if (prior) {
      if (!prior.reason && item.reason) prior.reason = item.reason;
      continue;
    }
    removedTitles.push({ ...item });
  }

  const summary = String(quality?.summary ?? "").trim();
  const headline = headlineFor(verdict, legacy, notVerified, unquotedOnly);

  return {
    verdict,
    checked,
    legacy,
    chip: chipFor(verdict, legacy, notVerified),
    headline,
    summary: summary && !sameText(summary, headline) ? summary : "",
    accuracy: {
      status: accuracyStatus,
      label: accuracyLabel,
      detail: accuracyDetail,
      reasonCode,
      checkedBy,
      rejected: inlineRejected,
      replaced: replacedRows.filter((entry) => entry.kind !== "title"),
      keptByCreator: keptRows,
      acceptedWithoutEvidence: unquoted,
      unquotedNote,
    },
    format: { status: formatStatus, label: formatLabel, notes: [...new Set(formatNotes)] },
    tags: {
      status: tagsStatus,
      searched: count(tagsSection.searched),
      notSearched: count(tagsSection.not_searched) ?? sumCounts(count(tagsSection.not_found), count(tagsSection.not_asked)),
      notFound: count(tagsSection.not_found),
      notAsked: count(tagsSection.not_asked),
      unknown: count(tagsSection.unknown),
      fixed,
      subject: count(tagsSection.subject),
      keptWithoutSuggestion,
      probationKept: count(tagsSection.probation_kept),
    },
    removedOffTopic: offTopic,
    removedTags: removedByGate,
    issues: notes.issues.filter((note) => !shownInRows(note)),
    warnings: notes.warnings.filter((note) => !shownInRows(note)),
    infos: notes.infos.filter((note) => !shownInRows(note)),
    removedTitles,
  };
}

/** The verdict's short label and tone, for a chip or a status pill. */
export function gateChip(quality: GenerationQuality | undefined): { label: string; tone: EvidenceTone } {
  return gateView(quality).chip;
}

/** How one title fared: the gate either kept it or removed it. "Not evaluated" is never a pass. */
export function titleCheckChip(status: string): { label: string; tone: EvidenceTone } {
  switch (status.trim().toLowerCase()) {
    case "approved":
      return { label: "Kept by the check", tone: "warn" };
    case "rejected":
      return { label: "Removed by the check", tone: "bad" };
    default:
      return { label: "Not checked", tone: "neutral" };
  }
}
