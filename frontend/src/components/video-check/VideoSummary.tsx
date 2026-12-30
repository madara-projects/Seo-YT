import { Hash, Tags, Tv, Video } from "lucide-react";
import { Badge } from "@/components/common/Badge";
import { EvidenceChip } from "@/components/common/EvidenceChip";
import { Field, Panel, Stat } from "@/components/common/Panel";
import { SectionTitle } from "@/components/common/SectionTitle";
import { youtubeWatchUrl } from "@/lib/channelFormat";
import { formatCompact, formatSeconds } from "@/lib/format";
import { historyDate } from "@/lib/historyFormat";
import {
  TAG_LENGTH_LIMIT,
  ageLabel,
  captionsLabel,
  cleanStrings,
  hashtagLabel,
  languageLabel,
  textOrUnavailable,
  yesNoLabel,
  youtubeTagLength,
} from "@/lib/videoCheckFormat";
import type { VideoCheckChannel, VideoCheckVideo } from "@/api/videoCheckTypes";
import { ExternalLink } from "./ExternalLink";

const PUBLIC_VIEW_NOTE =
  "A public view on a Short counts each time it starts to play, so it means 'shown and started', not 'watched'.";

function ChipList({ items, label }: { items: string[]; label: string }) {
  return (
    <ul aria-label={label} className="flex flex-wrap gap-1.5">
      {items.map((item, index) => (
        <li
          key={`${item}-${index}`}
          className="max-w-full break-words rounded-md bg-muted px-2 py-0.5 text-xs font-medium text-foreground ring-1 ring-inset ring-border"
        >
          {item}
        </li>
      ))}
    </ul>
  );
}

function Quiet({ children }: { children: React.ReactNode }) {
  return <p className="text-[0.8125rem] leading-relaxed text-muted-foreground">{children}</p>;
}

/**
 * The video as the public can see it: its counts, settings, channel facts,
 * tags and hashtags. Everything here is an observation, so nothing is graded.
 */
export function VideoSummary({
  video,
  channel,
}: {
  video: VideoCheckVideo;
  channel: VideoCheckChannel;
}) {
  const videoId = typeof video.id === "string" ? video.id : undefined;
  const watchUrl = youtubeWatchUrl(videoId);
  const title = textOrUnavailable(video.title, "Title unavailable");
  const channelTitle = textOrUnavailable(channel.title, "Channel unavailable");
  const description = typeof video.description === "string" ? video.description.trim() : "";
  const tagsKnown = Array.isArray(video.tags);
  const tags = cleanStrings(video.tags);
  const hashtagsKnown = Array.isArray(video.hashtags);
  const hashtags = cleanStrings(video.hashtags).map(hashtagLabel);

  return (
    <Panel
      icon={Video}
      title={
        watchUrl ? (
          <ExternalLink href={watchUrl} className="break-words font-semibold text-foreground hover:text-brand">
            {title}
          </ExternalLink>
        ) : (
          <span className="break-words">{title}</span>
        )
      }
      description={`${channelTitle} · ${ageLabel(video.age_hours)}`}
      aside={
        <>
          {typeof video.is_short === "boolean" ? (
            <Badge variant={video.is_short ? "brand" : "neutral"}>{video.is_short ? "Short" : "Long video"}</Badge>
          ) : null}
          <EvidenceChip tone="info">Public counts</EvidenceChip>
        </>
      }
      contentClassName="space-y-6"
    >
      <div className="space-y-3">
        <dl className="grid grid-cols-1 gap-3 sm:grid-cols-3">
          <Stat label="Views" value={formatCompact(video.views)} />
          <Stat label="Likes" value={formatCompact(video.likes)} />
          <Stat label="Comments" value={formatCompact(video.comments)} />
        </dl>
        <Quiet>{PUBLIC_VIEW_NOTE}</Quiet>
      </div>

      <dl className="grid grid-cols-2 gap-x-5 gap-y-4 sm:grid-cols-3 2xl:grid-cols-6">
        <Field label="Published">{historyDate(video.published_at)}</Field>
        <Field label="Duration" mono>
          {formatSeconds(video.duration_seconds)}
        </Field>
        <Field label="Category">{textOrUnavailable(video.category)}</Field>
        <Field label="Audio language">{languageLabel(video.audio_language)}</Field>
        <Field label="Title language">{languageLabel(video.text_language)}</Field>
        <Field label="Captions">{captionsLabel(video.captions)}</Field>
      </dl>

      <div className="space-y-3 border-t border-border pt-5">
        <SectionTitle icon={Tv}>Channel</SectionTitle>
        <dl className="grid grid-cols-2 gap-x-5 gap-y-4 sm:grid-cols-3 2xl:grid-cols-5">
          <Field label="Subscribers">{formatCompact(channel.subscribers, "Hidden or unavailable")}</Field>
          <Field label="Videos on the channel">{formatCompact(channel.video_count)}</Field>
          <Field label="Channel description present">{yesNoLabel(channel.description_present)}</Field>
          <Field label="Channel keywords present">{yesNoLabel(channel.keywords_present)}</Field>
          <Field label="Country">{textOrUnavailable(channel.country)}</Field>
        </dl>
      </div>

      <div className="grid gap-5 border-t border-border pt-5 lg:grid-cols-2">
        <div className="space-y-3">
          <SectionTitle icon={Tags}>Tags</SectionTitle>
          {tags.length ? (
            <>
              <ChipList items={tags} label="Tags on this video" />
              <Quiet>
                <span className="numeric font-medium text-foreground">
                  {youtubeTagLength(tags).toLocaleString("en")} of {TAG_LENGTH_LIMIT}
                </span>{" "}
                characters, counted the way YouTube counts them: one for each separator between tags and two extra
                for each tag that contains a space.
              </Quiet>
            </>
          ) : (
            <Quiet>{tagsKnown ? "No tags on this video" : "Tags unavailable"}</Quiet>
          )}
        </div>
        <div className="space-y-3">
          <SectionTitle icon={Hash}>Hashtags</SectionTitle>
          {hashtags.length ? (
            <ChipList items={hashtags} label="Hashtags on this video" />
          ) : (
            <Quiet>{hashtagsKnown ? "No hashtags found on this video" : "Hashtags unavailable"}</Quiet>
          )}
        </div>
      </div>

      {description ? (
        <details className="group rounded-xl border border-border/80 bg-elevated">
          <summary className="cursor-pointer rounded-xl px-3.5 py-2.5 text-[0.8125rem] font-medium text-foreground focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring">
            Description as published
          </summary>
          <p className="whitespace-pre-wrap break-words border-t border-border/80 px-3.5 py-3 text-[0.8125rem] leading-relaxed text-muted-foreground">
            {description}
          </p>
        </details>
      ) : null}
    </Panel>
  );
}
