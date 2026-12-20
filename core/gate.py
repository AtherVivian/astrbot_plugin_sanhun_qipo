"""统一 Policy Gate：所有外发消息与高危动作在这里做最终放行判断。"""

from __future__ import annotations

import time
from dataclasses import dataclass
from typing import TYPE_CHECKING

from .state import MODE_AWAKE

if TYPE_CHECKING:
    from .state import SoulState

SAFE_MC_ACTIONS = {"say", "goto", "follow", "stop", "sleep", "wake", "eat", "drink", "flee", "attack", "build", "look"}


@dataclass
class GateResult:
    ok: bool
    reason: str = ""
    text: str = ""


class PolicyGate:
    def __init__(self, config: dict, state: "SoulState"):
        self.config = config
        self.state = state

    def check_message(self, text: str, proactive: bool) -> GateResult:
        text = (text or "").strip()
        if not text:
            return GateResult(False, "空消息")
        if proactive:
            mode = self.state.mode()
            if mode != MODE_AWAKE:
                return GateResult(False, f"当前模式 {mode}，禁止主动说话")
            gap = self.config.get("proactive_min_interval_minutes", 90) * 60
            if time.time() - self.state.data.last_proactive < gap:
                return GateResult(False, "主动发言过于频繁")
        for w in self.config.get("gate_banned_words", []) or []:
            if w and w in text:
                return GateResult(False, f"包含屏蔽词：{w}")
        limit = int(self.config.get("gate_max_message_length", 800))
        if len(text) > limit:
            text = text[: limit - 1] + "…"
        return GateResult(True, text=text)

    def mark_proactive_sent(self) -> None:
        self.state.data.last_proactive = time.time()

    def check_action(self, action: dict) -> GateResult:
        t = action.get("type")
        if t not in SAFE_MC_ACTIONS:
            return GateResult(False, f"未知动作 {t}")
        if t == "attack":
            target = str(action.get("target", "nearest_hostile"))
            if target.startswith("player:") and not self.config.get("mc_allow_attack_players", False):
                return GateResult(False, "禁止攻击玩家")
        if t == "build":
            blocks = action.get("blocks") or []
            if not isinstance(blocks, list) or not blocks:
                return GateResult(False, "建造蓝图为空")
            limit = int(self.config.get("mc_max_build_blocks", 400))
            if len(blocks) > limit:
                return GateResult(False, f"建造方块数 {len(blocks)} 超过上限 {limit}")
        if t == "say":
            r = self.check_message(str(action.get("text", "")), proactive=False)
            if not r.ok:
                return r
            action["text"] = r.text
        return GateResult(True)
