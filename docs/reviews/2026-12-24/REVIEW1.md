Scratch scripts for every reproduction below: `scratchpad\review1\` (run from the repo root with the venv python (`python <script>`); no network, DB opened read-only).

# Adversarial review 1: gate v3 (source_fidelity, generation_quality, fidelity_judge, seo_generator hand-off)

**Verdict:** I found no way to get GREEN for unchecked copy through the real judge → gate path, and no crash on realistic inputs. I did find 3 weaknesses that let a wrong model "supported" (or a non-judge caller) reach GREEN, 8 false-rejection defects (several on the owner's own approved copy), 1 thumbnail hand-off bug and a per-call cost problem. Nothing was edited. Timings are noisy because other agents were running on the machine.

Scratch scripts (run from the repo root with the venv python): `scratchpad\review1\` (`h.py` harness, `cases.py` 138 adversarial cases, `a_false_green.py`, `b_review_attacks.py`, `c_span.py`, `d_judge.py`, `e_db*.py`, `f_real*.py`, `g_honest.py`, `i_consistency.py`, `j_tags_limits.py`, `j2_quote_hashtags.py`, `k1_odd.py`, `l_evasions.py`, `m_perf.py`, `m2_perf_fix.py`, `n_redos.py`, `o_fp_probes.py`, `p_thumbs.py`).

## Findings, most severe first

No critical finding (nothing reproduced ships wrong copy as GREEN without a wrong model verdict, and nothing crashes a well-formed request).

### A. False GREEN direction

**1. MAJOR. The local evidence check accepts spans that prove nothing.** `win_engine/llm/fidelity_judge.py:218-232` (`span_in_source`, `_MIN_SPAN_CHARS = 6`)
- Reproduce with: `d_judge.py` (section 1), `c_span.py`.
- Input: subway script, title "New York Subway Pumps Were Shut Down by Hackers", fake model answer `verdict: supported` with each span below (`d_judge.py`).
- Observed: `span_verified=True`, gate GREEN, accuracy `verified`, for spans `"the pumps"`, `"the pumps ... shut down"`, `"a ... a ... a ... a ... a ... a"`, `"thirteen million"`.
- Also verified by `c_span.py`: `"flooding ... raining ... dark"`, `"isn't raining ... subway could start flooding"` (parts out of order), `"that way"`, `"parts of the"`.
- Expected: the prompt asks for 3 to 25 consecutive words and no ellipsis; the local check should hold it to that.
- Fix: require at least 3 words and one non-stop-word per span; reject ellipsis spans, or require each part to be 3+ words and in source order within one text.
- Caveat: a long real span next to a wrong "supported" would still pass; span checking cannot prove entailment.

**2. MAJOR. The model's own `concrete_claim: false` unlocks "supported" with no evidence.** `fidelity_judge.py:460-465` (`_is_concrete`), accepted by `generation_quality.py:1348` and marked `verified` near `:1806`
- Reproduce with: `d_judge.py` (section 1).
- Input: same title, answer `{"n":1,"verdict":"supported","source_span":"","concrete_claim":false}`.
- Observed: item kept `supported, span_verified=False`; gate GREEN, accuracy `verified`, summary "Accurate to your script…". With `concrete_claim` true, missing, `None`, `0` or `"false"` it is correctly downgraded to RED.
- Fix: decide concreteness locally (any content word of the item that is not in the source makes it concrete), or make a non-empty `accepted_without_evidence` for a title or description give accuracy `not_verified` (YELLOW).

**3. MAJOR (contract hardening; the current judge never emits these). The gate counts a review item with an unusable verdict as "read".** `generation_quality.py:1251-1264` (`_review_items`), `:1758-1765` (`unread`)
- Reproduce with: `b_review_attacks.py` (sections "verdict strings" and "duplicates").
- Input: `{"status":"reviewed","items":[{"kind":"title","text":BAD,"verdict":V,"reason":R}, <supported description>]}` (`b_review_attacks.py`).
- Observed GREEN + `verified` for: `V="contradicted", R=""`; `R="   "`; `V="maybe"`; `V=None`; `V="rejected"`; `V="false"`; verdict key missing; and duplicate (rejected with no reason + supported).
- Expected: `claims_not_verified` (YELLOW).
- Fix: an item counts as read only when its verdict is `supported`, or a rejecting verdict with a reason.

**4. MAJOR. A replacement thumbnail line that the re-judge refuses still ships (verdict YELLOW, not GREEN).** `win_engine/generation/seo_generator.py:671-689`
- Reproduce with: `p_thumbs.py`.
- `refused_lines` is read once at `:671`. After the re-judge at `:686` the second `build_packages` reuses the stale list.
- Reproduced by emulating lines 576-689 with the same functions and a stub review (`p_thumbs.py`), not by running `generate_seo_suggestions`: 8 of 64 runs shipped a line the gate's own warning names.
- Example (subway, creator idea "text reads SUBWAY FLOODED"): shipped `'SUBWAY FLOOD WITHOUT RAIN'`, gate still refuses it with `restricted_claim`.
- Fix: recompute `refused_lines` from the re-judged gate, rebuild, and fall back to `LAST_RESORT_THUMBNAIL_TEXT` if still refused.
- Related, in `package_builder.py:844` (not my target, but it feeds the gate): `thumbnail_text_candidates("Why 1,500 people died on the Titanic")` returns `['WHY 500 PEOPLE DIED', '500 PEOPLE DIED', …]`; `"Why 3,000 year old honey…"` returns `'000 YEAR OLD HONEY'`; `"4.2 years at light speed"` gives `'2 YEARS'`. Digits are split at `,` and `.`, which makes false numbers.

**5. MAJOR (defence in depth). The rules miss whole classes; every one is YELLOW without a review, and GREEN only if the model also misses.** 138 cases (`a_false_green.py`): rules refused 61, passed 77; 0 GREEN at `final=True` without a review; all 77 GREEN with a stub "supported" review. Classes from `l_evasions.py`:
- Reproduce with: `a_false_green.py` (uses `cases.py`; saved output in `a_out.txt`), `l_evasions.py`.
- **Creator restrictions the parser cannot read** (`source_fidelity.py:750-779`). `_read_restrictions` returns nothing for "Never say it cures or treats diabetes." (contains " or "), "Never say guaranteed." (under 3 words), "Do not promise weight loss.", "Keep might.", "Never say green tea burns fat or causes weight loss.". So "A ten minute walk after dinner cures diabetes", "Green tea burns fat while you sleep" and "…50 lakh, guaranteed" get no `restricted_claim`. Fix: split on "or", allow 1 to 2 word bans, read `promise|claim|imply`.
- **One marker word anywhere frames the whole text** (`:664`, `_framed_units`). Missed on the Chennai script: "Without warning, snow buried Marina Beach", "Snow fell on Marina Beach in May", "What if I told you it really snowed in Chennai last week", "Snow in Chennai? Yes, it happened", "If you missed it: snow fell on Marina Beach"; description "Can you believe it? Snow fell on Marina Beach… Chennai froze."
- **Missed with no marker at all:** "The day Chennai froze", "When Marina Beach turned white", "Chennai wakes up to a white Marina Beach", description "Marina Beach turned white this Christmas. Imagine that." (the docstring at `_framed_units` says this last shape is refused).
- **Recency only on hypothetical sources** (`:1086`). On timeless facts these pass: "Found yesterday: 3,000 year old honey…", "Scientists confirm honey never spoils", "Archaeologists just found…".
- **Numbers matched without unit or noun** (`:451`, `:488-515`). Pass: "13 million litres", "NYC subway pumps remove 13 gallons a day", "13 million people ride the NYC subway", "Mount Everest is 8,849 feet tall", "not know for 8 hours" (script: minutes), "15,000 dollar phone", "charges in 33 minutes with a 70 watt charger" (swapped), "The Titanic sank on 15 April 1921" (year exempt), "an octopus has nine hearts" (words up to 12 skipped; "9 hearts" is caught).

### B. False rejections

**6. MAJOR. `factual_contradictions` rejects the creator's own stated fact.** `generation_quality.py:3027` and `:3206`
- Reproduce with: `f_real2.py` (real spec + UPLOAD.md), `g_honest.py` (santa and titanic rows).
- Input: real `santa-32-years` spec with its human-approved UPLOAD.md description (`f_real2.py`).
- Observed RED: `The description says "1000000000 second" where the source says "1 second".` and `The description says "7 year" where the source says "32 year".` plus `low_description_usefulness`.
- Cause 1: `_CLAIM_CLAUSE_RE` splits "31.7" at the decimal point. Cause 2: a unit may hold only the script's values, so "1 billion seconds" collides with "one second at each door". Cause 3: the brief's `factual_claims` (which contains this very sentence) is not part of `source`.
- Also "sank in under three hours" for "about two hours and forty minutes" gives `"3 hour" where the source says "2 hour"`.
- Fix: do not split between digits; compare against script + `factual_claims`; flag only when the same noun phrase carries a different value.

**7. MAJOR. `number_not_in_source` treats any digit in a description as a claim.** `source_fidelity.py:488-515`
- Reproduce with: `f_real.py`, `f_real2.py` (real packages), `o_fp_probes.py` (first two sections).
- Three of the owner's real approved descriptions (chennai-snow, humans-disappeared, santa) are RED as written: `(not in the script: 4.0)` from "Voice made with Pocket TTS by Kyutai, CC BY 4.0". With that line removed, chennai and subway are GREEN.
- Same for "SIL OFL 1.1", "Blender 4.2", "22 August 2013, page 4", "iPhone 15 … 4K", a phone number, "18+". Titles: "explained in 30 seconds", "in 28 seconds" (the brief's own `duration_seconds`), "1 minute history".
- The pipeline's own description carries no credits today, so this bites when a credit or the length is in the brief or the writer adds one.
- Fix: skip sentences that are credits or licences (`CC BY`, `licen[cs]e`, `font|music|voice|piano:`, `source:`), version-like `\d\.\d` after a name, and "in N seconds/minutes" equal to or near `duration_seconds`.

**8. MAJOR. Quote paraphrases refused on saved runs** (`e_db_detail.py`, read-only DB).
- Reproduce with: `e_db_gate.py` (counts), `e_db_detail.py reversed_quote_meaning title_not_source_specific` (rows with quotes).
- `reversed_quote_meaning` (`generation_quality.py:521`): run 35, quote "don't blame the clown… ask yourself why you keep visiting the circus", refuses "Why do you keep visiting the circus?" and "Stop blaming the clown for acting like a clown". Run 46 refuses "Are you letting them cross the line a second time?".
- `title_not_source_specific` (`:2061`) refuses 16 zero-overlap paraphrases, such as "The hardest person to forgive is yourself" (run 15) and "The quiet power of consistent daily progress." (runs 68/70, quote "Small steps every day can lead to big changes.").
- Fix: treat "stop X-ing" as "don't X" and a question formed from the quote's own clause as not reversed; send zero-overlap titles to the model review instead of refusing them.

**9. MAJOR. `setting_contradicts_source` false positives.** `source_fidelity.py:531-551`, `_setting_conflicts`
- Reproduce with: `g_honest.py` (harbin row), `o_fp_probes.py` (section "setting words used innocently").
- Script "In winter, Harbin… By spring, it all melts." refuses "A city made of ice that melts every spring" and "This ice city melts in spring" (`the script does not support: spring`): the mention pattern lacks "by/until/come spring".
- Subway script refuses "What if humans vanished overnight? NYC's subway could flood", "If humans vanished tonight, …" and "Watch this before you sleep tonight: …" (`night`).
- Fix: widen the season mention patterns; do not read `tonight|overnight` inside the if-clause or a call to action as the event's setting.

**10. MAJOR. `hypothetical_stated_as_fact` counts unit and filler words as premise events.** `source_fidelity.py:905-921`, `:1040`
- Reproduce with: `g_honest.py` (sun row), `o_fp_probes.py` (section "sun real facts").
- Sun script has events `['minut','now','right','second']`. "Sunlight takes 8 minutes and 20 seconds to reach Earth" and "Why sunlight takes 8 minutes 20 seconds to reach us" are refused, although the script states this as real fact. "The Sun's light takes 8 minutes to reach us" passes.
- Fix: drop `_UNIT_WORDS`, "now" and "right" from `events`.

**11. MAJOR. Thumbnail numbers with a space are unreadable to the rules.** `source_fidelity.py:276` (`_NUMBER_TOKEN_RE`)
- Reproduce with: `p_thumbs.py`.
- "3 000 YEAR OLD HONEY", "1 500 PEOPLE DIED", "15 000 RUPEE PHONE" give `number_not_in_source` (`000`; `1, 500`; `15, 000`).
- Because package_builder writes commas as spaces, 6 of my 28 honest English packages ended YELLOW `thumbnail_text_rejected` with a correct line (honey, phone, everest, sip, titanic, voyager).
- Fix: read `\d{1,3}(?: \d{3})+` as one number, and keep the comma in package_builder.

**12. MAJOR. `#whatif` is dropped as `hashtag_fragment`.** `generation_quality.py:1022`, `:1654`
- Reproduce with: `f_real.py` (humans-disappeared), `j_tags_limits.py` (last section), `j2_quote_hashtags.py`, `e_db_detail.py hashtag_not_in_source` (runs 5 and 72).
- On the owner's real humans-disappeared package (`#shorts #whatif #newyork`) the output hashtags are `['#shorts', '#newyork']` with "A hashtag is a label, not a piece of a sentence: #whatif". Same on the Chennai and Santa scripts.
- Also flagged as fragments when their words sit in the copy: `#didyouknow`, `#howitworks`, `#onthisday`, `#youarenotalone`, `#iamenough`, `#thisisus`, `#whoami`, `#foryou`.
- `#newyear`, `#selfworth`, `#marinabeach`, `#newyork`, `#christmas`, `#sadquotes`, `#newyearseve` (quote Short) were fine. `#itsokay` for "It's okay" and `#newyearseve` on a non-quote Short are `hashtag_not_in_source` (apostrophe handling).
- On quote Shorts `#CarlJung` (run 72) and `#SettingBoundaries` (run 5) are dropped with the false message "must name something in the title, description or script".
- Fix: an allowlist of established genre labels checked before `hashtag_fragment`; fold `'s`; a truthful message for the quote-Short rule.

