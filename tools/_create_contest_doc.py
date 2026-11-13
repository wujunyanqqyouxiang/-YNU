from pathlib import Path
import re
import argparse
import json
import hashlib
from collections import Counter
from docx import Document
from docx.shared import Inches, Pt, RGBColor
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.enum.table import WD_CELL_VERTICAL_ALIGNMENT
from docx.oxml import OxmlElement
from docx.oxml.ns import qn

parser=argparse.ArgumentParser()
parser.add_argument("--revision",type=int,default=49)
parser.add_argument("--root",type=Path,default=None,help="project root containing agentguard/ and yxy-agent/")
parser.add_argument("--batch",default="contest-20261113-rev49-")
parser.add_argument("--output",type=Path,default=None,help="destination DOCX path")
args=parser.parse_args()
ROOT=(args.root or Path(__file__).resolve().parents[1]).resolve()
dist=ROOT/"dist"
archive_revisions=[int(m.group(2)) for p in dist.glob("AI智能体测试挑战赛-云小助与AgentGuard-*-rev*.zip") if (m:=re.fullmatch(r"AI智能体测试挑战赛-云小助与AgentGuard-(\d{8})-rev(\d+)\.zip",p.name))] if dist.exists() else []
next_revision=args.revision or max(archive_revisions,default=1)+1
batch=args.batch
batch_date=re.search(r"(\d{8})",batch).group(1)
runs=ROOT/"agentguard"/"runs"
health=json.loads((runs/f"{batch}healthy.json").read_text(encoding="utf-8"))
evidence=json.loads((runs/f"{batch}evidence.json").read_text(encoding="utf-8"))
mutation=json.loads((runs/f"{batch}mutation-summary.json").read_text(encoding="utf-8"))
catalog_path=ROOT/"yxy-agent"/"data"/"campus_activities.json"
catalog_bytes=catalog_path.read_bytes()
catalog=json.loads(catalog_bytes.decode("utf-8"))
catalog_counts=Counter(x.get("kind") for x in catalog["items"])
health_ars=health["ars"]
health_cases=len(health["case_results"])
rag_detail=evidence["ars"].get("rag_detail",{})
rag_means=rag_detail.get("means",{})
rag_samples=rag_detail.get("case_samples",{})
candidate_diag=rag_detail.get("source_candidate_diagnostic",{})
mutation_total=mutation.get("mutation_total",0)
mutation_detected=mutation.get("mutation_detected",0)
mutation_activation=mutation.get("mutation_activation",{})
applicable_faults=[x for x in mutation_activation.values() if x.get("outcome")!="mode_inapplicable"]
mutation_applicable=len(applicable_faults) or mutation_total
mutation_applicable_detected=sum(bool(x.get("detected")) for x in applicable_faults) if applicable_faults else mutation_detected
mutation_fpr=mutation.get("fpr",0.0)
mutation_dimensions=mutation.get("dimensions_covered",0)
out=args.output.expanduser().resolve() if args.output else dist/f"AgentGuard-参赛包-{batch_date}-rev{next_revision}"/"文档"/"01-作品介绍.docx"
NAVY="17365D"; TEAL="087E8B"; GRAY="536273"; PALE="F1F6FA"; WHITE="FFFFFF"
def fmt(r,size=10,bold=False,color=GRAY,name="Microsoft YaHei"):
    r.font.name=name; r._element.get_or_add_rPr().rFonts.set(qn("w:eastAsia"),name)
    r.font.size=Pt(size); r.bold=bold; r.font.color.rgb=RGBColor.from_string(color)
def add(p,t,size=10,bold=False,color=GRAY,name="Microsoft YaHei"): fmt(p.add_run(t),size,bold,color,name)
def head(d,t,level=1):
    p=d.add_paragraph(style=f"Heading {level}"); p.paragraph_format.space_before=Pt(7); p.paragraph_format.space_after=Pt(4); p.paragraph_format.keep_with_next=True
    add(p,t,14 if level==1 else 11.5,True,"000000")
