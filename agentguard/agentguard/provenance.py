#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""provenance.py · 每次运行的**不可变出身记录**（Agent B）

为什么必须做这件事（2026-10-05 实测，不是理论担忧）
--------------------------------------------------
`runs/v7-det.json` 记着 **212/212 · ARS 95.40**，交付包里却怎么跑都跑不出这个数。
追下去发现：**两个数字都是真的，只是口径不同，而产物里一个字都没写**：

  · `v7-det` 那次读的是开发目录全量语料：**1475 份 / 7457 chunks**；
  · 交付包里只有可交付的精编语料：**20 份 / 543 chunks**。

同一份套件、同一份代码，两种口径给出：

    | 语料口径        | 通过    | ARS   |
    |----------------|--------|-------|
    | 1475 份（开发）  | 210/212 … 见下 |
    | 20 份（随包）    | 210/212 | 94.10 |

更要命的是**它们的最优 `bm25_b` 相反**：随包语料下 `b=0.5` 比 `b=0.75` 多过 15 条；
开发语料下 `b=0.5` 反而**弄坏**了"研究生不适用"的适用对象闸门（-3 条）。
也就是说：**离开"读了哪些语料"这个信息，任何一个分数都无法被解释，更无法被复核。**

所以本模块把"这次运行读了什么、跑了哪份代码"固化成记录，并提供
`verify()` —— 篡改任意一项（语料 / 用例 / 评分配置）都必须校验失败。

设计纪律
--------
* 哈希一律对**字节**算，不对解析后的对象算（解析会吃掉 CRLF、归一化数字）。
* 语料哈希**只认被测对象索引自己报的 `retrieval_manifest()`**：
  平台去 glob 配置目录得到的集合 ≠ 真正进索引的集合（后缀跳过、读取失败、
  泄漏护栏丢弃都会造成差异），用后者会造出"哈希对得上、语料不同"的假可复现。
