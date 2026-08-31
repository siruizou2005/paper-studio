"""Skill 的增删改查、导入导出。skill 编辑器与「从对话固化」的后端。

导入来源：
  - 任意本地目录（含批量：扫一个 skills/ 根目录，勾选要哪些）
  - zip 包（别人分享过来的）
所有导入都过 loader.normalize_into，把 Claude/Codex 风格的平铺参考文件归位到
references/，并强制目录名 == frontmatter.name。
"""

from __future__ import annotations

import io
import shutil
import tempfile
import zipfile
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

import yaml

from .. import config
from . import loader
from .models import SkillMeta, SkillSource

# 常见的第三方 skill 目录，界面上作为「一键导入」的候选
WELL_KNOWN_SKILL_DIRS = (
    Path.home() / ".claude" / "skills",
    Path.home() / ".claude-account1" / "skills",
    Path.home() / ".codex" / "skills",
)


@dataclass
class Candidate:
    """外部目录里扫到的一个 skill，导入前给用户看的预览。"""

    name: str
    description: str
    path: Path
    instruction_chars: int
    file_count: int
    total_bytes: int
    problems: list[str]
    needs_normalize: bool

    @property
    def importable(self) -> bool:
        # 目录名不一致由 normalize_into 自动修正，不算阻塞问题
        blocking = [p for p in self.problems if "目录名" not in p]
        return not blocking


def layer_dir(source: SkillSource, project_skills_dir: Optional[Path] = None) -> Path:
    if source is SkillSource.BUILTIN:
        return config.BUILTIN_SKILLS_DIR
    if source is SkillSource.USER:
        return config.USER_SKILLS_DIR
    if project_skills_dir is None:
        raise ValueError("导入到项目层必须提供 project_skills_dir")
    return project_skills_dir


# ---------- 扫描与导入 ----------


def scan_external(base: Path) -> list[Candidate]:
    """扫一个 skills 根目录，列出可导入的候选。"""
    out: list[Candidate] = []
    for d in loader.find_skill_dirs(Path(base).expanduser()):
        try:
            fm, body = loader.read_head(d)
        except Exception as e:
            continue
        files = [p for p in d.rglob("*") if p.is_file()]
        flat_md = [
            p for p in d.iterdir()
            if p.is_file() and p.suffix.lower() in {".md", ".txt", ".rst"}
            and p.name not in loader.SKILL_MD_NAMES
        ]
        out.append(
            Candidate(
                name=str(fm.get("name") or d.name),
                description=str(fm.get("description") or ""),
                path=d,
                instruction_chars=len(body),
                file_count=len(files),
                total_bytes=sum(p.stat().st_size for p in files),
                problems=loader.validate(d),
                needs_normalize=bool(flat_md),
            )
        )
    return out


def scan_well_known() -> dict[str, list[Candidate]]:
    """扫已知的第三方 skill 目录，给「一键导入」用。"""
    return {
        str(d): scan_external(d)
        for d in WELL_KNOWN_SKILL_DIRS
        if d.is_dir()
    }


def import_from_dir(
    src: Path,
    *,
    source: SkillSource = SkillSource.USER,
    project_skills_dir: Optional[Path] = None,
    overwrite: bool = False,
) -> Path:
    dst_parent = layer_dir(source, project_skills_dir)
    dst_parent.mkdir(parents=True, exist_ok=True)
    return loader.normalize_into(Path(src).expanduser(), dst_parent, overwrite=overwrite)


