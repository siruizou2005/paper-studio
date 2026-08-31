"""预设注册表：内置 + 用户，同名覆盖。

预设 = 一组（语言组合 + skill 勾选 + 模型）。新建项目时选一个就配好，
不用每次进设置面板重来一遍。用户可以把当前项目「另存为预设」。
"""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Optional

import yaml

from .. import config
from .models import Preset, ProjectMeta

logger = logging.getLogger(__name__)


def _load_dir(d: Path) -> dict[str, Preset]:
    out: dict[str, Preset] = {}
    if not d.is_dir():
        return out
    for f in sorted(d.glob("*.yaml")) + sorted(d.glob("*.yml")):
        try:
            raw = yaml.safe_load(f.read_text(encoding="utf-8")) or {}
            raw.setdefault("name", f.stem)
            out[raw["name"]] = Preset.model_validate(raw)
        except Exception as e:
            logger.warning("跳过无效预设 %s: %s", f, e)
    return out


def all_presets() -> list[Preset]:
    merged = {**_load_dir(config.BUILTIN_PRESETS_DIR), **_load_dir(config.USER_PRESETS_DIR)}
    return sorted(merged.values(), key=lambda p: p.name)


def get(name: str) -> Preset:
    for p in all_presets():
        if p.name == name:
            return p
    raise KeyError(f"预设 {name!r} 不存在（可用：{', '.join(p.name for p in all_presets())}）")


def save_from_project(meta: ProjectMeta, *, name: str, label: str, description: str = "") -> Path:
    """把一个项目的当前配置另存为用户预设。"""
    preset = Preset(
        name=name,
        label=label,
        description=description,
        languages=meta.languages.model_copy(deep=True),
        skills=meta.skills.model_copy(deep=True),
        model=meta.model.model_copy(deep=True),
    )
    config.USER_PRESETS_DIR.mkdir(parents=True, exist_ok=True)
    path = config.USER_PRESETS_DIR / f"{name}.yaml"
    path.write_text(
        yaml.safe_dump(
            preset.model_dump(by_alias=True, exclude_none=True),
            allow_unicode=True, sort_keys=False,
        ),
        encoding="utf-8",
    )
    return path


def delete(name: str) -> None:
    path = config.USER_PRESETS_DIR / f"{name}.yaml"
    if not path.exists():
        raise KeyError(f"内置预设 {name!r} 不可删除，或该预设不存在")
    path.unlink()
