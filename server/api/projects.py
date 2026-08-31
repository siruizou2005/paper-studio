"""项目 CRUD / 导入导出。"""

from __future__ import annotations

import io
import shutil
import zipfile
from typing import Any, Optional
from urllib.parse import quote

from fastapi import APIRouter, Body, HTTPException, Request, Response

from ..core import presets as presets_mod
from ..core import store
from ..core.models import ProjectMeta
from ..langs.registry import registry as lang_registry
from .deps import get_meta, skill_registry

router = APIRouter(tags=["projects"])

NEW_PAPER_TEMPLATE = r"""\documentclass[11pt]{article}
\usepackage[margin=1in]{geometry}
\usepackage{amsmath,amssymb}
\usepackage{graphicx}
\usepackage{booktabs}
\usepackage[colorlinks=true,citecolor=blue,linkcolor=black]{hyperref}

\title{Untitled Paper}
\author{}
\date{\today}

\begin{document}
\maketitle

\begin{abstract}
\end{abstract}

\section{Introduction}

\end{document}
"""


@router.get("/projects")
def list_projects() -> list[dict[str, Any]]:
    return [m.model_dump(by_alias=True) for m in store.list_projects()]


@router.post("/projects")
def create_project(body: dict[str, Any] = Body(default_factory=dict)) -> dict[str, Any]:
    name = str(body.get("name") or "Untitled paper")
    defaults = ProjectMeta(id="tmp", name=name)

    preset_name = body.get("preset")
    if preset_name:
        try:
            presets_mod.get(str(preset_name)).apply_to(defaults)
        except KeyError as e:
            raise HTTPException(400, str(e)) from None

    meta = store.create_project(name, defaults=defaults)
    (store.files_dir(meta.id) / "main.tex").write_text(NEW_PAPER_TEMPLATE, encoding="utf-8")

    from ..core.versions import snapshot
    snapshot(meta.id, message="新建项目", source="import")
    return store.read_meta(meta.id).model_dump(by_alias=True)


@router.post("/projects/import")
async def import_project(request: Request, name: Optional[str] = None) -> dict[str, Any]:
    """导入 Overleaf 风格的 ZIP。"""
    data = await request.body()
    if not data:
        raise HTTPException(400, "空的上传内容")

    meta = store.create_project(name or "Imported paper")
    base = store.files_dir(meta.id)
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as z:
            members = [m for m in z.infolist()
                       if not m.is_dir() and "__MACOSX" not in m.filename
                       and not m.filename.endswith(".DS_Store")]
            # Overleaf 导出常包一层同名目录，去掉这层公共前缀
            names = [m.filename for m in members]
            prefix = ""
            if names and "/" in names[0]:
                head = names[0].split("/")[0] + "/"
                if all(n.startswith(head) for n in names):
                    prefix = head
            for m in members:
                rel = m.filename[len(prefix):]
                if not rel:
                    continue
                dest = store.safe_join(base, rel)
                dest.parent.mkdir(parents=True, exist_ok=True)
                dest.write_bytes(z.read(m))
    except zipfile.BadZipFile:
        shutil.rmtree(store.project_dir(meta.id), ignore_errors=True)
        raise HTTPException(400, "不是合法的 ZIP 文件") from None

    try:
        store.find_main_tex(meta.id)
    except store.HttpError:
        pass  # 没找到主文件不算致命，用户可以自己指定

    from ..core.versions import snapshot
    snapshot(meta.id, message="导入 ZIP", source="import")
    return store.read_meta(meta.id).model_dump(by_alias=True)


@router.get("/projects/{pid}")
def get_project(pid: str) -> dict[str, Any]:
    return get_meta(pid).model_dump(by_alias=True)


# 白名单式更新：认识的字段才写。未知字段不能装作成功 —— 前端会以为存上了，
# 界面显示新值、刷新后又变回去，这种"静默丢弃"极难排查。
_PATCHABLE = {"name", "mainTex", "languages", "skills", "model", "shellPolicy", "refDirs"}


