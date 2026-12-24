"""“与你同行”页面：显示 MC 伙伴的当前状态、身体数值、最近发生的事、在线玩家和桥接设置。

前端通过 AstrBot Bridge 调用（endpoint 不带插件名）：
    GET  mc/status                    当前状态（每 3 秒轮询）
    GET  mc/settings                  桥接相关设置
    POST settings {key, value}        保存设置（与星图页共用）
    POST mc/action {type, player?}    让伙伴跟随某个玩家 / 停下
"""

from __future__ import annotations

import time
from collections import deque
from typing import TYPE_CHECKING

from astrbot.api.web import error_response, json_response, request

if TYPE_CHECKING:
    from ..main import SanhunQipo

# 页面设置里显示的项（定义仍在 webui.SOUL_SETTINGS，保存走同一个接口）
MC_SETTING_KEYS = [
    "mc_enabled",
    "mc_port",
    "mc_token",
    "mc_offline_seconds",
    "mc_allow_attack_players",
    "mc_max_build_blocks",
]
MC_LABELS = {
    "mc_enabled": "启用 MC 桥接",
    "mc_port": "桥接端口",
    "mc_token": "桥接密钥",
    "mc_offline_seconds": "多少秒没同步算离线",
    "mc_allow_attack_players": "允许攻击玩家",
    "mc_max_build_blocks": "单次建造最多方块数",
}
MOVE_TYPES = {"follow", "goto", "stop", "flee", "attack", "sleep", "wake", "eat", "drink", "build"}
DIMENSIONS = {
    "minecraft:overworld": "主世界",
    "minecraft:the_nether": "下界",
    "minecraft:the_end": "末地",
    "with_you:limbo": "小黑屋",
}
EVENT_TAGS = {
    "chat": "对话", "say": "说话", "damaged": "受伤", "low_health": "危险", "death": "死亡", "respawn": "复活",
    "hunger_alert": "饿了", "thirst_alert": "渴了", "sleepy_alert": "困了", "fatigue_alert": "累了",
    "sleep_start": "睡觉", "wake": "起床", "build_done": "建造", "build_failed": "建造", "build_start": "建造",
    "player_join": "上线", "player_leave": "下线", "trade": "交易", "item_given": "收礼", "activity_summary": "忙碌",
    "action": "指令",
}
URGENT = {"damaged", "low_health", "death"}


class McPanel:
    """插件里记下来的 MC 实时信息（只在内存里）。"""

    def __init__(self):
        self.companion: dict = {}
        self.world: dict = {}
        self.events: deque[dict] = deque(maxlen=40)
        self.doing: dict = {}

    def log(self, kind: str, text: str) -> None:
        if text:
            self.events.appendleft({"at": time.time(), "type": kind, "tag": EVENT_TAGS.get(kind, "事件"),
                                    "urgent": kind in URGENT, "text": text[:200]})

    def set_doing(self, action: dict, source: str = "") -> None:
        t = action.get("type")
        if t not in MOVE_TYPES:
            return
        target = action.get("player") or ""
        text = {
            "follow": f"跟随 {target}" if target else "跟随玩家",
            "goto": f"前往 ({action.get('x')}, {action.get('y')}, {action.get('z')})",
            "stop": "停下来待在原地",
            "flee": "逃跑",
            "attack": "战斗",
            "sleep": "去睡觉",
            "wake": "起床",
            "eat": "找东西吃",
            "drink": "找水喝",
            "build": f"建造「{action.get('name', '建筑')}」",
        }[t]
        self.doing = {"text": text, "source": source, "at": time.time()}


def event_text(t: str, data: dict) -> str:
    if t == "chat":
        return f"{data.get('player', '')}：“{data.get('message', '')}”"
    if t == "damaged":
        return f"被 {data.get('attacker', '什么东西')} 攻击，生命 -{round(float(data.get('amount', 0) or 0), 1):g}"
    if t == "low_health":
        return "生命值很低"
    if t == "death":
        return f"死了：{data.get('cause', '原因不明')}"
    if t == "respawn":
        return "复活了"
    if t in ("hunger_alert", "thirst_alert", "sleepy_alert", "fatigue_alert"):
        return f"{EVENT_TAGS[t]}（{round(float(data.get('value', 0) or 0))}）"
    if t == "sleep_start":
        return f"睡下了（{data.get('sleep_type', '')}）"
    if t == "wake":
        return f"醒来了（{data.get('reason', '')}）"
    if t == "build_done":
        return f"建好了「{data.get('name', '建筑')}」"
    if t == "build_failed":
        return f"建造「{data.get('name', '')}」失败：{data.get('reason', '')}"
    if t == "player_join":
        return f"{data.get('player', '')} 进入了世界"
    if t == "player_leave":
        return f"{data.get('player', '')} 离开了世界"
    if t == "trade":
        return f"和 {data.get('player', '')} 交易：给出 {data.get('gave', '')}，得到 {data.get('got', '')}"
    if t == "item_given":
        return f"{data.get('player', '')} 送给我 {data.get('item', '')}"
    if t == "activity_summary":
        parts = [f"{k}×{v}" for k, v in (data.get("counts") or {}).items()]
        return "忙了一阵：" + ("，".join(parts) or "四处走动")
    return ""


