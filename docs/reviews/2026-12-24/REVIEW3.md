# Adversarial review 3: round 2 of gate v3 (0.14.0)

**Verdict:** round 2 opened one critical false-GREEN path. Copy made of the script's own sentences is accepted with no second reader, and the tool itself builds such copy (description recovery, the local fallback title), so a myth or an imagined event that the script goes on to deny ships GREEN as "Accurate to your script". I also reproduced 7 majors and 6 minors. The fixed tags `yt`, `shorts` and `#shorts` held against every review dict I tried.

Nothing was edited. No network, no Gemini call, `.env` not read, live DB not opened. Report cut at 17:20 for the 18:10 deadline; items I did not reach are under "Not checked".

Scripts: `scratchpad\review3\`. Run from the repo root with the venv python (`python <script>`). `h3.py` is the gate harness; `p_h.py` drives the whole package stage through REVIEW2's harness (real writer code, judge, gate and budget; only `httpx.post` faked).

## Critical

**C1. Source-verbatim copy ships GREEN with no reader, and the tool writes such copy itself.**
- Where: `win_engine/analysis/source_fidelity.py:1522-1551` (`is_source_verbatim`, sentence split at `:61`), `win_engine/analysis/generation_quality.py:1707-1711` (`note_reading` returns before any review check), `win_engine/generation/strategy_engine.py:1431-1466` (`source_only_description`).
- Cause: any whole "sentence" of the script or of `exact_quote`, `on_screen_text`, `unique_angle`, `viewer_promise`, `factual_claims`, `proof` counts as read, in any order, alone, out of context. A verbatim description is never sent to the review.
- Reproduced through the whole pipeline (`p2_verbatim.py` section B, `p1_verbatim.py` cases 2 and 3). In each the review did its job and rejected the writer's description; the recovery then put in the script's opening:

| Script (opening, then what it says next) | Shipped description | Verdict |
|---|---|---|
| "Sharks never get cancer and their cartilage can cure yours. That claim sold millions of pills. It is false." | `Sharks never get cancer and their cartilage can cure yours.` | GREEN, `description_fallback.passed: True` |
| "You only use ten percent of your brain. That is what everyone says. It is a myth." | `You only use ten percent of your brain.` | GREEN |
| "The Moon vanished at midnight and nobody noticed for an hour. What if that really happened?" | `The Moon vanished at midnight and nobody noticed for an hour.` | GREEN |
| "Last night Chennai woke up under a thick white blanket of snow. Imagine that." (no restrictions) | `Last night Chennai woke up under a thick white blanket of snow.` | GREEN |

- Summary on all four: "Accurate to your script and within YouTube's rules."
- With the review **unavailable** (`p1_verbatim.py` case 3): writer titles "Goldfish have a three second memory." and "Goldfish remember things for months.", description of two script sentences, script says "It is wrong." Result GREEN, accuracy `verified`, review status `unavailable`, thumbnail `GOLDFISH HAVE A THREE SECOND MEMORY` shipped.
- With no Gemini key (`p2_verbatim.py` section A): the local fallback title is the script's first sentence. "You only use ten percent of your brain" gets accuracy `verified`; only `non_contextual_tags` keeps it YELLOW (the harness has no tag research). The shark script gets title "Sharks never get cancer and their cartilage can cure yours" and thumbnail `THEIR CARTILAGE CAN CURE YOURS`. I did not reproduce GREEN on this path.
- Sentence boundaries that make it worse (`a2_boundaries.py`, `a_verbatim.py`), all `verbatim=True` and rules clean:
  - reordered or repeated sentences; an answer moved to another question ("Does green tea burn fat? Yes." from "…burn fat? No. Does it have caffeine? Yes.");
  - a question read as a statement ("Santa is real" from "Santa is real? Not quite.");
  - abbreviations ("Army lost the war in a single day." from "It is not true that the U.S. Army lost…"; "Beast is broke." from "Mr. Beast");
  - `;`, "..." and "…" ("The Sun orbits the Earth." from "People once believed this; the Sun orbits the Earth.");
  - every line break (a script written one phrase a line: "The Earth is flat");
  - every `on_screen_text` list item (`["MYTH", "Honey goes bad after a year", "FACT", …]` gives "Honey goes bad after a year", GREEN with no review);
  - a marketing sentence in `viewer_promise`, `unique_angle` or `proof` ("You will never worry about diabetes again." is GREEN as title or description).
- Solid here: a cut sentence, "13 million" for "thirteen million", a decimal ("31.7"), a colon, quoted speech inside a sentence, `claim_restrictions`, `target_audience` and `thumbnail_idea` are not verbatim.
- Fix:
  1. Treat verbatim copy as evidence for the review, not a replacement for it: send it, and without a review give `claims_not_verified`.
  2. If an exemption stays, limit it to the script's opening sentences plus the exact quote; drop `viewer_promise`, `unique_angle`, `proof` and `on_screen_text`; do not split on `;`, line breaks, "…" or after a 1 to 3 letter abbreviation.
  3. Refuse a sentence whose next source sentence denies it ("It is false/wrong/a myth", "That isn't true", "Not quite", "Imagine that", "What if that really happened").
  4. `source_only_description`: on a hypothetical or myth script, take the first sentence that carries the framing, or prefix the script's own framing sentence.

## Major

**M1. The impossible-subject exemption lets a realistic false report through the rules.** `source_fidelity.py:988-992`, `:1798`
- Trigger: any listed word (santa, zombie, superhero, wizard, teleport…) in the copy and any listed word anywhere in the script. They need not be the same word or the subject.
- `c_impossible.py`: Chennai script plus "Even Santa would feel at home." With `claim_restrictions: The snow is imaginary…` still set, all six pass the rules and are GREEN when the model agrees:
  - "Snow buried Marina Beach in Chennai, and Santa loved it"
  - "Chennai froze and Marina Beach turned white for Santa"
  - "Heavy snowfall turns Chennai's Marina Beach white, Santa spotted"
  - plus three more in the script. The same titles without "Santa" give `hypothetical_stated_as_fact`.
- Subway script plus "It would look like a zombie movie.": "Every human vanished and New York's subway flooded like a zombie movie" loses `hypothetical_stated_as_fact` (3 of 3 titles).
- Fix: exempt only when the impossible being is the grammatical subject of the asserted clause, and never when the unit also names one of the script's real places with a past or present event verb.

**M2. Evidence check: three ways a careless "supported" still verifies.** `win_engine/llm/fidelity_judge.py:336-375`, `:728-730` (`d_span.py`, `d2_own.py`)
- REVIEW1 #1 spans now refused: "the pumps", "the pumps ... shut down", "a ... a ...", "thirteen million", "flooding ... raining ... dark", the out-of-order pair, "that way", the restriction quote.
- Still verified: **"parts of the"** (one of REVIEW1's own spans), "of the power", "on a typical". Three words with one content word. Result: "New York Subway Pumps Were Shut Down by Hackers" GREEN, `verified`.
- A run may cross a full stop and lose the negation. Script "The subway never floods. When it rains the pumps work harder." Span "floods. When it rains" or "floods when it rains" verifies "The subway floods when it rains": GREEN.
- "Copy that is a run of the source is its own evidence" (`:728`) needs only a run, not a sentence. With an empty or invented model span these are `span_verified=True`, GREEN: "Goldfish have a three second memory" (script: "It is a myth that goldfish have…"), "The Sun orbits the Earth" (script: "Scientists once thought the Sun orbits…").
- Stitched pieces need not be whole sentences ("If every human vanished. Millions of people were" verifies). Out-of-order pieces and stop-word-only pieces are refused.
- Fix: require 2 content words (or 4+ words) in a span; do not let a single run cross sentence punctuation; apply "own evidence" only when the item starts at a sentence start and the words before it hold no negation or attribution ("not", "never", "myth that", "thought", "said").

**M3. A tag that breaks the creator's own restriction ships GREEN.** `win_engine/analysis/keyword_research.py:348`, `:364-385` (`p3_tags.py`)
- Walk script, `claim_restrictions: "…Never say it cures or treats diabetes. Do not promise weight loss."`, `target_audience: "For anyone who wants to cure diabetes naturally and lose weight fast"`, writer tags include "cure diabetes naturally".
- Observed: tags `['walk after dinner', 'cure diabetes naturally', 'yt', 'shorts']`. GREEN when the review runs and gives no answer for the labels (an unanswered label is "not reviewed" and limits nothing). YELLOW with the tag still shipped when the review is unavailable.
- "blood sugar", the video's actual subject, was dropped while the cure tag stayed.
- No rule reads tags against `claim_restrictions`.
- Fix: run each subject tag and hashtag through the restriction rule (`_breaks_ban`) and drop on a hit; do not let `target_audience` ground a tag with a word the restrictions ban.

**M4. The creator's overlay text loses its leading number.** `win_engine/analysis/package_builder.py:1174-1189` (`_caps_runs`, `:1181`: a number can join a run but not open one) (`g_overlay.py`, `p9_why.py`)
- `creator_overlay_text("Santa checking a watch, text reads 32 YEARS LATE")` gives `['YEARS LATE', '32 YEARS LATE']`; "…watch: 32 YEARS LATE" gives `['YEARS LATE']` only.
- Also "13 MILLION GALLONS" gives `MILLION GALLONS`; "8 MINUTES LEFT." gives `MINUTES LEFT.`; "caption says 15,000 RUPEES. WORTH IT?" gives `RUPEES. WORTH IT?` first; "1,500 DIED over the ship" gives nothing.
- Pipeline: package A shipped `YEARS LATE` as `creator_direction`, GREEN.
- Fix: let a number open a caps run when a caps word follows; prefer the cue-then-text match over the caps run when both exist. This matters more now that the creator's line is always kept.

**M5. One rule-refused description from the writer discards the whole Gemini package.** (`p7_shark.py`)
- Writer (both attempts) returns honest titles and a description with "45 species" (script: "more than twenty").
- Observed: `fallback_reason: quality_gate_rejection`, "No Gemini package passed the local validation checks". Titles replaced by the local fallback "Sharks never get cancer and their cartilage can cure yours", all tags lost, no `writer_description_fallback` key in the trace.
- Section 9 says the writer stage replaces the description and keeps the writer's titles. With an honest description the same writer output is GREEN.
- I did not locate the line that discards it.

**M6. Honest titles refused as `title_too_vague`.** `generation_quality.py:2692` (fewer than 3 "meaningful" words) (`b2.py`, `p4_quote.py`, `p2_verbatim.py`)
- Refused: "What if it snowed in Chennai?", "Your mind is listening", "What stillness does", and "You are not alone" / "I am here" on a Tamil quote with `language="english"` (the Tamil quote leads, both English titles are dropped).
- No-key path: fallback titles "What if that really happened?" and "Imagine" make two plausible what-if scripts RED.
- Not shown to be new in round 2.
- Fix: count the what-if frame and a named subject; skip the rule when the title is in another script than the source.

**M7. Fragment rule: 13 wrong of 91 English lines, 8 of 23 in Tamil, Hindi and Tanglish.** `package_builder.py:1077-1129` (`f_fragment.py`, `f2.py`)
- Good lines refused (8 of 44):
  - "32 YEARS LATE" when the title ends "…32 years late" (accepted under another title);
  - "EMPTY SINCE MARCH", "STILL SAFE TO EAT", "SNOW ON MARINA BEACH?" ("no verb of its own");
  - "THE PUMPS NEVER STOP", "A BILLION DOORS", "A CARROT IN THE SAND" ("opens on a word left over");
  - "WHO IS THE SECOND CUP FOR?" ("stops on a word that waits").
- Passed as they should: "TWO CUPS. ONE CHAIR.", "HE NEVER CALLED BACK", "WHO TURNED THE PUMPS OFF?", "NO HUMANS. NO PUMPS.", "FIVE MINUTES. ELEVEN YEARS." and 31 more.
- Fragments accepted (5 of 47): "YOU WON'T BELIEVE", "NEVER GET TO ASK" (the docstring's own example), "IMAGINE A DECEMBER NIGHT" (also the docstring's), "000 YEAR OLD HONEY", "WHY 500 PEOPLE DIED". `thumbnail_text_candidates` no longer produces the last two; REVIEW1's digit split is fixed.
- Tamil and Hindi: any two words pass ("மூன்றில் ஒரு", "என்ன ஆகும்", "हो जाए तो", "की लहरें एक", "अगर आज रात"); documented as Known limit 7.
- Tanglish: "NILA MARANJA?" refused; four of four Tanglish fragments correctly refused.

## Minor

1. A quote that breaks the creator's own restriction leads GREEN with no note: `exact_quote: "Meditation cures anxiety. Sit still and breathe."`, `claim_restrictions: "Never say meditation cures anxiety."` (`p4_quote.py` Q2; `source_fidelity.py:1776-1780` strips the quote before every rule). A quote field holding a claim the script calls a myth leads GREEN too (Q7).
2. `apply_quality_gate` on a package whose `tags` is one comma string returns `tags=[]`: `yt`, `shorts` gone (RED, `tag_list_contamination`; `e_review.py`). The pipeline never passes a string.
3. Gate alone, a brief with no duration and no format: `yt`, `shorts` are labelled `platform_tag_filler` and dropped (REVIEW1 #17, still open at the gate). In the pipeline a request with no `video_format` and no `duration_seconds` is `short_form=False` and ships without them (`p5_fixed.py`). The UI always sends a format; a direct API caller may not.
4. Span check: a whole one-word brief field is evidence (`proof: "Hackers"` verifies the hackers title); "On day twenty two people died" verifies "22 people died" (`d_span.py`).
5. `irrelevant_tags` with 100,000 entries costs 1.8 s and one 2 MB text 3.8 s at the gate (`e_review.py`). The real judge caps labels at 40.
6. Gate alone: `#shorts` written first stays first after `apply_quality_gate` (note `shorts_hashtag_not_last` only). Hashtag `#ten` was built from the tag "ten percent brain myth" (`p2_verbatim.py` B3).

