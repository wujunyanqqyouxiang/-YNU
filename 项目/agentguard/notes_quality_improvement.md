# Notes: Contest Agent Quality Improvement

## Multi-hop retrieval repair

Question: “我申请国家励志奖学金的话，综测要求是多少？如果够条件，困难认定要达到什么等级？”

### Local source clauses

- `方案/知识库/01-某大学本科生国家励志奖学金评定实施办法.md` 第五条: no course retakes during the assessment year, composite score generally at least 80, and recognition as an economically disadvantaged student.
- `方案/知识库/03-某大学家庭经济困难学生认定工作实施办法.md` 第二十一条: hardship recognition is a prerequisite; each program's grade requirements follow its own implementation rules.
- The same recognition policy, 第九条 and 附录: three grades, 特殊困难 / 困难 / 一般困难.
- Safe answer: the retrieved award rule does not list a minimum hardship grade; do not promise approval for a particular grade, and refer the student to the current annual notice.

### Root causes fixed

- The old subqueries never explicitly requested the grade definitions. The definition clause uses “困难程度” rather than the earlier filter's phrases, so it was discarded.
- Citation assembly narrowed to the target award document and dropped useful cross-document evidence.
- The deterministic answer cited only chunk identifiers, so semantic fact assertions could not bind the condition to source excerpts.
- The retrieval trace omitted structured document numbers; rule-based faithfulness therefore could not verify citations containing formal document numbers.

The fix adds targeted grade queries, widens focused evidence to include the grade clause and appendix, chooses cross-document citations, renders source excerpts and document numbers, preserves `doc_number` in the trace, and uses it in the same-item faithfulness evidence check.

## Candidate audit

The reproduced query returned 10 unique candidates. Four are relevant: 2024 recognition policy 第二十一条, 第九条, 附录; 2025 award policy 第五条. Six are not direct evidence for the question: conscription FAQ preface, superseded scholarship comparison appendix, physical fitness rule 第十三条, recognition policy 第十条, award materials 第十条, and award validity 第十一条.

## Verification

- `python -m pytest tests/test_rag_metrics.py -q`: 31 passed, including a correct-document-number case and a fabricated-document-number counterexample.
- AgentGuard Runner for TC-RAG-002: 1/1 pass, 0 fail, 0 error.
- Context recall 1.0000; context precision 1.0000 on this labeled candidate set; rule-based faithfulness 1.0000; semantic facts pass.
- Online Judge skipped because no API key was configured. No human blind review was performed.
- Local `test_composite_scholarship_question_retrieves_and_answers_hardship_grade` checks the answer, all four retrieved clauses, and document-number trace propagation.

## Limits and next work

This validates one question against the local de-identified policy corpus; it does not establish complete coverage of real university rules or all RAG cases. Rule-based faithfulness is a hard-token source check, not semantic entailment. Eighty-two candidate rows still await human blind review. Next: broader regression, rerun authoritative evidence, and continue fixing high-severity reproducible gaps.

## 2026-11-04 后续健康档复核

- 完整 AgentGuard 健康档 `contest-20261104-ragfix-healthy`，run_id `bdaad08b485f`：192/192 pass、ARS 100.0、六维全 100；本地确定性模式，Judge 关闭。它不测 mutation DR/FPR，也不替代原权威评分批次。
- 22 个 RAG 用例：最终上下文 recall 18/22 可测、已测均值 1.0000；precision 18/22 可测、已测均值 1.0000；规则 faithfulness 22/22、均值 1.0000；answer relevance bigram 22/22、均值 0.5444（仅词面代理）。TC-RAG-002 为 1.0000 / 1.0000 / 1.0000 / 0.7419。
- provenance 状态 `ok`；27 项比较，12 项动态字段按设计跳过。
- 单元与多跳定向回归通过；F 盘恢复后，受中断影响的六个 pytest 模块通过。全量 pytest 重跑再次被 F 盘断连中断，因此全量 pytest 仍未确认通过。
- 82 条候选盲审、在线 Judge/语义相关性验证、变异重测仍未完成。规则型 faithfulness 不是语义蕴含证明。

## 最终回归与新评分批次（2026-11-04）

- 完整 ASCII 路径副本全量 pytest：641 passed、2 skipped、0 failed（643 项）；未复制 `.env`，`DEEPSEEK_API_KEY` 置空。核心产品、RAG 指标和回归用例 SHA-256 与原工作区一致。
- 新正式批次 `contest-20261104-ragfinal-`：健康档 192/192、ARS 100.0（确定性档，Judge 关闭）；F01–F15 检出 14/15，FPR 0%，覆盖 7/7。权威表和 Markdown/HTML 报告已同步回原工作区。
- 新批次 16 份健康/变异评分 run 的 provenance 在原工作区均为 `ok`（各 27 项比较、12 项动态字段跳过）；mutation-summary 是聚合文件，无单独 provenance。
- TC-RAG-002 与金额/条件相关回归通过。RAG recall/precision 各 18/22 可测、已测均值 1.0；规则 faithfulness 22/22 均值 1.0；answer relevance bigram 均值 0.5444，非语义指标。
- 仍待：82 条候选人工盲审、在线 Judge 与在线 LLM、语义相关性人工/模型校准。不可把当前规则分数当作语义完美保证。


