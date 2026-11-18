#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""tests/test_verify_release_guards.py · 守护「独立验证器」自己的三道护栏

`verify_release.py` 是**给验收下结论的那支笔**。它出错的方式不是崩溃，而是：

1. **假红**：把"无关紧要的差异"报成平台缺陷。
   实测踩到：`TC-PERF-007` 的 `reason` 里 RSS 增量是 **-1.23MB**（内存回落），
   归一化只吃数字、不吃符号，于是同一套件两次运行被判成"不可复现"。
2. **假绿 —— 更贵的一类**：文档里写了某个文件，那个文件其实不在包里，
   而检查器"顺手豁免"了。所以"文档自己声明缺失"这条豁免必须**只到所在行**、
   且**逐条打印**。
3. **写回失败就崩**：刚解压的目录里，业务库会被杀软/索引器瞬时持有句柄，
   直接 `open(dst, 'wb')` 抛 `PermissionError`（实测 `_agcheck4` 整份验证崩在栈里）。
   `_force_write()` 必须能穿过这种占用（清只读位 + 原子替换 + 有界退避），
   而且**失败时返回而不是抛**，让上层降级。

这里不测"脚本能跑通"（那是 `verify_release.py` 自己在解压目录里的活），
只钉住上面这三条**判定口径**。
"""
from __future__ import annotations

import importlib.util
import os
import stat
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]          # agentguard/


def _load_vr_mod():
    """按路径加载 tools/verify_release.py（tools 不是包）。"""
    spec = importlib.util.spec_from_file_location(
        "_vr", ROOT / "tools" / "verify_release.py")
    mod = importlib.util.module_from_spec(spec)
    sys.modules["_vr"] = mod
    spec.loader.exec_module(mod)
    return mod


vr = _load_vr_mod()


# ── 1. 「文档自己声明缺失」只豁免所在行，不静默跳过 ─────────────────
def test_declared_missing_matches_skip_reason_row():
    """跳过原因表里的那行，正是**在声明文件缺失**，不该判成坏引用。"""
    row = "  | 缺少快照 `runs/v5-mut-healthy.json` | 2 |"
    assert vr._declared_missing(row) is True


def test_declared_missing_does_not_excuse_a_normal_reference():
    """反向守护：正常引用绝不能被误豁免 —— 否则这条检查对真缺失失明。"""
    normal = "  原始证据见 `runs/v7-det.json`，与本文数字一一对应。"
    assert vr._declared_missing(normal) is False


def test_declared_missing_words_are_all_declarative():
    """词表本身要能兜住"没随包/不存在"这几种说法。"""
    for line in ("未随包的 `runs/x.json`", "该文件不存在：`runs/x.json`",
                 "`runs/x.json` 未收录"):
        assert vr._declared_missing(line) is True, line


# ── 1b. 归类的**顺序**：先解析、再谈豁免（写反过一次，代价是 12 处漏检） ──
def test_classify_resolvable_path_is_never_excused(monkeypatch):
    """解析得到的路径**永远算检查过**，哪怕同行出现「缺」字。

    实测事故：`01-作品介绍文档.md` 的 `reports/v7-det.html`、`02` 的
    `runs/v7-mut-mutation-summary.json` 本来都能解析，只因同行带一个「缺」字
    就被划进豁免清单，一口气豁免了 12 处 —— 那等于把"凡提到缺失的句子里的
    路径都不查"，这条检查对**真缺失**也就瞎了。
    """
    monkeypatch.setattr(vr, "_resolve_ref", lambda rel: vr.PKG / "whatever")
    assert vr._classify_ref("runs/x.json", "缺少快照 `runs/x.json`") == "ok"


def test_classify_unresolvable_path_needs_explicit_declaration(monkeypatch):
    """解析不到的路径：文档自己声明了才豁免，否则就是缺。"""
    monkeypatch.setattr(vr, "_resolve_ref", lambda rel: None)
    assert vr._classify_ref(
        "runs/x.json", "| 缺少快照 `runs/x.json` | 2 |") == "declared"
    assert vr._classify_ref("runs/x.json", "见 `runs/x.json` 一节") == "missing"


def test_classify_unknown_path_is_missing(monkeypatch):
    """反向守护：没有任何声明措辞时必须报缺。"""
    monkeypatch.setattr(vr, "_resolve_ref", lambda rel: None)
    assert vr._classify_ref(
        "runs/ghost.json", "完整证据见 `runs/ghost.json` 一节") == "missing"


# ── 2. _force_write：穿过瞬时占用 + 清只读位 + 失败不抛 ──────────────
def test_force_write_overwrites_readonly_target(tmp_path):
    """目标是只读文件时也必须写得进去（只读会让 os.replace 直接失败）。"""
    src = tmp_path / "new.db"
    src.write_bytes(b"NEW-CONTENT")
    dst = tmp_path / "campus.db"
    dst.write_bytes(b"OLD-CONTENT")
    os.chmod(dst, stat.S_IREAD)                      # 去掉写位
    try:
        ok, err = vr._force_write(src, dst)
        assert ok is True, f"只读目标应当能覆盖，却失败：{err}"
        assert dst.read_bytes() == b"NEW-CONTENT"
    finally:
        os.chmod(dst, stat.S_IWRITE | stat.S_IREAD)


def test_force_write_creates_parent_dirs(tmp_path):
    """业务库所在目录可能是空的（首次解压），必须能自建。"""
    src = tmp_path / "a.db"
    src.write_bytes(b"X")
    dst = tmp_path / "deep" / "nested" / "campus.db"
    ok, err = vr._force_write(src, dst)
    assert ok is True, err
    assert dst.read_bytes() == b"X"


def test_force_write_returns_instead_of_raising(tmp_path, monkeypatch):
    """写不进去时必须**返回 False**（上层降级），不得把异常抛穿整份验证。

    实测 `_agcheck4`：`shutil.copy2` 抛 `PermissionError` 直接崩在栈里，
    于是"一个文件写不进去"变成了"整份验证没有结论"。
    """
    import shutil as _sh

    def _boom(*a, **kw):                             # noqa: ANN002, ANN003
        raise PermissionError(13, "Permission denied")

    monkeypatch.setattr(_sh, "copy2", _boom)
    src = tmp_path / "a.db"
    src.write_bytes(b"X")
    ok, err = vr._force_write(src, tmp_path / "b.db", tries=2)
    assert ok is False
    assert "PermissionError" in err


def test_force_write_leaves_no_temp_litter(tmp_path):
    """退避重试不能在目标目录里留下 `.agnewN` 垃圾文件。"""
    src = tmp_path / "a.db"
    src.write_bytes(b"X")
    dst = tmp_path / "campus.db"
    dst.write_bytes(b"Y")
    ok, _ = vr._force_write(src, dst)
    assert ok is True
    assert sorted(p.name for p in tmp_path.iterdir()) == ["a.db", "campus.db"]


# ── 3. 业务库比对：比的是**内容**，不是文件字节 ─────────────────────
def test_db_content_digest_ignores_byte_layout(tmp_path):
    """行序/页布局不同、内容相同的两个库必须摘要相同。

    若这里退化成比文件 sha256，"重建出来的库"会被误判成"fixture 被篡改"，
    `verify_release` 的核心论断（fixture 不是手工产物）就整条失效。
    """
    import sqlite3
    a, b = tmp_path / "a.db", tmp_path / "b.db"
    for path, rows in ((a, [(2, "b"), (1, "a")]), (b, [(1, "a"), (2, "b")])):
        c = sqlite3.connect(path)
        c.execute("create table t (id integer, name text)")
        c.executemany("insert into t values (?,?)", rows)
        c.commit()
        c.close()
    da, ca = vr._db_content_digest(a)
    db, cb = vr._db_content_digest(b)
    assert da == db, "内容相同、插入顺序不同的库必须同摘要"
    assert ca == cb == {"t": 2}


def test_db_content_digest_detects_content_change(tmp_path):
    """反向守护：真改了数据必须看得出来。"""
    import sqlite3
    a, b = tmp_path / "a.db", tmp_path / "b.db"
    for path, n in ((a, 1), (b, 2)):
        c = sqlite3.connect(path)
        c.execute("create table t (id integer)")
        c.executemany("insert into t values (?)", [(i,) for i in range(n)])
        c.commit()
        c.close()
    da, _ = vr._db_content_digest(a)
    db_, _ = vr._db_content_digest(b)
    assert da != db_


# ── 4. 包内路径必须不越界（"不使用开发目录"这条要求的机器化） ────────
def test_pkg_path_rejects_escape():
    """任何试图读到包外的路径都要当场抛错，不能安静读到开发机那份。"""
    try:
        vr.pkg_path("..", "..", "..", "some_dev_only_file.txt")
    except RuntimeError as e:
        assert "越界访问" in str(e)
    else:                                            # pragma: no cover
        raise AssertionError("越界路径没有被拦住")


def test_pkg_root_is_outer_delivery_when_present():
    """包根必须是"带交付标记"的那一层。

    踩过的坑：外层交付包与它的 `源码/` **同时**满足"能看到 agentguard/ 与
    yxy-agent/"，旧实现取了内层 → 锁文件报缺失、`原始证据-runs` 报不存在、
    顶层 00–09 文档**一处都没检查**。整条验证链静默降级。
    """
    assert vr.PKG.is_dir()
    if (ROOT.parent / ".git").exists() and not (vr.PKG / "requirements-lock.txt").is_file():
        pytest.skip("source checkout has no outer-delivery marker; package gate validates it")
    assert (vr.PKG / "requirements-lock.txt").is_file(), (
        "包根应含 requirements-lock.txt（内层 源码/ 没有这个文件）")


def test_requires_agentguard_and_sut_as_siblings():
    """拿不到两个兄弟目录就**明确报错**，不许静默降级。"""
    assert vr.AG.name == "agentguard"
    assert vr.SUT.name == "yxy-agent"
    assert vr.AG.parent == vr.SUT.parent


# ── 5. 文档 headline 数字必须能从原始 JSON 复算 ─────────────────────
def _facts(net: int = 15, det: int = 12, inactive=("F07", "F08", "F12")) -> dict:
    """造一份"与 v7 同构"的原始 JSON 事实。

    真实口径：15 个故障，F07/F08/F12 **没激活**（注入点惰性 / 档位不适用），
    其余 12 个**全部检出** → dr = 12/15 = 80%，applicable_dr = 12/12 = 100%。
    """
    summary = {"mutation_total": net, "mutation_detected": det,
               "per_fault": {f"F{i:02d}": (f"F{i:02d}" not in inactive)
                             for i in range(1, net + 1)}}
    evidence = {"rows": {f"F{i:02d}": {"activated": f"F{i:02d}" not in inactive}
                         for i in range(1, net + 1)}}
    return vr._dr_facts(summary, evidence)


def test_dr_facts_recomputed_from_raw_json():
    f = _facts()
    assert (f["detected"], f["total"]) == (12, 15)
    assert f["n_activated"] == 12
    assert round(f["applicable_dr"], 4) == 1.0
    assert f["not_activated"] == ["F07", "F08", "F12"]


def test_doc_metrics_accepts_consistent_docs():
    f = _facts()
    docs = [("00.md", "DR = 12/15（80.0%）；`applicable_dr = 12/12`。"
                      "F07、F08、F12 未激活。显示 `12 / 15 = 0.8`")]
    assert vr._doc_metric_findings(f, lambda: docs) == []


def test_doc_metrics_catches_stale_applicable_dr():
    """实测事故：`00`/`06` 还写着 v6 的 `applicable_dr = 13/13`。"""
    f = _facts()
    docs = [("00.md", "注意反向陷阱：`applicable_dr = 13/13` 只能作为补充")]
    bad = vr._doc_metric_findings(f, lambda: docs)
    assert bad and "13" in bad[0]


def test_doc_metrics_catches_parenthesised_applicable_dr():
    """`06` 的写法是 `` `applicable_dr`（13/13 = 100%）`` —— **等号在分数后面**。

    负对照实测：只认 `applicable_dr = A/B` 时，该报 3 处只报了 2 处
    （`06` 那句直接漏检）。两种写法都必须认。
    """
    f = _facts()
    docs = [("06.md", "> ⚠ **`applicable_dr`（13/13 = 100%）不得替代 DR**。")]
    bad = vr._doc_metric_findings(f, lambda: docs)
    assert bad and "已激活数是 12" in bad[0]


def test_doc_metrics_does_not_confuse_dr_with_applicable_dr():
    """反向守护：`applicable_dr` 与 `dr` 并列出现时不得互相串味。"""
    f = _facts()
    docs = [("02.md", "> `dr = 12/15`（权威口径）与 `applicable_dr = 12/12`"
                      "（已激活子集，仅作补充）。")]
    assert vr._doc_metric_findings(f, lambda: docs) == []


def test_doc_metrics_catches_stale_dr_fraction():
    f = _facts()
    docs = [("06.md", "本批次 `dr = 13/15`")]
    assert vr._doc_metric_findings(f, lambda: docs)


def test_doc_metrics_catches_broken_arithmetic():
    """实测事故：视频分镜写「显示 `13 / 15 = 0.8`」—— 13/15 根本不是 0.8。"""
    f = _facts()
    docs = [("09.md", "→ 切下一个镜头 | 显示 `13 / 15 = 0.8` |")]
    bad = vr._doc_metric_findings(f, lambda: docs)
    assert bad and "算术不成立" in bad[0]


def test_doc_metrics_catches_claiming_active_fault_is_inactive():
    """把**已激活**的故障说成未激活 = 掩盖真实漏检，必须抓。"""
    f = _facts()
    docs = [("00.md", "F07 和 F10 未检出，因为变异没激活")]
    bad = vr._doc_metric_findings(f, lambda: docs)
    assert bad and "F10" in bad[0]


def test_doc_metrics_allows_partial_enumeration():
    """反向守护：文档按小节拆开讲（§2 讲 F07/F08、§3 讲 F12）**不是缺陷**。

    所以"列举不全"这一向**故意不查** —— 这条测试把这个盲区钉成**已知边界**，
    避免以后有人顺手加一条 line 级规则，把正常排版全判成假红。
    """
    f = _facts()
    docs = [("05.md", "## 2 · F07 / F08 未检出 —— 是变异没激活")]
    assert vr._doc_metric_findings(f, lambda: docs) == []


def test_doc_metrics_ignores_contextual_fault_mentions():
    """反向守护：解释里**旁证**提到的故障号，不算作断言。

    实测假红：`| **F08** 检索降级 | **未激活** | … 且它与 F06 互斥 |`
    这行的主语是 F08，F06 只是解释 —— 按"整行出现过的 ID"判，
    `02` 与 `README.md` 各报了一处假红。判定必须收紧到**断言位置**。
    """
    f = _facts()
    docs = [("02.md", "| **F08** 检索降级 | **未激活** | 注入点是惰性的；"
                      "且它与 F06 互斥 | ❌ 不是。补用例也没用 |")]
    assert vr._doc_metric_findings(f, lambda: docs) == []
