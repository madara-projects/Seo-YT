# Win-Engine OS: Complete User Guide
### *The Creator Intelligence Operating System for YouTube* (v0.14)

Welcome to **Win-Engine OS**! This guide will help you get the most out of your local-first YouTube SEO and creator intelligence workstation.

---

## ⚡ Quick Start: 3 Steps to Launch

```
1. Start Docker  ──▶  2. Open Browser  ──▶  3. Connect Channel & Create
   docker compose up    http://127.0.0.1:8000   Settings ➔ Creator
```

1. **Start the Engine**: Put your keys in `.env` (see the README section "Configuration"), create the data folder once (`mkdir runtime/data`, or `New-Item -ItemType Directory -Force runtime/data` in PowerShell), then run `docker compose up -d --build` in your project folder.
2. **Open the App**: Go to **[http://127.0.0.1:8000](http://127.0.0.1:8000)**. The address opens **Creator**. Use `127.0.0.1` rather than `localhost`: the YouTube OAuth callback is registered on `127.0.0.1`.
3. **Check Settings**: Open **Settings** (the last item in the sidebar, under *System*), connect your YouTube channel and check that the AI & data providers show as configured. Keys are not typed into the app; they live in `.env`.

The sidebar groups the pages as **Studio** (Dashboard, Creator, AI Shorts, History), **Performance** (Channel), **Research lab** (Ideas, Demand, Audits, Video check, Experiments, Watchlist) and **System** (Settings). On a desktop it folds into an icon rail with the button at its top or **Ctrl+B**.

> [!TIP]
> **Theme Switching**: The sun/moon button in the top bar switches between light and dark. **Settings ➔ Appearance ➔ Theme** also offers **System**, which follows your operating system. The choice is saved in this browser only.

---

## 🔄 The 6-Step Creator Loop

Win-Engine OS follows a continuous learning loop that connects your pre-production ideas with post-publication YouTube performance:

```
┌─────────────┐     ┌──────────────┐     ┌──────────────┐
│  1. IDEA    │ ──▶ │ 2. RESEARCH  │ ──▶ │  3. PACKAGE  │
│    Ideas    │     │ Demand/Watch │     │   Creator    │
└─────────────┘     └──────────────┘     └──────────────┘
                                                │
                                                ▼
┌─────────────┐     ┌──────────────┐     ┌──────────────┐
│  6. LEARN   │ ◀── │   5. AUDIT   │ ◀── │  4. PUBLISH  │
│ Experiments │     │    Audits    │     │YouTube Studio│
└─────────────┘     └──────────────┘     └──────────────┘
```

| Step | Workspace | What You Do |
| :--- | :--- | :--- |
| **1. Idea** | **Ideas** | Save video ideas in your private backlog, research them and carry the strongest into a package. |
| **2. Research** | **Demand** and **Watchlist** | Take dated snapshots of what YouTube showed for a topic (no invented search volume) and follow channels and videos as benchmarks. |
| **3. Package** | **Creator** or **AI Shorts** | Generate title options, a description, tags and hashtags from your script or idea. For an AI-made quote Short, AI Shorts also writes the Google Flow prompts. |
| **4. Publish** | *YouTube Studio (Manual)* | Copy your selected package into YouTube Studio and upload your video yourself. |
| **5. Audit** | **History**, **Audits** and **Video check** | Link the uploaded video to its package in History, then compare what you generated with what went live and how it has performed. Video check reads the public data of any published video. |
| **6. Learn** | **Experiments** | Compare a Control and a Variant across your own published videos, reported as directional evidence. |

---

## 🛠️ Complete Workspace Breakdown

---

### 1. Dashboard

Your overview of channel numbers, package quality signals and what the tool has learned so far. Every card says when its data is unavailable or the channel is not connected instead of showing a number.

- **Key numbers**:
  - **Views (28 days)**: the real 28-day figure from YouTube Analytics, once your channel is connected and synced.
  - **Estimated watch time**: from the same 28-day sync, or from your linked videos.
  - **Avg opportunity score** and **Avg title wording score**: both marked *Heuristic*, with the change against the previous window. The title wording score is a wording heuristic, not measured CTR and not a views estimate.
- **Start a new SEO package** and **Connected channel**: a quick way into Creator, and your channel's snapshot.
- **Title wording score by content angle**, **Learning confidence** and **Retention risk spread**: learning from results starts only once enough comparable videos have matured.
- **Recent packages** and **Titles by wording score**: your latest saved packages, and saved titles ordered by the wording heuristic, not by views or any published result.
- **Does the Opportunity Score track your results?**: compares past scores with the results of your published videos within comparable groups. It says when there is not yet enough evidence, and recommends keeping, recalibrating or retiring the score only once there are enough videos.

---

### 2. Creator (The Core Engine)

Creator turns your script or idea into a ready-to-upload title, description and tags. It is one input screen followed by four result tabs. Nothing here uploads, publishes or changes a YouTube video.

#### The input screen
1. **What are you making?**: **Short** (vertical, up to 3 minutes: a focused tag set that always ends with your fixed tags `yt` and `shorts`, `#shorts` as the last hashtag and never forced into the title, no chapters), **Long video** (over 3 minutes, with an optional kind such as Tutorial, Vlog or Review: no `#shorts`, chapters only from your own timestamps) or **Not sure** (the format is inferred from your script and labelled as inferred).
2. **Your script or idea**: paste the script, then fill in the brief fields that apply, such as *Who is it for?*, *What will viewers get?*, *What makes it different?*, *Proof you can show*, *Facts stated in the video*, *Claims to avoid*, *Thumbnail idea* and *Title style* (Balanced, Searchable or Curiosity-led). Quote and visual fields include *On-screen quote or text*, *Background visuals*, *Voice-over* and *Length (seconds)*. Two of these do more than guide the writer. *Claims to avoid* is binding: copy that makes a claim you listed there is rejected by the check, where it can be detected. Text you write for the thumbnail inside *Thumbnail idea* (for example a line in capital letters such as NO HUMANS. NO PUMPS.) is used as the first package's thumbnail line.
3. **This video is for**: your connected channel, or **Another channel** with its **Channel name**. See "Which channel a video is for" below.
4. **Language and region**: *Output language*, *Spoken language* and *Region*.
5. **For your channel package (optional)**: a closed group below *More details (optional)* with your own title ideas, tags, description lines and uploads per day. It is used only for a channel the tool holds a profile for. See "Your channel package" below.

#### The four result tabs
| Tab | What it holds |
| :--- | :--- |
| **Package** | The **Accuracy and rules check**, the title, description, hashtags and video tags with copy buttons, the thumbnail direction, a preview, the Opportunity Score and the **Upload timing** panel. For a channel the tool holds a profile for, the **Ready for** card, which carries the channel's name, comes first (see "Your channel package" below). |
| **Compare options** | Every option side by side: its approach, what it is best for, its intent and its title wording score. |
| **Research and insights** | The creator brief and where each field came from, the YouTube research (queries run, public results, keyword signals, warnings), the research-backed tag selection, the content angle and the hook, pacing and retention assistant. |
| **Before you publish** | The **Before you upload** checklist, why the package was suggested, the pre-publication scoring, the manual pre-publish checklist and the upload package to copy. For a long video it also prepares a **YouTube Studio test (Test & Compare)**: up to three title and thumbnail variants for YouTube's own A/B test. |

What to expect in a package:
- **Title options**: up to five validated titles. When fewer pass the quality checks, fewer are returned rather than padded. Each option's label says what that title does (a Short's options carry "Shorts feed"); no label is given by a title's position in the list. A title the check rejects is dropped and listed with its reason. A title that is your exact quote is normal for a quote Short and leads when it fits.
- **Description**: written for viewers. If the check refuses the written description, it is replaced by your own words (your exact quote, or the opening of your script) and a line under the result says so; add a sentence of your own if you want more. Chapters appear only for a long video whose script includes valid chapters of your own: the first at `0:00`, at least three, each at least 10 seconds, with the last checked against the length you gave. Shorts get no chapters, and timestamp lines you did not supply are removed.
- **Tags and hashtags**: chosen for the format, with the evidence for each tag in the Research tab. See "Tags and hashtags" below for the fixed tags, the tag labels and why `#shorts` is last.
- **Thumbnail text**: one line per package, with where it came from: your own thumbnail idea (first package), a line written for that title, or a complete part of the title. A fragment of a sentence, a bare name, a tag or a filler line is never used, so a package can have no line at all; it then says so, and you write your own or leave the image without text. Your own thumbnail text is always used exactly as you wrote it; if the check has a concern about it, a note names the text and says what was found, and the verdict does not change. A written line is judged beside its title and refused only when it contradicts your script, adds a fact, uses news wording or breaks one of your restrictions. A written line the check refuses is replaced or left out and stays listed with its reason.
- **Research**: the built-in default is 25 results per YouTube search (`youtube_max_results` in `win_engine/core/config.py`). `WIN_ENGINE_YOUTUBE_MAX_RESULTS` in `.env` overrides it (1 to 50), and the `.env.example` that comes with the tool sets it to 50. A Short is compared only with Shorts.
- **Source label**: each result says whether it was **Written with Gemini** or is a **Local fallback**.