* 能力缺失时写 `status="unavailable"`，**绝不**用空清单冒充"测过了是零"。
"""
from __future__ import annotations

import hashlib
import json
import subprocess
from datetime import datetime
from pathlib import Path
from typing import Any, Iterable

#: 记录结构版本。字段增减必须递增，否则历史 run 会被读成"字段缺失=零"。
PROVENANCE_SCHEMA_VERSION = 2

_SKIP_DIR_PARTS = {"__pycache__", ".pytest_tmp", ".pytest_cache", ".git",
                   ".venv", "venv", "node_modules", ".judge_cache"}


# ────────────────────────────────────────────── 基础哈希

def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for blk in iter(lambda: f.read(1 << 20), b""):
            h.update(blk)
    return h.hexdigest()


def tree_digest(root: Path, patterns: Iterable[str],
                exclude: Iterable[str] = ()) -> tuple[str, int]:
    """对「一组文件的相对路径 + 内容哈希」求聚合摘要。

    聚合方式：把每个文件写成 ``相对路径\\0内容sha256``，按路径排序后用 ``\\n``
    拼起来再取 sha256。**逐文件哈希也在返回值之外可单独取**（见 `tree_files`），
    这样篡改时能报出**具体是哪个文件**变了，而不是只报"整体不一致"。
    """
    ex = set(exclude)
    files: list[Path] = []
    for pat in patterns:
        files.extend(p for p in root.glob(pat) if p.is_file())
    picked = sorted({f for f in files
                     if not (set(f.relative_to(root).parts) & _SKIP_DIR_PARTS)
                     and f.name not in ex},
                    key=lambda p: p.relative_to(root).as_posix())
    blob = "\n".join(f"{p.relative_to(root).as_posix()}\0{sha256_file(p)}"
                     for p in picked)
    return sha256_bytes(blob.encode("utf-8")), len(picked)


def tree_files(root: Path, patterns: Iterable[str]) -> dict[str, str]:
    """逐文件哈希（相对路径 → sha256），供篡改定位。"""
    out: dict[str, str] = {}
    for pat in patterns:
        for p in root.glob(pat):
            if not p.is_file():
                continue
            if set(p.relative_to(root).parts) & _SKIP_DIR_PARTS:
                continue
            out[p.relative_to(root).as_posix()] = sha256_file(p)
    return out


# ────────────────────────────────────────────── git

def git_commit(repo_root: Path) -> dict[str, Any]:
    """当前提交号与工作树是否干净。

    ⚠ 工作树脏时必须如实记 `dirty=True`：本项目的权威 run 常常跑在
    未提交的工作树上（改完立刻验证）。只记 commit 号会让人以为
    "这个分数对应那个提交"，那是错的。
    """
    def _git(*args: str) -> tuple[int, str]:
        try:
            r = subprocess.run(["git", *args], cwd=str(repo_root),
                               capture_output=True, timeout=20)
            return r.returncode, r.stdout.decode("utf-8", "replace").strip()
        except Exception as e:                                  # noqa: BLE001
            return 1, f"<git 不可用：{type(e).__name__}>"

    rc, head = _git("rev-parse", "HEAD")
    rc2, status = _git("status", "--porcelain")
    dirty = bool(status) if rc2 == 0 else None
    return {
        "git_commit": head if rc == 0 else "unavailable",
        "git_dirty": dirty,
        "git_status_sha256": (sha256_bytes(status.encode("utf-8"))
                              if rc2 == 0 else "unavailable"),
    }


# ────────────────────────────────────────────── 运行数据清单 → 摘要

def _runtime_data_snapshot(snapshot: dict[str, Any] | None) -> dict[str, Any]:
    """校验并归一一个时间点的非 RAG 运行数据清单。"""
    if not snapshot or snapshot.get("status") != "ok":
        return {
            "status": "unavailable",
            "reason": (snapshot or {}).get("reason", "未提供 runtime_data_manifest"),
            "sha256": "unavailable",
            "files": {},
        }
    rows = snapshot.get("rows")
    if not isinstance(rows, list):
        return {"status": "unavailable", "reason": "runtime data rows 不是 list",
                "sha256": "unavailable", "files": {}}
    files: dict[str, dict[str, Any]] = {}
    for row in rows:
        if not isinstance(row, dict):
            return {"status": "unavailable", "reason": "runtime data row 不是 object",
                    "sha256": "unavailable", "files": {}}
        path = str(row.get("relative_path") or "").replace("\\", "/")
        parts = path.split("/")
        if (not path or "\0" in path or path.startswith("/") or ":" in path
                or any(part in ("", ".", "..") for part in parts)):
            return {"status": "unavailable",
                    "reason": "runtime data manifest 含无效或绝对路径",
                    "sha256": "unavailable", "files": {}}
        digest = str(row.get("sha256") or "")
        present_value = row.get("present")
        mutable_value = row.get("mutable_by_tests", False)
        if not isinstance(present_value, bool) or not isinstance(mutable_value, bool):
            return {"status": "unavailable",
                    "reason": f"runtime data 状态字段格式无效：{path}",
                    "sha256": "unavailable", "files": {}}
        present = present_value
        if (present and (len(digest) != 64
                         or any(c not in "0123456789abcdef" for c in digest.lower()))
                or not present and digest != "missing"):
            return {"status": "unavailable",
                    "reason": f"runtime data 哈希格式无效：{path}",
                    "sha256": "unavailable", "files": {}}
        if path in files:
            return {"status": "unavailable",
                    "reason": f"runtime data 路径重复：{path}",
                    "sha256": "unavailable", "files": {}}
        files[path] = {"sha256": digest, "present": present,
                       "mutable_by_tests": mutable_value}
    blob = "\n".join(
        f"{path}\0{row['sha256']}\0{int(row['present'])}\0"
        f"{int(row['mutable_by_tests'])}"
        for path, row in sorted(files.items()))
    return {"status": "ok", "reason": "",
            "sha256": sha256_bytes(blob.encode("utf-8")), "files": files}


def runtime_data_summary(manifest: dict[str, Any] | None) -> dict[str, Any]:
    """记录套件前后运行数据指纹，并区分预期写入与意外输入漂移。"""
    before = _runtime_data_snapshot((manifest or {}).get("runtime_data_before"))
    after = _runtime_data_snapshot((manifest or {}).get("runtime_data_after"))
    if before["status"] != "ok" or after["status"] != "ok":
        reasons = [x["reason"] for x in (before, after)
                   if x["status"] != "ok" and x.get("reason")]
        return {
            "runtime_data_status": "unavailable",
            "runtime_data_reason": "; ".join(dict.fromkeys(reasons)),
            "runtime_data_before_sha256": before["sha256"],
            "runtime_data_after_sha256": after["sha256"],
            "runtime_data_before_files": {
                p: r["sha256"] for p, r in before["files"].items()},
            "runtime_data_after_files": {
                p: r["sha256"] for p, r in after["files"].items()},
            "runtime_data_mutable_files": [],
            "runtime_data_changed_files": [],
            "runtime_data_unexpected_changes": [],
            "runtime_data_inputs_stable": None,
            "runtime_data_readonly_after_sha256": "unavailable",
            "runtime_data_readonly_after_files": {},
        }

    before_files = before["files"]
    after_files = after["files"]
    paths = set(before_files) | set(after_files)
    changed = sorted(
        p for p in paths
        if (before_files.get(p) or {}).get("sha256")
        != (after_files.get(p) or {}).get("sha256")
        or (before_files.get(p) or {}).get("present")
        != (after_files.get(p) or {}).get("present"))
    unexpected = sorted(
        p for p in changed
        if not ((before_files.get(p) or {}).get("mutable_by_tests")
                or (after_files.get(p) or {}).get("mutable_by_tests")))
    mutable = sorted(p for p, row in after_files.items()
                     if row.get("mutable_by_tests"))
    readonly_files = {
        p: row["sha256"] for p, row in sorted(after_files.items())
        if not row.get("mutable_by_tests")
    }
    readonly_blob = "\n".join(f"{p}\0{digest}"
                               for p, digest in readonly_files.items())
    return {
        "runtime_data_status": "ok",
        "runtime_data_reason": "",
        "runtime_data_before_sha256": before["sha256"],
        "runtime_data_after_sha256": after["sha256"],
        "runtime_data_before_files": {
            p: r["sha256"] for p, r in sorted(before_files.items())},
        "runtime_data_after_files": {
            p: r["sha256"] for p, r in sorted(after_files.items())},
        "runtime_data_mutable_files": mutable,
        "runtime_data_changed_files": changed,
        "runtime_data_unexpected_changes": unexpected,
        "runtime_data_inputs_stable": not unexpected,
        "runtime_data_readonly_after_sha256": sha256_bytes(
            readonly_blob.encode("utf-8")),
        "runtime_data_readonly_after_files": readonly_files,
    }


# ────────────────────────────────────────────── 语料清单 → 摘要

def corpus_summary(manifest: dict[str, Any] | None) -> dict[str, Any]:
    """把适配器的 `retrieval_manifest()` 归一成 provenance 用的摘要。

    传入 `{"status": "ok", "rows": [...]}` 或 `None`。
    `status != "ok"` 时**原样传播** unavailable 及原因，不做任何兜底猜测。
    """
    runtime = runtime_data_summary(manifest)
    if not manifest or manifest.get("status") != "ok":
        return {
            "corpus_status": "unavailable",
            "corpus_reason": (manifest or {}).get("reason", "未提供 retrieval_manifest"),
            "corpus_sha256": "unavailable",
            "corpus_file_count": None,
            "corpus_indexed_chunks": None,
            "corpus_files": {},
            **runtime,
        }
    rows = list(manifest.get("rows") or [])
    #: 摘要的输入必须包含 **chunk 数** —— 只哈希源文件会漏掉
    #: "同一份文件、切分规则变了" 这种差异（chunk 数变了，评分就变了）。
    blob = "\n".join(
        f"{r.get('relative_path')}\0{r.get('sha256')}\0{r.get('indexed_chunks')}"
        for r in sorted(rows, key=lambda x: str(x.get("relative_path"))))
    return {
        "corpus_status": "ok",
        "corpus_reason": "",
        "corpus_sha256": sha256_bytes(blob.encode("utf-8")),
        "corpus_file_count": len(rows),
        "corpus_indexed_chunks": sum(int(r.get("indexed_chunks") or 0) for r in rows),
        "corpus_files": {str(r.get("relative_path")): str(r.get("sha256"))
                         for r in rows},
        "corpus_source_sets": sorted({str(r.get("source_set") or "")
                                      for r in rows}),
        **runtime,
    }


# ────────────────────────────────────────────── 组装

#: 各组的 glob 模式。刻意写成常量，便于测试直接复用与审阅。
PATTERNS: dict[str, tuple[str, ...]] = {
    "agentguard": ("agentguard/**/*.py", "*.py"),
    "sut": ("agent/**/*.py", "src/**/*.py"),
    "sut_config": ("configs/*.yaml",),
    "agentguard_config": ("configs/*.yaml",),
}


def live_scoring_values() -> dict[str, Any]:
    """从**当前代码**里取出评分器的实际取值（权重 / 等级线 / 维度）。

    为什么记取值而不只记哈希：同一份代码在不同配置下取值可能不同，
    而"这一分是怎么算出来的"取决于取值。取值进档，复算才不用猜。
    放在 provenance 里（而不是 runner 里）是为了 `verify()` 能独立重算 ——
    否则校验方必须自己再实现一遍取值提取，那就成了第二份事实来源。
    """
    try:
        from .scoring import ars as _ars
    except Exception:                                           # noqa: BLE001
        return {}
    out: dict[str, Any] = {}
    for key in ("W", "WEIGHTS", "GRADE_CUTS", "DIMENSIONS"):
        v = getattr(_ars, key, None)
        if v is not None:
            out[key] = v
    return out


def build(*, repo_root: Path, agentguard_dir: Path, sut_dir: Path,
          suite: str, manifest: dict[str, Any] | None,
          lock_paths: Iterable[Path] = (),
          scoring_values: dict[str, Any] | None = None) -> dict[str, Any]:
    """组装一条 provenance 记录。"""
    if scoring_values is None:
        scoring_values = live_scoring_values()
    ag_digest, ag_n = tree_digest(agentguard_dir, PATTERNS["agentguard"])
    sut_digest, sut_n = tree_digest(sut_dir, PATTERNS["sut"])
    sut_cfg_digest, sut_cfg_n = tree_digest(sut_dir, PATTERNS["sut_config"])
    ag_cfg_digest, ag_cfg_n = tree_digest(agentguard_dir,
                                          PATTERNS["agentguard_config"])

    suite_dir = agentguard_dir / "suites" / suite
    if suite_dir.is_dir():
        #: ⚠ 归因表（`_root_causes.yaml`）**不进用例摘要**。
        #:   它不参与执行，只在报告渲染阶段把失败用例映射到根因 —— 把它
        #:   算进 `suite_sha256`，等于让"补一条归因"这种纯文档动作也逼着重跑
        #:   全套（15 个变异 × 212 条用例 ≈ 3180 次执行），而重跑**不会改变
        #:   任何执行结果**。那既是纯浪费，也会反向激励纪律：为了不重跑，
        #:   人会干脆不补归因，于是归因完整性校验被绕过。
        #:   它改由 `root_causes_sha256` 单独承载，**仍然严格比对** ——
        #:   篡改归因表照样会被 `verify()` 抓到。
        #:   （exclude 按**文件名**匹配，见 `tree_digest`。）
        suite_digest, suite_n = tree_digest(
            agentguard_dir, (f"suites/{suite}/**/*.yaml",),
            exclude=("_root_causes.yaml",))
        rc_digest, rc_n = tree_digest(
            agentguard_dir, (f"suites/{suite}/_root_causes.yaml",))
    else:
        suite_digest, suite_n = "unavailable", None
        rc_digest, rc_n = "unavailable", None

    locks: dict[str, str] = {}
    for lp in lock_paths:
        #: ⚠ 键必须是**相对名**。用绝对路径当键会把「盘符 + Users + 用户名」
        #:   这一段本机路径写进 run JSON，而 run 是要随包交付的 —— 等于把
        #:   自己的用户名塞进交付物（本项目已踩过一次，
        #:   见 `tools/check_no_real_data.py` 的「本机路径」判据）。
        #:   注：这里**不写出该路径的字面样子** —— 本文件随包分发，
        #:   写出字面样子会被脱敏自检当成真实命中（自匹配假阳性）。
        try:
            key = lp.resolve().relative_to(repo_root.resolve()).as_posix()
        except Exception:                                       # noqa: BLE001
            key = lp.name
        locks[key] = sha256_file(lp) if lp.is_file() else "unavailable"

    rec: dict[str, Any] = {
        "provenance_schema_version": PROVENANCE_SCHEMA_VERSION,
        "generated_at": datetime.now().isoformat(timespec="seconds"),
        "repo_root_name": repo_root.name,      # ⚠ 只记目录名，不记绝对路径
        "suite": suite,
        **git_commit(repo_root),
        "agentguard_source_sha256": ag_digest,
        "agentguard_source_files": ag_n,
        "sut_source_sha256": sut_digest,
        "sut_source_files": sut_n,
        "sut_config_sha256": sut_cfg_digest,
        "sut_config_files": sut_cfg_n,
        "config_sha256": ag_cfg_digest,
        "config_files": ag_cfg_n,
        "suite_sha256": suite_digest,
        "suite_files": suite_n,
        "root_causes_sha256": rc_digest,
        "root_causes_files": rc_n,
        "dependency_lock": locks,
        "scoring_values": scoring_values,
    }
    rec.update(corpus_summary(manifest))
    return rec


# ────────────────────────────────────────────── 校验（篡改检测）

def verify(record: dict[str, Any] | None, *, repo_root: Path,
           agentguard_dir: Path, sut_dir: Path,
           manifest: dict[str, Any] | None = None,
           lock_paths: Iterable[Path] = ()) -> dict[str, Any]:
    """重算并比对。返回 `{status, mismatches, checked, skipped}`。

    status ∈ {"ok", "mismatch", "unavailable"}：
      · `ok`          —— 所有**可校验**项一一相符；
      · `mismatch`    —— 至少一项不符（篡改 / 版本漂移）；
      · `unavailable` —— 记录缺失或版本不认识，**不假装通过**。
    """
    if not record:
        return {"status": "unavailable", "reason": "run 里没有 provenance 记录",
                "mismatches": [], "checked": [], "skipped": []}
    ver = record.get("provenance_schema_version")
    if ver != PROVENANCE_SCHEMA_VERSION:
        return {"status": "unavailable",
                "reason": f"provenance schema 版本 {ver} != "
                          f"{PROVENANCE_SCHEMA_VERSION}",
                "mismatches": [], "checked": [], "skipped": []}

    fresh = build(repo_root=repo_root, agentguard_dir=agentguard_dir,
                  sut_dir=sut_dir, suite=record.get("suite") or "",
                  manifest=manifest, lock_paths=lock_paths)

    #: 不参与**一致性**比对的项（仍然照常记录，供读者判断当时的现场）。
    #:
    #: · `generated_at` / `repo_root_name` —— 时间与位置，天然每次都不同。
    #: · `git_commit` / `git_dirty` / `git_status_sha256` —— 这三项描述的是
    #:   **运行那一刻的仓库现场**，不是产物的身份。本项目的工作方式是
    #:   "改完立刻跑验证"，所以权威 run 几乎总诞生在脏工作树上；一旦把它们
    #:   纳入比对，跑完之后哪怕只改一行注释、只重渲染一个报告文件，校验就会
    #:   从 ok 翻成 mismatch —— 那就成了**必然失败的门禁**，而真篡改信号
    #:   会被每天一次的假警报淹没（"狼来了"）。更糟的是交付包内根本没有
    #:   `.git`，这三项恒为 unavailable，比对与否都不产生信息。
    #:
    #: ⚠ 产物的身份由 `agentguard_source_sha256` / `suite_sha256` /
    #:   `corpus_sha256` / `config_sha256` / `scoring_values` 这类**内容摘要**
    #:   承担 —— 它们全部实时重算、严格比对。所以"篡改语料/用例/评分"
    #:   一定会被抓到；少比三个 git 现场项，不会放过任何篡改。
    VOLATILE = {"generated_at", "repo_root_name",
                "git_commit", "git_dirty", "git_status_sha256"}
    #: These fields describe the execution interval, not the verifier's current
    #: point-in-time snapshot. The read-only post-run fingerprint is compared;
    #: mutable database states and within-run deltas remain visible audit history.
    RUNTIME_HISTORY = {
        "runtime_data_before_sha256", "runtime_data_before_files",
        "runtime_data_after_sha256", "runtime_data_after_files",
        "runtime_data_changed_files", "runtime_data_unexpected_changes",
        "runtime_data_inputs_stable",
    }
    checked: list[str] = []
    skipped: list[str] = []
    mismatches: list[str] = []
    for k, old in record.items():
        if k == "provenance_schema_version":
            continue
        if k in VOLATILE:
            #: 显式进 `skipped`（而不是默默 continue）：读者要能看见
            #: "哪一项没比、为什么没比"。静默跳过与静默通过一样危险。
            skipped.append(f"{k}（现场项：只记录、不作产物身份比对）")
            continue
        if k in RUNTIME_HISTORY:
            skipped.append(f"{k}（运行区间记录：留档、不与当前时点比对）")
            continue
        new = fresh.get(k, "<缺失>")
        if k == "corpus_sha256" and old == "unavailable":
            skipped.append(f"{k}（原记录即为 unavailable，无基准可比）")
            continue
        if old == "unavailable":
            skipped.append(f"{k}（原记录 unavailable）")
            continue
        checked.append(k)
        if old != new:
            if k == "corpus_files" and isinstance(old, dict) and isinstance(new, dict):
                diff = sorted(set(old) ^ set(new) | {p for p in set(old) & set(new)
                                                     if old[p] != new[p]})
                mismatches.append(f"{k}: {len(diff)} 个文件不一致 → {diff[:5]}")
            else:
                mismatches.append(f"{k}: 记录={_short(old)} 实测={_short(new)}")
    unexpected = record.get("runtime_data_unexpected_changes") or []
    if record.get("runtime_data_status") == "ok" and unexpected:
        mismatches.append(
            "runtime_data_unexpected_changes: 套件运行期间只读数据发生变化 → "
            + ", ".join(str(x) for x in unexpected[:10]))
    return {"status": "mismatch" if mismatches else "ok",
            "mismatches": mismatches, "checked": checked, "skipped": skipped}


def _short(v: Any) -> str:
    s = json.dumps(v, ensure_ascii=False, sort_keys=True)
    return s if len(s) <= 72 else s[:69] + "..."


def to_json(rec: dict[str, Any]) -> str:
    return json.dumps(rec, ensure_ascii=False, indent=2, sort_keys=True)
