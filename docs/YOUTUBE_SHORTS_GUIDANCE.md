# YouTube Shorts: what YouTube itself says (sourced sheet)

Compiled 24 December 2026 from YouTube's own pages. Purpose: rebuild the pre-upload quality gate on real rules.

**Tags used on every bullet**

- `[official limit]` = hard limit or enforceable policy published by YouTube/Google.
- `[official guidance]` = advice or explanation published by YouTube (Help, blog.youtube, TeamYouTube post, or a YouTube employee quoted by a reputable outlet; the outlet is named when the statement was not read first-hand).
- `[folklore]` = widely repeated, but no official source found.

**Reading notes**

- YouTube Help pages show no "last updated" date. Unless a date is given, the bullet reflects the page as read on 24 Dec 2026.
- Rules are paraphrased, not quoted. Follow the URL for exact wording.
- "Shorts differ" marks where the Shorts rule is not the same as for long videos.

---

## 1. How the Shorts feed chooses what to show

**Ranking signals**

- `[official guidance]` Shorts are ranked on two things: how the Short performs, and personalization for each viewer. The system states it has no preference for any type or format of Short. https://support.google.com/youtube/answer/11914225?co=YOUTUBE._YTVideoType%3Dshorts
- `[official guidance]` Performance is read in three steps. (1) When shown, does the viewer choose to watch, ignore it, or tap "not interested". (2) Do they stay: the named signals are percentage of viewers who chose to view, average view duration, and average percentage viewed. (3) Did they enjoy it: likes and post-watch survey answers. Same URL as above.
- `[official guidance]` Personalization uses Shorts and channels the viewer enjoyed before, topics they watch, and trending songs or sampled audio they engaged with. Watch and search history are both named. Same URL.
- `[official guidance]` Three outside factors change reach even when metrics are good: topic interest, competition from other channels' Shorts, and seasonality. Same URL.
- `[official guidance]` Shares are **not** in the Shorts signal list on that page. Comments are not listed either. Treat "shares/comments boost the Short" as unconfirmed for Shorts.
- `[official guidance]` For short content, relative watch time (percentage viewed) matters more than absolute watch time; for long content the reverse. https://support.google.com/youtube/answer/141805 (general FAQ)
- `[official guidance]` Likes and dislikes are "some of hundreds" of signals; they matter somewhat, not decisively. https://support.google.com/youtube/answer/141805
- `[official guidance]` 25 Jun 2026: on Shorts the thumbs-up became a heart and the dislike button was retired. Viewers now tune the feed with "Not interested" and "Don't recommend this channel". https://blog.youtube/news-and-events/youtube-shorts-experience-updates-features/
- `[official guidance]` Shorts differ: YouTube built separate recommendation systems for Shorts and long-form. It reports no evidence that Shorts hurt long-form performance. (6 May 2025) https://blog.youtube/creator-and-artist-stories/debunking-common-myths-about-youtube-shorts/ and https://support.google.com/youtube/answer/11914225?co=YOUTUBE._YTVideoType%3Dshorts
- `[official guidance]` Shorts differ: in the feed the viewer does not pick from a thumbnail; they are shown the Short and stay or swipe. So the "click" decision is the first second or two of the video itself, not the packaging. (Todd Sherman, Shorts product lead, Aug 2023, reported by TechCrunch.) https://techcrunch.com/2023/08/25/youtube-demystifies-the-shorts-algorithm-views-and-answers-other-creator-questions/
- `[official guidance]` AI-made videos can be recommended as widely as non-AI videos. https://support.google.com/youtube/answer/16089387

**New, small, or restarted channels**

