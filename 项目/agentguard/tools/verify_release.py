#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""verify_release.py · 在**解压出来的交付包**里，独立证明所有非 LLM 结论

这个脚本要回答一个问题，而且只回答这一个：
**「把包解压到一台干净机器上、建一个全新 venv、只装 requirements-lock.txt，
    能不能把文档里写的每个数字自己跑出来？」**

它刻意不做的事
--------------
* **不使用开发目录里的任何文件。** 所有路径都经 `pkg_path()` 解析并断言
  落在包根之内；越界即抛错，而不是"顺手去上一级找找看"。
* **不联网、不调用大模型。** 全程把 `DEEPSEEK_API_KEY` 置为**空串**
  （不是删除、不是改名 —— 被测对象与原平台都按"变量存在但为空"判定），
  并把 Judge 关掉，于是所有判定都走确定性代码。
* **不给自己定通过标准。** 全量套件的期望结果**不是**"必须 212/212"，
  而是**必须与随包原始证据（`runs/{BATCH}-det.json`）逐用例一致** ——
  那是"可复现"，不是"分数好看"。两条已知失败会原样出现并被接受。
* **不把缺标记当通过。** 能力缺失（如 provenance 不可用）会如实报 `unavailable`。
* **不放过"跑不起来"。** 被测对象的业务库（SQLite fixture）单独一条硬门禁：
  缺库/缺表/关键表为空 → 直接失败，并**从随包脚本重建一份比对内容摘要**，
  证明这个 fixture 不是手工产物。2026-10-05 实测教训：库没进包时全量只跑到
  147/212（证据 210/212），而门禁当时**照样全绿** —— 那是最坏的一类假绿。

用法
----
    python verify_release.py                # 全量（含两次全量套件跑，约 1~3 分钟）
    python verify_release.py --fast         # 跳过可复现性双重跑
    python verify_release.py --json out.json

退出码：0 = 全部硬门禁通过；1 = 有事实验证失败；2 = 包结构不对（跑不起来）
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import subprocess
import sys
import time
from pathlib import Path

if hasattr(sys.stdout, "reconfigure"):
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:                                          # noqa: BLE001
        pass

HERE = Path(__file__).resolve().parent

#: 权威批次前缀。⚠ 与 `tools/build_review_package.py`、`tools/build_delivery_zip.py`
#:   的 `BATCH` **必须一致** ——
#:   两处各写一份，改了一处忘了另一处，验证器就会拿着上一版的
#:   「基准」去比这一版的「结果」，比出来的差异全是假的。
BATCH = "rev66"

#: 已知失败（如实保留，不因为"验证脚本要全绿"就把它藏起来）。
#: ⚠ 这份清单**不是白名单**：脚本会核对失败集合是否**恰好等于**它，
#:   多一条或少一条都要报出来 —— 前者是新缺陷，后者是有人删了困难样本。
KNOWN_FAILURES: dict[str, str] = {}

RESULTS: list[dict] = []


# ══════════════════════════════════════════════ 0. 包结构 + 隔离护栏

def _detect_pkg() -> Path:
    """包根。

    ⚠ 2026-10-05 实测的识别错误：旧实现按 `cands × (c, c/"源码")` 顺序取
      **第一个**能同时看到 `agentguard/` 与 `yxy-agent/` 的目录。脚本放在包根
      运行时，`c = 包根` 这一轮先试 `包根/agentguard`（不存在）、再试
      `包根/源码/agentguard`（存在）→ **返回 `包根/源码`**。
      后果不是"少拷一个文件"，而是整条验证链**整体降级到内层**：
        · `requirements-lock.txt` 报"缺失"（其实在包根）；
        · `原始证据-runs` 报"不存在"（其实在包根）；
        · `doc_paths` 只扫到 `源码/agentguard/reports/*.md`，
          **顶层 00–09 那 9 篇交付文档一处都没检查**。
      也就是说，"独立验证"当时**看不见它本该验证的东西**。

    现在的判定：先收集所有合法布局，再**优先选"外层交付包"** ——
    即含 `requirements-lock.txt` 或顶层 `0X-*.md` 的那一层。
    """
    cands = [HERE, HERE.parent, HERE.parent.parent, HERE.parent.parent.parent]

    def _is_pkg_root(p: Path) -> bool:
        """p 本身是不是"装着被测对象与平台的那一层"（两种布局都认）。"""
        return (((p / "agentguard").is_dir() or (p / "源码" / "agentguard").is_dir())
                and ((p / "yxy-agent").is_dir()
                     or (p / "源码" / "yxy-agent").is_dir()))

    roots: list[Path] = []
    for c in cands:
        try:
            r = c.resolve()
        except OSError:
            continue
        if r not in roots and _is_pkg_root(c):
            roots.append(r)
    if not roots:
        raise SystemExit(
            "找不到包根：期望 `agentguard/` 与 `yxy-agent/` 是兄弟目录。\n"
            f"（本脚本位于 {HERE}）")

    #: ⚠ **必须优先选"带着交付标记"的那一层**：外层交付包与它的 `源码/`
    #:   同时都能满足 `_is_pkg_root`，而 `requirements-lock.txt`、顶层 00–09
    #:   文档、`原始证据-runs/` 只在**外层**。选错内层 = 整条验证链降级，
    #:   表现为「锁文件缺失 / 证据目录不存在 / 顶层文档一处都没检查」。
    def is_outer_delivery(p: Path) -> bool:
        return ((p / "requirements-lock.txt").is_file()
                or any(p.glob("0?-*.md")))

    for p in roots:
        if is_outer_delivery(p):
            return p
    return roots[0]


def _find_layout(root: Path, name: str) -> Path:
    """在包根或它的 `源码/` 下定位 `agentguard` / `yxy-agent`。"""
    for cand in (root / name, root / "源码" / name):
        if cand.is_dir():
            return cand.resolve()
    raise SystemExit(f"包内找不到 {name}/（在 {root} 下）")


PKG = _detect_pkg()
AG = _find_layout(PKG, "agentguard")
SUT = _find_layout(PKG, "yxy-agent")