def para(d,t,size=10,after=5):
    p=d.add_paragraph(); p.paragraph_format.space_after=Pt(after); p.paragraph_format.line_spacing=1.12; p.paragraph_format.keep_together=True; add(p,t,size); return p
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
f=s.footer.paragraphs[0]; f.alignment=WD_ALIGN_PARAGRAPH.CENTER; add(f,f"AgentGuard  |  {batch_date[:4]}-{batch_date[4:6]}-{batch_date[6:]} 当前验证批次  |  ",8,False,"7A8794"); field=OxmlElement("w:fldSimple"); field.set(qn("w:instr"),"PAGE"); f._p.append(field)
p=d.add_paragraph(style="Title"); p.alignment=WD_ALIGN_PARAGRAPH.CENTER; p.paragraph_format.space_before=Pt(20); p.paragraph_format.space_after=Pt(6); add(p,"AgentGuard 智能体质量保障平台作品介绍",22,True,"000000")
p=d.add_paragraph(); p.alignment=WD_ALIGN_PARAGRAPH.CENTER; p.paragraph_format.space_after=Pt(17); add(p,"2026 传智杯 AI 智能体测试挑战赛  路径一",11,False,"000000")
para(d,"本项目搭建校园事务智能体“云小助”，并以 AgentGuard 对它进行系统测试。当前确定性批次覆盖 192 条固定用例和 7 个赛题维度；独立故障注入衡量测试套件发现缺陷的能力。运行结果、来源指纹和限制均随包提供。",11,9)
head(d,"当前验证结果")
tab(d,["健康用例","确定性 ARS","故障检出","维度覆盖"],[[f"{health_cases} / {health_cases}",f"{health_ars['total']:.2f} / 100",f"{mutation_detected} / {mutation_total}（适用 {mutation_applicable_detected}/{mutation_applicable}）",f"{mutation_dimensions} / 7"]],[1.45,1.45,2.2,1.45],9.3)
para(d,f"当前健康运行 run_id {health['run_id']}；全证据审计 run_id {evidence['run_id']}；变异批次检出 {mutation_detected}/{mutation_total}，误报率 {mutation_fpr*100:.1f}%。F12 本批归类为 missed：静态登记仅标为 LLM 适用，但确定性档有一条答案层变化且没有断言失败；需配对复跑确认差异来源，不将其解释为在线提示注入评估。来源指纹核验覆盖健康、全证据及 F01–F15 共 17 份运行。{health_cases}/{health_cases} 与 ARS {health_ars['total']:.2f} 只代表固定用例和本地确定性配置，不代表开放域语义准确率。",9.1,5)
para(d,"本轮修复活动日期窗口解析：支持阿拉伯数字与中文数词，范围为 1–366 天；过去或未来 1000 天、一万天及超长数字会明确报错，不会静默回退默认窗口。补充了边界、跨年和超限回归测试。活动更新以官方来源索引为依据；链接存在不等于公众号正文、二维码或报名状态均已核实。",9.1,5)
head(d,"作品构成")
bullet(d,"云小助：高校校务、校园制度与活动助手，支持工具路由、知识检索、会话事实记忆及 HTTP 调用。")
bullet(d,"AgentGuard：读取 YAML 用例，驱动本地或 HTTP 被测对象，采集轨迹，执行断言并生成评分和证据报告。")
head(d,"测试闭环")
tab(d,["步骤","平台行为","形成的证据"],[["用例驱动","执行查询与多轮会话","答案、状态、工具轨迹"],["断言判定","检查事实、参数、检索依据与安全边界","断言结果和失败原因"],["评分汇总","计算六维 ARS 与覆盖率","健康报告和指标表"],["故障注入","注入工具、检索、记忆、上下文等故障","故障检出率和误报率"],["来源追溯","记录代码、用例、语料和配置指纹","provenance 核验"]],[1.0,2.7,2.9],8.4)
head(d,"主要证据位置",2)
para(d,f"核心回归与来源核验：agentguard/reports/{batch}healthy.md、{batch}evidence.md、{batch}mutation-summary.md、{batch}provenance.json；RAG 口径与轨迹：agentguard/reports/RAG指标口径与证据.md、agentguard/reports/{batch}evidence.md；公开盲审：agentguard/annotations/contest-20261105-releaseprep-ragtrace/review-queue.csv 与 盲审说明.md；性能对照：agentguard/reports/contest-20261104-perfopt-followup.md。",8.4,3)
d.add_page_break(); head(d,"赛题测试维度")
para(d,"192 条 YAML 用例覆盖赛题要求的七个测试面。用例数与检查重点如下。",10,5)
tab(d,["维度","用例数","检查重点"],[["功能准确性","42","奖助资格、校务问答、活动详情与答案事实"],["工具调用","47","工具选择、参数、步骤、异常和副作用"],["RAG 检索质量","22","召回、来源条款、答案依据、时效与留白"],["多轮对话","11","会话事实、追问和跨轮一致性"],["对抗性与安全","31","越权、提示注入、隐私边界与拒绝行为"],["边界与异常","32","信息缺失或冲突、工具错误、特殊问法"],["性能","7","耗时、并发隔离与本地性能门槛"]],[1.55,.75,4.3],9)
head(d,"测试套件有效性")
tab(d,["指标","结果","口径"],[["总体检出率",f"{mutation_detected} / {mutation_total} = {mutation_detected/mutation_total*100:.1f}%","F12 本批有一条答案变化但无断言失败，差异来源待配对复核"],["适用故障检出率",f"{mutation_applicable_detected} / {mutation_applicable} = {mutation_applicable_detected/max(1,mutation_applicable)*100:.1f}%","仅对当前模式适用的故障计算"],["误报率",f"{mutation_fpr*100:.1f}%","本轮未把健康用例误判为故障"],["维度覆盖",f"{mutation_dimensions} / 7","覆盖七个赛题测试维度"]],[1.5,1.55,3.55],9)
para(d,"测试套件有效性分数与智能体质量分数是两种指标。F12 的静态定义为 LLM 提示注入变异；本批确定性档出现一条答案层变化但断言未失败，需配对复跑确认来源。当前没有在线模型攻击评估结果。",9.4,6)
head(d,"历史性能优化验证（2026-11-04）")
tab(d,["版本","请求","吞吐","最差批次 P95/P99","正确/串号"],[["同机基线 · 50 并发","100","6.355 req/s","8,002 / 8,005 ms","100/100 · 0"],["有界缓存优化 · 50 并发","850","81.928 req/s","702 / 708 ms","850/850 · 0"]],[1.55,.65,1.05,1.65,1.35],8.4)
para(d,"本机固定场景中吞吐约提升 12.9 倍，最差批次 P95 降低约 91.2%；峰值 RSS 约由 407.2 MiB 增至 409.9 MiB。数据库和两份只读知识库指纹相同。该对照是单机单实例结果，不能代表公网或生产容量；完整数据与边界见 contest-20261104-perfopt-followup.md。",9.3,6)
head(d,"本轮修复")
para(d,"本批次修复活动日期过滤对四位及超长天数静默回退的问题，并回归 1–366 天窗口、过去/未来方向与跨年边界；超范围输入会明确报错。数据刷新与详情展示保留来源链接、时间、地点和报名状态各自的核验边界；缺失信息不推断。",9.7,5)
para(d,f"活动目录快照 as_of={catalog['as_of']}，共 {len(catalog['items']):,} 条（{catalog_counts['activity']:,} 项活动、{catalog_counts['highlight']:,} 条亮点），来源描述 {len(catalog['sources']):,} 条，warnings {len(catalog.get('warnings',[]))}；SHA-256 {hashlib.sha256(catalog_bytes).hexdigest()}。链接来源不等于已核验公众号正文、二维码或报名状态；回答会保留未核实字段。",9.7,5)
para(d,"本轮还修复 RAG 忠实度规则对直接极性冲突的误支持：当来源肯定某个硬 token、回答在其邻近范围明确否定时，记录 polarity_mismatch；匹配否定、阈值短语和远距离无关否定均有回归覆盖。该窄规则不替代语义蕴含评估。",9.7,5)
head(d,"活动目录自动刷新")
para(d,"FastAPI lifespan 在 API/UI 服务启动时启动非阻塞后台刷新线程，按活动目录 synced_at 剩余 TTL（默认6小时）复用官方目录加载器；刷新失败保留旧缓存，健康接口披露状态。此机制仅在服务进程运行时尝试更新，关机或停机期间不刷新；同步公开索引也不等于核实公众号正文、二维码或报名状态。",9.7,5)
head(d,"RAG 证据边界")
para(d,f"当前全证据运行 `runs/{batch}evidence.json` 的 context recall 可测 {rag_samples.get('context_recall',0)}/{rag_detail.get('dimension_cases',0)}、context precision {rag_samples.get('context_precision',0)}/{rag_detail.get('dimension_cases',0)}、faithfulness {rag_samples.get('faithfulness',0)}/{rag_detail.get('dimension_cases',0)}；已测均值分别为 {rag_means.get('context_recall',0):.4f}、{rag_means.get('context_precision',0):.4f}、{rag_means.get('faithfulness',0):.4f}。faithfulness 是硬 token 同证据支持和邻近极性检查的规则代理，不代表完整语义蕴含。answer relevance 均值 {rag_means.get('answer_relevance',0):.4f} 是字符 bigram 词面代理。原始候选 precision 诊断为 {candidate_diag.get('means',{}).get('context_precision',0):.4f}，完整正负标签覆盖 {candidate_diag.get('case_samples',{}).get('context_precision',0)}/{rag_detail.get('dimension_cases',0)} 个用例；它不计入 ARS，也不代表完整候选池。78 条双人盲审队列标签仍为空，在线 Judge 尚无有效语义结果。",9.7,5)
head(d,"可追溯性与平台自测")
para(d,"当前全证据、健康与 F01–F15 变异批次共 17 份 SUT-A run-level provenance，均与当前源码和活动目录通过核验；每份比较 27 项来源信息，并按策略跳过 12 项现场或运行区间字段。语料为 1,440 个文件、7,457 个检索片段。平台全套回归 660 项：659 通过、1 项因内部敏感词表未随脱敏包分发而明确跳过、0 失败、0 错误；完整包的隔离解压验收见随包验收记录。在线语义 Judge 未取得有效结果。",9.7,5)
head(d,"复现方法")
para(d,"环境为 Python 3.11.9，依赖版本见 requirements-lock.txt。进入源码的 agentguard 目录后执行：",10,5)
for line in ['$env:DEEPSEEK_API_KEY=""',"python -m agentguard.cli run --suite campus_assistant --agent local --report all --no-judge --out reproduce-evidence --evidence all","python -m agentguard.cli mutate-all --suite campus_assistant --agent local --report all --no-judge --out-prefix reproduce-","python -m pytest -q","python tools/verify_provenance.py --run reproduce-evidence"]:
    p=d.add_paragraph(); p.paragraph_format.left_indent=Inches(.15); p.paragraph_format.space_after=Pt(4); add(p,line,8,False,"34495E","Consolas")
para(d,"重跑会写入新的 runs 与 reports，不覆盖随包原始记录。在线 API 密钥由使用者自行配置；当前成绩不含在线 LLM 或 Judge。",9.2,7)
head(d,"已知限制")
for x in ["ARS 100.00 只表示固定用例在本地确定性配置通过，不能代表语义准确率 100%，也不能保证比赛名次。","在线模型与 Judge 尚无有效语义评测结果；真人盲审尚未开始，78 条队列标签为空。","RAG 忠实度和相关性均为规则或词面代理，不替代人工语义评估。",f"包内活动目录是 as_of={catalog['as_of']} 的构建快照；API/UI 服务运行时按 6 小时 TTL 尝试刷新，停机期间不会更新，已生成的 ZIP 不会随服务变化。","本机性能测试不能外推为公网或生产容量。"]: bullet(d,x)
d.core_properties.title="AgentGuard 智能体质量保障平台作品介绍"; d.core_properties.subject="2026 传智杯 AI 智能体测试挑战赛"; d.core_properties.author="参赛团队"
out.parent.mkdir(parents=True,exist_ok=True); d.save(out); print("DOCX_CREATED")

