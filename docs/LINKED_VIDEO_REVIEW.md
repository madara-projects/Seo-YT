# Linked-video understanding and learning review

## Merge-readiness review — `8605e27`, 7 November 2026

**Recommendation: merge-ready. No merge-blocking finding remains in the reviewed branch.** The latest commit fixes the remaining exclusion-reason wording as well: History now distinguishes no connected channel, a different channel, unverified ownership, missing labels and an unfinished window. The earlier verified fixes for scope, capture coverage, historical attribution, cloud sync, retries and cross-video UI state remain in place.

After fetching origin, `origin/main` is an ancestor of this branch: **25 commits ahead, zero behind**, so merging against that fetched main has no divergent content conflicts.

Fresh validation on this head:

| Check | Result |
| --- | --- |
| Complete backend suite, isolated network-disabled container | **1,959 passed; 891 subtests passed**, 182.43 seconds |
| Complete frontend suite | **518 passed across 49 files**, 111.19 seconds |
| TypeScript compilation and Vite production build | Passed |
| Rebuilt entry bundle versus committed assets | Matching `index-DSqQndYx.js` |
| Backend eligibility/reason consistency | 7,200 isolated input combinations agreed |
| Source diff whitespace checks | Passed |

Only the existing Starlette/httpx deprecation, Google Python-version-support warning, and test-only frontend chart/React warnings appeared. No new test failure was observed.

No product source, configuration, deployed assets or live data were changed during this review. Build output and test logs are in ignored `runtime/creator-merge-audit-20261107/`. No push or merge was performed. The only uncommitted item is this review document, which will not be included in a merge unless committed.

This section supersedes older readiness decisions below while preserving their reproduction history.

## Final verification — `ce1ef5f`, 4 November 2026

**All push-blocking findings from this review are resolved. The branch is ready to push.** The final traffic-only recovery was verified using an actual backend report produced in a temporary database, then rendered through the History controls: completed metrics, `retry_exhausted=false`, `traffic_retry_exhausted=true`, retry button visible, and clicking it sends `{"retry_failed_windows":true}` to the correct endpoint. The recovery clears the flag and preserves the completed primary metrics. Empty/refused breakdowns do not offer that retry.

For this last small delta, independently reran **55 backend tests and 7 subtests**, **36 frontend controls/helper tests**, **3 additional integration checks**, and TypeScript: all passed. The prior full rerun at `a4a37bb` passed 1,956 backend tests/889 subtests and 515 frontend tests; the latest full-suite counts reported by the implementer are 1,958/891 and 517, respectively. This final verification used focused regression checks rather than repeating the full suite again.

Read-only live checks confirm app/database/cache healthy, real collection enabled, and the served `index-C0-E46QN.js` bundle matches the committed frontend. After fetching origin, `fix/linked-video-learning` is 23 commits ahead of `origin/main`, zero behind. No product/configuration/live-data changes, push or merge were performed during verification. This document remains uncommitted.

One previously documented non-blocking wording limitation remains: a link excluded because another channel is connected can be described as awaiting its 24h window. It does not bypass the corrected channel scope or affect the push recommendation. This approval covers the reviewed findings and tested paths; earlier hold recommendations below are historical and superseded.

Final reproduction artifacts: ignored `runtime/creator-audit-20261022/ui-traffic-final-fixture.json`, `ui-traffic-final.test.tsx`, and `ui-traffic-final.vitest.config.mjs`.

## Latest recheck — `a4a37bb`, 4 November 2026

The previous P1 cloud-sync and cross-video label-save defects are fixed. The legacy-tag attribution and stale retention-result defects are also fixed. Their original adversarial cases now behave correctly, including late asynchronous replies and A → B → A video switches. Cloud coverage/metadata round-trip without changing the learning rate, and unobserved legacy tags stay out of writer examples.

**One P2 integration issue remains: the new traffic recovery cannot be requested from History when only traffic has exhausted its attempts.** The backend forced refresh works, but the interface hides its retry control.

