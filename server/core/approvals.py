"""人工确认中心：agent 想跑一条终端命令时在这里挂起，等页面上的人点「允许 / 拒绝」。

直译自 v1 server/approvals.js，语义逐条保留：
  - 挂起是真的挂起（await 一个 Future），不是轮询
  - 10 分钟无人处理自动拒绝，免得 agent 永远卡着占运行槽
  - 任务被停止时，该任务下所有待确认项一并拒掉（否则 hook 还在 await，
    取消信号传不到底）
  - 发出去的 permission 事件进运行中心缓冲区，所以刷新页面重连后，
    待确认的命令会被原样回放出来

v1 走的是 Claude SDK 的 PreToolUse hook；v2 挂在 ADK 的 before_tool_callback
上，机制不同但这一层的接口不变。
"""

from __future__ import annotations

import asyncio
import time
from dataclasses import dataclass, field
from typing import Any, Callable, Literal, Optional

from .store import HttpError

Decision = Literal["allow", "deny"]
DEFAULT_TIMEOUT = 10 * 60  # 秒

# 「本轮全部允许」：一次分析常常是十几条命令（读数据、试一次、改一下再试），
# 每条都点一次没人受得了。放行范围严格限定在当前这一轮对话（run_key），
# 下一轮重新开始问 —— 摩擦仍然在，只是不再按条计费。
_trusted_runs: set[str] = set()


def trust_run(run_key: str) -> None:
    _trusted_runs.add(run_key)


def untrust_run(run_key: str) -> None:
    _trusted_runs.discard(run_key)


@dataclass
class Pending:
    id: str
    run_key: str
    future: asyncio.Future
    emit: Optional[Callable[[dict[str, Any]], None]] = None
    settled: bool = field(default=False)

    def settle(self, decision: Decision, reason: Optional[str] = None) -> bool:
        if self.settled:
            return False
        self.settled = True
        if self.emit:
            self.emit({"type": "permission_resolved", "id": self.id,
                       "decision": decision, "reason": reason})
        if not self.future.done():
            self.future.set_result({"decision": decision, "reason": reason})
        _pending.pop(self.id, None)
        return True


_pending: dict[str, Pending] = {}
_seq = 0


async def request_approval(
    *,
    run_key: str,
    tool: str,
    command: str,
    detail: str = "",
    emit: Optional[Callable[[dict[str, Any]], None]] = None,
    timeout: float = DEFAULT_TIMEOUT,
) -> dict[str, Any]:
    # 这一轮已经整体放行过了，直接过
    if run_key in _trusted_runs:
        return {"decision": "allow", "reason": None}

    global _seq
    _seq += 1
    aid = f"ap-{_seq}-{int(time.time() * 1000):x}"

    loop = asyncio.get_running_loop()
    p = Pending(id=aid, run_key=run_key, future=loop.create_future(), emit=emit)
    _pending[aid] = p

    if emit:
        emit({"type": "permission", "id": aid, "tool": tool, "command": command,
              "detail": detail, "at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())})

    try:
        return await asyncio.wait_for(asyncio.shield(p.future), timeout=timeout)
    except asyncio.TimeoutError:
        mins = round(timeout / 60)
        p.settle("deny", f"等待确认超过 {mins} 分钟，已自动拒绝")
        return await p.future
    except asyncio.CancelledError:
        p.settle("deny", "任务已停止")
        raise


def resolve_approval(aid: str, decision: str) -> dict[str, Any]:
    """decision: allow | deny | allow_run（本轮后续命令都放行）"""
    p = _pending.get(aid)
    if p is None:
        raise HttpError(404, "这条确认已经处理过或已过期")
    if decision == "allow_run":
        trust_run(p.run_key)
        p.settle("allow", None)
        return {"ok": True, "decision": "allow", "trustedRun": True}
    d: Decision = "allow" if decision == "allow" else "deny"
    p.settle(d, None if d == "allow" else "用户拒绝了这条命令")
    return {"ok": True, "decision": d}


def cancel_run_approvals(run_key: str, reason: str = "任务已停止") -> int:
    untrust_run(run_key)
    n = 0
    for p in list(_pending.values()):
        if p.run_key == run_key and p.settle("deny", reason):
            n += 1
    return n


def list_pending(run_key: Optional[str] = None) -> list[str]:
    return [p.id for p in _pending.values() if run_key is None or p.run_key == run_key]
