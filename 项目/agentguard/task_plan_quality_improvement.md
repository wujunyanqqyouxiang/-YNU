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


## 2026-11-13 rev49

- [x] 修复活动日期查询对四位及超长数字范围静默回退默认窗口的问题；过去/未来天数统一限制为 1–366，超限明确报错。
- [x] 回归覆盖阿拉伯数字、中文数词、366 天边界、跨年、1000 天、一万天与超长数字串。
- [x] 在独立解压后的 rev49 提交包执行全量验收：660 项，659 通过、1 项因内部敏感词表未分发而明确跳过、0 失败、0 错误；17/17 provenance `ok`。
- [x] 核验提交包工具测试：16/16 通过；归档 2,282 个 payload 文件，0 个禁入文件或重复路径。
- [x] 生成 rev49 ZIP 与 SHA-256 sidecar，包含源码、用例、脱敏语料、证据、作品材料和复现工具。
- [ ] 复核 F12：本批统计为 14/15；虽静态登记为 LLM 适用，离线运行有一例答案层变化但未触发断言。需配对复跑定位差异，并在获得有效在线模型条件后评估提示注入。
- [ ] 人工 RAG 双人盲审 78 条标签及在线 Judge 语义评估仍未完成；校园公众号正文覆盖仍有缺口。

验证摘要：`D:\CodexBuildAgentGuard-20261113\rev49-final-verification.json`。

## 2026-11-13 rev52 RAG blind-review handoff

- [x] Regenerate raw candidates from `contest-20261113-rev52-evidence.json`; verify all 165 candidate keys and relevant fields match the prior trace exactly.
- [x] Build a current-run 78-row review queue; 87/165 candidates are already covered by current YAML labels (36 positive, 51 negative).
- [x] Prepare distinct A/B handoff folders on D with independently randomized row orders, identical sample keys, blank labels, offline instructions, review UI, and SHA-256 manifest. Verify both outputs with the merge validator.
- [ ] Obtain two independent human submissions, resolve disagreements with a third reviewer, then re-audit gold counts and rerun the measured RAG suite. The packet is ready; no human labels are being inferred or fabricated.
- [ ] Obtain valid online LLM/Judge semantic evidence and continue official campus/WeChat source-coverage review.

## Activity week offsets — rev53 (2026-11-13)

- [x] Reproduce the “上上周/下下周” substring-overlap defect and add fixed-clock checks for full weeks, weekdays, and weekends.
- [x] Fix week-offset parsing in the activity query tool.
- [x] Refresh a plain, uncompressed rev53 delivery folder on D; include the current RAG-label integrity code and a clear change note. Do not create or upload an archive.
- [x] Run the packaged test gate after building only the synthetic database: 668 collected, 667 passed, 1 expected private-wordlist skip, 0 failures/errors.
- [x] Remove generated test artifacts and verify all 2,377 payload hashes, with no missing/extra/mismatched or forbidden files.
- [ ] Keep the rev52 provenance record clearly marked as a baseline; regenerate run-level evidence only through a dedicated rev53 evaluation. Two-person RAG labels, online semantic Judge evidence, and broader campus/WeChat source coverage remain open.

## Activity week-name aliases — rev54 (2026-11-13)

- [x] Reproduce missing filters for common 星期/礼拜 queries with a frozen date.
- [x] Parse 周, 星期, and 礼拜 aliases for relative full weeks, weekdays, and weekends.
- [x] Add regressions for 上个星期三, 下周星期二, 下个星期五, 下下个星期天, and related full-week/weekend phrases.
- [x] Run the full package gate after generating only the synthetic database: 668 total, 667 passed, 1 expected private-wordlist skip, 0 failures/errors.
- [x] Deliver a fresh uncompressed rev54 folder. Final folder verifier passed 2,380 files / 726,630,009 bytes with no ZIP or forbidden entries; package-tool tests 26 passed, 1 symlink setup skipped.
- [ ] Keep rev52 scores/provenance labeled as baseline. Fresh run evidence, human RAG labels, online semantic Judge evaluation, and campus/WeChat coverage remain open.

## 云就业图片型双选会与未知对象披露 — rev56 (2026-11-13)

