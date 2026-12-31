# Win-Engine frontend

The Win-Engine interface: React + TypeScript + Vite, served by FastAPI at the root.

| Route | Serves |
|---|---|
| `/` and each page (`/creator`, `/history`, `/settings`, …) | This app |
| `/next/*`, `/app`, `/dashboard_view` | A redirect to the same page |

The classic dashboard this app replaced is gone. Its old addresses, including
bookmarks such as `/#history`, open the same page here.

## Stack

React 18, TypeScript (strict), Vite 6, Tailwind CSS 4, Radix UI with vendored
shadcn/ui components, TanStack Query, React Router 7, React Hook Form + Zod,
Lucide, Sonner, and Vitest with React Testing Library.

React 18 rather than 19 is deliberate: every library above is stable on 18,
and the app gains nothing from 19's new features today.

## Commands

```bash
npm install
npm run dev        # http://localhost:5173/, proxies the API to 127.0.0.1:8000
npm run build      # builds into ../win_engine/api/static/app/
npm run test       # Vitest
npm run typecheck  # tsc --noEmit
npm run gen:api    # optional: write src/api/schema.d.ts from the running backend (not committed)
```

The dev server proxies `/analyze`, `/api`, `/health`, `/meta`, `/diagnostics`,
`/ready`, `/youtube`, and `/oauth` to the Docker backend, so the app is
same-origin in both development and production and the API client never needs a
base URL.

`index.html` has no inline script or event handler, so the server's Content
Security Policy can forbid inline scripts. The pre-paint theme switch is
`public/theme-init.js`, served at `/app-assets/theme-init.js` when built and at
`/theme-init.js` by the dev server.

Switching themes is one step (`transitionTheme` in `src/lib/theme.tsx`): a
250 ms View Transition cross-fade where the browser has one, otherwise a shared
250 ms colour transition on every element for the length of the switch, and an
instant change with reduced motion. Elements' own colour transitions are held
off meanwhile, so nothing animates on its own timing. The desktop sidebar folds
to an icon rail (the button in its header, or Ctrl/⌘ B), remembered in
`localStorage`.

## API types

`src/api/schema.d.ts` is not committed: the UI uses the hand-written types in `src/api/`. To inspect the
backend's OpenAPI types, run `npm run gen:api` with the backend up; the file is generated, never hand-edited.

It covers the request contract and the top-level response scalars. It does not
usefully describe the nested analysis structures: those are declared as bare
`dict` in the Pydantic models, so they generate as `Record<string, never>`,
which makes every real field access a type error. `src/api/types.ts` hand-writes
view models for the shapes the UI reads. Narrowing the Pydantic models would let
those be generated too.

## Conventions

**Provenance is part of the data.** The product never presents a guess as a
measurement, so values are paired with where they came from via `EvidenceChip`.
The tone carries meaning: `ok` is creator-supplied, `info` is a public
observation, `warn` is a heuristic or inference, `neutral` is unavailable, `bad`
is a failure. "Unavailable" is a real result and renders as one — never as a
zero, a blank, or an em dash.

**The verdict is an accuracy and rules check, never a quality score.** The
gate's verdict means one thing: the copy is accurate to the script, breaks no
YouTube rule and is formatted correctly. `lib/gate.ts` reads it for every page
and `AccuracyCheck` shows it in three rows (accuracy to your script, YouTube
rules and format, tags), with the titles the gate removed folded below. A run
saved before the gate read meaning (no `sections`, a `rules_version` that does
not start with `v3`) is labelled "Checked with the older format-only rules"
rather than shown as an accuracy pass. A note the gate marks `info` is printed
as a note, never as a warning. No sentence in the app may say or imply what a
package will do for views, or what YouTube's feed "rewards": the tool's own
records show none of its scores related to views, so the scores are called
wording heuristics and sit folded below the package.

**The fixed tags are the owner's.** `yt` and `shorts` are on every Short; the
tag lists draw them as fixed and they are never scored. Tags also show the
length YouTube counts against its 500-character limit (`lib/tags.ts`) and,
where the run recorded it, whether YouTube's search suggestions show viewers
typing each one.

**Analysis is slow and expensive.** One `/analyze` run currently takes one to
three minutes and spends real YouTube quota plus several Gemini calls, so the
mutation never retries and has no client-side timeout. `AnalysisProgress` shows
elapsed time and the expected range rather than a synthetic percentage, because
the backend emits no progress events.

