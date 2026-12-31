/**
 * The channel-wide description footer (Settings → Description footer).
 *
 * The server keeps the footer out of the quality checks and returns three
 * keys beside every package description instead, worked out when the package
 * is read (never saved), from the footer as it is now:
 *
 *  - `upload_description`: the description, a blank line, then the footer;
 *    the same as the description when no footer is set.
 *  - `description_footer`: the footer that was applied ("" when none).
 *  - `upload_description_warning`: set when the two together pass YouTube's
 *    5,000-character limit, or when the footer could not be read.
 *
 * A payload from before the footer existed has none of them.
 */
export interface UploadDescriptionFields {
  upload_description?: string;
  description_footer?: string;
  upload_description_warning?: string | null;
}

/** `GET` and `PUT /api/settings/description-footer`. */
export interface DescriptionFooterSetting {
  /** "" when no footer is set. */
  footer?: string;
  /** Null when no footer is set. */
  updated_at?: string | null;
  /** In characters (Unicode code points), as the server counts them. */
  max_length?: number;
}