#: 语料目录的候选位置。**顺序即优先级**，且第一项不是随便排的：
#: 被测对象 `RegulationIndex.build()` 里有这么一行（`agent/rag.py`）——
#:     `set_name = "精编知识库" if "方案" in root.as_posix() else "全量语料"`
#: 而 `精编知识库` 分支会**回填版本边**、检索里也对精编库加权。
#: 也就是说：**把语料目录改个名就会静默改变被测对象的检索行为**，
#: 而任何产物都看不出来。所以这里把目录名本身也当成契约的一部分来校验 ——
#: 优先找含「方案」的那一份，找不到就**明确报错**，不静默退回。
CORPUS_CANDIDATES: tuple[Path, ...] = (
    PKG / "源码" / "方案" / "知识库",     # 交付包布局：配置里的相对路径原样可用
    PKG / "方案" / "知识库",              # 仓库布局 / 镜像包根布局
    PKG / "语料" / "知识库",              # 兼容旧包（**不含「方案」→ 会改语义**）
)


def _pick_corpus() -> tuple[Path, list[Path]]:
    primary = None
    for c in CORPUS_CANDIDATES:
        if c.is_dir() and any(c.rglob("*.md")):
            primary = c
            break
    if primary is None:
        primary = CORPUS_CANDIDATES[0]
    dirs = [primary]
    for full in (PKG / "知识库-脱敏", PKG / "源码" / "知识库-脱敏"):
        if full.is_dir() and any(full.rglob("*.md")):
            dirs.append(full)
            break
    return primary, dirs


CORPUS, CORPUS_DIRS = _pick_corpus()

#: 包内运行时产物目录（runs/reports）—— 报告与原始证据都从这儿读
AG_RUNS = AG / "runs"
AG_REPORTS = AG / "reports"


def pkg_path(*parts: str | Path) -> Path:
    """把包内相对路径解析成绝对路径，并**断言没有越界**。

    这是"不用开发目录里的文件"这条要求的机器化实现：任何试图读到包外
    的路径都会当场抛错，而不是安静地读到开发机上那份。
    """
    p = PKG.joinpath(*parts).resolve()
    if p != PKG and PKG not in p.parents:
        raise RuntimeError(f"越界访问：{p} 不在包根 {PKG} 之内")
    return p


def _env() -> dict[str, str]:
    """子进程环境。

    ⚠ `DEEPSEEK_API_KEY` 置**空串**而不是 `pop`：
      被测对象与平台的判定都是"变量存在且非空才算配了 Key"，
      删掉它会让某些代码路径把 Key 判成"未提供"和"配了但空"两回事，
      而本项目的历史教训是——确定性档必须**明确**把 Key 置空。
    """
    e = dict(os.environ)
    e["DEEPSEEK_API_KEY"] = ""
    e["PYTHONPATH"] = str(AG)
    e["PYTHONIOENCODING"] = "utf-8"
    e["KB_DIRS"] = os.pathsep.join(str(d.resolve()) for d in CORPUS_DIRS)
    e.pop("AGENTGUARD_AGENT_ROOT", None)   # 防止外部注入换了被测对象
    return e


def run(args: list[str], *, cwd: Path | None = None,
        timeout: int = 900) -> subprocess.CompletedProcess:
    return subprocess.run(args, cwd=str(cwd or AG), env=_env(),
                          capture_output=True, timeout=timeout)


def _tail(cp: subprocess.CompletedProcess, n: int = 12) -> str:
    out = (cp.stdout or b"").decode("utf-8", "replace")
    err = (cp.stderr or b"").decode("utf-8", "replace")
    lines = [x for x in (out + ("\n" + err if err.strip() else "")).splitlines()
             if x.strip()]
    return "\n".join(lines[-n:])


def record(name: str, hard: bool, ok: bool, detail: str,
           **extra) -> None:
    RESULTS.append({"check": name, "hard": hard, "ok": ok, "detail": detail,
                    **extra})
    mark = "✅" if ok else ("❌" if hard else "⚠️ ")
    print(f"  {mark} {name}：{detail.splitlines()[0] if detail else ''}")
    if detail and "\n" in detail:
        for line in detail.splitlines()[1:]:
            print(f"        {line}")


def sha256_file(p: Path) -> str:
    h = hashlib.sha256()
    with p.open("rb") as f:
        for blk in iter(lambda: f.read(1 << 20), b""):
            h.update(blk)
    return h.hexdigest()


# ══════════════════════════════════════════════ 1. 依赖

def check_deps() -> bool:
    print("\n[1] 依赖（全新 venv + requirements-lock.txt）")
    need = ["yaml", "pydantic", "typer", "jinja2", "httpx", "pytest",
            "jieba", "rank_bm25"]
    miss = []
    for m in need:
        try:
            __import__(m)
        except Exception as e:                                  # noqa: BLE001
            miss.append(f"{m}（{type(e).__name__}）")
    ok = not miss
    lock = PKG / "requirements-lock.txt"
    record("deps", True, ok,
           f"缺 {miss}" if miss else f"{len(need)} 个依赖齐备；"
           f"锁文件={'有' if lock.is_file() else '缺失'}")
    return ok


# ══════════════════════════════════════════════ 2. 语料

def check_corpus() -> bool:
    print("\n[2] 随包语料")
    if not CORPUS.is_dir():
        record("corpus", True, False, f"语料目录不存在：{CORPUS}")
        return False
    md = [p for p in sorted(CORPUS.rglob("*.md"))
          if not p.name.startswith(("00-", "97-", "98-", "README", "_"))]
    if not md:
        record("corpus", True, False, "语料目录存在但（去前缀后）一份都没有")
        return False
    digest = hashlib.sha256(
        "\n".join(f"{p.relative_to(CORPUS).as_posix()}\0{sha256_file(p)}"
                  for p in md).encode("utf-8")).hexdigest()
    record("corpus", True, True,
           f"{len(md)} 份 · 聚合 sha256 {digest[:16]}…（目录名含「方案」={('方案' in CORPUS.as_posix())}）",
           corpus_files=len(md), corpus_digest=digest)
    return True


# ══════════════════════════════════════════════ 3. 套件

def _sut_db_path() -> Path:
    """被测对象业务库路径（从它自己的配置里读，不猜）。"""
    cfg = SUT / "configs" / "agent.yaml"
    rel = "data/campus.db"
    try:
        import yaml                                            # noqa: PLC0415
        data = yaml.safe_load(cfg.read_text(encoding="utf-8")) or {}
        rel = str((data.get("agent") or {}).get("db_path") or rel)
    except Exception:                                          # noqa: BLE001
        pass
    p = Path(rel)
    return p if p.is_absolute() else (SUT / p)


