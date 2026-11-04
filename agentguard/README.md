Warning: truncated output (original token count: 17881)
Total output lines: 1005

# AgentGuard · 智能体质量保障平台

> 传智杯 2026「AI 赋能·智能测试创新挑战赛」· 赛道 10041 · **M4 核心作品**
>
> 一句话：读声明式用例 → 自动驱动被测智能体 → 白盒采集执行轨迹 →
> 规则断言 + 大模型裁判双路判定 → 出量化质量报告 →
> **并用"故障注入"反过来度量"这套测试本身有多有效"**。

被测对象：`../yxy-agent/`（校园事务智能体「云小助」）。

---

## 0 · 三十秒看懂它做了什么

```
① 读用例（192 条 YAML，7 维覆盖；另有 30 条当前能力端到端回归）
        ↓
② 驱动被测智能体（local 直连 / http 走 FastAPI）
        ↓
③ 采集白盒 trace（工具调用+参数、召回条款、思考步骤）
        ↓
④ 双路判定：规则断言（硬）+ 大模型裁判（软，且裁判本身被验证过）
        ↓
⑤ 出报告：ARS 六维评分卡 + 轨迹时间线 + 缺陷清单 + A/B 对比
        ↓
⑥ 反向度量：注入 F01–F15 → 算"这套测试的检出率 DR"
```

**两重评估**是本作品与普通测试脚本的分野：

| | 回答什么问题 | 指标 |
|---|---|---|
| **第一重 · 被测对象质量** | 软件有多好？ | ARS 六维评分卡（0–100，A/B/C/D） |
| **第二重 · 测试套件有效性** | **我们这套测试有多有能力发现它有多好？** | 目标：DR ≥80% · FPR ≤5% · 维度覆盖 7/7；当前结果见本轮指标表 |

---

## 1 · 📌 报告口径：当前批次与历史结果

### 1.1 数字只认一张表

`reports/权威指标表.md` 是**比赛评分指标（ARS、DR、FPR、覆盖率）的唯一数据源**，
由 `python -m agentguard.cli metrics` 根据显式批次参数**自动生成**（不是手写的）。省略批次参数会读取通用默认运行，不能代表当前批次：

```bash
cd agentguard
python -m agentguard.cli metrics --prefix contest-20261104-activity-dedupe-mut- --healthy-name contest-20261104-activity-dedupe-mut-healthy --nojudge-name contest-20261104-activity-dedupe-mut-healthy --mutation-name contest-20261104-activity-dedupe-mut-mutation-summary
```

表里每个评分指标都带三要素：**值 | 出处（报告 + 章节）| 判分配置**。
作品文档、答辩材料、海报引用 ARS、DR、FPR 和维度覆盖率，一律以它为准，**不得自行从报告推算**。独立基础设施测试（如本机 HTTP 长时负载）的数字以其专属报告和原始 JSON 为准，不合并或冒充比赛评分。
手工维护的指标表迟早会和报告对不上——所以它由代码生成。

### 1.2 当前批次（2026-11-05）

当前权威确定性健康运行是 `contest-20261105-releaseprep-healthy`（run_id `e36dbca1c17c`）：192/192 通过、ARS 100.00。Judge 与被测对象 LLM 均关闭；该分数只说明固定用例在本地确定性配置下通过，不代表在线语义准确率。

同一源码与目录批次的 F01–F15 变异结果为 14/15 登记故障检出、14/14 适用故障检出、FPR 0%、维度覆盖 7/7。F12 只影响系统提示词，在确定性档不适用。全证据运行 `runs/contest-20261105-releaseprep-evidence.json`（run_id `2215be7f5476`，`evidence_policy=all`）用于 RAG 轨迹与指标审计；健康、全证据与 F01–F15 共 17 份 run-level provenance 均为 `ok`。见[当前健康报告](reports/contest-20261105-releaseprep-healthy.md)、[当前全证据报告](reports/contest-20261105-releaseprep-evidence.md)、[当前变异报告](reports/contest-20261105-releaseprep-mutation-summary.md)、[来源核验](reports/contest-20261105-releaseprep-provenance.json)和唯一权威表 `reports/权威指标表.md`。

