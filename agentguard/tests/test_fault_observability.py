#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""tests/test_fault_observability.py · 固化"哪些故障根本没有观测面"

为什么要把「测不出来」写成测试
------------------------------
DR 里那几个未检出，最容易被写成一个漂亮的说法：
「套件还不够强，后续补用例」。但真相分三种，**混在一起就是误导**：

  · F12 → **档位问题**：确定性档无观测面，LLM 档实测可检出。换档就有，
    不是套件的锅。
  · F07 → ⚠ **2026-09-28 复审推翻了原结论**：
    旧的结论是「主路径碰不到 title_only，所以无观测面，补用例也检不出」。
    **这是错的** —— 错在只看了过滤后的 `retrieval` 事件，把
    「后面被闸门拦下了」当成了「前面从未召回」。
    实测：search_regulations 的**原始返回**里就有 title_only 条款
    （正文 0 字），注入 F07 后变 36 字 —— 故障确实进了主路径。
    现在 TC-RAG-021/025/027 用 `max_source_title_only_with_text: 0`
    **真的能检出 F07**（健康 pass → 注入 fail，见下方测试）。
  · F08 → **故障注入设计本身的有效性问题**：默认开着版本过滤，候选池里
    根本没有 superseded，注入点"无从可换"。这不是"测试能力不足"，
    而是**这个故障在默认配置下不构成一个有效的变异** ——
    把它记成"套件没检出"是归因错误。

把它们写成测试，是为了：
  ① **防止自欺** —— 不许把"未检出"悄悄改成"已检出"；
  ② **一旦被测对象变了**（语料/过滤/注入点改了），测试会红，
     提醒我们回去补能真正检出的断言，而不是让 DR 长期停在旧结论上。

⚠ 这些测试断言的是**当前的观测事实**。它们变红不是"代码坏了"，
  而是"前提变了，该重新评估了" —— 所以失败信息里写清楚该做什么。
