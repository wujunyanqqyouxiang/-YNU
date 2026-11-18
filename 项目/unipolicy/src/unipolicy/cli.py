# -*- coding: utf-8 -*-
"""命令行入口：build / ask / batch / stats / chain。

    python -m unipolicy.cli build --corpus real
    python -m unipolicy.cli ask  "研究生国家奖学金的评审办法是什么"
    python -m unipolicy.cli batch --cases tests/cases.yaml
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

# 允许直接以脚本方式运行：把 src/ 加入 sys.path
_SRC = Path(__file__).resolve().parents[1]
if str(_SRC) not in sys.path:
    sys.path.insert(0, str(_SRC))

from unipolicy.pipeline import UniPolicyAgent, build_index  # noqa: E402
from unipolicy.settings import Settings                     # noqa: E402


def _agent(args) -> UniPolicyAgent:
    return UniPolicyAgent(config_path=args.config, build=args.rebuild,
                          run_id=getattr(args, "run_id", None))


def cmd_build(args):
    st = Settings(config_path=args.config)
    index, stats = build_index(st, force=True)
    print(json.dumps(stats, ensure_ascii=False, indent=2))


def cmd_ask(args):
    ag = _agent(args)
    ans = ag.ask(args.query)
    print(ans.answer)
    print("\n--- 引用 ---")
    for c in ans.citations:
        print(f"  {c['chunk_id']}  《{c['title']}》{c['article_no'] or ''}  score={c['score']}")
    print(f"\n[证据级别 {ans.evidence_level} | 延迟 {ans.latency_ms}ms | 日志 {ag.logger.path.name}]")


def cmd_stats(args):
    ag = _agent(args)
    print(json.dumps(ag.stats(), ensure_ascii=False, indent=2))


def cmd_chain(args):
    ag = _agent(args)
    print(json.dumps(ag.revision_chain(title=args.title, doc_id=args.doc_id),
                     ensure_ascii=False, indent=2))


def cmd_batch(args):
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
    from tests.run_cases import run_suite
    run_suite(cases_path=Path(args.cases), config_path=args.config,
              rebuild=args.rebuild, run_id=args.run_id)


def main(argv=None):
    p = argparse.ArgumentParser(prog="unipolicy", description="UniPolicy Agent MVP")
    p.add_argument("--config", default=None, help="配置文件路径")
    p.add_argument("--corpus", default=None, choices=["real", "synthetic"],
                   help="覆盖 config 中的 corpus.active")
    p.add_argument("--rebuild", action="store_true", help="强制重建索引")
    p.add_argument("--run-id", dest="run_id", default=None)
    sub = p.add_subparsers(dest="cmd", required=True)

    sub.add_parser("build", help="构建索引").set_defaults(func=cmd_build)
    a = sub.add_parser("ask", help="单条问答")
    a.add_argument("query")
    a.set_defaults(func=cmd_ask)
    sub.add_parser("stats", help="语料与索引统计").set_defaults(func=cmd_stats)
    c = sub.add_parser("chain", help="查询版本沿革")
    c.add_argument("--title", default=None)
    c.add_argument("--doc-id", default=None)
    c.set_defaults(func=cmd_chain)
    b = sub.add_parser("batch", help="批量跑测试案例")
    b.add_argument("--cases", default="tests/cases.yaml")
    b.set_defaults(func=cmd_batch)

    args = p.parse_args(argv)
    if args.corpus:
        import os
        os.environ["UNIPOLICY_CORPUS"] = args.corpus
    args.func(args)


if __name__ == "__main__":
    main()
