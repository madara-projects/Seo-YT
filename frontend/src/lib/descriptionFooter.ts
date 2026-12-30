import { asObject } from "./utils";

export type { DescriptionFooterSetting, UploadDescriptionFields } from "@/api/descriptionFooterTypes";

/**
 * The channel footer as the package views use it. The footer holds the lines
 * every upload needs (the music credit, a subscribe line, links); what is
 * copied and exported is the description with the footer after it, so a
 * credit can no longer be forgotten. A payload from before the footer existed
 * copies the description alone, as it always did. See
 * `api/descriptionFooterTypes.ts` for the server's keys.
 */
export interface UploadDescription {
  /** The generated description, as the quality checks saw it. */
  description: string;
  /** What to paste into YouTube Studio: the description and the footer. */
  uploadDescription: string;
  /** The footer that was appended; "" when none is set. */
  footer: string;
  warning: string | null;
}

/** The server's limit, used until it has said otherwise. */
export const FOOTER_MAX_LENGTH = 1500;

/**
 * Characters as the server counts them: Unicode code points. `.length` counts
 * UTF-16 units, so an emoji would count twice and a footer the server accepts
 * would read as over the limit.
 */
export function footerLength(text: string): number {
  return Array.from(text).length;
}

function text(value: unknown): string {
  return typeof value === "string" ? value : "";
}

/**
 * The upload-ready description of one package object: the object that holds
 * `description` also holds its footer keys, so the two always come from the
 * same place (a language package's description never takes the top-level
 * footer text built for another description).
 */
export function uploadDescriptionOf(source: unknown): UploadDescription {
  const pkg = asObject(source);
  const description = text(pkg.description);
  const upload = text(pkg.upload_description);
  const warning = text(pkg.upload_description_warning).trim();
  return {
    description,
    // An empty upload text falls back, so a missing key never copies nothing.
    uploadDescription: upload.trim() ? upload : description,
    footer: text(pkg.description_footer).trim(),
    warning: warning || null,
  };
}

/** The count beside a description: its own length, and the copied length once a footer is added. */
export function descriptionCount(upload: UploadDescription): string {
  const own = `${upload.description.length} chars`;
  return upload.footer ? `${own} · ${upload.uploadDescription.length} with footer` : own;
}
