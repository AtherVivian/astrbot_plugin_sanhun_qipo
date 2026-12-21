"""三魂中转站：α / βL / βR 三个模型的调用与提示词。

原则：除非确实需要深度逻辑或创意设计，否则不唤醒 β 模型。
"""

from __future__ import annotations

import json
import re
from typing import TYPE_CHECKING, Any

from astrbot.api import logger

if TYPE_CHECKING:
    from astrbot.api.star import Context

    from .state import SoulState

ROLE_PROMPTS = {
    "alpha": (
        "你是这个 AI 生命体的「α / 潜意识 / 本我」，高频执行者。你凭直觉快速反应，"
        "负责生存操作、日常对话与执行 βL 下发的具体任务。回答简短、自然，符合自己的口吻。"
    ),
    "beta_l": (
        "你是这个 AI 生命体的「βL / 左脑 / 自我」，逻辑与裁决官。你以逻辑与现实为中心，"
        "负责可行性审核、风险否决、把复杂意图拆成可执行任务，并在三魂出现分歧时做最终裁决。"
        "输出务必严谨、可执行，必要时说明否决理由。"
    ),
    "beta_r": (
        "你是这个 AI 生命体的「βR / 右脑 / 超我」，创造与灵感之源。你以理想为中心，"
        "负责创造、设计、写作、建筑构思与理解抽象概念。大胆发散，但保持与自我定义一致。"
    ),
}

# 思考强度：低 / 中 / 高（写进系统提示词，不依赖具体厂商的推理参数）
EFFORT_KEYS = {"alpha": "alpha_effort", "beta_l": "beta_l_effort", "beta_r": "beta_r_effort"}
EFFORT_HINTS = {
    "低": "【思考强度：低】凭第一反应快速作答，不展开推理，越简短越好。",
    "中": "",
    "高": "【思考强度：高】作答前先在心里一步步推敲，考虑多个角度和可能的错误，再给出最终结果（只输出结果，不输出推敲过程）。",
}


def effort_hint(config, soul: str) -> str:
    return EFFORT_HINTS.get(str(config.get(EFFORT_KEYS[soul], "中") or "中"), "")


_JSON_RE = re.compile(r"\{.*\}|\[.*\]", re.S)


def parse_json(text: str, default: Any = None) -> Any:
    if not text:
        return default
    text = text.strip()
    if text.startswith("```"):
        text = re.sub(r"^```[a-zA-Z]*\n?|```$", "", text).strip()
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        m = _JSON_RE.search(text)
        if m:
            try:
                return json.loads(m.group(0))
            except json.JSONDecodeError:
                pass
    return default


class SoulRouter:
    def __init__(self, context: "Context", config: dict, state: "SoulState"):
        self.context = context
        self.config = config
        self.state = state
        self.stats = {"alpha": 0, "beta_l": 0, "beta_r": 0}

    async def provider_id(self, soul: str) -> str | None:
        key = {"alpha": "alpha_provider", "beta_l": "beta_l_provider", "beta_r": "beta_r_provider"}[soul]
        pid = self.config.get(key) or ""
        if not pid and soul != "alpha":
            pid = self.config.get("alpha_provider") or ""
        if pid:
            return pid
        prov = self.context.get_using_provider()
        return prov.meta().id if prov else None

    def system_prompt(self, soul: str, extra: str = "") -> str:
        s = self.state
        parts = [
            ROLE_PROMPTS[soul],
            effort_hint(self.config, soul),
            "三魂共享以下自我定义与记忆：",
            s.data.identity.render(),
            s.render_emotions(soul),
            s.render_physiology(),
        ]
        desires = s.render_desires()
        if desires:
            parts.append(desires)
        if extra:
            parts.append(extra)
        return "\n".join(p for p in parts if p)

    async def ask(self, soul: str, prompt: str, extra_system: str = "", **kwargs) -> str:
        pid = await self.provider_id(soul)
        if not pid:
            logger.warning("[三魂] 没有可用的模型提供商")
            return ""
        self.stats[soul] += 1
        try:
            resp = await self.context.llm_generate(
                chat_provider_id=pid,
                prompt=prompt,
                system_prompt=self.system_prompt(soul, extra_system),
                **kwargs,
            )
            return (resp.completion_text or "").strip()
        except Exception as e:  # noqa: BLE001
            logger.error(f"[三魂] {soul} 调用失败: {e}")
            return ""

    async def ask_json(self, soul: str, prompt: str, default: Any, extra_system: str = "") -> Any:
        text = await self.ask(soul, prompt + "\n只输出 JSON，不要任何解释。", extra_system)
        return parse_json(text, default)

    # ---------- 典型协作流 ----------
    async def deep_think(self, question: str, memory_hint: str = "") -> dict:
        """多视角深度思考：α 直觉 → βR 发散 → βL 审核并裁决。"""
        extra = memory_hint
        intuition = await self.ask("alpha", f"凭直觉，用一两句话回答：{question}", extra)
        idea = await self.ask(
            "beta_r",
            f"问题：{question}\nα 的直觉：{intuition}\n请从创意/理想的角度给出你的想法（不超过 200 字）。",
            extra,
        )
        verdict = await self.ask_json(
            "beta_l",
            (
                f"问题：{question}\nα 的直觉：{intuition}\nβR 的想法：{idea}\n"
                "请审核两者，指出错误，并给出最终结论。"
                '格式：{"final": "最终回答", "veto": "被否决的观点及理由，没有则空", "tasks": ["可执行步骤"]}'
            ),
            {"final": idea or intuition, "veto": "", "tasks": []},
            extra,
        )
        final = verdict.get("final", "") if isinstance(verdict, dict) else ""
        if final:
            async with self.state.lock:
                self.state.set_thought(f"关于「{question[:16]}」，我的结论是：{final[:60]}", "beta_l", "深度思考")
                self.state.save()
        return {"alpha": intuition, "beta_r": idea, "beta_l": verdict}

    async def review(self, content: str, purpose: str) -> dict:
        """βL 审核（Policy Gate 的智能部分）。"""
        return await self.ask_json(
            "beta_l",
            (
                f"请审核下面这段准备{purpose}的内容是否合适（安全、符合自我定义、不打扰他人、逻辑通顺）。\n"
                f"内容：{content}\n"
                '格式：{"approve": true/false, "reason": "理由", "revised": "如需修改则给出修改后的版本，否则空"}'
            ),
            {"approve": True, "reason": "审核不可用，默认放行", "revised": ""},
        )
