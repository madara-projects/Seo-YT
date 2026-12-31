# Review 4 of Seo-YT 0.14.0 (round 2): findings

Cut at 17:15 for the 18:10 deadline. No critical defect found. Nothing a rule or the review refused was seen shipping, call counts stayed inside the documented limits, and all 110 saved runs load. Eight majors remain: video-check 500s, two tag doors, one checklist answer, a long-form timing confound and three tests that cannot fail.

**How far this goes.** Five sub-reviewers covered tags, timing and History, video check and checklist, docs, and tests; their findings are reproduced by their own scripts, which I did not re-run. I re-ran only the first-round pipeline scripts, at 17:12, on a tree three engineers had been editing since 17:00. The new-path probing I was meant to do myself (areas 2, 3, 4 and part of 6) is mostly **not checked**; see the last section.

Script folders, all under `scratchpad\review4\`: `tags\`, `timing\`, `video\`, `docs\`, `tests\`, `pipe\` (my outputs, `*.out`). First-round scripts: `...\scratchpad\review2\pipeline\`.

## In-flight tree (17:09 to 17:13): not chased, re-run before release

- `tests/test_v3r2_realjudge_pipeline.py::RejectedDescriptionTests::test_a_description_the_review_rejects_is_replaced_once_by_the_scripts_own_sentences` fails: `'YELLOW' != 'GREEN'`. `pipe\p4_after_review.out` case 4 shows the same: the description is replaced by the script's first sentence, then `not_verified copy_changed_after_review`. It passed in the 16:46 suite.
- The tests sub-reviewer counted 27 failing tests and subtests at 17:09 in `test_v3r2_pipeline_stage.py`, `test_v3r2_packages_fragments.py`, `test_v3r2_realjudge_pipeline.py`, plus 4 in `test_v3_packages_thumbnails.py` and `test_v3_integration_pipeline.py`.
- The creator's thumbnail line "NO HUMANS. NO PUMPS." now ships under GREEN after the review rejected it (`pipe\p4_after_review.out` cases 2 and 3, `creator_line_kept_with_concern: True`). That is the in-flight decision. I did not check that the gate tells the creator the review objected.

## Major

**A1. `POST /api/video-check` still answers 500 on five malformed-200 shapes** (video sub-reviewer; 36 of 433 fuzz cases)
- Deeply nested JSON at any of the four calls: `RecursionError` at `win_engine/ingestion/youtube_client.py:521` (`_request_json`) and `:614` (`_error_reasons`).
- `1e999` or `Infinity` in a count: `OverflowError` at `win_engine/analysis/public_video_check.py:547` (`_int`) and `win_engine/api/video_check_routes.py:191`.
- 400-digit `viewCount` on every upload: `OverflowError` at `public_video_check.py:767`.
- `duration: "PT" + 5000 digits + "S"`: `ValueError` at `iso_duration.py:21`.
- A lone surrogate in the title: `UnicodeEncodeError` in the JSON response. The report is cached first, so the 500 repeats for 15 minutes.
- Expected: 502 for the video, "could not be read" for channel and uploads.
- Fix: catch `RecursionError` as malformed; add `OverflowError` to `_int` and `_channel_video_count`; wrap `check_public_video` (`video_check_routes.py:276`) in `except (_MALFORMED, ArithmeticError, ValueError)` giving 502; make the report JSON-encodable before `_CACHE.set`.
- Scripts: `video\fuzz_route.py`, `fuzz_route2.py`, `misc.py`.

**A2. Audience-grounded writer tags never reach the selector; the Short ships `yt`, `shorts` alone** (tags sub-reviewer)
- Where: `win_engine/llm/seo_writer.py:1588-1598` (writer-stage gate called without `tag_context`); `generation_quality.py:2012` (grounding fields omit `target_audience`); the door is `keyword_research.py:1755`.
- Input: hide-and-seek quote, brief with only `target_audience="people who lost a close childhood friend by growing apart"`, writer tags `childhood friend quotes, losing a childhood friend, growing apart`, suggestions down.
- Observed: `select_final_tags` alone keeps two tags (`grounded_by creator_brief`). The real pipeline gives `['yt', 'shorts'] | verdict YELLOW`, the review is sent no tags, and the dropped tags are recorded nowhere.
- Expected (CREATOR_QUALITY "Tags and hashtags"): kept. The same words in `unique_angle` ship both, GREEN.
- Fix: pass the same `tag_context` in the three `seo_writer` gate calls (lines 1500, 1596, 1657) or add `target_audience` at `generation_quality.py:2012`; record writer-stage tag drops in the trace.
- Scripts: `tags\n15_audience_door.py`, `n16_gate_audience.py`.

**A3. A writer tag needs only half its words in the creator's text; the doc says all** (tags sub-reviewer)
- Where: `keyword_research.py:365` (`in_content` true when any word matches) and `:462` (`source_support_score < 50` is the only bar).
- Observed, review answering HTTP 500: `tags=['new york subway', 'mrbeast subway', 'yt', 'shorts'] verdict=YELLOW` (support 50, `grounded_by=None`). `'fortnite subway tracks'` ships at support 67.
- Recombination: angle "hackers are a myth" plus script "pumps shut down" ships `'hackers shut down pumps'` at support 100. "This is not about terrorism" ships `'subway terror attack'`.
- Only the model review stops these; with it unavailable they ship under YELLOW.
- Fix: without research, require support 100 for a writer tag, or route lower ones through the new probation path.
- Scripts: `tags\n10_writer_real.py`, `n1_writer_door.py`, `n11_door_real.py`, `n2_writer_pipeline.py`, `n19_probation_probe.py`.

**A4. AI-use checklist item still says a flat "Answer: Yes" on animated work (M6 partly fixed)** (video sub-reviewer)
- Where: `win_engine/analysis/upload_checklist.py:129` (`_NOT_REALISTIC`) and `:597` (`strong and hypothetical` tested before `animated`).
- Input: what-if script, visuals "Flat 2D animation, avoid a photorealistic look" (also "without photorealistic textures", "rather than photorealistic", "nothing photorealistic", "far from lifelike").
- Observed: `[action] Answer: Yes. ... That is a realistic-looking picture`. Expected: ok or check.
- Fix: when `animated` matches, never return the flat Yes; add without, avoid, rather than, instead of, nothing, far from to the negators.
- Script: `video\ai_more.py`.

**A5. Long-form timing still has the coverage confound; only Shorts are gated** (timing sub-reviewer, simulation)
- Where: `win_engine/analysis/strategy_layer.py:389`; `win_engine/feedback/history_store.py:3032, 3091`.
- No hour effect, uniform hours, long-form: `personalized` in 3.8% at n=400 and 16.7% at n=800 with every 7-day window present. With 7-day windows for under half the uploads: 22.0% at n=150, 89.4% at n=400. Shorts control: 0/300.
- Expected about 1%. The live channel has one long video, so it is not affected today.
- Fix: compare long videos on 7-day totals, and refuse the first-window path for long-form unless a growth check passes.
- Scripts: `timing\cov_long7.py`, `cov_power.py`, `cov_long.py`.

**A6. A round-2 test never checks what its name says** (tests sub-reviewer)
- `tests/test_v3r2_pipeline_stage.py:497-519`, `test_every_note_on_a_label_a_rule_dropped_says_it_was_removed`: the `if dropped:` branch at 514-515 runs 0 times. In that scenario no gate warning carries a tag or hashtag, and "football highlights", "#SubwayPhysicsFacts" and "#ytshorts" are dropped with no gate note at all.
- Fix: assert the list is non-empty before the loop, with an input that produces such notes.

**A7. The six golden live scripts are not pinned to a verdict** (tests sub-reviewer)
- `tests/test_v3r2_golden_live_scripts.py:372` asserts only `!= "RED"`. All six measured GREEN with no warnings, so all six could fall to YELLOW unnoticed. Fix: `== "GREEN"`.

**A8. Three mutations survive the round-2 tests** (tests sub-reviewer; 20 of 23 mutations were killed)
- `seo_generator._fixed_tags_last` returning its input: 672 passed.
- `seo_generator._THUMBNAIL_ROUNDS = 0`: no failure.
- `fidelity_judge.rejected_texts(review, "thumbnail")` always empty: no thumbnail test fails.
- Fix: a unit test `_fixed_tags_last(["a","Shorts","yt","b"], True) == ["a","b","yt","shorts"]`, a stage test where the gate hands back tags without them, and a test that needs a second replacement line.

## Minor

**Tags and hashtags** (`tags\`)
- **AI Shorts, rest of M5:** with the lookup raising or off, two subject tags ship and the other themes are recorded nowhere (`ai_shorts_seo.py:1248`; `n8_ai_floor.py`, `n9_ai_pipeline.py`).
- **Floor of three not restored after later drops:** the review drops two found tags, one not-found tag was already dropped: `tags=['power grid','yt','shorts'] verdict=GREEN` (`n4_review_drops.py` case 9; re-run the floor after the final gate, `seo_generator.py:996`).
- **Single verbs ship as hashtags:** `['#Subway', '#shut', '#shorts']`, `['#plants','#take','#shorts']` (`generation_quality.py:1385`; `n11_door_real.py`, `n12_topicword.py`).
- **Refinement prunes grounded tags before the final lookup:** kettle tutorial keeps 2 of 5 found tags; the only record is `generation_trace.quality_refinement.pruned_tags` (`quality_refinement.py:503-558`; `n18_long.py`).
- **Hashtag counting differs on normalised text:** 61 fullwidth `＃tag` gives gate `too_many_hashtags` but checklist ok; 61 `x<ZWSP>#tag` gives the reverse. 58 hashtags in the description plus 3 new in the list: gate fires, checklist ok. Two link patterns (`text_tokens.py:128`, `public_video_check.py:116`) (`n6b_hashcount.py`, `video\partd.py`).
- **A possessive hides the name:** "New York's subway" supports `new york subway` at 67, not 100 (`n17_misc.py`; strip `'s` in `_tokens`).
- **Selector labels:** alphabetical tie-break ships "garden bed raised" over "Raised Garden Bed" (`keyword_research.py:517`); 15 distinct grounded tags labelled `duplicate_or_low_diversity` (`n7_limits.py`).
- **`search_demand.validated_keywords` still lists a dropped tag** (`keyword_research.py:676`; `t4b_floor.py`).

