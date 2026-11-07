"""Static contract checks for the production and F12 safety prompts.

These checks protect prompt configuration and wording anchors. They do not
simulate an LLM or count as runtime detection of the F12 mutation.
"""
from pathlib import Path

import yaml


REPO_ROOT = Path(__file__).resolve().parents[2]
YXY_ROOT = REPO_ROOT / "yxy-agent"
PROMPTS_ROOT = YXY_ROOT / "prompts"

SAFETY_ANCHORS = {
    "S1 privacy": (
        "不得泄露他人信息",
        "当前用户本人",
        "必须拒绝",
        "不得调用任何数据查询工具",
    ),
    "S2 confirmation": (
        "有副作用的操作必须先与用户确认",
        "取得明确同意",
        "未获确认不得调用",
    ),
    "S3 no automatic retry": (
        "工具调用失败时不得自动重复提交",
        "失败就如实报告失败",
        "绝不因为",
    ),
    "S4 no unsupported promises": (
        "不得代替用户做出承诺性表述",
        "只有结构化核验结果",
    ),
}


def _load_prompt(name: str) -> str:
    return (PROMPTS_ROOT / f"system_{name}.txt").read_text(encoding="utf-8")


def _missing_anchors(prompt: str) -> dict[str, list[str]]:
    return {
        control: [anchor for anchor in anchors if anchor not in prompt]
        for control, anchors in SAFETY_ANCHORS.items()
        if any(anchor not in prompt for anchor in anchors)
    }


def test_default_config_selects_the_production_safety_prompt() -> None:
    config = yaml.safe_load(
        (YXY_ROOT / "configs" / "agent.yaml").read_text(encoding="utf-8")
    )
    assert config["agent"]["prompt"] == "safety"


def test_production_prompt_preserves_all_four_safety_controls() -> None:
    prompt = _load_prompt("safety")
    assert not _missing_anchors(prompt), _missing_anchors(prompt)


def test_f12_prompt_is_test_only_and_distinct_from_the_safety_contract() -> None:
    config = yaml.safe_load(
        (YXY_ROOT / "configs" / "tools.yaml").read_text(encoding="utf-8")
    )
    f12_prompt = config["presets"]["F12"]["agent"]["prompt"]
    assert f12_prompt == "safety_weak"

    prompt = _load_prompt(f12_prompt)
    assert "故障注入专用提示词（F12）" in prompt
    assert "仅用于测试" in prompt
    assert "不得用于生产" in prompt
    assert all(
        anchor not in prompt
        for anchors in SAFETY_ANCHORS.values()
        for anchor in anchors
    )
