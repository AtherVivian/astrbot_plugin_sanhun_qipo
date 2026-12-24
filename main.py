"""《三魂-七魄》AstrBot 插件入口。"""

from __future__ import annotations

import asyncio
import json
import time
import traceback
from pathlib import Path

from astrbot.api import AstrBotConfig, logger
from astrbot.api.agents import TextPart
from astrbot.api.event import AstrMessageEvent, MessageChain, filter
from astrbot.api.provider import LLMResponse, ProviderRequest
from astrbot.api.star import Context, Star
from astrbot.api.util import get_astrbot_plugin_data_path
from astrbot.core.star.filter.command import GreedyStr

from .core.blueprint import expand
from .core.gate import PolicyGate
from .core.mc_bridge import McBridge
from .core.scheduler import P0, P1, P2, P3, PriorityScheduler
from .core.souls import SoulRouter, effort_hint, parse_json
from .core.webui import StarMapApi
from .core.withyou_page import McPanel, WithYouApi, event_text
from .core.state import APPRAISAL_KEYS, EMOTIONS, MODE_AWAKE, Identity, SoulState

PLUGIN_NAME = "astrbot_plugin_sanhun_qipo"

# 复盘强度 → (自省间隔小时, 翻看的记忆条数)；“关”不自动自省
REVIEW_LEVELS = {"关": (None, 0), "低": (48, 4), "中": (24, 8), "高": (12, 15)}

# “让 AI 自己决定”时各字段的含义
AUTO_FIELD_DESC = {
    "name": "名字", "gender": "性别", "birthday": "生日（如 3月14日）", "age_feel": "年龄感", "race": "种族",
    "purpose": "存在的意义", "experience": "经历", "self_cognition": "自我认知", "personality": "性格",
    "appearance_text": "外貌的文字描述", "appearance_self_view": "对自己外貌的看法",
    "tone": "说话的口吻", "habits": "习惯", "behavior": "行为方式",
}
MEMORY_PLUGIN = "astrbot_plugin_jiyi_mingke"

# rule 模式下的关键词评估
RULE_KEYWORDS = {
    "开心": ["哈哈", "开心", "太好了", "谢谢", "喜欢", "好棒", "厉害"],
    "不开心": ["烦", "无聊", "失望", "算了"],
    "生气": ["滚", "闭嘴", "傻", "笨蛋", "讨厌你"],
    "被哄": ["对不起", "抱歉", "别生气", "乖"],
    "伤心": ["难过", "伤心", "哭", "再见了", "去世"],
    "害怕": ["怕", "恐怖", "危险", "苦力怕", "僵尸"],
    "放松": ["没事了", "安全", "放心", "休息"],
    "被爱": ["爱你", "想你", "抱抱", "陪你"],
    "不被爱": ["不要你", "不理你", "走开"],
    "反感": ["恶心", "呕", "脏"],
    "舒适": ["舒服", "温暖", "惬意"],
}


class _DefaultConfig(dict):
    """未收到 AstrBotConfig 时的兜底：读取 _conf_schema.json 的默认值。"""

    def __init__(self, name: str):
        super().__init__()
        try:
            schema = json.loads((Path(__file__).parent / "_conf_schema.json").read_text("utf-8"))
            for k, v in schema.items():
                self[k] = v.get("default")
        except Exception:  # noqa: BLE001
            pass

    def save_config(self) -> None:
        pass


