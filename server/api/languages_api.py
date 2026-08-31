"""语言档案查询。"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, HTTPException

from ..langs.registry import registry

router = APIRouter(tags=["languages"])


@router.get("/languages")
def list_languages() -> list[dict[str, Any]]:
    return [
        {**p.model_dump(exclude_none=True), "label": p.label}
        for p in registry().all()
    ]


@router.get("/languages/{code}")
def get_language(code: str) -> dict[str, Any]:
    try:
        p = registry().get(code)
    except KeyError as e:
        raise HTTPException(404, str(e)) from None
    return {**p.model_dump(exclude_none=True), "label": p.label}
