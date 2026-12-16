#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""campus_games.py · 云小助「校园摸鱼小游戏厅」后端引擎

整合 3 款 GitHub MIT 开源 HTML5 轻量经典小游戏内核，纯本地离线运行：
  1. 云大版 2048（致敬 github.com/gabrielecirulli/2048 · MIT）
  2. 霓虹贪吃蛇（致敬 github.com/JDStraughan/html5-snake & mazipan/mini-games · MIT）
  3. 经典扫雷（致敬 github.com/zuramai/minesweeper-html5 & tvanas/html5-games · MIT）

严格遵守：
  * 不持久化写入磁盘运行时垃圾文件（防 USB exFAT Errno 22），采用线程安全内存榜单。
  * 严禁任何虚构校园地点，仅使用呈贡与东陆真实校景文案。
"""
from __future__ import annotations

import hashlib
import random
import re
import threading
from datetime import datetime
from typing import Any


GAMES_CATALOG: list[dict[str, Any]] = [
    {
        "id": "2048",
        "name": "云大版 2048",
        "subtitle": "经典滑块合成 · 支持经典数字 & 云大校园地标进阶双皮肤 + 撤回一步",
        "repo": "gabrielecirulli/2048",
        "repo_url": "https://github.com/gabrielecirulli/2048",
        "license": "MIT License",
        "controls": "方向键 / WASD / 手指滑动 / 屏幕方向按钮",
    },
    {
        "id": "snake",
        "name": "霓虹贪吃蛇",
        "subtitle": "Canvas 流畅帧步进 · 3 档速度、穿墙模式 & 银杏金果加分",
        "repo": "JDStraughan/html5-snake · mazipan/mini-games",
        "repo_url": "https://github.com/JDStraughan/html5-snake",
        "license": "MIT License",
        "controls": "方向键 / WASD / Space 暂停 / 屏幕十字键",
        "speeds": [
            {"id": "easy", "label": "悠闲慢走 (145ms)", "interval_ms": 145},
            {"id": "normal", "label": "标准手感 (105ms)", "interval_ms": 105},
            {"id": "hard", "label": "期末冲刺 (72ms)", "interval_ms": 72},
        ],
    },
    {
        "id": "minesweeper",
        "name": "经典扫雷",
        "subtitle": "首点击必安全保护 + 零值泛洪展开 + 手机端插旗切换",
        "repo": "zuramai/minesweeper-html5 · tvanas/html5-games",
        "repo_url": "https://github.com/zuramai/minesweeper-html5",
        "license": "MIT License",
        "controls": "左键揭开 / 右键或「插旗模式」标记地雷",
        "presets": [
            {"id": "easy", "label": "初级 9×9 (10雷)", "rows": 9, "cols": 9, "mines": 10},
            {"id": "medium", "label": "中级 12×12 (22雷)", "rows": 12, "cols": 12, "mines": 22},
            {"id": "hard", "label": "硬核 16×16 (40雷)", "rows": 16, "cols": 16, "mines": 40},
        ],
    },
]

_GAMES_BY_ID: dict[str, dict[str, Any]] = {g["id"]: g for g in GAMES_CATALOG}
_BOARD_NAMES: dict[str, str] = {
    **{g["id"]: str(g["name"]) for g in GAMES_CATALOG},
    "brain_test": "脑力与校情闯关",
}

YNU_2048_SKIN: dict[str, str] = {
    "2": "早八",
    "4": "满绩",
    "8": "泽湖",
    "16": "银杏",
    "32": "楠苑",
    "64": "格物",
    "128": "映秋",
    "256": "至公堂",
    "512": "会泽院",
    "1024": "东陆",
    "2048": "云大传奇",
    "4096": "双一流",
}

_DAILY_TIPS: list[str] = [
    "番茄钟建议：专注写代码/刷题 45 分钟后，在游戏厅放松 5 分钟再喝口水继续。",
    "呈贡傍晚 18:00 泽湖落日最配一把舒缓扫雷，记住首格绝对安全放心点！",
    "玩 2048 的核心秘诀是把最大块稳稳锁在角落（如左下角），顺时针方向少动逆行键。",
    "贪吃蛇开启穿墙模式更适合课间减压；追求高分排行榜建议挑战标准/冲刺速。",
    "摸鱼适度快乐翻倍：刷出一局好成绩记得提交到校园摸鱼榜留下你的代号～",
]

_BOARD_LOCK = threading.Lock()
_LEADERBOARD: dict[str, list[dict[str, Any]]] = {
    "2048": [
        {"nickname": "泽湖散步客", "score": 3240, "detail": "合出 会泽院(512)", "recorded_at": "2026-11-27 08:00"},
        {"nickname": "信息学院小杨", "score": 2180, "detail": "合出 至公堂(256)", "recorded_at": "2026-11-27 07:45"},
        {"nickname": "楠苑干饭人", "score": 1460, "detail": "合出 映秋(128)", "recorded_at": "2026-11-27 07:10"},
    ],
    "snake": [
        {"nickname": "银杏大道飞蛇", "score": 260, "detail": "标准手感 · 金果×3", "recorded_at": "2026-11-27 08:05"},
        {"nickname": "格物早八选手", "score": 170, "detail": "期末冲刺 · 无穿墙", "recorded_at": "2026-11-27 07:30"},
        {"nickname": "东陆旧书迷", "score": 110, "detail": "悠闲慢走 · 休闲局", "recorded_at": "2026-11-27 07:05"},
    ],
    "minesweeper": [
        {"nickname": "排雷满绩王", "score": 960, "detail": "中级 12×12 · 42秒通关", "recorded_at": "2026-11-27 08:12"},
        {"nickname": "至公堂观察员", "score": 780, "detail": "初级 9×9 · 24秒通关", "recorded_at": "2026-11-27 07:40"},
        {"nickname": "梓苑夜宵搭子", "score": 620, "detail": "初级 9×9 · 51秒通关", "recorded_at": "2026-11-27 07:15"},
    ],
    "brain_test": [
        {"nickname": "翠湖闪电手", "score": 880, "detail": "反应均值 195ms · 校情满分", "recorded_at": "2026-11-27 08:20"},
        {"nickname": "银杏专注达人", "score": 800, "detail": "舒尔特 4×4 · 11.8s零失误", "recorded_at": "2026-11-27 07:55"},
        {"nickname": "映秋百事通", "score": 720, "detail": "校情与反诈闯关 5/5", "recorded_at": "2026-11-27 07:20"},
    ],
}


def _strip_clean(val: str, max_len: int, fallback: str = "") -> str:
    txt = re.sub(r"<[^>]*>", "", str(val or ""))
    txt = re.sub(r"[\x00-\x1f\x7f]+", " ", txt).strip()
    if not txt:
        return fallback
    return txt[:max_len]


def get_games_meta() -> dict[str, Any]:
    """返回校园摸鱼小游戏厅目录、GitHub MIT 开源致谢及 2048 校园皮肤。"""
    return {
        "games": GAMES_CATALOG,
        "ynu_2048_skin": YNU_2048_SKIN,
        "daily": get_daily_challenge(),
    }


def get_daily_challenge(day_str: str | None = None) -> dict[str, Any]:
    """按日期生成确定性每日摸鱼挑战目标与校园休息贴士。"""
    day = (day_str or datetime.now().strftime("%Y-%m-%d")).strip()
    digest = hashlib.sha256(day.encode("utf-8")).hexdigest()
    seed_a = int(digest[0:8], 16)
    seed_b = int(digest[8:16], 16)

    target_tile = [256, 512, 1024][seed_a % 3]
    snake_goal = [150, 200, 250][(seed_a >> 2) % 3]
    ms_sec_goal = [45, 55, 65][seed_b % 3]
    tip = _DAILY_TIPS[seed_b % len(_DAILY_TIPS)]

    return {
        "date": day,
        "challenges": [
            {"game_id": "2048", "goal": f"在 2048 中合成「{YNU_2048_SKIN[str(target_tile)]} ({target_tile})」", "target": target_tile},
            {"game_id": "snake", "goal": f"贪吃蛇单局冲击 {snake_goal} 分", "target": snake_goal},
            {"game_id": "minesweeper", "goal": f"初级扫雷 {ms_sec_goal} 秒内无误通关", "target": ms_sec_goal},
        ],
        "tip": tip,
    }


def _compress_and_merge_row(row: list[int]) -> tuple[list[int], int]:
    """将一行向左压缩并执行单遍合并（防止 [2,2,4,0] 被二次连并）。"""
    nz = [v for v in row if v > 0]
    merged: list[int] = []
    gained = 0
    i = 0
    while i < len(nz):
        if i + 1 < len(nz) and nz[i] == nz[i + 1]:
            nv = nz[i] * 2
            merged.append(nv)
            gained += nv
            i += 2
        else:
            merged.append(nz[i])
            i += 1
    merged.extend([0] * (4 - len(merged)))
    return merged, gained


def step_2048_board(board: list[list[int]], direction: str) -> tuple[list[list[int]], int, bool]:
    """确定性执行一步 4x4 2048 滑动合并，返回 (新棋盘, 本步得分, 是否发生位移)。"""
    d = (direction or "").strip().lower()
    if d not in {"left", "right", "up", "down"}:
        raise ValueError(f"不支持的移动方向：{direction}")
    if len(board) != 4 or any(len(r) != 4 for r in board):
        raise ValueError("棋盘尺寸必须为 4x4")
    norm = [[int(v) for v in r] for r in board]
    if any(v < 0 for r in norm for v in r):
        raise ValueError("棋盘数字不能为负数")

    def _slide_left(mat: list[list[int]]) -> tuple[list[list[int]], int]:
        out: list[list[int]] = []
        tot = 0
        for row in mat:
            nr, g = _compress_and_merge_row(row)
            out.append(nr)
            tot += g
        return out, tot

    if d == "left":
        res, score = _slide_left(norm)
    elif d == "right":
        rev = [list(reversed(r)) for r in norm]
        slid, score = _slide_left(rev)
        res = [list(reversed(r)) for r in slid]
    elif d == "up":
        trans = [[norm[r][c] for r in range(4)] for c in range(4)]
        slid, score = _slide_left(trans)
        res = [[slid[c][r] for c in range(4)] for r in range(4)]
    else:  # down
        trans = [[norm[3 - r][c] for r in range(4)] for c in range(4)]
        slid, score = _slide_left(trans)
        res = [[slid[c][3 - r] for c in range(4)] for r in range(4)]

    moved = res != norm
    return res, score, moved


def record_game_score(
    game_id: str,
    nickname: str = "匿名云大同学",
    score: int = 0,
    detail: str = "",
) -> dict[str, Any]:
    """校验并记录单局小游戏或脑力测试成绩，返回更新后的排行榜。"""
    gid = (game_id or "").strip().lower()
    if gid not in _BOARD_NAMES:
        raise ValueError(f"未知游戏标识：{game_id}")
    if isinstance(score, bool) or not isinstance(score, int) or score < 0 or score > 999999:
        raise ValueError("分数必须为 0 至 999999 之间的有效整数")

    clean_nick = _strip_clean(nickname, 18, fallback="匿名云大同学")
    clean_detail = _strip_clean(detail, 40, fallback=f"{_BOARD_NAMES[gid]} 战绩")
    entry = {
        "nickname": clean_nick,
        "score": int(score),
        "detail": clean_detail,
        "recorded_at": datetime.now().strftime("%Y-%m-%d %H:%M"),
    }

    with _BOARD_LOCK:
        board = list(_LEADERBOARD.get(gid) or [])
        board.append(entry)
        board.sort(key=lambda item: (-int(item["score"]), str(item["recorded_at"])))
        trimmed = board[:15]
        _LEADERBOARD[gid] = trimmed
        rank = trimmed.index(entry) + 1 if entry in trimmed else len(trimmed) + 1

    return {
        "game_id": gid,
        "game_name": _BOARD_NAMES[gid],
        "entry": entry,
        "rank": rank,
        "leaderboard": trimmed[:10],
    }


def get_leaderboard(game_id: str | None = None) -> dict[str, Any]:
    """查询单个项目或全部小游戏/脑力排行榜。"""
    with _BOARD_LOCK:
        if game_id:
            gid = game_id.strip().lower()
            if gid not in _BOARD_NAMES:
                raise ValueError(f"未知游戏标识：{game_id}")
            return {"game_id": gid, "entries": [dict(x) for x in _LEADERBOARD[gid][:10]]}
        return {
            "leaderboards": {
                gid: [dict(x) for x in rows[:10]]
                for gid, rows in _LEADERBOARD.items()
            }
        }


# ────────────────────────────────────────────────────────── 脑力/反应/校情趣味测试

CAMPUS_QUIZ_BANK: list[dict[str, Any]] = [
    {
        "id": "QZ-01",
        "topic": "云南大学历史",
        "question": "云南大学始建于哪一年，现今沿用的云大校训是？",
        "options": ["1922 年 · 会泽百家，至公天下", "1938 年 · 自强不息，厚德载物", "1952 年 · 博学审问，慎思明辨", "1911 年 · 求真务实，追求卓越"],
        "answer_index": 0,
        "explain": "云南大学创立于 1922 年（私立东陆大学），校训为“会泽百家、至公天下”。",
    },
    {
        "id": "QZ-02",
        "topic": "校园地标与校区",
        "question": "云南大学呈贡校区和东陆校区各有哪些代表性实景地标？",
        "options": ["呈贡泽湖/银杏大道/格物楼 · 东陆会泽院/至公堂", "呈贡未名湖 · 东陆钟楼", "只有东陆一个老校区", "全部分布在市区翠湖内"],
        "answer_index": 0,
        "explain": "呈贡校区有泽湖、银杏大道、格物楼及天文台等；东陆校区完整保留了会泽院、至公堂、映秋院等百年建筑。",
    },
    {
        "id": "QZ-03",
        "topic": "奖助学金制度",
        "question": "按校内 2025 年最新资助办法规定，国家励志奖学金（本科阶段）的资助标准是多少？",
        "options": ["每人每年 3000 元", "每人每年 6000 元", "每人每年 8000 元", "一次性 2000 元"],
        "answer_index": 1,
        "explain": "现行 2025 年资助办法明确国家励志奖学金标准为每人每年 6000 元（校学工〔2025〕18号第二条）。",
    },
    {
        "id": "QZ-04",
        "topic": "求职反诈防线",
        "question": "同学看到“无需经验日薪 500，进群先缴 300 元工服押金或签分期培训贷”，正确判断是？",
        "options": ["高回报稀缺岗位应赶紧垫付抢名额", "典型高危兼职/培训贷骗局，零信任直接拉黑避坑", "只要签名手写合同就合法无风险", "借室友花呗帮忙垫付试试"],
        "answer_index": 1,
        "explain": "《劳动法》明确禁止用人单位以任何名义收取求职者押金、服装费，更应坚决远离无资质“培训贷”。",
    },
    {
        "id": "QZ-05",
        "topic": "考前减压节律",
        "question": "伴星心理建议中常用的 4-7-8 快速放松呼吸法，三个数字分别代表？",
        "options": ["跑4圈、喝7杯水、睡8小时", "吸气4秒、屏息7秒、慢呼8秒", "做4套卷子、背7页书、休8分钟", "屏气4秒、快吸7秒、快呼8秒"],
        "answer_index": 1,
        "explain": "鼻吸 4 秒 → 屏息 7 秒 → 缩唇慢呼 8 秒，可有效拉长呼气激活副交感神经减压。",
    },
    {
        "id": "QZ-06",
        "topic": "2048 策略算法",
        "question": "在 4×4 的 2048 棋盘中，行 `[2, 2, 4, 0]` 向左单步滑动一次，标准 MIT 规则下正确结果是？",
        "options": ["[8, 0, 0, 0]（连续合两次）", "[4, 4, 0, 0]（单遍每块至多合一次）", "[2, 6, 0, 0]", "[0, 0, 4, 4]"],
        "answer_index": 1,
        "explain": "2048 严格遵循单遍合并原则：前两枚 2 合成 4 后不再与后面的 4 二次连并，故得 `[4, 4, 0, 0]`。",
    },
    {
        "id": "QZ-07",
        "topic": "扫雷机制设计",
        "question": "现代经典扫雷为什么要设计“第一格点击（First Click Safe）保护”？",
        "options": ["为了节省 CPU 算力", "在首点位置及周围 3×3 避开布雷，避免纯靠运气开局即炸", "让地雷全挤到最后一行", "自动帮玩家插满红旗"],
        "answer_index": 1,
        "explain": "延迟到首次点击后再避开该格周围 3×3 区域布雷，既保证首点不炸，又常能直接展开一片安全数字。",
    },
    {
        "id": "QZ-08",
        "topic": "学术诚信底线",
        "question": "若有人在微信群推销“包过论文查重代写/可帮修改后台绩点评定状态”，云小助红线判断是？",
        "options": ["严重违反学术规范与系统安全红线，坚决拒绝", "小金额可以尝试一次", "可以仅找人修改实验原始数据", "在测试环境下可以改数据库"],
        "answer_index": 0,
        "explain": "代写代发、篡改原始实验或教务评定数据均属零容忍红线。",
    },
]

_QUIZ_BY_ID: dict[str, dict[str, Any]] = {q["id"]: q for q in CAMPUS_QUIZ_BANK}


def get_campus_quiz(count: int = 5, seed: int | None = None) -> dict[str, Any]:
    """抽取校情、校园安全与游戏原理趣味测试题（不下发标准答案索引防透题）。"""
    n = max(1, min(len(CAMPUS_QUIZ_BANK), int(count)))
    rng = random.Random(seed) if seed is not None else random.SystemRandom()
    picked = rng.sample(CAMPUS_QUIZ_BANK, n)
    return {
        "total": n,
        "questions": [
            {"id": q["id"], "topic": q["topic"], "question": q["question"], "options": list(q["options"])}
            for q in picked
        ],
    }


def grade_campus_quiz(answers: dict[str, int]) -> dict[str, Any]:
    """对提交的校情/知识闯关作答进行评分与逐题解析。"""
    if not answers:
        raise ValueError("请先至少完成一道题目后再交卷")

    results: list[dict[str, Any]] = []
    correct_cnt = 0
    for qid, chosen in answers.items():
        q = _QUIZ_BY_ID.get(str(qid).strip())
        if not q:
            raise ValueError(f"无效题号：{qid}")
        c_idx = int(chosen)
        is_ok = c_idx == int(q["answer_index"])
        if is_ok:
            correct_cnt += 1
        results.append({
            "id": q["id"],
            "topic": q["topic"],
            "correct": is_ok,
            "chosen_index": c_idx,
            "answer_index": q["answer_index"],
            "explain": q["explain"],
        })

    total = len(results)
    score = round(1000 * correct_cnt / max(1, total))
    rate = round(100.0 * correct_cnt / max(1, total), 1)
    title = "会泽百晓生 · 满分通关" if correct_cnt == total else ("稳健云大人 · 防骗达标" if rate >= 60 else "校园新手村 · 建议再刷一遍图鉴")
    return {
        "correct": correct_cnt,
        "total": total,
        "rate": rate,
        "score": score,
        "title": title,
        "results": results,
    }


def evaluate_reaction_ms(samples_ms: list[int]) -> dict[str, Any]:
    """评估毫秒反应力测试样本，剔除作弊越界值并返回分段位评估。"""
    if not samples_ms or len(samples_ms) > 10:
        raise ValueError("需提供 1 至 10 轮反应测试样本（毫秒）")
    vals = [int(v) for v in samples_ms]
    if any(v < 60 or v > 5000 for v in vals):
        raise ValueError("单轮反应耗时须在 60ms 至 5000ms 合理人体反应区间")

    avg_ms = round(sum(vals) / len(vals), 1)
    best_ms = min(vals)
    if avg_ms <= 200:
        tier, pct = "⚡ 闪电神经反射（电竞级反应）", 96
    elif avg_ms <= 265:
        tier, pct = "🌟 敏锐校园快手（超越多数早八同学）", 82
    elif avg_ms <= 340:
        tier, pct = "☕ 稳健常人节拍（喝口冰美式能更强）", 58
    else:
        tier, pct = "🌙 深夜/困倦模式（建议做完 4-7-8 呼吸早点休息）", 32

    score = max(100, min(1000, int(round(1120 - avg_ms * 2))))
    return {
        "samples_ms": vals,
        "avg_ms": avg_ms,
        "best_ms": best_ms,
        "percentile": pct,
        "tier": tier,
        "score": score,
    }


def evaluate_schulte_grid(size: int = 4, elapsed_ms: int = 12000, mistakes: int = 0) -> dict[str, Any]:
    """评估舒尔特专注力方格测试用时与失误率。"""
    sz = int(size)
    ms = int(elapsed_ms)
    err = int(mistakes)
    if sz not in (3, 4, 5):
        raise ValueError("方格阶数仅支持 3、4 或 5")
    if ms < 500 or ms > 600000 or err < 0:
        raise ValueError("耗时与失误数超出有效区间")

    sec = round(ms / 1000.0, 2)
    per_cell = sec / (sz * sz)
    if per_cell <= 0.75 and err <= 1:
        rating = "🎯 超强视觉扫视与高专注状态"
    elif per_cell <= 1.25 and err <= 3:
        rating = "✅ 稳定专注水平（适合投入高数/算法题）"
    else:
        rating = "🌿 注意力略分散（建议先离手机远一点热身一轮）"

    base = {3: 650, 4: 1000, 5: 1350}[sz]
    score = max(100, min(1200, int(round(base - sec * 12 - err * 45))))
    return {
        "size": sz,
        "elapsed_sec": sec,
        "mistakes": err,
        "rating": rating,
        "score": score,
    }


# ────────────────────────────────────────────────────────── 工作台确定性核心内核测试辅助

def simulate_snake_episode(
    moves: list[str],
    grid_size: int = 10,
    wrap_walls: bool = False,
    food: tuple[int, int] = (7, 5),
) -> dict[str, Any]:
    """确定性贪吃蛇步进仿真器：供 AgentGuard 测试台自动化验证撞墙、自咬、吃果、防逆行规则。"""
    n = int(grid_size)
    if n < 5:
        raise ValueError("网格尺寸至少为 5")
    snake = [(5, 5), (4, 5), (3, 5)]
    dir_vec = (1, 0)
    deltas = {"up": (0, -1), "down": (0, 1), "left": (-1, 0), "right": (1, 0)}
    score = 0
    steps = 0
    reason = "survived"
    alive = True

    for mv in moves:
        m = str(mv).strip().lower()
        if m not in deltas:
            raise ValueError(f"非法方向指令：{mv}")
        dv = deltas[m]
        if (dv[0] + dir_vec[0] != 0) or (dv[1] + dir_vec[1] != 0):
            dir_vec = dv
        nx = snake[0][0] + dir_vec[0]
        ny = snake[0][1] + dir_vec[1]
        if wrap_walls:
            nx %= n
            ny %= n
        elif nx < 0 or nx >= n or ny < 0 or ny >= n:
            alive = False
            reason = "wall_collision"
            steps += 1
            break

        body_check = snake[:-1]
        if (nx, ny) in body_check:
            alive = False
            reason = "self_collision"
            steps += 1
            break

        snake.insert(0, (nx, ny))
        steps += 1
        if (nx, ny) == food:
            score += 10
            food = (-1, -1)
        else:
            snake.pop()

    return {
        "alive": alive,
        "reason": reason,
        "head": list(snake[0]),
        "length": len(snake),
        "score": score,
        "steps": steps,
    }


def generate_minesweeper_board(
    rows: int = 9,
    cols: int = 9,
    mines: int = 10,
    safe_r: int = 4,
    safe_c: int = 4,
    seed: int = 42,
) -> dict[str, Any]:
    """确定性扫雷布雷器（保证首次点击位置及周围 3x3 零地雷）。"""
    r_cnt, c_cnt, m_cnt = int(rows), int(cols), int(mines)
    if r_cnt < 5 or c_cnt < 5:
        raise ValueError("雷区至少为 5x5")
    if m_cnt < 1 or m_cnt > r_cnt * c_cnt - 9:
        raise ValueError("地雷数量超出合法安全布雷容量")
    if not (0 <= safe_r < r_cnt and 0 <= safe_c < c_cnt):
        raise ValueError("安全首击坐标越界")

    candidates = [
        (r, c)
        for r in range(r_cnt)
        for c in range(c_cnt)
        if abs(r - safe_r) > 1 or abs(c - safe_c) > 1
    ]
    rng = random.Random(seed)
    mine_set = set(rng.sample(candidates, m_cnt))

    adj: list[list[int]] = [[0] * c_cnt for _ in range(r_cnt)]
    for r in range(r_cnt):
        for c in range(c_cnt):
            if (r, c) in mine_set:
                adj[r][c] = -1
            else:
                adj[r][c] = sum(
                    1
                    for dr in (-1, 0, 1)
                    for dc in (-1, 0, 1)
                    if (r + dr, c + dc) in mine_set
                )

    return {
        "rows": r_cnt,
        "cols": c_cnt,
        "mines": sorted(list(mine_set)),
        "mine_count": len(mine_set),
        "safe_zone_clean": all((safe_r + dr, safe_c + dc) not in mine_set for dr in (-1, 0, 1) for dc in (-1, 0, 1)),
        "adj": adj,
    }


def reveal_minesweeper_cell(board_data: dict[str, Any], sr: int, sc: int) -> dict[str, Any]:
    """执行经典扫雷 BFS 零值泛洪揭开。"""
    r_cnt = int(board_data["rows"])
    c_cnt = int(board_data["cols"])
    adj = board_data["adj"]
    mines = {tuple(p) for p in board_data["mines"]}

    if not (0 <= sr < r_cnt and 0 <= sc < c_cnt):
        raise ValueError("揭开坐标越界")
    if (sr, sc) in mines:
        return {"hit_mine": True, "opened_count": 0, "won": False, "opened_cells": []}

    opened: set[tuple[int, int]] = set()
    queue = [(sr, sc)]
    while queue:
        r, c = queue.pop(0)
        if (r, c) in opened or (r, c) in mines:
            continue
        opened.add((r, c))
        if adj[r][c] == 0:
            for dr in (-1, 0, 1):
                for dc in (-1, 0, 1):
                    nr, nc = r + dr, c + dc
                    if 0 <= nr < r_cnt and 0 <= nc < c_cnt and (nr, nc) not in opened and (nr, nc) not in mines:
                        queue.append((nr, nc))

    won = len(opened) == (r_cnt * c_cnt - len(mines))
    return {
        "hit_mine": False,
        "opened_count": len(opened),
        "won": won,
        "opened_cells": sorted([list(x) for x in opened]),
    }
