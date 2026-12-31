# Creator quality and evidence

This document replaces the overlapping dated Creator audit reports. Raw audit responses, screenshots and test logs remain under `runtime/`; project READMEs, the user guide, roadmap and changelog are retained.

## Quality contract

This is the contract since gate v3 (0.14.0). The design record is `docs/GATE_V3_PLAN.md` (section 2). What YouTube itself says is in `docs/YOUTUBE_SHORTS_GUIDANCE.md`.

- The verdict means one thing: this copy is accurate to the creator's script, breaks no YouTube rule, and is formatted correctly. It never implies reach. It must be able to fail for wrong meaning, and it must say when meaning could not be checked.
- Meaning is checked twice: by local rules on every check, and by one model review of the final titles, description, thumbnail lines, subject tags and hashtags against the script and brief. The words the review quotes as evidence are verified locally.
- Nothing is scored that YouTube says does not matter: tag volume, publish hour, `#shorts`, title length bands, hook-word bonuses, or the main search phrase in a Short's title. The house rules on tags that remain are listed under Known limits.
- The owner's fixed tags stay. Every Short carries the tags `yt` and `shorts`, always, in every path. They are labelled as the owner's fixed tags, earn no score and are exempt from every tag rule.
- The tool knows which channel a video is for and does not apply one channel's history to another.
- The tool tells the creator what does matter before upload (a checklist) and can explain a published video from its public data (a video check).
- Preserve creator source meaning and exact quotes. A silent quote description may add one concise, source-grounded contextual sentence, without inventing backstory, advice or outcomes.
- Subject tags must be relevant to the script, distinct and unambiguous. Autocomplete is an observed prediction, not search volume or a ranking guarantee.
- Separate retrieved results from results that pass relevance checks. When evidence is absent, say so rather than manufacture a competitor or performance claim.
- No check, score or heuristic here is measured CTR, views or search demand.
- Preserve UTF-8 History data. Do not publish or change YouTube videos as part of generation.

## Gate v3 (0.14.0, 2026-12-24)

Why it was built: a Short made with the tool got little reach, so the tool was audited. Replaying a saved run with titles that contradicted its script gave GREEN every time: "...Could Flood After Dark" for a script that says "on a perfectly sunny day", "...Shut Down by Hackers", "...Ninety Million Gallons". On the connected channel's 46 linked Shorts, the verdict and every stored score were unrelated to views: GREEN had a median of 1,178 first-window views, YELLOW 1,011 and RED 1,292. About 97% of those views came from the Shorts feed, which YouTube says is driven by what viewers do after a Short is shown (`docs/YOUTUBE_SHORTS_GUIDANCE.md`, section 13).

It was built in two rounds on 24 December. After the first, six real scripts were run against the live model and two adversarial reviews attacked the result. This section describes the gate after the second round; `docs/GATE_V3_PLAN.md` sections 7 to 9 record what changed and why.

### What the verdict means

GREEN, YELLOW and RED answer one question: is this copy accurate to your script, inside YouTube's rules, and correctly formatted?

- RED: a rule is broken or the copy misstates the script.
- YELLOW: the package is usable, but it has a point to look at, or it could not be fully checked.
- GREEN: no rule is broken, and the final copy was read against the script by the model review, with quoted evidence. Copy taken from the script is reviewed like any other copy; only the exact quote of a quote Short needs no review.