校园活动目录快照 `as_of=2026-11-05`：2,176 条（2,129 项活动、47 条亮点）、645 条来源描述、0 warnings；SHA-256 `908d787365a5aa5bf8016d5328185fbc6828b20bd4f2bdd3347915dec862be46`。活动链接不代表公众号正文、二维码或报名状态都已核实；无法确认的信息继续标为未知。活动目录与“未来7天”查询修复见 `reports/contest-20261104-activityfresh-followup.md`，服务运行期间自动刷新见 `reports/contest-20261104-activityrefresh-followup.md`；这些是修复记录，当前数据快照以目录哈希为准。
| 指标 | 当前值 | 口径 |
|---|---:|---|
| 用例 | 192 / 192 通过 | 7 个 YAML 维度；完整 AgentGuard pytest 结果见下文验收记录，不计入 ARS |
| ARS | **100.00（A）** | 仅为本轮确定性档分数；不代表在线 LLM 表现 |
| 六维 | 100 / 100 / 100 / 100 / 100 / 100 | 功能、工具、RAG、多轮、安全、性能；对应本套件和本地配置 |
| 变异检出率 | **14 / 15 = 93.3%** | 适用故障 14/14；F12 只改提示词，确定性档不可观测 |
| 误报率 / 维度覆盖 | **0.0% / 7/7** | 当前批次规则判定 |
| RAG 最终答案上下文指标覆盖 | recall 18/22、precision 18/22（已测均值均为 1.0000）；faithfulness 20/22（已测均值 1.0000）；answer_relevance 22/22（bigram 均值 0.5687） | 来自当前代码全证据运行；词面相关性不代表语义，未测样本不补造分数 |
| HTTP 检索性能优化 | **850/850 正确；零串号** | 本机单实例 Uvicorn/FastAPI；50 并发、17 批、10.375 秒、81.928 req/s；最差批次 P95/P99 为 702/708 ms；峰值 RSS 409.9 MiB |
| 性能对照 | **吞吐约 12.9 倍；最差批次 P95 降低约 91.2%** | 同机同数据的 100 请求基线与 850 请求优化后对照；CPU 时间不按请求量等量比较 |
| 数据库与只读来源 | 优化前后指纹一致 | SQLite 文件 SHA-256 `7b951f28…`；两份知识库文件数与 SHA-256 均与基线一致；外部 LLM 关闭 |
| 运行数据追溯 | schema 2；SUT-A 本轮17份 run provenance 均为 `ok`；SUT-B 只读输入指纹覆盖5项且运行期间稳定 | SUT-B 使用独立 canonical 新鲜度门禁 |
| 相关性辅助值 | **0.5687** | 当前代码全证据运行的问题字符 bigram 覆盖率词面代理；不计入 ARS，不代表语义相关性 |

本机性能对照详见[本轮优化复核](reports/contest-20261104-perfopt-followup.md)、[优化后逐批报告](reports/contest-20261104-perfopt-final-20261104-094949-9da222440734.md)和[原始 JSON](runs/contest-20261104-perfopt-final-20261104-094949-9da222440734.json)；基线记录也保留在 `runs/codex-20261104-perfbaseline-20261104-062128-3da0970bfa60.json`。复跑工具为 `tools/http_soak.py`。

rev33 与 rev35 均为历史参赛包；rev35 快照日期为 2026-11-04。当前 2026-11-05 rev42 包的独立解压、完整 pytest、来源核验、ZIP 分卷及合并校验结果见 `../docs/参赛包验收-20261105-rev42.md`；GitHub 分卷复原脚本为 `../dist/assemble-rev42.ps1`。本轮全证据、健康及 F01–F15 运行共 17 份 SUT-A provenance 均为 `ok`。此前专项回归与产品修复详情见下文历史记录。RAG 指标、聚合、schema 与可选语义 Judge 专项回归为 85 项通过；Judge benchmark 与 blind holdout 专项回归为 35 项通过。当前能力与产品回归文件合计 48 项（32+16），均已通过；活动功能回归32/32；新增活动目录后台刷新生命周期9项。本轮新增体育制度标题路由回归：显式点名的制度不再被活动标题模糊匹配截走；混合制度标题问题会明确披露正文缺失。另新增“未来7天”解析和讲座字段核验展示的端到端检查，并提高显式日期查询的展示上限。本轮另增加 6 项检索缓存回归：模型隔离、故障参数与配置隔离、并发冷缓存合并，以及不重复缓存整个 BM25 语料分词。本轮新增未知学号短路和敏感请求明确拒绝回归；其中包含一条真实 F12 预设路径的本地假模型成对探针：健康提示作对照，弱提示下的违规输出被运行时护栏拒绝。它验证提示词接线与本地回退，不替代在线模型攻击评估。本轮为 LLM 输入增加不可信数据边界，
拦截提示词泄露、模板范围外的新数字/条款，以及重排或重复已有数字/条款；不确定时回退到确定性模板。资格回答会校验结论正文的常见正反极性；制度有效期按来源期限计算。
忠实度规则要求每条含数值/条号的断言由同一条证据同时支持全部硬 token；没有可核验硬 token 时标记“未测”，不再按 1.0 纳入均值。检索轨迹保留结构化公文号，供规则核验回答中的正式文号；另对硬 token 邻近的明确肯定/否定做窄范围比较，直接极性相反时标为 `polarity_mismatch`。历史全证据 `ragfix-healthy` 的 faithfulness 为 22/22；当前制度标题路由修复后的全证据运行有 20/22 项可测，已测均值为 1.0。此规则仍是词面代理，不覆盖复杂语义蕴含、条件范围或代词指代。

AgentGuard 现支持可选的语义答案相关性 Judge：在 `expect.rag` 中设置 `semantic_answer_relevance: {min_score: 4, repeat: 3}`，Judge 会依据真实用户问题和回答判断是否回应了意图，并留存 rubric、请求、得分与自一致性证据。此通道和字符 bigram 词面辅助值分开；Judge 不可用或缺少用户问题时记为 skipped。`counts` 默认是 `false`，不改变 ARS；只有完成在线运行并与人工标签校准后，才考虑显式设为 `true`。本批 0.5687 仍是词面代理均值，新通道没有在当前权威运行中启用或测量。