Actual isolated `linked_package_report` example:

```json
{"snapshot_window":"24h","snapshot_status":"complete","retry_exhausted":false,"traffic_status":"failed","traffic_attempt_count":5}
```

`hasExhaustedWindows` at `frontend/src/lib/linkedVideoFormat.ts:242` checks only `retry_exhausted`. `LinkedVideoRefresh` at `frontend/src/components/history/LinkedVideoControls.tsx:50` therefore hides **Retry failed windows**. The remaining **Refresh data** button sends no retry flag. In the matching service fixture, an ordinary backfill plan is empty while the forced plan contains the recoverable traffic window.

Reproduced end to end with a temporary database and mocked frontend requests: retry button absent, request body absent, `forced_retry_sent=false`. Calling the service with `force=True` makes one traffic request and successfully preserves the completed primary metrics. Expose traffic-specific manual retry eligibility in the report and include it in button visibility, with a regression using the real report shape. Automatic caps and permission-refusal gates should remain intact.

Latest validation:

- Full backend: **1,956 tests passed, 889 subtests passed**, 177.40 seconds; two existing dependency warnings.
- Full frontend: **515 tests passed across 49 files**, 115.32 seconds; existing test-only chart/React warnings.
- TypeScript and isolated production build passed. Generated entry hash matches the committed bundle: `index-BDyeioIo.js`.
- Focused cloud/provenance checks: 74 tests and 12 subtests passed. Traffic/retry checks: 53 tests and 5 subtests passed. Focused UI checks: 58 passed; six extra review probes include the remaining traffic-control reproduction.
- Read-only live status: app/database/cache healthy; collector enabled, dry-run false, no last error.
- After fetching origin, branch is 21 commits ahead of `origin/main`, zero behind. No push/merge or product/config/data changes were performed. This document remains uncommitted.

Recommendation: complete the traffic-only retry control before marking all review findings resolved. No remaining P1 blocker was found in this recheck. Earlier sections below preserve the review history and are superseded by this section where fixes are now verified.

Latest main logs/build: ignored `runtime/creator-linked-final-audit-20261104/`. Additional UI/traffic probes: ignored `runtime/creator-audit-20261022/ui-final-review.test.tsx` and `ui-traffic-retry-probe.py`.

## Integration recheck — 4 November 2026

Reviewed `fix/linked-video-learning` at `bb48131`, after fetching origin: 15 commits ahead of `origin/main`, zero behind. **Recommendation: hold push/merge approval until the five reproducible issues below are fixed.** Most original findings have substantial fixes, but the combined branch still loses historical evidence and can write labels to the wrong video.

### Remaining findings

