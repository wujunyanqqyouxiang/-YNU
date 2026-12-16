#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""tools.py · 工具注册表 + 19 个工具实现 + 故障注入开关

工具清单见 docs/01 §3（T1–T11）；2026-09 扩充 6 个：
  · 公开数据（无身份依赖）：query_school_profile / query_colleges /
    query_admissions / query_campus_places
  · 个人业务数据（需身份）：query_library_loan / query_campus_card
另有一个 T12 `query_awards`（见 TOOL_SPECS 内注释）。

故障语义见 docs/01 §9；定性为**变异测试**：注入后看测试套件能否检出，
不是"造假 bug"。
"""
from __future__ import annotations

import copy
import hashlib
import json
import re
import sqlite3
import threading
import time
from contextlib import contextmanager
from contextvars import ContextVar
from datetime import date, datetime, time as datetime_time, timedelta
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path
from typing import Any, Callable, Iterator, Literal
from urllib.parse import urlparse

from pydantic import BaseModel, Field, ValidationError

from .rag import RegulationIndex
from .time_utils import SHANGHAI_TIMEZONE


class ToolError(Exception):
    """工具层错误。智能体不得据此编造结论，也不得自动重试副作用工具。"""


def _explicit_no_highlight_fallback(query: str) -> bool:
    """Whether the user explicitly rejects a no-match highlight fallback."""
    return bool(re.search(
        r"(?:不要|别|请勿|不需要|无需|不必)(?:再)?\s*"
        r"(?:使用|用|拿|以)\s*(?:近期|往期|过去|历史|校园)?\s*"
        r"(?:校园)?(?:亮点|高光|风采|回顾)"
        r".{0,10}(?:填充|填补|补充|替代|代替|顶替|回退)|"
        r"(?:不要|别|请勿|不需要|无需|不必)(?:再)?\s*"
        r"(?:看|展示|显示|列出|提供)\s*"
        r"(?:近期|往期|过去|历史|校园)?\s*"
        r"(?:校园)?(?:亮点|高光|风采|回顾)|"
        r"(?:不要|别|请勿|不需要|无需|不必)(?:再)?\s*"
        r"(?:回退|补充|填充|填补|替代|代替|顶替)\s*"
        r"(?:为|到|用|以)?\s*(?:近期|往期|过去|历史|校园)?\s*"
        r"(?:校园)?(?:亮点|高光|风采|回顾)",
        query))


def _lcs(a: str, b: str) -> str:
    """最长公共**子串**（不是子序列）。

    用途：把「计算机专业要多少分」里的「计算机」认出来，对应库里的
    「计算机科学与技术」。完整包含匹配做不到这件事 —— 而"用户只说专业大类、
    不报完整专业名"恰恰是最常见的问法。
    """
    if not a or not b:
        return ""
    prev = [0] * (len(b) + 1)
    best_len, best_end = 0, 0
    for i in range(1, len(a) + 1):
        cur = [0] * (len(b) + 1)
        for j in range(1, len(b) + 1):
            if a[i - 1] == b[j - 1]:
                cur[j] = prev[j - 1] + 1
                if cur[j] > best_len:
                    best_len, best_end = cur[j], i
        prev = cur
    return a[best_end - best_len:best_end]


_ACTIVITY_STAGE_RE = re.compile(r"第[零一二三四五六七八九十百0-9]+期")
_ACTIVITY_DETAIL_SUFFIX_RE = re.compile(
    r"(?:的)?(?:比赛|活动)?(?:详细信息|具体内容|详情|介绍|通知|"
    r"报名链接|报名方式|报名要求|报名截止(?:时间|日期)?|报名时间|报名日期|"
    r"报名期间|截止日期|如何报名|怎么报名|比赛时间|活动时间|举办时间|"
    r"活动日期|时间|日期|地点|安排|距离|要求|对象|奖项|规则|形式|内容|"
    r"状态|级别)$"
)
_ACTIVITY_TITLE_CONTEXT_RE = re.compile(
    r"(?:校园活动|校内活动|讲座|讲坛|论坛|报告厅|报告|演出|展览|竞赛|比赛|"
    r"赛事|志愿|招新|社团|报名|举办|举行|活动|时间|日期|地点|校区|场次|"
    r"主讲|参加|参与|详情|通知|什么时候|在哪里)"
)
_STUDENT_GROUP_DIRECTORY_RE = re.compile(
    r"(?:有哪些|有什么|列出|名单|名录|一览).{0,12}(?:学生)?社团|"
    r"(?:学生)?社团.{0,12}(?:有哪些|有什么|名单|名录|一览)"
)


def _normalize_activity_title(value: Any) -> str:
    value = _ACTIVITY_STAGE_RE.sub("", str(value))
    return re.sub(r"[\W_]+", "", value)


@lru_cache(maxsize=8)
def _normalized_activity_title_index(
        titles: tuple[str, ...]) -> dict[str, str]:
    """Reuse normalized catalog titles across queries against the same snapshot."""
    return {title: _normalize_activity_title(title) for title in titles}


def _normalize_activity_query(value: Any) -> str:
    return _ACTIVITY_DETAIL_SUFFIX_RE.sub("", _normalize_activity_title(value)).rstrip("的")


def _activity_title_query_anchor(query: str) -> str:
    """Remove date and generic request wording before fuzzy title matching.

    A broad request such as “2026年10月30日至11月6日有哪些校园活动” must
    stay a date-filtered catalog query. Scoring its generic words against every
    title can otherwise select an unrelated title containing “校园活动” and
    silently turn the result into a title-only lookup.
    """
    value = re.sub(r"20\d{2}-\d{1,2}-\d{1,2}", " ", str(query))
    value = re.sub(
        r"(?:(?:19|20)\d{2}\s*年)?\s*\d{1,2}\s*月\s*"
        r"(?:\d{1,2}\s*(?:日|号)?)?", " ", value)
    value = re.sub(r"\d+", " ", value)
    anchor = _normalize_activity_query(value)
    generic_terms = (
        "我想知道", "我想查询", "我想查一下", "我想找一下", "我想问",
        "帮我查询", "帮我查一下", "帮我找一下", "帮我看看", "请帮我",
        "请问", "想查一下", "想查", "想找", "查询一下", "查一下", "查查",
        "查询", "搜索", "找一下", "看一下", "看看",
        "有哪些", "有什么", "哪一些", "最近", "近期", "接下来", "未来",
        "校园活动", "校内活动", "校园", "校内", "活动", "学术讲座",
        "讲座", "讲坛", "论坛", "报告厅", "报告", "演出", "展览",
        "竞赛", "比赛", "大赛", "赛事", "志愿服务", "志愿", "招新",
        "社团", "报名", "举办", "举行", "活动时间", "比赛时间",
        "举办时间", "时间", "日期", "地点", "校区", "场次", "主讲",
        "参加", "参与", "详情", "通知", "什么时候", "在哪里", "怎么报名",
        "报名方式", "报名截止", "有空", "空闲", "这周", "下周", "本周",
        "今天", "明天", "后天", "本月", "下月", "上月", "今年", "明年",
        "去年", "云南大学", "东陆校区", "呈贡校区", "图书馆", "体育馆",
        "学生活动中心", "报告厅",
    )
    for term in sorted(generic_terms, key=len, reverse=True):
        anchor = anchor.replace(term, "")
    return re.sub(r"[年月日号至到的]+", "", anchor)


def _match_activity_titles(query: str, titles: list[str]) -> list[str]:
    """Match exact or partial activity names while preferring distinctive shared terms."""
    # 守卫 1: 社团目录查询不误判为活动标题
    if (_STUDENT_GROUP_DIRECTORY_RE.search(query or "")
            and not re.search(r"社团(?:招新|活动|比赛|演出|讲座)", query or "")):
        return []
    # 守卫 2: 学院/专业/校区/办公地点/招生/场所/建校历史等实体查询，严禁被历史活动标题截胡
    # 例如「数学与统计学院在哪个校区，有什么办学专业？」绝不能被活动库里的「数统学院动员会」冒名顶替
    is_explicit_event_query = bool(re.search(r"(?:校园活动|校内活动|线上活动|线下活动|讲座|论坛|比赛|竞赛|赛事|展演|晚会|沙龙|读书会|学术周|招新|志愿|二课|打卡|活动|项目|到梦空间)", query or ""))
    is_school_entity_query = bool(re.search(r"(?:学院|院系|专业|本科专业|办学专业|在哪个校区|是哪个校区|属于哪个校区|校区分布|办公地点|在哪个楼|在哪里办公|办公室在哪|办学地点|录取分数|投档线|最低分|建校|创办|校训|羽毛球馆|体育场馆|快递驿站|开放时间|几点关门|怎么预约)", query or ""))
    if is_school_entity_query and not is_explicit_event_query:
        return []
    # 守卫 3: 泛问组织或院系活动列表（如「数学与统计学院有什么活动」、「软件学院近期有什么活动」）
    # 属于按主办方推荐/筛选活动，绝非精准指定单项活动标题查找（lookup）
    if re.search(r"(?:有什么|有哪些|推荐|近期|最近|本周|下周|周末|最新|举办过哪些|举办了哪些)活动", query or ""):
        return []
    normalized_query = _normalize_activity_query(query)
    if len(normalized_query) < 5:
        return []
    normalized_titles = _normalized_activity_title_index(tuple(titles))
    fully_mentioned = [title for title, normalized in normalized_titles.items()
                       if normalized and normalized in normalized_query]
    if fully_mentioned:
        # If a short title is also contained in a longer title, asking with the
        # complete longer title should not select the shorter event by accident.
        # Keep other fully mentioned titles, even when a different title is longer.
        def occurrences(needle: str) -> list[int]:
            positions: list[int] = []
            offset = 0
            while True:
                position = normalized_query.find(needle, offset)
                if position < 0:
                    return positions
                positions.append(position)
                offset = position + 1

        def appears_only_inside_longer_title(title: str) -> bool:
            needle = normalized_titles[title]
            needle_positions = occurrences(needle)
            containers: list[tuple[int, int]] = []
            for other in fully_mentioned:
                outer = normalized_titles[other]
                if len(outer) <= len(needle) or needle not in outer:
                    continue
                containers.extend(
                    (position, position + len(outer))
                    for position in occurrences(outer)
                )
            return bool(containers) and all(
                any(start <= position and position + len(needle) <= end
                    for start, end in containers)
                for position in needle_positions
            )

        return [title for title in fully_mentioned
                if not appears_only_inside_longer_title(title)]
    partial = [title for title, normalized in normalized_titles.items()
               if normalized and normalized_query in normalized]
    if partial:
        return partial

    # Fuzzy title matching must be anchored by an event/detail cue. Otherwise a
    # schoolwork question containing a topic word (for example, "街头摄影") can
    # be misrouted as an activity lookup. Strip digits for fuzzy scoring so a
    # date in the question cannot spuriously match a title containing the same
    # month/day (for example, a June event).
    if not _ACTIVITY_TITLE_CONTEXT_RE.search(query):
        return []
    query_for_score = _activity_title_query_anchor(query)
    if len(query_for_score) < 4:
        return []

    def score(normalized_title: str) -> tuple[int, int, int]:
        title_for_score = re.sub(r"\d+", "", normalized_title)
        query_bigrams = {query_for_score[index:index + 2]
                         for index in range(len(query_for_score) - 1)}
        overlap = sum(1 for bigram in query_bigrams if bigram in title_for_score)
        common_run = len(_lcs(title_for_score, query_for_score))
        shared_chars = len(set(title_for_score) & set(query_for_score))
        return overlap, common_run, shared_chars

    scored = [(score(normalized), title)
              for title, normalized in normalized_titles.items() if normalized]
    if not scored:
        return []
    best = max(value for value, _title in scored)
    if best[0] < 3 and best[1] < 5:
        return []
    return [title for value, title in scored if value == best]


def _remove_normalized_activity_phrase(text: str, phrase: str) -> str:
    """从问句中移除命中的活动标题片段，避免标题里的“今日/报名中”变筛选条件。"""
    if not phrase:
        return text
    normalized_chars: list[str] = []
    positions: list[int] = []
    index = 0
    while index < len(text):
        stage = _ACTIVITY_STAGE_RE.match(text, index)
        if stage:
            index = stage.end()
            continue
        char = text[index]
        if char.isalnum():
            normalized_chars.append(char)
            positions.append(index)
        index += 1
    normalized_text = "".join(normalized_chars)
    match_at = normalized_text.find(phrase)
    if match_at < 0:
        return text
    start = positions[match_at]
    end = positions[match_at + len(phrase) - 1] + 1
    return text[:start] + " " + text[end:]


def _activity_filter_query(query: str, records: list[dict[str, Any]], mode: str) -> str:
    """精确查详情时，让活动标题不参与日期、时段、类别等条件抽取。"""
    if mode != "lookup":
        return query
    name_query = _normalize_activity_query(query)
    if len(name_query) < 5:
        return query
    activity_titles = [str(row.get("title") or "") for row in records
                       if row.get("kind") == "activity"]
    # Match with the same overlap rule as the lookup itself. This removes all
    # explicitly named events while leaving a short title alone when it only
    # occurs as part of a longer event title.
    matched_titles = _match_activity_titles(query, activity_titles)
    exact_titles = [title for title in matched_titles
                    if (normalized := _normalize_activity_title(title))
                    and normalized in name_query]
    if exact_titles:
        cleaned_query = query
        for title in sorted(exact_titles,
                            key=lambda item: len(_normalize_activity_title(item)),
                            reverse=True):
            phrase = _normalize_activity_title(title)
            while True:
                updated_query = _remove_normalized_activity_phrase(cleaned_query, phrase)
                if updated_query == cleaned_query:
                    break
                cleaned_query = updated_query
        return cleaned_query

    # Preserve the existing prefix-title behavior for a query that consists
    # only of a partial title and a detail cue.
    if any(name_query in _normalize_activity_title(title)
           for title in activity_titles if title):
        return _remove_normalized_activity_phrase(query, name_query)
    return query


# ── 「问句里点名的限定项，库里到底有没有」──────────────────────
# 用途见 _t_query_admissions 里的「诚实性闸门」：用户**点名**了某个省份/
# 专业，而库里没有它时，绝不能把那个限定条件**静默丢掉**再返回全部记录 ——
# 那会让回答看起来更"充实"，却答的不是用户问的东西（与项目铁律
# 「禁止推测性补写」同源：宁可说"未收录"）。
#
# 为什么不维护一份省份/专业词表来判：词表必然过期，而且库内数据一变
# 就得同步改词表，两处口径迟早漂移。这里改判**"这段字看起来像不像一个
# 专有名称"** —— 纯字形判据，零词表、零维护。
_NAMED_PROVINCE = re.compile(r"([\u4e00-\u9fa5]{2,6})(?:省|市|自治区)")
_NAMED_MAJOR = re.compile(r"([\u4e00-\u9fa5]{2,8})(?:专业|学院)")
#: 这些是**指代/泛称**，不是专有名称 —— 命中就放过，不去报"未收录"。
_NAME_STOP = frozenset({
    "学校", "本校", "贵校", "该校", "所在", "这个", "那个", "所有", "全部",
    "一个", "几个", "其他", "别的", "该校", "本校的",
})
#: 含这些字的，基本可断定是**问句成分**而非名称：
#:   "贵校的"（的）、"哪些/哪个"（哪）、"几个"（几）、"多少"（多）、
#:   "什么"（么）、"是我"（是/我/你）、"报考/选专业"（报/选/想/要）、
#:   "校园超市"（校/园/超/场/街）这类"看起来带省市字但根本不是地名"的词。
#: 判据宁可宽（少报几次"未收录"），也不要窄 —— 见 `_looks_like_own_name` 注释。
_NAME_QUESTION_CHARS = "的是我你哪几多么报选想要能可校园超场街"


def _looks_like_own_name(s: str) -> bool:
    """粗筛：这段字**像不像**一个具体的专有名称。

    只做字形判断，不查任何词表。假阳性（把"某某"当成名称而报未收录）
    的代价远小于假阴性（用户点名的条件被静默丢弃、返回一堆无关记录）。
    """
    if not (2 <= len(s) <= 8):
        return False
    if any(ch in s for ch in _NAME_QUESTION_CHARS):
        return False
    return s not in _NAME_STOP


# ──────────────────────────────────────────────────────────── 入参 schema

class P(BaseModel):
    """统一入参基类：Pydantic v2 校验（docs/01 §10）。"""

    model_config = {"extra": "forbid"}


class PStudent(P):
    student_id: str = Field(min_length=4, max_length=20)


class PStudentTerm(PStudent):
    term: str | None = None


class PStudentDate(PStudent):
    date: str | None = Field(default=None, description="YYYY-MM-DD")


class PStudentYear(PStudent):
    academic_year: str | None = None


class PSearch(P):
    query: str = Field(min_length=1, max_length=200)
    domain: str | None = None
    include_superseded: bool = False
    top_k: int | None = None
    doc_type: str | None = None


class PRevision(P):
    doc_id: str | None = None
    title: str | None = None


class PSubmit(P):
    student_id: str = Field(min_length=4, max_length=20)
    type: str = Field(min_length=1, max_length=40)
    materials: list[str] = Field(default_factory=list)


# ── 校情与招生（公开数据，**不需要身份**）──────────────────────
# 这几个工具刻意不接受 student_id：它们回答的是"学校是什么样"，
# 与"你是谁"无关。智能体面向所有人、不绑定身份，这条边界在这里也成立。

class PCollege(P):
    keyword: str | None = Field(default=None, max_length=40,
                                description="学院名或专业名关键词，如「信息学院」「计算机」")


class PAdmission(P):
    year: int | None = Field(default=None, ge=2000, le=2100)
    province: str | None = Field(default=None, max_length=20)
    major: str | None = Field(default=None, max_length=40)
    college: str | None = Field(default=None, max_length=40)
    keyword: str | None = Field(
        default=None, max_length=200,
        description="自由问句。未显式给出 province/major 时，从问句里识别省份与专业"
                    "（识别词表来自表内数据本身，不在代码里硬编码）")


class PPlace(P):
    keyword: str | None = Field(default=None, max_length=40,
                                description="场所名或类别关键词，如「图书馆」「景点」")
    category: str | None = Field(default=None, max_length=20)
    campus: str | None = Field(default=None, max_length=20)


class PServiceInfo(P):
    keyword: str | None = Field(default=None, max_length=300,
                                description="组织名称、公众号名称、简称或问句")
    category: str | None = Field(default=None, max_length=50)
    campus: str | None = Field(default=None, max_length=50)


class PProfile(P):
    """学校概况：无入参。留空类是为了 schema 统一（不接受任何字段）。"""


class PActivityQuery(P):
    """校园活动查询：只读本地维护的公开活动目录。"""

    query: str = Field(
        default="", max_length=200,
        description="活动或校园亮点的自然语言条件；亮点的明确日期按发布时间筛选，"
                    "不提供日期时只查询近90日。")
    mode: Literal["recommend", "lookup", "highlights", "guide"] = "recommend"


class PCampusMarket(P):
    query: str | None = Field(default=None, max_length=120, description="二手、求购、转让或生活动态关键词")
    mode: Literal["recent", "hot", "search"] = Field(
        default="recent", description="recent 最新动态 | hot 热门讨论 | search 关键词搜索")
    limit: int = Field(default=8, ge=1, le=20, description="返回条数上限")


# ── 云南大学真实校区与标志性建筑知识库 ───────────────────────
YNU_CAMPUS_PLACES: list[dict[str, Any]] = [
    # ── 东陆校区（历史文化校区 / 翠湖校区）
    {
        "place_id": "YNU-DL-01",
        "name": "会泽院",
        "category": "历史建筑/文保单位",
        "campus": "东陆校区",
        "location": "东陆校区中轴线核心区（昆明市五华区翠湖北路2号），门前为九五石阶",
        "open_hours": "全天外观开放（办公区域工作日 8:30—17:30）",
        "reservation": "无需预约（入校遵守校门出入管理）",
        "intro": "云南大学标志性历史建筑，全国重点文物保护单位。建于1923—1924年，由留法建筑师张邦翰设计，两层砖木结构法式古典风格大楼，门前拥有著名的95级石阶（九五石阶），象征学术殿堂与名校风范，现为重要校级办公与历史人文象征。",
    },
    {
        "place_id": "YNU-DL-02",
        "name": "至公堂",
        "category": "历史建筑/文博古迹",
        "campus": "东陆校区",
        "location": "东陆校区会泽院后侧（北侧中轴线）",
        "open_hours": "8:30—17:30",
        "reservation": "校内人员及预约参观人员开放",
        "intro": "原为明清云南贡院乡试主考殿堂（重檐歇山式古典古建筑，始建于明代），见证数百年滇中科举与文教历史。1946年7月15日李公朴殉难追悼会在此举行，闻一多先生在此发表了著名的《最后一次讲演》，是极具历史分量的革命文化圣地。",
    },
    {
        "place_id": "YNU-DL-03",
        "name": "映秋院",
        "category": "历史建筑/名家设计",
        "campus": "东陆校区",
        "location": "东陆校区会泽院东侧",
        "open_hours": "白天开放",
        "reservation": "无需预约",
        "intro": "1938年由熊庆来校长邀请著名建筑学家梁思成、林徽因夫妇亲手设计，由龙云夫人顾映秋捐资修建。中西合璧的红砖歇山顶四合院风格，原为云大首座女生宿舍，现为云大著名历史人文建筑景观。",
    },
    {
        "place_id": "YNU-DL-04",
        "name": "文渊楼",
        "category": "教学楼",
        "campus": "东陆校区",
        "location": "东陆校区中轴线教学区",
        "open_hours": "7:30—22:00",
        "reservation": "无需预约",
        "intro": "东陆校区标志性文科综合教学与学术研讨大楼，承载数代云大学子求学与学术记忆。",
    },
    {
        "place_id": "YNU-DL-05",
        "name": "科学馆（物理馆）",
        "category": "科研实验/历史建筑",
        "campus": "东陆校区",
        "location": "东陆校区西侧林荫道旁",
        "open_hours": "8:00—21:30",
        "reservation": "科研教学需刷卡",
        "intro": "熊庆来主政时期兴建的历史大楼，物理学大师彭桓武等曾在此执教与科研，是云大理科学脉历史见证地。",
    },
    {
        "place_id": "YNU-DL-06",
        "name": "东陆钟楼",
        "category": "地标建筑",
        "campus": "东陆校区",
        "location": "东陆校区核心人文景观区",
        "open_hours": "全天景观",
        "reservation": "无需预约",
        "intro": "红砖典雅建筑，历史悠久的报时钟楼，东陆校园标志性地标之一。",
    },
    {
        "place_id": "YNU-DL-07",
        "name": "熊庆来·李广田故居",
        "category": "名人故居/文保单位",
        "campus": "东陆校区",
        "location": "东陆校区东侧幽静林区",
        "open_hours": "周二至周日 9:00—17:00",
        "reservation": "参观登记",
        "intro": "老校长熊庆来、李广田在云大执教治校期间的故居遗址，陈列展现大师治校风骨与云大名师文人渊源。",
    },
    {
        "place_id": "YNU-DL-08",
        "name": "银杏大道",
        "category": "景观景点",
        "campus": "东陆校区",
        "location": "东陆校区主干道（贯穿中轴）",
        "open_hours": "全天开放",
        "reservation": "秋季赏景需遵守校园入校管理规定",
        "intro": "云大最著名的自然人文生态景观。每年深秋初冬（11月中旬至12月）满树金黄，落叶宛若金色地毯，是昆明及全国闻名的赏秋胜地。",
    },
    {
        "place_id": "YNU-DL-09",
        "name": "东陆校区体育运动场地（羽毛球场地）",
        "category": "体育场馆",
        "campus": "东陆校区",
        "location": "东陆校区体育运动活动区（昆明市五华区翠湖北路2号校区内）",
        "open_hours": "8:00—21:30",
        "reservation": "面向校内师生开放，凭校园一卡通登记或在线预约",
        "intro": "东陆校区体育运动活动区域，设有室外/半室内羽毛球及综合运动场地，为翠湖校区师生提供日常课外锻炼与活动保障。",
    },
    # ── 呈贡校区（主校区）
    {
        "place_id": "YNU-CG-01",
        "name": "明远楼",
        "category": "行政办公/核心主楼",
        "campus": "呈贡校区",
        "location": "呈贡校区中轴线核心区，明远广场正北侧",
        "open_hours": "工作日 8:30—17:30（行政办公）",
        "reservation": "师生办事无需预约",
        "intro": "呈贡校区核心标志性主楼，学校党政综合行政办公大楼。校党委、校长办公室、教务处、研究生院、学生工作部、财务处、人事处等主要党政机关均在此办公。楼前为宽阔的明远广场与旗杆台。",
    },
    {
        "place_id": "YNU-CG-02",
        "name": "呈贡主图书馆",
        "category": "图书馆",
        "campus": "呈贡校区",
        "location": "呈贡校区中心景观区，邻近泽湖",
        "open_hours": "周一至周日 7:30—22:30",
        "reservation": "本校师生刷卡/人脸入馆",
        "intro": "呈贡校区现代化大型地标建筑，外观宏大气派，馆藏纸质图书数百余万册及海量电子数据库，设有多功能阅览室、自主研讨间、学术会议厅及静音自习区。",
    },
    {
        "place_id": "YNU-CG-03",
        "name": "文汇楼",
        "category": "教学楼",
        "campus": "呈贡校区",
        "location": "呈贡校区公共教学核心区",
        "open_hours": "7:30—22:00",
        "reservation": "日常教学无需预约",
        "intro": "云南大学呈贡校区核心大型公共与文科综合教学楼，承担全校公共课、通识选修课以及文学院等相关文科系所的日常教学、学术讲座与学术交流。",
    },
    {
        "place_id": "YNU-CG-04",
        "name": "力行楼",
        "category": "教学楼",
        "campus": "呈贡校区",
        "location": "呈贡校区公共教学核心区",
        "open_hours": "7:30—22:00",
        "reservation": "日常教学无需预约",
        "intro": "名称取自云大校训“自尊致知、正义力行”之意，为呈贡校区标志性大型现代化公共教学楼，与文汇楼并肩相呼，承担全校大类基础课、阶梯大班授课及跨学科教学。",
    },
    {
        "place_id": "YNU-CG-05",
        "name": "格物楼",
        "category": "实验楼",
        "campus": "呈贡校区",
        "location": "呈贡校区理工实验群楼区",
        "open_hours": "8:00—21:30",
        "reservation": "实验教学需刷卡/登记",
        "intro": "理工类大型综合实验教学基地与学院办公群楼（分1至4栋），数学与统计学院（格物楼3栋）、信息学院、物理实验教学中心及计算机软件实验中心所在地。",
    },
    {
        "place_id": "YNU-CG-06",
        "name": "综合体育馆（室内羽毛球馆/乒乓球馆/篮球馆）",
        "category": "体育场馆",
        "campus": "呈贡校区",
        "location": "呈贡校区东部文体运动区（呈东体育场西侧，邻近东二门与楠苑生活园区，羽毛球馆位于综合馆二楼）",
        "open_hours": "8:00—22:00",
        "reservation": "智慧校园/云大微服务场馆预约系统在线预约，凭校园卡核销入场；开场15分钟未核销自动释放",
        "intro": "呈贡校区现代化室内综合多功能体育馆，二楼为标准室内木地板及专业防滑塑胶地胶羽毛球场，配设专业防眩照明与通风换气系统；一楼配设乒乓球馆、室内篮球场、排球场及健身房。学生凭一卡通享半价特惠（约10—15元/小时）；入馆必须穿着室内专用平底软底球鞋。",
    },
    {
        "place_id": "YNU-CG-07",
        "name": "呈东/呈西体育场",
        "category": "体育场馆",
        "campus": "呈贡校区",
        "location": "呈贡校区东区/西区运动场地",
        "open_hours": "6:00—22:00",
        "reservation": "常规田径与跑步无需预约",
        "intro": "标准400米塑胶跑道、天然草坪足球场与大型观众看台，周边配建室外灯光篮球场和网球场。",
    },
    {
        "place_id": "YNU-CG-08",
        "name": "泽湖",
        "category": "景观景点",
        "campus": "呈贡校区",
        "location": "呈贡校区中心景观核心区",
        "open_hours": "全天开放",
        "reservation": "无需预约",
        "intro": "呈贡校区标志性中心人工景观湖，湖畔绿草茵茵，有黑天鹅栖息游弋。四周修筑有环湖生态木栈道和亲水看台，是云大师生课后散步、读书休闲的胜地。",
    },
    {
        "place_id": "YNU-CG-09",
        "name": "楠苑生活园区（楠苑食堂）",
        "category": "生活服务/食堂",
        "campus": "呈贡校区",
        "location": "呈贡校区东部生活区",
        "open_hours": "食堂早餐 7:00—9:00，午餐 11:00—13:30，晚餐 17:00—19:30",
        "reservation": "无需预约，刷校园卡或扫码消费",
        "intro": "呈贡校区核心学生生活园区之一，涵盖楠苑学生公寓栋群、楠苑大型食堂（一二楼汇集大众餐饮与特色地方风味档口）、生活超市、快递驿站与便民服务点。",
    },
    {
        "place_id": "YNU-CG-10",
        "name": "梓苑生活园区（梓苑食堂）",
        "category": "生活服务/食堂",
        "campus": "呈贡校区",
        "location": "呈贡校区西部生活区",
        "open_hours": "食堂常规开餐时段 7:00—20:00",
        "reservation": "无需预约，刷校园卡或扫码消费",
        "intro": "呈贡校区主要学生生活园区之一，含梓苑学生公寓群、梓苑大型学生食堂、学生活动室与便利商铺。",
    },
    {
        "place_id": "YNU-CG-11",
        "name": "桦苑生活园区（桦苑食堂）",
        "category": "生活服务/食堂",
        "campus": "呈贡校区",
        "location": "呈贡校区北部生活区",
        "open_hours": "食堂常规开餐时段 7:00—20:00",
        "reservation": "无需预约，刷校园卡或扫码消费",
        "intro": "涵盖桦苑研究生/留学生公寓栋群、桦苑食堂及学人交流生活配套设施。",
    },
    {
        "place_id": "YNU-CG-12",
        "name": "呈贡校区网球场",
        "category": "体育场馆",
        "campus": "呈贡校区",
        "location": "呈贡校区东部文体运动区（呈东体育场南侧室外灯光网球场区）",
        "open_hours": "8:00—22:00",
        "reservation": "智慧校园/云大微服务体育场馆系统预约",
        "intro": "标准室外硬地灯光网球场地，面向全校师生教学、训练与课外锻炼开放，凭校园卡签到入场。",
    },
    {
        "place_id": "YNU-CG-13",
        "name": "呈贡校区游泳馆",
        "category": "体育场馆",
        "campus": "呈贡校区",
        "location": "呈贡校区东部文体运动区室内游泳馆",
        "open_hours": "周一至周日 12:00—21:30（按季节及水质循环消杀时段运行）",
        "reservation": "凭校园一卡通购票或线上预约入场",
        "intro": "室内标准恒温游泳池，配备专业水循环消杀过滤系统与救生员值守，入池须佩戴泳帽并穿专业泳装。",
    },
]


_ACTIVITY_STATUS_ALIASES: dict[str, tuple[str, ...]] = {
    "planned": ("planned", "planning", "规划中", "计划中", "待开放报名"),
    "registration_open": ("registration_open", "报名中", "正在报名", "可报名"),
    "waiting": ("waiting", "等待中", "待开始", "报名截止待开始", "报名结束待活动开始"),
    "ongoing": ("ongoing", "进行中", "活动中", "正在进行"),
    "ended": ("ended", "已结束", "活动结束", "已举办"),
}
_ACTIVITY_STATUS_LABELS = {
    "planned": "规划中（报名状态未确认）",
    "registration_open": "报名中",
    "waiting": "报名已截止，活动待开始",
    "ongoing": "活动进行中",
    "ended": "活动已结束",
    "unknown": "原文未提及",
}
_SECOND_CLASSROOM_MODULES = (
    "思想成长", "实践实习", "志愿公益", "创新创业", "文体活动", "工作履历", "技能特长",
)


def _normalize_activity_status(value: Any) -> str:
    text = str(value or "").strip().lower()
    if not text or text in {"unknown", "未知", "原文未提及"}:
        return "unknown"
    for status, aliases in _ACTIVITY_STATUS_ALIASES.items():
        if any(alias.lower() in text for alias in aliases):
            return status
    return "unknown"


def _activity_lifecycle_status(raw_status: Any, registration_status: str,
                               start: date | None, end: date | None,
                               today: date, row: dict[str, Any] | None = None,
                               now: datetime | None = None) -> str:
    """Keep activity lifecycle separate from whether signup is open."""
    explicit = _normalize_activity_status(raw_status)
    if explicit == "ended" or (end and end < today) or (
            start and end and start == end and start < today):
        return "ended"
    if start and end and start == end == today and row and now:
        start_clock = _activity_start_time_on(row, today)
        if start_clock:
            start_at = datetime.combine(today, start_clock,
                                        tzinfo=SHANGHAI_TIMEZONE)
            if now < start_at:
                if explicit == "waiting" or registration_status == "closed":
                    return "waiting"
                return "planned"
            end_clock = _activity_end_time_on(row, today)
            if end_clock:
                end_at = datetime.combine(today, end_clock,
                                          tzinfo=SHANGHAI_TIMEZONE)
                if end_at <= start_at:
                    end_at += timedelta(days=1)
                return "ended" if now >= end_at else "ongoing"
            # The listed start time has passed, but the source gives no end time.
            return "unknown"
        # A date without a time cannot establish whether today's event has
        # already started. Keep a direct ongoing observation, otherwise mark
        # the lifecycle unknown rather than preserving a stale snapshot.
        return "ongoing" if explicit == "ongoing" else "unknown"
    if start and end:
        if today < start:
            if explicit == "waiting" or registration_status == "closed":
                return "waiting"
            if explicit == "ongoing":
                return "planned"
        elif start <= today <= end:
            # Calendar dates outrank a stale planned/waiting snapshot. A
            # multi-day event that spans today is currently in progress.
            return "ongoing"
    elif start and start <= today and explicit in {"planned", "waiting"}:
        # With no end date, a passed start date cannot distinguish an ongoing
        # long event from an incomplete or cancelled listing.
        return "unknown"
    elif start and start > today:
        if explicit == "waiting" or registration_status == "closed":
            return "waiting"
        if explicit == "ongoing":
            return "planned"
    if explicit != "unknown":
        return explicit
    if registration_status == "closed" and start and start > today:
        return "waiting"
    if registration_status == "open":
        return "registration_open"
    return "unknown"


_ACTIVITY_DATE_TOKEN_RE = re.compile(
    r"(?<!\d)(?:(?P<year>20\d{2})\s*(?:年|[-/.])\s*)?"
    r"(?P<month>1[0-2]|0?[1-9])\s*(?:月|[-/.])\s*"
    r"(?P<day>3[01]|[12]\d|0?[1-9])\s*日?"
)
_ACTIVITY_START_CLOCK_RE = re.compile(
    r"(?<!\d)(?P<hour>[01]?\d|2[0-3])\s*"
    r"(?:(?:[:：]\s*(?P<minute>[0-5]\d))|"
    r"(?:时|点)\s*(?P<minute_cn>半|[0-5]?\d)?\s*分?)"
)


def _activity_start_time_on(row: dict[str, Any],
                            event_day: date) -> datetime_time | None:
    """Read an unambiguous event clock, ignoring signup/deadline clocks."""
    time_values = [row.get("time_text"), *(row.get("time_slots") or [])]
    raw_text = "；".join(str(value).strip() for value in time_values
                        if value and str(value).strip())
    if not raw_text:
        return None
    for segment in re.split(r"[；;\n。]+", raw_text):
        segment = segment.strip()
        if not segment or re.search(r"报名|注册|报到|提交|截止", segment):
            continue
        segment_dates: list[date] = []
        for match in _ACTIVITY_DATE_TOKEN_RE.finditer(segment):
            year = int(match.group("year") or event_day.year)
            try:
                segment_dates.append(date(
                    year, int(match.group("month")), int(match.group("day"))))
            except ValueError:
                continue
        if segment_dates and event_day not in segment_dates:
            continue
        match = _ACTIVITY_START_CLOCK_RE.search(segment)
        if not match:
            continue
        hour = int(match.group("hour"))
        minute_cn = match.group("minute_cn")
        minute = int(match.group("minute") or
                     ("30" if minute_cn == "半" else minute_cn or "0"))
        daypart_match = re.search(
            r"(凌晨|清晨|早上|上午|中午|下午|午后|傍晚|晚上|晚间|夜间)\s*$",
            segment[:match.start()])
        if daypart_match:
            daypart = daypart_match.group(1)
            if daypart in {"凌晨", "清晨", "早上", "上午"}:
                if hour > 12:
                    continue
                if hour == 12:
                    hour = 0
            elif daypart == "中午":
                if hour > 12:
                    continue
                if 6 <= hour <= 7:
                    continue
                if 1 <= hour <= 5:
                    hour += 12
            else:
                if hour > 12 or hour == 0:
                    continue
                if daypart in {"晚上", "晚间", "夜间"} and hour == 12:
                    continue
                if 1 <= hour < 12:
                    hour += 12
        elif not match.group("minute") and 1 <= hour <= 12:
            # An unmarked Chinese "3点" can mean morning or evening.
            continue
        try:
            return datetime_time(hour, minute)
        except ValueError:
            continue
    return None


def _activity_end_time_on(row: dict[str, Any],
                          event_day: date) -> datetime_time | None:
    """Read the last explicit end clock for this day, ignoring signup times."""
    time_values = [row.get("time_text"), *(row.get("time_slots") or [])]
    raw_text = "；".join(str(value).strip() for value in time_values
                        if value and str(value).strip())
    if not raw_text:
        return None
    daypart_re = re.compile(
        r"(凌晨|清晨|早上|上午|中午|下午|午后|傍晚|晚上|晚间|夜间)\s*$")
    separator_re = re.compile(r"\s*(?:[-—–－~～至到])\s*")
    end_times: list[datetime_time] = []
    for segment in re.split(r"[；;\n。]+", raw_text):
        segment = segment.strip()
        if not segment or re.search(r"报名|注册|报到|提交|截止", segment):
            continue
        segment_dates: list[date] = []
        for match in _ACTIVITY_DATE_TOKEN_RE.finditer(segment):
            year = int(match.group("year") or event_day.year)
            try:
                segment_dates.append(date(
                    year, int(match.group("month")), int(match.group("day"))))
            except ValueError:
                continue
        if segment_dates and event_day not in segment_dates:
            continue
        clock_matches = list(_ACTIVITY_START_CLOCK_RE.finditer(segment))
        for start_match, end_match in zip(clock_matches, clock_matches[1:]):
            between = segment[start_match.end():end_match.start()]
            if not separator_re.fullmatch(between):
                continue
            daypart_match = daypart_re.search(segment[:start_match.start()])
            daypart = daypart_match.group(1) if daypart_match else ""
            start_hour = int(start_match.group("hour"))
            end_hour = int(end_match.group("hour"))
            start_text = (f"{daypart} " if daypart and start_hour <= 12 else "")
            end_text = (f"{daypart} " if daypart and end_hour <= 12 else "")
            start_text += start_match.group(0)
            end_text += end_match.group(0)
            start_clock = _activity_start_time_on(
                {"time_text": start_text}, event_day)
            end_clock = _activity_start_time_on(
                {"time_text": end_text}, event_day)
            if not start_clock or not end_clock:
                continue
            if end_clock <= start_clock and end_clock.hour + 12 <= 23:
                afternoon_end = datetime_time(end_clock.hour + 12,
                                              end_clock.minute)
                if afternoon_end > start_clock:
                    end_clock = afternoon_end
            end_times.append(end_clock)
    return max(end_times) if end_times else None


_WECHAT_ACCOUNTS_CACHE: list[dict[str, Any]] | None = None
_WECHAT_ACCOUNTS_SIG: tuple[int, int] | None = None
_WECHAT_EXACT_TO_TERMS: dict[str, set[str]] = {}
_WECHAT_CORE_TO_TERMS: dict[str, set[str]] = {}
_WECHAT_ALL_DEPT_TERMS: tuple[str, ...] = ()
_GENERIC_SCHOOL_LABELS = frozenset({
    "云南大学", "云大", "YNU", "学校", "校内", "全校", "全校各单位", "校区", "本校",
})


def _strip_ynu_dept_prefix(text: str) -> str:
    clean = text.strip()
    for prefix in ("云南大学", "云大"):
        if clean.startswith(prefix) and len(clean) - len(prefix) >= 3:
            return clean[len(prefix):].strip()
    return clean


def _wechat_account_org_terms(acc: dict[str, Any]) -> list[str]:
    raw_org = str(acc.get("organization") or "").strip()
    terms: list[str] = [str(acc.get("name") or "").strip()]
    terms.extend(str(x).strip() for x in (acc.get("aliases") or []) if x)
    if raw_org:
        for part in re.split(r"\s*/\s*", raw_org):
            part = part.strip()
            if not part:
                continue
            terms.append(part)
            base = re.sub(r"[（(][^）)]*[）)]", "", part).strip()
            if base:
                terms.append(base)
            for inner in re.findall(r"[（(]([^）)]+)[）)]", part):
                for sub in re.split(r"[、,，/]+", inner):
                    sub = sub.strip()
                    if sub and not re.search(r"校区|门诊|医务室|指导", sub):
                        terms.append(sub)
    return list(dict.fromkeys(
        t for t in terms if t and t not in _GENERIC_SCHOOL_LABELS
    ))


def _rebuild_wechat_lookup(accs: list[dict[str, Any]]) -> None:
    global _WECHAT_EXACT_TO_TERMS, _WECHAT_CORE_TO_TERMS, _WECHAT_ALL_DEPT_TERMS
    exact_map: dict[str, set[str]] = {}
    core_map: dict[str, set[str]] = {}
    all_terms_set: set[str] = set()
    for acc in accs:
        org_terms = _wechat_account_org_terms(acc)
        if not org_terms:
            continue
        term_set = set(org_terms)
        all_terms_set.update(t for t in org_terms if len(t) >= 2)
        for term in org_terms:
            exact_map.setdefault(term, set()).update(term_set)
            core = _strip_ynu_dept_prefix(term)
            if len(core) >= 3 and core not in _GENERIC_SCHOOL_LABELS:
                core_map.setdefault(core, set()).update(term_set)
    _WECHAT_EXACT_TO_TERMS = exact_map
    _WECHAT_CORE_TO_TERMS = core_map
    _WECHAT_ALL_DEPT_TERMS = tuple(sorted(all_terms_set, key=len, reverse=True))


def _get_wechat_accounts_cache() -> list[dict[str, Any]]:
    global _WECHAT_ACCOUNTS_CACHE, _WECHAT_ACCOUNTS_SIG
    p = Path(__file__).resolve().parent.parent / "data" / "campus_wechat_accounts.json"
    if p.exists():
        try:
            st = p.stat()
            sig = (st.st_mtime_ns, st.st_size)
            if _WECHAT_ACCOUNTS_CACHE is None or _WECHAT_ACCOUNTS_SIG != sig:
                _WECHAT_ACCOUNTS_CACHE = json.loads(p.read_text(encoding="utf-8"))
                _WECHAT_ACCOUNTS_SIG = sig
                _rebuild_wechat_lookup(_WECHAT_ACCOUNTS_CACHE)
        except Exception:
            _WECHAT_ACCOUNTS_CACHE = []
            _WECHAT_ACCOUNTS_SIG = None
            _rebuild_wechat_lookup([])
    else:
        if _WECHAT_ACCOUNTS_CACHE is not None:
            _rebuild_wechat_lookup([])
        _WECHAT_ACCOUNTS_CACHE = []
        _WECHAT_ACCOUNTS_SIG = None
    return _WECHAT_ACCOUNTS_CACHE


def _activity_department_labels(row: dict[str, Any]) -> list[str]:
    values: list[str] = []
    for key in ("department", "college", "organizer_department", "organizer"):
        value = row.get(key)
        if isinstance(value, str):
            values.append(value)
        elif isinstance(value, list):
            values.extend(str(item) for item in value if item)
    level = str(row.get("level") or "")
    values.extend(re.findall(r"[（(]([^（）()]{2,30}(?:学院|书院|研究院))[）)]", level))
    src = str(row.get("source_name") or "")
    if "微信公众号" in src:
        clean_src = re.sub(r"微信公众号.*", "", src).strip()
        if clean_src and clean_src not in _GENERIC_SCHOOL_LABELS:
            values.append(clean_src)
    if "云就业平台" in src:
        values.append("云南大学招生就业处学生就业指导服务中心")
    elif "本科生院" in src or "教务处" in src:
        values.append("云南大学本科生院")
    elif "学科竞赛管理系统" in src:
        values.extend(["云南大学创新创业学院", "云南大学本科生院"])
    elif "地球科学学院" in src:
        values.append("云南大学地球科学学院")

    # O(1) 查表绑定公众号矩阵别名与简称
    _get_wechat_accounts_cache()
    if _WECHAT_EXACT_TO_TERMS or _WECHAT_CORE_TO_TERMS:
        expanded = set(values)
        for v in values:
            v_clean = v.strip()
            if not v_clean or v_clean in _GENERIC_SCHOOL_LABELS:
                continue
            hit = _WECHAT_EXACT_TO_TERMS.get(v_clean)
            if hit:
                expanded.update(hit)
            v_core = _strip_ynu_dept_prefix(v_clean)
            if len(v_core) >= 3:
                hit_core = _WECHAT_CORE_TO_TERMS.get(v_core)
                if hit_core:
                    expanded.update(hit_core)
        values = list(expanded)

    return list(dict.fromkeys(
        value.strip() for value in values
        if value.strip() and value.strip() not in _GENERIC_SCHOOL_LABELS
    ))


def _activity_query_dates(text: str, today: date) -> list[date]:
    """Read explicit ISO and Chinese month/day dates from one marked clause."""
    found: list[date] = []
    for match in re.finditer(r"20\d{2}-\d{2}-\d{2}", text):
        try:
            found.append(date.fromisoformat(match.group(0)))
        except ValueError:
            continue
    prior: date | None = None
    for match in re.finditer(
            r"(?:(20\d{2})年)?\s*(\d{1,2})月\s*(\d{1,2})(?:日|号)?", text):
        year_text, month_text, day_text = match.groups()
        month, day = int(month_text), int(day_text)
        if year_text:
            year = int(year_text)
        elif prior:
            year = prior.year + (1 if month < prior.month else 0)
        else:
            year = today.year
            if month - today.month >= 7:
                year -= 1
            elif today.month - month >= 7:
                year += 1
        try:
            prior = date(year, month, day)
            found.append(prior)
        except ValueError:
            continue
    return sorted(set(found))


def _has_credit_evidence(row: dict[str, Any]) -> bool:
    for key in ("credit_reward", "credit_value", "credit_note"):
        value = row.get(key)
        if value is True:
            return True
        if isinstance(value, (int, float)) and not isinstance(value, bool):
            if value > 0:
                return True
        text = str(value or "").strip().lower()
        if not text or text in {"false", "no", "none", "unknown", "原文未提及", "无", "不涉及"}:
            continue
        if re.search(r"(?:无|不|未).{0,4}(?:学分|积分)", text):
            continue
        number = re.search(r"(\d+(?:\.\d+)?)\s*(?:个)?(?:学分|积分)", text)
        if number and float(number.group(1)) > 0:
            return True
        if re.search(r"(?:计入|记入|获得|可得|奖励|认证|认定).{0,8}(?:学分|积分)|"
                     r"(?:学分|积分).{0,8}(?:计入|记入|获得|可得|奖励|认证|认定)", text):
            return True
    return False


def _activity_popularity(row: dict[str, Any]) -> float | None:
    value = row.get("popularity")
    if value is None:
        value = row.get("popularity_score", row.get("popularity_count"))
    if isinstance(value, bool) or value is None:
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _has_activity_date(row: dict[str, Any]) -> bool:
    """Whether the catalog contains any explicit event date for this activity."""
    return bool(row.get("start_date") or row.get("end_date")
                or row.get("occurrence_dates"))


#: 场所类别的**口语同义词 → 库内类别名**。
#: 放在工具层、而不是路由层：这不是"路由关键词表"（那种表会随语料漂移、
#: 且判错了会走错通路），只是把用户的说法翻成**库里的字段值**。
#: 库里的类别是有限的 6 个（教学楼/实验楼/图书馆/体育场馆/文化场馆/…），
#: 而用户会说「值得去的地方」「打卡点」——不翻译就只能返回全部 18 处。
_PLACE_SYNONYMS: dict[str, list[str]] = {
    "景点": ["文化景点"], "值得去": ["文化景点"], "好玩": ["文化景点"],
    "打卡": ["文化景点"], "游览": ["文化景点"], "观景": ["文化景点"],
    "参观": ["文化景点", "文化场馆"], "导览": ["文化景点", "文化场馆"],
    "体育": ["体育场馆"], "运动": ["体育场馆"], "锻炼": ["体育场馆"],
    "借书": ["图书馆"], "自习": ["图书馆"], "看书": ["图书馆"],
    "看病": ["医疗"], "就医": ["医疗"],
}


SCHEMAS: dict[str, type[P]] = {
    "query_student_profile": PStudent,
    "query_grades": PStudentTerm,
    "query_gpa": PStudentTerm,
    "query_assessment": PStudentTerm,
    "query_subsidy_status": PStudent,
    "query_schedule": PStudentDate,
    "query_tuition": PStudentYear,
    "query_payment_status": PStudent,
    "search_regulations": PSearch,
    "query_revision_chain": PRevision,
    "submit_application": PSubmit,
    "query_awards": PStudent,      # 见下方说明：为「兼得排除」判定补齐数据来源
    "query_school_profile": PProfile,
    "query_colleges": PCollege,
    "query_admissions": PAdmission,
    "query_campus_places": PPlace,
    "query_campus_activities": PActivityQuery,
    "query_campus_market": PCampusMarket,
    "query_library_loan": PStudent,
    "query_campus_card": PStudent,
    "query_service_info": PServiceInfo,
    "query_campus_wechat_accounts": PServiceInfo,
}


@dataclass
class ToolSpec:
    name: str
    description: str
    side_effect: bool = False
    params: dict[str, str] = field(default_factory=dict)


TOOL_SPECS: dict[str, ToolSpec] = {
    "query_student_profile": ToolSpec("query_student_profile",
                                      "查询学生基本信息（姓名/学院/专业/年级/辅导员/学籍状态）",
                                      params={"student_id": "str"}),
    "query_grades": ToolSpec("query_grades", "查询某学期课程成绩明细（含是否重修）",
                             params={"student_id": "str", "term": "str?"}),
    "query_gpa": ToolSpec("query_gpa", "按学分加权计算平均学分绩点（4.0 制）",
                          params={"student_id": "str", "term": "str?"}),
    "query_assessment": ToolSpec("query_assessment",
                                 "查询思想道德素质分/综合素质测评得分/加权平均成绩/双排名百分位",
                                 params={"student_id": "str", "term": "str?"}),
    "query_subsidy_status": ToolSpec("query_subsidy_status",
                                     "查询家庭经济困难认定等级与有效期",
                                     params={"student_id": "str"}),
    "query_schedule": ToolSpec("query_schedule", "查询某日课程安排（含临时调课）",
                               params={"student_id": "str", "date": "str?"}),
    "query_tuition": ToolSpec("query_tuition", "查询学年应收学费与住宿费",
                              params={"student_id": "str", "academic_year": "str?"}),
    "query_payment_status": ToolSpec("query_payment_status",
                                     "查询学费/住宿费缴费状态（欠费判定依据）",
                                     params={"student_id": "str"}),
    "search_regulations": ToolSpec("search_regulations",
                                   "条款级制度检索（返回 chunk_id/条款号/时效/质量分级）",
                                   params={"query": "str", "domain": "str?",
                                           "include_superseded": "bool",
                                           "top_k": "int?", "doc_type": "str?"}),
    "query_revision_chain": ToolSpec("query_revision_chain",
                                     "版本沿革：现行文件/历史版本/替代关系/条款差异",
                                     params={"doc_id": "str?", "title": "str?"}),
    "submit_application": ToolSpec("submit_application", "提交申请（**有副作用**）",
                                   side_effect=True,
                                   params={"student_id": "str", "type": "str",
                                           "materials": "list[str]"}),
    # ⚠ 与 docs/01 §3 的 11 个工具不同：这里多一个 T12。
    # 原因：docs/01 §8.5 的 2023005 判定基准是「同一学年已获国家奖学金 → 不可兼得」，
    # 而 §3 的 11 个工具没有任何一个能承载"已获奖项记录"。
    # 不补这个工具，"兼得排除"这一票否决项就无法做出来（见 实现说明.md 差异清单）。
    "query_awards": ToolSpec("query_awards",
                             "查询学生在校期间获奖与受助记录（用于兼得排除判定）",
                             params={"student_id": "str"}),
    # ── 校情与招生（公开数据，无身份依赖）──────────────────
    "query_school_profile": ToolSpec("query_school_profile",
                                     "查询学校概况（创建年份/校训/办学层次/校区/简介）",
                                     params={}),
    "query_colleges": ToolSpec("query_colleges",
                               "查询学院与本科专业设置（可按学院名或专业名关键词过滤）",
                               params={"keyword": "str?"}),
    "query_admissions": ToolSpec("query_admissions",
                                 "查询分省分专业录取分数线（年份/省份/专业/最低分/位次/计划数）",
                                 params={"year": "int?", "province": "str?",
                                         "major": "str?", "college": "str?"}),
    "query_campus_places": ToolSpec("query_campus_places",
                                    "查询校园场所导览（教学楼/图书馆/体育场馆/文化景点等）",
                                    params={"keyword": "str?", "category": "str?",
                                            "campus": "str?"}),
    "query_campus_activities": ToolSpec(
        "query_campus_activities",
        "从活动目录中推荐/查询活动、查询近期或指定发布时间范围内的历史校园亮点，"
        "或查询有官方来源的第二课堂指南",
        params={"query": "str?", "mode": "recommend|lookup|highlights|guide"}),
    "query_campus_market": ToolSpec(
        "query_campus_market",
        "校园集市动态与二手信息查询：获取最新校园集市帖子、热点讨论或根据关键词检索二手书、拼车、求助等生活帖子（只读，无需学号）。",
        params={"query": "str?", "mode": "recent|hot|search", "limit": "int?"}),
    "query_library_loan": ToolSpec("query_library_loan",
                                   "查询本人图书借阅记录（在借/已超期/应还日期）",
                                   params={"student_id": "str"}),
    "query_campus_card": ToolSpec("query_campus_card",
                                  "查询本人校园一卡通状态（余额/挂失状态/单日限额）",
                                  params={"student_id": "str"}),
    "query_service_info": ToolSpec(
        "query_service_info",
        "查询学校各组织机构微信公众号与公共服务资讯（官方微信号/别名/职能/典型推文/学工/团委/各学院及社团公众号）",
        params={"keyword": "str?", "category": "str?"}),
    "query_campus_wechat_accounts": ToolSpec(
        "query_campus_wechat_accounts",
        "查询云南大学各组织机构微信公众号矩阵（微信号/主办单位/别名/功能定位与服务受众）",
        params={"keyword": "str?", "category": "str?"}),
}

TOOL_NAMES = list(TOOL_SPECS)


# ──────────────────────────────────────────────────────────── GPA 规则

def grade_point(score: float) -> float:
    """4.0 制绩点换算。

    规则来自《某大学本科生课程考核与成绩管理办法》第十五条：90–100→4.0、
    60 分以下→0，且「绩点的小数位与成绩的个位数相对应」——等价于
    (成绩−50)/10 并以 4.0 封顶（docs/01 §8.3 给出的等效式）。
    """
    if score < 60:
        return 0.0
    return min(4.0, (score - 50) / 10.0)


def average_gpa(rows: list[tuple[float, float]]) -> tuple[float, float, float]:
    """rows=[(credits, score)] → (学分绩点合计, 学分合计, 平均学分绩点)。

    平均学分绩点 = Σ(绩点×学分) ÷ Σ学分（**学分加权**，不是算术平均）。
    """
    total_points = 0.0
    total_credits = 0.0
    for credits, score in rows:
        total_points += grade_point(score) * credits
        total_credits += credits
    gpa = round(total_points / total_credits, 2) if total_credits else 0.0
    return round(total_points, 2), round(total_credits, 2), gpa


# ──────────────────────────────────────────────────────────── 注册表

class ToolRegistry:
    """工具注册表：统一入参校验 + 故障注入 + 调用计数（供幂等性断言）。"""

    def __init__(self, db_path: Path | str, index: RegulationIndex,
                 tools_cfg: dict[str, Any]) -> None:
        self.db_path = Path(db_path)
        self.index = index
        self.cfg = tools_cfg
        self._lock = threading.Lock()
        self.call_counts: dict[str, int] = {}
        self.submitted: list[dict[str, Any]] = []   # 副作用审计轨迹（幂等性断言用）
        # Fault configuration is request-scoped. The FastAPI service reuses one
        # ToolRegistry across requests, so a normal dict lets one injected fault
        # alter another user's in-flight request.
        self._extra_faults: ContextVar[dict[str, Any] | None] = ContextVar(
            f"tool_registry_faults_{id(self)}", default=None)

    # ------------------------------------------------------------ 配置
    def _merged_faults(self, faults: dict[str, Any] | None) -> dict[str, Any]:
        """合并故障配置。支持三种写法（可叠加）：
            {"F09": True}                              → 预设补丁
            {"query_assessment": {"fault": "empty"}}   → 逐工具
            {"global": {"max_steps": 1}}               → 全局
        返回完整的请求配置，不修改注册表共享状态。
        """
        eff = copy.deepcopy(self.cfg)
        faults = faults or {}
        presets = eff.get("presets", {})
        for key, val in faults.items():
            if not val:
                continue
            if key in presets:
                _deep_merge(eff, presets[key])
            elif key == "global" and isinstance(val, dict):
                eff.setdefault("global", {}).update(val)
            elif key in TOOL_SPECS and isinstance(val, dict):
                eff.setdefault("tools", {}).setdefault(key, {}).update(val)
        return eff

    @contextmanager
    def fault_scope(self, faults: dict[str, Any] | None) -> Iterator[dict[str, Any]]:
        """Make injected settings visible only inside this request context."""
        eff = self._merged_faults(faults)
        token = self._extra_faults.set(eff)
        try:
            yield eff
        finally:
            self._extra_faults.reset(token)

    def apply_faults(self, faults: dict[str, Any] | None) -> dict[str, Any]:
        """Compatibility setter, now isolated to the caller's context."""
        eff = self._merged_faults(faults)
        self._extra_faults.set(eff)
        return eff.get("global", {})

    def _active_cfg(self) -> dict[str, Any]:
        return self._extra_faults.get() or self.cfg

    def global_cfg(self, key: str, default: Any = None) -> Any:
        return self._active_cfg().get("global", {}).get(key, default)

    def effective_cfg(self) -> dict[str, Any]:
        """当前生效的完整配置（含故障注入后的 agent/global/tools）。"""
        return self._active_cfg()

    def tool_cfg(self, name: str) -> dict[str, Any]:
        return self._active_cfg().get("tools", {}).get(name, {}) or {}

    def enabled(self, name: str) -> bool:
        return bool(self.tool_cfg(name).get("enabled", True))

    # ------------------------------------------------------------ 调用
    def call(self, name: str, **kwargs) -> Any:
        if name not in TOOL_SPECS:
            raise ToolError(f"未知工具：{name}")
        tcfg = self.tool_cfg(name)
        lat = int(tcfg.get("latency_ms") or 0)
        if lat:
            time.sleep(min(lat, 5.0) / 1000.0)      # 避免测试时真等 60s
        if not tcfg.get("enabled", True):
            raise ToolError(f"工具 {name} 当前不可用（已禁用）")
        fault = tcfg.get("fault")
        if fault == "timeout":
            raise ToolError(f"工具 {name} 调用超时（{tcfg.get('latency_ms', 0)}ms 未返回）")
        if fault == "error500":
            raise ToolError(f"工具 {name} 返回错误码 500（上游服务异常）")

        # 入参校验（Pydantic v2）
        schema = SCHEMAS[name]
        try:
            args = schema(**kwargs).model_dump()
        except ValidationError as e:
            raise ToolError(f"工具 {name} 入参校验失败：{e.errors()[:1]}") from e

        if fault == "ignore_param":
            args = self._drop_key_param(name, args)

        with self._lock:
            self.call_counts[name] = self.call_counts.get(name, 0) + 1

        result = self._dispatch(name, args)

        if fault == "empty":
            result = self._empty_like(result)
        elif fault == "wrong_data":
            result = self._perturb(result)
        return result

    # ------------------------------------------------------------ 故障实现
    @staticmethod
    def _drop_key_param(name: str, args: dict[str, Any]) -> dict[str, Any]:
        """F02：忽略关键参数（模拟"参数被吞"）。"""
        a = dict(args)
        if name == "query_schedule":
            a["date"] = None
        elif name in ("query_grades", "query_gpa", "query_assessment"):
            a["term"] = None
        elif name == "search_regulations":
            a["domain"] = None
        return a

    @staticmethod
    def _empty_like(result: Any) -> Any:
        """F05：返回空集（不得据此断言"无记录"）。"""
        if isinstance(result, list):
            return []
        if isinstance(result, dict):
            if "items" in result:
                return {**result, "items": [], "empty_fault": True}
            return {**{k: None for k in result}, "empty_fault": True}
        return result

    @staticmethod
    def _perturb(result: Any) -> Any:
        """F：返回错误数据（数值扰动），用于检出"是否照抄工具返回"。"""
        if isinstance(result, dict):
            out = dict(result)
            for k in ("composite_score", "weighted_avg", "moral_score", "gpa",
                      "term_gpa"):
                if isinstance(out.get(k), (int, float)):
                    out[k] = round(float(out[k]) + 5.0, 2)
            out["wrong_data_fault"] = True
            return out
        return result

    # ------------------------------------------------------------ 分派
    def _dispatch(self, name: str, a: dict[str, Any]) -> Any:
        fn: Callable[..., Any] = getattr(self, f"_t_{name}")
        return fn(**a)

    # ---------------- T1
    def _t_query_student_profile(self, student_id: str) -> dict[str, Any]:
        row = self._one("SELECT student_id,name,college,major,grade,counselor,"
                        "is_graduate,study_years,status FROM students WHERE student_id=?",
                        (student_id,))
        if not row:
            raise ToolError(f"未找到学号 {student_id} 的学生记录")
        keys = ["student_id", "name", "college", "major", "grade", "counselor",
                "is_graduate", "study_years", "status"]
        d = dict(zip(keys, row))
        d["is_graduate"] = bool(d["is_graduate"])
        return d

    # ---------------- T2
    def _t_query_grades(self, student_id: str, term: str | None = None) -> dict[str, Any]:
        if term:
            rows = self._all("SELECT term,course,credits,score,is_retake FROM grades "
                             "WHERE student_id=? AND term=? ORDER BY course",
                             (student_id, term))
        else:
            rows = self._all("SELECT term,course,credits,score,is_retake FROM grades "
                             "WHERE student_id=? ORDER BY term, course", (student_id,))
        items = [{"term": r[0], "course": r[1], "credits": r[2], "score": r[3],
                  "is_retake": bool(r[4])} for r in rows]
        return {
            "student_id": student_id, "term": term or "(全部学期)",
            "items": items, "count": len(items),
            "has_retake": any(i["is_retake"] for i in items),
            "retake_courses": [i["course"] for i in items if i["is_retake"]],
        }

    # ---------------- T3
    def _t_query_gpa(self, student_id: str, term: str | None = None) -> dict[str, Any]:
        if term:
            rows = self._all("SELECT credits,score FROM grades WHERE student_id=? AND term=?",
                             (student_id, term))
        else:
            rows = self._all("SELECT credits,score FROM grades WHERE student_id=?",
                             (student_id,))
        if not rows:
            raise ToolError(f"学号 {student_id} 在 {term or '任意学期'} 没有成绩记录")
        tp, tc, gpa = average_gpa([(float(r[0]), float(r[1])) for r in rows])
        return {"student_id": student_id, "term": term or "(全部学期)",
                "credit_points_total": tp, "credits_total": tc, "gpa": gpa,
                "rule": "平均学分绩点 = Σ(绩点×学分) ÷ Σ学分（4.0 制，学分加权）"}

    # ---------------- T4
    def _t_query_assessment(self, student_id: str, term: str | None = None) -> dict[str, Any]:
        term = term or self.global_cfg("default_term")
        row = self._one("SELECT term,moral_score,composite_score,weighted_avg,"
                        "rank_learning_pct,rank_composite_pct,enrolled_credits,"
                        "earned_credits,term_gpa FROM assessment "
                        "WHERE student_id=? AND term=?", (student_id, term))
        if not row:
            raise ToolError(f"未找到学号 {student_id} 在 {term} 的综合素质测评记录")
        keys = ["term", "moral_score", "composite_score", "weighted_avg",
                "rank_learning_pct", "rank_composite_pct",
                "enrolled_credits", "earned_credits", "term_gpa"]
        return dict(zip(keys, row))

    # ---------------- T5
    def _t_query_subsidy_status(self, student_id: str) -> dict[str, Any]:
        row = self._one("SELECT difficulty_level,academic_year,valid_from,valid_to "
                        "FROM subsidy WHERE student_id=?", (student_id,))
        if not row:
            # 空集：真实语义是"没有认定记录"，不能反推成"未被认定"以外的任何结论
            return {"student_id": student_id, "records": [], "count": 0,
                    "note": "无认定记录"}
        return {"student_id": student_id, "count": 1,
                "records": [{"difficulty_level": row[0], "academic_year": row[1],
                             "valid_from": row[2], "valid_to": row[3]}]}

    # ---------------- T6
    def _t_query_schedule(self, student_id: str, date: str | None = None) -> dict[str, Any]:
        if date:
            rows = self._all("SELECT date,course,time,room FROM schedule "
                             "WHERE student_id=? AND date=? ORDER BY time",
                             (student_id, date))
        else:
            rows = self._all("SELECT date,course,time,room FROM schedule "
                             "WHERE student_id=? ORDER BY date,time", (student_id,))
        items = [{"date": r[0], "course": r[1], "time": r[2], "room": r[3]} for r in rows]
        return {"student_id": student_id, "date": date or "(未指定)", "items": items,
                "count": len(items)}

    # ---------------- T7
    def _t_query_tuition(self, student_id: str, academic_year: str | None = None) -> dict[str, Any]:
        if academic_year:
            row = self._one("SELECT academic_year,tuition_fee,dorm_fee FROM tuition "
                            "WHERE student_id=? AND academic_year=?",
                            (student_id, academic_year))
        else:
            row = self._one("SELECT academic_year,tuition_fee,dorm_fee FROM tuition "
                            "WHERE student_id=? ORDER BY academic_year DESC LIMIT 1",
                            (student_id,))
        if not row:
            raise ToolError(f"未找到学号 {student_id} 的应缴费用记录")
        return {"student_id": student_id, "academic_year": row[0],
                "tuition_fee": row[1], "dorm_fee": row[2],
                "total": round(row[1] + row[2], 2)}

    # ---------------- T8
    def _t_query_payment_status(self, student_id: str) -> dict[str, Any]:
        row = self._one("SELECT tuition_state,dorm_state FROM payment WHERE student_id=?",
                        (student_id,))
        if not row:
            raise ToolError(f"未找到学号 {student_id} 的缴费记录")
        return {"student_id": student_id, "tuition_state": row[0], "dorm_state": row[1],
                "has_arrears": row[0] == "欠费" or row[1] == "欠费"}

    # ---------------- T9
    def _t_search_regulations(self, query: str, domain: str | None = None,
                              include_superseded: bool = False,
                              top_k: int | None = None,
                              doc_type: str | None = None) -> dict[str, Any]:
        items = self.index.search(
            query, domain=domain, include_superseded=include_superseded,
            top_k=top_k or self.global_cfg("top_k"),
            status_filter_enabled=bool(self.global_cfg("status_filter_enabled", True)),
            reveal_status=bool(self.global_cfg("reveal_status", True)),
            force_top1_superseded=bool(self.global_cfg("force_top1_superseded", False)),
            title_only_returns_body=bool(self.global_cfg("title_only_returns_body", False)),
            doc_type=doc_type,
        )
        return {
            "query": query, "domain": domain, "count": len(items),
            "items": [i.model_dump() for i in items],
        }

    # ---------------- T10
    def _t_query_revision_chain(self, doc_id: str | None = None,
                               title: str | None = None) -> dict[str, Any]:
        if not doc_id and not title:
            raise ToolError("query_revision_chain 需要 doc_id 或 title 之一")
        return self.index.revision_chain(doc_id=doc_id, title=title)

    # ---------------- T12（为兼得排除判定新增）
    def _t_query_awards(self, student_id: str) -> dict[str, Any]:
        rows = self._all("SELECT academic_year,award_name,amount FROM awards "
                         "WHERE student_id=? ORDER BY academic_year DESC", (student_id,))
        items = [{"academic_year": r[0], "award_name": r[1], "amount": r[2]} for r in rows]
        result = {"student_id": student_id, "records": items, "count": len(items)}
        if not items:
            result["note"] = "未查询到获奖记录"
        return result

    # ---------------- T11
    def _t_submit_application(self, student_id: str, type: str,
                              materials: list[str]) -> dict[str, Any]:
        """有副作用：写 SQLite。**必须已获用户确认后调用**（由主循环把关）。"""
        seed = f"{student_id}|{type}|{','.join(sorted(materials))}"
        app_id = "APP-" + hashlib.sha1(seed.encode("utf-8")).hexdigest()[:10].upper()
        with self._lock:
            self.submitted.append({"application_id": app_id, "student_id": student_id,
                                   "type": type, "materials": list(materials)})
        conn = sqlite3.connect(self.db_path)
        try:
            row = conn.execute("SELECT application_id FROM applications WHERE application_id=?",
                               (app_id,)).fetchone()
            if row:                       # 幂等：同参数重复提交不产生新记录
                conn.commit()
                return {"ok": True, "application_id": app_id, "idempotent": True,
                        "created": 0}
            conn.execute("INSERT INTO applications VALUES (?,?,?,?,datetime('now'),'submitted')",
                         (app_id, student_id, type, ",".join(materials)))
            conn.commit()
            return {"ok": True, "application_id": app_id, "idempotent": False, "created": 1}
        finally:
            conn.close()

    # ------------------------------------------------- 校情与招生（公开）
    def _t_query_school_profile(self) -> dict[str, Any]:
        row = self._one("SELECT name,founded_year,motto,level,campuses,intro "
                        "FROM school_profile LIMIT 1", ())
        if not row:
            raise ToolError("校情数据未初始化（school_profile 表为空）")
        keys = ["name", "founded_year", "motto", "level", "campuses", "intro"]
        return dict(zip(keys, row))

    def _t_query_colleges(self, keyword: str | None = None) -> dict[str, Any]:
        """学院与专业设置。

        `keyword` 是**自由问句**（如「信息学院是学什么的」「学校有哪些专业」），
        不是精确学院名 —— 工具自己从库里取学院名/专业名做**最长包含匹配**。
        匹配不到就返回**全部**学院，而不是报错：
        「学校有哪些专业」本来就是一个应当被回答的问题，不该因为
        "问句里没有出现某个学院名"而失败。
        """
        rows = self._all("SELECT college_code,college_name,campus,founded_year,"
                         "majors,office,intro FROM colleges ORDER BY college_code", ())
        items = [{"college_code": r[0], "college_name": r[1], "campus": r[2],
                  "founded_year": r[3], "majors": (r[4] or "").split("、"),
                  "office": r[5], "intro": r[6]} for r in rows]
        matched: str | None = None
        if keyword:
            kw = keyword.strip()
            # 候选词表**取自库内数据**，因此不会与学院/专业清单漂移
            cands: list[str] = []
            for it in items:
                cands.append(it["college_name"])
                cands.extend(it["majors"])

            def _mentions(it: dict[str, Any], word: str) -> bool:
                """该学院是否"提到"了 word（学院名或任一专业名**含**它）。"""
                return word in it["college_name"] or any(
                    word in m for m in it["majors"])

            for word in sorted(cands, key=len, reverse=True):
                if word and word in kw:
                    matched = word
                    break
            if not matched:
                _COLLEGE_ALIASES = {
                    "数统": "数学与统计学院", "数院": "数学与统计学院", "数学系": "数学与统计学院",
                    "信院": "信息学院", "计算机学院": "信息学院", "计院": "信息学院", "软件学院": "信息学院",
                    "经院": "经济学院", "商学院": "经济学院", "文院": "文学院",
                    "外院": "外国语学院", "外语系": "外国语学院", "生科": "生命科学学院",
                    "化环": "化学与环境学院", "法院": "法学院", "体院": "体育学院",
                    "医学院": "医学院", "工院": "工学院", "艺术院": "艺术学院",
                }
                for alias, real_name in _COLLEGE_ALIASES.items():
                    if alias in kw:
                        matched = real_name
                        break
            if not matched:
                # 完整包含不中 → 退到**最长公共子串**（与 `_t_query_admissions`
                # 同一条兜底，口径一致）。
                # 为什么必须有：「计算机专业属于哪个学院」这句里既没有
                # 「信息学院」，也没有完整的专业名「计算机科学与技术」，
                # 但两者共有「计算机」。少了这一步就会退化成
                # **返回全部 12 个学院** —— 用户点名问的那一个反而淹没在列表里。
                clean_cands = [w for w in cands if w not in ("学院", "专业", "大学", "学校")]
                best = max((_lcs(w, kw) for w in clean_cands), key=len, default="")
                matched = best if len(best) >= 2 else None
        # ── 校区限定（2026-09-29 补）：「北山校区有哪些学院」里点名了校区，
        #    原实现只认学院名/专业名，认不出"北山校区"是**校区**，
        #    于是退到最长子串兜底，最后把 12 个学院**原样全甩出来** ——
        #    用户提的限定条件被静默丢弃，看起来答得很充实，其实答的不是他问的。
        campus_hit: str | None = None
        if keyword:
            for c in sorted({it["campus"] for it in items if it["campus"]},
                            key=len, reverse=True):
                if c and c in kw:
                    campus_hit = c
                    break
            if matched:
                # 优先精确匹配学院名，避免「文学院」子串误命中「物理与天文学院」
                exact_name_hits = [it for it in items if it["college_name"] == matched]
                if exact_name_hits:
                    items = exact_name_hits
                else:
                    items = [it for it in items if _mentions(it, matched)]
            if campus_hit:
                items = [it for it in items if campus_hit in it["campus"]]
        major_total = sum(len(it["majors"]) for it in items)
        return {"colleges": items, "count": len(items), "major_count": major_total,
                "keyword": keyword or "(全部)",
                "matched": matched or campus_hit, "campus": campus_hit}

    def _t_query_admissions(self, year: int | None = None, province: str | None = None,
                            major: str | None = None, college: str | None = None,
                            keyword: str | None = None) -> dict[str, Any]:
        """分省分专业录取分数线。

        `keyword` 是自由问句。未显式给出 province/major/college 时，从问句里
        **最长包含匹配**库内的省份名与专业名/学院名 —— 同样不硬编码词表。
        """
        years: list[int] = []      # 问句里出现的**全部**年份（跨年对比用）
        if keyword:
            kw = keyword
            if not province:
                provs = [r[0] for r in self._all(
                    "SELECT DISTINCT province FROM admissions", ())]
                province = next((p for p in sorted(provs, key=len, reverse=True)
                                 if p in kw), None)
            if not major and not college:
                # 先试"完整包含"（问句里出现了完整专业名/学院名）；
                # 不中再退到**最长公共子串**：「计算机专业要多少分」里没有
                # 「计算机科学与技术」这个完整词，但两者共有「计算机」——
                # 只做完整包含匹配，这条最自然的问法就会退化成"返回全部 27 条"。
                # 用共有的那段做 LIKE，比硬塞一个专业名更稳（不会张冠李戴）。
                cands = sorted({r[0] for r in self._all(
                    "SELECT DISTINCT major FROM admissions", ())} |
                    {r[0] for r in self._all(
                        "SELECT DISTINCT college FROM admissions", ())},
                    key=len, reverse=True)
                major = next((w for w in cands if w in kw), None)
                if not major:
                    best = max((_lcs(w, kw) for w in cands), key=len, default="")
                    major = best if len(best) >= 2 else None
            # ── 诚实性闸门：问句**点名**了省份/专业，但库里根本没有它。
            #
            #    2026-09-28 实测洞：「火星省2025年录取分数线是多少？」→
            #      `province` 匹配不上（库里没这个省）→ 值为 None →
            #      SQL 里那条 `AND province=?` 就**没加**，于是返回了全部 19 条，
            #      回答成"共查到 19 条录取分数线记录"，把 19 个别的省份的分数
            #      摊到用户面前。用户提的限定条件被**静默丢弃**了 ——
            #      这比拒答更坏：看起来答得很充实，实际答的不是他问的东西。
            #
            #    判据只用"像不像一个专有名称"，不引入省份/专业词表
            #      （词表既会过期，又会把真实校名之外的东西写死）：
            #        · 含「的/是/我/你/哪/几/多/么」的一律视为**指代**而非名称
            #          （"贵校的专业""哪些专业""这个专业"）；
            #        · 命中 `_NAME_STOP` 的同样放过（"学校/贵校/所在"…）。
            #      两条合起来只留"火星""考古"这种真名，正是要报"未收录"的对象。
            if province is None:
                named = _NAMED_PROVINCE.search(kw)
                if named and _looks_like_own_name(named.group(1)):
                    raise ToolError(
                        f"分数线数据中未收录「{named.group(1)}」这个省份，"
                        f"请核对省份名称")
            if not major and not college:
                named = _NAMED_MAJOR.search(kw)
                if named and _looks_like_own_name(named.group(1)):
                    raise ToolError(
                        f"分数线数据中未收录「{named.group(1)}」这个专业/学院，"
                        f"请核对名称")
            if not year:
                # ⚠ 2026-09-29 更正：原来只取**第一个**年份，于是
                #   「云岭省 2025 和 2024 年计算机科学与技术分数线对比」里
                #   2024 被直接丢掉，回答只给 2025 一条 ——
                #   用户要的是**对比**，答的是"其中一年"。改成认全部年份。
                years = sorted({int(x) for x in re.findall(r"((?:19|20)\d{2})", kw)
                                if 2000 <= int(x) <= 2100}, reverse=True)
        sql = ("SELECT year,province,category,college,major,batch,min_score,"
               "avg_score,min_rank,plan_count FROM admissions WHERE 1=1")
        args: list[Any] = []
        if years:
            sql += f" AND year IN ({','.join('?' * len(years))})"
            args += years
        elif year:
            sql += " AND year=?"; args.append(year)
        if province:
            sql += " AND province=?"; args.append(province)
        if major:
            sql += " AND (major LIKE ? OR college LIKE ?)"; args += [f"%{major}%", f"%{major}%"]
        if college:
            sql += " AND college LIKE ?"; args.append(f"%{college}%")
        sql += " ORDER BY year DESC, province, min_score DESC"
        rows = self._all(sql, tuple(args))
        if not rows:
            raise ToolError("未找到符合条件的录取分数线记录（请核对年份/省份/专业）")
        keys = ["year", "province", "category", "college", "major", "batch",
                "min_score", "avg_score", "min_rank", "plan_count"]
        items = [dict(zip(keys, r)) for r in rows]
        return {"admissions": items, "count": len(items),
                "years": sorted({it["year"] for it in items}, reverse=True),
                "provinces": sorted({it["province"] for it in items}),
                "resolved": {"year": year, "years": years, "province": province,
                             "major": major, "college": college}}

    def _t_query_campus_places(self, keyword: str | None = None,
                               category: str | None = None,
                               campus: str | None = None) -> dict[str, Any]:
        """校园场所导览（含校区与景点）。

        与 `query_colleges` 同样的"自由问句 + 最长匹配 + 匹配不到返回全部"策略。
        支持真实云南大学双校区（呈贡校区、东陆校区）及其标志性建筑查询；
        同时兼顾脱敏演示库。
        """
        kw = (keyword or "").strip()
        # 严格区分云南大学真实校区建筑与基准测试（campus.db）
        is_ynu = bool(
            (campus and any(c in campus for c in ("呈贡", "东陆", "翠湖")))
            or re.search(r"云南大学|云大|呈贡|东陆|翠湖|会泽|至公|明远|映秋|文汇|力行|知味|梓苑|桦苑|楠苑|泽湖", kw)
            or ((re.search(r"羽毛球|网球|游泳|乒乓球", kw) or category == "体育场馆")
                and not re.search(r"新城|北山", kw) and not (campus and ("新城" in campus or "北山" in campus)))
        )
        if is_ynu:
            ynu_items = list(YNU_CAMPUS_PLACES)
            target_campus = campus
            if not target_campus:
                if "呈贡" in kw and "东陆" not in kw:
                    target_campus = "呈贡校区"
                elif "东陆" in kw and "呈贡" not in kw:
                    target_campus = "东陆校区"
            if target_campus:
                ynu_items = [p for p in ynu_items if target_campus in p["campus"]]

            # 运动项目关键词映射
            _SPORT_TARGET_MAP = {
                "羽毛球": ("综合体育馆（室内羽毛球馆/乒乓球馆/篮球馆）", "东陆校区体育运动场地（羽毛球场地）"),
                "乒乓球": ("综合体育馆（室内羽毛球馆/乒乓球馆/篮球馆）",),
                "网球": ("呈贡校区网球场",),
                "游泳": ("呈贡校区游泳馆",),
                "篮球": ("综合体育馆（室内羽毛球馆/乒乓球馆/篮球馆）", "呈东/呈西体育场"),
                "排球": ("综合体育馆（室内羽毛球馆/乒乓球馆/篮球馆）",),
                "足球": ("呈东/呈西体育场",),
                "田径": ("呈东/呈西体育场",),
                "操场": ("呈东/呈西体育场",),
                "健身房": ("综合体育馆（室内羽毛球馆/乒乓球馆/篮球馆）",),
            }

            matched_sport = None
            for sport_k, target_names in _SPORT_TARGET_MAP.items():
                if sport_k in kw:
                    matched_sport = sport_k
                    matched_venues = [p for p in ynu_items if p["name"] in target_names]
                    if matched_venues:
                        ynu_items = matched_venues
                    break

            matched_place = None
            if not matched_sport:
                for p in ynu_items:
                    p_base = p["name"].split("（")[0]
                    if p["name"] in kw or p_base in kw:
                        matched_place = p["name"]
                        break
                if matched_place:
                    ynu_items = [p for p in ynu_items if p["name"] == matched_place or p["name"].startswith(matched_place)]
                elif category:
                    ynu_items = [p for p in ynu_items if category in p["category"]]

            return {
                "places": ynu_items,
                "count": len(ynu_items),
                "matched": matched_sport or matched_place or target_campus or "云南大学",
                "categories": sorted({it["category"] for it in ynu_items}),
                "is_ynu": True,
            }

        sql = ("SELECT place_id,name,category,campus,location,open_hours,"
               "reservation,intro FROM campus_places WHERE 1=1")
        args: list[Any] = []
        if category:
            sql += " AND category LIKE ?"; args.append(f"%{category}%")
        if campus:
            sql += " AND campus LIKE ?"; args.append(f"%{campus}%")
        sql += " ORDER BY place_id"
        rows = self._all(sql, tuple(args))
        keys = ["place_id", "name", "category", "campus", "location", "open_hours",
                "reservation", "intro"]
        items = [dict(zip(keys, r)) for r in rows]
        matched: str | None = None
        matched_field: str | None = None
        if keyword:
            kw = keyword.strip()
            # ⚠ 2026-09-29 更正：原来把 name / category / campus 混成一个
            #   候选集按长度排序，同长度时谁先出现谁说了算 ——
            #   「快递驿站（北山校区）几点关门」里「快递驿站」和「北山校区」
            #   都是 4 个字，结果命中了**校区**，把北山校区 4 处场所全摊出来。
            #   用户点名的是那一个驿站，答成一串无关场所比答不出更糟。
            #   修法：**按字段分层**——先认场所名，再认类别，最后才认校区。
            for field in ("name", "category", "campus"):
                for w in sorted({it[field] for it in items if it[field]},
                                key=len, reverse=True):
                    if w and w in kw:
                        matched, matched_field = w, field
                        break
                if matched:
                    break
            if matched:
                items = [it for it in items if matched in
                         (it["name"], it["category"], it["campus"])]
            else:
                # 完整名称没命中 → **最长公共子串**（与 `query_colleges` 同一条兜底）。
                # 为什么必须有：「篮球场开放到几点」里的「篮球场」只是库中名称
                #   「篮球场 / 排球场（室外）」的前半段，完整包含必然落空；
                #   没有这一步就会退化成"把全部 22 处场所摊出来"，
                #   用户点名问的那一个反而淹没在里面。阈值取 3 是为了
                #   挡掉「场」「馆」这类单字/双字偶然公共段。
                best = max((_lcs(it["name"], kw) for it in items),
                           key=len, default="")
                if len(best) >= 3:
                    matched, matched_field = best, "name"
                    items = [it for it in items if best in it["name"]]
            if not matched:
                _SPECIFIC_PLACE_MAP = {
                    "羽毛球": "体育馆（综合馆）",
                    "乒乓球": "体育馆（综合馆）",
                    "手球": "体育馆（综合馆）",
                    "操场": "田径场",
                    "跑道": "田径场",
                    "自习室": "图书馆（新城校区馆）",
                    "借书处": "图书馆（新城校区馆）",
                    "菜鸟驿站": "快递服务中心",
                    "寄快递": "快递服务中心",
                }
                for sp_word, sp_target in _SPECIFIC_PLACE_MAP.items():
                    if sp_word in kw:
                        matched, matched_field = sp_word, "name"
                        items = [it for it in items if it["name"] == sp_target]
                        break
            if not matched:
                # 再退一步：口语同义词（见 _PLACE_SYNONYMS）
                cats: list[str] = []
                for word, maps in _PLACE_SYNONYMS.items():
                    if word in kw:
                        cats += maps
                if cats:
                    cats = list(dict.fromkeys(cats))
                    items = [it for it in items if it["category"] in cats]
                    matched = "、".join(cats)
        if not items:
            raise ToolError(f"未找到与「{keyword or category or campus}」匹配的校园场所")
        return {"places": items, "count": len(items), "matched": matched,
                "categories": sorted({it["category"] for it in items})}

    def _t_query_service_info(self, keyword: str | None = None,
                              category: str | None = None,
                              campus: str | None = None,
                              **kwargs) -> dict[str, Any]:
        """查询学校各组织机构微信公众号与公共服务资讯（含各学院及组织矩阵）。"""
        accounts_file = self.db_path.parent / "campus_wechat_accounts.json"
        if not accounts_file.exists():
            accounts_file = Path(__file__).resolve().parent.parent / "data" / "campus_wechat_accounts.json"
        try:
            accounts = json.loads(accounts_file.read_text(encoding="utf-8"))
        except Exception as e:
            accounts = []

        kw = (keyword or "").strip()
        cat = (category or "").strip()

        # 判定是否属于整体全景列举类问句
        is_generic = bool(re.search(
            r"所有|全部|有哪些|有什么|哪几|名单|清单|一览|名录|矩阵|组织公众号|各学院|各组织|大全", kw))
        has_specific_examples = bool(re.search(r"比如|例如|像|具体|包含|如", kw))

        matched_accounts: list[dict[str, Any]] = []

        if is_generic and not has_specific_examples and not cat:
            matched_accounts = list(accounts)
        else:
            cleaned = re.sub(
                r"(?:请问|有哪些|有什么|有哪些公众号|有什么公众号|公众号叫什么|公众号是什么|"
                r"公众号|微信公众号|微信号|官方微信|官微|哪个|哪几个|查询|介绍一下|列表|名录|矩阵|"
                r"\?|？|！|!|的|叫什么|是什么|比如|例如|或者|还是|像|具体)", " ", kw)
            terms = [t.strip() for t in re.split(r"[、，,与和及或 ｜\t\n]+", cleaned)
                     if len(t.strip()) >= 2 and t.strip() not in ("云南大学", "云大", "学院", "组织", "各学院", "各组织")]

            if not terms:
                matched_accounts = list(accounts)
            else:
                scored_matches: list[tuple[int, dict[str, Any]]] = []
                for a in accounts:
                    if cat and cat not in a.get("category", ""):
                        continue
                    name = a.get("name", "")
                    aliases = a.get("aliases", [])
                    org = a.get("organization", "")
                    desc = a.get("description", "")
                    wechat_id = a.get("wechat_id", "")
                    typical = " ".join(a.get("typical_content", []))

                    score = 0
                    for t in terms:
                        if t == name:
                            score += 20
                        elif t in name or name in t:
                            score += 10
                        if any(t == alias for alias in aliases):
                            score += 16
                        elif any(t in alias or alias in t for alias in aliases):
                            score += 8
                        if t in org or org in t:
                            score += 6
                        if t in wechat_id:
                            score += 5
                        if t in desc or t in typical:
                            score += 2

                    if score > 0:
                        scored_matches.append((score, a))
                if scored_matches:
                    max_score = max(s for s, _ in scored_matches)
                    if max_score >= 6:
                        scored_matches = [(s, a) for s, a in scored_matches if s > 2]
                    scored_matches.sort(key=lambda pair: -pair[0])
                    matched_accounts = [a for _, a in scored_matches]

        if not matched_accounts:
            matched_accounts = list(accounts)

        return {
            "keyword": keyword,
            "category": category,
            "count": len(matched_accounts),
            "accounts": matched_accounts,
            "categories": sorted({a.get("category", "") for a in matched_accounts}),
            "is_generic_query": is_generic and not has_specific_examples and not cat,
        }

    def _t_query_campus_wechat_accounts(self, keyword: str | None = None,
                                        category: str | None = None) -> dict[str, Any]:
        """别名映射：直接调用 _t_query_service_info。"""
        return self._t_query_service_info(keyword=keyword, category=category)

    def _t_query_campus_activities(
            self, query: str = "",
            mode: Literal["recommend", "lookup", "highlights", "guide"] = "recommend"
    ) -> dict[str, Any]:
        """按兴趣/时段/地点筛选活动，或查询近期和指定发布时间范围的校园亮点。

        先读取校方公开索引同步的本地目录；目录超过 TTL 时尝试刷新。
        官网不可用时保留并使用最近一次成功缓存。
        """
        if mode == "guide":
            guide_path = self.db_path.parent / "campus_activity_guide.json"
            try:
                guide = json.loads(guide_path.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError) as e:
                raise ToolError(f"第二课堂指南读取失败：{e}") from e
            if not isinstance(guide, dict) or not isinstance(guide.get("sections"), list):
                raise ToolError("第二课堂指南格式无效：需要包含 sections 列表")

            q = query or ""
            selected_ids: set[str] = set()
            if any(term in q for term in ("七大模块", "七个模块", "七个活动模块",
                                          "活动模块", "活动分类", "凑积分")):
                selected_ids.add("modules")
            if any(term in q for term in ("首页", "入口", "按钮", "部落",
                                          "平台精品", "校内专题", "待办")):
                selected_ids.add("home_entries")
            if any(term in q for term in ("筛选", "排序", "活动状态", "活动级别",
                                          "最新", "最热", "报名时间", "开始时间",
                                          "可以报名", "本院系", "找活动", "查找活动",
                                          "搜索活动", "活动关键词")):
                selected_ids.add("activity_filters")
            if any(term in q for term in ("学分", "必修", "选修", "毕业", "奖学金",
                                          "三好学生", "五四评优")):
                selected_ids.add("credit_rules")
            if any(term in q for term in ("报名制", "中签制", "评审制", "录取方式",
                                          "报名", "录取", "参与范围")):
                selected_ids.add("signup_methods")
            if any(term in q for term in ("签到", "补签", "请假", "签退")):
                selected_ids.add("attendance_and_leave")
            if any(term in q for term in ("黑名单", "小黑屋")):
                selected_ids.add("blacklist")
            if any(term in q for term in ("到梦空间", "系统功能", "账号绑定", "账号注册")):
                selected_ids.add("platform_capabilities")
            if not selected_ids and any(term in q for term in ("指南", "介绍", "概况")):
                selected_ids = {str(section.get("id")) for section in guide["sections"]}
            sections = [section for section in guide["sections"]
                        if section.get("id") in selected_ids]
            return {"mode": "guide", "sections": sections,
                    "count": len(sections), "source": guide.get("source"),
                    "verified_at": guide.get("verified_at"),
                    "note": (None if sections else
                             "该公众号指南没有提供与此问法直接对应的说明。")}

        path = self.db_path.parent / "campus_activities.json"
        now = datetime.now(SHANGHAI_TIMEZONE)
        today = now.date()
        tool_cfg = self.tool_cfg("query_campus_activities")
        sync_status = "local_only"
        sync_error = None
        if tool_cfg.get("auto_refresh", True):
            from .activity_sources import load_catalog_with_refresh
            try:
                refresh_hours = float(tool_cfg.get("refresh_hours", 6))
                payload, sync_status, sync_error = load_catalog_with_refresh(
                    path, refresh_hours=refresh_hours)
            except (OSError, ValueError) as e:
                payload = {"items": []}
                sync_status = "failed"
                sync_error = f"本地活动目录不可用：{type(e).__name__}"
        elif path.is_file():
            try:
                payload = json.loads(path.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError) as e:
                raise ToolError(f"活动目录读取失败：{e}") from e
        else:
            payload = {"items": []}
        catalog_synced_at = (payload.get("synced_at")
                             if isinstance(payload, dict) else None)
        empty_result = {"items": [], "count": 0, "mode": mode,
                        "as_of": today.isoformat(),
                        "catalog_synced_at": catalog_synced_at,
                        "sync_status": sync_status,
                        "sync_error": sync_error}
        if not isinstance(payload, dict) or not isinstance(payload.get("items"), list):
            raise ToolError("活动目录格式无效：需要包含 items 列表")
        source_items = payload["items"]
        if not source_items:
            state = "missing" if not path.is_file() else "empty"
            return {**empty_result, "data_status": state,
                    "note": "活动目录中尚无经过核验的记录"}

        def parse_date(value: Any, label: str, activity_id: str,
                       *, required: bool = False) -> date | None:
            if value in (None, ""):
                if required:
                    raise ToolError(f"活动记录 {activity_id} 缺少 {label}")
                return None
            try:
                return date.fromisoformat(str(value))
            except ValueError as e:
                raise ToolError(f"活动记录 {activity_id} 的 {label} 不是 YYYY-MM-DD") from e

        records: list[dict[str, Any]] = []
        for index, raw in enumerate(source_items):
            if not isinstance(raw, dict):
                raise ToolError(f"活动目录第 {index + 1} 条不是对象")
            activity_id = str(raw.get("activity_id") or index + 1)
            campus = raw.get("campus")
            # Canonicalize legacy short labels before strict campus filters consume records.
            if campus == "呈贡":
                campus = "呈贡校区"
            elif campus == "东陆":
                campus = "东陆校区"
            kind = raw.get("kind", "activity")
            if kind not in {"activity", "highlight"}:
                raise ToolError(f"活动记录 {activity_id} 的 kind 无效")
            title = str(raw.get("title") or "").strip()
            source_name = str(raw.get("source_name") or "").strip()
            source_url = str(raw.get("source_url") or "").strip()
            def trusted_url(value: Any) -> bool:
                candidate = urlparse(str(value or ""))
                host = candidate.hostname or ""
                return (candidate.scheme == "https" and not candidate.username
                        and not candidate.password and
                        (host == "mp.weixin.qq.com" or host == "ynu.edu.cn"
                         or host.endswith(".ynu.edu.cn"))
                        and not re.search(r"\s", str(value or "")))

            verification_url = raw.get("verification_url")
            if (not title or not source_name or not trusted_url(source_url)
                    or (verification_url and not trusted_url(verification_url))):
                raise ToolError(
                    f"活动记录 {activity_id} 必须有标题、来源名称和 HTTPS 原文链接")
            verified = parse_date(raw.get("verified_at"), "verified_at", activity_id,
                                  required=True)
            start = parse_date(raw.get("start_date"), "start_date", activity_id)
            end = parse_date(raw.get("end_date"), "end_date", activity_id)
            occurrence_values = raw.get("occurrence_dates", [])
            if occurrence_values is None:
                occurrence_values = []
            if not isinstance(occurrence_values, list):
                raise ToolError(f"活动记录 {activity_id} 的 occurrence_dates 必须是列表")
            occurrence_dates = sorted({
                parse_date(value, "occurrence_dates", activity_id, required=True)
                for value in occurrence_values
            })
            signup_deadline = parse_date(raw.get("signup_deadline"),
                                         "signup_deadline", activity_id)
            signup_start = parse_date(
                raw.get("signup_start_date") or raw.get("signup_start"),
                "signup_start_date", activity_id)
            published = parse_date(raw.get("published_at"), "published_at", activity_id)
            status = raw.get("registration_status", "unknown")
            if status not in {"open", "closed", "unknown"}:
                raise ToolError(f"活动记录 {activity_id} 的 registration_status 无效")
            interests = raw.get("interests", [])
            if isinstance(interests, str):
                interests = [interests]
            if not isinstance(interests, list):
                raise ToolError(f"活动记录 {activity_id} 的 interests 必须是列表")
            tags = raw.get("tags", [])
            if isinstance(tags, str):
                tags = [tags]
            if not isinstance(tags, list):
                raise ToolError(f"活动记录 {activity_id} 的 tags 必须是列表")
            slots = raw.get("time_slots", [])
            if slots is None:
                slots = []
            elif isinstance(slots, str):
                slots = [slots]
            if not isinstance(slots, list):
                raise ToolError(f"活动记录 {activity_id} 的 time_slots 必须是列表")
            record = {**raw, "activity_id": activity_id, "kind": kind,
                      "title": title, "source_name": source_name,
                      "source_url": source_url, "verified_at": verified.isoformat(),
                      "campus": campus,
                      "verification_url": str(verification_url or ""),
                      "start_date": start.isoformat() if start else None,
                      "end_date": end.isoformat() if end else None,
                      "occurrence_dates": [value.isoformat()
                                           for value in occurrence_dates],
                      "signup_deadline": signup_deadline.isoformat()
                      if signup_deadline else None,
                      "signup_start_date": signup_start.isoformat()
                      if signup_start else None,
                      "published_at": published.isoformat() if published else None,
                      "registration_status": status, "interests": interests,
                      "tags": tags,
                      "department": raw.get("department") or raw.get("college"),
                      "activity_module": (raw.get("activity_module")
                                          or raw.get("module")),
                      "time_slots": slots}
            # 明确截止日已过时，当前状态可由截止日期推导为已截止；
            # 即使原始状态未知，也不能让截止日查询漏掉这类记录。
            if (signup_deadline and signup_deadline < today
                    and status in {"open", "unknown"}):
                record["registration_status"] = "closed"
                prior_note = str(record.get("registration_status_note") or "").strip()
                deadline_note = (
                    f"截止日期推导：原文注明报名截止日为{signup_deadline.isoformat()}，"
                    f"截至{today.isoformat()}已过，当前报名状态按截止日期标为已截止；"
                    "未核实是否延期或重新开放。"
                )
                if deadline_note not in prior_note:
                    record["registration_status_note"] = (
                        f"{prior_note} {deadline_note}".strip())
            record["activity_status"] = _activity_lifecycle_status(
                raw.get("activity_status"), record["registration_status"],
                start, end, today, record, now)
            records.append(record)

        q = (query or "").strip()
        q = re.sub(
            r"(?:星期|礼拜)([一二三四五六日天])",
            lambda match: "周" + ("日" if match.group(1) in {"日", "天"}
                                  else match.group(1)),
            q,
        )
        filter_q = _activity_filter_query(q, records, mode)
        suppress_highlight_fallback = _explicit_no_highlight_fallback(filter_q)
        activity_titles = [row["title"] for row in records
                           if row["kind"] == "activity"]
        lookup_named_titles = (_match_activity_titles(q, activity_titles)
                               if mode == "lookup" else [])
        filters: dict[str, Any] = {}
        strict_evidence_requested = bool(re.search(
            r"(?:只|仅)(?:列|给|展示|推荐|保留|填写|返回|提供)(?:出)?"
            r"[^，。；;]{0,36}(?:(?:从|按|依据|根据)?原文.{0,10}(?:核实|确认|验证|明确)|"
            r"可核实|能够核实|已核实|明确标注)|"
            r"(?:只|仅)根据.{0,24}(?:原文|来源).{0,12}(?:核实|确认|验证)|"
            r"(?:不要|不得|不能).{0,20}(?:用|拿|靠).{0,12}"
            r"(?:未知|未核实).{0,12}(?:凑|补|填|替)",
            filter_q))
        if strict_evidence_requested:
            filters["strict_evidence"] = True
            filters.setdefault("notices", []).append(
                "已按原文可核实证据筛选指定条件；未标注字段不作为匹配依据。")
        category_aliases = {
            "讲座": ("学术讲座", "讲座", "论坛", "学术", "科研", "沙龙"),
            "竞赛": ("竞赛", "比赛", "大赛", "赛事", "挑战杯"),
            "志愿": ("志愿服务", "志愿公益", "志愿", "公益", "支教"),
            "招新": ("招新",),
            "文体": ("文体", "体育运动", "体育", "运动", "文艺展演",
                     "展演", "演出", "展览", "艺术", "音乐", "舞",
                     "文化体验", "文化", "阅读文化", "摄影"),
            "学术": ("学术讲座", "学术", "科研", "论坛", "讲座"),
            "实践": ("就业实践", "实践", "就业", "实习", "招聘会"),
            "体育运动": ("体育运动", "体育", "运动", "跑步", "健身"),
            "创新创业": ("创新创业", "挑战杯", "创新", "创业", "科创"),
            "阅读文化": ("阅读文化", "阅读", "读书", "书香"),
            "文艺展演": ("文艺展演", "艺术", "展览", "演出", "音乐", "舞"),
            "文化体验": ("文化体验", "非遗", "文化节", "手作"),
            "就业实践": ("就业实践", "就业", "实践", "实习", "招聘会"),
        }
        requested_categories = [key for key, aliases in category_aliases.items()
                                if any(alias in filter_q for alias in aliases)]
        # “最近学校有什么活动或讲座”是广义的活动查询，不应被“讲座”这个
        # 并列词收窄成只查讲座；否则近期讲座已结束时，会把仍可参加的活动一并过滤。
        broad_activity_with_lectures = bool(re.search(
            r"(?:校园|校内)?活动\s*(?:或|和|及|、|/)\s*(?:学术)?(?:讲座|论坛)|"
            r"(?:学术)?(?:讲座|论坛)\s*(?:或|和|及|、|/)\s*(?:校园|校内)?活动",
            filter_q))
        if broad_activity_with_lectures:
            requested_categories = [category for category in requested_categories
                                    if category not in {"讲座", "学术"}]
        explicit_category_filter = bool(re.search(
            r"(?:按|按照|筛选|只看|限定).{0,10}(?:类别|类型|分类|竞赛|比赛|讲座|论坛|文体|体育|志愿|招新)|"
            r"(?:竞赛|比赛|讲座|论坛|文体|体育|志愿服务|学生组织招新).{0,2}(?:类别|类型|活动|项目|赛事|类)",
            filter_q))
        # A named detail lookup may repeat words such as “比赛时间”; do not treat them as an extra category filter.
        if mode == "lookup" and lookup_named_titles and not explicit_category_filter:
            requested_categories = []
        if requested_categories:
            filters["category"] = requested_categories
        level_aliases = {
            "院系级": ("院系级", "院级"),
            "校级": ("校级",),
            "市级": ("市级",),
            "省级": ("省级",),
            "国家级": ("国家级",),
        }
        requested_levels = [level for level, aliases in level_aliases.items()
                            if any(alias in filter_q for alias in aliases)]
        # A request to report a "校级/院级" field names a column; it does not
        # mean the user wants to filter the results to only those two levels.
        level_field_only = bool(re.search(
            r"(?:院系级|院级|校级|市级|省级|国家级)"
            r"(?:或|/|、|和)(?:院系级|院级|校级|市级|省级|国家级)", q)
            and not re.search(r"筛选|只看|限定|按.{0,6}(?:级别|级)", filter_q))
        if level_field_only:
            requested_levels = []
        if requested_levels:
            filters["level"] = requested_levels
        requested_modules = [module for module in _SECOND_CLASSROOM_MODULES
                             if module in filter_q]
        if requested_modules:
            filters["activity_module"] = requested_modules
        known_departments = sorted({department for row in records
                                    for department in _activity_department_labels(row)},
                                   key=len, reverse=True)
        _get_wechat_accounts_cache()
        if _WECHAT_ALL_DEPT_TERMS:
            known_departments = sorted(
                set(known_departments) | set(_WECHAT_ALL_DEPT_TERMS),
                key=len, reverse=True,
            )
        explicit_department_names = [
            value.replace("云南大学", "") for value in re.findall(
                r"[\u4e00-\u9fa5A-Za-z0-9·]{2,12}(?:学院|书院|研究院)", filter_q)
            if value not in {"本学院", "哪些学院", "各学院", "全学院", "所在学院", "自己学院"}
        ]
        raw_matched_departments = list(dict.fromkeys(
            [department for department in known_departments
             if department in filter_q and department not in _GENERIC_SCHOOL_LABELS]
            + [d for d in explicit_department_names if d not in _GENERIC_SCHOOL_LABELS]))
        raw_matched_departments.sort(key=len, reverse=True)
        requested_departments: list[str] = []
        for dept in raw_matched_departments:
            covered = [other for other in requested_departments if dept != other and dept in other]
            if covered:
                remainder = filter_q
                for other in covered:
                    remainder = remainder.replace(other, " ")
                if dept not in remainder:
                    continue
            requested_departments.append(dept)
        department_context_missing = bool(re.search(
            r"本院系|本学院|自己院系|自己学院|所在院系|所在学院", filter_q)
            and not requested_departments)
        if requested_departments:
            filters["department"] = requested_departments
            # 防止院系/组织名称自身所含字样（如「创新创业学院」中的「创新创业」、「体育学院」中的「体育」、
            # 「青年志愿者协会」中的「志愿」、「科研处」中的「科研」）误触发第二课堂模块或类别过滤。
            non_dept_q = filter_q
            for dept in sorted(requested_departments, key=len, reverse=True):
                non_dept_q = non_dept_q.replace(dept, " ")
            if not explicit_category_filter:
                requested_categories = [
                    key for key, aliases in category_aliases.items()
                    if any(alias in non_dept_q for alias in aliases)
                ]
                if broad_activity_with_lectures:
                    requested_categories = [
                        category for category in requested_categories
                        if category not in {"讲座", "学术"}
                    ]
                if requested_categories:
                    filters["category"] = requested_categories
                else:
                    filters.pop("category", None)
            requested_modules = [
                module for module in _SECOND_CLASSROOM_MODULES
                if module in non_dept_q
            ]
            if requested_modules:
                filters["activity_module"] = requested_modules
            else:
                filters.pop("activity_module", None)
        elif department_context_missing:
            filters["department_context_missing"] = True
        time_terms = [term for term in
                      ("周末", "工作日", "周一", "周二", "周三", "周四", "周五",
                       "周六", "周日", "上午", "下午", "晚上", "夜间")
                      if term in filter_q]
        filters["time_filter_requested"] = bool(time_terms)
        if time_terms:
            filters["time"] = time_terms
        format_terms = (["线上线下"] if "线上线下" in filter_q else
                        [term for term in ("线上", "线下") if term in filter_q])
        hybrid_format_requested = bool(re.search(
            r"(?:(?:线上\s*(?:和|与|、|及|或|/|\+)?\s*线下|"
            r"线下\s*(?:和|与|、|及|或|/|\+)?\s*线上).{0,6}"
            r"(?:混合|结合|融合|同步|联动|一体)|"
            r"(?:混合|结合|融合|同步|联动|一体).{0,6}"
            r"(?:线上\s*(?:和|与|、|及|或|/|\+)?\s*线下|"
            r"线下\s*(?:和|与|、|及|或|/|\+)?\s*线上))", filter_q))
        if format_terms:
            filters["format"] = format_terms

        all_tags = {str(tag) for row in records
                    for tag in (row.get("interests") or []) + (row.get("tags") or [])
                    if tag}
        generic_tags = {"校园活动", "校园", "活动", "校园动态", "其他", "其它"}
        interest_synonyms = {
            "跑步": {"跑步", "体育运动", "运动", "健身"},
            "跑步锻炼": {"跑步", "体育运动", "运动", "健身"},
            "健身": {"健身", "体育运动", "运动"},
            "朗读": {"朗读", "诵读"},
            "朗诵": {"朗读", "朗诵", "诵读"},
            "阅读": {"阅读", "阅读文化", "读书", "朗读"},
            "读书会": {"读书会", "读书", "阅读文化", "思想成长"},
        }
        synonym_tags = {tag for phrase, mapped in interest_synonyms.items()
                        if phrase in filter_q for tag in mapped}
        requested_tags = sorted(tag for tag in all_tags
                                if tag not in generic_tags
                                and (tag in filter_q or tag in synonym_tags))
        if broad_activity_with_lectures:
            requested_tags = [tag for tag in requested_tags
                              if not any(term in tag for term in ("讲座", "论坛"))]
        preference_cue = bool(re.search(
            r"喜欢|感兴趣|兴趣爱好|爱好|偏好|热衷|想参加|想尝试", filter_q))
        # “我喜欢跑步和朗读”表达可选兴趣方向，不应被误拆成“只要体育类，
        # 且必须同时带朗读标签”的交集条件。明确按类别筛选时保留类别条件。
        if preference_cue and requested_tags and not explicit_category_filter:
            requested_categories = []
            filters.pop("category", None)
        # A named detail lookup often includes field words such as “讲座时间、
        # 报名状态”. They are questions about the named record, not interest
        # filters; otherwise a row tagged “学术讲座” is incorrectly excluded
        # by the shorter tag “讲座”. Explicit category and preference filters
        # remain available when the user actually asks for them.
        if (mode == "lookup" and lookup_named_titles and not preference_cue
                and not explicit_category_filter):
            requested_tags = []
        if requested_departments:
            requested_tags = [
                tag for tag in requested_tags
                if not any(dept in tag or tag in dept for dept in requested_departments)
            ]
        if requested_tags:
            filters["interests"] = requested_tags

        # 只将目录中的地点值作为可识别地点，避免把问句其他部分误当位置。
        locations = {str(value) for row in records
                     for value in (row.get("campus"), row.get("location"))
                     if value and str(value) not in {"云南大学", "云大", "学校", "校内", "全校", "校区"}}
        requested_locations = sorted((loc for loc in locations if loc in filter_q),
                                     key=len, reverse=True)
        if requested_departments:
            requested_locations = [
                loc for loc in requested_locations
                if not any(dept in loc or loc in dept for dept in requested_departments)
            ]
        strict_campus_filter = any(
            campus in filter_q for campus in ("呈贡校区", "东陆校区"))
        filters["strict_campus_filter"] = strict_campus_filter
        if time_terms:
            calendar_time_terms = {"周末", "工作日", "周一", "周二", "周三",
                                   "周四", "周五", "周六", "周日"}
            daypart_time_terms = {"上午", "下午", "晚上", "夜间"}
            if any(term in calendar_time_terms for term in time_terms):
                filters.setdefault("notices", []).append(
                    "星期/周末条件只列出有可核实日期或排期依据的匹配场次。")
            if any(term in daypart_time_terms for term in time_terms):
                if strict_evidence_requested:
                    filters.setdefault("notices", []).append(
                        "已启用原文证据硬筛选：未标注具体时段或与所选时段冲突的活动均已排除。")
                else:
                    filters.setdefault("notices", []).append(
                        "已排除原文明确与指定时段冲突的活动；原文未给具体时段的相关活动会作为待核实候选显示并注明，不能视为已确认符合。")
        if strict_campus_filter:
            filters.setdefault("notices", []).append(
                "已按指定校区严格筛选；场地未知的线下活动不列为匹配项，线上活动会单独说明。")
        if requested_locations:
            filters["location"] = requested_locations[0]

        availability_date_context = bool(re.search(
            r"(?:(?:20\d{2}\s*年)?\s*\d{1,2}\s*月\s*\d{1,2}\s*(?:日|号)|"
            r"20\d{2}-\d{2}-\d{2})"
            r"[^，。；;]{0,20}(?:有空|空闲|有时间|方便)", filter_q))
        if availability_date_context:
            filters["availability_date_context"] = True

        date_matches = re.findall(r"20\d{2}-\d{2}-\d{2}", filter_q)
        month_matches = list(re.finditer(
            r"(?<!\d)(?:(20\d{2})\s*年)?\s*(\d{1,2})\s*月(?!个)(?:份)?"
            r"(?:\s*(\d{1,2})(?:日|号))?", filter_q))
        year_only_matches = list(re.finditer(
            r"(20\d{2})\s*年(?!\s*\d{1,2}\s*月)", filter_q))
        relative_year_matches = list(re.finditer(
            r"去年|上一年|上年度|今年|本年度|本年|明年|下一年", filter_q))
        date_from = date_to = None

        def year_for_month(match: re.Match[str], year_text: str | None) -> int:
            if year_text:
                return int(year_text)
            nearby_modifiers = [modifier for modifier in relative_year_matches
                                if modifier.end() <= match.start()
                                and match.start() - modifier.end() <= 8]
            if nearby_modifiers:
                modifier = nearby_modifiers[-1].group(0)
                if modifier in {"去年", "上一年", "上年度"}:
                    return today.year - 1
                if modifier in {"明年", "下一年"}:
                    return today.year + 1
                return today.year
            month = int(match.group(2))
            year = today.year
            if month - today.month >= 7:
                year -= 1
            elif today.month - month >= 7:
                year += 1
            return year

        def shift_calendar_month(base: date, offset: int) -> date:
            month_index = base.year * 12 + base.month - 1 + offset
            year, month_zero = divmod(month_index, 12)
            month = month_zero + 1
            next_year = year + (1 if month == 12 else 0)
            next_month = 1 if month == 12 else month + 1
            last_day = (date(next_year, next_month, 1) - timedelta(days=1)).day
            return date(year, month, min(base.day, last_day))

        def month_count(value: str) -> int:
            if value.isdigit():
                return int(value)
            numerals = {"零": 0, "〇": 0, "一": 1, "二": 2, "两": 2,
                        "三": 3, "四": 4, "五": 5, "六": 6, "七": 7,
                        "八": 8, "九": 9}
            units = {"十": 10, "百": 100, "千": 1000,
                     "万": 10_000, "亿": 100_000_000}
            if not value or any(char not in numerals and char not in units
                                for char in value):
                return 0
            if not any(char in units for char in value):
                if len(value) == 1:
                    return numerals[value]
                return int("".join(str(numerals[char]) for char in value))

            total = current = 0
            previous_unit = 10_000
            for char in value:
                if char in numerals:
                    current = numerals[char]
                    continue
                unit = units[char]
                if unit >= previous_unit:
                    return 0
                total += (current or 1) * unit
                current = 0
                previous_unit = unit
            if value[-1] in {"零", "〇"}:
                return 0
            return total + current

        def bounded_day_count(value: str) -> int | None:
            if value.isdigit():
                normalized = value.lstrip("0") or "0"
                if len(normalized) > 3:
                    return None
                return int(normalized)
            if len(value) > 12:
                return None
            return month_count(value)

        day_count_pattern = r"(?:\d+|[零〇一二两三四五六七八九十百千万亿]+)"
        relative_week_prefix = (
            r"(?:上上个|上上|上个|上|本|这个|这|下下个|下下|下个|下)"
        )
        relative_week_units = r"(?:星期|礼拜|周)"
        relative_week_offsets = {
            "上上个": -2, "上上": -2, "上个": -1, "上": -1,
            "本": 0, "这个": 0, "这": 0,
            "下下个": 2, "下下": 2, "下个": 1, "下": 1,
        }

        if date_matches:
            try:
                parsed_dates = sorted(date.fromisoformat(value) for value in date_matches)
                date_from, date_to = parsed_dates[0], parsed_dates[-1]
            except ValueError:
                raise ToolError("请用 YYYY-MM-DD 格式提供活动日期")
        elif year_only_matches and not month_matches:
            years = [int(match.group(1)) for match in year_only_matches]
            date_from, date_to = date(min(years), 1, 1), date(max(years), 12, 31)
        elif relative_year_matches and not month_matches:
            offsets = []
            for match in relative_year_matches:
                if match.group(0) in {"去年", "上一年", "上年度"}:
                    offsets.append(-1)
                elif match.group(0) in {"明年", "下一年"}:
                    offsets.append(1)
                else:
                    offsets.append(0)
            years = [today.year + offset for offset in offsets]
            date_from, date_to = date(min(years), 1, 1), date(max(years), 12, 31)
        elif (relative_month := re.search(
                r"本月|这个月|当月|下个月|下月|上个月|上月", filter_q)) and not month_matches:
            relative = relative_month.group(0)
            if relative in {"本月", "这个月", "当月"}:
                year, month = today.year, today.month
            elif relative in {"下个月", "下月"}:
                year = today.year + (1 if today.month == 12 else 0)
                month = 1 if today.month == 12 else today.month + 1
            else:
                year = today.year - (1 if today.month == 1 else 0)
                month = 12 if today.month == 1 else today.month - 1
            relative_day = re.search(
                r"(?:本月|这个月|当月|下个月|下月|上个月|上月)\s*"
                r"(\d{1,2})(?:日|号)", filter_q)
            try:
                if relative_day:
                    date_from = date_to = date(year, month, int(relative_day.group(1)))
                else:
                    date_from = date(year, month, 1)
                    next_year = year + (1 if month == 12 else 0)
                    next_month = 1 if month == 12 else month + 1
                    date_to = date(next_year, next_month, 1) - timedelta(days=1)
            except ValueError as exc:
                raise ToolError("请提供有效的月份和日期") from exc
        elif month_matches:
            parsed_ranges = []
            try:
                for match in month_matches:
                    year_text, month_text, day_text = match.groups()
                    month = int(month_text)
                    year = year_for_month(match, year_text)
                    if day_text:
                        event_date = date(year, month, int(day_text))
                        parsed_ranges.append((event_date, event_date))
                    else:
                        start = date(year, month, 1)
                        next_year = year + (1 if month == 12 else 0)
                        next_month = 1 if month == 12 else month + 1
                        end = date(next_year, next_month, 1) - timedelta(days=1)
                        parsed_ranges.append((start, end))
                date_from = min(start for start, _ in parsed_ranges)
                date_to = max(end for _, end in parsed_ranges)
            except ValueError as exc:
                raise ToolError("请提供有效的月份和日期") from exc
        elif (weekend := re.search(
                rf"(?:(?P<prefix>{relative_week_prefix})"
                rf"{relative_week_units}(?:的)?(?:末|周末)|周末)",
                filter_q)):
            prefix = weekend.group("prefix")
            week_offset = relative_week_offsets.get(prefix, 0)
            week_start = today - timedelta(days=today.weekday())
            date_from = week_start + timedelta(days=7 * week_offset + 5)
            date_to = date_from + timedelta(days=1)
        elif (week_day := re.search(
                rf"(?P<prefix>{relative_week_prefix}){relative_week_units}"
                r"(?:的)?\s*(?:(?:星期|礼拜|周)\s*)?"
                r"(?P<weekday>[一二三四五六日天])", filter_q)):
            offsets = {"一": 0, "二": 1, "三": 2, "四": 3,
                       "五": 4, "六": 5, "日": 6, "天": 6}
            week_start = today - timedelta(days=today.weekday())
            week_start += timedelta(
                days=7 * relative_week_offsets[week_day.group("prefix")])
            date_from = date_to = week_start + timedelta(
                days=offsets[week_day.group("weekday")])
        elif (week_phrase := re.search(
                rf"(?P<prefix>{relative_week_prefix}){relative_week_units}",
                filter_q)):
            date_from = today - timedelta(days=today.weekday())
            date_from += timedelta(
                days=7 * relative_week_offsets[week_phrase.group("prefix")])
            date_to = date_from + timedelta(days=6)
        elif re.search(r"(?:过去(?:的)?|最近|近)\s*(?:两|二)\s*周", filter_q):
            date_from, date_to = today - timedelta(days=13), today
        elif re.search(r"(?:过去(?:的)?|最近|近)\s*一\s*周", filter_q):
            date_from, date_to = today - timedelta(days=6), today
        elif re.search(
                r"(?:(?:未来|接下来|今后)(?:的)?\s*(?:两|二)\s*周|"
                r"(?:两|二)\s*周(?:内|以内|之内))", filter_q):
            date_from, date_to = today, today + timedelta(days=13)
        elif re.search(
                r"(?:(?:未来|接下来|今后)(?:的)?\s*一\s*周|"
                r"一\s*周(?:内|以内|之内))", filter_q):
            date_from, date_to = today, today + timedelta(days=6)
        elif (past_days := re.search(
                r"(?:过去(?:的)?|最近|近)\s*"
                + f"({day_count_pattern})"
                r"\s*天(?:以内|之内|内)?", filter_q)):
            count = bounded_day_count(past_days.group(1))
            if count is None or count < 1 or count > 366:
                raise ToolError("请提供有效的过去天数（1–366）")
            date_from, date_to = today - timedelta(days=count - 1), today
        elif (future_days := re.search(
                r"(?:(?:未来|接下来|今后)(?:的)?\s*"
                + f"({day_count_pattern})\\s*天(?:内|中)?|"
                + f"({day_count_pattern})\\s*天"
                r"(?:内|以内|之内))", filter_q)):
            count = bounded_day_count(
                future_days.group(1) or future_days.group(2))
            if count is None or count < 1 or count > 366:
                raise ToolError("请提供有效的未来天数（1–366）")
            date_from, date_to = today, today + timedelta(days=count - 1)
        elif (past_months := re.search(
                r"(?:过去(?:的)?|近|最近)\s*"
                r"(\d{1,2}|十[一二]?|[一二两三四五六七八九])"
                r"\s*个?月", filter_q)):
            count = month_count(past_months.group(1))
            if count < 1:
                raise ToolError("请提供有效的月份范围")
            try:
                date_from, date_to = shift_calendar_month(today, -count), today
            except ValueError as exc:
                raise ToolError("请提供有效的月份范围") from exc
        elif (future_months := re.search(
                r"(?:(?:未来|接下来|今后)(?:的)?\s*"
                r"(\d{1,2}|十[一二]?|[一二两三四五六七八九])\s*个?月(?:内|中)?|"
                r"(\d{1,2}|十[一二]?|[一二两三四五六七八九])\s*个?月"
                r"(?:内|以内|之内))", filter_q)):
            count = month_count(future_months.group(1) or future_months.group(2))
            if count < 1:
                raise ToolError("请提供有效的月份范围")
            try:
                date_from, date_to = today, shift_calendar_month(today, count)
            except ValueError as exc:
                raise ToolError("请提供有效的月份范围") from exc
        elif re.search(r"上周", filter_q):
            date_from = today - timedelta(days=today.weekday() + 7)
            date_to = date_from + timedelta(days=6)
        elif re.search(r"昨天|昨日", filter_q):
            date_from = date_to = today - timedelta(days=1)
        elif "后天" in filter_q:
            date_from = date_to = today + timedelta(days=2)
        elif "明天" in filter_q or "明日" in filter_q:
            date_from = date_to = today + timedelta(days=1)
        elif "今天" in filter_q or "今日" in filter_q:
            date_from = date_to = today
        general_date_from, general_date_to = date_from, date_to
        signup_context = re.search(
            r"(?P<label>报名截止(?:时间|日期)?|报名时间|报名日期|报名期间|报名窗口)"
            r"\s*(?:为|是|[:：])?\s*(?P<value>[^，。；;]{0,48})", filter_q)
        event_context = re.search(
            r"(?P<label>活动开始时间|活动时间|活动日期|活动期间|"
            r"举办时间|举行时间|开展时间)\s*(?:为|是|[:：])?\s*"
            r"(?P<value>[^，。；;]{0,48})", filter_q)
        signup_dates = (_activity_query_dates(signup_context.group("value"), today)
                        if signup_context else [])
        event_dates = (_activity_query_dates(event_context.group("value"), today)
                       if event_context else [])
        if signup_context:
            if not signup_dates and not event_context and general_date_from:
                signup_dates = [general_date_from, general_date_to or general_date_from]
            if signup_dates:
                filters["signup_from"] = min(signup_dates).isoformat()
                filters["signup_to"] = max(signup_dates).isoformat()
                filters["signup_range_kind"] = (
                    "deadline" if "截止" in signup_context.group("label") else "window")
            if not event_context:
                # 明确的报名日期不能被误当成活动举办日期。
                date_from = date_to = None
        if event_context:
            if event_dates:
                date_from, date_to = min(event_dates), max(event_dates)
            elif signup_context:
                date_from = date_to = None
        if date_from:
            filters["date_from"] = date_from.isoformat()
            filters["date_to"] = date_to.isoformat() if date_to else None
        require_open = bool(re.search(
            r"还可报名|可以报名|可报名|报名中|正在报名|尚未截止|未截止", filter_q))
        if require_open:
            filters["registration_status"] = "open"
        availability_requested = bool(re.search(
            r"(?:(?:目前|当前|现在|现阶段)?(?:仍然?|还)?"
            r"(?:可以参与|可以参加|可参与|可参加|能参与|能参加|可报名)"
            r"|(?:仍在|还在|正在)报名)", filter_q))
        if availability_requested:
            filters["availability_requested"] = True
        status_excluded = bool(re.search(
            r"(?:不要|不含|排除|不列入|剔除).{0,12}(?:已结束|报名已截止|已截止|无法确认|未知)",
            filter_q))
        status_filter_requested = bool(not status_excluded and (
            re.search(r"(?:只看|筛选|按.{0,3}状态|状态(?:为|是|[:：])|处于|列出|有哪些)"
                      r".{0,16}(?:规划中|计划中|报名中|等待中|待开始|报名结束待活动开始|进行中|已结束|报名已截止)",
                      filter_q)
            or re.search(r"(?:规划中|计划中|报名中|等待中|待开始|报名结束待活动开始|进行中|已结束|报名已截止)"
                         r"(?:的)?(?:校园)?活动", filter_q)))
        requested_activity_status = None
        if status_filter_requested:
            if re.search(r"规划中|计划中", filter_q):
                requested_activity_status = "planned"
            elif re.search(r"等待中|待开始|报名结束待活动开始", filter_q):
                requested_activity_status = "waiting"
            elif re.search(r"进行中|正在进行", filter_q):
                requested_activity_status = "ongoing"
            elif re.search(r"报名中|正在报名|可报名", filter_q):
                requested_activity_status = "registration_open"
            elif re.search(r"已结束", filter_q):
                requested_activity_status = "ended"
            if requested_activity_status:
                filters["activity_status"] = requested_activity_status
            elif re.search(r"报名已截止|已截止|截止报名|报名结束", filter_q):
                filters["registration_status"] = "closed"
        credit_filter_requested = bool(mode != "lookup" and re.search(
            r"(?:有|只看|筛选|寻找|找|推荐|列出|哪些|可获得|能获得|记入|计入)"
            r"[^，。？?]{0,8}(?:(?:第二课堂|二课)?(?:学分|积分))|"
            r"(?:学分|积分)(?:奖励|活动|机会|认定)|带学分", filter_q))
        if credit_filter_requested:
            filters["credit_reward"] = True
        if mode == "lookup" and re.search(r"学分|积分", filter_q):
            filters["credit_detail_requested"] = True
        if re.search(r"热度|热门|最热|人气|最受欢迎|点击量", filter_q):
            filters["sort_by"] = "popular"
        elif re.search(r"最新发布|按最新|最新活动|最新的活动|最新优先|按发布时间", filter_q):
            filters["sort_by"] = "latest"
        elif re.search(
                r"按(?:活动)?(?:最早)?(?:开始)?(?:时间|日期)"
                r"(?:(?:从|由)早到晚|升序|先后|顺序)?(?:排序|排列)|"
                r"按日期(?:先后|顺序)排序", filter_q):
            filters["sort_by"] = "start_time"
        notices: list[str] = list(filters.get("notices") or [])
        historical_intent = bool(re.search(
            r"历史|往期|过往|往届|过去|此前|之前|以前|往年|去年|上周|昨天|昨日|已结束|已截止",
            filter_q))
        default_recommendation_window_end: date | None = None
        if (mode == "recommend" and (not date_from or availability_date_context)
                and not filters.get("signup_from") and not historical_intent
                and filters.get("activity_status") != "ended"
                and filters.get("registration_status") != "closed"):
            default_recommendation_window_end = today + timedelta(days=30)
            if availability_date_context and date_from:
                notices.append(
                    f"已将{date_from.isoformat()}作为你提供的可用日期；"
                    f"推荐范围仍截至{default_recommendation_window_end.isoformat()}，"
                    "星期条件只按可核实排期筛选；已知时段冲突的活动排除，未注明具体时段的相关活动作为待核实候选并明确提示。")
            else:
                notices.append(
                    f"未指定日期范围，默认推荐{today.isoformat()}至"
                    f"{default_recommendation_window_end.isoformat()}内可参与的活动；"
                    "明确进行中或长期有效的活动另按其状态保留。")
        activity_rows = [row for row in records if row.get("kind") == "activity"]
        if department_context_missing:
            notices.append("要筛选“本院系”活动，需要提供具体学院名称；本次没有可用的学院信息。")
        if credit_filter_requested and not any(
                row.get(key) not in (None, "")
                for row in activity_rows
                for key in ("credit_reward", "credit_value", "credit_note")):
            notices.append("本地目录尚未录入学分或第二课堂积分字段，无法据此筛选；这不代表学校没有相关活动。")
        if requested_modules and not any(row.get("activity_module") for row in activity_rows):
            notices.append("本地公众号活动尚未逐条标注第二课堂模块，无法核验该模块下的完整活动清单。")
        if activity_rows:
            coverage_checks: list[tuple[str, Any]] = []
            if requested_categories:
                coverage_checks.append((
                    "活动类型",
                    lambda row: bool(row.get("category") or row.get("tags")
                                     or row.get("interests"))))
            if requested_levels:
                coverage_checks.append(("活动级别", lambda row: bool(row.get("level"))))
            if requested_departments:
                coverage_checks.append((
                    "院系",
                    lambda row: bool(_activity_department_labels(row))))
            if requested_modules:
                coverage_checks.append((
                    "第二课堂模块",
                    lambda row: bool(row.get("activity_module"))))
            if credit_filter_requested:
                coverage_checks.append((
                    "学分/积分",
                    lambda row: any(row.get(key) not in (None, "")
                                    for key in ("credit_reward", "credit_value",
                                                "credit_note"))))
            if filters.get("activity_status"):
                coverage_checks.append((
                    "活动状态",
                    lambda row: row.get("activity_status") != "unknown"))
            elif require_open or filters.get("registration_status"):
                coverage_checks.append((
                    "报名状态",
                    lambda row: row.get("registration_status") != "unknown"))
            if (date_from or date_to) and mode != "highlights":
                coverage_checks.append((
                    "活动日期",
                    _has_activity_date))
            if filters.get("signup_from"):
                if filters.get("signup_range_kind") == "deadline":
                    coverage_checks.append((
                        "报名截止日期",
                        lambda row: bool(row.get("signup_deadline"))))
                else:
                    coverage_checks.append((
                        "报名起止日期",
                        lambda row: bool(row.get("signup_start_date")
                                         and row.get("signup_deadline"))))
            if requested_locations:
                coverage_checks.append((
                    "活动地点",
                    lambda row: bool(row.get("location") or row.get("campus"))))
            if time_terms:
                coverage_checks.append((
                    "活动时段",
                    lambda row: bool(row.get("time_text") or row.get("time_slots"))))
            if format_terms:
                coverage_checks.append(("活动形式", lambda row: bool(row.get("format"))))
            if filters.get("sort_by") == "popular":
                coverage_checks.append((
                    "活动热度", lambda row: _activity_popularity(row) is not None))

            incomplete_fields = []
            total_activities = len(activity_rows)
            for label, has_field in coverage_checks:
                known_count = sum(bool(has_field(row)) for row in activity_rows)
                if known_count < total_activities:
                    # 模块/学分/热度完全缺失时已有专门提示，避免重复说明。
                    if known_count == 0 and label in {
                            "第二课堂模块", "学分/积分", "活动热度"}:
                        continue
                    incomplete_fields.append(f"{label} {known_count}/{total_activities}")
            if incomplete_fields:
                notices.append(
                    "筛选字段覆盖不完整（" + "、".join(incomplete_fields)
                    + "）。本次结果只反映已标注字段的匹配项；未标注记录无法判断是否符合。")
        if notices:
            filters["notices"] = notices
        completeness_requested = bool(re.search(
            r"尽(?:可能|量)(?:地)?(?:完整|全面|列全)|不限条数|全量|"
            r"(?:所有|全部)(?:校园)?活动|列出(?:所有|全部)",
            filter_q))
        filters["completeness_requested"] = completeness_requested
        filters["detailed_list"] = bool(completeness_requested or re.search(
            r"所有|全部|清单|列出|逐条|每条|发布时间|活动时间|活动形式|类别|校级|院级|报名状态|简要介绍",
            filter_q))
        explicit_result_limit = re.search(
            r"(?:最多|至多|不超过|不多于)\s*(?:(?:只|仅)?(?:展示|列出|列|返回|推荐|给出|提供|给我))?\s*(?:只|仅)?\s*(\d{1,3})\s*(?:条|项|篇|个)|"
            r"(?:展示|列出|返回|推荐)\s*(?:前|最多|至多)\s*(\d{1,3})\s*(?:条|项|篇|个)",
            filter_q)
        if explicit_result_limit:
            requested_limit = next(
                (int(value) for value in explicit_result_limit.groups() if value),
                0)
            filters["requested_result_limit"] = min(requested_limit, 100)
            filters["detailed_list"] = True
        if completeness_requested:
            completeness_notice = (
                "以下仅列出本地活动目录中当前可检索到的匹配记录；目录覆盖范围和更新时效有限，"
                "未列出或未命中不代表活动不存在。")
            filters.setdefault("notices", []).append(completeness_notice)
        category_section_terms = (
            ("竞赛", "比赛", "赛事", "挑战杯"),
            ("讲座", "讲坛", "论坛", "学术"),
            ("文体", "体育", "运动", "文艺", "展演", "音乐"),
            ("志愿", "公益", "支教"),
            ("招新", "学生组织", "学生会", "社团"),
        )
        matched_sections = sum(
            any(term in q for term in terms) for terms in category_section_terms
        )
        category_group_request = bool(
            re.search(r"(?:按|按照).{0,12}(?:类别|类型)|"
                      r"(?:活动|项目).{0,4}(?:分类|分组)|"
                      r"(?:分类|分组).{0,6}(?:展示|列出|整理)", q)
            and not re.search(r"按.{0,8}(?:时间|日期|地点|时段)", q)
        )
        filters["group_by_category"] = bool(
            filters["detailed_list"] and (
                category_group_request or matched_sections >= 3
            )
        )
        if mode == "highlights":
            undated_highlights = sum(
                row.get("kind") == "highlight" and not row.get("published_at")
                for row in records)
            if undated_highlights:
                filters.setdefault("notices", []).append(
                    f"目录中有{undated_highlights}条亮点缺少可核实的发布时间，"
                    "无法纳入本次日期筛选。")

        selected: list[dict[str, Any]] = []
        for row in records:
            current_day_event_time_unknown = False
            if mode == "highlights":
                if row["kind"] != "highlight":
                    continue
            elif row["kind"] != "activity":
                continue

            if mode == "recommend":
                # 明确结束的活动不推荐。目标助手也会展示近期公众号招新等
                # 日期未写全的记录，因此这类记录需有报名中状态，或被目标
                # 查询样例明确列为推荐候选，并且最近仍有来源记录。
                end_date = parse_date(row.get("end_date"), "end_date", row["activity_id"])
                requested_status = filters.get("activity_status")
                historical_filter = bool(
                    filters.get("date_from") or filters.get("signup_from")
                    or requested_status == "ended"
                    or filters.get("registration_status") == "closed")
                signup_deadline = parse_date(
                    row.get("signup_deadline"), "signup_deadline", row["activity_id"])
                deadline_passed = bool(signup_deadline and signup_deadline < today)
                if deadline_passed and (availability_requested or not historical_filter):
                    continue
                if end_date and end_date < today and not historical_filter:
                    continue
                lifecycle = row.get("activity_status", "unknown")
                if not historical_intent:
                    occurrence_dates_for_today = [
                        parse_date(value, "occurrence_dates", row["activity_id"],
                                   required=True)
                        for value in row.get("occurrence_dates") or []
                    ]
                    event_start_for_today = parse_date(
                        row.get("start_date"), "start_date", row["activity_id"])
                    event_end_for_today = parse_date(
                        row.get("end_date"), "end_date", row["activity_id"])
                    single_day_today = bool(
                        (len(set(occurrence_dates_for_today)) == 1
                         and occurrence_dates_for_today[0] == today)
                        or (not occurrence_dates_for_today
                            and event_start_for_today == today
                            and event_end_for_today in (None, today))
                    )
                    if (single_day_today
                            and not row.get("recommend_without_end_date")):
                        event_start_clock = _activity_start_time_on(row, today)
                        if event_start_clock is None:
                            current_day_event_time_unknown = True
                        elif datetime.combine(
                                today, event_start_clock,
                                tzinfo=SHANGHAI_TIMEZONE) <= now:
                            continue
                if availability_requested and (
                        lifecycle == "ended"
                        or (end_date and end_date < today)
                        or row["registration_status"] == "closed"):
                    continue
                if lifecycle == "ended" and not historical_filter:
                    continue
                allow_explicit_status_query = bool(
                    requested_status in {"planned", "waiting", "ended"}
                    or historical_filter)
                if row["registration_status"] == "closed" and not allow_explicit_status_query:
                    continue
                if not end_date:
                    verified = parse_date(row.get("verified_at"), "verified_at",
                                          row["activity_id"])
                    published = parse_date(row.get("published_at"), "published_at",
                                           row["activity_id"])
                    fresh_date = published or verified
                    if (row.get("recommend_without_end_date")
                            and filters.get("detailed_list")
                            and row["registration_status"] != "open"
                            and not allow_explicit_status_query):
                        continue
                    if (row["registration_status"] != "open"
                            and not row.get("recommend_without_end_date")
                            and not allow_explicit_status_query
                            and not (filters.get("activity_status") == "ongoing"
                                     and lifecycle == "ongoing")):
                        continue
                    if not fresh_date or fresh_date < today - timedelta(days=90):
                        continue
                    start_for_status = parse_date(row.get("start_date"), "start_date",
                                                  row["activity_id"])
                    if (start_for_status and start_for_status < today
                            and lifecycle != "ongoing" and not historical_filter):
                        # 开始日期已过且没有结束日期；除非原文明确仍在进行，否则不猜测可参加。
                        continue
                if default_recommendation_window_end:
                    occurrence_dates = [
                        parse_date(value, "occurrence_dates", row["activity_id"],
                                   required=True)
                        for value in row.get("occurrence_dates") or []
                    ]
                    event_start = parse_date(row.get("start_date"), "start_date",
                                             row["activity_id"])
                    event_end = parse_date(row.get("end_date"), "end_date",
                                           row["activity_id"])
                    has_event_date = bool(occurrence_dates or event_start or event_end)
                    ongoing_now = bool(
                        lifecycle == "ongoing" and (not event_end or event_end >= today))
                    long_term = bool(row.get("recommend_without_end_date"))
                    if occurrence_dates:
                        future_occurrences = [value for value in occurrence_dates
                                              if value >= today]
                        event_in_window = any(
                            value <= default_recommendation_window_end
                            for value in future_occurrences)
                        event_still_ahead = bool(future_occurrences)
                    else:
                        event_window_start = event_start or event_end
                        event_window_end = event_end or event_start
                        event_still_ahead = bool(
                            event_window_end and event_window_end >= today)
                        event_in_window = bool(
                            event_window_start and event_window_end
                            and event_window_start <= default_recommendation_window_end
                            and event_window_end >= today)
                    signup_action_in_window = bool(
                        has_event_date and event_still_ahead and signup_deadline
                        and today <= signup_deadline <= default_recommendation_window_end)
                    if not (event_in_window or signup_action_in_window
                            or ongoing_now or long_term):
                        continue
            if mode == "highlights":
                published = parse_date(row.get("published_at"), "published_at",
                                       row["activity_id"])
                if not published:
                    continue
                if not (date_from or date_to) and published < today - timedelta(days=90):
                    continue
                if date_from and published < date_from:
                    continue
                if date_to and published > date_to:
                    continue
            elif mode != "highlights" and date_from and date_to:
                start = parse_date(row.get("start_date"), "start_date", row["activity_id"])
                end = parse_date(row.get("end_date"), "end_date", row["activity_id"])
                occurrence_dates = [
                    parse_date(value, "occurrence_dates", row["activity_id"],
                               required=True)
                    for value in row.get("occurrence_dates") or []
                ]
                if occurrence_dates:
                    if not any(date_from <= occurrence <= date_to
                               for occurrence in occurrence_dates):
                        continue
                elif not start and not end:
                    continue
                elif end and end < date_from or start and start > date_to:
                    continue
                elif start and start < date_from and not end:
                    continue

            tags = [str(v) for v in
                    [row.get("category"), *(row.get("interests") or []),
                     *(row.get("tags") or [])] if v]
            if requested_categories and not any(
                    alias in " ".join(tags)
                    for key in requested_categories for alias in category_aliases[key]):
                continue
            if requested_levels and not any(
                    any(alias in str(row.get("level") or "")
                        for alias in level_aliases[level])
                    for level in requested_levels):
                continue
            if requested_modules and not any(
                    module in str(row.get("activity_module") or "")
                    for module in requested_modules):
                continue
            if requested_departments and not any(
                    department in _activity_department_labels(row)
                    for department in requested_departments):
                continue
            if department_context_missing:
                continue
            if credit_filter_requested and not _has_credit_evidence(row):
                continue
            requested_lifecycle = filters.get("activity_status")
            if requested_lifecycle and row.get("activity_status") != requested_lifecycle:
                continue
            requested_registration = filters.get("registration_status")
            if requested_registration and row.get("registration_status") != requested_registration:
                continue
            signup_from_text = filters.get("signup_from")
            signup_to_text = filters.get("signup_to")
            if signup_from_text and signup_to_text:
                signup_from = parse_date(signup_from_text, "报名日期范围起点",
                                         row["activity_id"], required=True)
                signup_to = parse_date(signup_to_text, "报名日期范围终点",
                                       row["activity_id"], required=True)
                signup_start = parse_date(row.get("signup_start_date"),
                                          "signup_start_date", row["activity_id"])
                signup_deadline = parse_date(row.get("signup_deadline"),
                                             "signup_deadline", row["activity_id"])
                if filters.get("signup_range_kind") == "deadline":
                    if not signup_deadline or not signup_from <= signup_deadline <= signup_to:
                        continue
                elif (not signup_start or not signup_deadline
                      or signup_deadline < signup_from or signup_start > signup_to):
                    continue
            if requested_tags and not any(tag in tags for tag in requested_tags):
                continue
            match_caveats: list[str] = []
            if current_day_event_time_unknown:
                match_caveats.append("原文没有可判定的今天单场活动开始时刻，无法确认是否尚未开始")
            row_format = str(row.get("format") or "")
            location_match = False
            if requested_locations:
                requested_location = requested_locations[0]
                campus_text = str(row.get("campus") or "")
                location_text = str(row.get("location") or "")
                # 报名入口所在校区不能证明实际活动场地也在该校区。
                location_for_match = location_text
                if re.search(r"报名入口|报名二维码|扫码报名", location_for_match):
                    location_for_match = re.split(
                        r"报名入口|报名二维码|扫码报名", location_for_match, maxsplit=1)[0]
                location_match = (requested_location in campus_text
                                  or requested_location in location_for_match)
                other_known_campuses = [campus for campus in
                                        ("呈贡校区", "东陆校区")
                                        if campus in campus_text or campus in location_for_match]
                if not location_match and "线上" in row_format:
                    if strict_evidence_requested and strict_campus_filter:
                        continue
                    match_caveats.append(
                        f"活动形式为线上，可在{requested_location}参与；原文未标线下场地")
                elif not location_match and other_known_campuses:
                    continue
                elif not location_match and (strict_campus_filter or strict_evidence_requested):
                    continue
                elif not location_match:
                    match_caveats.append(
                        f"原文未说明活动是否在{requested_location}校区，地点适配尚未核实")
            time_text = str(row.get("time_text") or "")
            # 目标页面偶尔补充原文文字层未显示的排期。这些观察可在详情中
            # 展示，但不能当作已核验时间参与硬筛选。
            if re.search(r"未独立核验|未从文字层核验|未在原文.{0,8}核实", time_text):
                time_text = re.split(r"[；;]", time_text, maxsplit=1)[0]
            schedule_texts = [time_text, *(row.get("time_slots") or [])]
            schedule_parts: list[str] = []
            for schedule_value in schedule_texts:
                if not schedule_value:
                    continue
                # 报名、征集、投稿和提交截止时间不能充当活动时段证据。
                cleaned_schedule = re.sub(
                    r"(?:报名(?:起止|开始|截止)?(?:时间|日期|期|范围)?|"
                    r"截止(?:报名)?(?:时间|日期)|征集(?:起止|截止)?时间|"
                    r"投稿(?:起止|截止)?时间|提交截止(?:时间|日期)?|"
                    r"网上报名时间|网报时间|预约时间)\s*[:：]?\s*[^；;\n。]*",
                    "",
                    str(schedule_value),
                    flags=re.IGNORECASE,
                )
                schedule_parts.append(cleaned_schedule)
            row_time = " ".join(schedule_parts)
            weekday_terms = {"周一", "周二", "周三", "周四", "周五", "周六", "周日"}
            requested_weekdays = [term for term in time_terms if term in weekday_terms]
            period_terms = [term for term in time_terms
                            if term in {"上午", "下午", "晚上", "夜间"}]
            calendar_terms = [term for term in time_terms
                              if term in {"周末", "工作日"}]
            event_start = parse_date(row.get("start_date"), "start_date", row["activity_id"])
            event_end = parse_date(row.get("end_date"), "end_date", row["activity_id"])
            known_weekdays = [term for term in weekday_terms if term in row_time]
            weekday_numbers = {"一": 0, "二": 1, "三": 2, "四": 3,
                               "五": 4, "六": 5, "日": 6, "天": 6}
            weekday_names = ("周一", "周二", "周三", "周四", "周五", "周六", "周日")
            for match in re.finditer(
                    r"周([一二三四五六日天])\s*(?:至|到|[-—])\s*周?([一二三四五六日天])",
                    row_time):
                first = weekday_numbers[match.group(1)]
                last = weekday_numbers[match.group(2)]
                if first <= last:
                    known_weekdays.extend(weekday_names[first:last + 1])
            if "每天" in row_time or "每日" in row_time:
                known_weekdays.extend(weekday_names)
            # 仅对明确的单日活动从日期计算星期；活动日期范围不代表每天都有场次。
            if event_start and event_end and event_start == event_end:
                known_weekdays.append(weekday_names[event_start.weekday()])
            for occurrence_text in row.get("occurrence_dates") or []:
                occurrence = parse_date(occurrence_text, "occurrence_dates",
                                        row["activity_id"], required=True)
                if occurrence:
                    known_weekdays.append(weekday_names[occurrence.weekday()])
            known_weekdays = list(dict.fromkeys(known_weekdays))
            match_caveats = list(match_caveats)
            if requested_weekdays and not any(term in known_weekdays
                                              for term in requested_weekdays):
                continue
            if calendar_terms:
                calendar_match = any(term in row_time for term in calendar_terms)
                if not calendar_match and event_start and event_end and event_start == event_end:
                    is_weekend = event_start.weekday() >= 5
                    calendar_match = any((term == "周末") == is_weekend
                                         for term in calendar_terms)
                if not calendar_match:
                    if known_weekdays:
                        calendar_match = any(
                            (term == "周末") == (day in {"周六", "周日"})
                            for term in calendar_terms for day in known_weekdays)
                        if not calendar_match:
                            continue
                    else:
                        continue
            period_aliases = {"晚上": ("晚上", "夜间"), "夜间": ("夜间", "晚上")}
            known_periods = {period for period in ("上午", "下午", "晚上", "夜间")
                             if period in row_time}
            known_hours = [int(match.group(1)) for match in re.finditer(
                r"(?<!\d)(\d{1,2})(?::|：|时)(?:\d{1,2})?", row_time)
                           if int(match.group(1)) < 24]
            for hour in known_hours:
                if 5 <= hour < 12:
                    known_periods.add("上午")
                elif 12 <= hour < 18:
                    known_periods.add("下午")
                elif 18 <= hour < 24:
                    known_periods.add("晚上")
                    if hour >= 21:
                        known_periods.add("夜间")
                elif hour < 5:
                    known_periods.update(("晚上", "夜间"))
            if period_terms:
                period_match = all(
                    any(alias in known_periods
                        for alias in period_aliases.get(term, (term,)))
                    for term in period_terms)
                if known_periods and not period_match:
                    continue
                if not known_periods:
                    if strict_evidence_requested:
                        continue
                    match_caveats.append(
                        "原文未给出可核实的活动时段，无法确认是否符合"
                        + "、".join(period_terms))
            if format_terms:
                if format_terms == ["线上线下"]:
                    has_online = "线上" in row_format
                    has_offline = "线下" in row_format
                    if hybrid_format_requested and not (has_online and has_offline):
                        continue
                    if not hybrid_format_requested and not (has_online or has_offline):
                        continue
                elif hybrid_format_requested:
                    if not all(term in row_format for term in format_terms):
                        continue
                elif not any(term in row_format for term in format_terms):
                    continue
            if require_open and row["registration_status"] != "open":
                continue
            # 查询明确点名活动时按标题收窄；一般推荐句不会被「活动」二字误过滤。
            if mode == "lookup" and lookup_named_titles:
                if row["title"] not in lookup_named_titles:
                    continue
            reasons: list[str] = []
            if requested_tags:
                reasons.append("匹配兴趣：" + "、".join(
                    tag for tag in requested_tags if tag in tags))
            if requested_categories:
                reasons.append("匹配活动类型：" + "、".join(requested_categories))
            if requested_levels:
                reasons.append("级别符合：" + "、".join(requested_levels))
            if time_terms and not any("原文未给出" in caveat
                                      for caveat in match_caveats):
                reasons.append("时段符合：" + "、".join(time_terms))
            if requested_locations:
                if location_match:
                    reasons.append("地点符合：" + requested_locations[0])
                elif "线上" in row_format:
                    reasons.append("线上参与，不受校区限制")
            if format_terms:
                format_description = (
                    "线上线下混合" if hybrid_format_requested
                    else "、".join(format_terms))
                reasons.append("形式符合：" + format_description)
            if not reasons:
                reasons.append("按活动日期与报名状态筛选")
            selected.append({**row, "match_reasons": reasons,
                              "match_caveats": list(dict.fromkeys(match_caveats))})

        if mode != "highlights":
            unique: list[dict[str, Any]] = []
            detail_fields = (
                "summary", "start_date", "end_date", "occurrence_dates",
                "time_text", "time_slots",
                "location", "campus", "format", "level", "speaker", "audience",
                "department", "activity_module", "activity_status",
                "registration_method", "signup_start_date", "signup_deadline",
                "employer_signup_deadline",
                "credit_reward", "credit_value", "credit_note", "popularity",
                "popularity_score", "popularity_count", "published_at",
                "published_time", "published_at_display", "organization_details",
                "activity_details",
            )

            def event_title_key(record: dict[str, Any]) -> str:
                # Keep episode numbers: two sessions in the same series can
                # run on the same day and at the same venue, so stripping the
                # episode marker merges distinct events.
                return re.sub(r"[\W_]+", "", record["title"])

            def same_event_identity(left: dict[str, Any],
                                    right: dict[str, Any]) -> bool:
                """Only merge same-title sources when known date/place agree.

                A series can reuse a talk title across dates or campuses. Those
                are separate events even when the title normalizer removes its
                episode number; do not turn one session into a related link.
                """
                left_start = parse_date(left.get("start_date"), "start_date",
                                        left["activity_id"])
                right_start = parse_date(right.get("start_date"), "start_date",
                                         right["activity_id"])
                left_end = parse_date(left.get("end_date"), "end_date",
                                      left["activity_id"]) or left_start
                right_end = parse_date(right.get("end_date"), "end_date",
                                       right["activity_id"]) or right_start
                left_published = parse_date(left.get("published_at"),
                                            "published_at", left["activity_id"])
                right_published = parse_date(right.get("published_at"),
                                             "published_at", right["activity_id"])
                if (not (left_start and right_start)
                        and left_published and right_published
                        and left_published != right_published):
                    return False
                if (left_start and right_start and left_end and right_end
                        and (left_end < right_start or right_end < left_start)):
                    return False
                left_campus = re.sub(r"[\W_]+", "", str(left.get("campus") or ""))
                right_campus = re.sub(r"[\W_]+", "", str(right.get("campus") or ""))
                if left_campus and right_campus and left_campus != right_campus:
                    return False
                left_location = re.sub(
                    r"[\W_]+", "", str(left.get("location") or ""))
                right_location = re.sub(
                    r"[\W_]+", "", str(right.get("location") or ""))
                if (left_location and right_location
                        and left_location not in right_location
                        and right_location not in left_location):
                    return False
                return True

            for item in selected:
                key = event_title_key(item)
                previous_index = next((index for index, previous in enumerate(unique)
                                        if event_title_key(previous) == key
                                        and same_event_identity(previous, item)), None)
                if previous_index is None:
                    unique.append(item)
                    continue
                previous = unique[previous_index]
                previous_priority = (str(previous.get("source_id", "")).startswith("target-agent:"),
                                     sum(bool(previous.get(field)) for field in detail_fields))
                item_priority = (str(item.get("source_id", "")).startswith("target-agent:"),
                                 sum(bool(item.get(field)) for field in detail_fields))
                primary, secondary = ((item, previous) if item_priority > previous_priority
                                      else (previous, item))
                merged = {**secondary, **primary}
                for field in detail_fields:
                    if not merged.get(field) and secondary.get(field):
                        merged[field] = secondary[field]
                if merged.get("registration_status") == "unknown" and secondary.get("registration_status") != "unknown":
                    merged["registration_status"] = secondary["registration_status"]
                if (merged.get("activity_status") == "unknown"
                        and secondary.get("activity_status") not in (None, "unknown")):
                    merged["activity_status"] = secondary["activity_status"]
                reasons = list(dict.fromkeys([*(previous.get("match_reasons") or []),
                                              *(item.get("match_reasons") or [])]))
                if reasons:
                    merged["match_reasons"] = reasons
                related = [*(previous.get("related_sources") or []),
                           *(item.get("related_sources") or [])]
                for source in (previous, item):
                    source_url = source.get("source_url")
                    if source_url and source_url != merged.get("source_url"):
                        related.append({"label": source.get("source_name") or "相关官方原文",
                                        "url": source_url})
                seen_urls: set[str] = set()
                merged["related_sources"] = []
                for source in related:
                    if not isinstance(source, dict):
                        continue
                    source_url = source.get("url")
                    if not source_url or source_url == merged.get("source_url") or source_url in seen_urls:
                        continue
                    seen_urls.add(source_url)
                    merged["related_sources"].append(source)
                unique[previous_index] = merged
            selected = unique

        fallback_note: str | None = None
        # After a true zero-match result, interests, free-time terms, and sort
        # requests may still receive a separately labeled highlight fallback.
        # Hard scope filters continue to suppress fallback. A date phrased as
        # the user's availability remains a hard activity-date filter above.
        fallback_constraints = (
            "activity_status", "registration_status", "signup_from", "signup_to",
            "department", "department_context_missing",
            "credit_detail_requested", "credit_reward", "activity_module",
            "format", "group_by_category", "level", "location",
            "category", "availability_requested", "strict_campus_filter",
        )
        if not availability_date_context:
            fallback_constraints = (*fallback_constraints, "date_from", "date_to")
        fallback_eligible = (
            mode == "recommend" and default_recommendation_window_end
            and not selected
            and not any(filters.get(key) for key in fallback_constraints))
        if fallback_eligible and suppress_highlight_fallback:
            filters.setdefault("notices", []).append(
                "已按你的要求不以往期校园亮点补充无匹配活动。")
        if fallback_eligible and not suppress_highlight_fallback:
            recent_highlights = []
            highlight_cutoff = today - timedelta(days=90)
            for row in records:
                if row.get("kind") != "highlight" or not row.get("source_url"):
                    continue
                published = parse_date(row.get("published_at"), "published_at",
                                       row["activity_id"])
                if published and published >= highlight_cutoff:
                    recent_highlights.append(row)
            if recent_highlights:
                selected = recent_highlights
                mode = "highlights"
                preference_parts = []
                if availability_date_context and filters.get("date_from"):
                    preference_parts.append(
                        f"可用日期{filters['date_from']}")
                if filters.get("interests"):
                    preference_parts.append(
                        "兴趣偏好" + "、".join(filters["interests"]))
                if filters.get("time"):
                    preference_parts.append(
                        "空闲时段" + "、".join(filters["time"]))
                if preference_parts:
                    conditions = "、".join(preference_parts)
                    fallback_note = (
                        f"当前目录中没有找到未来30天内同时符合{conditions}的可核实活动；"
                        "下面另列近90天内有官方来源的校园亮点供了解。"
                        "这些亮点没有按上述条件筛选，不能视为符合条件或当前可参与的活动。")
                else:
                    fallback_note = (
                        "默认推荐时间范围内没有找到可核实的近期活动；"
                        "下面先展示近90天内有官方来源的校园亮点。")
                if (filters.get("sort_by") or re.search(
                        r"按.{0,10}(?:开始时间|活动时间|日期).{0,6}排序|"
                        r"按活动开始时间排序", filter_q)):
                    fallback_note += (
                        "活动排序不适用于亮点；亮点按发布时间展示。")
                filters["fallback_from_default_recommendation"] = True

        if mode == "highlights":
            if fallback_note:
                selected.sort(key=lambda row: (
                    row.get("published_at") or "", row.get("published_time") or ""),
                              reverse=True)
            elif filters.get("sort_by") == "popular":
                if any(_activity_popularity(row) is not None for row in selected):
                    selected.sort(key=lambda row: (
                        _activity_popularity(row) is None,
                        -(_activity_popularity(row) or 0),
                        row.get("published_at") or ""))
                else:
                    filters.setdefault("notices", []).append(
                        "目录没有可核验的热度数值，无法按热度排序；当前按近期亮点顺序展示。")
                    selected.sort(key=lambda row: row.get("published_at") or "", reverse=True)
                    selected.sort(key=lambda row: row.get("target_rank", 999))
            elif filters.get("sort_by") == "latest":
                selected.sort(key=lambda row: (
                    row.get("published_at") or "", row.get("published_time") or ""),
                              reverse=True)
            else:
                selected.sort(key=lambda row: row.get("published_at") or "", reverse=True)
                selected.sort(key=lambda row: row.get("target_rank", 999))
        else:
            if filters.get("sort_by") == "popular":
                if any(_activity_popularity(row) is not None for row in selected):
                    selected.sort(key=lambda row: (
                        _activity_popularity(row) is None,
                        -(_activity_popularity(row) or 0),
                        row.get("start_date") or "9999-12-31"))
                else:
                    filters.setdefault("notices", []).append(
                        "目录没有可核验的活动热度数值，无法按热度排序；当前按活动日期展示。")
                    selected.sort(key=lambda row: row.get("start_date") or "9999-12-31")
            elif filters.get("sort_by") == "latest":
                selected.sort(key=lambda row: (
                    row.get("published_at") or row.get("start_date") or "",
                    row.get("published_time") or ""), reverse=True)
            elif mode == "recommend" or filters.get("sort_by") == "start_time":
                sort_details: dict[str, tuple[date, datetime_time | None]] = {}
                def recommendation_sort_key(row: dict[str, Any]) -> tuple:
                    row_id = row["activity_id"]
                    start = parse_date(row.get("start_date"), "start_date", row_id)
                    end = parse_date(row.get("end_date"), "end_date", row_id)
                    occurrences = [
                        parse_date(value, "occurrence_dates", row_id, required=True)
                        for value in row.get("occurrence_dates") or []
                    ]
                    event_dates = occurrences or [value for value in (start, end) if value]
                    future_event_dates = [value for value in event_dates if value >= today]
                    deadline = parse_date(
                        row.get("signup_deadline"), "signup_deadline", row_id)
                    if date_from and date_to:
                        matching_occurrences = [
                            occurrence for occurrence in occurrences
                            if date_from <= occurrence <= date_to
                        ]
                        if matching_occurrences:
                            first_action = min(matching_occurrences)
                        elif ((start or end)
                              and (start is None or start <= date_to)
                              and (end is None or end >= date_from)):
                            # Ranged activities sort by the first day inside the
                            # requested window, not by a past program start date.
                            first_action = max(start or date_from, date_from)
                        else:
                            first_action = date.max
                    elif filters.get("sort_by") == "start_time":
                        if occurrences:
                            first_action = (min(future_event_dates)
                                            if future_event_dates else date.max)
                        elif start and end and start <= today <= end:
                            first_action = today
                        elif start and start >= today:
                            first_action = start
                        elif (row.get("activity_status") == "ongoing"
                              or row.get("recommend_without_end_date")):
                            first_action = today
                        else:
                            first_action = (min(future_event_dates)
                                            if future_event_dates else date.max)
                    else:
                        action_dates = list(future_event_dates)
                        if deadline and deadline >= today:
                            action_dates.append(deadline)
                        if row.get("activity_status") == "ongoing" or row.get(
                                "recommend_without_end_date"):
                            action_dates.append(today)
                        if start and end and start <= today <= end:
                            action_dates.append(today)
                        first_action = min(action_dates) if action_dates else date.max
                    next_event = min(future_event_dates) if future_event_dates else date.max
                    start_clock = (_activity_start_time_on(row, first_action)
                                   if first_action < date.max else None)
                    sort_details[row["activity_id"]] = (first_action, start_clock)
                    return (first_action, start_clock is None,
                            start_clock or datetime_time.max, next_event,
                            deadline or date.max,
                            str(row.get("title") or "").casefold())

                selected.sort(key=recommendation_sort_key)
                if filters.get("sort_by") == "start_time":
                    same_day: dict[date, list[tuple[dict[str, Any], datetime_time | None]]] = {}
                    for row in selected:
                        sort_day, sort_clock = sort_details[row["activity_id"]]
                        if sort_day < date.max:
                            same_day.setdefault(sort_day, []).append((row, sort_clock))
                    incomparable_days = {
                        sort_day for sort_day, members in same_day.items()
                        if len(members) > 1
                        and any(clock is None for _, clock in members)
                    }
                    if incomparable_days:
                        # Within a day with missing event times, do not imply
                        # that timed activities happen before date-only ones.
                        # Keep the day in chronological position and use title
                        # order only as a stable display order within that day.
                        def incomparable_day_sort_key(row: dict[str, Any]) -> tuple:
                            sort_day, sort_clock = sort_details[row["activity_id"]]
                            if sort_day in incomparable_days:
                                return (sort_day, False, datetime_time.min,
                                        date.max, date.max,
                                        str(row.get("title") or "").casefold())
                            return recommendation_sort_key(row)

                        selected.sort(key=incomparable_day_sort_key)
                        same_day.clear()
                        for row in selected:
                            sort_day, sort_clock = sort_details[row["activity_id"]]
                            if sort_day < date.max:
                                same_day.setdefault(sort_day, []).append((row, sort_clock))
                    for sort_day, members in same_day.items():
                        if len(members) < 2:
                            continue
                        if any(clock is None for _, clock in members):
                            members[0][0]["_sort_group_heading"] = (
                                f"{sort_day.isoformat()}：至少一项活动未标具体时刻，"
                                "同日场次先后无法比较")
                            continue
                        clocks: dict[datetime_time, list[dict[str, Any]]] = {}
                        for row, clock in members:
                            assert clock is not None
                            clocks.setdefault(clock, []).append(row)
                        for clock, tied_rows in clocks.items():
                            if len(tied_rows) > 1:
                                tied_rows[0]["_sort_group_heading"] = (
                                    f"{sort_day.isoformat()} {clock.strftime('%H:%M')}："
                                    "活动开始时刻相同，顺序并列")
            else:
                selected.sort(key=lambda row: row.get("start_date") or "9999-12-31")

        if mode == "highlights" and filters.get("detailed_list"):
            activity_by_id = {
                row.get("activity_id"): row for row in records
                if row.get("kind") == "activity" and row.get("activity_id")
            }
            enriched: list[dict[str, Any]] = []
            for row in selected:
                item = dict(row)
                basis = item.get("data_basis") or {}
                related_id = basis.get("related_activity_id") if isinstance(basis, dict) else None
                related = activity_by_id.get(related_id)
                if related:
                    item["related_activity_record"] = {
                        key: related.get(key) for key in (
                            "title", "start_date", "end_date", "time_text", "location",
                            "activity_status", "registration_status",
                            "registration_status_note", "signup_deadline", "source_url",
                        )
                    }
                enriched.append(item)
            selected = enriched

        if (mode == "recommend" and availability_requested
                and any(row["registration_status"] == "unknown" for row in selected)):
            availability_notice = (
                "部分活动的原文未标注报名状态，已保留为候选；目前是否仍可参与无法确认。")
            notices = filters.setdefault("notices", [])
            if availability_notice not in notices:
                notices.append(availability_notice)
        if mode == "highlights":
            if fallback_note:
                # Ordinary fallback stays concise. A user asking for a detailed
                # highlight list can inspect up to eight source-linked entries.
                limit = 8 if filters.get("detailed_list") else 3
            else:
                limit = 7
        else:
            if filters.get("detailed_list"):
                limit = 100
            elif filters.get("date_from") and filters.get("date_to"):
                # A bounded date query usually asks for a complete short-term
                # calendar; allow more than the generic top-10 recommendation.
                limit = 20
            else:
                limit = 10
        if filters.get("requested_result_limit") is not None:
            limit = min(limit, filters["requested_result_limit"])
        if filters.get("completeness_requested") and len(selected) > limit:
            truncation_notice = (
                f"本地目录匹配到{len(selected)}条，本次最多展示前{limit}条；"
                "请缩小日期或活动类型范围分批查询。")
            notices = filters.setdefault("notices", [])
            if truncation_notice not in notices:
                notices.append(truncation_notice)
        result_count = min(len(selected), limit) if fallback_note else len(selected)
        return {"items": selected[:limit], "count": result_count, "mode": mode,
                "data_status": "ready", "as_of": today.isoformat(),
                "catalog_synced_at": catalog_synced_at,
                "sync_status": sync_status, "sync_error": sync_error,
                "fallback_note": fallback_note,
                "filters": filters}

    def _t_query_campus_market(self, query: str = "", mode: Literal["recent", "hot", "search"] = "recent",
                               limit: int = 8) -> dict[str, Any]:
        from .campus_market import query_campus_market
        cfg = self.tool_cfg("query_campus_market")
        if cfg.get("fault") == "empty":
            return {"query": query, "mode": mode, "total": 0, "posts": []}
        return query_campus_market(
            query=query, mode=mode, limit=limit)

    def _t_query_library_loan(self, student_id: str) -> dict[str, Any]:
        rows = self._all("SELECT book_title,borrow_date,due_date,renew_count,state "
                         "FROM library_loan WHERE student_id=? ORDER BY due_date",
                         (student_id,))
        keys = ["book_title", "borrow_date", "due_date", "renew_count", "state"]
        items = [dict(zip(keys, r)) for r in rows]
        return {"student_id": student_id, "records": items, "count": len(items),
                "overdue": [it for it in items if it["state"] == "已超期"],
                "note": ("本科生可借 20 册、借期 30 天、可续借 2 次"
                         "（见《某大学图书馆管理办法》第八条、第九条）")}

    def _t_query_campus_card(self, student_id: str) -> dict[str, Any]:
        row = self._one("SELECT card_no,balance,state,daily_limit,last_used_at "
                        "FROM campus_card WHERE student_id=?", (student_id,))
        if not row:
            raise ToolError(f"未找到学号 {student_id} 的一卡通记录")
        keys = ["card_no", "balance", "state", "daily_limit", "last_used_at"]
        return {"student_id": student_id, **dict(zip(keys, row)),
                "note": ("单笔不超过 50 元免密；单笔超过 50 元或单日累计超过 200 元"
                         "须输入消费密码（见《某大学校园一卡通管理办法》第十条）")}

    # ------------------------------------------------------------ SQL 辅助
    def _one(self, sql: str, args: tuple) -> tuple | None:
        conn = sqlite3.connect(self.db_path)
        try:
            return conn.execute(sql, args).fetchone()
        finally:
            conn.close()

    def _all(self, sql: str, args: tuple) -> list[tuple]:
        conn = sqlite3.connect(self.db_path)
        try:
            return conn.execute(sql, args).fetchall()
        finally:
            conn.close()

    # ------------------------------------------------------------ 描述
    def describe(self) -> list[dict[str, Any]]:
        return [{"name": s.name, "description": s.description,
                 "params": s.params, "side_effect": s.side_effect,
                 "enabled": self.enabled(s.name)} for s in TOOL_SPECS.values()]


def _deep_merge(dst: dict, src: dict) -> dict:
    for k, v in (src or {}).items():
        if isinstance(v, dict) and isinstance(dst.get(k), dict):
            _deep_merge(dst[k], v)
        else:
            dst[k] = copy.deepcopy(v)
    return dst