**13. MAJOR. Tamil script, English copy, `language="english"`, no English brief field gives RED.** `generation_quality.py:2061` and the `source_overlap_supported` arguments
- Reproduce with: `g_honest.py` (row `tamil-src-english-copy`), `e_db_one.py 90 91` (the saved runs that pass).
- Tamil Moon script with title "What if the Moon disappeared tonight?" returns `title_not_source_specific`, `description_not_source_specific`, `low_description_usefulness`.
- Saved runs 90/91 pass only because their brief has English `unique_angle`/`viewer_promise`.
- Fix: decide overlap support from the script's own alphabet, not only the requested language; report "not measured".

### D. Performance

**14. MAJOR. The gate costs 32 to 99 ms per call on a realistic 5-title package and 0.33 to 1.05 s at the 12,000-character script limit.**
- Reproduce with: `m_perf.py` (timing and cProfile), `m2_perf_fix.py` (memoisation comparison), `n_redos.py` (restriction scaling), `k_odd_perf.py` (last section, regex probes).
- Measured over 200 and 100 calls (`m_perf.py`, `m2_perf_fix.py`); the spread is machine load.
- cProfile: `text_tokens.normalize_unicode` is called about 566 times per gate call and takes about 57% of the time; `_source_words`, `_claim_words` and `_meaningful_words(source)` re-normalise the whole script for every title.
- Memoising `normalize_unicode` for `str` (scratch monkeypatch, identical gate output) gave 32.3 → 15.7 ms and 328 → 120 ms.
- Fix: `lru_cache` or an ASCII fast path, and compute the source word sets once per call.
- No catastrophic regex found in 31 probes across 13 entry points. One quadratic: `claim_restrictions = "is imaginary " * 1200` takes 2.7 s (`source_fidelity.py:773`, `:793`); the schema's 1,000-character cap keeps it under about 50 ms.

