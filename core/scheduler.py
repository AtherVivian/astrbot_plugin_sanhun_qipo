"""P0–P3 事件优先级调度器。

- P0 战斗/受伤/濒死，P1 生理警报，P2 聊天/指令，P3 空闲创作。
- 单个 worker 顺序执行；更高优先级的任务到达时，会打断正在运行的 P2/P3 任务。
- P3 只有在没有任何 P0–P2 排队、且 AI 清醒在线时才允许入队（由调用方检查模式）。
"""

from __future__ import annotations

import asyncio
import itertools
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field

from astrbot.api import logger

P0, P1, P2, P3 = 0, 1, 2, 3
PRIORITY_NAMES = {P0: "P0-战斗/受伤", P1: "P1-生理警报", P2: "P2-聊天/指令", P3: "P3-空闲创作"}


@dataclass(order=True)
class Job:
    priority: int
    seq: int
    name: str = field(compare=False)
    factory: Callable[[], Awaitable[None]] = field(compare=False)
    resumed: bool = field(default=False, compare=False)


class PriorityScheduler:
    def __init__(self):
        self.queue: asyncio.PriorityQueue[Job] = asyncio.PriorityQueue()
        self._seq = itertools.count()
        self._worker: asyncio.Task | None = None
        self._running: tuple[Job, asyncio.Task] | None = None
        self._preempted: Job | None = None

    def start(self) -> None:
        if self._worker is None:
            self._worker = asyncio.create_task(self._loop())

    async def stop(self) -> None:
        if self._running:
            self._running[1].cancel()
        if self._worker:
            self._worker.cancel()
            self._worker = None

    def has_pending_higher_than(self, priority: int) -> bool:
        pending = any(j.priority < priority for j in list(self.queue._queue))  # noqa: SLF001
        running = self._running is not None and self._running[0].priority < priority
        return pending or running

    def busy(self) -> bool:
        return self._running is not None or not self.queue.empty()

    def submit(self, priority: int, name: str, factory: Callable[[], Awaitable[None]]) -> None:
        job = Job(priority, next(self._seq), name, factory)
        if self._running:
            cur, task = self._running
            # 抢占：更高优先级到达时打断正在进行的聊天或空闲创作
            if priority < cur.priority and cur.priority >= P2:
                logger.info(f"[三魂] {PRIORITY_NAMES[priority]} 打断 {cur.name}")
                self._preempted = cur
                task.cancel()
        self.queue.put_nowait(job)

    async def _loop(self) -> None:
        while True:
            job = await self.queue.get()
            task = asyncio.create_task(job.factory())
            self._running = (job, task)
            try:
                await task
            except asyncio.CancelledError:
                current = asyncio.current_task()
                if current is not None and current.cancelling():
                    raise  # 调度器自身被停止

                logger.info(f"[三魂] 任务被打断：{job.name}")
                # 被打断的聊天在危机处理完后重新排队一次；空闲创作直接放弃
                if self._preempted is job and job.priority == P2 and not job.resumed:
                    self.queue.put_nowait(Job(job.priority, next(self._seq), job.name, job.factory, True))
            except Exception as e:  # noqa: BLE001
                logger.error(f"[三魂] 任务 {job.name} 出错：{e}")
            finally:
                self._running = None
                self._preempted = None