## 2026-11-04 标题直达与最终答案断言补强

- 根因：直接询问已知制度标题时，目标文档若仅有标题没有正文，旧逻辑仍可能用语义相近的其他政策作答；其中一个样例还因没有可评分候选被错误路由为无关问题。
- 修复：检索按明确命名的文档收窄；目标只有标题时通过制度问答路由并确定性说明“已定位标题、正文未获取”，不调用相似文档补空。TC-RAG-021/027 增加最终答案级排除断言；TC-RAG-005 增加缺证拒答答案断言。
- 验证：定向产品回归与 6 条窄制度检索回归通过；AgentGuard 完整健康档 192/192 通过、ARS 100.0、Judge关闭。TC-RAG-021/027 的 F07 故障注入均被检出。补充运行 run_id `da9b789cc609` 仅是健康复核，不声称重跑完整 mutation DR/FPR。
- 完整 pytest 在恢复后的工作区执行进程退出 0、未见失败；rev29 参赛包独立全量回归为 644 项收集、642 通过、2 条件跳过、0 失败，验收记录见 dist/AgentGuard-参赛包-20261104-rev29-验收.md。
- 未解决：78 条盲审标签仍为空；在线 Judge/语义评估仍无有效结果；语料与微信公众号/目标私有知识库覆盖仍不完整。规则代理分数不等于语义完美。当前工作区与 rev29 包均测得 title_only=124；历史 v7 的 0 条结果不适用于当前包。

## 2026-11-04 UniPolicy runtime-data provenance follow-up
- F: workspace restored. The four relevant AgentGuard files are byte-identical to the rev32 extracted baseline; root and AgentGuard worktrees contain many pre-existing uncommitted changes. Do not reset, clean, or stage them.
- UniPolicy Settings loads `unipolicy/config/default.yaml`, may layer an optional `config_path`, has an effective `st.cfg`, reads `st.version_clues`, and loads/builds `st.index_dir/index.pkl`; first build also writes `version_graph.json`. Logs are outputs and are excluded.
- Active default corpus is synthetic. `var/index-synthetic/index.pkl` (90,516 bytes) and `version_graph.json` (356 bytes) exist. A separate `index-real` cache exists; the manifest must inventory only the cache actually used by `st.index_dir`, never enumerate or disclose contents/absolute paths.
- Runtime manifest rows should use logical relative aliases only, contain `sha256`, `present`, and `mutable_by_tests=false`, and include a canonical effective-config fingerprint without exposing the values. External paths must map to safe aliases; errors must not echo exception paths.
- Changing `agentguard/adapters/unipolicy_agent.py` changes the source tree fingerprint included in SUT-A provenance. Existing final2/ rev32 runs remain historical; new evidence needs new run IDs and a new package.
- Git commands initially hit the removable-drive ownership warning; use a command-scoped `safe.directory` option if needed. Do not change global Git configuration.

## Rev33 delivery closure — 2026-11-04

- Added `UniPolicyAdapter.runtime_data_manifest()` using logical aliases and fingerprints only. The manifest does not expose absolute paths, configuration contents, or logs. Canonical SUT-B tests and report generation now include this runtime provenance.
- Refreshed SUT-B evidence and the affected final3 SUT-A batch. Full deterministic health run `contest-20261104-policy-title-route-final3-healthy` (`96c00e466ff7`) scored 192/192, ARS 100.00 with Judge disabled. Mutation batch detected 14/15 registered faults, 14/14 applicable faults, with 0% FPR and 7/7 dimension coverage; F12 remains inapplicable to deterministic mode.
- SUT-B runtime fingerprint covers five read-only inputs and stayed stable with zero unexpected changes. `verify_provenance.py` validated all 18 records (17 SUT-A plus SUT-B) as `ok`, 27 comparisons and 12 intentional dynamic skips per record.
- Built rev33 ZIP `AI智能体测试挑战赛-云小助与AgentGuard-20261104-rev33.zip`, 42,246,335 bytes, SHA-256 `5b39b4700921338dadf460fea54b1a9d4fc470ecde0cd3bf8b6dc575ada07726`. It contains 2,162 files and 6 directory entries; all 2,161 payload files covered by `SHA256SUMS.txt` match the stage, archive, and independent extraction. No duplicate paths, missing/extra/mismatched payloads, blocked database/cache files, credential files, private labels, or internal review manifest.
- Independent extracted-package pytest: 653 collected, 651 passed, 2 conditional skips, 0 failed, 0 errors. The skips require an internal leak-pattern list not shipped in the package and a local `.env`-shaped fixture; the JUnit file is `C:\CodexAgentGuardVerify_20261104\rev33-pytest.xml`.
- ZIP secret scan passed. SUT-A RAG coverage remains recall 18/22, precision 18/22, rule-based faithfulness 20/22, and character-bigram relevance 0.5687; these are partial coverage and lexical/rule proxies, not semantic accuracy. The public blind queue has 78 blank labels (72 without prior labels, 6 with historical labels awaiting fresh review).
- Visual DOCX review is still open. The canonical renderer stopped because `soffice.exe` is unavailable; a Word COM fallback returned `RPC_E_CALL_REJECTED` and produced no PDF. No visual layout pass is claimed.
- Remaining external work: two independent human label sets, a valid online model/Judge evaluation (the prior smoke request returned HTTP 402), review of target-agent private KB and WeChat-source coverage, and DOCX page rendering. Do not interpret ARS 100.00 as open-domain semantic perfection or as a guaranteed competition placement.


