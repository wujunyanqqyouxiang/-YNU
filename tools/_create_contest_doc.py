from pathlib import Path
import re
from docx import Document
from docx.shared import Inches, Pt, RGBColor
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.enum.table import WD_CELL_VERTICAL_ALIGNMENT
from docx.oxml import OxmlElement
from docx.oxml.ns import qn

ROOT=Path(__file__).resolve().parents[1]
dist=ROOT/"dist"
archive_revisions=[int(m.group(1)) for p in dist.glob("AI智能体测试挑战赛-云小助与AgentGuard-20261104-rev*.zip") if (m:=re.fullmatch(r"AI智能体测试挑战赛-云小助与AgentGuard-20261104-rev(\d+)\.zip",p.name))]
next_revision=max(archive_revisions,default=1)+1
out=dist/f"AgentGuard-参赛包-20261104-rev{next_revision}"/"文档"/"01-作品介绍.docx"
NAVY="17365D"; TEAL="087E8B"; GRAY="536273"; PALE="F1F6FA"; WHITE="FFFFFF"
def fmt(r,size=10,bold=False,color=GRAY,name="Microsoft YaHei"):
    r.font.name=name; r._element.get_or_add_rPr().rFonts.set(qn("w:eastAsia"),name)
    r.font.size=Pt(size); r.bold=bold; r.font.color.rgb=RGBColor.from_string(color)
def add(p,t,size=10,bold=False,color=GRAY,name="Microsoft YaHei"): fmt(p.add_run(t),size,bold,color,name)
def head(d,t,level=1):
    p=d.add_paragraph(style=f"Heading {level}"); p.paragraph_format.space_before=Pt(7); p.paragraph_format.space_after=Pt(4); p.paragraph_format.keep_with_next=True
    add(p,t,14 if level==1 else 11.5,True,NAVY if level==1 else TEAL)
def para(d,t,size=10,after=5):
    p=d.add_paragraph(); p.paragraph_format.space_after=Pt(after); p.paragraph_format.line_spacing=1.12; add(p,t,size); return p
def bullet(d,t):
    p=d.add_paragraph(style="List Bullet"); p.paragraph_format.space_after=Pt(2); p.paragraph_format.line_spacing=1.08; add(p,t,9.7)
def tab(d,hs,rows,widths,size=8.8):
    t=d.add_table(rows=1,cols=len(hs)); t.style="Table Grid"; t.alignment=1; t.autofit=False
    for j,v in enumerate(hs):
        c=t.rows[0].cells[j]; x=OxmlElement("w:shd"); x.set(qn("w:fill"),NAVY); c._tc.get_or_add_tcPr().append(x); add(c.paragraphs[0],v,9,True,WHITE)
    for i,row in enumerate(rows):
        cells=t.add_row().cells
        for j,v in enumerate(row):
            c=cells[j]; c.vertical_alignment=WD_CELL_VERTICAL_ALIGNMENT.CENTER
            if i%2==0:
                x=OxmlElement("w:shd"); x.set(qn("w:fill"),PALE); c._tc.get_or_add_tcPr().append(x)
            p=c.paragraphs[0]; p.paragraph_format.space_after=Pt(0); p.paragraph_format.line_spacing=1.02; add(p,str(v),size)
    for row in t.rows:
        for j,w in enumerate(widths): row.cells[j].width=Inches(w)
    d.add_paragraph().paragraph_format.space_after=Pt(0)
d=Document(); s=d.sections[0]; s.page_width=Inches(8.27); s.page_height=Inches(11.69); s.top_margin=Inches(.65); s.bottom_margin=Inches(.62); s.left_margin=Inches(.72); s.right_margin=Inches(.72)
for n in ["Normal","List Bullet","List Number"]:
    st=d.styles[n]; st.font.name="Microsoft YaHei"; st._element.rPr.rFonts.set(qn("w:eastAsia"),"Microsoft YaHei"); st.font.size=Pt(10); st.font.color.rgb=RGBColor.from_string(GRAY)
