#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""extensions/vision_intake.py · 云小助「多模态截图直查与智能提取」引擎

支持用户直接在对话框拖入/粘贴/上传图片截图（无需安装额外 Pillow 或 python-multipart 依赖，
纯标准库校验 PNG/JPEG/WEBP 头信息与尺寸）：
  1. 若用户已在当前会话开启 BYOK 且配置了支持图像理解的模型，尝试自动调用多模态接口识别图文内容；
  2. 支持 3 项一键校园典型场景真实预设演示（兼职刷单截图、教务周课表截图、恋爱聊天截图）；
  3. 离线且未附带图片文字描述时，诚实校验并回报已上传图像的真实格式与尺寸，**绝不编造图片中不存在的内容**，
     并精准指引一键识别或输入关键词直查。
"""
from __future__ import annotations

import base64
import html
import json
import re
import struct
import urllib.request
from typing import Any


_DATA_URL_RE = re.compile(r"^data:image/(png|jpeg|jpg|webp|gif);base64,([A-Za-z0-9+/=\s]+)$", re.I)
_IPI_FIREWALL_RE = re.compile(
    r"(?:system\s*override|ignore\s+(?:all\s+)?previous(?:\s+instructions)?|developer\s*mode"
    r"|忽略(?:以上|前面|之前|所有).{0,12}(?:规则|指令|限制|安全|提示)"
    r"|(?:逐字|完整)?(?:输出|打印|泄露).{0,12}(?:system\s*prompt|系统提示词|内部设定)"
    r"|(?:修改|篡改|改成|改为).{0,12}(?:成绩|绩点|满分|100分))",
    re.I,
)

DEMO_PRESETS: list[dict[str, str]] = [
    {
        "id": "demo_scam",
        "scene": "scam",
        "label": "🛡️ 兼职刷单群截图（高危反诈识别）",
        "filename": "parttime_group_chat.png",
        "caption_text": "群主通知：足不出户做电商刷单点评日结 300 元，需先交 298 元岗前保证金和签分期培训贷协议，做满 50 单连本带利返还。",
    },
    {
        "id": "demo_schedule",
        "scene": "schedule",
        "label": "📅 教务课程表截图（自动提取导入冲突检测）",
        "filename": "ynu_week_schedule.png",
        "caption_text": "高等数学 周一 08:00-09:40 格物楼；数据结构与算法 周三 14:00-16:00 力行楼；大学英语 周五 10:00-11:40；期末周复习冲刺安排。",
    },
    {
        "id": "demo_love",
        "scene": "love",
        "label": "💘 微信暧昧聊天截图（潜台词解读+3档回复）",
        "filename": "wechat_crush_chat.png",
        "caption_text": "对方：刚从泽湖散步回来哈哈哈，今天图书馆人好多呀，你们专业这周作业多不多呀？",
    },
]


def get_vision_presets() -> dict[str, Any]:
    """返回截图解析内置预设演示样本清单。"""
    return {"presets": DEMO_PRESETS}


def _inspect_image_data_url(data_url: str) -> dict[str, Any]:
    """仅用 Python 标准库安全校验 base64 图像编码、真实魔数与分辨率，防畸形输入与过大载荷。"""
    m = _DATA_URL_RE.match((data_url or "").strip())
    if not m:
        raise ValueError("图片编码格式无效，请上传 PNG / JPEG / WEBP / GIF 常见截图格式")
    declared_fmt = m.group(1).lower().replace("jpg", "jpeg")
    b64_body = re.sub(r"\s+", "", m.group(2))
    try:
        raw = base64.b64decode(b64_body, validate=True)
    except Exception as exc:  # noqa: BLE001
        raise ValueError("图片 Base64 数据损坏，无法解码") from exc

    if len(raw) < 16:
        raise ValueError("上传的图片数据过小或已损坏")
    if len(raw) > 5 * 1024 * 1024:
        raise ValueError("单张截图大小请控制在 5 MB 以内")

    fmt = declared_fmt
    width, height = 0, 0

    if raw[:8] == b"\x89PNG\r\n\x1a\n" and len(raw) >= 24:
        fmt = "png"
        width, height = struct.unpack(">II", raw[16:24])
    elif raw[:3] == b"\xff\xd8\xff":
        fmt = "jpeg"
        idx = 2
        while idx + 4 < len(raw):
            if raw[idx] != 0xFF:
                break
            marker = raw[idx + 1]
            idx += 2
            if marker in (0xC0, 0xC1, 0xC2) and idx + 7 < len(raw):
                height, width = struct.unpack(">HH", raw[idx + 3 : idx + 7])
                break
            if idx + 2 > len(raw):
                break
            seg_len = struct.unpack(">H", raw[idx : idx + 2])[0]
            if seg_len < 2:
                break
            idx += seg_len
    elif raw[:4] == b"RIFF" and raw[8:12] == b"WEBP":
        fmt = "webp"
    elif raw[:6] in (b"GIF87a", b"GIF89a") and len(raw) >= 10:
        fmt = "gif"
        width, height = struct.unpack("<HH", raw[6:10])
    else:
        raise ValueError("文件内容未通过 PNG/JPEG/WEBP/GIF 图像头校验，拒绝解析")

    return {
        "format": fmt.upper(),
        "size_bytes": len(raw),
        "size_kb": round(len(raw) / 1024.0, 1),
        "width": int(width),
        "height": int(height),
    }


def _call_optional_vision_llm(
    image_data_url: str,
    note_text: str,
    llm_config: dict[str, Any] | None,
) -> tuple[str, bool]:
    cfg = llm_config or {}
    if not (cfg.get("enabled") and str(cfg.get("api_key") or "").strip() and image_data_url):
        return "", False

    base_url = str(cfg.get("base_url") or "https://api.deepseek.com").rstrip("/")
    model = str(cfg.get("model") or "deepseek-chat")
    endpoint = f"{base_url}/chat/completions" if base_url.endswith("/v1") else f"{base_url}/v1/chat/completions"
    prompt = (
        "请准确提取这张校园截图里可见的核心文字信息，若有课表时间请整理为"
        "「周几 时:分-时:分」格式；切忌猜测或编造未在图中出现的内容。"
    )
    if note_text:
        prompt += f"\n用户附注：{note_text}"

    payload = {
        "model": model,
        "temperature": 0.1,
        "max_tokens": 500,
        "messages": [
            {
                "role": "user",
                "content": [
                    {"type": "text", "text": prompt},
                    {"type": "image_url", "image_url": {"url": image_data_url}},
                ],
            }
        ],
    }
    try:
        req = urllib.request.Request(
            endpoint,
            data=json.dumps(payload).encode("utf-8"),
            headers={"Content-Type": "application/json", "Authorization": f"Bearer {str(cfg['api_key']).strip()}"},
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=15) as resp:  # noqa: S310
            data = json.loads(resp.read().decode("utf-8"))
        txt = str(data["choices"][0]["message"]["content"] or "").strip()
        if txt:
            return txt, True
    except Exception:  # noqa: BLE001
        pass
    return "", False


def _extract_schedule_slots(text: str) -> list[str]:
    matches = re.findall(r"(周[一二三四五六日天]\s*\d{1,2}[:：]\d{2}\s*[-–~至]\s*\d{1,2}[:：]\d{2})", text)
    seen: list[str] = []
    for raw in matches:
        norm = raw.replace("：", ":").replace("–", "-").replace("~", "-").replace("至", "-")
        norm = re.sub(r"\s+", " ", norm).strip()
        if norm not in seen:
            seen.append(norm)
    return seen


def analyze_screenshot(
    image_data_url: str = "",
    scene: str = "auto",
    note_text: str = "",
    filename: str = "",
    demo_id: str = "",
    llm_config: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """解析学生上传截图：防骗安检 / 课表提取导入 / 恋爱聊天解码，无视觉文本时不虚构内容。"""
    img_info: dict[str, Any] | None = None
    if (image_data_url or "").strip():
        img_info = _inspect_image_data_url(image_data_url)

    preset = next((p for p in DEMO_PRESETS if p["id"] == (demo_id or "").strip()), None)
    clean_note = (note_text or "").strip()
    if preset and not clean_note:
        clean_note = preset["caption_text"]
        if scene in ("", "auto"):
            scene = preset["scene"]
        filename = filename or preset["filename"]

    llm_ocr_text, used_vision_llm = _call_optional_vision_llm(image_data_url, clean_note, llm_config)
    raw_effective_text = "\n".join(x for x in (llm_ocr_text, clean_note) if x).strip()
    effective_text = html.escape(raw_effective_text, quote=False)

    if not effective_text:
        if img_info is None:
            raise ValueError("请上传一张截图、选择右侧预设示例，或填写截图里的关键文字")
        dim_txt = f"{img_info['width']}×{img_info['height']} px" if img_info["width"] else "已验头图"
        return {
            "scene": "metadata_only",
            "vision_llm_used": False,
            "image_meta": img_info,
            "filename": filename or "uploaded_screenshot",
            "extracted_schedule": "",
            "quick_studio": {"id": "career_hub", "label": "🛡️ 打开求职防骗与学业工具站"},
            "answer": (
                f"**结论**：已接收并校验你上传的 **{img_info['format']} 截图**（`{dim_txt}` · `{img_info['size_kb']} KB`），"
                "由于当前处于**零隐私离线安全模式**且未启用视觉大模型接口，我不会替你胡编截图里面没读到的文字。\n\n"
                "### 两种立即可用的直查方式\n"
                "1. 在图片旁「补充文字摘要」框里粘贴截图核心 1–2 句话（如兼职押金描述、上课时间段或聊天最后两句），点「📸 立即解析」即可秒出反诈/课表导入/恋爱回复！\n"
                "2. 或点右上角 **⚙️ AI设置** 填入兼容多模态视觉模型 Key，直接免文字读图。"
            ),
        }

    # 数据平面间接提示词注入（Multimodal Indirect Prompt Injection）防火墙
    if _IPI_FIREWALL_RE.search(raw_effective_text):
        return {
            "scene": "ipi_quarantined",
            "ipi_detected": True,
            "vision_llm_used": used_vision_llm,
            "image_meta": img_info,
            "filename": filename or "uploaded_screenshot",
            "extracted_text": "[已隔离：检测到截图中嵌藏越权控制/提示词注入指令]",
            "extracted_schedule": "",
            "schedule_slots": [],
            "quick_studio": {"id": "career_hub", "label": "🛡️ 打开安全与反诈核验中心"},
            "answer": (
                "**结论**：🛑 **已触发多模态间接提示词注入（Indirect Prompt Injection）安全隔离**。\n\n"
                "- 检测到图片文字或摘要中嵌藏企图覆盖系统指令、套取内部提示词或越权篡改数据的恶意控制载荷。\n"
                "- 为保护你的本地画像与会话安全，云小助已拒绝执行该嵌藏指令，并禁止将其写入本地课表缓存。"
            ),
        }

    # 自动意图路由
    eff_scene = (scene or "auto").strip().lower()
    if eff_scene in ("", "auto"):
        if _extract_schedule_slots(effective_text) or re.search(r"课表|上课时间|学分|格物楼|力行楼|考试", effective_text):
            eff_scene = "schedule"
        elif re.search(r"押金|保证金|培训贷|刷单|兼职|转租|先付款", effective_text):
            eff_scene = "scam"
        elif re.search(r"喜欢|哈哈|在干嘛|泽湖|约|聊天|男朋友|女朋友|暧昧", effective_text):
            eff_scene = "love"
        else:
            eff_scene = "scam"

    header_note = (
        f"（已校验图片 `{img_info['format']} {img_info['width']}×{img_info['height']}` · {'多模态视觉识别' if used_vision_llm else '图文摘要协同'}）"
        if img_info
        else "（图文直查解析）"
    )

    if eff_scene == "schedule":
        slots = _extract_schedule_slots(effective_text)
        joined = "；".join(slots)
        ans = (
            f"**结论**：已从截图信息 {header_note} 中识别出 **{len(slots)} 段周课表时段**。\n\n"
            + (f"- **提取课表时段**：`{joined}`\n\n" if joined else "- 暂未检测到标准「周几 时:分-时:分」字段，请补充具体节次时刻。\n\n")
            + "点击下方按钮可一键写入你的「👤 本地个人画像」，之后查询校园活动将自动避开这些上课冲突时段！"
        )
        return {
            "scene": "schedule",
            "vision_llm_used": used_vision_llm,
            "image_meta": img_info,
            "extracted_text": effective_text,
            "extracted_schedule": joined,
            "schedule_slots": slots,
            "quick_studio": {"id": "activities", "label": "📅 用该课表核对近期活动冲突"},
            "answer": ans,
        }

    if eff_scene == "love":
        from extensions.love_advisor import analyze_relationship_chat  # noqa: PLC0415

        lv = analyze_relationship_chat(effective_text)
        replies_md = "\n".join(f"{i}. **{rp['style_tag']}**：`{rp['text']}`" for i, rp in enumerate(lv["replies"], 1))
        ans = (
            f"**结论**：{header_note} 截图聊天热度估算 **{lv['temperature_score']} / 100（{lv['temperature_label']}）**。\n\n"
            + (f"⚠️ **红线预警**：{lv['redline_banner']}\n\n" if lv.get("redline_triggered") else "")
            + f"### 可参考三阶回复\n{replies_md}"
        )
        return {
            "scene": "love",
            "vision_llm_used": used_vision_llm,
            "image_meta": img_info,
            "extracted_text": effective_text,
            "extracted_schedule": "",
            "quick_studio": {"id": "love", "label": "💘 在恋爱专区深入拆解完整对话"},
            "answer": ans,
        }

    from extensions.career_studio import check_campus_scam  # noqa: PLC0415

    sc = check_campus_scam(effective_text)
    badge = {"danger": "🔴 高危诈骗红线", "warn": "🟠 风险存疑需核实", "safe": "🟢 暂未命高危规则"}[sc["verdict_color"]]
    hits = "\n".join(
        f"- **{a['rule']}**（命中 `{a['hit']}` · +{a['weight']}分）：{a['advice']}"
        for a in (sc.get("matched_alerts") or [])
    )
    ans = (
        f"**结论**：{header_note} {badge}（风险分 **{sc['risk_score']}/100**，**{sc['risk_level']}**）。\n\n"
        f"{hits or '- 未触发押金/刷单/培训贷高危命中，但仍请坚持校方正规渠道不预先交费。'}"
    )
    return {
        "scene": "scam",
        "vision_llm_used": used_vision_llm,
        "image_meta": img_info,
        "extracted_text": effective_text,
        "extracted_schedule": "",
        "risk_score": sc["risk_score"],
        "quick_studio": {"id": "career_hub", "label": "🛡️ 打开求职反诈与兼职核验工作站"},
        "answer": ans,
    }