@router.patch("/projects/{pid}")
def update_project(pid: str, body: dict[str, Any] = Body(...)) -> dict[str, Any]:
    meta = get_meta(pid)
    langs = lang_registry()

    unknown = set(body or {}) - _PATCHABLE
    if unknown:
        raise HTTPException(400, f"不支持修改这些字段: {', '.join(sorted(unknown))}")

    if "name" in body:
        meta.name = str(body["name"])[:120]
    if "mainTex" in body:
        meta.main_tex = str(body["mainTex"])

    if "languages" in body:
        lc = body["languages"] or {}
        if "paper" in lc:
            _require_lang(langs, lc["paper"])
            meta.languages.paper = lc["paper"]
        if "companions" in lc:
            comps = [str(c) for c in (lc["companions"] or [])]
            for c in comps:
                _require_lang(langs, c)
            if meta.languages.paper in comps:
                raise HTTPException(400, "对照版语言不能和论文正文语言相同")
            meta.languages.companions = list(dict.fromkeys(comps))
        if "chat" in lc:
            meta.languages.chat = str(lc["chat"] or "auto")

    if "skills" in body:
        reg = skill_registry(pid)
        known = set(reg.names())
        sc = body["skills"] or {}
        for key in ("resident", "onDemand"):
            if key in sc:
                names = [str(n) for n in (sc[key] or [])]
                missing = [n for n in names if n not in known]
                if missing:
                    raise HTTPException(400, f"skill 不存在: {', '.join(missing)}")
                setattr(meta.skills, "resident" if key == "resident" else "on_demand", names)
        overlap = set(meta.skills.resident) & set(meta.skills.on_demand)
        if overlap:
            raise HTTPException(400, f"同一个 skill 不能既常驻又按需: {', '.join(overlap)}")

    if "model" in body:
        mc = body["model"] or {}
        if "id" in mc:
            meta.model.id = str(mc["id"])[:64]
        if "effort" in mc:
            meta.model.effort = mc["effort"] or None

    if "shellPolicy" in body:
        v = str(body["shellPolicy"] or "ask")
        if v not in ("ask", "auto", "off"):
            raise HTTPException(400, "shellPolicy 只能是 ask / auto / off")
        meta.shell_policy = v  # type: ignore[assignment]

    if "refDirs" in body:
        dirs: list[str] = []
        for d in (body["refDirs"] or [])[:8]:
            from pathlib import Path
            p = Path(str(d)).expanduser()
            if not p.is_absolute():
                raise HTTPException(400, f"必须是绝对路径: {d}")
            if not p.is_dir():
                raise HTTPException(400, f"目录不存在: {p}")
            if str(p) not in dirs:
                dirs.append(str(p))
        meta.ref_dirs = dirs

    if "ui" in body and isinstance(body["ui"], dict):
        meta.ui.update(body["ui"])

    return store.write_meta(meta).model_dump(by_alias=True)


def _require_lang(langs, code: str) -> None:
    if code not in langs:
        raise HTTPException(400, f"未知语言 {code}；可用：{', '.join(langs.codes())}")


@router.delete("/projects/{pid}")
def delete_project(pid: str) -> dict[str, Any]:
    get_meta(pid)
    shutil.rmtree(store.project_dir(pid), ignore_errors=True)
    return {"ok": True}


@router.get("/projects/{pid}/export/zip")
def export_zip(pid: str) -> Response:
    """导出论文源码。项目自带的 .skills/ 一并带上 —— 写作规范跟着论文走。"""
    meta = get_meta(pid)
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        base = store.files_dir(pid)
        for p in sorted(base.rglob("*")):
            if p.is_file() and p.name != ".DS_Store":
                z.write(p, arcname=p.relative_to(base).as_posix())
        sk = store.skills_dir(pid)
        if sk.is_dir():
            for p in sorted(sk.rglob("*")):
                if p.is_file() and p.name != ".DS_Store":
                    z.write(p, arcname=f".skills/{p.relative_to(sk).as_posix()}")
    fn = quote(f"{meta.name}.zip")
    return Response(
        buf.getvalue(), media_type="application/zip",
        headers={"Content-Disposition": f"attachment; filename*=UTF-8''{fn}"},
    )
