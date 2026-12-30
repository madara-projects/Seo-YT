import type { GenerationQuality, UploadChecklistItem } from "@/api/types";

/**
 * `generation_quality` as the accuracy-checking gate (rules v3) returns it.
 *
 * The shapes are the backend's own: they were read off
 * `evaluate_package_quality` (win_engine/analysis/generation_quality.py) run
 * on the plan's adversarial fixtures (the New York subway script and the
 * imagined Chennai snow), then trimmed. Keys the gate sends are all here:
 * `sections.accuracy` carries `accepted_without_evidence`, `review_status`
 * and `not_verified_reason`; `sections.tags` carries `not_found` (asked,
 * nothing close; repeated as `not_searched`), `not_asked` (the lookup could
 * not be made), `unknown` and `notes`.
 */

/** Everything verified; two titles were removed on the way, which does not stop a GREEN. */
export const GATE_GREEN: GenerationQuality = {
  status: "pass",
  passed: true,
  verdict: "GREEN",
  issues: [],
  warnings: [
    // Reported, decides nothing: must never be printed as a warning.
    {
      code: "primary_keyword_missing_from_title",
      field: "title",
      severity: "info",
      message: "The title does not contain the main search phrase “new york subway”.",
    },
  ],
  accepted_candidates: [
    { title: "Why NYC Subways Could Flood on a Sunny Day", mechanism: "explanation", source: "generated_suggestion" },
  ],
  rejected_candidates: [
    {
      title: "Why New York City Subways Could Flood After Dark",
      issues: [
        {
          code: "setting_contradicts_source",
          field: "title",
          severity: "error",
          message:
            "This gives a time of day, weather or season that the script contradicts. (the script does not support: night)",
          candidate_index: 1,
          checked_by: "rules",
        },
      ],
    },
  ],
  sections: {
    format: { status: "pass", notes: [] },
    accuracy: {
      status: "verified",
      checked_by: ["rules", "model"],
      rejected: [
        {
          kind: "title",
          text: "Why New York City Subways Could Flood After Dark",
          code: "setting_contradicts_source",
          reason:
            "This gives a time of day, weather or season that the script contradicts. (the script does not support: night)",
        },
        {
          kind: "title",
          text: "New York Subway Pumps Were Shut Down by Hackers",
          code: "claim_not_in_source",
          reason:
            "The model review found a claim here that the script does not make: Nothing in the script mentions hackers.",
        },
      ],
      accepted_without_evidence: [],
      review_status: "reviewed",
      not_verified_reason: "",
    },
    // One tag could not be looked up, which says nothing about the tag: the row stays a pass.
    tags: { status: "pass", searched: 3, not_searched: 0, not_found: 0, not_asked: 1, unknown: 0, fixed: ["yt", "shorts"], notes: [] },
  },
  summary: "Accurate to your script and within YouTube's rules. This says nothing about reach.",
  rules_version: "v3-2026-12",
  required_shorts_tags_checked: true,
};

/** The model review could not run (Gemini was cooling down): usable, but never GREEN. */
export const GATE_NOT_VERIFIED: GenerationQuality = {
  status: "pass",
  passed: true,
  verdict: "YELLOW",
  issues: [],
  warnings: [
    {
      code: "claims_not_verified",
      field: "package",
      severity: "warning",
      message:
        "The wording could not be checked against the script by the model review (provider cooling down), so read the titles and description against your script yourself.",
      // The gate sends the reason code here, not a sentence.
      reason: "provider_cooling_down",
    },
  ],
  rejected_candidates: [],
  sections: {
    format: { status: "pass", notes: [] },
    accuracy: {
      status: "not_verified",
      checked_by: ["rules"],
      rejected: [],
      accepted_without_evidence: [],
      review_status: "unavailable",
      not_verified_reason: "provider_cooling_down",
    },
    // Two tags were asked about and YouTube suggested nothing close: a note on the tags.
    tags: { status: "warn", searched: 1, not_searched: 2, not_found: 2, not_asked: 0, unknown: 0, fixed: ["yt", "shorts"], notes: [] },
  },
  summary:
    "No rule is broken, but the wording could not be checked against your script, so read the titles and description against it yourself. This says nothing about reach.",
  rules_version: "v3-2026-12",
  required_shorts_tags_checked: true,
  quality_target: {
    minimum: 90,
    met: true,
    shortfalls: [],
    not_measured: [],
    basis: "local_heuristic_not_performance",
    limited_by: ["claims_not_verified"],
  },
};

