import type {
  AnalyzeResponse,
  LanguagePackage,
  PackageOption,
  TitleThumbnailPackage,
} from "@/api/types";
import { plainCodeText } from "./gate";
import { checklistText } from "./uploadChecklist";
import { asArray, asObject, normalizeTitle } from "./utils";
import { uploadDescriptionOf, type UploadDescription, type UploadDescriptionFields } from "./descriptionFooter";

/**
 * Derivation of the comparable package options shown on the Compare stage.
 *
 * Ported from the legacy `pages/creator.js`. The rules are deliberate and are
 * kept verbatim:
 *  - at most five options, de-duplicated by case-folded title;
 *  - the language-resolved package wins over the top-level fields;
 *  - every option reuses the same description/tags/hashtags, because the API
 *    returns title and thumbnail alternatives, not separate metadata bundles.
 *    Presenting them as independently generated bundles would overstate what
 *    the backend actually produced.
 *  - what is copied as the description is the upload-ready text (the
 *    description and the channel footer from Settings); the description on
 *    its own stays what the quality checks saw.
 */

const MAX_OPTIONS = 5;

/** What an option carries beyond `PackageOption`: the description as it is copied. */
export interface UploadReadyFields {
  /** The description and the channel footer; the description alone when no footer is set. */
  uploadDescription: string;
  /** The footer appended, "" when none. */
  descriptionFooter: string;
  /** Set when the two together pass YouTube's limit, or the footer could not be read. */
  uploadDescriptionWarning: string | null;
}

export type UploadReadyOption = PackageOption & UploadReadyFields;

function selectedLanguagePackage(
  data: AnalyzeResponse,
  submitted: { language?: string; video_language?: string } = {},
): Required<LanguagePackage> & { language: string; upload: UploadDescription } {
  const multilang = (data.multilang ?? {}) as Record<string, LanguagePackage & UploadDescriptionFields>;
  const requested = String(submitted.language ?? "").toLowerCase();
  const resolved =
    requested === "auto" ? String(submitted.video_language ?? "english").toLowerCase() : requested;

  const key = multilang[resolved]
    ? resolved
    : Object.keys(multilang).find((name) => multilang[name]?.title);
  const pkg: LanguagePackage & UploadDescriptionFields = key ? (multilang[key] ?? {}) : {};
  // The footer keys come from whichever object the description came from:
  // the top-level upload text was built for the top-level description only.
  const upload = uploadDescriptionOf(pkg.description ? pkg : data);

  return {
    language: key || resolved || "english",
    title: pkg.title || data.title || "",
    description: pkg.description || data.description || "",
    upload,
    tags: asArray<string>(pkg.tags).length ? asArray<string>(pkg.tags) : asArray<string>(data.tags),
    hashtags: asArray<string>(pkg.hashtags).length
      ? asArray<string>(pkg.hashtags)
      : asArray<string>(data.hashtags),
    variants: asArray<string>(pkg.variants).length
      ? asArray<string>(pkg.variants)
      : asArray<string>(data.title_variants),
  };
}

/**
 * A finite score from a number or a numeric string; null for anything else.
 * `Number(null)` is 0, so a missing score must never go through `Number()`
 * first: an unscored title would then read as "0 / 10".
 */
function finiteScore(value: unknown): number | null {
  if (typeof value === "number") return Number.isFinite(value) ? value : null;
  if (typeof value === "string" && value.trim() !== "" && Number.isFinite(Number(value))) return Number(value);
  return null;
}

/** The newer name of a score when the backend sends it, else the older one. */
function preferred(...values: unknown[]): number | null {
  for (const value of values) {
    const score = finiteScore(value);
    if (score !== null) return score;
  }
  return null;
}

/**
 * The title's wording score, or null when the backend did not score this
 * title. A wording heuristic only: it measures nothing about clicks or views.
 * Read from `title_wording_score` where the backend sends it, else from the
 * older `score` / `title_quality_score`.
 */