1. **P1 — An open label editor can save video A's draft onto video B.** `frontend/src/components/history/LinkedVideoControls.tsx:106` initializes `opened`/`draft` once, while its save target follows the current report's link ID. Neither `LabelEditor` nor `CreatorBody` is keyed by the record. Reproduction: edit topic for link 5, rerender the mounted controls for link 6, then Save; the request is `PATCH /api/published-videos/6/comparable-metadata` with link 5's draft. Reset/key state by record identity, and guard asynchronous completion after context changes. The probe uses mocked fetch and changes no real labels.
2. **P1 — Cloud sync drops the new window coverage and captured metadata.** `win_engine/feedback/cloud_sync.py:398`/`:405` exports legacy snapshot fields only; restore at `:889`–`:918` also omits `covered_hours` and `metadata_json`/`uploaded_metadata`. An isolated round trip changed a snapshot's coverage from a stored 36 hours to a recomputed 45, changing 300 views from 200 to 160 views per covered day; captured title/tags were lost. Include these versioned fields in export/import and safely enrich compatible completed local rows without replacing established evidence.
3. **P2 — Legacy rows can still credit later tag edits to old views.** `win_engine/feedback/channel_learning.py:218`–`:220` treats an unchanged confirmed title as enough to return current tags under `assumed_unchanged`, despite no historical observation establishing those tags. The writer at `win_engine/llm/seo_writer.py:377` labels them “Actual uploaded tags” without disclosing the assumption. A synthetic leader's newly edited tag entered the prompt alongside 900 older views. Unknown historical tags should stay unknown; title assumptions also need explicit provenance in the prompt.
4. **P2 — Retention results remain visible after the linked video changes.** `frontend/src/hooks/useLearning.ts:52` keeps mutation data across link-ID changes, and `frontend/src/components/learning/LinkedVideoLearning.tsx:286` renders it. Probe: request link 5's result, rerender for link 6; the old video response remains, with no second request. Clear/key results by video and reject late responses for a previous identity. This was a late finding beyond the original nine-item list.
5. **P2 — The manual retry does not recover exhausted traffic-source backfills.** `win_engine/feedback/history_store.py:1808` excludes traffic attempts at five; `win_engine/integrations/youtube_channel.py:637` plans traffic backfill without the explicit force/retry flag. After five counted `analytics_rows_unusable` failures, a healthy `force=True` refresh made zero traffic queries and left the breakdown null. Keep the automatic cap, but allow a deliberate manual recovery attempt for auxiliary traffic. Ordinary transient transport failures correctly no longer spend attempts.

Minor remaining wording issue: `frontend/src/lib/linkedVideoFormat.ts:147` can blame an uncollected 24h window when a previously verified link is actually excluded because another channel is connected. Pass a specific exclusion reason instead of inferring it from ownership alone.

### What was verified

- Full backend rerun: **1,940 passed, 889 subtests passed**, zero test failures, 167.71 seconds. Starlette/httpx deprecation and Google Python-support warnings remain. These are the independently observed counts, rather than the earlier reported 1,930/882.
- Frontend: **511 tests passed across 49 files**, 100.76 seconds; existing test-only chart/React warnings were emitted. TypeScript check and a production build into an isolated review output directory passed. Product assets were not rewritten.
- Additional isolated probes reproduced both cross-record UI failures, cloud round-trip loss, legacy-tag attribution and exhausted traffic recovery. The UI reproduction tests intentionally assert that the bugs exist; their passing result is not a correctness approval.
- Live read-only status: application, database and cache healthy; collector enabled, dry-run false, no last error. Last reported run captured two windows and backfilled nine traffic breakdowns, with zero failed/traffic-failed counts.
- Unknown uploaded metadata is now preserved as null and rendered as unavailable; connected-channel scoping, separated traffic outcomes, privacy gating, explicit metrics retry, coverage storage and mixed-cohort display are present. The remaining issues above concern boundary cases or paths missed by those fixes.
- No product source, configuration, live data or cloud records were changed during this recheck. No push or merge was performed. This review document remains uncommitted.

Reproduction artifacts are under ignored `runtime/creator-audit-20261022/`: `ui-review-probe.test.tsx`, `ui-review.vitest.config.mjs`, `learning-rereview-probes.py`, `learning-rereview-run.sh`, `link-data-review-residuals.py`. Main validation logs are under ignored `runtime/creator-linked-recheck-audit-20261104/`.

## Original review (before the fixes)

Reviewed 4 November 2026, checkout `main` at `fc96174`.

## Assessment

The application has a real metadata and performance feedback loop. It verifies channel ownership, stores uploaded metadata and Analytics snapshots, compares package adoption, and can send leading historical examples into a later Gemini request. It does not watch linked footage, transcribe audio, read captions, inspect actual first frames, or determine why a video succeeded. Its next-generation learning is prompt context and deterministic comparisons, not model training.

The useful foundation needs corrections in collection recovery, channel isolation, comparison windows, eligibility reporting and user controls. Passing tests do not establish that these untested cases work.

## Review method and limits

