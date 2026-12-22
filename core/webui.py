"""“三魂七魄”星图页面的后端 Web API。

前端通过 AstrBot Bridge 调用（endpoint 不带插件名）：
    GET  overview                      主页：七魄数值、名字、运行模式
    GET  soul/<soul>                   本我 / 自我 / 超我 的设置项（alpha / beta_l / beta_r）
    POST settings {key, value}         实时保存单个设置项
    GET  self                          “我”：全部自我设定
    POST self {field, value}           实时保存单个自我设定字段
    POST self/ref_image                上传外貌参考图（multipart，字段 file）
    POST self/ref_image/clear          删除参考图
    POST self/auto {section}           让 AI 自己决定（identity / appearance / personality / all）
"""

from __future__ import annotations

import base64
import time
import uuid
from pathlib import Path
from typing import TYPE_CHECKING

from astrbot.api import logger
from astrbot.api.web import PluginUploadFile, error_response, json_response, request

from .state import EMOTION_BASELINE, EMOTIONS

if TYPE_CHECKING:
    from ..main import SanhunQipo

IMAGE_TYPES = {"image/png": ".png", "image/jpeg": ".jpg", "image/webp": ".webp", "image/gif": ".gif"}
MAX_IMAGE_BYTES = 5 * 1024 * 1024
EFFORT_OPTIONS = ["低", "中", "高"]
REVIEW_OPTIONS = ["关", "低", "中", "高"]

# (key, 标签, 类型, 提示, 单位, 额外)
SOUL_SETTINGS: dict[str, list[tuple]] = {
    "alpha": [
        ("alpha_provider", "模型", "provider", "留空使用当前默认对话模型。α 负责日常对话、生存响应与执行。", "", None),
        ("alpha_effort", "思考强度", "select", "低：凭直觉快速回答；高：先仔细推敲再开口（会更慢）。", "", EFFORT_OPTIONS),
        ("review_intensity", "复盘强度", "select", "决定多久自省一次、翻看多少记忆，性格会随复盘慢慢变化。关：不自动自省。", "", REVIEW_OPTIONS),
        ("desire_review_hours", "心愿复盘间隔", "int", "α 整理“欲”（想做而没做的事）的间隔。", "小时", (1, 168)),
        ("emotion_appraisal", "七魄评估方式", "select", "llm：每轮对话后由 α 评估一次；rule：只用关键词；off：关闭。", "", ["llm", "rule", "off"]),
        ("emotion_decay_per_hour", "情绪回落速度", "float", "每小时向基线回落的比例（0–1）。爱与欲不会自然回落。", "", (0, 1)),
        ("mc_enabled", "启用 MC 桥接", "bool", "与 Minecraft《与你同行》模组同步。修改后需重载插件。", "", None),
        ("mc_port", "桥接端口", "int", "模组配置里填写同一端口。修改后需重载插件。", "", (1, 65535)),
        ("mc_token", "桥接密钥", "secret", "模组配置里填写同一密钥。修改后需重载插件。", "", None),
        ("mc_offline_seconds", "离线判定", "int", "超过这么久没有收到模组同步，就视为 MC 离线。", "秒", (5, 3600)),
    ],
    "beta_l": [
        ("beta_l_provider", "模型", "provider", "留空回退到 α 的模型。βL 负责逻辑审核、风险否决与记忆权重裁定。", "", None),
        ("beta_l_effort", "思考强度", "select", "高：审核更严谨、更挑剔（会更慢）。", "", EFFORT_OPTIONS),
        ("proactive_min_interval_minutes", "主动发言间隔", "int", "两次主动发言之间至少隔多久，由 Policy Gate 执行。", "分钟", (0, 10080)),
        ("gate_max_message_length", "单条消息上限", "int", "", "字", (20, 5000)),
        ("gate_banned_words", "外发屏蔽词", "list", "每行一个。包含这些词的消息不会发出去。", "", None),
        ("mc_allow_attack_players", "MC 可攻击玩家", "bool", "关闭时，AI 在 MC 里不会攻击任何玩家（Policy Gate 拦截）。", "", None),
        ("mc_max_build_blocks", "单次建造上限", "int", "", "方块", (1, 5000)),
    ],
    "beta_r": [
        ("beta_r_provider", "模型", "provider", "留空回退到 α 的模型。βR 负责创作、设计与灵感。", "", None),
        ("beta_r_effort", "思考强度", "select", "高：构思更细致、更有层次（会更慢）。", "", EFFORT_OPTIONS),
        ("boredom_threshold", "无聊阈值", "int", "无聊值达到这里时，βR 会自己找点事做（写诗、画画、在 MC 里盖房子）。", "", (1, 10000)),
        ("boredom_idle_start_minutes", "闲置起算", "int", "连续这么久没人理才开始累计无聊值。", "分钟", (0, 1440)),
        ("proactive_targets", "分享对象", "list", "每行一个会话（unified_msg_origin）。在聊天里发送 /魂 绑定 可自动加入。", "", None),
    ],
}
SOUL_NAMES = {"alpha": ("本我", "α"), "beta_l": ("自我", "βL"), "beta_r": ("超我", "βR")}