**Pages are fluid.** Page content fills the main area inside its gutters
(2.5rem from `lg`, 3.5rem from `2xl`) and stops growing at `--container-page`,
120rem: 1536px at the desktop 80% scale, so 1280–1680px screens use their full
width and a 1920px screen keeps even margins. The top bar uses the same gutters
and cap, so its edges line up with the page. Grids are balanced per breakpoint
rather than stretched: a 3:2 split up to `2xl` and three columns from `2xl` on
the Dashboard and Channel, two-up Settings cards from `2xl`, and detail panels
that flow their sections down two columns from `2xl` (the `detail-flow`
utility; `detail-span` runs a block across both). Cards sit on one 1.25rem
spacing scale. Long text keeps an 80-character measure however wide its card
(`main p` in `styles/index.css`; a boxed paragraph keeps its box's width). The
Creator's setup puts the form beside a sticky "Your package" panel from `xl`;
narrower, it is one column with Generate in a bottom bar.

## Design system

The look is a "studio console": a dark sidebar in both themes, cool ink
neutrals, and a violet brand. Tokens live in `src/styles/index.css` as oklch CSS
variables with a `.dark` override, mapped into Tailwind through `@theme inline`.

- **Two brand colours on purpose.** `--primary` fills solid controls and keeps
  white text at WCAG AA in both themes; `--brand` is for brand-tinted text and
  icons and is lighter in dark mode, where the fill colour would fail AA as
  text. Use `text-brand`, not `text-primary`, for coloured text.
- **The gradient is decoration only** (logo, glows, the current step). It never
  carries meaning. Buttons that use it (`variant="gradient"`) draw from separate
  `--cta-*` stops that keep white text at AA.
- **Type:** Bricolage Grotesque for display (page titles, card titles, big
  numbers), Geist for UI text, Geist Mono for tabular figures. Fonts load
  without blocking the first paint, so the app renders at once, and offline, in
  system fonts.
- **Building blocks:** `PageHeader` (eyebrow, the page's only `<h1>`, actions),
  `Panel` (icon, title, description, a chip or actions), `StatCard`,
  `EvidenceChip`, `Delta`, `Meter`, and the shared empty, error and loading
  states. New pages should compose these rather than style cards by hand.
- **Research pages share one shape:** a `ListPanel` of `SelectableItem`s
  beside an inspector, with the open record in the URL through `useSelection`
  (`?idea=`, `?video=`, `?link=`), so any record can be linked to. `StepFlow`,
  `PublicVideoList`, `SavedRunNotice` and `ConfirmDialog` cover the rest.
- **Command palette:** Ctrl/⌘ K jumps to any page. It only navigates and
  switches the theme; it never calls the API.
- Grid items may shrink below their content width (a base rule in the
  stylesheet), so a long unbroken title truncates inside its card instead of
  widening the page on a phone.
- **Sizes are in rem, and desktop renders at 80%.** From 64rem (1024px) up,
  the root font size is 80%, which gives the density of an 80% browser zoom;
  phones and tablets keep the browser default. Everything scales together only
  because sizes are in rem, so write `text-[0.8125rem]` or a spacing-scale
  class such as `w-110` rather than px (shadows, blurs and hairlines excepted).
  Chart text takes rem strings too. Do not add custom font sizes such as
  `text-13` to the theme: tailwind-merge v2 reads an unknown `text-*` class as
  a colour and drops it when `cn()` merges it with a real colour class.

## Testing

Vitest covers the package-derivation rules, the formatting helpers, the
checklist, every page, and an App mount smoke test that also exercises the
command palette. The audit and experiment fixtures in `src/test/fixtures/` were
produced by running the real `build_published_audit` and `compare_experiment`
offline, so the pages are tested against the backend's actual output.
`src/test/fixtures/live1/` holds six real `/analyze` responses (the live run of
24 December 2026, with only their long lists cut); `CreatorLiveRuns.test.tsx`
renders every Creator results tab against each and fails on a missing value
shown as text, an empty label, a raw code or a stock sentence.

`npm run e2e` runs Playwright against the Docker backend at `127.0.0.1:8000`, so
start the stack first with `docker compose up -d`. It checks every migrated page
for console errors and horizontal overflow at desktop, tablet and phone widths.
A connected channel is mocked, and every call that could spend quota or change
saved data is intercepted.

## Charts

Most dashboard data is not a chart. Single headline numbers are `StatCard`
tiles, and a category with one member renders as a sentence rather than a
one-bar bar chart — claiming a comparison the data cannot support is the same
failure as inventing a number.

Where a chart is right, it is single-series, so colour carries no identity and
no legend is needed. The data hue is `--chart-1`, the brand violet, at 5.4:1
(light) and 6.6:1 (dark) against the card surface. Red is reserved for failures
and destructive actions; the only place it marks data is a decline in a
period-over-period comparison, which also carries a minus sign and a down
arrow. The title-quality chart ships a "View as table" disclosure, and the
Channel uploads chart sits beside the full uploads table, so no value depends
on colour alone.

## Status

Migrated: the application shell and design system, the **Creator** (a setup
screen that asks first whether it is a Short or a long video, then a results
screen with Package, Compare options, Research and insights, and Before you
publish tabs; `?tab=` keeps the tab, and old `?stage=` links open the tab that
now holds that stage; the Package tab opens with the channel package card when
the run made one), the **Dashboard**, **History** (list, search, tri-state bulk
selection, delete with confirmation, video linking, and a package detail panel
that opens from a shareable `?run=` link), **Channel** (28-day analytics against
the previous period, an uploads chart and table, learning, and linked packages),
**Settings** (channel connection, cloud sync, providers with an on-demand
live check, database, snapshot collector, appearance, and about), and the
research lab:

- **Ideas**: the backlog with status filters and paging, a new-idea form, each
  idea's lifecycle, angles and production plan, its dated research and demand
  check, and research, demand, generate and status actions.
- **Demand**: topic research saved as dated snapshots, the classification with
  its reasons, each observed signal with its provenance, the sampled public
  videos the legacy page stored but never showed, and package generation that
  links to the saved History run.
- **Audits**: every package linked to a published video, with a field-by-field
  check of what went live against what was generated, performance by
  completed window, findings, the saved pre-publish checks and audit history.
- **Video check**: one published video, read from its public data alone (a
  few YouTube Data API quota units, never on load and never retried): its
  facts, findings by severity with their source, and what public data cannot
  show, with where to read each of those in YouTube Studio.
- **Experiments**: planned and observational comparisons, assigning verified
  videos to each side, every status change the backend allows, and the saved
  comparison with its metrics and limits.
- **Watchlist**: public channels and videos with their dated snapshots, the
  local outlier check, a channel's watched uploads, and archiving.

### Known gaps and deliberate deviations

- **OAuth returns to the page that started it.** Settings and Channel link to
  `/youtube/channel/connect?return_to=/settings` (or `/channel`). The
  backend keeps that choice in a short-lived HttpOnly cookie, checked against an
  allow-list, and the callback redirects there with `?youtube=connected|error`.
  The page announces the result once and removes the parameters. A connect
  started without `return_to` lands on `/`. Unlike the legacy app, the
  React page does not POST a second refresh after connecting, because the
  server already syncs during the connection; instead the Channel page
  refreshes a sync older than two minutes once per app session, guarded per
  QueryClient so navigating can never re-POST.
- **Every page that writes a package asks which channel it is for.** The "This
  video is for" control (`TargetChannelPicker`) is on the Creator form, each
  idea's and demand snapshot's generate action, and the AI Shorts form. It
  sends `target_channel` ("" for the connected channel, else the other
  channel's name), blocks "Another channel" until it has a name, and remembers
  the choice across those pages. Each result then says whose history was
  applied, in the run's own words (`generation_trace.channel_history`).
- **The channel package is shown as the server sent it, and only on the
  Creator.** `/analyze` answers with `channel_package` for a channel the
  backend holds a profile for, and `{}` otherwise; the type is `ChannelPackage`
  in `src/api/types.ts`, with `ChannelTimingIdeas`, `ChannelTimingSlot` and
  `ChannelTimingWindow` for its posting-time plan. `ChannelPackageCard`
  (`components/creator/ChannelPackageCard.tsx`) draws it as the panel "Ready
  for" plus the profile's name at the top of the Package tab in `pages/Creator.tsx`, above
  the general package: the title choices, the description as it is pasted, the
  tags on one line with the length YouTube counts, the posting-time plan, and
  the server's notes. `hasChannelPackage` decides whether there is a card: one
  is drawn whenever there is something to show (a title, a description, tags
  or a plan), and a missing or empty object draws nothing. Each title is listed
  once; a title the server moved down is shown only under "Moved down the
  list", with its reason. The notes for titles, tags and the description are
  printed under their own part. Under the description's notes, a closed
  disclosure "Left out of the description (n)" (`channel-description-left-out`)
  lists `description_left_out`: the sentences of the written description the
  server took out because they tell the ending or name something kept back, so
  the creator can read what went and put one back by hand; nothing is drawn
  for an empty or missing list. Every title, the description and the tags have
  a copy button. Title lengths are counted with `Array.from`, so an emoji is
  one character, as the backend counts it. The card takes the run's
  `generation_quality` and shows `FailedGateChip` for a RED package. It
  rebuilds, ranks and judges nothing, and no sentence on it says a title or a
  posting time is better: the plan's wording is the server's. The backend never
  stores the object, so History and the saved-run pages have no card and no
  code for one. Tests: `components/creator/ChannelPackageCard.test.tsx`, and
  "Creator results: the package shaped for the channel" in
  `pages/Creator.test.tsx`.
- **The channel package fields are a second optional card on the Creator
  form.** `CHANNEL_PACKAGE_FIELDS` in `components/creator/SetupScreen.tsx`
  lists the eight fields: `title_ideas`, `tag_ideas`, `description_line`,
  `keep_back`, `uploads_per_day`, `description_facts`, `sources` and
  `credits`. They are
  drawn in their own `OptionalCard`, "For your channel package (optional)",
  below "More details (optional)"; it is closed at first, counts its own
  filled fields and opens itself when a field inside has an error. The limits
  in `schemas/creator.ts` are the backend's: 600 characters for the title and
  tag ideas, 300 for the line, 300 for `keep_back`, 1,500 for the facts, 2,000
  each for sources and credits. `keep_back` ("Keep back (do not name)") is one
  line of people or things, separated by commas, that the titles, description,
  tags and hashtags must not name; the app cannot know a story's twist unless
  it is told. `uploads_per_day` is typed as text, accepts one digit from 0 to 6
  and is sent as a number. Like the other optional fields, each is sent only
  when filled. The form does not ask which channels have a profile: the fields
  are always offered and the backend ignores them for a channel without one.
  Tests in `pages/Creator.test.tsx`: the filled fields are sent and only
  those, a number the backend would reject is refused, the keep-back field is
  sent and stops at 300 characters, and the last run's values are shown again
  when editing.
- **Upload timing shows a slot only when the server's test passed on a current
  answer.** The one way to a slot is `pattern_status === "passed"` together
  with `stale === false` (`lib/uploadTiming.ts`); `basis`, `personalized` and a
  day and time sitting in the payload earn nothing. Every other status says why
  and shows no slot: no slot separates, not confirmed at two looks, posting
  times and the upload schedule changed together
  (`slot_confounded_with_period`), early view counts that depend on the upload
  hour, not enough history, coverage unknown, or the
  video is for another channel; a status this build does not know gets "No
  posting time is recommended". A saved answer marked `stale: true`, one that
  names a slot with no `stale: false` beside it, and the fixed "general
  starting window" of older runs all read "Computed with the older method" and
  show no slot, with the server's rewritten paragraph when it sent one
  (`stale_saved_result`) and never the old paragraph that named the slot. The
  server's `explanation` already contains YouTube's statement, its source and
  the audience-activity sentence, so those are taken out of it and each is
  shown once, the statement with its source link.
- **The verdict is never shown as accurate unless accuracy was verified.** A
  GREEN whose `sections.accuracy.status` is not "verified" reads "Rules passed ·
  accuracy not verified". Why it was not verified comes from
  `sections.accuracy.not_verified_reason`, a code that `lib/gate.ts` puts into
  plain words; a code it does not know is named neutrally.
- **Tags: searched, not found, not checked.** The gate sends `searched`,
  `not_found` (asked, nothing close), `not_asked` (the lookup could not be
  made) and `unknown` (no search record) in `sections.tags`; `not_searched`
  repeats `not_found` and is not added again. The verdict row reads "N
  searched on YouTube · N not found · N not checked", where "not checked" is
  `not_asked` + `unknown`. Tags that were only not asked about do not warn. A
  gate from before the two were sent apart counted both under `not_searched`:
  the row then tells them apart from the package's own tag rows
  (`keyword_research.selected_keywords[].demand_state`) when those add up to
  the gate's count, and otherwise names the two together.
- **Video check tells a spent quota from a rate limit.** Only the exact code
  `quota_exhausted` is the day's YouTube quota (no retry is offered; the reset
  time is shown from `details.resets_at` when the server sends it). Any other
  429 is the app's own request limit, and says "Try again in N seconds" when
  the server sends `details.retry_after_seconds`.
- **Video check findings are grouped by the server's `group`** ("context" or
  "check"). The list of context IDs in `lib/videoCheckFormat.ts` is read only
  for a report without `group`.
- **The accuracy panel reads `generation_trace` when a run has one**: "Model
  review: read N lines that ship, refused M of the written ones"
  (`fidelity_review.shipped_items` and `rejected`; the older "read N lines,
  refused M" from `items` / `rejected` on a trace without the shipped counts),
  "Reviewed by <model>" in small print, and a note when the titles shown were
  taken from the script because the written ones were refused
  (`final_title_fallback`, whose `passed` flag says whether those titles were
  accepted; a trace without the flag is read from the gate's accepted list).
  Under the description, a quiet line says when it is the creator's own words
  because the written one was refused (`description_fallback`).
- **"Accepted, evidence not quoted" is not verified.** When the gate's reason
  is `supported_without_evidence` the accuracy row says "The review agreed but
  did not quote your script for N lines, so they count as not verified", and
  nothing on the panel says the review did not read the wording, because it
  did. Rows of `sections.accuracy.rejected` marked `replaced` are folded under
  "Refused earlier and replaced": they are not in the package and fail nothing.
- **Tags and hashtags the model review dropped are listed in the Tags row**,
  from the gate's `irrelevant_tag` / `irrelevant_hashtag` notes: "Removed as
  off-topic: <tag> — <the model's reason>", folded when there are more than
  three, and not repeated in the list of warnings.
- **A thumbnail line is shown as a suggestion only when the server suggested
  one** (`thumbnailLineView` in `lib/packages.ts`). `thumbnail_source` is
  "creator_direction", "writer" (written for this title), "title" or "none".
  With "none" the text is empty: the page says "No thumbnail line suggested:
  write your own" with the server's `thumbnail_note`, and the mock shows a
  small plain label in place of the lettering. An older run's "fallback"
  source or "WATCH THIS" placeholder is treated the same way.
- **Channel learning examples carry the server's labels and claim nothing.**
  Recent videos are listed under `examples_label`; the top of the compared
  list (`top_videos`, or an older sync's `best_videos`) under
  `top_videos_label`, as plain facts. No heading or note of this app calls a
  list leading, winning or a formula; a pattern, when one is found, is about a
  stated attribute and is told in the server's own `recommendation`.
- **`on_screen_text` and `audience_type`** are accepted by the API but were
  never wired into the legacy Creator form, so they are left out here too.
- **Fallback vocabulary is standardised.** The legacy mixed "Not available",
  "--" and "Unknown" for absent values; this app says "Unavailable"
  everywhere. Deliberate, and a visible difference from the legacy dashboard.
- **`GET /api/history/runs` now returns `content_angle` and `intent`**, which
  the legacy row renderer and search always read but never received. Rows show
  the angle, search matches it, and records saved without one say "General".
- **Timestamps are pinned to IST** (`historyDate`), matching the backend's
  `WIN_ENGINE_CREATOR_TIMEZONE` default. Use it for every stored timestamp;
  there is deliberately no viewer-locale date helper.
- **Demand's language and region are choices, not free text.** The lists hold
  every value the research engine acts on, including Tamil Nadu, Sri Lanka and
  the Gulf; anything else the legacy fields accepted was saved and then
  ignored. Snapshots researched from an idea keep the Ideas form's spellings
  (`in`, `global`, `unknown`), which display as the options they mean.
- **Watch time says what it measures.** The Dashboard card shows the 28-day
  channel total when a YouTube Analytics sync provides one, and otherwise the
  total across linked videos at their latest snapshots, labelled "Linked
  videos". The backend used to add up every snapshot of each video (24-hour,
  7-day, 28-day and current), counting the same watch time once per snapshot.
- **Ideas use the regions research acts on.** The legacy form offered Global,
  `in` and US; this one saves `india` (which the research planner recognises;
  `in` it did not) and adds Tamil Nadu, Sri Lanka, the Gulf, the UK and Hindi.
  Older `in` records display as India. Restoring an archived idea returns it to
  "package generated" when it has a package, instead of back to "idea".
- **Audits read the backend's field states.** The legacy page tested for
  `"match"`, which the audit never returns (it says `exact_match`), so it
  reported differences on every audit. The audit list also loads about ten
  times faster: it checked each video's package selection on a new database
  connection, and now reads them in one query.
- **Experiments offer every allowed status change**, not only the next one:
  pause, resume, inconclusive and cancel too. Completing, marking inconclusive
  and cancelling ask first, because the backend never reopens them.
- **The watchlist takes channel IDs, not handles.** The backend looks channels
  up by ID only, so an `@handle` is refused in the form rather than after
  spending a quota call, and a `youtube.com/channel/UC…` link is accepted.
  Video search waits for a pause in typing instead of querying on every key.
  Channels show initials: their avatars are served from a host the Content
  Security Policy doesn't allow.