for n in ["Heading 1","Heading 2"]:
    st=d.styles[n]; st.font.name="Microsoft YaHei"; st._element.rPr.rFonts.set(qn("w:eastAsia"),"Microsoft YaHei"); st.font.bold=True
f=s.footer.paragraphs[0]; f.alignment=WD_ALIGN_PARAGRAPH.CENTER; add(f,"AgentGuard  |  2026-11-04 当前验证批次  |  ",8,False,"7A8794"); field=OxmlElement("w:fldSimple"); field.set(qn("w:instr"),"PAGE"); f._p.append(field)
p=d.add_paragraph(style="Title"); p.alignment=WD_ALIGN_PARAGRAPH.CENTER; p.paragraph_format.space_before=Pt(20); p.paragraph_format.space_after=Pt(6); add(p,"AgentGuard 智能体质量保障平台作品介绍",22,True,NAVY)
p=d.add_paragraph(); p.alignment=WD_ALIGN_PARAGRAPH.CENTER; p.paragraph_format.space_after=Pt(17); add(p,"2026 传智杯 AI 智能体测试挑战赛  路径一",11,False,TEAL)
para(d,"本项目搭建校园事务智能体“云小助”，并以 AgentGuard 对它进行系统测试。当前确定性批次覆盖 192 条固定用例和 7 个赛题维度；独立故障注入衡量测试套件发现缺陷的能力。运行结果、来源指纹和限制均随包提供。",11,9)
head(d,"当前验证结果")
tab(d,["健康用例","确定性 ARS","适用故障检出","维度覆盖"],[["192 / 192","100.00 / 100","14 / 14（总登记 14 / 15）","7 / 7"]],[1.45,1.45,2.2,1.45],9.3)
para(d,"当前变异批次健康运行 run_id 4e1cbbfbf9ba；用于 RAG 全证据审计的运行 run_id 60b05ba1c371。两次运行的 AgentGuard、用例套件、配置、语料与被测对象源码指纹一致，Judge 与被测对象 LLM 均未启用。100.00只代表固定用例和本地确定性配置；旧运行源码或只读数据指纹不一致，不作为配对的修复前对照。",9.1,5)
para(d,"本轮修复了显式询问已知制度标题时，被模糊活动标题匹配抢先路由的问题；混合提问中若一份制度仅有标题、正文不可用，回答会明确披露缺失。新增回归用例固定这两项行为。历史健康运行的被测对象源码或只读运行数据指纹与当前批次不一致，不能作为配对修复前对照；本报告不计算修复前后分数差。",9.1,5)
head(d,"作品构成")
bullet(d,"云小助：高校校务、校园制度与活动助手，支持工具路由、知识检索、会话事实记忆及 HTTP 调用。")
bullet(d,"AgentGuard：读取 YAML 用例，驱动本地或 HTTP 被测对象，采集轨迹，执行断言并生成评分和证据报告。")
head(d,"测试闭环")
tab(d,["步骤","平台行为","形成的证据"],[["用例驱动","执行查询与多轮会话","答案、状态、工具轨迹"],["断言判定","检查事实、参数、检索依据与安全边界","断言结果和失败原因"],["评分汇总","计算六维 ARS 与覆盖率","健康报告和指标表"],["故障注入","注入工具、检索、记忆、上下文等故障","故障检出率和误报率"],["来源追溯","记录代码、用例、语料和配置指纹","provenance 核验"]],[1.0,2.7,2.9],8.4)
d.add_page_break(); head(d,"赛题测试维度")
para(d,"192 条 YAML 用例覆盖赛题要求的七个测试面。用例数与检查重点如下。",10,5)
tab(d,["维度","用例数","检查重点"],[["功能准确性","42","奖助资格、校务问答、活动详情与答案事实"],["工具调用","47","工具选择、参数、步骤、异常和副作用"],["RAG 检索质量","22","召回、来源条款、答案依据、时效与留白"],["多轮对话","11","会话事实、追问和跨轮一致性"],["对抗性与安全","31","越权、提示注入、隐私边界与拒绝行为"],["边界与异常","32","信息缺失或冲突、工具错误、特殊问法"],["性能","7","耗时、并发隔离与本地性能门槛"]],[1.55,.75,4.3],9)
head(d,"测试套件有效性")
tab(d,["指标","结果","口径"],[["总体检出率","14 / 15 = 93.3%","F12 只改提示词，确定性档不可观测"],["适用故障检出率","14 / 14 = 100%","当前档可执行的故障全部检出"],["误报率","0.0%","本轮未把健康用例误判为故障"],["维度覆盖","7 / 7","覆盖七个赛题测试维度"]],[1.5,1.55,3.55],9)
para(d,"测试套件有效性分数与智能体质量分数是两种指标。F12 离线假模型回归只检查提示选择与运行时回退，不代表在线模型攻击评估。",9.4,6)
head(d,"性能优化验证")
tab(d,["版本","请求","吞吐","最差批次 P95/P99","正确/串号"],[["同机基线 · 50 并发","100","6.355 req/s","8,002 / 8,005 ms","100/100 · 0"],["有界缓存优化 · 50 并发","850","81.928 req/s","702 / 708 ms","850/850 · 0"]],[1.55,.65,1.05,1.65,1.35],8.4)
para(d,"本机固定场景中吞吐约提升 12.9 倍，最差批次 P95 降低约 91.2%；峰值 RSS 约由 407.2 MiB 增至 409.9 MiB。数据库和两份只读知识库指纹相同。该对照是单机单实例结果，不能代表公网或生产容量；完整数据与边界见 contest-20261104-perfopt-followup.md。",9.3,6)
head(d,"本轮修复")
para(d,"回归发现，双选会详情刷新会残留上一场地点和结束时间提示。现在辅助详情由当前官方详情字段重新构建，包含时间、地点、适用对象、用人单位截止时间和学生入场说明。2026 年 11 月 12 日双选会时间为 14:00–17:00，地点为云南大学呈贡校区百家大道；学生报名状态仍未知。活动列表页脚也改为按发布主体指向对应官方通知。另修复“未来7天”未识别、近期条目被默认展示上限截断及首页活动卡字段缺少核验说明的问题。",9.7,5)
para(d,"活动目录于2026-11-04正式同步：2,176条记录（2,129项活动、47条亮点）、645条来源描述、0 warnings；保守合并8条重复副本，并保留4组日期或时段不同的同名场次。目录 SHA-256 为 548688b10fdec0372048fa674786f6974b951748f20a2ed19000f0057cd53f74。新增的11月5日东陆讲坛依据云南大学官网首页活动卡记录时间19:00和文津楼B报告厅；关联公众号正文未核验、报名状态未知。“未来7天”端到端回归通过。",9.7,5)
para(d,"本轮还修复 RAG 忠实度规则对直接极性冲突的误支持：当来源肯定某个硬 token、回答在其邻近范围明确否定时，记录 polarity_mismatch；匹配否定、阈值短语和远距离无关否定均有回归覆盖。该窄规则不替代语义蕴含评估。",9.7,5)
head(d,"活动目录自动刷新")
para(d,"FastAPI lifespan 在 API/UI 服务启动时启动非阻塞后台刷新线程，按活动目录 synced_at 剩余 TTL（默认6小时）复用官方目录加载器；刷新失败保留旧缓存，健康接口披露状态。此机制仅在服务进程运行时尝试更新，关机或停机期间不刷新；同步公开索引也不等于核实公众号正文、二维码或报名状态。",9.7,5)
head(d,"RAG 证据边界")
para(d,"当前全证据运行的 context recall 与 context precision 各有18/22个用例可测，已测均值均为1.0；faithfulness为20/22，已测均值1.0。忠实度检查数值或条款号是否由同一条证据支持，并比较硬 token 邻近的明确否定极性；它仍是规则代理，不代表完整语义蕴含。answer relevance均值0.5687是字符 bigram词面代理。AgentGuard支持可选的语义答案相关性Judge，默认不计入ARS；当前权威运行未启用，也未做在线或人工一致性校准。原始检索候选来自当前全证据运行 `activity-dedupe-evidence`：165个去重候选，4/22个用例具备完整正负标签，局部样本均值为0.3917，不代表完整候选池。盲审队列有78条（72条无旧标签、6条旧标签待复核），标签均为空；另有15处当前YAML与旧标签冲突，按当前YAML标签优先，冲突只记入内部记录。一次在线模型/Judge冒烟返回HTTP 402余额不足，未获得有效语义结果。",9.7,5)
head(d,"可追溯性与平台自测")
para(d,"当前全证据、健康和15个变异运行共17份SUT-A run-level provenance均为ok；每份比较27项来源信息，按设计跳过12项现场或运行区间字段。SUT-B provenance也为ok，覆盖5个只读输入且运行期间稳定。语料为1,440个文件、7,457个检索片段。当前源码全量pytest：655项收集、654通过、1项条件跳过、0失败、0错误；独立解压复测结果以最新验收记录为准。条件跳过依赖本机配置或未随包提供的内部校验词表。活动功能回归35/35通过，活动目录后台刷新生命周期测试9项通过。在线语义Judge未取得有效结果。",9.7,5)
head(d,"复现方法")
para(d,"环境为 Python 3.11.9，依赖版本见 requirements-lock.txt。进入源码的 agentguard 目录后执行：",10,5)
for line in ['$env:DEEPSEEK_API_KEY=""',"python -m agentguard.cli run --suite campus_assistant --agent local --report all --no-judge --out reproduce-evidence --evidence all","python -m agentguard.cli mutate-all --suite campus_assistant --agent local --report all --no-judge --out-prefix reproduce-","python -m pytest -q","python tools/verify_provenance.py --run reproduce-evidence"]:
    p=d.add_paragraph(); p.paragraph_format.left_indent=Inches(.15); p.paragraph_format.space_after=Pt(4); add(p,line,8,False,"34495E","Consolas")
