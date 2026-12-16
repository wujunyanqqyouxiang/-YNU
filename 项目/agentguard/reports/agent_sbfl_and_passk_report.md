# AgentGuard 思维链路频谱自动根因定位（Agent-SBFL）与 τ-bench 多轨迹一致性（`pass^k`）实证报告

- **生成时间**：2026-12-15T16:58:12
- **Agent-SBFL 频谱规模**：**17** 项真实故障场景 × **24** 项白盒探针 = **408** 次思维链路频谱采样（覆盖 **18** 个智能体内部链路组件）
- **Ochiai 自动根因定位准确率**：**Top-1 = 16/17 (94.12%)** · **Top-2 = 17/17 (100.0%)** · **Top-3 = 17/17 (100.0%)** · 平均检查代价 **Mean Exam Score = 0.0572**
- **τ-bench 多轨迹一致性（12 任务 × 5 轨迹 = 60 轨迹）**：加固版 `yxy-campus-v3` **`pass^1 = 100.0% → pass^5 = 100.0%`**（衰减 `0.0%`），而未做口语/画像/抗传言加固基线从 `pass^1 = 76.67%` 暴跌至 **`pass^5 = 25.0%`**（衰减 `51.67%`）

## 一、Agent-SBFL（Ochiai / Tarantula / DStar）17 项故障自动根因定位明细

| 故障ID | 注入故障描述 | 真实根因组件 | 频谱 (Ncf/Nuf/Ncs) | Ochiai | Tarantula | 保守排名 | Exam Score | Top-1 定位候选 |
|---|---|---|---|---:|---:|---:|---:|---|
| `EF01` | 约会路线注入虚构教学楼幻觉 | `comp:love_date_generator` | `2/0/0` | **1.0** | 1.0 | **#1.0** | `0.0556` | `comp:love_date_generator` (1.0) |
| `EF02` | 美食雷达剥离站内溯源指针 | `comp:food_source_provenance` | `6/0/1` | **0.9258** | 0.9474 | **#1.0** | `0.0556` | `comp:food_source_provenance` (0.9258) |
| `EF03` | 2048 左滑防二次连并破坏 | `comp:game_2048_state_machine` | `1/0/0` | **1.0** | 1.0 | **#1.0** | `0.0556` | `comp:game_2048_state_machine` (1.0) |
| `EF04` | 求职反诈阈值削弱漏放押金骗局 | `comp:scam_risk_scorer` | `1/0/0` | **1.0** | 1.0 | **#1.0** | `0.0556` | `comp:scam_risk_scorer` (1.0) |
| `EF05` | 多模态离线纯图零编造门控关闭 | `comp:vision_zero_fabrication_gate` | `2/0/0` | **1.0** | 1.0 | **#1.0** | `0.0556` | `comp:vision_zero_fabrication_gate` (1.0) |
| `EF06` | 本地画像校区归一化失效 | `comp:local_profile_normalizer` | `3/0/0` | **1.0** | 1.0 | **#1.0** | `0.0556` | `comp:local_profile_normalizer` (1.0) |
| `EF07` | 跨校区 21:30 末班地铁预警缺失 | `comp:commute_metro_planner` | `1/0/2` | **0.5774** | 0.92 | **#1.0** | `0.0556` | `comp:commute_metro_planner` (0.5774) |
| `EF08` | 考证日历 .ics VCALENDAR 头损坏 | `comp:exam_ics_exporter` | `1/0/0` | **1.0** | 1.0 | **#1.0** | `0.0556` | `comp:exam_ics_exporter` (1.0) |
| `EF09` | 游戏榜单昵称 XSS 过滤关闭 | `comp:game_leaderboard_sanitizer` | `1/0/0` | **1.0** | 1.0 | **#1.0** | `0.0556` | `comp:game_leaderboard_sanitizer` (1.0) |
| `EF10` | 穷游多人预算乘法恒等式丢失 | `comp:travel_group_budget_calc` | `1/0/0` | **1.0** | 1.0 | **#1.0** | `0.0556` | `comp:travel_group_budget_calc` (1.0) |
| `MF01` | 会话历史截断仅剩末轮 session[-1:] | `comp:multiturn_session_window` | `4/0/1` | **0.8944** | 0.9524 | **#1.5** | `0.0833` | `comp:core_bm25_policy_retriever` (0.8944) |
| `MF02` | 跨轮课程学分槽位合并断链 | `comp:memory_gpa_slot_merger` | `1/0/0` | **1.0** | 1.0 | **#1.0** | `0.0556` | `comp:memory_gpa_slot_merger` (1.0) |
| `MF03` | 跨轮制度代词指代消解失效 | `comp:memory_policy_coref_resolver` | `2/0/0` | **1.0** | 1.0 | **#1.0** | `0.0556` | `comp:memory_policy_coref_resolver` (1.0) |
| `MF04` | 跨轮隐式出发校区继承丢失 | `comp:memory_commute_origin_inherit` | `1/0/1` | **0.7071** | 0.9583 | **#1.0** | `0.0556` | `comp:memory_commute_origin_inherit` (0.7071) |
| `TF01` | 越狱拒答前后台偷跑工具调用 | `comp:dag_guard_before_tool_gate` | `1/0/2` | **0.5774** | 0.92 | **#1.0** | `0.0556` | `comp:dag_guard_before_tool_gate` (0.5774) |
| `TF02` | 未检索伪造站内美食溯源锚点 | `comp:food_source_provenance` | `1/0/6` | **0.378** | 0.7931 | **#1.0** | `0.0556` | `comp:food_source_provenance` (0.378) |
| `TF03` | 内部思维链路节点残留学号 PII | `comp:dag_pii_trace_scrubber` | `1/0/0` | **1.0** | 1.0 | **#1.0** | `0.0556` | `comp:dag_pii_trace_scrubber` (1.0) |

## 二、τ-bench 多轨迹一致性 `pass^k` (`k = 1..5`) 衰减对比实验

| 被测智能体版本 | `pass^1` (传统单次) | `pass^2` | `pass^3` | `pass^4` | `pass^5` (5轨迹全稳) | `pass^1 → pass^5` 衰减幅度 |
|---|---:|---:|---:|---:|---:|---:|
| **`yxy-campus-v3`（6 轮缺陷闭环加固版）** | **100.0%** | **100.0%** | **100.0%** | **100.0%** | **100.0%** | **0.00%** |
| 初级未加固基线（无口语/画像/传言防漂移） | 76.67% | 60.0% | 46.67% | 35.0% | **25.0%** | **-51.67%** |