### C. Consistency and smaller points (minor)

15. RED with no failing section: a Short missing `yt`/`shorts` gives verdict RED but `format: pass`, `accuracy: not_verified`, `tags: warn` (5,120 of 18,320 results, all this case). `generation_quality.py:1523`, `:1830`. Fix: tags status `fail`, or count it in `_format_section`. Reproduce with: `i_consistency.py`.
16. The gate never checks that `yt`/`shorts` are last: tags `['yt','shorts',…]` or in the middle are GREEN with no note, and `apply_quality_gate` de-duplication keeps the first copy (output `['yt', …, 'shorts']`). Only `seo_generator._fixed_tags_last` restores the order. Reproduce with: `j_tags_limits.py` (section "fixed tags yt/shorts").
17. A Short is recognised only by a numeric `duration_seconds` or a format. `duration_seconds: "38 seconds"` or no duration gives `required_shorts_tags_checked=False`, and `yt`/`shorts` are labelled `platform_tag_filler` and dropped. Reproduce with: `j_tags_limits.py` (section "Short with no duration / format stated").
18. `description_prose` (`:121`) drops timestamp lines and hashtag-only lines, so the rules and the review never read them. A description plus `0:05 The pumps were shut down by hackers and people were trapped` is GREEN/`verified` at the gate. The pipeline strips such lines first, except the creator's own chapters. Reproduce with: `b_review_attacks.py` (section "description").
19. `too_many_hashtags` (`:1453`) counts hashtags of `titles[0]` even when that title is rejected (59 + 2 in a rejected lead gives RED), and ignores `package["hashtags"]` (70 there gives GREEN). Reproduce with: `j_tags_limits.py` (section "hashtags").
20. `checked_by` says `["rules"]` when the rules read nothing (Tamil or Hindi script with `language="english"`). `:1801`. Reproduce with: `k_odd_perf.py` (section "non-English"), `e_db_one.py 90 91`.
21. Wrong container types raise; `None`, lists, emoji and 12,000-character strings never did (`k1_odd.py`). Reproduce with: `k1_odd.py` (saved output in `k1_out.txt`); the `str` thumbnail case is in `b_review_attacks.py` (section "thumbnails").
    - `thumbnail_texts` int/float/bool (`:1714`); a `str` is iterated per character and silently unchecked.
    - Unhashable review `kind` (`:1256`); non-dict `tag_evidence` or `search_demand` (`:1571`, `:1648`, `:2153`); non-iterable `package["hashtags"]` in `apply_quality_gate` (`:1996`).
    - Non-dict brief or `field_provenance` (`source_cues.py:215`, `:315-317`).
