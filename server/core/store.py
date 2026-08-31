"""项目存储：目录布局、meta 读写、文件树、工作区指纹、主文件探测。

直译自 v1 server/store.js，行为逐条对齐（id 规则、slug、重名加序号、
tree 排序、digest 组成、findMainTex 的选择策略）。改动只有两处：
  - meta 用 ProjectMeta 校验，多出 languages/skills/model 三块配置
  - 新增 skills_dir()：项目自带的 skill 层
"""

from __future__ import annotations

import hashlib
import re
from datetime import date
from pathlib import Path
from typing import Any, Optional

from .. import config
from .models import ProjectMeta

# 目录名 = 项目名 slug + 创建日期；允许中文等 Unicode 字母，禁止路径分隔符和点。
# [^\W_] 在 re.UNICODE 下 = 任意 Unicode 字母或数字（排除下划线），
# 等价于 v1 的 [\p{L}\p{N}]
PROJECT_ID_RE = re.compile(r"^[^\W_][\w-]*$", re.UNICODE)

# 不进文件树、不进指纹、不进版本快照的目录
SKIP_DIRS = frozenset({"build", "node_modules", ".git", "__MACOSX", ".DS_Store"})


class HttpError(Exception):
    """带 HTTP 状态码的业务异常，FastAPI 层统一转成响应。"""

    def __init__(self, status: int, message: str) -> None:
        super().__init__(message)
        self.status = status
        self.message = message


# ---------- 目录布局 ----------


def project_dir(pid: str) -> Path:
    if not PROJECT_ID_RE.match(pid or ""):
        raise HttpError(400, "bad project id")
    return config.PROJECTS_DIR / pid


def files_dir(pid: str) -> Path:
    return project_dir(pid) / "files"


def build_dir(pid: str) -> Path:
    return project_dir(pid) / "build"


def versions_dir(pid: str) -> Path:
    return project_dir(pid) / "versions"


def chats_dir(pid: str) -> Path:
    return project_dir(pid) / "chats"


def skills_dir(pid: str) -> Path:
    """项目自带的 skill 层。放在 files/ 之外，免得被编译进 build/ 或混进文件树；
    导出 ZIP 时由 api 层显式带上。"""
    return project_dir(pid) / config.PROJECT_SKILLS_DIRNAME


def safe_join(base: Path, rel: str) -> Path:
    """解析用户给的相对路径，拒绝一切越界。"""
    p = (base / rel).resolve()
    base = base.resolve()
    if p != base and base not in p.parents:
        raise HttpError(400, "path escapes project")
    return p


# ---------- meta ----------


def read_meta(pid: str) -> ProjectMeta:
    p = project_dir(pid) / "project.json"
    try:
        return ProjectMeta.model_validate_json(p.read_text(encoding="utf-8"))
    except FileNotFoundError:
        raise HttpError(404, "project not found") from None
    except Exception as e:
        raise HttpError(500, f"project.json 损坏: {e}") from None


def write_meta(meta: ProjectMeta) -> ProjectMeta:
    meta.touch()
    (project_dir(meta.id) / "project.json").write_text(
        meta.model_dump_json(by_alias=True, indent=2), encoding="utf-8"
    )
    return meta


def list_projects() -> list[ProjectMeta]:
    out: list[ProjectMeta] = []
    if not config.PROJECTS_DIR.is_dir():
        return out
    for entry in config.PROJECTS_DIR.iterdir():
        if not entry.is_dir():
            continue
        try:
            out.append(ProjectMeta.model_validate_json(
                (entry / "project.json").read_text(encoding="utf-8")))
        except Exception:
            continue  # 跳过坏目录
    out.sort(key=lambda m: m.updated_at or "", reverse=True)
    return out


def slugify(name: str) -> str:
    """"Fast When Insiders Sell (2024)" → "fast-when-insiders-sell-2024"；中文原样保留。"""
    s = re.sub(r"[\W_]+", "-", (name or "").strip().lower(), flags=re.UNICODE).strip("-")
    if len(s) > 48:
        s = re.sub(r"-[^-]*$", "", s[:48])
    return s or "paper"