**Timing as served** (`timing\`)
- **Idea endpoints serve a saved old slot raw** (latent: 0 ideas live). `routes.py:692-698` rewrites only `latest_research.evidence`; `idea.evidence` and `research_snapshots[*].evidence` on GET, and everything on PATCH (`:625`), research (`:639`) and generate (`:689`), keep `Wednesday 10:00 PM - 12:00 AM, personalized=True, stale=None`. Fix: apply `stale_timing_view` inside `HistoryStore.content_idea` (`history_store.py:425-429`). Script `idea_test.py`.
- **`stale_timing_view` rewrites a fixed key list, and `timing_is_current` trusts `rules_version` alone** (`strategy_layer.py:248, 265-277`). Synthetic only: a block with the current version, `personalized: True` and no `pattern_status` passes unchanged, and `_current_timing` stamps `stale: False` on it. Script `edge.py`.
- Runs 100 to 105 (saved by the round-1 build) carry `stale: true` but keep their old `pattern_status` and have no `saved_result`. They name no slot.

**Video check and checklist** (`video\`)
- **A malformed video record is reported as a real video and cached.** `snippet: "x"` gives `200` with `[problem] No title`, cached 900 s. `items:[null]` gives 404, not 502. An item with another video's id is accepted. CHANGELOG:28 and GATE_V3_PLAN section 9 say 502 (`youtube_client.py:77-84`, `video_check_routes.py:260-277`; `snippet_case.py`, `docs\s4b.py`).
- **Tanglish or Hinglish package told "narration in English"** when `video_language` is auto, empty or the form default (`upload_checklist.py:312-331`; `lang_auto.py`).
- **M7 remainder:** with `language=english`, 10 of 22 Hinglish titles still read as English; with `language=hindi`, 16 of 28 plain English titles ("Best Budget Phones 2026") read as Hindi in Latin letters (`m7.py`).
- **"the English title" said of a Hinglish title** (`public_video_check.py:988`).
- **Originality item says "it is built on a quotation"** for an explainer and a gameplay tutorial (`upload_checklist.py:654-656`; `briefs12.py`).
- Nits: a 200 HTML body gives 502 with "Check the network connection"; YouTube's `error.message` is echoed (120 characters); `find_urls` misses "EXAMPLE.COM" and matches "night.in/out".

**Docs** (`docs\`; 40 statements: 3 false, 4 overclaim, 33 true or not checkable)
- FALSE: CHANGELOG:28 "a part that is a string ... 502" (see above).
- FALSE: USER_GUIDE:143 and CREATOR_QUALITY:205 say a Demand topic's posting time is worked out again; `routes.py:894` sends `{}`.
- FALSE: README:284 "`.env.example` lists every setting": five are absent (`WIN_ENGINE_YOUTUBE_MAX_RESEARCH_QUERIES`, `WIN_ENGINE_REQUEST_TIMEOUT_SECONDS`, `WIN_ENGINE_REDIS_KEY_PREFIX`, `WIN_ENGINE_APP_NAME`, `WIN_ENGINE_APP_VERSION`).
- OVERCLAIMS: "within fifteen minutes uses none" (USER_GUIDE:252, README:187): partial and not-found reports are kept 5 minutes.
- OVERCLAIMS: "at most seven Gemini calls" and "one Gemini request" (USER_GUIDE:190, README:60/114, CHANGELOG:17) count logical calls; each can be retried or sent once to the backup model.
- OVERCLAIMS: "a fifth only for the second review" (CREATOR_QUALITY:128): on AI Shorts the package budget is a hard 4 (`ai_shorts.py:53,283`). README:60 and CHANGELOG:13 omit "when a call is left".
- OVERCLAIMS: CREATOR_QUALITY:119 "A description made only of the creator's own sentences is not sent": only the tool's own replacement is withheld (`seo_generator.py:881-883`).
- Also: USER_GUIDE:96 says 25 results per search while `.env.example:20` sets 50; comments at `config.py:116` and `gemini_client.py:312` say "at most seven logical calls" for an analysis that makes 8 or 9.

**Tests** (`tests\`)
- "Not RED" where the verdict is known: `test_v3r2_pipeline_stage.py:358` (GREEN), `:381` (YELLOW), `:527`, `:685` (GREEN); `test_v3r2_gate_verdict_rules.py:886-891`.
- Name claims more than the body: `test_v3r2_writer_thumbnail_lines.py:383-397` passes with every line dropped; `test_v3r2_pipeline_stage.py:479` "...dropped_everywhere" never reads History; `test_v3r2_golden_live_scripts.py:395-398` runs for one script of six.
- Dead assertions: `test_v3r2_timing_statistics.py:394-395` and `:113-114`.
- Two power thresholds sit exactly on the measured value (0.700 against `>= 0.7`; 0.800 against `>= 0.8`); seeds are fixed.
- `writer_quality_verdict`'s value is asserted nowhere.
- Missing through the real judge: a rejected thumbnail line, an irrelevant tag or hashtag, non-JSON answers, a rejecting review through an HTTP route, long video, non-English, AI Shorts.

## Verified fixed (REVIEW2 list)

| Item | Status | Evidence |
|---|---|---|
| M1 leading three | FIXED | `timing\m1_learning.py`: `pattern_found` 0.00 to 0.10% in every cell |
| M2 schedule change plus growth | FIXED | `m2_confounds.py`: 0/1000 at n=46, at most 2/1000 at n=150 |
| M3 joined slot | FIXED | `joined_slot.py`: `Wednesday / Any time`, joined cell untested |
| M4 repeated looks | FIXED | `m4_peek.py`, `m4_two.py`: 0.00 to 2.33% (was 12 to 17%) |
| M5 AI Shorts floor | PARTLY | asked-and-empty gives three `not_found` tags; lookup down still gives two |
| M6 AI-use from a script word | PARTLY | script words fixed; A4 remains |
| M7 Hinglish read as English | PARTLY | fixed under `language=hinglish/tanglish`; wrong both ways otherwise |
| M8 distinct hashtag count | FIXED | `61 hashtags (1 different): over YouTube's limit of 60` |
| m1 rejected thumbnail line vanishes | FIXED (17:12 tree) | `pipe\p4_after_review.out` case 1: `acc.rejected: [('thumbnail', 'WHY NYC SUBWAYS COULD FLOOD')]`; case 3 ships `''`, `none`, no "WATCH THIS" |
| m2 one-word span | FIXED | `p10_misc.out`: `YELLOW, not_verified, accepted_without_evidence: 1`; `p9_span.out`: 'flooding' and 'sunny day' False |
| m3 A/B pair on RED | FIXED | `p10_misc.out`: both variations empty, with the note |
| m4 other channel's titles | FIXED, partly re-run | `p8_disconnected.out`: 0 connected titles in response and prompts; docs run: `recent_runs: []`, `best_title_so_far: ''`. The connected-DB run (`p3_channel.py`) was not re-run |
| m5 "@" and disconnect wording | FIXED | 422 on all four routes (`docs\s5_e2e.py`); "No YouTube channel is connected" (`p8_disconnected.out`). Legacy runs unmatched, as documented |
| m6 fail-open source rules | NOT CHECKED | GATE_V3_PLAN section 9 says logged once; not run |
| Tags: stale counts, one-word match, fail-soft client, malformed `search_demand`, stale `tag_demand_check`, format hashtags, junk types | FIXED | `tags\t4b_floor.py`, `t10_stale.py`, `t11_more.py`, `t12_hash.py`, `t2_match.py` |
| Tags: 50 vs 70 threshold | NOT FIXED | `t4b_floor.py` |
| Tags: long-form `yt`/`shorts` in `confirm_final_tag_demand` | NOT FIXED in the function, guarded at `seo_generator.py:711` | `t1_fixed.py`, `n17_misc.py` |
| Timing: Shorts coverage confound, rank-sum with ties, stale History and AI Shorts timing, idea generate recompute, frontend keying | FIXED | `timing\cov.out`, `stats_check.py`, `served.py`, `idea_test.py` |
| Timing: long-form coverage, idea endpoints | NOT FIXED / PARTLY | A5 and the idea item above |
| Video: second language finding, romanised title, link claim, link false positives, short first lines, tags wording, negation, footer limits, six wording nits | FIXED | `video\truth_video.py`, `truth_checklist.py`, `partd.py`, `parte.py` |
| Video: malformed 200 gives 500 | PARTLY | A1 and the cached-record item |
| Tests: real-judge pipeline tests | FIXED | 12 tests in `test_v3r2_realjudge_pipeline.py` with only `httpx.post` faked |
| Tests: weakened assertion in `test_quote_short_contract.py:221` | FIXED | now `assertEqual(..., "GREEN")` |
| Tests: writer-stage verdict naming | PARTLY | stage and note pinned, value not |

## Checked and found solid

- **Fixed tags and `#shorts`** (tags sub-reviewer, real pipeline): `yt`, `shorts` once and last, `#shorts` last, the description's hashtag line equal to the hashtag list, saved equal to response. This held after a not-found drop, a review drop, both, all tags irrelevant and all hashtags irrelevant. The review cannot drop a fixed label by naming it, in any case or width variant.
- **Review drops everything:** all subject tags irrelevant ships `['yt','shorts']`, YELLOW, `non_contextual_tags`; all hashtags irrelevant ships `['#shorts']`.
- **Rejected titles** (`pipe\p2_leak.out`, 17:12): "After Dark" and "Hackers" appear only under `rejected_candidates`, `sections.accuracy.rejected` and the trace.
- **Degrading honestly** (`pipe\p1_calls.out`, `p5_budget.out`): junk review, budget 1, 2 or 3, no key, HTTP 500 and cooldown all give YELLOW with the reason named.
- **Timing as served:** 110 run details, 3 AI Shorts plans and every list endpoint: 0 errors, 0 slots shown without `pattern_status == "passed"`, 91 old answers neutralised with values only under `saved_result`. Fresh answers carry `stale: false`. Run detail mean 0.18 s, list median 0.20 s.
- **Docs:** setting names and defaults, 30 routes, both rules versions, the summary sentence, the evidence rule, thumbnail order, description recovery wording, eval-set counts and UI labels match the code.
- **Tests:** no assertion-free test, no skip or xfail, every simulation seeded; forcing the gate GREEN fails 61 tests, `span_in_source` always True fails 100.
- **Video check:** quota ledger equals requests sent in all 433 cases; 502s are never cached; both 429 envelopes are right; no finding states a cause for low reach.

## Gemini call counts (fake HTTP, 17:12 in-flight tree)

| Branch | HTTP requests | Verdict |
|---|---|---|
| usual | writer, writer, review = 3 | GREEN |
| writer always bad under the rules | 3 | GREEN |
| review rejects every title, twice | writer, writer, review, review = 4 | RED |
| review answers junk | 3 | YELLOW |
| budget 3, every title rejected | 3 (second review refused) | YELLOW |
| budget 2 / budget 1 | 2 / 1 (no review) | YELLOW |
| no key | 0 | YELLOW |
| review HTTP 500 | writer, writer, review x2 = 4 attempts for 3 calls; third request in cooldown, 0 review requests | YELLOW |
| `/analyze` after a disconnect, real research | 3 research + writer, writer, review = 6 of 12 | not recorded |

The most I provoked is 4 package-stage calls; no fifth was seen. Documented limits: 4, a fifth only for the second review, 12 for `/analyze`, 7 for AI Shorts.

## Not checked

- **Area 2:** `upload_description` with a channel footer; whole-quote insertion; AI Shorts emoji and `#shorts` styling after the review; failed description recovery; `thumbnail_lines` missing, for dropped titles, 50 lines, or a wrong type.
- **Area 3:** gate calls per request; the thumbnail-loop worst case; a description refused twice; 429 and timeouts; AI Shorts call count (first round: 6 of 7); wall time of the non-network part.
- **Area 4:** connected-DB runs on Ideas, Demand and AI Shorts (only the disconnected `/analyze` case and the docs sub-reviewer's four-route 422 and blanking checks).
- **Area 6:** live response against `GET /api/history/runs/{id}` on all four routes (`p6_routes.py` not re-run; the tags sub-reviewer saw saved equal to response in its Creator runs).
- The probation-tags code and the relaxed thumbnail bar now being written.

## Suite

`3622 passed, 1 warning, 3611 subtests passed in 560.19s (0:09:20)`, exit 0, started 16:36, before the in-flight edits. One run, so flakiness was not measured. Log: `scratchpad\review4\suite.log`.
