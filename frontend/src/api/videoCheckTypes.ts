/**
 * `POST /api/video-check`: what a published video's public data shows, read
 * against YouTube's own rules and guidance.
 *
 * Every field is optional and nullable on purpose. The backend leaves a value
 * out rather than guess it (a hidden like count is not zero), so the page
 * renders an absent value as "Unavailable" and never as a number.
 */

export interface VideoCheckRequest {
  /** A YouTube link or a bare video ID, as typed. */
  url: string;
}

export interface VideoCheckVideo {
  id?: string | null;
  title?: string | null;
  description?: string | null;
  tags?: string[] | null;
  hashtags?: string[] | null;
  /** ISO 8601. */
  published_at?: string | null;
  age_hours?: number | null;
  duration_seconds?: number | null;
  is_short?: boolean | null;
  category?: string | null;
  audio_language?: string | null;
  /** The language set for the title and description. */
  text_language?: string | null;
  /** A boolean, or the server's own wording when it is not a plain yes or no. */
  captions?: boolean | string | null;
  views?: number | null;
  likes?: number | null;
  comments?: number | null;
}

export interface VideoCheckChannel {
  title?: string | null;
  /** Null when the channel hides its subscriber count. */
  subscribers?: number | null;
  video_count?: number | null;
  description_present?: boolean | null;
  country?: string | null;
  keywords_present?: boolean | null;
}

/** `problem` breaks a rule or limit, `improve` is official guidance, `ok` and `info` need no action. */
export type VideoCheckSeverity = "problem" | "improve" | "ok" | "info";

export interface VideoCheckFinding {
  id?: string | null;
  /** One of `VideoCheckSeverity`; anything else is shown under "Good to know". */
  severity?: string | null;
  title?: string | null;
  detail?: string | null;
  /** Usually the https URL of a YouTube Help page; may be plain text or empty. */
  source?: string | null;
  /**
   * "context" frames the video (its age, what a view counts, the channel);
   * "check" is something found in its own title, description, tags or
   * settings. Absent on a report kept from before the server sent it.
   */
  group?: "context" | "check" | string | null;
}

export interface VideoCheckResponse {
  video?: VideoCheckVideo | null;
  channel?: VideoCheckChannel | null;
  findings?: VideoCheckFinding[] | null;
  /** The video is too new for its public counts to say anything yet. */
  too_early?: boolean | null;
  /** What cannot be read from outside the channel, in the server's words. */
  unknowable?: string[] | null;
  /** ISO 8601: when the report was built, which for a cached one is earlier than now. */
  checked_at?: string | null;
  /** True when the report came from the server's 15-minute memory and no quota was spent on this request. */
  cached?: boolean | null;
}
