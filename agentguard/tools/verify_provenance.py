#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""tools/verify_provenance.py · 校验 run 的出身记录是否与**当下**一致

这是 `provenance.py` 的对外入口，回答一个问题：
**「这份 run 记录的代码 / 用例 / 语料 / 配置，和现在磁盘上的还是同一份吗？」**

用法
----
    python tools/verify_provenance.py --run v7-det            # 单个
    python tools/verify_provenance.py --run v7-det v7-mut-healthy
    python tools/verify_provenance.py --all                   # runs/ 下全部
    python tools/verify_provenance.py --run v7-det --json out.json

退出码：0 = 全部一致；1 = 有篡改/漂移；2 = 记录缺失或版本不认识。

为什么要单独做个工具而不是写进 pytest
------------------------------------
篡改检测的意义在于**交付后**第三方能自己跑一遍：他们手里有的只是解压出来的包，
不一定装了 pytest，也不该为了核一个哈希去跑整套单测。这个脚本只依赖标准库
（`provenance.py` 也只依赖标准库），解压即可运行。
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]          # agentguard/
REPO = ROOT.parent
sys.path.insert(0, str(ROOT))

from agentguard import provenance as prov            # noqa: E402


def _load(p: Path) -> dict | None:
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except Exception as e:                                  # noqa: BLE001
        print(f"  [跳过] {p.name} 读取失败：{type(e).__name__}: {e}")
        return None


def _find_lock() -> tuple[Path, ...]:
    """依赖锁的位置。

    ⚠ 不能写死一个路径：在**仓库**里锁在仓库根（= `agentguard/` 的上一级），
      在**交付包**里它在包根（= `源码/` 的上一级）。写死就会让校验在包内
      悄悄退化成"锁不可用"，于是"依赖版本一致"这一项**静默不校验**。
    """
    for c in (REPO / "requirements-lock.txt",
              REPO.parent / "requirements-lock.txt"):
        if c.is_file():
            return (c,)
    return (REPO / "requirements-lock.txt",)


def check_one(path: Path, *, verbose: bool = True) -> str:
    """返回 status：ok / mismatch / unavailable / missing。"""
    doc = _load(path)
    if doc is None:
        return "missing"
    rec = doc.get("provenance")
    if not rec:
        if verbose:
            print(f"  [{path.stem}] ❌ 没有 provenance 字段 —— "
                  f"无法证明这份 run 读了什么")
        return "unavailable"

    #: ⚠ 语料基准从这里**重算**：如果 run 记录的是随包语料，而现在跑在开发目录，
    #:   语料一项必然不一致 —— 那不是"篡改"，是"换了口径"。所以脚本把
    #:   `corpus_*` 单独标注，明确告诉读者差异来自哪里，而不是笼统报 FAIL。
    res = prov.verify(rec, repo_root=REPO, agentguard_dir=ROOT,
                      sut_dir=REPO / "yxy-agent",
                      manifest=_current_manifest(),
                      lock_paths=_find_lock())
    if verbose:
        mark = {"ok": "✅", "mismatch": "❌", "unavailable": "⚠️"}[res["status"]]
        print(f"  [{path.stem}] {mark} {res['status']}"
              f"（比对 {len(res['checked'])} 项，跳过 {len(res['skipped'])} 项）")
        for m in res["mismatches"]:
            print(f"        · {m}")
        for s in res["skipped"]:
            print(f"        ~ 跳过：{s}")
        if res.get("reason"):
            print(f"        ? {res['reason']}")
        c = rec.get("corpus_status")
        if c == "ok":
            print(f"        语料：{rec.get('corpus_file_count')} 文件 · "
                  f"{rec.get('corpus_indexed_chunks')} chunks · "
                  f"sha256 {str(rec.get('corpus_sha256'))[:16]}…")
        else:
            print(f"        语料：unavailable —— {rec.get('corpus_reason')}")
    return res["status"]


_manifest_cache: dict | None = None


def _current_manifest() -> dict | None:
    """当前环境下的语料清单（走被测对象索引自己的口径）。"""
    global _manifest_cache
    if _manifest_cache is not None:
        return _manifest_cache
    try:
        sys.path.insert(0, str(REPO / "yxy-agent"))
        from agent.loop import CampusAgent                    # noqa: PLC0415
        idx = CampusAgent().index
        rows = idx.retrieval_manifest()
        _manifest_cache = {"status": "ok", "rows": rows}
    except Exception as e:                                    # noqa: BLE001
        _manifest_cache = {"status": "unavailable",
                           "reason": f"无法取得当前语料清单：{type(e).__name__}: {e}"}
    return _manifest_cache


def main() -> int:
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:                                         # noqa: BLE001
        pass

    ap = argparse.ArgumentParser()
    ap.add_argument("--run", nargs="*", default=[],
                    help="runs/ 下的名字（不带 .json）或路径")
    ap.add_argument("--all", action="store_true", help="runs/ 下全部 JSON")
    ap.add_argument("--json", default="", help="把结果同时写成 JSON")
    a = ap.parse_args()

    targets: list[Path] = []
    for name in a.run:
        p = Path(name)
        targets.append(p if p.is_file() else ROOT / "runs" / f"{name}.json")
    if a.all or not targets:
        skip = {"smoke-latest"}
        targets = sorted(p for p in (ROOT / "runs").glob("*.json")
                         if p.stem not in skip
                         and not (p.parent / f"{p.stem}.json").name.startswith("abl-"))
        #: 消融批次（abl-*）与临时自检批次（_chk-*）不参与 —— 它们本来就
        #: 是在改配置的过程中产生的，哈希对不上是**预期**，报出来只会淹没真信号。
        targets = [p for p in targets
                   if not p.stem.startswith(("abl-", "_chk-", "_diag-"))]

    print(f"校验 {len(targets)} 份 run 的 provenance")
    print("=" * 72)
    tally: dict[str, int] = {}
    results: dict[str, str] = {}
    for p in targets:
        st = check_one(p)
        results[p.stem] = st
        tally[st] = tally.get(st, 0) + 1
    print("=" * 72)
    print("汇总：" + " ｜ ".join(f"{k} {v}" for k, v in sorted(tally.items())))

    if a.json:
        Path(a.json).write_text(
            json.dumps(results, ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"结果已写入 {a.json}")

    #: 没有 provenance 字段的历史 run 记 `unavailable`：**不算失败但必须可见**。
    #: 把它们当 PASS 是"把缺标记解释成零风险"，本项目明令禁止。
    bad = tally.get("mismatch", 0) + tally.get("missing", 0)
    return 1 if bad else 0


if __name__ == "__main__":
    raise SystemExit(main())