#### What GREEN, YELLOW and RED mean

The **Accuracy and rules check** at the top of the Package tab answers one question: is this copy accurate to your script, inside YouTube's rules, and correctly formatted? It says nothing about reach, views or clicks. A GREEN package can get few views and a YELLOW one many. On the connected channel's 46 linked Shorts the verdict and every stored score had no relation to views, and YouTube names only what viewers do after a Short is shown as what drives the Shorts feed (see `docs/YOUTUBE_SHORTS_GUIDANCE.md`, section 13).

The copy is read twice:

- **The rules** built into the tool run on every check. They catch, for example, an imagined scenario stated as fact, a time of day, weather, season or place your script contradicts, a number your script does not give, a claim you listed under *Claims to avoid*, breaking-news wording on a timeless or imagined script, and anything over YouTube's published limits.
- **The model review** is one Gemini request (it may be retried, or sent once to the backup model) that reads the final titles, description and thumbnail lines against your script and brief, and reads the subject tags and hashtags to see whether the video is about them. The words it quotes from your script as evidence are looked up in the script by the tool: a quote counts only when it is at least three words in a row from your script. It only judges; it never rewrites your copy.

| Verdict | What it means | What to do |
| :--- | :--- | :--- |
| **GREEN** | No rule is broken, and the final copy was read against your script: by the model review, with words quoted from the script. Copy taken from your script is reviewed like any other copy; only the exact quote of a quote Short needs no review. | Go on to the **Before you upload** checklist. |
| **YELLOW** | The copy is usable, but there is a point to read first, or the wording could not be checked against your script. | Read the notes in the panel before you copy anything. |
| **RED** | A rule is broken or the copy misstates your script. For example, no title passed, or the description was rejected and your own opening words were rejected too. | Do not upload this copy. Fix what the notes name, or generate again. A RED package offers no pair of titles to test. |

