"""后台运行中心：把 agent 任务和 HTTP 连接解耦。

直译自 v1 server/runs.js。任务把事件写进缓冲区，SSE 订阅者随时接入
（先回放已有事件，再转直播）；页面刷新只是断开订阅，任务本身继续跑。

v1 有一条注释值得原样搬过来：断开信号必须挂在响应上，不能挂在请求上 ——
请求体读完时 req 的 close 就可能触发，会把刚重连的那条订阅当场退订，
表现为"刷新后只看到回放、收不到后续事件"。FastAPI/Starlette 这边对应的是
在生成器里捕获 asyncio.CancelledError，而不是轮询 request.is_disconnected()。
"""

from __future__ import annotations

import asyncio
import contextlib
import time
from typing import Any, AsyncIterator, Awaitable, Callable, Optional

from .store import HttpError

Event = dict[str, Any]
EmitFn = Callable[[Event], None]

# 任务结束后保留一分钟，让恰好在收尾时刷新的页面还能拿到完整回放
_LINGER_SECONDS = 60


class Run:
    def __init__(self, key: str) -> None:
        self.key = key
        self.events: list[Event] = []
        self.done = False
        self.started_at = time.time()
        self._queues: set[asyncio.Queue] = set()

    def emit(self, ev: Event) -> None:
        self.events.append(ev)
        for q in list(self._queues):
            try:
                q.put_nowait(ev)
            except Exception:
                self._queues.discard(q)  # 一个断掉的订阅者不能连累任务和其他订阅者

    def finish(self) -> None:
        self.done = True
        for q in list(self._queues):
            with contextlib.suppress(Exception):
                q.put_nowait(None)  # None = 流结束
        self._queues.clear()

    def subscribe(self) -> asyncio.Queue:
        q: asyncio.Queue = asyncio.Queue()
        self._queues.add(q)
        return q

    def unsubscribe(self, q: asyncio.Queue) -> None:
        self._queues.discard(q)


_runs: dict[str, Run] = {}


def is_running(key: str) -> bool:
    r = _runs.get(key)
    return bool(r and not r.done)


def get(key: str) -> Optional[Run]:
    return _runs.get(key)


def start(key: str, fn: Callable[[EmitFn], Awaitable[None]]) -> Run:
    """起一个后台任务。fn 拿到 emit 回调，事件进缓冲区并广播给订阅者。"""
    if is_running(key):
        raise HttpError(409, "已有任务正在进行中")

    run = Run(key)
    _runs[key] = run

    async def wrapper() -> None:
        try:
            await fn(run.emit)
        except asyncio.CancelledError:
            run.emit({"type": "error", "message": "任务已取消"})
            raise
        except Exception as e:
            run.emit({"type": "error", "message": str(e) or type(e).__name__})
        finally:
            run.finish()
            await asyncio.sleep(_LINGER_SECONDS)
            if _runs.get(key) is run:
                del _runs[key]

    run.task = asyncio.create_task(wrapper())  # type: ignore[attr-defined]
    return run


def abort(key: str) -> bool:
    run = _runs.get(key)
    task = getattr(run, "task", None)
    if run and not run.done and task is not None:
        task.cancel()
        return True
    return False


async def sse_stream(key: str) -> AsyncIterator[str]:
    """SSE：先回放全部已有事件，再持续直播。没有任务时发 no-run 就收。"""
    import json

    def frame(obj: Event) -> str:
        return f"data: {json.dumps(obj, ensure_ascii=False)}\n\n"

    run = _runs.get(key)
    if run is None:
        yield frame({"type": "no-run"})
        return

    q = run.subscribe()
    try:
        for ev in list(run.events):   # 回放
            yield frame(ev)
        if run.done:
            return
        while True:                    # 直播
            ev = await q.get()
            if ev is None:
                return
            yield frame(ev)
    finally:
        run.unsubscribe(q)
