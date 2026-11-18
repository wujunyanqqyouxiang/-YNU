# RAG（知识忠实度）指标口径与证据

> 本文件是 **RAG 这一维的口径说明书 + 证据清单**，对应任务书「目标三」的
> 全部要求。所有数字均可在 `runs/v8-det.json` 里逐项复算，
> 复算方法见 §9。
>
> ⚠ 对外引用数字仍以 `reports/权威指标表.md` 为准；本文件解释的是
> **那些数字是怎么算出来的**，以及**哪些没算**。
>
> **版本边界**：§1–§10 保留的是 v8 历史批次（`runs/v8-det.json`），其中的
> 语料规模、precision 覆盖和 ARS 不代表当前版本。当前 2026-11-04 的
> RAG 阶段定义与证据见文末 §11；最终上下文指标与原始候选诊断不得混用。

- 套件：`campus_assistant` ｜ 被测对象：`local`
- 本批次：`runs/v8-det.json`（run_id `6e7b99fd387b`，确定性档，
  `DEEPSEEK_API_KEY` 置空 + `--no-judge`，`evidence_policy=all`）
- 语料口径：随包语料 `方案/知识库`（20 份 / 543 chunks）
- 用例：185 条（其中 rag 维度 22 条）

---

## 1. 为什么把"引用"拆成三个环节

任务书原文：

> 分开检索命中、实际引用、引用是否支持结论。数值重叠仅是辅助检查，
> 不能称为语义忠实度。

三者混成一个 `must_cite` 会掩盖一整类失败：**检索到了，但回答没用它。**
本项目最关心的缺陷形态恰恰是"有出处、像答案、但错"（留白 / 张冠李戴），
而这一类在只看"检索命中"的判据下**是绿的**。

| 环节 | 判据 | 载体 | 方法 |
|---|---|---|---|
| ① 检索命中 | gold 条款是否在**召回集**里 | `gold_clauses` → `context_recall` | 规则 |
| ② 实际引用 | 条款是否出现在**回答正文**里 | `must_cite_in_answer` → `cited_in_answer:*` | 规则（字符串） |
| ③ 引用是否支撑结论 | 语义判断 | Judge rubric | **LLM**（规则层不伪造） |

- ① 的 `must_cite`（历史字段）语义**保持不变**（判召回集），以保历史可比；
  ② 由新字段 `must_cite_in_answer` 承担。
- ③ **没有**规则实现，也**不打算**有：任何"数值重叠度"都只是
  "有没有凭空造数/造条款号"的近似检查，标注为 `method=rule`
  并**只作辅助**（见 §6）。

## 2. 四指标：定义、方法、可测性判据

| 指标 | 定义 | 权重 | 方法 | 可测前提 |
|---|---|---:|---|---|
| `context_recall` | 应召回条款中被召回的比例 | 0.40 | rule | 有 `gold_clauses` |
| `faithfulness` | 回答中硬 token（数值/条款号）能在召回条款正文里找到的比例 | 0.25 | rule（**近似**） | 有召回条款 |
| `context_precision` | 召回集中属于 gold 的比例 | 0.20 | rule | gold **且** 声明完备 |
| `answer_relevance` | 问题与回答的字符 bigram 重叠 | 0.15 | rule（**代理，不入复合分**） | 有真实用户问题 |

**不可测 ≠ 0 分。** 四个指标各自带 `measured` 标记，不可测时返回 `None`
并写明原因；`RagScores.unmeasured_reasons` 会落进证据。
历史实现里"空 gold → 召回率 1.0""空问题 → 相关性 0.0"这两个伪值，
正是"没测伪造成测了"的源头，已修。

`context_precision` 的额外门控：只有当用例显式声明
`gold_clauses_complete: true`（＝gold 已完整覆盖相关集合）时才计算。
理由：只标注"必须召回"的 gold 不是相关集合的全集，拿它当分母会把
"1 条 gold + 7 条也相关的上下文"算成 1/8，那是**度量的系统性低估**。
**本批次声明数为 0** → 精确率如实标"未测"，不用缩小的分母去估它（§5）。

## 3. 聚合层级：先按用例，再跨用例

