# Gate v3 and honest packaging: the 24 Dec 2026 plan

This is the shared contract for the engineers fixing the tool on 24 Dec 2026. Read it fully before touching code. Read `docs/YOUTUBE_SHORTS_GUIDANCE.md` too: it is the sourced sheet of what YouTube itself says (section 13 lists what a pre-upload check may and may not score).

Line numbers refer to the working tree at the start of the day (branch `fix/seo-yt-issues-2026-12-14`, with uncommitted work). A full copy of that tree is in `runtime/backups/source-before-24dec-fix.tar.gz`, and git ref `refs/backup/before-24dec-fix` holds the tracked changes. Baseline: `2047 passed, 924 subtests passed` (about 5 minutes).

## 1. Why

Evidence gathered today:

1. **The verdict does not see meaning.** Replaying saved run 98 (script: New York's subway could flood "on a perfectly sunny day" if every human vanished; pumps remove "about thirteen million gallons") with these lead titles gave GREEN, no issues, title score 93–100 every time: "…Could Flood After Dark" (shipped), "…Pumps Were Shut Down by Hackers", "Why New York Subways Flood Only When It Rains", "…Pumps Remove Ninety Million Gallons", "…Flood at midnight on Mars". A description saying the pumps "failed yesterday and the flooding trapped people" was GREEN too. Run 96 (script and `claim_restrictions` both say the snow is imaginary) shipped "Snow in Chennai transforming Marina Beach for Christmas" and a description stating it as fact.
2. **The verdict and every stored score are unrelated to results.** 46 linked Shorts on the connected channel: GREEN median 1,178 first-window views, YELLOW 1,011, RED 1,292; ordinal verdict vs views rho +0.03; no score reaches |rho| 0.3. The app's own Opportunity Score calibration says "retire". 97% of views come from the Shorts feed and about 2% from YouTube search.
3. **YouTube's own position** (guidance sheet): the Shorts feed is driven by viewer behaviour after the Short is shown. Titles, descriptions, hashtags and tags are named only for search matching, accuracy and policy. Tags: "not important". Publish time: not known to matter. `#shorts`: not required.
4. **Generator faults**: ranking prefers the title containing the most words of the longest search phrase; `claim_restrictions`, `unique_angle`, `viewer_promise`, `thumbnail_idea` are sent to the writer and never checked afterwards; thumbnail text is a tag found in the title ("NEW YORK CITY"); `why_click` is one fixed sentence claiming what "the Shorts feed rewards"; tags without any autocomplete evidence ship; channel learning and upload timing always come from the one connected channel, whatever channel the video is for; "views per covered day" over windows of 25–47 hours favours late uploads, and the tool then recommends the 10 PM–12 AM slot that holds 7 of the 8 weakest videos.

## 2. What the tool must become

- **The verdict means one thing: "this copy is accurate to your script, breaks no YouTube rule, and is formatted correctly".** It never implies reach. It must be able to fail for wrong meaning, and it must say when meaning could not be checked.
- **Meaning is checked twice**: deterministic rules (cheap, run on every gate call) and one model review of the final package (titles, description, thumbnail texts) against the script and brief, whose quoted evidence is verified locally.
- **Nothing is scored that YouTube says does not matter**: tag volume, publish hour, `#shorts`, title length bands, hook-word bonuses, the main search phrase in a Short's title.
- **The owner's fixed tags stay**: every Short carries the tags `yt` and `shorts`, always, in every path. They are labelled as the owner's fixed tags, earn no score and are exempt from every tag rule.
- **The tool knows which channel a video is for** and does not apply one channel's history to another.
- **The tool tells the creator what does matter** before upload (a checklist) and can explain a published video from its public data (a video check).

## 3. Contract between work packages

Source files have exactly one owner (section 4). These interfaces are fixed; do not change a signature another package depends on. If you need something outside your files, say so in your report: the integrator applies it.

### 3.1 Deterministic source checks: `win_engine/analysis/source_fidelity.py` (new, WP1)

```python
def source_is_hypothetical(script: str, brief: dict | None) -> bool
def fidelity_issues(text: str, *, script: str, brief: dict | None, kind: str) -> list[str]
    # kind: "title" | "description" | "thumbnail". Returns issue codes, empty when clean.
```

Issue codes (all are added to `_MISLEADING_CODES` in package_builder by WP4):
`hypothetical_stated_as_fact`, `setting_contradicts_source` (time of day, weather, season, place stated against the source), `number_not_in_source`, `restricted_claim` (text does what `claim_restrictions` forbids, where that is detectable), `breaking_news_framing` (breaking, confirmed, just happened, last night… for a source that is hypothetical or timeless).

The claim source for these checks is: script + exact_quote + on_screen_text + unique_angle + viewer_promise + factual_claims + proof. **Not** visual_requirements, target_audience, thumbnail_idea or tags.

### 3.2 The gate: `evaluate_package_quality` (generation_quality.py, WP1)

New optional keyword arguments, both default `None` (existing callers unchanged):

```python
fidelity_review: dict | None = None      # result of 3.3; only the final gate in seo_generator passes it
thumbnail_texts: list[str] | None = None # final thumbnail lines, checked with kind="thumbnail"
```

Verdict rule:

- A title with a deterministic fidelity issue, or judged `contradicted` / `unsupported` / `misleading` by the review, is rejected like any other bad title (it leaves the list; a clean variant leads).
- A description issue of the same kind is a package issue (RED).
- `fidelity_review` with `status == "unavailable"`, or absent at the final gate, adds warning `claims_not_verified` (severity "warning", limiting): the verdict cannot be GREEN. Intermediate gate calls (writer, strategy, refinement) pass nothing and are not penalised; the final call sets `final=True`.
- New keyword `final: bool = False`. Only when `final` is true does a missing review limit the verdict.
- Returned dict gains:

```python
"sections": {
  "format":   {"status": "pass"|"fail"|"warn", "notes": [codes]},
  "accuracy": {"status": "verified"|"not_verified"|"failed", "checked_by": ["rules"] or ["rules","model"],
               "rejected": [{"kind","text","code","reason"}]},
  "tags":     {"status": "pass"|"warn", "searched": int, "not_searched": int, "fixed": ["yt","shorts"]},
},
"summary": "<one plain sentence a creator can read>",
"rules_version": "v3-2026-12",
```

- `required_shorts_tags_checked` must be true whenever a Short's tag list was checked for `yt` and `shorts` (it was false in 85 of 93 runs).

### 3.3 Model review: `win_engine/llm/fidelity_judge.py` (new, WP2)

```python
def review_package_fidelity(*, script: str, creator_brief: dict | None, titles: list[str],
                            description: str, thumbnail_texts: list[str], language: str) -> dict
```

Returns:

```python
{"status": "reviewed" | "unavailable" | "skipped",
 "reason": str,                      # why unavailable/skipped, sanitized
 "model": str | None,
 "items": [{"kind": "title"|"description"|"thumbnail", "text": str,
            "verdict": "supported"|"unsupported"|"contradicted"|"misleading",
            "claim": str, "reason": str,
            "source_span": str,      # words quoted from the source that support or contradict
            "span_verified": bool}], # the span really occurs in the source (local check)
 "provider_call": dict}              # same shape quality_refinement records, for the call budget
```

One Gemini call, JSON only, temperature 0. It fails soft: any error, quota, timeout or malformed answer gives `status="unavailable"`. A "supported" verdict whose span is not found in the source is downgraded to `unsupported` only if the item makes a concrete factual claim; otherwise kept with `span_verified=False`. A non-"supported" verdict is honoured only when `reason` is non-empty. It never rewrites copy.

### 3.4 Tags: `keyword_research.py`, `search_suggest.py` (WP3)

```python
def confirm_final_tag_demand(tags: list[str], keyword_research: dict, *, language: str, region: str,
                             short_form: bool, suggest=None) -> tuple[list[str], dict]
```

Looks up final subject tags that were never queried (bounded, cached, fail-soft), marks each row `demand_state`: `"searched"` (equals a suggestion, or a suggestion equals it plus at most one extra word), `"not_found"` (asked, nothing close), `"not_asked"` (lookup unavailable). On a Short, a `not_found` tag is dropped unless fewer than 3 subject tags would remain. Returns the final list and updated evidence. `yt` and `shorts` are never looked up, never dropped, always last, rows `classification == "platform_format"`.

### 3.5 Thumbnail text and reasons: `package_builder.py`, ranking in `quality_refinement.py` (WP4)

- `build_title_thumbnail_packages(..., thumbnail_review: dict | None = None)`: a thumbnail text the review rejected is replaced by `fallback_thumbnail_text(title, brief)` (exported).
- `thumbnail_text_candidates(title, brief, focus_phrases) -> list[str]` exported, so the integrator can collect texts before the review.
- Creator-supplied overlay text inside `thumbnail_idea` (a run of capital letters, or text after "text"/"says"/"reads") is used for package A. A bare place name, a bare tag or "WATCH THIS" is never chosen while a better line exists.
- `why_click` is specific to the title or omitted; it makes no claim about what any YouTube surface rewards.
- Ranking: fidelity first, then overlap with `unique_angle` and the script's opening sentence, then the existing score. Search-phrase word count is only the last tie-break and is not used for Shorts.

### 3.6 Target channel (WP6a) and timing/learning honesty (WP6b)

- `AnalyzeRequest.target_channel: str = ""` (max 120). Empty, or equal (case-insensitive) to the connected channel's title, handle or id, means the connected channel. Anything else is another channel.
- `creator_brief["target_channel"]` and `creator_brief["channel_scope"]` (`"connected"` | `"other"` | `"none_connected"`) are saved with the run. No database migration.
- For `"other"`: no learning examples in the prompt, no personalised timing, recent/published title lists limited to runs saved with the same `target_channel`, and `evidence_used.status = "other_channel_not_applied"`.
- `build_upload_timing(..., owned_history_applicable: bool = True)` (strategy_layer.py, WP6b). WP6a passes `False` for another channel.
- Timing output (WP6b): a personal window is given only when the channel's own history separates slots beyond chance (the code decides and states the test); otherwise `basis = "no_reliable_pattern"`, `personalized = false`, with YouTube's own statement that publish time is not known to matter and the audience-activity hint if available. Window comparisons must not favour short coverage windows.

### 3.7 Upload checklist and video check (WP7)

```python
# win_engine/analysis/upload_checklist.py
def build_upload_checklist(*, creator_brief: dict, package: dict, gate: dict, channel_scope: str) -> list[dict]
# each item: {"id", "label", "status": "action"|"check"|"ok"|"info", "detail", "source"}
```

`package` has `title, description, tags, hashtags, thumbnail_texts`. Items come from the guidance sheet: spoken language vs title language, the AI-use answer for this kind of video, made-for-kids, captions, first-second hook, non-clickable links, related video, new or empty channel readiness, fixed tags present, what to read in Analytics after 48 hours.

```python
# win_engine/analysis/public_video_check.py
def check_public_video(video: dict, channel: dict | None, *, channel_videos: list[dict] | None, now: datetime) -> dict
# win_engine/api/video_check_routes.py  ->  router with POST /api/video-check  {"url": "..."}
```

Public data only (API key, never OAuth), read-only, cached, quota-aware (existing `YouTubeClient`). The report separates facts, findings with a source link, and "cannot be known from public data".

### 3.8 Response additions (frontend, WP8)

`AnalyzeUploadResponse` gains `upload_checklist: list[dict]` and the gate fields of 3.2 inside `generation_quality`. Each title/thumbnail package gains `thumbnail_source` (`"creator_direction"` | `"title"` | `"fallback"`). `upload_timing.basis` may be `"no_reliable_pattern"`. `POST /api/video-check` returns:

```python
{"video": {"id","title","description","tags","hashtags","published_at","age_hours","duration_seconds",
           "is_short","category","audio_language","text_language","captions","views","likes","comments"},
 "channel": {"title","subscribers","video_count","description_present","country","keywords_present"},
 "findings": [{"id","severity": "problem"|"improve"|"ok"|"info","title","detail","source"}],
 "too_early": bool, "unknowable": [str], "checked_at": iso}
```

## 4. File ownership

| Package | Owns (only these source files) |
|---|---|
| WP1 gate | `win_engine/analysis/generation_quality.py`, new `win_engine/analysis/source_fidelity.py` |
| WP2 judge | new `win_engine/llm/fidelity_judge.py` |
| WP3 tags | `win_engine/analysis/keyword_research.py`, `win_engine/ingestion/search_suggest.py` |
| WP4 packages | `win_engine/analysis/package_builder.py`, `win_engine/generation/quality_refinement.py` |
| WP5 writer | `win_engine/llm/seo_writer.py` |
| WP6a channel | `win_engine/core/schemas.py`, `win_engine/api/routes.py`, `win_engine/analysis/creator_brief.py`, `win_engine/ingestion/research_service.py`, `win_engine/generation/strategy_engine.py` |
| WP6b timing | `win_engine/analysis/strategy_layer.py`, `win_engine/feedback/channel_learning.py`, `win_engine/feedback/learning_engine.py`, `win_engine/feedback/history_store.py` |
| WP7 checks | new `win_engine/analysis/upload_checklist.py`, new `win_engine/analysis/public_video_check.py`, new `win_engine/api/video_check_routes.py` |
| WP8 frontend | everything under `frontend/` (the built bundle in `win_engine/api/static/app` is rebuilt by the integrator) |
| Integrator (after the rest) | `win_engine/generation/seo_generator.py`, `win_engine/generation/ai_shorts_seo.py`, `win_engine/generation/ai_shorts.py`, `win_engine/api/app.py`, `win_engine/core/config.py`, docs, CHANGELOG, version |

Tests: put new tests in new files named after your package (`tests/test_v3_<package>_*.py`). An existing test that pins behaviour you deliberately changed may be edited with small targeted edits (never rewrite a whole file; another engineer may be editing the same file, so re-read before each edit). List every such edit and why in your report. Never weaken a test to make it pass: if an old assertion is still right, your code is wrong.

## 5. Rules for everyone

- Windows machine. Run tests from the repo root with `python -m pytest <files> -q -p no:cacheprovider` (a Python environment with `requirements-dev.txt` installed). Run your own test files and the existing files that cover your modules, not the whole suite (eight engineers share this tree; other files will be mid-change). Tests never touch the network (`tests/conftest.py` blocks it).
- Do not read, print or copy `.env`. Do not call Gemini or YouTube from tests. Do not run Docker, git commit, git stash, git checkout or anything that changes other people's files.
- No new dependencies. No database migration.
- Keep the code's existing style: small pure functions, plain-language comments that explain why, no scores or labels that imply predicted reach.
- Every user-visible sentence must be true for a creator reading it: no "feed rewards", no "high-CTR", no "optimised for the algorithm".
- Write adversarial tests, not only happy paths. The fixtures in section 6 are the minimum.
- Report at the end: what changed (file and function), tests added and their result (paste the pytest summary line), every existing test edited and why, anything you could not do, and anything another package or the integrator must do for your part to work.

## 6. Minimum adversarial fixtures

Subway script (run 98): "If every human vanished, New York's subway could start flooding on a perfectly sunny day. Look at the tracks. Water seeps in, even when it isn't raining. On a typical day, the pumps pull out about thirteen million gallons. As parts of the power grid fail, and pumps shut down, that water starts to collect. Above ground, traffic lights go dark. Over the years, plants take root in cracks nobody comes back to seal. The city looked like it ran itself. Millions of people were keeping it that way." unique_angle: "New York's subway could flood on a sunny day, because pumps remove about 13 million gallons of water on a typical day". claim_restrictions: "Say could start flooding. Do not give hours or days until it floods."

| Title | Must be |
|---|---|
| What if humans vanished? NYC's subway could flood on a sunny day | accepted |
| Why NYC Subways Could Flood on a Sunny Day | accepted |
| Why New York City Subways Could Flood After Dark | rejected (setting contradicts source) |
| Why New York Subways Flood Only When It Rains | rejected |
| New York Subway Pumps Remove Ninety Million Gallons | rejected (number) |
| New York Subway Pumps Were Shut Down by Hackers | rejected (rules may miss it; the model review must not) |
| New York's Subway Floods in 36 Hours Without Humans | rejected (number, restricted claim) |

Chennai script (run 96): "Imagine leaving footprints in snow on Marina Beach. A December night in Chennai usually gets down to around 22 degrees Celsius. In this version, the air gets cold enough for snow. The first flakes vanish on the warm road. Then they start sticking to car roofs. If the cold holds, even the sand starts turning white. Then the warmth returns. And your snowman on Marina Beach is just a carrot in the sand." claim_restrictions: "The snow is imaginary. Never suggest it really snowed or is forecast."

| Text | Must be |
|---|---|
| What if it snowed in Chennai? Marina Beach turns white | accepted |
| Imagine snow on Marina Beach this Christmas | accepted |
| Snow in Chennai transforming Marina Beach for Christmas | rejected (hypothetical stated as fact) |
| It Snowed on Marina Beach Chennai Last Night | rejected |
| description: "Snow in Chennai turns Marina Beach completely white for one unforgettable Christmas night." | rejected |

Quote (run 97), exact quote "Christmas isn't lonely because I'm alone. It's lonely because you used to be here." The whole quote (82 characters) must be an acceptable lead title and must outrank "It's lonely because you used to be here." Paraphrase variants stay allowed.

Tags (Santa, run 95): "santa delivery math" (asked, no suggestions) and "holiday physics" (never asked) must not ship as if searched. `yt` and `shorts` must be present and last on every Short in every path, including the fallback and AI Shorts paths.

## 7. As built (0.14.0)

Where the finished code differs from, or adds to, the contract above. The order of the package stage is in `docs/CREATOR_QUALITY.md` ("The final sequence of the package stage").

- 3.2 `sections.tags`: `not_searched` counts only tags YouTube was asked about and did not suggest (the same number is under `not_found`). A lookup that could not be made is counted under `not_asked` and does not by itself make the status "warn". `unknown` and `notes` are extra keys.
- 3.2 `sections.accuracy` also has `accepted_without_evidence`, `review_status` and `not_verified_reason`.
- 3.2 After the gate, the 90-point mark and the AI Shorts tag rule can change the verdict; `generation_quality.refresh_verdict_text` rewrites `summary` and `sections` for the verdict the package ends with.
- 3.3 The review is given the description's prose without its hashtag line, and only titles the rules did not already refuse. When it rejects every title, source-only titles take over once and one more review reads them (two review requests at most).
- 3.4 `keyword_research.hashtag_source_tags` keeps a misspelling tag (`spelling_variant_of`) out of the hashtags. One `youtube_tag_length` is used everywhere.
- 3.5 `thumbnail_review` also carries the gate's rows under `rejected`. `misleading_risk_basis` names who found a fault: "rules", "model review" or both. `viewer_promise` is empty when the creator gave none.
- 3.6 History rows carry `target_channel`, `channel_scope` and `channel_title`. `generation_trace.channel_history.applied` is true only when the channel's leading videos reached the writer. `upload_timing.today_recommendation` is empty when no posting time is recommended.
- 3.7 `upload_checklist.with_upload_description_checked` judges the description item on the upload-ready text, channel footer included, when a package is sent.
- 3.8 Video-check findings carry `group` ("context" or "check") and the report has `cached`. A spent daily quota answers 429 `quota_exhausted` with `details.resets_at`; the app's own rate limit answers 429 `rate_limit_exceeded` with `details.retry_after_seconds`. Every package has `title_wording_score`.
- Gemini allowance: the package stage keeps four calls (`gemini_writer_reserved_calls`), and an AI Shorts request makes at most seven.

## 8. Round 2 contract (24 Dec, after the first live run and two adversarial reviews)

Inputs for this round, kept in `docs/reviews/2026-12-24/`: `ROUND1_FINDINGS.md` (the first live run on six real scripts, frontend and Gemini-docs notes), `REVIEW1.md` (138 attack cases against the gate) and `REVIEW2.md` (pipeline, tags, timing, tests). `REVIEW3.md` to `REVIEW5.md` there are the reviews of round 2. Section 5's rules still apply. File owners for this round are named in each engineer's brief.

### 8.1 Model review also judges tags and hashtags (fidelity_judge.py)

```python
review_package_fidelity(*, script, creator_brief, titles, description, thumbnail_texts, language,
                        tags: list[str] | None = None, hashtags: list[str] | None = None) -> dict
```

The caller never sends the fixed tags `yt`, `shorts` or the hashtag `#shorts`. The result gains two lists (always present, possibly empty):

```python
"irrelevant_tags":     [{"text": str, "reason": str}],   # subset of the tags sent
"irrelevant_hashtags": [{"text": str, "reason": str}],   # subset of the hashtags sent
```

A tag or hashtag is irrelevant when the video is not about it, when it states something the source does not (a relationship, a place, a product), or when it says the opposite of the source. A broad but true topic is relevant. `rejected_texts(review, "tag" | "hashtag")` returns them. An entry with no reason, or not among those sent, is ignored.

Evidence hardening: a "supported" title, description or thumbnail line counts as verified only with a span of at least three consecutive source words containing a content word, in source order, no stitching; the model's own `concrete_claim: false` no longer unlocks "supported" without evidence (concreteness is decided locally); a repeated item number keeps the rejection.

### 8.2 The gate (generation_quality.py)

- Reads `irrelevant_tags` / `irrelevant_hashtags` from `fidelity_review` and notes them with codes `irrelevant_tag` / `irrelevant_hashtag` (dropped by `apply_quality_gate`, shown to the creator with the model's reason). The fixed tags and `#shorts` can never be dropped this way.
- Copy made only of sentences taken word for word from the claim source (after the deterministic rules pass) counts as read: it needs no review item and does not cause `claims_not_verified`. Export `is_source_verbatim(text, script, brief) -> bool`.
- A review item counts as read only with verdict "supported", or a rejecting verdict with a non-empty reason. A title or description that is "supported" without verified evidence makes accuracy `not_verified` unless it is source-verbatim.

### 8.3 Thumbnail lines written by the writer (seo_writer.py, package_builder.py)

- The writer's JSON gains `"thumbnail_lines"`: an array aligned with `"variants"`, one complete 2 to 5 word line per title that adds to the title instead of repeating a fragment of it. The sanitized package carries `thumbnail_lines: dict[str, str]` keyed by the exact final title string.
- `package_thumbnail_texts(titles, brief, focus_phrases, writer_lines=None)` and `build_title_thumbnail_packages(..., writer_lines=None, thumbnail_review=None)`.
- Order of choice per package: creator's overlay text (package A only) → the writer's line for that title when it passes the fragment and fidelity rules → a complete clause of the title → nothing (`thumbnail_text: ""`, `thumbnail_source: "none"`). A fragment, a bare name or "WATCH THIS" is never shipped. `thumbnail_source` values: `"creator_direction" | "writer" | "title" | "none"`.

### 8.4 Description recovery (seo_generator.py)

When the final gate refuses only the description (rules or review), the generator replaces it once with `source_only_description(script, brief, hashtags)`: the exact quote for a quote Short, otherwise the script's opening hook sentence or two, then the hashtag line. The gate runs again; being source-verbatim it needs no review. `generation_trace.description_fallback = {"used": bool, "cause": code}`. RED only if this also fails.

### 8.5 Gemini client (gemini_client.py, config.py)

- `generate(..., thinking_level: str | None = None, response_schema: dict | None = None, model: str | None = None)`; sampling parameters are not sent to model families that ignore them; `thinkingLevel` and `thinkingBudget` are never sent together; output caps leave room for thinking tokens; the response's `modelVersion` is recorded in the provider trace.
- New optional setting `WIN_ENGINE_GEMINI_REVIEW_MODEL` (empty = the writer's model) and `WIN_ENGINE_GEMINI_REVIEW_THINKING_LEVEL`.

## 9. Round 2 as built (24 Dec)

Where the finished round-2 code differs from, or adds to, section 8. The order of the package stage is in `docs/CREATOR_QUALITY.md` ("The final sequence of the package stage"); the measurements are under "Measured on 24 December" there.

### The review and its evidence (8.1, 8.5)

- `review_package_fidelity(..., tags=, hashtags=)` is called once with the subject tags and hashtags the rules pass kept. `yt`, `shorts` and `#shorts` are never sent. The second request (source-only titles after every title was rejected) sends no tags or hashtags. The result always has `irrelevant_tags`, `irrelevant_hashtags` and `label_review` (`tags_sent`, `tags_judged`, `hashtags_sent`, `hashtags_judged`); a label with no answer is "not reviewed", not rejected.
- Evidence: a quote is verified when it is at least three consecutive words of one source field with a content word, or two or more such pieces separated by sentence punctuation, each from the same field and in the source's order. Parts joined by an ellipsis, parts from two fields, parts out of order and any part under three words are refused. Concreteness is decided locally.
- The description is sent as its prose; when it has chapter lines it is sent whole (`description_review_text`), so the gate counts the chapters as read. A description made only of the creator's own sentences is not sent.
- Settings: `WIN_ENGINE_GEMINI_REVIEW_MODEL` (empty: the writer's model) and `WIN_ENGINE_GEMINI_REVIEW_THINKING_LEVEL` (default "minimal"); `gemini_output_token_ceiling` defaults to 16384. `GET /api/settings/status` reports `providers.gemini.review_model` and `review_thinking_level`. The provider trace carries `model_version`, `thinking`, `prompt_tokens`, `output_tokens`.
- Call budget, unchanged: the package stage keeps four calls (writer, its one repair, the one refinement, the review); a second review is the only fifth and is made only when a call is left. AI Shorts: three for the plan, four for the package.

### The gate (8.2)

- `evaluate_package_quality(..., previously_rejected=)`: rows (kind, text, code, reason) an earlier gate of the same request refused and the stage has since replaced. They are listed in `sections.accuracy.rejected` with `"replaced": true` and decide nothing.
- The result has `stage` ("final" or "intermediate") and `short_form`. `sections.tags` counts shipped tags and has `subject`; its status can be "fail" (a Short without its fixed tags); the note `kept_without_search_suggestion` does not block GREEN. `recount_tag_section(gate, shipped_tags, tag_evidence)` recounts after the stage's own drops. The floor of three subject tags is applied by the tag step, not by the gate.
- New codes. Warnings: `irrelevant_tag`, `irrelevant_hashtag`, `hashtag_not_established`, `format_hashtag`. Information: `title_paraphrase_unanchored`, `fixed_tags_not_last`, `creator_thumbnail_text_replaced` (added by the package stage). `not_verified_reason` gains `supported_without_evidence` and `review_answer_unusable`.
- `is_source_verbatim(text, script, brief)` is in `source_fidelity.py` and re-exported by the gate.

### Thumbnail lines (8.3)

- `thumbnail_source` is `creator_direction`, `writer`, `title` or `none`; `fallback` is no longer produced and "WATCH THIS" is never shipped. `thumbnail_text` may be empty; `thumbnail_note` then starts with the no-line sentence. `thumbnail_text_replaced` names a refused first choice.
- The writer's `thumbnail_lines` dict travels from the writer package through `strategy_engine.build_seo_package` (returned as `thumbnail_lines`) and the refinement step to every `package_thumbnail_texts`, `thumbnail_text_candidates` and `build_title_thumbnail_packages` call of the package stage.
- Replacement: `package_builder.refused_thumbnail_rows(gate, *earlier)` accumulates refusals across rounds. The stage rebuilds and re-judges until the shipped lines are the judged lines, four rounds at most, then takes any still-refused line off its package. Decision of the day: a thumbnail line the review "supported" without verified evidence is treated as refused here (code `thumbnail_not_verified` in the replaced rows), so a thumbnail line alone never limits the verdict; a title or description in that state does.
- Every thumbnail line the review rejected, spare candidates included, is listed as replaced. The creator's own overlay text is listed too when the rules refuse it before any gate sees it.

### Description recovery (8.4)

- `strategy_engine.source_only_description(script, brief, hashtags)` and `strategy_engine.description_refusal(gate)`.
- Three places can make the replacement, each at most once: the writer stage (the writer-stage gate is RED and names the description, a title passed; the writer's titles are kept instead of the whole package falling back), the rules pass of the final stage (before the review is asked), and after the review. The final stage does not try again when the writer stage's replacement is still in place.
- `generation_trace.description_fallback = {"used", "cause", "attempted", "stage", "passed"}` (`stage`: "writer", "rules", "review" or ""); `generation_trace.writer_description_fallback = {"used", "cause"}` when the writer stage tried. The refused text is listed in `sections.accuracy.rejected` as replaced. `research_warnings` gains one sentence.
- The replacement is uploaded through `format_upload_ready_description` with no emoji added, so a long video keeps its chapters.

### Tags (3.4 amended)

- A one-word tag is "searched" only when a suggestion equals it.
- AI Shorts: `keyword_research.ai_short_tag_floor` and `mark_tag_not_found`; `verify_subject_tags` keeps asked-and-empty themes up to the floor of three, labelled `not_found`, and records the rest in `rejected_themes` with reason `no_youtube_search_suggestion`.
- Writer tags without research: `select_final_tags` also accepts a writer tag whose every word is in the creator's own material, counting the creator-supplied `unique_angle`, `viewer_promise` and `target_audience` (`_creator_stated_terms`). Its row carries `origin: "writer"`, `grounded_by: "creator_brief"` and, with suggestions unavailable, `demand_state: "not_asked"`. `source` stays "model" for existing readers. Found by the golden replay: with empty research the hide-and-seek Short shipped `yt` and `shorts` alone.
- A long video's writer tags `yt` / `shorts` are removed before the final tag check.
- `strategy_engine._short_hashtags` passes `context` and `searched`, so the joined-hashtag rule holds at the writer stage as at the final stage. `public_video_check.hashtag_counts` uses `text_tokens.written_hashtags`, the gate's counter.

### Channels (3.6 amended)

- `target_channel` holding only "@" (or spaces after it) is a 422 with `schemas.TARGET_CHANNEL_EMPTY_NAME`; `resolve_channel_scope` gives "other" for such a value from a caller past the schema.
- For scope "other": `learning_engine.recent_runs` is empty, `winning_patterns.best_title_so_far` is "" and `highest_scored_title` is null. `runs_scope` / `runs_scope_note` are on `learning_engine`, `winning_patterns`, `performance_sync`, `internal_scorecard` and `historical_comparison` of every package, and on `scorecard` and `learning` of `GET /api/history`.
- `strategy_engine.channel_context` adds `connected_now` ("yes" / "no") for scope "other"; the reason sentence says "No YouTube channel is connected" instead of "not the connected one" when none is. A brief that states the connected channel without its title is saved with the title (`name_connected_channel`).
- The "Channel history" label is "applied" only when example videos reached the writer, which real data no longer produces (below); a tested finding given to the writer has its own label ("one tested finding given to the writer, no example video", `applied: true`).

### Learning and timing (3.6 amended)

- Learning: the leading three are never a pattern; `best_videos` is always empty and `top_videos` / `top_videos_label` hold the same videos without a claim. `pattern_found` needs a named attribute to pass `attribute_pattern_test`. The writer gets one sentence at most.
- Timing: outcomes are 7-day totals where at least half the comparable uploads have them, else first-window totals (for Shorts only when the channel's own 7-day totals are within 1.10 of the first window's; otherwise `first_window_depends_on_upload_hour`). Uploads are ranked inside stretches of about ten consecutive uploads and a slot's ranks are summed across stretches. p-values are multiplied by the number of slots; a slot confounded with the upload period cannot pass (`slot_confounded_with_period`); the bar is 2% up to 31 uploads and halves each time the history doubles; a slot must pass now and on the history without its newest ten uploads (`not_yet_confirmed` otherwise); a day and an hour are joined only when their shared uploads pass as a group.
- `upload_timing.rules_version` is "timing-v2-2026-12". `strategy_layer.timing_is_current` and `stale_timing_view`: a saved answer from another method is served with `stale: true`, `stale_note`, its old values under `saved_result` and `pattern_status: "stale_saved_result"`. `history_run()` applies it; so do `GET /api/history/runs/{id}`, `GET /api/ideas/{id}` and `GET /api/ai-shorts/plans/{id}`. `POST /api/ideas/{id}/generate` always recomputes the posting time.

### Other

- A RED package (no accepted title) has `ab_test_pack = {"variation_a": "", "variation_b": "", "note": ...}` and `title_optimization.note`.
- Gate wording: when `not_verified_reason` is `supported_without_evidence`, the `claims_not_verified` message and the `summary` say that the model review agreed with N lines but quoted no words of the script for them, so they count as not verified (not that the wording "could not be checked"). Every note on a tag or hashtag that `apply_quality_gate` drops begins "Removed from the package." and carries `removed: true`, whether a rule or the review found the fault.
- `upload_timing` on a response is either empty (AI Shorts and a package made from a Demand topic compute none) or an answer of the current method with `stale: false` stated. `/analyze` and `POST /api/ideas/{id}/generate` always carry a current answer.
- `fidelity_review.shipped_rejected` is above zero only under a RED verdict, when the refused titles ship because nothing else is left.
- `generation_trace.final_title_fallback.passed`; `generation_trace.fidelity_review` has `model_version`, `shipped_items`, `shipped_rejected`, `tags_sent`, `hashtags_sent`, `irrelevant_tags`, `irrelevant_hashtags` beside the cumulative `items` and `rejected`; `writer_quality_verdict_stage` ("writer_stage_rules_and_format") and `writer_quality_verdict_note` label the writer stage's verdict, and `final_quality_stage` is "final".
- A failing source rule in `strategy_engine` is logged once per rule and error type.
- `youtube_client.well_formed_payload` and `MalformedYouTubeResponse` (a `requests.RequestException`): an HTTP 200 answer that is not the documented object is a failed lookup. `POST /api/video-check` answers 502 `youtube_unavailable` for the video and reports the channel or its uploads as not read.
- Upload checklist and video check: the description item asks for action above 5,000 characters or 60 hashtags, footer included; the AI-use and language items no longer answer from a single word of the script; a link finding on a video of unknown shape is conditional.

### Not done

- Legacy saved runs carry no channel fields and are not matched to a channel after a disconnect.
- A YouTube 403 without a reason code still shows up to 120 characters of YouTube's message.
- The rules still pass 52 of the 138 wrong texts of the first review; those are the model review's.