The result (`generation_quality`) has three sections, `format`, `accuracy` and `tags`, one plain sentence (`summary`), the rules version `v3-2026-12` and `stage` ("final" for the package's verdict). Every summary ends with "This says nothing about reach."

### The two readers

1. The rules (`win_engine/analysis/source_fidelity.py` and `win_engine/analysis/generation_quality.py`) run on every check and make no model call. For meaning they catch: an imagined scenario stated as fact (`hypothetical_stated_as_fact`), a time of day, weather, season or place the script contradicts (`setting_contradicts_source`), a number the script does not give (`number_not_in_source`), something the creator's claim restrictions forbid (`restricted_claim`), and breaking-news wording on a timeless or imagined script (`breaking_news_framing`). They also apply YouTube's published limits and the tool's format rules. They read the script, the exact quote, the on-screen text, the unique angle, the viewer promise, the factual claims and the proof. They do not treat visual notes, the audience, the thumbnail idea or tags as evidence for a claim.
2. The model review (`win_engine/llm/fidelity_judge.py`) is one Gemini request (a logical call: it may be retried or sent once to the backup model). It judges each final title, the description and each thumbnail line as supported, unsupported, contradicted or misleading, and quotes the script words it relied on. In the same request it reads the subject tags and hashtags and names those the video is not about. It only judges; it never rewrites copy. It fails soft: with no Gemini key, a spent quota, a timeout or an unusable answer, its status is `unavailable` and the gate says the wording was not verified.

Evidence. The quote the review gives is looked up in the script locally. It counts only when it is at least three consecutive words of the script (or two or more whole pieces of one field, in the script's order) and holds a content word. A single word, an ellipsis joining two places and words from two brief fields do not count. Whether a text makes a concrete claim is decided locally, not by the model's own flag. A "supported" verdict without such evidence becomes "unsupported" when the text makes a concrete claim; otherwise it is listed as accepted without evidence (`sections.accuracy.accepted_without_evidence`) and, for a title or the description, keeps the package from GREEN (`claims_not_verified`, reason `supported_without_evidence`). Copy taken from the script is reviewed like any other copy; only the exact quote of a quote Short needs no review item.

What each reader's verdict does:

- A title either reader rejects is dropped, a clean one leads, and the rejected title is listed with its reason (`sections.accuracy.rejected`). A rejection by the review counts only when it gives a reason.
- A description either reader rejects is replaced once by the creator's own words: the exact quote of a quote Short, otherwise the script's opening hook (the first sentence, and the second with it when the first has fewer than eight words), then the hashtag line. The gate runs again. The exact quote needs no review. A description recovered from the script is sent in the second review request when a call is left; otherwise it counts as not read and the package is YELLOW, "not verified" (`claims_not_verified`). `generation_trace.description_fallback` records `used`, `cause`, `stage` ("writer", "rules" or "review") and `passed`. The package is RED over its description only when the creator's own words are refused too (a script that itself opens by stating its imagined event as fact, for example).
- A written thumbnail line is judged beside its title. It is refused only when it contradicts the script, adds a fact, uses news wording or breaks a restriction; it does not need a what-if framing of its own. A refused line is replaced by the next clean line of that package the review read and supported, or left out, and stays in `sections.accuracy.rejected` marked `replaced`. The creator's own overlay text always ships as written: a concern about it is shown as a note (`creator_thumbnail_text_concern`). A thumbnail line alone never limits the verdict.
- A tag or hashtag the review names as off the subject is dropped with the review's reason (`irrelevant_tag`, `irrelevant_hashtag`). The fixed tags and `#shorts` are never sent to the review and cannot be dropped by it.

### What GREEN requires

- At least one title passed, and nothing else in the package breaks a rule.
- Every final title and the description were read by the model review, with quoted evidence. Only the exact quote of a quote Short needs no review. When the review could not run, or the copy changed after it ran, the package gets the note `claims_not_verified` and is YELLOW at best.
- At least one subject tag is left (`non_contextual_tags`).
- No other note that limits the verdict is open, and the package is not under the tool's own 90-point mark (see Known limits).
- For an AI Short, also three subject tags, two of them specific to the quote.

If the review rejects every title, titles built only from the script's own words take over once. They get one more review when the first one worked and a call is left. Nothing repeats. `generation_trace.final_title_fallback` says whether they were put in (`used`) and whether the gate accepted one (`passed`).

A RED package offers nothing to pick between: `ab_test_pack` is empty with a note, and `title_optimization.note` says no title passed.

### Measured on 24 December

The rules, against the first review's corpus (`REVIEW1`, scripts kept with the review):

| Check | Before round 2 | After |
|---|---|---|
| 138 wrong titles and descriptions refused by a rule | 55 | 86 |
| The same, GREEN at the final gate without a review | 0 | 0 |
| 150 honest titles and 46 honest descriptions refused by a rule | 17 | 1 |
| The six packages the owner approved by hand | 3 RED, tags and `#whatif` dropped | all GREEN with a full review, nothing dropped |

The 52 wrong texts the rules still pass are left to the model review: a wrong subject or place, a wrong count the script never contrasts, a causal claim no restriction names.

The model review, on a labelled set (`tests/fixtures/fidelity_eval_cases.json`, 24 scripts; the half below was held back from prompt tuning: 146 titles, descriptions and thumbnail lines, 73 honest and 73 wrong, and 33 tags and hashtags). One live run per configuration:

| Configuration | Wrong texts let through | Honest texts refused | Labels judged correctly | Time a review |
|---|---|---|---|---|
| `gemini-3.5-flash-lite`, thinking "minimal" (the default) | 0 of 73 | 3 of 73 | 33 of 33 | about 6 s |
| `gemini-3.5-flash-lite`, thinking "high" | 0 of 73 | 3 of 73 (the same three) | 33 of 33 | about 12 s |
| `gemini-helium`, thinking "low" | 0 of 73 | 0 of 73 | 33 of 33 | about 10 s |

Two of the three honest refusals were a quote of two whole script sentences, which the evidence rule now accepts; recomputed from the saved answers (no new live run) the default reads 1 of 73. The third is an English title on a Tamil script. The key's daily quota for `gemini-helium` ended after 20 requests, so the default stays the writer's model. Limits of this measurement: one run each, a model that is not deterministic, and only two wrong descriptions in the whole set, neither in the held-out half. `scripts/fidelity_judge_probe.py --eval` repeats it and spends one Gemini request per script.

### Tags and hashtags

- Fixed tags: every Short carries `yt` and `shorts`, last, in every path (Creator, local fallback, AI Shorts, Ideas, Demand). They are labelled as the owner's fixed tags, earn no score and answer to no tag rule. A long video never carries them.
- Tag labels: each final subject tag is labelled from YouTube's search suggestions (`demand_state`). `searched`: the tag is a suggestion, or, for a tag of two or more words, a suggestion is the tag with one word added. A one-word tag must be a suggestion by itself ("subway surfers" says nothing about "subway"). `not_found`: YouTube was asked and returned nothing close. `not_asked`: the lookup could not be made. On a Short a not-found tag is dropped unless fewer than three subject tags would remain; the AI Shorts path follows the same rule and records every theme it leaves out.
- A tag the writer proposed is kept without research only when its words are the creator's own: the script, the quote, the on-screen text or the unique angle. The target audience and the viewer promise ground no tag. Its evidence row says so (`origin: "writer"`, `demand_state: "not_asked"`). The app's own filled-in brief wording grounds nothing.
- A tag that fits the topic but shares too few words with the script may be kept on probation. It ships only if the model review read it and did not call it off the subject; with no review, or a review that did not read it, it is removed (`probation_tag_not_reviewed`).
- A tag or hashtag that breaks the creator's own claim restrictions is removed (`restricted_tag`, `restricted_hashtag`).
- Tag notes are information for every format. YouTube's own answer to "how important are tags" is "not important" (`docs/YOUTUBE_SHORTS_GUIDANCE.md`, section 5). The 500-character tag limit is counted the way YouTube counts it. `sections.tags` counts the tags that ship.
- `#shorts` is the last hashtag wherever it is written, because YouTube shows the first three hashtags by the title and the ones that name the video should lead (`docs/YOUTUBE_SHORTS_GUIDANCE.md`, section 4). A long video never gets it. A hashtag that joins two words is kept only when it is established or viewers are seen typing it (`hashtag_not_established`); a format label other than `#shorts` is dropped (`format_hashtag`). A Short may end with `#shorts` alone.

### Thumbnail lines

The writer returns one complete line of two to five words for each title. Each package's line is chosen in this order: the text the creator wrote in the thumbnail idea (first package only); the writer's line for that title when it is a complete thought and passes the script rules; a complete clause of the title; nothing (`thumbnail_text` is empty and `thumbnail_source` is "none"). A fragment, a bare name, a tag or "WATCH THIS" is never shipped, and no two packages share a line. The creator's own text always ships on the first package exactly as written. If a rule or the review raises a concern about it, the gate carries an information note (`creator_thumbnail_text_concern`) that names the text and what was said; nothing is swapped and the verdict does not change. A written line is judged beside its title: it is refused only when it contradicts the script, adds a fact, uses news wording or breaks a restriction, and it does not need a what-if framing of its own.

### What was removed, and why

These were removed because YouTube names no such rule, and because on the 46 linked Shorts no stored score related to views:

- Points for a 30-62 character or 4-12 word title.
- Points for hook words such as "secret", "truth" and "never".
- A mark-down for a title that is the whole quote. The exact quote is the standard title for a quote Short and leads when it fits. "Every title repeats the quote" is now a note, not a limit.
- A verdict lowered by a weak tag score.
- Labels given to title options by their position in the list. A package is now labelled by what its title does, and a Short is "Shorts feed".
- A stock "viewer promise" line, and a fixed sentence on every Short that claimed to say what the Shorts feed favours.
- The three most-viewed videos of a channel shown to the writer as a pattern to follow.

### The final sequence of the package stage

The order in `_generate_seo_suggestions` (`win_engine/generation/seo_generator.py`), after the writer and its one repair:

1. Refinement: the one refinement request, then a filter that removes promises the creator never made.
2. Final tag check: each subject tag is labelled searched, not found or not asked, a not-found tag is dropped on a Short, and `yt` and `shorts` close a Short's list (they are taken off a long video's).
3. YouTube-safe copy: the titles and description are made YouTube-safe first, so what is judged is what ships.
4. Rules pass: the gate runs with the rules alone and no model call. Titles the rules refuse are not sent to the review. If the rules refuse every title, titles built only from the script's own words are tried here. If the rules refuse the description, it is replaced by the creator's own words here.
5. Thumbnail lines are chosen for the titles that passed.
6. One model review of the final titles, the description, the thumbnail lines and their spare candidates, and the subject tags and hashtags the rules kept. It is skipped when no title passed the rules, because that package is RED whatever a review would say. Copy taken from the script is sent like any other copy; only the exact quote of a quote Short is not, because it needs no review.
7. Final gate: the gate runs again with the review. Only here does copy the review did not read keep the verdict from GREEN. If the review rejected every title, titles built only from the script's own words take over once, with one more review when the first one worked and a call is left. If the review rejected the description, it is replaced by the creator's own words and the gate runs again: the exact quote needs no review, and a description recovered from the script is sent in the second review request when a call is left. With no call left it is not read, and the verdict is YELLOW, "not verified".
8. Tags and hashtags the final gate noted are dropped; the tag evidence and the description's hashtag line follow.
9. Packages: one package is built per final title. A thumbnail line refused in any round is never put back; the gate judges the lines that ship until the two agree (four rounds at most, no new model call), and a line still refused is left out.
10. The 90-point mark, and for an AI Short the tag rule.
11. The summary and sections are rewritten for the final verdict, and the tag counts are taken again over the tags that ship.
12. The upload checklist is built.
13. The response is saved to History with the same fields the creator received.

Gemini requests of the package stage: the writer, its one repair, the one refinement and the review, four at most, and a fifth only for the second review described in step 7, when a call is left. An AI Short's package has a hard budget of four (`PACKAGE_MAX_CALLS` in `win_engine/generation/ai_shorts.py`), so it gets a second review only when the repair or the refinement was not used. These are logical calls: each may be retried or sent once to the backup model.

### Validation of the joined parts

On 2026-12-24 the backend suite passed in full after the second round: 3,622 tests and 3,611 subtests, with one existing Starlette/httpx deprecation warning. The tests never reach the network. `tests/test_v3_integration_pipeline.py`, `tests/test_v3_integration_paths.py`, `tests/test_v3_integration_contract.py`, `tests/test_v3r2_pipeline_stage.py` and `tests/test_v3r2_pipeline_routes.py` drive the whole package stage with a stubbed review; `tests/test_v3r2_realjudge_pipeline.py` and `tests/test_v3r2_golden_live_scripts.py` run the real review code against a faked HTTP reply, on the six scripts of the day's live run. `tests/test_v3r3_guards.py`, added after that count, guards three things earlier tests let through: `yt` and `shorts` present once and last on a Short after the gate drops or reorders tags, a long video getting neither, and the review's rejection of a thumbnail line being reported. Frontend tests and checks against the live model belong to release validation and are not counted here.

## Channel package (2026-12-29)

The version number was not raised; the tool is still 0.14.0. The profiles' posting hours were changed once more on 2026-12-30, and this section describes them after that change.

Why it was built: on 29 December the YouTube Studio numbers of both of the owner's channels were read: reach in the first hour, how many viewers stayed, and the times of past uploads. The packages the tool made that day were accurate, but not in the channels' voice: a 72-character quote as the title of a story Short, lower-case statement titles for the fact channel, two topic tags, and "Any day / Any time" as the posting advice.

### What the channel layer is

A last step after the gate, for `/analyze` only (`with_channel_package` in `win_engine/analysis/channel_package.py`). It takes the finished, checked package and arranges it by the house rules of the channel it is for. The result is `channel_package` in the answer. It is joined when the answer is sent and never stored, like the upload-ready description. A channel without a profile gets `{}`.

The profiles are in `win_engine/analysis/channel_profiles.py`, two of them: Kind of Lost (emotional story and quote Shorts) and Therla Bro (science and animal Shorts). A channel is matched by its id first, then by its name, handle or pasted channel address (`profile_for`). Therla Bro is not connected to the app, so only its public upload list is used.

Two facts about the video decide which rules apply (since 31 December 2026; before that every video was treated as a quote Short):

- `short` (`channel_video_format`): the stated length decides first (three minutes or less is a Short, so a 25-second video sent as a "story" is a Short), then the format the creator chose. A format the brief only guessed does not count: a request with no format holds "talking_head". With neither, the script's own words may say it is a Short; otherwise nothing was said and the card is made for a Short, with the note "No length and no format were given, so this is read as a Short." (Before 31 December the card was always a Short's. The first fix of that day used the general resolver, which reads the format first and calls an unstated video long, so a Short could lose its labels.) A long video gets no fixed tags, no `standing_short` tag and no `#shorts`; a fixed tag the creator typed that is not a Shorts label (`yt`) stays as the last tag, and a profile can name tags for every long video in `fixed_last_long` (both profiles leave it empty). The answer says `"format": "short"` or `"long"`.
- `quote` (`is_quote_video`): true only for a Short whose script is the quote itself, meaning the script has at most 12 words more than the typed quote, or reads like a standalone quote (`looks_like_standalone_quote`). A story that ends on a quote is not a quote. Only for a quote does the channel add the profile's `seed_extra_quote`, `standing_quote` and `standing_hashtags_quote`. On a story Short the quote tags and `#quotes` the checked package brought stay (the general package still treats a Short with a typed quote as a quote Short); on a long video they are left out. When in doubt the video is read as a story.