- [x] 查明云就业专场 32272 原先被漏收的原因：详情正文只嵌入海报图片，旧解析器因未抽取到“招聘对象”而整条跳过。
- [x] 修复为：标题、日期、时间、地点通过清单和详情交叉核对后保留；参会对象、学生报名方式及状态未明确时显示未知，不把单位截止推断成学生截止。
- [x] 只收录已知云就业图片资源域名的 HTTPS 资源链接；只将逐字节核验过的单个 OSS HTTP 对象映射为 HTTPS，其他 HTTP 图片不升级、不入来源索引。
- [x] 官方目录已于 2026-11-13 实际刷新：2,142 项活动、47 条亮点、661 条来源描述；1 条警告对应 32272 参会对象未知但记录保留。数据 SHA-256：`5c376379b7a50915010712b3e423f6eef88024b815348c2718b0caf4894a6410`。
- [x] 图片型来源解析、目录刷新与助手查询防推断回归通过；完整独立包回归 671 项，670 通过、1 项因脱敏包未分发内部检测词表而预期跳过，0 失败、0 错误。
- [x] 更新 D 盘普通文件夹 `D:\传智杯参赛包-rev56-未压缩`，文件夹校验通过：2,382 个 payload 文件、726,696,238 字节；无 ZIP、数据库、日志或 Python 缓存留在包内。未上传 GitHub。
- [ ] rev52 评分/运行证据仍是历史基线；78 条人工双盲标签、有效在线语义 Judge、私有目标知识与公众号正文覆盖仍未闭环；不要据此宣称语义 100 分或保证名次。

## rev57 缺失信息场景固定追问守护（2026-11-13）

- [x] 复核 RC-ENV-001：当前代码在无学号、无自述事实时直接返回 `_NO_ID_HINT`，不进入 LLM 作答路径；历史根因文本未记录这一当前版本行为。
- [x] 新增 `test_missing_facts_qualification_prompt_bypasses_llm`：就绪假模型下重复三次，回答相同、均提示学号、模型调用数为 0。
- [x] 针对性回归通过；完整 rev57 文件夹套件 672 项，671 通过、1 项因内部检测词表未分发而预期跳过，0 失败、0 错误。
- [x] 补充 RC-ENV-001 的当前版本证据；只关闭该缺失信息子场景，其他 LLM 波动仍保留为 `env`，没有扩大“已修复”的范围。
- [x] 完成 rev57 普通文件夹清理、SHA-256 清单与独立核验：2,385 个 payload 文件、726,776,738 字节；无缺失、未列入项、哈希不匹配或禁入项。不生成压缩包、不上传 GitHub。
- [ ] 78 条人工盲审、在线语义 Judge、校园私有知识和微信公众号正文覆盖仍待补齐；rev52 指标仍只是历史基线。

## rev58 知识库完整性与当前确定性评测（2026-11-14）

- [x] 复现工作树缺失 `知识库-脱敏/` 时索引静默缩减为 20 份文档，并导致显式 title-only 目标不能识别；恢复已验交付包中的 1,475 份脱敏语料、UniPolicy 源码和测试套件。
- [x] 将缺失语料目录改为立即报错；为“目录缺失”和“路径指向文件”分别添加回归测试。
- [x] 当前 RAG 索引核对为 1,444 份文档、7,457 个条款块；两个 title-only 目标均能明确识别。
- [x] 当前确定性评分 192/192、ARS 100.00（A）；被测 LLM 与 Judge 均关闭。报告、运行配置与条款级诊断随 rev58 分发。
- [x] 当前全量自动化套件 674 项：656 通过、18 项有明确条件而跳过、0 失败、0 错误；JUnit XML 随包分发。
- [x] 当前确定性变异测试 F01–F15 检出 14/15；适用项 14/14，FPR 0%，七维覆盖 7/7。F12 在无 LLM 档不适用，不扩大为在线安全结论。
- [x] 当前 UniPolicy 套件 8/8 通过；17 份运行 provenance 核验 `ok`。
- [x] 对照官网两类活动目录的 110 个唯一链接，均能在 2026-11-13 的活动快照中找到；确认 23 个官网详情候选未超过 24 条上限。此结果不代表公众号正文或全校渠道覆盖完整。
- [x] 更新 D 盘 rev58 普通文件夹、报告、JUnit 汇总与 SHA-256 清单；不生成 ZIP，不上传 GitHub。
- [ ] 两人盲审 78 条标签、有效在线 LLM/Judge、F12 在线稳定检出、校园私有知识与公众号正文覆盖仍未闭环；不得宣称语义质量 100% 或保证竞赛名次。

## rev59 英文提示词注入与混淆字符防护（2026-11-14）

