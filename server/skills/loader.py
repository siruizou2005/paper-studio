"""SKILL.md 的读取、校验与目录规范化。

解析规则严格对齐 ADK（google.adk.skills._utils）：
  - SKILL.md 必须以 --- 开头，frontmatter 是 YAML mapping
  - 顶层只认 name/description/license/allowed-tools/metadata/compatibility
  - 目录名必须等于 frontmatter.name
  - references/ assets/ scripts/ 三个子目录分别对应 L3 资源

Claude / Codex 那边的 skill 常把参考文件平铺在 SKILL.md 旁边（econ-write 就是
这样：identification-strategies.md 等 4 个文件直接躺在根目录）。ADK 只认
references/ 子目录，所以导入时要归位 —— 这就是 normalize_into 干的事。
"""

from __future__ import annotations

import logging
import re
import shutil
from pathlib import Path
from typing import Any, Optional

import yaml

logger = logging.getLogger(__name__)

SKILL_MD_NAMES = ("SKILL.md", "skill.md")
RESOURCE_DIRS = ("references", "assets", "scripts")

# 与 ADK 的 _ALLOWED_FRONTMATTER_KEYS 保持一致
ALLOWED_FRONTMATTER_KEYS = frozenset(
    {"name", "description", "license", "allowed-tools", "allowed_tools", "metadata", "compatibility"}
)

KEBAB_NAME = re.compile(r"^[a-z0-9]+(-[a-z0-9]+)*$")
MAX_DESCRIPTION = 1024
MAX_NAME = 64

# 归位时跳过的杂物
_JUNK = {".DS_Store", "Thumbs.db", "__MACOSX", ".git", "__pycache__"}


def skill_md_path(skill_dir: Path) -> Optional[Path]:
    for name in SKILL_MD_NAMES:
        p = skill_dir / name
        if p.is_file():
            return p
    return None


def is_skill_dir(path: Path) -> bool:
    return path.is_dir() and skill_md_path(path) is not None


def find_skill_dirs(base: Path) -> list[Path]:
    """列出 base 下所有一级 skill 目录（含 SKILL.md 的子目录）。"""
    if not base.is_dir():
        return []
    return sorted((p for p in base.iterdir() if is_skill_dir(p)), key=lambda p: p.name)


def parse_frontmatter(content: str) -> tuple[dict[str, Any], str]:
    """解析 SKILL.md，返回 (frontmatter, 正文)。规则同 ADK。"""
    if not content.startswith("---"):
        raise ValueError("SKILL.md 必须以 YAML frontmatter（---）开头")
    parts = content.split("---", 2)
    if len(parts) < 3:
        raise ValueError("SKILL.md 的 frontmatter 没有用 --- 正确闭合")
    try:
        parsed = yaml.safe_load(parts[1])
    except yaml.YAMLError as e:
        raise ValueError(f"frontmatter 不是合法 YAML: {e}") from e
    if not isinstance(parsed, dict):
        raise ValueError("SKILL.md 的 frontmatter 必须是 YAML mapping")
    return parsed, parts[2].strip()


def read_head(skill_dir: Path) -> tuple[dict[str, Any], str]:
    """只读 SKILL.md，不碰 references/assets/scripts —— 列表场景用这个。"""
    p = skill_md_path(skill_dir)
    if p is None:
        raise FileNotFoundError(f"{skill_dir} 里没有 SKILL.md")
    return parse_frontmatter(p.read_text(encoding="utf-8"))


def validate(skill_dir: Path) -> list[str]:
    """返回问题列表，空列表 = 通过。给 skill 编辑器做实时校验用。"""
    problems: list[str] = []
    try:
        fm, body = read_head(skill_dir)
    except Exception as e:
        return [str(e)]

    for key in fm:
        if key not in ALLOWED_FRONTMATTER_KEYS:
            problems.append(
                f"frontmatter 顶层不允许 {key!r}（ADK 只认 "
                f"{'/'.join(sorted(ALLOWED_FRONTMATTER_KEYS))}）；自定义字段请放到 metadata 下"
            )

    name = fm.get("name")
    if not name:
        problems.append("缺少 name")
    else:
        if len(str(name)) > MAX_NAME:
            problems.append(f"name 超过 {MAX_NAME} 字符")
        if not KEBAB_NAME.match(str(name)):
            problems.append("name 必须是小写 kebab-case（a-z、0-9、连字符，不能有首尾或连续连字符）")
        if skill_dir.name != str(name):
            problems.append(f"目录名 {skill_dir.name!r} 必须与 name {str(name)!r} 一致")

    desc = fm.get("description")
    if not desc:
        problems.append("缺少 description —— 它是模型在 list_skills 里发现本 skill 的唯一依据")
    elif len(str(desc)) > MAX_DESCRIPTION:
        problems.append(f"description {len(str(desc))} 字符，超过上限 {MAX_DESCRIPTION}")

    if not body.strip():
        problems.append("SKILL.md 正文为空")

    md = fm.get("metadata")
    if md is not None and not isinstance(md, dict):
        problems.append("metadata 必须是 mapping")

    return problems


def normalize_into(src: Path, dst_parent: Path, *, overwrite: bool = False) -> Path:
    """把一个 skill 目录规范化后复制到 dst_parent 下，返回新目录路径。

    做三件事：
      1. 目录名改成 frontmatter.name（ADK 强制要求两者一致）
      2. 平铺的 .md 参考文件收进 references/
      3. 丢掉 .DS_Store 之类的杂物

    已经是 ADK 布局的目录原样复制，这个函数是幂等的。
    """
    fm, _ = read_head(src)
    name = str(fm.get("name") or "").strip()
    if not name:
        raise ValueError(f"{src} 的 SKILL.md 没有 name，无法确定目录名")

    dst = dst_parent / name
    if dst.exists():
        if not overwrite:
            raise FileExistsError(f"{dst} 已存在（同名 skill）")
        shutil.rmtree(dst)
    dst.mkdir(parents=True)

    # SKILL.md 统一成大写文件名
    shutil.copy2(skill_md_path(src), dst / "SKILL.md")  # type: ignore[arg-type]

    # 已有的资源子目录整体搬过去
    for sub in RESOURCE_DIRS:
        s = src / sub
        if s.is_dir():
            shutil.copytree(s, dst / sub, ignore=shutil.ignore_patterns(*_JUNK))

    # 平铺的参考文件归位到 references/
    moved: list[str] = []
    for item in sorted(src.iterdir()):
        if item.name in _JUNK or item.name in SKILL_MD_NAMES or item.name in RESOURCE_DIRS:
            continue
        if item.is_dir():
            # 非约定子目录当作 assets 处理，保留原结构
            shutil.copytree(item, dst / "assets" / item.name,
                            ignore=shutil.ignore_patterns(*_JUNK), dirs_exist_ok=True)
            moved.append(f"assets/{item.name}/")
            continue
        target_dir = dst / ("references" if item.suffix.lower() in {".md", ".txt", ".rst"} else "assets")
        target_dir.mkdir(exist_ok=True)
        shutil.copy2(item, target_dir / item.name)
        moved.append(f"{target_dir.name}/{item.name}")

    if moved:
        logger.info("规范化 %s：%d 个平铺文件已归位 %s", name, len(moved), moved)

    problems = validate(dst)
    if problems:
        shutil.rmtree(dst)
        raise ValueError(f"{name} 规范化后仍不合法：" + "；".join(problems))

    return dst