The panel has three rows, **Accuracy to your script**, **YouTube rules and format** and **Tags**, and one sentence that sums up the result.

- **"The wording could not be checked against your script"**: the model review did not read this copy. The panel gives the reason: no Gemini key is set up, Gemini's quota or rate limit was hit, it took too long, its answer could not be read, or the copy changed after the review ran. The rules still ran, so no rule is broken, but the meaning was not checked by the review, and the package is YELLOW at best. What to do: read the titles, description and thumbnail text against your script yourself, or generate again when Gemini is available. Take extra care with copy in Tamil, Tanglish or Hindi: the built-in rules read English only, so for those languages the model review is the only check of meaning.
- **Why a title was dropped**: a title the rules or the model review reject leaves your options, and a clean one leads. Open **Titles removed and why** in the panel to see each dropped title with its reason. If the review rejects every title, titles built only from your script's own words take their place once, and they are reviewed too when a Gemini call is left.
- **Accepted without a quote from your script**: the model review accepted these texts but quoted no words of your script to back them. A title or description in that state keeps the package at YELLOW; a thumbnail line in that state is not used. They are worth a second look.
- **Replaced**: a description or thumbnail line the check refused and the tool then replaced is still listed, marked as replaced, so you can see what was refused and why.
- **GREEN needs the copy to have been read.** Without the model review the best result is YELLOW, however clean the copy looks. Copy taken from your script is reviewed like any other copy. Only the exact quote of a quote Short needs no review. A description the tool recovers from your script is sent in a second review request when a Gemini call is left; otherwise the package is YELLOW and says the description was not verified.

#### Tags and hashtags

- **Your fixed tags**: every Short's tag list ends with `yt` and `shorts`. They are your fixed tags: always kept, always last, never scored, and no tag rule applies to them. Long videos do not get them.
- **Why `#shorts` is last**: YouTube shows the first three hashtags by the title, and it recognises a Short by its shape and length, not by `#shorts` (see `docs/YOUTUBE_SHORTS_GUIDANCE.md`, section 4). So the hashtags that name the video come first and `#shorts` closes the list. A long video never gets it.
- **searched, not found, not checked**: each subject tag carries a label taken from YouTube's search suggestions.
  - *searched*: the suggestions show viewers typing this tag, or, for a tag of two or more words, the tag with one more word. A one-word tag must be a suggestion by itself: "subway surfers" says nothing about "subway". It is not search volume.
  - *not found*: the suggestions were asked and showed nothing close. On a Short such a tag is dropped, unless fewer than three subject tags would be left. AI Shorts follows the same rule.
  - *not checked* (saved as `not_asked`): the suggestions could not be asked, because the lookup is turned off, could not be reached, or the lookup limit for the package was used up. It says nothing about the tag either way.
- **Tags in your own words**: when research and the suggestions are unavailable (a spent YouTube quota, for example), a tag the writer proposed is kept only if its words are yours: from the script, the quote, the on-screen text or the unique angle you typed. Who the video is for and what viewers will get do not make a tag yours. It is labelled as the writer's and as not checked.
- **Tags on probation**: a tag that fits the topic but shares few words with your script is kept only for the model review to judge. It is used only if the review read it and did not call it off the subject; without the review it is removed.
- **Tags that break your restrictions**: a tag or hashtag that says what your *Claims to avoid* forbid is removed.
- **Dropped by the review**: a tag or hashtag the model review finds is not what the video is about is dropped, and the panel shows the review's reason. Your fixed tags and `#shorts` are never sent to the review.
- **Hashtags that join words**: a hashtag such as `#HolidayPhysics`, made by joining two words, is kept only when it is an established hashtag or viewers are seen typing it. A Short can end up with `#shorts` alone.
- **Tag notes are information.** YouTube's own answer to "how important are tags" is "not important" (see `docs/YOUTUBE_SHORTS_GUIDANCE.md`, section 5). The tool gives no points for the number of tags or for filling the 500 characters, and it counts the 500-character limit the way YouTube counts it. Tags can still lower a verdict in three places, all house rules and not YouTube's: a package left with no subject tag at all is YELLOW, a long video's 90-point mark counts tag relevance, and an AI Short needs three subject tags, two of them specific, for GREEN.

#### Which channel a video is for

**This video is for** tells the tool which channel will upload the video. The same question is asked on the AI Shorts page and when you generate a package from an Idea or a Demand topic.