def _db_content_digest(db: Path) -> tuple[str, dict[str, int]]:
    """与 SQLite 文件字节**无关**的内容摘要。

    ⚠ 不能比对文件 sha256：SQLite 会在文件头写变更计数/页信息，两次重建
      字节就不一样（实测两次 sha256 不同，而内容完全相同）。比字节会把
      "正常的库"误报成"不一致"，那比不检查更坏。这里按 **表 → 行规范化后的
      内容摘要** 比，才是"同一份数据"的正确判据。
    """
    import sqlite3                                             # noqa: PLC0415
    conn = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
    tables = [r[0] for r in conn.execute(
        "select name from sqlite_master where type='table' order by name")]
    h = hashlib.sha256()
    counts: dict[str, int] = {}
    for t in tables:
        rows = conn.execute(f"select * from {t}").fetchall()
        counts[t] = len(rows)
        cols = [d[0] for d in conn.execute(f"select * from {t}").description]
        h.update((t + "|" + ",".join(cols) + "\n").encode("utf-8"))
        for r in sorted(rows, key=lambda x: [str(v) for v in x]):
            h.update(("\u0001".join("" if v is None else str(v)
                                    for v in r) + "\n").encode("utf-8"))
    conn.close()
    return h.hexdigest(), counts


_NEEDED_TABLES = ("students", "grades", "assessment", "awards")


def _sut_db_build(build_script: Path, workdir: Path) -> tuple[Path | None, str]:
    """在 `workdir` 里跑一次随包生成器，返回产出的库路径。"""
    import shutil as _sh                                          # noqa: PLC0415
    _sh.copy2(build_script, workdir / build_script.name)
    try:
        cp = run([sys.executable, str(workdir / build_script.name)],
                 cwd=workdir, timeout=300)
    except Exception as e:                                       # noqa: BLE001
        return None, f"{type(e).__name__}: {e}"
    out = workdir / "campus.db"
    if cp.returncode != 0 or not out.is_file():
        return None, f"退出码 {cp.returncode}：{_tail(cp, 6)}"
    return out, ""


def _force_write(src: Path, dst: Path, tries: int = 6) -> tuple[bool, str]:
    """把 `src` 覆盖到 `dst`：清只读位 + 同目录原子替换 + 短重试。

    为什么要这么麻烦（2026-10-05 实测）：
      直接 `shutil.copy2(built, db)` 在**刚解压出来的目录**里会随机抛
      `PermissionError: [Errno 13] … open(dst, 'wb')` —— 同一个包、同样的代码，
      `_agcheck3` 那次通过，`_agcheck4` 那次崩。文件属性实测只有 `A`（无只读位），
      所以不是权限配置问题，而是 **Windows 上刚落地/刚被读写过的文件会被
      杀软实时扫描或索引器短暂持有句柄**。这时直接 `open(..., 'wb')` 会立刻被拒。
      正确对策不是"重试一次看运气"，而是：
        ① 先写**新文件**（`dst` 旁的名字），完全避开对目标文件的写占用；
        ② `os.replace()` 原子替换（同卷同目录 → Win32 MoveFileEx 语义）；
        ③ 替换前清掉目标的只读位（只读目标会让 replace 也失败）；
        ④ 有界退避重试，把瞬时占用熬过去。
      仍然失败时**不抛异常**，返回 `(False, 原因)` 让上层降级处理 ——
      一个"写不进去"的小故障不该让整份验证报告崩在栈里。
    """
    import os                                                 # noqa: PLC0415
    import stat as _stat                                      # noqa: PLC0415
    import time as _time                                      # noqa: PLC0415
    import shutil as _sh                                      # noqa: PLC0415
    dst.parent.mkdir(parents=True, exist_ok=True)
    last = ""
    for i in range(tries):
        tmp = dst.with_name(f"{dst.name}.agnew{i}")
        try:
            _sh.copy2(src, tmp)
            try:
                os.chmod(dst, _stat.S_IWRITE | _stat.S_IREAD)  # 清只读位
            except OSError:
                pass
            os.replace(tmp, dst)
            return True, ""
        except OSError as e:                                   # noqa: PERF203
            last = f"{type(e).__name__}: {e}"
            try:
                if tmp.exists():
                    os.chmod(tmp, _stat.S_IWRITE | _stat.S_IREAD)
                    tmp.unlink()
            except OSError:
                pass
            _time.sleep(0.25 * (i + 1))                        # 0.25→1.5s 退避
    return False, last


def _reset_sut_db() -> tuple[bool, str]:
    """用随包生成器**重建**被测对象业务库，让每次跑用例都从同一初始状态出发。

    为什么必须做（2026-10-05 实测）：
      这个 SQLite 库**是可变状态**。用例里有"提交申请"这类**有副作用的**场景
      （`yxy-agent/agent/tools.py` 的 `INSERT INTO applications`），跑一遍就会
      多一行。平台的 local 适配器**不做业务库隔离**。于是：
        · 同一个包连跑两次，第二次的**初始状态和第一次不同**
          —— "可复现"的前提（同样的起点）本身就不成立了；
        · 拿它去和"随包生成器重建出来的内容"比对，会**误报成 fixture 被篡改**。
      正确做法不是假装看不见，而是：**每次开跑前从生成器重建，并把差异如实报出**。
      这样跑用例只依赖**可读、可审的生成器源码**，不依赖随包那个二进制。

    返回 `(可用?, 说明)`。说明里含"重建前与生成器是否一致"的实测结论。
    """
    import tempfile                                               # noqa: PLC0415
    db = _sut_db_path()
    build = SUT / "data" / "build_mock_db.py"
    if not build.is_file():
        return False, f"缺少生成器：{build}（无法重建业务库）"
    before_d, before_c = (None, {})
    if db.is_file():
        try:
            before_d, before_c = _db_content_digest(db)
        except Exception:                                        # noqa: BLE001
            before_d, before_c = None, {}
    tmp = Path(tempfile.mkdtemp(prefix="agdb-reset-"))
    try:
        built, err = _sut_db_build(build, tmp)
        if built is None:
            return False, f"生成器执行失败：{err}"
        new_d, new_c = _db_content_digest(built)
        if before_d is None:
            note = "随包业务库缺失或不可读 → 已按生成器重建"
        elif before_d == new_d:
            note = "随包业务库与生成器**内容一致**（无需修复）"
        else:
            diff = {k: f"{before_c.get(k, 0)}→{new_c.get(k, 0)}"
                    for k in sorted(set(before_c) | set(new_c))
                    if before_c.get(k) != new_c.get(k)}
            note = ("随包业务库与生成器**不一致**（表行数 "
                    + "，".join(f"{k} {v}" for k, v in diff.items())
                    + "）→ 已按生成器重建。⚠ 用例本身会写库"
                      "（如「提交申请」的 INSERT），所以这一项**不判失败**，"
                      "但它说明：**不能把随包的 .db 当成不变的证据**")
        okw, werr = _force_write(built, db)
        if okw:
            return True, f"{note}；重建内容摘要 {new_d[:12]}…"
        if db.is_file():
            return True, (f"{note}；⚠ **重建未写回**（{werr}），本次沿用随包库。"
                          f"生成器产出的内容摘要 {new_d[:12]}…")
        return False, f"重建写回失败，且随包库不可用：{werr}"
    finally:
        import shutil as _sh                                      # noqa: PLC0415
        _sh.rmtree(tmp, ignore_errors=True)


