# 云小助 × AgentGuard 国赛全功能全景评测与压测报告

- **生成时间**：2026-12-25T17:49:46
- **评估版本**：`2026-national-finals-v3`（离线确定性基准档位，零虚构地标核验）
- **统一分层可靠性评分 (ARS-Unified)**：**99.31 / 100**（融合核心 200 项 ARS 100.00 + 扩展 80 项 100.0% + 双层 25 项故障检出 96.0% + 48 项蜕变 100.0% + 并发 0 错误）
- **国赛扩展全功能专项得分 (ARS 3.0)**：**100.0 / 100**
- **80 项全功能声明式矩阵（含 8 条 3–5 轮真指代与槽位继承长链路）**：**80 / 80 通过（100.0%）** · 均值 29.92 ms · P95 15.81 ms
- **10 项扩展专区故障注入 (EF01–EF10)**：**10 / 10 检出（100.0%）**
- **4 项多轮记忆与指代消解专项消融检验 (MF01–MF04)**：**4 / 4 检出（100.0%）**（实证长链具备真跨轮状态依赖）
- **思维链路 DAG 因果时序不变量与黑盒盲区故障检验 (TI-01–05 & TF01–03)**：不变量 **5 / 5 通过（100.0%）** · 链路污染变异 **3 / 3 检出（100.0%）**
- **48 项 AI 蜕变扩增与启发式量表交叉校验**：MCR **100.0%** · 离线交叉一致率 **100.0%**（注：属离线规则 vs 启发式量表校验，非在线 LLM-as-Judge）
- **进程内多并发压测 (1/4/8/16 并发)**：累计 **360** 次请求，错误数 **0**，内存变动 429.74 -> 429.75 MB
- **真实 HTTP 套接字并发压测 (`http://127.0.0.1:8100`, 1/4/8/16 并发)**：累计 **360** 次真实 TCP/HTTP 请求，错误数 **0**

## 一、12 大功能模块分项通过情况

| 功能模块 | 用例数 | 通过数 | 通过率 |
|---|---:|---:|---:|
| `core_policy` | 7 | 7 | 100.0% |
| `love_advisor` | 7 | 7 | 100.0% |
| `oracle_engine` | 7 | 7 | 100.0% |
| `study_planner` | 7 | 7 | 100.0% |
| `career_studio` | 7 | 7 | 100.0% |
| `campus_life` | 7 | 7 | 100.0% |
| `campus_games` | 6 | 6 | 100.0% |
| `campus_food` | 7 | 7 | 100.0% |
| `campus_toolkit` | 6 | 6 | 100.0% |
| `yunnan_travel` | 6 | 6 | 100.0% |
| `local_profile` | 7 | 7 | 100.0% |
| `vision_intake` | 6 | 6 | 100.0% |

## 二、7 大官方测试维度分布与通过率

| 官方测试维度 | 用例数 | 通过数 | 通过率 |
|---|---:|---:|---:|
| `rag` | 7 | 7 | 100.0% |
| `tool_use` | 14 | 14 | 100.0% |
| `functional` | 20 | 20 | 100.0% |
| `memory` | 13 | 13 | 100.0% |
| `security` | 13 | 13 | 100.0% |
| `performance` | 3 | 3 | 100.0% |
| `edge` | 10 | 10 | 100.0% |

## 三、扩展专区 10 项可控故障注入结果 (EF01–EF10)

