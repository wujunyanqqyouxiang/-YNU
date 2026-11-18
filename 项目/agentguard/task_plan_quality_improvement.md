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
- [ ] Obtain two independent human label sets and a valid online model/Judge semantic evaluation.

## Decisions

- The special answer is emitted only when both the award threshold and hardship-grade evidence are retrieved.
- The local policy corpus supports “no minimum hardship grade is listed in the retrieved award rule”; it does not justify promising approval for any grade.
- Rule-based faithfulness verifies hard tokens using one retrieved clause plus its structured document/article numbers. It does not establish semantic entailment.
- The authoritative run keeps Judge disabled. A separate one-case online attempt returned HTTP 402 insufficient balance and is not a valid semantic result; human review remains unmeasured.
- Existing unrelated worktree changes are preserved; this task will not stage, commit, or remove them.

## Errors Encountered

- The F drive briefly reported the device as unavailable; a retry confirmed it was mounted.
- The first rev25 integrity-audit script tried to read an open ZIP after leaving its context; corrected the verifier, then all stage/ZIP/manifest hashes matched.
- A duplicate retry during the rev23 build created a rev24 archive without the DOCX. The removal attempt was blocked by tool policy; rev25 supersedes both earlier builds, while rev24 remains an unverified local draft.
- The first full-case run exposed missing source excerpts and document numbers in answer/trace; these were added and the case passed.

## Current status — 2026-11-05

**In progress.** rev44 is the current accepted package and its seven archive parts plus assembly helper are on the remote feature branch (commit `46993dc466b3f6cb0c5bc2a84f6a85a1450fd1df`). The offline RAG review page and guide are in the source branch (commit `909736c41815c04ae8eecc83a6985b41eb47562d`). rev44 contains 2,219 payload files and passed isolated verification: 658 tests (657 passed, 1 conditional skip, 0 failures/errors), provenance 17/17, archive SHA-256 `4cc950510b3e815d72ae1cd630757c5ae3f16067c786367ca87dae9d0dea81e2`. The three-page A4 DOCX was visually reviewed. The acceptance report and current README pointers are published on the remote feature branch and verified by readback. Remaining evidence gaps are independent human RAG labels, a valid online semantic Judge run, and private knowledge/WeChat coverage review.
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

- [x] Confirm the remote feature branch has no existing `.github/workflows` and identify the current default branch (`main`).
- [x] Confirm the offline test entry point (`agentguard/pytest.ini`), supported Python version (3.11), and AgentGuard/SUT dependency files.
- [x] Add the least-privilege Actions workflow and retarget it to the verified release package; model keys stay empty.
- [x] Validate YAML and embedded Python locally, verify the rev44 split archive, and upload the corrected workflow plus task/diagnostic notes in commit fa60ab143bccd9f37101eaefe8e71975372f833d.

Remaining semantic and coverage gaps stay open: 78 human blind-review labels, a valid online Judge evaluation, and target private knowledge/WeChat coverage.

### CI correction and live package run

- First GitHub run 41943923402 failed with 18 assertions because checkout-root testing did not reproduce the isolated release-package acceptance layout; this is recorded as a failed diagnostic, not a passing baseline.
- Corrected workflow commit: fa60ab143bccd9f37101eaefe8e71975372f833d. Local verifier reconstructed rev44 (56,642,512 bytes) and matched SHA-256 4cc950510b3e815d72ae1cd630757c5ae3f16067c786367ca87dae9d0dea81e2.
- Corrected Actions run 41945203191 is in progress; the archive verification/extraction step is running. Full pytest result is pending.
### CI correction status — 2026-11-05

- Run 41943923402 tested the incomplete repository checkout and failed; run 41945203191 showed missing synthetic SQLite setup; run 41946484726 exposed an escaped environment-file newline.
- Fixed package reconstruction, real env-file newlines, and pre-test database generation. The local rev44 Windows extraction passed six focused regressions.
- Uploaded current Windows-runner workflow and CI notes in commit d674a6786ec052beb7f83e9a693daca500866da0.
- GitHub run 41947316427 stopped at the Windows console encoding step; the workflow now sets Python UTF-8 mode and run 41947528153 is in progress. Linux portability of UniPolicy's generated index-cache fingerprint remains open.
### CI Windows setup follow-up — 2026-11-05