export function titleScore(data: AnalyzeResponse, title: string): number | null {
  const scored = asArray<{ title?: string; score?: number | null; title_wording_score?: number | null }>(
    data.title_optimization?.scored_variants,
  );
  const match = scored.find((item) => normalizeTitle(item?.title) === normalizeTitle(title));
  const matched = preferred(match?.title_wording_score, match?.score);
  if (matched !== null) return matched;

  if (normalizeTitle(data.title) === normalizeTitle(title)) {
    // `title_wording_score` is the same object as `ctr_prediction` under its
    // newer name; an older build sent the bare number there.
    const renamed = asObject(data.title_wording_score);
    return preferred(
      renamed.title_wording_score,
      data.ctr_prediction?.title_wording_score,
      data.title_wording_score,
      renamed.title_quality_score,
      data.ctr_prediction?.title_quality_score,
    );
  }
  return null;
}

/**
 * What the lead title's wording score is, in the backend's own words
 * (`label_meaning`), or "" when it sent none. Never shown for a record that
 * calls itself a prediction.
 */
export function wordingScoreMeaning(data: AnalyzeResponse | null | undefined): string {
  for (const source of [asObject(data?.title_wording_score), asObject(data?.ctr_prediction)]) {
    const meaning = typeof source.label_meaning === "string" ? source.label_meaning.trim() : "";
    if (meaning && source.is_prediction !== true) return meaning;
  }
  return "";
}

type Candidate = TitleThumbnailPackage & { primary?: boolean; serverId?: string };

/**
 * Options are built from the language package's title, the rich packages and
 * the plain title variants. Only a rich package is a package the server can
 * record as the creator's choice: `select_generated_package` looks the ID up
 * in `title_thumbnail_packages`, falling back to `package-a`, `package-b`… by
 * position. That fallback is mirrored here. The primary title and a variant
 * that match no rich package by title are title-only alternatives with no ID;
 * inventing one would record a different package than the one shown (the
 * primary under "match the video language" is not always package A).
 */