- `[official guidance]` A 2022 Creator Insider Q&A said every Short gets a chance whatever the channel or its number of videos, and that performance depends on people choosing to watch rather than skip. (Reported by Search Engine Journal, 29 Jul 2022; video not re-watched here.) https://www.searchenginejournal.com/youtube-shorts-algorithm-explained/494671/
- `[official guidance]` The system may try a Short on a first "seed" audience; depending on the response, traffic grows or tapers off. No numbers or durations were given. (Todd Sherman, Aug 2023, via TechCrunch, URL above.)
- `[official guidance]` One under-performing video does not by itself hurt a channel. The system relies mostly on video-level and audience-level signals. What does lower channel views is viewers no longer watching most of the channel's videos when offered. https://support.google.com/youtube/answer/141805
- `[official guidance]` Taking a break from uploading showed no link with changes in views in YouTube's own study. Same URL.
- `[official guidance]` Old videos can take off later; viewers do not watch in date order. (FAQ above, and Rene Ritchie, 28 Jun 2024: the system keeps offering a video to new viewers it may match.) https://blog.youtube/creator-and-artist-stories/renes-top-five-june-28-2024/
- `[official guidance]` Channel history **does** matter in one confirmed case: since 1 Oct 2026, channels identified as primarily re-uploading other creators' videos without significant changes get less Shorts-feed distribution. See section 12.
- `[folklore]` "A new Short gets a fixed test batch of N views", "the first 1/24/48 hours decide everything", "new channels sit in a sandbox", "below 60% viewed the Short is dead". No official source found for any number or time window.
- `[folklore]` "An old channel with dead videos poisons every new Short." No official source found; the FAQ above points the other way, except for the re-upload case.
- `[official guidance]` Deleting and re-posting a Short to "retry" it is discouraged and may be treated as spam. (Sherman, Aug 2023, via TechCrunch.)

**How Shorts views are counted (2025 and 2026 changes)**

- `[official limit]` Since 31 Mar 2025 a Shorts view counts each time the Short starts to play or replays, with no minimum watch time. The old, stricter metric is now "Engaged views". https://support.google.com/youtube/answer/10059070
- `[official limit]` Since 24 Aug 2026 the same first-frame counting applies to all formats. An engaged view means clicking to watch or watching past the first seconds. Recommendations did not change. (19 Aug 2026) https://blog.youtube/inside-youtube/engaged-views-youtube-explained/
- `[official limit]` From Nov 2026 public view counts also include estimated co-viewers on TV screens; engaged views do not. https://support.google.com/youtube/answer/12220281
- `[official limit]` Money and eligibility still use engaged/qualified Shorts views, not public views. https://support.google.com/youtube/answer/10059070
- Consequence for the tool: a public view count on a Short now means "was shown and started", much like an impression. It is not evidence anybody watched.

---

## 2. Titles

- `[official limit]` Maximum 100 characters. The characters `<` and `>` are not allowed. https://developers.google.com/youtube/v3/docs/videos (snippet.title) and https://support.google.com/youtube/answer/10059070
- `[official guidance]` Be accurate: the title must represent the video. A misleading title makes viewers leave, which hurts discovery. https://support.google.com/youtube/answer/12340300
- `[official guidance]` Be short; viewers may see only part of a title. Put the most important words first; keep episode numbers and branding for the end. Same URL.
- `[official guidance]` Limit ALL CAPS and emoji; use them sparingly for emphasis. Same URL. The performance FAQ lists all-caps or repeated exclamation marks under titles to avoid. https://support.google.com/youtube/answer/141805
- `[official guidance]` Avoid titles that are deceiving, clickbaity, sensational, shocking, disgusting, violent or indecent. These can turn viewers away and in some cases lead to removal. https://support.google.com/youtube/answer/141805
- `[official guidance]` Pick 1–2 main words that describe the video and place them prominently in both title and description. https://support.google.com/youtube/answer/12948449
- `[official guidance]` Two valid title styles: searchable (says plainly what the video is) and intriguing (sparks curiosity). Choose by where viewers will find the video. https://support.google.com/youtube/answer/12340300
- `[official guidance]` Changing a title does not itself re-rank a video; any change comes from viewers reacting differently. Do not change what works. https://support.google.com/youtube/answer/141805
- `[official guidance]` Shorts titles (Apr 2025 blog): clear and engaging. Nothing more specific is published for Shorts. https://blog.youtube/creator-and-artist-stories/your-guide-to-getting-started-with-youtube-shorts/
- `[official limit]` Shorts differ: title and thumbnail A/B testing is not available for Shorts. https://support.google.com/youtube/answer/13861714
- `[official guidance]` Hashtags are allowed in titles and become links to a hashtag results page. https://support.google.com/youtube/answer/6390658
- **How many title characters show in the Shorts feed:** no official source found. Any "first 40 characters" number is `[folklore]`; "key words first" is the only official rule.
- **Is `#shorts` in the title needed or useful:** no current official page says so. See section 4.
- **Emoji:** no official count limit; only "limit" (above). Any fixed number is a house rule.

---

## 3. Descriptions

