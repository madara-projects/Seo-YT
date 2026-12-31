# Review 2 of Seo-YT 0.14.0: findings

No critical defect. In every path I drove, no rejected title or dropped tag came back, no copy changed after the model review and still shipped GREEN, and `yt`, `shorts` stayed last on every Short. The real problems are statistical honesty in learning and timing (four majors), one AI Shorts tag gap, and three untrue checklist or video-check outputs.

How it was checked: I did areas 1, 2 and 6 myself with the real writer, refinement, judge, gate and request budget, faking only `httpx.post`. Three sub-reviewers did areas 3, 4 and 5; findings I re-ran myself are marked **[re-run]**, the others rest on their scripts. No source or test was edited, `.env` was never read, and the live DB was only read through a scratch copy.

One disclosure: the tags sub-reviewer's first two pipeline runs let the model review attempt a Gemini request. Its socket guard refused the connection, no key was loaded, and nothing was sent.

Script folders (run from the repo root with `PYTHONPATH` set to the repo root plus the script's folder, using the venv python):

- `PIPE` = `scratchpad\review2\pipeline\`
- `TAGS` = `scratchpad\review2\tags\`
- `TIME` = `scratchpad\review2\timing\`
- `VID` = `scratchpad\review2\videocheck\`

Where a sub-reviewer's script is named for a finding I did not re-run, the script name comes from that sub-reviewer's own list; I did not confirm which mode or section of it prints the result.

## Major

**M1. "Leading three passed the chance test" is only calibrated for exactly log-normal views** [re-run]
- Where: `win_engine/feedback/channel_learning.py:214-259` (`leading_group_chance`; null built at 249-257, applied at 160-161).
- Scripts: `PIPE\v_learning.py` (mine, calls `leading_group_chance` directly), `TIME\sim_learning.py` (sub-reviewer, through `_with_chance_test(pattern_signal(...))` as `learning_summary` does).
- My own simulation of i.i.d. cohorts where no video is special, share with p < 0.05 (600 cohorts per cell):

| views | n=20 | n=46 | n=150 |
|---|---|---|---|
| lognormal sigma=1 (the code's null) | 5.2% | 4.8% | 6.0% |
| log-Laplace | 18.8% | 42.0% | 85.8% |
| Pareto(1.5) | 52.2% | 85.7% | 99.8% |

- Sub-reviewer, 2,000 cohorts per cell, stated bar 5%:

| i.i.d. views | n=10 | n=20 | n=46 | n=150 |
|---|---|---|---|---|
| lognormal sigma=1 (the code's null) | 4.7% | 6.0% | 4.2% | 4.7% |
| log-Laplace | 8.9% | 18.9% | 41.9% | 84.3% |
| log-t(3) | 7.3% | 16.7% | 36.2% | 83.2% |
| Pareto(1.5) | 28.3% | 55.8% | 84.5% | 99.6% |
| tight core + tails mixture | 9.2% | 29.2% | 73.0% | 99.8% |
| resampled from live 24h Shorts views | 10.1% | 11.8% | 35.6% | 57.8% |
| resampled from live 7d Shorts views | 12.1% | 22.2% | 54.5% | 81.7% |

- The rate rises with n, so a growing channel whose views are not log-normal eventually gets "pattern found" and its leading titles and tags go into the writer prompt.
- Live today: the 24h path the generator uses says `no_pattern` (margin 16%, p=0.992). `learning_summary(db, snapshot_window="7d", format_filter="youtube_shorts")` already returns `pattern_found: True` (p=0.022, "beats the rest's (1,157) by 42%"; leaders 1777/1649/1320 against next 1309/1309/1302). No app caller passes 7d.
- Fix: stop deriving a pattern from the top three under a parametric null. Either always give "recent videos, no reliable pattern" unless a feature-level rank-sum passes (as retention learning already does), or at least require the lead to pass under a heavy-tailed null (log-t, 3 df) and require the third video to be separated from the fourth.

**M2. A schedule change plus channel growth produces a "personal window"** (sub-reviewer, not re-run)
- Where: `win_engine/analysis/strategy_layer.py:192-296` (`slot_separation_test` treats uploads as exchangeable in time).
- Scripts: `TIME\sim_confounds.py` (output `TIME\sim_peek.out`), `TIME\sim_trend_fix.py` (the detrended variant).
- No hour effect, upload block moved 18-21 -> 21-24 IST half-way, views spread like the live channel's, 400 histories per cell, `build_upload_timing` -> `personalized: true`:

| growth over the history | n=46 now | n=46 detrended | n=150 now | n=150 detrended |
|---|---|---|---|---|
| x1.0 | 1.2% | 0.0% | 3.0% | 4.5% |
| x1.1 | 8.5% | 0.0% | 16.2% | 6.2% |
| x1.25 | 39.5% | 0.0% | 81.8% | 4.5% |
| x1.5 | 67.8% | 0.0% | 99.2% | 2.5% |

- With lognormal sigma=1 the rates are lower: growth x2 gives 12% (n=46) and 23% (n=150); x3 gives 25% and 70%. The winner is always the newer slot, 9 PM-12 AM.
- The live channel has this shape: 10 of its first 22 Shorts were at 21-24 IST against 21 of the last 23 (Spearman of upload order with slot = 0.43). Its views trend is weak (0.20), so today's answer is unaffected.
- Fix: compare each video with its neighbours in time (the "detrended" columns divide each outcome by the median of the 5 uploads on each side), or run a rank-sum stratified by upload period. Also refuse with a `slot_confounded_with_period` status when slot membership itself separates by upload date.
- Power of the detrended variant in the one cell that finished: a true x1.3 effect at n=46 was found 61.5% of the time against 74.0% now. The n=150 power rows timed out.

**M3. The day winner and the hour winner are joined into a slot that was never tested** [re-run]
- Where: `strategy_layer.py:118-124, 143-147`, and `_today_recommendation` at 436-457.
- Script: `TIME\joined_slot.py`.
- Input: 168 Shorts; every Wednesday upload at 10 AM (n 24, median 8,614), other days' nights n 72 median 2,736, other days' mornings n 72 median 1,146; zero Wednesday-night uploads.
- Observed: `{'recommended_day': 'Wednesday', 'recommended_time': '9:00 PM - 12:00 AM', 'confidence': 'MEDIUM', 'personalized': True, 'today_recommendation': "The slot this channel's past uploads did better in is 9:00 PM - 12:00 AM Asia/Kolkata today."}`
- Fix: report only the single winner with the lowest adjusted p, or join the two only when the joined cell has at least 8 videos and itself passes.

**M4. The timing test is re-run at every package; the stated 5% ignores that** (sub-reviewer, not re-run)
- Where: `strategy_layer.py:66, 277-289`.
- Script: `TIME\sim_confounds.py` (output `TIME\sim_peek.out`).
- Pure i.i.d. histories, test repeated after each upload from 16 to 150, 300 histories per row: "ever personalized" is 17.3% (live-like hours), 16.3% (two slots) and 12.0% (uniform hours), with 0.4-0.7 on/off flips per history. A single look is honest (see the table under "Checked and found solid").
- The text says "chance of a gap this large with no real difference: X%... the bar is under 5%".
- Fix: lower `TIMING_ALPHA` to 0.01 and require the same slot to pass at two looks at least 10 uploads apart, or test only at fixed history sizes and add the number of looks to the Bonferroni count.

**M5. AI Shorts ignores the "keep three" floor and can ship zero subject tags** [re-run]
- Where: `win_engine/generation/ai_shorts_seo.py:1231-1234, 1263` (`verify_subject_tags`, before `confirm_final_tag_demand` sees the list; this pre-filter predates today, `git diff` shows it untouched).
- Scripts: `TAGS\t4e_ai_zero.py`; Tamil and Tanglish quotes in `TAGS\t9_misc.py`; the Creator path for comparison in `TAGS\t3_confirm.py`.
- Input: AI Short, quote "Christmas isn't lonely because I'm alone. It's lonely because you used to be here."; the suggest client answers `[]` for every theme.
- Observed:
  ```
  tags: ['yt', 'shorts'] | verdict: YELLOW | limiting notes: ['non_contextual_tags', 'sparse_subject_tags']
  asked: ['christmas quotes', 'alone quotes', 'loneliness quotes', 'sad quotes']
  tag_demand_summary: {'searched': 0, 'not_found': 0, 'not_asked': 0} | check.dropped: [] | rejected_candidates: []
  ```
- With only "loneliness quotes" found, one subject tag ships: `tags: ['loneliness quotes', 'yt', 'shorts']`, `limiting notes: ['sparse_subject_tags']`.
- Expected (CREATOR_QUALITY "Tags and hashtags", GATE_V3_PLAN 3.4): a not-found tag is dropped unless fewer than three subject tags would remain, and is labelled. The Creator path does this (5 not-found tags: 3 kept and labelled `not_found`).
- Consequence: the dropped themes are recorded nowhere, the gate shows `not_found: 0`, and the tool's own pre-filter makes GREEN impossible for that Short.
- Fix: in `verify_subject_tags`, keep asked-and-empty themes as unvalidated rows up to the floor of three (priority order) and let `confirm_final_tag_demand` label or drop them. At minimum, append them to `rejected_themes` with reason `no_youtube_search_suggestion`.

**M6. The AI-use checklist item says a flat "Answer: Yes" because of a word in the script** [re-run]
- Where: `win_engine/analysis/upload_checklist.py:273-278` (`_sound_notes` includes `content`) and `:401-405`.
- Script: `VID\truth_checklist.py ai`.
- Input: a 2D animated explainer whose script says "This phone is a clone of the original iPhone..." (same for a script about "Deepfakes are getting harder to spot" and "Scammers are impersonating bank staff").
- Observed: `[action] Answer: Yes. The brief mentions "clone of": a real person made to say or do something they did not is the first case the rule names.` and `[action] Answer: Yes. The brief mentions "deepfakes": ...`
- Also: a Hinglish script "Suno, ek baat batata hoon..." gives `[check] The brief mentions "suno": answer Yes if AI-generated music is the main focus`, because of the bare `suno|udio` in `_AI_MUSIC`.
- Expected: `ok / Answer: No` for animated work.
- Fix: match `_IMITATION` and `_AI_MUSIC` only in `visual_requirements`, `creator_intent` and `content_constraints`, never the script. Require "suno ai" or "made with suno". Make the imitation case a `check`: "Answer: Yes if a real person's face or voice is imitated in the video; the brief mentions ...".

**M7. Hinglish and Tanglish titles are judged English** (sub-reviewer, not re-run)
- Where: `upload_checklist.py:65-69` and `:226-228` (`_reads_as_english`: one function word is enough, and "to", "do", "is", "the", "in", "on" are Hindi or Tanglish words too).
- Script: `VID\truth_checklist.py lang`.
- Input: language=hinglish, video_language=hindi, title "Agar insaan gayab ho jaye to kya hoga".
- Observed: `[action] Language: narration in Hindi, title in English ... Add a Hindi title and description as a translation ... multi-language audio lets you add an English voice track`, plus `Captions in Hindi, and a translation in English`.
- `_reads_as_english` returned True for 5 of 7 ordinary Hinglish titles ("Yeh do cheezein...", "Is raaz ko...", "Woh log the...", "Dil me jo hai keh do"), and for Tanglish "Unga phone la ithu on la irukka".
- Expected: the romanised `ok` item.
- Fix: require at least 2 distinct function words that make up at least 40% of the title's words, and drop to/do/is/the/in/on/we/be/at/my from the list when the brief language is Hinglish or Tanglish.

**M8. The video check counts distinct hashtags, giving a false "ok" that contradicts the gate** (sub-reviewer, not re-run)
- Where: `win_engine/analysis/public_video_check.py:1002` (`_unique`) against `generation_quality.py:1453` (counts every occurrence).
- Script: `VID\truth_video.py` (modes: base, lang, edge, links).
- Input: description with 61 x `#shorts`. Observed: `[ok] 1 hashtag, inside the limit of 60`.
- Input: 80 hashtags, 40 distinct by case. Observed: `[ok] 40 hashtags, inside the limit of 60`.
- The gate would raise `too_many_hashtags` on the same text. YouTube's rule says "more than 60 hashtags"; whether it de-duplicates is unverified.
- Fix: test the limit on occurrences and keep the distinct count only for the wording ("80 hashtags (40 different)").

## Minor: pipeline and target channel (mine, all reproduced)

**m1. A thumbnail line the model review rejects vanishes from the report**
- Where: `win_engine/generation/seo_generator.py:689-697` (the re-judge with the shipped lines only).
- Script: `PIPE\p4_after_review.py` cases 1-3.
- Review rejects "WHY NYC SUBWAYS COULD FLOOD". Observed: verdict GREEN, package B gets `('Why NYC Subways Could Flood on', 'WATCH THIS', 'fallback')`, `sections.accuracy.rejected: []`; only `trace.fidelity_review.rejected: 1` shows it.
- Rejecting every line gives two packages both reading `WATCH THIS`, still GREEN (`trace.fidelity_review.rejected: 5`).
- Rejecting the creator's own "NO HUMANS. NO PUMPS." swaps it silently for "WHAT IF HUMANS VANISHED".
- Fix: carry the first gate's thumbnail rows into the final `sections.accuracy.rejected`; add an info note when a creator line was replaced.

**m2. A one-word quote counts as verified evidence**
- Where: `win_engine/llm/fidelity_judge.py:218` (`span_in_source`).
- Scripts: `PIPE\p10_misc.py` (pipeline), `PIPE\p9_span.py` (`span_in_source` alone: 'flooding' -> True, 'sunny day' -> True).
- Every item answered "supported" with `source_span: "flooding"`. Observed: `verdict GREEN | accuracy: verified | accepted_without_evidence: 0`. The prompt asks for 3 to 25 consecutive words.
- Fix: `span_verified` only for spans of at least 3 words (or the whole source if it is shorter).

**m3. A RED package still proposes an A/B pair of rejected titles**
- Where: `seo_generator.py:712-724` (`build_feedback_package` call).
- Script: `PIPE\p10_misc.py`.
- Review rejects every title (twice). Observed: verdict RED, all three packages `('rejected', 'high')`, and `ab_test_pack: {'variation_a': "If every human vanished, New York's subway could start flooding", 'variation_b': "What if humans vanished? NYC's subway could flood on a sunny day"}`.
- Fix: empty `ab_test_pack` when the final gate accepted no title.

**m4. Another channel's package still shows the connected channel's saved titles, unlabelled**
- Where: `seo_generator.py:~905-915` (response build; `runs_scope` is added to `learning_engine`, `internal_scorecard`, `historical_comparison` only).
- Scripts: `PIPE\p3_channel.py`, `PIPE\p3b.py` (live DB copy, `/analyze` with the real `ResearchService`, target "What If Lab").
- Nothing of the connected channel reached any prompt (0 of 159 titles; no learning, cohort, retention or timing read).
- The response still has them in `.learning_engine.recent_runs`, `.winning_patterns.best_title_so_far`, `.winning_patterns.highest_scored_title`. `winning_patterns` and `performance_sync.historical_title_score_avg` have no `runs_scope` note.
- Fix: add `runs_scope` to both, or blank title-bearing fields when `channel_scope == "other"`.

**m5. Target-channel edge cases**
- Where: `win_engine/analysis/creator_brief.py:59-94` (`channel_key`, `resolve_channel_scope`); wording in `win_engine/generation/strategy_engine.py:595-640` (`_other_channel_reason`).
- Scripts: `PIPE\p3_channel.py` (the table at its end), `PIPE\p8_disconnected.py`.
- `target_channel="@"` or `"@ "` gives an empty key and is treated as the connected channel. Fix: a non-empty target with an empty key is "other", or a 422.
- After a disconnect, naming the old channel gives "other" with the reason "This package is for another channel (Kind of Lost), not the connected one. The connected channel's video results..." although none is connected, and `titles_compared: {'recent_generated': 0, 'published': 0}` because the 99 legacy runs carry no channel fields. Fix: different wording for none-connected; optionally match legacy runs.
- Correct: upper case, extra spaces, `@handle`, `youtube.com/@...`, `/channel/<id>`, trailing `/shorts`, lower-cased id all give connected; "<title> 2", a `studio.youtube.com` address and a 121-character name give other.

**m6. Source rules fail open in the intermediate stages** (from code, not run)
- Where: `win_engine/generation/quality_refinement.py:19-22, 342-347`; `win_engine/generation/strategy_engine.py:1318, 1335`.
- Any exception from `source_fidelity` makes every title "faithful" with no log line. The final gate (`generation_quality.py`) calls the rules directly, so no GREEN leaks; ranking and fallback choice would degrade silently.
- Fix: log a warning once.

## Minor: tags (sub-reviewer, not re-run)

- **Tag counts go stale after the gate drops a tag.** `generation_quality.py:1819-1840` computes `sections.tags` on the pre-drop list; `seo_generator.py:628-631` only re-syncs evidence. Script `TAGS\t4b_floor.py`: research rows with `source_classification: research_discovered`, support 60 and 65, both searched, plus two grounded tags not found. Observed `tags=['new york subway', 'yt', 'shorts']`, `gate.sections.tags={'status':'warn','searched': 3, ...}` (final rows: searched 1), `check.dropped=[subway pumps, sunny day flooding : no_youtube_search_suggestion]`. Cause: `select_final_tags` admits support >= 50 (`keyword_research.py:423`), the gate refuses `research_discovered` below 70 (`generation_quality.py:2166`). `build_keyword_research` never emits such rows, so this needs saved or foreign research (not triggered with writer tags, `TAGS\t4c_natural.py`). Fix: one threshold in `select_final_tags`, and recount `sections.tags` from the shipped tags after `apply_quality_gate`.
- **A one-word tag is "searched" by any two-word suggestion containing it.** `search_suggest.py:256`. Script `TAGS\t10_stale.py`: `'subway'` with `['subway surfers','subway sandwich']` -> searched; `'santa'` <- "bad santa"; `'pumps'` <- "insulin pumps". Follows the documented rule, but the extra word is usually a different subject. Fix: require an exact match when the tag is one word.
- **The suggest client is fail-soft only for httpx errors and ValueError.** `search_suggest.py:142`. Script `TAGS\t11_more.py`: `SearchSuggestClient.fetch RAISED OSError: socket gone`; a deeply nested JSON body raises `RecursionError`. One bad query loses the whole batch. `confirm_final_tag_demand` and `verify_subject_tags` catch it and fall to `not_asked`; `research_service.py:382` calls `fetch` with no guard (from code). Fix: `except Exception` in `_request`, returning None.
- **`select_final_tags` crashes on malformed saved `search_demand`.** `keyword_research.py:328` uses raw `suggestion_index`. Script `TAGS\t11_more.py`: `{'suggestions': {'q': [{'a': 1}]}}` -> `TypeError: unhashable type: 'dict'`; `{'suggestions': ['x']}` -> `AttributeError`; `'junk'` -> `AttributeError`. Fix: use the existing `_demand_index()` and `_suggestion_lists()` there.
- **`synchronize_tag_evidence` leaves `tag_demand_check` stale.** `keyword_research.py:612-693`. Script `TAGS\t10_stale.py`: after syncing without "subway pumps", it is still under `.tag_demand_check.kept_without_suggestion[]`. Fix: filter `kept_without_suggestion` and `without_research_row` to the final tags inside sync.
- **On long-form, `yt`/`shorts` passed to the final check are kept and labelled as the Short's fixed tags.** `keyword_research.py:634` and `:982`. Script `TAGS\t1_fixed.py`: `confirm(long)` -> `[..., 'yt', 'shorts']`, rows `platform_format`/`fixed`, while `fixed_tags: []`. The full pipeline is fine: select rejects them and the gate drops them (`TAGS\t4_pipeline.py` case F; my `PIPE\p7_more.py` kettle run shipped `['citric acid', 'descale kettle']`). Fix: drop them in `_clean_final_tags` when `short_form` is false.
- **Format hashtags other than `#shorts` lead a Short's list.** `generation_quality.py:1062` (`focused_short_hashtags`); `seo_generator.py:127` `_SHORTS_HASHTAGS` is applied only to long videos. Script `TAGS\t12_hash.py`: writer `['#ytshorts','#Subway']` -> `['#ytshorts', '#Subway', '#shorts']`; `#shortsfeed` and `#shortsvideo` likewise, with no note. Fix: refuse `_SHORTS_HASHTAGS` plus `shortsfeed`/`shortsvideo` as proposals on a Short.
- **`suggestion_match` stringifies junk types.** `search_suggest.py:229`. Script `TAGS\t2_match.py`: `('quotes', ['quotes'])` -> `'exact'`; `('quotes', ['a', ['quotes']])` -> `'one_more_word'`. The final check filters non-strings first, so only raw callers are exposed. Fix: return None when either argument is not a `str`.

## Minor: timing and learning (sub-reviewer, not re-run)

- **The outcome is tied to upload hour through window coverage.** `win_engine/feedback/history_store.py:2975-2994` and `3410-3428`. Scripts `TIME\live_cov.py`, `TIME\live_cov2.py`, `TIME\sim_confounds.py`. Coverage by IST upload time in December: 13:25 -> 24.1h, 13:35 -> 47.9h, 21:00 -> 40.5h. Harmless on this channel (median 7d/24h ratio 1.0076; Spearman(coverage, views) 0.235 at n=45). With slow-burn Shorts (tau=40h) and uniform hours: 52% false windows at n=150 and 98% at n=400, pointing at 3-6 PM IST. Long-form on views per covered day: 6.7% and 9.3% when day 1 holds 70% and 80% of the first 48h views. Fix: use the 7d window (168-192h) for timing when it exists, or refuse when the channel's 7d/24h median is above about 1.1.
- **Stale timing can pass through untested.** `win_engine/api/routes.py:600-619` reuses a stored idea snapshot's `upload_timing` unless the channel is "other" (0 idea snapshots live, so latent; from code). 26 stored History runs still hold `historical_channel_data, personalized: True, MEDIUM, Wednesday 10:00 PM - 12:00 AM` (latest 23 Dec) and 50 hold `general_recommendation, Thursday 6-8 PM`; `GET /api/history/runs/{id}` (`routes.py:500-512`) serves them raw. `frontend/src/lib/uploadTiming.ts:42,89` would render those as "Your history - medium confidence" because it keys on `basis`/`personalized`, not on `pattern_status === "passed"` (grep only; the History detail does not mount the panel today). Scripts `TIME\live_stored.py`, `TIME\live_ideas.py`, `TIME\live_history_run.py`. Fix: require `pattern_status === "passed"` for the personal view, and always recompute timing in `generate_idea_package`.
- **`rank_sum_test` is anti-conservative with very few distinct values.** `strategy_layer.py:299-330`. Script `TIME\stats_check.py`. Two-valued 8v8: code p=0.00445, exact 0.01010 (2.3x). Random small-integer views 8v8: worst 0.030 against 0.050. Only matters for channels with views of 0-5. Fix: use the exact permutation p when there are fewer than about 10 distinct values.

## Minor: video check and checklist (sub-reviewer, not re-run)

- **Second language finding trusts a setting the first one called wrong.** `public_video_check.py:904`. Script `VID\truth_video.py lang`. Input: Japanese-script title, text=en, audio=ja. Observed: `language_setting_mismatch`, then `A viewer who reads the English title hears Japanese ... add a Japanese title and description as a translation ... add an English audio track`. Fix: skip the `text != audio` branch when `setting_wrong`.
- **Romanised title with text language unset is an "improve" mismatch.** `public_video_check.py:919`. Input: audio=ta, text unset, Tanglish title. Observed: `[improve] ... so the title is not in that language's own script ... add a title and description in Tamil as a translation`; the same title with text=ta only gets the info note. Fix: reuse the `language_script_note` wording ("That is right if the title is Tamil spelled in Latin letters").
- **Shorts-only claims on a video whose shape is unknown.** `public_video_check.py:994`. Script `VID\truth_video.py links`. Input: 2:30 video with a link. Observed: `[improve] 1 link in a Shorts description ... Links typed into a Shorts description are not clickable`. Fix: "If this is a Short (the public API cannot confirm its shape), links typed into its description are not clickable...", with the title "1 link in the description".
- **Link false positives.** `_BARE_LINK`, `public_video_check.py:108`. `find_urls` returns `'Node.js/Express'`, `'Mr.Beast/Dude'`, `'end.Next/line'`, `'dot.com'`; the checklist then says `[check] The description has 1 link` for "Node.js/Express in 60 seconds". "3.5", "e.g.", "a.m./p.m.", "24/7", emails and `#1` are correctly ignored. Fix: for the path form, require a lowercase host and a TLD from a list.
- **Short first lines are called "general".** `public_video_check.py:385`. Script `VID\firstline.py`. "Octopus anatomy", a Tamil first line and a Japanese first line all give `The description opens with a general line that does not say what the video is` (improve). Fix wording: "a very short first line (under 3 words and 20 characters is this tool's own line)"; count characters, not words, for scripts without spaces.
- **Tags item.** `upload_checklist.py:669`. Script `VID\truth_checklist.py tags`. Input: over 500 characters and yt/shorts missing. Observed: `Remove tags until it fits, keeping yt and shorts.` It should say "and add yt and shorts, which are missing". Position is not checked: `("yt","shorts","octopus","sea life")` gives info "yt and shorts are in the tag list" (fine for YouTube; matters only if the owner's rule includes "last" for pasted lists). Missing or single-missing fixed tags correctly give `action`.
- **Negation is ignored.** `upload_checklist.py:404`, `_FOR_CHILDREN`. Script `VID\truth_checklist.py kids` / `ai`. "2D animation, flat colours, no real people shown" gives `[check] The brief mentions "real people"` (I saw this line in the `ai` run). "Not for kids. Adults only." gives `The brief mentions "kids", so decide this one deliberately`. target_audience "school students aged 8" gives `Nothing this tool read in the brief says they are`. Fix: match on the negation-cleaned text.
- **`with_upload_description_checked` ignores length and hashtag count.** `upload_checklist.py:771`, `_description` at `:562`. Script `VID\truth_checklist.py desc`. A footer that makes the upload text 5,125 characters leaves the item `[ok]` (only the separate `upload_description_warning` says so); a 70-hashtag footer also stays `[ok]`, and the gate never sees the footer. Footer links and credits are caught correctly. Fix: when judging upload text, add a note and `action` status for over 5,000 characters or over 60 hashtags.
- **Malformed 200 payloads give a 500** (generic `internal_server_error` envelope; no trace or key reaches the client). Scripts `VID\route_check.py`, `VID\route_check2.py`. JSON list body: `win_engine/ingestion/youtube_client.py:282`. `relatedPlaylists` a string: `:299`. Channel `statistics` a list: `win_engine/api/video_check_routes.py:175`. Non-dict playlist item: `youtube_client.py:342`. Uploads `snippet: null`: `:314-316`. The last four discard a video report that was already read. Fix: catch `(AttributeError, TypeError)` beside `RequestException` in `_fetch_channel` and `_recent_uploads` (`video_check_routes.py:169, 195`) and return None; add an isinstance guard on `payload`.
- **Wording and source nits.**
  - `public_video_check.py:1160`: "On what YouTube has published, the category has no bearing on reach." Replace with "YouTube has published nothing that ties the category to reach."
  - `:1031`: "Description breaks no rule". Replace with "Nothing this check reads in the description breaks a rule" (it does not read accuracy).
  - `_UNKNOWABLE_CLOSING` leaves out personalization, which the sheet names as one of the two ranking inputs. Add "...and each viewer's own watch history".
  - `related_video` (`upload_checklist.py:615`): the "last 5 seconds / first 5 to 10 seconds" advice comes from the blog guide, but the source link is help page 14075157.
  - `pinned_comment`: the Advanced-features claim is from 9890437, linked to 13748639.
  - `views_are_starts` omits that public counts include TV co-viewers since Nov 2026.
- **By design, low impact.** A cached report freezes `age_hours`, `too_early` and `checked_at` for up to 15 minutes (5 for a partial report). A 200 partial report after quota ran out mid-check says only "channel record could not be read", not that quota was the reason. Unverified: a 403 with no reason codes echoes up to 120 characters of YouTube's `message` to the client (`youtube_client.py:557`).
- Harness artefacts to ignore in `VID\route_out.txt` and `VID\route_out2.txt`: the 500 on the second "quota on video" request (the fake ran out of answers) and the "json decode error" 500 (the mock raised a plain `ValueError`; a real `requests` response gives 502). The "string tags" case in `truth_checklist.py tags` is also a harness bug.

## Tests (area 6)

- **The autouse `default_fidelity_review` (`tests/conftest.py:111-139`) is honest but leaves a gap.** It answers "all supported" only when the test's Gemini is available, otherwise "unavailable", which matches the app. But the real judge runs inside the pipeline in only 4 tests (`GeminiAllowanceTests`, `tests/test_v3_integration_paths.py:374-452`, the only user of the `real_fidelity_review` marker), and only one of those gets a "reviewed" answer, all supported. `tests/test_v3_integration_pipeline.py` builds review items directly in its `Reviewer` stub (lines 69-97), bypassing `fidelity_judge._judge` and the span check. So no test sends a real-judge rejection, a downgraded span or an incomplete answer through the real gate to a verdict. I ran those by hand and they work (`PIPE\p2_leak.py`, `PIPE\p4_after_review.py`, `PIPE\p5_budget.py`). Add 4-5 pipeline tests with only `httpx.post` faked: hackers title rejected, description rejected, one item omitted, a span not in the script, second review refused by the budget. `PIPE\h.py` is a ready harness for that (class `FakeGemini`).
- **Weakened assertion:** `tests/test_quote_short_contract.py`, `test_a_quote_only_fallback_passes_and_notes_that_every_title_is_the_quote` (was `test_a_quote_only_fallback_is_yellow_not_red`): `assertEqual(gate["verdict"], "YELLOW")` became `assertNotEqual(gate["verdict"], "RED")`. Pin the exact verdict.
- **Looks weak but follows a rule change:** `tests/test_phase2g1_gemini_reliability.py` now expects `WRITER_STAGE_VERDICT = "GREEN"` in 5 tests for a no-Gemini fallback. That is the writer-stage gate; the final verdict is YELLOW. The app saves it as `generation_trace.writer_quality_verdict: GREEN` beside `final_quality_verdict: YELLOW` (`PIPE\p10_misc.py`), which is worth a comment in the trace or a rename.
- **Deliberate changes, fine** (`git diff refs/backup/before-24dec-fix -- tests`, 16 files, +280/-143): `#shorts` last (many files), fixture tags gaining `yt`/`shorts`, whole-quote titles up to 100 characters, the Search/Browse labels, timing bases (`no_reliable_pattern`), Shorts ranked on window totals (`test_channel_learning.py`, `test_score_calibration.py`), tag score as a note (`test_phase4_generation_quality.py`), budgets 3+4=7 and reserve 4 (`test_ai_shorts_api.py`, `test_ai_shorts_seo.py`, `test_semantic_research.py`), the `YouTubeSafeCopyTests` injection point moved before the gate (`test_final_package.py`), `misleading_risk` "not checked" instead of "low" without a review.
- **New test files:** the 22 `tests/test_v3_*.py` files have 884 test functions; those I read assert concrete values. No assertion-free test found. I did not run the full suite; the tags sub-reviewer ran the four tag suites (148 passed, 186 subtests).

## Checked and found solid

- **Order of operations:** tags are confirmed, copy is made YouTube-safe, the rules gate runs, then one review, the final gate, packages and the re-judge of shipped lines. The live response and `GET /api/history/runs/{id}` differ in 0 fields for Creator, Ideas and AI Shorts, and the saved AI Shorts plan matches too (`PIPE\p6_routes.py`).
- **Rejected titles never return:** a rules-rejected "After Dark" and a model-rejected "Hackers" title appear only under `generation_quality.rejected_candidates`, `sections.accuracy.rejected` and the trace. They are absent from `title_variants`, packages, `title_optimization`, `ab_test_pack`, `multilang` and `upload_description` on `/analyze`, Ideas and Demand (`PIPE\p2_leak.py`, `PIPE\p6_routes.py`).
- **Copy after review:** a rejected description gives RED; an omitted item, a reasonless rejection, mis-numbered answers or junk give YELLOW `claims_not_verified`; a replaced thumbnail line is GREEN only when the replacement was itself read (`PIPE\p4_after_review.py`).
- **Gemini calls are bounded** (`PIPE\p1_calls.py`, `PIPE\p3_channel.py`, `PIPE\p6_routes.py`):

| path | calls observed |
|---|---|
| package stage, usual | 3 (writer, repair or improve, review) |
| package stage, review rejects every title | 4 (second review, once) |
| `/analyze` on the live DB copy | 6 of 12 (3 research) |
| AI Shorts | 6 of 7 |

- **Degrading honestly** (`PIPE\p1_calls.py`, `PIPE\p5_budget.py`): budget of 1, 2 or 3, a refused second review, HTTP 500s (2 attempts, then cooldown with 0 requests) and no key all give a package that is YELLOW with the reason named, never GREEN.
- **Languages** (`PIPE\p4_after_review.py` case 9): `auto`, `Auto `, `ENGLISH` and `hinglish` resolve to one `multilang` key carrying the final title and tags; no ungated language package exists (the writer is asked for the selected language only, `strategy_engine.py:147`).
- **Long video** (`PIPE\p7_more.py`): no `yt`/`shorts` tags, no `#shorts`, and a "#shorts" title is refused. The Chennai fixture's as-fact titles and description are refused and a script-only title ships.
- **Span check tolerance** (`PIPE\p9_span.py`): straight and curly apostrophes, case, "13 million" against "thirteen million", ellipsis joins and missing punctuation all verify; a reworded quote does not.
- **Target channel** (`PIPE\p3_channel.py`, `PIPE\p3b.py`, `PIPE\p8_disconnected.py`): another channel's package gets no learning, cohort, retention, audience activity or timing, on `/analyze` with the real `ResearchService` and after a disconnect. The spies show zero reads.
- **Tags (sub-reviewer):** `yt`, `shorts` once, last, score 0, as `platform_format`/`fixed` rows, never looked up or listed as rejected: selector, final check, sync, Creator (writer and fallback), AI Shorts (English, Tamil, Tanglish), with writer variants "YT", "Shorts", "#shorts", " yt ", "#YT", "yt shorts" (`TAGS\t1_fixed.py`, `t4_pipeline.py`, `t4d_aishorts.py`). They sit outside the 10-slot limit (14 candidates -> 10 subject + 2) and are never trimmed by the 450 budget or the gate's 500 check (500 passes, 501 drops a subject tag). `youtube_tag_length` matches guidance section 5 (`t5_length.py`). The match rule holds for accents, apostrophes, case, whitespace, hyphens, Tamil, Hindi, CJK, Cyrillic, "top 10" vs "top 100", word order, two extra words, substrings and empties (`t2_match.py`). Floor of three in the final check: 1, 2, 3 not-found all kept; 4 or 5 -> first three kept; order deterministic (`t3_confirm.py`). Idempotence: second and third passes give the same tags and evidence (`t6_idem.py`). Lookups: at most `FINAL_TAG_LOOKUP_LIMIT = 8` per package, capped by `search_suggest_max_queries`; 3 tags -> 3 queries, 10 -> 8, 30 -> 8; a second pass asks 0; cache hit on a fresh package (`t7_cache.py`). Fail-soft: 8 exception types, 25 junk return shapes, HTTP 429, HTML, `null`, partial answers -> `not_asked`, nothing dropped, no crash (`t8_fail.py`).
- **Timing (sub-reviewer):** false-positive rate of `build_upload_timing` on i.i.d. no-effect histories, called as `upload_timing_for_channel` calls it, 2,000 histories per cell (`TIME\sim_fpr.py`, output `TIME\sim_fpr.out`); the stated bar is adjusted two-sided p < 0.05 and a pass also needs z > 0, so the effective bound is 2.5%:

| views / upload hours | n=20 | n=46 | n=150 |
|---|---|---|---|
| lognormal / uniform | 0.05% | 2.65% | 2.80% |
| lognormal / live-like (70% in 21-24) | 0.80% | 2.30% | 1.60% |
| lognormal / two slots | 1.45% | 2.30% | 1.90% |
| live-like mixture / uniform | 0.05% | 1.95% | 2.30% |
| live-like mixture / live-like | 0.40% | 2.10% | 1.75% |
| live-like mixture / two slots | 1.95% | 2.05% | 2.15% |

  In all 36,000 results `personalized`, `basis`, slot, confidence and `today_recommendation` agreed with `pattern_status == "passed"`. Rank-sum p is never below the exact p without ties (8v8, 8v12, 8v37, 12v33, 23v23, 8v142, 31v14); tie correction right; all-identical values and an empty side return (1.0, 0.0); one huge outlier does not carry a slot (p=0.71); a slot needs 8 inside and 8 outside; Bonferroni runs over all eligible hour and day slots together (`TIME\stats_check.py`). No slot without a pass for: no history, None inputs, below the floor, `owned_history_applicable=False`, audience hint present, no completed first window, unknown coverage, unknown format (`TIME\branches.py`); `strategy_layer.py:126` is the only place a timing confidence label is produced. Hours and weekdays are bucketed in the creator's zone; a naive timestamp is read as UTC; views per covered day is not used for any Shorts comparison. `score_calibration.py`: Spearman matches an independent implementation with ties; no keep/retire below 10 videos (`TIME\calib_check.py`). `learning_engine.py`: every block is labelled a wording heuristic with `performance_evidence: False`.
- **Live DB today** (`TIME\live_timing.py`, `TIME\live_recompute.py`): `basis: no_reliable_pattern, personalized: false, confidence: NONE, Any day / Any time, today_recommendation: "", pattern_status: no_slot_separates`, 45 Shorts, 3 slots tested (Tuesday 12v33 p 0.990; Wednesday 9v36 p 0.921; 9 PM-12 AM 31v14 z -1.165 p 0.244, adjusted 0.732); exact permutation p-values 0.98990, 0.92227, 0.24741 agree. Long-form `not_enough_history`. Learning at 24h `pattern_found: False` (n=39). Opportunity Score `no_clear_relationship`, rho +0.042, n=34, "recalibrate".
- **Video check (sub-reviewer):** 100 fuzzed URLs only ever yield `[A-Za-z0-9_-]{11}`; refused: `youtube.com.evil.com`, `evilyoutube.com`, `youtube.com@evil.com`, `?u=` embeds, `javascript:`, `file:`, lookalike hosts, 10- and 12-character ids, CRLF, NUL, 1 MB inputs; non-string JSON gives 422 (`VID\fuzz_url.py`). No SSRF: only fixed googleapis URLs with the 11-character id; cache key is the id alone. Quota: 4 units on the happy path, 2 for a one-video channel, 1 for not found. Envelopes: 429 `quota_exhausted` with `details.resets_at`; 429 `rate_limit_exceeded` with `details.retry_after_seconds: 60`; no key 503; 403/5xx/timeout/HTML 502 with no key in the message (`VID\route_check.py`). Failures are not cached; not-found and partial reports are cached 5 minutes; `cached` is truthful. Malformed video records give 200 with honest "unknown" findings. 47.99 h is too early, 48.0 h is not; n = 0, 1, 2 comparisons say "too few". Apart from the items above, no sentence states a cause for low reach or promises an effect; house thresholds are labelled as the tool's own; the 100 / 5,000 / 500 / 60 limits, `#shorts` optional, tags minimal, links not clickable, the AI-disclosure rule and made-for-kids effects are stated correctly.

## Scratch scripts

- Mine, in `scratchpad\review2\pipeline\`: `h.py` (harness), `p1_calls.py`, `p2_leak.py`, `p3_channel.py`, `p3b.py`, `p4_after_review.py`, `p5_budget.py`, `p6_routes.py`, `p7_more.py`, `p8_disconnected.py`, `p9_span.py`, `p10_misc.py`, `v_learning.py`. `chan.db` and `chan_work.db` there are scratch copies of the live DB (p8 deletes the connection row in `chan_work.db`; p3 recopies it on each run).
- Tags: `scratchpad\review2\tags\` (`_setup.py`, `_patch.py`, `t1_fixed.py`, `t2_match.py`, `t3_confirm.py`, `t4_pipeline.py`, `t4b_floor.py`, `t4c_natural.py`, `t4d_aishorts.py`, `t4e_ai_zero.py`, `t5_length.py`, `t6_idem.py`, `t7_cache.py`, `t8_fail.py`, `t9_misc.py`, `t10_stale.py`, `t11_more.py`, `t12_hash.py`).
- Timing: `scratchpad\review2\timing\` (`stats_check.py`, `stats_check_lib.py`, `sim_fpr.py`, `sim_confounds.py`, `sim_trend_fix.py`, `sim_learning.py`, `calib_check.py`, `branches.py`, `joined_slot.py`, `more.py`, `live_timing.py`, `live_recompute.py`, `live_cov.py`, `live_cov2.py`, `live_history_run.py`, `live_stored.py`, `live_ideas.py`, `copy_db.py`; `live_copy.db`).
- Video check: `scratchpad\review2\videocheck\` (`common.py`, `fuzz_url.py`, `route_check.py`, `route_check2.py`, `truth_video.py`, `truth_checklist.py`, `firstline.py`).