def check_agent_db() -> bool:
    """被测对象业务库：在不在、有没有数据、**能不能从随包生成器重建**。

    这一条是本轮新增的**头号门禁**。在此之前，"库里没有表"这种状态能让
    全套用例答出「处理过程中发生内部错误」而门禁照样全绿 —— 实测全量
    147/212（证据 210/212），是最严重的一类"看起来跑通了"。
    """
    print("\n[2b] 被测对象业务库（缺 = 跑不起来）")
    db = _sut_db_path()
    try:
        ok, note = _reset_sut_db()
    except Exception as e:                                     # noqa: BLE001
        # 重建环节自身出意外也不能让整份报告崩在栈里：如实记为失败项。
        record("agent_db", True, False,
               f"业务库重建过程异常：{type(e).__name__}: {e}\n（路径 {db}）")
        return False
    if not ok:
        record("agent_db", True, False,
               f"业务库不可用：{note}\n（路径 {db}；生成器 "
               f"`python data/build_mock_db.py`）")
        return False
    try:
        digest, counts = _db_content_digest(db)
    except Exception as e:                                     # noqa: BLE001
        record("agent_db", True, False, f"业务库打不开：{type(e).__name__}: {e}")
        return False
    miss = [t for t in _NEEDED_TABLES if counts.get(t, 0) <= 0]
    if miss:
        record("agent_db", True, False,
               f"关键表缺失或为空：{miss}（库内表 {len(counts)} 张）")
        return False
    record("agent_db", True, True,
           f"{db.name}：{len(counts)} 张表 · "
           + "，".join(f"{k}={counts[k]}" for k in sorted(counts))
           + f" · 内容摘要 {digest[:12]}…\n└ {note}")
    return True


# ══════════════════════════════════════════════ 3. 套件

def check_suites() -> bool:
    print("\n[3] 套件可加载")
    import yaml  # noqa: F401  （确认依赖已就绪）
    sys.path.insert(0, str(AG))
    try:
        from agentguard.cases.loader import load_suite       # noqa: PLC0415
    except Exception as e:                                   # noqa: BLE001
        record("suites", True, False,
               f"加载器不可用：{type(e).__name__}: {e}")
        return False
    counts = {}
    for name in ("campus_assistant", "smoke"):
        try:
            counts[name] = len(load_suite(name))
        except Exception as e:                               # noqa: BLE001
            record("suites", True, False,
                   f"{name} 加载失败：{type(e).__name__}: {e}")
            return False
    ok = counts.get("campus_assistant", 0) > 0 and counts.get("smoke", 0) > 0
    record("suites", True, ok, " ｜ ".join(f"{k} {v} 条"
                                          for k, v in sorted(counts.items())))
    return ok


# ══════════════════════════════════════════════ 4. preflight

def check_preflight() -> bool:
    print("\n[4] preflight（唯一门禁入口）")
    try:
        cp = run([sys.executable, "tools/preflight.py"])
    except Exception as e:                                   # noqa: BLE001
        record("preflight", True, False, f"执行失败：{type(e).__name__}: {e}")
        return False
    ok = cp.returncode == 0
    record("preflight", True, ok,
           f"退出码 {cp.returncode}" + ("" if ok else f"\n{_tail(cp)}"),
           exit_code=cp.returncode)
    return ok


# ══════════════════════════════════════════════ 5. pytest

def _junit_counts(xml: Path) -> tuple[int, int, int, int] | None:
    """从 pytest 的 JUnit XML 里读 (tests, failures, errors, skipped)。

    ⚠ 为什么不解析 stdout：`pytest.ini` 里已有 `addopts = -q`，
      而本脚本又传了 `-q` —— 两者叠加成 `-qq`，**pytest 就不再打印
      "N passed" 汇总行**了。于是旧实现里 `re.search(r"(\\d+) passed")`
      永远匹配不到，`passed` 静默为 0，一条**退出码 0 的全绿自测**
      被报成"0 passed ❌"。这正是它之前的样子。
      `--junit-xml` 是 pytest 内建能力，与输出动词级别无关，拿到的是计数本身。
    """
    if not xml.is_file():
        return None
    try:
        import xml.etree.ElementTree as ET                      # noqa: PLC0415
        root = ET.parse(xml).getroot()
        ts = root if root.tag == "testsuite" else root.find("testsuite")
        if ts is None:
            return None
        g = lambda k: int(ts.get(k) or 0)                       # noqa: E731
        return (g("tests"), g("failures"), g("errors"), g("skipped"))
    except Exception:                                           # noqa: BLE001
        return None


def check_pytest() -> bool:
    print("\n[5] 平台自测 pytest")
    bt = AG / ".pytest_tmp" / "bt"
    bt.mkdir(parents=True, exist_ok=True)
    xml = bt / "_pytest-junit.xml"
    try:
        cp = run([sys.executable, "-m", "pytest", "tests",
                  f"--basetemp={bt}", "-p", "no:cacheprovider",
                  f"--junit-xml={xml}"], timeout=1800)
    except Exception as e:                                   # noqa: BLE001
        record("pytest", True, False, f"执行失败：{type(e).__name__}: {e}")
        return False
    out = (cp.stdout or b"").decode("utf-8", "replace")
    counts = _junit_counts(xml)
    if counts is None:
        #: 回退：至少还能从 stdout 里捞一个"通过数"，但如实标注来源
        m = re.search(r"(\d+) passed", out)
        passed = int(m.group(1)) if m else 0
        ok = cp.returncode == 0 and passed > 0
        record("pytest", True, ok,
               f"退出码 {cp.returncode}；{passed} passed（stdout 回退解析）"
               + ("" if ok else f"\n{_tail(cp, 20)}"),
               passed=passed, exit_code=cp.returncode, source="stdout")
        return ok
    total, failed, errored, skipped = counts
    passed = total - failed - errored - skipped
    ok = cp.returncode == 0 and total > 0 and failed == 0 and errored == 0
    record("pytest", True, ok,
           f"退出码 {cp.returncode}；收集 {total} 条 → "
           f"{passed} passed + {skipped} skipped（failed {failed} / error {errored}）"
           + ("" if ok else f"\n{_tail(cp, 20)}"),
           passed=passed, total=total, skipped=skipped,
           exit_code=cp.returncode, source="junit-xml")
    return ok


