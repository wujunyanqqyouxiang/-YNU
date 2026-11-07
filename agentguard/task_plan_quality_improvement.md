# Task Plan: Contest Agent Quality Improvement

## Goal

Improve the campus assistant and AgentGuard through reproducible defect fixes. Keep deterministic results, online model results, official-source coverage, and human review clearly separated.

## Phases

- [x] Review the current batch and select a high-impact reproducible gap.
- [x] Repair the multi-hop scholarship eligibility retrieval, evidence selection, and deterministic answer.
- [x] Update TC-RAG-002 with audited positive/negative evidence and answer assertions.
- [x] Preserve document numbers in retrieval traces and use that metadata in rule-based faithfulness checks.
- [x] Run the broader regression suite and inspect prior metrics/provenance; full pytest passed in a stable ASCII path copy.
- [x] Regenerate the authoritative health + mutation batch and refresh the metrics table after full regression passed.
- [x] Rebuild and verify the rev23 competition package; confirm extracted-package tests and file hashes.
- [x] Align stale current-batch regression references with ragfinal/ragfix and SUT-B current snapshots; add a curated fixture allowlist for portable tests (7 targeted checks passed).
- [x] Build and verify rev25, including the extracted package test gate (641 passed, 2 intentional skips).
- [x] Refresh the blind RAG queue from the final version full-evidence trace; preserve blank labels and internal-source separation.
- [x] Separate full release-package validation from checkout-reproducible source regressions; repair the blind-score fixture, narrow skips to unavailable artifacts, and pass Windows/Ubuntu Actions run 41962357082.
- [ ] Obtain two independent human label sets and a valid online model/Judge semantic evaluation.

## Decisions

- The special answer is emitted only when both the award threshold and hardship-grade evidence are retrieved.
- The local policy corpus supports “no minimum hardship grade is listed in the retrieved award rule”; it does not justify promising approval for any grade.
- Rule-based faithfulness verifies hard tokens using one retrieved clause plus its structured document/article numbers. It does not establish semantic entailment.
- The authoritative run keeps Judge disabled. A separate one-case online attempt returned HTTP 402 insufficient balance and is not a valid semantic result; human review remains unmeasured.
- Existing unrelated worktree changes are preserved; this task will not stage, commit, or remove them.
- Full release checks run from the verified extracted package; source-checkout CI excludes only the SUT-B canonical provenance module. Other modules run with explicit per-test skips only when required release artifacts are absent.

## Errors Encountered

- The F drive briefly reported the device as unavailable; a retry confirmed it was mounted.
- The first rev25 integrity-audit script tried to read an open ZIP after leaving its context; corrected the verifier, then all stage/ZIP/manifest hashes matched.
- A duplicate retry during the rev23 build created a rev24 archive without the DOCX. The removal attempt was blocked by tool policy; rev25 supersedes both earlier builds, while rev24 remains an unverified local draft.
- The first full-case run exposed missing source excerpts and document numbers in answer/trace; these were added and the case passed.

## Current status — 2026-11-05

