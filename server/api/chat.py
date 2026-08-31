"""对话与 agent 回合：SSE 流式 + 后台运行 + 人工放行。

任务跑在运行中心里（core/runs.py），和 HTTP 连接解耦：
浏览器刷新只是断开订阅，回合本身继续跑，重连后先回放再直播。
"""

from __future__ import annotations

from typing import Any, Optional

from fastapi import APIRouter, Body, HTTPException
from fastapi.responses import StreamingResponse

from ..agent import runtime
from ..core import approvals, chats, runs
from ..langs.registry import registry as lang_registry
from .deps import get_meta

router = APIRouter(tags=["chat"])

SSE_HEADERS = {
    "Cache-Control": "no-cache",
    "Connection": "keep-alive",
    "X-Accel-Buffering": "no",   # 别让反向代理缓冲住流
}


def _key(pid: str, cid: str) -> str:
    return f"{pid}:{cid}"


@router.get("/projects/{pid}/chats")
def list_chats(pid: str) -> list[dict[str, Any]]:
    get_meta(pid)
    return chats.list_chats(pid)


@router.post("/projects/{pid}/chats")
def create_chat(pid: str) -> dict[str, Any]:
    get_meta(pid)
    return chats.create_chat(pid)


@router.get("/projects/{pid}/chats/{cid}")
def get_chat(pid: str, cid: str) -> dict[str, Any]:
    get_meta(pid)
    chat = chats.load_chat(pid, cid)
    chat["running"] = runs.is_running(_key(pid, cid))
    return chat


@router.delete("/projects/{pid}/chats/{cid}")
def delete_chat(pid: str, cid: str) -> dict[str, Any]:
    get_meta(pid)
    chats.delete_chat(pid, cid)
    return {"ok": True}


@router.post("/projects/{pid}/chats/{cid}/message")
async def post_message(pid: str, cid: str, body: dict[str, Any] = Body(...)) -> dict[str, Any]:
    """起一个后台回合，立刻返回；内容用 /stream 订阅。"""
    get_meta(pid)
    chats.load_chat(pid, cid)
    key = _key(pid, cid)

    async def job(emit):
        await runtime.run_chat_turn(pid, cid, body, emit)

    runs.start(key, job)
    return {"ok": True, "running": True}


@router.post("/projects/{pid}/chats/{cid}/stream")
@router.get("/projects/{pid}/chats/{cid}/stream")
async def stream(pid: str, cid: str) -> StreamingResponse:
    return StreamingResponse(runs.sse_stream(_key(pid, cid)),
                             media_type="text/event-stream", headers=SSE_HEADERS)


@router.post("/projects/{pid}/chats/{cid}/abort")
async def abort(pid: str, cid: str) -> dict[str, Any]:
    key = _key(pid, cid)
    # 先把挂起的命令确认拒掉，否则 execute 还在 await，取消传不到底
    approvals.cancel_run_approvals(key)
    return {"ok": runs.abort(key)}


@router.post("/approvals/{aid}")
def resolve_approval(aid: str, body: dict[str, Any] = Body(default_factory=dict)) -> dict[str, Any]:
    return approvals.resolve_approval(aid, str(body.get("decision") or "deny"))


# ---------- 对照版初始化 ----------


def _translate_key(pid: str, lang: str) -> str:
    return f"{pid}:translate:{lang}"


@router.post("/projects/{pid}/translate-init")
async def translate_init(pid: str, body: dict[str, Any] = Body(...)) -> dict[str, Any]:
    meta = get_meta(pid)
    lang = str(body.get("lang") or "")
    if lang not in lang_registry():
        raise HTTPException(400, f"未知语言 {lang}；可用：{', '.join(lang_registry().codes())}")
    if lang == meta.languages.paper:
        raise HTTPException(400, "对照版语言不能和论文正文语言相同")

    async def job(emit):
        await runtime.run_translate_init(pid, lang, emit)

    runs.start(_translate_key(pid, lang), job)
    return {"ok": True, "lang": lang}


@router.post("/projects/{pid}/translate-stream")
@router.get("/projects/{pid}/translate-stream")
async def translate_stream(pid: str, lang: str) -> StreamingResponse:
    return StreamingResponse(runs.sse_stream(_translate_key(pid, lang)),
                             media_type="text/event-stream", headers=SSE_HEADERS)