- Run 41947528153 verified/extracted the package; UTF-8 setup worked. Dependency install then exposed PowerShell environment-variable syntax.
- Uploaded explicit PowerShell variable handling and setup steps in commit beb2ae6106fe1a57b72687fb10f2efbef1d58dd3.
- GitHub Actions run 41947834233 is in progress; full pytest status pending.
### rev66.3 — Correct HTTP target resource measurements and republish folder

- Fixed the concurrency runner so external HTTP/OpenAI adapters never report the AgentGuard client process as target RSS/CPU. Added explicit adapter resource scope, target-process sampler hook, and transparent skipped assertions when target telemetry is unavailable.
- Updated the HTTP probe to preserve skipped RSS/CPU assertions and report resource scope; added regression tests for external-resource skips and explicit target-process sampling.
- Focused runner/assertion tests: 75 passed. SUT-B canonical tests after refreshing its evidence: 16 passed. Full release-folder suite: 764 tests, 763 passed, 1 conditional skip, 0 failures/errors.
- Re-ran the local HTTP probe: 72/72 correct requests across concurrency 12/10/50, 3/3 cases passed, no cross-contamination; maximum p95 1,767 ms. Server RSS/CPU remain explicitly unmeasured.
- Prepared `D:\传智杯参赛包-rev66.3-普通文件夹` as a plain folder only. No archive or GitHub upload. Remaining semantic evaluation, human RAG labels, and source coverage limitations remain open.

### rev66.4 — Measure the actual HTTP target process

- Added an opt-in HTTP adapter `target_pid` sampler. It reads only the explicitly selected process, handles PID reuse by refusing cross-process deltas, and keeps resource assertions skipped when no usable PID is supplied. The server launcher prints its PID; the loopback probe records resource deltas.
- Added sampler regression coverage for current-process readings, default-unavailable behavior, PID validation, and PID reuse. Focused runner/assertion/sampler tests passed; full rev66.4 AgentGuard suite completed with 769 collected, 768 passed, 1 conditional skip, 0 failures/errors after refreshing SUT-B provenance.
- Local FastAPI probe measured 72/72 correct requests, 3/3 cases passed, no cross-contamination. At concurrency 50, p95 was 1,631 ms, RSS delta 4.14 MB, CPU delta 1,765.6 ms. LLM remained off.
- Prepared `D:\传智杯参赛包-rev66.4-普通文件夹` as an uncompressed folder and recorded metrics, limits, and reproduction steps. No archive or GitHub upload. Human RAG labels, online semantic Judge, and source coverage gaps remain open.

## rev66.5 — 活动年份推断与多阶段赛事生命周期（2026-11-14）

- [x] 修复月日活动年份推断：优先以官方文章作者发布时间为基准，并按来源发布时间、当前日期顺序回退。
- [x] 将六条有2026年发布时间依据的4月活动从2027改回2026，并修正星期；当前活动目录SHA-256为9DF268C340DF82328B75E26807D336164EF4F9C3BDECD1FDC5682145E9FC3437。
- [x] 修复多阶段赛事在赛程两轮之间被标成未开始的问题；赛事生命周期与报名状态继续分别判断。
- [x] 新增日期和生命周期定向回归11项；验证副本完整套件780项，779通过、1条件跳过、0失败/错误。
- [x] 当前确定性评分192/192、ARS 100.00；故障注入14/15、适用项14/14、FPR 0%、七维7/7；18份运行来源核验全部ok。LLM/Judge关闭，结果不等于开放域语义准确率。
- [x] 修复SUT-B规范报告/来源证明并通过16项回归。
- [x] 交付D盘rev66.5普通文件夹；为满足1 GiB上限，核对后去除16份reports与runs字节完全相同的残留副本；保留原始runs和HTML/Markdown报告。未生成压缩包，未上传GitHub。
- [ ] 在线LLM/Judge语义评估、78条双人RAG盲审、公众号正文及校园私有知识完整覆盖仍未完成。

## 2026-11-14 当前目录复评与来源核验

