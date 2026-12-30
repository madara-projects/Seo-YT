import type { PackageOption } from "@/api/types";
import { creatorThumbnailConcern, thumbnailLineView } from "@/lib/packages";

/**
 * What the backend says about a package's thumbnail text, shown wherever
 * that text is: the line the accuracy check refused (and whether another one
 * stood in for it), why no line is suggested, and, on a Short, where a
 * thumbnail is and is not shown. A line the creator wrote and the check
 * raised a concern about is never hidden: the concern is said beside it, and
 * the decision is left to them. Nothing is shown for a package that carries
 * none of these.
 */
export function ThumbnailNotes({
  option,
}: {
  option: Pick<
    PackageOption,
    "thumbnailNote" | "thumbnailTextReplaced" | "thumbnailText" | "thumbnailSource" | "thumbnailConcern"
  >;
}) {
  const replaced = String(option.thumbnailTextReplaced ?? "").trim();
  const concern = creatorThumbnailConcern(option);
  // The backend's note already says the concern when it opens with it: it is shown once, as the concern.
  const note = concern.fromNote ? "" : String(option.thumbnailNote ?? "").trim();
  if (!replaced && !note && !concern.text) return null;
  const stoodIn = thumbnailLineView(option).suggested;
  return (
    <>
      {concern.text ? (
        <p
          className="rounded-lg border border-tone-warn-border bg-tone-warn-bg px-2.5 py-1.5 text-xs leading-relaxed text-foreground"
          data-testid="thumbnail-concern"
        >
          {concern.text}
        </p>
      ) : null}
      {replaced ? (
        <p className="text-xs leading-relaxed text-muted-foreground" data-testid="thumbnail-replaced">
          {stoodIn ? (
            <>
              Replaces <q className="text-foreground">{replaced}</q>, which the accuracy check refused because it did
              not match your script.
            </>
          ) : (
            <>
              The accuracy check refused <q className="text-foreground">{replaced}</q> because it did not match your
              script, and no other line stood in for it.
            </>
          )}
        </p>
      ) : null}
      {note ? (
        <p className="text-xs leading-relaxed text-muted-foreground" data-testid="thumbnail-note">
          {note}
        </p>
      ) : null}
    </>
  );
}