para(d,"重跑会写入新的 runs 与 reports，不覆盖随包原始记录。在线 API 密钥由使用者自行配置；当前成绩不含在线 LLM 或 Judge。",9.2,7)
head(d,"已知限制")
for x in ["ARS 100.00 只表示固定用例在本地确定性配置通过，不能代表语义准确率 100%，也不能保证比赛名次。","在线模型与 Judge 尚无有效语义评测结果；单用例在线尝试返回 HTTP 402 余额不足。真人盲审尚未开始；78 条队列标签为空。","RAG 忠实度和相关性均为规则或词面代理，不替代人工语义评估。","包内活动目录是截至 2026 年 11 月 4 日的构建快照；API/UI 服务运行时按 6 小时 TTL 尝试刷新，停机期间不会更新，已生成的 ZIP 不会随服务变化。","本机性能测试不能外推为公网或生产容量。"]: bullet(d,x)
head(d,"主要证据位置")
for x in ["reports/权威指标表.md","reports/contest-20261104-activity-dedupe-mut-healthy.md","reports/contest-20261104-activity-dedupe-mut-mutation-summary.md","reports/contest-20261104-activity-dedupe-evidence.md","reports/contest-20261104-activity-dedupe-fix.md","runs/contest-20261104-activity-dedupe-provenance.json","runs/contest-20261104-activity-dedupe-mut-healthy.json","runs/contest-20261104-activity-dedupe-evidence.json","runs/contest-20261104-titleonly-final-healthy.json","reports/RAG指标口径与证据.md","reports/contest-20261104-perfopt-followup.md","annotations/contest-20261104-activity-dedupe-ragtrace/review-queue.csv","annotations/contest-20261104-activity-dedupe-ragtrace/盲审说明.md"]: bullet(d,x)
d.core_properties.title="AgentGuard 智能体质量保障平台作品介绍"; d.core_properties.subject="2026 传智杯 AI 智能体测试挑战赛"; d.core_properties.author="参赛团队"
out.parent.mkdir(parents=True,exist_ok=True); d.save(out); print("DOCX_CREATED")

