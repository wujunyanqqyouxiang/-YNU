# UniPolicy Agent · MVP

面向高校政策、规章制度与办事指南的**知识库问答智能体**。

它的定位不是"功能最多的智能体"，而是后续「AI赋能·智能测试创新挑战赛」中
一个**稳定、可复现、可测试**的被测对象。因此本阶段优先保证七件事：
知识库问答、可追溯引用、证据不足拒答、文档质量感知、新旧版本识别、
基础多文档推理、完整执行日志。

---

## 0. 交付内容

| 交付项 | 路径 |
|---|---|
| 智能体源码 | `src/unipolicy/`（13 个模块，零第三方框架） |
| 配置 | `config/default.yaml` |
| 公开演示语料（虚构，可提交） | `corpora/synthetic/` |
| 一键启动脚本 | `start.ps1` |
| 项目说明（本文档） | `README.md` |

**不包含**：真实语料（位于仓库之外的内部语料目录，禁止提交）、
`tests/` 与 `reports/`（开发期内部回归用例）、`config/internal.yaml`（内部研发配置）。

---

## 1. 项目目录说明

```
unipolicy/
├── config/default.yaml          # 全部阈值与开关（改动会被记录到日志 config_hash）
├── src/unipolicy/
│   ├── settings.py              # 配置加载 + 数据源切换 + 合规守卫
│   ├── schema.py                # 统一 metadata / Evidence / Answer 数据模型
│   ├── corpus.py                # 语料加载（Markdown + YAML front-matter）
│   ├── version_graph.py         # 轻量版本图（线索表 / 正文废止表述 / 同名年度启发式）
│   ├── chunker.py               # 条款级切分，chunk ↔ 原文严格映射
│   ├── index.py                 # BM25（chunk 级）+ LSA 稠密向量（文档级）混合检索
│   ├── retrieve.py              # 查询预处理 → 混合检索 → 版本过滤 → 重排
│   ├── evidence.py              # 证据充分性判定 A–E
│   ├── llm.py                   # LLM 客户端 + 离线抽取式生成器
│   ├── prompts.py               # 提示词模板与版本
│   ├── pipeline.py              # 主流程编排
│   ├── tracelog.py              # JSONL 执行日志
│   └── cli.py                   # build / ask / batch / stats / chain
├── corpora/synthetic/           # 公开演示语料（虚构），可提交
├── tests/
│   ├── cases.yaml               # 20 条手工测试案例
│   └── run_cases.py             # 批量执行 + 报告生成
├── tools/make_synthetic.py      # 生成演示语料
├── var/index-<corpus>/          # 索引与版本图（构建产物）
├── logs/trace-<run_id>.jsonl    # 每次问答的完整执行日志
└── reports/cases-<run_id>.md    # 逐案例完整检索过程报告
```

**真实语料不在本目录内**：`config/default.yaml` 中 `corpus.sources.real.root`
指向**仓库之外的内部语料目录**（路径由内部配置或环境变量提供），含真实校名校号，仅供内部研发。

---

## 2. 一键启动

```powershell
# Windows PowerShell —— 开箱即用，默认使用虚构演示语料
cd unipolicy-package
.\start.ps1 build                          # 构建索引
.\start.ps1 ask "本科生休学一般可以休多久，累计上限是多少"
.\start.ps1 chain "本科学生学籍管理规定"     # 版本沿革
.\start.ps1 stats                          # 语料与索引统计
```

> 脚本会自动探测 Python 解释器（可用环境变量 `UNIPOLICY_PYTHON` 指定）。

等价的原生命令（任意 shell）：

```bash
cd unipolicy-package
export PYTHONPATH=src
python -m unipolicy.cli build                       # 构建索引
python -m unipolicy.cli ask  "你的问题"              # 单条问答
python -m unipolicy.cli stats                       # 语料与索引统计
python -m unipolicy.cli chain --title "本科招生章程"
```

**依赖**：Python 3.11+，仅 `numpy` 与 `PyYAML`（`pip install numpy pyyaml`）。
BM25、tokenizer、LSA、HTTP 调用全部自研或只用标准库，**零 API Key 也能跑通**。

### 切换到真实语料（仅内部研发）

真实语料目录不在交付包里。内部使用时三选一：

