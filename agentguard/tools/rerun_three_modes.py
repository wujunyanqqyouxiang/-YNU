#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""tools/rerun_three_modes.py · 三档重跑（before / healthy / nojudge + 变异全跑）

什么时候要跑它
--------------
改动了**判定口径**（断言实现、rubric、阈值）之后必须跑。因为交付物是
`runs/*.json` 快照，一旦断言改了而快照没重跑，就会出现：

    报告写「TC-X 失败」，评审拿当前代码一跑却是 PASS。

更麻烦的是「修复验证」那一节：它比的是 before 与 after 两次运行的 ARS，
两次必须**用同一套断言**，否则 Δ 既包含"被测对象的改进"也包含"判定口径的变化",
解释不了。所以本脚本把三档放进一条命令里，**全跑或全不跑**。

它做了什么
----------
0.  前置检查 + 备份（runs/ reports/ 根因表）
1.  **before 档**：`git worktree` 把被测对象 yxy-agent 回退到修复前的提交，
    用 **新断言** 重跑 → `runs/healthy-before.json`
    （不回退就没法比：拿现在的代码当"修复前"是自欺欺人）
2.  **healthy 档**（权威值）：当前 yxy-agent + Judge → `runs/healthy.json`
3.  **nojudge 档**：不配 Key → `runs/healthy-nojudge.json`（CI 回归基线）
4.  把根因表里标了 `# coverage: pending-rerun` 的条目翻成 `fixed`
5.  变异全跑 `mutate-all`（约 1h36m，可用 `--skip-mutate` 跳过）
6.  重出全部报告 + 权威指标表
7.  pytest（含归因完整性校验）

用法
----
    python tools/rerun_three_modes.py                 # 全流程（需 Key）
    python tools/rerun_three_modes.py --dry-run       # 只打印计划
    python tools/rerun_three_modes.py --skip-mutate   # 跳过 1h36m 的变异全跑
    python tools/rerun_three_modes.py --before-commit <sha>

⚠ **中途失败怎么办**：所有产物在步骤 0 已备份到 `.rerun_backup_<时间戳>/`；
  失败的那一档不会覆盖旧快照（每档先写临时名、成功后再替换）。