`notes` says what was decided, and only what is true of the card: "This is a long video by the length you gave, so no Shorts tags and no #shorts were added.", "Read as a long video because of the format you chose (no length was given), …", "No length and no format were given, so this is read as a Short.", and, for a channel that keeps quote rules, "Read as a quote Short, so this channel's quote tags and #quotes were added where there was room." or "Read as a story, not a quote, so this channel's own quote tags and #quotes were not added.", followed by "The ones shown came with the checked package or are your own." when the card does show one.

The source of the quote tags of 30 December was not the channel step but the keyword search: `demand_seed_phrases` in `win_engine/analysis/keyword_research.py` searched "<theme> quotes" for any request with a typed quote or words on screen, whatever its length. It no longer does for a video the creator said is long (`is_known_long_video`: a stated length over three minutes, else a chosen long-form format). Shorts and requests that say nothing are searched as before.

`keep_back` in the request (`win_engine/analysis/keep_back.py`) is the creator's own list of people or things the card must not name. It reaches every step: titles that name one are moved down ("names what you asked to keep back"), sentences of the checked description that name one are left out, tags and hashtags that name one are not used, and the writer is told "Do not name or describe: …" before the channel's rules. The creator's own lines are never changed.

The rules are house rules. They were read off a handful of each channel's own films and are not proof of anything:

- Kind of Lost: every older Short got about 1,200 views; the new story Shorts whose title was the film's closing quote did worse, and Studio's own assistant pointed at titles that give the whole punchline away.
- Therla Bro: one film with a How question as its title kept 77 of 100 viewers; the films before it, with statement titles and busy openings, kept 21 to 27.

No rule here is YouTube's, and none predicts reach, views or clicks. The layer scores nothing.

### Titles

`win_engine/analysis/channel_titles.py`. Pure: no network, and the same input always gives the same output.

- Candidates: the creator's own ideas (`title_ideas`, the first eight lines), the checked package's titles, and, for Kind of Lost only (`own_words`), the film's first spoken line and the words on screen (`on_screen_text`). `origins` says where each title came from.
- Order: titles that fit first, then longer ones, then those that give the closing line away. Inside each part: the creator's ideas, the first line, the tool's titles, the words on screen. A tool title that does not suit the channel's style (a question, or for Kind of Lost a line that speaks to "you") comes after the tool titles that do.
- Length: 50 characters for Kind of Lost, 60 for Therla Bro, counted on the shaped title with its emoji. A title of exactly that length fits.
- Giving the ending away (Kind of Lost only, `avoid_whole_quote`): a title whose words are the exact quote, or that holds at least 70% of the quote's words of four letters or more. A quote of four words or fewer is never counted.
- Shaping changes how a title looks, never what it says: a closing full stop and a closing `#shorts` are removed, a real question gets its question mark, Therla Bro titles are put in Title Case with number words as digits where the reading is certain, and one emoji is added at the end when the title has none. The emoji is chosen by a word in the title, the words on screen, the script or the unique angle, else the channel's default (Kind of Lost has one, Therla Bro has none), and it is left off when only the emoji would take the title over the length. A profile whose emoji rule says `"read": "title"` (Kind of Lost, since 31 December 2026) reads the title alone: a word of the script says what one scene shows, and one "midnight" in a film about silence between friends had put 🎆 on every title. The word "midnight" is no longer listed; "new year" is. A creator's own idea keeps its wording and can only gain the emoji.
- `moved_down` lists the titles put lower, with the reason: longer than the channel's length, or it gives the closing line away. On the card these are shown once, under "Moved down the list".
- The writer hears the length too. Told only as a content constraint, it kept to YouTube's 100: four of five live variants came back at 53 to 76 characters for a channel whose rule is 50. The length rule in `win_engine/llm/seo_writer.py` (`_house_title_limit`) now names the profile's limit minus six, which leaves room for the space and the emoji: 44 and 54. A quote Short's lead title may still be the whole quote. After the change the live variants were 26 to 44 characters (one run). This rule is in the shared writer prompt, so it also reaches packages made from Ideas, Demand and AI Shorts, which get no `channel_package`. On `/analyze` the profile's one-sentence title rule is also added to the creator's content constraints (`with_channel_rules`).

