# Board

Status: TODO, DOING, DONE, BLOCKED. Edited only by the orchestrator.

| ID | Ticket | Status | Depends on |
|---|---|---|---|
| R1 | Choose the live Arabic speech recogniser, with measurements on this laptop | DONE | - |
| R2 | Choose the handwriting imitation method, with a working experiment | DONE | - |
| R3 | Collect test speech and handwriting pages, define pass/fail measures | DONE, with gaps | - |
| D1 | Architecture and module interfaces | DONE (docs/ARCHITECTURE.md) | R1, R2, R3 |
| B1 | Speech service | DONE (misses the speed limits when the CPU is completely full) | D1 |
| B2 | Handwriting extraction (page to profile) | Ready to plug in; phone photos and unseen writers left | D1 |
| B3 | Handwriting renderer (text to ink) | Ready to plug in; likeness limit missed (0.289, limit 0.24) | D1 |
| B4 | App: server and web interface | DONE (real speech connected; handwriting still the stand-in) | D1 |
| I1 | Connect the real handwriting to the app, test the full flow with a real handwritten page | DONE, except the 500 ms limit missed on one clip (538 ms) | B2-B4 |
| T0 | Finish R3 gaps: run full legibility baseline and `check_transcripts.py` when the CPU is free; try both handwriting measures on generated writing | DOING | R1, R2 |
| T1 | Hard testing: speed, likeness, bad input, full flow in a browser | DOING (speech accuracy first) | B1-B4 |
| T2 | Independent review and fixes | DOING: all 20 fixes being re-checked by the reviewer | T1 |
| W1 | README and user guide | DONE (results to be added after the handwriting exam) | T2 |

## Orchestrator log

- 27 Dec, 21:15 review. **R1:** direction right, too slow. nemotron-320: 575 ms median, 791 ms 95th percentile
  (one clip, busy CPU). New target from the user: 200-300 ms. A correction pass cut word errors from 16.7% to 12.9% (FLEURS, 40 clips).
- 27 Dec, 21:15 review. **R2:** likeness strong on the two sheets checked; some letters come out wrong (kaf as lam, lost or stray dots,
  broken joins). R2 now works on letter correctness.
- CPU rule: R1 has priority while timing; R2 stays at 2 threads until told otherwise.
- 27 Dec. **R1:** user suggested TinyASR (30 MB Arabic pack, GPL-3.0). Publisher claims 5.0% word errors on Arabic FLEURS
  and live streaming; not tested by us yet. Moved to the front of R1's queue.
- 27 Dec, 22:16 review. **R1:** TinyASR leads. 3 long clips without pauses: 95% of words shown within 256 ms, 4.6% word errors live.
  8 FLEURS clips: 261 ms and 9.4%. Cost: the newest words change often, so the app marks them as unsettled.
- 27 Dec, 22:16 review. **R2:** 8 new writers: generated text ranked closest to the right writer for all 8 (of 37); live update about 6 ms.
  Faults left: crossed-out ink used as a letter, dropped letters (ta in "alkutub", final ya/alef maqsura).
- B4 started against the interfaces in docs/ARCHITECTURE.md, with stand-ins for speech and handwriting.
- 27 Dec, 22:30 review. TinyASR and the cut-and-join handwriting method are chosen. R1 stops testing losing models and moves to B1;
  R2 moves to B2 and B3. Open handwriting faults: lone waw floats above the line, ta missing in "alkutub", some final ya shapes.

## Open decisions for the user
- **Handwriting reader licence:** `rakansuliman/arabic-htr-small` states no licence. It is used to check letters while learning a
  handwriting. Before giving the app to anyone else: get permission, or replace the model.
- **TinyASR is GPL-3.0:** giving the app to others means sharing its source under the same licence.
- 27 Dec, 22:38 review. B1, B2, B3 and B4 all have code. TinyASR wrote nothing on silence, fan noise, hum, clicks or music;
  it did invent text from 12 people talking at once in the background (-40 dB). To be covered in T1.
