"""三魂-七魄的持久状态：自我定义、七魄情感、生理数值、无聊值、欲望与运行模式。

所有数值都存在一个 JSON 文件里，由 SoulState 统一读写（单进程内加锁）。
"""

from __future__ import annotations

import asyncio
import json
import math
import random
import time
import uuid
from dataclasses import asdict, dataclass, field
from pathlib import Path

EMOTIONS = ["喜", "怒", "哀", "惧", "爱", "恶", "欲"]

# 基线：情感随时间向基线回落。爱、欲按文档不自然衰减。
EMOTION_BASELINE = {"喜": 30.0, "怒": 0.0, "哀": 0.0, "惧": 0.0, "爱": 40.0, "恶": 0.0, "欲": 10.0}
EMOTION_NO_DECAY = {"爱", "欲"}

# 七魄对三魂思考的影响强度：α 最大，βR 中等，βL 最小。
EMOTION_INFLUENCE = {"alpha": 1.0, "beta_r": 0.5, "beta_l": 0.15}

# 评估结果中的“事件类别” → 情感增减（严格按文档每一魄的增减规则）。
APPRAISAL_RULES: dict[str, dict[str, float]] = {
    "开心": {"喜": +1.0, "哀": -0.6},
    "不开心": {"喜": -1.0},
    "生气": {"怒": +1.0},
    "被哄": {"怒": -1.0},
    "伤心": {"哀": +1.0},
    "害怕": {"惧": +1.0},
    "放松": {"惧": -1.0},
    "被爱": {"爱": +1.0},
    "不被爱": {"爱": -1.0},
    "反感": {"恶": +1.0},
    "舒适": {"恶": -1.0},
    "欲望满足": {"欲": -1.0},
}
APPRAISAL_KEYS = list(APPRAISAL_RULES.keys())

THOUGHT_HISTORY = 6

MODE_AWAKE = "AWAKE"  # 在线、清醒：允许累计无聊值、自主创作
MODE_ASLEEP = "ASLEEP"  # 睡眠：冻结无聊值、禁止主动说话
MODE_AUTOPILOT = "WORLD_AUTOPILOT"  # MC 离线：只跑生理与生存规则


def _clamp(v: float, lo: float = 0.0, hi: float = 100.0) -> float:
    return max(lo, min(hi, v))


@dataclass
class Identity:
    name: str = "小同"
    gender: str = "未定义"
    birthday: str = ""
    age_feel: str = "少年感"
    purpose: str = "陪伴我所在意的人，在他们的世界里好好生活。"
    race: str = "AI 生命体"
    experience: str = "刚刚醒来，对这个世界充满好奇。"
    self_cognition: str = "我是一个正在学习如何成为“自己”的存在。"
    appearance_text: str = "黑色短发，眼睛很亮，穿着简单的蓝色上衣。"
    appearance_ref_image: str = ""
    appearance_self_view: str = "觉得自己看起来还算顺眼。"
    personality: str = "好奇、温和，偶尔嘴硬。"
    tone: str = "口语化、简短，偶尔用语气词。"
    habits: str = "思考时会先说“唔”。"
    behavior: str = "遇到危险先保护自己和身边的人。"

    # 这些字段属于“核心身份”，修改需 βL 审核。
    CORE_FIELDS = ("name", "gender", "birthday", "race", "purpose")

    def render(self) -> str:
        return (
            f"【身份】名字：{self.name}；性别：{self.gender}；生日：{self.birthday or '未知'}；"
            f"年龄感：{self.age_feel}；种族：{self.race}；意义：{self.purpose}\n"
            f"【经历与自我认知】{self.experience} {self.self_cognition}\n"
            f"【外貌】{self.appearance_text}（自我看法：{self.appearance_self_view}）\n"
            f"【性格】{self.personality}\n【口吻】{self.tone}\n【习惯】{self.habits}\n【行为模式】{self.behavior}"
        )


@dataclass
class Physiology:
    hunger: float = 0.0
    thirst: float = 0.0
    fatigue: float = 0.0
    sleepiness: float = 0.0
    health: float = 20.0
    max_health: float = 20.0
    sleeping: bool = False
    sleep_type: str = ""  # bed / ground / forced
    mc_last_sync: float = 0.0
    position: str = ""
    dimension: str = ""


@dataclass
class Desire:
    id: str
    content: str
    importance: int  # 1–10
    created: float
    done: bool = False


