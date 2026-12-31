# SEO YT Personal Growth Engine

SEO YT is a private, local-first YouTube research, packaging, analytics, and learning application for one creator. It runs in Docker on the creator's laptop and uses FastAPI, SQLite, Redis, the YouTube Data and Analytics APIs, and Google Gemini.

The application turns a real video script or content description into an upload-ready package, preserves that package in History, links it to the creator's published YouTube video, retrieves the actual uploaded metadata and performance, and gradually builds channel-specific evidence for future recommendations.

SEO YT is an advisory tool. It does not guarantee views, reach, CTR, virality, subscribers, or a fixed growth percentage.

## Current status

Current application version: `0.14.0`

Implemented and available now:

- Script/content analysis with a structured creator brief.
- Phase 4 truthful brief provenance (`creator_supplied`, `inferred`, `unknown`, or `unavailable`) with exact-quote, voice-over, visual, factual-claim, and constraint fields.
- Google Gemini generation with a clearly labeled local fallback when Gemini is unavailable.
- One selected output language per run to reduce Gemini quota use.
- English, Tamil, and Tanglish-oriented generation workflows.
- Up to five locally validated title variants without duplicate padding, plus description, tags, hashtags, upload-time evidence, and pacing guidance.
- One title and thumbnail package per final title, labelled by what that title does: Search, Browse, Search and browse, or, for a Short, Shorts feed. A label is never given by a title's position in the list.
- YouTube API research, competitor-result analysis, keyword/entity extraction, possible outlier signals, and transparent Opportunity Score components.
- Permanent SQLite package History.
- Explicit creator package selection persisted in SQLite with package ID, selection time, quality decision, metadata, and later video-link association.
- Read-only YouTube OAuth connection and channel analytics.
- Fail-closed package-to-owned-video linking with stored ownership provenance.
- Comparison of generated metadata with the actual uploaded title, description, tags, and hashtags.
- Separate current display snapshots and retryable 24-hour, 7-day, and 28-day evidence windows.
- Linked-video performance diagnosis with evidence and confidence labels.
- Cohort analytics and Gemini learning guarded by one 5/10/20 evidence policy.
- Package-experiment persistence endpoints.
- Versioned SQLite migrations, verified backup-before-migration, enforced foreign keys, and transactional deletion.
- Local rate limiting, request IDs, security headers, encrypted OAuth refresh-token storage, Redis research caching, and SQLite WAL mode.
- Docker health check (written in Python; the image has no curl), localhost-only application binding, a read-only root filesystem, memory/CPU/process limits, and an unprivileged, read-only Redis. The production image contains no Node, browser tooling or test tooling.
- Truthful loading, unavailable, and evidence-provenance states across the interface, plus one shared frontend API/error layer that preserves request IDs.
- The Creator's optional detail groups (such as visuals, voice and length) are sent with the script in the single intentional Analyze request.
- Collector status clearly distinguishes disabled, dry-run, and unavailable/error states; collector remains disabled by default.
- The React interface at `/` covers every page (Dashboard, Creator, AI Shorts, History, Channel, Ideas, Demand, Audits, Video check, Experiments, Watchlist, Settings). It replaced the classic dashboard on 26 September 2026; the classic dashboard's static files and browser tests are gone, and its old addresses redirect to the same page.
- Creator page: choose Short or Long video, say which channel the video is for, and enter the script and optional details, then read the result in four tabs: Package, Compare options, Research and insights, and Before you publish (the Before you upload checklist, the decision, YouTube Studio test preparation for long videos, and the manual checklist).
- Deterministic local package comparison, evidence-aware decision summaries, manual pre-publish acknowledgments, safe copy, and full JSON export. Explicit package selection is saved to History; checklist state remains local, and neither action publishes or changes YouTube.
- AI Shorts page (3 October 2026): from a quote alone, one Google Flow prompt per 8-second part (two parts by default: Part 1 for Text to Video, Part 2 for Flow's Extend), the Flow steps, a first-frame on-screen text plan and a lean Shorts package written without YouTube research. The plan is saved with its package as a History run, which History marks with a link back to the plan.
- Upload-ready chapters (26 September 2026): a long video's valid creator chapters (first at 0:00, at least three, each at least 10 seconds, the final one checked against the stated length) are placed in the description you copy; Shorts and invalid lists get none.
- Opportunity Score transparency (26 September 2026): each score shows its five inputs with weights and sources, missing-data warnings and a confidence level, and a Dashboard card compares past scores with your published videos' results once there is enough evidence.
- Accuracy and rules check (gate v3, rules version `v3-2026-12`, 24 December 2026). GREEN, YELLOW and RED answer one question: is this copy accurate to the script, inside YouTube's rules, and correctly formatted? The verdict never says anything about reach. Local rules run on every check: quote fidelity, unsupported claims, contradictions, an imagined scenario stated as fact, a time of day, weather, season or place the script contradicts, a number the script does not give, a claim the creator's restrictions forbid, breaking-news wording on a timeless or imagined script, title repetition, template leakage, description/tag contamination, hashtags, misplaced or repeated `#shorts` in titles (a Short's title does not need it), YouTube's published limits for titles, descriptions, hashtags and tags, and Unicode-aware Tamil/Tanglish handling. The rules that read meaning read English only. Then one Gemini request, the model review, reads the final titles, description, thumbnail lines, subject tags and hashtags against the script and brief, in any language. RED means a rule is broken or the copy misstates the script. YELLOW means the package is usable but has a point to read first, or its wording could not be checked against the script. GREEN needs the final copy to have been read by the model review, with words quoted from the script. Copy taken from the script is reviewed like any other copy; only the exact quote of a quote Short needs no review. Details are under [Generated package](#generated-package).
- Model review (24 December 2026): one Gemini request judges every final title, the description and the thumbnail lines against the script and brief, and names the subject tags and hashtags the video is not about (`win_engine/llm/fidelity_judge.py`). The words it quotes as evidence are looked up in the script locally and count only as three or more consecutive script words. It only judges; it never rewrites copy. A description it refuses is replaced once by the creator's own words (the exact quote, or the script's opening; a description recovered from the script is sent in a second review request when a call is left, and is otherwise YELLOW, not verified); a written thumbnail line it refuses is replaced or left out, while the creator's own thumbnail text always ships as written with the concern shown as a note; a tag or hashtag it finds off the subject is dropped. It fails soft: with no Gemini key, a spent quota, a timeout or an unusable answer, the package is at best YELLOW and says the wording could not be checked against the script (`claims_not_verified`). On a labelled set held back from tuning it let 0 of 73 wrong texts through and refused 3 of 73 honest ones in one run ([docs/CREATOR_QUALITY.md](docs/CREATOR_QUALITY.md), "Measured on 24 December").
- Target channel (24 December 2026): requests take `target_channel`, asked on the Creator, AI Shorts, Ideas and Demand screens as "This video is for". A package for a channel other than the connected one gets none of the connected channel's learning, retention history, audience activity or timing, lists none of its saved titles, and says so. A value that is only "@" is refused (422).
- Before you upload checklist (24 December 2026): each package carries an `upload_checklist` built from YouTube's own guidance: the steps and YouTube Studio settings that a title, description and tags cannot cover.
- Video check page (24 December 2026): reads one published video's public data and separates facts, findings with a source link, and what public data cannot show. It never states a reason for low views.
- Upload timing without guesses (24 December 2026): a personal posting window is given only when the channel's own history separates time slots beyond chance; otherwise the result is `no_reliable_pattern`, with YouTube's own statement on publish time.
- Channel package (29 December 2026, no version change): for the two channels the tool holds a profile for, Kind of Lost and Therla Bro, every `/analyze` answer carries a `channel_package`: the checked package arranged by that channel's house rules. It holds the titles ranked and shaped, the tag list filled up from YouTube search suggestions, a description arranged for pasting, and a posting-time plan to test. The profiles are in `win_engine/analysis/channel_profiles.py` and come from the two channels' own YouTube Studio numbers; they are house rules, not a prediction of reach. The layer only arranges text that passed the check or that the creator typed, changes neither the checked package nor its verdict, and is never stored. Any other channel gets `{}`. The Creator screen has a group "For your channel package (optional)" for the seven new request fields and shows the result as a card "Ready for" with the channel's name. Details are under [Generated package](#generated-package).
- Phase 5 deterministic hook, first-frame, pacing, quote-presentation, package-alignment, and retention-risk guidance is integrated into the existing Creator workflow. It distinguishes creator facts, local inference, heuristics, unavailable data, and mature post-publish evidence.
- Retention learning uses only verified, comparable, completed-window videos with real average-view-percentage data. Fewer than five eligible videos remains `insufficient_evidence`; observed associations are never presented as causation.
- Outcome learning also keeps each completed window's traffic sources (YouTube Analytics `insightTrafficSourceType`) and compares comparable videos by their dominant source once five exist; a retention-curve probe and YouTube Studio Test & Compare records (long videos only) are described under YouTube linking and personal learning.
- Stage G1 Ideas Workspace saves original topics and creator fields in SQLite, supports status filtering and pagination, preserves immutable dated research snapshots, generates through the existing Creator engine, and automatically links the idea lifecycle to its History run and verified published-video record.
- Idea opportunity explanations show only captured public-result counts, query angles, publication dates, possible-outlier observations, and eligible personal evidence. Missing research remains unavailable; monthly search volume, trend percentages, and outcome confidence are never guessed.
- Phase 7 private Watchlist saves verified public channels and videos, appends immutable research snapshots, and evaluates a video only against at least five comparable uploads from the same channel. Sparse evidence returns `insufficient_evidence`; observed multiples are never described as causation or guaranteed virality.
- Phase 7 Demand Explorer combines dated approved-API research, publication freshness, independent-channel coverage, matching watchlist evidence, and evidence-gated personal channel observations. It reports an honest classification and the individual signals, not fabricated monthly search volume, CPC, ranking, or growth probability.
- Demand research can start from a standalone topic or a saved Idea. It can then feed the existing Creator generator and History workflow without creating a second generation or publishing system.
- Phase 8 Published Audits append immutable snapshots that preserve the generated package, explicit creator selection or unknown attribution, actual owned-video metadata, saved pre-publish quality/retention/research traces, available post-publish windows, deterministic findings, and evidence-gated learning candidates.
- Phase 8 Experiment Center records explicit hypotheses, controlled or observational mode, one named variable, control/variant definitions, verified linked-video assignments, comparable observation windows, and immutable result snapshots. Small samples remain `insufficient_evidence`; visible directions are associations, never causal winners.
- Gemini calls are bounded. The package stage has four calls of a request's allowance kept for it (`WIN_ENGINE_GEMINI_WRITER_RESERVED_CALLS`, default 4): the writer, its one quality-repair request, the one refinement, and the one model review of the final copy. Research runs first on the same allowance and stops calling Gemini once only those are left. One more review is made only when a call is left, and only to read titles built from the script's own words after the first review rejected every title, or a description recovered from the script; nothing repeats. Reading the tags and hashtags and replacing a refused thumbnail line add no call. An AI Shorts request makes at most seven calls: three for the plan and a hard four for the package, so an AI Short gets a second review only when the repair or the refinement was not used. These are logical calls: each may be retried or sent once to the backup model. Empty, rejected, or quota-exhausted writer responses stop immediately and use the clearly labelled local fallback. A model review that cannot run leaves the package at YELLOW at best, marked as not verified.
- Automated backend tests (pytest), plus Vitest unit tests and Playwright checks for the interface (see [Testing](#testing)); browser tooling stays outside production Docker.

Planned but not yet complete:

- Daily opportunity summaries derived from the completed Watchlist and Demand evidence.
- Thumbnail/first-frame draft laboratory. (Test & Compare results are entered by hand; the app does not read them from YouTube.)
- Learning across many retention curves; today one curve is probed and observed at a time, and nothing from it is stored.
- Personal AI coach and weekly private report.
- Installable PWA and an approved Android architecture. (The page-by-page frontend rewrite is complete: the React interface replaced the classic dashboard on 26 September 2026.)
- Encrypted backup/restore. (Today a verified backup is made automatically once a day, keeping the newest seven, and before each schema migration, keeping the newest ten.)

See [docs/ROADMAP.md](docs/ROADMAP.md) for the exact implementation sequence, data rules, and acceptance checks.

For page-by-page instructions, required inputs, the complete creator workflow, YouTube linking steps, and current limitations, see the [User Guide](docs/USER_GUIDE.md).

## Main workflow

```text
Video script or content description
              |
              v
Creator brief + approved YouTube research
              |
              v
Gemini SEO package or labeled local fallback
              |
              v
Local comparison, selection, decision, and checklist
              |
              v
Saved package in SQLite History
              |
              v
Manual YouTube upload by the creator
              |
              v
Link the owned YouTube video to the package
              |
              v
Actual metadata + real performance snapshots
              |
              v
Comparable cohort evidence for future decisions
```

The creator always decides what to publish or change. SEO YT does not automatically upload videos or edit live YouTube metadata.

## Interface pages

| Page | Current purpose |
|---|---|
| Dashboard | Channel summary, recent activity, shortcuts, and how past Opportunity Scores compare with your published videos' results. |
| Creator | Choose Short or Long video, say which channel the video is for, enter the script and optional details, then use four result tabs: Package (with the accuracy and rules check), Compare options, Research and insights, and Before you publish (the Before you upload checklist, the decision, Studio test preparation for long videos, and a manual pre-publish checklist). |
| AI Shorts | Type only a quote. Gemini reads its feeling and writes one Google Flow (Veo 3.1) prompt per 8-second part (two parts by default, one to three allowed: Part 1 as Text to Video, Part 2 for Flow's Extend), with the Flow steps, a first-frame on-screen text plan and a lean SEO package whose tags are checked against YouTube search suggestions; the plan and package are saved as a History run so the published Short can be linked later. The package gets the same accuracy and rules check and Before you upload checklist as a Creator package. One request makes at most seven Gemini calls (each may be retried or sent once to the backup model). No YouTube Data API quota is spent. For how to use Flow itself, see the Flow guide on the AI Shorts page. |
| History | Open complete saved packages (AI Shorts runs are marked and link back to their plan), copy their contents, link an owned published video, and review actual metadata, performance, traffic sources, the retention-curve check and Studio tests. |
| Channel | View connected-channel metrics, owned videos, linked-video snapshots, cohort-learning status, and traffic-source groups. |
| Ideas | Save original ideas, refresh dated research, inspect evidence, open Demand research, and generate through the existing Creator engine. |
| Demand | Research a topic from dated public and eligible personal signals, inspect limitations/provenance, and generate through the existing engine. |
| Audits | Preserve generated, selected, and actually published states; inspect historical intelligence, real evidence windows, findings, unknowns, and cautious learning candidates. |
| Video check | Paste the link of any published video or Short. The page reads its public data only and shows facts, findings with a link to the YouTube page each rests on, and what public data cannot show. It cannot say why a video did or did not get views. |
| Experiments | Create planned or observational comparisons, explicitly assign verified linked videos, and compare mature metrics without fake significance or causal claims. |
| Watchlist | Save verified public channels/videos, refresh immutable snapshots, and inspect transparent same-channel possible-outlier analysis. |
| Settings | Inspect YouTube OAuth, AI configuration, today's YouTube quota use, collector and cloud-sync state, and local application health. Live diagnostics (one small YouTube and Gemini check) run only when requested. |

## Generated package

A successful Creator run can include:

- A primary title and only the materially distinct alternatives that pass local validation; fewer than three are returned honestly when necessary.
- A title wording score (`title_wording_score`; the same content is also returned as `ctr_prediction`, the older name). It counts how much of the topic the title names, whether it stands apart from competitor titles found in research, and whether it is free of production notes and repeated punctuation. Length and hook words earn nothing. It is a wording heuristic, never a CTR or views estimate.
- Natural video-specific description; for a long video with valid creator chapters, the chapters are placed in it, before the hashtags.
- Focused YouTube tags and one to three hashtags. On a Short `#shorts` is the last hashtag, because YouTube shows the first three hashtags by the title and the ones that name the video should lead; a long video never gets it.
- Fixed tags: every Short's tag list ends with `yt` and `shorts`, in every path (Creator, local fallback, AI Shorts, Ideas, Demand). They are the owner's fixed tags: they earn no score and answer to no tag rule. Long videos never get them.
- A label on each subject tag, taken from YouTube's search suggestions: searched, not found, or not asked (the lookup could not be made; the interface shows this as "not checked"). A one-word tag is searched only when it is a suggestion by itself. On a Short a not-found tag is dropped unless fewer than three subject tags would remain, on the AI Shorts path too. A tag the writer proposed is kept without research only when its words are the creator's own (the script, the quote, the on-screen text or the unique angle; the target audience and the viewer promise ground no tag). A tag that shares too few words with the script may be kept on probation and ships only if the model review read it and did not call it off the subject. A tag or hashtag that breaks the creator's own restrictions is removed, and a tag or hashtag the model review finds off the subject is dropped with its reason. Tag notes are information: YouTube's own answer to "how important are tags" is "not important" ([docs/YOUTUBE_SHORTS_GUIDANCE.md](docs/YOUTUBE_SHORTS_GUIDANCE.md), section 5). Tags can still lower a verdict in the three cases listed under Known limits in [docs/CREATOR_QUALITY.md](docs/CREATOR_QUALITY.md).
- A RED, YELLOW or GREEN verdict from the accuracy and rules check: local rules plus one model review of the final copy. It comes with three sections (format, accuracy, tags), one plain sentence, and each rejected title, description or thumbnail line listed with its reason (marked `replaced` when the tool put something else in its place). A RED package offers no A/B pair.
- One title and thumbnail package per final title, labelled by what the title does (Search, Browse, Search and browse, or Shorts feed). Each package says where its thumbnail line came from (`thumbnail_source`): `creator_direction` (the creator's own thumbnail idea, first package only), `writer` (a line written for that title), `title` (a complete clause of the title) or `none` (no clean line exists, so `thumbnail_text` is empty). A fragment, a bare name or a filler line is never written by the tool. The creator's own thumbnail text always ships as written; if the check raises a concern about it, the concern is shown as a note and does not change the verdict. A written line is judged beside its title and refused only when it contradicts the script, adds a fact, uses news wording or breaks a restriction.
- Local comparison cards with deterministic package IDs, source labels, title-quality heuristics, thumbnail direction, and why-suggested context.
- A persisted selection summary that separates public observations, local heuristics, generated/AI suggestions, and unavailable post-publish evidence.
- A Before you upload checklist (`upload_checklist`) from YouTube's own guidance, described below.
- For a channel the tool holds a profile for, a `channel_package`: the same package arranged by that channel's house rules, described below. It is `{}` for every other channel.
- A manual checklist plus copy/export actions; the exported JSON includes the complete analysis and a clearly labeled local workflow summary.
- Creator brief and content audit.
- Research queries, relevant public results, keyword/entity signals, and possible gaps.
- Opportunity Score based on visible research signals. This is not a probability of growth.
- Upload timing. A posting slot is named only when the connected channel's own history separates it under a test that compares uploads within the same stretch of the channel's history, corrects for the number of slots tried, tightens its bar as the history grows and must pass at two looks ten uploads apart; the test and its numbers are in `upload_timing.timing_test`, and `upload_timing.rules_version` names the method. A saved answer from an older method is served marked `stale`, with the saved values under `saved_result`. Otherwise `upload_timing.basis` is `no_reliable_pattern`: no slot is recommended, YouTube's own statement that publish time is not known to affect a video's long-term performance is shown with its source, and the hours the channel's viewers are online are given, when known, as a hint for early views only. Competitors' publishing times, when observed, are shown as a description and are never used to recommend a time.
- Format-specific pacing guidance.

Gemini output is validated and stored with its generation source. If Gemini is unavailable, the result is labelled "Local fallback" instead of "Written with Gemini" and does not claim that the fallback came from Gemini.

Accuracy and rules check: the verdict answers one question, whether the copy is accurate to the script, inside YouTube's rules and correctly formatted. It says nothing about reach, and its summary sentence (`generation_quality.summary`) ends with "This says nothing about reach." Meaning is read twice. Local rules run on every check. Then the model review reads the final titles, description and thumbnail lines against the script and brief, and the words it quotes as evidence are looked up in the script locally. A title either reader rejects is dropped and listed with its reason, and a clean title leads. A description either reader rejects is replaced once by the creator's own words and judged again (`generation_trace.description_fallback`; a description recovered from the script is sent in a second review request when a call is left, otherwise the package is YELLOW, not verified); the package is RED over its description only if those are refused too. When the review cannot run, the package is at best YELLOW and says the wording could not be checked against the script (`claims_not_verified`); copy that changed after the review counts as not checked. Copy taken from the script is reviewed like any other copy; only the exact quote of a quote Short needs no review. So GREEN needs the final copy to have been read. The result carries `sections.format`, `sections.accuracy`, `sections.tags` and the rules version `v3-2026-12`. What YouTube itself says is collected, with sources, in [docs/YOUTUBE_SHORTS_GUIDANCE.md](docs/YOUTUBE_SHORTS_GUIDANCE.md). The design record is [docs/GATE_V3_PLAN.md](docs/GATE_V3_PLAN.md). What the check cannot do is listed under Known limits in [docs/CREATOR_QUALITY.md](docs/CREATOR_QUALITY.md).

Target channel: `target_channel` (up to 120 characters) names the channel a package is for. Empty means the connected channel. A package for another channel gets none of the connected channel's learning examples, retention history, audience activity or timing, and says so. History rows carry `target_channel`, `channel_scope` (`connected`, `other` or `none_connected`) and `channel_title`. The "Channel history" line says what was really used.

Before you upload: the `upload_checklist` lists what the copy cannot do for this video. For a Short it covers the first seconds, the spoken language against the title language, the AI-use answer for this kind of video, made for kids, captions, links in a Shorts description (they are not clickable), a related video, a new or unconnected channel, the fixed tags, and what to read in YouTube Studio Analytics after 48 hours. Each item has a status (`action`, `check`, `ok` or `info`) and the YouTube page it rests on. The description item reads the text you will paste, channel footer included.

Channel package: `channel_package` is joined to the `/analyze` answer when it is sent (`win_engine/analysis/channel_package.py`) and is never stored, so History does not hold it. Only `/analyze` carries it: packages made from Ideas, Demand and AI Shorts do not. The writer is still told the channel's title length on those paths, because that rule sits in the shared writer prompt (`win_engine/llm/seo_writer.py`): the profile's limit minus six, which leaves room for the emoji, so 44 characters for Kind of Lost and 54 for Therla Bro; a quote Short's lead title may still be the whole quote. A channel is matched by its id, or by its name, handle or pasted channel address. The object has these keys:

- `profile`: `key`, `name` and `timezone` of the matched profile.
- `format`, `quote`: `short` or `long`, and whether the video was read as a quote Short (a Short whose script is the quote itself). The stated length decides the format first, then the chosen format; a request that says neither is read as a Short. A long video gets no `shorts` and no `#shorts`, and `yt` only when the creator typed it. Only for a quote does the channel add its quote tags, quote searches and `#quotes`; on a long video the ones the checked package brought are left out too. `notes` says what was decided.
- `title`, `titles`, `origins`, `moved_down`, `title_notes`: the first pick; every title, shaped, best first; where each came from (`your idea`, `the film's first line`, `the tool`, `the words on screen`); the titles put lower with a `reason` (longer than the channel's length, or it gives the closing line away); and notes. Kind of Lost titles stay within 50 characters, Therla Bro titles within 60, counted with the emoji. Only letter case, digits, a question mark and one emoji are changed, never what a title says.
- `tags`, `tags_added`, `tag_notes`: the creator's own tags, then the checked package's, then search suggestions about this video (`tags_added` names the `seed` search each came from), then the channel's standing tags up to 9 subject tags. A profile's limit of 11 counts subject tags; on a Short the fixed tags `yt` and `shorts` come after them.
- `description`, `hashtags`, `description_notes`: the lead (the exact quote for Kind of Lost, the opening line for Therla Bro), the body, the creator's line and facts, a `Sources:` line, three hashtags (on a Short with `#shorts` first), and the credits. Hashtags written at the end of `description_line` count as the creator's own and come right after `#shorts`. For a Kind of Lost story, sentences of the written description that tell the turn or the ending are left out: those that name a person the script first names after its first third, and those that share words with its last quarter (a word comparison; a note counts them). `description_left_out` lists every sentence left out, by this rule or because it names something in `keep_back`. The text is kept within 4,900 characters by shortening the body only.
- `timing_ideas`: `timezone`, `uploads_per_day`, `slots` (the planned times, each with `why`, `window`, `tested_videos`, `median_views` and `status`), `tested` (past uploads per two-hour window), `plan`, `how_to_judge`, `verdict` and `evidence_videos`. It is a plan to test and never names a better time by itself; `upload_timing` and its strict test are unchanged.
- `notes`: where the house rules come from, and any part that could not be made. A part that fails is left out; the package always goes out.

Eight optional request fields feed it, and are ignored for a channel without a profile: `keep_back` (people or things the card must not name, separated by commas, up to 300 characters: a title that names one is moved down, a sentence of the written description that names one is left out, tags and hashtags that name one are not used, and the writer is told), `title_ideas` (one per line, up to 600 characters; the first eight are read), `tag_ideas` (separated by commas or lines, up to 600), `description_line` (up to 300), `description_facts` (up to 1,500), `sources` (up to 2,000), `credits` (up to 2,000; when empty, the description footer saved in Settings is used) and `uploads_per_day` (0 to 6; 0 means the profile's own number).

Watchlist and Demand results are observations captured at a point in time. They do not prove why a video performed, guarantee future demand, expose private competitor analytics, or represent monthly keyword volume or search rank. YouTube API availability and quota determine whether fresh public evidence can be captured.

## YouTube linking and personal learning

After manually uploading a video:

1. Open `History`.
2. Select `Link Video` or change the existing link.
3. Paste the YouTube video URL or 11-character video ID.
4. SEO YT verifies that the connected channel owns the video.
5. The application stores the relationship between the generated package and published video.
6. Open the package and select `Refresh YouTube data` when a new observation is needed.

The linked report can show:

- Actual uploaded title, description, tags, hashtags, thumbnail, duration, and publication time.
- Whether the generated title was used exactly.
- Description overlap and generated tags/hashtags that were used.
- Views, likes, comments, like rate, average view duration, average percentage viewed, and subscribers gained when available.
- Current, 24-hour, 7-day, and 28-day snapshots when collected.
- A conservative diagnosis, comparison baseline, sample size, and confidence.
- Traffic sources for the most mature completed window, and how the video compares with other comparable videos led by the same source once enough of them exist.
- A retention-curve probe (see below).

YouTube APIs report video-level outcomes; they do not prove that an individual tag, title, background, or upload time caused the views. Missing or delayed Analytics values are displayed as unavailable rather than guessed.

Only a verified owned link with comparable format/language metadata and a completed named snapshot window can become learning evidence. Current metrics are display-only. Confidence is `Collecting evidence` below five comparable videos, `Early signal` at 5, `Moderate evidence` at 10, and `Strong historical pattern` at 20. Existing links migrated from the older unversioned schema remain unverified until they are verified again; old snapshots are retained but are not silently promoted into mature evidence.

Traffic sources: whenever a 24-hour, 7-day or 28-day window completes for a linked, verified video (from the snapshot collector or a manual refresh), one more YouTube Analytics request reads that window's views and watch time by traffic source (`dimensions=insightTrafficSourceType`). The breakdown is stored with the snapshot; when YouTube refuses it or has none, it stays empty and the snapshot is kept. `GET /api/learning/cohorts` accepts `traffic_source` (YouTube's name, such as `YT_SEARCH`, `RELATED_VIDEO` for suggested videos, `SUBSCRIBER` for browse features, or `SHORTS`) and groups comparable videos by their dominant source; a group shows medians only at five or more videos and otherwise says how many more it needs. The Channel page shows these groups per window.

Retention curves: a linked, ownership-verified video's report in History has a "Check retention curve" action, which makes one YouTube Analytics request (`dimensions=elapsedVideoTimeRatio`, `metrics=audienceWatchRatio,relativeRetentionPerformance`, filtered to that video; `POST /api/published-videos/{link_id}/retention-probe`) and no Data API call. It answers available, with the curve drawn and observations on where the biggest drop falls relative to the hook (the first 15%) and to the package's chapter timestamps for long videos, or unavailable with the reason: the channel is not connected, the video is not the connected channel's, the connection lacks the Analytics permission, YouTube has no data yet (common for new or little-watched videos), or the request failed. Availability therefore depends on the channel, the video and the granted scope. Nothing from the probe is stored, and the observations say where viewers left, not why.

Video check: `POST /api/video-check` with `{"url": "..."}` (a YouTube link or an 11-character video ID) reads one published video's public data. It works for any public video, linked or not, and uses the Data API key only, never the channel's OAuth connection. An uncached check costs up to 4 quota units (1 for the video, 1 for the channel, 2 for the channel's recent uploads). A complete report is then kept in memory for fifteen minutes, a partial or not-found one for five, and none is stored. It gives facts, findings each with a link to the YouTube page it rests on (grouped as context or check), and a list of what public data cannot show: how often the video was shown, how many viewers stayed to watch, average percentage viewed, the retention curve and traffic sources. A video published less than 48 hours ago is marked as too early to judge (`too_early`). The report never states a reason for low views. A spent daily YouTube quota answers 429 with code `quota_exhausted` and `details.resets_at`; the app's own rate limit answers 429 with code `rate_limit_exceeded` and `details.retry_after_seconds`.

YouTube Studio tests: YouTube's own Test & Compare shows up to three title/thumbnail variants of one long video to viewers over the same period and picks by watch-time share; it is not available for Shorts. In the Creator's "Before you publish" tab, or in a saved package in History, choose two or three saved packages (the app warns when two titles are too similar), copy each title and thumbnail text into Studio, and save them as a prepared test. After publishing, link the test to the package's published video and record what Studio shows: the winning variant or no clear winner, each variant's watch-time share, and notes. The app only records this; it never runs the test or changes a video. Its own before/after comparisons (experiments and snapshots) compare different periods, so they are not equivalent to YouTube's test. Endpoints: `GET`/`POST /api/history/runs/{run_id}/studio-tests` and `PATCH /api/studio-tests/{test_id}`.

## Architecture

```text
Browser (React interface)
      |
      v
FastAPI application (serves the interface build + API)
      |
      +-- Creator brief, research, scoring, and package generation
      |       |
      |       +-- YouTube Data API v3
      |       +-- Google Gemini API
      |
      +-- Read-only connected-channel analytics
      |       |
      |       +-- YouTube Data API v3
      |       +-- YouTube Analytics API
      |
      +-- SQLite WAL database
      |       +-- Packages and creator briefs
      |       +-- YouTube links and actual metadata
      |       +-- Performance snapshots and experiments
      |       +-- AI Shorts plans and the YouTube quota ledger
      |
      +-- Redis research cache
```

The interface is a React app served at `/` and on each page path (`/creator`, `/history`, `/settings`, …) from the committed production build in `win_engine/api/static/app/`; its source is in `frontend/`. Old addresses (`/next/*`, `/app`, `/dashboard_view`, and classic bookmarks such as `/#history`) open the same page. It loads its typefaces from Google Fonts, and needs no Node or second server at runtime.

## Requirements

- Docker Desktop with Docker Compose, recommended.
- A Google Gemini API key for AI-generated packages.
- A YouTube Data API v3 key for live public research.
- Google OAuth web-client credentials to connect the creator's channel and read private Analytics data.
- The connected Google account must own or manage the YouTube channel being analyzed.

The Google Cloud project that created the API key/OAuth client does not have to use the same Google account as the YouTube channel. During OAuth testing, the channel account must be added as an approved test user when the consent screen is in Testing mode.

## Configuration

Copy `.env.example` to `.env` and fill in the private values. Never commit `.env`.

PowerShell:

```powershell
Copy-Item .env.example .env
```

Bash:

```bash
cp .env.example .env
```

Important variables:

| Variable | Purpose | Required |
|---|---|---|
| `WIN_ENGINE_APP_ENVIRONMENT` | `production` enables admin-token protection for sensitive operational endpoints. | Recommended |
| `WIN_ENGINE_GEMINI_API_KEY` | Gemini package generation. | For Gemini output |
| `WIN_ENGINE_BIND_HOST` | Direct-Python bind address. Keep `127.0.0.1` for private laptop use; Compose overrides this only inside its container. | Default `127.0.0.1` |
| `WIN_ENGINE_GEMINI_MODEL` | Gemini model name. | Defaults from `.env.example` |
| `WIN_ENGINE_GEMINI_FALLBACK_MODEL` | Backup model, tried once when the main model is overloaded (503) or rate-limited (429) before the local writer takes over. Empty turns it off. | Default `gemini-3.1-flash-lite` |
| `WIN_ENGINE_GEMINI_THINKING_BUDGET` | Thinking tokens per Gemini call, on top of the output budget. `-1` leaves the model's default; `0` turns thinking off where the model allows it. Not sent by a call that names a thinking level (the review): Gemini refuses a request that carries both. | Default `1024` |
| `WIN_ENGINE_GEMINI_REVIEW_MODEL` | Model for the one review of the final copy (titles, description, thumbnail lines, tags and hashtags checked against the script). Empty uses `WIN_ENGINE_GEMINI_MODEL`. A dearer model raises the cost of every package. | Default empty |
| `WIN_ENGINE_GEMINI_REVIEW_THINKING_LEVEL` | How hard the review model thinks: `minimal`, `low`, `medium`, `high` or `xhigh`; a level the model does not offer becomes the nearest one it does. Empty uses `WIN_ENGINE_GEMINI_THINKING_BUDGET`. | Default `minimal` |
| `WIN_ENGINE_GEMINI_OUTPUT_TOKEN_CEILING` | Largest output cap of any Gemini call; thinking tokens count against it. | Default `16384`, allowed 1024 to 65536 |
| `WIN_ENGINE_YOUTUBE_API_KEY` | Primary YouTube Data API research key. | For live research |
| `WIN_ENGINE_YOUTUBE_API_KEYS` | Optional comma-separated key pool; duplicates are removed. | Optional |
| `WIN_ENGINE_YOUTUBE_MAX_RESULTS` | Public research results per search (1-50). One search call whatever the size; the page's statistics are one 1-unit `videos.list` and one `channels.list` call. A Short's searches ask for short videos (under 4 minutes), and a Short is compared only with Shorts; a long-form video's ask for every length, unless its stated length sits more than 3 minutes inside YouTube's medium (4-20 minutes) or long (over 20) band. | Optional; default `25`, `.env.example` sets `50` at the same quota cost |
| `WIN_ENGINE_YOUTUBE_SEARCH_CALLS_PER_DAY` | Daily `search.list` calls allowed per key's Google Cloud project; copy it from Cloud Console. | Default `100` |
| `WIN_ENGINE_YOUTUBE_UNITS_PER_DAY` | Daily units of the shared bucket (every other Data API method) per project; copy it from Cloud Console. | Default `10000` |
| `WIN_ENGINE_YOUTUBE_OAUTH_CLIENT_ID` | Google OAuth web-client ID. | For channel connection |
| `WIN_ENGINE_YOUTUBE_OAUTH_CLIENT_SECRET` | Google OAuth web-client secret. | For channel connection |
| `WIN_ENGINE_YOUTUBE_OAUTH_REDIRECT_URI` | Exact OAuth callback registered in Google Cloud. | Default `http://127.0.0.1:8000/oauth/youtube/callback` |
| `WIN_ENGINE_OAUTH_TOKEN_ENCRYPTION_KEY` | Fernet key used to encrypt the stored OAuth refresh token. | For channel connection |
| `WIN_ENGINE_DATABASE_PATH` | SQLite database path. | Default `runtime/data/win_engine.db` |
| `WIN_ENGINE_REDIS_URL` | Redis cache URL. Docker Compose sets this internally. | Optional outside Docker |
| `WIN_ENGINE_CACHE_TTL_TRENDING_SECONDS` | Trending research cache lifetime. | Default `21600` |
| `WIN_ENGINE_CACHE_TTL_EVERGREEN_SECONDS` | Evergreen research cache lifetime. | Default `604800`; `.env.example` sets `86400` so cached view counts are at most a day old |
| `WIN_ENGINE_AI_SHORTS_SUGGEST_MAX_QUERIES` | YouTube search-suggestion lookups (no API quota) the AI Shorts tag check makes per Short, 0-12. It is separate from research's own limit (`WIN_ENGINE_SEARCH_SUGGEST_MAX_QUERIES`); `0` turns the AI Shorts check off, and `WIN_ENGINE_SEARCH_SUGGEST_ENABLED=false` turns every lookup off. | Default `10` |
| `WIN_ENGINE_ADMIN_API_TOKEN` | Required header value for protected operational endpoints in production. | Recommended |
| `WIN_ENGINE_RATE_LIMIT_WINDOW_SECONDS` | In-memory request-rate window. | Default `60` |
| `WIN_ENGINE_RATE_LIMIT_MAX_REQUESTS` | General requests allowed per client, route and window. | Default `60` |
| `WIN_ENGINE_ANALYZE_RATE_LIMIT_MAX_REQUESTS` | Requests per route and window that spend YouTube quota or Gemini calls (analyze, research, generate, refresh, link, sync). | Default `8` |
| `WIN_ENGINE_ALLOWED_HOSTS` | Host names the server answers to; any other `Host` header is refused. | Default `127.0.0.1,localhost,::1` |
| `WIN_ENGINE_MAX_REQUEST_BYTES` | Largest request body accepted. | Default `1048576` |
| `WIN_ENGINE_LOG_LEVEL` | `DEBUG`, `INFO`, `WARNING` or `ERROR`, in any case. Libraries that could print tokens or keys stay at `WARNING`. | Default `INFO` |
| `WIN_ENGINE_SNAPSHOT_COLLECTOR_ENABLED` | Scheduled 24h/7d/28d snapshots of linked videos. | Default `false` |
| `WIN_ENGINE_BACKUP_INTERVAL_HOURS` | Hours between automatic verified database backups. `0` turns them off. | Default `24` |
| `WIN_ENGINE_CLOUD_SYNC_ENABLED` | Optional History sync through MySQL; see `.env.example`. | Default `false` |

`.env.example` lists every setting (the rarely changed ones commented out with their defaults), including the Gemini retry, cooldown and per-request budget limits (among them `WIN_ENGINE_GEMINI_WRITER_RESERVED_CALLS`, the calls kept for the package stage, default 4).

Generate the OAuth encryption key once:

```powershell
python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
```

Store the printed value as `WIN_ENGINE_OAUTH_TOKEN_ENCRYPTION_KEY`. Keep the same key while using the stored connection. Changing or losing it makes the existing encrypted refresh token unreadable, requiring the channel to be reconnected.

## Google API setup

In a Google Cloud project:

1. Enable YouTube Data API v3.
2. Enable YouTube Analytics API.
3. Configure the OAuth consent screen.
4. Create an OAuth client of type `Web application`.
5. Add this exact authorized redirect URI:

```text
http://127.0.0.1:8000/oauth/youtube/callback
```

6. If the consent screen remains in Testing mode, add the YouTube channel's Google account under test users.
7. Put the API key, client ID, client secret, redirect URI, and generated encryption key in `.env`.

The application requests read-only YouTube and YouTube Analytics scopes. It cannot upload videos or change live metadata through these scopes.

### YouTube quota

Since June 2026 the YouTube Data API has separate daily quota buckets per Google Cloud project: `search.list` has its own allowance of calls (100 a day by default), and every other method draws units from a shared bucket (10,000 a day by default; each read this app makes costs 1 unit). The YouTube Analytics API has a quota of its own. All of them reset at midnight Pacific time.

YouTube does not report what is left, so the app counts every request it sends (refused ones included, cache hits not) per Pacific day, per bucket and per source: `key1`, `key2`… for the API keys in their order in the key pool (never the key itself), and `oauth` for the connected channel. Settings → AI & data providers shows today's searches, other units and Analytics calls against `WIN_ENGINE_YOUTUBE_SEARCH_CALLS_PER_DAY` and `WIN_ENGINE_YOUTUBE_UNITS_PER_DAY`, and when a bucket reaches 90% of its limit the Creator and Ideas research carries a warning. Nothing is blocked: the limits are estimates, so set them to match your project's quotas in Google Cloud Console. Keys from the same project share one quota, and other apps using the project also spend it.

A Short plans at most 3 searches and a long video about 5–7 (5 planned plus up to 2 refinements), so the default allowance covers roughly 14–30 packages a day per project.

## Run with Docker

Create the data directory once. Compose mounts it into the container, and the application creates the database and its backups inside it.

PowerShell:

```powershell
New-Item -ItemType Directory -Force runtime/data | Out-Null
docker compose up -d --build
docker compose ps
```

Bash:

```bash
mkdir -p runtime/data
docker compose up -d --build
docker compose ps
```

Open:

- Interface: [http://127.0.0.1:8000](http://127.0.0.1:8000)
- Health check: [http://127.0.0.1:8000/health](http://127.0.0.1:8000/health)
- API schema: [http://127.0.0.1:8000/openapi.json](http://127.0.0.1:8000/openapi.json)

Docker publishes the application only on `127.0.0.1:8000`. Redis is available only to the Compose network and has no host port.

The application container runs as an unprivileged user (UID 10001) on a read-only root filesystem, with every Linux capability dropped and privilege escalation disabled; only `runtime/data` and `/tmp` are writable. It is capped at 1 GB of memory, 2 CPUs and 256 processes, and its health check uses Python's own HTTP client, so the image needs no curl. Redis runs as its own unprivileged user on a read-only filesystem with every capability dropped, capped at 256 MB of memory, and evicts the least-recently-used cache entries at 128 MB. Docker Desktop, the supported setup, lets it write the bind-mounted `runtime/data` directory as it is. On a plain Linux Docker host, give that UID write access once with `sudo chown -R 10001:10001 runtime/data`.

Requests that change data (anything other than GET, HEAD and OPTIONS) are refused when a browser marks them as coming from another website, so a page open in the same browser cannot disconnect the channel or delete packages. Scripts and `curl` calls, which send no such marking, are unaffected.

Once a day (`WIN_ENGINE_BACKUP_INTERVAL_HOURS`, default 24; 0 turns it off) and before a versioned schema migration, the application creates and independently verifies a SQLite online backup under `runtime/data/backups/`. The newest seven daily and the newest ten pre-migration backups are kept. Database and backup files are ignored by Git.

Stop the application while preserving the database:

```bash
docker compose down
```

Rebuild after source changes:

```bash
docker compose up -d --build
```

Do not use `docker compose down -v` unless you intentionally want to remove named volumes used by the Compose project.

### Run on a hosted machine (instabox.sh)

[docs/DEPLOY_INSTABOX.md](docs/DEPLOY_INSTABOX.md) puts the app on one free instabox.sh machine, so it can be opened from a phone and the collector runs while the laptop is off. The machine sleeps when idle: a visit wakes it, and the optional scheduled workflow `.github/workflows/instabox-collect.yml` wakes it twice a day and calls `POST /api/snapshot-collector/run`. The guide has a section on what instabox's Terms mean for this setup; read it before switching the workflow on. `compose.instabox.yaml` holds the two overrides for that machine (the published port and the data folder on its persistent disk), and `scripts/instabox/up.sh` starts it. The app has no login, so the port is published as private (token-gated) and never as public. This setup has not been run on a real instabox machine yet; the guide lists what to confirm on the first day.

## Run directly with Python

Docker is the supported normal workflow. For local development without Docker:

```powershell
python -m venv .venv
.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
pip install -r requirements.txt
python app.py
```

When Redis is unavailable, the research cache falls back to its supported local behavior. SQLite remains the permanent record.

## API overview

| Method | Endpoint | Purpose |
|---|---|---|
| `GET` | `/` | The interface (also served on each page path, such as `/creator`). |
| `GET` | `/health` | Process and database health. |
| `GET` | `/ready` | Protected readiness details in production. |
| `GET` | `/meta` | Application name, version, and environment. |
| `POST` | `/diagnostics` | Live YouTube (one 1-unit call) and Gemini configuration check. |
| `POST` | `/analyze` | Research content and generate/save an SEO package. |
| `POST` | `/api/ai-shorts/generate` | From a quote: Google Flow prompts per 8-second part, Flow steps, an on-screen text plan and a lean Shorts package, saved to History. Gemini only; no YouTube calls. |
| `GET` | `/api/ai-shorts/plans` | Saved AI Shorts plans, newest first; `/api/ai-shorts/plans/{id}` returns one, `DELETE` removes it with its History run. |
| `POST` | `/api/video-check` | Read one published video's public data from `{"url": "..."}` (API key only, never OAuth; up to 4 quota units uncached, then cached). Returns facts, sourced findings and what public data cannot show. `429 quota_exhausted` when the daily YouTube quota is spent; `429 rate_limit_exceeded` for the app's own rate limit. |
| `GET` | `/youtube/channel/status` | Connected-channel and latest-sync status. |
| `GET` | `/youtube/channel/connect` | Start Google OAuth connection. |
| `POST` | `/youtube/channel/refresh` | Refresh connected-channel data. |
| `POST` | `/youtube/channel/disconnect` | Remove the locally stored OAuth connection. Google keeps the grant until it is removed in Google Account permissions. |
| `GET` | `/api/history` | Learning, scorecard, owned-performance, and database summary. |
| `GET` | `/api/history/runs` | Paginated saved-package list. |
| `GET` | `/api/history/runs/{run_id}` | Complete package and linked-video report. |
| `DELETE` | `/api/history/runs/{run_id}` | Delete one saved package, with its linked video's collected evidence. |
| `POST` | `/api/history/runs/{run_id}/link-video` | Verify and link a YouTube video. Replacing a linked video that has collected evidence returns `409` until the request confirms it with `replace_existing_evidence`. |
| `GET` | `/api/published-videos` | Linked published videos and latest performance. |
| `GET` | `/api/published-videos/{link_id}/snapshots` | Stored performance timeline. |
| `POST` | `/api/published-videos/{link_id}/refresh` | Refresh actual metadata and available performance. |
| `PATCH` | `/api/published-videos/{link_id}` | Update creator-recorded package choices/notes. |
| `GET` | `/api/learning/cohorts` | Cohort analytics with optional format/language filters. |
| `POST` | `/api/experiments` | Record a creator-approved package experiment baseline. |
| `GET` | `/api/experiments/{youtube_video_id}` | Retrieve experiments for one video. |
| `POST` | `/api/reset-database` | Protected destructive history reset. |
| `POST` | `/api/snapshot-collector/run` | Protected. Runs the snapshot collector once, now, for an outside scheduler; collects only what is due. |

In `production`, the protected endpoints (`/ready`, `/api/reset-database`, `/api/snapshot-collector/run`) require the configured value in the `X-Admin-Token` request header. The reset is refused while cloud sync is on, because the next sync would restore the packages. The interactive `/docs` page is off because its assets come from a CDN the Content Security Policy blocks; `/openapi.json` describes every endpoint.

Example analysis request:

```json
{
  "script": "This is a 15-second Short with a sunset background and an exact on-screen quote.",
  "video_language": "english",
  "language": "english",
  "region": "global",
  "audience_type": "general",
  "target_audience": "People who relate to unspoken love",
  "viewer_promise": "A concise emotionally faithful quote package",
  "unique_angle": "A future imagined silently while sitting together",
  "proof": "The exact quote and sunset footage are visible in the finished video",
  "video_format": "Short",
  "title_style": "balanced",
  "thumbnail_idea": "Two silhouettes beneath a sunset"
}
```

The optional `target_channel` field (up to 120 characters) names the channel the video is for; leave it out, or send it empty, for the connected channel. In the response, `generation_quality` holds the verdict with its `summary`, `sections` and `rules_version`, and `upload_checklist` holds the Before you upload items. The optional fields `title_ideas`, `tag_ideas`, `description_line`, `description_facts`, `sources`, `credits` and `uploads_per_day` are used only for a channel the tool holds a profile for; the response then carries `channel_package`, and `{}` otherwise. Their limits and the object's keys are under [Generated package](#generated-package).

## Data and security boundaries

- `.env`, SQLite databases, WAL files, and local virtual environments are ignored by Git.
- OAuth refresh tokens are encrypted before local storage when a valid encryption key is configured.
- API responses use request IDs and one sanitized error envelope; YouTube API keys travel in a header, never in URLs or logs.
- Security headers disable framing and browser camera, microphone, and geolocation access.
- The server answers only to its configured host names (a DNS-rebinding page is refused), refuses writes that a browser marks as sent by another website, caps request bodies, and rate-limits each route, with a stricter budget for requests that spend quota.
- The OAuth flow uses PKCE and checks that both read-only permissions were granted; the server access log is off, so the returned authorization code is never logged.
- The current product is designed for one trusted user on one laptop; most local API routes rely on that local boundary rather than a login.
- Do not expose the Docker port to the LAN or internet without authentication, TLS, and a separately approved Android/security architecture. The hosted setup in [docs/DEPLOY_INSTABOX.md](docs/DEPLOY_INSTABOX.md) relies on the host for both: instabox.sh serves the port over HTTPS and lets in only a browser that holds the port's token. The app itself still has no login.
- Do not place secret values in screenshots, issues, commits, exported package data, or logs.

## Current limitations

- The verdict, the title wording score and the Opportunity Score say nothing about reach. On the connected channel's 46 linked Shorts none of them related to views, and YouTube names only viewer behaviour for the Shorts feed. The full list is under Known limits in [docs/CREATOR_QUALITY.md](docs/CREATOR_QUALITY.md).
- The model review needs Gemini. When it cannot run, a package is at best YELLOW and says its wording was not verified. The review is a model: it can miss a fault or wrongly reject a title, so its reasons are shown. The local check of its quoted evidence shows the words are in the script, not that they prove the claim.
- "No reliable pattern" for posting time is not "no effect": with a few dozen uploads only a large difference between slots can be found.
- The video check reads public data only. It cannot see impressions, how many viewers stayed to watch, or traffic sources.
- Packages saved before 0.14.0 have no check sections, checklist or channel fields; History shows them without those parts.
- The channel package exists only for the two channels whose profiles are written in code (`win_engine/analysis/channel_profiles.py`), not in Settings. It is made only by `/analyze`, is never stored, and is not shown in History. Its rules are house rules from those channels' own Studio numbers and say nothing about reach; its posting-time plan is a plan to test.
- The channel package needs the network twice. The tag list asks YouTube's search suggestions (up to 8 lookups a package, no API quota; `WIN_ENGINE_SEARCH_SUGGEST_ENABLED=false` turns them off): when they fail, a note says so and the list can stay short. The posting-time plan reads the channel's public upload list with the Data API key (up to 3 quota units for the newest 50 uploads, then kept in memory for 30 minutes); when it cannot be read, the plan is made without history.
- Gemini free-tier/model quotas can change and may temporarily force the labeled local fallback.
- YouTube Analytics may lag behind public view/like counts.
- Automatic snapshot collection is opt-in and disabled by default. When enabled it is quota-capped, due-window-only, and runs only while Docker is running. Dry-run mode performs no API calls or database writes.
- Comparable learning metadata is local and source-labelled (From package, Creator confirmed, YouTube verified, or Unknown); unknown/topic values are never guessed.
- Migrated pre-Phase-1 links must be ownership-verified again before they can affect learning, and their legacy snapshots remain display/history data only.
- The official APIs do not provide vidIQ's proprietary monthly keyword-search estimates.
- Public competitor metadata can show correlations and possible outliers but cannot reveal private competitor retention or prove causation.
- The interface loads its typefaces from Google Fonts; without internet access it falls back to system fonts.
- Deleting a saved package also deletes its linked video's collected snapshots, audits, and experiment assignments.
- Creator package selection is persisted in History; checklist acknowledgments remain browser-session state and never claim that YouTube was changed.
- Phase 5 opening and pacing scores are deterministic pre-publish heuristics, not measured retention or performance predictions. A published video's measured retention curve can be probed with one YouTube Analytics request; whether it is available depends on the channel, the video's age and views, and the connection's Analytics permission.
- Idea research depends on the configured YouTube Data API quota. An empty or unavailable research response is saved honestly and does not become a demand estimate. Editing creator idea fields marks the current evidence stale while retaining older dated snapshots.
- AI Shorts writes the Flow prompts; the clips are made by the creator in Google Flow (see the Flow guide on the AI Shorts page). Its plans stay on this device: cloud sync carries the History run with the package, not the plan.
- The application is not an Android app. It runs on the local laptop, or on one hosted machine as described in [docs/DEPLOY_INSTABOX.md](docs/DEPLOY_INSTABOX.md); the two copies do not share a database.

## Testing

Run the backend suite with pytest (`tests/conftest.py` makes every run hermetic: it ignores `.env` and all `WIN_ENGINE_*` variables, uses a throwaway database, and refuses any network connection other than to the local machine):

```powershell
pip install -r requirements-dev.txt
python -m pytest tests
```

The production image contains no test tooling. To run the suite in Docker without installing Python locally:

```bash
docker run --rm -v "$PWD:/app" -w /app python:3.11.16-slim sh -c "pip install -q -r requirements-dev.txt && python -m pytest -p no:cacheprovider tests"
```

Frontend checks run from `frontend/`: `npm ci`, then `npx tsc -b --noEmit`, `npx vitest run`, and `npm run build`. The Playwright suite (`npx playwright test`) drives a running app at `127.0.0.1:8000` and intercepts every request that could change data.

The backend suite covers migrations, ownership, snapshots, cloud synchronization, History, package selection, SEO generation quality, research evidence, retention learning, Ideas, experiments, AI Shorts, the channel package, quota accounting, and API behavior. The interface has its own Vitest suite (next to the source in `frontend/src/`) and Playwright suite (`frontend/e2e/`), and no browser tooling is installed in production Docker.

## Repository structure

```text
Seo-YT/
├── app.py                       # Application entry point
├── compose.yaml                 # Local Docker services
├── Dockerfile                   # Production image and health check
├── docs/                        # User, release, quality, and phase documentation
├── runtime/                     # Local data, backups, secrets, and generated artifacts
├── frontend/                    # React interface source (Vite); its build is in win_engine/api/static/app/
├── scripts/                     # Probe scripts (they spend quota; run by hand)
├── tests/                       # Backend test suite (pytest)
├── win_engine/                  # Application package
│   ├── analysis/                # Content understanding and SEO research
│   ├── api/                     # FastAPI app, routes, and the interface build
│   ├── core/                    # Configuration, schemas, logging, and rate limiting
│   ├── feedback/                # History, sync, analytics, and learning
│   ├── generation/              # Package generation and quality refinement
│   ├── ingestion/               # YouTube research and caching
│   ├── integrations/            # YouTube OAuth and Analytics integration
│   ├── llm/                     # Gemini client, prompts, and the model review
│   └── scoring/                 # Opportunity and outlier scoring
├── requirements.txt             # Production Python dependencies
└── requirements-dev.txt         # Test runner (pytest)
```

## Product direction

SEO YT is intended to become a private personal alternative to the most useful vidIQ and TubeBuddy workflows, not a public clone. Its advantage is the traceable loop from the creator's exact content to the generated package, actual uploaded metadata, comparable performance, and future channel-specific recommendations.

The product remains successful only when it reports insufficient evidence honestly and helps the creator make better decisions without promising an outcome YouTube itself does not guarantee.