export function buildPackageOptions(
  data: AnalyzeResponse,
  submitted: { language?: string; video_language?: string } = {},
): UploadReadyOption[] {
  const base = selectedLanguagePackage(data, submitted);
  const brief = asObject(data.creator_brief);
  // Indexed over the raw list, as the server's own fallback IDs are.
  const rich: Candidate[] = asArray<unknown>(data.title_thumbnail_packages).map((item, index) => {
    const pkg = asObject(item) as TitleThumbnailPackage;
    return { ...pkg, serverId: String(pkg.package_id || `package-${String.fromCharCode(97 + index)}`) };
  });
  const richByTitle = new Map(rich.map((item) => [normalizeTitle(item.title), item]));

  const candidates: Candidate[] = [
    { title: base.title, primary: true, ...richByTitle.get(normalizeTitle(base.title)) },
    ...rich,
    ...base.variants.map((title) => ({ title, ...richByTitle.get(normalizeTitle(title)) })),
  ];

  const generationLabel = data.generation_source === "gemini" ? "AI suggestion" : "Generated suggestion";
  const seen = new Set<string>();
  const options: UploadReadyOption[] = [];

  for (const candidate of candidates) {
    const title = String(candidate.title ?? "").trim();
    const key = normalizeTitle(title);
    if (!title || seen.has(key) || options.length >= MAX_OPTIONS) continue;
    seen.add(key);

    const index = options.length;
    const packageId = candidate.serverId ?? null;
    options.push({
      // A title-only key can't be mistaken for a server ID ("package-a"…).
      id: packageId ?? `title-only-${index + 1}`,
      packageId,
      label: `Package ${String.fromCharCode(65 + index)}`,
      primary: Boolean(candidate.primary) || key === normalizeTitle(base.title),
      title,
      description: base.description,
      uploadDescription: base.upload.uploadDescription,
      descriptionFooter: base.upload.footer,
      uploadDescriptionWarning: base.upload.warning,
      // Shown and copied in the same cleaned form, so the count on screen is the count pasted.
      tags: cleanTags(base.tags),
      hashtags: cleanHashtags(base.hashtags),
      language: base.language,
      thumbnailText: String(candidate.thumbnail_text ?? "").trim(),
      thumbnailSource: String(candidate.thumbnail_source ?? "").trim(),
      thumbnailNote: String(candidate.thumbnail_note ?? "").trim(),
      thumbnailConcern: thumbnailConcernOf(candidate.thumbnail_concern),
      thumbnailTextReplaced: String(candidate.thumbnail_text_replaced ?? "").trim(),
      thumbnailVisual: String(candidate.thumbnail_visual ?? brief.thumbnail_idea ?? "").trim(),
      viewerPromise: String(candidate.viewer_promise ?? brief.viewer_promise ?? "").trim(),
      // The backend says what the title does, or nothing: "" is shown as nothing, never as a stock sentence.
      whySuggested: whatTitleDoes(candidate.why_click),
      approach: String(candidate.approach ?? "alternative").trim(),
      // Both are "" when the backend did not say; the page then shows neither.
      packageIntent: String(candidate.package_intent ?? "").trim(),
      bestFor: String(candidate.best_for ?? "").trim(),
      misleadingRisk: String(candidate.misleading_risk ?? "not checked").trim(),
      misleadingRiskBasis: String(candidate.misleading_risk_basis ?? "").trim(),
      gateIssues: asArray<unknown>(candidate.quality_gate?.issues)
        .map((item) => (typeof item === "string" ? item.trim() : String(asObject(item).code ?? "").trim()))
        .filter(Boolean),
      qualityStatus: String(candidate.quality_status ?? "not evaluated").trim(),
      titleQualityScore: titleScore(data, title),
      source: generationLabel,
      mechanism: String(candidate.mechanism ?? candidate.approach ?? "").trim(),
      reason: String(candidate.reason ?? "").trim(),
    });
  }

  return options;
}

/**
 * Tags as YouTube Studio's tag box expects them: separate entries with no
 * separator inside any of them. YouTube splits a paste on commas only, so a
 * generated tag that kept its own comma ("deep quotes,") or a list sent as
 * one string pasted as tags with commas and line breaks inside. Every entry
 * is split on commas, semicolons, bars and line breaks, trimmed of whitespace,
 * wrapping quotes and a hashtag's leading "#" (the tag box keeps it as part of
 * the tag), and repeated once at most (case-insensitively, first spelling kept).
 */