/**
 * What the gate returns when it is not the last gate of a request and no
 * review was passed: GREEN, with accuracy "not_verified" and no reason. The
 * page must not show this as accurate.
 */
export const GATE_GREEN_UNREVIEWED: GenerationQuality = {
  status: "pass",
  passed: true,
  verdict: "GREEN",
  issues: [],
  warnings: [],
  rejected_candidates: [],
  sections: {
    format: { status: "pass", notes: [] },
    accuracy: {
      status: "not_verified",
      checked_by: ["rules"],
      rejected: [],
      accepted_without_evidence: [],
      review_status: "not_run",
      not_verified_reason: "",
    },
    tags: { status: "pass", searched: 2, not_searched: 0, not_found: 0, not_asked: 0, unknown: 0, fixed: ["yt", "shorts"], notes: [] },
  },
  summary:
    "No broken rule and no mismatch with your script was found by the built-in checks; the model review has not read this copy. This says nothing about reach.",
  rules_version: "v3-2026-12",
  required_shorts_tags_checked: true,
};

/** The description states an imagined event as fact, and a title was refused too. */
export const GATE_RED: GenerationQuality = {
  status: "fail",
  passed: false,
  verdict: "RED",
  issues: [
    {
      code: "hypothetical_stated_as_fact",
      field: "description",
      severity: "error",
      message: "The description states imagined snow in Chennai as if it happened.",
      checked_by: "rules",
    },
  ],
  warnings: [
    {
      code: "fewer_legitimate_alternatives",
      field: "titles",
      severity: "warning",
      message: "Only 1 materially distinct title alternative(s) passed; the result was not padded.",
    },
  ],
  rejected_candidates: [
    {
      title: "It Snowed on Marina Beach Chennai Last Night",
      issues: [
        {
          code: "breaking_news_framing",
          field: "title",
          severity: "error",
          message: "Frames an imagined event as news from last night.",
          checked_by: "rules",
        },
      ],
    },
    {
      title: "SNOW IN CHENNAI!!! MUST WATCH",
      issues: [{ code: "clickbait_cliche", field: "title", severity: "error", message: "Capital letters and repeated punctuation." }],
    },
  ],
  sections: {
    format: { status: "warn", notes: ["fewer_legitimate_alternatives"] },
    accuracy: {
      status: "failed",
      checked_by: ["rules", "model"],
      rejected: [
        {
          kind: "description",
          text: "Snow in Chennai turns Marina Beach completely white for one unforgettable Christmas night.",
          code: "hypothetical_stated_as_fact",
          reason: "Your script says the snow is imagined; this states it as fact.",
        },
        {
          kind: "title",
          text: "It Snowed on Marina Beach Chennai Last Night",
          code: "breaking_news_framing",
          reason: "Frames an imagined event as news from last night.",
        },
        // The gate always sends a reason; one without is here to pin the code-to-words fallback.
        { kind: "thumbnail", text: "IT SNOWED", code: "hypothetical_stated_as_fact", reason: "" },
      ],
      accepted_without_evidence: [],
      review_status: "reviewed",
      not_verified_reason: "",
    },
    tags: { status: "pass", searched: 2, not_searched: 0, not_found: 0, not_asked: 0, unknown: 0, fixed: ["yt", "shorts"], notes: [] },
  },
  summary:
    "Not ready to upload: The description states imagined snow in Chennai as if it happened. This says nothing about reach.",
  rules_version: "v3-2026-12",
  required_shorts_tags_checked: true,
};

/** A run saved before the gate read meaning: no sections, the old rules version. */
export const GATE_LEGACY_GREEN: GenerationQuality = {
  status: "pass",
  passed: true,
  verdict: "GREEN",
  issues: [],
  warnings: [],
  rejected_candidates: [],
  rules_version: "phase2g-v1",
  required_shorts_tags_checked: false,
};

/**
 * `upload_checklist` in the backend's own order (analysis/upload_checklist.py):
 * the opening seconds first whatever their status, then the rest with what
 * needs doing ahead of what is only worth knowing, and "after upload" last.
 * The IDs are the backend's.
 */