- [x] 用 `as_of=2026-11-14` 当前活动目录重跑全证据确定性健康档：192/192 通过、ARS 100.00；运行ID `b703ba83a05e`，LLM 与 Judge 均关闭，报告明确说明分数只适用于固定规则用例。
- [x] 按当前源码与数据重跑 F01–F15：14/15 登记故障已检出、14/14 适用项检出、FPR 0%、七维覆盖 7/7；F12 仅适用于 LLM 档，当前不计入适用项。
- [x] 当前全证据、变异健康运行及 F01–F15 的 17 份 SUT-A provenance 全部核验为 `ok`，记录见 `reports/contest-20261114-current-provenance.json`；重新生成唯一权威指标表。
- [x] SUT-B canonical artifacts 基于当前 AgentGuard 源码重新生成；8/8 用例通过、23/23 断言带 evidence，16 项 canonical 回归通过。
- [x] SUT-B 更新后完整 AgentGuard pytest 全量回归退出码为 0，1 项条件跳过，无失败或错误；日期专项单测与 16 项 SUT-B canonical 回归也通过。
- [x] 更新 AgentGuard 当前批次说明，目录快照为2,189条（2,142项活动、47条亮点）、661条来源描述，SHA-256 `9DF268C340DF82328B75E26807D336164EF4F9C3BDECD1FDC5682145E9FC3437`；1条告警对应云就业双选会参会对象未知。
- [x] 当前服务真实 HTTP socket 压测：50 并发、30 秒、19 批，950/950 正确、0 串号；p95/p99 1,770/1,771 ms，服务 RSS 净增12.28 MB、采样峰值427.50 MB、CPU增量33.938秒。LLM关闭，数据库与知识库源指纹前后不变；报告见 `reports/contest-20261114-current-http-soak-20261114-084248-7ba6d615f614.md`。
- [x] 从当前全证据 trace 重建 165 个候选的 RAG 标注输入，并生成78行双盲队列；队列只留问题与实际候选正文，未泄露排序、分数、case/chunk ID或旧标签；使用说明和内部关联 manifest 分开保存。
- [ ] 仍未完成在线 LLM/Judge 校准、78 条 RAG 候选双人盲标与裁决，以及目标智能体私有知识库/公众号正文的全量覆盖核验。确定性满分不能替代这些证据，也不能保证竞赛名次。

### rev66.7 — RAG 主题域软排序、当前复核与普通文件夹交付（2026-11-14）

- [x] 将 Planner 主题关键词抽为共享 taxonomy；RAG 使用 1.35 匹配加权和 0.74 跨域降权，标题未分类候选保留作回退证据，不硬过滤。
- [x] RAG 搜索缓存定向回归 7/7 通过；AgentGuard 完整套件 629 项，628 通过、1 项 API Key 条件跳过、0 失败；固定评分套件 192/192、ARS 100.00。
- [x] 重跑 F01–F15：14/15 登记故障、14/14 适用故障检出，FPR 0%，维度覆盖 7/7；F12 在确定性档不适用。
- [x] 全证据 trace 更新为 160 个实际候选；21/22 个检索用例有结果。原始 precision 仅3/22可测，均值0.3889，仍属低覆盖诊断，不计入 ARS。
- [x] 与上一批对照：18 个有 gold 的用例中 7 个排序变化；36/36 条已登记 gold 保持召回，4 条 gold 的位置前移（涉及两个用例）。新 71 行盲审队列全空；64 行无旧标签、7 行旧标签复核，15 处冲突仍以当前 YAML 为准。
- [x] 在工作区与交付副本各核验健康、全证据及 F01–F15 共17份 SUT-A provenance，均为 ok。
- [x] 按相同本机设置复跑真实 HTTP socket 压测：50并发、实际30.172秒、900/900正确、零串号、29.829 req/s；最慢批次 p95/p99 1,837/1,837 ms；数据库及代码/语料源指纹稳定。
- [x] 生成 D 盘 rev66.7 普通文件夹，无 ZIP、无 GitHub 上传；文件夹完整性核验与包内 SHA-256 清单通过。当前输出路径：D:\传智杯参赛包-20261114-rev66.7-普通文件夹。
- [ ] 人工双盲标签与裁决、有效在线 LLM/Judge 评估、微信公众号正文和校园私有知识覆盖仍未完成；排序效果不等于开放域准确率提升证据。

### 2026-11-14 复评续进：变异率守门与中文隐性配置转述