Traced the linked-video workflow through API routes, YouTube integration, database migrations and stores, collector, evidence policy, generation, writer prompts, retention guidance, History, Channel, Dashboard and Audits. Read the live local SQLite database using `mode=ro`, selecting aggregates only. Exercised the existing backend suite in an isolated network-disabled container and focused frontend tests. Additional synthetic reproductions use temporary databases and mocked providers.

No source fixes, configuration changes, OAuth calls, paid generation, uploads, or cloud writes were performed. The observed database is local stored evidence, not a fresh verification against YouTube. `docker compose ps` showed no running project services during review.

## What the current local data says

| Stored evidence | Count |
| --- | ---: |
| Generated packages | 74 |
| Linked videos | 46 |
| Ownership-verified links | 46 |
| Verified links belonging to a different connected channel | 0 |
| Completed named 24h windows | 45 |
| Completed named 7d windows | 43 |
| Completed named 28d windows | 29 |
| Current display-only snapshots | 46 |
| English Shorts eligible for generation's 24h cohort | 38 |
| English Shorts eligible at 7d / 28d | 36 / 22 |
| Links with unknown comparable language | 6 |
| Links with unknown comparable duration and topic | 46 |

One 24h window is `failed_retryable`; none currently has exhausted its five attempts. Of 45 completed 24h windows, 20 contain a stored traffic breakdown. Missing breakdowns are not proof of failure: YouTube may refuse a report or return no rows, and older captures may predate the feature.

The newest stored performance capture is 31 October 2026 at 11:36 UTC. The collector is enabled in `.env` but `WIN_ENGINE_SNAPSHOT_COLLECTOR_DRY_RUN=true`. Dry-run computes a plan and returns before collecting. Starting the current configuration would not enable automatic capture.

The 38-video English Shorts cohort is large enough for the confidence policy, but its leading-three median is 1,315 versus 1,128 for the remaining videos: a 16.6% lead. `pattern_signal` requires ten videos and a 25% lead, so it returns `no_pattern`. Under the current rules this withholds leading video titles/tags from the next generation prompt. That is a deliberate heuristic, not a statistical demonstration that no useful pattern exists.

## Actual workflow

1. **Link and verify.** The creator associates a saved package with a YouTube video. The integration checks ownership through the connected channel. Missing ownership provenance prevents learning; public metadata alone does not grant ownership.
2. **Capture metadata.** Store uploaded title, description, tags, publication time, duration, language when available, thumbnail URLs, privacy/status and public counts. An oEmbed fallback supplies much less data.
3. **Compare package usage.** Compare the chosen package with uploaded metadata using text normalization, tag intersections and description word overlap. This measures adoption, not semantic equivalence or the cause of views.
4. **Collect outcomes.** Store current values for display and separate scheduled 24h, 7d and 28d evidence. Owner Analytics adds watch time, average duration/percentage viewed, engagement and subscribers; traffic-source queries are separate.
5. **Find eligible cohorts.** Verified ownership, known format/language, a completed named window and known views are required. Confidence labels change at 5, 10 and 20 samples. Winning examples have a further ten-sample/25%-margin gate.
6. **Generate again.** Creator generation reads a fixed 24h format/language cohort. When the stronger gate passes, the writer receives up to three leading titles, their views, average percentage viewed and up to six actual uploaded tags per example, plus a recommendation. Recent titles also provide repetition avoidance. This does not fine-tune Gemini or prove that any tag/title caused performance.
7. **Additional guidance.** Retention correlations group saved pre-publish heuristics against actual average percentage viewed. They are attached after writing and do not dynamically rewrite the generation rules. A retention-curve probe is fetched on demand and not stored or fed back into future writing. Upload timing uses a separate association with owned-video publication times/current performance. The exported `winning_patterns` field compares local generated-title scores, not published video success.