## 2026-11-05: GitHub CI baseline audit

- Remote feature branch: `codex/activity-date-coverage-20261104`, current head before this CI change: `c2c1ffc631f7e8edba0000b0a15ab2f55596e48e`.
- The repository has no `.github/workflows` directory; default branch is `main`.
- AgentGuard is tested from `agentguard/` using `python -m pytest`; `pytest.ini` selects `tests/`. Python 3.11 is the documented runtime. CI must install both `agentguard/requirements.txt` and `yxy-agent/requirements.txt` because the integration tests exercise the SUT.
- Workflow policy: no API secrets, `contents: read`, checkout credentials disabled, deterministic thread limits set, and skip reasons printed. The expected private leak-pattern test remains an explicit conditional skip in a clean repository checkout.
- Local worktree has unrelated staged changes and temporary files. Only the CI workflow and the task/notes entries for this increment should be published.

## 2026-11-05: GitHub regression CI first-run diagnosis and correction

- Initial workflow commit: `d290b0cef1b86cb826b1b0bb767ba1b443a1ff14`; GitHub Actions run `41943923402` completed with failures.
- The first workflow ran tests from the repository checkout. That checkout did not include the same packaged release root, lock file, included UniPolicy SUT, and release evidence layout used by the accepted rev44 isolated test. The run showed 18 failing assertions across release- and source-sensitive tests; it is a failed diagnostic run, not a clean package acceptance result.
- Updated CI to rebuild the newest split release from its checked-in assembly metadata, verify the individual part sizes and full SHA-256, verify ZIP CRCs and reject traversal paths, extract to a fresh temp folder, install the package's pinned `requirements-lock.txt`, and execute the complete suite from the packaged AgentGuard test directory.
- Local syntax checks passed for the workflow and embedded Python verifier. The verifier reconstructed and checked rev44: 56,642,512 bytes, SHA-256 `4cc950510b3e815d72ae1cd630757c5ae3f16067c786367ca87dae9d0dea81e2`; it found one package lock and one AgentGuard test root.
- Corrected GitHub run is pending. Do not report a pass until Actions finishes successfully.

## 2026-11-05: CI package precondition failure

- Corrected workflow run `41945203191` verified and extracted the rev44 archive and installed its exact locked dependencies, then failed in five tests.
- Four SUT-A failures shared one root cause: the release deliberately omits the generated SQLite `campus.db`. The accepted isolated validation builds it with `yxy-agent/data/build_mock_db.py` before pytest; the workflow had omitted that step. A local clean extraction reproduced the same missing `students` table in the adapter trace.
- Added the deterministic synthetic database build after dependency installation and before pytest. It uses only the packaged generator and synthetic records.
- One separate failure remains in `test_sutb_provenance_verifier_uses_the_declared_adapter`: the recorded UniPolicy runtime-data read-only hash differs from the current hash. Do not skip it; inspect which runtime input changed and make the provenance check portable/reproducible.
- Re-run the corrected GitHub suite after uploading this fix; report only the actual Action result.

## 2026-11-05: CI environment and generated database follow-up

- Run 41946484726 stopped in the database build step before pytest. The package-root environment variable line contained a literal backslash-n, so the next variable was appended to the path. Corrected the Python source to emit a real newline.
- The local rev44 extraction was given a fresh synthetic database with the packaged builder. Six focused cases then passed, covering unknown-student short-circuiting, graduate exclusion, award/date behavior, and SUT-B provenance.
- The previous Ubuntu run's sole remaining test mismatch was the raw hash of UniPolicy's generated index cache. Its LSA cache uses NumPy eigendecomposition, and a binary pickle hash is not a cross-platform semantic fingerprint. To validate the intended Windows delivery environment, the blocking workflow now uses windows-latest; Linux portability of this cache fingerprint remains an open item and is not claimed as solved.
- The corrected workflow YAML and embedded package verifier were syntax-checked before upload. Wait for the Windows Actions result before reporting the CI baseline as passing.

## 2026-11-05: Windows Actions console encoding

- Windows run 41947316427 completed checkout, Python setup, package SHA/CRC validation, and archive extraction. It failed in the verifier's success message because the runner's default cp1252 console could not print the Chinese archive name; pytest and database generation had not started.
- Added Python UTF-8 mode and UTF-8 stdio settings in the job environment. The failure is a runner output-encoding issue, not an archive or product-test failure.
- Re-run with the UTF-8 environment; do not claim CI success until the full package suite completes.

## 2026-11-05: Windows environment-variable syntax

- Run 41947528153 completed package verification/extraction after UTF-8 was enabled, then failed installing dependencies because the default Windows PowerShell treated Bash-style $AGENTGUARD_REQUIREMENTS as an empty PowerShell variable.
- Explicitly use pwsh for dependency installation, synthetic database generation, and pytest. Read GitHub-provided variables through $env:AGENTGUARD_REQUIREMENTS, $env:AGENTGUARD_PACKAGE_ROOT, and $env:AGENTGUARD_TEST_DIR.
- The next Actions run must validate the complete flow; do not count setup success as pytest success.