- `[official limit]` Maximum 5,000 characters; `<` and `>` not allowed. https://developers.google.com/youtube/v3/docs/videos (snippet.description) and https://support.google.com/youtube/answer/12948449
- `[official limit]` Shorts differ: URLs typed in Shorts descriptions and Shorts comments are **not clickable** (anti-spam). @mentions and #hashtags there stay clickable. https://support.google.com/youtube/answer/13748639
- `[official limit]` Clickable from a Short: the "related video" link, channel profile links, Shopping affiliate links, remix/green-screen attribution, external brand-deal links. Same URL.
- `[official guidance]` Search matches the query against the video and the description text. Use the first lines to say what the video is, since that is what viewers see first. https://support.google.com/youtube/answer/12948449
- `[official guidance]` Every video should have a unique description. Same URL.
- `[official guidance]` Shorts descriptions (Apr 2025 blog): brief, add context, invite engagement. https://blog.youtube/creator-and-artist-stories/your-guide-to-getting-started-with-youtube-shorts/
- `[official limit]` Lists of plain keywords ("descriptive tags") or repeated sentences in the description are prohibited and can get a video removed or penalized. https://support.google.com/youtube/answer/6390658 and https://support.google.com/youtube/answer/146402
- `[official guidance]` Search ranking (all formats) depends on how well title, description and video content match the query, and on which videos get the most engagement for that query. https://support.google.com/youtube/answer/141805
- `[official guidance]` Shorts appear in search results; there the metadata match and whether viewers click and watch decide the rank. https://support.google.com/youtube/answer/11914225?co=YOUTUBE._YTVideoType%3Dshorts
- `[folklore]` "Long keyword-rich descriptions make the Shorts feed push a Short." No official source found. The official Shorts-feed signals (section 1) are all viewer behaviour; description text is only named for search.

---

## 4. Hashtags and the definition of a Short

**Definition of a Short**