def create_project(name: str, *, defaults: Optional[ProjectMeta] = None) -> ProjectMeta:
    """目录名带语义：项目名 slug + 创建日期，重名加序号。"""
    config.PROJECTS_DIR.mkdir(parents=True, exist_ok=True)
    existing = {e.name for e in config.PROJECTS_DIR.iterdir() if e.is_dir()}
    base = f"{slugify(name)}-{date.today().isoformat()}"
    pid = base
    n = 2
    while pid in existing:
        pid = f"{base}-{n}"
        n += 1

    for d in (files_dir(pid), versions_dir(pid), chats_dir(pid)):
        d.mkdir(parents=True, exist_ok=True)

    meta = (defaults.model_copy(deep=True) if defaults else ProjectMeta(id=pid, name=name))
    meta.id = pid
    meta.name = name or "Untitled paper"
    meta.version_seq = 0
    meta.last_digest = None
    return write_meta(meta)


# ---------- 文件树 / 指纹 / 主文件 ----------


def list_tree(dir_: Path, rel: str = "") -> list[dict[str, Any]]:
    """目录在前、同类按名排序 —— 与 v1 一致。"""
    out: list[dict[str, Any]] = []
    if not dir_.is_dir():
        return out
    entries = sorted(dir_.iterdir(), key=lambda e: (not e.is_dir(), e.name))
    for e in entries:
        if e.name == ".DS_Store" or e.name in SKIP_DIRS:
            continue
        rel_path = f"{rel}/{e.name}" if rel else e.name
        if e.is_dir():
            out.append({"type": "dir", "name": e.name, "path": rel_path,
                        "children": list_tree(e, rel_path)})
        else:
            out.append({"type": "file", "name": e.name, "path": rel_path,
                        "size": e.stat().st_size})
    return out


def tree_digest(pid: str) -> str:
    """工作区指纹：每个文件的 相对路径:大小:mtime，排序后取 sha256。

    用来判断 agent 这一轮到底改没改文件 —— 比逐字节比对便宜得多。
    """
    parts: list[str] = []

    def walk(d: Path, rel: str) -> None:
        if not d.is_dir():
            return
        for e in d.iterdir():
            if e.name in SKIP_DIRS or e.name == ".DS_Store":
                continue
            r = f"{rel}/{e.name}" if rel else e.name
            if e.is_dir():
                walk(e, r)
            else:
                st = e.stat()
                parts.append(f"{r}:{st.st_size}:{st.st_mtime * 1000}")

    walk(files_dir(pid), "")
    return hashlib.sha256("\n".join(sorted(parts)).encode()).hexdigest()


def find_main_tex(pid: str) -> str:
    """优先用 meta.mainTex；否则找第一个含 \\documentclass 的 .tex（路径最浅者优先）。"""
    meta = read_meta(pid)
    base = files_dir(pid)
    if meta.main_tex:
        try:
            if safe_join(base, meta.main_tex).exists():
                return meta.main_tex
        except HttpError:
            pass

    candidates: list[str] = []

    def walk(d: Path, rel: str) -> None:
        if not d.is_dir():
            return
        for e in sorted(d.iterdir(), key=lambda x: x.name):
            if e.name in SKIP_DIRS:
                continue
            r = f"{rel}/{e.name}" if rel else e.name
            if e.is_dir():
                walk(e, r)
            elif e.name.endswith(".tex"):
                candidates.append(r)

    walk(base, "")
    candidates.sort(key=lambda c: len(c.split("/")))
    for c in candidates:
        try:
            txt = (base / c).read_text(encoding="utf-8", errors="ignore")
        except OSError:
            continue
        if "\\documentclass" in txt:
            if c != meta.main_tex:
                meta.main_tex = c
                write_meta(meta)
            return c
    raise HttpError(400, "no .tex file with \\documentclass found")