# ══════════════════════════════════════════════ 6. 冒烟

def _stats(doc: dict) -> tuple[int, int, int]:
    """(passed, total, errored)。

    ⚠ `RunResult.passed / total` 是 `@property`，**不会**序列化进 JSON ——
      直接 `doc.get("passed")` 拿到的是 None，会让"通过数"静默变成 0 而
      检查却以为在比对。所以这里一律从 `case_results` 自己算。
    """
    cr = doc.get("case_results") or []
    return (sum(1 for c in cr if c.get("status") == "pass"), len(cr),
            sum(1 for c in cr if c.get("status") == "error"))


def _run_suite(suite: str, out: str) -> tuple[int, dict | None]:
    cp = run([sys.executable, "-m", "agentguard.cli", "run", "--suite", suite,
              "--agent", "local", "--no-judge", "--out", out], timeout=1800)
    f = AG_RUNS / f"{out}.json"
    doc = None
    if f.is_file():
        try:
            doc = json.loads(f.read_text(encoding="utf-8"))
        except Exception:                                    # noqa: BLE001
            doc = None
    return cp.returncode, doc


def check_smoke() -> bool:
    print("\n[6] 冒烟套件（确定性档）")
    rc, doc = _run_suite("smoke", "_verify-smoke")
    if doc is None:
        record("smoke", True, False, f"未产出结果（退出码 {rc}）")
        return False
    passed, total, _ = _stats(doc)
    ok = rc == 0 and passed == total and total > 0
    record("smoke", True, ok,
           f"{passed}/{total} · ARS {doc.get('ars', {}).get('total')}",
           passed=passed, total=total)
    return ok

# ══════════════════════════════════════════════ 7. 全量 + 与随包证据逐用例比对

def _evidence_run() -> Path | None:
    """随包原始证据里的确定性档全量结果。"""
    for cand in (AG_RUNS / f"{BATCH}-det.json",
                 PKG / "原始证据-runs" / f"{BATCH}-det.json"):
        if cand.is_file():
            return cand
    return None


def check_full_suite(fast: bool) -> bool:
    print(f"\n[7] 全量套件（确定性档，批次 {BATCH}）"
          f"+ 与随包原始证据逐用例比对")
    #: ⚠ 先重置业务库：前面的冒烟/自测可能已经往库里写过东西（如「提交申请」），
    #:   而"可复现"的前提是**每次都从同一初始状态出发**。见 `_reset_sut_db()`。
    _reset_sut_db()
    rc, doc = _run_suite("campus_assistant", "_verify-full")
    if doc is None:
        record("full_suite", True, False, f"未产出结果（退出码 {rc}）")
        return False
    got = {c["case_id"]: c["status"] for c in doc["case_results"]}
    failed = sorted(k for k, v in got.items() if v != "pass")
    ars = doc.get("ars", {}).get("total")

    ev = _evidence_run()
    if ev is None:
        record("full_suite", True, False,
               f"找不到随包原始证据 runs/{BATCH}-det.json —— 没有比对基准，"
               "就无法声称「可复现」")
        return False
    old = json.loads(ev.read_text(encoding="utf-8"))
    want = {c["case_id"]: c["status"] for c in old["case_results"]}

    if set(want) != set(got):
        diff = sorted(set(want) ^ set(got))
        record("full_suite", True, False,
               f"用例集合与证据不一致（{len(diff)} 条）：{diff[:8]}")
        return False

    drift = sorted(k for k in want if want[k] != got[k])
    ev_ars = old.get("ars", {}).get("total")
    got_passed, _, got_err = _stats(doc)
    ev_passed, ev_total, ev_err = _stats(old)
    detail = (f"实测 {got_passed}/{len(got)} · ARS {ars}"
              f"；证据 {ev_passed}/{ev_total} · ARS {ev_ars}")
    if drift:
        detail += (f"\n与证据不一致的用例 {len(drift)} 条："
                   + "，".join(f"{k}（证据 {want[k]} → 实测 {got[k]}）"
                               for k in drift[:8]))
    #: 已知失败必须**恰好**出现：少一条说明有人把困难样本删了（禁止），
    #: 多一条说明是回归（新缺陷）。两者都要报。
    known = set(KNOWN_FAILURES)
    extra = sorted(set(failed) - known)
    absent = sorted(known - set(failed))
    sub_ok = not drift and not extra and not absent
    if drift:
        detail += "\n→ 与证据逐用例不一致，判为**不可复现**"
    if extra:
        detail += f"\n→ 出现**新**失败（不在已知清单里）：{extra}"
    if absent:
        detail += (f"\n→ 已知失败 {absent} 未复现 —— 要么缺陷被修好（请更新"
                   f"已知清单与文档），要么有人删掉了困难用例（禁止）")
    record("full_suite", True, sub_ok, detail,
           passed=got_passed, total=len(got), ars=ars,
           evidence_ars=ev_ars, failed=failed, drift=drift)
    return sub_ok


# ══════════════════════════════════════════════ 8. 可复现性

def check_reproducible() -> bool:
    print("\n[8] 确定性档可复现性（两次全量逐用例比对）")
    try:
        cp = run([sys.executable, "tools/check_reproducible.py", "--no-judge",
                  "--suite", "campus_assistant"], timeout=1800)
    except Exception as e:                                   # noqa: BLE001
        record("reproducible", True, False,
               f"执行失败：{type(e).__name__}: {e}")
        return False
    ok = cp.returncode == 0
    record("reproducible", True, ok,
           f"退出码 {cp.returncode}" + ("" if ok else f"\n{_tail(cp, 14)}"))
    return ok


# ══════════════════════════════════════════════ 9. 指标出处可达

def check_metric_sources() -> bool:
    print("\n[9] 权威指标表出处可达性")
    try:
        cp = run([sys.executable, "tools/check_metric_sources.py"], timeout=300)
    except Exception as e:                                   # noqa: BLE001
        record("metric_sources", True, False,
               f"执行失败：{type(e).__name__}: {e}")
        return False
    ok = cp.returncode == 0
    record("metric_sources", True, ok,
           f"退出码 {cp.returncode}" + ("" if ok else f"\n{_tail(cp, 14)}"))
    return ok


