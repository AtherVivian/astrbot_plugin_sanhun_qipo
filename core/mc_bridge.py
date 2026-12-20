"""与 Minecraft 模组《与你同行》的 HTTP 桥接。

协议（模组 → 插件）：
    POST /with_you/sync   Header: X-With-You-Token: <token>
    body = {
      "companion": {name, uuid, online, x, y, z, dimension, health, max_health,
                    hunger, thirst, fatigue, sleepiness, sleeping, sleep_type},
      "world": {"time_of_day": int, "players": ["Steve", ...]},
      "events": [{"id": str, "type": str, "priority": 0-3, "ts": epoch_ms, "data": {...}}]
    }
    resp = {"ok": true, "actions": [{"id": str, "type": "say"|..., ...}]}

动作在插件端排队，模组每次同步时取走（模组默认 2 秒同步一次，P0 事件立即同步）。
"""

from __future__ import annotations

import asyncio
import hmac
import uuid
from collections.abc import Awaitable, Callable

from aiohttp import web

from astrbot.api import logger


class McBridge:
    def __init__(
        self,
        host: str,
        port: int,
        token: str,
        on_sync: Callable[[dict], Awaitable[None]],
    ):
        self.host = host
        self.port = port
        self.token = token
        self.on_sync = on_sync
        self.pending: list[dict] = []
        self._lock = asyncio.Lock()
        self._runner: web.AppRunner | None = None

    async def start(self) -> None:
        app = web.Application(client_max_size=2 * 1024 * 1024)
        app.router.add_post("/with_you/sync", self._handle_sync)
        app.router.add_get("/with_you/ping", self._handle_ping)
        self._runner = web.AppRunner(app, access_log=None)
        await self._runner.setup()
        site = web.TCPSite(self._runner, self.host, self.port)
        await site.start()
        logger.info(f"[三魂] 《与你同行》桥接已监听 {self.host}:{self.port}")

    async def stop(self) -> None:
        if self._runner:
            await self._runner.cleanup()
            self._runner = None

    async def push(self, action: dict) -> None:
        action.setdefault("id", uuid.uuid4().hex[:12])
        async with self._lock:
            # 新的移动类指令覆盖旧的，避免排队过时的寻路
            if action["type"] in {"goto", "follow", "stop", "flee"}:
                self.pending = [a for a in self.pending if a["type"] not in {"goto", "follow", "stop", "flee"}]
            self.pending.append(action)

    def _authorized(self, request: web.Request) -> bool:
        got = request.headers.get("X-With-You-Token", "")
        return bool(self.token) and hmac.compare_digest(got, self.token)

    async def _handle_ping(self, request: web.Request) -> web.Response:
        if not self._authorized(request):
            return web.json_response({"ok": False, "error": "unauthorized"}, status=401)
        return web.json_response({"ok": True, "service": "sanhun_qipo"})

    async def _handle_sync(self, request: web.Request) -> web.Response:
        if not self._authorized(request):
            return web.json_response({"ok": False, "error": "unauthorized"}, status=401)
        try:
            payload = await request.json()
        except Exception:  # noqa: BLE001
            return web.json_response({"ok": False, "error": "bad json"}, status=400)
        try:
            await self.on_sync(payload)
        except Exception as e:  # noqa: BLE001
            logger.error(f"[三魂] 处理 MC 同步失败：{e}")
        async with self._lock:
            actions, self.pending = self.pending, []
        return web.json_response({"ok": True, "actions": actions})