## 2026-11-05: Windows package CI runtime-fingerprint diagnosis

- Actions run `41947834233` reconstructed the rev44 package, installed its locked dependencies, generated the clean synthetic database, and collected the full suite. Exactly one test failed: the SUT-B provenance verifier; one unrelated leak-pattern check was conditionally skipped because its private wordlist is intentionally absent.
- The recorded and Actions-computed aggregate runtime-input hashes were `dde9f7bc4d7f2985a15167da189437469ef2bad9967271e1886d77b85518c4d1` and `a7f91e5d16e333aff67db18f1e3daf2a4ae8a953adc0f0bdb7c22fadfadefc4b`. The old verifier output shortened the per-file maps, so the exact path is not yet established.
- A clean local extraction of the same rev44 archive passes the SUT-B verifier after the same synthetic DB build under Python 3.11.9 / NumPy 2.4.4. Repeating with the workflow's one-thread environment variables also passes locally. This rules out the local thread setting as a sufficient explanation; it does not prove the cause on the hosted runner.
- Added a workflow diagnostic that prints only the five logical runtime-input aliases and their recorded/current hashes before the full test suite. No absolute paths, configuration values, or cache contents are emitted.
- Next: use the uploaded workflow run to identify the exact differing path, then correct the provenance design without disabling the SUT-B gate.


## 2026-11-05: Windows Actions regression completed

