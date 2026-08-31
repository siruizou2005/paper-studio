"""全局设置与预设。"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Body, HTTPException

from ..core import model_catalog
from ..core import presets as presets_mod
from ..core import settings as settings_mod
from ..core.models import GlobalSettings
from .deps import get_meta

router = APIRouter(tags=["settings"])


@router.get("/settings")
def get_settings() -> dict[str, Any]:
    return settings_mod.load().model_dump(by_alias=True)


@router.put("/settings")
def put_settings(body: dict[str, Any] = Body(...)) -> dict[str, Any]:
    cur = settings_mod.load().model_dump(by_alias=True)
    cur.update(body or {})
    try:
        merged = GlobalSettings.model_validate(cur)
    except Exception as e:
        raise HTTPException(400, str(e)) from None
    return settings_mod.save(merged).model_dump(by_alias=True)


@router.get("/models")
def list_models() -> dict[str, Any]:
    """可选模型。清单里的每个 id 都在本项目的 Vertex endpoint 上实测能通。"""
    # 线格式统一 camelCase，跟其余接口保持一致
    return {
        "models": [
            {"id": m["id"], "label": m["label"], "hint": m["hint"],
             "hackathonOk": m["hackathon_ok"]}
            for m in model_catalog.CATALOG
        ],
        "efforts": model_catalog.EFFORTS,
    }


@router.get("/presets")
def list_presets() -> list[dict[str, Any]]:
    out = []
    for p in presets_mod.all_presets():
        d = p.model_dump(by_alias=True, exclude_none=True)
        d["builtin"] = not (settings_builtin_check(p.name))
        out.append(d)
    return out


def settings_builtin_check(name: str) -> bool:
    """用户层是否有同名预设（有 = 可删）。"""
    from .. import config
    return (config.USER_PRESETS_DIR / f"{name}.yaml").exists()


@router.post("/presets")
def save_preset(body: dict[str, Any] = Body(...)) -> dict[str, Any]:
    """把某个项目的当前配置另存为预设。"""
    pid = body.get("projectId")
    name = str(body.get("name") or "").strip()
    if not pid or not name:
        raise HTTPException(400, "projectId 和 name 必填")
    meta = get_meta(str(pid))
    path = presets_mod.save_from_project(
        meta, name=name, label=str(body.get("label") or name),
        description=str(body.get("description") or ""),
    )
    return {"ok": True, "path": str(path)}


@router.delete("/presets/{name}")
def delete_preset(name: str) -> dict[str, Any]:
    try:
        presets_mod.delete(name)
    except KeyError as e:
        raise HTTPException(400, str(e)) from None
    return {"ok": True}
