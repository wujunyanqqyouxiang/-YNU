# 云南大学校园智能体与 AgentGuard

本仓库包含校园服务与活动推荐智能体“云小助”，以及面向 2026 年 AI 智能体测试挑战赛的 AgentGuard 质量评测平台。

## 项目

- [`yxy-agent/`](yxy-agent/)：校园服务与活动推荐智能体，含对话、知识检索、工具调用、活动数据和蒸馏资料。数据来源与覆盖边界见 [`yxy-agent/README.md`](yxy-agent/README.md)。
- [`agentguard/`](agentguard/)：声明式测试执行平台，含七维测试用例、轨迹采集、规则判定、RAG 指标、故障注入和报告。用法见 [`agentguard/README.md`](agentguard/README.md)。

## 当前验证批次（2026-11-04）

- [当前参赛说明](agentguard/赛题参赛说明-当前批次.md)
- 参赛包 rev35 已完成独立验收；ZIP 在本地 `dist/` 生成（该目录不提交），验收数据、哈希、测试范围与限制见[rev35 验收记录](dist/AgentGuard-参赛包-20261104-rev35-验收.md)。rev33为历史版本，不含本轮活动目录修复。
- [体育制度标题误路由修复](agentguard/reports/contest-20261104-policy-title-route-fix.md)：显式制度标题优先于活动标题模糊匹配；混合正文可用度会披露 title-only 缺口。
- [最新 192 条健康回归](agentguard/reports/contest-20261104-activity-dedupe-mut-healthy.md)：192/192 通过、ARS 100.0，run_id `4e1cbbfbf9ba`。
- [权威指标表](agentguard/reports/权威指标表.md)：当前确定性档 ARS 100.00；Judge 未启用。
- [当前全证据 RAG 报告](agentguard/reports/contest-20261104-activity-dedupe-evidence.md)：run_id `60b05ba1c371`，用于本批次检索轨迹与 RAG 指标核对。
- [标题缺正文修复后的补充健康回归](agentguard/reports/contest-20261104-titleonly-final-healthy.md)：192/192 通过；历史专项 run_id da9b789cc609，源码或只读运行数据指纹与当前批次不同，不作配对对照。
- [F07 标题当正文定向复核](agentguard/reports/contest-20261104-titleonly-f07-followup.md)：TC-RAG-021/027 健康档通过，注入后都在原始工具返回层检出。
- [当前变异测试报告](agentguard/reports/contest-20261104-activity-dedupe-mut-mutation-summary.md)：14/15 总体检出，14/14 适用故障检出，FPR 0%，覆盖 7/7；F12 在确定性模式不适用。
- [活动目录重复合并修复与最新同步](agentguard/reports/contest-20261104-activity-dedupe-fix.md)：最新目录2,176条；8条重复副本合并，4组不同日期的同名场次保留，248项仍无活动日期。
- [活动目录后台定时刷新](agentguard/reports/contest-20261104-activityrefresh-followup.md)：服务运行期间按剩余 TTL 尝试同步；停机期间不刷新，错误状态显示在健康接口。
- [TC-RAG-002 多跳检索修复](agentguard/reports/contest-20261104-rag-multihop-repair.md)：补齐奖学金门槛与困难认定等级的跨文件证据和答案。
- 当前全证据、健康与15个变异运行共17份 run-level provenance 均为 `ok`，见 [来源核验记录](agentguard/runs/contest-20261104-activity-dedupe-provenance.json)。
- [HTTP 检索性能优化复核](agentguard/reports/contest-20261104-perfopt-followup.md)：同机 50 并发对照，850/850 正确、零串号；此结果不外推为生产容量。
- [RAG 指标口径与证据](agentguard/reports/RAG指标口径与证据.md)
- [当前 RAG 完整轨迹候选表（165 个实际检索候选；另含 1 条状态行）](agentguard/runs/contest-20261104-activity-dedupe-evidence-ragtrace-candidates.csv)
- [当前 RAG 盲审队列（78 条；标签为空）](agentguard/annotations/contest-20261104-activity-dedupe-ragtrace/review-queue.csv)
- [当前 RAG 双人盲审说明](agentguard/annotations/contest-20261104-activity-dedupe-ragtrace/盲审说明.md)
- [第二个被测智能体报告](agentguard/runs/sutb-report.md)
- [Judge 盲评表（116 条；待真人标注）](agentguard/annotations/contest-20261103-freshness2-blind-evidence-v3/labels.csv)

当前全证据 RAG 报告记录 context recall 18/22、context precision 18/22、faithfulness 20/22，answer relevance 0.5687（字符 bigram 词面代理）。盲审队列来自 run_id `60b05ba1c371`，共78条：72条无旧标签、6条需复核旧标签；人工标签仍为空。另有15处当前 YAML 标签与旧标签冲突，评测采用当前 YAML 标签，冲突只留在内部 manifest，不混入盲审队列。最新活动目录快照为2,176条，SHA-256 `548688b10fdec0372048fa674786f6974b951748f20a2ed19000f0057cd53f74`；当前评分与变异结果的17份 provenance 全部为 `ok`。源码全套回归为655项收集、654通过、1项环境条件跳过、0失败；rev35独立解压回归为655项收集、653通过、2项条件跳过、0失败，细节见验收记录。曾尝试的在线 Judge 冒烟返回 HTTP 402 余额不足，没有有效在线语义评测结果，也未计入权威分数。活动缺日期记录仍会提示无法判断。确定性档分数、规则代理和本机性能数据不能外推为在线 LLM 的语义准确率、生产容量或比赛名次保证；已知覆盖边界见参赛说明与各专项报告。


## 配置与数据

API 密钥仅通过本地环境变量配置，不要提交密钥文件。活动数据会不会更新、校园知识库覆盖到哪里，以 `yxy-agent/README.md` 和蒸馏资料中的来源索引为准。