### Tags

`win_engine/analysis/channel_tags.py`.

- Order: the creator's own checked tags (`tag_ideas`), the checked package's tags, YouTube search suggestions about this video, then the channel's standing tags until the minimum is reached. On a Short the fixed tags `yt` and `shorts` are last. A long video has none of its own: a typed `shorts` is left out with a note, a typed `yt` stays last, and an arriving tag with the word "shorts" that the creator did not type is left out ("emotional short story" stays).
- On a long video of a channel with quote rules, an arriving tag with a quote word that the creator did not type is left out ("Left out 6 quote tags: this video is a story, not a quote."). A tag the model review removed from the checked package (`generation_quality.warnings` with `removed`) is passed as `rejected` and is not added back from a suggestion or a standing tag; a rejected tag that names a person ("she stopped texting first") only blocks suggestions about the same person.
- Standing tags are used in the order `standing_quote` (a quote only), `standing`, `standing_short` (a Short only). Kind of Lost keeps five quote tags, "emotional short story" for every video and "emotional shorts" for Shorts. Search words: `seed_extra` for every video, `seed_extra_quote` ("quotes") for a quote only.
- A suggestion that says "shorts" is not added to a long video. A suggestion with a quote word ("one sided friendship quotes") is not added to a video that is not a quote, unless one of the creator's own tags or the angle says the word itself (a quote tag the app's own package wrote does not open that door): a plain search such as "one sided friendship" brings such tags back on its own.
- Count: both profiles ask for 9 to 11. That count is of subject tags; the fixed tags come after it, so a list can hold 13.
- Searches: up to 8 a package, made only from the approved tags and the unique angle (phrases of the script and titles brought back tags about nothing). They use the search-suggestion lookup research already uses: no API quota, the same cache, and the same off switch. After three failed lookups in a row the rest are not sent.
- A suggestion is kept only when every word of it is in the video's own text (script, first titles, angle, tags) or is a generic search word such as "facts" or "quotes", and at least two of its words are the video's subject. Refused: a year or an @name, media words ("song", "movie", "episode"), a format or another language at either end ("... video", "... hindi"), and a broken cut of an approved tag ("old group" from "old group chat").
- An approved tag is never dropped to make room for a new one. Tags are only left out to stay inside 470 characters for the whole list: the newest additions first, never the fixed tags.
- `tags_added` records each added tag with the search that returned it (`channel standing tag` for a standing one). `tag_notes` says how many were added from suggestions and from standing tags, how many lookups failed, and when the minimum was not reached.

### Description

`win_engine/analysis/channel_description.py`. Pure and deterministic. It writes no sentence of its own.

- Order: lead, body, `Sources:` line, hashtags, credits.
- Lead: the exact quote for Kind of Lost, the first paragraph of the checked description for Therla Bro; the first two sentences of the script when there is neither.
- Body: the rest of the checked description without sentences the lead or the facts already say, then the creator's "who is this for" line (`description_line`), then the creator's facts (`description_facts`). A lead sentence that nearly repeats a fact (80% of its words) is dropped.
- A stray emoji at the very start is removed. Hashtags inside the checked description are taken out of the text and offered to the hashtag line.
- Hashtags: three, on a Short with `#shorts` first. The creator's own, written at the end of the "who is this for" line, come right after `#shorts`, so only two of them fit; then the checked package's hashtags, those found in the description, and the channel's standing ones (`standing_hashtags_quote` for a quote only, then `standing_hashtags`). On a long video `#shorts` and its other spellings (`#short`, `#ytshorts`, `#youtubeshorts`, `#shortsfeed`, `#shortsvideo`) are left out wherever they arrive, the creator's own included, with a note for the creator's own. A made-up hashtag (three or more joined words, or longer than 18 characters) is left out. `#shorts` first is the channels' own habit and is the opposite of the general package, where `#shorts` is last (see Tags and hashtags under Gate v3). The general package's hashtag line is unchanged.
- Credits: the creator's `credits` for this video, else the footer saved in Settings, never both.
- Length: 4,900 characters. Only the body is shortened, at a sentence end; the lead, sources, hashtags and credits are never cut.
- The ending guard (`keep_ending_back`, Kind of Lost only). It runs when the video is not a quote and the script has at least six sentences. Three rules, each on sentences of the checked description, read before the lead is taken. People: a family word ("mother", "uncle", "amma" and the like, however written) or a name that no sentence of the script's first third uses and a later one does. A name is a word of two letters or more that is not a common word, that the script writes with a capital inside a sentence, and that the description's sentence also writes with a capital; when the script also writes the word small ("New Year" and "a new sign"), only a capital inside the description's sentence counts, and a word the script only has at the start of sentences must open two of them. Words: two or more different words of four letters or more that only the last quarter of the script uses. Repeats: a sentence of that last quarter said again. The first version of 31 December looked for people in the last quarter only; in the film that caused it they are first named at sentences 55 and 59 of 117, so nothing was left out. `keep_back` terms work for every profile, format and script: a sentence that names one is left out, counted under its own note. Never read: the creator's own lines (quote, `description_line`, `description_facts`, `sources`, `credits`). A package or description hashtag that is a kept-back person or term is left out with a note. `left_out` holds every sentence left out, in order; the card shows it as `description_left_out`. Notes: "Left out 1 sentence that tells how the film ends.", "Left out 1 sentence that names what you asked to keep back.", "Left out a hashtag that tells how the film ends: #mother." The writer hears the rule too: the profile's `description_rules` follow its `title_rules` in the content constraints.
- `description_notes` says what was changed: a shortened body, a made-up hashtag left out, no exact quote given, own hashtags that did not fit, `#shorts` left out of a long video, sentences left out because they tell the ending. The card shows these notes.