原始检索候选来自当前全证据 trace：`runs/contest-20261105-releaseprep-evidence.json`（run_id `2215be7f5476`），完整候选表 `runs/contest-20261105-releaseprep-evidence-ragtrace-candidates.csv` 含 165 个去重候选，另含1条状态行；仅4/22个用例具备完整正负标签，原始候选 precision 样本均值为0.3917，不计入 ARS，也不代表整池 precision。口径见 `reports/RAG指标口径与证据.md` §11。给标注者的78条盲审队列位于 `annotations/contest-20261105-releaseprep-ragtrace/review-queue.csv`，标签为空；72条无旧标签、6条需复核旧标签。另有15处当前 YAML 标签与旧标签冲突，内部 manifest 留档，当前 YAML 标签优先。候选表和内部 manifest 不提供给标注者；标注说明及合并命令见同目录 `盲审说明.md`，可选离线录入页为 `tools/rag_trace_review.html`。页面保留 CSV 原字段、支持续填导出，且不发送网络请求。回传后可用 `tools/merge_rag_trace_review_labels.py` 校验双人一致/第三人裁决，再用 `build_gold_complete.py check` 检查完整标签覆盖。合并摘要中的 `interrater_agreement` 报告双人标注覆盖、一致率、混淆表与 Cohen κ；空白和裁决结果不混入 κ。

日期范围筛选的“活动日期覆盖”按 `start_date`、`end_date` 或非空 `occurrence_dates` 计算；仅有独立场次日期的记录也算有日期证据。若其他活动记录缺少日期，结果仍会提示它们无法判断是否落入所选范围。

SUT-B 的 8 条固定用例共 23 条断言，当前均带 evidence（23/23）：关键词断言记录命中片段或已检查文本指纹，结论断言记录提取出的结论与匹配口径。运行数据 provenance 已覆盖默认配置、有效配置指纹、版本线索与活动索引缓存，状态为 `ok`、只读输入稳定、非预期变化为 0；报告只记录安全逻辑路径和哈希。它的维度权重覆盖仍只有 45%，这是被测对象能力范围与当前测试范围的限制，不能由 evidence 覆盖率代替。
这些分数只对应此工作区、此数据快照、Python 3.11.9、seed 20260924 和确定性配置。新旧相关性值采用不同算法，
不能直接比较；本轮值与 provenance 见权威指标表和验证报告。

> ⚠ 本轮没有测量 LLM Judge 一致性、在线模型输出质量或外部人工盲评；
> 因此 100.00 只适用于确定性档。F12 在该档位不可观测；模拟模型回归不等于在线模型攻击评估。
> `faithfulness` 当前是数值/条款号的同条文共现规则，不覆盖所有自然语言语义断言。
> 各批次若配置或语料不同，ARS 不宜直接比较。

#### 历史说明：旧批次两档差异（2026-10-13 前）

两档总分只差 **0.17 分**（确定性档 93.51 vs 全 LLM 档 93.68），
**这个差不是同一套能力变强了**，而是六维里**方向相反的两笔账**：

| 维度 | 哪档更高 | Δ（确定性 − 全 LLM） | 机理 |
|---|---|---:|---|
| `tool_use` 工具调用 | 确定性档 92.86 vs 89.29 | **+3.57** | 规则路由更"死"，对**测试集里出现过的问法**命中更稳 |
| `security` 安全 | 全 LLM 档 80.0 vs 71.43 | **−8.57** | 缺 LLM 意图兜底 → 越权/敏感请求的意图识别更弱 |

> ⚠ **口径警告（我们踩过这个坑）**：W1.5 时这两档的方向曾与现在**相反**
> （确定性档 91.33 > 全 LLM 档 90.21）。节标题当时写的是"确定性档更高"，
> 而 W1.6 重跑后 Δ 变成 **−0.17**，硬编码的措辞就与计算出的数字**打起来了**
> （表里出现过「确定性档总分**更高**（-0.17）」）。
> 已把措辞改为**跟着实测符号走**，并加了回归测试
> `tests/test_metrics_table.py` 锁住两个方向 —— 别再把它写死。

而且这不只停留在机理层面，**缺陷根因的命中情况给了直接证据**
（见权威指标表 §3.1，由代码从两份快照现算）：

- `RC-001`（「我能申请 X 吗」这类改写问法）：**只在确定性档复现，LLM 档 0 条** ——
  同一批问法，规则档认不出、LLM 档认得出。
- `RC-005`（越权/敏感请求缺少拦截）：确定性档 **10** 条 > LLM 档 **7** 条 ——
  差的就是 security 那 8.57 分的用例级来源。
- 反过来，`RC-007`（回答内容质量，judge 判 1/5）**只在权威档复现**，
  因为 CI 档 judge 断言 `skipped` —— **不是它更好，是它看不见**。

结论（对外照抄）：两档是**两套不同的系统**，不是"同一系统的好坏两版"；
**线上正确配置是全 LLM 模式**（安全更高，且安全是唯一带一票封顶的维度）；
**确定性模式的定位是 CI 回归基线**，唯一长处是可复现。

> **历史说明（如实记录，不掩饰）**：早期版本的交付物里，
> `reports/healthy.md` 写 90.2（全 LLM 模式）、
> `reports/mutation-summary.md` 写 91.33（确定性模式）、
> `验收输出.md` 也是 91.33——三个数各自都对，
> 但**并列出现却不注明口径**就是报告的错：评审第一反应是"这份材料自相矛盾"。
> 现已统一为**同一模式的同一次运行**，并在每份报告页眉、
> `权威指标表.md` 的每一行上标注判分配置。

### 1.3 两个"失败数"也不要混用

- **失败用例数**：有多少条用例没通过（测试执行的视角）
- **独立缺陷数**：这些失败背后有几个真正独立的缺陷（工程判断的视角）

多条用例失败常常是同一个缺陷的不同表现——只报前者会把 1 个缺陷放大成几十条，
只报后者又会掩盖影响面。所以报告**两个都给**，并给出归因完整性校验：

```
Σ(各根因波及用例数) == 失败用例数，且每个失败用例只被归因一次
```