export const UPLOAD_CHECKLIST: UploadChecklistItem[] = [
  {
    id: "first_seconds",
    label: "The opening, and a title that matches it (this matters most)",
    status: "check",
    detail: "Your video opens with: “If every human vanished…”. The title should promise what that opening delivers.",
    source: "https://support.google.com/youtube/answer/141805",
  },
  {
    id: "language",
    label: "Language: narration in Tamil, title in English",
    status: "action",
    detail: "The voice-over is Tamil and the title is English. Set the video language to Tamil.",
    source: "house rule",
  },
  {
    id: "ai_disclosure",
    label: "Altered or synthetic content: answer Yes",
    status: "action",
    detail: "The visuals are realistic and show a place doing something that did not happen.",
    source: "https://support.google.com/youtube/answer/14328491",
  },
  {
    id: "made_for_kids",
    label: "Made for kids answer",
    status: "check",
    detail: "YouTube requires an answer on every upload.",
    source: "https://support.google.com/youtube/answer/9527654",
  },
  {
    id: "description",
    label: "Description: within YouTube's limits",
    status: "ok",
    detail: "No link, and inside the 5,000-character limit.",
    source: "",
  },
  {
    id: "fixed_tags",
    label: "Tags: your fixed tags and YouTube's limit",
    status: "info",
    detail: "yt and shorts are both in the tag list.",
    source: "",
  },
  {
    id: "after_upload",
    label: "After upload: what to read, and when",
    status: "info",
    detail: "Start with Shown in feed, then Stayed to watch.",
    source: "https://support.google.com/youtube/answer/12942217",
  },
];

/**
 * `evaluate_package_quality(final=True)` as it answers today (round 2) for a
 * quote Short whose model review supported one title without quoting the
 * script, and found a tag and a hashtag off the video's subject. Produced by
 * running the real gate offline on 24 December 2026; the tag and the hashtag
 * are already gone from the package this verdict ships with.
 */
export const GATE_ROUND2_UNQUOTED: GenerationQuality = {
  status: "pass",
  passed: true,
  verdict: "YELLOW",
  issues: [],
  warnings: [
    {
      code: "unrelated_tag",
      field: "tags",
      severity: "warning",
      message: "Tag is not grounded in the supplied topic: feeling understood",
      tag: "feeling understood",
    },
    {
      code: "irrelevant_tag",
      field: "tags",
      severity: "warning",
      message:
        "The model review found this tag does not fit the video: feeling understood (The quote says the opposite: nobody hears the difference.)",
      tag: "feeling understood",
      reason: "The quote says the opposite: nobody hears the difference.",
      checked_by: "model",
    },
    {
      code: "hashtag_not_in_source",
      field: "hashtags",
      severity: "warning",
      message: "A hashtag must name something in the title, description or script: #hidingpain",
      hashtag: "#hidingpain",
    },
    {
      code: "irrelevant_hashtag",
      field: "hashtags",
      severity: "warning",
      message: "The model review found this hashtag does not fit the video: #hope (The quote is about hiding pain, not hope.)",
      hashtag: "#hope",
      reason: "The quote is about hiding pain, not hope.",
      checked_by: "model",
    },
    {
      code: "fewer_legitimate_alternatives",
      field: "titles",
      severity: "warning",
      message: "Only 2 materially distinct title alternative(s) passed; the result was not padded.",
    },
    {
      code: "claims_not_verified",
      field: "package",
      severity: "warning",
      message:
        "The wording could not be checked against the script by the model review (supported without evidence), so read the titles and description against your script yourself.",
      reason: "supported_without_evidence",
      unverified: [{ kind: "title", text: "Nobody hears the difference when I say I'm fine" }],
    },
  ],
  accepted_candidates: [
    { title: "I'm not okay, I've just gotten good at sounding like I am" },
    { title: "Nobody hears the difference when I say I'm fine" },
  ],
  rejected_candidates: [],
  sections: {
    format: { status: "pass", notes: [] },
    accuracy: {
      status: "not_verified",
      checked_by: ["rules", "model"],
      rejected: [],
      accepted_without_evidence: [
        { kind: "title", text: "Nobody hears the difference when I say I'm fine", note: "accepted, evidence not quoted" },
      ],
      review_status: "reviewed",
      not_verified_reason: "supported_without_evidence",
    },
    tags: {
      status: "warn",
      subject: 2,
      searched: 0,
      not_searched: 0,
      not_found: 0,
      not_asked: 0,
      unknown: 2,
      fixed: ["yt", "shorts"],
      notes: ["unrelated_tag", "irrelevant_tag"],
    },
  },
  summary:
    "No rule is broken, but the wording could not be checked against your script, so read the titles and description against it yourself. This says nothing about reach.",
  final: true,
  rules_version: "v3-2026-12",
};