- **Your connected channel** (the default): its past videos and titles are used for the package.
- **Another channel**: type its name under **Channel name**. The package is then written without the connected channel's history: none of its video results, retention history, audience activity or upload timing is used, none of its saved titles is listed anywhere in the package, and the package says so in its "Channel history" line. The **Before you upload** checklist adds a note for a channel the tool has no history for. A name that is only "@" is refused: finish the name, or clear the field for the connected channel.
- **What the tool takes from your channel**: no example video is shown to the writer, and the most-viewed videos are never called a pattern. A finding about your videos is used only when a named attribute (a question title, an edited title, a length, a topic) passes the tool's test; the "Channel history" line says whether one did.
- The connected channel is recognised by its title or channel id. Its @handle is not stored, so a handle that differs from the title is treated as another channel. Pick the connected channel option instead of typing its handle.
- Research saved for an Idea or a Demand topic was gathered for the connected channel. Only the package step knows the target channel. A package made from an Idea gets its posting time worked out again at that step. A package made straight from a Demand topic, and an AI Short, have no posting time.

#### Upload timing

The **Upload timing** panel names a posting slot only when your own channel's history separates it under a strict test: uploads are compared with others from the same stretch of your channel's life (so a growing channel or a changed schedule cannot pass for a good hour), the bar tightens as your history grows, and a slot must pass twice, ten uploads apart. A day and an hour are named together only when the uploads they share pass as a group. The panel then says what the comparison found, with its numbers. A slot is an association in those uploads, not proof that the hour caused the views, and not a forecast for the next video.

"No reliable pattern" does not mean posting time has no effect on your channel. With a few dozen uploads the test can only find a large difference between slots; a small one stays invisible.

A package saved before this test existed may hold a posting time from the older method. It is shown marked as computed with the older method, kept as a record and not as advice.

When there is no reliable pattern the panel recommends no posting time. It says why, for example **Your channel's history does not separate posting times**, **Not enough measured uploads yet to compare posting times** or **The connected channel's history was not used for this video**. It then shows YouTube's own statement that publish time is not known to affect a video's long-term performance and, when known, the hours your viewers are online, as a hint for early views only. A video made for another channel never gets a personal window.

#### Your channel package

For two channels, **Kind of Lost** and **Therla Bro**, the tool holds a profile: that channel's house rules for titles, tags, the description and posting times. The rules were taken from each channel's own YouTube Studio numbers on 29 December 2026, and the posting hours were changed on 30 December after the first films at new hours. They are house rules. Like everything else here, they predict nothing about reach, views or clicks.

When **This video is for** names one of these channels, the **Package** tab opens with a card titled **Ready for Kind of Lost** or **Ready for Therla Bro**: the same package, arranged the way that channel uploads.

- **Which channels**: the two profiles live in the tool's code, not in Settings. A channel is recognised by its id, or by its name, handle or pasted channel address. Therla Bro is not connected to the app: choose **Another channel** and type its name. For any other channel there is no card and the fields of the group are ignored.
- **Only on this page**: a package made from an Idea, from a Demand topic or on the AI Shorts page gets no card. The writer is still told the channel's title length on those paths, because that rule sits in the writer prompt all of them share.
- **Not saved**: the card is made when the answer is sent and is never saved. History does not show it, and reloading the page loses it. Copy what you need before you leave the result.
- **What it does not touch**: the card only arranges text that passed the **Accuracy and rules check**, or that you typed. The checked package below it and its verdict are unchanged. A RED package is marked on the card as well.
- **When there is a card**: it appears whenever there is something to show: a title, a description, tags or a plan.
- **Long video, story or quote**: the card is arranged for the video you have, and a note at its foot says how it was read.
  - A **long video** gets no `shorts` tag and no `#shorts`, and no `yt` unless you type it under **Your own tags**; a typed `yt` stays as the last tag. The length you gave decides first (three minutes or less is a Short, whatever the format says), then the format you chose. When you give neither, the card is made for a Short and a note says so. A tag with the word "shorts" or a hashtag ending in "shorts" that the checked package brought is left out of a long video too.
  - For Kind of Lost a video is a **quote** only when it is a Short whose script is the quote itself (the quote and up to 12 words more, or a short line that reads like a quote). Anything else is a **story**, also when it ends on a quote. Only for a quote does the channel add its quote tags, the word "quotes" in its tag searches and `#quotes`. On a story Short the quote tags and `#quotes` that the checked package brought stay, and the note says that is where they came from. On a long video they are left out as well, with a note.

**The fields.** The group **For your channel package (optional)** is closed until you open it, and all of it is optional. What you type here stays in your words. It is not read by the accuracy check, so check it yourself.

- **Your own title ideas**: one per line (up to 600 characters; the first eight lines are read). Your wording is kept; only an emoji is added when the idea has none and it fits. Ideas that follow the channel's rules are listed first. One that is too long, or that gives the closing line away, is moved down with the reason.
- **Your own tags**: tags you have already checked, separated by commas or lines (up to 600 characters). They come first; the tool's tags and search suggestions fill the places that are left.
- **Who is this video for?**: one line for the description, in your words (up to 300 characters). Hashtags you write at the end of this line count as your own hashtags.
- **Keep back (do not name)**: people or things the card must not name, separated by commas, for example `his mother, Kabir, the call` (up to 300 characters; the first 20 are read). Use it for a story's turn: the tool cannot know what the turn is unless you say it. A title that names one is moved down the list, a sentence of the written description that names one is left out, and tags and hashtags that name one are not used. A word is found whatever its case, with a plural or 's, and a leading "his", "my" or "the" is ignored. Your own lines are never changed, also when they name it. The writer is told the list too.
- **Uploads per day**: how many videos a day you publish on this channel, 0 to 6. Empty or 0 means the channel's usual number, which is 1 for both channels. It is used only for the posting-time plan.
- **Facts for the description**: for fact videos, the plain facts as they are said in the video (up to 1,500 characters).
- **Sources**: where the facts come from (up to 2,000 characters). They are put on one line after `Sources:`.
- **Credits for this video**: voice, music and licence lines for the end of the description (up to 2,000 characters). When empty, the description footer saved in Settings is used instead; the two are never both added.