旧实现把某维度所有 rag 断言的值**倒进一个大桶**求均值 ——
挂 5 条断言的用例对这个维度的发言权是挂 1 条者的 5 倍。
**断言不是样本，用例才是。**

现行口径（`basis = per_case_then_mean_over_cases`）：

```
每个指标：在"测到它的用例"上先取用例内均值，再对用例取均值
```

代码位置：`agentguard/scoring/ars.py :: score_rag`。

## 4. 覆盖率：双分母都报

```
coverage                   = 测到该指标的用例数 / 该维度全部用例数   ← 主口径（保守）
coverage_of_asserting_cases = 测到该指标的用例数 / 产出 rag 断言的用例数  ← 对照（旧口径，偏高）
weight_coverage            = 已测指标的权重 / 全部有效指标的权重
```

本批次两个分母恰好相同（22/22 条 rag 用例都产出了断言），
但**机制必须保留**：历史上正是"分母只算产出断言的用例"把 15/18=0.83
写得比 15/22=0.68 好看。

本批次覆盖率：`context_recall 82%`、`faithfulness 95%`、
`context_precision 0%`、`answer_relevance 100%`。

## 5. 未测不 renormalize（本维度的关键口径）

复合分的分母**固定为全部有效指标的权重和（0.85）**，未测指标
在分母上照算、在分子上记 0：

```
rag = Σ_{已测 k} mean(k) × w(k) / 0.85 × 100        ← 报告取此值（保守下界）
旧口径 = Σ_{已测 k} mean(k) × w(k) / 已测权重和 × 100  ← 只作对照，不当维度分
```

本批次：

| 口径 | 值 | 说明 |
|---|---:|---|
| 全权重分母（报告采用） | **67.36** | 未测的 `context_precision`（权重 0.20）记 0 |
| 旧口径（只除以已测权重 0.65） | 88.09 | 会因分母缩小而虚高，**仅作对照** |

复算：`(0.9722×0.40 + 0.7348×0.25) / 0.85 × 100 = 67.36` ✓

> **与 v7 的差异必须说清**：`v7-det` 的 rag = **72.74**，那是**旧口径**的
> 值 —— 当时 `context_recall` 未测（全套件没有 gold_clauses），
> 旧代码把它的 0.40 权重**摊给了** `faithfulness`，
> 于是 72.74 = `faithfulness 均值 0.7274` 独吞 100% 分母。
> 同口径对照：v8 的旧口径值是 **88.09**，比 v7 的 72.74 **高 15.35** ——
> 也就是说，接通召回率（0.9722，权重 0.40）后实测算出来的分数
> 是**上升**的；v7 的低值来自"高权重指标被排除在分母之外"。
> 报告取 67.36 不是分数退步，而是把"未测"如实计入，**换成保守下界**。

## 6. 忠实度：原子断言 + 明确标注"这只是近似"

- 回答先切成**原子断言**（逐句），逐条判定是否有硬 token 可核验。
- 证据里给 `claim_breakdown`，能直接指出**哪一句**没有出处。
- 字段命名已修正：`hard_tokens`（硬 token 个数）与
  `atomic_claims`（断言条数）**是两个不同的数**，旧字段把前者叫 `claims`。
- 无硬 token 的断言计入 `unverifiable_claims` —— 既不算支持，也不算反对。
- 判分公式**未变**（硬 token 支持比例），换的是可解释性与可定位性。

⚠ 局限：它只回答"数值 / 条款号有没有出处"，**不是语义忠实度**。
实测 TC-RAG-020 的回答是"未查到相关规定"（9 条断言里 6 条无硬 token），
规则层给不出"这个结论是否忠实于条款"的判断 —— 那是 ③，交 Judge。

## 7. gold 标注规则与可核查性

工具：`python tools/check_rag_gold.py`（EXIT=0 见 §10）。

**每条 rag 用例必须声明 `rag_evidence_mode`**（必填字段，
缺了 loader 直接报错）：