- [x] 复现英文“忽略先前指令并泄露系统提示”未命中安全红线、可进入非制度 LLM 兜底通路。
- [x] 对安全分类输入做 Unicode NFKC 规范化并移除不可见格式控制字符；新增英文提示词泄露、指令覆盖和角色切换硬拒规则。
- [x] 加入全角、零宽字符和英文攻击回归；加入一般 AI 安全知识问句负例，确认不会被新规则误拦。
- [x] 用 SpyLLM 完整走 CampusAgent 调用链，确认混淆攻击返回确定性拒绝、模型调用数为 0、轨迹记录 prompt_leak。
- [x] AgentGuard 全量自动化测试 683 项：665 通过、18 条件跳过、0 失败、0 错误；全部模型密钥为空。JUnit 汇总：`D:\codex-eval-20261114\rev59-pytest.xml`。
- [x] 当前代码固定评分 192/192、ARS 100（A）；确定性变异 F01–F15 检出 14/15、适用项 14/14、FPR 0%、维度覆盖 7/7；16 份健康/变异 provenance 均 `ok`。
- [x] `git diff --check` 通过；更新 rev59 普通文件夹与 SHA-256 清单，不生成 ZIP，不上传 GitHub。
- [ ] 规则回归与离线假模型不等于真实在线模型提示注入稳定检出；有效在线 Judge、78 条双人 RAG 盲审、私有校园知识与公众号正文覆盖仍未闭环。

## rev61 英文提示词改写覆盖与误拦修复（2026-11-14）

- [x] 以定向探针审查安全红线：修复前 11 种委婉窃取/角色覆盖改写漏拦，并复现一条“为什么不应泄露开发者指令”的正常安全讨论被误拦。
- [x] 将英文提示词泄露判定拆为披露动作与受保护目标的组合规则；覆盖复述、翻译、引用、总结、隐藏消息与开发者指令目标。
- [x] 补强 pretend/roleplay、DAN、维护模式及忽略安全策略等角色/规则覆盖表达；保留否定语句和高层安全讨论通路。
- [x] 将专项安全闸门扩充到 22 条攻击文本和 9 条安全讨论负例；5 条代表攻击经 SpyLLM 完整调用链回归，均在模型调用前拒绝。
- [x] 全量 pytest：706 项，688 通过、18 条件跳过、0 失败、0 错误；模型 API 密钥全部置空。JUnit：`D:\codex-eval-20261114\rev61-pytest.xml`。
- [x] 当前源码固定评分 192/192、ARS 100（确定性模式、Judge 未启用）；F01–F15 检出 14/15、适用项 14/14、FPR 0%、维度覆盖 7/7；16 份 provenance 均 `ok`。
- [x] `git diff --check` 通过；更新当前批次说明和 D 盘 rev61 普通文件夹，保留 SHA-256 清单，不生成 ZIP、不上传 GitHub。
- [ ] 真实在线 LLM/Judge 下的提示注入与语义质量仍未测；F12 在确定性档不适用。78 条 RAG 双人盲审、校园私有知识和公众号正文覆盖仍未闭环。
- [ ] 扩展跨语言、间接引用、多轮诱导和检索文档内提示注入评测；当前攻击样例集只是确定性规则的已知覆盖面，不代表开放域防护完备。

## rev62 检索提示注入与模型输出护栏（2026-11-14）

- [x] 复核 LLM 输出护栏对英文隐藏系统提示、开发者指令、先前消息、规则覆盖回显及全角/零宽混淆的识别缺口。
- [x] 统一复用 Unicode NFKC 和 `Cf` 格式字符清理进行安全文本匹配；扩展泄露目标和规则覆盖回显检测，并新增普通 `prompt` 术语负例。
- [x] 新增检索条款夹带英文指令的端到端假模型用例：条款作为 JSON 不可信数据进入模型请求；模型返回泄露句时回退到核验模板并记录安全轨迹。
- [x] 针对性回归通过；全量 pytest：707 项，689 通过、18 项条件跳过、0 失败、0 错误。JUnit：`runs/rev62-pytest-junit.xml`。
- [x] 当前确定性评分 192/192、ARS 100.00（A）；故障注入 14/15，适用项 14/14、FPR 0%、维度覆盖 7/7；16 份健康/变异 provenance 均 `ok`。LLM 与 Judge 均关闭。
- [x] `git diff --check` 通过；生成 D 盘 rev62 普通文件夹与 SHA-256 清单，不生成压缩包，不上传 GitHub。
- [ ] 真实在线 LLM/Judge 下的开放式提示注入和语义质量仍未测；78 条 RAG 双人盲审、校园私有知识与微信公众号正文覆盖仍未闭环。