Sources: [link routes](../win_engine/api/routes.py), [YouTube integration](../win_engine/integrations/youtube_channel.py), [channel learning](../win_engine/feedback/channel_learning.py), [evidence policy](../win_engine/feedback/evidence_policy.py), [generation orchestration](../win_engine/generation/strategy_engine.py), [writer prompt](../win_engine/llm/seo_writer.py).

## Findings

### 1. High priority: learning is not isolated to the currently connected channel

`HistoryStore._VERIFIED_LINK_SQL` checks that a verified channel ID exists, but does not match it against the connected channel. `channel_learning.learning_summary` and retention learning likewise iterate all verified links. Disconnecting deletes the connection but leaves those verified links intact. The refresh service correctly refuses to refresh a foreign-channel link, so collection and learning enforce different boundaries.

Impact: switching channels, disconnecting, or importing old data can let the prior channel's performance influence the new channel's generation and confidence. This is a latent defect; the current database has no mismatched-owner links.

Fix direction: apply explicit channel scope consistently to cohort queries, leading examples, retention learning and title history. Preserve historical data while keeping disconnected/foreign evidence out of active-channel recommendations.

Locations: `history_store.py:77`, `history_store.py:496`, `history_store.py:2097`; `channel_learning.py:45`; `integrations/youtube_channel.py:226`.

### 2. High priority: named windows are calendar-date ranges, not exact elapsed windows

`reportable_window` returns the publication's Pacific date through the Pacific date at publication plus the nominal hours. Analytics dates include the whole named day. A nominal 24h request therefore normally includes two Pacific dates; 7d includes eight and 28d includes 29. The stored `age_hours` is still 24/168/672, and channel learning normalizes views using that nominal age.

Impact: a video published just after midnight can contribute nearly 48 hours of activity to a nominal 24h sample; a late-night publication contributes much closer to 24 hours. Comparing those totals as equal elapsed windows can distort baselines and leading examples. Exact hourly data cannot be recovered by simply changing the label.

Fix direction: define and expose a consistent calendar-day policy and its actual coverage; distinguish it from elapsed 24-hour evidence. Preserve publication-hour/coverage caveats in comparisons, and avoid treating mixed coverage as exact age normalization.

Locations: `history_store.py:2595`, `integrations/youtube_channel.py:432`, `integrations/youtube_channel.py:548`, `channel_learning.py:78`.