- `[official limit]` A video uploaded after 15 Oct 2024 that is square or vertical and up to 3 minutes long is categorized as a Short. https://support.google.com/youtube/answer/15424877 and https://support.google.com/youtube/answer/12779649
- `[official limit]` Maximum Shorts resolution is 1080p. https://support.google.com/youtube/answer/10059070
- `[official limit]` A Short longer than 1 minute with any active copyright claim is blocked worldwide and cannot be recommended or monetized (no channel penalty). https://support.google.com/youtube/answer/15424877
- `[official guidance]` No length inside the limit is favoured; length should fit the story. (Sherman, Aug 2023, via TechCrunch.)
- **Is `#shorts` required to be treated as a Short:** none of the current official pages on creating, uploading or defining Shorts mention it. Classification is by shape and length. "You must add #shorts" is `[folklore]` today (it was YouTube's advice in 2020–21).
- `[official guidance]` The Apr 2025 blog still names #Shorts and #YouTubeShorts as "popular choices" next to niche hashtags. So it is harmless and optional, not required. https://blog.youtube/creator-and-artist-stories/your-guide-to-getting-started-with-youtube-shorts/
- `[official guidance]` Hashtags can be useful but are not required. (Sherman, Aug 2023, via TechCrunch.)

**Hashtag rules** (all from https://support.google.com/youtube/answer/6390658)

- `[official limit]` More than 60 hashtags on one video: every hashtag is ignored. Over-tagging can also remove the video from uploads or search.
- `[official limit]` Up to three hashtags from the description, the ones judged most engaging, are shown by the title. All of them remain in the description.
- `[official limit]` No spaces inside a hashtag.
- `[official limit]` Hashtags must be directly related to the video. Misleading or unrelated hashtags can get the video removed.
- `[official limit]` No harassing, hateful, sexual or vulgar hashtags (removal or age restriction).
- `[official guidance]` More hashtags means each one is less relevant to searchers.
- `[official guidance]` Hashtags link to a results page of other videos with that hashtag, and help viewers find related content through search.
- `[folklore]` "Use exactly 3 / 5 / 15 hashtags." No official number other than "up to three shown" and "over 60 ignored".

---

## 5. Tags (the hidden keyword field)

- `[official guidance]` Tags play a minimal role in discovery. Title, thumbnail and description matter more. Tags help mainly when the topic is commonly misspelled. https://support.google.com/youtube/answer/146402
- `[official guidance]` The performance FAQ answers "How important are tags?" with: not important; they mostly correct spelling mistakes. https://support.google.com/youtube/answer/141805
- `[official limit]` Total tag length is at most 500 characters. Each separator between tags counts as one character, and a tag containing a space counts two extra characters (it is treated as quoted). https://developers.google.com/youtube/v3/docs/videos (snippet.tags[])
- `[official limit]` Inside that limit, tags over 100 characters, single-character tags and duplicate tags are silently dropped with no error. Same URL.
- `[official limit]` Putting excessive tags in the description is against the spam policy. https://support.google.com/youtube/answer/146402
- `[folklore]` "Fill all 500 characters", "tag order matters", "copy a competitor's tags to rank beside them". No official source found; the official position is that tags barely matter.
- Note for this tool: the fixed `yt` and `shorts` tags are harmless (two or more characters, not misleading) and can stay. They should not be scored as helping.

---

## 6. Misleading metadata, spam, deceptive practices

All bullets from the Spam policy unless noted: https://support.google.com/youtube/answer/2801973

- `[official limit]` Malicious clickbait is banned: titles, thumbnails, descriptions or imagery that trick people into clicking a video that does not deliver what was promised. Example given: a title promising a full match when the video is a clip.
- `[official limit]` The policy covers content, metadata and behaviour, including thumbnails, links, comments and posts, also on unlisted and private videos.
- `[official limit]` Automated or synthetic mass production is banned: using automation or AI to push out many similar videos with minimal changes. YouTube's example is a channel with the same background music and repetitive AI imagery across many videos, each reading an AI-written script. A few variations or tool tests are fine.
- `[official limit]` Scraped content is banned: re-posting others' material without commentary, educational value or unique editing.
- `[official limit]` Off-platform diversion: videos made only to send viewers to external sites.
- `[official limit]` Engagement manipulation is banned (bots, sub-for-sub, rewards for likes). Asking viewers to like, comment or subscribe is explicitly allowed.
- `[official limit]` Comment spam: many identical or deceptive comments to drive traffic.
- `[official limit]` Penalties: content removal, warning, strike, monetization suspension, or channel termination. AI disclosure does not excuse a violation.

**"What if" videos worded like real events**

- `[official limit]` Misinformation policy bans technically manipulated content that misleads and carries serious risk of egregious harm, and old footage passed off as a current event. Context given in the video, audio, title or description can qualify content for an exception. https://support.google.com/youtube/answer/10834785
- `[official limit]` Realistic AI depictions of an event that did not happen (for example a storm heading for a real city, a real person arrested) require the AI disclosure. https://support.google.com/youtube/answer/14328491
- `[official limit]` Not monetizable: content using deceptive imagery or narratives, such as realistic visuals that make viewers believe a fake celebrity death or natural disaster occurred. https://support.google.com/youtube/answer/1311392
- Assessment (not an official ruling): no page names hypothetical "what if" videos. A clearly animated hypothetical with a title that says it is hypothetical is outside all three rules. The risk appears when the title or thumbnail states the scenario as fact (no "what if", present or past tense, real names, words like "breaking" or "confirmed"), because that fits the clickbait definition, and with realistic visuals it also fits the disclosure and the not-monetizable example.

---

## 7. Language

- `[official guidance]` The video-language setting tells YouTube and contributors the original language of the video. It supports captions and is also used to help viewers find videos in their language. It can be corrected later. https://support.google.com/youtube/answer/6304325
- `[official limit]` API fields: `defaultLanguage` is the language of the title and description text; `defaultAudioLanguage` is the spoken language of the default audio track. `defaultLanguage` must be set before any localizations are added. https://developers.google.com/youtube/v3/docs/videos
- `[official guidance]` Translated titles and descriptions can be added per language; YouTube shows the matching version to matching viewers, and viewers can find the video by searching in that language. Translated metadata "may" increase reach. https://support.google.com/youtube/answer/6289575 and https://support.google.com/youtube/answer/4792576
- `[official limit]` Multi-language audio (uploading your own dubbed tracks) is available to channels with Advanced features, and works on a video or a Short. The default track follows the viewer's preferred language, inferred from watch history. https://support.google.com/youtube/answer/13338784
- `[official limit]` Advanced features come from enough channel history, or ID/video verification. https://support.google.com/youtube/answer/9890437
- `[official limit]` Automatic dubbing is on by default for eligible creators; others can enable early access in Advanced settings. Not dubbed: over 120 minutes, little speech, unsupported or undetected language, very fast speech, copyright claim. Dubbed videos are marked as auto-dubbed in the description. It can be turned off or set to manual review. https://support.google.com/youtube/answer/15569972
- `[official limit]` Dub pairs relevant here: English can be dubbed into Tamil, Hindi and about 18 other languages; Tamil source dubs into English only; Hindi source dubs into English and Bengali. Same URL. The page does not say whether Shorts are auto-dubbed.
- `[official guidance]` 27 dub languages; YouTube states dubbing has no negative effect on discovery, and suggests adding translated titles and descriptions. (Rene Ritchie, 15 May 2026) https://blog.youtube/creator-and-artist-stories/youtube-auto-dubbing-explained/
- `[official guidance]` Viewers can set preferred languages for audio, titles and descriptions. https://support.google.com/youtube/answer/13339776
- `[official guidance]` Channel country/location setting is not used for recommendations. https://support.google.com/youtube/answer/141805
- **Title language different from spoken language:** no official source found that discusses it, as a penalty or otherwise. The official mechanisms point one way: set the audio language to what is spoken, set the title/description language to what is written, and add translations as localizations instead of mixing languages in one title.

---

## 8. Category, made for kids, AI disclosure, monetization (YPP)

**Category**

- `[official limit]` The API requires a categoryId when a video's snippet is updated. https://developers.google.com/youtube/v3/docs/videos
- No official source found saying category affects recommendations or search. "Pick category X for more reach" is `[folklore]`.

**Made for kids**

- `[official limit]` Every video must be declared made for kids or not. Factors include child-appealing characters or toys, child actors, simple language aimed at children, and marketing to children. Animation that appeals to everyone is listed as general audience. https://support.google.com/youtube/answer/9528076
- `[official limit]` Made-for-kids videos lose comments, notification bell, personalized ads, cards/end screens, save to playlist and more. https://support.google.com/youtube/answer/9527654
- `[official guidance]` Made-for-kids videos are more likely to be recommended beside other kids' videos; a wrong setting can reduce recommendations, and YouTube may override it. https://support.google.com/youtube/answer/141805 and https://support.google.com/youtube/answer/9527654

**AI disclosure ("AI use" / altered or synthetic content)** — https://support.google.com/youtube/answer/14328491

- `[official limit]` Disclosure is required when AI-made or altered content seems realistic: a real person saying or doing something they did not, altered footage of a real event or place, a realistic scene that did not occur, or AI music that is the main focus.
- `[official limit]` Not required: clearly unrealistic or fully animated content, and production help (script, outline, title, thumbnail, captions, idea generation), beauty or colour filters, upscaling, and cloning your own voice for voice-over or dubs.
- `[official guidance]` Not stated: whether a text-to-speech voice that is not your own needs disclosure in an animated video. Non-music AI audio is mentioned only in the label rules. Treat as a judgment call.
- `[official limit]` Labels: on the player for photorealistic content or AI music; in the expanded description for animated or non-photorealistic content and non-music AI audio. YouTube may add a label automatically.
- `[official guidance]` Disclosure alone does not limit audience or monetization.
- `[official limit]` Repeated non-disclosure can lead to forced labels, removal, or YPP suspension.
- `[official limit]` API field: `status.containsSyntheticMedia` (for realistic altered/synthetic content). https://developers.google.com/youtube/v3/docs/videos

**YPP monetization policy** — https://support.google.com/youtube/answer/1311392

- `[official limit]` 15 Jul 2025: "repetitious content" was renamed "inauthentic content" and clarified to include repetitive or mass-produced content. YouTube called it a minor update; the reused-content policy did not change.
- `[official limit]` The page now has three named groups (clarification rolled out 16 Jul 2026 per TechCrunch, 20 Jul 2026: https://techcrunch.com/2026/07/20/youtube-clarifies-policies-around-ai-slop-and-upsetting-videos/ ):
  - *Generic or repetitive content*: looks template-made or interchangeable from video to video. Not monetizable examples include image slideshows or scrolling text with little narrative or commentary, the same storyline template reused, and AI content from generic templates with no original insight. Allowed: same intro/outro with different substance; a series where each episode has a distinct storyline or concept.
  - *Unsatisfying or off-putting content*: emotionally manipulative formulas, shock for views, AI clips stitched with no narrative, deceptive realistic visuals. Allowed: using AI or templates when the result shows the creator's own vision and gives real value, such as an invented character and story.
  - *AI personas on sensitive topics*: AI "experts" giving health, legal, financial or political advice.
- `[official limit]` Reused content also not monetizable: videos that only read out material the creator did not write, and compilations of others' clips without commentary. Policy is judged at channel level.
- `[official limit]` Reviewers look at main theme, most-viewed and newest videos, and metadata (titles, thumbnails, descriptions).
- Applied to AI-voiced animated Shorts and quote videos (assessment): AI voice and animation are not banned. The risk is sameness and lack of original substance: a quote read over a slideshow, in the same template every day, matches the "not allowed" examples; an original script, story or commentary around the quote, varied from video to video, matches the "allowed" examples.
- `[official limit]` Shorts YPP threshold: 1,000 subscribers and 10 million qualified Shorts views in 90 days. From 1 Feb 2027, earning Shorts ad revenue in a month also requires 10 million qualified Shorts views in the last 90 days. https://support.google.com/youtube/answer/12504220

---

## 9. Thumbnails for Shorts

- `[official limit]` A custom Shorts thumbnail can be uploaded in YouTube Studio (Content → Shorts → edit → Thumbnail → Upload file), also after publishing. Requires a verified account. https://support.google.com/youtube/answer/72431
- `[official guidance]` Rollout (24 Jul 2026): custom Shorts thumbnails started with YPP creators and expand over time. Desktop also offers three suggested frames; on mobile any frame can be picked in the YouTube app. https://blog.youtube/news-and-events/youtube-studio-custom-thumbnail-updates/
- `[official limit]` Recommended: 9:16, 2160×3840, minimum height 640 px, JPG or PNG, up to 50 MB on desktop. Daily upload limit applies. https://support.google.com/youtube/answer/72431
- `[official limit]` Thumbnails must follow Community Guidelines and must not mislead (sections 6 and thumbnail policy). Repeat violations can remove the custom thumbnail privilege for 30 days.
- `[official guidance]` Shorts differ: Shorts are mostly watched in the feed, where the thumbnail is not shown; thumbnails appear only at entry points (search, channel page, home shelf, subscriptions). YouTube did not want creators spending effort on them. (Sherman, Aug 2023 via TechCrunch; Apr 2025 blog says Shorts are mostly viewed in feed.)
- Exact list of surfaces where a Shorts thumbnail shows: no official source found.
- Consequence: thumbnail text is a minor item for Shorts and should not carry much weight in a gate.

---

## 10. Shorts features that affect reach or session value

- `[official limit]` Related video: one clickable link under the channel handle to another video, Short or live on the same channel (public or unlisted). Added after upload in Studio. Needs Advanced features. https://support.google.com/youtube/answer/14075157
- `[official guidance]` To turn Shorts views into longer sessions: set the related video, say and show the call to action in the last 5 seconds, and make the linked video deliver the promise in its first 5–10 seconds. (14 Jul 2026) https://blog.youtube/creator-and-artist-stories/youtube-related-videos-traffic-guide/
- `[official limit]` Pinning a comment needs Advanced features. URLs in Shorts comments are not clickable. https://support.google.com/youtube/answer/9890437 and https://support.google.com/youtube/answer/13748639 . No official statement found that a pinned comment affects reach.
- `[official limit]` Shorts in search: since 8 Jan 2026 search has a "Shorts" option in the Type filter, so viewers can include or exclude Shorts. "Sort by" became "Prioritize"; "View count" became "Popularity". https://support.google.com/youtube/thread/400586735
- `[official limit]` Remix: Shorts are opted in to remixing by default; video remixing can be turned off per Short. Remixes credit and link the original and can bring new viewers ("Remixed video" traffic source). https://support.google.com/youtube/answer/10623810
- `[official guidance]` Sounds: using trending sounds from the Audio Library raises the chance of appearing on sound pages. https://support.google.com/youtube/answer/11914225?co=YOUTUBE._YTVideoType%3Dshorts . Trending sound is not required for success (May 2025 myths post).
- `[official guidance]` Posting frequency: no minimum cadence is needed for videos to perform well; growth is not correlated with time between uploads; quality over quantity. https://support.google.com/youtube/answer/11914225?co=YOUTUBE._YTVideoType%3Dshorts and https://support.google.com/youtube/answer/141805
- `[official guidance]` The softer line also exists: keep a schedule you can maintain. https://support.google.com/youtube/answer/12921536
- `[official guidance]` Best time to post: publish time is not known to affect long-term performance. Posting when the audience is active can help early views only. https://support.google.com/youtube/answer/141805
- `[official guidance]` Uploading as unlisted and switching to public later does not hurt. Same URL.
- `[official guidance]` The upload flow in the app has a "Get feedback" button that analyses hook and pacing. https://support.google.com/youtube/answer/10059070
- `[official guidance]` Shorts Series (seasons and episodes) exists since Sep 2026. https://blog.youtube/news-and-events/innovation-youtube-era-made-on-viewers-creators/
- "Topics" as a creator-set Shorts field: no official source found.
- `[folklore]` "Post 3 Shorts a day", "post at 6 pm", "pin a comment to boost the algorithm". No official source; the first two are contradicted above.

---

## 11. Analytics to judge a Short honestly

Metric definitions: https://support.google.com/youtube/answer/12220281 , https://support.google.com/youtube/answer/9314355 , https://support.google.com/youtube/answer/12942217?co=YOUTUBE._YTVideoType%3Dshorts

- `[official guidance]` **Shown in feed**: times the Short was shown in the Shorts feed. This is the true "was it distributed" number.
- `[official guidance]` **How many chose to view** (also called viewed vs swiped away; newer pages call it **Stayed to watch**): percentage of times viewers stayed past the first seconds instead of swiping.
- `[official guidance]` **Engaged views**: times viewers stayed past the first seconds, loops excluded. Use this, not public views, to compare Shorts.
- `[official guidance]` **Average view duration** and **average percentage viewed**: computed only from engaged views, so swipers are excluded.
- `[official guidance]` **How viewers find your Shorts**: Shorts feed, YouTube search, channel pages, browse features, external, other; plus Sound pages and Remixed video.
- `[official guidance]` Likes and subscriber change per Short; compare against the channel's own typical performance.
- `[official guidance]` Compare Shorts with Shorts only, and do not measure every video against one viral hit. https://support.google.com/youtube/answer/12942217?co=YOUTUBE._YTVideoType%3Dshorts
- Inference from the definitions (not stated outright): thumbnail impressions and click-through rate are thumbnail metrics; the Shorts feed has no thumbnail step, so they describe only search/browse traffic.
- **Benchmarks:** none official. YouTube publishes no "good" value for stayed-to-watch, percentage viewed, or anything else. Figures such as 60–70% viewed or 65% retention are `[folklore]`.
- Honest reading order for one Short: (1) Shown in feed — near zero means it was hardly distributed, so nothing can be concluded about the content; (2) stayed to watch — hook; (3) average percentage viewed — body; (4) likes and subs per engaged view — satisfaction; (5) traffic sources — feed vs search.

---

## 12. Official changes in 2025–2026 worth knowing

- `[official limit]` 31 Mar 2025: Shorts views count every start or replay. (section 1)
- `[official guidance]` 6 May 2025: separate recommendation systems for Shorts and long-form confirmed. (section 1)
- `[official limit]` 15 Jul 2025: YPP "inauthentic content" rename. 16 Jul 2026: three named groups. (section 8)
- `[official limit]` 8 Jan 2026: search Type filter for Shorts. (section 10)
- `[official guidance]` 21 Jan 2026: CEO letter says YouTube is reducing the spread of low-quality, repetitive AI content; Shorts average 200 billion daily views; image posts are entering the Shorts feed. https://blog.youtube/inside-youtube/the-future-of-youtube-2026/
- `[official guidance]` 19 May 2026: "Ask YouTube" conversational search (US Premium first) draws on both long videos and Shorts; AI remix of Shorts with link back; creators can opt out. https://blog.youtube/news-and-events/youtube-news-google-io-2026/
- `[official limit]` 25 Jun 2026: heart replaces thumbs-up, dislike retired on Shorts. (section 1)
- `[official limit]` 24 Jul 2026: custom Shorts thumbnails. (section 9)
- `[official limit]` 24 Aug 2026: first-frame view counting everywhere. Nov 2026: co-views in public counts. (section 1)
- `[official limit]` 1 Oct 2026 (TeamYouTube post): Shorts recommendations now further prioritize original content and cut the reach of content re-uploaded from other creators with nothing added. Channels identified as mainly aggregating or re-uploading will likely get less Shorts-feed distribution. Minor technical edits or template-based changes do not count as adding value; own commentary, unique edits or storytelling do. https://support.google.com/youtube/blog/470890423/prioritizing-original-content-on-shorts
- `[official limit]` Spam policy now names AI mass production explicitly. (section 6; date of that wording not shown)
- `[official limit]` 1 Feb 2027 (announced): monthly 10M qualified-views threshold for Shorts ad revenue. (section 8)

---

## 13. What a pre-upload checker can verify from text alone

### A. Hard checks (fail the gate; each maps to an official limit)

| # | Check | Threshold |
|---|-------|-----------|
| A1 | Title present, length | 1–100 characters |
| A2 | Title and description characters | no `<` or `>` |
| A3 | Description length | ≤ 5,000 characters |
| A4 | Hashtag count, title + description together | ≤ 60 (above 60 all are ignored) |
| A5 | Hashtag format | no spaces; no profanity, slurs, sexual terms |
| A6 | Tags total length | ≤ 500, counting 1 per separator and +2 for each tag containing a space |
| A7 | Each tag | 2–100 characters; no duplicates (otherwise silently dropped) |
| A8 | Description keyword stuffing | no bare comma/line lists of keywords, no repeated sentences |
| A9 | Shorts format declared | vertical or square, ≤ 180 s; if > 60 s, no claimed music |
| A10 | Made-for-kids answer present | yes/no must be set |
| A11 | AI-use answer present and consistent | "yes" required if visuals are realistic and show a real person, place or event that did not happen; "no" acceptable for clearly animated work |
| A12 | Language fields set | title/description language = language actually written; audio language = language actually spoken |
| A13 | Title claim delivered | every concrete promise in the title (number, name, outcome) appears in the script |

### B. Soft checks (warn; official guidance, thresholds are house choices)

- B1 Main 1–2 topic words appear early in the title and in the first line of the description. (Official: "important words first"; the character position is a house choice.)
- B2 Title restraint: no word run in ALL CAPS beyond one emphasis word, no `!!` or `??`, emoji kept minimal. (Official: "limit"; exact counts are house choices.)
- B3 Hypothetical framing: if the script is a "what if", the title must say so (what if / imagine / could / a question) and must not use words such as breaking, confirmed, just happened, or state the event as fact with real names.
- B4 Hashtags relevant: each hashtag's topic appears in title, description or script. Only three are displayed by the title, so the first three should be the specific ones; generic ones (#shorts) last.
- B5 Description unique: not near-identical to earlier packages from the same channel. Boilerplate should be a small share.
- B6 Template sameness across the channel's recent packages: same title pattern, same hook sentence, same structure. Flag as inauthentic-content and spam-policy risk.
- B7 Originality of substance: script contains the creator's own narrative or commentary, not only a quotation or text taken from elsewhere.
- B8 No URL used as the call to action in a Shorts description or pinned comment (not clickable). Suggest a related video instead.
- B9 Related video chosen (when the channel has Advanced features), with a spoken and visual call to action in the final seconds.
- B10 Title language and spoken language differ: warn, and suggest localized title/description entries. (No official rule; see section 7.)
- B11 Tags: informational only. Do not award points for tag count, tag order or filling 500 characters. Keep the fixed `yt` and `shorts` tags; add misspelling variants only if the topic is commonly misspelled.
- B12 Thumbnail text: low weight for Shorts; check only that it does not contradict the video.

### C. Things a text checker must NOT score (no official basis)

- Posting hour or day; uploads per day or week.
- Presence of `#shorts` as a requirement.
- Category choice as a reach factor.
- Tag volume or "SEO score" from tags.
- A fixed hashtag count such as exactly 3 or 5.
- Title length targets other than the 100 limit and "be succinct".
- Predicted views or "viral score". The feed's signals are viewer behaviour, which does not exist before upload.

### D. Only knowable after publishing (from YouTube Analytics)

- Shown in feed (was it distributed at all).
- Stayed to watch / how many chose to view (did the opening hold).
- Engaged views versus public views.
- Average view duration and average percentage viewed.
- Likes, subscribers gained, "not interested" (not shown to creators).
- Traffic sources: Shorts feed, search, channel pages, browse, external, sound pages, remixes.
- There is no official benchmark; compare with the channel's own earlier Shorts of the same type.

### E. The honest limit of any pre-upload gate

Every signal YouTube names for the Shorts feed is produced by viewers after the Short is shown: choosing to watch, staying, percentage viewed, likes, surveys. Title, description, hashtags and tags are named officially only for search matching, for accuracy, and for policy. A green pre-upload check can therefore mean "nothing here breaks a rule or misleads", never "this will get reach". The opening seconds of the video decide the feed outcome, and those can only be judged from the video and its analytics.
