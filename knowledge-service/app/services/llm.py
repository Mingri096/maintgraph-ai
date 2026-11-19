"""可选的大模型辅助：仅用于生成解释性文字，不允许模型制造证据或数值。"""
from __future__ import annotations

import json
import urllib.request

from .. import config

SYSTEM = (
    "你是工业设备维修知识助手。你只能依据用户提供的【证据】做归纳，"
    "不得编造证据编号、页码、备件型号或测量数值。若证据不足，必须明确说证据不足。"
    "输出严格 JSON：{\"reasoning_summary\": string, \"limitations\": string[], \"next_checks\": string[]}。"
)


def enabled() -> bool:
    return bool(config.DEEPSEEK_API_KEY)


def summarize(question: str, evidence: list[dict], candidates: list[dict]) -> dict | None:
    if not enabled():
        return None
    payload = {
        "model": config.DEEPSEEK_MODEL,
        "messages": [
            {"role": "system", "content": SYSTEM},
            {
                "role": "user",
                "content": json.dumps({
                    "question": question,
                    "evidence": evidence[:8],
                    "candidates": candidates[:3],
                }, ensure_ascii=False),
            },
        ],
        "temperature": 0.2,
        "response_format": {"type": "json_object"},
    }
    req = urllib.request.Request(
        f"{config.DEEPSEEK_BASE_URL}/chat/completions",
        data=json.dumps(payload).encode("utf-8"),
        headers={
            "Content-Type": "application/json",
            "Authorization": f"Bearer {config.DEEPSEEK_API_KEY}",
        },
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=40) as resp:
            body = json.loads(resp.read().decode("utf-8"))
        content = body["choices"][0]["message"]["content"]
        data = json.loads(content)
        return {
            "reasoning_summary": str(data.get("reasoning_summary", "")).strip(),
            "limitations": [str(x) for x in data.get("limitations", [])][:5],
            "next_checks": [str(x) for x in data.get("next_checks", [])][:5],
        }
    except Exception:
        return None