export function cleanTags(items: unknown): string[] {
  const seen = new Set<string>();
  const tags: string[] = [];
  for (const raw of asArray<unknown>(items)) {
    for (const piece of String(raw ?? "").split(/[\r\n,;|]+/)) {
      const tag = piece
        .replace(/\s+/g, " ")
        .trim()
        .replace(/^["“”]+|["“”]+$/g, "")
        .replace(/^[#＃]+/, "")
        .trim();
      const key = tag.toLocaleLowerCase();
      if (!tag || seen.has(key)) continue;
      seen.add(key);
      tags.push(tag);
    }
  }
  return tags;
}

/**
 * One hashtag from an entry's words: "#cold brew" → "ColdBrew", as the backend
 * joins it (a hashtag ends at the first space, so it would publish as #cold).
 * A single word keeps its spelling; so does a word with capitals inside ("iPhone").
 */
function hashtagWord(piece: string): string {
  const words = piece
    .split(/\s+/)
    .map((word) => word.replace(/^[#＃]+/, "").replace(/[,.;:!?"“”]+$/g, ""))
    .filter(Boolean);
  if (words.length < 2) return words[0] ?? "";
  return words
    .map((word) => (/\p{Lu}/u.test(word.slice(1)) ? word : word.charAt(0).toLocaleUpperCase() + word.slice(1)))
    .join("");
}

/**
 * Hashtags as single `#word` tokens: split on commas, line breaks and before
 * each "#", a multi-word entry joined into one, one `#` each, no repeats.
 */
export function cleanHashtags(items: unknown): string[] {
  const seen = new Set<string>();
  const hashtags: string[] = [];
  for (const raw of asArray<unknown>(items)) {
    for (const piece of String(raw ?? "").split(/[\r\n,]+|\s+(?=[#＃])/)) {
      const word = hashtagWord(piece.trim());
      const key = word.toLocaleLowerCase();
      if (!word || seen.has(key)) continue;
      seen.add(key);
      hashtags.push(`#${word}`);
    }
  }
  return hashtags;
}

/** One line, comma-separated, no trailing comma: what the tag box splits correctly. */
export function tagsText(items: unknown): string {
  return cleanTags(items).join(", ");
}

/** One line, space-separated: pasted into the description or title as they are. */
export function hashtagsText(items: unknown): string {
  return cleanHashtags(items).join(" ");
}

/**
 * An option's description as it is shown and copied. An option built before
 * the footer existed (or by hand, as in a test) has only `description`, which
 * is then copied as it always was.
 */
export function optionUploadDescription(option: PackageOption & Partial<UploadReadyFields>): UploadDescription {
  return uploadDescriptionOf({
    description: option.description,
    upload_description: option.uploadDescription,
    description_footer: option.descriptionFooter,
    upload_description_warning: option.uploadDescriptionWarning,
  });
}

/**
 * The sentence older builds closed every `why_click` with: "The background
 * (80s anime style animated Short) sets the mood." It says nothing about the
 * title, so it is not shown.
 */
const WHY_CLICK_BOILERPLATE = /\s*The background \([^)]*\) sets the mood\.?/gi;

/** What a title does, in the backend's words, without the stock closing sentence; "" when nothing is left. */
export function whatTitleDoes(value: unknown): string {
  return String(value ?? "").replace(WHY_CLICK_BOILERPLATE, "").replace(/\s+/g, " ").trim();
}

/** What the page says where a package has no thumbnail line to suggest. */
export const NO_THUMBNAIL_LINE = "No thumbnail line suggested: write your own";

/** The placeholder older builds shipped when a title had no usable line. Never a suggestion. */
const PLACEHOLDER_THUMBNAIL_TEXT = "watch this";

/**
 * Where a package's thumbnail text came from, in words; "" when the backend
 * did not say, and for "none" and the older "fallback", which are not a
 * source of a line at all (see `thumbnailLineView`).
 */
export function thumbnailSourceLabel(source: string | undefined): string {
  switch (String(source ?? "").trim().toLowerCase()) {
    case "creator_direction":
      return "from your thumbnail direction";
    case "writer":
      return "written for this title";
    case "title":
      return "from the title";
    default:
      return "";
  }
}

/** `thumbnail_concern` as the page reads it; null unless the backend sent one. */
export function thumbnailConcernOf(value: unknown): PackageOption["thumbnailConcern"] {
  if (!value || typeof value !== "object" || Array.isArray(value)) return null;
  const raw = value as Record<string, unknown>;
  const clean = (item: unknown) => (typeof item === "string" ? item.replace(/\s+/g, " ").trim() : "");
  return { code: clean(raw.code), reason: clean(raw.reason).replace(/[\s.]+$/, ""), foundBy: clean(raw.found_by) };
}

/** How the backend's own `thumbnail_note` opens when it already states the concern. */
const CREATOR_LINE_OPENING = "you wrote this line";

/**
 * What to say beside a thumbnail line the creator wrote and the check raised
 * a concern about. The line itself is always shown: it is the creator's, and
 * the decision is theirs.
 *
 * `text` is the sentence to show: the backend's own note when it already says
 * so (`fromNote`, so it is not printed twice), else one built from the
 * concern's reason. "" when the package carries no concern.
 */
export function creatorThumbnailConcern(
  option: Pick<PackageOption, "thumbnailConcern" | "thumbnailNote">,
): { text: string; fromNote: boolean } {
  const concern = option.thumbnailConcern;
  if (!concern) return { text: "", fromNote: false };
  const note = String(option.thumbnailNote ?? "").trim();
  if (note.toLowerCase().startsWith(CREATOR_LINE_OPENING)) return { text: note, fromNote: true };
  const said = concern.reason ? `The check raised a concern: ${concern.reason}.` : "The check raised a concern about it.";
  return { text: `You wrote this line. ${said} It is your call.`, fromNote: false };
}

export interface ThumbnailLineView {
  /** The suggested line; "" when there is none to suggest. */
  text: string;
  /** False when the backend suggested no line, or sent only a placeholder. */
  suggested: boolean;
  /** "from the title" and the like; "" without a suggestion or a stated source. */
  sourceLabel: string;
  /** What to print in place of a line when there is none. */
  emptyLabel: string;
}

/**
 * A package's thumbnail line as it may be shown. The backend sends "" with
 * source "none" when nothing short and complete could be said; an older run
 * may carry the placeholder "WATCH THIS" or source "fallback". None of those
 * is drawn as a suggestion: the page says no line was suggested, with the
 * backend's own note beside it.
 */
export function thumbnailLineView(option: Pick<PackageOption, "thumbnailText" | "thumbnailSource">): ThumbnailLineView {
  const text = String(option.thumbnailText ?? "").trim();
  const source = String(option.thumbnailSource ?? "").trim().toLowerCase();
  const placeholder = text.replace(/[\s.!]+$/g, "").toLowerCase() === PLACEHOLDER_THUMBNAIL_TEXT;
  const suggested = Boolean(text) && source !== "none" && source !== "fallback" && !placeholder;
  return {
    text: suggested ? text : "",
    suggested,
    sourceLabel: suggested ? thumbnailSourceLabel(source) : "",
    emptyLabel: NO_THUMBNAIL_LINE,
  };
}

export type RiskLevel = "high" | "low" | "unchecked";

export interface MisleadingRiskView {
  level: RiskLevel;
  tone: "bad" | "info" | "neutral";
  /** The whole line shown on the card. */
  text: string;
}

/** What each basis the backend sends means, as the end of "…checked by". */
const RISK_BASIS: Record<string, string> = {
  "model review": "the model review",
  "rules and model review": "the fixed rules and the model review",
  rules: "the fixed rules",
};

/** Titles the accuracy check failed for their meaning, in plain words; other codes are left to the verdict panel. */
function riskReasons(codes: readonly string[] | undefined): string {
  return [...new Set((codes ?? []).map((code) => plainCodeText(code)).filter(Boolean))].join(" ");
}

/**
 * The misleading-risk line of one package option.
 *
 * "high" is a warning with why. "low" is said only together with what it
 * rests on (the model review read the title); a "low" that names no basis
 * comes from an older run, where it meant only that the title passed rules
 * that never read meaning, so it is shown as not checked. "not checked" and
 * any value this build does not know are neutral, never a pass.
 */
export function misleadingRiskView(option: Pick<PackageOption, "misleadingRisk" | "misleadingRiskBasis" | "gateIssues">): MisleadingRiskView {
  const risk = option.misleadingRisk.trim().toLowerCase();
  const basis = String(option.misleadingRiskBasis ?? "").trim();
  const by = RISK_BASIS[basis.toLowerCase()] ?? "";
  if (risk === "high") {
    // The reason is what matters here. Who found it is left out: the backend's
    // basis names the model review for a title the fixed rules refused.
    const reasons = riskReasons(option.gateIssues);
    return {
      level: "high",
      tone: "bad",
      text: `Misleading risk: high. ${reasons || "The accuracy check found this title says something your script does not."} Rewrite or avoid this title.`,
    };
  }
  if (risk === "low" && basis) {
    return {
      level: "low",
      tone: "info",
      text: `Misleading risk: low. ${
        by ? `Checked by ${by}, which found no mismatch with your script.` : `Basis: ${basis}.`
      } It is still worth reading against your script yourself.`,
    };
  }
  const why =
    risk === "low"
      ? "This older run only checked the format, not the meaning."
      : /^rules only/i.test(basis)
        ? "Only the fixed rules ran; the meaning was not reviewed against your script."
        : !basis || /^no check ran$/i.test(basis)
          ? "No check ran on this title."
          : `Basis: ${basis}.`;
  return { level: "unchecked", tone: "neutral", text: `Misleading risk: not checked. ${why} Read it against your script before using it.` };
}

/** Plain-text bundle for pasting into YouTube Studio. */
function uploadPackageText(option: PackageOption & Partial<UploadReadyFields>, checklist?: unknown): string {
  return uploadBundleText({
    title: option.title,
    description: optionUploadDescription(option).uploadDescription,
    tags: option.tags,
    hashtags: option.hashtags,
    checklist,
  });
}

/**
 * The same bundle built from loose fields, for a saved History record where
 * there is no `PackageOption` — only the stored package dict. Pass the
 * upload-ready description (`uploadDescriptionOf(pkg).uploadDescription`),
 * so the bundle carries the channel footer like every other copy.
 *
 * `checklist` is the run's pre-upload checklist (`upload_checklist`). When
 * the run has one it closes the bundle, so upload notes made from this copy
 * carry what still has to be set in YouTube Studio (the AI-use answer, made
 * for kids, captions…). A run without one copies exactly as before.
 */
export function uploadBundleText(fields: {
  title?: string;
  description?: string;
  tags?: string[];
  hashtags?: string[];
  checklist?: unknown;
}): string {
  const checklist = checklistText(fields.checklist);
  return [
    "TITLE",
    fields.title ?? "",
    "",
    "DESCRIPTION",
    fields.description ?? "",
    "",
    "TAGS",
    tagsText(fields.tags),
    "",
    "HASHTAGS",
    hashtagsText(fields.hashtags),
    ...(checklist ? ["", "BEFORE YOU UPLOAD (notes, not for pasting into YouTube)", checklist] : []),
  ].join("\n");
}

export type CopyField = "title" | "description" | "tags" | "hashtags" | "upload-package";

export function copyValue(
  option: (PackageOption & Partial<UploadReadyFields>) | null,
  field: CopyField,
  /** The run's `upload_checklist`, added to the whole-package copy only. */
  checklist?: unknown,
): string {
  if (!option) return "";
  if (field === "tags") return tagsText(option.tags);
  if (field === "hashtags") return hashtagsText(option.hashtags);
  if (field === "upload-package") return uploadPackageText(option, checklist);
  // The footer is pasted with the description: it is where the music credit lives.
  if (field === "description") return optionUploadDescription(option).uploadDescription;
  return String(option[field] ?? "");
}

/** Does the payload carry any research evidence at all? */
export function researchHasEvidence(data: AnalyzeResponse | null | undefined): boolean {
  // Retrieval diagnostics are useful even when no video survived screening.
  const retrieved = asObject(asObject(data?.keyword_research).diagnostics).youtube_results_unique;
  if (typeof retrieved === "number" && Number.isFinite(retrieved) && retrieved >= 0) return true;
  if (!data || typeof data !== "object") return false;
  return Boolean(
    asArray(data.research_queries).length ||
      Object.keys(asObject(data.research_decision)).length ||
      asArray(data.youtube_results).length ||
      asArray(data.top_opportunities).length ||
      asArray(data.keyword_signals).length ||
      asArray(data.entity_signals).length ||
      Object.keys(asObject(data.thumbnail_intelligence)).length,
  );
}