### Posting-time plan

`win_engine/analysis/timing_ideas.py`. `upload_timing` answers one question: has the channel proven that a slot does better? Usually the answer is no, and then it names nothing. `timing_ideas` gives the creator something to do about that. It describes and plans; it never ranks the slots itself.

- Planned slots today: Kind of Lost 22:00, Therla Bro 19:00, India time, one upload a day each. Each slot's `why` says it is the one planned time and that no hour is proven better; it ranks no hour and holds no numbers. On 30 December it called 8 PM and 9 AM "tried and weak" and 10 PM the hour of the best starts, and that evening's 10 PM film got 1 view in its first hour. The numbers written in its place on 31 December were incomplete (three of five 10 PM films, two of six 7 PM films) and would have gone out of date with every upload. The channel's own history is in `tested`, read fresh each time.
- History: the channel's newest 50 public uploads, grouped into two-hour windows in the channel's timezone, each with its number of videos, their median views today and the most viewed title (`tested`). Each planned slot carries the same figures for its window and `tried` or `never tried`.
- `plan`: where to publish, what the history covers, and, when two or more times are planned, to swap which kind of video gets which time and to keep the test up until each time has 10 uploads. With one planned time it says there is nothing to compare it with. A window used at least three times whose median is above the planned one's is pointed out as the next time to test, with the words that this is too few to trust or does not prove it is better.
- `how_to_judge`: note the first 24 hours' views and how many viewers stayed, and count a difference only when the app's own timing check says it is larger than chance.
- `verdict`: "No posting time is proven better for this channel yet; this is a plan to test, not a forecast." Only when `upload_timing` itself names a slot does the verdict repeat that slot.
- `uploads_per_day` in the request (0 to 6) replaces the profile's number for this plan only.
- `upload_timing`, its strict test and the Upload timing panel are unchanged.

### What the channel layer never does

- It never writes a claim. Every part arranges text that passed the gate or that the creator typed.
- It never changes the checked package: `title`, `description`, `tags`, `hashtags` and `generation_quality` are what the gate left. A RED package stays RED, and the card marks it.
- It never reads the creator's own lines for accuracy. Title ideas, tags, the "who is this for" line, facts, sources and credits are the creator's and ship in the creator's words.
- It never says a posting time is better, and it never predicts reach.
- It never stops a package. A part that fails is left out with a note in `notes`, and a failure of the whole step gives `{}`.
- It is never saved. History, cloud sync and audits do not hold it.

### Validation

The changelog entry of 29 December records 384 new tests in six files (`tests/test_channel_profiles.py`, `tests/test_channel_package.py`, `tests/test_channel_titles.py`, `tests/test_channel_tags.py`, `tests/test_channel_description.py`, `tests/test_timing_ideas.py`), a whole backend suite of 4,199 passing tests and 984 passing screen tests. The tests never reach the network: search suggestions and the upload list are stubbed. The live writer was measured once (the title lengths above).

## Existing audited safeguards

Voice-over aliases normalize to the UI contract; one-letter words count in reading estimates; retention subgroups require five samples; retry diagnostics cover model switches and distinguish request-wide calls from writer calls. Cloud synchronization reports sanitized error codes and stages, retries transient connection establishment, and retains its durable queue. TLS checks remain enabled.

## Implemented changes

This section, Validation and the two live runs below are the record of the 2026-10-22 work, kept as written. Where they differ from the Gate v3 section above, the Gate v3 section describes the tool today.

Branch: `fix/creator-quality-and-evidence`.