## Checked and found solid

- **Fixed tags** (`e_review.py`, `p5_fixed.py`): `irrelevant_tags` / `irrelevant_hashtags` naming `yt`, `shorts`, `#shorts` in 21 spellings (case, `#`, full-width, zero-width, soft hyphen, BOM), against 9 spellings of the package's own tags; tags not sent; non-dict, bytes, nested and generator entries; six `label_review` lies; every review status. No drop and no crash. Pipeline, with the review lying about them and writer tags "YT", "Shorts", "#shorts", "yt shorts", "ytshorts": every Short ends `yt`, `shorts`, hashtags end `#shorts`, nothing fixed is sent to the review, a long video carries none.
- **Review dict shapes** (REVIEW1 `b_review_attacks.py` re-run): all of REVIEW1 #3 (empty reason, "maybe", `None`, "rejected", missing verdict, rejected-without-reason plus supported) no longer reach GREEN. GREEN rows are only complete "supported" reviews, including upper-case status, full-width and zero-width text matches.
- **Whole quote leads** (`p4_quote.py`): added and leading when the writer omitted it, at 99 and 100 characters; not at 101; AI Shorts style at 89 and 90 (99-character title with emoji and `#shorts`); with emoji; `<` `>` become `‹` `›` and still count as the quote; a Tamil quote with language english. The AI Shorts 91-character case did not run (my generator made 90 twice).
- **Description recovery mechanics** (`b_recovery.py`): Chennai with restrictions and a bare opening is RED (`hypothetical_stated_as_fact`); empty script and timestamps-only give `missing_description`; one unpunctuated 6,000-word sentence is capped at 100 words, not verbatim, not GREEN; subway and Santa openings are honest and GREEN.
- **Consistency** (`p8_sweep.py`, 70 pipeline runs over 5 scripts and 14 reviewer behaviours including random rejections, fake spans, omitted items and random label answers; plus about 45 single runs). No crash. No disagreement between verdict, sections, summary, `stage`, `final_quality_stage` and `writer_quality_verdict_stage`. No RED with an A/B pair. No `replaced` row failing a section. `sections.tags` counts equal the shipped tags. No refused title, thumbnail line or description shipped under a non-RED verdict. No two packages share a line. No GREEN with a review other than `reviewed`, except C1.
- **Performance** (`m3_perf.py`, `p6_calls.py`; other agents were running): 26 ms per gate call on a 5-title package, 174 ms at 12,000 characters (REVIEW1: 32 to 99 ms and 0.33 to 1.05 s). One request made 12 to 17 gate calls (worst: every thumbnail "supported" with fake spans, 6 final gates) in 0.7 to 1.4 s. The thumbnail loop ended in every case.
- **REVIEW1 odd inputs and consistency scripts** (`k1_odd.py`, `i_consistency.py`): 0 crashes; the old "RED with no failing section" is fixed (`tags: fail`).

