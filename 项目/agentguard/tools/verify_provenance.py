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
                      sut_dir=_sut_root_for_run(doc),
                      manifest=_current_manifest(doc),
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
        if rec.get("runtime_data_status") == "ok":
            print("        运行数据只读指纹：sha256 "
                  f"{str(rec.get('runtime_data_readonly_after_sha256'))[:16]}… · "
                  f"{len(rec.get('runtime_data_readonly_after_files') or {})} 项")
            changed = rec.get("runtime_data_changed_files") or []
            if changed:
                print("        运行期间文件变化（含模拟数据库写入）："
                      + ", ".join(map(str, changed[:10])))
            unexpected = rec.get("runtime_data_unexpected_changes") or []
            if unexpected:
                print("        ⚠ 只读输入异常变动：" + ", ".join(map(str, unexpected[:10])))
        else:
            print("        运行数据：unavailable —— "
                  f"{rec.get('runtime_data_reason')}")
    return res["status"]


_manifest_cache: dict[str, dict] = {}


def _adapter_context(doc: dict) -> tuple[str, dict, Path]:
    """Recover the adapter and SUT root recorded by this run."""
    snapshot = doc.get("config_snapshot") or {}
    adapter_info = snapshot.get("adapter") or {}
    if not isinstance(adapter_info, dict):
        adapter_info = {}
    kind = str(adapter_info.get("adapter") or "local")
    raw_cfg = adapter_info.get("cfg") or {}
    cfg = dict(raw_cfg) if isinstance(raw_cfg, dict) else {}
    configured_root = cfg.get("agent_root")
    if configured_root:
        root = Path(str(configured_root))
        if not root.is_absolute():
            root = ROOT / root
        sut_root = root.resolve()
    elif kind == "unipolicy":
        sut_root = (REPO / "unipolicy").resolve()
    else:
        sut_root = (REPO / "yxy-agent").resolve()
    if kind in {"local", "unipolicy"}:
        cfg["agent_root"] = str(sut_root)
    return kind, cfg, sut_root


def _sut_root_for_run(doc: dict) -> Path:
    """Use the source root described by this run's adapter configuration."""
    return _adapter_context(doc)[2]


def _current_manifest(doc: dict | None = None) -> dict | None:
    """Build the current retrieval/runtime manifest using the run's own adapter."""
    doc = doc or {}
    kind, cfg, sut_root = _adapter_context(doc)
    cache_key = json.dumps(
        [kind, str(sut_root), cfg], ensure_ascii=False, sort_keys=True, default=str)
    if cache_key in _manifest_cache:
        return _manifest_cache[cache_key]
    try:
        from agentguard.adapters import build_adapter  # noqa: PLC0415
        adapter = build_adapter(kind, cfg)
        manifest = adapter.retrieval_manifest()
        if not isinstance(manifest, dict):
            manifest = {"status": "unavailable",
                        "reason": "适配器 retrieval_manifest 返回非 object"}
        else:
            manifest = dict(manifest)
        runtime_fn = getattr(adapter, "runtime_data_manifest", None)
        runtime = (runtime_fn() if callable(runtime_fn) else
                   {"status": "unavailable",
                    "reason": f"{kind} 适配器未实现 runtime_data_manifest()"})
        manifest["runtime_data_before"] = runtime
        manifest["runtime_data_after"] = runtime
    except Exception as e:                                    # noqa: BLE001
        manifest = {"status": "unavailable",
                    "reason": f"无法取得当前语料清单：{type(e).__name__}: {e}"}
    _manifest_cache[cache_key] = manifest
    return manifest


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