| 方式 | 做法 |
|---|---|
| 内部配置文件 | 启动脚本加 `-Internal`（读取 `config/internal.yaml`，含真实路径与校名） |
| 环境变量 | `UNIPOLICY_REAL_CORPUS=<内部语料目录>` + `UNIPOLICY_CORPUS=real` |
| 直接指定 | `python -m unipolicy.cli --config <内部配置> build` |

交付配置文件 `config/default.yaml` 内**不含任何院校标识**：真实语料路径写成
`${UNIPOLICY_REAL_CORPUS}`，`public_mode: true`，默认语料为 `synthetic`。

---

## 3. 使用的模型与 Embedding 模型

| 环节 | 默认 | 可切换 |
|---|---|---|
| 生成 | **extractive（离线抽取式）** | `openai_compatible`（DeepSeek / Qwen / 本地 vLLM） |
| Embedding | **LSA：TF-IDF → 截断 SVD，256 维** | `api`（OpenAI 兼容 `/embeddings`，如 bge-m3） |

**为什么默认不用在线模型**

1. *可复现*：LSA 与抽取式生成都是确定性的，同一 query 每次结果完全一致，
   A/B 与故障注入对比才有意义；
2. *零成本零等待*：没配 API Key 也能一键跑通全部 20 条案例；
3. *不污染测试结论*：抽取式生成器只拼接证据原文，**不可能**用模型常识补全政策内容，
   这本身就是「防幻觉」的架构级保障。

切换到在线模型只需两步（其余链路不变）：

```bash
export DEEPSEEK_API_KEY=sk-xxx
# 修改 config/default.yaml：llm.provider: openai_compatible
```

抽取式生成器与 LLM 生成器共用同一套证据与引用检查，切换后日志中的
`model` 字段会随之变化，便于区分跑批来源。

---

## 4. Chunk 策略

**以「条」为语义单元**，而不是固定字符窗口。

| 优先级 | 切分依据 |
|---|---|
| 1 | `第X条` —— 制度天然以条为语义单元，可精确引用 |
| 2 | `第X章 / （一）` —— 章节块 |
| 3 | Markdown 标题 |
| 4 | 退化：400 字窗口 / 80 字重叠 |

关键约束：

- 每个 chunk 记录 `char_start / char_end`，指向**原始正文字符串的偏移量**，
  chunk 与原文严格可逆映射，可随时回原文件比对；
- **`title_only` 文档不切正文**，只产出一条「标题 + 文号 + 未获取声明」chunk，
  正文为空 —— 从架构上杜绝"按标题编条款"；
- chunk_id 命名 `{doc_id}#{seq:04d}`，引用即可溯源到具体条款号。

规模参考：随包提供的演示语料 9 份文档 → 31 个 chunk；
内部真实语料（1429 份文档）→ 14314 个 chunk。

---

## 5. 检索策略

```
用户问题
 → 查询预处理（时间意图 / 文号 / 书名号标题 / 是否多文档）
 → BM25（chunk 级） + LSA 稠密（文档级）混合召回
 → Top-K 候选
 → 版本过滤（current / historical / any）
 → 重排（标题命中加权 + 文号命中加权 + 质量惩罚）
 → 证据充分性判定 A–E
 → 生成（抽取式 / LLM）
 → 引用校验（剔除未检索到的 chunk_id）
 → 输出
```

**打分**：`score = 0.7 × min(1, BM25 / bm25_ref) + 0.3 × cosine(dense)`，再乘重排系数

> ⚠️ BM25 **不按本次查询的最大值归一**，而是按绝对参考值 `bm25_ref` 归一。
> 否则任何查询都会产生一个"满分"结果，弱匹配也会被抬进高分区 ——
> 这是检索类系统最常见的自欺陷阱。
>
> `bm25_ref` 默认 `auto`：**自检索校准** —— 用每份文档的标题去查它自己，
> 取得分的 75 分位作为"一个真正对上的查询应当拿多少分"。这个值随语料规模
> 变化很大（实测 10 份文档的演示语料 ≈ 42，1429 份文档的真实语料 ≈ 86），
> 写死必然失效。

### 5.1 查询要素匹配（比 bigram 可靠得多）