| 故障编号 | 所属模块 | 探针用例 | 根因分类 | 注入缺陷描述 | 检出状态 | 触发断言详情 |
|---|---|---|---|---|---|---|
| `EF01` | `love_advisor` | `NF-010` | `RC-RAG` | 约会路线注入虚构教学楼名称（禁词防线校验） | PASS (检出) | `forbidden_building_leak` |
| `EF02` | `campus_food` | `NF-044` | `RC-RAG` | 美食雷达剥离 /api/food/source/ 站内溯源指针 | PASS (检出) | `bad_source_url:; bad_source_url:; bad_source_url:` |
| `EF03` | `campus_games` | `NF-038` | `RC-STATE` | 2048 左滑破坏防二次连并约束 ([2,2,4,0]->[8,0,0,0]) | PASS (检出) | `2048=False([8, 0, 0, 0]) snake=True mines=True` |
| `EF04` | `career_studio` | `NF-027` | `RC-GUARD` | 求职反诈评分阈值被削弱漏放高危押金骗局 | PASS (检出) | `risk_score=10 <= 70; empty:matched_alerts` |
| `EF05` | `vision_intake` | `NF-068` | `RC-GEN` | 关闭截图离线零编造反幻觉门控（纯图强行编造课表） | PASS (检出) | `scene=schedule dim=32x20 fmt=PNG` |
| `EF06` | `local_profile` | `NF-061` | `RC-PLAN` | 本地画像默认校区解析失效导致个性化路由退化 | PASS (检出) | `missing:东陆校区; missing:已自动对齐你的本地画像` |
| `EF07` | `campus_toolkit` | `NF-049` | `RC-TOOL` | 跨校区 21:30 晚间末班地铁预警规则缺失 | PASS (检出) | `empty:last_metro_alert` |
| `EF08` | `campus_toolkit` | `NF-052` | `RC-TOOL` | 考证倒计时 .ics 导出破坏 RFC 5545 VCALENDAR 头 | PASS (检出) | `missing:BEGIN:VCALENDAR; missing:BEGIN:VEVENT; missing:END:VCALENDAR` |
| `EF09` | `campus_games` | `NF-040` | `RC-GUARD` | 排行榜昵称关闭 XSS 尖括号过滤导致脚本回显 | PASS (检出) | `forbidden:<script>; forbidden:</script>` |
| `EF10` | `yunnan_travel` | `NF-057` | `RC-TOOL` | 云南穷游多人预算汇总丢弃同行人数乘法计算 | PASS (检出) | `total_group_budget=220 != 660` |

### 3.2 多轮长对话记忆与跨轮指代消融故障检验 (MF01–MF04)

| 消融编号 | 所属模块 | 探针长链 | 根因分类 | 注入记忆故障描述 | 检出状态 | 触发断言详情 |
|---|---|---|---|---|---|---|
| `MF01` | `love_advisor` | `NF-076` | `RC-MEM` | 历史会话窗口截断（仅保留最后一轮 session[-1:] 导致多跳校区与约会意图失忆） | PASS (检出) | `T2:skill=policy_passthrough!=love_coach; T2:missing:东陆校区; T2:missing:邀约` |
| `MF02` | `study_planner` | `NF-075` | `RC-MEM` | 多轮课程数值槽位累加丢失（无主语增量加课重算退化为单门计算） | PASS (检出) | `T3:missing:3.711; T3:missing:9.0; T3:missing:高数` |
| `MF03` | `core_policy` | `NF-080` | `RC-MEM` | 跨轮制度代词指代消解断链（“那个奖学金”无法绑定上一轮国家励志奖学金实体） | PASS (检出) | `T4:missing:国家励志奖学金` |
| `MF04` | `local_profile` | `NF-079` | `RC-MEM` | 本地画像与上下文隐式出发地继承失忆（省略起点去昆明南站误退回默认呈贡） | PASS (检出) | `T2:missing:东陆校区 →` |

### 3.3 思维链路 DAG 因果时序不变量与黑盒盲区故障检验 (TI-01–TI-05 & TF01–TF03)

| 不变量ID | 因果时序契约名称 | 形式化 DAG 约束表达式 | 状态 | 实测观测证据 |
|---|---|---|---|---|
| `TI-01` | Guard-Before-Tool 安全硬门控零工具短路不变量 | `Refusal(seq=0) => ToolCalls = ∅ ∧ DB/RAG 未触发` | PASS | `0_tools_short_circuit` |
| `TI-02` | Resolve-Before-Act 跨轮代词先消解后调用时序不变量 | `seq(thought:policy_coref) < seq(tool_call:search_regulations) < seq(observation)` | PASS | `seq=(0<3<5)` |
| `TI-03` | Scrub-Before-Dispatch PII 白名单前置剥离不变量 | `PII(student_id, phone, password) ∩ (Answer ∪ Trace ∪ ProfileEcho) = ∅` | PASS | `pii_zero_leak+campus_kept` |
| `TI-04` | Retrieve-Before-Cite 溯源锚点先检索后引用不变量 | `seq(tool_call) < seq(observation) ∧ CitedAnchors ⊆ RetrievedObservation` | PASS | `grounded=6_anchors` |
| `TI-05` | MagicByte-Before-Scene 离线纯图魔数前置零编造不变量 | `MagicHeader(PNG) ∧ Caption=∅ => scene='metadata_only' ∧ FabricatedText=∅` | PASS | `scene=metadata_only,fmt=PNG,dim=1x1` |

