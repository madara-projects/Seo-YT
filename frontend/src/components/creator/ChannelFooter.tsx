import { AlertTriangle } from "lucide-react";
import { Link, useInRouterContext } from "react-router-dom";
import { cn } from "@/lib/utils";
import type { UploadDescription } from "@/lib/descriptionFooter";

const LINK_CLASSES =
  "rounded-md font-medium text-brand hover:underline focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring";

/**
 * A link to Settings. The package views are also rendered on their own (in
 * tests, and inside the History drawer's portal), so outside a router this
 * falls back to a plain link rather than throwing.
 */
function SettingsLink({ children, className }: { children: React.ReactNode; className?: string }) {
  const inRouter = useInRouterContext();
  return inRouter ? (
    <Link to="/settings" className={cn(LINK_CLASSES, className)}>
      {children}
    </Link>
  ) : (
    <a href="/settings" className={cn(LINK_CLASSES, className)}>
      {children}
    </a>
  );
}

/**
 * What follows the generated description when it is copied: the channel
 * footer from Settings, set apart and muted so it never reads as generated
 * text (the quality check never sees it). Without a footer, one quiet hint
 * says where to add one; `hint={false}` leaves it out where another part of
 * the same view already shows it. A description that would pass YouTube's
 * limit with the footer gets the server's warning here.
 */
export function ChannelFooter({ upload, hint = true }: { upload: UploadDescription; hint?: boolean }) {
  return (
    <>
      {upload.footer ? (
        <div
          className="space-y-1.5 rounded-xl border border-dashed border-border bg-muted/40 p-3.5 sm:p-4"
          data-testid="channel-footer"
        >
          <div className="flex flex-wrap items-center justify-between gap-2">
            <p className="text-[0.6875rem] font-medium uppercase tracking-[0.08em] text-muted-foreground">
              Channel footer · from Settings
            </p>
            <SettingsLink className="text-xs">Edit in Settings</SettingsLink>
          </div>
          <p className="whitespace-pre-wrap break-words text-[0.8125rem] leading-relaxed text-muted-foreground">
            <span className="block max-w-[80ch]">{upload.footer}</span>
          </p>
        </div>
      ) : hint ? (
        <p className="text-xs leading-relaxed text-muted-foreground" data-testid="channel-footer-hint">
          Add a channel footer (music credit, links) in <SettingsLink>Settings</SettingsLink> to include it every time
          you copy.
        </p>
      ) : null}
      {upload.warning ? (
        <p
          className="flex gap-2 rounded-xl border border-tone-warn-border bg-tone-warn-bg px-3.5 py-2.5 text-xs leading-relaxed text-foreground"
          data-testid="upload-description-warning"
        >
          <AlertTriangle className="mt-0.5 size-3.5 shrink-0 text-tone-warn" aria-hidden="true" />
          <span className="min-w-0 break-words">{upload.warning}</span>
        </p>
      ) : null}
    </>
  );
}