**The card.** Each part has its own copy button: **Copy title** beside every title, **Copy description**, and **Copy tags**, which copies the tags as one line separated by commas.

- **Title choices**: each title once, best first, with **First pick** on the first. Each shows its length in characters (an emoji counts as one) and where it came from: your idea, the film's first line (the first spoken sentence of your script), the tool, or the words on screen. Titles that fit the channel's length come first; among those, your ideas, then the film's first line, then the tool's titles, then the words on screen. The film's first line and the words on screen are used for Kind of Lost only. The Creator form has no field for the words on screen (`on_screen_text` is sent through the API only), so on this page that source does not appear.
  - *Kind of Lost*: up to 50 characters, a question or a line that speaks to "you". A title that is the quote you typed under *On-screen quote or text*, or uses most of its words, gives the closing line away.
  - *Therla Bro*: up to 60 characters, in Title Case, with number words written as digits where the reading is certain.
  - On both channels a real question gets its question mark, and one emoji is added at the end when the title has none. For Kind of Lost only the title's own words choose it (☕ for a title that says "tea"), and every other title gets 💔; a word that is only in the script no longer counts, because one "midnight" in a film about something else put fireworks on every title. For Therla Bro the script is read too, so the emoji is the animal or thing the video is about. The emoji is left off when it would not fit.
  - A title that is too long for the channel, or that gives the closing line away, is shown only under **Moved down the list**, with the reason.
  - Only the look of a title is changed. What it says is not.
- **Description, ready to paste**: the text in the order the channel uploads it. First the lead: the quote you typed under *On-screen quote or text* for Kind of Lost, the opening of the written description for Therla Bro. Then the rest of the written description, your "who is this for" line, your facts, the `Sources:` line, three hashtags, and your credits. A sentence the lead or your facts already say is dropped, and a stray emoji at the very start is removed. Only the body is ever shortened, to keep the whole text within 4,900 characters.
  - On a Short the three hashtags start with `#shorts`. This is the channels' own habit and differs from the general package below, where `#shorts` is last. Your own hashtags come right after `#shorts`, so only two of them fit; a note names any that were left out. The places still empty are filled from the checked package's hashtags and then from the channel's standing ones (`#quotes` for a Kind of Lost quote only). A long video has no `#shorts`, also when you typed it yourself, and all three places are free.
  - **The turn of a story is kept back** (Kind of Lost stories with a script of six sentences or more). A sentence of the written description is left out when it names a person the film brings in after its first third: a family word such as "mother" or "uncle", or a name the sentence writes with a capital. It is also left out when it uses two or more words that only the last quarter of the script uses, or repeats a sentence of that last quarter. A hashtag that is such a person (`#mother`) goes too. Under the notes, **Left out of the description** lists every sentence that went, so you can put one back by hand. Your own lines are never touched: the quote, the "who is this for" line, your facts, sources and credits. This compares words and does not understand the story. It misses a turn told in other words ("the people who had been writing all along"), and it can leave out a harmless sentence. For anything it must not miss, name it under **Keep back (do not name)**. The writer is also told the rule.
  - Notes under the description say what was changed, for example a shortened body, a made-up hashtag that was left out, or that no exact quote was given.
- **Tags**: your own tags first, then the checked package's tags, then YouTube search suggestions about this video, then the channel's standing tags until there are 9 subject tags. Both channels take at most 11 subject tags. That limit counts subject tags only: on a Short your fixed tags `yt` and `shorts` come after them, so the line can hold 13. A long video gets neither (a `yt` you typed stays, last), and no suggestion that says "shorts". A tag the accuracy check removed from the checked package is not brought back by a search suggestion. A Kind of Lost story is not searched with "quotes", gets no suggestion that says "quotes" unless your own tags or angle say it (a quote tag written by the tool does not count), and is filled with one standing tag only ("emotional short story", and "emotional shorts" on a Short), so it can end below 9; a note then says how many were found. A suggestion is kept only when its words are covered by your video's text and at least two of them are its subject; suggestions that ask for another kind of thing (a song, a film, another language) are refused. The lookups use YouTube's search suggestions, which cost no API quota but need the network. The notes say how many tags came from suggestions and from the standing tags, and whether a lookup failed.
- **Posting-time plan**: one sentence first, then the planned time with the reason it was planned, whether you posted around that time before, and how many videos and what median views that two-hour window has. **What to do** and **How to tell if it worked** follow, and **Your past uploads by posting time** lists every two-hour window you have used, with its videos, median views and most viewed video.
  - It is a plan to test, not a forecast. It never says a time is better.
  - The **Upload timing** panel and its strict test are unchanged, and only that test can name a slot. If it has named one, the plan repeats that slot and adds nothing to it.
  - The planned times today are 22:00 for Kind of Lost and 19:00 for Therla Bro, India time, one upload a day each. With one planned time the plan says there is nothing to compare it with yet. A two-hour window you have used at least three times, with higher median views than the planned one, is pointed out as the next time to test, with a line saying that this proves nothing yet.
  - The history comes from the channel's public upload list (the newest 50 uploads, with the views they have today). Reading it costs up to 3 YouTube quota units, and the list is then kept for 30 minutes. When it cannot be read, the plan is made without history.