def clock(time_of_day) -> str:
    """MC 时间（0 = 早上 6 点）换成钟点。"""
    try:
        t = int(time_of_day) % 24000
    except (TypeError, ValueError):
        return ""
    minutes = (t * 1440 // 24000 + 360) % 1440
    h, m = divmod(minutes, 60)
    part = "白天" if 6 <= h < 18 else "夜晚"
    return f"{part} {h:02d}:{m:02d}"


class WithYouApi:
    def __init__(self, plugin: "SanhunQipo", plugin_name: str):
        self.p = plugin
        self.name = plugin_name

    def register(self) -> None:
        reg = self.p.context.register_web_api
        n = self.name
        reg(f"/{n}/mc/status", self.status, ["GET"], "与你同行：当前状态")
        reg(f"/{n}/mc/settings", self.settings, ["GET"], "与你同行：桥接设置")
        reg(f"/{n}/mc/action", self.action, ["POST"], "与你同行：让伙伴跟随/停下")

    async def status(self):
        p = self.p
        panel = p.mc_panel
        now = time.time()
        last = p.state.data.physiology.mc_last_sync
        comp = panel.companion or {}
        online = p.state.mc_online()
        dim = str(comp.get("dimension", "") or "")
        sleeping = bool(comp.get("sleeping"))
        if not comp.get("online", bool(comp)):
            doing = {"text": "已经死了，等待复活" if comp.get("dead") else "还没有被召唤", "source": "", "at": now}
        elif sleeping:
            doing = {"text": "在睡觉", "source": "", "at": now}
        elif comp.get("building"):
            doing = {"text": "在建造", "source": "", "at": now}
        else:
            doing = panel.doing or {"text": "自由活动", "source": "", "at": now}
        return json_response({
            "now": now,
            "enabled": bool(p.config.get("mc_enabled", True)),
            "bridge_running": p.bridge is not None,
            "port": int(p.config.get("mc_port", 6190)),
            "online": online,
            "last_sync": last,
            "ago": now - last if last else None,
            "name": comp.get("name") or p.state.data.identity.name or "伙伴",
            "companion": {
                "present": bool(comp.get("online", False)),
                "x": comp.get("x"), "y": comp.get("y"), "z": comp.get("z"),
                "dimension": DIMENSIONS.get(dim, dim),
                "health": comp.get("health"), "max_health": comp.get("max_health"),
                "hunger": comp.get("hunger"), "thirst": comp.get("thirst"),
                "fatigue": comp.get("fatigue"), "sleepiness": comp.get("sleepiness"),
                "sleeping": sleeping, "sleep_type": comp.get("sleep_type", ""),
            },
            "doing": doing,
            "clock": clock((panel.world or {}).get("time_of_day")),
            "players": list((panel.world or {}).get("players") or []),
            "inventory": p._mc_inventory or {},
            "events": list(panel.events)[:20],
            "mode": p.state.mode(),
        })

    async def settings(self):
        from .webui import SOUL_SETTINGS

        spec = {s[0]: s for specs in SOUL_SETTINGS.values() for s in specs}
        cfg = self.p.config
        items = []
        for key in MC_SETTING_KEYS:
            _, label, t, hint, unit, extra = spec[key]
            items.append({
                "key": key, "label": MC_LABELS.get(key, label), "type": t, "unit": unit,
                "hint": hint,
                "value": "" if t == "secret" else cfg.get(key),
                "has_value": bool(cfg.get(key)) if t == "secret" else None,
            })
        return json_response({"items": items})

    async def action(self):
        body = await request.json(default={})
        t = body.get("type")
        if t == "follow":
            player = str(body.get("player", "")).strip()
            if not player:
                return error_response("要跟随哪个玩家？", status_code=400)
            act = {"type": "follow", "player": player}
        elif t == "stop":
            act = {"type": "stop"}
        else:
            return error_response("不支持的动作", status_code=400)
        if not self.p.state.mc_online():
            return error_response("MC 现在不在线", status_code=409)
        ok = await self.p._push_action(act, source="页面")
        if not ok:
            return error_response("动作被拦下了（Policy Gate）", status_code=403)
        self.p.mc_panel.log("action", f"从页面让它{self.p.mc_panel.doing.get('text', '')}")
        return json_response({"ok": True})