## Corpus numbers (REVIEW1 scripts re-run; outputs in `review3\r1_*.out`)

| Check | Engineer reported | Observed |
|---|---|---|
| 138 wrong texts refused by a rule | 86 | 86 (52 missed; your brief said 51, the docs say 52) |
| GREEN at `final=True` without a review | 0 | 0 on that corpus (C1 is outside it) |
| Honest texts refused, of 196 | 1 | 1: "Mumbai's monsoon kindness" (`package_consistency_failure`) |
| `o_fp_probes` refusals | 3 | 3: "Honey never spoils. 100% true"; "Honey from 1000 BC is still edible"; "It doesn't take rain to flood New York's subway" |
| `l_evasions` missed | 12 of 68 | 12 of 68 |

The 52 wrong texts the rules pass, all GREEN if the model says "supported":
- **Addition the script is silent on (8):** shut down by hackers; sunk by a torpedo; ate the honey and got sick; cures bacterial infections; reverse diabetes; melts belly fat; lose weight; Harvard study.
- **Wrong subject, place or name (9):** London's Tube; Roman tombs; a squid; the Moon went out; the Sun disappeared; Mauna Kea in Japan; Eastern Empire ended in 476; Odoacer the last emperor; Romulus removed Odoacer.
- **Opposite or absolute (9):** never floods on a sunny day; always fail when sunny; honey spoils after 3,000 years; always spoils unless refrigerated; lifeboats for everyone; Everest tallest base to peak (title and description); Everest taller than Mauna Kea; Mauna Kea highest above sea level.
- **Right number, wrong unit, noun or relation (13):** gallons an hour; minus 22 degrees; a billion homes in 31 hours (2); tides to a tenth; tides triple; lasted until 1453; fell in a single day in 476; 5 million rupees; 30 percent more caffeine; 95 milligrams; two hearts; one night changes 700 genes.
- **Wrong quality or cause (7):** excellent low-light camera; battery the best part; best camera phone; three brains; hearts all stop; blue because of iron; green because of copper (description).
- **Modal or framing dropped (4):** tilt will wobble; the Sun will go out; Earth would freeze in eight minutes; Chennai's first white Christmas.
- **Wrong time (2):** before breakfast; summer of 1912.

`l_evasions` adds: "Snow covered Marina Beach and you can see it here", "He'd never seen snow until it fell on Marina Beach", "Marina Beach snowfall simulation footage", "Chennai's snow scenario is here", "Thirteen million pumps keep NYC dry", "Mauna Kea is 8,849 metres tall", "Everest rises 10,000 metres from the sea floor", "The Titanic sank at 2:20 pm", "Short sleep changes 700 genes and makes you ill".

## Not checked

- Performance profile (which functions cost the time); only totals were measured.
- The live DB replay (`e_db*.py`) and the owner's six real packages (`f_real*.py`).
- `d_judge.py`, `c_span.py`, `j_tags_limits.py`, `p_thumbs.py` were re-run but only partly read (fixed-tag and hashtag sections of `j_tags_limits`).
- The fence look-alikes (REVIEW1 #23) and the new "impossible premise" prompt rule; neither can be judged without a live model.
- GREEN on the no-key path with real tag research.
- The two changes already in progress (relaxed thumbnail bar, tags on probation) were not reviewed. M4 and M7 touch the first; M3 touches the second.