Official date semantics: [YouTube Analytics time dimensions](https://developers.google.com/youtube/analytics/dimensions). YouTube also warns that responses end at the last day for which all requested metrics are available: [query reference](https://developers.google.com/youtube/analytics/reference/reports/query). A fixed two-day lag is a readiness assumption, not proof of returned coverage.

### 3. Medium priority: failed windows can become permanently unreachable

After five empty/non-outage failed attempts, `snapshot_retry_allowed` returns false and collector planning skips the window. The service supports `force=True`, but ordinary refresh and audit routes do not expose a forced retry/reset. Transient transport outages correctly postpone without spending attempts; this finding concerns empty reports and counted failures.

Impact: a window that becomes available later cannot recover through normal application controls. Currently no local window is exhausted, so this is a reproduced recovery risk rather than an explanation for every missing sample.

Fix direction: expose an explicit retry action with bounded scheduling and visible failure state. Do not overwrite already completed evidence to recover an incomplete window.

Locations: `history_store.py:1692`, `history_store.py:1779`, `integrations/youtube_channel.py:438`, `api/routes.py:966`, `api/routes.py:1164`.

### 4. Medium priority: a temporary traffic-source failure is frozen into completed evidence

Traffic sources are queried while saving the completed primary window. A refused, failed or empty breakdown becomes null, while the primary snapshot remains complete. Later refreshes skip that completed window and never retry the auxiliary breakdown.

Impact: a one-time network failure can permanently remove the traffic-source context for that window. This weakens source-specific comparisons even when views/retention were captured correctly.

Fix direction: keep primary evidence immutable while giving auxiliary traffic collection its own retry/status lifecycle. Do not silently report permanent absence as temporary pending collection.

Locations: `integrations/youtube_channel.py:562`, `integrations/youtube_channel.py:643`; `history_store.py:1779`.

### 5. Medium priority: unavailable metadata becomes a false zero-use conclusion

The oEmbed fallback deliberately returns `description=None` and `tags=None`. `linked_package_report` changes these to empty values and then reports no matching tags, all generated tags missing and zero description overlap. History displays “0 of N generated tags are on the video.”

Impact: a missing API field is presented as evidence the creator did not use the package. Preserve an explicit unavailable state separately from an observed empty description/tag list.

Locations: `integrations/youtube_channel.py:366`, `history_store.py:1888`, `frontend/src/components/history/HistoryDetailParts.tsx:292`.

### 6. Medium priority: eligibility and personalization messages overstate what was used

Three boundaries disagree:

- Generation's evidence trace says `mature_evidence_used` whenever the cohort reaches five samples. It does not check that leading examples passed the ten-sample/margin gate, or that Gemini wrote the result. The current 38-video cohort has no leading pattern, so the status should distinguish available evidence from examples actually supplied/applied.
- Channel/Dashboard request an unfiltered cohort and label the aggregate as comparable evidence. Generation filters format and language. A mixed aggregate can show progress that does not apply to the current generation.
- A linked report's `diagnosis.learning_eligible` additionally requires known duration and topic. Generation eligibility requires only format/language. All 46 local links lack duration/topic labels, so that report flag can be false while their snapshots are used by generation.

Fix direction: use one shared eligibility contract, label the exact cohort/window, and record which example IDs/features were actually included in the writer request. Separate available, supplied and applied/fallback states.

Locations: `analysis/generation_quality.py:1874`, `llm/seo_writer.py:348`, `feedback/history_store.py:1913`, `feedback/history_store.py:2004`, `frontend/src/hooks/useHistory.ts:91`, `frontend/src/pages/Channel.tsx:185`.

### 7. Medium priority: users cannot repair exclusions or easily inspect diagnosis evidence

The API can edit comparable metadata, but the interface has no caller/control for it. Six current links have unknown language and are excluded. History shows current performance alongside a completed-window verdict without exposing enough baseline/window/eligibility detail. It also lacks a direct linked-video refresh action despite the README describing one.

There is a real indirect manual path: **Audits → Refresh** calls linked performance collection. Ordinary **Channel → Refresh analytics** updates channel/recent-upload snapshots and does not collect the linked named windows. This is a discoverability gap, not absence of every manual collection path.

Fix direction: show exclusion reasons, allow validated label correction, add direct History refresh/retry controls, and show the specific diagnosis window and peer count next to the verdict.

Locations: `api/routes.py:1007`, `api/routes.py:1164`, `frontend/src/components/history/HistoryDetailParts.tsx:214`, `frontend/src/components/history/HistoryDetailParts.tsx:311`, `frontend/src/hooks/useAudits.ts:40`.

### 8. Medium priority: private-to-public transitions can retain a pre-public evidence anchor

The refresh service can collect named windows for an owner-visible private video. Once any named window is complete, metadata updates stop correcting the link's publication anchor. If the video later becomes public, latest metadata can show the new public date while the stored link and snapshots retain the old upload date.

Reproduction: captured 24h evidence while private using an August 1 upload timestamp; later public metadata gave November 1. The link kept August 1 and the completed snapshot still covered July 31–August 1. That evidence can enter the public performance cohort under the wrong lifecycle anchor.

Fix direction: distinguish upload time, public publication time and pre-public observations. Keep pre-public history, but exclude it from public-window learning and explicitly rebuild the correct evidence lifecycle when appropriate.

Locations: `integrations/youtube_channel.py:489`, `feedback/history_store.py:1334`.

### 9. High priority: metadata edited later receives credit for an older performance window

Channel learning reads a completed historical snapshot, then pairs its views/retention with the latest uploaded title and tags on the link. It does not capture or resolve the metadata version that was active during the measured window. Audit/experiment records do not guard this writer path.

Reproduction: a leading video had 450 views under “Linked upload 10.” Updating only its uploaded title and tags changed the leader to “New title edited after the measured day” and `brand new tag after snapshot`. The 450 views and snapshot timestamp were unchanged, and the new tag appeared in the writer's historical-pattern context.

Impact: a title/tag added after the observation can be treated as part of the successful package. This is incorrect historical attribution even before considering whether metadata caused performance.

Fix direction: snapshot/version metadata alongside evidence; use only contemporaneous metadata or mark attribution unknown. Preserve edit times and avoid assigning the old outcome to a later edit.

Locations: `feedback/channel_learning.py:54`, `feedback/channel_learning.py:60`, `feedback/channel_learning.py:81`, `llm/seo_writer.py:365`.

## Limits of the learning design

- Generation uses format/language and fixed 24h evidence; topic, duration, traffic source and 7d/28d outcomes do not select the writer's leading-example cohort. A motivational quote and a heartbreak quote can share that cohort.
- The selected SEO output language is the generation filter. For videos whose spoken language differs from output language, applicability needs an explicit policy.
- No visual/audio comparison verifies that the published video actually used the supplied script, background or first-frame plan. Retention associations refer to saved creator context and heuristics.
- Average percentage viewed, views and engagement do not identify whether the cause was topic, edit, audience distribution, title or tags.
- The integration requests `views` but does not capture `engagedViews`. For Shorts these represent different behavior; reach and engagement should be distinguishable. See [YouTube's Analytics revision history](https://developers.google.com/youtube/analytics/revision_history).
- The app computes no measured CTR from its pre-publish title score. Native Studio test results are manually recorded, not run by this tool.

## Verification

- Full backend suite: **1,826 passed**, **803 subtests passed**, Python 3.11 test image, 131.59 seconds. Existing Starlette/httpx deprecation and Google Python-version-support warnings remain.
- Focused frontend suite: **50 passed across 5 files**, covering History, Channel, linked learning, History detail and History hooks. Existing zero-size JSDOM chart warnings remain.
- Synthetic channel-isolation reproduction: ten mature videos owned by `owner` still counted after connecting `new-owner`; the prompt included three old-channel leading examples. Disconnecting still left ten eligible samples.
- Synthetic personalization reproduction: five correct-owner samples produced no leading examples, while the trace still said `mature_evidence_used`.
- Synthetic recovery reproductions: after a traffic timeout the healthy next refresh made zero traffic queries; after five empty responses the healthy sixth refresh captured zero windows.
- Synthetic private/public reproduction: a completed private-video window prevented correcting the publication anchor when the video became public.
- Synthetic metadata reproduction: unavailable description/tags became 0.0% overlap, no matching tags and two allegedly missing tags, corresponding to the UI's “0 of 2” statement.
- Synthetic historical-attribution reproduction: editing current title/tags changed the leading example supplied to the writer while measured views and the historical snapshot timestamp remained unchanged.
- Review-only scripts are in ignored `runtime/creator-audit-20261022/`: `inspect-linked-state-20261104.py`, `learning-review-probes.py`, `learning-review-run.sh`, `link-data-review-probe.py`, `ui-review-probe.py`. They do not change product code.

## Recommended work order

1. Resolve collector operation deliberately: run the app, distinguish dry-run from collection, and make refresh/recovery easy to find. This review did not change settings or start services.
2. Fix channel scoping, historical metadata attribution and named-window semantics before trusting comparative learning.
3. Add missing-window/traffic recovery and unknown-metadata handling.
4. Unify eligibility/provenance and expose exclusions and actual prompt evidence.
5. Evaluate topic/duration/traffic-aware cohorts and engaged-view evidence without fabricating significance or promising more views.