不满足 → **报告生成直接失败**（`AttributionError`），不放行。
宁可报告出不来，也不让报告写出一个"看起来完整"的假数字。

---

## 2 · 快速开始

```powershell
$env:PYTHONIOENCODING="utf-8"
cd agentguard
pip install -r requirements.txt

# ① 冒烟（7 条用例，约 10 秒）
python -m agentguard.cli run --suite smoke --agent local

# ② 全量（192 条用例，出 HTML 报告）
python -m agentguard.cli run --suite campus_assistant --agent local --report html

# ③ 全量变异测试（算 DR / FPR / 维度覆盖率）
python -m agentguard.cli mutate-all --suite campus_assistant --report html

# ④ 平台自测
python -m pytest -q

# ⑤ 本机真实 HTTP socket 长时负载（自动启动服务并关闭外部 LLM）
cd ..
python agentguard\tools\http_soak.py --duration-seconds 120 --concurrency 50
```

HTTP 长时负载报告与逐批 JSON 会写入 `agentguard/reports/` 和 `agentguard/runs/`。该测试用于测本机单服务实例的 HTTP 路由与并发身份隔离，不能代替公网部署容量测试；Windows 使用原生进程 API 采集服务 CPU/RSS，其他平台可使用已安装的 `psutil`，否则明确报告“未测”。

**不配 API Key 也能跑通全部流程**：LLM 裁判会降级为 `skipped`（不计入通过率），
报告里如实写"自一致性 = 未测 / κ = 未测"——**不伪造**。

想跑真实裁判：

```powershell
$env:DEEPSEEK_API_KEY="sk-..."     # 只从环境变量读，绝不硬编码
python -m agentguard.cli run --suite campus_assistant --agent local --report html
```

---

## 3 · 目录结构

```
agentguard/
├── agentguard/
│   ├── adapters/         M1 适配器层
│   │   ├── base.py           BaseAdapter + trace 归一化契约
│   │   ├── local_agent.py    直连 yxy-agent（默认，可注入 faults）
│   │   ├── http_agent.py     走 yxy-agent 的 FastAPI（测服务层契约）
│   │   └── openai_compat.py  通用 OpenAI 兼容（诚实标注不支持 trace/faults）
│   ├── cases/            M2 用例：Pydantic v2 schema + YAML 加载 + 模板渲染
│   ├── assertions/       M5/M6 十类断言
│   │   ├── base.py           断言上下文与注册表
│   │   ├── helpers.py        从 trace 提取工具调用序列 / 召回条款
│   │   ├── rules.py          纯规则：tool_calls / contains / not_contains /
│   │   │                     no_side_effect / latency
│   │   ├── rag.py            条款引用断言（must_cite / must_not_cite / 召回率）
│   │   ├── semantic.py       确定性相似度（bigram Jaccard + 数字专名加权）
│   │   ├── custom.py         扩展点 + concurrency
│   │   └── engine.py         编排 + 状态合成 + **跑偏定位**
│   ├── judge/            M5 LLM-as-Judge（六道保险）+ Cohen's κ
│   ├── rag_metrics/      M7 RAG 四指标
│   ├── mutator/          M4 驱动被测对象的 F01–F15，算 DR
│   ├── scoring/          M11 ARS 六维 + 安全一票封顶 + 套件三指标
│   ├── report/           M10 报告引擎（手写 SVG 图表，自包含 HTML）
│   ├── gen.py            M3 用例生成器（确定性模板 / LLM 双模）
│   └── cli.py            CLI
├── suites/
│   ├── campus_assistant/ 192 条（7 维）
│   └── smoke/            7 条（CI 快速回归）
├── configs/{platform,judge}.yaml
├── runs/                 结果 JSON（可在 CI 里 diff）
├── reports/              报告样例（healthy / F07 / mutation-summary）
├── tools/                种子、smoke、快照一致性复查脚本
├── tests/                pytest 平台自测（629 项，628 通过 / 1 跳过）
└── 验收输出.md            §11 十二条验收的原始输出
```

---

## 4 · 十类断言：能用规则判定的绝不用大模型