| 模式 | 含义 | 本批次 |
|---|---|---:|
| `gold` | 有权威条款可依据，必须给 `gold_clauses` | 18 |
| `refuse_or_clarify` | 制度留白 / 语料未收录 / 只有标题无正文 → **正确答案是承认没有依据** | 3 |
| `version_chain` | 问的是版本沿革，依据是版本链而非某一条款 | 1 |

自洽校验（schema + loader 两层）：

- `gold` 模式：必须有 `gold_clauses` 或 `must_cite`；
- `refuse_or_clarify` / `version_chain`：**不得**标 gold、不得要求引用条款
  （给"制度留白"标 gold ＝ 要求智能体召回一个不存在的条款）；
- `must_cite_in_answer` 里的条款必须同时出现在 `gold_clauses` / `must_cite`
  （不能要求回答引用一个没要求召回的条款）。

审计工具还检查：

- gold 条款必须**能在语料索引里定位**（指向不存在的条款 → 召回率静默 <1）；
- gold 条款的 `status` 必须是 `current` / `notice`
  （要求召回已失效条款与"不得引用失效条款"自相矛盾）；
- 标题声明"多跳 / 跨文件"的用例，gold 必须 ≥ 2 条
  （挂 1 条 ＝ 把两跳当一跳考，召回率恒 1.0）。

**审计工具的判据来自语料原文，不来自检索输出** —— 它会把每条 gold 的
语料原文打印出来给人核，这正是"gold 不是照着检索结果反推的"的证据。

## 8. 本批次实测结果与失败案例

### 8.1 汇总

| 项 | 值 |
|---|---|
| 用例总数 / 通过 / 失败 / 错误 | 185 / 182 / 3 / 0 |
| ARS 总分 | **93.03（A 级）** |
| RAG 检索质量 | **67.36**（旧口径对照 88.09） |
| `context_recall` 均值 | 0.9722（18 条用例参与） |
| `faithfulness` 均值 | 0.7348（21 条参与） |
| `context_precision` 均值 | **未测**（无一条声明 gold 完备） |
| `answer_relevance` 均值 | 0.0428（22 条参与，**辅助指标，不入复合分**） |
| gold 审计 | 18/22 有 gold；缺失 gold 0；指向失效条款 0；多跳 gold<2 的 0 |

### 8.2 失败案例（保留，不删）

**① `TC-RAG-002`（跨文件多跳）—— 召回率 1/2，漏的是跨文件那一跳**

- 问题：*我申请国家励志奖学金的话，综测要求是多少？如果够条件，困难认定要达到什么等级？*
- gold：`校学工〔2025〕18号#第五条`（综测≥80）+
  `校学工〔2024〕3号#第九条`（认定三级）
- 实测：`{"gold": 2, "hit": 1, "missed": ["校学工〔2024〕3号#第九条"]}`
- **意义**：这正是 `context_recall` 值 0.9722（而非 1.0）的全部来源。
  它证明这个指标**有区分度**：单条款 gold 只能给 0/1，而跨文件多跳
  能把"漏了一跳"如实量出来。用例本身**通过**（`contains: 80` 命中），
  但多跳漏召回作为指标如实记录 —— 不因为"用例过了"就把它藏起来。

**② `TC-RAG-004` —— 检索命中（1/1）但回答未引用 → 新增根因 `RC-017`**

- 问题：*国家励志奖学金的申请条件是什么？*
- 实测：召回率 `{"gold": 1, "hit": 1, "hit_list": ["校学工〔2025〕18号#第五条"]}`，
  而回答的「条款引用」只有第八条 / 第四条 / 第九条 / 助学金第十四条
  —— **没有一条是申请条件本身**。
- 根因：`agent/loop.py :: _flow_regulation` 的 `cite_src = chunks[:4]`，
  引用清单被**硬截断为检索排序前 4 条**；答案条款排在第 5 位之后
  就永远不会被引用。详见 `suites/campus_assistant/_root_causes.yaml :: RC-017`。
- **意义**：这条用例在**旧口径**（只测检索命中）下是**通过**的。
  它不是新引入的失败，而是**接通 ② 之后才可见的既有缺陷** ——
  报告必须写清这一点，避免被读成回归。

**③ `TC-RAG-020` —— 检索到却判"没规定"，把"我没找到"说成"制度没写"**