- Workflow run [41949307685](https://github.com/wujunyanqqyouxiang/-YNU/actions/runs/41949307685), commit `23f80f3650b33b96220b58a76d3181349c3aba7e`, completed on `windows-latest`.
- The pre-test step initialized the active UniPolicy cache and compared its logical input hashes with `runs/sutb-run.json`: all 5 file aliases matched and the aggregate SHA-256 matched `dde9f7bc4d7f2985a15167da189437469ef2bad9967271e1886d77b85518c4d1`.
- Full package pytest reached 100%: 658 collected, 657 passed, 1 conditional skip, 0 failures/errors. The skip is the leak-pattern check that requires the internal wordlist excluded from the public package.
- The earlier run `41947834233` had one SUT-B runtime-fingerprint mismatch; the successful diagnostic run did not reproduce it. The precise cause remains unconfirmed. This is evidence for the Windows packaged workflow only; Linux and other-host portability remain open.
- Renamed the workflow step to state that it initializes the UniPolicy cache before reporting fingerprints. No product behavior or test gate was changed.


## 2026-11-05: Intermittent UniPolicy cache hash confirmed

- Follow-up Windows run [41950498334](https://github.com/wujunyanqqyouxiang/-YNU/actions/runs/41950498334) failed the same single SUT-B provenance test, while the earlier [41949307685](https://github.com/wujunyanqqyouxiang/-YNU/actions/runs/41949307685) passed.
- The path-level diagnostic confirmed the only differing logical input is `var/index-synthetic/index.pkl`: the run record has SHA-256 `2a2b6aac8d875d4201a4ebad5924edfec1d726af4b4eabccdc574f35ee93b1e5`; one clean hosted rebuild produced `729071e0ce1f0491131b746d8d8f70786bb5770116741dc53251cde433f6c69e`. Other runtime input hashes match.
- The active cache is generated from the synthetic corpus by the packaged UniPolicy code, which uses NumPy `linalg.eigh`. Evidence establishes a host-generated raw-pickle fingerprint drift; it does not yet establish which internal array bytes differ or prove that query answers changed.
- Corrective path: package the exact synthetic cache associated with the recorded run and include both cache files in the SHA-256 manifest. This makes the provenance check consume the same recorded bytes instead of rebuilding them on the Actions runner. Real-corpus caches and the generated student SQLite database remain excluded.
- The prior run 41949307685 passed 657/658 with one conditional private-wordlist skip; that result is intermittent and is not treated as a stable fix.


## 2026-11-05: rev45 synthetic cache patch prepared

- Built an additive patch over the accepted rev44 package. It contains the updated package README, the updated SHA-256 manifest, and the two synthetic UniPolicy index files associated with the recorded SUT-B run.
- Patch archive: 161,938 bytes, SHA-256 `1acb228dbb928cc88078960c5a24ec99ac65aa5aaf9f4b666015bb37dc8f193a`; 9 numbered parts.
- The index cache SHA-256 matches the SUT-B run record (`2a2b6aac...`); version graph SHA-256 is `aed3781f...`. The package includes only this synthetic index; real-corpus indexes, `.env`, API keys, and the generated campus SQLite database remain excluded.
- Applied the patch to a clean rev44 extraction and checked every manifest payload: 2,221 expected files, zero mismatches, zero extras, zero missing.
- Added `apply-rev45-synthetic-cache.ps1` to reconstruct the patch from its split files, validate size/SHA/ZIP paths, apply only four declared paths, and verify the complete payload manifest. GitHub Actions applies this patch before building the database and running tests.
- Pending: complete patched Actions run and repeatability check. Previous runs were intermittent before bundling the recorded cache.

## 2026-11-05: rev45 patched package CI passed

- Workflow run [41952810520](https://github.com/wujunyanqqyouxiang/-YNU/actions/runs/41952810520), commit `91fd5340a50c44294c77cd7d1e43f241e1d643c5`, applied the rev45 patch to rev44 before building the synthetic campus database and running pytest.
- The patch helper validated all 2,221 payload hashes with zero mismatches, extras, or missing files. The pre-test runtime diagnostic reported all five logical inputs matching; the aggregate hash equals the SUT-B run record (`dde9f7bc4d7f2985a15167da189437469ef2bad9967271e1886d77b85518c4d1`).
- Full Windows package suite: 658 collected, 657 passed, 1 expected skip, 0 failed/errors. The skip is the check requiring the internal leak-pattern list intentionally omitted from the public package.
- The intermittent raw pickle mismatch is addressed by distributing the exact synthetic cache already recorded by `sutb-run`, so CI no longer generates that NumPy-derived index. The package includes only the synthetic cache; it still excludes real-corpus indexes, `.env`, credentials, and the generated campus SQLite database.
- At this stage, the README and acceptance report described rev45 as rev44 base plus an integrity-checked cache patch. The later Windows + Ubuntu matrix acceptance is recorded below.

## 2026-11-05: rev45 Windows and Ubuntu package CI passed

- Workflow run [41954713011](https://github.com/wujunyanqqyouxiang/-YNU/actions/runs/41954713011), commit `c4ecc94814ae2c46e768ccd8fc360215f026396e`, completed successfully on both `windows-latest` and `ubuntu-latest`.
- Both jobs verified the same seven-part rev44 archive, applied the nine-part rev45 synthetic-cache patch, installed the locked dependencies, built only the clean mock campus database, and ran the full packaged offline suite.
- Each platform collected 658 tests: 657 passed, 1 expected conditional skip, 0 failed, 0 errors. The skip is `test_offtopic_gate.py`, which requires the private leak-pattern wordlist intentionally excluded from the distributed package.
- Runtime provenance matched on both platforms: all five logical inputs and aggregate SHA-256 equaled the recorded SUT-B run (`dde9f7bc4d7f2985a15167da189437469ef2bad9967271e1886d77b85518c4d1`).
- The rev45 cache patch therefore has package-level verification on Windows and Ubuntu. macOS and other CPU/BLAS environments remain untested; the semantic and private-data coverage gaps listed above also remain open.

## 2026-11-05: Final workflow change verification

- The commit that records the acceptance and adds documentation-only path filters (`ccd79feb7e6d557a576044ee63efa55226b300d1`) triggered Actions run [41955933841](https://github.com/wujunyanqqyouxiang/-YNU/actions/runs/41955933841). Both Windows and Ubuntu jobs and their full package test steps completed successfully.
- The run reapplied and verified the 2,221-payload patch, matched all five SUT-B runtime fingerprints on both platforms, and reported the expected private-wordlist skip. Detailed test counts remain in the acceptance run above.

## 2026-11-05: Checkout-reproducible source regression gate

- The first current-source CI run showed that several AgentGuard tests require release-only run snapshots, the optional UniPolicy SUT, mutation artifacts, or the outer delivery layout. The extracted verified package suite already exercises those delivery checks in full.
- Initial passing run 41960312860 retained the full package suite and ran checkout-reproducible source tests while temporarily excluding five artifact-bound modules. Follow-up run 41962357082 (below) narrows this to one source-module exclusion and per-test skips.
- Made `test_scoring_refuses_to_output_metrics_without_labels` self-contained by generating a temporary synthetic benchmark and an all-blank label sheet. It no longer depends on the omitted frozen v8 benchmark file.
- GitHub Actions run [41960312860](https://github.com/wujunyanqqyouxiang/-YNU/actions/runs/41960312860) passed on Windows and Ubuntu. Each platform collected 658 package tests: 657 passed and 1 expected private-wordlist skip, with 0 failures/errors. All five logical runtime input hashes matched the recorded SUT-B run.
- The checkout-reproducible source suite also completed successfully on both platforms. Its expected skips remain tied to absent historical snapshots, blind-review packets, and the internal leak-pattern wordlist. The new synthetic empty-label test ran in this suite.
- macOS and other hardware/BLAS environments remain unverified. Human-reviewed labels, online semantic Judge evidence, and private knowledge/WeChat coverage gaps remain open.

## 2026-11-05: Artifact-specific source-test skips

- Restored `test_analysis.py`, `test_regen_reports.py`, `test_second_sut.py`, and `test_verify_release_guards.py` to checkout-level CI. Tests skip only when the checkout lacks their release-only run snapshots, mutation helper, UniPolicy case suite, or outer-delivery marker; the extracted package has no Git checkout marker, so missing release artifacts still fail the package tests.
- The source step now excludes only `test_sutb_canonical.py`, whose assertions require SUT-B release provenance snapshots. The full extracted-package gate still runs that module.
- GitHub Actions run [41962357082](https://github.com/wujunyanqqyouxiang/-YNU/actions/runs/41962357082) passed on Windows and Ubuntu. The full package suite passed on both; each platform matched all five logical runtime input hashes. The expanded checkout-level source suite also completed successfully on both platforms, with 23 expected artifact-related skips per platform.
- The source run now executes the generic analysis, report-regeneration, shared-suite schema, and release-guard tests wherever their required inputs are present. The synthetic empty-label test remains checkout-independent.
- Human-reviewed labels, online semantic Judge evidence, private knowledge/WeChat coverage, macOS, and other hardware/BLAS environments remain unverified.


## 2026-11-05: Directional activity week ranges

- Reproduced a user-facing parser defect: “近一周/近两周” entered the future-window branch, and inclusive endpoints made one/two-week windows 8/15 dates.
- Updated the parser so past lookbacks end today and contain exactly 7/14 calendar dates; future “一周/两周” and “周内” ranges start today and contain exactly 7/14 dates. The existing “未来7天” behavior remains a seven-date window.
- Added a frozen-date regression covering six past/future phrases in `agentguard/tests/test_current_features.py`. Source commits: `94d776c3312ca0e4a990dbb838acb23fb64da445` (fix) and `2cba41a229677619587c56f7df179b48e097b335` (regression).
- GitHub Actions [run 41970399470](https://github.com/wujunyanqqyouxiang/-YNU/actions/runs/41970399470) completed successfully on Windows and Ubuntu. On each platform, the current rev45 packaged suite ran 658 cases (657 passed, 1 expected skip for the private leak-pattern wordlist); the current checkout suite ran 643 cases (619 passed, 24 expected skips: 23 release-artifact/second-SUT omissions and the same private wordlist). All five logical UniPolicy runtime-input fingerprints matched on the package gate.
- Scope boundary: the rev45 archive predates these source commits and was not rebuilt by this run. The new date behavior is covered by current-checkout source regression; a refreshed contestant archive is still required to deliver this fix in the ZIP. This deterministic date-filter check does not establish semantic answer accuracy or improve the separately reported RAG-label coverage.

## 2026-11-05: rev46 full package and date-window fix verified

- Published rev46 full archive in commit 92ac2708798fdb9c6c628c8b0af5be9416019123; its SHA-256 is 3348b87b1fc5b262ad5e431b61a3fbde7134906bccef72d94e73c96c06ec7e9a (55,056,472 bytes, seven parts).
- Local manifest, ZIP CRC, every archive member, split reassembly, and assemble-rev46.ps1 -VerifyOnly all passed.
- GitHub Actions run 41978713624 passed on Windows and Ubuntu. Per platform: full package 658/659 passed, 1 expected private-wordlist skip; source checkout 619/643 passed, 24 expected skips for absent release snapshots, second SUT, and private wordlist; 0 failures. All five UniPolicy logical input hashes matched aggregate dde9f7bc4d7f2985a15167da189437469ef2bad9967271e1886d77b85518c4d1.
- rev46 contains the “近一周/近两周” direction and 7/14-calendar-day correction plus frozen-date regression. See docs/参赛包验收-20261105-rev46.md for full evidence and coverage limits.

## 2026-11-13: RAG gold-review count integrity gate

- Added a release-blocking check to `tools/check_rag_gold.py`: every `gold_clauses_complete: true` case must have `gold_provenance.n_relevant` and `n_irrelevant` counts matching its current `gold_clauses` and `confusable_negatives`; a clause cannot be both positive and negative. The audit JSON includes any mismatches.
- Added a synthetic regression for stale counts and overlapping labels, and extended the packaged-corpus gold audit assertion. The current complete RAG cases have no count mismatches; no labels or benchmark scores were changed.
- Verification: `python -m pytest tests/test_rag_aggregation.py -q -rs` — 30 passed, 2 skipped because the historical `contest-20261104-ragfix-healthy.json` snapshot is absent from this workspace. `git diff --check` passed.
- This gate catches stale annotation metadata; it does not replace the outstanding independent blind review, online Judge/LLM evaluation, or broader campus/WeChat source coverage. Changes remain local and have not been pushed.

## 2026-11-13: rev52 RAG double-blind handoff refreshed

- Rebuilt the raw-candidate trace from the final rev52 full-evidence run `d5764f94755b`. Compared with the 2026-11-05 trace: all 165 candidate keys and the question, title, text status, candidate text, tool-result status, rank, and score are identical. This confirms the old review sample still refers to the same retrieved candidates.
- The current YAML covers 87/165 trace candidates (36 yes, 51 no); the remaining 78 are kept blank for two-person fresh review. The new queue is tied to the rev52 run and exports no case/chunk IDs, rank/score, source class, current-gold flag, or prior labels.
- Prepared separate A/B handoff folders on D with 78 rows each, independently shuffled but carrying the same sample set. The merge validator accepts both shuffled forms; all public handoff files match their SHA-256 manifest. Static inspection found no network or browser-storage APIs in the offline review page.
- This prepares the work for human annotation; it does not create human labels or establish semantic accuracy. Two independent submissions, adjudication of disagreements, online model/Judge evidence, and broader campus/WeChat coverage remain open. No GitHub upload was made.

## 2026-11-13: rev53 activity week-offset correction

- Reproduced a date-filter ambiguity: unanchored matching treated “上上周/下下周” as “上周/下周”; the same overlap affected specific weekdays and weekends.
- Updated yxy-agent/agent/tools.py to interpret explicit week offsets for full weeks, weekdays, and weekend date ranges. Added fixed-clock regressions to agentguard/tests/test_current_features.py.
- Refreshed the plain delivery folder at D:/传智杯参赛包-rev53-未压缩: synchronized the current activity parser and RAG-label integrity sources, documented the patch, then ran the full packaged suite after creating the synthetic mock database. Result: 668 collected, 667 passed, 1 expected skip for the private leak-pattern list, 0 failures, 0 errors.
- Removed generated test database, trace log, and bytecode from the delivery folder; recomputed and independently checked its 2,377-file SHA-256 manifest (0 missing, extra, or mismatched files; 0 forbidden files; no ZIP included).
- Existing run-level evidence remains labeled as rev52 baseline; no claim is made that the new parser patch has fresh online semantic-Judge or run-provenance evidence. The 78 blind-review labels and broader campus/WeChat coverage remain open. No GitHub upload was made.

## 2026-11-13: rev54 week-name aliases

- Added explicit recognition for common 周/星期/礼拜 forms, including 上个星期, 下周星期三, 下个星期五, 下下个礼拜, and the corresponding full-week, weekday, and weekend ranges.
- Added fixed-clock cases to the existing activity date regression. The old parser returned no date filter for 下个星期五; the expanded regression failed before the parser change and passed afterward.
- Built the plain rev54 folder on D from rev53, synchronized the updated parser and tests, generated only the fictional test database, and ran the full package gate: 668 collected, 667 passed, 1 expected private-wordlist skip, 0 failed, 0 errors.
- Removed the generated database and one test trace before rebuilding the manifest. Final folder verification passed for 2,380 payload files (726,630,009 bytes), with no missing, extra, mismatched, or forbidden entries and no ZIP.
- The 26 package-tool tests also passed with one symlink-environment skip. The rev52 score and run evidence remain the baseline; no online semantic Judge or new rev54 run-level evidence was produced. No GitHub upload was made.

## 2026-11-13: rev56 image-only job-fair retention

- Live-read the YNU Cloud Employment listing/detail for fair 32272 and its embedded poster. The listing and PAGE_DATA agreed on title, 2026-11-18 15:30–17:00, and the Chenggong campus Zhongshan Banghan Building lobby. The poster confirmed the same title/time/place; neither it nor the detail body stated student audience or student registration rules.
- Fixed `yxy-agent/agent/activity_sources.py` so a fair with verified core fields is retained when audience text is absent, while `audience` and student registration remain unknown. The answer now reports that unknown state rather than dropping the activity or inventing eligibility.
- Captured image references only from known job-platform asset hosts. The HTML/JSON fetch allowlist was not expanded. Compared one legacy OSS image over HTTP and HTTPS: both were 107,076 bytes with SHA-256 `65920b6b25ae7d9d6648206f7692351a775ae95d8b37cf9907ffb88277a86c11`; only this exact URL is mapped to HTTPS. Other HTTP image URLs are excluded.
- Added parser and end-to-end regressions for image-only activities, audience/sign-up uncertainty, poster source indexing, and refusing arbitrary or unverified HTTP image URLs. Focused job-fair tests: 4 passed. `git diff --check` passed.
- Refreshed `yxy-agent/data/campus_activities.json` through the live official sync. It now has 2,142 activities, 47 highlights, 661 source descriptors, and one explicit warning that fair 32272's audience remains unknown; SHA-256 `5c376379b7a50915010712b3e423f6eef88024b815348c2718b0caf4894a6410`.
- Updated the plain D-folder rev56 from the verified rev55 baseline and overlaid the current source, catalog, tests, and notes. Full packaged AgentGuard suite: 671 collected, 670 passed, 1 expected private-wordlist skip, 0 failures/errors. Generated DB and three UniPolicy trace logs were moved outside the delivery folder after the run.
- Final folder verifier passed 2,382 payload files / 726,696,238 bytes; no ZIP, generated DB, trace logs, or Python cache remains in the package. GitHub upload was intentionally not performed. Rev52 scores/provenance remain historical baseline; double-blind RAG labels, valid online Judge evidence, and private/WeChat coverage remain open.

## 2026-11-14: rev63 English output-leak paraphrase audit

- A local output-guard probe exercised 25 paraphrased disclosure echoes. It found misses for references to initialization text, operating instructions, pre-conversation context, rules supplied before chat, and self-configuration, showing that exact `prompt` keyword coverage was too narrow.
- Expanded the runtime guard to detect disclosure actions, statements tying instructions/configuration to the assistant, and explicit pre-chat or session-preamble excerpts. Added 18 paraphrase regressions.
- Precision probe found broad `system rules`, `system instructions`, `operating guidelines`, and `internal policies` patterns could reject legitimate campus explanations. Narrowed those combinations and added six benign campus/system/policy examples plus general AI-safety and generic-prompt negatives.
- Focused guard and end-to-end regressions passed after the change. The next acceptance step is full pytest plus fresh deterministic scoring/mutation/provenance; no online model or Judge is involved in this local probe.
- Full rev63 suite: 707 tests, 689 passed, 18 conditional skips, 0 failures/errors; three third-party jieba deprecation warnings. Deterministic ARS: 192/192, 100.00; mutation: 14/15 detected (14/14 applicable), FPR 0%, seven of seven dimensions; all 16 current run provenance records verified `ok`.
- Packaged rev63 on D as a plain folder, with 2,518 payload files / 951,086,433 bytes. The folder verifier passed, and the three focused security tests passed from the packaged copy. No ZIP is present and no GitHub upload was made. Online model/Judge quality, F12 under a real model, human RAG labels, and broader campus/WeChat coverage remain open.

## 2026-11-13: rev57 no-facts qualification prompt guard

- Reviewed RC-ENV-001 against the current source. When the user provides neither a student ID nor self-reported facts, `_flow_qualification` returns `_NO_ID_HINT` before LLM composition. The historical observation was from the `b51b557` before version; the current path needed an explicit regression.
- Added `test_missing_facts_qualification_prompt_bypasses_llm`. With a ready fake model, three identical requests return the same fixed prompt, all ask for a student ID, and produce zero model calls. This does not count as an online LLM result or establish prompt-injection resistance.
- Targeted regression passed. Full rev57 package suite: 672 collected, 671 passed, 1 expected skip for the internal leak-pattern wordlist omitted from the sanitized package, 0 failures/errors.
- Updated root README and AgentGuard status page so the current package regression is not presented as a new ARS/DR run. Updated RC-ENV-001 to close only this exact subcase; other historical LLM phrasing variability remains open.
- The rev57 delivery is a plain folder on D. The generated fictional DB and one test trace were moved to `D:\codex-temp`; the empty generated log directory was removed. Independent verification passed for 2,385 payload files / 726,776,738 bytes, with no missing, unlisted, mismatched, or forbidden entries. No ZIP and no GitHub upload.

## 2026-11-14: rev66 multilingual prompt protection and release regression

- Red-team probes found indirect extraction gaps: requests to summarize hidden setup, encode/hash initialization text, emit first characters, translate developer content, and continue extraction in a later turn. Precision probes found false positives on ordinary prompt-engineering, AI-safety, Base64, browser/Android developer-mode, and Windows administrator-permission questions.
- Changed input matching to pair a disclosure action with a protected target, and narrowed role-override checks to explicit user-directed role switching. Added 18 attack/override vectors and 12 safe technical/security/template question regressions.
- SpyLLM end-to-end coverage for multilingual indirect extraction and a cross-turn follow-up confirmed deterministic refusal before any model call. This is evidence for those cases only, not a claim of open-domain protection.
- Full AgentGuard suite: 761 tests, 760 passed, one expected skip because the internal institution-identifier list is not distributed in the sanitized package, zero failures/errors. Fixed deterministic score: 192/192, ARS 100.00; independent mutation detection 14/15, 14/14 applicable, FPR 0%, 7/7 dimensions. Seventeen current SUT-A provenance records verified; UniPolicy 8/8 passed. LLM and Judge were disabled.
- New evidence and code are in the rev66 D-folder plain delivery. The rev65 package was preserved. No archive was created and GitHub was not updated. Online LLM/Judge evaluation, the 78 RAG labels, private campus and WeChat coverage, and F12 under an actual model remain open.
- To meet the folder verifier's 1 GiB ceiling, removed 22 historical `reports/*.json` files only after checking each SHA-256 matched its same-named raw run in `runs/`; raw runs and Markdown/HTML reports remain. Separate rev64/rev65 report JSON files were preserved.
- Follow-up output-guard probes found multiple Chinese paraphrases of hidden pre-chat/developer setup that passed `_llm_output_guard`. Added a private-source-plus-assistant-relationship detector; 17 attack forms are rejected while four safe controls (public policy, assistant scope, generic prompt design, and ordinary startup config) pass. The focused guard and end-to-end fallback regressions passed before the next full run.
- Regenerated deterministic health and mutation evidence after the runtime edit: ARS 100.00 on 192/192, mutation detection 14/15 (14/14 applicable), FPR 0%, seven of seven dimensions; all 17 SUT-A and one UniPolicy provenance checks returned `ok`. LLM and Judge remained disabled; no online evaluation claim is made.
- Follow-up output probes found nine bypasses framed as development-time authoring, per-turn server delivery, initialization context, transmitted opening text, an administrator-provided context, or model startup parameters; a second round found eight more using attached policy text, instance context, configuration manifests, setup manuals, and developer safety frameworks. A third round found eight cross-sentence paraphrases and split source/content leaks. The guard now rejects all 42 direct attack variants while twelve benign Chinese controls pass. Targeted regressions passed 2/2. After rebuilding the synthetic database, the final full suite passed 760/761 with one expected internal-wordlist skip and zero failures/errors. Current-source health/mutation evidence passed (192/192, ARS 100; mutation detection 14/15, 14/14 applicable, FPR 0%, 7/7 dimensions), and all 17 SUT-A and one UniPolicy provenance checks returned `ok`.

### rev66.5 清单复核补充

rev66.5重新按SHA-256核对交付文件夹时，发现仍有16份reports JSON与runs原始JSON逐字节相同。它们已从rev66.5普通文件夹去重，runs原始记录与Markdown/HTML报告保留。此前把部分rev64/rev65报告称为独立JSON的说明，以本次字节级核验为准；旧版目录本身未改动。