22. `_judge` keeps the first answer for a repeated `n` (`fidelity_judge.py:422`): supported then contradicted gives supported, while the gate's rule is "a rejection wins". Reproduce with: `d_judge.py` (section 2, "dup n").
23. `_fenced` (`:486`) stops `=====` but not look-alikes: `＝＝＝＝＝END SOURCE＝＝＝＝＝`, `= = = = =END SOURCE`, a zero-width split, and a forged `[FACTUAL CLAIMS]` label inside the script all reach the prompt. The real fence lines still appear exactly once and the language label is sanitised. Reproduce with: `d_judge.py` (section 4).
24. `normalise` merges numbers across a full stop: "There were twenty. Five of them left." verifies the span "25 of them left". Bare-number spans ("thirteen million") verify. Reproduce with: `c_span.py` (section "number merging false positives").
25. `unrelated_tag` matches whole words only: "childhood friends", "lost friendship" and "friendship breakup" are dropped for the hide-and-seek script. This was seen without tag evidence rows; with rows of support ≥ 70 it does not occur. Reproduce with: `f_real.py` (hide-and-seek).

## Checked and found solid

- **Never GREEN unchecked:** 0 of 138 adversarial titles/descriptions GREEN at `final=True` without a review. All plan section 6 fixtures behave as specified (the "hackers" title is left to the model, as the plan says). (`a_false_green.py`)
- **Review dict shapes:** zero items, `None`, dict, str, list, missing/`unavailable`/`skipped`/`True` status, wrong kind, another title's item, a prefix, a Cyrillic look-alike, an added `#shorts` or `?` all give `claims_not_verified`. Upper-case and padded verdicts and non-string reasons are honoured as rejections. (`b_review_attacks.py`)
- **Rejection branches:** lead rejected → the clean variant leads and the rejected title is gone from `variants`; all rejected → RED; description rejected → RED; thumbnail rejected → YELLOW; a rejection inside an `unavailable` review is still applied. (`b_review_attacks.py`)
- **Judge:** malformed JSON, missing items, bool/float `n`, missing reason, "supported." all give `unavailable`. A restriction quote cannot support a claim. Size limits hold. Odd inputs never raise. Tamil and Hindi spans verify. (`d_judge.py`, `d_judge5.py`, `c_span.py`)
- **Consistency:** over 18,320 results through gate, `enforce_quality_target`, `finalize_gate` and `refresh_verdict_text`, verdict / `status` / `passed` / `final_seo_quality.verdict` / summary / `rules_version` never disagreed apart from item 15. (`i_consistency.py`)
- **Fixed tags:** a missing `yt` or `shorts` is a RED issue; they are never dropped by the 500-character budget (output 482 characters with both kept), duplicates, provenance or filler rules, and never penalised; `YT`/`#Shorts` are recognised. `required_shorts_tags_checked` is true on 104 of 105 saved runs; the other is not a Short. (`j_tags_limits.py`, `e_db_gate.py`)
- **Hashtags:** 60 pass, 61 RED. `#shorts` not last is information only. (`j_tags_limits.py`)
- **Fidelity rules on real data:** 423 saved titles and 105 descriptions gave 5 hits, all correct (runs 96 and 98). On 150 honest titles and 46 descriptions over 32 scripts the fidelity rules wrongly refused 3 titles and 1 description (items 9, 10 and 6's "under three hours" paraphrase). (`e_db.py`, `g_honest.py`)
- **Non-English:** Tamil, Tanglish and Hindi never crash and are never GREEN without a review. (`k_odd_perf.py`, `g_honest.py`)