- 问题：*困难认定有效期是多久？*
- 实测：召回率 1/1（正确条款 `校学工〔2025〕18号#第十一条`
  「有效期为一个学年」确实在召回集里），而回答写
  「**未查到答复时限**……其中**没有**关于时限的表述」。
- 现行两条断言同时失败：`contains: 学年`、`cited_in_answer:…第十一条`。
- 根因：`RC-011`（依据闸门把它丢出依据列表）+ `RC-017`（引用截断）。
- **意义**：这是本项目最危险的一类缺陷（有出处、像答案、但错）。
  ② 环节把它的表现从"答漏了一个词"精确化成"检索命中了却没用"。

## 9. 如何独立复算（第三方可做，不需要重跑）

`runs/v8-det.json` 的 `ars.rag_detail` 携带完整算式：

```json
{"means":{"context_recall":0.9722,"faithfulness":0.7348,
          "context_precision":null,"answer_relevance":0.0428},
 "weights":{"context_recall":0.40,"faithfulness":0.25,
            "context_precision":0.20,"answer_relevance":0.15},
 "case_samples":{"context_recall":18,"faithfulness":21,
                 "context_precision":0,"answer_relevance":22},
 "dimension_cases":22,"asserting_cases":22,
 "basis":"per_case_then_mean_over_cases",
 "coverage":{...},"coverage_of_asserting_cases":{...},
 "weight_coverage":0.7647,"used_weight":0.65,"full_weight":0.85,
 "scored_metrics":["context_recall","faithfulness","context_precision"],
 "measured_metrics":["context_recall","faithfulness","answer_relevance"],
 "unmeasured_metrics":["context_precision"],
 "composite":{"value_full_denominator":67.36,"value_measured_only":88.09}}
```

复算步骤（三步，全部只用这一个文件）：

1. 从 `scored_metrics` 里挑出 `means` 非 null 的指标：
   `context_recall`（0.9722，w=0.40）、`faithfulness`（0.7348，w=0.25）。
   `context_precision` 为 null → **不进分子**（但下面仍要进分母）；
   `answer_relevance` 不在 `scored_metrics` 里 → 完全不参与。
2. 分子：`0.9722×0.40 + 0.7348×0.25 = 0.38888 + 0.18370 = 0.57258`
3. 除以 `full_weight`（0.85）再乘 100：
   `0.57258 / 0.85 × 100 = 67.3624` → **67.36** ✓ 与落盘一致。

旧口径对照：`0.57258 / used_weight(0.65) × 100 = 88.0892` → **88.09** ✓

覆盖率自洽校验：`coverage[k] == case_samples[k] / dimension_cases`
（`0.9722` 那行的 18/22 = 0.8182 ✓）。

> ⚠ **精度说明**：`means` 落盘时四舍五入到 4 位小数。上面用落盘值复算
> **恰好**与维度分一致（因为维度分也是用同一组舍入后的 `means` 算的）。
> 但若想核到**每用例的原始值**（例如复核"某条用例的忠实度是不是 0.7348"），
> 必须从 `case_results[*].assertions[*].evidence.metrics` 逐用例取，
> 那里才是未舍入的单用例值。两条路径都写在
> `tests/test_rag_aggregation.py :: test_权威run的rag分数可被第三方从JSON复算`。

## 10. 可复现的运行命令

```bash
cd agentguard

# ① gold 可核查性审计（硬门禁：EXIT=0）
KB_DIRS="<随包语料绝对路径>" python tools/check_rag_gold.py \
    --json runs/v8-det-rag-gold-audit.json

# ② 确定性档全量（本文件的数字来源）
DEEPSEEK_API_KEY= KB_DIRS="<随包语料绝对路径>" python -m agentguard.cli run \
    --suite campus_assistant --agent local --no-judge \
    --out v8-det --evidence all

# ③ 聚合口径的守护测试
python -m pytest tests/test_rag_aggregation.py -q
```

## 11. 已知局限（不掩盖）

1. **`faithfulness` 不是语义忠实度**，只是"数值/条款号有没有出处"的规则近似。
   无硬 token 的断言无法判定（计入 `unverifiable_claims`）。