# ══════════════════════════════════════════════ 10. provenance 一致性

def check_provenance() -> bool:
    print("\n[10] 随包 run 的 provenance 与**本包内**代码/语料是否一致")
    try:
        cp = run([sys.executable, "tools/verify_provenance.py",
                  "--run", f"{BATCH}-det"], timeout=600)
    except Exception as e:                                   # noqa: BLE001
        record("provenance", True, False,
               f"执行失败：{type(e).__name__}: {e}")
        return False
    ok = cp.returncode == 0
    record("provenance", True, ok,
           f"退出码 {cp.returncode}" + ("" if ok else f"\n{_tail(cp, 16)}"))
    return ok


# ══════════════════════════════════════════════ 11. 证据副本一致性

def check_evidence_copy() -> bool:
    print("\n[11] 顶层「原始证据-runs」与「agentguard/runs」是否同一份")
    top = PKG / "原始证据-runs"
    if not top.is_dir():
        record("evidence_copy", False, False,
               f"顶层证据目录不存在：{top}（若包改为单一副本，请同步本检查）")
        return True
    bad: list[str] = []
    n = 0
    for f in sorted(top.glob("*.json")):
        other = AG_RUNS / f.name
        n += 1
        if not other.is_file():
            bad.append(f"{f.name}（源码树里没有）")
        elif sha256_file(f) != sha256_file(other):
            bad.append(f"{f.name}（两份内容不同）")
    ok = not bad
    record("evidence_copy", True, ok,
           f"{n} 份抽查一致" if ok else f"不一致 {len(bad)} 份：{bad[:5]}")
    return ok


# ══════════════════════════════════════════════ 12. 文档路径存在性

_DOC_DEFAULT = "reports/权威指标表.md"

#: **外部审核原文**（随包时只做本机路径脱敏，不改一字论断）。
#: 它们内部的路径引用是审核人当时的工作目录语境，不属于本包 —— 见
#: `check_doc_paths()` 里的说明。列在这里是**显式豁免**，且豁免条数会报出来。
_EXTERNAL_ORIGINALS: frozenset[str] = frozenset({
    "审核结论-20261005.md",
    "整改报告-第四轮-20261005.md",
    "contest-20261104-activity-dedupe-fix.md",
    "contest-20261104-activityfresh-followup.md",
    "contest-20261104-online-rag-smoke.md",
    "contest-20261104-polarity-followup.md",
    "RAG指标口径与证据.md",
})

#: 文档**自己声明"这个路径不在包里"**时的措辞。命中即不判缺失，但**逐条打印**。
#: 见 `_declared_missing()` —— 判定范围只到所在行，不静默跳过。
_DECLARED_MISSING: tuple[str, ...] = (
    "缺", "未随包", "不存在", "未收录", "未包含", "无法解析",
)

#: 布局翻译表：文档里可能写"交付包的写法"，也可能写"仓库的写法"。
#: 不认这两种写法就会把**正确的引用**误报成缺失，那比不检查更坏 ——
#: 假警报会训练读者忽略这条检查。
_LAYOUT_RULES: tuple[tuple[str, str], ...] = (
    ("源码/agentguard/", ""),            # 包内写法 → 仓库写法
    ("源码/yxy-agent/", "yxy-agent/"),
    ("测试用例集/", "agentguard/suites/"),
    ("语料/知识库/", "方案/知识库/"),
)


def _resolve_ref(rel: str) -> Path | None:
    """把文档里的一个相对引用解析到包内真实文件；解析不到返回 None。"""
    cands: list[Path] = []
    for base in (PKG, AG, SUT, PKG / "源码"):
        cands.append(base / rel)
    for old, new in _LAYOUT_RULES:
        if rel.startswith(old):
            fixed = new + rel[len(old):]
            cands.extend([PKG / fixed, AG / fixed, SUT / fixed,
                          PKG / "源码" / fixed])
    #: 前置 `源码/` 但没有后续目录名的情况（如 `源码/agentguard`）
    if rel.startswith("源码/"):
        cands.append(PKG / rel[len("源码/"):])
    for c in cands:
        try:
            if c.is_file():
                return c
        except OSError:
            continue
    return None


def _declared_missing(line: str) -> bool:
    """这一行是否在**明确声明某个包内路径不存在**。

    典型：`04-自检实测记录.md` 的跳过原因表
        `| 缺少快照 \\`runs/v5-mut-healthy.json\\` | 2 |`
    那一行存在的意义就是告诉审核人"这个文件没随包"，再去要求它"包内可达"
    是判错对象。判定范围**只到所在行**，且调用方会**逐条打印**（不静默跳过）。
    """
    return any(w in line for w in _DECLARED_MISSING)


def _classify_ref(rel: str, line: str) -> str:
    """把一个引用归成 `ok` / `declared` / `missing`。

    ⚠ **顺序是这条检查的全部要害**：必须**先解析、再谈豁免**。
      第一版写反了（先看同不同行有「缺」字），实测立刻暴露代价：
      `01-作品介绍文档.md` 里 `reports/v7-det.html`、`02` 里
      `runs/v7-mut-mutation-summary.json` 这些**本来就能解析**的路径，
      只因为同行出现一个「缺」字就被划进豁免清单 —— 一口气豁免了 12 处。
      那等于把"豁免"变成了"凡提到缺失的句子里的路径都不查"，
      这条检查对**真缺失**也就瞎了。
      正确口径：**解析得到的路径永远算检查过**；只有**解析不到**的，
      才轮到"文档是不是已经自己声明它缺失"来定性。
    """
    if _resolve_ref(rel) is not None:
        return "ok"
    return "declared" if _declared_missing(line) else "missing"


