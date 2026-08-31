"""语言档案注册表：内置 + 用户自定义，同名覆盖。

用户想加一种语言、或想改内置语言的术语约定，只要在
~/.paper-studio/languages/ 放一个同名 YAML 即可，不用改代码。
"""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Iterable, Optional

import yaml

from .. import config
from .models import LanguageProfile

logger = logging.getLogger(__name__)


class LanguageRegistry:
    """按 code 索引的语言档案表。构造时一次性读盘，之后走内存。"""

    def __init__(self, dirs: Optional[Iterable[Path]] = None) -> None:
        # 后面的目录覆盖前面的：内置 < 用户
        self._dirs = list(dirs) if dirs is not None else [
            config.LANG_PROFILES_DIR,
            config.USER_LANGS_DIR,
        ]
        self._profiles: dict[str, LanguageProfile] = {}
        self.reload()

    def reload(self) -> None:
        profiles: dict[str, LanguageProfile] = {}
        for d in self._dirs:
            if not d.is_dir():
                continue
            for f in sorted(d.glob("*.yaml")) + sorted(d.glob("*.yml")):
                try:
                    raw = yaml.safe_load(f.read_text(encoding="utf-8")) or {}
                    profile = LanguageProfile.model_validate(raw)
                except Exception as e:  # 一个坏档案不该让整个注册表起不来
                    logger.warning("跳过无效的语言档案 %s: %s", f, e)
                    continue
                if profile.code != f.stem:
                    logger.warning(
                        "语言档案 %s 的 code=%s 与文件名不一致，以 code 为准", f, profile.code
                    )
                profiles[profile.code] = profile
        self._profiles = profiles

    # ---------- 查询 ----------

    def all(self) -> list[LanguageProfile]:
        """按英文名排序返回全部档案。"""
        return sorted(self._profiles.values(), key=lambda p: p.name_en)

    def codes(self) -> list[str]:
        return [p.code for p in self.all()]

    def get(self, code: str) -> LanguageProfile:
        try:
            return self._profiles[code]
        except KeyError:
            raise KeyError(
                f"未知语言 {code!r}。可用：{', '.join(self.codes())}"
            ) from None

    def get_or_none(self, code: str) -> Optional[LanguageProfile]:
        return self._profiles.get(code)

    def __contains__(self, code: object) -> bool:
        return code in self._profiles

    def __len__(self) -> int:
        return len(self._profiles)


_registry: Optional[LanguageRegistry] = None


def registry() -> LanguageRegistry:
    """进程内单例。语言档案是只读数据，没必要每次重读。"""
    global _registry
    if _registry is None:
        _registry = LanguageRegistry()
    return _registry
