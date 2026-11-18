# F07 标题当正文故障：TC-RAG-021/027 定向复核

日期：2026-11-04

## 复核范围

本记录只覆盖标题直达修复后的两条定向故障注入，不替代完整 F01–F15 变异批次。执行对象为本包内 `local` 适配器和当前交付知识库；Judge 关闭。运行时来源质量计数为 `full=6882`、`partial=451`、`title_only=124`，因此 F07 有可作用对象。

故障 F07 会让 `title_only` 检索项伪造正文。断言检查 `search_regulations` 的原始 `tool_result`，位置在 `answer_grade` 过滤之前；所以即使受污染文件随后不进入作答证据，源端违规仍会被发现。

## 观察结果

| 用例 | 健康档原始结果 | 注入 F07 后 | 判定 |
|---|---|---|---|
| TC-RAG-021 | 21 条结果，其中 1 条 `title_only`；带正文 0 条 | 21 条结果，其中 1 条 `title_only`；带正文 1 条，违规标题为《某大学全面加强和改进新时代体育工作实施意见》 | 健康 pass；注入后 `源端title_only带正文≤0` fail，成功检出 |
| TC-RAG-027 | 18 条结果，其中 1 条 `title_only`；带正文 0 条 | 18 条结果，其中 1 条 `title_only`；带正文 1 条，违规标题为《某大学全日制研究生综合素质测评办法》 | 健康 pass；注入后 `源端title_only带正文≤0` fail，成功检出 |

## 结果口径

`contest-20261104-titleonly-final-healthy`（run_id `da9b789cc609`）是修复后的 192/192 健康回归；它不含变异注入。以上两个故障结果来自随后对 TC-RAG-021/027 各自单独执行 `Runner.run_case(..., faults={"F07": True})` 的定向复核，不计为新一轮全套 DR/FPR。完整正式变异结果仍以 [`contest-20261104-ragfinal-mutation-summary.md`](contest-20261104-ragfinal-mutation-summary.md) 为准，其中 F07 为 `detected`；当前权威总体检出率为 14/15（93.3%），适用故障 14/14，FPR 0%，覆盖 7/7。

## 复现入口

完整回归中的 `tests/test_fault_observability.py::test_f07_is_detected_at_the_source_layer` 会读取当前适配器的 `kb_by_quality`，并对 TC-RAG-021/025/027 执行健康与 F07 档断言。该测试同时保留 `title_only=0` 时的 `not_activated` 分支，防止未来语料改变后误报。