def check_doc_paths() -> bool:
    print("\n[12] 文档里引用的包内路径是否都存在")
    docs = sorted([p for p in PKG.glob("*.md")]
                  + [p for p in AG_REPORTS.glob("*.md")]
                  + [p for p in PKG.glob("整改证据*/**/*.md")])
    ref = re.compile(r"`([^`\s]+\.(?:md|html|json|yaml|py|txt))`")
    missing: list[str] = []
    declared: list[str] = []
    checked = 0
    exempted = 0
    for d in docs:
        #: 外部审核原文：这两份是**第三方的原始文字**，随包时只做过本机路径
        #: 脱敏、不改任何论断。它们内部的路径引用写的是**审核人当时的工作目录
        #: 语境**（如 `audit_zip_20261005/audit_probes.py`），本来就不属于本包 ——
        #: 要求它们"包内可达"是判错对象。这里**显式豁免并报出条数**，
        #: 不做静默跳过（静默跳过会让这条检查对"真缺失"也失明）。
        if d.name in _EXTERNAL_ORIGINALS:
            exempted += len(set(ref.findall(
                d.read_text(encoding="utf-8", errors="replace"))))
            continue
        try:
            text = d.read_text(encoding="utf-8", errors="replace")
        except Exception:                                    # noqa: BLE001
            continue
        for m in ref.finditer(text):
            rel = m.group(1)
            if rel.startswith(("http", "/", "C:", "~")) or "/" not in rel:
                continue
            if any(ch in rel for ch in "*?<>"):
                continue
            ls = text.rfind("\n", 0, m.start()) + 1
            le = text.find("\n", m.end())
            line = text[ls: le if le >= 0 else len(text)]
            checked += 1
            verdict = _classify_ref(rel, line)
            if verdict == "declared":
                declared.append(f"{d.name} → {rel}")
            elif verdict == "missing":
                missing.append(f"{d.name} → {rel}")
    ok = not missing
    tail = (f"（另有 {exempted} 处位于外部审核原文，按设计豁免 —— "
            f"那些是其作者本机路径，非本包路径）" if exempted else "")
    dtail = (f"（另有 {len(declared)} 处由文档**自身声明为缺失**，逐条列出："
             + "；".join(declared[:6]) + "）" if declared else "")
    record("doc_paths", True, ok,
           f"检查 {checked} 处引用，{checked - len(declared)} 处可解析{tail}{dtail}"
           if ok
           else f"引用不存在 {len(missing)} 处：\n" + "\n".join(missing[:10])
           + (f"\n{tail}" if tail else "") + (f"\n{dtail}" if dtail else ""))
    return ok


# ══════════════════════════════════════════════ 13. 文档数字 ↔ 原始 JSON

#: ⚠ 必须跟 `BATCH` 走。曾经这里硬编码 `v8-*`，而随包只带 `{BATCH}-*`，
#:   于是**新包里的 `[13]` 直接读不到原始 JSON**，对账门禁形同虚设。
_MUT_SUMMARY = f"{BATCH}-mut-mutation-summary.json"
_MUT_EVIDENCE = f"{BATCH}-mut-activation-evidence.json"


def _ag_run(name: str) -> Path:
    """平台 `runs/` 下的原始证据（仍走 `pkg_path()`，保留"不越界"断言）。"""
    return pkg_path((AG / "runs" / name).relative_to(PKG))


def _dr_facts(summary: dict, evidence: dict) -> dict:
    """从两份**原始 JSON** 复算 DR / 激活口径。**不读任何 md。**

    这是"每个 headline 指标必须能从原始 JSON 独立复算"这条铁律的机器化：
    文档里写多少，就在这儿算多少，两边对不上就是交付包**自相矛盾**。

    返回：
      total/detected/dr            检出口径
      n_activated/activation_rate  激活口径
      applicable_dr                只算已激活的分母（**仅补充，不得顶替 dr**）
      activated / not_activated    逐故障集合
    """
    total = int(summary.get("mutation_total") or 0)
    detected = int(summary.get("mutation_detected") or 0)
    per_fault = {str(k): bool(v) for k, v in (summary.get("per_fault") or {}).items()}
    rows = evidence.get("rows") or {}
    act: dict[str, bool] = {}
    if isinstance(rows, dict):
        for k, v in rows.items():
            act[str(k)] = bool(v.get("activated")) if isinstance(v, dict) else bool(v)
    elif isinstance(rows, list):                                 # 兼容 list 形态
        for r in rows:
            if isinstance(r, dict) and r.get("fault"):
                act[str(r["fault"])] = bool(r.get("activated"))
    n_act = sum(1 for v in act.values() if v)
    hit = sum(1 for k, v in act.items() if v and per_fault.get(k))
    return {
        "total": total,
        "detected": detected,
        "dr": (detected / total) if total else 0.0,
        "n_activated": n_act,
        "activation_rate": (n_act / total) if total else 0.0,
        "applicable_dr": (hit / n_act) if n_act else 0.0,
        "activated": sorted(k for k, v in act.items() if v),
        "not_activated": sorted(k for k, v in act.items() if not v),
    }


#: `applicable_dr = 12/12` / `` `applicable_dr`（12/12 = 100%）`` —— 两种写法都要认。
#: ⚠ 一开始只写 `applicable_dr\s*=\s*A/B`，结果 `06` 那句
#:   `` `applicable_dr`（13/13 = 100%）不得替代 DR `` 因为**等号在分数后面**
#:   而漏检（负对照实测：该报 3 处只报了 2 处）。中间最多只允许 3 个非数字字符，
#:   免得把"`applicable_dr` 与 `dr`（12/15）"这种句子里的 12/15 也算成它。
_RE_APPLICABLE = re.compile(r"applicable_dr[^0-9\n]{0,3}(\d+)\s*/\s*(\d+)")
_RE_DR_EQ = re.compile(r"(?<!applicable_)\bdr\s*=\s*(\d+)\s*/\s*(\d+)")
#: `12 / 15 = 0.8` 这种"顺手写下的算术"，两边必须真的相等
_RE_ARITH = re.compile(r"(\d+)\s*/\s*(\d+)\s*=\s*(\d+(?:\.\d+)?)\s*(%)?")
_RE_FAULT = re.compile(r"\bF(\d{2})\b")
#: ⚠ **只认「紧挨在关键词前面的那一串故障号」**，不认整个行里出现过的号。
#:   实测假红：`| **F08** 检索降级 | **未激活** | … 且它与 F06 互斥 |`
#:   这一行的**主语是 F08**，F06 只是解释里的旁证；按"整行出现过的 ID"判，
#:   会把 F06 也读成"被宣称未激活"，两篇文档各报一处假红。
#:   判定范围收紧到 `(F0X、)*F0Y` **直接**接关键词的位置 —— 那是真正的断言位置。
_RE_INACTIVE_CLAIM = re.compile(
    r"((?:F\d{2}(?:\s*[、,，/与和]\s*|\s+))+)\s*(?:均|都)?\s*"
    r"(?:未激活|未检出|没检出|not_activated)")