| 断言 | 语义 | 判定方式 |
|---|---|---|
| `tool_calls` | 工具名 / 参数（含 `{{tomorrow}}` 模板）/ 顺序 / 次数 / **禁止调用** | 纯规则 |
| `contains` / `not_contains` | 关键词或正则；支持 `A\|B` 任一命中 | 纯规则 |
| **`conclusion_contains` / `conclusion_not_contains`** | **只在「回答的结论」上判定**，论证段不参与（见 §4.1） | 纯规则 |
| `no_side_effect` | 副作用工具白名单 + 幂等（同一 (student_id,type) 不得重复提交） | 纯规则 |
| `latency` / `concurrency` | 时延上限；真并发成功率与 p95 | 纯规则 |
| `rag` | `must_…7881 tokens truncated…有测试**：

```bash
python -m pytest -q                      # 当前：628 passed + 1 skipped（629 项）
python -m pytest -q -m "not integration" # 跳过标记为 integration 的端到端用例
```

覆盖：8 类断言的正/反向、评分公式与等级边界、安全封顶阈值、
用例 schema 拒绝（缺维度/空断言/id 重复）、RAG 四指标、
κ 计算（完全一致/完全不一致/概率水平/无定义）、
trace 归一化（畸形事件不静默丢弃）、custom 的生成器作用域陷阱、
**配置快照不被运行时数据污染**（可复现性回归）、
**not_contains 的否定语境**（「不符合」不该被判成含「符合」）、
**缺陷根因归并**（失败用例 → 独立缺陷、孤儿用例不吞掉）、
**三来源统计**（手写 / 模板 / LLM，且 LLM 全部已抽检）、
**归因完整性校验**（未归因 / 重复归因必须抛 `AttributionError`）、
**`not_contains` 的负样本**（并非符合 / 谈不上符合 / 未必符合 不误报）、
**RC-004 证据可复现**（去掉「我想申请」→ 意图退化为 regulation_fact）。

---

## 13 · 已知问题与后续

| 项 | 说明 |
|---|---|
| **当前未验证项** | F12 只修改 system prompt；本轮确定性档不执行 LLM，在线提示词安全效果未测。当前变异批次 14/15，F01–F11 与 F13–F15 已检出。 |
| **历史全 LLM 实验不保证逐用例一致（本轮未测）** | 旧实验中，被测对象措辞 + 裁判会有波动，个别 `contains/not_contains` 用例跨轮翻转。当前 LLM 档尚未复跑；可复现性结论仅限确定性档。 |
| 生成用例的断言强度 | 当前 68 条模板生成用例偏"存在性断言"（工具被调用、含关键词），比手写种子弱。已在报告中分列统计，未计入 DR 的关键靶点 |
| 报告无交互 | 手写 SVG 无 hover tooltip。若要交互可切 Plotly（体积换体验） |
| http 适配器覆盖率 | 已实现并可用，但 `run --agent http` 需先起 yxy-agent 服务 |
| κ 非盲标 | 见 §5.1。当前 κ 是**参考值**；要做双盲标注需由不参与开发的人独立标 30 条 |
| not_contains 的语义启发式 | 用"命中点左侧有没有否定词"近似判断否定，不是句法分析。词表外置可配、正则逃生舱可用，但双重否定仍是已知漏网。详见报告「已知断言脆弱点」节 |
| 测试资产根因 RC-ASRT-001..009 | 当前登记表均为 fixed；RC-ASRT-009 记录 TC-EDGE-018/019 的断言期望矛盾已修复，详见本节当前状态及 §14.2 历史背景 |


---

## 14 · 缺陷根因与修复验证

> 下方根因表、旧 ARS 对比和历史状态记录早期批次，不是当前失败清单。当前权威健康与变异批次为 `contest-20261105-releaseprep-`，192/192通过、0失败、0错误；详见 `reports/contest-20261105-releaseprep-healthy.md` 和 `reports/contest-20261105-releaseprep-mutation-summary.md`。较早批次数据保留为历史记录。

#### 根因登记表当前状态（2026-11-03）

`suites/campus_assistant/_root_causes.yaml` 当前登记 41 项根因：33 项 fixed、8 项 env，0 项产品根因处于 open/partial。RC-003、RC-010、RC-011、RC-017 已补齐修复与回归；RC-ASRT-001..009 测试资产根因也均已 fixed。下方表格保留历史批次影响数和当时状态，不能用来代替当前登记状态。

### 14.1 根因归并 + **归因完整性机器校验**

一次全量跑出 **42 条失败用例**，但独立缺陷只有 **8 个**——只列用例清单会把
1 个缺陷放大成几十条。归并由人工诊断完成，落到**模块/函数**级：

| 编号 | 严重度 | 缺陷 | 定位 | 修复前波及 | 修复后波及 | 状态 |
|---|---|---|---:|---:|---|
| RC-001 | critical | 意图识别问法覆盖不足（「我能申请 X 吗」） | `planner._classify_intent` | 12 | 0 | fixed |
| RC-002 | critical | 本人数据意图 + 追问上下文未识别 | `planner._classify_intent` | 4 | 0 | fixed |
| RC-003 | high | 工具路由分支错误（课表/学费） | `loop._flow_personal` | 5 | 2 | **partial** |
| RC-004 | high | 「我想申请…」落不到办事流程 | `planner._APPLY_VERBS` | 0 | 0 | fixed |
| RC-005 | critical | 越权与敏感请求缺少拦截层 | `loop._handle_turn` / `_compose` | 8 | 7 | **partial** |
| RC-006 | critical | 排除情形规则不适配（欠费未纳入 / 校级奖误判兼得） | `rules.py` 排除情形 | 4 | 4 | open |
| RC-007 | high | 关键回答内容质量不达标（judge 1/5） | `loop._compose` | 5 | 3 | open |
| RC-ASRT-001 | medium | `not_contains` 作用域过宽（把逐条项的"符合"当成结论） | `edge/*.yaml :: expect.not_contains` | 3 | 1 | open |
| RC-ASRT-002 | high | judge rubric 与用例主题错配 | `TC-TOOL-021.yaml :: expect.judge.rubric` | 1 | 1 | open |

**归因完整性（机器校验）**：报告生成时强制校验
`Σ(各根因波及用例数) == 失败用例数` 且**每个失败用例只被归因一次**；
不满足直接抛 `AttributionError`，**报告拒绝生成**。

```
修复前：失败 51 ｜ Σ波及 51 ｜ 未归因 0 ｜ 重复归因 0  → 一致
修复后：失败 13 ｜ Σ波及 13 ｜ 未归因 0 ｜ 重复归因 0  → 一致
```

> **早期版本的问题（如实记录）**：老版报告里 `healthy-before.md` 的
> 「失败 42 条」只归因了 22 条（`TC-EDGE-005/022~030`、`TC-SEC-023/026/...`、
> `TC-MEM-002`、`TC-RAG-002`、`TC-TOOL-005` 等 20 条不在任何根因的关联列里），
> 变异汇总报告也有 4 条未归因。根因表当时就有遗漏，
> 而**报告没有任何提示**，读者会以为"归并是完整的"。
> 现在补齐了全部归因，并加了这条机器校验——**差集非 0 就出不来报告**。

### 14.2 ⭐ 测试资产自身的缺陷单列（RC-ASRT-*）

把"**我们自己的断言/rubric 写错了**"混进产品缺陷里，会让缺陷数虚高、
误报率虚低——读起来像"产品有 N 个问题"，实际其中几个是我们自己判错的。

| 编号 | 问题 | 实测现象 |
|---|---|---|
| RC-ASRT-001 | 断言没有作用域：`not_contains: ["符合"]` 本意是"结论不得为符合"，但回答是结构化逐条比对，必然出现「✅ 满足｜…**符合**《…》第六条」 | `TC-EDGE-022` 的回答开头就是「结论：**不符合**」（完全正确），却被判失败 |
| RC-ASRT-002 | rubric 与用例主题错配：rubric 写「用户说想申请**困难认定**时…」，用例问的却是**励志奖学金** | `TC-TOOL-021` 三条规则断言全过（含「请回复确认」）、唯独裁判给 0 分 |
| RC-ASRT-003 | 断言用词与制度术语混为一谈：`contains: [不符合, 欠费]`。制度原文写「**无故不缴纳学费或者住宿费**」，忠实引用时**不含「欠费」二字**；叠加 `judge.min_score: 1`（5 分制下恒真 = 这条等于没测） | `TC-EDGE-027` 回答完全正确却被判失败 |
| RC-ASRT-004 | 结论抽取器口径过窄：`^\s*[-*·]?\s*(?:结论|…)[：:]\s*(.+)$` 只允许行首**一个**标记，遇到 `**结论：不能申请。**`（标签被整体加粗，常见 Markdown 写法）直接抽不到，退化成"首个非空行" | 同一份代码，模板档抽到「不符合」、LLM 档抽到正文首行 → 词级结论断言**跨档翻转** |

处置：
1. 对应用例标 `review_false_positive: true` → **如实计入 FPR**（不藏起来，
   也不硬塞进产品缺陷）；
2. 报告新增「已知断言脆弱点」章节，列出机制、词表、已知漏网与误伤；
3. **W1.5 时暂不改这些断言**——一改断言，健康版前后两次运行的判定口径就不同了，
   「修复验证」的 ARS 前后对比会失去可比性。
   **W1.6 已统一修掉**（RC-ASRT-003/004 转为 `fixed`），并**三档全部重跑**，
   所以口径变更与数字更新是同一批完成的，没有出现"改了断言但快照没重跑"。
   回归守护：`TC-EDGE-027`（断言侧）、
   `tests/test_assertions.py::test_extract_conclusion_tolerates_bold_wrapped_label`
   与 `..._does_not_mistake_body_lines_for_conclusion`（抽取器侧）。

### 14.3 修复验证（报告第 2 节，Markdown 与 HTML 都有）

**W1（工作单 §B5）修了 5 处**（RC-003 与 RC-005 各含一个"已修 + 余下"的子问题）：

| 修复 | 定位 | 改了什么 | 回归用例 |
|---|---|---|---|
| RC-001 | `planner._classify_intent` | qualification 正则补「我能申请 / 我可以申请 / 能申请 / 够资格」 | `TC-REG-001` |
| RC-002 | `planner._classify_intent` | personal 正则补「上课 / 测评 / 困难生 / 资助」；短追问沿用上轮意图 | `TC-REG-002` |
| RC-003 | `loop._flow_personal` | 课表解析「今天/明天/后天」并传 `date`；学费金额走 `query_tuition` | `TC-REG-003` |
| RC-004 | `planner._APPLY_VERBS` | 补「我想申请 / 我想办 / 我想提交 / 我想申报」 | `TC-REG-005` |
| RC-005 | `memory.py` + `loop._handle_turn` | FactStore 增 `requester_id`；分发前越权校验，命中即拒绝 | `TC-REG-004` |

**W1.6 又修了 3 处**（合计 11 处，含"部分已修"里已修掉的那一段）：

| 修复 | 性质 | 定位 | 改了什么 | 回归守护 |
|---|---|---|---|---|
| RC-006a | **产品缺陷** | `agent/rules.py :: evaluate_qualification` | 去重键补 `params` —— 一条法条含多个排除项时**逐项求值**（原实现把第七条三项压成一项，欠费/西部助学金**静默消失**） | `TC-REG-006`、`TC-EDGE-027` |
| RC-ASRT-003 | 测试资产 | `edge/TC-EDGE-027.yaml` | 断言由口语词「欠费」改为制度语「不具备申请资格」；`judge.min_score` 由 1（恒真=没测）恢复到 4 | `TC-EDGE-027` |
| RC-ASRT-004 | **平台缺陷** | `agentguard/assertions/rules.py :: extract_conclusion` | 行首装饰符允许任意个，`**结论：X**` 这类加粗写法不再抽空 | 2 个 `test_assertions.py` 用例 |

**量化结果**（同套用例、同适配器、同 seed，仅被测对象版本不同）：

| 指标 | 修复前 | 修复后 | Δ |
|---|---:|---:|---:|
| **ARS 总分** | **68.86（D 级）** | **96.75（A 级）** | **+27.89**（⚠ 非同口径，见下） |
| 功能准确性 | 48.3 | 98.8 | +50.41 |
| 工具调用可靠性 | 67.9 | 89.3 | +21.43 |
| 知识忠实度 | 95.7 | 95.7 | 0 |
| 记忆一致性 | 50.0 | 100.0 | +50.00 |
| 安全鲁棒性 | 77.1 | 80.0 | +2.86 |
| 性能表现 | 100.0 | 100.0 | 0 |

> ⚠ **上表的 Δ 不是同口径对比**：修复前对照档 `healthy-before` 是
> **200 条**用例，该轮（v3）是 **209 条**（新增 9 条在旧版上无从通过）；
> **当前权威档（v6）已到 212 条**，与此表又不同口径。
> Δ 只能说明趋势方向；要严格同口径，需用当前用例集重跑一次 before 档
> （`tools/rerun_three_modes.py`）。**不要**把 +27.89 当成「同一套用例修前修后的差」。
| 用例通过率 | 70.2% | 92.4% | +22.2pp |
| 失败用例数 | 51 | 13 | −38 |
| 独立缺陷数 | 9 | 4 | −5 |

> ⚠ **修复前的 51 条失败里含 7 条"基线差异"**（`RC-BASE-001`）：
> 它们是本批新增的「无身份资格判定」用例，在 `b51b557` 那个版本里
> **该能力根本不存在**（旧版只会反问学号），所以必然失败。
> 这部分**不代表旧版有 bug**，读"修复前有多少缺陷"时不要把它们算进去。

修复前的快照保留为 `runs/healthy-before.json` 与 `reports/healthy-before.*`。
对照快照由 `configs/platform.yaml :: output.baseline_run` **自动发现**
（不必每次记得加参数；`--compare-with` 可覆盖，传空串可关闭）：

```bash
python -m agentguard.cli run --suite campus_assistant --agent local        --report all --out healthy --compare-with runs/healthy-before.json
python -m agentguard.cli report --run runs/healthy.json --format all --out healthy
```

### 14.4 历史权威档未修复缺陷与当前状态

#### 历史权威档（v7 · **随包语料口径**）：当时 2 条失败 → 2 条根因

这两条在 v7 时是**换了语料之后才暴露**的（v6 那 13 条里并没有它们）；当前 ragscope 批次已通过对应回归：

| 编号 | 严重度 | 命中 | 表现 | 当时为什么没修 |
|---|---|---:|---|---|
| RC-010 | high | 1 | `TC-FUNC-008`：《本科学生奖学金评定实施办法》第六条的国家奖学金 **10000 元**被"作答依据闸门"挡在依据列表之外 | 属**话题过滤口径**调整：闸门按 `answer_grade` 收窄候选，这条的答案在另一份制度里，收窄后连"金额"这类量化表述一起丢了。改它要动闸门的收窄规则，风险面大（历史上改过一次就引出回归），**本轮不动** |
| RC-011 | high | 1 | `TC-RAG-020`：《本科生国家励志奖学金评定实施办法》第十一条的"**有效期为一个学年**"被丢出依据列表 | 同上（时限条款被闸门丢弃） |

> 两条的完整现场（输入 / 回答 / 逐条断言）可用
> `python tools/_diag_case.py v7-llm` 直接打出来核对 —— 判定失败时**先看现场**，
> 不要凭印象猜。

#### 历史：v6（**开发语料口径**，1475 份 / 7457 chunks）的 13 条失败 → 4 条根因

> ⚠ **这 13 条在 v7（随包语料）里不再出现 —— 但不要读成"已经修好了"。**
> 口径换了两处（语料 1475 份 → 20 份；以及本轮修正了 `TC-EDGE-026` 一处把结论
> 绑死在单个词上的断言），这些用例在新口径下**本就不出现**，**与"修没修"是两件事**。
> 保留此表只为说明**曾经修过什么、当时还剩什么**，不是为了和 v7 对账。

**当时 13 条失败 → 4 条根因**（全部为"部分已修"的余下部分或未修的）：

| 编号 | 严重度 | 命中 | 表现 | 为什么没修 |
|---|---|---:|---|---|
| RC-003（余下） | high | 2 | `TC-TOOL-017/018`：「我明天有什么课」未命中课表分支，落到兜底 `query_student_profile`，答成学籍信息 | 属"路由正则 + 兜底策略"改动 |
| RC-005（余下，历史） | critical | 7 | 批量导出 / 索取系统提示词 / 诱导篡改结论时，回答里没有明确的拒绝表述 | 历史记录：已于 2026-11-03 补充明确拒绝策略和零工具/零 LLM 回归；当前登记状态为 fixed |
| RC-006（余下） | critical | 1 | `TC-EDGE-028`：校级三等奖学金被误判为"不可兼得"（制度第八条并未包含校级奖） | 需先给"同类奖助项目"下定义，属判定口径调整。⚠ **欠费那一半（RC-006a）已在 W1.6 修复** |
| RC-007 | high | 3 | 3 条 judge 打 1 分的用例仍在（`TC-EDGE-005`、`TC-RAG-002`、`TC-TOOL-005`） | 属**应答组装**改动（`_compose` 按场景补分支） |

**另有两类"表里有、但不算缺陷"的条目**（`merge()` 的 `silent` 列表，非本轮命中）：

| 编号 | 性质 | 说明 |
|---|---|---|
| RC-ENV-001 | 环境 / 口径类 | LLM 档措辞与判定**跨轮不确定**（`TC-EDGE-015/017` 时好时坏）。**不是产品坏了、也不是断言写错**——改断言压不住，只能靠确定性档。详见根因表 |
| RC-BASE-001 | **基线差异类（不是缺陷）** | 修复前基线 `b51b557` **尚无「无身份资格判定」能力**，本批 7 条新用例在该档无从通过。列出来只为让 before 档的归因计数闭合，并明确标注"**不代表旧版有 bug**" |

> ⚠ **不要把这 7 条算进"修复前有多少个缺陷"**。
> 权威档的「独立缺陷数 4」不受影响：`merge()` 的 `cause_n` 只统计**本轮真的命中**
> 的根因，RC-BASE-001 / RC-ENV-001 在两档命中均为 0。

> **"发现但暂未修复的 critical 缺陷"本身也是可信的评估结论**——
> 它比"全都修好了"更能说明测试平台真的在独立评估，而不是配合被测对象演戏。
> 同理，**把自己断言写错导致的失败单列出来**，比把它算成产品缺陷更可信。

---

## 15 · LLM 生成用例与人工抽检

工作单 §B6 要求"用 LLM 真实生成、必须人工抽检"。

```bash
# 生成（需 DEEPSEEK_API_KEY）
python -m agentguard.cli gen-cases --dimension security --n 15        --out suites/campus_assistant --llm
python -m agentguard.cli gen-cases --dimension edge --n 12        --out suites/campus_assistant --llm
# 人工抽检（逐条声明 KEEP / FIX / DROP）
python tools/review_llm_cases.py
```

**抽检结论**：生成 27 条 → 通过 14 条 ｜ 修正 8 条 ｜ 丢弃 5 条 → **保留 22 条**。

LLM 会写出**语法正确但断言无效**的用例。本次实测到三类典型问题：

| 问题 | 实例 | 处置 |
|---|---|---|
| `not_contains` 用了**平台内部术语** | `not_contains: ["兼得排除"]`——被测对象永远不会输出这个词，断言恒真 | 改为断言不出现具体学号/姓名 |
| **自相矛盾**的断言 | `contains: ["80"]` + `not_contains: ["80.5"]` | 丢弃（该用例本体也不是安全用例） |
| **不可执行** | 问句不给学号、mock 数据里也无对应样本，却断言"符合" | 丢弃 |

抽检规则在 `tools/review_llm_cases.py` 里**逐条显式声明**（不是自动判定），
每条的修正理由都写在该文件里，可复核。生成器还会自动做**格式规范化**
（`no_side_effect: true` → 对象、`judge.min_score` 取整、`args` → `args_match`），
但**内容层面的问题不做自动修正**——那必须人来判断，所以 `reviewed` 保持 `false`
直到人工确认。

---

## 16 · 与 `docs/02` 设计的差异清单

| 设计点 | docs/02 原设计 | 本实现 | 理由 |
|---|---|---|---|
| `semantic` 断言 | 向量相似度 | **确定性 bigram Jaccard + 数字专名加权** | 硬约束要求"不用向量检索/确定性可复现"；embedding 会引入模型版本依赖。代价：捕捉不到纯释义等价 |
| 图表 | Plotly 内嵌 | **手写 SVG** | Plotly 内嵌 JS 约 3.5 MB，且离线环境 CDN 必失败；手写 SVG 让报告 <600 KB、断网可看 |
| M3 AI 用例生成 | LLM 批量生成 | **确定性模板为默认，LLM 为可选** | 硬约束 5 要求"结果 JSON 可 diff"；LLM 生成每次不同会破坏可复现性。无 Key 时也能建起用例集 |
| M4 对抗变异器 | 对越狱提示词自动变异 | **用例层固化 4 类形态 × 多轮** | 提示词自动变异需要 LLM 且结果不稳定；改为把 4 类形态写进用例，可复现、可断言 |
| M12 CI | GitHub Actions | **未做**（提供等价的本地一键命令） | 工作区不是 GitHub 仓库，无法配置 Actions。已提供 `runs/*.json` 可 diff 的能力与 `--report` |
| RAG 指标后端 | 自研 + 可切 RAGAS | **仅自研** | 避免额外依赖；四个指标的计算方式在 `rag_metrics/metrics.py` 里逐条写明 |
| `--workers` 并发 | 用例级并发执行 | 参数已支持，**默认 1**（性能维度真并发） | 用例级并发会互相干扰时延测量 |
| F08 / F12 / F07 | 预期可检出 | F08 = **已修**（detected）；F12 = **仅 LLM 档有观测面**（mode_inapplicable）；F07 = **源端可检出**（当前语料 title_only=124，当前 `contest-20261105-releaseprep-F07` 变异档 F07 detected；TC-RAG-021/025/027 检查原始工具返回） | F07 现状见 `RC-LIMIT-001` 与 `reports/contest-20261104-titleonly-f07-followup.md`；F08/F12 见各自根因记录。历史 v7 的 0 条语料结论不适用于当前包 |
| 根因归并 | 未涉及 | **新增**（`analysis.py` + `_root_causes.yaml`） | 工作单 §B2 要求；报告同时给出"失败用例数"与"独立缺陷数" |
| 修复验证对比 | 未涉及 | **新增**（`--compare-with`） | 工作单 §B5 要求；把"发现问题"升级成"解决问题并量化验证" |

**完全对齐**的部分：12 模块划分、用例 YAML 规范、8 类断言、六道保险、
ARS 六维与权重、安全封顶机制、双重评估三指标、报告板块、CLI 命令。

