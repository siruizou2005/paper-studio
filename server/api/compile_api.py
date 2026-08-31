"""编译、PDF 输出、SyncTeX。"""

from __future__ import annotations

from pathlib import Path
from typing import Any, Optional

from fastapi import APIRouter, Body, HTTPException, Query
from fastapi.responses import FileResponse

from ..core import store
from ..core.compile import (MAIN_VARIANT, compile_project, current_pdf_path,
                            existing_variants, synctex_edit)
from ..core.sync import scroll_sync_map
from ..core.versions import snapshot_if_changed
from .deps import get_meta, resolve_variant

router = APIRouter(tags=["compile"])


@router.post("/projects/{pid}/compile")
def compile_(pid: str, variant: Optional[str] = Query(default=None),
             body: dict[str, Any] = Body(default_factory=dict)) -> dict[str, Any]:
    v = resolve_variant(pid, variant or body.get("variant"))
    version = None
    if v == MAIN_VARIANT:
        # 人工编辑 → 一次编译一次存档（文件没变就不存）
        try:
            version = snapshot_if_changed(pid, message="手动编辑", source="manual")
        except Exception:
            version = None
    r = compile_project(pid, v)
    return {"ok": r["ok"], "pdf": r["pdf"], "variant": r["variant"], "texFile": r["texFile"],
            "engine": r.get("engine"), "issues": r["issues"], "durationMs": r["durationMs"],
            "log": r["log"], "version": version}


@router.post("/projects/{pid}/compile-all")
def compile_all(pid: str) -> dict[str, Any]:
    """主文件 + 全部对照版一起编。"""
    out = []
    for v in existing_variants(pid):
        r = compile_project(pid, v)
        out.append({"variant": v, "ok": r["ok"], "pdf": r["pdf"],
                    "errors": [i for i in r["issues"] if i["kind"] == "error"][:10],
                    "warnings": sum(1 for i in r["issues"] if i["kind"] == "warning")})
    return {"compiles": out}


def _resolve_pdf(pid: str, variant: str) -> Path:
    main_tex = store.find_main_tex(pid)
    p = current_pdf_path(pid, main_tex, variant)
    if not p.exists():
        r = compile_project(pid, variant)
        if not r["pdf"]:
            raise HTTPException(409, "编译未产出 PDF")
        p = Path(r["pdfPath"])
    return p


@router.get("/projects/{pid}/pdf")
def pdf(pid: str, variant: Optional[str] = Query(default=None)) -> FileResponse:
    v = resolve_variant(pid, variant)
    return FileResponse(_resolve_pdf(pid, v), media_type="application/pdf",
                        headers={"Cache-Control": "no-store"})


@router.get("/projects/{pid}/export/pdf")
def export_pdf(pid: str, variant: Optional[str] = Query(default=None)) -> FileResponse:
    meta = get_meta(pid)
    v = resolve_variant(pid, variant)
    p = _resolve_pdf(pid, v)
    safe = "".join("_" if c in '\\/:*?"<>|' else c for c in meta.name)
    fname = f"{safe}.pdf" if v == MAIN_VARIANT else f"{safe}.{v}.pdf"
    return FileResponse(p, media_type="application/pdf", filename=fname)


@router.get("/projects/{pid}/syncmap")
def syncmap(pid: str, companion: Optional[str] = Query(default=None)) -> dict[str, Any]:
    meta = get_meta(pid)
    code = companion or next(iter(meta.languages.companions), None)
    if not code:
        return {"anchors": []}
    return scroll_sync_map(pid, resolve_variant(pid, code))


@router.post("/projects/{pid}/synctex")
def synctex(pid: str, body: dict[str, Any] = Body(...)) -> dict[str, Any]:
    v = resolve_variant(pid, body.get("variant"))
    r = synctex_edit(pid, page=int(body["page"]), x=float(body["x"]),
                     y=float(body["y"]), variant=v)
    return r or {}
