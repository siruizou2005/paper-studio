"""版本列表 / 存档 / 恢复 / diff。"""

from __future__ import annotations

import asyncio
from typing import Any

from fastapi import APIRouter, Body, Query

from ..core.compile import compile_project
from ..core.diff import version_diff
from ..core.versions import (list_versions, read_version_file, restore_version,
                             snapshot)
from .deps import get_meta

router = APIRouter(tags=["versions"])


@router.get("/projects/{pid}/versions")
def versions(pid: str) -> list[dict[str, Any]]:
    get_meta(pid)
    return list_versions(pid)


@router.post("/projects/{pid}/versions")
def create_version(pid: str, body: dict[str, Any] = Body(default_factory=dict)) -> dict[str, Any]:
    get_meta(pid)
    return snapshot(pid, message=str(body.get("message") or "手动存档"), source="manual")


@router.post("/projects/{pid}/versions/{vid}/restore")
async def restore(pid: str, vid: str) -> dict[str, Any]:
    get_meta(pid)
    r = await asyncio.to_thread(restore_version, pid, vid)
    # 恢复后重编一次，PDF 跟上；失败不影响恢复本身
    asyncio.create_task(asyncio.to_thread(_safe_compile, pid))
    return r


def _safe_compile(pid: str) -> None:
    try:
        compile_project(pid)
    except Exception:
        pass


@router.get("/projects/{pid}/versions/{vid}/file")
def version_file(pid: str, vid: str, path: str = Query(...)) -> dict[str, Any]:
    get_meta(pid)
    return {"content": read_version_file(pid, vid, path)}


@router.get("/projects/{pid}/versions/{vid}/diff")
def diff(pid: str, vid: str) -> dict[str, Any]:
    get_meta(pid)
    return version_diff(pid, vid)
