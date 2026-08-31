"""路由层共用的小工具。"""

from __future__ import annotations

from pathlib import Path
from typing import Optional

from fastapi import HTTPException, Query

from ..core import store
from ..core.compile import MAIN_VARIANT
from ..core.models import ProjectMeta
from ..skills.registry import PaperSkillRegistry


def http(e: store.HttpError) -> HTTPException:
    return HTTPException(status_code=e.status, detail=e.message)


def get_meta(pid: str) -> ProjectMeta:
    try:
        return store.read_meta(pid)
    except store.HttpError as e:
        raise http(e) from None


def safe_path(pid: str, rel: str) -> Path:
    try:
        return store.safe_join(store.files_dir(pid), rel)
    except store.HttpError as e:
        raise http(e) from None


def resolve_variant(pid: str, variant: Optional[str]) -> str:
    """variant 可以是 'main' 或任意已配置的对照版语言 code。

    v1 只认 'main' | 'zh'；为了让 v1 前端也能指过来跑，这里把 'zh' 当作
    第一个中文对照版的别名。
    """
    meta = get_meta(pid)
    if not variant or variant == MAIN_VARIANT:
        return MAIN_VARIANT
    if variant in meta.languages.companions:
        return variant
    if variant == "zh":
        for c in meta.languages.companions:
            if c.startswith("zh"):
                return c
    raise HTTPException(400, f"未配置的对照版语言: {variant}")


def skill_registry(pid: Optional[str] = None) -> PaperSkillRegistry:
    return PaperSkillRegistry(
        project_skills_dir=store.skills_dir(pid) if pid else None
    )


VariantQuery = Query(default=None, description="main 或对照版语言 code")