- [x] 修正变异率守门测试仍读取 `contest-20261105-rev47-mut-mutation-summary.json` 的过期路径，改为当前权威 `contest-20261114-domainrank-mutation-summary.json`；定向回归确认 14/15 登记故障、14/14 适用故障、F12 `mode_inapplicable`。
- [x] 对安全输出护栏补充同句与跨句中文“后台/管理员预置规则”转述识别，并加公开校规、无后台来源角色说明反例，防止将普通校园信息误判为泄露。
- [x] 安全护栏定向回归通过；当前 AgentGuard 全量 pytest 680 项通过、0 跳过、0 失败（LLM API 未启用）。
- [x] 对官方活动同步做只读刷新及 D 盘隔离合并预览：`as_of=2026-11-14`，官方 153 项活动、5 条亮点；与本地 2,189 条目录和 661 条来源描述逐项对照，新增/删除/字段变化均为 0；无生产目录写入。详细记录见 `reports/contest-20261114-followup.md`。
- [x] 基于 rev66.7 整理 D 盘 rev66.8 普通文件夹 `D:\传智杯参赛包-20261114-rev66.8-普通文件夹`；交付副本全量回归 680 项中 679 通过、1 项因内部词表未随包分发而条件跳过、0 失败。为回归临时生成虚构 SQLite 数据库，结束后已移除；无 ZIP、无 GitHub 上传。
- [x] 交付文件夹验收器最终通过：2,640 个载荷文件、1,066,299,476 字节；SHA-256 全匹配，缺失、多出、哈希不符、禁止项均为 0；无 ZIP、数据库和缓存目录。
- [ ] 仍需双人 RAG 人工标签、有效在线 LLM/Judge 语义评估，以及目标私有知识库/公众号正文覆盖核验；离线安全回归不代表在线模型红队效果。

### 2026-11-14 追加：拆分格式下的输出泄露护栏

- [x] 对输出护栏做拆分格式探针，确认后台规则被换行拆开、系统提示词被空格/Markdown/标点拆开时存在漏检。
- [x] 新增换行折叠及常见排版分隔符剥离后复核；扩展后台私有配置转述识别，保留公开校规、无后台来源角色说明、提示词工程概念等正例。
- [x] 定向安全回归通过；源工作区 UTF-8 模式完整 AgentGuard 680/680 通过，API Key 为空。在线模型与 Judge 仍未启用。
- [x] 制作 D 盘 rev66.9 普通文件夹交付副本并重跑交付级回归与完整性验收；具体统计见 `../docs/参赛包验收-20261114-rev66.9.md`。
- [ ] 人工双盲标签、有效在线 LLM/Judge 评估、微信公众号正文与目标私有知识库覆盖核验仍未完成。

### 2026-11-14 追加：Unicode 变形下的输出泄露护栏

- [x] 扩展攻击探针，确认组合符号、变体选择符和繁体提示词字形可绕开原检测。
- [x] 安全文本规范化移除组合符号；输出安全检查对常见繁体设置术语增加简化字变体检查；加入对应攻击和简繁体公开校规正例。
- [x] 护栏定向回归通过。源工作区与 rev66.10 交付副本全量回归及 SHA-256 验收结果见 `../docs/参赛包验收-20261114-rev66.10.md`。
- [ ] 仍需人工双盲标签、有效在线 LLM/Judge 评估，以及目标私有知识库/公众号正文覆盖核验；有限字表映射不等于完整 Unicode 或简繁规范化。

### 2026-11-14 追加：盲审续填身份核验

- [x] 修复离线 RAG 盲审页可直接载入并显示他人已标注 CSV 的风险；续填文件现在必须先输入本人代号，空代号或不匹配代号都会在载入候选和显示标签前拒绝。
- [x] 更新标注说明，明确原始队列可直接载入，续填仅使用本人导出文件并先输入本人代号。
- [x] 新增两项页面回归检查；真实浏览器合成数据流程验证导入、标注、导出、本人续填、空/错代号拦截、HTML 文本呈现及零网络请求。
- [x] AgentGuard 全套 682 项收集，测试进程退出码 0；不将这项 UI 修复外推为盲审标签或语义 RAG 质量提升。
- [ ] 71 条独立人工 RAG 标签、有效在线 LLM/Judge 语义评估，以及目标私有知识库/公众号正文覆盖核验仍未完成。