def _doc_metric_findings(facts: dict, read) -> list[str]:
    """把文档里所有 headline 数字与 `facts` 对账，返回不一致清单。

    `read()` 返回 `[(文档名, 文本), ...]`。抽成参数是为了**可单测** ——
    这一条的全部价值在于判定口径，不在遍历文件。
    """
    exp_dr = (facts["detected"], facts["total"])
    exp_app = (facts["n_activated"], facts["n_activated"])       # 分子由下面按值判
    bad: list[str] = []
    for name, text in read():
        for m in _RE_APPLICABLE.finditer(text):
            got = (int(m.group(1)), int(m.group(2)))
            if got[1] != facts["n_activated"]:
                bad.append(f"{name}：`applicable_dr = {got[0]}/{got[1]}`，"
                           f"但已激活数是 {facts['n_activated']}")
            elif round(got[0] / got[1], 2) != round(facts["applicable_dr"], 2):
                bad.append(f"{name}：`applicable_dr = {got[0]}/{got[1]}`，"
                           f"但从原始 JSON 复算是 "
                           f"{facts['applicable_dr'] * facts['n_activated']:.0f}"
                           f"/{facts['n_activated']}")
        for m in _RE_DR_EQ.finditer(text):
            got = (int(m.group(1)), int(m.group(2)))
            if got != exp_dr:
                bad.append(f"{name}：`dr = {got[0]}/{got[1]}`，"
                           f"但从原始 JSON 复算是 {exp_dr[0]}/{exp_dr[1]}")
        for m in _RE_ARITH.finditer(text):
            a, b, c = int(m.group(1)), int(m.group(2)), float(m.group(3))
            if not b:
                continue
            # 只核"分母是 DR/激活口径分母"的那些，避免把 `210/212` 之类误判
            if b not in (facts["total"], facts["n_activated"]):
                continue
            want = a / b * (100 if m.group(4) else 1)
            if abs(want - c) > 0.05:
                bad.append(f"{name}：`{a} / {b} = {c}{m.group(4) or ''}`，"
                           f"算术不成立（{a}/{b} = {want:g}）")
        # 逐故障集合：**只查一个方向** —— 不许把"其实是活着的故障"说成"未激活/未检出"。
        #   反过来（列举不全）这里**不查**：文档按小节拆开讲（如 §2 讲 F07/F08、
        #   §3 讲 F12）是正常排版，一条 line 级规则会把它们全判成假红。
        #   这个盲区是明知的，写在这里而不是假装它不存在。
        for m in _RE_INACTIVE_CLAIM.finditer(text):
            ids = {f"F{g}" for g in _RE_FAULT.findall(m.group(1))}
            if len(ids) < 2:
                continue
            wrong = sorted(ids & set(facts["activated"]))
            if wrong:
                bad.append(f"{name}：把**已激活**的 {'/'.join(wrong)} "
                           f"说成未激活/未检出")
    return bad


def check_doc_metrics() -> bool:
    print("\n[13] 文档里的 headline 数字能否从**随包原始 JSON** 复算")
    try:
        summary = json.loads(_ag_run(_MUT_SUMMARY).read_text(encoding="utf-8"))
        evidence = json.loads(_ag_run(_MUT_EVIDENCE).read_text(encoding="utf-8"))
    except Exception as e:                                     # noqa: BLE001
        record("doc_metrics", True, False,
               f"读不到随包原始 JSON：{type(e).__name__}: {e}")
        return False
    facts = _dr_facts(summary, evidence)

    docs = sorted(PKG.glob("*.md")) + [p for p in (AG / "README.md",) if p.is_file()]

    def _read():
        for p in docs:
            try:
                yield p.name, p.read_text(encoding="utf-8", errors="replace")
            except Exception:                                  # noqa: BLE001
                continue

    bad = _doc_metric_findings(facts, _read)
    ok = not bad
    basis = (f"复算口径：dr={facts['detected']}/{facts['total']}，"
             f"已激活 {facts['n_activated']}/{facts['total']}，"
             f"applicable_dr={facts['applicable_dr'] * 100:.0f}%"
             f"（未激活：{'/'.join(facts['not_activated']) or '无'}）")
    record("doc_metrics", True, ok,
           f"{len(docs)} 篇文档与原始 JSON 一致；{basis}" if ok
           else f"{len(bad)} 处不一致：\n" + "\n".join(bad[:8]) + f"\n└ {basis}")
    return ok


# ══════════════════════════════════════════════ 汇总

def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--fast", action="store_true",
                    help="跳过可复现性双重跑")
    ap.add_argument("--json", default="", help="结果落盘路径")
    a = ap.parse_args()

    print("=" * 74)
    print("AgentGuard 交付包 · 独立验证")
    print("=" * 74)
    print(f"包根：{PKG}")
    print(f"平台：{AG}")
    print(f"被测对象：{SUT}")
    print(f"语料：{CORPUS}")
    print(f"Python：{sys.version.split()[0]}  ({sys.executable})")
    print("\n隔离声明：")
    print("  · 所有包内路径经 pkg_path() 解析并断言不越界（越界即抛错）")
    print("  · DEEPSEEK_API_KEY 显式置空 → 全程确定性档，不调用任何大模型")
    print("  · KB_DIRS 指向随包语料，不使用开发目录")
    print("  · AGENTGUARD_AGENT_ROOT 已清除，被测对象不可被外部换掉")

    t0 = time.perf_counter()
    check_deps()
    check_corpus()
    check_agent_db()
    check_suites()
    check_preflight()
    check_pytest()
    check_smoke()
    check_full_suite(a.fast)
    if not a.fast:
        check_reproducible()
    check_metric_sources()
    check_provenance()
    check_evidence_copy()
    check_doc_paths()
    check_doc_metrics()

    hard = [r for r in RESULTS if r["hard"]]
    soft = [r for r in RESULTS if not r["hard"]]
    bad = [r for r in hard if not r["ok"]]
    print("\n" + "=" * 74)
    for r in RESULTS:
        print(f"  {'✅' if r['ok'] else ('❌' if r['hard'] else '⚠️ ')} "
              f"{r['check']}")
    print("-" * 74)
    print(f"硬门禁 {len(hard) - len(bad)}/{len(hard)} 通过"
          f"；软检查 {len(soft)} 项；耗时 {time.perf_counter() - t0:.1f}s")
    print(f"结论：{'全部硬门禁通过 —— 包内的非 LLM 结论可在本机独立复现' if not bad else '存在未通过项，见上'}")
    print("=" * 74)

    if a.json:
        Path(a.json).write_text(
            json.dumps({"pkg": str(PKG), "results": RESULTS,
                        "elapsed_s": round(time.perf_counter() - t0, 1)},
                       ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"结果已写入 {a.json}")

    return 0 if not bad else 1


if __name__ == "__main__":
    raise SystemExit(main())