SELF_SECTIONS = {
    "identity": [
        ("name", "名字", "line"), ("gender", "性别", "line"), ("birthday", "生日", "line"),
        ("age_feel", "年龄感", "line"), ("race", "种族", "line"), ("purpose", "意义", "text"),
        ("experience", "经历", "text"), ("self_cognition", "自我认知", "text"), ("personality", "性格", "text"),
    ],
    "appearance": [
        ("appearance_text", "我长什么样", "text"), ("appearance_self_view", "我怎么看自己的样子", "text"),
    ],
    "personality": [
        ("tone", "口吻", "text"), ("habits", "习惯", "text"), ("behavior", "行为方式", "text"),
        ("personality", "性格", "text"),
    ],
}
SELF_FIELDS = {f for sec in SELF_SECTIONS.values() for f, _, _ in sec}


class StarMapApi:
    def __init__(self, plugin: "SanhunQipo", plugin_name: str, image_dir: Path):
        self.p = plugin
        self.name = plugin_name
        self.image_dir = image_dir
        image_dir.mkdir(parents=True, exist_ok=True)
        self._auto_busy = False

    def register(self) -> None:
        reg = self.p.context.register_web_api
        n = self.name
        reg(f"/{n}/overview", self.overview, ["GET"], "三魂七魄：主页")
        reg(f"/{n}/soul/<soul>", self.soul_settings, ["GET"], "三魂七魄：三魂设置")
        reg(f"/{n}/settings", self.save_setting, ["POST"], "三魂七魄：实时保存设置")
        reg(f"/{n}/self", self.get_self, ["GET"], "三魂七魄：自我设定")
        reg(f"/{n}/self", self.save_self, ["POST"], "三魂七魄：保存自我设定")
        reg(f"/{n}/self/ref_image", self.upload_ref, ["POST"], "三魂七魄：上传外貌参考图")
        reg(f"/{n}/self/ref_image/clear", self.clear_ref, ["POST"], "三魂七魄：删除外貌参考图")
        reg(f"/{n}/self/auto", self.auto, ["POST"], "三魂七魄：让 AI 自己决定")

    # ---------- 主页 ----------
    async def overview(self):
        s = self.p.state
        return json_response({
            "name": s.data.identity.name,
            "mode": s.mode(),
            "emotions": [{"name": e, "value": round(s.data.emotions[e], 1), "baseline": EMOTION_BASELINE[e]} for e in EMOTIONS],
            "thought": s.current_thought(),
            "thoughts": list(reversed(s.data.thoughts[:-1]))[:4],
            "now": time.time(),
            "context": self.p.context_meter.snapshot(),
            "souls": {k: {"title": v[0], "code": v[1]} for k, v in SOUL_NAMES.items()},
        })

    # ---------- 三魂设置 ----------
    def _providers(self) -> list[dict]:
        out = []
        try:
            for prov in self.p.context.get_all_providers():
                meta = prov.meta()
                out.append({"id": meta.id, "name": getattr(meta, "model", "") or meta.id})
        except Exception as e:  # noqa: BLE001
            logger.warning(f"[三魂-七魄] 读取模型列表失败：{e}")
        return out

    async def soul_settings(self, soul: str):
        if soul not in SOUL_SETTINGS:
            return error_response("没有这个魂", status_code=404)
        cfg = self.p.config
        items = []
        for key, label, t, hint, unit, extra in SOUL_SETTINGS[soul]:
            val = cfg.get(key)
            if t == "list":
                val = "\n".join(map(str, val or []))
            if t == "secret":
                val = ""  # 不回传密钥原文
            items.append({
                "key": key, "label": label, "type": t, "hint": hint, "unit": unit, "value": val,
                "options": extra if t == "select" else None,
                "has_value": bool(cfg.get(key)) if t == "secret" else None,
            })
        title, code = SOUL_NAMES[soul]
        return json_response({
            "soul": soul, "title": title, "code": code, "items": items,
            "providers": self._providers(), "calls": self.p.router.stats.get(soul, 0),
        })

    async def save_setting(self):
        body = await request.json(default={})
        key = body.get("key")
        spec = {s[0]: s for specs in SOUL_SETTINGS.values() for s in specs}
        if key not in spec:
            return error_response("未知的设置项", status_code=400)
        _, _, t, _, _, extra = spec[key]
        raw = body.get("value")
        try:
            if t == "bool":
                value = bool(raw)
            elif t == "int":
                value = int(float(raw))
            elif t == "float":
                value = float(raw)
            elif t == "list":
                value = [x.strip() for x in str(raw or "").splitlines() if x.strip()][:200]
            else:
                value = str(raw or "").strip()[:500]
        except (TypeError, ValueError):
            return error_response("格式不对", status_code=400)
        if t in ("int", "float") and isinstance(extra, tuple):
            lo, hi = extra
            value = type(value)(max(lo, min(hi, value)))
        if t == "select" and value not in extra:
            return error_response("无效的选项", status_code=400)
        if t == "secret" and not value:
            return error_response("密钥不能为空", status_code=400)
        self.p.config[key] = value
        save = getattr(self.p.config, "save_config", None)
        if callable(save):
            save()
        self.p.on_setting_changed(key)
        return json_response({"saved": True, "key": key, "value": "" if t == "secret" else value})

    # ---------- 我 ----------
    def _ref_data_url(self) -> str:
        name = self.p.state.data.identity.appearance_ref_image
        if not name:
            return ""
        path = self.image_dir / Path(name).name
        if not path.is_file():
            return ""
        mime = next((k for k, v in IMAGE_TYPES.items() if v == path.suffix.lower()), "image/png")
        return f"data:{mime};base64," + base64.b64encode(path.read_bytes()).decode()

    def ref_image_path(self) -> Path | None:
        name = self.p.state.data.identity.appearance_ref_image
        path = self.image_dir / Path(name).name if name else None
        return path if path and path.is_file() else None

    def _self_payload(self) -> dict:
        ident = self.p.state.data.identity
        return {
            "values": {f: getattr(ident, f) for f in SELF_FIELDS},
            "sections": {k: [{"field": f, "label": lb, "kind": kd} for f, lb, kd in v] for k, v in SELF_SECTIONS.items()},
            "ref_image": self._ref_data_url(),
            "auto_busy": self._auto_busy,
        }

    async def get_self(self):
        return json_response(self._self_payload())

    async def save_self(self):
        body = await request.json(default={})
        field = body.get("field")
        if field not in SELF_FIELDS:
            return error_response("未知的字段", status_code=400)
        value = str(body.get("value") or "").strip()[:2000]
        st = self.p.state
        async with st.lock:
            setattr(st.data.identity, field, value)
            st.save()
        return json_response({"saved": True, "field": field})

    async def upload_ref(self):
        files = await request.files()
        upload = files.get("file")
        if not isinstance(upload, PluginUploadFile):
            return error_response("没有收到图片", status_code=400)
        ext = IMAGE_TYPES.get((upload.content_type or "").split(";")[0].strip().lower())
        if not ext:
            return error_response("只支持 PNG / JPG / WebP / GIF 图片", status_code=400)
        name = f"ref_{int(time.time())}_{uuid.uuid4().hex[:6]}{ext}"
        target = self.image_dir / name
        await upload.save(target)
        if target.stat().st_size > MAX_IMAGE_BYTES:
            target.unlink(missing_ok=True)
            return error_response("图片太大（上限 5MB）", status_code=400)
        old = self.ref_image_path()
        st = self.p.state
        async with st.lock:
            st.data.identity.appearance_ref_image = name
            st.save()
        if old and old != target:
            old.unlink(missing_ok=True)
        return json_response(self._self_payload())

    async def clear_ref(self):
        old = self.ref_image_path()
        st = self.p.state
        async with st.lock:
            st.data.identity.appearance_ref_image = ""
            st.save()
        if old:
            old.unlink(missing_ok=True)
        return json_response(self._self_payload())

    async def auto(self):
        body = await request.json(default={})
        section = body.get("section", "all")
        if section != "all" and section not in SELF_SECTIONS:
            return error_response("未知的部分", status_code=400)
        if self._auto_busy:
            return error_response("我正在想，稍等一下", status_code=409)
        self._auto_busy = True
        try:
            fields = SELF_FIELDS if section == "all" else {f for f, _, _ in SELF_SECTIONS[section]}
            changed = await self.p.auto_define(sorted(fields), self.ref_image_path())
        finally:
            self._auto_busy = False
        if changed is None:
            return error_response("没有可用的模型，或模型没有给出有效的设定", status_code=502)
        return json_response({**self._self_payload(), "changed": changed})

