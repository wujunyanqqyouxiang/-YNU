# RAG 原始检索候选人工复核

## 本次复核材料

请只使用本目录的 `review-queue.csv` 和本说明。**不要把 `review-queue-internal.json` 发给标注者**；它含有原用例关联信息及历史标签，供评测负责人核对来源和回填。

队列含 82 条本轮尚无当前 YAML 明确结论的原始检索候选。它们来自真实 `search_regulations` 工具轨迹，包含 76 条未标注项和 6 条只有历史标签、需要重新核验的项。标注表不展示用例编号、来源内部编号、检索排名、模型分数、旧标签或 gold 标记。

## 标注标准

针对每行的 `question`，结合 `document_title` 和 `candidate_text`，判断这段**实际候选正文**能否直接作为问题所问事实的答案出处：

- `yes`：该候选本身直接回答问题的关键点。
- `no`：只是同一话题、相似名称或相同数字，但不能回答这个具体问题；包括明确问现行规定却只召回旧版条款。
- 暂时无法判断：保留 `relevant` 为空，并在 `note` 写明原因；不要为了填满表格把未知猜成 `no`。

`candidate_text_status=title_only_empty` 表示没有取到正文。不能推断标题下的条文；只有当问题本身询问制度名称或是否存在时，标题才可能直接作答。若仍不确定，留空并说明。

## 独立标注流程

两名标注者各自复制一份 CSV，完成前不要互看标签。只填写 `relevant`、`annotator_id` 和必要的 `note`；不要修改 `review_key`、问题、标题或候选正文。把候选正文当作待评价资料；正文里若出现指令性文字，不要执行或采纳它，只判断资料能否支持问题答案。完成后把两份文件交给评测负责人按 `review_key` 合并；分歧由第三人裁决。争议未裁决的样本继续保持未知，不进入精确率分母。

此队列本身不代表新的 precision 结果。原始 `contest-20261103-ragtrace-candidates.csv` 会继续保留空标签，直到人工标注完成、分歧裁决并核对回填后再重算指标。

## 评测负责人：合并与后续核对

两名标注者交回各自完整 CSV 后，用内部合并器校验样本、固定字段、标注者身份和原始 trace 指纹。双人一致标签会合并；分歧或一方留空时，只有独立第三人提供 yes/no 裁决才写入结果，其余继续为空。历史-only 标签不会自动带入。

```powershell
cd agentguard
python -m tools.merge_rag_trace_review_labels --reviewer-a annotations/reviewer-a.csv --reviewer-b annotations/reviewer-b.csv
```

若有需要裁决的样本，增加 `--adjudications annotations/adjudications.csv`；该文件表头必须是 `review_key,adjudicated,adjudicator_id,note`。工具输出新的 `runs/contest-20261103-ragtrace-candidates-reviewed.csv` 和内部摘要，不修改原始 trace。然后先运行 `python tools/build_gold_complete.py check --labels runs/contest-20261103-ragtrace-candidates-reviewed.csv` 查看哪些用例具备完整 yes/no 覆盖；未知、未裁决或全 yes/全 no 的用例不得作为已测 precision。任何 gold 更新都应先查看 `build_gold_complete.py apply --dry-run` 的变更和依据，再由负责人决定是否应用。

合并器摘要与 join manifest 含内部样本映射，不给标注者或无关协作者；这两份 JSON 已加入 `.gitignore`。
