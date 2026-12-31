import { z } from "zod";
import { LONG_TYPES, type FormatChoice } from "@/lib/creatorConstants";
import { TARGET_CHANNEL_MAX, targetChannelValue } from "@/lib/targetChannel";

/**
 * Creator form contract.
 *
 * The text limits mirror the Pydantic `AnalyzeRequest` model, so a value the
 * backend would reject with a 422 is caught in the field instead. The 40-
 * character caps on the language and region choices are this form's own:
 * the backend sets none, and the selects only produce short keys.
 *
 * Note: the API also accepts `on_screen_text` and `audience_type`, but the
 * legacy form never wired them up. They are left out here to keep strict
 * parity with the interface being replaced; wiring them in is a deliberate
 * product decision, not a migration detail. `format_choice` and `long_type`
 * are this form's own: they are turned into `video_format`, never sent.
 * `target_channel_mode` is this form's own too: the request carries only
 * `target_channel`, "" for the connected channel.
 */
export const creatorFormSchema = z.object({
  script: z
    .string()
    .trim()
    .min(1, "Enter a script or video idea first.")
    .max(12000, "Scripts are limited to 12,000 characters."),
  video_language: z.string().max(40).default("english"),
  language: z.string().max(40).default("english"),
  region: z.string().max(40).default("global"),
  target_audience: z.string().trim().max(200, "Limited to 200 characters.").default(""),
  viewer_promise: z.string().trim().max(300, "Limited to 300 characters.").default(""),
  unique_angle: z.string().trim().max(300, "Limited to 300 characters.").default(""),
  proof: z.string().trim().max(300, "Limited to 300 characters.").default(""),
  // What is being made, chosen up front; `video_format` is derived from these
  // two when the request is built (see `videoFormatFor`).
  format_choice: z.enum(["short", "long", "auto"]).default("short"),
  long_type: z.string().max(20).default(""),
  title_style: z.string().trim().max(80).default("balanced"),
  thumbnail_idea: z.string().trim().max(200, "Limited to 200 characters.").default(""),
  duration_seconds: z
    .string()
    .trim()
    .default("")
    .refine(
      (value) => {
        if (!value) return true;
        const parsed = Number(value);
        return Number.isFinite(parsed) && parsed >= 1 && parsed <= 86400;
      },
      { message: "Enter a duration between 1 and 86400 seconds." },
    ),
  exact_quote: z.string().trim().max(2000, "Limited to 2,000 characters.").default(""),
  voice_over: z.string().trim().max(20).default(""),
  visual_requirements: z.string().trim().max(500, "Limited to 500 characters.").default(""),
  factual_claims: z.string().trim().max(1000, "Limited to 1,000 characters.").default(""),
  claim_restrictions: z.string().trim().max(1000, "Limited to 1,000 characters.").default(""),
  creator_intent: z.string().trim().max(500, "Limited to 500 characters.").default(""),
  content_constraints: z.string().trim().max(1000, "Limited to 1,000 characters.").default(""),
  // The creator's own text for the channel package (see ChannelPackageCard).
  title_ideas: z.string().trim().max(600, "Limited to 600 characters.").default(""),
  tag_ideas: z.string().trim().max(600, "Limited to 600 characters.").default(""),
  description_line: z.string().trim().max(300, "Limited to 300 characters.").default(""),
  // People or things the package must not name, separated by commas: the app cannot know a twist unless told.
  keep_back: z.string().trim().max(300, "Limited to 300 characters.").default(""),
  description_facts: z.string().trim().max(1500, "Limited to 1,500 characters.").default(""),
  sources: z.string().trim().max(2000, "Limited to 2,000 characters.").default(""),
  credits: z.string().trim().max(2000, "Limited to 2,000 characters.").default(""),
  uploads_per_day: z
    .string()
    .trim()
    .default("")
    .refine((value) => /^[0-6]?$/.test(value), { message: "Enter a whole number from 0 to 6." }),
  // Which channel the video is for: the connected one, or another by name.
  target_channel_mode: z.enum(["connected", "other"]).default("connected"),
  target_channel: z.string().trim().max(TARGET_CHANNEL_MAX, `Limited to ${TARGET_CHANNEL_MAX} characters.`).default(""),
});

export type CreatorFormValues = z.infer<typeof creatorFormSchema>;

export const creatorFormDefaults: CreatorFormValues = {
  script: "",
  video_language: "english",
  language: "english",
  region: "global",
  target_audience: "",
  viewer_promise: "",
  unique_angle: "",
  proof: "",
  format_choice: "short",
  long_type: "",
  title_style: "balanced",
  thumbnail_idea: "",
  duration_seconds: "",
  exact_quote: "",
  voice_over: "",
  visual_requirements: "",
  factual_claims: "",
  claim_restrictions: "",
  creator_intent: "",
  content_constraints: "",
  title_ideas: "",
  tag_ideas: "",
  description_line: "",
  keep_back: "",
  description_facts: "",
  sources: "",
  credits: "",
  uploads_per_day: "",
  target_channel_mode: "connected",
  target_channel: "",
};

/** Optional fields are only sent when filled, matching the legacy payload. */
const OPTIONAL_PAYLOAD_FIELDS = [
  "target_audience",
  "viewer_promise",
  "unique_angle",
  "proof",
  "title_style",
  "thumbnail_idea",
  "duration_seconds",
  "exact_quote",
  "voice_over",
  "visual_requirements",
  "factual_claims",
  "claim_restrictions",
  "creator_intent",
  "content_constraints",
  "title_ideas",
  "tag_ideas",
  "description_line",
  "keep_back",
  "description_facts",
  "sources",
  "credits",
  "uploads_per_day",
] as const;

/** Typed as text in the form, but numbers to the backend. */
const NUMBER_FIELDS = new Set<string>(["duration_seconds", "uploads_per_day"]);

const LONG_TYPE_VALUES = new Set<string>(LONG_TYPES.map((type) => type.value));

/**
 * The `video_format` the backend receives. A Short is "youtube_shorts"; a long
 * video is its kind ("tutorial"…), or "long_form" for "Other" or no kind, all
 * of which the backend reads as long; "auto" sends nothing so it infers one.
 */
export function videoFormatFor(values: Pick<CreatorFormValues, "format_choice" | "long_type">): string {
  if (values.format_choice === "short") return "youtube_shorts";
  if (values.format_choice !== "long") return "";
  return LONG_TYPE_VALUES.has(values.long_type) && values.long_type !== "other" ? values.long_type : "long_form";
}

export function isFormatChoice(value: unknown): value is FormatChoice {
  return value === "short" || value === "long" || value === "auto";
}

export function toAnalyzePayload(values: CreatorFormValues): Record<string, unknown> {
  const payload: Record<string, unknown> = {
    script: values.script,
    video_language: values.video_language || "english",
    language: values.language || "english",
    region: values.region || "global",
    // Always sent: "" tells the backend the video is for the connected channel.
    target_channel: targetChannelValue(values),
  };
  const videoFormat = videoFormatFor(values);
  if (videoFormat) payload.video_format = videoFormat;

  for (const field of OPTIONAL_PAYLOAD_FIELDS) {
    const value = values[field];
    if (!value) continue;
    payload[field] = NUMBER_FIELDS.has(field) ? Number(value) : value;
  }

  return payload;
}
