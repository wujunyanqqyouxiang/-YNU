"""当前**权威批次前缀**（单一来源）。

⚠ 为什么要有这个文件
-------------------
交付包里所有批次名都必须从**这一处**取。批次字面量散落在各处时，
改了一处忘了另一处，就会把**上一版的数字**混进这一批交付物 ——
本项目已经因此踩过两次：

* `tools/build_review_package.py` / `build_delivery_zip.py` 里的 `BATCH` 不一致；
* `tools/*.py` 的**默认基线**长期停在 `v9-*`，于是
  `runs/v10-weight-perturb.json` / `runs/v10-alpha-scan.json` 这两个
  「名字是 v10」的产物，实际是拿 **v9 健康档**算出来的
  （`healthy_source: runs/v9-det.json`）—— 分数区间因此整体偏低一个档位，
  而文件名和文档都不会告诉你这件事。

现在统一从这里取：**换批次只改这一行**。

换批次的完整清单（漏一处就会混进上一版数字）
--------------------------------------------
1. 本文件 `BATCH`
2. `agentguard/tools/verify_release.py :: BATCH`
3. `tools/build_review_package.py :: BATCH`
4. `tools/build_delivery_zip.py :: BATCH`
5. `agentguard/tests/test_analysis.py :: DELIVERED_RUNS`
6. 全部交付文档的批次名与数字（按 `runs/current_facts.json` 逐处核对）
"""
from __future__ import annotations

#: 权威批次前缀。产物文件名一律是 `{BATCH}-det.json` / `{BATCH}-mut-*.json` …
BATCH = "v10"

#: 变异批次独立前缀：`--out-prefix {MUT_PREFIX}`。
#: ⚠ 必须与普通 run 的前缀**不同**，否则会把带变异数据的快照覆盖掉。
MUT_PREFIX = f"{BATCH}-mut-"


def det_run() -> str:
    """确定性档（★权威档）的 run 路径，相对 `agentguard/`。"""
    return f"runs/{BATCH}-det.json"


def mut_healthy_run() -> str:
    """变异批次自带的健康档快照路径。"""
    return f"runs/{MUT_PREFIX}healthy.json"


def mut_glob() -> str:
    """变异逐故障产物的人读 glob（供打印用）。"""
    return f"{MUT_PREFIX}F*.json"
