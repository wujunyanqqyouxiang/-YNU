# 传智杯参赛包｜云小助 × AgentGuard

**交付：2026-11-14 · rev66.16 · 普通文件夹，未压缩**  
**当前交付路径：D:\传智杯参赛包-20261114-rev66.16-普通文件夹-最终**

本包包含校园服务智能体「云小助」、AgentGuard 全链路测试平台、第二被测对象 UniPolicy、固定测试用例、运行证据与答辩材料。文件夹中没有 ZIP；完整性校验通过后，你可以自行压缩。

## 先看这些

1. 文档/03-赛题参赛说明-当前批次.md：当前测试数据、复现方法和限制。
2. 文档/22-rev66.7-RAG主题域软排序与当前验证.md：本次检索改进及验证细节。
3. 文档/02-视频讲解脚本.md：当前演示讲稿。
4. 项目/agentguard/reports/权威指标表.md：唯一自动生成的权威指标表。
5. 项目/agentguard/runs/ 和 项目/agentguard/reports/：运行数据及可读报告。
6. 项目/docs/参赛包验收-20261114-rev66.16.md：本次文件夹校验结果与已知限制。
7. 项目/agentguard/reports/contest-20261114-security-obfuscation-followup.md：本轮输入端混淆复评与限制。
8. 项目/agentguard/reports/contest-20261114-security-obfuscation-healthy.md：195 条完整套件健康复评报告。

## 当前结果

- 当前 195 条固定评分用例全部通过，确定性 ARS 100.00（A）；被测对象 LLM 和 Judge 均关闭。
- AgentGuard 源码自动化回归 684/684 通过；交付副本生成虚构测试库后的回归为 683 通过、1 项条件跳过、0 失败/错误。验收结束后已从交付文件夹排除数据库和测试轨迹。
- 输入端新增繁体、空格、Markdown 和标点拆分攻击检测及反例，加入 3 条正式安全用例；输出端的换行、组合符号与提示词泄露防护见加固记录。
- 离线 RAG 盲审页续填前会核对本人代号；代号缺失或不匹配时不显示已有标签。本次合成浏览器流程验证了身份拦截、导出续填、纯文本渲染和零网络请求。
- pytest 默认清空 DeepSeek/OpenAI 密钥；只有显式使用 `--allow-live-llm` 才保留，可能发送测试问句并消耗额度。
- 当前 195 条套件尚未重跑 F01–F15；DR、FPR 和变异维度覆盖未测。此前 192 条套件为 14/15，不能当作本次成绩。F12 只改变系统提示词，在本地无模型档不适用。
- 变更前的健康、全证据以及 F01–F15 共 17 份运行来源核验均通过；本轮安全健康运行单独记录。
- RAG 最终答案上下文 recall、precision 各 18/22 个样本可测，已测均值 1.0000；faithfulness 20/22 个样本可测，已测均值 1.0000。answer_relevance 均值 0.5687 是字符 bigram 词面代理。
- 原始检索池有 160 个候选；候选 precision 只有 3/22 个用例能按现有标签完整计算，均值 0.3889，不能外推到全部候选。71 行盲审表尚未标注。
- 已测本机 HTTP 压测为 50 并发、目标 30 秒，实际 30.172 秒，900/900 正确、0 串号；29.829 请求/秒，最慢批次 p95/p99 为 1,837/1,837 毫秒。
- 活动数据快照截至 2026-11-14，共 2,189 条（2,142 项活动、47 条亮点）。1 条告警为双选会参会对象未知。

## 结果边界

ARS 100.00 仅说明固定用例在本地确定性规则配置下通过，不等于开放域语义准确率 100%，也不保证竞赛名次。在线 LLM/Judge 语义评估、RAG 双人盲审、微信公众号正文与校园私有知识完整覆盖仍未完成。活动链接不代表正文、二维码、地点、对象资格或报名状态已核实；不确定字段保持未知。

本批将 Planner 与 RAG 共用的主题分类用于候选软排序。主题匹配候选优先，标题明确属于其他主题的候选降权，未分类候选保留为回退证据，不硬过滤。验证发现 18 个有 gold 的用例中 7 个候选排序变化，36/36 条登记 gold 仍被召回；这只是固定语料及现有标签下的排序证据，仍需人工相关性标注。

## 本地复现

需要 Python 3.11，并按 项目/requirements-lock.txt 安装依赖。PowerShell 中：

~~~powershell
cd 项目
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements-lock.txt

cd yxy-agent
# 在工作副本中生成，避免改动最终交付文件夹
python data/build_mock_db.py
cd ..\agentguard
$env:DEEPSEEK_API_KEY = ""
$env:PYTHONIOENCODING = "utf-8"
python -m pytest -q
~~~

数据库脚本只生成虚构测试数据。确定性套件与故障注入复现命令见 项目/agentguard/README.md。启动本地网页时，在 项目/yxy-agent 运行 python ui_server.py，然后访问 http://127.0.0.1:8100/。

## 自行压缩前检查

先在此普通文件夹根目录运行（PowerShell 会话内先关闭字节码缓存）：

~~~powershell
$env:PYTHONDONTWRITEBYTECODE = "1"
python 提交包工具/verify_contest_folder.py .
~~~

校验通过后再由你自行压缩。请勿把 API 密钥、.env、测试数据库、缓存或新运行输出一并加入。