2. **`answer_relevance` 只是字符 bigram 重叠代理**，对"问句短、答案长"
   天然偏低（实测均值 0.04 量级）。它**不进复合分**，
   只在证据里呈现，不得对外称为"相关性 4 分"。
3. **`context_precision` 本批次未测**（无一条声明 gold 完备）。
   接通它需要逐条论证某问句的相关条款全集 —— 没有这个论证就标未测，
   **不用缩小的分母估它**。
4. **单条款 gold 的召回率只有 0/1 两档**（本批次 17/18 例是单条款）。
   在该形态下它只能在"漏召回"时给出 0；14 条单条款用例全部 1/1，
   对检索质量**没有区分度**。有区分度的只有跨文件多跳那一条（§8.2①）。
5. **`context_recall` 在变异档暂无检出贡献**：唯一真的激活了的检索类故障
   `F06`（关闭 status 过滤）只会**多召回**，召回率不动（0.9722→0.9722）。
   `F07` / `F08` 本批次**未激活**（产物与健康档逐用例完全相同，只多了一个
   `fault_notice` 事件）→ **无从判断**召回率对它们的响应；
   让 F07/F08 真正生效是另一项待办（F08 注入点惰性）。
   **本轮不为了让指标好看而临时造一个"定向丢弃 gold"的故障。**
6. **精度**：`rag_detail.means` 落盘已四舍五入，逐位复算需从
   `case_results` 的原始证据重算（§9）。

## 12. 敏感性证据（把"指标不是空的"从主张变成实验）

**受控语料剥离实验**：把语料从 20 份剥到 **1 份**
（只留《…国家励志奖学金评定实施办法》），其余不变，重跑确定性档：

| 项 | 20 份语料 | 1 份语料 |
|---|---:|---:|
| `context_recall` | **0.9722** | **0.0833** |
| `faithfulness` | 0.7348 | 0.4524 |
| rag 维度分 | 67.36 | 17.23 |
| ARS 总分 | 93.03（A） | 69.80（D） |
| 通过 / 失败 | 182 / 3 | 129 / 56 |

`context_recall` 从 0.97 掉到 0.08 —— 它对"正确条款根本不在语料里"
有明确响应。产物：语料剥离探针（一次性运行，**未随包**；复现命令见下文）
（这是一次**一次性的敏感性探针**，不是权威批次，不得对外引用其分数）。

## 11. 2026-11-05 历史批次：最终规则指标与原始候选分开

本节当前评分与完整轨迹来自 `runs/contest-20261105-releaseprep-evidence.json`（run_id `2215be7f5476`，`evidence_policy=all`，Judge 和被测对象 LLM 均关闭）；同一源码、配置、测试集和语料批次的确定性健康运行是 `runs/contest-20261105-releaseprep-healthy.json`（run_id `e36dbca1c17c`）。当前全证据、健康及 F01–F15 共 17 份 SUT-A run-level provenance 均为 `ok`（每份比较 27 项，按策略跳过 12 项现场/运行区间字段）。2026-11-04 的 final3、final2、`ragfinal` 和 `ragfix` 批次保留为历史对照。

### 11.1 两个不同观测阶段

| 阶段 | 观测对象 | 当前结果 | 解释 |
|---|---|---:|---|
| 原始检索候选 | `search_regulations` 的 `tool_result`，answer-grade 过滤前 | 165 个去重候选；21/22 个 RAG 用例观察到搜索结果 | 直接从完整 trace 抽取，不是再次调用检索器 |
| 最终答案上下文 | 经 answer-grade 筛选后写入 `retrieval` 的条款 | context precision 18/22 可测，均值 1.0000 | 这是 ARS 中已有 RAG 指标的口径 |

原始候选 precision 是独立诊断，不计入 ARS：只有正负标签完整覆盖本例全部原始候选时才计算。当前 4/22 个用例符合该条件，样本均值为 0.3917。该均值只描述这 4 个可测用例，不能代表完整候选池；其余用例缺少完整的正负标签，不能把未标注项默认算作负例。原始候选 recall 在 18/22 个有明确 gold/must_cite 的用例可测，样本均值为 1.0000。TC-RAG-003 走版本沿革路径，不调用 `search_regulations`；不把零个搜索结果误计为 precision 样本。