- **Notes at the bottom**: where the house rules come from, and any part that could not be made. The rest of the card is still shown.

#### Before you upload

On the **Before you publish** tab, the **Before you upload** panel lists the steps and YouTube Studio settings that a title, description and tags cannot cover. It is built from YouTube's own guidance for this package, and each item links to the YouTube page it rests on. Items are grouped as **Do before you upload**, **Check yourself**, **Already fine** and **Good to know**, and **Copy checklist** copies them for your upload notes.

For a Short the list covers, among other things: the first seconds of the video (first, because it matters most), the spoken language against the title language, the AI-use answer for this kind of video, made for kids, captions, the description you will paste (your channel footer included) and the fact that links typed into a Shorts description are not clickable, a related video, a note for a new or unconnected channel, your fixed tags, and what to read in YouTube Studio Analytics after 48 hours. The 48 hours is this tool's own rule of thumb; YouTube names no period. A long video gets a shorter list.

The separate manual pre-publish checklist below it is your own tick list; ticking it changes nothing on YouTube.

#### 💡 Example Input for a Quote Short:
```text
What are you making?     Short
Script                   The hardest part of healing is accepting that they were never sorry.
On-screen quote or text  The hardest part of healing is accepting that they were never sorry.
Background visuals       Rainy neon-lit street at night with steady camera pan
Voice-over               No voice-over
Length (seconds)         15
Who is it for?           Young adults navigating breakups and self-worth
```

If you want the Short itself made with AI video, use **AI Shorts** instead.

---

### 3. AI Shorts

Type a quote and get Google Flow (Veo 3.1) prompts for each 8-second part, plus the title, description, hashtags and tags for the Short. Nothing here uploads or publishes.

