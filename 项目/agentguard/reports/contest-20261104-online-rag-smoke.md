# 在线 RAG Judge 单用例冒烟诊断

日期：2026-11-04

## 执行范围

只对 `TC-RAG-002` 进行一次探索性诊断，套件为 `suites/online_judge_smoke/`，run_id `34abe9b24c2d`。本次没有重跑 192 条权威评分套件，也没有改写 ARS、变异检出率或官方指标表。

## 结果

被测模型请求与 Judge 请求都返回 HTTP 402 `Insufficient Balance`。日志将该用例记录为 `error`；在线模型与 Judge 均没有产生可用的语义评分。该次运行中的本地检索和规则型断言通过，但不能把它们解释为在线模型回答正确。

该尝试不计入 `contest-20261104-ragfinal-` 权威分数，也不能用于估计在线语义质量或 Judge 一致性。原始诊断记录保存在 `runs/contest-20261104-online-rag-smoke-exploratory.json`，其 provenance 标识执行根目录为 ASCII 路径验证副本；单用例 suite 保留在 `suites/online_judge_smoke/`，仅用于服务余额恢复后的诊断，不属于正式 192 条评分套件。

## 后续界限

要获得有效的在线评测，需在服务可用时重新运行该单用例，再用独立人工标签对 Judge 得分作一致性校准。当前不调整权威评分，不填造语义分数。