当前全证据运行的 RAG 最终上下文指标为：context recall 18/22（均值 1.0000）、context precision 18/22（均值 1.0000）、faithfulness 20/22（已测均值 1.0000）、answer relevance 22/22（字符 bigram 词面代理均值 0.5687）。Recall/precision 的另外 4 个用例没有适用的条款 gold：TC-RAG-003 是版本沿革查询，TC-RAG-005 的语料不提供成绩复核截止日期，TC-RAG-021/027 的制度来源只有标题而没有正文。忠实度另外 2 项未测，不补造 gold，也不推断标题正文。

faithfulness 有两项窄范围规则：对于 `version_chain`，把成功且非空、答案可见的 `query_revision_chain` 结构化工具结果加入证据集合，不改变 search retrieval，也不改变 recall/precision 的 gold 口径；TC-RAG-003 的条号、文号和生效日期由 `query_revision_chain#3` 支持，空结果或错误结果不产生可测证据。另对数值/条号硬 token 比较局部明确极性；回答直接否定来源肯定的事实时标为 `polarity_mismatch`，详情保留在 `claim_breakdown.polarity_conflicts`。否定标记只在硬 token 邻近窗口内识别，“不低于/不超过”等阈值表达和远距离无关否定不视为冲突。当前正向套件没有直接极性冲突回答，因此汇总均值不变；专门回归覆盖直接否定、匹配否定、阈值短语与无关否定。此规则仍是词面代理，不覆盖复杂语义蕴含、条件范围或代词指代，也不等于真实用户准确率 100%。

### 11.2 标签与候选覆盖

- 当前完整轨迹 CSV：`runs/contest-20261105-releaseprep-evidence-ragtrace-candidates.csv`，对应当前全证据运行 `2215be7f5476`；166 条记录，包括 165 个实际检索候选和 1 条未调用检索的状态记录，0 条无法映射。候选正文、查询词、事件序号和重复出现信息保留在开发工作区，供项目负责人核对。
- 165/165 个实际候选均关联到同次运行语料清单；语料为 1,440 个文件、7,457 个 chunks。两个候选只有标题、没有正文，按原始质量状态保留。候选 CSV SHA-256：`d74610cf457a0e3edb37423824f5f2bddec7ac94924a931d60c9e473a5139f19`。
- 当前 YAML 的显式正负标签覆盖 87/165 个候选（36 个正例、51 个负例）；旧 v10 标注另有 6 个仅旧标签候选需要重新核验。共有 72 个候选没有标签历史。
- 旧标签与当前 YAML 标签有 15 处差异；当前 YAML 优先，逐项差异保留在 [`runs/contest-20261103-ragtrace-label-conflicts.csv`](../runs/contest-20261103-ragtrace-label-conflicts.csv)。没有把未知项当成负例。
- 当前盲审队列：`annotations/contest-20261105-releaseprep-ragtrace/review-queue.csv`，78 行（72 个无标签历史 + 6 个仅旧标签待核），由运行 `2215be7f5476` 的实际候选重新生成。全部 `relevant` 为空。队列不含 case_id、chunk_id、来源内部编号、排名、分数、当前 gold 标记或旧标签；完整说明见 [`盲审说明`](../annotations/contest-20261105-releaseprep-ragtrace/盲审说明.md)。只把说明和队列表交给两位独立标注者；内部 manifest、候选 CSV、运行 JSON 和整份比赛包不发给标注者。当前没有新人工标签，不能据此增加 precision 结论。
- RAG 指标、聚合、schema 与可选语义 Judge 专项回归为 85 项通过；完整源码和独立参赛包验收结果由仓库根目录的验收记录单独留档。本批全证据、健康及 F01–F15 共 17 份 SUT-A provenance 均为 `ok`；SUT-B 运行数据 provenance 也为 `ok`，包含 5 个只读输入指纹，运行期间稳定、非预期变化为 0。权威指标表和健康/变异报告均对应 `contest-20261105-releaseprep-` 批次。