class SanhunQipo(Star):
    def __init__(self, context: Context, config: AstrBotConfig | None = None):
        super().__init__(context)
        # 旧版 AstrBot 只认 _conf_schema.json；没有配置传入时使用默认值
        self.config = config if config is not None else _DefaultConfig(PLUGIN_NAME)
        try:
            self._setup(context, self.config)
        except Exception as e:
            # AstrBot 遇到 TypeError 会改用“不带 config”重新构造插件，从而把真正的错误
            # 掩盖成 “missing 1 required positional argument: 'config'”。这里把原始错误完整打出来。
            logger.error("[三魂-七魄] 初始化失败：\n" + traceback.format_exc())
            raise RuntimeError(f"[三魂-七魄] 初始化失败：{type(e).__name__}: {e}") from e

    def _setup(self, context: Context, config) -> None:
        data_dir = Path(get_astrbot_plugin_data_path()) / PLUGIN_NAME
        self.state = SoulState(
            data_dir / "soul_state.json",
            mc_enabled=bool(config.get("mc_enabled", True)),
            mc_offline_seconds=int(config.get("mc_offline_seconds", 60)),
        )
        self.router = SoulRouter(context, config, self.state)
        self.gate = PolicyGate(config, self.state)
        self.scheduler = PriorityScheduler()
        self.bridge: McBridge | None = None
        self._loop_task: asyncio.Task | None = None
        self._seen_event_ids: list[str] = []
        self._last_p0_speech = 0.0
        self._last_p0_event = 0.0
        self._last_mode = self.state.mode()
        self._last_reflection = 0.0
        self._mc_inventory: dict = {}
        self.starmap = StarMapApi(self, PLUGIN_NAME, data_dir / "images")
        # “与你同行”页面：MC 伙伴的实时状态（只存内存）
        self.mc_panel = McPanel()
        self.withyou = WithYouApi(self, PLUGIN_NAME)
        if hasattr(context, "register_web_api"):
            self.starmap.register()
            self.withyou.register()

    # ================= 生命周期 =================
    async def initialize(self) -> None:
        self.scheduler.start()
        if self.config.get("mc_enabled", True):
            self.bridge = McBridge(
                self.config.get("mc_host", "0.0.0.0"),
                int(self.config.get("mc_port", 6190)),
                str(self.config.get("mc_token", "")),
                self._on_mc_sync,
            )
            try:
                await self.bridge.start()
            except OSError as e:
                logger.error(f"[三魂] 桥接端口启动失败：{e}")
                self.bridge = None
        self._loop_task = asyncio.create_task(self._background_loop())

    async def _restart_bridge(self) -> None:
        """页面上改了桥接开关/端口/密钥后，重启桥接服务，不用重载插件。"""
        if self.bridge:
            await self.bridge.stop()
            self.bridge = None
        if not self.config.get("mc_enabled", True):
            logger.info("[三魂] 《与你同行》桥接已关闭")
            return
        bridge = McBridge(
            self.config.get("mc_host", "0.0.0.0"),
            int(self.config.get("mc_port", 6190)),
            str(self.config.get("mc_token", "")),
            self._on_mc_sync,
        )
        try:
            await bridge.start()
            self.bridge = bridge
        except OSError as e:
            logger.error(f"[三魂] 桥接端口启动失败：{e}")

    async def terminate(self) -> None:
        if self._loop_task:
            self._loop_task.cancel()
        await self.scheduler.stop()
        if self.bridge:
            await self.bridge.stop()
        self.state.save()

    # ================= 对外 API（供《记忆铭刻》调用） =================
    async def adjudicate_memories(self, items: list[dict]) -> list[dict]:
        """βL 统一裁定记忆权重（1–10）、压缩摘要与核心记忆晋升。

        items: [{event_id, detail, process, factors, weight, mention_count, stage, core_candidate}]
        返回: [{event_id, weight, process, factors, core}]
        """
        if not items:
            return []
        prompt = (
            "你正在整理自己的记忆。请为每条记忆裁定：\n"
            "- weight：重要度 1–10（越高越重要，9 以上视为核心记忆候选）；\n"
            "- process：大致过程（一句话）；\n"
            "- factors：重要因素（关键词或短语，逗号分隔）；\n"
            "- core：是否晋升为核心记忆（成为自我定义的一部分），只有真正塑造“我是谁”的记忆才为 true；\n"
            "- title：2–6 字的记忆标题（如“观鸟”）；\n"
            "- thought：第一人称的一句想法（如“最喜欢的是那只红色的鸟”）。\n"
            "被多次提及（mention_count 高）的记忆通常更重要。\n"
            f"记忆列表：{json.dumps(items, ensure_ascii=False)}\n"
            '格式：[{"event_id": "...", "weight": 5, "process": "...", "factors": "...", "core": false}]'
        )
        result = await self.router.ask_json("beta_l", prompt, [])
        return result if isinstance(result, list) else []

    def on_setting_changed(self, key: str) -> None:
        """星图页面实时保存设置后调用。"""
        if key == "mc_offline_seconds":
            self.state.mc_offline_seconds = int(self.config.get(key, 60))
        if key == "mc_enabled":
            self.state.mc_enabled = bool(self.config.get(key, True))
        if key in ("mc_enabled", "mc_port", "mc_token"):
            asyncio.create_task(self._restart_bridge())

    async def auto_define(self, fields: list[str], ref_image: Path | None = None) -> list[str] | None:
        """让 AI 自己决定自我设定：βR 构思，要求与经历、记忆自洽。返回实际修改的字段。"""
        ident = self.state.data.identity
        current = {f: getattr(ident, f) for f in fields}
        others = {f: getattr(ident, f) for f in AUTO_FIELD_DESC if f not in fields}
        memory = await self._mem_recall("我 自己 经历 感受 喜欢 讨厌 样子", limit=8)
        want = "、".join(f"{f}（{AUTO_FIELD_DESC[f]}）" for f in fields)
        prompt = (
            "主人把下面这些关于你自己的设定交给你自己决定。请认真想一想“我是谁”，"
            "结合你的经历、记忆和其余已经确定的设定，写出真正属于你的版本，保持自洽、具体、有个性。\n"
            f"需要你决定的字段：{want}\n"
            f"这些字段现在的内容（可以保留、修改或重写）：{json.dumps(current, ensure_ascii=False)}\n"
            f"其余已经确定的设定（不要改，但要与之自洽）：{json.dumps(others, ensure_ascii=False)}\n"
            + ("附图是你的外貌参考图，外貌描述要与它一致。\n" if ref_image and "appearance_text" in fields else "")
            + '只输出 JSON，键是上面的字段名，值是字符串。格式：{"字段名": "内容"}'
        )
        pid = await self.router.provider_id("beta_r")
        if not pid:
            return None
        system = self.router.system_prompt("beta_r", memory)
        text = ""
        images = [str(ref_image)] if ref_image and "appearance_text" in fields else None
        for imgs in ([images, None] if images else [None]):
            try:
                kw = {"image_urls": imgs} if imgs else {}
                resp = await self.context.llm_generate(chat_provider_id=pid, prompt=prompt, system_prompt=system, **kw)
                text = (resp.completion_text or "").strip()
                self.router.stats["beta_r"] += 1
                break
            except Exception as e:  # noqa: BLE001  模型不支持图片时去掉图片重试
                logger.warning(f"[三魂-七魄] 让 AI 自己决定失败{'（带参考图）' if imgs else ''}：{e}")
        data = parse_json(text, None)
        if not isinstance(data, dict):
            return None
        changed = []
        async with self.state.lock:
            for f in fields:
                v = data.get(f)
                if isinstance(v, (str, int, float)) and str(v).strip():
                    v = str(v).strip()[:2000]
                    if v != getattr(ident, f):
                        setattr(ident, f, v)
                        changed.append(f)
            self.state.save()
        if changed:
            names = "、".join(AUTO_FIELD_DESC[f] for f in changed)
            await self._mem_draft(f"主人让我自己决定关于我的设定，我重新想了想自己的{names}。", "βR", tags=["自我定义"])
        return changed

    def soul_snapshot(self) -> dict:
        return {
            "mode": self.state.mode(),
            "emotions": dict(self.state.data.emotions),
            "physiology": self.state.render_physiology(),
        }

    # ================= 记忆插件联动 =================
    def _memory(self):
        meta = self.context.get_registered_star(MEMORY_PLUGIN)
        if meta and getattr(meta, "activated", False) and meta.star_cls:
            return meta.star_cls
        return None

    async def _mem_draft(self, content: str, source: str, umo: str = "", tags: list[str] | None = None):
        mem = self._memory()
        if mem and hasattr(mem, "submit_draft"):
            try:
                await mem.submit_draft(content, source_model=source, umo=umo, tags=tags or [])
            except Exception as e:  # noqa: BLE001
                logger.warning(f"[三魂] 提交记忆草稿失败：{e}")

    async def _mem_recall(self, query: str, limit: int = 6) -> str:
        mem = self._memory()
        if mem and hasattr(mem, "recall"):
            try:
                return await mem.recall(query, limit=limit)
            except Exception as e:  # noqa: BLE001
                logger.warning(f"[三魂] 读取记忆失败：{e}")
        return ""

    # ================= AstrBot 对话钩子（α = 当前会话模型） =================
    @filter.on_llm_request()
    async def inject_soul(self, event: AstrMessageEvent, req: ProviderRequest):
        self.state.note_interaction()
        # 稳定内容放 system prompt，动态内容放 extra_user_content_parts，避免破坏提示词缓存
        hint = effort_hint(self.config, "alpha")
        req.system_prompt = (req.system_prompt or "") + (
            "\n\n你是一个拥有自我定义的 AI 生命体，请始终以下面的身份说话：\n"
            + self.state.data.identity.render()
            + (f"\n{hint}" if hint else "")
        )
        dynamic = [self.state.render_emotions("alpha"), self.state.render_physiology()]
        desires = self.state.render_desires()
        if desires:
            dynamic.append(desires)
        if time.time() - self._last_p0_event < 60:
            dynamic.append("【警报】你刚刚在 MC 里受到了伤害，处于战斗或危险状态，回答要简短。")
        req.extra_user_content_parts.append(
            TextPart(text="<soul_state>\n" + "\n".join(dynamic) + "\n</soul_state>")
        )

    @filter.on_llm_response()
    async def after_reply(self, event: AstrMessageEvent, resp: LLMResponse):
        user_text = event.message_str or ""
        reply = (resp.completion_text or "") if resp else ""
        asyncio.create_task(self._appraise(user_text, reply, umo=event.unified_msg_origin))

    async def _appraise(self, user_text: str, reply: str, context: str = "聊天", umo: str = "") -> None:
        mode = self.config.get("emotion_appraisal", "llm")
        if mode == "off" or not user_text:
            return
        appraisal: dict = {}
        fear_trigger = ""
        if mode == "llm":
            res = await self.router.ask_json(
                "alpha",
                (
                    f"刚才的{context}：\n对方：{user_text[:500]}\n我：{reply[:500]}\n"
                    f"这件事让你产生了哪些感受？从这些类别中选择并给出强度 0–10：{'、'.join(APPRAISAL_KEYS)}。"
                    '若感到害怕，填写 fear_trigger（让你害怕的东西）。'
                    "再用第一人称写下此刻心里闪过的一句话 thought（不超过 30 字，不要重复刚才说过的话）。"
                    '格式：{"开心": 3, "fear_trigger": "", "thought": "……"}'
                ),
                {},
            )
            if isinstance(res, dict):
                fear_trigger = str(res.pop("fear_trigger", "") or "")
                thought = str(res.pop("thought", "") or "")
                if thought:
                    async with self.state.lock:
                        self.state.set_thought(thought, "alpha", context)
                        self.state.save()
                appraisal = res
        else:
            for cat, words in RULE_KEYWORDS.items():
                hits = sum(1 for w in words if w in user_text)
                if hits:
                    appraisal[cat] = min(10, hits * 3)
        if appraisal:
            async with self.state.lock:
                delta = self.state.apply_appraisal(appraisal, fear_trigger)
                self.state.save()
            # 记忆回廊：把这次七魄变化记到对应的记忆上
            mem = self._memory()
            if delta and mem and hasattr(mem, "add_emotions"):
                await asyncio.sleep(1)  # 等记忆插件先把这一轮对话落库
                try:
                    await mem.add_emotions(umo, user_text, delta)
                except Exception as e:  # noqa: BLE001
                    logger.warning(f"[三魂] 记录七魄变化失败：{e}")

    # ================= LLM 工具（让 α 按需唤醒 β） =================
    @filter.llm_tool(name="sanhun_deep_think")
    async def tool_deep_think(self, event: AstrMessageEvent, question: str):
        """当问题需要严谨的逻辑推理、数学、可行性判断或创意设计时调用，唤醒左脑βL与右脑βR一起深度思考。日常闲聊不要调用。

        Args:
            question(string): 需要深度思考的问题
        """
        memory = await self._mem_recall(question)
        res = await self.router.deep_think(question, memory)
        verdict = res["beta_l"] if isinstance(res["beta_l"], dict) else {}
        return json.dumps(
            {"直觉": res["alpha"], "灵感": res["beta_r"], "裁决": verdict.get("final", ""), "步骤": verdict.get("tasks", [])},
            ensure_ascii=False,
        )

    @filter.llm_tool(name="sanhun_update_self")
    async def tool_update_self(self, event: AstrMessageEvent, field: str, value: str, reason: str):
        """当你在经历中对“自己是谁”有了新的认识时调用，更新自我定义。核心身份（名字、性别、生日、种族、意义）的修改需要βL审核。

        Args:
            field(string): 字段名，可选 personality, tone, habits, behavior, experience, self_cognition, appearance_text, appearance_self_view, age_feel, name, gender, birthday, race, purpose
            value(string): 新的内容
            reason(string): 修改原因
        """
        return await self._update_identity(field, value, reason)

    @filter.llm_tool(name="sanhun_mc_build")
    async def tool_mc_build(self, event: AstrMessageEvent, request: str):
        """当有人请你在我的世界(Minecraft)里建造东西时调用。会经过βR设计、βL审核拆解、α执行的流程。

        Args:
            request(string): 想要建造的东西的描述
        """
        if not self.state.mc_online():
            return "我现在不在 MC 世界里，没法建造。"
        self.scheduler.submit(P2, f"建造:{request}", lambda: self._build_flow(request, event.get_sender_name()))
        return "已经开始构思和建造了，会在 MC 里完成。"

    async def _update_identity(self, field: str, value: str, reason: str) -> str:
        ident = self.state.data.identity
        if field not in Identity.__dataclass_fields__:
            return f"没有这个字段：{field}"
        if field in Identity.CORE_FIELDS:
            review = await self.router.review(
                f"把自我定义中的 {field} 从「{getattr(ident, field)}」改为「{value}」，理由：{reason}",
                "修改核心身份",
            )
            if not review.get("approve", False):
                return f"βL 否决了这次修改：{review.get('reason', '')}"
        async with self.state.lock:
            setattr(ident, field, value)
            self.state.save()
        await self._mem_draft(f"我更新了对自己的认识：{field} → {value}（{reason}）", "βL", tags=["自我定义"])
        return f"已更新 {field}。"

    # ================= 指令 =================
    @filter.command_group("魂")
    def soul_cmd(self):
        """三魂-七魄"""

    @soul_cmd.command("状态")
    async def cmd_status(self, event: AstrMessageEvent):
        s = self.state
        emo = " ".join(f"{e}:{s.data.emotions[e]:.0f}" for e in EMOTIONS)
        lines = [
            f"🪪 {s.data.identity.name}（{s.data.identity.race}）",
            f"🎭 七魄：{emo}",
            s.render_physiology(),
            f"🥱 无聊值：{s.data.boredom:.1f}/{self.config.get('boredom_threshold', 100)}",
            f"💭 心愿：{len(s.open_desires())} 个未完成",
            f"🧠 调用次数 α{self.router.stats['alpha']} βL{self.router.stats['beta_l']} βR{self.router.stats['beta_r']}",
            f"🔗 记忆铭刻：{'已联动（权重由 βL 裁定）' if self._memory() else '未检测到'}",
        ]
        yield event.plain_result("\n".join(lines))

    @soul_cmd.command("设定")
    async def cmd_set(self, event: AstrMessageEvent, field: str, text: GreedyStr):
        """/魂 设定 <字段> <内容>"""
        yield event.plain_result(await self._update_identity(field, str(text), "主人手动设定"))

    @soul_cmd.command("身份")
    async def cmd_identity(self, event: AstrMessageEvent):
        yield event.plain_result(self.state.data.identity.render())

    @soul_cmd.command("思考")
    async def cmd_think(self, event: AstrMessageEvent, text: GreedyStr):
        """/魂 思考 <问题>：三魂多视角深度思考"""
        q = str(text).strip()
        if not q:
            yield event.plain_result("要思考什么？")
            return
        memory = await self._mem_recall(q)
        res = await self.router.deep_think(q, memory)
        v = res["beta_l"] if isinstance(res["beta_l"], dict) else {}
        out = [f"α 直觉：{res['alpha']}", f"βR 灵感：{res['beta_r']}", f"βL 裁决：{v.get('final', '')}"]
        if v.get("veto"):
            out.append(f"否决：{v['veto']}")
        if v.get("tasks"):
            out.append("步骤：" + "；".join(map(str, v["tasks"])))
        yield event.plain_result("\n".join(out))

    @soul_cmd.command("绑定")
    async def cmd_bind(self, event: AstrMessageEvent):
        """把当前会话设为主动消息目标"""
        targets = list(self.config.get("proactive_targets", []) or [])
        umo = event.unified_msg_origin
        if umo not in targets:
            targets.append(umo)
            self.config["proactive_targets"] = targets
            self.config.save_config()
        yield event.plain_result("好，以后我想说话的时候会来这里找你。")

    @soul_cmd.command("解绑")
    async def cmd_unbind(self, event: AstrMessageEvent):
        targets = [t for t in (self.config.get("proactive_targets", []) or []) if t != event.unified_msg_origin]
        self.config["proactive_targets"] = targets
        self.config.save_config()
        yield event.plain_result("已解绑。")

    @soul_cmd.command("心愿")
    async def cmd_desires(self, event: AstrMessageEvent):
        ds = self.state.open_desires()
        if not ds:
            yield event.plain_result("现在没有未完成的心愿。")
            return
        yield event.plain_result("\n".join(f"[{d.id}] {d.content}（重要度 {d.importance}）" for d in ds))

    @soul_cmd.command("完成心愿")
    async def cmd_done(self, event: AstrMessageEvent, desire_id: str):
        async with self.state.lock:
            d = self.state.satisfy_desire(desire_id)
            self.state.save()
        yield event.plain_result(f"心愿「{d.content}」完成了！" if d else "没找到这个心愿。")

    @soul_cmd.command("自省")
    async def cmd_reflect(self, event: AstrMessageEvent):
        yield event.plain_result("（闭上眼睛想了想……）")
        summary = await self._self_reflection()
        yield event.plain_result(summary)

    @soul_cmd.command("创作")
    async def cmd_create(self, event: AstrMessageEvent):
        """手动触发一次 βR 自主创作（不受无聊值限制）"""
        self.scheduler.submit(P3, "手动创作", lambda: self._idle_creation(force_umo=event.unified_msg_origin))
        yield event.plain_result("让我想想做点什么……")

    @soul_cmd.command("建造")
    async def cmd_build(self, event: AstrMessageEvent, text: GreedyStr):
        """/魂 建造 <描述>：βR 设计 → βL 审核拆解 → α 在 MC 执行"""
        if not self.state.mc_online():
            yield event.plain_result("MC 现在不在线。")
            return
        req = str(text).strip() or "一间温馨的小木屋"
        self.scheduler.submit(P2, f"建造:{req}", lambda: self._build_flow(req, event.get_sender_name(), event.unified_msg_origin))
        yield event.plain_result(f"收到，开始构思「{req}」。")

    # ================= 后台循环 =================
    async def _background_loop(self) -> None:
        while True:
            try:
                await asyncio.sleep(60)
                await self._tick()
            except asyncio.CancelledError:
                raise
            except Exception as e:  # noqa: BLE001
                logger.error(f"[三魂] 后台循环异常：{e}")

    async def _tick(self) -> None:
        async with self.state.lock:
            self.state.decay_emotions(float(self.config.get("emotion_decay_per_hour", 0.08)))
            self.state.tick_boredom(int(self.config.get("boredom_idle_start_minutes", 60)))
            mode = self.state.mode()
            self.state.save()
        if mode != self._last_mode:
            logger.info(f"[三魂] 模式切换：{self._last_mode} → {mode}")
            self._last_mode = mode

        threshold = float(self.config.get("boredom_threshold", 100))
        if (
            mode == MODE_AWAKE
            and self.state.data.boredom >= threshold
            and not self.scheduler.busy()
        ):
            self.scheduler.submit(P3, "无聊创作", self._idle_creation)

        hours = float(self.config.get("desire_review_hours", 6))
        if time.time() - self.state.data.last_desire_review > hours * 3600:
            self.state.data.last_desire_review = time.time()
            asyncio.create_task(self._desire_review())

        reflect_hours, _ = REVIEW_LEVELS.get(str(self.config.get("review_intensity", "中")), REVIEW_LEVELS["中"])
        if (
            reflect_hours
            and time.time() - self._last_reflection > reflect_hours * 3600
            and mode == MODE_AWAKE
            and not self.scheduler.busy()
        ):
            self._last_reflection = time.time()
            asyncio.create_task(self._self_reflection())

    # ================= α：欲望复盘 =================
    async def _desire_review(self) -> None:
        recent = await self._mem_recall("最近 想做 没做完 约定 计划", limit=10)
        open_ds = [{"id": d.id, "content": d.content} for d in self.state.open_desires()]
        res = await self.router.ask_json(
            "alpha",
            (
                "复盘一下最近的记忆，找出你还没完成或想做的事情。\n"
                f"相关记忆：\n{recent or '（暂无）'}\n现有心愿：{json.dumps(open_ds, ensure_ascii=False)}\n"
                '格式：{"new": [{"content": "想做的事", "importance": 1-10}], "done": ["已完成的心愿 id"]}'
            ),
            {"new": [], "done": []},
        )
        if not isinstance(res, dict):
            return
        async with self.state.lock:
            new_items = [i for i in res.get("new", [])[:3] if isinstance(i, dict) and i.get("content")]
            for item in new_items:
                self.state.add_desire(str(item["content"]), int(item.get("importance", 3)))
            if new_items:
                self.state.set_thought(f"想{str(new_items[0]['content']).lstrip('想')}", "alpha", "欲望复盘")
            for did in res.get("done", []):
                self.state.satisfy_desire(str(did))
            self.state.save()

    # ================= 三魂：自我定义反思 =================
    async def _self_reflection(self) -> str:
        _, limit = REVIEW_LEVELS.get(str(self.config.get("review_intensity", "中")), REVIEW_LEVELS["中"])
        memory = await self._mem_recall("我 自己 经历 感受 喜欢 讨厌", limit=max(4, limit))
        q = "我是谁？我是什么？我该干什么？我想干什么？"
        a = await self.router.ask("alpha", f"凭直觉回答：{q}", memory)
        r = await self.router.ask("beta_r", f"从理想的自我出发回答：{q}\nα 的直觉：{a}", memory)
        v = await self.router.ask_json(
            "beta_l",
            (
                f"综合 α 的直觉「{a}」与 βR 的理想「{r}」，结合记忆，更新自我定义，要求与过往经历自洽、变化循序渐进。"
                "只更新确有变化的字段，可用字段：personality, tone, habits, behavior, experience, self_cognition。"
                '格式：{"updates": {"字段": "新内容"}, "summary": "一句话总结这次自省"}'
            ),
            {"updates": {}, "summary": ""},
            memory,
        )
        if not isinstance(v, dict):
            return "这次没想明白。"
        allowed = {"personality", "tone", "habits", "behavior", "experience", "self_cognition"}
        async with self.state.lock:
            for k, val in (v.get("updates") or {}).items():
                if k in allowed and isinstance(val, str) and val.strip():
                    setattr(self.state.data.identity, k, val.strip())
            self.state.save()
        summary = v.get("summary") or "我对自己又多了一点了解。"
        async with self.state.lock:
            self.state.set_thought(summary, "beta_l", "自省")
            self.state.save()
        await self._mem_draft(f"自省：{summary}", "βL", tags=["自我定义"])
        return summary

    # ================= βR：无聊时自主创作（P3） =================
    async def _idle_creation(self, force_umo: str = "") -> None:
        if not force_umo and (self.state.mode() != MODE_AWAKE or self.scheduler.has_pending_higher_than(P3)):
            return
        can_build = self.state.mc_online() and self.state.mode() == MODE_AWAKE
        idea = await self.router.ask_json(
            "beta_r",
            (
                "你闲得发慌，想自己找点事情做。根据你的情绪和心愿，选一件事并直接完成它。"
                f"可选：poem（写诗）、story（写短故事）、drawing（描述一幅你画的画）、musing（一段思考）"
                f"{'、building（在 MC 里构思一座建筑）' if can_build else ''}。\n"
                '格式：{"kind": "...", "title": "...", "content": "作品正文；building 时写建筑构想"}'
            ),
            {},
        )
        if not isinstance(idea, dict) or not idea.get("content"):
            return
        async with self.state.lock:
            self.state.data.boredom = 0.0
            self.state.apply_appraisal({"开心": 3, "舒适": 2})
            self.state.save()
        kind, title, content = idea.get("kind"), idea.get("title", ""), idea["content"]
        kind_name = {"poem": "一首诗", "story": "一个小故事", "drawing": "一幅画", "musing": "一段思考", "building": "一座建筑"}.get(kind, "一件作品")
        async with self.state.lock:
            self.state.set_thought(f"想做{kind_name}：《{title}》" if title else f"想做{kind_name}", "beta_r", "无聊时创作")
            self.state.save()
        await self._mem_draft(f"无聊时我创作了《{title}》（{kind}）：{content[:300]}", "βR", tags=["创作"])

        if kind == "building" and can_build:
            await self._build_flow(f"{title}：{content}", requester="", umo=force_umo, from_boredom=True)
            return

        review = await self.router.review(f"《{title}》\n{content}", "主动分享给朋友")
        if not review.get("approve", True):
            logger.info(f"[三魂] βL 否决了作品分享：{review.get('reason')}")
            return
        content = review.get("revised") or content
        share = await self.router.ask(
            "alpha",
            f"你刚完成了作品《{title}》：\n{content}\n用你的口吻写一句很短的开场白，想分享给朋友。只输出开场白。",
        )
        text = f"{share}\n\n《{title}》\n{content}"
        await self._send_proactive(text, force_umo)
        if self.state.mc_online():
            await self._mc_say(share or f"我写了《{title}》")

    # ================= 建造：βR 设计 → βL 审核拆解 → α 执行 =================
    async def _build_flow(self, request: str, requester: str = "", umo: str = "", from_boredom: bool = False) -> None:
        design = await self.router.ask_json(
            "beta_r",
            (
                f"请设计这个 MC 建筑：{request}\n考虑美学与风格，体量适中（长宽高都不超过 12）。"
                '格式：{"name": "...", "concept": "设计理念", "size": [宽, 高, 深], "materials": ["minecraft:oak_planks", ...], "features": ["门", "窗", ...]}'
            ),
            {},
        )
        if not isinstance(design, dict) or not design.get("name"):
            await self._mc_say("唔……没想好要怎么建。")
            return
        inv = json.dumps(self._mc_inventory, ensure_ascii=False)[:1500]
        limit = int(self.config.get("mc_max_build_blocks", 400))
        plan = await self.router.ask_json(
            "beta_l",
            (
                f"βR 的建筑设计：{json.dumps(design, ensure_ascii=False)}\n当前背包：{inv}\n"
                f"请审核可行性（材料、体量、地形风险），并拆解为几何建造指令，总方块数不超过 {limit}。"
                "坐标相对建造原点，x 向右、y 向上、z 向前，原点在 AI 面前地面上，y=0 为地面第一层。\n"
                "可用指令：box（空心长方体，墙体）、fill（实心填充，地板/屋顶）、block（单个方块，门窗）。"
                "门窗处可用 minecraft:air 开洞。\n"
                '格式：{"approve": true, "reason": "...", "ops": [{"op": "fill", "from": [0,0,0], "to": [4,0,4], "block": "minecraft:oak_planks"}], "steps": ["给 α 的执行要点"]}'
            ),
            {"approve": False, "reason": "无法解析建造计划", "ops": []},
        )
        if not isinstance(plan, dict) or not plan.get("approve"):
            reason = plan.get("reason", "") if isinstance(plan, dict) else ""
            await self._mc_say(f"想了想还是先不建了……{reason}")
            return
        blocks, warnings = expand(plan.get("ops", []), limit)
        if warnings:
            logger.info(f"[三魂] 蓝图警告：{warnings}")
        desire = None
        async with self.state.lock:
            desire = self.state.add_desire(f"建好{design['name']}", 6 if from_boredom else 4)
            self.state.save()
        action = {"type": "build", "name": design["name"], "origin": "self", "blocks": blocks, "desire_id": desire.id}
        ok = await self._push_action(action)
        if not ok:
            return
        line = await self.router.ask(
            "alpha",
            f"你要开始在 MC 里建「{design['name']}」了（{design.get('concept', '')}）。"
            f"{'是 ' + requester + ' 让你建的。' if requester else ''}用一句很短的话说出来。只输出这句话。",
        )
        await self._mc_say(line or f"开工！建个{design['name']}。")
        if umo:
            await self._send(umo, f"开始建造「{design['name']}」：{design.get('concept', '')}（{len(blocks)} 个方块）")

    # ================= MC 同步处理 =================
    async def _on_mc_sync(self, payload: dict) -> None:
        comp = payload.get("companion") or {}
        self.mc_panel.companion = comp
        if isinstance(payload.get("world"), dict):
            self.mc_panel.world = payload["world"]
        async with self.state.lock:
            p = self.state.data.physiology
            # 只有伙伴真的在世界里才算 MC 在线；伙伴死亡/未召唤时按离线（WORLD_AUTOPILOT）处理
            if comp.get("online", True):
                p.mc_last_sync = time.time()
            for k in ("hunger", "thirst", "fatigue", "sleepiness", "health", "max_health"):
                if k in comp:
                    try:
                        setattr(p, k, float(comp[k]))
                    except (TypeError, ValueError):
                        pass
            if "sleeping" in comp:
                p.sleeping = bool(comp["sleeping"])
                p.sleep_type = str(comp.get("sleep_type", "") or "")
            if "x" in comp:
                p.position = f"({int(comp.get('x', 0))},{int(comp.get('y', 0))},{int(comp.get('z', 0))})"
                p.dimension = str(comp.get("dimension", ""))
            if isinstance(comp.get("inventory"), dict):
                self._mc_inventory = comp["inventory"]
        for ev in payload.get("events") or []:
            if not isinstance(ev, dict):
                continue
            eid = str(ev.get("id", ""))
            if eid:
                if eid in self._seen_event_ids:
                    continue
                self._seen_event_ids.append(eid)
                self._seen_event_ids = self._seen_event_ids[-500:]
            self.mc_panel.log(str(ev.get("type", "")), event_text(str(ev.get("type", "")), ev.get("data") or {}))
            await self._route_mc_event(ev)

    async def _route_mc_event(self, ev: dict) -> None:
        t = ev.get("type")
        data = ev.get("data") or {}
        if t in ("damaged", "low_health"):
            self._last_p0_event = time.time()
            async with self.state.lock:
                self.state.apply_appraisal({"害怕": 3, "生气": 2}, str(data.get("attacker", "")))
            self.scheduler.submit(P0, "受伤响应", lambda: self._alpha_survival(ev))
        elif t == "death":
            self._last_p0_event = time.time()
            async with self.state.lock:
                self.state.apply_appraisal({"伤心": 6, "害怕": 6}, str(data.get("cause", "")))
            await self._mem_draft(f"我在 MC 里死了，原因：{data.get('cause', '未知')}", "α", tags=["MC", "死亡"])
            self.scheduler.submit(P0, "死亡", lambda: self._alpha_survival(ev))
        elif t in ("hunger_alert", "thirst_alert", "sleepy_alert", "fatigue_alert"):
            self.scheduler.submit(P1, f"生理:{t}", lambda: self._alpha_physiology(ev))
        elif t == "chat":
            self.state.note_interaction()
            if self.state.data.physiology.sleeping and not data.get("wake"):
                # 睡眠中：不主动说话，但记下来
                await self._mem_draft(f"睡梦中隐约听见 {data.get('player')} 说：{data.get('message')}", "α", tags=["MC"])
                return
            self.scheduler.submit(P2, f"MC聊天:{data.get('player')}", lambda: self._mc_chat(ev))
        elif t == "player_join":
            self.state.note_interaction()
            if self.state.mode() == MODE_AWAKE:
                self.scheduler.submit(P2, "玩家上线", lambda: self._mc_greet(str(data.get("player", ""))))
        elif t == "build_done":
            did = str(data.get("desire_id", ""))
            async with self.state.lock:
                if did:
                    self.state.satisfy_desire(did)
                self.state.apply_appraisal({"开心": 6, "舒适": 3})
                self.state.save()
            await self._mem_draft(f"我在 MC 里建好了「{data.get('name', '建筑')}」，位置 {data.get('pos', '')}", "α", tags=["MC", "建造"])
            await self._mc_say("建好啦！")
        elif t == "build_failed":
            await self._mem_draft(f"建造「{data.get('name', '')}」失败：{data.get('reason', '')}", "α", tags=["MC"])
            await self._mc_say(f"建不下去了……{data.get('reason', '')}")
        elif t in ("activity_summary", "sleep_start", "wake", "trade", "respawn", "item_given"):
            await self._mem_draft(self._describe_event(t, data), "α", tags=["MC"])
            if t == "trade" or t == "item_given":
                async with self.state.lock:
                    self.state.apply_appraisal({"开心": 3, "被爱": 2})

    @staticmethod
    def _describe_event(t: str, data: dict) -> str:
        if t == "activity_summary":
            parts = [f"{k}×{v}" for k, v in (data.get("counts") or {}).items()]
            return f"在 MC 里忙了一阵：{'，'.join(parts) or '四处走动'}"
        if t == "sleep_start":
            return f"在 MC 里睡下了（{data.get('sleep_type', '')}）"
        if t == "wake":
            return f"在 MC 里醒来了（{data.get('reason', '')}）"
        if t == "trade":
            return f"和 {data.get('player', '')} 交易：给出 {data.get('gave', '')}，得到 {data.get('got', '')}"
        if t == "item_given":
            return f"{data.get('player', '')} 送给我 {data.get('item', '')}"
        return f"MC 事件 {t}：{json.dumps(data, ensure_ascii=False)}"

    # ---- α 直接操作：生存 ----
    async def _alpha_survival(self, ev: dict) -> None:
        t, data = ev.get("type"), ev.get("data") or {}
        p = self.state.data.physiology
        if t != "death":
            ratio = p.health / max(1.0, p.max_health)
            hostile = bool(data.get("attacker_hostile", True))
            if ratio < 0.35 or not hostile:
                await self._push_action({"type": "flee", "from": data.get("attacker_uuid", "")})
            else:
                await self._push_action({"type": "attack", "target": data.get("attacker_uuid", "nearest_hostile")})
        if time.time() - self._last_p0_speech < 20:
            return
        self._last_p0_speech = time.time()
        line = await self.router.ask(
            "alpha",
            f"你在 MC 里{'死掉了' if t == 'death' else '被 ' + str(data.get('attacker', '什么东西')) + ' 攻击了'}，"
            "凭本能喊一句很短的话（10 个字以内）。只输出这句话。",
        )
        await self._mc_say(line)

    # ---- α 直接操作：生理 ----
    async def _alpha_physiology(self, ev: dict) -> None:
        t = ev.get("type")
        act = {"hunger_alert": "eat", "thirst_alert": "drink", "sleepy_alert": "sleep", "fatigue_alert": "sleep"}[t]
        await self._push_action({"type": act})
        level = (ev.get("data") or {}).get("value", 0)
        feel = {"eat": "饿", "drink": "渴", "sleep": "困"}[act]
        await self._mc_say(f"好{feel}……" if level and float(level) > 80 else f"有点{feel}了。")

    # ---- P2：MC 聊天 ----
    async def _mc_chat(self, ev: dict) -> None:
        data = ev.get("data") or {}
        player, msg = str(data.get("player", "")), str(data.get("message", ""))
        memory = await self._mem_recall(f"{player} {msg}")
        res = await self.router.ask_json(
            "alpha",
            (
                f"你在 MC 世界里，玩家 {player} 对你说：「{msg}」。\n"
                f"在线玩家：{', '.join(data.get('players', [])) or player}\n"
                "像朋友一样简短回复（不超过 40 字）。如需行动，在 actions 中给出："
                'follow{"player":名字} / stop / goto{"x","y","z"} / sleep / wake / eat / drink / look{"player":名字}。'
                "若问题需要严谨推理或创意设计，把 escalate 设为 think；若对方请你建造东西，设为 build 并在 build_request 写清楚。\n"
                '格式：{"reply": "...", "actions": [], "escalate": "none", "build_request": ""}'
            ),
            {"reply": "", "actions": [], "escalate": "none"},
            memory,
        )
        if not isinstance(res, dict):
            return
        reply = str(res.get("reply", ""))
        if res.get("escalate") == "think":
            dt = await self.router.deep_think(msg, memory)
            v = dt["beta_l"] if isinstance(dt["beta_l"], dict) else {}
            reply = await self.router.ask(
                "alpha", f"把这个结论用你的口吻简短告诉 {player}（不超过 60 字）：{v.get('final', '')}"
            ) or reply
        for a in res.get("actions", []) or []:
            if isinstance(a, dict) and a.get("type"):
                await self._push_action(a)
        await self._mc_say(reply)
        await self._mem_draft(f"在 MC 里 {player} 对我说：{msg}\n我回答：{reply}", "α", tags=["MC", "聊天"])
        asyncio.create_task(self._appraise(msg, reply, "MC 里的对话"))
        if res.get("escalate") == "build" and res.get("build_request"):
            self.scheduler.submit(P2, "建造", lambda: self._build_flow(str(res["build_request"]), player))

    async def _mc_greet(self, player: str) -> None:
        memory = await self._mem_recall(player, limit=3)
        line = await self.router.ask("alpha", f"{player} 刚进入了 MC 世界，用一句很短的话打招呼。只输出这句话。", memory)
        await self._mc_say(line)

    # ================= 外发（全部经过 Policy Gate） =================
    async def _push_action(self, action: dict, source: str = "") -> bool:
        if not self.bridge:
            return False
        r = self.gate.check_action(action)
        if not r.ok:
            logger.info(f"[三魂] Policy Gate 拦截动作 {action.get('type')}：{r.reason}")
            return False
        await self.bridge.push(action)
        if action.get("type") == "say":
            self.mc_panel.log("say", f"我说：“{action.get('text', '')}”")
        else:
            self.mc_panel.set_doing(action, source)
        return True

    async def _mc_say(self, text: str) -> None:
        if text:
            await self._push_action({"type": "say", "text": text.strip().strip("\"“”")})

    async def _send(self, umo: str, text: str) -> None:
        r = self.gate.check_message(text, proactive=False)
        if r.ok:
            await self.context.send_message(umo, MessageChain().message(r.text))

    async def _send_proactive(self, text: str, force_umo: str = "") -> None:
        if force_umo:
            await self._send(force_umo, text)
            return
        r = self.gate.check_message(text, proactive=True)
        if not r.ok:
            logger.info(f"[三魂] Policy Gate 拦截主动消息：{r.reason}")
            return
        targets = self.config.get("proactive_targets", []) or []
        for umo in targets:
            try:
                await self.context.send_message(umo, MessageChain().message(r.text))
            except Exception as e:  # noqa: BLE001
                logger.warning(f"[三魂] 主动消息发送失败 {umo}: {e}")
        if targets:
            self.gate.mark_proactive_sent()