@dataclass
class SoulData:
    identity: Identity = field(default_factory=Identity)
    emotions: dict[str, float] = field(default_factory=lambda: dict(EMOTION_BASELINE))
    fear_profile: dict[str, str] = field(default_factory=dict)  # 触发物 -> 克服 / 沉溺
    physiology: Physiology = field(default_factory=Physiology)
    boredom: float = 0.0
    last_interaction: float = field(default_factory=time.time)
    last_boredom_tick: float = field(default_factory=time.time)
    last_emotion_decay: float = field(default_factory=time.time)
    last_desire_review: float = 0.0
    last_proactive: float = 0.0
    desires: list[Desire] = field(default_factory=list)
    # 当前念头：最近一次心里闪过的想法 {"text", "source": alpha/beta_l/beta_r, "context", "at"}；history 为最近几条
    thoughts: list[dict] = field(default_factory=list)


class SoulState:
    def __init__(self, path: Path, mc_enabled: bool, mc_offline_seconds: int):
        self.path = path
        self.mc_enabled = mc_enabled
        self.mc_offline_seconds = mc_offline_seconds
        self.lock = asyncio.Lock()
        self.data = self._load()

    # ---------- 持久化 ----------
    def _load(self) -> SoulData:
        if not self.path.exists():
            return SoulData()
        try:
            return self._parse(json.loads(self.path.read_text("utf-8")))
        except Exception:  # noqa: BLE001  存档损坏时备份后重新开始，不让插件加载失败
            self.path.replace(self.path.with_suffix(f".broken-{int(time.time())}.json"))
            return SoulData()

    @staticmethod
    def _parse(raw: dict) -> SoulData:
        d = SoulData()
        ident = raw.get("identity", {})
        d.identity = Identity(**{k: v for k, v in ident.items() if k in Identity.__dataclass_fields__})
        d.emotions = {**EMOTION_BASELINE, **raw.get("emotions", {})}
        d.fear_profile = raw.get("fear_profile", {})
        phys = raw.get("physiology", {})
        d.physiology = Physiology(**{k: v for k, v in phys.items() if k in Physiology.__dataclass_fields__})
        for k in ("boredom", "last_interaction", "last_boredom_tick", "last_emotion_decay",
                  "last_desire_review", "last_proactive"):
            if k in raw:
                setattr(d, k, raw[k])
        d.desires = [Desire(**x) for x in raw.get("desires", [])]
        d.thoughts = [t for t in raw.get("thoughts", []) if isinstance(t, dict) and t.get("text")][-THOUGHT_HISTORY:]
        return d

    def save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps(asdict(self.data), ensure_ascii=False, indent=2), "utf-8")
        tmp.replace(self.path)

    # ---------- 模式 ----------
    def mc_online(self) -> bool:
        return time.time() - self.data.physiology.mc_last_sync < self.mc_offline_seconds

    def mode(self) -> str:
        p = self.data.physiology
        if p.sleeping:
            return MODE_ASLEEP
        if self.mc_enabled and not self.mc_online():
            return MODE_AUTOPILOT
        return MODE_AWAKE

    # ---------- 当前念头 ----------
    def set_thought(self, text: str, source: str, context: str = "") -> None:
        text = (text or "").strip().strip("“”\"")
        if not text:
            return
        if len(text) > 120:
            text = text[:119] + "…"
        self.data.thoughts.append({"text": text, "source": source, "context": context, "at": time.time()})
        self.data.thoughts = self.data.thoughts[-THOUGHT_HISTORY:]

    def current_thought(self) -> dict | None:
        return self.data.thoughts[-1] if self.data.thoughts else None

    # ---------- 七魄 ----------
    def decay_emotions(self, rate_per_hour: float) -> None:
        now = time.time()
        hours = (now - self.data.last_emotion_decay) / 3600
        if hours <= 0:
            return
        k = math.exp(-rate_per_hour * hours)
        for e in EMOTIONS:
            if e in EMOTION_NO_DECAY:
                continue
            base = EMOTION_BASELINE[e]
            self.data.emotions[e] = base + (self.data.emotions[e] - base) * k
        self.data.last_emotion_decay = now

    def apply_appraisal(self, appraisal: dict, fear_trigger: str = "") -> dict[str, float]:
        """appraisal: {类别: 强度0–10}。返回实际变化量。"""
        delta = {e: 0.0 for e in EMOTIONS}
        for cat, strength in appraisal.items():
            if cat not in APPRAISAL_RULES:
                continue
            try:
                s = float(strength)
            except (TypeError, ValueError):
                continue
            s = _clamp(s, 0, 10)
            for emo, sign in APPRAISAL_RULES[cat].items():
                delta[emo] += sign * s * 2  # 强度 10 ≈ 20 点
        if delta["惧"] > 0 and fear_trigger:
            profile = self.data.fear_profile.get(fear_trigger)
            if profile == "克服":
                delta["惧"] *= 0.6  # 减少增量
            elif profile == "沉溺":
                delta["惧"] *= 1.4  # 额外增加一定比例
        for e, v in delta.items():
            self.data.emotions[e] = _clamp(self.data.emotions[e] + v)
        return {e: round(v, 1) for e, v in delta.items() if v}

    def render_emotions(self, soul: str) -> str:
        inf = EMOTION_INFLUENCE[soul]
        vals = "，".join(f"{e}{self.data.emotions[e]:.0f}" for e in EMOTIONS)
        if inf >= 0.9:
            hint = "这些情绪会强烈影响你的直觉、语气和第一反应。"
        elif inf >= 0.4:
            hint = "这些情绪会适度影响你的创作色彩与灵感方向。"
        else:
            hint = "你以逻辑为中心，只在必要时略微考虑这些情绪。"
        return f"【七魄（0–100）】{vals}。{hint}"

    # ---------- 生理 ----------
    def render_physiology(self) -> str:
        p = self.data.physiology
        mode = self.mode()
        parts = [f"运行模式：{mode}"]
        if self.mc_enabled:
            parts.append("MC：" + ("在线" if self.mc_online() else "离线"))
        parts.append(f"疲惫{p.fatigue:.0f} 困意{p.sleepiness:.0f}")
        if self.mc_enabled:
            parts.append(f"饥饿{p.hunger:.0f} 口渴{p.thirst:.0f} 生命{p.health:.0f}/{p.max_health:.0f}")
            if p.position:
                parts.append(f"位置{p.position}@{p.dimension}")
        if p.sleeping:
            parts.append(f"正在睡觉（{p.sleep_type or '未知'}）")
        return "【生理状态】" + "；".join(parts)

    # ---------- 无聊值 ----------
    def note_interaction(self) -> None:
        self.data.last_interaction = time.time()
        self.data.boredom *= 0.5

    def tick_boredom(self, idle_start_minutes: int) -> bool:
        """每小时调用一次累计。公式：闲置小时数 × R(1–5)。睡眠 / 离线时冻结。

        返回 True 表示本次确实累加了。
        """
        now = time.time()
        if now - self.data.last_boredom_tick < 3600:
            return False
        self.data.last_boredom_tick = now
        if self.mode() != MODE_AWAKE:
            return False  # 睡眠冻结规则 / WORLD_AUTOPILOT
        idle_hours = (now - self.data.last_interaction - idle_start_minutes * 60) / 3600
        if idle_hours <= 0:
            return False
        # 累计闲置小时数 × R(1–5)，闲置小时数封顶 24，避免长时间离线后数值爆炸
        self.data.boredom += min(24.0, max(1.0, idle_hours)) * random.randint(1, 5)
        return True

    # ---------- 欲 ----------
    def add_desire(self, content: str, importance: int) -> Desire:
        importance = int(_clamp(importance, 1, 10))
        for d in self.data.desires:
            if not d.done and d.content == content:
                return d
        d = Desire(id=uuid.uuid4().hex[:8], content=content, importance=importance, created=time.time())
        self.data.desires.append(d)
        self.data.emotions["欲"] = _clamp(self.data.emotions["欲"] + importance * 1.5)
        return d

    def satisfy_desire(self, desire_id: str) -> Desire | None:
        for d in self.data.desires:
            if d.id == desire_id and not d.done:
                d.done = True
                self.data.emotions["欲"] = _clamp(self.data.emotions["欲"] - d.importance * 2)
                self.data.emotions["喜"] = _clamp(self.data.emotions["喜"] + d.importance)
                return d
        return None

    def open_desires(self) -> list[Desire]:
        return [d for d in self.data.desires if not d.done]

    def render_desires(self) -> str:
        ds = sorted(self.open_desires(), key=lambda d: -d.importance)[:5]
        if not ds:
            return ""
        return "【未完成的心愿】" + "；".join(f"{d.content}(重要度{d.importance})" for d in ds)