- **Your quote**: you type only the **Quote**, exactly as it should appear on screen. You can add an optional **Mood or scene wish**, pick the **Length** (1, 2 or 3 parts of 8 seconds each; 2 by default) and the **Package language**, and say which channel the Short is for under **This video is for**.
- **Flow prompts**: Gemini writes one prompt per 8-second part. Part 1 goes into Flow's Text to Video; each later part goes into Flow's Extend, so the parts chain into one Short. Each prompt has its own copy button, and there is a **Copy all prompts** button.
- **Generate it in Flow**: step-by-step Flow instructions with cautions to keep in mind. For Flow plan and output details, see the Flow guide on the AI Shorts page.
- **Text on screen**: which line shows during each part. The quote is kept exactly as you typed it; add the text in your editor, not in the Flow prompt. The first line must be on screen from the very first frame, large and high-contrast, with no typing animation or fade-in.
- **Mood and audio**: how Gemini read the quote (its meaning, emotion and tone, and how viewers search for quotes like it), the chosen scene and why it fits, then the pace, palette, audio and a negative prompt to copy.
- **How the scene is chosen**: Gemini first reads the quote's plain meaning, its one emotion and who would feel it, then names its tone, which sets the light (night or blue dusk for sad and lonely quotes, sunrise or golden hour for hopeful and healing ones, cold pre-dawn for discipline). It writes three real moments a camera could film and keeps the one a stranger would understand from a single frame, avoiding scenes used in your recent AI Shorts. Symbols that need explaining (clocks, wrapped objects, masks), figures of speech, crowds, stillness, and heights or ledges for sad quotes are refused or repaired before you see the prompt. These are creative suggestions, not a guarantee of the footage Flow will generate. Old saved plans remain unchanged.
- **SEO package**: a lean Shorts package (title options, description, hashtags and video tags) built from that reading of the quote. The exact quote leads the titles when it fits; each title ends with an emoji that fits the quote and #shorts. The description is the exact quote, one reflective line and the hashtags, in this order: #quotes (#tamilquotes for a Tamil or Tanglish Short), one that names the quote's theme, then #shorts last. The video tags are 3 to 5 phrases viewers search for quotes like this one, checked against YouTube's search suggestions (free; no YouTube Data API quota is used), then your fixed tags yt and shorts. A phrase the suggestions show nothing for is left out, unless fewer than three subject tags would remain: then the best of them are kept and labelled *not found*, and the rest are listed as left out. If the check refuses the description, the exact quote alone takes its place. The Opportunity Score remains unmeasured, because no YouTube research is made on this page.
- **The check on an AI Short**: the package gets the same **Accuracy and rules check** as a Creator package, and the same **Before you upload** checklist. An AI Short is GREEN only when both of these hold: it has at least three subject tags, two of them specific to this quote rather than broad ones like "deep quotes", and the model review read the final copy and found it accurate to the quote. The tag part is a house rule, not YouTube's. The check assesses accuracy and rules, not predicted views.
- **Gemini calls**: one request makes at most seven Gemini calls (each may be retried or sent once to the backup model). Up to three are for the plan (the quote's reading and scene, prompt writing and an optional repair). Up to four are for the package (the writer, one repair, one refinement and the model review, which also reads the tags and hashtags).
- **History**: each plan is saved with its package as a History run. History marks that run as **AI Shorts** and links back to the plan with **Open AI Short**. Plans stay on this device: cloud sync carries only the History run, never the plan.
- **Did it work?** The tool checks the prompts, not the footage. Watch each clip in Flow before you use it and regenerate a part that drifts, shows text or a face, or doesn't match the feeling. After you publish, link the Short to its run in History: its 24-hour, 7-day and 28-day snapshots then appear in History and among the linked-video snapshots on the Channel page, beside your other Shorts.
- **When Gemini is unavailable**: the draft comes from a built-in template and says so, with a **Retry with Gemini** button.

---

### 4. Ideas

Your private backlog of video ideas. Research each one with real YouTube data, check demand, and carry the strongest into a package.

- **Backlog**: search your ideas and filter them by status: `Idea`, `Scripted`, `Package generated`, `Published` or `Archived`.
- **Idea detail**: shows how far an idea has come (Idea ➔ Script ➔ Package ➔ Published) and lets you research it, check its demand and mark it as scripted. When you generate a package from an idea, **This video is for** asks which channel it is for; the research saved with the idea was gathered for the connected channel.
- **New idea form**: capture a new idea and its details.

---

### 5. Demand

See how much interest a topic shows before you film it. Every result is a dated snapshot of what YouTube showed that day, with no invented search volume.

- **Classifications**, from fixed rules over the sampled results:
  - `Strong observed interest`: at least 8 results from at least 4 channels, at least 3 of them recent, plus an outlier or enough engagement readings.
  - `Active topic`: at least 5 results from at least 3 channels, at least 2 of them recent, with view counts.
  - `Emerging signal`: 3 or more sampled results, with a recent upload or coverage from at least 2 channels.
  - `Insufficient evidence`: the sampled results were too sparse to classify interest in this topic.
- **Snapshot detail**: why the topic was classified that way, the public videos that were sampled, matching Watchlist outliers, whether your own published videos can add evidence, and the limits of what was measured. When you generate a package from a snapshot, **This video is for** asks which channel it is for.

---

### 6. Watchlist

Channels and videos you follow for ideas and benchmarks. Each refresh saves a dated snapshot of public numbers; nothing here touches your own channel.

- **Watching**: switch between the **Videos** and **Channels** tabs.
- **Watch something new**: add a channel or video to follow.
- **Possible outliers**: a video is compared with at least five comparable recent uploads from the same watched channel. The median, multiplier, sample, capture time, format and limitations are shown. With too few uploads the result is *insufficient evidence*, never a made-up score.

---

### 7. Audits

Check what actually went live against the package you generated, and how each video has performed since. Every audit is a dated record, and none claims to know why a video performed.

```
1. GENERATED  ──▶  2. SELECTED  ──▶  3. PUBLISHED  ──▶  4. OBSERVED
```

- **Generated**: what the tool suggested.
- **Selected**: what you chose.
- **Published**: the metadata that actually went live on YouTube.
- **Observed**: dated public numbers such as views, likes, comments and average viewed.

---

### 8. Video check

Paste the link of a published video or Short, or its 11-character video ID, under **YouTube link or video ID** and press **Check video**. It works for any public video, yours or not. The page reads public data only, changes nothing on YouTube and does not use your channel connection.

- **What it shows**: the video's and the channel's public facts, then findings, each with a link to the YouTube page it rests on. Findings are grouped as **First, the context**, **Problems (break a YouTube rule or limit)**, **Worth improving (YouTube's own guidance)**, **Good to know** and **Fine as it is**.
- **What it cannot know**: the panel **What public data cannot show** lists the figures only YouTube Studio has, such as how often a Short was shown in the feed, how many viewers stayed to watch, engaged views, average percentage viewed, the retention curve and traffic sources. YouTube names these viewer signals for the Shorts feed, so they are the place to look first. The page cannot say why a video got few views, and it never does.
- **Too early to judge**: a video published less than 48 hours ago is marked as too early to judge. The 48 hours is this tool's own rule of thumb, not YouTube's.
- **Cost**: a check that is not cached uses up to 4 YouTube quota units. A complete report is kept for fifteen minutes, and one that is partial or says the video was not found for five; checking the same video again in that time uses none. The report is not saved.
- **When it cannot run**: if the day's YouTube quota is used up, the page says so; the quota resets at midnight Pacific time. If you pressed too often, the app's own rate limit asks you to wait, which clears within a minute.

---

### 9. Experiments

Test one content decision at a time across your own published videos. Results use your verified YouTube analytics and never change your channel.

- **Set it up**: give the question a name and hypothesis, describe the two sides (**Control** and **Variant**), then choose how it is measured: the primary metric, the window and the number of videos needed per side.
- **Assign videos**: put each verified video on the Control or Variant side, or keep it as a reference only.
- **Directional evidence**: results are reported as directional observations, not causal claims.

---

### 10. Channel and History

- **Channel**: real, read-only numbers from your connected channel: this period against the last, recent and all uploads, your linked packages, what the tool has learned from them, and the leading comparable videos.
- **History**: the package library, a searchable archive of every saved package with copy buttons. From a package you can link its published YouTube video, see what that video has done since, request its retention curve with **Check retention curve**, and, for a long video, prepare or record a YouTube Studio Test & Compare. Runs made on the AI Shorts page are marked **AI Shorts** and link back to their plan. A saved package shows the same **Accuracy and rules check**, its "Channel history" line and its **Before you upload** checklist as when it was made. Packages saved before 0.14.0 are marked **Checked with the older format-only rules** and have no checklist or channel fields. The **Ready for** card of a channel package is never saved, so History does not show it.

---

### 11. Settings

- **YouTube channel**: connect your YouTube channel with **read-only** OAuth permissions. If it says **Reconnect needed**, Google stopped accepting the saved sign-in: select Connect to sign in again. If that happens every week, your Google Cloud OAuth app is in Testing mode; publish it (Google Auth Platform → Audience → Publish app) to stop the weekly expiry.
- **Description footer**: lines added to the end of every description you copy or export (music credit, subscribe line, links). They are not part of the quality check, and editing them updates every saved package.
- **AI & data providers**: whether Gemini and YouTube are configured, and today's YouTube quota use. **Run live check** runs live diagnostics only when you press it. The model that reviews the final copy is the writer's model unless `WIN_ENGINE_GEMINI_REVIEW_MODEL` in `.env` names another; a dearer model raises the cost of every package.
- **Cloud sync**: optional and off by default. When on, it mirrors History to your own MySQL database.
- **Local database**, **Snapshot collector**, **Appearance** (theme) and **About**.

API keys and other settings live in `.env`, not in the app or the database.

---

## 🔒 Safety & Truth Boundaries

> [!IMPORTANT]
> **Our Core Guarantees:**
> 1. **Zero Auto-Publishing**: This tool will **never** automatically upload, modify, or delete videos on your YouTube channel. All publishing is done manually by you in YouTube Studio.
> 2. **Read-Only YouTube OAuth**: Permissions are strictly limited to reading channel metadata and analytics.
> 3. **No Fake Numbers**: We never show invented search volumes or promise guaranteed virality. Numbers are either observed YouTube data or clearly labelled heuristics.
> 4. **A Verdict Is Not a Forecast**: GREEN, YELLOW and RED say whether the copy is accurate to your script, inside YouTube's rules and correctly formatted. Nothing in this tool predicts reach, views or clicks, and every score is a heuristic.
> 5. **Local-First, Not Offline**: Your database (`runtime/data/win_engine.db`) lives on your machine, but some data does leave it: your scripts and quotes are sent to Gemini to write packages and prompts, research queries go to YouTube, and optional cloud sync (off by default) mirrors History to your own MySQL database.

> [!NOTE]
> **YouTube quota**: `search.list` has its own bucket of 100 calls a day; the other reads this app makes cost 1 unit each from a bucket of 10,000 a day. Settings shows today's use, and research warns you once a bucket reaches 90%.

---

## ❓ Frequently Asked Questions (FAQ)

<details>
<summary><strong>Q: Why do my title scores say "Heuristic" instead of guaranteed CTR?</strong></summary>
No algorithm can guarantee human click-through rate. The title wording score is a heuristic: it counts how much of your topic the title names, whether it stands apart from the competitor titles found in research, and whether it is free of production notes and repeated punctuation. Length and hook words earn no points. It helps you compare the wording of options, but it is not a CTR prediction or a views estimate.
</details>

<details>
<summary><strong>Q: My package is GREEN. Will it get views?</strong></summary>
Nobody can tell that from the copy. GREEN means the copy is accurate to your script, inside YouTube's rules and correctly formatted. For the Shorts feed YouTube names what viewers do after the Short is shown, such as whether they choose to watch it and how much of it they watch. The <strong>Before you upload</strong> checklist and, after publishing, YouTube Studio Analytics are where to look.
</details>

<details>
<summary><strong>Q: Why is my package YELLOW with "Accuracy not verified"?</strong></summary>
The model review could not read the final copy, so its wording was not checked against your script. No rule is broken. Read the titles, description and thumbnail text against your script yourself, or generate again when Gemini is available.
</details>

<details>
<summary><strong>Q: Why is there no "Ready for" card on my package?</strong></summary>
The card is made only on the Creator page, and only for the two channels the tool holds a profile for (Kind of Lost and Therla Bro). It is never saved, so a package opened from History, or a reloaded page, does not have it. See <strong>Your channel package</strong> in the Creator section.
</details>

<details>
<summary><strong>Q: What happens if Gemini API quota runs out?</strong></summary>
The tool falls back to its built-in rule-based writer instead of failing. Creator labels such a result <strong>Local fallback</strong>, and AI Shorts says the draft came from the built-in template and offers <strong>Retry with Gemini</strong>. Review a fallback package carefully before you use it. Without Gemini the model review cannot run either, so such a package is YELLOW at best and says its wording was not verified.
</details>

<details>
<summary><strong>Q: How do I switch between Dark and Light mode?</strong></summary>
Use the sun/moon button in the top bar, or choose <strong>Light</strong>, <strong>Dark</strong> or <strong>System</strong> under <strong>Settings ➔ Appearance ➔ Theme</strong>.
</details>

<details>
<summary><strong>Q: How do I backup my data?</strong></summary>
Your ideas, packages and audits are stored locally in <code>runtime/data/win_engine.db</code>; you can copy this file while the app is stopped. The app also makes a verified backup in <code>runtime/data/backups/</code> once a day (keeping the newest seven) and before each database schema migration (keeping the newest ten). Settings such as API keys live in <code>.env</code>, not in the database, so back that file up separately.
</details>
