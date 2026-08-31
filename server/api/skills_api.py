"""Skill 的浏览、导入导出、编辑、校验。

注意路由声明顺序：/skills/sources 这类静态路径必须排在 /skills/{name} 之前，
否则会被当成 name 吃掉。
"""

from __future__ import annotations

import shutil
import tempfile
from pathlib import Path
from typing import Any, Optional
from urllib.parse import quote

from fastapi import APIRouter, Body, File, HTTPException, Query, Response, UploadFile

from ..core import store
from ..skills import importer, loader
from ..skills.models import SkillMeta, SkillSource
from .deps import get_meta, skill_registry

router = APIRouter(tags=["skills"])


def _reg(project: Optional[str]):
    if project:
        get_meta(project)
    return skill_registry(project)


def _layer(layer: str) -> SkillSource:
    try:
        return SkillSource(layer)
    except ValueError:
        raise HTTPException(400, f"未知层级 {layer}；可用 builtin/user/project") from None


def _project_dir(project: Optional[str]) -> Optional[Path]:
    return store.skills_dir(project) if project else None


# ---------- 浏览 ----------


@router.get("/skills")
def list_skills(project: Optional[str] = Query(default=None)) -> list[dict[str, Any]]:
    infos = _reg(project).list_all()
    sel = get_meta(project).skills if project else None
    out = []
    for i in infos:
        d = i.model_dump(by_alias=True)
        d["editable"] = i.editable
        d["approxTokens"] = i.approx_tokens
        d["mode"] = (sel.mode_of(i.name).value if sel else i.meta.default_mode.value)
        out.append(d)
    return out


@router.get("/skills/sources")
def skill_sources() -> dict[str, Any]:
    """已知的第三方 skill 目录 —— 界面上的「一键导入」列表。"""
    groups = importer.scan_well_known()
    return {
        "wellKnown": [
            {
                "dir": base,
                "candidates": [
                    {"name": c.name, "description": c.description, "path": str(c.path),
                     "instructionChars": c.instruction_chars, "fileCount": c.file_count,
                     "totalBytes": c.total_bytes, "problems": c.problems,
                     "needsNormalize": c.needs_normalize, "importable": c.importable}
                    for c in cands
                ],
            }
            for base, cands in groups.items()
        ]
    }


@router.post("/skills/scan")
def scan_dir(body: dict[str, Any] = Body(...)) -> dict[str, Any]:
    d = Path(str(body.get("dir") or "")).expanduser()
    if not d.is_dir():
        raise HTTPException(400, f"目录不存在: {d}")
    cands = importer.scan_external(d)
    return {"dir": str(d), "candidates": [
        {"name": c.name, "description": c.description, "path": str(c.path),
         "instructionChars": c.instruction_chars, "fileCount": c.file_count,
         "totalBytes": c.total_bytes, "problems": c.problems,
         "needsNormalize": c.needs_normalize, "importable": c.importable}
        for c in cands
    ]}


# ---------- 导入导出 ----------


@router.post("/skills/import")
def import_skill(body: dict[str, Any] = Body(...)) -> dict[str, Any]:
    """从本地目录导入（批量：paths 传多个）。"""
    paths = body.get("paths") or ([body["path"]] if body.get("path") else [])
    if not paths:
        raise HTTPException(400, "path 或 paths 必填")
    source = _layer(str(body.get("layer") or "user"))
    project = body.get("project")
    force = bool(body.get("force"))

    done, failed = [], []
    for p in paths:
        try:
            d = importer.import_from_dir(Path(str(p)).expanduser(), source=source,
                                        project_skills_dir=_project_dir(project),
                                        overwrite=force)
            done.append(d.name)
        except Exception as e:
            failed.append({"path": str(p), "error": str(e)})
    return {"imported": done, "failed": failed}


@router.post("/skills/import-zip")
async def import_skill_zip(
    file: UploadFile = File(...),
    layer: str = Query(default="user"),
    project: Optional[str] = Query(default=None),
    force: bool = Query(default=False),
) -> dict[str, Any]:
    data = await file.read()
    try:
        d = importer.import_from_zip(data, source=_layer(layer),
                                     project_skills_dir=_project_dir(project),
                                     overwrite=force)
    except Exception as e:
        raise HTTPException(400, str(e)) from None
    return {"imported": d.name, "path": str(d)}


