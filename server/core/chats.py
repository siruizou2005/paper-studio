"""对话存储。直译自 v1 agent.js 的 chat 部分（loadChat/saveChat/listChats/...）。

一个对话 = data/projects/<id>/chats/<chatId>.json：
  messages[]      user / assistant / event 三种角色
  sessionId       ADK SessionService 的会话 id，多轮 resume 靠它
"""

from __future__ import annotations

import json
import re
import secrets
from pathlib import Path
from typing import Any, Optional

from .models import now_iso
from .store import HttpError, chats_dir

CHAT_ID_RE = re.compile(r"^[\w-]+$")


def chat_path(pid: str, chat_id: str) -> Path:
    if not CHAT_ID_RE.match(chat_id or ""):
        raise HttpError(400, "bad chat id")
    return chats_dir(pid) / f"{chat_id}.json"


def load_chat(pid: str, chat_id: str) -> dict[str, Any]:
    try:
        return json.loads(chat_path(pid, chat_id).read_text(encoding="utf-8"))
    except FileNotFoundError:
        raise HttpError(404, "chat not found") from None


def save_chat(pid: str, chat: dict[str, Any]) -> dict[str, Any]:
    chat["updatedAt"] = now_iso()
    p = chat_path(pid, chat["id"])
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(chat, ensure_ascii=False, indent=2), encoding="utf-8")
    return chat


def list_chats(pid: str) -> list[dict[str, Any]]:
    d = chats_dir(pid)
    out: list[dict[str, Any]] = []
    if not d.is_dir():
        return out
    for f in d.glob("*.json"):
        try:
            c = json.loads(f.read_text(encoding="utf-8"))
        except Exception:
            continue
        out.append({"id": c["id"], "title": c.get("title"), "createdAt": c.get("createdAt"),
                    "updatedAt": c.get("updatedAt"), "messageCount": len(c.get("messages", []))})
    out.sort(key=lambda c: c.get("updatedAt") or "", reverse=True)
    return out


def create_chat(pid: str) -> dict[str, Any]:
    chat = {
        "id": f"c-{secrets.token_hex(5)}",
        "title": "新对话",
        "createdAt": now_iso(),
        "updatedAt": now_iso(),
        "sessionId": None,
        "messages": [],
    }
    return save_chat(pid, chat)


def delete_chat(pid: str, chat_id: str) -> None:
    chat_path(pid, chat_id).unlink(missing_ok=True)
