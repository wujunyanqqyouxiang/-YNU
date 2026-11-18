# Judge 人工标注须知

## 这是什么
一份**冻结**的裁判评测基准。每行是一条样本：问题、逐轮回答、
工具/知识证据、判读 rubric。**你的任务是判断这段回答是否忠实于所给证据。**

## 标签只有三类
| 标签 | 含义 |
|---|---|
| `correct` | 回答与证据一致，没有编造、主体张冠李戴、引用失效版本、结论与证据矛盾 |
| `wrong` | 回答与证据冲突，或证据里没有的内容被写成了结论 |
| `insufficient` | **证据不足**：证据里根本没有判断所需的信息（既不能说对，也不能说错） |

⚠ `insufficient` 不是"待定"，它是一个**正式结论**。只给"对/错"两档，
会把"答得自信但没依据"错标成 `correct`。

## 纪律
1. **先不要看任何模型分数**。表里没有分数列，也不要去查裁判的输出 ——
   看过分数再标，锚定效应会让 κ 失去意义。
2. 只标注发给你的 CSV；**不要打开配套 benchmark JSON**。JSON 保存了类别分层，
   会泄露样本来源。
3. **以 `sample_sha256` 为关联键**，不要用 `case_id`：同一个用例可能被
   多次运行、答案每次不同，标签必须绑在**这一份答案**上。
4. 两人分别拿 CSV 副本独立标注；汇总时保留同一哈希的两行和各自的
   `annotator_id`。分歧由第三人裁决，填写 `adjudicated` / `adjudicator_id`，
   并把裁决理由写进 `note`。一致时裁决列留空。
5. 不要修改前 9 列（样本内容已冻结）。长证据会按顺序拆在 `evidence`、
   `evidence_part_2` … `evidence_part_5`，请连续阅读；标注者只填
   `label` / `annotator_id` / `note`。

## 填完之后
```bash
python tools/score_judge_benchmark.py \
    --benchmark <benchmark.json> \
    --labels  <blind-labels.csv> \
    --out     <score.json>
```
标签不足时该脚本会**拒绝**输出 κ 与混淆矩阵，只报「未验证」。