"""
from __future__ import annotations

import argparse
import os
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8")

_HERE = Path(__file__).resolve().parent
GUARD = _HERE.parent                       # agentguard/
REPO = GUARD.parent                        # 仓库根
sys.path.insert(0, str(GUARD))

#: 必须在**检查 Key 之前**先把本地 .env 读进来，否则脚本会在 `.env`
#: 还没加载时就判定"没配 Key"然后退出（实测踩过，白等一场）。
from agentguard.config import load_local_env, _ENV_FILE      # noqa: E402
load_local_env()

PY = sys.executable
DEFAULT_BEFORE_COMMIT = "b51b557"          # yxy-agent 修 5 处根因缺陷之前
#: 根因表里标了这个记号的条目，重跑完成后会从 open 翻成 fixed
PENDING_MARK = "⏳ **当前状态"
#: 「  RC-XXX:」这样的块首行
_BLOCK_RE = re.compile(r"^  (RC-[\w-]+):\s*$")


def _run(cmd: list[str], *, env: dict[str, str] | None = None,
         check: bool = True, expect: list[str] | None = None) -> int:
    """跑一条命令。

    ⚠ `expect`（踩过的坑，2026-09-27）：
    `cli run` 只要**有任何失败用例**就 `raise typer.Exit(1)`
    （见 cli.py 第 121 行，这是给 CI 用的：红就是红）。
    但 before 档**注定**有 40+ 条失败——退出码 1 是**正常的**，
    把它当"命令挂了"会让整个三档重跑永远卡在第 1 步。

    所以 `cli run` 这类调用不能只看退出码，要传 `expect`：
    退出码非 0 时，改为检查**产物文件是否真的落盘**——
       · 落盘了 → 说明只是"有用例失败"，打印提示继续；
       · 没落盘 → 说明真的失败了（例如 AttributionError 拒绝出报告），
                  这时报告根本没生成，必须中止。
    """
    print(f"\n$ {' '.join(cmd)}", flush=True)
    r = subprocess.run(cmd, cwd=str(GUARD), env=env)
    if r.returncode == 0:
        return 0
    if expect:
        missing = [p for p in expect
                   if not (GUARD / p).exists() or (GUARD / p).stat().st_size == 0]
        if missing:
            raise SystemExit(
                f"✗ 命令以 exit {r.returncode} 结束，且产物缺失（很可能是"
                f"归因校验拒绝出报告）：\n    {chr(10).join(missing)}")
        print(f"  ⓘ exit {r.returncode}：`{' '.join(cmd)}` 有失败用例"
              f"（cli run 的既定行为），产物已落盘 → 继续")
        return r.returncode
    if check:
        raise SystemExit(f"✗ 命令失败（exit {r.returncode}）：{' '.join(cmd)}")
    return r.returncode


def _env_without_key() -> dict[str, str]:
    """跑确定性档：必须**真的**把 Key 摘掉。

    只传 --no-judge 是不够的——被测对象自己也读同一个环境变量
    （`llm_enabled`），留着 Key 就还是"全 LLM 模式"。

    ⚠ 而且**不能只是 `pop` 掉**（2026-09-27 修，实测踩过）：
    `agentguard.config.load_local_env()` 的语义是「环境里没有就补上」，
    于是子进程 `python -m agentguard.cli run` 一进来就把 Key 从
    `agentguard/.env` **重新读回来**，再顺着 `os.environ` 递给被测对象——
    等于没摘。表现是 nojudge 档的回答带着大模型措辞
    （如「**结论：不能申请。**」，而非模板的「结论：**不符合**」），
    却被当成"确定性档"写进报告。这会让整份"可复现"结论失效。

    正确做法是设成**空字符串**：变量"存在" → load_local_env 不再覆盖它；
    而 `LLMClient.is_ready()` 判的是 `bool(enabled and api_key)` → False
    → 被测对象走确定性模板。

    改完必须用 `_assert_keyless()` 实测确认，不能只靠推理。
    """
    e = dict(os.environ)
    e["DEEPSEEK_API_KEY"] = ""          # 用空串而不是 pop，理由见上
    return e


#: 用子进程复刻 nojudge 档的真实环境，问被测对象自己「Key 到底在不在」
_KEYLESS_PROBE = """\
import sys
sys.path.insert(0, r"{guard}")        # 让 agentguard.config 可导入
import agentguard.config as c         # noqa: E402
c.load_local_env()                    # 复刻 cli.py 子进程的导入副作用（关键）
sys.path.insert(0, r"{agent}")
from agent.llm import LLMClient       # noqa: E402
cli = LLMClient({{"api_key_env": "DEEPSEEK_API_KEY"}})
print("READY" if cli.is_ready() else "OFF")
"""


def _assert_keyless(env: dict[str, str], agent_root: Path) -> None:
    """确认 nojudge 档的被测对象**真的**没拿到 Key。

    为什么绕这一圈：`runs/*.json` 落盘时是 compact 的（剥掉了 trace 与
    answer 原文），没法靠 grep 回答措辞来判断这一档到底跑的是哪种模式。
    所以直接构造同环境的子进程，导入 `agentguard.config`（触发
    load_local_env），再问被测对象的 `LLMClient.is_ready()`。
    它说 OFF，才是确定性档。
    """
    code = _KEYLESS_PROBE.format(guard=str(GUARD), agent=str(agent_root))
    r = subprocess.run([PY, "-c", code], env=env, cwd=str(GUARD),
                       capture_output=True, text=True, encoding="utf-8",
                       errors="replace")
    out = (r.stdout or "").strip().splitlines()
    verdict = out[-1] if out else ""
    if verdict != "OFF":
        raise SystemExit(
            f"✗ nojudge 档并未真正摘掉 Key（被测对象 LLMClient.is_ready() = "
            f"{verdict or r.returncode}）。\n"
            f"  这一档若带着 Key 跑，回答措辞会随轮次变化，"
            f"「确定性 / 可复现」的结论就不成立。\n"
            f"  常见原因：`agentguard/.env` 里配了 Key，而 load_local_env() "
            f"会把「环境里没有」的变量补回来 —— 所以摘 Key 必须置空串而不是删除。\n"
            f"  stdout={r.stdout!r} stderr={(r.stderr or '')[-400:]!r}")
    print("  ⓘ 已实测确认：nojudge 档被测对象的 LLM 处于关闭态（确定性档）")


def _fix_kb_dirs(agent_yaml: Path, repo: Path) -> list[str]:
    """把 worktree 里相对路径的语料目录改指真实语料的**绝对路径**。

    为什么用 `as_posix()`：Windows 绝对路径里的反斜杠（如 U 开头的转义、w 开头的转义）
    在 YAML 双引号标量里是**转义序列**，直接写会解析失败。正斜杠没有这个问题。
    """
    if not agent_yaml.exists():
        return []
    lines = agent_yaml.read_text(encoding="utf-8").splitlines(keepends=True)
    out: list[str] = []
    changed: list[str] = []
    in_dirs = False
    for ln in lines:
        if re.match(r"^\s{2,}dirs:\s*$", ln):
            in_dirs = True
            out.append(ln)
            continue
        m = re.match(r'^(\s*)- "(\.\./[^"]+)"(\s*)$', ln) if in_dirs else None
        if m:
            rel = m.group(2)[3:]                       # 去掉 "../"
            new = f'{m.group(1)}- "{(repo / rel).as_posix()}"{m.group(3)}\n'
            out.append(new)
            changed.append(f"{m.group(2)} → {(repo / rel).as_posix()}")
            continue
        if in_dirs and ln.strip() and not ln.lstrip().startswith(("#", "-")):
            in_dirs = False                            # dirs 块结束
        out.append(ln)
    if changed:
        agent_yaml.write_text("".join(out), encoding="utf-8")
    return changed


def _backup(ts: str) -> Path:
    dst = GUARD / f".rerun_backup_{ts}"
    dst.mkdir(parents=True, exist_ok=True)
    for rel in ("runs", "reports", "suites/campus_assistant/_root_causes.yaml"):
        src = GUARD / rel
        if not src.exists():
            continue
        target = dst / rel.replace("/", "__")
        if src.is_dir():
            shutil.copytree(src, target, dirs_exist_ok=True)
        else:
            shutil.copy2(src, target)
    print(f"[备份] → {dst}")
    return dst


def _flip_pending(rc_path: Path, dry: bool) -> list[str]:
    """把「待重跑」的根因条目翻成 fixed。

    为什么不提前翻：一旦标 fixed，这些用例若仍失败，归因完整性校验会
    因「未归因」而**直接拒绝出报告**（实测踩过，树会立刻变红）。
    所以必须**先重跑、再翻状态**，顺序不能倒。
    """
    text = rc_path.read_text(encoding="utf-8")
    lines = text.splitlines(keepends=True)          # 保留行尾，写回不丢格式
    starts = [i for i, l in enumerate(lines) if _BLOCK_RE.match(l)]
    if not starts:
        print("[根因表] 没有识别到任何 RC-* 块，跳过（请检查缩进）")
        return []

    #: 只做「整行替换」，不增删行数——避免索引漂移，也保证 diff 最小
    edits: dict[int, str] = {}
    flipped: list[str] = []
    for bi, s in enumerate(starts):
        e = starts[bi + 1] if bi + 1 < len(starts) else len(lines)
        block = "".join(lines[s:e])
        if PENDING_MARK not in block:
            continue
        rid = _BLOCK_RE.match(lines[s]).group(1)

        cases_at = next((j for j in range(s, e)
                         if lines[j].rstrip() == "    cases:"), None)
        status_at = next((j for j in range(s, e)
                          if lines[j].rstrip() == "    status: open"), None)
        if cases_at is None or status_at is None:
            print(f"[根因表] ⚠ {rid} 有 pending 记号但没找到 cases/status，跳过")
            continue
        n_cases = sum(1 for j in range(cases_at + 1, e)
                      if lines[j].startswith("      - "))
        has_rc = any(lines[j].rstrip() == "    regression_cases:"
                     for j in range(s, e))
        # ⚠ 保留原行尾（本仓库多数文件是 CRLF；统一写 \n 会一次性产生
        #   上千行假 diff，见 MEMORY.md 第 15 条）
        eol = "\r\n" if lines[cases_at].endswith("\r\n") else "\n"

        if n_cases == 0:
            # 用例已转归别的根因（例如 TC-EDGE-022/026 → RC-001、
            # TC-TOOL-021 → RC-004），这里只把 cases 清空。
            # 绝不能再插一个 regression_cases：会造成 YAML 重复键，
            # 整张表直接解析失败。
            edits[cases_at] = f"    cases: []{eol}"
            flipped.append(f"{rid}（cases 已空，仅翻状态）")
        elif has_rc:
            print(f"[根因表] ⚠ {rid} 已有 regression_cases 段，为避免重复键"
                  f"未自动搬运；请手工合并这 {n_cases} 条后再翻状态")
            continue
        else:
            edits[cases_at] = (f"    cases: []{eol}"
                               f"    regression_cases:{eol}")
            flipped.append(f"{rid}（{n_cases} 条 → regression_cases）")
        edits[status_at] = "    status: fixed" + (
            "\r\n" if lines[status_at].endswith("\r\n") else "\n")

    if edits and not dry:
        rc_path.write_text("".join(edits.get(i, l) for i, l in enumerate(lines)),
                           encoding="utf-8")
    print(f"[根因表] 翻转 {len(flipped)} 条：{'、'.join(flipped) or '（无）'}")
    return flipped


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true", help="只打印计划，不执行")
    ap.add_argument("--skip-mutate", action="store_true",
                    help="跳过 mutate-all（约 1h36m）；数字会缺 DR/FPR")
    ap.add_argument("--before-commit", default=DEFAULT_BEFORE_COMMIT,
                    help="被测对象「修复前」版本的提交号")
    ap.add_argument("--worktree", default=str(REPO / "_yxy-before"),
                    help="修复前版本的 git worktree 落点")
    a = ap.parse_args()

    key = os.environ.get("DEEPSEEK_API_KEY", "")
    if not key and not a.dry_run:
        print("❌ 未检测到 DEEPSEEK_API_KEY，权威档（Judge 启用）无法重跑。\n"
              f"   本地密钥文件：{_ENV_FILE}"
              f"（{'已存在但没读到，请检查格式 KEY=VALUE' if _ENV_FILE.exists() else '不存在'}）\n"
              "   两种配法（都不必把 Key 交给任何人）：\n"
              "     · 把 Key 写进上面那个 .env（己 gitignore，我最推荐）\n"
              "     · $env:DEEPSEEK_API_KEY=\"sk-...\"（只对当前终端有效）\n"
              "   ⚠ 注意 `setx` 写入后，**已经在跑的进程/IDE 拿不到**，需在全新终端里跑。\n"
              "   ⚠ 这条 Key 一旦粘贴到聊天记录里就无法撤回，用完请去后台轮换。")
        return 2

    wt = Path(a.worktree)
    plan = [
        ("0", "前置检查 + 备份 runs/ reports/ 根因表"),
        ("1", f"before 档：yxy-agent 回退到 {a.before_commit}（worktree: {wt.name}）"
              f" + 新断言重跑 → healthy-before.json"),
        ("2", "healthy 档（权威值）：当前 yxy-agent + Judge → healthy.json"),
        ("3", "nojudge 档：摘掉 Key 跑确定性模式 → healthy-nojudge.json"),
        ("4", "把待重跑的根因条目翻成 fixed（**必须先重跑再翻**，否则归因校验立刻红）"),
        ("5", "mutate-all 变异全跑（约 1h36m）" +
              ("  ← 已跳过 --skip-mutate" if a.skip_mutate else "")),
        ("6", "重出全部报告 + 权威指标表"),
        ("7", "pytest（含归因完整性校验）"),
    ]
    print("=" * 72)
    print("三档重跑计划")
    print("=" * 72)
    for no, desc in plan:
        print(f"  {no}. {desc}")
    print()
    if a.dry_run:
        print("--dry-run：未执行任何命令。")
        return 0

    ts = time.strftime("%Y%m%d-%H%M%S")
    _backup(ts)
    t0 = time.time()

    # ── 1. before 档 ──────────────────────────────────────────
    print("\n" + "=" * 72 + "\n[1/7] before 档：回退被测对象版本\n" + "=" * 72)
    # ⚠ `git worktree add` 检出的是**整个仓库**在那个提交的状态，
    #   不是只检出 yxy-agent 子目录——所以被测对象在 `<worktree>/yxy-agent`
    #   而不是 `<worktree>` 下面（第一次就是在这儿写错路径白跑一场）。
    before_agent = wt / "yxy-agent"
    entry = before_agent / "agent" / "loop.py"
    if not entry.exists():
        r = subprocess.run(["git", "worktree", "add", str(wt), a.before_commit],
                           cwd=str(REPO), check=False)
        if r.returncode != 0:
            raise SystemExit(f"✗ 创建 worktree 失败（exit {r.returncode}）；"
                             f"若 {wt} 已残留请先 `git worktree remove {wt} --force`")
    if not entry.exists():
        raise SystemExit(f"✗ worktree 里没找到被测对象入口：{entry}"
                         f"\n  检查提交号 {a.before_commit} 是否正确")
    print(f"[被测对象] 修复前版本 = {before_agent}")
    env_before = dict(os.environ)
    env_before["AGENTGUARD_AGENT_ROOT"] = str(before_agent)

    # ⚠ 必须建 mock 数据库：**数据不在 git 里**（`campus.db` 已被 gitignore），
    #   worktree 刚检出时它是空的。而 SQLite 打开不存在/空文件不报错，
    #   只会让所有查询返回空 → 整轮 84 条失败、连性能用例都挂，
    #   看起来像"被测对象崩了"，实际是我们漏建库（实测踩过一次）。
    db = before_agent / "data" / "campus.db"
    builder = before_agent / "data" / "build_mock_db.py"
    if db.stat().st_size == 0 if db.exists() else True:
        print(f"[建库] {db}（0 字节或不存在）→ 跑 {builder.name}")
        if not builder.exists():
            raise SystemExit(f"✗ 找不到建库脚本：{builder}")
        r = subprocess.run([PY, str(builder)], cwd=str(builder.parent),
                           check=False)
        if r.returncode != 0 or not db.exists() or db.stat().st_size == 0:
            raise SystemExit(f"✗ 建库失败（exit {r.returncode}）：{db}")
    print(f"[建库] OK，{db.stat().st_size} 字节")

    # ⚠ 语料同样不在 git 里，而且比数据库更隐蔽：
    #   `configs/agent.yaml :: kb.dirs` 写的是相对路径 `../方案/知识库`，
    #   以 **yxy-agent/ 为基准**解析 —— 在 worktree 里就变成了
    #   `_yxy-before/方案/知识库`（不存在）。
    #   SQLite 缺库会直接崩，这个**不会**：检索静默返回 0 条，
    #   旧版 agent 于是满屏「未找到相关规定」，看着像"修复前一塌糊涂"，
    #   实际是我们没给它语料（实测 42 条失败被夸大成 81 条）。
    #   所以改成指向**真实语料的绝对路径**——顺带保证 before/after 用的是
    #   **同一份语料**，这才是公平对比（语料不属于被测对象的改动范围）。
    fixed = _fix_kb_dirs(before_agent / "configs" / "agent.yaml", REPO)
    print(f"[语料] 已指向真实语料（绝对路径），改了 {len(fixed)} 条：")
    for f in fixed:
        print(f"       {f}")
    _run([PY, "-m", "agentguard.cli", "run",
          "--suite", "campus_assistant", "--agent", "local",
          "--report", "all", "--out", "healthy-before"], env=env_before,
         expect=["runs/healthy-before.json", "reports/healthy-before.html",
                 "reports/healthy-before.md"])

    # ── 2. healthy 档（权威值）────────────────────────────────
    print("\n" + "=" * 72 + "\n[2/7] healthy 档（权威值）\n" + "=" * 72)
    _run([PY, "-m", "agentguard.cli", "run",
          "--suite", "campus_assistant", "--agent", "local",
          "--report", "all", "--out", "healthy",
          "--compare-with", "runs/healthy-before.json"],
         expect=["runs/healthy.json", "reports/healthy.html",
                 "reports/healthy.md"])

    # ── 3. nojudge 档 ────────────────────────────────────────
    print("\n" + "=" * 72 + "\n[3/7] nojudge 档（CI 回归基线）\n" + "=" * 72)
    env_nokey = _env_without_key()
    # ⚠ 先自检再跑：这一档的全部价值就是"确定性"，摘不掉 Key 就白跑一场
    #   （实测：`.env` 里配了 Key 时 `pop` 会被 load_local_env 补回来）。
    _assert_keyless(env_nokey, REPO / "yxy-agent")
    _run([PY, "-m", "agentguard.cli", "run",
          "--suite", "campus_assistant", "--agent", "local", "--no-judge",
          "--report", "all", "--out", "healthy-nojudge"],
         env=env_nokey,
         expect=["runs/healthy-nojudge.json", "reports/healthy-nojudge.html",
                 "reports/healthy-nojudge.md"])

    # ── 4. 翻根因状态 ────────────────────────────────────────
    print("\n" + "=" * 72 + "\n[4/7] 翻转根因状态\n" + "=" * 72)
    _flip_pending(GUARD / "suites" / "campus_assistant" / "_root_causes.yaml",
                  dry=False)

    # ── 5. 变异全跑 ──────────────────────────────────────────
    if a.skip_mutate:
        print("\n[5/7] 跳过 mutate-all（DR / FPR 仍是旧值）")
    else:
        print("\n" + "=" * 72 + "\n[5/7] 变异全跑（约 1h36m）\n" + "=" * 72)
        _run([PY, "-m", "agentguard.cli", "mutate-all",
              "--suite", "campus_assistant", "--agent", "local",
              "--report", "all", "--compare-with", "runs/healthy-before.json"])

    # ── 6. 报告 + 权威指标表 ─────────────────────────────────
    print("\n" + "=" * 72 + "\n[6/7] 重出报告与权威指标表\n" + "=" * 72)
    _run([PY, "tools/regen_reports.py"])
    _run([PY, "-m", "agentguard.cli", "metrics"])

    # ── 7. pytest ────────────────────────────────────────────
    print("\n" + "=" * 72 + "\n[7/7] pytest\n" + "=" * 72)
    rc = _run([PY, "-m", "pytest"], check=False)

    dt = time.time() - t0
    print("\n" + "=" * 72)
    print(f"完成，用时 {dt / 60:.1f} 分钟。")
    print("接下来请核对：")
    print("  1. `python tools/check_reproducible.py`（确定性档应 6 项全绿）")
    print("  2. `git diff runs/ reports/` —— 确认 ARS / DR / FPR 的变化符合预期")
    print("  3. `reports/权威指标表.md` 的数字是**新的唯一数据源**，旧数字作废")
    if rc:
        print("\n⚠ pytest 未全绿，先别提交。")
    return rc


if __name__ == "__main__":
    raise SystemExit(main())
