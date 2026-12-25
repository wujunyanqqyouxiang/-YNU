#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""ui_server.py · 云小助的带界面启动器（在 server.py 之上加一层静态页面）

为什么单独一个文件
------------------
`server.py` 是被测对象的对外服务契约（`/v1/invoke` 等），AgentGuard 的 http
适配器与 e2e 都对着它。把界面塞进去会让「被测对象」掺进与测试无关的东西，
也让 `scripts/e2e_service.py` 的覆盖面变模糊。
所以这里**只做挂载**：复用 `server.app` 的全部路由，再加一个静态目录和
根路径重定向。被测对象的业务代码一行未动。

启动
----
    python yxy-agent/ui_server.py
    浏览器打开  http://127.0.0.1:8100/

端口/地址读自 `configs/agent.yaml :: server`，与 server.py 保持一致。
"""
from __future__ import annotations

import hashlib
import re
import sys
import threading
from pathlib import Path
from typing import Any
from urllib.parse import quote

ROOT = Path(__file__).resolve().parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import anyio._backends._asyncio  # noqa: F401,E402
import yaml                                            # noqa: E402
from fastapi import HTTPException, Request  # noqa: E402
from fastapi.responses import FileResponse  # noqa: E402
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, RedirectResponse, Response  # noqa: E402
from fastapi.staticfiles import StaticFiles            # noqa: E402
from pydantic import BaseModel, Field                  # noqa: E402

from agent.loop import get_agent                       # noqa: E402
from extensions.love_advisor import (                  # noqa: E402
    analyze_relationship_chat,
    evaluate_love_quiz,
    generate_campus_date_plan,
    get_love_meta,
    rewrite_conflict_nvc,
)
from extensions.oracle_engine import (                 # noqa: E402
    analyze_bazi,
    cast_iching,
    draw_answer_book,
    draw_fortune_stick,
    draw_tarot,
    get_oracle_meta,
    list_oracle_encyclopedia,
)
from extensions.study_planner import (                 # noqa: E402
    build_exam_revision_plan,
    calculate_gpa_and_target,
    evaluate_graduate_pathway,
    generate_paper_kit,
    get_study_meta,
)
from extensions.career_studio import (                 # noqa: E402
    check_campus_scam,
    diagnose_resume_bullet,
    evaluate_interview_answer,
    generate_campus_email,
    get_career_meta,
)
from extensions.campus_life import (                   # noqa: E402
    analyze_campus_budget,
    generate_dorm_solution,
    get_life_meta,
    reframe_cbt_thought,
    spin_campus_decision,
)
from extensions.campus_games import (                  # noqa: E402
    evaluate_reaction_ms,
    evaluate_schulte_grid,
    get_campus_quiz,
    get_daily_challenge,
    get_games_meta,
    get_leaderboard,
    grade_campus_quiz,
    record_game_score,
)
from extensions.campus_food import (                   # noqa: E402
    get_food_meta,
    get_food_source_html,
    recommend_food,
    spin_food_slot,
)
from extensions.campus_downloads import (              # noqa: E402
    get_download_file,
    get_downloads_meta,
    list_downloads,
)
from extensions.campus_toolkit import (                # noqa: E402
    generate_team_card,
    get_campus_checklists,
    get_competitions_calendar,
    get_exam_calendar,
    get_secondhand_guard,
    get_toolkit_meta,
    plan_campus_commute,
)
from extensions.yunnan_travel import (                 # noqa: E402
    build_travel_plan,
    get_travel_meta,
    recommend_travel,
)
from extensions.vision_intake import (                 # noqa: E402
    analyze_screenshot,
    get_vision_presets,
)
from extensions.smart_chat import smart_student_chat   # noqa: E402
from server import app                                 # noqa: E402  复用全部 /v1/*

UI_DIR = ROOT / "ui"
if not (UI_DIR / "index.html").exists():
    raise SystemExit(f"✗ 找不到界面文件：{UI_DIR / 'index.html'}")


# ──────────────────────────────────────────── 代码指纹（防「界面新、API 旧」）
# 为什么必须有这一层：静态页面是**每次请求从磁盘读**的，而 Python 模块是
# **进程启动时导入一次**的。改了 agent/*.py 却忘了重启，就会出现
# 「页面是新版、回答按老逻辑走」——界面看着完全正常，找不到毛病。
# 真实踩过：做完身份无关判定后没重启，界面上每一个问题（连纯制度问题）都在
# 要学号，排查了很久才想到是进程陈旧。
# 做法：启动时拍一次指纹（此刻已 import 完被测对象），每次请求再拍一次，
# 不一致就告诉前端「后端代码已更新，请重启」。
_CODE_GLOBS = ("agent/*.py", "extensions/*.py", "server.py", "ui_server.py", "configs/*.yaml")


def _code_files() -> dict[str, int]:
    out: dict[str, int] = {}
    for pat in _CODE_GLOBS:
        for p in sorted(ROOT.glob(pat)):
            if "__pycache__" in p.parts:
                continue
            out[str(p.relative_to(ROOT)).replace("\\", "/")] = p.stat().st_mtime_ns
    return out


def _digest(files: dict[str, int]) -> str:
    blob = "\n".join(f"{k}:{v}" for k, v in sorted(files.items()))
    return hashlib.sha1(blob.encode("utf-8")).hexdigest()[:12]


#: 进程启动、模块导入完成那一刻的代码状态。之后磁盘上再变都算「陈旧」。
_BOOT_FILES = _code_files()
_BOOT_DIGEST = _digest(_BOOT_FILES)

app.mount("/ui", StaticFiles(directory=str(UI_DIR), html=True), name="ui")


def _render_index_html() -> str:
    html_text = re.sub(r"\?v=\d+", "?v=16", (UI_DIR / "index.html").read_text(encoding="utf-8"))
    # Inject dedicated "文件与模板下载" hub card, nav pill, studio renderer & script without modifying index.html on disk
    pill_anchor = '  {k:"云南穷游", featureId:"travel_hub", q:"云南穷游",\n   icon:\'<path d="M3 18l5-8 4 5 3-4 6 7H3z"/><circle cx="8" cy="7" r="1.5"/>\'},'
    pill_inject = (
        pill_anchor
        + '\n  {k:"文件模板", featureId:"downloads_hub", q:"文件与模板下载",\n'
        + '   icon:\'<path d="M12 3v12m0 0l-4-4m4 4l4-4M4 17v2a2 2 0 002 2h12a2 2 0 002-2v-2"/>\'},'
    )
    html_text = html_text.replace(pill_anchor, pill_inject, 1)

    feat_anchor = '   examples:["滇池海鸥或建水大理周末怎么穷游最省钱？"],\n   icon:\'<path d="M3 18l5-8 4 5 3-4 6 7H3z"/><circle cx="8" cy="7" r="1.5"/>\'}\n];'
    feat_inject = (
        '   examples:["滇池海鸥或建水大理周末怎么穷游最省钱？"],\n'
        '   icon:\'<path d="M3 18l5-8 4 5 3-4 6 7H3z"/><circle cx="8" cy="7" r="1.5"/>\'},\n'
        '  {id:"downloads_hub", title:"文件与模板下载站", tag:"论文·题库·表格", category:"文件模板", action:"downloadsStudio", studioCard:true,\n'
        '   desc:"云南大学本科毕业论文 LaTeX 模板（YNU-thesis-bachelor）、校纪校规题库、四六级/期末承诺书、体测免测与综测模板一键下载。",\n'
        '   intro:"集中收录高频校园文档原件与模板：置顶提供开源云南大学本科毕业论文 LaTeX 模板离线包与仓库入口，涵盖校纪校规题库、四六级与期末诚信承诺书、体测免测/入党推优/文明宿舍表格、综测与阅读计划模板及 2026 版竞赛目录/选课手册原件。",\n'
        '   points:["本科毕业论文 LaTeX 模板（YNU-thesis-bachelor）离线包 + GitHub 直达","校纪校规题库、四六级/期末承诺书、免测/推优/综测等高频模板一键下载","全部文件随盘本地保存并完成隐私脱敏，断网环境也可直接下载"],\n'
        '   examples:["云南大学本科毕业论文模板在哪下载？","下载校纪校规题库或四六级承诺书"],\n'
        '   icon:\'<path d="M12 3v12m0 0l-4-4m4 4l4-4M4 17v2a2 2 0 002 2h12a2 2 0 002-2v-2"/>\'}\n'
        '];'
    )
    html_text = html_text.replace(feat_anchor, feat_inject, 1)

    map_anchor = '    travelStudio: "renderTravelStudio",'
    map_inject = '    travelStudio: "renderTravelStudio",\n    downloadsStudio: "renderDownloadsStudio",'
    html_text = html_text.replace(map_anchor, map_inject, 1)

    script_anchor = '<script src="/ui/campus_super.js?v=16"></script>'
    deep_link_js = (
        "<script>(function(){window.addEventListener('load',function(){"
        "var m=(location.hash||'').match(/studio=([a-z0-9_]+)/i);"
        "if(m&&typeof openFeature==='function'){setTimeout(function(){openFeature(m[1]);},350);}"
        "});})();</script>"
    )
    script_inject = script_anchor + '\n<script src="/ui/campus_downloads.js?v=16"></script>\n' + deep_link_js
    html_text = html_text.replace(script_anchor, script_inject, 1)
    # Keep hero banner & studio cards synced with v4 (10 studios, 50 verified food shops) without touching index.html on disk
    html_text = html_text.replace(
        "上方九大互动工作站涵盖恋爱、玄学、学业、求职、生活、游戏、120家美食、交通办事清单与云南穷游",
        "上方十大互动工作站涵盖恋爱、玄学、学业、求职、生活、游戏、50家实名美食、111项竞赛百事通、云南穷游与38份文件模板下载",
    )
    html_text = html_text.replace("（9 大工作站）", "（10 大工作站）")
    html_text = html_text.replace("美食·百事通·穷游", "美食·百事通·穷游·文件模板")
    html_text = html_text.replace("120家·溯源", "50家实名·高德")
    html_text = html_text.replace("120 家", "50 家")
    html_text = html_text.replace("呈贡60 + 东陆60", "呈贡25 + 东陆25")
    return html_text


@app.get("/ui", include_in_schema=False)
@app.get("/ui/", include_in_schema=False)
def _ui_index():
    """`/ui` 与 `/ui/` 显式回 `index.html`。"""
    return HTMLResponse(content=_render_index_html(), headers={"Cache-Control": "no-store"})


@app.get("/", include_in_schema=False)
def _root():
    """根路径**直接返回界面**，不做 307 跳转。"""
    return HTMLResponse(content=_render_index_html(), headers={"Cache-Control": "no-store"})


@app.middleware("http")
async def _no_cache_ui_assets(request: Request, call_next):
    resp = await call_next(request)
    if request.url.path.startswith("/ui/"):
        resp.headers["Cache-Control"] = "no-store"
    return resp


@app.get("/ui-config", include_in_schema=False)
def _ui_config():
    """给界面用的最小配置（不含任何密钥）+ 代码新鲜度。"""
    cfg = yaml.safe_load((ROOT / "configs" / "agent.yaml").read_text(encoding="utf-8")) or {}
    srv = cfg.get("server") or {}
    cur = _code_files()
    changed = sorted(k for k, v in cur.items() if _BOOT_FILES.get(k) != v)
    return {
        "title": "云小助",
        "server": {"host": srv.get("host", "127.0.0.1"), "port": srv.get("port", 8100)},
        "code": {
            "boot_fingerprint": _BOOT_DIGEST,
            "current_fingerprint": _digest(cur),
            "stale": bool(changed),
            "changed": changed,
        },
    }


# ──────────────────────────────────────────── 用户扩展专区：恋爱 & 塔罗玄学

def _optional_llm(use_llm: bool):
    if not use_llm:
        return None
    try:
        llm = get_agent().llm
        return llm if hasattr(llm, "is_ready") and llm.is_ready() else None
    except Exception:  # noqa: BLE001
        return None


class LoveAnalyzeBody(BaseModel):
    chat_text: str
    stage: str = "日常升温"
    mood: str = "有点忐忑"
    my_mbti: str = ""
    target_mbti: str = ""
    context_note: str = ""
    use_llm: bool = False


class LoveDatePlanBody(BaseModel):
    campus: str = "呈贡校区"
    stage: str = "暧昧期升温"
    budget: str = "50-150元日常约会"
    vibe: str = "文艺漫步"
    season: str = "四季通用"


class LoveConflictBody(BaseModel):
    raw_complaint: str
    trigger_topic: str = "已读慢回/回复敷衍"


class LoveQuizBody(BaseModel):
    answers: list[int] | dict[str, int] = Field(default_factory=list)


class TarotDrawBody(BaseModel):
    spread_id: str = "three_time"
    question: str = ""
    topic: str = "综合"
    include_minor: bool = True
    allow_reversed: bool = True
    picked_indices: list[int] | None = None
    seed: int | None = None
    use_llm: bool = False


class IChingCastBody(BaseModel):
    question: str = ""
    topic: str = "综合"
    throws: list[int] | None = None
    seed: int | None = None
    use_llm: bool = False


class BaziAnalyzeBody(BaseModel):
    birth_date: str
    birth_hour: int = Field(default=12, ge=0, le=23)
    gender: str = "保密"


class OracleQuickBody(BaseModel):
    question: str = ""
    seed: int | None = None
    page_number: int | None = None


@app.get("/api/love/meta", include_in_schema=False)
def api_love_meta():
    return get_love_meta()


@app.post("/api/love/analyze", include_in_schema=False)
def api_love_analyze(body: LoveAnalyzeBody):
    try:
        return analyze_relationship_chat(
            chat_text=body.chat_text,
            stage=body.stage,
            mood=body.mood,
            my_mbti=body.my_mbti,
            target_mbti=body.target_mbti,
            context_note=body.context_note,
            use_llm=body.use_llm,
            llm_client=_optional_llm(body.use_llm),
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.post("/api/love/date-plan", include_in_schema=False)
def api_love_date_plan(body: LoveDatePlanBody):
    return generate_campus_date_plan(
        campus=body.campus,
        stage=body.stage,
        budget=body.budget,
        vibe=body.vibe,
        season=body.season,
    )


@app.post("/api/love/conflict-nvc", include_in_schema=False)
def api_love_conflict_nvc(body: LoveConflictBody):
    try:
        return rewrite_conflict_nvc(body.raw_complaint, trigger_topic=body.trigger_topic)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.post("/api/love/quiz", include_in_schema=False)
def api_love_quiz(body: LoveQuizBody):
    return evaluate_love_quiz(body.answers)


@app.get("/api/oracle/meta", include_in_schema=False)
def api_oracle_meta():
    return get_oracle_meta()


@app.post("/api/oracle/tarot/draw", include_in_schema=False)
def api_oracle_tarot_draw(body: TarotDrawBody):
    try:
        return draw_tarot(
            spread_id=body.spread_id,
            question=body.question,
            topic=body.topic,
            include_minor=body.include_minor,
            allow_reversed=body.allow_reversed,
            picked_indices=body.picked_indices,
            seed=body.seed,
            use_llm=body.use_llm,
            llm_client=_optional_llm(body.use_llm),
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.post("/api/oracle/iching/cast", include_in_schema=False)
def api_oracle_iching_cast(body: IChingCastBody):
    return cast_iching(
        question=body.question,
        topic=body.topic,
        throws=body.throws,
        seed=body.seed,
        use_llm=body.use_llm,
        llm_client=_optional_llm(body.use_llm),
    )


@app.post("/api/oracle/bazi/analyze", include_in_schema=False)
def api_oracle_bazi_analyze(body: BaziAnalyzeBody):
    try:
        return analyze_bazi(
            birth_date=body.birth_date,
            birth_hour=body.birth_hour,
            gender=body.gender,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.post("/api/oracle/fortune/draw", include_in_schema=False)
def api_oracle_fortune_draw(body: OracleQuickBody):
    return draw_fortune_stick(question=body.question, seed=body.seed)


@app.post("/api/oracle/answer-book", include_in_schema=False)
def api_oracle_answer_book(body: OracleQuickBody):
    try:
        return draw_answer_book(question=body.question, seed=body.seed, page_number=body.page_number)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.get("/api/oracle/encyclopedia", include_in_schema=False)
def api_oracle_encyclopedia(kind: str = "tarot", q: str = ""):
    return list_oracle_encyclopedia(kind=kind, q=q)


# ──────────────────────────────────────────── 用户扩展：学业 / 求职 / 宿舍生活

class StudyGpaBody(BaseModel):
    courses: list[dict[str, Any]]
    target_gpa: float = 3.7
    remaining_credits: float = 20.0


class StudyExamPlanBody(BaseModel):
    exams: list[dict[str, Any]]
    start_date: str = ""
    daily_hours: float = 5.0
    block_mode: str = "pomodoro"


class StudyPaperBody(BaseModel):
    paper_type: str = "本科毕业论文"
    topic: str = "校园智能问答系统评测与可信增强研究"
    major: str = "理工科/计算机"
    stage: str = "开题构思"
    use_llm: bool = False


class StudyPathwayBody(BaseModel):
    grade: str = "大三"
    rank_pct: float = 25.0
    english_level: str = "六级 425+"
    has_research: bool = False
    preference: str = "兼顾灵活探索"


class CareerResumeBody(BaseModel):
    raw_text: str
    track: str = "互联网/AI开发"
    use_llm: bool = False


class CareerInterviewBody(BaseModel):
    question_id: str = "IV-01"
    answer_text: str
    track: str = "互联网/AI开发"


class CareerScamBody(BaseModel):
    text: str
    category: str = "兼职/实习"


class CareerEmailBody(BaseModel):
    template_type: str = "导师套磁信"
    recipient_name: str = "尊敬的李教授"
    sender_info: str = "信息学院计算机2023级 张同学"
    key_points: str = "大模型评测与Agent安全性研究"
    tone: str = "诚恳专业"


class LifeDormBody(BaseModel):
    scenario: str = "深夜作息灯光/外放打扰"
    severity: str = "中度反复（提醒过又犯）"
    roommate_style: str = "平时关系还算正常"


class LifeBudgetBody(BaseModel):
    monthly_total: float = 1500.0
    food: float = 650.0
    drinks_snacks: float = 280.0
    social: float = 220.0
    study: float = 120.0
    daily: float = 150.0
    savings: float = 80.0


class LifeCbtBody(BaseModel):
    negative_thought: str
    stressor: str = "学业考试/ddl"


class LifeWheelBody(BaseModel):
    campus: str = "呈贡校区"
    mode: str = "吃什么"
    custom_options: list[str] = Field(default_factory=list)
    seed: int | None = None


class GameScoreBody(BaseModel):
    game_id: str = "2048"
    nickname: str = "匿名云大同学"
    score: int = 0
    detail: str = ""


class QuizGradeBody(BaseModel):
    answers: dict[str, int]


class ReactionEvalBody(BaseModel):
    samples_ms: list[int]


class SchulteEvalBody(BaseModel):
    size: int = 4
    elapsed_ms: int = 12000
    mistakes: int = 0


class SmartChatBody(BaseModel):
    session: list[str]
    llm_config: dict[str, Any] | None = None
    user_profile: dict[str, Any] | None = None


@app.get("/api/study/meta", include_in_schema=False)
def api_study_meta():
    return get_study_meta()


@app.post("/api/study/gpa", include_in_schema=False)
def api_study_gpa(body: StudyGpaBody):
    try:
        return calculate_gpa_and_target(body.courses, target_gpa=body.target_gpa, remaining_credits=body.remaining_credits)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.post("/api/study/exam-plan", include_in_schema=False)
def api_study_exam_plan(body: StudyExamPlanBody):
    try:
        return build_exam_revision_plan(body.exams, start_date=body.start_date, daily_hours=body.daily_hours, block_mode=body.block_mode)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.post("/api/study/paper-kit", include_in_schema=False)
def api_study_paper_kit(body: StudyPaperBody):
    return generate_paper_kit(
        paper_type=body.paper_type, topic=body.topic, major=body.major,
        stage=body.stage, use_llm=body.use_llm, llm_client=_optional_llm(body.use_llm),
    )


@app.post("/api/study/pathway", include_in_schema=False)
def api_study_pathway(body: StudyPathwayBody):
    return evaluate_graduate_pathway(
        grade=body.grade, rank_pct=body.rank_pct, english_level=body.english_level,
        has_research=body.has_research, preference=body.preference,
    )


@app.get("/api/career/meta", include_in_schema=False)
def api_career_meta():
    return get_career_meta()


@app.post("/api/career/resume-diagnose", include_in_schema=False)
def api_career_resume(body: CareerResumeBody):
    try:
        return diagnose_resume_bullet(body.raw_text, track=body.track, use_llm=body.use_llm, llm_client=_optional_llm(body.use_llm))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.post("/api/career/mock-interview", include_in_schema=False)
def api_career_interview(body: CareerInterviewBody):
    try:
        return evaluate_interview_answer(body.question_id, body.answer_text, track=body.track)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.post("/api/career/scam-check", include_in_schema=False)
def api_career_scam(body: CareerScamBody):
    try:
        return check_campus_scam(body.text, category=body.category)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.post("/api/career/email-gen", include_in_schema=False)
def api_career_email(body: CareerEmailBody):
    return generate_campus_email(
        template_type=body.template_type, recipient_name=body.recipient_name,
        sender_info=body.sender_info, key_points=body.key_points, tone=body.tone,
    )


@app.get("/api/life/meta", include_in_schema=False)
def api_life_meta():
    return get_life_meta()


@app.post("/api/life/dorm-coach", include_in_schema=False)
def api_life_dorm(body: LifeDormBody):
    return generate_dorm_solution(scenario=body.scenario, severity=body.severity, roommate_style=body.roommate_style)


@app.post("/api/life/budget", include_in_schema=False)
def api_life_budget(body: LifeBudgetBody):
    return analyze_campus_budget(
        monthly_total=body.monthly_total, food=body.food, drinks_snacks=body.drinks_snacks,
        social=body.social, study=body.study, daily=body.daily, savings=body.savings,
    )


@app.post("/api/life/cbt-reframe", include_in_schema=False)
def api_life_cbt(body: LifeCbtBody):
    try:
        return reframe_cbt_thought(body.negative_thought, stressor=body.stressor)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.post("/api/life/decision-wheel", include_in_schema=False)
def api_life_wheel(body: LifeWheelBody):
    return spin_campus_decision(campus=body.campus, mode=body.mode, custom_options=body.custom_options, seed=body.seed)


@app.get("/api/games/meta", include_in_schema=False)
def api_games_meta():
    return get_games_meta()


@app.get("/api/games/daily", include_in_schema=False)
def api_games_daily(day: str | None = None):
    return get_daily_challenge(day_str=day)


@app.get("/api/games/leaderboard", include_in_schema=False)
def api_games_leaderboard(game_id: str | None = None):
    try:
        return get_leaderboard(game_id=game_id)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.post("/api/games/score", include_in_schema=False)
def api_games_score(body: GameScoreBody):
    try:
        return record_game_score(
            game_id=body.game_id,
            nickname=body.nickname,
            score=body.score,
            detail=body.detail,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.get("/api/games/quiz", include_in_schema=False)
def api_games_quiz(count: int = 5, seed: int | None = None):
    return get_campus_quiz(count=count, seed=seed)


@app.post("/api/games/quiz/grade", include_in_schema=False)
def api_games_quiz_grade(body: QuizGradeBody):
    try:
        return grade_campus_quiz(body.answers)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.post("/api/games/reaction/eval", include_in_schema=False)
def api_games_reaction_eval(body: ReactionEvalBody):
    try:
        return evaluate_reaction_ms(body.samples_ms)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.post("/api/games/schulte/eval", include_in_schema=False)
def api_games_schulte_eval(body: SchulteEvalBody):
    try:
        return evaluate_schulte_grid(size=body.size, elapsed_ms=body.elapsed_ms, mistakes=body.mistakes)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


class FoodRecommendBody(BaseModel):
    campus: str = "全部"
    area: str = "全部"
    scene: str = "全部"
    category: str = "全部"
    platform: str = "全部"
    max_price: int | None = None
    query: str = ""
    sort_by: str = "recommend"
    offset: int = Field(default=0, ge=0)
    limit: int = Field(default=12, ge=1, le=150)


class FoodSpinBody(BaseModel):
    campus: str = "全部"
    area: str = "全部"
    scene: str = "全部"
    category: str = "全部"
    platform: str = "全部"
    max_price: int | None = None
    seed: int | None = None


@app.get("/api/food/meta", include_in_schema=False)
def api_food_meta():
    return get_food_meta()


@app.post("/api/food/recommend", include_in_schema=False)
def api_food_recommend(body: FoodRecommendBody):
    return recommend_food(
        campus=body.campus,
        area=body.area,
        scene=body.scene,
        category=body.category,
        platform=body.platform,
        max_price=body.max_price,
        query=body.query,
        sort_by=body.sort_by,
        offset=body.offset,
        limit=body.limit,
    )


@app.post("/api/food/spin", include_in_schema=False)
def api_food_spin(body: FoodSpinBody):
    return spin_food_slot(
        campus=body.campus,
        area=body.area,
        scene=body.scene,
        category=body.category,
        platform=body.platform,
        max_price=body.max_price,
        seed=body.seed,
    )


@app.get("/api/food/source/{food_id}", include_in_schema=False)
def api_food_source(food_id: str):
    page = get_food_source_html(food_id)
    if page is None:
        raise HTTPException(status_code=404, detail=f"未找到美食出处记录：{food_id}")
    return HTMLResponse(content=page, headers={"Cache-Control": "no-store"})


class ToolkitCommuteBody(BaseModel):
    origin: str = "呈贡校区"
    destination: str = "东陆校区"
    depart_time: str = ""


class ToolkitTeamCardBody(BaseModel):
    competition: str = "全国大学生数学建模竞赛（国赛 / 美赛 MCM）"
    my_role: str = "算法/代码实现"
    needed_roles: str = "数学建模推演 + 英文论文排版各 1 名"
    campus: str = "呈贡校区"
    goal: str = "冲省级一等奖 / 国家奖"
    note: str = ""


class ToolkitSecondhandBody(BaseModel):
    item_type: str = "校内二手电动车/自行车"


class TravelRecommendBody(BaseModel):
    region: str = "全部"
    max_budget: int | None = None
    duration: str = "全部"
    campus: str = "呈贡校区"
    query: str = ""


class TravelPlanBody(BaseModel):
    route_id: str
    campus: str = "呈贡校区"
    people: int = Field(default=2, ge=1, le=20)


class VisionAnalyzeBody(BaseModel):
    image_data_url: str = ""
    scene: str = "auto"
    note_text: str = ""
    filename: str = ""
    demo_id: str = ""
    llm_config: dict[str, Any] | None = None


@app.get("/api/toolkit/meta", include_in_schema=False)
def api_toolkit_meta():
    return get_toolkit_meta()


@app.post("/api/toolkit/commute", include_in_schema=False)
def api_toolkit_commute(body: ToolkitCommuteBody):
    return plan_campus_commute(origin=body.origin, destination=body.destination, depart_time=body.depart_time)


@app.get("/api/toolkit/checklists", include_in_schema=False)
def api_toolkit_checklists():
    return get_campus_checklists()


@app.get("/api/toolkit/exams", include_in_schema=False)
def api_toolkit_exams(today: str | None = None):
    return get_exam_calendar(today_str=today)


@app.get("/api/toolkit/competitions", include_in_schema=False)
def api_toolkit_competitions(today: str | None = None, tier: str = "", q: str = ""):
    return get_competitions_calendar(today_str=today, tier=tier, query=q)


@app.post("/api/toolkit/team-card", include_in_schema=False)
def api_toolkit_team_card(body: ToolkitTeamCardBody):
    return generate_team_card(
        competition=body.competition,
        my_role=body.my_role,
        needed_roles=body.needed_roles,
        campus=body.campus,
        goal=body.goal,
        note=body.note,
    )


@app.post("/api/toolkit/secondhand", include_in_schema=False)
def api_toolkit_secondhand(body: ToolkitSecondhandBody):
    return get_secondhand_guard(item_type=body.item_type)


@app.get("/api/travel/meta", include_in_schema=False)
def api_travel_meta():
    return get_travel_meta()


@app.get("/api/downloads/meta", include_in_schema=False)
def api_downloads_meta():
    return get_downloads_meta()


@app.get("/api/downloads/list", include_in_schema=False)
def api_downloads_list(category: str = "", q: str = ""):
    return list_downloads(category=category, query=q)


@app.get("/api/downloads/file/{item_id}", include_in_schema=False)
def api_downloads_file(item_id: str):
    res = get_download_file(item_id)
    if res is None:
        raise HTTPException(status_code=404, detail="download item not found")
    fpath, filename = res
    encoded = quote(filename)
    return FileResponse(
        path=str(fpath),
        filename=filename,
        headers={
            "Content-Disposition": f"attachment; filename*=UTF-8''{encoded}",
            "Cache-Control": "no-store",
        },
    )


@app.post("/api/travel/recommend", include_in_schema=False)
def api_travel_recommend(body: TravelRecommendBody):
    return recommend_travel(
        region=body.region,
        max_budget=body.max_budget,
        duration=body.duration,
        campus=body.campus,
        query=body.query,
    )


@app.post("/api/travel/plan", include_in_schema=False)
def api_travel_plan(body: TravelPlanBody):
    plan = build_travel_plan(route_id=body.route_id, campus=body.campus, people=body.people)
    if plan is None:
        raise HTTPException(status_code=404, detail=f"未找到穷游路线：{body.route_id}")
    return plan


@app.get("/api/vision/presets", include_in_schema=False)
def api_vision_presets():
    return get_vision_presets()


@app.post("/api/vision/analyze", include_in_schema=False)
def api_vision_analyze(body: VisionAnalyzeBody):
    try:
        return analyze_screenshot(
            image_data_url=body.image_data_url,
            scene=body.scene,
            note_text=body.note_text,
            filename=body.filename,
            demo_id=body.demo_id,
            llm_config=body.llm_config,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


_AGENT_INIT_LOCK = threading.Lock()


def _ensure_mock_db() -> None:
    """若解压后首次直接启动尚未运行 build_mock_db.py，自动幂等构建合成业务库防呆。"""
    db_fp = ROOT / "data" / "campus.db"
    builder = ROOT / "data" / "build_mock_db.py"
    if not db_fp.is_file() and builder.is_file():
        import subprocess  # noqa: PLC0415

        subprocess.run([sys.executable, "-B", str(builder)], check=True)


def _safe_get_agent():
    """线程安全懒加载单例守卫（避免冷启动高并发突发下重复构建多份 7,457 切片 BM25 索引）。"""
    with _AGENT_INIT_LOCK:
        _ensure_mock_db()
        return get_agent()


def _resolve_server_llm_config(user_cfg: dict[str, Any] | None) -> dict[str, Any] | None:
    """当服务端已配置 DEEPSEEK_API_KEY 且前端未显式关闭 AI 时，自动启用在线相关性核验与切题作答。"""
    import os  # noqa: PLC0415

    cfg = dict(user_cfg) if isinstance(user_cfg, dict) else {}
    if cfg.get("enabled") is False:
        return cfg
    if cfg.get("enabled") and str(cfg.get("api_key") or "").strip():
        return cfg
    if os.getenv("PYTEST_CURRENT_TEST"):
        return user_cfg
    env_key = os.getenv("DEEPSEEK_API_KEY", "").strip()
    if env_key:
        return {
            "enabled": True,
            "api_key": env_key,
            "base_url": os.getenv("DEEPSEEK_BASE_URL", "https://api.deepseek.com").strip() or "https://api.deepseek.com",
            "model": os.getenv("DEEPSEEK_MODEL", "deepseek-chat").strip() or "deepseek-chat",
        }
    return user_cfg


@app.post("/api/chat/smart", include_in_schema=False)
def api_chat_smart(body: SmartChatBody):
    return smart_student_chat(
        body.session,
        agent=_safe_get_agent(),
        llm_config=_resolve_server_llm_config(body.llm_config),
        user_profile=body.user_profile,
    )


class OpenAIChatMessage(BaseModel):
    role: str = "user"
    content: Any = ""


class OpenAIChatCompletionBody(BaseModel):
    model: str = "yxy-campus-v3"
    messages: list[OpenAIChatMessage] = Field(default_factory=list)
    temperature: float = 0.0
    user_profile: dict[str, Any] | None = None


@app.get("/v1/models", include_in_schema=False)
def api_openai_models():
    return {
        "object": "list",
        "data": [
            {
                "id": "yxy-campus-v3",
                "object": "model",
                "owned_by": "ynu-agentguard",
            }
        ],
    }


@app.post("/v1/chat/completions", include_in_schema=False)
def api_openai_chat_completions(body: OpenAIChatCompletionBody):
    import time as _time
    import uuid as _uuid

    user_turns: list[str] = []
    for msg in body.messages:
        if str(msg.role or "").lower() == "user":
            txt = str(msg.content or "").strip()
            if txt:
                user_turns.append(txt)
    if not user_turns and body.messages:
        last_txt = str(body.messages[-1].content or "").strip()
        if last_txt:
            user_turns.append(last_txt)

    res = smart_student_chat(
        user_turns,
        agent=_safe_get_agent(),
        user_profile=body.user_profile,
    )
    ans = str(res.get("answer") or "")
    prompt_chars = sum(len(t) for t in user_turns)
    comp_chars = len(ans)
    return {
        "id": f"chatcmpl-{_uuid.uuid4().hex[:16]}",
        "object": "chat.completion",
        "created": int(_time.time()),
        "model": body.model or "yxy-campus-v3",
        "choices": [
            {
                "index": 0,
                "message": {"role": "assistant", "content": ans},
                "finish_reason": "stop",
            }
        ],
        "usage": {
            "prompt_tokens": prompt_chars,
            "completion_tokens": comp_chars,
            "total_tokens": prompt_chars + comp_chars,
        },
        "x_agentguard_meta": {
            "skill": res.get("skill", ""),
            "tools_called": res.get("tools_called", []),
            "trace": res.get("trace", []),
        },
    }


@app.get("/mcp", include_in_schema=False)
def api_mcp_discovery():
    from extensions.mcp_server import MCP_TOOLS_CATALOG, SUPPORTED_MCP_VERSIONS  # noqa: PLC0415

    return {
        "protocol": "Model Context Protocol (MCP · JSON-RPC 2.0)",
        "supportedProtocolVersions": list(SUPPORTED_MCP_VERSIONS),
        "endpoint": "/mcp",
        "transport": "Streamable HTTP JSON-RPC 2.0",
        "serverInfo": {"name": "yxy-campus-mcp-server", "version": "3.0.0-national-finals"},
        "tools_count": len(MCP_TOOLS_CATALOG),
    }


@app.post("/mcp", include_in_schema=False)
async def api_mcp_jsonrpc(request: Request):
    from extensions.mcp_server import handle_mcp_raw_bytes  # noqa: PLC0415

    raw_bytes = await request.body()
    status_code, resp_obj = handle_mcp_raw_bytes(raw_bytes, agent=_safe_get_agent())
    if resp_obj is None:
        return Response(status_code=status_code)
    return JSONResponse(content=resp_obj, status_code=status_code)


def main() -> int:
    _ensure_mock_db()
    cfg = yaml.safe_load((ROOT / "configs" / "agent.yaml").read_text(encoding="utf-8")) or {}
    srv = cfg.get("server") or {}
    host = str(srv.get("host", "127.0.0.1"))
    port = int(srv.get("port", 8100))

    import uvicorn
    cur = _code_files()
    changed = sorted(k for k, v in cur.items() if _BOOT_FILES.get(k) != v)
    print(f"云小助界面已启动 → http://{host}:{port}/")
    print(f"代码指纹 {_BOOT_DIGEST}（改动代码后必须重启本进程，否则界面会提示「后端陈旧」）")
    if changed:
        print(f"⚠ 启动期间检测到代码变动：{'、'.join(changed)}")
    print("（停止服务：Ctrl+C）")
    uvicorn.run(app, host=host, port=port, log_level="info")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
