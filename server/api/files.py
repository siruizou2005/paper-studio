"""文件树、读写、宏提取。"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from fastapi import APIRouter, Body, File, Form, HTTPException, Query, UploadFile
from fastapi.responses import FileResponse

from ..core import store
from ..core.compile import companion_tex, list_companions
from ..core.latex import extract_macros
from .deps import get_meta, safe_path

router = APIRouter(tags=["files"])

INLINE_EXT = {".png", ".jpg", ".jpeg", ".gif", ".pdf", ".svg", ".webp"}

# 单文件上限。论文项目里正常不会有更大的东西；真有大数据集应该放引用目录，
# 而不是塞进会被逐版本快照的项目目录里。
MAX_UPLOAD = 64 * 1024 * 1024


@router.get("/projects/{pid}/tree")
def tree(pid: str) -> dict[str, Any]:
    meta = get_meta(pid)
    try:
        main_tex = store.find_main_tex(pid)
    except store.HttpError:
        main_tex = None

    companions = [
        {"code": c, "tex": companion_tex(meta.main_tex, c)}
        for c in list_companions(pid)
    ]
    return {
        "tree": store.list_tree(store.files_dir(pid)),
        "mainTex": main_tex,
        "companions": companions,
        # v1 前端只认 zhTex 这一个字段，给它第一个中文对照版
        "zhTex": next((c["tex"] for c in companions if c["code"].startswith("zh")), None),
    }


@router.get("/projects/{pid}/macros")
def macros(pid: str) -> dict[str, Any]:
    """论文自定义的记号宏，交给聊天面板的 KaTeX，否则 \\re 这类会显示成生的命令。"""
    meta = get_meta(pid)
    out: dict[str, str] = {}
    for rel in [meta.main_tex, *(companion_tex(meta.main_tex, c) for c in list_companions(pid))]:
        p = store.files_dir(pid) / rel
        if p.exists():
            out.update(extract_macros(p.read_text(encoding="utf-8", errors="replace")))
    return {"macros": out}


@router.get("/projects/{pid}/file")
def read_file(pid: str, path: str = Query(...)):
    get_meta(pid)
    p = safe_path(pid, path)
    if not p.exists() or not p.is_file():
        raise HTTPException(404, "file not found")
    if p.suffix.lower() in INLINE_EXT:
        return FileResponse(p)
    return {"path": path, "content": p.read_text(encoding="utf-8", errors="replace")}


@router.put("/projects/{pid}/file")
def write_file(pid: str, body: dict[str, Any] = Body(...)) -> dict[str, Any]:
    rel, content = body.get("path"), body.get("content")
    if not isinstance(rel, str) or not isinstance(content, str):
        raise HTTPException(400, "path/content required")
    meta = get_meta(pid)
    p = safe_path(pid, rel)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(content, encoding="utf-8")
    store.write_meta(meta)  # 只为刷新 updatedAt
    return {"ok": True}


@router.post("/projects/{pid}/upload")
async def upload_files(
    pid: str,
    files: list[UploadFile] = File(...),
    dir: str = Form(""),
) -> dict[str, Any]:
    """把资料传进项目目录：数据、图、.bib、参考 PDF 都走这里。

    传上来的文件和论文放在同一个沙箱里，助手能直接读、能拿去算；
    也会跟着版本快照一起存档。
    """
    meta = get_meta(pid)
    base = safe_path(pid, dir) if dir else store.files_dir(pid)
    base.mkdir(parents=True, exist_ok=True)

    saved: list[dict[str, Any]] = []
    for f in files:
        # 浏览器传目录时 filename 会带路径，只取末段，避免穿越
        name = Path(f.filename or "").name
        if not name or name.startswith("."):
            continue
        data = await f.read()
        if len(data) > MAX_UPLOAD:
            raise HTTPException(413, f"{name} 超过 {MAX_UPLOAD // 1024 // 1024}MB 上限")
        target = safe_path(pid, f"{dir}/{name}" if dir else name)
        # 重名不覆盖：加 -2 -3 后缀，免得手一抖把稿子里在用的图冲掉
        if target.exists():
            stem, suffix = target.stem, target.suffix
            n = 2
            while target.exists():
                target = target.with_name(f"{stem}-{n}{suffix}")
                n += 1
        target.write_bytes(data)
        saved.append({"path": str(target.relative_to(store.files_dir(pid))), "size": len(data)})

    store.write_meta(meta)  # 刷新 updatedAt
    return {"saved": saved}


@router.delete("/projects/{pid}/file")
def delete_file(pid: str, path: str = Query(...)) -> dict[str, Any]:
    get_meta(pid)
    p = safe_path(pid, path)
    if not p.exists():
        raise HTTPException(404, "file not found")
    if p.is_dir():
        import shutil
        shutil.rmtree(p)
    else:
        p.unlink()
    return {"ok": True}