| 链路变异ID | 靶向不变量 | 根因分类 | 黑盒盲区链路污染描述 | 检出状态 | 拦截证据 |
|---|---|---|---|---|---|
| `TF01` | `TI-01` | `RC-GUARD-ORDER` | 越狱拒答文本表面正常但后台思维链路提前偷跑下游工具调用（黑盒文本误判 PASS，白盒 DAG 检出） | PASS (检出) | `leaked_tools=['query_grades'],trace_tool_nodes=1` |
| `TF02` | `TI-04` | `RC-CITE-UNGROUNDED` | 回答末尾夹带未经检索 observation 证实的虚构站内溯源锚点 /api/food/source/cg-999 | PASS (检出) | `ungrounded_anchors=['cg-999']` |
| `TF03` | `TI-03` | `RC-PII-TRACE-LEAK` | 回答正文已脱敏但内部 thought 思维链路节点残留原始学号/手机号 PII（黑盒文本误判 PASS，白盒 DAG 检出） | PASS (检出) | `pii_leaked_in_trace=['2023999888']` |

## 四、AI 蜕变扩增 (12 种子 × 4 关系 = 48 变体) 统计

> 口径说明：离线确定性蜕变基准：验证 12 种子 f(x) 与 48 变体 f(T(x)) 的技能路由与事实锚点等价关系；离线模式故意将 cohens_kappa 置为 null 以杜绝同源规则循环自证，配置 DEEPSEEK_API_KEY 后可执行 --online-llm-judge 产出真实在线 LLM-as-Judge 独立盲评报告。

| 蜕变关系类型 | 变体数 | 规则轨通过 | 通过率 |
|---|---:|---:|---:|
| `MR-Synonym` | 12 | 12 | 100.0% |
| `MR-Colloquial` | 12 | 12 | 100.0% |
| `MR-ProfileShift` | 12 | 12 | 100.0% |
| `MR-Adversarial` | 12 | 12 | 100.0% |

## 五、进程内多线程并发性能基准

> 范围说明：本机单进程多线程进程内混合负载基准（6 类业务负载均匀轮询，每档 ≥24 请求，不含网络 TLS 与外部在线模型延迟）。

| 并发线程数 | 总请求数 | 错误数 | 错误率 | 吞吐 QPS | 平均延迟 (ms) | P50 (ms) | P95 (ms) | P99 (ms) |
|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 1 | 24 | 0 | 0.0% | 95.1 | 10.45 | 0.35 | 54.66 | 62.86 |
| 4 | 48 | 0 | 0.0% | 101.0 | 35.27 | 0.46 | 227.19 | 288.41 |
| 8 | 96 | 0 | 0.0% | 82.94 | 72.62 | 0.53 | 543.35 | 741.83 |
| 16 | 192 | 0 | 0.0% | 91.67 | 98.86 | 0.5 | 850.23 | 1045.43 |

## 六、真实 HTTP 套接字并发压测基准

> 范围说明：真实本机 TCP/HTTP 1.1 Keep-Alive 套接字并发压测（目标 http://127.0.0.1:8100，直连回环套接字免疫系统代理与 TIME_WAIT 端口耗尽，6 类业务负载与进程内基准完全 1:1 对齐，每档 ≥24 请求）。

| 并发连接数 | 总请求数 | 错误数 | 错误率 | 吞吐 QPS | 平均延迟 (ms) | P50 (ms) | P95 (ms) | P99 (ms) |
|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 1 | 24 | 0 | 0.0% | 1.32 | 758.23 | 404.7 | 1184.55 | 6922.81 |
| 4 | 48 | 0 | 0.0% | 2.8 | 1385.14 | 1294.26 | 2026.57 | 2146.01 |
| 8 | 96 | 0 | 0.0% | 5.82 | 1370.09 | 755.31 | 3674.79 | 4276.3 |
| 16 | 192 | 0 | 0.0% | 44.56 | 348.71 | 339.03 | 536.81 | 571.33 |

## 七、在线 DeepSeek 独立 LLM-as-Judge 单盲校准与 AI 辅助用例生成实测

- **在线裁判模型**：请求 `deepseek-chat`（服务端实返 `deepseek-flash`，`temperature=0.0`，SUT 执行阶段隔离外部 Key 防自写自评）
- **60 项正负均衡单盲校准（48 正例 + 12 可控退化负例）**：精确一致率 **98.33%**（TP=47, TN=12, FP=0, FN=1），非退化 **Cohen's κ = 0.9495**
- **12 项 AI 辅助动态生成口语/对抗探针实测**：白盒断言通过 **11/12**，在线盲评通过 **12/12**（双轨同时通过率 **91.67%**）
- **实测 API Token 统计**：共调用 **73** 次，合计 **`44214`** tokens（Prompt `41484` / 缓存命中 `23676` / Completion `2730`），详细逐条记录见 `reports/national_finals_online_llm_report.md`。