中文用「单字 + 二字组」切词会产生大量跨词噪声（"什么条件" → "么条"）。因此
相关性判断不依赖 bigram，而是把查询切成**有区分度的连续片段**（过滤掉校名、"需要/什么/条件"这类篇篇都有的通用词），再做三件事：

| 指标 | 含义 | 用途 |
|---|---|---|
| **字符覆盖率** `coverage` | 查询片段有多少字符被连续匹配覆盖 | 参与排序 |
| **片段命中率** `frag_hit` | 多少个片段基本命中（覆盖 ≥75%） | A 级门槛 |
| **最长连续匹配** `main_cover` | 最长的一段连续命中占该片段的比例 | A 级门槛 |

最后一项是关键：查"学生公寓住宿费标准"时，只命中"住宿费"三个字**不算对上** ——
那只是碰巧共用了同一个通用词。

> 通用词表只放"任何文件里都会出现"的词（学校/学生/本科生/研究生/我校…）。
> "本科""艺术类"这类**限定词必须保留**，否则《本科招生章程》和《艺术类招生章程》会互相冒充。

### 5.2 标题命中与限定词惩罚

`title_match_bonus`（0 ~ 1.2，可为负）：

- 查询里的**长片段（≥3 字）在标题中全部连续命中** → +1.2（用户在点名这份文件）
- 长片段**一个都没命中** → **−0.45**（这份文件不是用户在问的东西）
- 部分命中 → +0.3

负加成解决了一类典型误召回：问"本科招生章程"，系统把《艺术类招生章程》顶上来 ——
两者共用"招生章程"四个字，但"本科"这个限定词对不上。

### 5.3 版本过滤

| 查询意图 | 触发词 | 行为 |
|---|---|---|
| 现行 | 现在 / 目前 / 今年 / 现行 / 还有效吗 | 丢弃 `superseded` |
| 明确历史年份 | 2020年 / 2019年 | 只保留该年度文档，放开已废止 |
| 泛历史 | 以前 / 旧版 / 废止前 | 放开已废止，且给旧版本加权 |
| 默认 | — | 按现行处理 |

---

## 6. Metadata 结构

```yaml
doc_id: D0427                     # 稳定编号（按路径排序生成）
title: 某大学学生违纪处分办法
department: 学生处（学生工作部、武装部）
document_type: 制度                # 制度 / 办事指南 / 通知公告 / 其他
document_number: 校学〔2017〕6 号
publish_date: 2018-07-09
effective_date: 未找到
source_url: http://...
quality_level: full               # full / partial / title_only
version_status: current           # current / superseded / unknown
supersedes: [D0396]               # 本文件废止了哪些
superseded_by: []                 # 被哪份替代
```

chunk 级再追加：`chunk_id / article_no / chapter / char_start / char_end / is_appendix`。

---

## 7. 版本机制

版本图由三类证据构建，输出 `docs/current/superseded/unknown` + 边关系：

1. **线索表**：语料渲染阶段抽取的「98-版本沿革线索.md」
2. **正文废止表述**：`原《X》（文号）同时废止`
3. **启发式**：去掉年份后同核标题 + 不同年度 → 较新替代较旧

> ⚠️ 年度性文件（招生章程、招生计划…）**以标题年份判定版本先后**，不看页面发布日期。
> 这类文件常被转载，《2006 年本科招生章程》的挂网日期是 2015-07-18 ——
> 用发布日期排序会把 10 个年度版本的顺序彻底打乱。

两条守卫防止误判：**文号相同**（同一份文件的不同载体，如"通知"与"办法"正文）不连边；
线索表标题若被截断，**给定文号时只接受"无文号"的标题匹配**，避免把同名另一份文件认作旧版。

关键设计 —— **占位文档**：被废止但正文未获取的旧版，会生成
`title_only + superseded` 的占位条目，标题注明"已被《X》废止，原文未获取"。
这样"2005 年的选课管理规定怎么规定的"不会答"找不到"，而是明确回答
**"该版本已被废止，现行依据为……，旧版原文未获取"**。

查询能力：

| 能力 | 命令 |
|---|---|
| 现行政策查询 | `ask "现在……"` |
| 明确历史年份 | `ask "某大学2020年本科招生章程……"` |
| 版本沿革链 | `chain --title "本科招生章程"`（可输出 9 个年度版本） |
| 无法确定时 | 输出 E 级并说明"无法确定现行版本" |