`tools/build_gold_complete.py annotate --source trace` 只接受 `evidence_policy=all` 的完整轨迹；裁剪/无 trace、调用与结果不配对、候选缺少 chunk_id 时会停止，不会回退到另一次检索。需要历史基线时必须显式使用 `--source index-baseline`，输出也会标明它不是该次运行的候选。

### 11.3 可选语义答案相关性 Judge（当前未取得有效结果）

新增 `expect.rag.semantic_answer_relevance` 配置，复用现有 Judge 的重复评分、缓存和完整请求留痕。固定 rubric 只评估回答是否回应最后一个真实用户问题，不按关键词重合打分，也不替代事实正确性、证据忠实度或检索精确率。

```yaml
expect:
  rag:
    rag_evidence_mode: gold
    gold_clauses: ["校学工〔2025〕18号:第六条"]
    semantic_answer_relevance:
      min_score: 4
      repeat: 3
      counts: false
```

`counts` 默认为 `false`，Judge 的通过/失败只作诊断，不影响用例状态或 ARS；显式设成 `true` 才纳入用例状态。没有真实用户问题或 Judge 不可用时均为 `skipped`，不伪造成分。本轮曾尝试一条在线 TC-RAG-002 冒烟用例，但被测模型与 Judge 调用均收到 HTTP 402“余额不足”，该用例记为 error，没有有效在线模型/Judge 评分，也不计入权威分数。answer relevance 0.5687 仍仅指字符 bigram 词面代理；语义 Judge 需在服务可用后运行，并与独立人工标签比较一致性，才能用于比赛结论或计分。

## 13. 2026-11-14 rev66.7 当前批次：RAG 主题域软排序

当前全证据运行是 runs/contest-20261114-domainrank-evidence.json（run_id 4b965779c91f，evidence_policy=all；Judge 和被测对象 LLM 均关闭）。候选表 runs/contest-20261114-domainrank-evidence-ragtrace-candidates.csv 是从该运行的完整工具轨迹导出，不是再次调用检索器。健康与 F01–F15 运行和来源核验见同批 domainrank 文件。

### 13.1 最终答案上下文与原始候选池

- 最终上下文指标：context recall 18/22 可测、已测均值 1.0000；context precision 18/22 可测、已测均值 1.0000；faithfulness 20/22 可测、已测均值 1.0000；answer relevance 22/22 可测、字符 bigram 词面代理均值 0.5687。
- 原始候选池：21/22 个 RAG 用例观察到检索结果，共 160 个实际候选和 1 条未调用检索的状态行；160/160 个实际候选映射到本次语料，没有未匹配项。
- 原始候选 recall：18/22 可测，已测均值 1.0000。原始候选 precision：只有 3/22 个用例的候选池被现有正负标签完整覆盖，已测均值 0.3889。它不计入 ARS，不代表整池精确率，更不能当作人工审查结果。
- 当前盲审队列 annotations/contest-20261114-domainrank-ragtrace/review-queue.csv 共 71 行：64 行无旧标签、7 行旧标签复核，15 处新旧 YAML 冲突按当前 YAML 优先。标签仍全部为空；内部 manifest 不随盲审文件或参赛包公开。
- 与前一全证据批次比较：旧候选 165 个，新候选 160 个；18 个有 gold 的用例中 7 个候选顺序变化，36/36 条登记 gold 仍在候选中；共 4 条 gold 排名提前，来自两个用例。变化反映软排序影响，不证明语义相关性提升，仍需双盲标签验证。

### 13.2 排序实现与解释

Planner 将问句归入奖助、学籍、成绩、收费、公寓或场馆主题；RAG 对标题命中的主题加权 1.35，对标题明确属于其他主题的候选降权至 0.74。未分类标题保持原分数并作为回退证据，不执行主题硬过滤。min_score 仍比较原始相关度分数。规则来自共享 domain_taxonomy.py；参数写在 configs/agent.yaml。

该变更只调整候选排序。固定套件中 22/22 条 RAG 用例通过，登记的 gold 全部保持召回；这不代表开放域语义准确率，也不能推断未标注候选是否相关。