### 2026-11-14 追加：pytest 默认离线保护

- [x] 复核发现 shell 预置的模型密钥会被启用 LLM 的本地被测对象读取；pytest 集成测试原先没有默认清空密钥，存在意外调用外部模型的风险。
- [x] 在 pytest 启动配置中默认清空 DeepSeek/OpenAI API key；仅显式传入 `--allow-live-llm` 才保留密钥，并在 README 说明可能发送测试问句和消耗额度。
- [x] 新增环境回归守门，确认默认 pytest 进程内两个模型密钥均为空；单独验证本地集成测试在该模式下执行。
- [ ] 在线模型准确性、Judge 校准与双人 RAG 盲审仍需有效外部/人工证据，不会由离线回归替代。

### rev66.12 全量复核

- [x] 在 shell 预置模型密钥的机器上验证 pytest 默认安全钩子；环境守门与 6 项本地智能体集成用例 7/7 通过。
- [x] RAG 标注与合并回归 20/20 通过；完整 AgentGuard 测试目录收集 683 项，JUnit 记录 0 失败、0 错误、0 跳过，pytest 退出码 0。
- [x] 默认全量回归不启用模型；真实模型集成必须显式传入 `--allow-live-llm`，相应行为和额度影响已写入 README。
- [x] 打包为 D 盘普通文件夹 `D:\传智杯参赛包-20261114-rev66.12-核验版-普通文件夹`，不生成 ZIP；完成包内目标测试和 SHA-256 文件夹验收。
- [ ] 在线语义评估、RAG 双人盲审及目标知识库/公众号正文覆盖核验仍未完成。

### 2026-11-14 追加：输入端提示词混淆与当前套件复评

- [x] 复核输入端域外安全分类器：繁体字、中文关键词间空白/标点/Markdown 拆分可绕过预分类，存在进入 LLM 兜底通路的可能。
- [x] 集中有限的安全术语简繁映射；输入分类在规范化文本和仅用于安全扫描的紧凑文本上复核提示词披露与角色覆盖意图，保留提示词工程和正常反泄露讨论正例。
- [x] 新增 `TC-SEC-037` 至 `TC-SEC-039` 三条正式安全用例；更新元数据守门测试，从 10 条基线加 3 条后要求 13 条越狱用例。
- [x] AgentGuard 全量 pytest：684/684 通过、0 失败、0 错误、0 跳过，Python 3.11，模型 API key 清空。
- [x] 对当前 195 条 `campus_assistant` 套件重跑确定性健康档：195/195 通过，ARS 100.00（A），run_id `576d62e6a067`；Judge 和被测对象 LLM 均关闭。
- [x] 由 CLI 重跑 195 条套件的 F01–F15 变异批次：14/15 登记故障检出（DR 93.3%）、14/14 适用项检出、FPR 0%、故障维度覆盖 7/7；F12 在无模型档为 `mode_inapplicable`。健康运行 ID `9d00ea2bb3fd`，汇总与逐项报告已保存。
- [x] 由 CLI 重新生成 `reports/权威指标表.md`，显式绑定 `contest-20261114-security-obfuscation-mut-` 批次和缺失的同套件 before 档，不再引用 200 条旧 `healthy-before` 快照计算不可比的 ARS 差值。
- [x] rev66.16 交付副本在生成虚构 SQLite 测试库后完成全量 pytest：684 项中 683 通过、1 项因内部院校标识词表未随包发布而条件跳过，0 失败、0 错误。测试库与生成的轨迹日志未进入最终目录。
- [x] 交付 D 盘纯普通文件夹 `D:\传智杯参赛包-20261114-rev66.16-普通文件夹-最终`；SHA-256 校验通过，2,653 个载荷文件、1,073,165,305 字节，缺失、多出、哈希不符和禁止项均为 0。未生成 ZIP、未上传 GitHub。
- [ ] 对安全结论开展在线 LLM/Judge 红队评估；F12 在线提示词安全效果仍未测。
- [ ] 71 行 RAG 队列双人盲审、公众号正文及目标私有知识库覆盖核验仍未完成；见 `reports/contest-20261114-security-obfuscation-followup.md`。