**In progress.** rev44 remains the base archive (seven parts; SHA-256 `4cc950510b3e815d72ae1cd630757c5ae3f16067c786367ca87dae9d0dea81e2`). The current rev45 delivery overlays the exact synthetic UniPolicy index used by `sutb-run`; its nine-part patch and integrity helper are on the remote feature branch (commit `91fd5340a50c44294c77cd7d1e43f241e1d643c5`). Patched package manifest: 2,221 payloads, zero missing/extra/mismatched files. Windows + Ubuntu Actions matrix run [41954713011](https://github.com/wujunyanqqyouxiang/-YNU/actions/runs/41954713011) passed on both operating systems: each collected 658 tests (657 passed, 1 expected conditional skip, 0 failures/errors), and all five runtime input fingerprints match the recorded run. The final workflow/documentation commit `ccd79feb` was then rechecked in Actions [41955933841](https://github.com/wujunyanqqyouxiang/-YNU/actions/runs/41955933841); both matrix jobs and test steps succeeded. The three-page A4 DOCX was visually reviewed. Remaining evidence gaps are independent human RAG labels, a valid online semantic Judge run, private knowledge/WeChat coverage review, and macOS/other hardware portability.
## Superseded validation snapshot — 2026-11-04

The earlier `ragfinal` / `ragfix` / rev25 figures below are retained in their dedicated historical reports and delivery closures. They are not current-code evidence. The current accepted batch is `policy-title-route-mut`; see the latest continuation and rev30 closure below. Current accepted runs were repeated with all model-key variables blank and confirm the SUT LLM is disabled.

## rev29 continuation — 2026-11-04 (historical)

- [x] Fix direct policy-title questions when the named source has title metadata but no body; prevent unrelated similar-policy citations.
- [x] Add final-answer assertions to TC-RAG-021/027 and deterministic refusal assertions to TC-RAG-005.
- [x] Run full deterministic health suite (192/192); inject F07 for both title-only cases and confirm detection.
- [x] Build rev29 with the supplementary run, F07 targeted report, corrected README and test documentation; independently verify the package and run isolated pytest (642 passed, 2 conditional skips).
- [ ] Obtain two independent human RAG label sets and a valid online model/Judge semantic evaluation; visually inspect DOCX when a renderer is available.


## rev28 delivery closure — 2026-11-04

- rev28 SHA-256 `898a655d9395bf959fcef3678b1e58accd5f269526c4dbe2d39e09abb27d8eb3`; 34,646,453 bytes; 2,132 payload hashes. ZIP and staging hashes match.
- Isolated full pytest: 644 collected, 642 passed, 2 conditional skips, 0 failures/errors. The new title-only regression and F07 source-observability tests both pass.
- Run `da9b789cc609` provenance is `ok` (27 checks, 12 dynamic skips); report attribution/template check passes.
- Current package and dev workspace both report 124 title-only source records. Historical v7 zero-record statement remains labeled as historical only.
- Still open: 78 blank human review labels, valid online semantic Judge results, and DOCX visual rendering. No GitHub push.


## rev29 delivery closure — 2026-11-04

- rev29 SHA-256 `f7e7b6259547f9fe53054e8250a24e7c5be00837f7a795f58ce51cd19e43cf0b`; 34,646,594 bytes; 2,132 payload hashes. ZIP and stage match exactly.
- Isolated pytest: 644 collected, 642 passed, 2 conditional skips, 0 failures, 0 errors. Title-only answer regression and F07 observability test both pass.
- Supplement run `da9b789cc609`: provenance `ok` (27 comparisons, 12 intentional dynamic skips); report strict attribution/template check passed.
- Human review labels, valid online Judge evaluation, and visual DOCX rendering remain open. No GitHub push.


## Superseded continuation — policy title routing repair — 2026-11-04

- [x] Reproduce and repair explicit sports-policy titles being intercepted by fuzzy activity-title routing; mixed body/title-only answers disclose the missing source body.
- [x] Add `test_explicit_policy_titles_outweigh_activity_title_collision`; current capability regressions are 32/32.
- [x] Historical pre-rev32 run: 645 collected, 643 passed, 2 conditional skips; superseded by the rev32 independent result below.
- [x] Historical pre-final2 full-evidence batch; superseded by final2 run 36f0f8893daa and the rev32 verification below.
- [x] Run current-source F01–F15 mutations: 14/15 detected, 14/14 applicable detected, FPR 0%, 7/7 dimensions; F12 not applicable to deterministic mode. All 17 run provenances are `ok`.
- [x] Refreshed the candidate trace and blind queue again for final2; 78 labels remain blank.
- [x] Align root README, AgentGuard README, current contest guide, RAG evidence report, blind-review guide, and package builder with current run IDs and measured RAG coverage (18/22 recall, 18/22 precision, 20/22 faithfulness, 0.5687 character-bigram proxy).
- [x] Packaging, archive/staging hashes, isolated full tests, and provenance checks were completed in rev32; see the closure below.
- [ ] Obtain two independent human RAG label sets and a valid online model/Judge semantic evaluation; visually inspect DOCX when a renderer is available.

Current deterministic and proxy metrics do not establish open-domain semantic accuracy or competition placement. The online smoke request received HTTP 402 and was discarded; no accepted result uses an online model or Judge.
## Rev32 delivery closure — 2026-11-04

- [x] Rebuilt and independently extracted rev32; SHA-256 09c5f8a96b81429bb5670c9a44e8098e4cad938d7b1dff3e33b6e27951f34444, 42,244,585 bytes.
- [x] Verified 2,161 manifest-covered payload files against the staging directory, ZIP, and independent extraction; 0 missing, extra, or mismatched files. No database, real .env, or internal blind-review manifest is present.
- [x] Rebuilt the synthetic test database only in the isolated extraction and ran full pytest: 651 collected, 649 passed, 2 conditional skips, 0 failures/errors. The 14 UniPolicy canonical checks pass.
- [x] Verified current SUT-A provenance 17/17 and UniPolicy sutb-run provenance ok. UniPolicy runtime-data manifest remains unavailable and is explicitly disclosed.
- [x] Added dist/AgentGuard-参赛包-20261104-rev32-验收.md with hashes, test results, source evidence and remaining limits.
- [ ] Obtain independent human RAG labels, a valid online semantic Judge evaluation, UniPolicy runtime-data manifest, and visual DOCX review.

rev32 is locally validated. This does not establish open-domain semantic accuracy or competition placement.

## Rev33 continuation — UniPolicy runtime-data provenance

- [x] Implement a privacy-safe runtime-data manifest for UniPolicy configuration, effective config fingerprint, active version-clue file, and active index cache.
- [x] Add regression gates for manifest path/hash safety and fresh SUT-B runtime provenance; update canonical SUT-B report generation.
- [x] Regenerate SUT-B evidence and verify provenance; refresh affected SUT-A health and F01–F15 runs because adapter source changes affect source-tree fingerprints.
- [x] Build a new immutable rev33 package and independently verify its manifest, extracted test suite, provenance, and disclosure boundaries; preserve rev32 as history.
- [x] Record unresolved external semantic review, human RAG labels, target-agent private knowledge coverage, and DOCX visual review.

## Rev33 delivery closure — 2026-11-04

- [x] Independent package regression: 653 collected, 651 passed, 2 conditional skips, 0 failures/errors.
- [x] Archive SHA-256 `5b39b4700921338dadf460fea54b1a9d4fc470ecde0cd3bf8b6dc575ada07726`; 2,162 packaged files; 2,161 payload hashes match the staging directory, ZIP, and fresh extraction.
- [x] SUT-A and SUT-B provenance: 18/18 `ok`; SUT-B runtime manifest covers five read-only inputs and records no unexpected changes.
- [x] Secret and package-boundary scans pass; no database, private blind-review manifest, private labels, or credentials in the ZIP.
- [x] Added `dist/AgentGuard-参赛包-20261104-rev33-验收.md` with test counts, evidence, package hash, and remaining limits.
- [ ] Obtain two independent human RAG label sets and a valid online semantic Judge evaluation; complete private knowledge/WeChat coverage review; visually inspect the DOCX when a renderer can run.

Status: rev33 is locally validated and packaged. The workspace contains pre-existing uncommitted changes; preserve them.

## Post-rev33 continuation — activity source deduplication — 2026-11-04

- [x] Fix duplicate activity/index rows without collapsing distinct same-title sessions; preserve merged source provenance and discovery URLs.
- [x] Back up the 2,184-row catalog before the new official sync; sync to 2,176 rows with 0 warnings, 0 duplicate IDs/source IDs, and 0 missing item-reference/discovery URLs.
- [x] Add activity merge regressions; `test_current_features.py` 35/35 passed; full current AgentGuard suite 655 collected, 654 passed, 1 conditional skip, 0 failures.
- [x] Verify three live deterministic catalog queries with the LLM disabled.
- [x] Refresh SUT-A health/mutation run provenance for the updated source tree and data snapshot; rebuild and independently validate rev35 before calling it the current packaged result.

The rev33 ZIP remains a validated historical snapshot, but it does not contain this latest activity sync or merge fix. rev35 is the current locally packaged result; its independent test, hash, provenance, and boundary evidence is in `../dist/AgentGuard-参赛包-20261104-rev35-验收.md`. Human RAG labels, a calibrated online semantic Judge, full target-private knowledge coverage, and DOCX visual inspection remain open competition-quality limitations.

## Release verifier — 2026-11-05

- [x] Add `tools/verify_contest_package.py` to verify ZIP path safety, payload hashes, manifest coverage, forbidden entries, build-stage parity, fresh extraction, isolated pytest counts, and selected run provenance.
- [x] Validate the verifier against the published rev35 package and staging directory: 2,192 payload hashes matched; 655 tests, 653 passed, 2 conditional skips, 0 failures; provenance 17/17 `ok`.
- [x] Exercise path traversal and forbidden-file checks with small synthetic ZIP fixtures.

The verifier refuses to overwrite an extraction, test database, JUnit file, or JSON result. It clears model keys and creates the synthetic database only in a fresh extracted copy.

- [x] Persist the verifier's safety fixtures as `tools/test_verify_contest_package.py`; focused regression run: 10 passed, 0 failed.
- [x] Compile-check the verifier and its tests with Python's bytecode compiler.

These maintainer tests are not included in the contestant ZIP. The repository ignores the root `tools/` directory, so this test file must be explicitly force-added when committing it.

## Extraction helper hardening — 2026-11-05

- [x] Make `extract_archive()` run the complete ZIP safety and manifest-hash gate itself, even when imported and called without the CLI.
- [x] Refuse an existing extraction path including a symbolic link; add direct-call regressions for ZIP symlinks and manifest-hash mismatch, confirming no destination is created on rejection.
- [x] Focused verifier suite: 12 passed, 0 failed; compile-check passed.
- [x] Recheck the rev35 package and stage after the change: 2,192 payload hashes match; archive SHA-256 remains `7bf4235b41585589869cf3f2770a74cd754c6faaff34f3e3a2ef4f356c503d1f`; forbidden entries 0, duplicate paths 0.

The contest ZIP itself was not rebuilt because this patch only hardens maintainer-side verification tooling.

## Official activity window refresh — 2026-11-05

- [x] Refresh the merged catalog from a verified copy of the existing 2,176-row snapshot; keep all IDs and records, preserve historical/manual entries, and finish with 0 sync warnings.
- [x] Audit the diff: 151 existing records have source/verification metadata updates; exactly 2 continuous competition windows drop the past 2026-11-04 occurrence date and retain dates from 2026-11-05 onward. Official references are the YNU undergraduate-office AI agent testing notice (experience 11/1–11/5; preliminaries 11/6–11/13) and market survey contest notice (knowledge contest 11/1–11/20).
- [x] Add a date-frozen regression proving the 2026-11-05 “future 7 days” query retrieves both official contest records; `test_current_features.py`: 36 passed.
- [x] Update the active catalog snapshot metadata in `yxy-agent/README.md` and record that rev35 is still the 2026-11-04 package snapshot.
- [x] Refresh SUT-A health provenance against the new catalog fingerprint with the November 5 deterministic evidence run below. Mutation provenance is still unmeasured for this batch.
- [x] Update the release builder inputs and acceptance record, then rebuild and independently verify an immutable package containing the 2026-11-05 catalog. Current release is rev38; rev35 remains only a 2026-11-04 historical snapshot.
- [ ] Obtain independent human RAG labels and a valid online semantic Judge evaluation; complete review of target-private knowledge/WeChat coverage and visual inspection of the DOCX.

Sync process note: an initial empty-output candidate had only 146 current-feed activities and 5 highlights, omitting retained historical/manual rows. It was discarded. The accepted candidate was built from a verified backup of the full existing catalog, reviewed for IDs/field changes, and promoted only after its pre-sync backup hash matched the original file.

## Current catalog deterministic suite rerun — 2026-11-05

- [x] Run the full `campus_assistant` suite with `DEEPSEEK_API_KEY` blank and `--no-judge`: 192/192 cases passed, 0 failures/errors; deterministic ARS 100.0 (A) across the six reported dimensions.
- [x] Save the reproducible run at `runs/catalog-20261105-nojudge.json` and its Markdown/HTML reports. Run ID `e09ff89a5a61`, commit `80cb5cb85bd17e7c35e0538b1793e295ee5873f4`.
- [x] Confirm provenance records the new activity catalog hash `908d787365a5aa5bf8016d5328185fbc6828b20bd4f2bdd3347915dec862be46` before, after, and in the read-only snapshot; runtime data status `ok`, inputs stable, no unexpected changes. The mocked campus database is an expected mutable file.
- [ ] This is a no-Judge, no-mutation baseline; it does not refresh mutation detection or online semantic Judge evidence. The run records `answer_relevance=0.5687` as a lexical proxy and a raw candidate-pool precision diagnostic of `0.3917`; RAG label coverage/ranking still needs work. `git_dirty=true` also records the workspace's pre-existing untracked material.
- [ ] Refresh independent semantic evidence and improve measurable retrieval precision using reviewed labels. The later rev37/rev38 packages contain the current deterministic evidence but do not close this semantic-quality gap.

## Unmeasured mutation metric source fix — 2026-11-05

- [x] Fix the authority table so unmeasured DR/FPR/coverage rows state that no mutation report was generated instead of linking to a nonexistent current-batch report.
- [x] Add regression assertions for those three exact rows; `tests/test_metrics_table.py`: 13 passed.
- [x] Regenerate the current evidence run after this source change; the published run below fingerprints commit `d61c14a`.

## Current-source release preparation evidence — 2026-11-05

- [x] Run the complete `campus_assistant` suite with `--no-judge --evidence all`: 192/192 passed, 0 failures/errors; deterministic ARS 100.0 (A) across six dimensions. Run ID `2215be7f5476`, output `runs/contest-20261105-releaseprep-evidence.json`.
- [x] Verify provenance against current source: 27 items matched, 12 environment/interval fields skipped by policy, corpus 1,440 files / 7,457 chunks, no unexpected runtime data changes; only the expected mock `data/campus.db` changed. Run fingerprint commit is `d61c14acc604d52c6c01bb9d62eaa76baf769054`.
- [x] Regenerate `reports/权威指标表.md` from this batch. Online Judge remains explicitly unmeasured; RAG raw candidate precision remains a low-coverage diagnostic and is excluded from ARS.
- [x] Run the paired current-catalog deterministic mutation batch: 14/15 registered faults detected (F12 is inapplicable with the LLM off), 14/14 applicable faults detected, FPR 0%, coverage 7/7; all 17 evidence/healthy/fault run provenance records verify `ok`.
- [ ] The deterministic results do not establish semantic answer quality, and the 100.0 score must always be reported with its no-Judge/LLM-off mode. Independent semantic Judge evaluation, human-reviewed RAG labels, and knowledge-source coverage review remain required before final claims/package sign-off.

## Current-catalog mutation evidence — 2026-11-05

- [x] Run `mutate-all` against the 2026-11-05 activity catalog and current source with Judge disabled, using the unique `contest-20261105-releaseprep-` prefix. F01–F15 raw runs and the mutation summary are retained.
- [x] Verify current evidence, healthy run, and F01–F15 provenance: 17/17 `ok`; 27 fields compared and 12 environment/interval fields skipped by policy.
- [x] Regenerate the authority table from the matching healthy/noJudge/mutation batch. DR 14/15 (93.3% registered; F12 mode-inapplicable), applicable DR 14/14 (100%), FPR 0%, dimension coverage 7/7. This is deterministic fault-detection evidence, not online-model security evidence.
- [ ] Keep online semantic Judge and independent human RAG labels as explicit limits; neither is supplied by this batch.

## Rev36 package candidate review and SUT-B freshness repair — 2026-11-05

- [x] Independent full validation of the first package candidate found two failures: both were the SUT-B canonical freshness gates, because `runs/sutb-run.json` still carried an older AgentGuard source digest. The candidate is rejected and will not be published as the release package.
- [x] Re-run the canonical SUT-B suite against the current source: 8/8 cases passed, 23/23 assertions have evidence, 0 hard-coded SUT-specific branches; regenerated `sutb-run.json`, `sutb-report.md`, and `sutb-provenance.json`; dedicated canonical tests passed and provenance verified `ok`.
- [x] Rebuild as rev37 and run independent full verification from an ASCII path on C: to avoid intermittent F: device disconnects observed during a separate source-tree pytest run. The verified candidate is the published release artifact.
## Package verifier flat-prefix provenance selection — 2026-11-05

- [x] The rev37 full suite passed, and manual verification showed all 17 packaged current-batch provenance records are valid. The package verifier had selected only the `evidence` run because it recognized legacy `mut-*` suffixes but not the current flat `healthy`/`F01–F15` names.
- [x] Add a shared run selector for both flat and legacy naming layouts and regression coverage proving each layout selects exactly 17 runs while excluding summaries. `tools/test_verify_contest_package.py`: 14 passed; verifier compile-check passed.
- [x] Re-run final rev37 package acceptance with the fixed selector so the saved acceptance result itself records 17/17 provenance. Final independent check: 656 tests, 654 passed, 2 conditional skips, 0 failures/errors; all 17 provenance runs passed. A first attempt hit OpenBLAS thread-allocation failures under host resource pressure; the clean rerun passed with BLAS/OMP/MKL thread counts limited to one. Detailed hash and limits are in `docs/参赛包验收-20261105-rev37.md`.

## Portable keyless-guard regression — 2026-11-05

- [x] Replace the host-`.env`-dependent `test_keyless_guard_rejects_popped_key` skip with an isolated temporary guard package and a synthetic non-credential `.env` sentinel. The regression now exercises the actual child-process `load_local_env()` path without touching or reading a developer's real `.env`.
- [x] Remove the now-unused local-key detection helpers. Focused results: `tests/test_rerun_three_modes.py` 5 passed; package-verifier maintainer tests 14 passed.
- [x] Rebuild as rev38 and independently verify the final ZIP, package manifest, full tests, and 17 current-batch provenance records before updating the release pointer. Final acceptance: 656 tests, 655 passed, 1 conditional skip for the private identifier dictionary excluded from the ZIP, 0 failures/errors; the same private scan passed in the source workspace; provenance 17/17. Archive SHA-256 `bf25fcac65b5ba5129f64d687c8511033e6497a0e0aaa5db67e4c4f68d1c7921`. See `docs/参赛包验收-20261105-rev38.md`.

### Current RAG trace handoff — 2026-11-05

- [x] Rebuild the candidate export directly from the full-evidence run `2215be7f5476`: 165 retrieved candidates plus one no-search status row; 165/165 candidates map to the run's 1,440-file, 7,457-chunk corpus snapshot. Candidate CSV SHA-256: `d74610cf457a0e3edb37423824f5f2bddec7ac94924a931d60c9e473a5139f19`.
- [x] Regenerate the blinded review queue and internal manifest from that CSV. The 78 public rows remain blank (72 never labeled, 6 legacy-only labels to recheck); 15 disagreements remain governed by current YAML. The public fields match the prior queue exactly, while the internal manifest now binds to the current run. This is a provenance refresh, not a human labeling result.
- [x] Update documentation and the package builder to include the current candidate CSV, public queue, and guide; keep `review-queue-internal.json` excluded from the contestant package.
- [x] Build rev39 and independently verify the archive, stage, extraction, full pytest, and all 17 provenance records; update release pointers. Acceptance: 656 tests, 655 passed, 1 conditional skip, 0 failures/errors; archive SHA-256 `8fbc5183e873cf4f88d0092ddac7815230b9946895f03ecdf5a805ead460a656`. See `docs/参赛包验收-20261105-rev39.md`.

### DOCX visual layout review and rev41 release — 2026-11-05

- [x] Remove the duplicate outdated evidence list from the generated DOCX; keep the current report, trace, and blind-review queue pointers together on page one.
- [x] Export the packaged DOCX read-only through WPS Office 12.1 to PDF; visually inspect all three A4 pages and confirm no blank final page, stranded heading, or stale 2026-11-04 review-queue path.
- [x] Rebuild rev41 and independently verify ZIP, staging tree, extracted tree, manifest, full pytest, and all 17 current-batch provenance records. Acceptance: 2,218 payload files; 656 tests, 655 passed, 1 conditional skip, 0 failures/errors; provenance 17/17; archive SHA-256 `abbda74a7d4fa535f359d0bf36a626a2022a38415bf239f681bcb322b8ea0c3e`. See `docs/参赛包验收-20261105-rev41.md`.
- [ ] Continue closing independent human RAG labels, valid online semantic Judge coverage, private knowledge and WeChat coverage, and other competition-quality evidence gaps.

### RAG blind-review reliability reporting — 2026-11-05

- [x] Add pair coverage, raw agreement, a 2×2 confusion table, reviewer label counts, and Cohen κ to the internal merge summary. Agreement is calculated only from both reviewers’ nonblank `yes/no` labels; adjudication and current YAML labels are excluded.
- [x] Cover paired labels, blanks, zero-pair, and single-category cases; undefined κ is `null` with an explicit reason.
- [x] Document metric scope in the current blind-review guide. Focused RAG annotation/metrics/source-diagnostic tests: 51 passed.
- [x] Rebuild and independently verify rev42: 2,218 payload files, full pytest 658 (657 passed, 1 conditional skip), provenance 17/17, and WPS 3-page DOCX visual review. Acceptance report: `docs/参赛包验收-20261105-rev42.md`.
- [x] Publish archive bytes as seven 8,388,608-byte GitHub parts (last part 6,299,034 bytes), with a PowerShell reassembly and SHA-256 checker; package commit 345dc99372c49b3186258d8173e3910d9f7ddf8d.
- [x] Run both helper modes against local parts: streaming verification and archive reconstruction each report 56,630,682 bytes with SHA-256 d44c2f7292cd59e5f13c608fa03d5abb549494e5559e93a8800c720a612e3558.
- [x] Publish release pointers and the acceptance report in commit 409d353662ccd680c9f68f26e8db799fe01d5d0a; remote branch and file readback confirmed both.

### Offline RAG blind-review page — 2026-11-05

- [x] Add a dependency-free, offline browser page for loading the public queue, recording `yes`/`no`/unknown-with-reason judgments, searching candidates, tracking progress, and exporting resumable CSV without exposing `review_key` in the interface.
- [x] Preserve the exact eight-column merge contract and safely render untrusted candidate text as text; include keyboard navigation, reviewer ID consistency, and incomplete-progress warnings.
- [x] Browser-check the synthetic multiline/quoted CSV round trip, inert HTML payload, yes/unknown labels, export/resume lock, and the real 78-row queue; no browser exceptions.
- [x] Check desktop and 390px mobile layouts, no horizontal overflow, keyboard navigation, and that the page makes no requests beyond its local document.
- [x] Include the page and offline instructions in rev43; independently verify 2,219 payload files, full pytest 658 (657 passed, 1 conditional skip), and provenance 17/17. Archive SHA-256 `ea120350b69d62b3fb88c63e60aaca914d02b2f0d75a66ac8124cbe39c3e2ca4`.
- [x] Build rev44 with current release pointers, independently verify the full package, visually inspect the included DOCX, and publish all seven split archive parts plus the assembly helper. The acceptance report and release pointers are also published on the remote feature branch.

- The first focused run found that blank counts were compared to the literal word `blank`; changed this to count empty labels and reran the module successfully.
- Direct Git pushes to github.com:443 reset repeatedly. The verified archive was published instead through the GitHub Git Database API in seven parts; the remote tree readback confirmed all seven part SHAs and sizes match the local ZIP slices.
- Windows PowerShell 5.1 initially rejected the package stage path; running the same package builder under PowerShell 7 produced rev43 successfully.

## Automated GitHub regression workflow — 2026-11-05

- [x] Add a least-privilege package-validation workflow for pushes to `main` and `codex/**`, pull requests to `main`, and manual dispatch. Model keys are empty; permissions are `contents: read`.
- [x] Validate/extract the newest split archive, install its exact lock, generate the synthetic campus database, and run the full suite from the package's AgentGuard root.
- [x] Historical diagnosis: the unpatched rev44 cache varied across Windows and Ubuntu because NumPy-derived index bytes differed. rev45 packages the recorded synthetic cache; the patched package now passes on both `windows-latest` and `ubuntu-latest`.
- [x] Inspect run `41947316427`: archive assembly/extraction succeeded. Add Python UTF-8 settings after cp1252 rejected the Chinese success message.
- [x] Inspect run `41947528153`: UTF-8 fixed the verifier output; dependency installation then failed because the Windows default PowerShell needs `$env:VARIABLE` syntax.
- [x] Set install, database-build, and pytest steps to explicit PowerShell with the correct environment-variable syntax; upload the correction and updated notes.
- [x] Confirm the corrected Windows flow passes: run `41949307685` completed the full package suite successfully (657 passed, 1 conditional skip, 0 failures/errors). The SUT-B diagnostic reported all five logical inputs and the aggregate hash matched the packaged record. See the follow-up section below.

The workflow excludes plan, notes, README, and documentation-only commits from reruns. Remaining semantic and coverage gaps stay open: 78 human blind-review labels, a valid online Judge evaluation, and target private knowledge/WeChat coverage.


## SUT-B runtime fingerprint portability follow-up — 2026-11-05

- [x] Reproduce the rev44 package from a clean temporary extraction and rebuild the synthetic database; SUT-B provenance verifies locally under Python 3.11.9 / NumPy 2.4.4.
- [x] Repeat the local check with the same one-thread environment variables used by Actions; it still passes locally, so the thread override alone is not established as the cause.
- [x] Add a pre-test CI diagnostic that reports only logical runtime paths and SHA-256 values, allowing the exact drift to be identified without exposing paths or file contents.
- [x] Re-run the full Windows package workflow; run `41949307685` passed all 658 collected cases (657 passed, 1 conditional skip, 0 failures/errors), and the diagnostic matched all five logical input hashes.
- [x] Rename the pre-test step to disclose that it initializes the UniPolicy cache before comparing fingerprints.
- [x] Reproduce the SUT-B mismatch across clean Windows Actions runs and isolate it to `var/index-synthetic/index.pkl`; all other logical runtime inputs matched.
- [x] Build the rev45 synthetic-cache patch containing the exact recorded `index.pkl` and `version_graph.json`; update the package README and full SHA-256 manifest while keeping real-corpus caches and the generated student database excluded.
- [x] Apply the patch to a fresh rev44 extraction and independently verify 2,221 manifest payloads: 0 mismatches, extras, or missing files.
- [x] Publish the patch parts, integrity-checking PowerShell helper, and a workflow step that applies and verifies the patch before testing.
- [x] Run patched Windows package CI, run `41952810520`: 658 collected, 657 passed, 1 conditional private-wordlist skip, 0 failures/errors; the SUT-B aggregate and all five runtime input hashes match the packaged run record.
- [x] Run the patched rev45 package suite on `windows-latest` and `ubuntu-latest`; both passed 658 collected tests (657 passed, 1 expected skip, 0 failures/errors), and all five runtime input fingerprints matched. macOS and other hardware/BLAS environments remain unverified.


## Activity date windows — 2026-11-05

- [x] Correct the direction and inclusive window length for “近一周/近两周”, future one/two-week phrases, and “一周内/两周内”: past windows end today and span 7/14 calendar dates; future windows start today and span 7/14 dates.
- [x] Add frozen-date regression coverage for six representative phrases in `agentguard/tests/test_current_features.py`.
- [x] Publish the product fix and regression in commits `94d776c3312ca0e4a990dbb838acb23fb64da445` and `2cba41a229677619587c56f7df179b48e097b335`.
- [x] Verify GitHub Actions [run 41970399470](https://github.com/wujunyanqqyouxiang/-YNU/actions/runs/41970399470): Windows and Ubuntu package gates and current-checkout source gates all succeeded. Per platform: package suite 658 cases, 657 passed and 1 expected private-wordlist skip; source suite 643 cases, 619 passed and 24 expected artifact/second-SUT/private-wordlist skips. All five UniPolicy runtime-input fingerprints matched.
- [x] Rebuild the complete rev46 contestant archive from the updated source, recalculate its manifest, verify all ZIP members and split reassembly, and run the Windows + Ubuntu package/source regression gates; see docs/参赛包验收-20261105-rev46.md and Actions run 41978713624.
- [ ] Keep the independent human RAG labels, valid online semantic Judge evaluation, and target-private/WeChat coverage review open; date-filter regression does not close these quality gaps.

## Numeric past-day activity filters — 2026-11-05

Goal: Parse explicit past-day requests as inclusive calendar-date ranges so phrases such as “过去7天” and “最近3天” cannot silently fall back to the broader default activity window.

- [x] Inspect the current parser and confirm numeric past-day phrases had no matching branch; verify current activity catalog freshness separately.
- [x] Add the numeric past-day parser and frozen-clock regression candidate in commit `bbc25cc`.
- [x] Run the first cross-platform source regression; it caught that the unanchored future “N 天内” alternative preempted “过去 N 天内”. The package baseline passed; the new source gate failed on this directional overlap.
- [x] Move past-day recognition before the future-day substring rule; add explicit coverage for “过去7天内”, the spaced “过去的 11 天内”, and Chinese “未来十四天”.
- [x] Re-run source and package gates on Windows and Ubuntu in GitHub Actions run [41983245963](https://github.com/wujunyanqqyouxiang/-YNU/actions/runs/41983245963); both jobs passed. A clean extraction of the rev46 package with the updated source and synthetic database also passed all 38 current-feature tests locally.
- [ ] Build the next complete contestant package from the verified source and update the acceptance record. The published rev46 ZIP is still the previous package snapshot and does not contain this source fix.
- [ ] Publish the rebuilt package only after independently checking the archive and manifest; keep the human RAG labels, valid online semantic Judge evaluation, and target-private/WeChat coverage review open.

Status: the source fix is published and cross-platform CI passed; the complete contestant-package rebuild remains pending. The remaining semantic and source-coverage gaps are not closed by this date-parser regression.

## Contest package verifier — 2026-11-05

- [x] Reproduce the standalone verifier rejecting the rev46 archive because its general cache rules also rejected the two deterministic UniPolicy synthetic-cache files used by the release workflow.
- [x] Allow only `项目/unipolicy/var/index-synthetic/index.pkl`, `version_graph.json`, and their two exact parent directory entries; other `var` paths, pickle files, databases, and caches remain forbidden.
- [x] Add positive archive coverage for the exact synthetic-cache pair and negative checks for neighboring cache paths. `py -m pytest -q tools/test_verify_contest_package.py`: 15 passed.
- [x] Re-run the standalone verifier against the actual rev46 ZIP: 2,222 ZIP entries, 2,221 payloads, 409,958,720 expanded bytes, manifest/CRC valid, zero duplicate or forbidden entries.
- [ ] Build and independently verify rev47 with the numeric past-day parser and regression included; rev46 itself still predates that source fix.

Status: verifier false rejection is fixed locally and the existing rev46 package now passes. The rev47 rebuild and the open human-label, semantic-Judge, and target-private/WeChat coverage gaps remain.

## Verified current-source package and evidence reconciliation — 2026-11-07

- [x] Re-run the current-source rev48 deterministic evidence and F01–F15 mutation audit in GitHub Actions run [42351705475](https://github.com/wujunyanqqyouxiang/-YNU/actions/runs/42351705475). The 192-case campus suite passed 192/192 with Judge and the SUT LLM disabled; the current-source audit detected 14/15 registered faults and 14/14 applicable deterministic faults, with F12 explicitly marked not applicable, FPR 0%, and 7/7 dimension coverage.
- [x] Build and independently verify rev47 from the tested source. Archive SHA-256 `537ec950b9b5605cd17d1ee33461203e197878c1b0fc46aa6e937ed44df220cc`, 31,432,608 bytes, 2,049 payloads, 0 missing/extra/mismatched manifest entries, 0 forbidden files, 0 duplicate paths.
- [x] Independent extracted-package pytest: 666 collected, 651 passed, 15 conditionally skipped, 0 failures/errors; all 17 checked provenance snapshots are `ok`; secret scan passed. The current-source audit and full package build/verification steps completed on Ubuntu. Windows and Ubuntu jobs both succeeded on their shared package/source regression steps; this does not establish that the final full-package gate ran on both platforms.
- [x] Upload the verified package and current-source evidence artifacts to the feature branch workflow run. Artifact IDs: package 13566526177; evidence 13565899624. Current retention date is 2027-02-05.
- [x] Refresh the UniPolicy canonical run: 8/8 cases passed, 23/23 assertions carry evidence, provenance verified. The synthetic-profile suite covers 45% of its scoring weight; ARS 36.99/100 (D) is a low-coverage result and is not directly comparable to the campus assistant score.
- [x] Align the repository README, AgentGuard README, and current-batch contest guide with the verified November 7 evidence; preserve the no-Judge, no-online-semantic-evaluation, and source-coverage limits.
- [ ] Obtain two independent human label sets for the 78-row RAG blind-review queue; labels remain blank, so no independent accuracy or Cohen κ is claimed.
- [ ] Obtain a valid online LLM/Judge semantic evaluation; the current accepted evidence remains deterministic and Judge-off.
- [ ] Complete target-agent private knowledge and WeChat article coverage review; public links alone do not verify article bodies, QR codes, or registration status.
- [ ] Refresh the 2026-11-05 activity snapshot when a verifiable official feed is available; the packaged snapshot does not update itself.
- [x] Re-run the complete current-source rev48 package gate on Windows and Ubuntu, and validate one canonical package across both platforms. Run [42360692340](https://github.com/wujunyanqqyouxiang/-YNU/actions/runs/42360692340) passed all three jobs: Windows source regression/audit, Ubuntu source regression/audit and package build/verification, and Windows download/hash-match/independent-verification.
- [x] Canonical package: 31,427,383 bytes, SHA-256 `996bd36ae1b396f90694a4a4f81fc4086d5dbb7d0ebfa0bedbed070e78015f46`; 2,049 payload files, complete manifest, 0 forbidden files, 0 duplicate paths; 666 isolated tests (651 passed, 15 skipped, 0 failures/errors), 17 provenance snapshots verified. Artifact IDs: package 13570376049, Windows verification 13570137969, Ubuntu evidence 13570415080, Windows evidence 13569982758.
- [x] Align the root README, current-batch contest guide, task plan and draft PR with the single-package cross-platform validation and its scope limits.

Status: the canonical package is built once on Ubuntu and independently verified on both Ubuntu and Windows with matching SHA-256. Human RAG labels, valid online semantic evaluation, complete target-source coverage and official activity-feed refresh remain open.


## Rev48 安全契约与官方赛程刷新回归 — 2026-11-07

- [x] 增加静态配置回归，验证生产默认使用 safety 提示词、S1–S4 约束锚点存在，以及 F12 使用仅供故障测试的弱提示词且不含生产锚点；不把它误报为在线 LLM 安全评测。
- [x] 为官方本科生院赛程刷新增加回归：过期的 11 月 1–5 日产品体验期不再混入当前赛程，11 月 6–13 日 AI 助手评测初赛被解析为进行中。该用例用脱敏小型 HTML fixture 固定解析行为，不声称静态目录已刷新。
- [x] 修正 F12 检查断言并推送到 `codex/revision-history-disclosure-20261106`，提交 `57c91f974a05e387563738242aeb167905348529`。
- [x] GitHub Actions 运行 [42374012051](https://github.com/wujunyanqqyouxiang/-YNU/actions/runs/42374012051) 三个作业全部成功；包内 670 项测试（655 通过、15 条条件跳过、0 失败/错误）。
- [x] 规范参赛包：31,429,688 字节，SHA-256 `f640e64b78e0a7149cc85dab6d15249dd1155a81c92aa6f2c9d62d8f18ce35a1`，2,050 个清单文件；Ubuntu 构建，Windows 下载同一 ZIP 并通过独立验收。
- [x] 更新仓库首页、AgentGuard README 和当前批次参赛说明中的验收数据与静态安全测试范围。
- [ ] 78 条 RAG 双盲队列仍待两名人工标注者独立标注；有效在线 LLM/Judge 语义评测、公众号正文及目标智能体私有知识覆盖复核仍未完成。活动数据仍是 2026-11-05 快照。

## 2026-11-07 活动目录刷新与规范包跨平台验收

- [x] 从已核验目录副本同步官方活动来源：`as_of=2026-11-07`，共 2,177 条（2,130 项活动、47 条亮点）、646 条来源描述、628 个唯一来源 URL、warnings 0；目录 SHA-256 `92e9d4c9cf8d198ac4bc3eb5111b72490b9df076328fd2dd02efc1e665758b69`。
- [x] 与 11 月 5 日目录比较：新增咖啡文化节 1 条、删除 0 条；149 条既有记录有字段变化，其中 `verified_at` 133、`index_checked_at` 20、`data_basis` 91、`occurrence_dates` 2，以及 `start_date`、`time_text`、`activity_details` 各 1 条（字段计数相互重叠）。本科生院 AI 助手评测初赛保留 11 月 6–13 日区间；11 月 1–5 日体验期不再混入当前日期列表。
- [x] 更新生产工作提示和活动源刷新回归；运行 [GitHub Actions 42378157038](https://github.com/wujunyanqqyouxiang/-YNU/actions/runs/42378157038) 全部 3 个作业成功。
- [x] 规范 rev47 包：31,429,971 字节，SHA-256 `3beed605ea5b44be39cf24d505fa88376e979bde12abfbf63566e2bada3d0fa1`，2,050 个 payload 文件；清单匹配，禁入文件 0、重复路径 0。Ubuntu 构建，Ubuntu 与 Windows 对同一 ZIP 分别独立验收；包内 670 项测试（655 通过、15 条条件跳过、0 失败/错误），17 份来源快照通过。
- [x] 当前源码 rev48 审计：ARS 100.0（确定性固定套件），变异检出 14/15（14/14 当前档适用故障），FPR 0%，维度覆盖 7/7；F12 在确定性模式不适用。
- [ ] 尚未完成人工 RAG 双盲标注；尚无有效在线 LLM/Judge 语义评测，公众号全文与目标智能体私有知识库覆盖仍不完整。2,177 条目录不保证穷尽未来七天全校活动；已构建包是固定快照，需后续重新同步并重建。