- 27 Dec, 22:58 review. Real speech is connected in the app (final text 1-3 s after stop on a busy machine; target 700 ms; with R1's agent).
  The handwriting module draws writer 315 cleanly; two words missing from its sheet and 90-98 s setup are being checked.
- 27 Dec, 23:15. **Decision, B1:** only the last word waits 140 ms before it shows. Quiet laptop, end of word to screen: 86-97 ms median,
  334-355 ms 95th percentile (over the 300 ms goal, under the 500 ms limit), 22-26 changed words per 100 instead of 154-182.
  Stop to final text 257-294 ms. Live word errors 9.2-9.4%. Loaded numbers, Egyptian setting and memory check still open.
- 27 Dec. **B4 done.** Real speech in Firefox, word spoken to word visible: 134 ms median and 470 ms 95th percentile (no pauses, ink);
  71 and 495 ms (natural, standard font). Misses the 300 ms goal at the slow end, just inside the 500 ms limit. Real microphone not tested.
  Open: a full `uv run pytest` had failures nobody has identified yet; `test_busy_computer.py` failed on 2 CPU threads.
- T2 started early for the finished parts (khatt/server, web), since a review needs little CPU.
- 27 Dec, 23:30. **Busy laptop (load 18-24):** old speech build fell 54 s behind on a one-minute clip and finished 54.8 s after stop;
  the fixed build stayed about 0.4-0.6 s behind and finished in 1.1-1.4 s.
- 27 Dec, 23:38 review. **B1** nearly written up (memory, Egyptian and babble results still blank). With every CPU thread full, words take
  647 ms median and 1138 ms 95th percentile, final text 1.1-1.4 s: both limits missed, but the delay no longer grows.
  **B2/B3**, real module on 6 unseen writers: right writer ranked first for 5 of 6 (the sixth second), distance 0.24-0.36 against 0.19-0.25
  for real pages; two of them re-scored at 0.29 after a change. **T2:** 20 findings, 4 to fix first, with the app agent.
- 27 Dec. **B1 done.** Memory stable at 189-190 MB over 205 s. Egyptian 29.9% word errors; the ar-EG setting gives 28.9%, not worth offering.
  Background voices can still produce false words. Exam on R3's own clips started (T1a).

## Clean-up for the user to approve
- `models/speech/` holds about 12 GB; only `models/speech/tinyasr/` (50 MB) is needed.
- 27 Dec, 23:58 review. Handwriting from one or two pages looked at for writers 315, 52 and 296: likeness distance 0.32/0.30, 0.32/0.29,
  0.38/0.31 (one/two pages). Next: phone photos, three letter faults, freeze, then the handwriting exam. App agent on the smaller findings.
- 28 Dec, 00:20. **Speed with real speech and real ink in Firefox, quiet laptop:** continuous clip 136 ms median, 473 ms 95th percentile (one run);
  natural clip 90 and 538-539 ms. **The 500 ms limit is narrowly missed on the natural clip**, decided by 3 late words of 58.
  Final text after stop 434-442 ms. All words are 20-35 ms later than at 23:17, cause unknown: to check in a last quiet window.
- **T2:** all 20 findings fixed according to the app agent; not re-reviewed yet.

## Paused 28 Dec: usage limit reached. To continue, in this order
1. Read docs/tickets/T1.md, T2.md, B2.md and B3.md for where each agent stopped.
2. T2: finish re-checking the 20 fixes.
3. T1: finish the speech exam (evaluation/exam_speech.py); freeze khatt/handwriting/, then run evaluation/exam_handwriting.py.
4. Quiet machine, about 10 minutes: /tmp/claude-1000/s/659293091723/scratchpad/i1/compare.sh (lost after a reboot) for the 20-35 ms slowdown.
5. W1: README and user guide. Then ask the user about deleting the unused speech models (12 GB).
Not tested by anyone: real microphone, real phone photo, the suggested passage copied by hand.

## Resumed 28 Dec, 06:37
- Handwriting code changed up to 00:38 reviewed by the orchestrator: nothing suspicious, 92 handwriting tests pass. **Frozen for the exam.**
- Running: last speed comparison on the quiet laptop, and the re-check of the 20 fixes. Next: speech exam, then handwriting exam.
- **T2 re-check:** all 20 fixes confirmed; 6 new faults (21-26), none severe except 21 (dictation invisible if Start is pressed before the
  handwriting list loads). With the app agent.
- 28 Dec, 06:48. **Speed comparison, quiet laptop:** old and new page, old and new speech code, two runs each, natural clip, standard font:
  medians 64-75 ms, 95th percentile 492-515 ms in all four. No version is slower, so last night's extra 20-35 ms was not caused by these changes.
  Continuous clip with ink: 124 and 454 ms, final text 409 ms. The 500 ms limit sits inside the run-to-run spread on the natural clip:
  still counted as **not reliably met**.
- Speech exam and handwriting exam released to the testing agent; six new faults with the app agent.
- 28 Dec. **Speech exam, live text:** every accuracy limit met. Word errors: FLEURS 7.4% [3.8-12.2], Common Voice 6.7% [0.0-16.9] (limit 15%).
  Noise 15 dB +4.3 points, 5 dB +15.4; silence and noise 0 words; settled words changed 0 times in 89 clips.
  Dialect 20.6% (Najdi 13.5, Khaliji 25.3, Hijazi 28.1). Women scored worse in both sources, intervals overlap. Small sets.
- Findings 21-26 fixed according to the app agent (114 server and 39 browser tests); the orchestrator is testing them with the real parts.

## 28 Dec, after the exams
- Exams finished (T1): speech passes every limit; handwriting misses likeness (0.246, limit 0.24) and one bad input, whose crash is fixed.
- A page no longer needs its text: Khatt reads the photo itself (`read_layout` in `khatt/handwriting/learning.py`). Exams not repeated since.
- Live at murmurink.xyz through `deploy/`. Learning on that server ran out of memory: fixed with a small oneDNN cache and fewer threads.
- Open: a real phone photo and microphone, likeness limit, reader model without a licence.
- 28 Dec, in parallel: **H1** ruled notebook pages with vowel marks, and memory on large photos (handwriting agent, `khatt/handwriting/`);
  **A1** add pages to a saved handwriting (app agent, `khatt/server/`, `web/`). The orchestrator tests both together, commits and deploys.
- **A2** (app agent, after A1): wider page; "Page" menu with writing size, line spacing, paper, background, ink colour.
- The user asked: when H1, A1 and A2 are done and tested, commit, push to GitHub and deploy with `deploy/ship.sh` without asking again.
- **A1 done** (app agent: 139 server and 46 browser tests; real parts with the old handwriting code). Not yet repeated by the orchestrator. A2 in progress.
- H1 also gets: stray mark after و; more pages must not make a word worse.
- 28 Dec, 11:30. **H1, A1, A2 done and live.** Orchestrator's run on the combined code: 139 server, 110 handwriting, 27 speech tests, and the
  real upload flow in Firefox pass. Five 12-megapixel pages peak at 1.34 GB, so 8 such pages may still be too much for the server (1.8 GB).
  Left: short pieces of printed lines on some letters; likeness on unruled pages slightly worse (0.154 to 0.162).

## 28 Dec, afternoon: editing, layout, harakat, languages
The user approved this order: free editing, also while speaking; spoken layout commands and titles; harakat; English and Urdu in a
normal font. Correcting oneself while speaking comes last and is **not** in this round. Contract: end of docs/ARCHITECTURE.md.
- **E1** page agent: free editing, layout on the page, switches for the rest. **S1** speech and server agent: commands, languages, messages.
  **H2** harakat agent: the model and harakat in the writer's own hand. In progress, in parallel; the orchestrator tests, commits, deploys.
- **Changed by the user:** no spoken commands. Clear buttons on the page for new line, new paragraph and title instead, also while
  speaking. S1 removes its command code, E1 builds the buttons. The contract is updated.
- 28 Dec, 14:00. **E1, S1, H2 done.** Orchestrator's run on the combined code: 221 server, 32 speech, 212 handwriting and harakat, 172 page tests
  and 5 with real speech and handwriting in Firefox pass. Known miss, as before this round: 95th percentile 502 ms on the natural clip
  (limit 500; old page 518-525 ms on the same day). Harakat: about 1 word in 6 has a wrong mark in short phrases.
- **P1** (research): faster and smaller learning of a handwriting. Report will be docs/research/faster-learning.md.
- 28 Dec, 19:00. **P1 and P2 done**: learning with ONNX Runtime and rewritten page code. Three photos 28 s and 456 MB on the laptop (81 s, 814 MB
  before); one badly counted page from 62% to 11% misread letters. Quality otherwise level on average; two KHATT writers lose more letters
  (3.7 to 6.2%, 2.1 to 3.1%), accepted after looking at the pictures. Next possible step: a small reader of our own (docs/research/faster-learning.md).
- Urdu lines are shown in the normal font as a whole, and get no harakat. All tests of the combined code pass.

## 28 Dec, evening: context, own words, harakat after a pause
- **S2** harakat also for the last words when the speaker pauses, and sooner; server side of fixes. **W2** phrases and names from other languages
  ("Assalamu alaikum" in English), own word list. **F2** slips: unintended repeats and false starts. **E2** the page for all of it.
- **M2** research, released separately: a mixed mode that detects the language. It must not hold up the others.
- **L1** (stage A runs now in new files; stage B after S2 and E2 are released; plan: docs/tickets/L1-plan.md): accounts, **by invitation only** (the user's decision, 28 Dec).
  Proposed: the owner makes a one-time invitation link; whoever opens it chooses a name and password. A forgotten password is reset with a new link
  from the owner, so no e-mail is needed. Each account has its own handwritings, photos and word list, and can be deleted with everything in it.
  The handwriting already on the server moves to the owner's account. The app on a laptop stays without login. Needs a security review before release.
- **E2, added** (reported by the user): when harakat are switched on for text already on the page, the words turn to the normal font for 4-5 s.
  `web/word.js` shows the new text in the font when its picture is late (`INK_PATIENCE`), although the old ink could stay.
- **H3** (with L1 stage B; the user's proposal, 28 Dec): a saved handwriting is no longer changed. "Add pages" goes, and the page photos are dropped
  once the handwriting is saved: only what was learned stays (`ink.npz`, `profile.json`, 2.6 MB instead of 24 MB for five pages). More pages, or a
  better learning method later, mean uploading the photos again as a new handwriting. Photos stored already are deleted only with the user's OK.
  **OK from the user (28 Dec):** when H3 goes live, delete `page_1.png` to `page_5.png` of the handwriting `f63302256ec8` on the server, after checking
  that it still draws without them. Nothing else, and not the photos on the laptop.
- 28 Dec, 21:55. **F2 done**, accepted after trying 31 sentences of my own: no meant repeat was removed. Wrong sure fixes about 0.01 per 10,000 words
  (own reading, no native speaker). The recogniser drops most slips itself, and sometimes a meant word; that cannot be repaired afterwards.
  Weak: corrections and cut words were only tested on written examples.
- 28 Dec. **L1 stage A done** (docs/tickets/L1.md), not connected. Decided for stage B: one dictation at a time for the whole server; `Vary: Cookie` on ink;
  drop photos and page texts after learning; aiohttp at least 3.14; a learning job never discards somebody else's. Not part of the present release.
- **E3** (the user's wish, 28 Dec; released by itself right after the present release): phone layout. The page has only 52% of the height at 375x720.
  One slim bar at the bottom instead of four rows, the rest in a menu; while speaking only what is usable then.
- **D1** (the user's wish, 28 Dec, in parallel, new files only, released separately): speech and harakat in the user's own browser; drawing, learning
  and corrections stay on the server. First a test page that proves speed and quality, also on the user's phone; the server way stays as the fallback.
- 28 Dec, 22:15. **W2 sent back**: "al hamdulillah I am fine" lost its "I" in a sure fix (found by the orchestrator), and usual spellings were not found.
  Text repair alone puts right or suggests 18% of known phrases with unseen synthetic voices, and 10% are right already.
- **S3** (next update): tell the recogniser which phrases and own words to expect. Right or repaired: 43% instead of 28%. Needs a small engine patch.
- 28 Dec, 22:30. **E3 done** and put into the same release: the sheet has 84% of the height at 375x720 instead of 52%. Not tried on a real phone.
- 28 Dec, 22:45. **S2, W2, F2, E2, E3 accepted**, 1,082 tests pass together (186 of them for the accounts, which are not released yet). On two
  processors harakat come 1.6 s after a word (median) instead of 4.3 s, words as fast as before.
- 28 Dec, 22:50. **Released** (e577a54) and checked on the server with real and computer voices: harakat for the last word 1.1 s after speaking ends, final text
  0.4 to 0.6 s after Stop, a greeting corrected. The image before it is kept there as `khatt-khatt:before-fixes`. Open: one fix leaves a scrap ("him").
- Now running: L1 stage B with H3, S3, D1, M2, and W2 for the scrap.
- 28 Dec, 23:15. **W2** scrap fixed, waits for the next update with S3. The orchestrator advised invitations over approving requests; not decided anew by the user.
  Later idea: offline for daily use (speech, harakat, drawing, corrections on the device; learning once on the server); decided after the phone test of D1.

## Next release after the present tickets: Khatt on the user's own device (the user's decision, 28 Dec, 23:20)
- **Everything offline in the browser**: speech, harakat, corrections, drawing, and learning a handwriting too. No login needed, because nothing is on the server.
- Later, not now: a paid option to save one's writings on the server. Only that would need accounts.
- So L1 is finished and tested, stays switched off (`--accounts`), and is not released now; its security review waits until it is needed.
- Order: (1) D1 with the phone test, (2) drawing and corrections, (3) learning, the hardest: 450 to 550 MB and an 81 MB reader today, (4) installable, works
  offline, and a file to back up a handwriting, because browsers may delete their data.
- Must be solved before giving it to others: the reader's weights have no stated licence, and TinyASR is GPL.

## Decided on 28 Dec, late evening
- **V1** (running): the interface is designed first (docs/design/), three directions, then the best one is built without asking the user again. Building
  starts after L1 stage B, because both change web/. Released by itself.
- Language becomes a dropdown for many languages. In the offline release a language is downloaded when first chosen; only languages tested as good are listed.
- **Ready-made styles** (the user's wish): the handwriting dropdown also offers existing styles, for example Naskh, Ruqaa and Nastaliq, and a few
  English handwriting styles. They are fonts with a free licence (check each one), kept in the project, with no learning needed. Built with V1.
- **English handwriting** learned from the user's pages (Latin script; needs its own reading and drawing): agreed, after the offline release.
- **M2** also measures: the set language as the starting guess, with a switch only when another language is certain.
- The built-in phrase list (W2) stays as it is and does not grow.
- 28 Dec, 23:58. **V1 design done**, direction A "Sheet" accepted by the orchestrator (docs/design/README.md): one sheet on a dark green desk, one main
  button with the language in it, no red margin. Being built in a copy until L1 stage B is done with web/. To check first: real ink with harakat on 58 px lines.