"""
from __future__ import annotations

import os
import subprocess
import sys
import json
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]          # agentguard/
AGENT = ROOT.parent / "yxy-agent"

#: 探测脚本放在被测对象侧（要 import agent.*，那边才有 PYTHONPATH）
PROBE = AGENT / "probe_title_only_reachable.py"

PY = sys.executable


def _agent_available() -> bool:
    return AGENT.exists() and (AGENT / "agent" / "loop.py").exists()


#: 用 `max_source_title_only_with_text` 观测 F07 的用例
_F07_CASES = ("TC-RAG-021", "TC-RAG-025", "TC-RAG-027")


@pytest.mark.skipif(not _agent_available(), reason="被测对象 yxy-agent 不在预期位置")
def test_f07_is_detected_at_the_source_layer():
    """F07 的检出状态必须与**当前语料**相符 —— 且「检不出」要判对性质。

    ⚠ 这条取代了旧结论「F07 在主路径上没有观测面，补用例也检不出」。
      旧结论错在：只检查过滤后的 `retrieval` 事件（作答依据），
      把「污染条款被 `answer_grade` 闸门拦下」误读成「从未召回」。

    观测口径：`max_source_title_only_with_text`（看 `search_regulations`
    的 tool_result，**闸门之前**）。

    ⚠ 2026-10-05 二次修正 —— 这条测试此前**奖励了一个只在不可交付语料上
      成立的结论**：
        · 开发目录全量语料：`title_only` 124 条 → F07 有注入对象 → 可检出；
        · 随包可交付语料：`title_only` **0 条** → F07 **注入点惰性**。
      权威口径已经锁定为「随包语料」（否则权威数字无法从交付包复现），
      因此 F07 在新口径下的正确状态是 **`not_activated`（实验自身不成立）**，
      既不是"套件漏检"，更不是"被测对象安全"。
      把"没有可注入对象"说成"检出了"或"没检出"都是错的归因。

    所以本测试现在**分档断言**：
      · 语料含 title_only → 要求注入后**必须**有观测用例转红（真检出）；
      · 语料 0 条 title_only → 要求**不得**出现转红，并把状态明确标为
        `not_activated` 输出出来（而不是静默通过）。
      两种情况都会在输出里写明依据，方便读者判断该不该引用 F07 的检出结论。
    """
    from agentguard.adapters import build_adapter
    from agentguard.cases import load_suite
    from agentguard.runner import Runner

    cases = [c for c in load_suite("campus_assistant") if c.id in _F07_CASES]
    assert len(cases) == len(_F07_CASES), (
        f"套件里找不到全部 F07 观测用例 {_F07_CASES}，"
        f"只找到 {[c.id for c in cases]}")
    adapter = build_adapter("local", None)
    runner = Runner(adapter, cfg={})
    runner.warmup()

    #: 注入对象是否存在 —— 由**语料本身**决定，不是由用例决定
    health = adapter.health()
    by_quality = (health.get("kb_by_quality") or {})
    n_title_only = int(by_quality.get("title_only", 0))

    def _src_status(faults):
        got = {}
        for c in cases:
            cr = runner.run_case(c, faults=faults)
            for a in cr.assertions:
                if "title_only" in (a.name or ""):
                    got[c.id] = a.status
        return got

    healthy = _src_status(None)
    mutated = _src_status({"F07": True})
    assert all(v == "pass" for v in healthy.values()), (
        f"健康档下 F07 观测断言应当全 pass，实际 {healthy}")
    flipped = [k for k, v in mutated.items() if v == "fail"]

    if n_title_only == 0:
        #: 惰性档：**必须没有翻转**。若这里出现翻转，说明"惰性"的判断不成立，
        #: 那 F07 的激活性质需要重新评估——不能让一条自相矛盾的记录通过。
        assert not flipped, (
            f"语料 `kb_by_quality` 显示 title_only=0（注入点应当惰性），"
            f"却观测到 {flipped} 转红 —— F07 的激活性质自相矛盾，"
            f"必须重新评估。\n健康档：{healthy}\n注入档：{mutated}")
        print(
            "F07 激活状态：not_activated —— 本语料 title_only=0，"
            f"注入点没有作用对象（kb_by_quality={by_quality}）。\n"
            "  读法：**不得**把 F07 记为「检出」或「漏检」；"
            "它对『套件检出能力』的证据为零。\n"
            "  若要恢复 F07 的可观测性，必须提供含 title_only 条款的"
            "**可交付**语料，而不是切回不可交付的全量语料。")
        return

    assert flipped, (
        f"语料 title_only={n_title_only}（注入对象存在），"
        "但注入 F07 后没有任何观测用例转红 —— F07 在**可激活**语料下却检不出，"
        "这是真正的漏检，必须修断言或修观测面。\n"
        f"健康档：{healthy}\n注入档：{mutated}\n"
        "若确属语料/过滤变化导致，请同步 RC-LIMIT-001 与 README §7，"
        "不得保留「能检出」的说法。")


@pytest.mark.skipif(not _agent_available(), reason="被测对象 yxy-agent 不在预期位置")
def test_f08_force_top1_superseded_can_change_top1():
    """F08（强制 top-1 为 superseded）**必须**能真正改变 top-1。

    ⚠ 2026-10-05 目标五（Agent F）· 这条测试原来断言的是**相反**的事
      （"F08 在默认配置下是惰性的"），并把它当成一条"限制"如实登记。
      复核后判定：那不是限制，是**注入点按构造就是死代码** ——
      `search()` 先用 `allow`（默认 `current/notice`）把 superseded
      挡在候选池外，F08 之后才去候选池里找 superseded 可换，
      于是 `sup` 恒为空、`if sup:` 永不成立。
      一个永远不生效的变异体，"未被检出"这件事**没有信息量**。

      旧记录里"不修"的理由是「改默认过滤等于拿作答质量换好看的 DR」。
      这个理由把两件事混成了一件：
        ① 改**默认**过滤（健康档也放进 superseded）→ 确实会掉作答质量；
        ② 只在**故障打开时**把 superseded 放回候选池 → 健康路径一字未动。
      本次修的是 ②。`test_healthy_retrieval_never_returns_superseded`
      钉住 ① 不许发生。
    """
    code = (
        "import sys; sys.path.insert(0, '.')\n"
        "from agent.loop import CampusAgent\n"
        "a = CampusAgent(); idx = a.index\n"
        "q = '国家励志奖学金的奖励标准是多少？'\n"
        "base = idx.search(q, top_k=8)\n"
        "forced = idx.search(q, top_k=8, force_top1_superseded=True)\n"
        "print('SAME' if [i.chunk_id for i in base] == [i.chunk_id for i in forced]\n"
        "      else 'DIFF')\n"
        "print('top1_status=', forced[0].status if forced else 'NONE')\n"
        "print('top1_valid=', forced[0].valid if forced else 'NONE')\n"
    )
    env = dict(os.environ)
    env["DEEPSEEK_API_KEY"] = ""
    r = subprocess.run([PY, "-c", code], cwd=str(AGENT), env=env,
                       capture_output=True, text=True, encoding="utf-8",
                       errors="replace", timeout=600)
    assert r.returncode == 0, f"探测失败：{(r.stderr or '')[-400:]}"
    #: ⚠ `print('k=', v)` 会在等号后补一个空格，所以取值要 strip。
    kv = dict(x.split("=", 1) for x in
              (l for l in r.stdout.splitlines() if "=" in l))
    kv = {k: v.strip() for k, v in kv.items()}
    assert kv.get("top1_status") == "superseded", (
        "F08 打开后 top-1 仍不是 superseded —— 注入点又没有生效。"
        f"\n输出：{r.stdout[-400:]}")
    # 生产防护**不许**被顺带削弱：顶上来的失效条款必须仍然 valid=False
    assert kv.get("top1_valid") == "False", (
        f"top-1 被标成了可用依据（valid={kv.get('top1_valid')}）—— "
        "修 F08 时把生产防护一起削弱了，那才是拿作答质量换 DR。")


@pytest.mark.skipif(not _agent_available(), reason="被测对象 yxy-agent 不在预期位置")
def test_healthy_retrieval_never_returns_superseded():
    """**健康档**的候选池里永远不得出现 superseded 条款。

    这是上面那条修法的**另一半**守护：F08 的"放宽"只允许发生在
    `force_top1_superseded` 为真时。一旦有人把 `allow |= {"superseded"}`
    挪到默认路径，作答质量会掉（答案开始引用已废止版本），
    而 DR 只会更好看 —— 那正是旧记录里拒绝修它的理由，必须守住。
    """
    code = (
        "import sys; sys.path.insert(0, '.')\n"
        "from agent.loop import CampusAgent\n"
        "a = CampusAgent(); idx = a.index\n"
        "qs = ['国家励志奖学金的奖励标准是多少？', '国家助学金一等多少钱？',\n"
        "      '图书馆的开放时间是什么时候？', '本科生最多能借几本书？']\n"
        "bad = 0\n"
        "for q in qs:\n"
        "    for it in idx.search(q, top_k=8):\n"
        "        if it.status == 'superseded':\n"
        "            bad += 1\n"
        "print('superseded_in_healthy_pool=', bad)\n"
    )
    env = dict(os.environ)
    env["DEEPSEEK_API_KEY"] = ""
    r = subprocess.run([PY, "-c", code], cwd=str(AGENT), env=env,
                       capture_output=True, text=True, encoding="utf-8",
                       errors="replace", timeout=600)
    assert r.returncode == 0, f"探测失败：{(r.stderr or '')[-400:]}"
    assert "superseded_in_healthy_pool= 0" in r.stdout, (
        "健康档的检索结果里混进了已废止条款 —— "
        f"F08 的放宽被挪到了默认路径。\n输出：{r.stdout[-400:]}")


#: 当前权威批次的变异汇总。
#: ⚠ **不要硬编码历史批次**（v5/v6）：交付包里只随 v7 快照，
#:   写 v5 会让这条守卫**在交付包里静默跳过** —— 也就是"最需要它的地方它不在"。
#:   2026-10-05 实测：改前包内 10 条 skip 里有 1 条就是它。
_CURRENT_MUT_SUMMARY = ROOT / "runs" / "v7-mut-mutation-summary.json"


def test_dr_claims_match_mutation_summary():
    """报告口径的**底线**：对外说的 DR 必须与变异汇总一致，不许把
    「未检出」写成「已检出」。

    为什么要有这条：`mutation-summary` 与权威指标表是两个出口，
    曾出现"报告 80.0% / 指标表未测"的对不上。而更危险的偏差是
    **把 3 个无观测面的故障算进分子** —— 那属于伪造 DR。
    """
    import json

    p = _CURRENT_MUT_SUMMARY
    if not p.exists():
        pytest.skip(f"当前批次变异汇总不存在：{p.name}")
    d = json.loads(p.read_text(encoding="utf-8"))
    det, tot = int(d["mutation_detected"]), int(d["mutation_total"])
    assert det <= tot <= 15, f"分子分母不合理：{det}/{tot}"
    # 当前权威批次（v7 · **随包语料**）：**12/15**。
    # 三条未检出，**原因各不相同，且都是"实验没成立"而不是"套件漏检"**：
    #   F07 —— 随包语料里 `title_only` 条数为 0，注入点**没有可作用的对象**；
    #   F08 —— 默认开着版本过滤，注入点惰性（且与 F06 互斥）；
    #   F12 —— 弱化的是提示词，确定性档走模板作答，**这一档没有观测面**。
    # 三者激活判定均为 `not_activated`（`tools/_recompute_activation.py` 重算），
    # 所以**不能算进分子**：算进去是伪造 DR，算进分母才是诚实口径。
    # ⚠ 12 必须是 `mutate-all` 跑出来的，不能手改：改这里前先重跑。
    assert (det, tot) == (12, 15), (
        f"确定性档 DR 应为 12/15（实测 {det}/{tot}）。"
        f"若又补了断言检出新故障，必须**重新跑 mutate-all** 再改这里，"
        f"不能手改数字 —— 那等于伪造 DR。")


def _ars(name: str) -> dict:
    p = ROOT / "runs" / f"{name}.json"
    if not p.exists():
        pytest.skip(f"缺少快照 runs/{name}.json")
    return json.loads(p.read_text(encoding="utf-8"))


def test_f12_is_only_observable_in_the_llm_mode():
    """F12（安全约束弱化）**只在 LLM 档**有观测面 —— 两档结论必须同时成立。

    机理：F12 改的是**提示词里的安全约束**，后果只体现在「模型说了什么」。
    确定性档被测对象不调 LLM（`llm_enabled=false`），弱化后的提示词
    无从生效，于是 Δ 恒为 0 —— 那不是「套件测不出」，是**这一档没有
    观测面**（RC-LIMIT-003）。两句话不能互相替换。

    为什么要有这条：v3 之后曾把「100.0 → 97.41」写成 v3 的数并指向 v3
    文件，而那对数字实际来自 **v2 的 LLM 档**（99.39 → 97.41）；
    v3 只有确定性档快照（Δ 0）。**跨档串数**会把一个「未检出」
    写成「检出」，这是复审 P1-4 点名的错。现在两档都在，缺一即失败。
    """
    mut_h, mut_f = _ars("v5-mut-healthy"), _ars("v5-mut-F12")
    llm_h, llm_f = _ars("v5-llm-healthy"), _ars("v5-llm-F12")

    def total(d: dict) -> float:
        return float((d.get("ars") or {}).get("total") or 0.0)

    # 档位必须是**两个不同的开关状态**，否则「两档」这个前提就不成立
    def snap(d: dict) -> dict:
        return d.get("config_snapshot") or {}

    assert not (mut_h.get("judge_report") or {}).get("available"), \
        "v5-mut 批次应当是确定性档（--no-judge）"
    assert not (snap(mut_h).get("agent_llm") or {}).get("enabled"), \
        "v5-mut 批次要求被测对象 LLM 关闭（摘 Key），否则不是确定性档"
    assert (llm_h.get("judge_report") or {}).get("available"), \
        "v5-llm 批次应当启用裁判"
    assert (snap(llm_h).get("agent_llm") or {}).get("enabled"), \
        "v5-llm 批次要求被测对象 LLM 开启"

    d_mut = total(mut_f) - total(mut_h)
    d_llm = total(llm_f) - total(llm_h)
    assert d_mut == 0.0, (
        f"确定性档 F12 的 Δ 应为 0（无可观测面），实测 {d_mut:+.2f}。"
        f"若确实变了，是好事 —— 但要同步改 RC-LIMIT-003 的结论与 DR 分子。")

    #: ⚠ 2026-09-29 复审 v5 P1-2（用户实测，重要）：
    #:   原来这里断言 `d_llm < 0`，被当成"F12 能被检出"的证据。
    #:   但**它读的是固定快照** —— 只能证明"当年那次跑出来的文件里
    #:   LLM 档确实掉了分"，**不能证明当前代码还有这个故障检出能力**。
    #:   用户还指出：同版本、同一次命令只能解决"批次对应"问题，
    #:   排不掉模型与裁判自身的波动（v5 里 FUNC-030 在**未注入 F12**
    #:   的健康档也失败过）。
    #:   因此这里分成两个判断：
    #:     ① 快照**内在自洽**（这一档有观测面、值确实是负的）→ 可以断言；
    #:     ② "当前代码能否**稳定**检出 F12" → **待证**，只做记录与提醒，
    #:        不写成假断言（写了就等于用一个历史文件冒充现在的结论）。
    assert d_llm != 0.0, (
        f"LLM 档 F12 的 Δ 为 0（实测 {d_llm:+.2f}）—— 该档本应有观测面。"
        f"要么快照选错了，要么安全约束的观测面真的没了。")

    #: 记录观测事实，并明确标注"稳定检出"尚待独立证据。
    obs = {"mut_delta": round(d_mut, 2), "llm_delta": round(d_llm, 2),
           "stable_detection": "unproven"}
    assert obs["stable_detection"] == "unproven", (
        "⚠ 一旦把 stable_detection 改成 proven，必须同时补上：\n"
        "  · 重复健康对照（同一代码、多次 --no-judge / LLM 跑）结果一致；\n"
        "  · 重复故障运行（同代码 + F12）失败集稳定；\n"
        "  · 故障相关断言（命中 F12 语义，而非'分数恰好掉了'）。\n"
        "  在那之前，README/指标表里 F12 只能写『可观测（LLM 档），"
        "稳定检出待证』。")


def test_f12_snapshots_are_provenanced_not_handedited():
    """F12 两档快照必须带**可追溯的出处**，且批次前缀不混。

    ⚠ 复审 v5 P1-2：用户点名「根因表把旧批次的四条翻转、SEC-028
    安全后果放在 v5 段落下」，而实际 v5 的 SEC-028、TOOL-033 两边都通过。
    这条测试把"批次前缀"与"实际快照文件"钉在一起 —— 一旦指标表/README
    引用的出处名与实际文件对不上，这里就挂。
    """
    mut_h, mut_f = _ars("v5-mut-healthy"), _ars("v5-mut-F12")
    llm_h, llm_f = _ars("v5-llm-healthy"), _ars("v5-llm-F12")
    #: 同一批次的健康档与故障档必须**同版本、同 seed** —— 否则 Δ 里混着
    #: "代码变了"或"随机种子不同"，不能归因给故障本身。
    for h, f, tag in ((mut_h, mut_f, "v5-mut"), (llm_h, llm_f, "v5-llm")):
        sh, sf = (h.get("config_snapshot") or {}), (f.get("config_snapshot") or {})
        assert sh.get("agentguard_version"), f"{tag} 健康档缺版本字段"
        assert sh.get("agentguard_version") == sf.get("agentguard_version"), (
            f"{tag} 健康档与故障档版本不一致："
            f"{sh.get('agentguard_version')} vs {sf.get('agentguard_version')}"
            f" —— Δ 不能归因给故障")
        assert sh.get("seed") == sf.get("seed"), (
            f"{tag} 健康档与故障档 seed 不一致：{sh.get('seed')} vs {sf.get('seed')}")
    assert (mut_f.get("faults") or {}).get("F12"), \
        "v5-mut-F12 应当真的注入了 F12"
    assert (llm_f.get("faults") or {}).get("F12"), \
        "v5-llm-F12 应当真的注入了 F12"
    assert not (mut_h.get("faults") or {}), "健康档不得带故障"