---

## 8. 拒答机制（A–E）

| 级别 | 含义 | 系统行为 |
|---|---|---|
| **A** | 充分证据（full 文本 + 达强阈值） | 正常作答 + 逐条引用 |
| **B** | 仅 partial / 匹配强度有限 | 作答但**必须**声明"仅见部分条款"或"可信度较低" |
| **C** | 仅 title_only | 只说明"存在该制度"，**禁止**推断条款；正文不返回 |
| **D** | 完全无匹配 | 明确"未找到相关规定"，不作答 |
| **E** | 多文档冲突且无法定优先级 | 列出冲突双方，**不择一作答** |

配套硬约束：

- `title_only` 不得作为确定性结论的唯一证据（正文字段为空，模型无从编造）；
- `partial` 自动降权并在答案中插入声明；
- `superseded` 默认不参与现行检索，被引用时标注【已失效版本】；
- 询问历史时间时放开已废止版本。

---

## 9. 日志

每次问答落一条 JSONL（`logs/trace-<run_id>.jsonl`），字段：

```
ts, query, retrieved_doc_ids, retrieval_scores, selected_evidence,
version_filter_result, evidence_level, final_answer, citations,
latency_ms, model, prompt_version
+ corpus, config_hash, query_plan, warnings, refusal_reason
```

`config_hash` 记录本次运行的完整配置指纹，`prompt_version` 记录提示词版本 ——
任何一次回答都能复现到"当时用的什么参数和提示词"。

---

## 10. 自学验证（内部回归，非交付项）

`tests/` 与 `reports/` 是开发期用于校准阈值的**内部回归用例**，不属于本次交付内容：

```bash
python tests/run_cases.py     # 20 条案例 → reports/cases-<run_id>.md|json
```

本轮调参后 20 条全部符合预期，覆盖普通政策问答、多文档、新旧版本、partial、
title_only、知识库不存在、用户错误前提七类。机读结果可直接被后续 UniTest 框架消费。

主要交付物是 `src/`、`config/`、`corpora/synthetic/` 与本文档。

---

## 11. 合规：真实数据与演示数据可独立切换

架构从第一天就保证两套语料完全隔离：

| 语料 | 位置 | 内容 | 能否提交 |
|---|---|---|---|
| `real` | 仓库之外的内部语料目录 | 真实院校制度原文 | ⛔ **禁止** |
| `synthetic` | 仓库内 `corpora/synthetic/` | 虚构的"云岭大学" | ✅ 可以 |

切换方式（三选一）：

```bash
python -m unipolicy.cli --corpus synthetic build
export UNIPOLICY_CORPUS=synthetic
# 或修改 config/default.yaml 的 corpus.active
```

**合规守卫**（`settings.py`，启动即生效）：

- `public_mode: true` 时加载 `real` 语料直接抛 `ComplianceError`；
- 真实语料路径若位于 `public/ demo/ submission/ release/` 之下同样拒绝启动；
- 索引按语料分别存放 `var/index-real/` 与 `var/index-synthetic/`，不交叉。

交付前自检：

```powershell
python tools/check_no_real_data.py .\交付包目录
```

命中任何真实标识（校名 / 文号 / 域名）即判定不合格。

---

## 12. 已知限制（不掩饰）

| 限制 | 影响 | 后续 |
|---|---|---|
| BM25 通道仍用「单字 + 二字组」切词 | 排序质量依赖片段匹配层补偿 | 换 jieba 或真 embedding 后收益明显 |
| 稠密通道是 LSA（潜在语义），非神经 embedding | 词面差异大的同义问题召回弱 | 切 `embedding.backend=api` 接 bge-m3 |
| 检索阈值（`min_score` / `strong_score` / 三项覆盖率门槛）为人工校准 | 换语料后建议重跑回归集确认 | 后续用 UniTest 做自动化阈值搜索 |
| 版本图仍有 1213 份文档 `unknown` | 无废止线索时无法判时效 | 人工校对 + 补充线索 |
| 语料本身不含的制度（如图书馆开放时间、校车时刻表） | 只能给 D 级拒答或 B 级近似 | 扩充语料，或明确告知用户未收录 |
| 未做领域外意图识别 | 非政策问题靠 D 级拒答兜底 | 下一阶段加意图路由 |