@router.get("/skills/{name}/export")
def export_skill(name: str, project: Optional[str] = Query(default=None)) -> Response:
    try:
        d = _reg(project).dir_of(name)
    except KeyError as e:
        raise HTTPException(404, str(e)) from None
    return Response(
        importer.export_zip(d), media_type="application/zip",
        headers={"Content-Disposition": f"attachment; filename*=UTF-8''{quote(name)}.zip"},
    )


# ---------- 读取 / 编辑 ----------


@router.get("/skills/{name}")
def get_skill(name: str, project: Optional[str] = Query(default=None)) -> dict[str, Any]:
    reg = _reg(project)
    try:
        info = reg.info(name)
        d = reg.dir_of(name)
    except KeyError as e:
        raise HTTPException(404, str(e)) from None
    fm, body = loader.read_head(d)
    return {
        **info.model_dump(by_alias=True),
        "editable": info.editable,
        "approxTokens": info.approx_tokens,
        "frontmatter": fm,
        "body": body,
    }


@router.get("/skills/{name}/reference")
def get_reference(name: str, path: str = Query(...),
                  project: Optional[str] = Query(default=None)) -> dict[str, Any]:
    try:
        d = _reg(project).dir_of(name)
    except KeyError as e:
        raise HTTPException(404, str(e)) from None
    try:
        p = store.safe_join(d, path)
    except store.HttpError as e:
        raise HTTPException(e.status, e.message) from None
    if not p.is_file():
        raise HTTPException(404, "reference not found")
    return {"path": path, "content": p.read_text(encoding="utf-8", errors="replace")}


@router.post("/skills/validate")
def validate_skill(body: dict[str, Any] = Body(...)) -> dict[str, Any]:
    """编辑器的实时校验：把内容写进临时目录跑一遍 ADK 的规则，不落盘。"""
    name = str(body.get("name") or "").strip()
    if not name:
        return {"ok": False, "problems": ["缺少 name"]}
    md = importer.render_skill_md(
        name=name,
        description=str(body.get("description") or ""),
        body=str(body.get("body") or ""),
        meta=SkillMeta.model_validate(body.get("meta") or {}),
        allowed_tools=body.get("allowedTools"),
    )
    with tempfile.TemporaryDirectory() as tmp:
        d = Path(tmp) / name
        d.mkdir()
        (d / "SKILL.md").write_text(md, encoding="utf-8")
        problems = loader.validate(d)
    return {"ok": not problems, "problems": problems, "skillMd": md}


@router.put("/skills/{name}")
def put_skill(name: str, body: dict[str, Any] = Body(...)) -> dict[str, Any]:
    source = _layer(str(body.get("layer") or "user"))
    project = body.get("project")
    try:
        d = importer.write_skill(
            name=name,
            description=str(body.get("description") or ""),
            body=str(body.get("body") or ""),
            source=source,
            project_skills_dir=_project_dir(project),
            meta=SkillMeta.model_validate(body.get("meta") or {}),
            allowed_tools=body.get("allowedTools"),
            overwrite=bool(body.get("overwrite", True)),
        )
    except (ValueError, PermissionError, FileExistsError) as e:
        raise HTTPException(400, str(e)) from None
    return {"ok": True, "path": str(d), "layer": source.value}


@router.post("/skills/{name}/copy")
def copy_skill(name: str, body: dict[str, Any] = Body(default_factory=dict)) -> dict[str, Any]:
    """把只读的内置 skill 复制到可编辑的层 —— 「改一份自己的」入口。"""
    project = body.get("project")
    try:
        src = _reg(project).dir_of(name)
    except KeyError as e:
        raise HTTPException(404, str(e)) from None
    try:
        d = importer.copy_to_layer(
            src, source=_layer(str(body.get("layer") or "user")),
            project_skills_dir=_project_dir(project),
            new_name=body.get("newName"),
        )
    except Exception as e:
        raise HTTPException(400, str(e)) from None
    return {"ok": True, "name": d.name, "path": str(d)}


@router.delete("/skills/{name}")
def delete_skill(name: str, layer: str = Query(default="user"),
                 project: Optional[str] = Query(default=None)) -> dict[str, Any]:
    source = _layer(layer)
    d = importer.layer_dir(source, _project_dir(project)) / name
    if not d.is_dir():
        raise HTTPException(404, f"{layer} 层没有 {name}")
    try:
        importer.delete_skill(d, source=source)
    except PermissionError as e:
        raise HTTPException(403, str(e)) from None
    return {"ok": True}