def import_from_zip(
    data: bytes,
    *,
    source: SkillSource = SkillSource.USER,
    project_skills_dir: Optional[Path] = None,
    overwrite: bool = False,
) -> Path:
    """zip 里可以是 skill 目录本身，也可以是包着一层的目录。"""
    with tempfile.TemporaryDirectory() as tmp:
        tmpdir = Path(tmp)
        with zipfile.ZipFile(io.BytesIO(data)) as z:
            for member in z.infolist():
                # 防目录穿越
                target = (tmpdir / member.filename).resolve()
                if not str(target).startswith(str(tmpdir.resolve())):
                    raise ValueError(f"zip 里有越界路径: {member.filename}")
            z.extractall(tmpdir)

        root = tmpdir
        if not loader.is_skill_dir(root):
            inner = [p for p in root.iterdir() if p.is_dir() and p.name != "__MACOSX"]
            hits = [p for p in inner if loader.is_skill_dir(p)]
            if len(hits) != 1:
                raise ValueError(
                    f"zip 里没有找到唯一的 skill 目录（含 SKILL.md 的目录有 {len(hits)} 个）"
                )
            root = hits[0]
        return import_from_dir(
            root, source=source, project_skills_dir=project_skills_dir, overwrite=overwrite
        )


def export_zip(skill_dir: Path) -> bytes:
    buf = io.BytesIO()
    skill_dir = Path(skill_dir)
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for p in sorted(skill_dir.rglob("*")):
            if p.is_file() and p.name not in {".DS_Store"}:
                z.write(p, arcname=f"{skill_dir.name}/{p.relative_to(skill_dir).as_posix()}")
    return buf.getvalue()


# ---------- 编辑器 ----------


def render_skill_md(
    *, name: str, description: str, body: str,
    meta: Optional[SkillMeta] = None, allowed_tools: Optional[str] = None,
) -> str:
    """把结构化字段拼回 SKILL.md。frontmatter 的自定义字段一律进 metadata。"""
    fm: dict = {"name": name, "description": description}
    if allowed_tools:
        fm["allowed-tools"] = allowed_tools
    if meta is not None:
        md = meta.model_dump(exclude_none=True, exclude_defaults=True, mode="json")
        if md:
            fm["metadata"] = md
    head = yaml.safe_dump(fm, allow_unicode=True, sort_keys=False, default_flow_style=False)
    return f"---\n{head}---\n\n{body.strip()}\n"


def write_skill(
    *, name: str, description: str, body: str,
    source: SkillSource = SkillSource.USER,
    project_skills_dir: Optional[Path] = None,
    meta: Optional[SkillMeta] = None,
    allowed_tools: Optional[str] = None,
    overwrite: bool = True,
) -> Path:
    """新建或覆盖一个 skill。内置层只读，写入会被拒绝。"""
    if source is SkillSource.BUILTIN:
        raise PermissionError("内置 skill 只读；请先 copy_to_layer 复制一份再改")
    d = layer_dir(source, project_skills_dir) / name
    if d.exists() and not overwrite:
        raise FileExistsError(f"{name} 已存在")
    d.mkdir(parents=True, exist_ok=True)
    (d / "SKILL.md").write_text(
        render_skill_md(name=name, description=description, body=body,
                        meta=meta, allowed_tools=allowed_tools),
        encoding="utf-8",
    )
    problems = loader.validate(d)
    if problems:
        raise ValueError("；".join(problems))
    return d


def copy_to_layer(
    src_dir: Path, *, source: SkillSource, project_skills_dir: Optional[Path] = None,
    new_name: Optional[str] = None,
) -> Path:
    """把内置 skill 复制到可编辑的层。改名时同步改 frontmatter.name 和目录名。"""
    dst = import_from_dir(src_dir, source=source,
                          project_skills_dir=project_skills_dir, overwrite=True)
    if new_name and new_name != dst.name:
        fm, body = loader.read_head(dst)
        fm["name"] = new_name
        renamed = dst.parent / new_name
        if renamed.exists():
            shutil.rmtree(renamed)
        dst.rename(renamed)
        head = yaml.safe_dump(fm, allow_unicode=True, sort_keys=False, default_flow_style=False)
        (renamed / "SKILL.md").write_text(f"---\n{head}---\n\n{body}\n", encoding="utf-8")
        dst = renamed
    return dst


def delete_skill(skill_dir: Path, *, source: SkillSource) -> None:
    if source is SkillSource.BUILTIN:
        raise PermissionError("内置 skill 不可删除")
    shutil.rmtree(skill_dir)