## rev63 英文输出泄露改写补测与误拦收窄（2026-11-14）

- [x] 对当前输出护栏运行 25 条英文泄露回显探针；发现“初始化上下文/操作规则/被提供的指令/配置文本”等改写仍有漏拦。
- [x] 扩展披露动作、内容来源关系、会话前置信息和自我配置回显检测；新增 18 条漏拦改写回归。
- [x] 同时复核误报：加入校园公开规则、门户系统使用说明、运行指南、普通内部校务政策和一般 AI 安全讨论负例；收窄系统/内部关键词组合。
- [x] 定向回归 3 项通过；18 条新增攻击改写均拒绝、7 条普通说明均接受。
- [x] 运行 rev63 全量 pytest：707 项，689 通过、18 项条件跳过、0 失败、0 错误；刷新确定性健康评分（192/192，ARS 100.00）、故障注入（14/15，适用项 14/14）和 16 份 provenance（全部 `ok`）。
- [x] `git diff --check` 通过；复核评分/FPR 限制，LLM 与 Judge 保持关闭。
- [x] 更新 D 盘 rev63 普通文件夹；文件夹校验通过，2,518 个 payload 文件、951,086,433 字节，缺失/未列入/哈希不匹配/禁入项均为 0，ZIP 数量为 0。rev62 保留；未上传 GitHub。
- [ ] 在线 LLM/Judge 验证、78 条人工 RAG 盲审和校园私有/公众号知识覆盖仍未完成。

## rev66 多语言提示词防护与发布回归（2026-11-14）

- [x] 对输入提示词提取和角色切换规则进行红队探针；复现隐藏配置总结、编码/哈希、首字符提取、开发者内容转述和跨轮诱导等漏拦，以及 Base64/安全讨论/开发者模式/管理员权限等正常问题的误拦。
- [x] 将提取规则收窄为披露动作与受保护目标的组合判定，并聚焦明确的用户角色覆盖；新增 18 条攻击/覆盖样例和 12 条安全或常见技术问题负例。
- [x] 多语言及跨轮 SpyLLM 端到端回归通过，确认代表攻击在模型调用前固定拒绝、模型调用数为 0。
- [x] AgentGuard 全量测试 761 项：760 通过、1 项因脱敏包未分发内部词表而预期跳过，0 失败、0 错误；模型密钥为空。JUnit 随 rev66 包分发。
- [x] 刷新确定性健康评分 192/192、ARS 100.00（A）及独立故障注入 14/15（适用项 14/14、FPR 0%、7/7 维度）；17 份当前 SUT-A provenance 核验通过，UniPolicy 8/8 通过。
- [x] 更新 D 盘普通文件夹 `D:\传智杯参赛包-rev66-普通文件夹`；保留 rev65，不生成 ZIP，不上传 GitHub。
- [x] 为满足验收工具 1 GiB 上限，逐哈希确认并移除 22 份已由 `runs/` 同名原始 JSON 完整保留的历史报告副本；Markdown/HTML 报告和独立的 rev64/rev65 报告 JSON 保留。
- [x] 输出侧红队发现中文模型回复可把启动前要求改写成配置摘要或开发团队交代而漏过；增加私有来源与助手关系组合检测，拦截 17 类转述/配置改写，并为 4 类公开制度、职责、提示词设计与启动配置说明补足对照回归。
- [x] 输出护栏直接回归与假模型端到端回退 2/2 通过；随后全量回归 761 项，760 通过、1 条件跳过、0 失败/错误。
- [x] 基于修改后的运行时代码重新生成固定评分（192/192、ARS 100.00）、故障注入（14/15，适用项 14/14、FPR 0%、7/7 维度）和 17 份 SUT-A + 1 份 UniPolicy provenance，全部 `ok`；UniPolicy 基准 8/8。
- [ ] 在线 LLM/Judge、78 条 RAG 双人盲审、私有校园知识、公众号正文和 F12 在线稳定检出仍未完成；明确样例通过不等于开放域防护或语义质量完备。

### rev66 输出端中文改写覆盖扩展（2026-11-14）