- The writer returns separate `description_context` and literal `description_context_source_phrase` fields for quote Shorts. Sanitization keeps one grounded sentence and records retention/omission reasons in generation diagnostics. A valid source phrase supports paraphrases; unsupported-claim filters still apply. Exact source text stays intact. Unsupported causal titles, such as claiming love heals a wound when the source only says a wound from love heals, fail validation.
- Broad tag phrases whose autocomplete expansions mostly introduce foreign subjects lose eligibility. Thus `scar quotes` is not accepted as confirmation of emotional scars when its predictions point at characters or films. Quote tag selection removes near-duplicate mood variants and prefers a clear quote-format phrase. User-requested `yt` and `shorts` stay.
- A bounded exact-quote search complements semantic searches without increasing the query cap. Quote keyword signals come from grounded candidates rather than arbitrary adjacent word fragments. Official audio, songs and other explicitly different formats do not qualify merely by pasting a quote into their descriptions. Relevance screening remains conservative; zero retained results is a valid outcome, not grounds to fabricate evidence.
- A shared UI formatter distinguishes retrieval counts, retained results and unavailable legacy counts across research, angle and decision panels. Even an all-filtered response displays its retrieval diagnostics.
- Package source/format checks and the separate 0–10 title-writing heuristic have distinct descriptions. Neither claims measured CTR or reach.
- Quote thumbnail text uses title-derived concepts rather than generic `... QUOTES` category labels. Optional scores and creative guidance are expandable. Creator avoids duplicate generation toasts over mobile controls, and upload timing is labeled a suggested starting window.

## Validation

Verified on 2026-10-22 after rebuilding the frontend and Docker app:

- Backend: 1,826 tests and 803 subtests passed. One existing Starlette/httpx deprecation warning remains.
- Frontend: 466 tests across 45 files passed; TypeScript and Vite production build passed.
- Chromium Creator tests: 8 passed, including mobile retrieval accounting and avoiding duplicate toast overlays.
- The captured live scar response was rendered in the rebuilt Creator page on desktop and at 390px mobile width: no browser errors or horizontal overflow. This UI replay did not make another generation request.
- Application health: database and cache healthy. Post-rebuild logs contained no application errors. Cloud sync reported healthy/idle, zero pending uploads and zero consecutive failures; the two new packages were pushed by the configured sync service.

| Live test | Run | Duration | Unique results retrieved | Retained after screening | Description context |
| --- | --- | --- | --- | --- | --- |
| Love, hurt and a lasting scar | 69 | 12.39 seconds | 132 | 0 | Retained |
| Small steps every day can lead to big changes | 70 | 13.21 seconds | 148 | 5 | Retained |

These final reruns reused cached YouTube responses, generated fresh Gemini packages, and exercised the new source-screen cache version. Both passed local package checks. Saved History title, description, tags and hashtags were compared with the UTF-8 live response.

### Scar package, run 69

Title: **The lingering scars left behind by love**

Description:

> When you are in love, and you get hurt, it’s like a cut. It will heal, but there will always be a scar.
>
> A reflection on how emotional wounds heal while leaving lasting scars behind.
>
> #shorts #quotes #love

Note: since 0.14.0 `#shorts` is written last, so this line would now read `#quotes #love #shorts`.

Tags: `hurt quotes`, `love quotes`, `scar from love`, `yt`, `shorts`.

The package preserves the meaning and adds a short contextual sentence. Its topic tags are relevant, but this run has no retained comparable-video evidence; the interface labels them as script-derived and does not claim measured demand.

### Daily-progress package, run 70

Title: **Small steps every day can lead to big changes.**

The description retains the quote and adds: “A reflection on how consistent daily progress shapes our future over time.” Hashtags: `#shorts #quotes #SmallDailySteps` (since 0.14.0 `#shorts` is written last). Tags: `small steps big changes`, `small daily steps`, `yt`, `shorts`.

The five retained results are model-screened comparisons, not proof of search volume or future performance. The contextual sentence is relevant but still uses a template-like “A reflection on” opening; future writing evaluations can improve variety without loosening source fidelity.

## Known limits