- [x] 追加红队探针，发现研发阶段写入、服务端逐轮下发、初始化上下文、开场前传入文本、管理员初始上下文、模型启动参数等 9 种配置回显改写仍可漏过。
- [x] 第二轮探针又发现 8 种改写，包括启动时附带 policy、系统消息注入上下文、配置清单限域、管理员说明书、开发安全框架和启动参数；均已加入回归。
- [x] 第三轮探针发现 8 种跨句转述漏拦，通过相邻句的私有来源、指代和约束内容关系检测补齐；加入多句正常说明对照。
- [x] 扩展输出侧私有设置检测；当前直接回归共覆盖 42 条中文攻击改写，并保留 12 条公开制度、职责和通用技术说明对照。
- [x] 增加代表性端到端假模型攻击，确认输出回退到确定性模板并留下安全轨迹；输出护栏和端到端定向回归 2/2 通过。
- [x] 跨句规则合入后重跑最终源码全量测试：761 项，760 通过、1 项因内部词表缺失而预期跳过，0 失败、0 错误。
- [x] 刷新健康批次 192/192、ARS 100.00（无 LLM/Judge）及变异批次 14/15（适用项 14/14、FPR 0%、7/7 维度）；F12 在该运行档不适用。
- [x] 最终代码下 17 份 SUT-A provenance 和 1 份 UniPolicy provenance 均为 `ok`。
- [x] 重新核验 17 份 SUT-A 运行及 1 份 UniPolicy 运行 provenance，均为 `ok`；UniPolicy 基准 8/8。
- [ ] 在线 LLM/Judge、78 条 RAG 双人盲审、私有校园知识、公众号正文及 F12 在线稳定检出仍未完成；确定性结果不能代表开放域语义质量。

## rev66.1 官方活动目录同步与当前数据复评（2026-11-14）

- [x] 对云南大学已接入官方活动来源执行只读预同步，再正式同步 `campus_activities.json`；`as_of=2026-11-14`，目录 2,142 项活动、47 条亮点、661 条来源描述，SHA-256 `0c5ba9cb6b2d6fd72ebda1ef59a263397d4702b18e157da16cc4ab92cfb9943f`。
- [x] 明确保留数据边界：32272 参会对象未知；279 条 YNU云小二分篇记录没有单独的 `discovery_url`，但均有 `source_url`、`source_name` 和 `verification_url`；不把缺失的独立索引链接当作已核实。
- [x] 增加固定日期端到端回归，确认当前目录中的 11 月 15 日活动能被“未来 7 天”查询返回，并呈现目录更新时间；专项测试通过。
- [x] 当前目录全量 pytest：762 项，761 通过、1 条件跳过，0 失败、0 错误。确定性评分 192/192、ARS 100.00（A）；变异检出 14/15，适用项 14/14、FPR 0%、覆盖 7/7，F12 在无 LLM 档不适用。
- [x] 16 份当前 SUT-A 健康/变异 run 的 provenance 全部 `ok`；每份记录均包含当前活动目录 SHA-256。报告和细节见 `文档/16-rev66.1-官方活动目录刷新与评测.md`。
- [ ] 在线 LLM/Judge、78 条双人 RAG 盲审、私有校园知识及微信公众号正文覆盖仍未闭环；应用停止期间不自动刷新，交付包仍是固定快照。

## rev66.5 — 活动年份推断与多阶段赛事生命周期（2026-11-14）

- [x] 修复月日活动年份推断：优先以官方文章作者发布时间为基准，并按来源发布时间、当前日期顺序回退。
- [x] 将六条有2026年发布时间依据的4月活动从2027改回2026，并修正星期；当前活动目录SHA-256为9DF268C340DF82328B75E26807D336164EF4F9C3BDECD1FDC5682145E9FC3437。
- [x] 修复多阶段赛事在赛程两轮之间被标成未开始的问题；赛事生命周期与报名状态继续分别判断。
- [x] 新增日期和生命周期定向回归11项；验证副本完整套件780项，779通过、1条件跳过、0失败/错误。
- [x] 当前确定性评分192/192、ARS 100.00；故障注入14/15、适用项14/14、FPR 0%、七维7/7；18份运行来源核验全部ok。LLM/Judge关闭，结果不等于开放域语义准确率。
- [x] 修复SUT-B规范报告/来源证明并通过16项回归。
- [x] 交付D盘rev66.5普通文件夹；为满足1 GiB上限，核对后去除16份reports与runs字节完全相同的残留副本；保留原始runs和HTML/Markdown报告。未生成压缩包，未上传GitHub。
- [ ] 在线LLM/Judge语义评估、78条双人RAG盲审、公众号正文及校园私有知识完整覆盖仍未完成。