1. The verdict and every score say nothing about reach. On 46 linked Shorts none of them related to views, and YouTube names only viewer behaviour for the Shorts feed.
2. The rules alone cannot catch everything. Of 138 deliberately wrong titles and descriptions they refuse 86. The other 52 need the model review: a wrong subject, place or name, a claim that is the opposite of the script's, the right number with the wrong unit, a dropped "could", an addition the script is silent on such as "shut down by hackers". When the review is unavailable such copy is YELLOW, "not verified", and never GREEN.
3. The checks are English-first. The rule that tells a fragment from a complete line and the rule that catches an imagined scenario stated as fact read English only. Copy in Tamil, Tanglish or Hindi is judged for meaning by the model review only.
4. The model review is a model. On the held-out set it let no wrong text through and refused 1 to 3 honest ones in 73, in one run; it is not deterministic, and that set holds no wrong description. Its reasons are shown. The local evidence check proves that the quoted words are in the script, not that they support the claim: a wrong "supported" beside a real quote passes.
5. Tags can still lower a verdict in three places. A package left with no subject tag at all is YELLOW (`non_contextual_tags`); a long video's 90-point mark counts tag relevance; an AI Short needs three subject tags, two of them specific, for GREEN. These are house rules, not YouTube's.
6. The 90-point mark is the tool's own wording heuristic. A YELLOW from it is a prompt to read the copy, not a finding about the video.
7. A description that was replaced is short: the exact quote, or one or two sentences of the script; add a line of your own if you want one. The exact quote needs no review. A description recovered from the script is reviewed like any other copy when a call is left; with none left the package is YELLOW, "not verified". The writer stage and the final stage may each make this replacement once.
8. The creator's own thumbnail text ships as written even when the check raises a concern; the concern is a note, so read it. A package can have no thumbnail line (`thumbnail_source: "none"`) when the creator gave none, the writer's line was refused and the title has no clause that stands alone. The rules that tell a fragment from a line are English; a line in another script only has to be two words and a whole part of its title.
9. A tag the writer proposed in the creator's own words (the script, the quote, the on-screen text or the unique angle) is kept when nothing else is known about it. It can still be a poor label. The model review drops such a tag when it runs; without it the tag ships, labelled as the writer's and as not asked. A tag on probation is different: it never ships unless the review read it.
10. A "not asked" tag means the suggestion lookup could not be made: it is off, unreachable, or the lookup limit was spent. The tag is neither searched nor refused. A "searched" tag was seen in YouTube's suggestions; that is not search volume.
11. Research saved for an Idea or a Demand topic was gathered for the connected channel. Only the package step knows the target channel. A package made from an Idea gets its posting time worked out again at that step. A package made from a Demand topic that has no Idea, and an AI Short, carry no posting time at all.
12. The connected channel is recognised by its title or id (the @ sign, case and spaces are ignored). Its handle is not stored, so a handle that differs from the title is treated as another channel. Packages saved before 0.14.0 name no channel, so after a disconnect a package for that old channel is compared with none of them.
13. What the tool learns from a channel is narrow on purpose. No example video is shown to the writer. A finding is stated only when a named attribute passes a test, and on a channel whose videos have no recorded length bucket or topic only "question title" and "edited title" can be tested at all.
14. "No reliable pattern" for posting time is not "no effect". On a channel like the connected one (44 Shorts, about a 30/70 split between slots) the test can only detect a large slot effect: it would usually find a slot worth about three times the views and says little about one worth less than one and a half. When views run in long streaks it names a slot wrongly in about 2% of simulated channels by 150 uploads. Long videos are still compared per covered day of their first window.
15. The video check reads public data only. It cannot see impressions, how many viewers stayed to watch, or traffic sources. When YouTube refuses a request without a reason code, up to 120 characters of YouTube's own message are shown.
16. The writer prompt, the review and the pipeline are covered by tests with a stubbed model or a faked HTTP reply. How the live model behaves was measured once on 24 December (the table above); it is not re-measured by the test suite.
17. Packages saved before 0.14.0 have no gate sections, checklist or channel fields. History shows them without those parts. A posting time saved under the older method is shown marked stale, as a record and not as advice.
18. Several helper functions exist in more than one module and should be merged into one: the tag limits, the lists of fixed tags and sentence splitting. Until they are, a change to one copy can leave another behind.
19. The reviews of 24 December that these limits come from are listed in `docs/reviews/2026-12-24/`.
20. The channel package exists for two channels only, and their profiles are written in code (`win_engine/analysis/channel_profiles.py`), not in Settings. A third channel, or a changed rule, needs a code change. Any other channel gets no card and its channel package fields are ignored.
21. The profiles are house rules read off a small number of films on 29 and 30 December 2026: one well-kept question title, a few story Shorts, a handful of first hours. They are not YouTube's rules and not evidence of reach, and a title that follows them is not a better title by any measure the tool holds. The planned posting hour is a habit to test, not the hour of the best starts: YouTube Studio shows 3, 227, 32, 112 and 1 views in the first hour for five films at the same hour (read 31 December 2026).
22. The channel package is made by `/analyze` only and is never saved. History does not show it, a reloaded page loses it, and packages made from Ideas, Demand and AI Shorts do not get it. Those paths still hear the channel's title length, because that rule sits in the shared writer prompt.
23. The creator's own lines in the channel package (title ideas, tags, the "who is this for" line, facts, sources, credits) are not read by the gate or the model review. Own title ideas are only checked for length and for giving the closing line away.
24. On a Short the channel package's hashtag line starts with `#shorts` and the general package's ends with it. Both are shown; the creator pastes one of them.
25. A profile's tag count limits subject tags. On a Short `yt` and `shorts` come after them, so a list of 11 subject tags has 13 tags. Whether a video is a quote is decided by comparing the script with the typed quote. A quote Short whose script also describes the footage at length is read as a story and loses the channel's extra quote tags and `#quotes`; the checked package's own tags and hashtags still arrive. A story has one standing tag (two on a Short), so its list often ends below the channel's 9.
26. The tag top-up needs the network. Without search suggestions the list is filled with standing tags only up to the minimum, and a note says the lookups failed. A kept suggestion shares words with the video; that is not search volume, and it was not read by the model review.
27. The posting-time plan is a plan to test. Its history is the public upload list: the newest 50 uploads with the views they have today, not first-day views, so an older video has had longer to collect them. Reading the list spends YouTube quota (three 1-unit requests when it is not cached; it is kept in memory for 30 minutes), and when it cannot be read the plan is made without history. With one planned time there is nothing to compare.
28. The "giving the ending away" test for titles compares words with the exact quote. It cannot see a title that gives the ending away in other words, and it does nothing when no exact quote was given; a title is otherwise only checked against the creator's `keep_back` list. The description's ending guard compares words and does not understand the story. It misses a turn told in other words (the real description of 30 December keeps "the people who have been writing to you all along"), and a person the film names in its first third. It can leave out a harmless sentence: one that names a mother or sister the film is about but first names at sentence four of ten, one that shares two words with the last quarter, or one that writes a late-named place or festival with a capital. A script typed without capitals or full stops is one sentence to it, so only `keep_back` works there. It does not read the creator's own quote, also when that quote is the film's closing line, so on a story Short the quote can still lead the description while a sentence about it is left out. What is left can open in the middle of a thought. `description_left_out` shows every sentence that went.

### From the 2026-10-22 review

These tests verify the identified regressions, not every possible model output. Conservative screening can reject useful comparisons, and model-generated writing still benefits from human review. No channel analytics were connected for this review, so neither the package score nor these changes establish why the channel receives 1.2k–1.9k views. Reach needs evaluation against actual viewer response after publication. No video was uploaded or published to YouTube during these tests.
